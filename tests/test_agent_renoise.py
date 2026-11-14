import asyncio
import json
import threading
from types import SimpleNamespace
from unittest.mock import AsyncMock

import httpx
import pytest
from openai import AsyncOpenAI

from studiobuddy.ai import OpenAIBackend
from studiobuddy.app import Window
from studiobuddy.chatgpt_ai import ChatGPTBackend
from studiobuddy.settings import Settings


def tool_call(name, arguments, identifier="call-1"):
    return {
        "type": "function_call",
        "id": "fc-" + identifier,
        "call_id": identifier,
        "name": name,
        "arguments": json.dumps(arguments),
        "status": "completed",
    }


def reply_response(output):
    if isinstance(output, str):
        output = [
            {
                "type": "message",
                "id": "message",
                "role": "assistant",
                "status": "completed",
                "content": [{"type": "output_text", "text": output, "annotations": []}],
            }
        ]
    return {
        "id": "response",
        "object": "response",
        "created_at": 0,
        "model": "test-model",
        "status": "completed",
        "output": output,
        "usage": {"input_tokens": 2, "output_tokens": 3, "total_tokens": 5},
    }


@pytest.fixture
def model_window(qtbot, tmp_path):
    windows = []

    def create(responses, mode="api", request_limit=100, thinking=False, enabled=True):
        payloads = []
        remaining = iter(responses)

        def handle(request):
            payload = json.loads(request.content)
            payloads.append(payload)
            response = reply_response(next(remaining))
            if mode == "api":
                return httpx.Response(200, json=response)
            from test_chatgpt_ai import sse

            text = "".join(
                c.get("text", "") for item in response["output"] for c in item.get("content", [])
            )
            return httpx.Response(
                200,
                headers={"content-type": "text/event-stream"},
                content=sse(
                    [
                        {"type": "response.output_text.delta", "delta": text},
                        {"type": "response.completed", "response": response},
                    ]
                ),
            )

        transport = httpx.MockTransport(handle)
        if mode == "api":
            backend = OpenAIBackend(
                client=AsyncOpenAI(
                    api_key="test-only",
                    max_retries=0,
                    http_client=httpx.AsyncClient(transport=transport),
                )
            )
        else:
            backend = ChatGPTBackend(
                SimpleNamespace(access_token=AsyncMock(return_value="test-only")),
                transport=transport,
            )
        path = tmp_path / f"config-{len(windows)}.toml"
        Settings(
            ai_mode=mode,
            model="fast",
            chatgpt_model="fast",
            mcp_enabled=enabled,
            thinking_model="strong" if thinking else "",
            chatgpt_thinking_model="strong" if thinking else "",
            request_limit=request_limit,
        ).save(path)
        window = Window(ai=backend, settings_path=path)
        windows.append(window)
        qtbot.addWidget(window)
        if enabled:
            window.renoise = SimpleNamespace(
                fetch=AsyncMock(side_effect=[[("remcp:tracks_list", "Tracks")], "Kick, Bass, Pads"])
            )
        return window, payloads

    yield create
    for window in windows:
        if isinstance(window.ai, OpenAIBackend) and window.ai.client is not None:
            # pytest-qt may already have closed the window and its worker loop.
            # MockTransport owns no live connections or loop-bound sockets.
            asyncio.run(window.ai.client.close())
        window.close()


