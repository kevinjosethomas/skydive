# Connection Log and the serialization boundary

**Conclusion.** The window is a useful lead for learning field names. It cannot by itself prove framing, byte fidelity, message direction, or a public client contract. The strongest evidence for JSON comes from the transceiver's own rejection types.

## Source and scope

Read-only review of the arm64 macOS bundle, version 26.1213.1002518 (build 1002518), on 2026-12-14. Main executable SHA-256 `c6dfa0abf5501b8c53484a120be7c5f487249180c50e381c9316dc7205dcf172`. No process attachment, debugger, app launches, preference changes, runtime hooks or live payload collection. No separate protocol definition or Swift interface was found among the 42 packaged files.

The review compared Swift reflection field records, nominal type references, linked libraries, constant text and earlier sanitized observations. Indirect Swift references were resolved using the image's own recorded fixups. The record indices below are zero-based and specific to this image. Recheck the names and referenced types after any release. Reflection describes stored values. Computed properties, custom decoders, key transformations and transient values may be absent.

## What the window can tell us

| Static evidence | Interpretation and limit |
| --- | --- |
| `Skydive.WebSocketLogWindowController` (389) holds `log: WebSocketLog` and `onClose` | A window associated with a log model. Neither field identifies a network codec. |
| `WebSocketLogView` (390), `Filters` (377) and `Row` (380) include raw and command display state | “Raw” is a rendering option. It could select an earlier representation, pretty printing, or a filtered view. |
| `WebSocketLog.Entry` (379) holds `bytes: Int?`, `textBytes: Data`, optional readable parts, metrics and acknowledgements | The field called bytes is a number. The separate text buffer is the candidate content. Its provenance is unknown. |
| `WebSocketLog.Kind` (382) includes sent, received, connection, command and commandIssue | A log row can describe a local event. A row count cannot serve as a packet count. |
| `WebSocketLog.Presentation` (375) has rows, transcript, statistics and command count | Presentation aggregates multiple kinds of information. Raw network and logical events may have different boundaries. |
| `SkydiveV1LogSchema` (371) has object, array, oneOf and scalar cases | This could describe display or filtering rules. There is no evidence it is an exported JSON Schema or that it covers the complete protocol. |

The bundle includes the labels **Connection Log**, **Show raw messages**, **Show command entries**, **Show command timing** and **Show Session Log in Finder**. There is also recording-related copy describing prompts and actions. Presence in a release binary does not establish that these controls are exposed to a normal account, enabled, or recording. No log window or export was opened. The [public feature guide](https://learn.chatgpt.com/docs/features/skydive) does not describe a protocol export.

## Where the content could originate

The following are structural relationships, with no assertion of runtime call order.

| Static type | Evidence |
| --- | --- |
| Local peer record (1905) | A WebRTC peer connection, data channel, audio and video senders. The bundle links LiveKitWebRTC. |
| `TransceiverPeer` (1906) | Holds an event stream, event decoder and app log coordinator. |
| `TransceiverPeer.Event` (1863) | Optional typed app event, optional Foundation Data, receive time and optional local RTT. No proof both optionals are present together. |
| `AppLogCoordinator` (1891) | Has an optional observer of `TransceiverPeer.AppLogEvent`. The concrete observer in a shipping session is unknown. |
| `AppLogEvent` (1907) | Session, sent and received variants each carry Foundation Data and a time. Rejected carries a byte count, reason, optional event type and time. |
| `AppLogEvent.Rejection` (1908) | Distinguishes oversized, invalidJSON, invalidEvent and unsupportedEvent. |
| `SkydiveAppEvent.RejectedReply` (1820) | Refers to that same rejection type alongside an optional event type. |

**Missing link.** The transceiver can represent buffers in its log, while the presentation has its own text buffer. No evidence here establishes that either buffer equals the data channel payload. A log could redact, truncate, reserialize or synthesize an event. The controller name does not establish WebSocket transport.

## Encoding hypotheses

| Hypothesis | Evidence | Confidence |
| --- | --- | --- |
| At least one Skydive v1 event path expects JSON | The typed JSON rejection, separate structural rejection, v1 validation diagnostics and a literal JSON audio-clear control object agree. | Strong static evidence. No live command sample. |
| Each data channel message contains exactly one UTF-8 JSON object | No framing sample or message-boundary record. | Open. |
| All control, media and history traffic shares one codec | Separate peer media senders and history chunk types exist. | Unsupported. |
| MessagePack encodes the primary command stream | A MessagePack type and a result with a media array exist. No direct MessagePack field was found on the reflected command or update models. | Weak. Transient use remains possible. |
| Protobuf encodes the primary command stream | The executable bundles SwiftProtobuf and analytics-related declarations. | Unproven. Library presence alone carries little weight. |

The bundle contains diagnostics about 65,536-byte Skydive events and 64 KiB history events. These are **diagnostic thresholds**. Their applicability, accounting units and enforcement conditions are untested. Likewise, codec negotiation text mentions Opus and H.264. No retained SDP establishes which codecs a session chose.

WebRTC data channels use SCTP over DTLS while media uses SRTP, per [RFC 8831](https://www.rfc-editor.org/rfc/rfc8831.html). HTTPS debugging can describe the initial negotiation. It does not supply the application data channel schema.
