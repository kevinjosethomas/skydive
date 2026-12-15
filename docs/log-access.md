# Connection Log access check

**2026-12-14 · macOS build 26.1213.1002518 (1002518).** The About panel and the main executable hash matched the [pinned build](connection-log.md). The standalone app's idle menus did not offer Connection Log. No raw message or session export was obtained. This check neither starts a session nor establishes how the menu behaves during one.

## What was actually visible

| Surface | Result |
| --- | --- |
| Session | Hide Composer and Start Voice were present. Stop Skydive was disabled. |
| View and Window | Standard window actions. No log item appeared. |
| Skydive | Settings and About were available. About showed the version and icon. |
| Help and Edit | Help, feedback and editing commands. No log item appeared. |
| Settings | Selecting Settings did not produce a settings pane in the Skydive app tree. The host app could not be inspected. |
| Alternate commands | The automation could not complete an Option-click on Session. Alternate menu items remain unverified. |

The [documented entry point](https://learn.chatgpt.com/docs/features/skydive) is **Settings → Integrations → Skydive** in the desktop host. The public guide does not describe a Connection Log shortcut or a raw export. Only the six menus of the separate Skydive app were inspected. Do not infer that the account lacks a feature from the unavailable host settings.

## Static evidence for separate UI and logging state

| Swift metadata record | Observation |
| --- | --- |
| 69, 85 | SessionMenu and AppCommands have a stored Boolean preference related to developer UI. |
| 547 | DesktopSession has a WebSocketLog reference and a separate optional WebSocketLogWindowController. |
| 556 | EngineConnection also refers to WebSocketLog. |
| 744, 747, 778, 780 | Core settings include recordings. The developer groups mention connections, model/input and capture/recording. Tabs distinguish developer visibility from recording visibility. |
| 368, 374, 379 | RolloutLog has writer and media state. WebSocketLog and individual entries can each refer to an optional rollout. |

These observations explain why a model can exist while a window is absent. They do not establish the visibility condition, the presence of buffered messages, or whether the recording writer preserves data channel bytes. The similarly named log, window, recording and system diagnostics are four different evidence sources.

A restricted macOS diagnostic count over the preceding 40 minutes found 12 matching app-category lines, all EventTap. None contained any of eight selected event or log labels. The search was restricted to log, transceiver, connection, event and session categories within the app subsystem. This is a negative sample, with no conclusion about logs in other categories or private storage.

## What would be useful next

If the installed UI offers a Connection Log during an authorized synthetic session, look for the labels **Show raw messages** and **Show command entries**. Both labels are present in the binary. Availability and layout remain unverified. **Show Session Log in Finder** may refer to a separately saved recording. No evidence shows that it exports the current window on demand.

Use a blank environment with invented inputs. Keep prompts, screenshots, session information and original exports local. A useful first comparison is a single harmless action with the same event visible in both rendered and raw form. Document which keys and boundaries survive. A display copy can establish which text was shown. Only an independent same-event reference can establish byte identity. See the [validation plan](validation.md).
