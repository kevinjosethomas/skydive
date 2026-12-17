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

## Live examples

Both examples require an authenticated Skydive signaling adapter. Put `my_adapter.py` beside the scripts and implement an async `signal(offer)` returning an `Answer` with a session ID. Neither script has a local player. Only the simulation window and typed instruction are streamed. Press Esc to exit or pass `--headless` to hide the window.

### SO-101 robot arm

[SO-101](examples/so101.py) uses the [LeRobot SO-101 environment plugin](https://github.com/isaka1022/so101-sim2real) through Gymnasium. It runs in MuJoCo and never connects to hardware.

```sh
uv run examples/so101.py --signal my_adapter:signal --task pick --trace
uv run examples/so101.py --signal my_adapter:signal --task place --trace
```

Skydive sees the front camera and a control legend. Each key selects one motion. The adapter uses simulator coordinates and inverse kinematics to translate it into `[dx, dy, dz, grasp]` steps. It waits for another model command before starting the next motion. This tests task sequencing with simulator assistance, not raw joint control.

| Keys | Motion |
| --- | --- |
| H / D | Hover over the cube / descend to grasp height |
| C / O | Close / open the gripper |
| L | Lift |
| T / B / R (place only) | Carry toward the goal / lower / retreat |

A successful key receipt means a motion was accepted. Only the environment's `info["succeed"]` determines task success. Use `--randomize --seed 7` for a different layout. The default uses fixed positions and a 60-second session limit. Live runs of both tasks have succeeded, but some sessions streamed frames without receiving any command batches. Check `--trace` for `batches=0` if the arm stays still.

### Snake

[Snake](examples/snake.py) uses [Gymnasium Snake Game](https://pypi.org/project/gymnasium-snake-game/) for gameplay and rendering. The snake moves automatically at one tile per second. The model only needs to turn. The second command changes the prompt and local key bindings to O up, I down, U left and P right.

```sh
uv run examples/snake.py --signal my_adapter:signal --trace
uv run examples/snake.py --signal my_adapter:signal --actions oiup --trace
```

`--trace` reports decoded command batches and counts of mapped, unmapped and stale actions. Sessions can reach the wall without receiving any commands.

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
uv run --python 3.12 --no-project --with . --with gymnasium-snake-game==0.2.1 --with lerobot-env-so101==0.4.0 python tests/example_integration.py -v
```

The tests use local fixtures and do not contact a live service. A live session requires your authenticated signaling adapter.
