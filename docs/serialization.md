# Serialization evidence by layer

**Best-supported conclusion.** A Skydive v1 inbound path appears to decode JSON into typed Swift events. The transceiver also has a byte-oriented diagnostics path. No evidence identifies the raw view as a lossless copy of either direction. An equivalent client would need both outbound and inbound contracts.

A later [outbound analysis](outbound.md) links two constructors to a JSON writer and text send on one connection path.

A [subsequent selector and decoder analysis](inbound-decoder.md) resolves the key spellings and traces the inbound command batch. The comparisons below use only local Swift identifiers.

## Independent check on the types

For the [same pinned image](connection-log.md), the second pass compared the Swift protocol conformance records with the associated-type descriptors. Selected Swift protocol identities were checked with the Xcode demangler. The resulting [matrix](../catalog/coding.json) is limited to 53 fully qualified transceiver types previously listed in the [catalog](../catalog/types.json). It excludes unqualified private types and unrelated modules.

Of those 53 types, 35 had a Decodable match and 24 had an Encodable match. Seventeen had both. Four key enums conformed to CodingKey. Fourteen RawRepresentable matches had an associated String raw type. A positive match is evidence of a capability. An absent match could reflect the selection, compiler, another module or a separate custom path. Neither proves which branch ran.

| Type or group | Positive evidence | Meaning for interoperability |
| --- | --- | --- |
| SkydiveAppBootstrap | Encodable and TransceiverBootstrap | Can produce a representation. Its local structure differs from the observed request nesting. |
| Answer, Answer.Session, Answer.Transport | Decodable | Consistent with the observed session answer. |
| SkydiveAppEvent, Update, Command | Decodable | Strong candidates for a receive path. A symmetric outbound schema cannot be derived by reversing the fields. |
| Update.Operation | Decodable, String raw type | The four case identifiers are known. Raw spellings remain unconfirmed. |
| Command.Kind | String raw type | Distinct from Command itself. No direct Decodable match in this pass. |
| HistoryAttachmentChunk and TaskStateSnapshot | Both Encodable and Decodable | Shared representations are plausible. The same evidence is also consistent with local persistence. |
| HistoryEvent, TelemetryReport, TelemetryRecord, TransceiverClientError | Encodable | Candidates for producing messages. The scheduling, wrapper and destination require verification. |
| TransceiverPeer.AppLogEvent and TransceiverPeer.Event | No selected matches | Both are capable of holding Data. A separate rendering or parsing step could exist. |

Swift supports manual transformations between a stored instance and its encoded representation. A declared String raw type does not expose the associated string values. See [Apple's custom encoding guide](https://developer.apple.com/documentation/foundation/encoding-and-decoding-custom-types) and [Swift's serialization design](https://github.com/swiftlang/swift-evolution/blob/main/proposals/0166-swift-archival-serialization.md).

## The strongest counterexample to a naive schema

Run `python3 tools/compare_keys.py` from the repository root. The comparison uses exact, case-sensitive **local identifiers**.

| Model | Stored fields | Key cases | Shared names |
| --- | ---: | ---: | ---: |
| Style | 5 | 5 | 5 |
| Command | 4 | 31 | 0 |
| Update | 9 | 8 | 6 |
| SkydiveAppEvent | Associated-value enum | 25 | Not comparable |

For Command, none of body, kind, ink or waitTimestamp is a case name in Command.Keys. For Update, beginsTyping, inkPreview and points occur only in storage, while field and commandType occur only in the key enum. This supports a transformation between at least two representations. The evidence does not establish which keys apply to each command. The candidate literal `command_type` and the Swift case `commandType` illustrate why automatic key conversion is a hypothesis. Code can also set explicit raw values.

There is a separate key mismatch even in observed HTTP setup. The capture held `session.computer.keyboard.symbolic_hotkeys` as an array of sampled strings. The bootstrap type stores `symbolicHotKeys` as a Bool. That local setting alone cannot reproduce the list. A successful round trip of an invented JSON instance would only test our own assumptions.

## What to ask for in a supported sample

| Question | Smallest useful evidence |
| --- | --- |
| Does raw mode preserve bytes? | An independently labeled send or receive buffer, matching exported entry, direction, version, and event boundary from a synthetic test. Compare lengths and digests before parsing. |
| What is a batch? | Two updates for the same command, a separate command in one batch, then a second batch with a known sequence relationship. |
| How is incremental input represented? | Matched non-sensitive typed text, edit and cancellation examples, including an interrupted action and acknowledgement. |
| What survives presentation? | A reference with empty, omitted and null fields, split Unicode text, timestamps and a large integer. Compare semantics and bytes separately. |
| Is a simulator an accepted client? | A documented developer entry point and an explicitly supported input and action capability negotiation test. |

## Decision for a future client

Keep transport bytes, decoded updates, executable local commands and log rows as separate concepts. A presentation row can be a partial view. Several updates can refer to one action. A replay must never infer intent to execute from a preview, an unknown type, or a log entry. Until the provider supplies a supported interface and reference evidence, any compatibility claim should be limited to offline data models.

No first-party export was opened. A presence-only check found no existing top-level log evidence in the standard Skydive log, cache and movie locations checked on this Mac. User task storage was excluded. Recording destinations can vary, and this result says nothing about other locations. The review did not enable settings, record sessions or change the application.