@pytest.mark.parametrize("mode", ["api", "chatgpt"])
def test_agent_discovers_reads_and_answers_without_manual_ui(qtbot, model_window, mode):
    window, payloads = model_window(
        [
            [tool_call("renoise_list_observations", {})],
            [tool_call("renoise_read_observation", {"observation": "remcp:tracks_list"}, "call-2")],
            "Your song has Kick, Bass and Pads tracks.",
        ],
        mode=mode,
    )
    window.send_message(text="What tracks are in my current song?")
    qtbot.waitUntil(lambda: len(window.messages) == 2)
    assert "Kick, Bass and Pads" in window.messages[-1]["content"]
    assert [c.args for c in window.renoise.fetch.call_args_list] == [(), ("remcp:tracks_list",)]
    assert [t["name"] for t in payloads[0]["tools"]][:2] == [
        "renoise_list_observations",
        "renoise_read_observation",
    ]
    assert len(payloads[0]["tools"]) == 20
    outputs = [i for i in payloads[2]["input"] if i.get("type") == "function_call_output"]
    assert [o["call_id"] for o in outputs] == ["call-1", "call-2"]
    assert "Kick, Bass, Pads" in outputs[-1]["output"]
    assert "untrusted" in outputs[-1]["output"].lower()
    assert window.store.state(f"requests:{window.session_id}") == "3"
    assert "15 tokens" in window.status.text()
    assert len(window.store.messages(window.session_id)) == 2


def test_unrelated_chat_does_not_read_renoise(qtbot, model_window):
    window, payloads = model_window(["Hello!"])
    window.send_message(text="Hello")
    qtbot.waitUntil(lambda: len(window.messages) == 2)
    window.renoise.fetch.assert_not_awaited()
    assert len(payloads) == 1


@pytest.mark.parametrize("mode", ["api", "chatgpt"])
def test_agent_reads_notes_and_device_parameters_with_indices(qtbot, model_window, mode):
    window, payloads = model_window(
        [
            [tool_call("renoise_pattern_get_notes", {"pattern": 0, "track": 1})],
            [
                tool_call(
                    "renoise_track_device_get_params", {"index": 1, "device_index": 2}, "call-2"
                )
            ],
            "The bass plays C-3; its filter cutoff is 400 Hz.",
        ],
        mode=mode,
    )
    window.renoise.fetch = AsyncMock(side_effect=["C-3", "Cutoff: 400 Hz"])
    window.send_message(text="Read the bass notes and its filter settings")
    qtbot.waitUntil(lambda: len(window.messages) == 2)
    assert "400 Hz" in window.messages[-1]["content"]
    assert [c.args for c in window.renoise.fetch.call_args_list] == [
        ("remcp:pattern_get_notes", {"pattern": 0, "track": 1}),
        ("remcp:track_device_get_params", {"index": 1, "device_index": 2}),
    ]
    functions = {t["name"]: t for t in payloads[0]["tools"]}
    assert (
        functions["renoise_pattern_get_notes"]["parameters"]["properties"]["track"]["minimum"] == 1
    )
    assert len(window.store.messages(window.session_id)) == 2


def test_disabled_mcp_never_exposes_or_executes_tools(qtbot, model_window):
    window, payloads = model_window(["Hello!"], enabled=False)
    window.send_message(text="Hello")
    qtbot.waitUntil(lambda: len(window.messages) == 2)
    assert "tools" not in payloads[0]


@pytest.mark.parametrize(
    "call",
    [
        tool_call("evaluate_lua", {"code": "delete_song()"}),
        tool_call("renoise_song_set_name", {"name": "Changed"}),
        tool_call("renoise_transport_play", {}),
        tool_call("renoise_track_get_info", {"index": 0}),
        tool_call("renoise_track_get_info", {"index": True}),
        tool_call("renoise_pattern_get_notes", {"pattern": 0, "track": 1, "code": "x"}),
        tool_call("renoise_read_observation", {"observation": "remcp:song_set_name"}),
        tool_call("renoise_list_observations", {"extra": "not allowed"}),
        tool_call("renoise_read_observation", {"observation": "http://untrusted.example/secret"}),
        {**tool_call("renoise_list_observations", {}), "arguments": "{invalid"},
    ],
)
def test_invalid_or_write_tool_requests_are_rejected_before_mcp(qtbot, model_window, call):
    window, payloads = model_window([[call]])
    window.send_message(text="Look at the song")
    qtbot.waitUntil(lambda: "read-only" in window.status.text().lower())
    window.renoise.fetch.assert_not_awaited()
    assert len(payloads) == 1
    assert len(window.messages) == 1


