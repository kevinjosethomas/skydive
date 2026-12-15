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
| Interruption | Cancellation suppresses undelivered actions with the same command ID. Read events to handle cancellation after delivery. The caller owns rollback. Leaving the context closes the connection and all supplied tracks. |
| Diagnostics | `await client.stats()` returns aiortc statistics. Channel open, session creation and local connection completion have distinct timestamps. No timestamp measures model computation. SDP, command arguments and source frames may contain sensitive data. Keep them local. |

The [aiortc peer API](https://aiortc.readthedocs.io/en/latest/api.html) handles ICE, DTLS, SRTP and SCTP. The client defaults to no external ICE servers. A supplied RTCConfiguration can override that. Only exchange SDP with trusted peers. The default ordered channel uses in-band negotiation. Passing a channel ID selects an agreed out-of-band channel. The default label and channel settings are local choices.

The setup timeout defaults to 15 seconds. Use an outer asyncio timeout for decision deadlines. The optional `wait_for_session=True` gate additionally waits for a parsed session creation event and rejects early batches. Media transmission can start when WebRTC connects, before that event arrives.

The decoder accepts JSON text or UTF-8 bytes. It ignores unknown event types, exposes unknown command names to event consumers without projecting actions, and rejects malformed batches. It never treats a preview or a text delta as an executable command. The client requires increasing batch numbers, allows gaps, and fails closed on duplicate ready IDs, parser failure or overflow. Default limits are 128 queued updates, 1 MiB per message and 65,536 ready plus cancelled IDs combined. These are local policies. The service's ordering, retransmission and recovery rules remain unverified.

## Desktop evidence

Read-only analysis of [build 26.1213.1002518](connection-log.md) found two additional relationships.

- **Session creation.** The event decoder compares the type with `session.created`, opens the nested `session` container and reads a string `id`, optional integer `state_revision` and optional HistorySession under `history`. The SDK retains presence only for history. The evidence supports a decoder path. It does not prove that this is the first event on the channel.
- **Command extensions.** One bootstrap construction path pairs `command_extensions` with a static array of two Swift strings, `confirm` and `hangup`. The metadata for the value resolves to an array of strings. In all [five redacted offers](../catalog/negotiations.json) the corresponding field had two sampled string elements. The logger caps samples at two. The traces cannot verify the actual values, full length or support for arbitrary new verbs. The [nested command decoder](inbound-decoder.md) separately checks a fixed set of 33 command kinds.

No provider authentication flow for this client, signed test entitlement, original Skydive action messages or custom-action negotiation contract was verified. The observed HTTP response shape alone does not provide those. There is no fallback to another provider.

## Validation

Use Python 3.11 or newer. These commands build the wheel and test it without the source tree on the Python module path.

```sh
uv build --wheel --out-dir dist/headless
uv venv --python 3.13 .venv-webrtc
uv pip install --python .venv-webrtc/bin/python dist/headless/*.whl numpy jsonschema
.venv-webrtc/bin/python -m unittest discover -s tests
.venv-webrtc/bin/python tests/webrtc_integration.py -v
.venv-webrtc/bin/python examples/media_roundtrip.py
```

The opt-in integration suite opens two local WebRTC peers. It checks transport statistics, decoded signal content, both channel negotiation modes, both message kinds, custom action acknowledgment, malformed-event shutdown and the optional session gate. A peer that never accepts the client's requested action names is covered separately by a unit test.

| Bright half | Input tone | Detected peak | Returned direction |
| --- | ---: | ---: | --- |
| Right | 440 Hz | 450 Hz | Right |
| Left | 440 Hz | 450 Hz | Left |
| Right | 880 Hz | 900 Hz | Left |
| Left | 880 Hz | 900 Hz | Right |

These are local results on Apple silicon with Python 3.13, aiortc 1.17.2 and PyAV 19.1.0. The 20 ms analysis window gives a 50 Hz frequency bin. The encoder reported an unused libvpx partitions option. The remote peer decoded the expected image contrast and audio in all four cases. The heading test uses an invented command implemented by the controlled peer. None of these results verifies Skydive backend access or desktop parity.
