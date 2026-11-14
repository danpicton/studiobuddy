# Required live checks (not performed in Codex Web)

Use a disposable musical session. No project edits should occur.

Expanded ReMCP reads: with the updated app and MCP enabled, connect and confirm
the installed server's 18 approved read tools appear. Ask for notes/effects in a
specific pattern track, instrument/sample metadata, a DSP device's parameters and
available reverb plugins. Verify 0-based pattern/instrument and 1-based track/device
indices refer to the intended items. Confirm automatic discovery works without
clicking the connection icon, and that disabled/unavailable MCP leaves chat usable.
Exercise thinking handoff and cancellation/session changes during an indexed read.
These checks use live Renoise and model requests (plan usage or paid API); mocks
do not establish live compatibility. No write or playback-control tools are exposed.

1. Arch/Sway: install, launch, type, paste, Ctrl+Enter; confirm readable UI at your
   scale, app_id with `swaymsg -t get_tree`, focus/scratchpad bindings and no always-on-top.
   Confirm the chat-first layout at your scale: heading, history, input, icon
   controls, project/session row and Renoise/settings row. Tab through the icons,
   check tooltips, and verify icon contrast with both dark and system themes.
   Open the settings gear and scroll through every section; confirm sign-in,
   models, refresh and usage are there, saved preferences survive reopening,
   and closing settings cancels an unfinished sign-in. The speaker toggles reply
   audio only; it must not start microphone capture.
2. Existing PushTalk: focus input, hold/release existing F9, verify dictation and edit
   before sending. Verify its services/config/bindings are unchanged.
   Start the separate studio-buddy services and verify Mod+Alt+Space while Renoise has focus:
   automatic submit, spoken answer, notifications, show/hide, close-to-background,
   unchanged editor draft. Check simultaneous mic access and resource usage. Rapid
   repeat Mod+Alt+Space while transcribing must discard superseded transcripts; switch sessions during capture
   and confirm stale transcript is rejected. Migrate the Mod+Alt+Space bindings to `nop`
   and install the voice listener unit.
   Delay a start worker, release immediately and confirm capture stays off.
   Cancel during transcription and while the GUI is hung/unavailable; no old text
   may submit or launch AI. Restart/kill the listener, disconnect Sway IPC and reload
   Sway while holding Mod+Alt+Space; capture must cancel, and only a fresh press may re-arm.
   Test cancel, lost-release watchdog, no
   speech, service restart and unavailable STT. Verify the chosen PipeWire mic.
   No microphone capture was run during development.
3. ChatGPT: open Settings, Continue with ChatGPT, approve plan usage, select
   discovered Fast and Thinking models and send a message. Verify account label, reply and token
   count, restart persistence, refresh after token expiry, Cancel sign-in and Sign out.
   Verify the default browser returns to the loopback callback on Arch/Sway. Check
   Manage usage; confirm plan-limit failures never switch to API billing. Actual
   account eligibility and inference remain unverified until this check succeeds.
   Optional API mode: explicitly select api with your own API key/billing and test.
   In API mode also verify supported reasoning effort and persistence after restart.
4. Piper: sync/install the project (includes piper-tts), install a licensed model +
   JSON, select it, Test Voice; verify normal audio
   output. While generating/playing press Stop, send another message and switch to Text.
   Old speech must never begin/resume. Remove model temporarily and verify text survives.
5. ElevenLabs: select a voice you can access, test once (paid),
   verify pronunciation/settings; interrupt while downloading/playing. Test local Piper
   fallback and text fallback. No unselected cloud service should receive text.
   Confirm Settings offers only Piper/ElevenLabs, and background startup preserves
   the saved Text/Voice mode. A legacy Hume selection should open in Text mode;
   other saved preferences should remain intact after saving Settings.
6. Create two projects/sessions with the icons beside the bottom selectors. Edit
   the creative goal in Settings, switch sessions and restart; verify isolated
   histories and restored goals. Existing stored notes/summaries remain available
   as model context; their former main-window action buttons have been removed.
7. Renoise: start ReMCP, enable read access in Settings and ask about the current
   song without connecting/selecting/reading manually. Verify Buddy chooses suitable
   read-only observations and answers from them. Change the song and ask again;
   it must read fresh data. Try a complex question requiring thinking handoff and
   verify observations transfer. Cancel or change sessions during a read and ensure
   no late answer appears. General chat should not request song data. Disconnect
   MCP and verify a useful availability message and ordinary chat still work.
   Confirm no write or arbitrary Lua tool is offered or called. Adapter-only live
   discovery/song information succeeded on 2026-11-14; provider inference and native
   desktop behaviour remain manual checks. Only Streamable HTTP is supported.
8. Shut down during API request/generation/playback; ensure no orphan audio processes.
   Back up the closed data directory and verify recovery on a copy.

CI mocks do not establish hardware, Sway, provider account or ReMCP compatibility.