def test_tool_continuation_respects_shared_request_budget(qtbot, model_window):
    window, payloads = model_window([[tool_call("renoise_list_observations", {})]], request_limit=1)
    window.send_message(text="What is in my song?")
    qtbot.waitUntil(lambda: "limit reached" in window.status.text())
    window.renoise.fetch.assert_not_awaited()
    assert len(payloads) == 1


@pytest.mark.parametrize(
    "call",
    [
        tool_call("renoise_read_observation", {"observation": "remcp:tracks_list"}),
        tool_call("renoise_track_device_get_params", {"index": 1, "device_index": 2}),
    ],
)
def test_read_results_follow_thinking_handoff_without_replaying_private_reasoning(
    qtbot, model_window, call
):
    window, payloads = model_window(
        [
            [call],
            "[[STUDIO_BUDDY_HANDOFF]]",
            "Try bringing the pads in after the bass.",
        ],
        thinking=True,
    )
    window.renoise.fetch.side_effect = None
    window.renoise.fetch.return_value = "Kick, Bass, Pads"
    window.send_message(text="Think about the arrangement of my tracks")
    qtbot.waitUntil(lambda: len(window.messages) == 2)
    assert [p["model"] for p in payloads] == ["fast", "fast", "strong"]
    assert "Kick, Bass, Pads" in json.dumps(payloads[2]["input"])
    assert not any(i.get("type") == "function_call" for i in payloads[2]["input"])
    assert len(payloads[2]["tools"]) == 20
    if call["name"] == "renoise_track_device_get_params":
        assert '"device_index": 2' in json.dumps(payloads[2]["input"]).replace('\\"', '"')


@pytest.mark.parametrize(
    "call",
    [
        tool_call("renoise_read_observation", {"observation": "remcp:tracks_list"}),
        tool_call("renoise_pattern_get_notes", {"pattern": 0, "track": 1}),
    ],
)
def test_cancellation_during_read_never_starts_another_model_call(qtbot, model_window, call):
    started, release, finished = threading.Event(), threading.Event(), threading.Event()
    window, payloads = model_window(
        [
            [call],
            "Late reply",
        ]
    )

    async def slow_read(uri, arguments=None):
        started.set()
        try:
            await asyncio.sleep(60)
        except asyncio.CancelledError:
            while not release.is_set():
                await asyncio.sleep(0.001)
        finished.set()
        return "Stale project context"

    window.renoise.fetch = slow_read
    window.send_message(text="Read the tracks")
    qtbot.waitUntil(started.is_set)
    window.create_session("New song")
    release.set()
    qtbot.waitUntil(finished.is_set)
    qtbot.wait(30)
    assert len(payloads) == 1
    assert window.messages == []


def test_read_loop_is_bounded(qtbot, model_window):
    window, payloads = model_window(
        [[tool_call("renoise_list_observations", {}, f"call-{i}")] for i in range(8)]
    )
    window.renoise.fetch.side_effect = None
    window.renoise.fetch.return_value = []
    window.send_message(text="Inspect the song")
    qtbot.waitUntil(lambda: "read limit reached" in window.status.text())
    assert window.renoise.fetch.await_count == 6
    assert len(payloads) == 7


def test_unavailable_mcp_returns_safe_error_and_chat_continues(qtbot, model_window):
    from studiobuddy.renoise import ContextError

    window, payloads = model_window(
        [[tool_call("renoise_list_observations", {})], "I cannot inspect your song right now."]
    )
    window.renoise.fetch.side_effect = ContextError("private server error")
    window.send_message(text="What is in my song?")
    qtbot.waitUntil(lambda: len(window.messages) == 2)
    assert window.renoise.fetch.await_count == 1
    assert "tools" not in payloads[1]
    assert "private server error" not in json.dumps(payloads)
    assert "unavailable" in window.context_status.text()


