# Integration references and decisions

Consulted during implementation (2026-11-07):

- OpenAI official Python SDK README: https://github.com/openai/openai-python
  Responses API, AsyncOpenAI, timeout/retries and output_text. SDK 2.54.0 locked.
- Piper official CLI: https://github.com/OHF-Voice/piper1-gpl/blob/main/docs/CLI.md
  App Python runs `-m piper -m MODEL -f OUTPUT` with text on stdin, using the bundled
  project dependency. No model downloads in app.
- ElevenLabs official SDK reference and API payload:
  https://github.com/elevenlabs/elevenlabs-python/blob/main/reference.md
  POST `/v1/text-to-speech/{voice_id}`, xi-api-key, voice_settings and MP3 output.
- Official MCP Python SDK: https://github.com/modelcontextprotocol/python-sdk
  Installed 1.30.0 ClientSession and streamable_http_client interfaces.
- Requested Renoise page: https://www.renoise.com/tools/renoise-mcp — denied by
  environment egress policy. Draft adds this domain, pending environment settings save.
  Accessible https://github.com/zakhap/renoise-mcp lists write operations/evaluate_lua;
  no such tool is used. Its identity with the requested tool is not established.

Cloud speech uses direct documented HTTP APIs through httpx rather than extra SDKs.
Cancellation closes the HTTP stream; file playback is a cancellable ffplay child.
All network workers run outside Qt's UI thread. When Renoise is enabled, OpenAI
receives app-owned read-only function schemas, never arbitrary server tools.
No key values are written in errors, config or logs. MCP results are marked
untrusted, bounded and scoped to a single user turn, including a thinking handoff.

## Dedicated speech integration

Studio Buddy uses its own token-aware `studio-buddy-stt` backend with the same
faster-whisper / CTranslate2 / sounddevice stack as PushTalk: small.en, CPU int8,
four threads, no pre-roll. PushTalk and F9 are independent. Model download cache
is shared; runtime model memory and microphone streams are separate.

A persistent listener receives ordered Sway binding events and records each intent
before worker dispatch. Capture seals audio and recording identity atomically;
transcription carries that immutable identity through GUI acceptance. Stop/cancel
are scoped to the originating generation. Cancellation revokes acceptance before
GUI/recorder IPC; GUI cancellation and recorder cancellation proceed independently.
Release cannot supersede a pending GUI cancellation. Startup, disconnect and
shutdown revoke old intent and require a fresh press. The GUI checks identity and
session under a short state lock before SQLite/AI submission; already accepted text
cannot be retroactively unsent. See README for the required listener/backend units
and migration from the obsolete dedicated sttd service.

Local sockets and runtime state are private, payloads/queues bounded, and capture
is capped at 120 seconds of samples. Native inference already in progress may finish,
but cancelled output is discarded. Live Sway, systemd and microphone verification
is still required. Never remove lock files while clients are running.

## ChatGPT plan integration (2026-11-07)

Studio Buddy uses the official direct local-app flow, not Codex app-server or
private ChatGPT endpoints:

- https://developers.openai.com/siwc/token-sharing-open-source/sign-in
- https://developers.openai.com/siwc/token-sharing-open-source/profiles-and-sessions
- https://developers.openai.com/siwc/token-sharing-open-source/models-and-inference
- https://developers.openai.com/siwc/token-sharing-open-source/preview-limitations

OAuth uses PKCE/state/nonce and a temporary loopback listener. PyJWT/cryptography
verifies identity signatures. Protected app-owned storage and a file lock support
rotating refresh tokens. Responses use OAuth, explicit public API URLs, store=false,
stream=true and no automatic API-key fallback. Optional read-only functions use the
same Responses protocol as API mode. The model catalogue comes
from the connected account. The subscription preview rejects max_output_tokens;
the length setting is therefore only a prompt target in subscription mode.
This personal app keeps one account registration. Account eligibility, browser
round-trip and a real subscription reply require the user's live desktop check.

## ReMCP adapter (2026-11-07)

The previously blocked official page is now accessible:
https://www.renoise.com/tools/renoise-mcp identifies kunitoki's ReMCP, default
Streamable HTTP endpoint http://localhost:19714/mcp, and read-only tool names.
Studio Buddy selects resources when advertised, otherwise offers a fixed allowlist
of five argument-free song/list reads from the advertised tool catalogue (expanded
below on 2026-11-14). Tool
descriptions/schemas are never exposed as model tools. No write or Lua tool calls.
This supersedes the earlier resource-only compatibility limitation.

## Model-directed Renoise reads (2026-11-14)

Provider adapters implement the documented Responses function-call loop, including
function_call_output and stateless reasoning continuation within one model:
https://developers.openai.com/api/docs/guides/function-calling
https://developers.openai.com/api/docs/guides/reasoning

The app supplies two trusted schemas: renoise_list_observations and
renoise_read_observation. Server text stays in untrusted outputs; reads use the
existing optional adapter and fixed ReMCP allowlist/advertised resources. A turn
has six local calls and eight model steps at most. Each model step reserves its
persisted session request allowance on the Qt thread before scheduling any work.
Tool output and original memory share a 12,000-character budget. Thinking handoff
passes read observations as context, not the fast model's private reasoning or
continuation items. No raw tool conversations are persisted or spoken.

Live read-only discovery on the configured local server advertised five supported
observations and song_get_info returned 154 characters. No model inference or audio
was used for this check. End-to-end live provider tool use remains a manual check.

## Complete reviewed ReMCP reads (2026-11-14)

The adapter now covers all 18 read handlers in the installed ReMCP Lua source:
song/tracks/patterns/instruments/sequence, indexed track/instrument/pattern details,
pattern notes/effects, sample metadata, DSP chains and parameter values, available
devices, plugin searches, and four transport-state getters. The source reviewed is
`~/.renoise/V3.5.4/Scripts/Tools/com.renoise.ReMCP.xrnx/tools/*.lua`.
No mutation handlers or arbitrary-code tools are enabled. Sample reads return
metadata only. Transport reads never start or stop playback.

`renoise_catalogue.py` owns the reviewed contracts. Each has a typed Responses
function, including nullable optional fields for strict provider schemas. Local
validation rejects extra keys, boolean/fractional/negative indices, unsupported
enums and oversized filters before any MCP request. Track/device indices are
1-based; patterns/instruments are 0-based. Optional nulls are omitted before MCP.
All 18 functions use the same orchestration/cancellation/context/request budgets
as the two compatibility observation functions, on both API and ChatGPT paths.
Tool results include validated arguments so thinking handoff retains which track,
pattern and device were inspected, without replaying private model reasoning.

Discovery merges resources with reviewed tool observations instead of hiding tools
when resources exist. Tool pagination is bounded to eight pages with repeated
cursor rejection; calls still require current advertisement. Server schemas and
descriptions never become model schemas. Live expanded tool reads and paid model
selection remain operator checks; automated tests use mocked services.
