from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from studiobuddy.renoise import ContextError, Renoise


async def test_only_selected_advertised_resource_is_read():
    session = SimpleNamespace(
        list_resources=AsyncMock(
            return_value=SimpleNamespace(
                resources=[SimpleNamespace(uri="renoise://song", name="Song")]
            )
        ),
        read_resource=AsyncMock(
            return_value=SimpleNamespace(contents=[SimpleNamespace(text='{"bpm":120}')])
        ),
        call_tool=AsyncMock(),
    )
    adapter = Renoise()
    assert await adapter.resources(session) == [("renoise://song", "Song")]
    assert "120" in await adapter.read(session, "renoise://song")
    session.call_tool.assert_not_called()
    with pytest.raises(ContextError, match="advertised"):
        await adapter.read(session, "renoise://execute")


def test_remote_and_credential_urls_rejected():
    for url in [
        "http://example.com/mcp",
        "http://127.0.0.1.evil/mcp",
        "http://user:pass@localhost/mcp",
        "file:///tmp/server",
    ]:
        with pytest.raises(ContextError):
            Renoise(url)


async def test_unavailable_is_bounded():
    pytest.importorskip("mcp")
    with pytest.raises(ContextError, match="unavailable"):
        await Renoise("http://127.0.0.1:1/mcp").fetch()


async def test_remcp_offers_only_fixed_read_only_observations():
    session = SimpleNamespace(
        list_tools=AsyncMock(
            return_value=SimpleNamespace(
                tools=[
                    SimpleNamespace(name=name)
                    for name in ("song_get_info", "tracks_list", "song_set_name", "evaluate_lua")
                ]
            )
        ),
        call_tool=AsyncMock(
            return_value=SimpleNamespace(
                isError=False, content=[SimpleNamespace(type="text", text='{"bpm":120}')]
            )
        ),
    )
    adapter = Renoise()
    assert await adapter.tool_resources(session) == [
        ("remcp:song_get_info", "Song information"),
        ("remcp:tracks_list", "Tracks"),
    ]
    assert "120" in await adapter.read_tool(session, "remcp:song_get_info")
    session.call_tool.assert_awaited_once_with("song_get_info", arguments={})
    for uri in ("remcp:song_set_name", "remcp:evaluate_lua", "remcp:instruments_list"):
        with pytest.raises(ContextError):
            await adapter.read_tool(session, uri)
    assert session.call_tool.await_count == 1


async def test_remcp_read_bounds_text_and_rejects_tool_errors():
    session = SimpleNamespace(
        list_tools=AsyncMock(
            return_value=SimpleNamespace(tools=[SimpleNamespace(name="song_get_info")])
        ),
        call_tool=AsyncMock(
            return_value=SimpleNamespace(
                isError=False, content=[SimpleNamespace(type="text", text="x" * 9000)]
            )
        ),
    )
    adapter = Renoise()
    assert len(await adapter.read_tool(session, "remcp:song_get_info")) == 8000
    session.call_tool.return_value.isError = True
    with pytest.raises(ContextError, match="could not read"):
        await adapter.read_tool(session, "remcp:song_get_info")


async def test_tool_only_server_connects_and_reads_without_resource_requests():
    session = SimpleNamespace(
        list_tools=AsyncMock(
            return_value=SimpleNamespace(tools=[SimpleNamespace(name="song_get_info")])
        ),
        list_resources=AsyncMock(),
        call_tool=AsyncMock(
            return_value=SimpleNamespace(
                isError=False, content=[SimpleNamespace(type="text", text="Tempo: 120")]
            )
        ),
    )
    adapter = Renoise()
    capabilities = SimpleNamespace(resources=None, tools=SimpleNamespace())
    entries = await adapter.observe(session, capabilities)
    assert entries == [("remcp:song_get_info", "Song information")]
    assert await adapter.observe(session, capabilities, entries[0][0]) == "Tempo: 120"
    session.list_resources.assert_not_called()


async def test_resource_server_keeps_resource_interface():
    session = SimpleNamespace(
        list_resources=AsyncMock(return_value=SimpleNamespace(resources=[])),
        list_tools=AsyncMock(return_value=SimpleNamespace(tools=[])),
    )
    assert (
        await Renoise().observe(
            session, SimpleNamespace(resources=SimpleNamespace(), tools=SimpleNamespace())
        )
        == []
    )
    session.list_tools.assert_awaited_once()


