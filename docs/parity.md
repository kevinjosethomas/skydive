# Measuring parity with the desktop client

**Reference** · Skydive for macOS, build 26.1213.1002518. Compare against the same version and task conditions. No live application message pair is available. The following is an acceptance plan, with no claimed percentage of compatibility.

| Check | Reference evidence today | What would count as a pass |
| --- | --- | --- |
| Session initialization | Five filtered shapes, three saved requests and one [offline parsed response](media-negotiation.md#saved-desktop-offers-and-answer) | A supported client accepts both variants, including missing fields, and can establish and close an approved test session. |
| Media negotiation | [Static settings, native negotiation and local video delivery](media-negotiation.md) | Resolve the four remaining offer differences or verify their compatibility, then confirm media delivery with an authorized service session. |
| Message serialization | [Static decoder and partial inbound schema](inbound-decoder.md) | Independent, direction-labeled application buffers for the same synthetic run. Match message boundaries, order, text or binary kind and bytes. Report any known representation changes separately. |
| Actions | 11 observed ready labels, 33 local kinds | Match per-action inputs and resulting simulator state. Test every supported kind. Leave uncovered kinds explicitly unverified. |
| Streaming | Four operation names and batch-related type evidence | Compare begin, partial updates, completion, interruption and repeated updates against reference traces. Check for duplicate execution and stale actions. |
| Task continuity | State revision and history metadata | Compare before and after a supported reconnect. Verify task order, pending commands and state revisions. |
| Timing | Names of timing stages only | Compare setup, first response and first visible action p50/p95 on matched trials with failures and timeouts reported. Agree tolerances before measuring. |
| Control and review | Desktop UI and public product descriptions | Interruptions take effect, review decisions are honored and no cancelled action reaches the simulator. |

## Current verification boundary

The installed Python wheel has exercised both directions on a controlled peer with [the inferred channel configuration](headless.md#desktop-evidence), including typed input, an [input receipt](outbound.md#input-receipts), commands, simulator results, cancellation and closure. The Foundation check compares one JSON implementation with another on synthetic objects. The proxy retained five HTTP offer and answer shapes. None of these checks produced an independent Skydive application message.

A real-service test needs an authorization path scoped to this client. Using the desktop app does not supply the SDK with independent authentication. No such signaling adapter is installed in this project. No backend call was made by the SDK in these tests. The two remaining evidence sources serve different purposes.

- An authorized test session would establish whether a standalone offer is accepted and whether the service supports caller-defined actions. A successful SDP exchange alone leaves action support unverified.
- An original direction-labeled synthetic exchange from an approved export or test peer would establish message boundaries and kinds for comparison. It cannot grant service access.

A client that successfully encodes one example has demonstrated a single example. A client that drives the same simple scene through desktop input has demonstrated behavior. Neither result establishes complete protocol support.

## Comparing application buffers

The [offline comparator](../tools/compare_messages.py) uses two independently supplied sets of local samples. It has no network dependency and does not connect to Skydive. Use invented test data or a supported export of a synthetic task. Keep originals outside the repository. The earlier proxy JSONL contains filtered schemas and cannot serve as an exact reference.

Use two distinct folders, each with one file per **known** message boundary. Use the client perspective on both sides. For example:

```text
000001.sent.bin
000002.received.bin
000003.received.bin
```

Run `python3 tools/compare_messages.py /path/to/reference /path/to/candidate`. The default returns 0 for matching ordered bytes and directions with no known kind conflict, 1 for a difference and 2 for invalid inputs. Input directories must be nonempty and numbered consecutively from 1. The tool compares all bytes, including trailing newlines. It never strips a wrapper, sorts the events, merges partial frames or rewrites dynamic identifiers.

For positions with different bytes or direction, the report includes length, direction and byte comparisons. It separately compares UTF-8 JSON values with decimal numbers, preserving array order, nulls and Boolean types. Duplicate object keys, invalid UTF-8, nonfinite values and unsupported encodings leave the semantic comparison unscored. Output contains no message bodies, field names or sample identifiers. It does expose lengths, ordering and counts.

A match across two copies of one display is not independent evidence. A copied UI string may have undergone formatting, truncation or newline conversion. If only displayed text is available, label the result **display equivalence**. For messages with dynamic IDs and timestamps, a faithful byte test needs the same original message or a controlled fixture. Independently timed sessions can differ even in [retained JSON key order](observations.md#third-successful-negotiation). Compare a fixed message for byte fidelity. Across sessions, compare structure and behavior independently of byte equality.

### Text and binary messages

[WebRTC data channels](https://www.rfc-editor.org/rfc/rfc8831.html#section-6.6) distinguish strings from binary messages, including empty ones. An application can send the same UTF-8 bytes either way. A file containing valid JSON cannot tell us which happened. A Swift Data value could also have been converted from text.

When the original message kind is independently known on each side, label each file accordingly. Keep the plain `.bin` suffix when the evidence does not establish a kind.

```text
000001.sent.text.bin
000002.received.binary.bin
000003.received.text.bin
```

Run `python3 tools/compare_messages.py --require-kind /path/to/reference /path/to/candidate` for a parity check. The strict comparison uses the following rules.

| Exit | Interpretation |
| ---: | --- |
| 0 | Every ordered message has matching direction, bytes and known kind. |
| 1 | A difference exists, including any known kind conflict. This takes precedence over missing kind evidence elsewhere. |
| 2 | Invalid input. Text requires valid UTF-8. Binary may contain arbitrary bytes. |
| 3 | All comparable properties match, but at least one pair lacks kind information. |

The legacy `exact_ordered_match` field covers bytes, direction and order. It can be true even if `exact_typed_match` is false. The latter is null for an inconclusive result. `unscored_kind_positions` lists aligned pairs with missing information. Neither comparison validates provenance, channel identity, transport configuration or behavior. Only assign a kind from a reference that preserves it. Never add it just to pass the strict check.

### Current verification

The synthetic suite tests key ordering, numeric spelling, Unicode escapes, direction, frame splits, repeated events, omission versus null, large numbers, invalid or ambiguous JSON, exact newlines, and output privacy. It does not validate a Skydive encoder, decoder, session, or action executor.
