# Skydive Python Client

Headless Python client for Skydive sessions over WebRTC. It sends caller-supplied video and optional audio, validates returned commands, and exposes typed action proposals. It does not move the real cursor, capture the screen, read credentials, or execute OS actions.

## How Skydive works

One HTTP exchange sets up the session. WebRTC then carries the media streams and an ordered data channel for JSON events.

![The Python client negotiates a session with the ChatGPT API, streams media to Skydive over WebRTC, receives commands and reports action results.](assets/how-skydive-works.png)

The diagram shows typed startup. Voice sessions skip `input.text.append` and its receipt, then stream audio and video after `session.created`. Your app decides which proposed actions to execute and reports the outcome of each one.

See the [API reference](docs/API.md) for HTTP endpoints, WebRTC event schemas, command examples and receipt handling.

## Install

Install the distribution in a uv project and import it as `skydive`.

```sh
uv add openai-skydive
```

For local development from this checkout:

```sh
uv venv --python 3.13 .venv
uv pip install --python .venv/bin/python -e '.[test]'
```

## Remap controls

A prompt can teach the model what each control means. Describe the bindings in `instruction=` and map the same inputs to your own actions with `ActionSpace`. The client sends this as typed input. Support for a separate system prompt is unverified.

See the [action schemas](docs/API.md#action-schemas) for all 33 known command names and their available fields.

## Play Snake

**The default player is a local pathfinding bot.** Only `--signal` connects the game to an external adapter.

Run from the repository root with [uv](https://docs.astral.sh/uv/). The script installs its own dependencies, including the published client.

```sh
uv run examples/snake.py
```

The [Snake client](examples/snake.py) streams only its Pygame board at 20 fps. A [local WebRTC peer](examples/snake_peer.py) finds the head and fruit in decoded H.264 frames, plans a path and sends frame-stamped `computer.press` commands. The client maps those commands to `Turn` values and reports whether each turn was accepted. The default player needs no credentials or external inference.

| Mode | Command |
| --- | --- |
| Local bot with custom Snake commands | `uv run examples/snake.py --actions snake` |
| Arrow keys or WASD | `uv run examples/snake.py --human` |
| Repeatable terminal demo | `uv run examples/snake.py --headless --steps 30 --seed 42` |
| Remapped keys with an external adapter | `uv run examples/snake.py --signal my_adapter:signal --actions oiup --speed 1 --trace` |
| Your own authenticated adapter | `uv run examples/snake.py --signal my_adapter:signal --speed 1` |

By default the peer sends `{"type":"computer.press","key":"up"}`. With `--actions snake` it sends `{"type":"snake.turn","direction":"up"}`. Both map to the same four turns. This changes the nested command inside `computer.commands`. With an external adapter the flag changes the instruction and local parser only. The remote service must already support the custom command.

For the adapter mode, put `my_adapter.py` beside the example and supply an async `signal(offer)` returning an `Answer` with a session ID. This sends the game frames and instruction to your configured peer. The snake moves right automatically once connected. The game clock advances it even without input. Only perpendicular turns change its heading. Press Esc to exit.

Use `--trace` to compare received command batches with mapped, unmapped and stale actions. A mapped key can still be ignored if it repeats or reverses the heading, or if another turn is already queued. External sessions can reach the wall before the first turn.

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
                client.send_result(event.update.command_id, "skipped")  # Observe only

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

`client.events()` yields command updates. The session handles receipts internally, ignores memory and frame telemetry payloads, and raises `RemoteError` for peer errors. `event.action` is set only when a ready command references a recent frame and maps through the configured action space. Validate the action against your simulator, then report the actual outcome:

```python
client.send_result(event.update.command_id, "succeeded")  # or failed / skipped
```

A result receipt is correlated by its own event ID and cannot satisfy an input receipt.

## Tests

```sh
.venv/bin/python -m unittest discover -s tests -p 'test_*.py'
.venv/bin/python tests/session_integration.py -v
uv run --no-project --with . --with pygame-ce --with numpy python tests/snake_integration.py -v
```

The tests use local fixtures and do not contact a live service. A live session requires your authenticated signaling adapter.