async def test_discovery_combines_resources_and_paginated_reviewed_tools():
    session = SimpleNamespace(
        list_resources=AsyncMock(
            return_value=SimpleNamespace(
                resources=[SimpleNamespace(uri="renoise://song", name="Song")]
            )
        ),
        list_tools=AsyncMock(
            side_effect=[
                SimpleNamespace(tools=[SimpleNamespace(name="song_get_info")], nextCursor="more"),
                SimpleNamespace(
                    tools=[
                        SimpleNamespace(name="pattern_get_notes"),
                        SimpleNamespace(name="pattern_set_note"),
                    ],
                    nextCursor=None,
                ),
            ]
        ),
    )
    entries = await Renoise().observe(
        session, SimpleNamespace(resources=SimpleNamespace(), tools=SimpleNamespace())
    )
    assert {uri for uri, _ in entries} == {
        "renoise://song",
        "remcp:song_get_info",
        "remcp:pattern_get_notes",
    }
    assert session.list_tools.call_args_list[1].kwargs == {"cursor": "more"}


async def test_nullable_optional_arguments_use_server_defaults():
    session = SimpleNamespace(
        list_tools=AsyncMock(
            return_value=SimpleNamespace(tools=[SimpleNamespace(name="plugins_search")])
        ),
        call_tool=AsyncMock(
            return_value=SimpleNamespace(
                isError=False, content=[SimpleNamespace(type="text", text="Plugins")]
            )
        ),
    )
    await Renoise().read_tool(session, "remcp:plugins_search", {"filter": "", "type": None})
    session.call_tool.assert_awaited_once_with("plugins_search", arguments={"filter": ""})


async def test_repeated_catalogue_cursor_is_bounded_and_never_calls_tools():
    session = SimpleNamespace(
        list_tools=AsyncMock(
            return_value=SimpleNamespace(
                tools=[SimpleNamespace(name="song_get_info")], nextCursor="repeated"
            )
        ),
        call_tool=AsyncMock(),
    )
    with pytest.raises(ContextError, match="pagination"):
        await Renoise().read_tool(session, "remcp:song_get_info")
    assert session.list_tools.await_count == 2
    session.call_tool.assert_not_awaited()


@pytest.mark.parametrize(
    ("name", "arguments"),
    [
        ("song_get_info", {}),
        ("tracks_list", {}),
        ("patterns_list", {}),
        ("instruments_list", {}),
        ("sequencer_list", {}),
        ("track_get_info", {"index": 1}),
        ("instrument_get_info", {"index": 0}),
        ("pattern_get_info", {"index": 0}),
        ("pattern_get_notes", {"pattern": 0, "track": 1}),
        ("sample_list", {"index": 0}),
        ("track_devices_list", {"index": 1}),
        ("track_device_get_params", {"index": 1, "device_index": 1}),
        ("track_devices_available", {"index": 1, "filter": "reverb"}),
        ("plugins_search", {"filter": "synth", "type": "instrument"}),
        ("transport_get_bpm", {}),
        ("transport_get_lpb", {}),
        ("transport_get_tpl", {}),
        ("transport_get_position", {}),
    ],
)
async def test_all_reviewed_reads_forward_validated_arguments(name, arguments):
    session = SimpleNamespace(
        list_tools=AsyncMock(return_value=SimpleNamespace(tools=[SimpleNamespace(name=name)])),
        call_tool=AsyncMock(
            return_value=SimpleNamespace(
                isError=False, content=[SimpleNamespace(type="text", text="Read result")]
            )
        ),
    )
    assert await Renoise().read_tool(session, f"remcp:{name}", arguments) == "Read result"
    session.call_tool.assert_awaited_once_with(name, arguments=arguments)


@pytest.mark.parametrize(
    ("name", "arguments"),
    [
        ("track_get_info", {}),
        ("track_get_info", {"index": 0}),
        ("track_get_info", {"index": True}),
        ("track_get_info", {"index": 1.5}),
        ("instrument_get_info", {"index": -1}),
        ("pattern_get_notes", {"pattern": 0, "track": None}),
        ("song_get_info", {"code": "anything"}),
        ("plugins_search", {"filter": "x", "type": "write"}),
        ("plugins_search", {"filter": "x" * 257}),
        ("track_device_get_params", {"index": 1, "device_index": 0}),
        ("song_set_name", {"name": "Changed"}),
        ("evaluate_lua", {"code": "anything"}),
    ],
)
async def test_bad_read_arguments_are_rejected_before_any_mcp_request(name, arguments):
    session = SimpleNamespace(list_tools=AsyncMock(), call_tool=AsyncMock())
    with pytest.raises(ContextError):
        await Renoise().read_tool(session, f"remcp:{name}", arguments)
    session.list_tools.assert_not_awaited()
    session.call_tool.assert_not_awaited()
