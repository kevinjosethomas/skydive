# Skydive Python Client

Headless Python client for Skydive sessions over WebRTC. It sends caller-supplied video and optional audio, validates returned commands, and exposes typed action proposals. It does not move the real cursor, capture the screen, read credentials, or execute OS actions.

## Install

```sh
uv venv --python 3.13 .venv
uv pip install --python .venv/bin/python -e '.[test]'
```

## Typed session

```python
import asyncio
from skydive import SkydiveSession, VideoInput, computer_actions

async def run(signal, frames):
    client = SkydiveSession(
        signal,
        computer_actions(),
        video=VideoInput(frames, fps=20),
        instruction="Click the red square.",
    )
    async with client:
        async for event in client.events():
            if event.action is not None:
                print(event.action.kind)
                client.send_result(event.update.command_id, "succeeded")

asyncio.run(run(signal, frames))
```

`signal` is an async callable from `Offer` to `Answer`. It owns authentication, HTTP transport, session configuration, and provider teardown. `Answer.session_id` must match the same peer session.

## Configuration

- `action_space`: any `ActionSpace[T]`. Use `computer_actions()` for the built-in proposal parser or supply a restricted simulator-specific space.
- `video`: a raw PyAV frame track such as `VideoInput(frames, fps=20)`.
- `audio`: optional Opus-compatible track for voice mode. Use exactly one of `audio` or `instruction`.
- `instruction`: initial typed instruction.
- `configuration`: optional `RTCConfiguration`.
- `queue_limit`, `timeout`: local queue and deadline controls.

Use fresh `VideoFrame` objects at up to 30 fps with even dimensions. The caller keeps credentials outside the session and supplies the signaling adapter.

## Voice session

```python
client = SkydiveSession(
    signal,
    computer_actions(),
    video=VideoInput(frames, fps=20),
    audio=AudioInput(pcm_chunks),
)
```

## Actions and results

`client.events()` yields session, command, memory, telemetry, and error events. `event.action` is set only when a ready command references a recent frame and maps through the configured action space. Validate the action against your simulator, then report the actual outcome:

```python
client.send_result(event.update.command_id, "succeeded")  # or failed / skipped
```

A result receipt is correlated by its own event ID and cannot satisfy an input receipt.

## Tests

```sh
.venv/bin/python -m unittest discover -s tests -p 'test_*.py'
.venv/bin/python tests/session_integration.py -v
```

The tests use local fixtures and do not contact a live service. A live session requires your authenticated signaling adapter.
