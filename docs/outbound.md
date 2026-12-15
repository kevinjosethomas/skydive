# Outbound text and command results

**2026-12-14 · [macOS build 26.1213.1002518](connection-log.md).** Static analysis links two event constructors to a shared JSON writer and a WebRTC **text** send on one connection path. This is a stronger claim than string presence. It still needs an independent Skydive recording to establish which path ran, the exact bytes and the peer's response.

## Evidence

The installed executable hash matched the pinned image. Review used the file on disk. No running process was modified or instrumented.

| Stage | Static observation | Limit |
| --- | --- | --- |
| Typed input | A dictionary is initialized with `text` and `source`. The latter gets `typed`. A conditional branch inserts or removes `submission_id`. The event name is `input.text.append`. | The branch does not establish submission ID lifetime or how voice turns are associated. |
| Command feedback | The `computer.command.results` path constructs a `results` array with one dictionary containing string `command_id` and `status` fields. | A single item here gives no general batch size. |
| Conditional fields | A comparison with `succeeded` and a presence check guard a UInt to Double conversion, division by 1,000,000 and insertion of `timestamp`. A string `code` and an `output` branch occur separately. The outer dictionary has a conditional `held_modifiers` branch. | The clock, units, status vocabulary, code policy and output representation remain open. Omit speculative values. |
| Common envelope | Each caller constructs a fresh Foundation UUID string. The common writer inserts the event name as `type` and that string as `event_id` on the same dictionary. | Neither ID replaces `command_id` or `submission_id`. |
| Encoding | The writer bridges to NSDictionary, calls NSJSONSerialization with zero writing options, bridges the result to Data and passes it to a stored callback. | Unsorted dictionary order can change. HTTP request ordering is separate evidence. |
| Framing | A connection initializer stores a callback in the slot read by the writer. Following that callback through the peer's dispatch shows the same data bridged to NSData, passed to an LKRTCDataBuffer initializer with the binary flag false and then sent. The adjacent callback uses true. | This ties the two identified constructors to text in this configuration. It cannot settle other outbound paths, inbound kinds, channel settings or the remote decoder. |

## Python interface

Use the [headless client](headless.md) with a peer you control or an independently authorized adapter. Both sends are explicit. No results are fabricated when an action is received.

```python
async def one_step(client, simulator):
    event_id = client.send_text("Take one step")
    async for event in client.events():
        if event.action is None:
            continue
        # This example assumes a synchronous, single-step simulator.
        simulator.step(event.action)
        result_id = client.send_result(event.update.command_id, "succeeded")
        return event_id, result_id
```

For longer operations, observe cancellation in parallel and stop the simulator when necessary. Only a projected action delivered to the caller can receive one result. Cancellation invalidates pending results. A local queue rejection leaves the result available for a retry. The SDK rejects messages above 64 KiB or sends that would put the channel above 1 MiB buffered. The returned ID means the channel queued a message. It says nothing about acceptance, execution or a reply. All these limits and state checks are local choices.

The optional timestamp argument is the **already converted** numeric value. Avoid supplying it without a known clock. The SDK exposes the status as a string because the complete vocabulary is unresolved. The sender does not yet emit output or modifier state. The two methods have no hardcoded destination.

## Cross-check against Foundation

After [installing the wheel](headless.md#validation), run the following on macOS with Swift available.

```sh
.venv-webrtc/bin/python tests/compare_foundation.py
.venv-webrtc/bin/python tests/webrtc_integration.py -v
```

The [Swift fixture](../tests/foundation_events.swift) independently constructs synthetic dictionaries with fixed IDs. Its values come from the same hypotheses as the Python implementation. It checks Foundation behavior only. It cannot verify Skydive field selection.

One typed event covers Unicode, slash, quotes, backslash, newline and tab. Nineteen result events cover precision, integral doubles, signed zero and exponent notation. For example, Foundation wrote the Double 0.1 as `0.10000000000000001`. The [encoder](../src/skydive/outbound.py) uses 17 significant digits and escapes forward slashes. All 20 cases agreed in decoded values and exact numeric tokens. Re-encoding in Foundation's observed key order matched the 20 reference byte sequences. The original encodings matched byte-for-byte on one case in a source run and three in the installed-wheel run. The number varies with object ordering. No claim covers all strings, numbers or Foundation versions.

A separate controlled peer received the typed event as text, returned a movement proposal, and received a result as text with the matching command ID and its own event ID. Tests also cover duplicate, late and cancelled feedback. No independent authorized Skydive application buffers or backend result acknowledgments were available.
