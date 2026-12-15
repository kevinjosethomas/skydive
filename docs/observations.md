# Observation ledger

## Completed capture, 2026-12-14

The initial capture ran from 18:12:33 to 18:42:28 Toronto time. It logged 105 requests, 104 responses and one error. Earlier summaries of 28 and 88 requests were intermediate snapshots. There were 70 request and 101 response JSON shape records, including repeated shapes. These counts refer to filtered traffic, with no claim of complete network coverage.

| Host and path | Method | Count | Outcome | Interpretation |
| --- | --- | ---: | --- | --- |
| chatgpt.com/realtime/sd | POST | 1 | 201 | Session negotiation |
| chatgpt.com/ces/v1/rgstr | POST | 68 | 202 | Likely telemetry |
| chatgpt.com/backend-api/wham/usage | GET | 30 | 29 × 200, one error | Usage, credits and limits |
| chatgpt.com/backend-api/tbo/primary | GET | 2 | 200 | Selected profile and configuration |
| ab.chatgpt.com/v1/initialize | POST | 1 | 200 | Likely feature flag initialization |
| chatgpt.com/robots.txt | HEAD | 3 | 200 | Possible reachability check |

The session request included history, computer capabilities, context, input, task/file state and transport information. It declared a Skydive session, WebRTC, an SDP string and a numeric dcid. The response shape contained a session ID and a WebRTC transport with SDP. No action array appeared in this response. No WebSocket upgrade was recorded.

A local logger retained only selected fields, two sample elements per array, limited nesting and type placeholders for most values. It skipped sensitive fields. The absence of a key is weak evidence. A null, empty array or empty object cannot establish the general field type. No raw application message, media or exact byte representation is preserved in the snapshot.

## Separate local evidence

The first timeline contained 1,429 allowlisted action-ready labels across 11 names. Each also appears in the local command enum. The timeline included independent success and failure labels. A label does not identify a network message, its sender or a completed action. The local collector used a fixed vocabulary, so it cannot discover every command kind.

The later 21:29:52 snapshot showed 93 local ready labels and zero HTTP requests after restarting the proxy at 21:24:02. This is consistent with an existing connection continuing outside capture. It cannot establish which transport carried those actions. No inference about current proxy state follows from either snapshot.

## Public information

OpenAI describes continuous desktop video and audio during voice operation in [Meet Skydive](https://openai.com/index/meet-skydive/). The [system card appendix](https://deploymentsafety.openai.com/gpt-6-1-terra/skydive) identifies GPT-6.1 Terra. A model name in a usage response does not identify the model serving an individual connection.

The [desktop feature guide](https://learn.chatgpt.com/docs/features/skydive) and [app server documentation](https://learn.chatgpt.com/docs/app-server) reviewed on 2026-12-14 did not establish third-party entitlement to a Skydive API, an export contract or support for custom capabilities. Treat the observed endpoints as historical evidence only.

## Second successful negotiation

The restarted trace initially showed no HTTP requests. At 21:40:54 Toronto time it recorded another successful session creation. Through 21:50:06 that run had eight HTTPS requests, eight responses and no WebSocket upgrade. Across the two snapshots this brings the observed count to 113 HTTP requests and two successful negotiations. This is a historical cutoff.

[Two redacted shape summaries](../catalog/negotiations.json) preserve the differences. The comparison collapses array indices and ignores object key order. It found the following changes in the sampled leaf paths and types.

| Request path | 18:13:03 | 21:40:54 |
| --- | --- | --- |
| `transport.instant_connect` | Unseen | Boolean |
| `session.state_snapshot.deferred_tasks.submission_ids` | Empty array | String elements |
| `session.state_snapshot.files[].referenced_item_ids` | Unseen in both sampled files | String elements in one sample, unseen in the other |

Both answer shapes were identical after redaction. Both offered WebRTC with dcid and SDP. The first observation cannot establish a required field list. The second does not reveal the Boolean value, its effect on startup, or why it appeared. The input arrays were sampled at most twice per collection. Differences in values, encoding and message boundaries have not been tested.

The new string element evidence agrees with the static types of HistoryDeferredTasks.submissionIDs and TaskStateFile._referencedItemIDs. The transport flag was absent from the selected model catalog. This is a concrete limitation of reconstructing a protocol from reflected metadata alone. None of these three differences identifies a data channel command.

## Third successful negotiation

At 22:13:19 Toronto time, the existing capture recorded a third HTTP 201 for session setup. Through 22:13:41, the second run contained 41 requests and 41 responses. Across both runs there were 146 requests, 145 responses and one error. The three setup requests were the only negotiations observed. No WebSocket upgrade or data channel message was logged.

The complete **filtered** request trees for the second and third samples compared equal as parsed JSON, including the two sampled elements of each populated collection where available. The third again showed a Boolean `instant_connect`. There was no third distinct request shape. All three answers matched the public Live example under the [same filtering comparison](public-transport.md).

| Second versus third | Objects with at least two retained keys | Objects with changed key order |
| --- | ---: | ---: |
| Request | 15 | 13 |
| Response | 2 | 0 |

**Method.** Pair the stored request and response shapes by local record ID. First compare the trees with array order preserved and object order ignored. Then recursively compare the retained key sequences at corresponding object paths, including array positions. Count each sampled object separately. The local collector reads JSON, filters dictionary entries in iteration order and writes JSON without sorting. [Python's JSON library](https://docs.python.org/3/library/json.html) preserves that order by default. Only the counts and [selected shape summaries](../catalog/negotiations.json) are published. Their formatting is editorial.

**Consequence for parity.** An encoder that always emits the same key order for this filtered structure would fail to reproduce at least one recorded sequence. [JSON objects are unordered](https://www.rfc-editor.org/rfc/rfc8259.html#section-4). The observations cannot tell us whether a service requires any particular order, why the order changed, or whether the underlying unfiltered objects represented the same values. They concern HTTP setup only. They establish no serialization rule for action messages. No raw bytes, SDP values or identifiers were retained in this comparison.

## Fourth and fifth negotiations

Two more HTTP 201 responses at 22:45:04 and 22:51:51 Toronto time on 2026-12-14 matched the previous filtered WebRTC answers. The full retained request trees matched sample three with object order ignored. All five offers included two sampled string elements in `session.computer.command_extensions`. Both the original lengths and the strings themselves are unknown from capture. The [compiled bootstrap](headless.md#desktop-evidence) provides separate evidence for one specific pair. The extra observations supplied no data channel messages.

## Current capture file through 22:52:21

The second local capture file then contained 89 HTTP requests and 89 responses, including the four successful negotiations listed above for this run. No request had a nonempty upgrade field. The per-app capture job was running at the subsequent status check. This is not evidence of continuous coverage. Combined with the earlier completed capture the counts are 194 requests, 193 responses and one error. No new application buffers were available in either filtered record.