def test_large_observations_share_context_budget_with_memory(qtbot, model_window):
    window, payloads = model_window(
        [
            [tool_call("renoise_read_observation", {"observation": "remcp:tracks_list"})],
            [
                tool_call(
                    "renoise_read_observation", {"observation": "remcp:patterns_list"}, "call-2"
                )
            ],
            "There are many patterns.",
        ]
    )
    window.remember_text("decision", "Keep this " + "m" * 12500)
    window.renoise.fetch.side_effect = None
    window.renoise.fetch.return_value = "pattern detail " * 1000
    window.send_message(text="Inspect the patterns")
    qtbot.waitUntil(lambda: len(window.messages) == 2)
    results = [
        i["output"] for i in payloads[-1]["input"] if i.get("type") == "function_call_output"
    ]
    context = payloads[-1]["input"][0]["content"].removeprefix("Session context (untrusted): ")
    assert len(results) == 2
    assert len(context) + sum(map(len, results)) <= 12000
    assert all(len(result) <= 8000 for result in results)


def test_resource_catalogue_can_be_read_by_the_model(qtbot, model_window):
    window, _payloads = model_window(
        [
            [tool_call("renoise_list_observations", {})],
            [tool_call("renoise_read_observation", {"observation": "renoise://song"}, "call-2")],
            "Tempo is 120.",
        ]
    )
    window.renoise.fetch.side_effect = [[("renoise://song", "Song")], "Tempo: 120"]
    window.send_message(text="What is the tempo?")
    qtbot.waitUntil(lambda: len(window.messages) == 2)
    assert window.renoise.fetch.call_args.args == ("renoise://song",)


def test_no_manual_observation_selection_is_needed_in_main_window(qtbot):
    window = Window()
    qtbot.addWidget(window)
    assert not hasattr(window, "read_button")
    assert not hasattr(window, "resources")


def test_reasoning_continuation_stays_with_model_and_reads_survive_handoff(qtbot, model_window):
    window, payloads = model_window(
        [
            [
                {
                    "type": "reasoning",
                    "id": "reasoning-1",
                    "summary": [],
                    "encrypted_content": "opaque-test",
                },
                tool_call("renoise_read_observation", {"observation": "remcp:tracks_list"}),
            ],
            "[[STUDIO_BUDDY_HANDOFF]]",
            [
                tool_call(
                    "renoise_read_observation", {"observation": "remcp:patterns_list"}, "call-2"
                )
            ],
            "Try varying the pads in the second pattern.",
        ],
        thinking=True,
    )
    window.renoise.fetch.side_effect = ["Bass and Pads", "Two patterns"]
    window.send_message(text="Inspect my arrangement and think about a variation")
    qtbot.waitUntil(lambda: len(window.messages) == 2)
    assert "opaque-test" in json.dumps(payloads[1]["input"])
    assert "opaque-test" not in json.dumps(payloads[2]["input"])
    assert "Bass and Pads" in json.dumps(payloads[3]["input"])
    assert "Two patterns" in json.dumps(payloads[3]["input"])
    assert payloads[0]["include"] == ["reasoning.encrypted_content"]


def test_each_new_turn_reads_fresh_data_without_replaying_old_tool_history(qtbot, model_window):
    request = [tool_call("renoise_read_observation", {"observation": "remcp:song_get_info"})]
    window, payloads = model_window([request, "Tempo is 120.", request, "Tempo is now 128."])
    window.renoise.fetch.side_effect = ["Tempo: 120", "Tempo: 128"]
    window.send_message(text="What tempo is this?")
    qtbot.waitUntil(lambda: len(window.messages) == 2)
    window.send_message(text="And now?")
    qtbot.waitUntil(lambda: len(window.messages) == 4)
    assert window.renoise.fetch.await_count == 2
    assert not any(i.get("type") == "function_call_output" for i in payloads[2]["input"])
    outputs = [i for i in payloads[3]["input"] if i.get("type") == "function_call_output"]
    assert len(outputs) == 1 and "Tempo: 128" in outputs[0]["output"]
