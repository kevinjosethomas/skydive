# Headless Python transport

This package accepts video and audio from Python, sends them over WebRTC, and returns typed action proposals. The caller supplies an authenticated signaling adapter for the target peer. The included adapter connects to a **controlled local test peer**. A service adapter for Skydive remains unavailable. There is no implicit network destination, credential lookup, desktop interaction, device capture or action executor.

## Use the client

```python
from enum import StrEnum
from skydive import ActionSpace, AudioInput, Client, VideoInput

class Direction(StrEnum):
    LEFT = "left"
    RIGHT = "right"

async def decide(signal, video_frames, pcm_chunks):
    actions = ActionSpace({"computer.text": lambda cmd: Direction(cmd["text"])})
    async with Client(signal, actions,
                      video=VideoInput(video_frames, fps=20),
                      audio=AudioInput(pcm_chunks, sample_rate=48000)) as client:
        async for direction in client.actions():
            return direction
```

For a runnable example see [media_roundtrip.py](../examples/media_roundtrip.py). Here a restricted text vocabulary maps to an enum. This gives callers a local action space. It cannot change the remote model's vocabulary. Validate all arguments inside pure parsers and keep any resulting state changes confined to the simulator.

| Part | Contract |
| --- | --- |
| Video | Supply an async iterable of fresh PyAV VideoFrame objects. The wrapper assigns a 90 kHz presentation clock. Use an existing aiortc video track directly for custom timing. |
| Audio | Supply an async iterable of mono signed 16-bit little-endian PCM chunks, 20 ms each. Supported rates are 8, 16, 24 and 48 kHz. Existing aiortc audio tracks also work. |
| Flow control | Each sender pulls one frame at a time. Upstream queues belong to the application. Source exhaustion ends that sender. An unexpected source error aborts the session. |
| Signaling | An async callable receives an Offer containing SDP, local channel settings and any requested action names. Return an Answer with remote SDP. Keep provider authentication, authorization, session configuration and provider-side teardown in the adapter. |
| Action negotiation | With `require_native_actions=True`, the caller requests every registered name. The adapter must explicitly confirm all of them in `Answer.accepted_actions` before the client applies the SDP answer. These fields are an SDK interface and have no established equivalent in the Skydive request. |
| Events | Consume one of `client.events()` or `client.actions()` at a time. Events preserve sequence, update metadata, monotonic receive time, text versus binary kind and any mapped action. Only a ready update with a complete, registered command can produce an action. |
| Sending | [Typed input and result messages](outbound.md) are optional. Use `client.send_text(text)` and `client.send_result(command_id, status)` explicitly. For an [input receipt](outbound.md#input-receipts), use `await client.send_text_and_wait(text)` in place of `send_text`. |
| Interruption | Cancellation suppresses undelivered actions with the same command ID. Use `wait_cancelled(command_id)` to watch an already delivered proposal while consuming events. The caller owns rollback. Leaving the context closes the connection and all supplied tracks. |
| Diagnostics | `await client.stats()` returns aiortc statistics. Channel open, session creation and local connection completion have distinct timestamps. No timestamp measures model computation. SDP, command arguments and source frames may contain sensitive data. Keep them local. |

The [aiortc peer API](https://aiortc.readthedocs.io/en/latest/api.html) handles ICE, DTLS, SRTP and SCTP. The client defaults to no external ICE servers. A supplied RTCConfiguration can override that. Only exchange SDP with trusted peers. By default, both peers must create an ordered, negotiated channel with ID 0 and the empty label. Set `channel_id=None, channel_label="events"` for the previous in-band behavior. An adapter must preserve zero as a valid ID. Use `offer.channel_id is not None` when testing for its presence.

The default [media profile](media-negotiation.md) offers Opus audio and H.264 video on bidirectional transceivers with maximum bundling. Return media is consumed without playback. Import `MediaProfile` from `skydive` and pass `media_profile=MediaProfile.SEND_ONLY` to retain the general send-only profile. A supplied RTCConfiguration also overrides the bundle policy.

The setup timeout defaults to 15 seconds. Use an outer asyncio timeout for decision deadlines. The optional `wait_for_session=True` gate additionally waits for a parsed session creation event and rejects early batches. With this gate enabled, the client also defers reads from both media sources until the channel opens and the announcement arrives. Without a gate, media can start as soon as WebRTC connects.

## JSON session negotiation

`SessionSignaler` converts an offer into a JSON request and checks the HTTP status and JSON response. It implements the common [filtered transport structure](../catalog/negotiations.json). The caller supplies the provider's session settings and an independently authorized exchange. Only an exchange can establish that its peer is trusted.

```python
from skydive import SessionSignaler

signal = SessionSignaler(exchange, session_settings)
```

The async `exchange` function accepts request bytes and returns a pair of HTTP status and response bytes. It owns the destination, TLS verification, authentication, response size limits during download and provider cleanup. Keep credentials outside session settings. The SDK has no implicit destination and does not read tokens. See the [loopback HTTPS test](../tests/https_signaling.py) for a complete exchange with an ephemeral local test issuer.

- The offer preserves channel zero. In-band mode omits `dcid`. The optional `instant_connect` flag is absent unless supplied. Explicit false stays false. The [three independently supplied offer bodies](media-negotiation.md#saved-desktop-offers-and-answer) show integer zero in all three and true or absent for the optional flag.
- Status 201 requires a nonempty session ID and a WebRTC SDP answer. Other statuses raise `SignalingError` with the status and no response body. The adapter never retries. It checks a 1 MiB size limit and rejects duplicate keys and nonfinite numbers.
- Returning an `Answer` with a session ID automatically enables the gate. The ID must exactly match the subsequent `session.created` ID. A mismatch or timeout ends the session before reading audio or video. ICE, SDP and channel setup still occur. The check correlates two messages. It cannot authenticate the peer on its own.
- The matching rule is an SDK policy. No independent pair from Skydive verifies whether those IDs agree, or whether the service expects media before announcing the session. A custom adapter returning an answer without an ID retains the previous default behavior.
- `SessionSignaler` refuses native action negotiation before making a request. The observed structure has no established way to confirm arbitrary action names. Local action projections work as usual.

The decoder accepts JSON text or UTF-8 bytes. It ignores unknown event types, exposes unknown command names to event consumers without projecting actions, and rejects malformed batches. It never treats a preview or a text delta as an executable command. The client requires increasing batch numbers, allows gaps, and fails closed on duplicate ready IDs, parser failure or overflow. Default limits are 128 queued updates, 1 MiB per message and 65,536 ready plus cancelled IDs combined. These are local policies. The service's ordering, retransmission and recovery rules remain unverified.

## Typed movement and interruption

```python
from skydive import ActionSpace, Move, Scroll

space: ActionSpace[Move | Scroll] = ActionSpace({
    "computer.move": Move.parse,
    "computer.scroll": Scroll.parse,
})
```

Pass this space to Client. The parsers return axis modes and integers as [inferred from the decoder](inbound-decoder.md#movement-and-scroll). Interpret them in the caller's simulation. Validate units and bounds there before applying anything.

Use `client.events()` to retain the command ID. After receiving an action, a separate task can await `client.wait_cancelled(event.update.command_id)`. The wait completes on a matching cancellation, even if it has already arrived. It leaves the event available to the reader. A missing ready ID raises ValueError unless cancellation is already known. Shutdown without a matching cancellation raises ConnectionError. Cancel the waiting task when simulation work finishes. No callback can undo work already performed. These are SDK behaviors tested with synthetic messages. The desktop's behavior after delivery is unknown.

## Session termination

The default decoder recognizes three session lifecycle messages. The following reactions are SDK policy. The service's recovery and retry rules remain unknown.

| Message | Effect |
| --- | --- |
| `session.created` | Expose the session ID, optional state revision, history presence and optional window index on `client.session`. |
| `session.closed` | Retain the reason and presence of frame totals on `client.session_closed`. Client and server closure end iteration. Expiration or protocol failure raises ConnectionError. Closure during setup always fails setup. |
| `error` | Raise RemoteError, a ProtocolError subclass. Its `code`, `message`, `client_event_id` and `error_type` attributes are peer input. The default exception text omits those values. |

A close or error wakes pending readers, drops queued proposals and ends transmission. The caller must stop any running simulator task. A close does not count as a command cancellation. A transport disconnect without a close message leaves `session_closed` unset. The decoder checks known close reason strings and rejects malformed error fields. It retains only presence for history and token totals, without validating their internal structure.

## Desktop evidence

Read-only analysis of [build 26.1213.1002518](connection-log.md) identified these relationships.

- **Data channel.** In one peer construction path, the LKRTCDataChannelConfiguration initializer is followed by calls to set negotiation true and the channel ID to zero. The label bridged to NSString has the same representation as an empty Swift String in a local toolchain check. In a separate transport dictionary the `webrtc` value appears alongside `dcid` stored as a Swift Int zero and an SDP string. The initial proxy summaries preserved only the field type. Three later saved request bodies confirm the default ID. The analysis did not establish that every connection uses this path. Ordered reliable delivery remains an SDK choice.
- **Session creation.** The event decoder compares the type with `session.created`, opens the nested `session` container and reads a string `id`, optional integer `state_revision` and optional HistorySession under `history`. The next optional integer read selects `window_index` in the same nested container. The SDK retains presence only for history. The evidence supports a decoder path. It does not prove that this is the first event on the channel.
- **Closure.** A comparison reuses the `session.` prefix from creation with the suffix `closed`. The branch reads a required CloseReason under `reason` and an optional FrameTokenTotals under `frame_token_totals`. The four selector results in reflected case order are `client_closed`, `expired`, `protocol_error` and `server_closed`.
- **Peer error.** The top-level `error` discriminator selects a nested `error` container. Inside it the decoder reads an optional string `client_event_id`, required strings `code` and `message`, and an optional string `type`. This last value is distinct from the outer event discriminator.
- **Command extensions.** One bootstrap construction path pairs `command_extensions` with a static array of two Swift strings, `confirm` and `hangup`. The metadata for the value resolves to an array of strings. In all [five redacted offers](../catalog/negotiations.json) the corresponding field had two sampled string elements. The logger caps samples at two. The three later request bodies confirm the two names. Support for arbitrary new verbs remains unverified. The [nested command decoder](inbound-decoder.md) separately checks a fixed set of 33 command kinds.

No provider authentication flow for this client, signed test entitlement, original Skydive action messages or custom-action negotiation contract was verified. The observed HTTP response shape alone does not provide those. There is no fallback to another provider.

## Validation

Use Python 3.11 or newer. These commands build the wheel and test it without the source tree on the Python module path.

```sh
uv build --wheel --out-dir dist/headless
uv venv --python 3.13 .venv-webrtc
uv pip install --python .venv-webrtc/bin/python dist/headless/*.whl numpy jsonschema 'aiohttp>=3.12,<4' 'cryptography>=44'
.venv-webrtc/bin/python -m unittest discover -s tests
.venv-webrtc/bin/python tests/webrtc_integration.py -v
.venv-webrtc/bin/python tests/https_signaling.py -v
.venv-webrtc/bin/python examples/media_roundtrip.py
```

The opt-in integration suite opens two local WebRTC peers. One test creates a negotiated channel with ID 0 and an empty label at the remote peer **before** reading the offer. The peer sends a synthetic session event, receives audio and video frames and reads the client's text input. No additional in-band channel opens. Since labels on negotiated channels are set locally, the test checks the offered label separately. The media matrix also exercises an alternate negotiated ID and in-band negotiation. It checks transport statistics, decoded signal content, both channel negotiation modes, both message kinds, custom action acknowledgment, malformed-event shutdown, the optional session gate and cancellation after delivery. The interruption test sends a mixed-mode move, cancels an unrelated ID, delivers a scroll and cancels the original move. Only the last update releases the waiting task. Additional tests cover expiry before the session gate, a waiting reader receiving a closure or an error, and cleanup of media sources. A peer that never accepts the client's requested action names is covered separately by a unit test.

| Bright half | Input tone | Detected peak | Returned direction |
| --- | ---: | ---: | --- |
| Right | 440 Hz | 450 Hz | Right |
| Left | 440 Hz | 450 Hz | Left |
| Right | 880 Hz | 900 Hz | Left |
| Left | 880 Hz | 900 Hz | Right |

These are local results on Apple silicon with Python 3.13, aiortc 1.17.2 and PyAV 19.1.0. The 20 ms analysis window gives a 50 Hz frequency bin. The remote peer decoded the expected image contrast and audio in all four cases. The heading test uses an invented command implemented by the controlled peer. None of these results verifies Skydive backend access or desktop parity.
