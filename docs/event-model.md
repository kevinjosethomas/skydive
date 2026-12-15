# What the client knows about commands

[Selected Swift metadata](../catalog/types.json) · [Evidence and tentative mappings](../catalog/evidence.json) · [Logging boundary](connection-log.md)

**Scope.** The catalog covers 68 selected local type records. It describes the application's internal representations for one build. It deliberately makes no claim of protocol conformance. The separate evidence file distinguishes previously observed summaries, literal names, and ten candidate correspondences. No private data channel message has been observed.

## Verification on 2026-12-14

Compared all 68 record names and ordered case or field lists against the pinned image. Checked that each of the 63 literal group entries occurs in the image. Compared the answer shape and all 11 ready label counts to the completed capture. Those checks are source comparisons. The portable regression tests use the sanitized evidence only. A string match cannot establish whether a code path executed or whether a key is part of a specific message.

## What changed since the initial investigation

- There are **17** reflected app event cases, including **one** case for commands. The previous count of 18 was an arithmetic error.
- The commands variant carries an unsigned 64-bit integer and a list of updates. The tuple alone leaves the integer unlabeled. [Later decoder evidence](inbound-decoder.md) links it to `batch_seq`. A separate session property named `nextBatch`, an expected-batch diagnostic and the literal `batch_seq` make sequencing a strong hypothesis. Initial value, gaps, ordering rules, and retries remain unknown.
- Each update has three nonoptional stored properties. Six properties are optional in memory. A custom decoder could calculate a property or supply defaults.
- The log entry field `bytes` is an optional integer. `textBytes` is Foundation Data. Neither the name nor the type identifies which bytes, if any, were preserved from transport.

## Type notation and provenance

Each record index refers to the inspected Swift field metadata in the build identified by SHA-256 in [the log report](connection-log.md). Types in the catalog use shortened display names. The suffix `?` denotes an optional value. The prefix `?.` denotes an unresolved enclosing context. Square brackets denote arrays or dictionaries. Enum cases and associated data are listed separately. References to unlisted dependencies are intentional. An empty set of recorded fields does not prove a type has no behavior.

The review resolved direct and indirect symbolic type references and retained optional and collection markers. The earlier sketch used leading type names, losing suffixes on symbolic references. Tuple labels were checked against Swift demangling where substitution was ambiguous. The generic history payload remains generic. A callback is summarized by its role. No Swift source, image bytes or user values are included.

## Update structure

| Local field | Stored type | Limits of interpretation |
| --- | --- | --- |
| op | Operation | Cases are begin, delta, ready and cancelled. No transition table was recovered. |
| id | String | The client can group related values. ID lifetime is unknown. |
| inputVideoCaptureNTPMilliseconds | Int64? | Frame correlation is possible in principle. Clock accuracy is unknown. |
| command | Command? | Some updates may lack a complete command. |
| preview | Placement? | Placement has an integer point and optional style. |
| beginsTyping | Bool | Could be derived during decoding. |
| append | String? | Candidate incremental text. |
| inkPreview | Ink? | Structured drawing preview. |
| points | [String]? | Distinct from the integer x/y fields of Point. |

The update's local key enum contains op, command, preview, append, field, commandType, id and inputVideoCaptureNTPMilliseconds. Compare that to the nine stored properties. For example, `field` appears among the keys and has no corresponding stored field. This directly challenges a field-for-field JSON reconstruction.

A command stores a string body, one of 33 kinds, optional ink and an optional floating-point wait timestamp. Its separate key enum contains 31 entries, including button, dx, dy, points, key, character and coordinates. Neither body nor kind occurs by that name in this key enum. Treat command parsing as a possible transformation. Even the correspondence between absolute and relative coordinates and simulator units needs a test.

## Why the client likely tracks batches

The local app session (406) stores a next batch number, terminal command identifiers, pending inputs, submission status and a steering revision. The action queue (528) maps string keys to update operations. A queued action (529) holds an update plus display, receive time, optional observation and steering metadata. The queue also has distinct write-side cases (530) for memory, attachments and submission bookkeeping.

Together, these facts support a model with separate receipt, presentation, execution and result delivery. They do not establish where the client first acts. The presence of live typing state (534) is one reason to avoid assuming that all actions wait for a ready event.

## Three different ways of describing the same session

1. **HTTP observation.** The session answer had a session ID plus transport type and SDP. The reflected answer types (1802–1804) match that shape. The request object's flat local flags differ from the observed nested computer capabilities.
2. **Typed application state.** The client has a task snapshot, a checkpoint, revision-based mutations and chunk assemblers. History records support JPEG and WAV attachments. These declared history formats say nothing about the active peer's media codecs.
3. **Telemetry and presentation.** Frame telemetry contains a frame ID, capture timestamp and optional service and engine metric maps. Startup timing separates offer-to-channel and channel-to-session intervals. A timing record permits missing capture and execution durations. The peer statistics include media rates, loss, jitter, message counts and send delay. No values were collected in this review.

## Open questions to preserve

- Are `computer.commands` and `computer.command.results` names on the channel, diagnostic aliases, or both?
- Does a displayed row combine several messages or split one? Does its text buffer include wrappers or placeholders?
- Does a payload distinguish omitted and null values? Does it normalize field spelling? Are 64-bit numbers encoded as numbers or strings?
- Which events can contain media or refer to prior state? Which require acknowledgements?
- Are custom commands supported at all? A local closed enumeration and a capability declaration are insufficient evidence.

The [validation plan](validation.md) describes the reference evidence needed to answer these questions. For a simulator, preserve separate identifiers for a frame, a local input, a proposed action, and the resulting frame. Avoid coupling physical actuators to any unverified mapping.
