# Desktop simulation client

The Python client launches a compiled AppKit window and sends it one observation at a time. A participant chooses a labeled button. Python receives the corresponding action ID, turn number and local elapsed time. The participant can be a person or a desktop agent with access to the window. Skydive must be started and directed through its own interface. The client cannot identify who clicked.

The Swift library also has a separate, **offline** decoder for candidate `computer.commands` batches. No component signs in to a service, attaches to a live session, reads another app's credentials, or relays WebRTC traffic. Direct service access, raw audio injection, continuous video streaming and byte parity remain unverified.

## Install and run

The wheel targets Apple silicon macOS 14 or newer with Python 3.11 or newer. Building from source requires a Swift 6 toolchain, the macOS SDK, codesign and uv. The build signs the local bundle ad hoc. The wheel has no external Python runtime dependencies.

```sh
uv build --wheel
uv venv --python 3.13
uv pip install dist/skydive_canvas_client-*.whl
.venv/bin/skydive-canvas grid
.venv/bin/skydive-canvas sensors
```

Run one demo at a time. The grid displays synthetic pixels and numeric state for two successive moves. The sensor demo uses a different set of choices to change a number. Use a clean desktop with synthetic data for a Skydive trial. [Open Skydive](https://help.openai.com/en/articles/20001745-using-skydive-on-your-mac) and give it a bounded instruction such as the following.

> In Skydive Canvas only, move the blue square onto the gold square by clicking one direction per turn. Complete two turns and stop. Leave other windows alone.

For the tank, ask it to choose the button that brings the level to the target and stop. The default timeout is 180 seconds per turn. The `--timeout` flag changes it. Cancel the pending turn with Cancel or Escape in the canvas. Closing the canvas ends local input. The desktop agent has its own stop control. Stopping this client does not stop a separate desktop session.

## Use your own observations and actions

```python
import asyncio
from skydive_client import Client, Observation

async def simulate():
    allowed = {"left": -1, "stay": 0, "right": 1}
    position = 2
    async with Client() as client:
        observation = Observation(
            prompt="Move the simulated cart one step toward the target.",
            sensors={"position": position, "target": 3},
        )
        result = await client.select(
            observation, {"left": "Left", "stay": "Stay", "right": "Right"}, timeout=60
        )
        position += allowed[result.action]
        print(result.turn, result.action, position)

asyncio.run(simulate())
```

Supply `image=png_or_jpeg_bytes` on an observation for visual input. The [grid example](../python/skydive_client/examples/grid.py) creates PNG frames in memory. The [tank example](../python/skydive_client/examples/sensors.py) uses only sensor values. Each example maps the returned ID into a finite set of changes to in-memory state. No arbitrary command, desktop action or hardware operation is executed by this package. A desktop participant can independently operate outside the canvas according to its own permissions.

Inputs are displayed on screen. Only present data safe for the desktop participant to see. The local pipes carry images, values and labels. This package writes no automatic recordings. Long labels or values may be truncated by the display. Keep them short and visibly distinct.

| Contract | Behavior |
| --- | --- |
| Inputs | A prompt of up to 300 UTF-8 bytes, up to eight finite numeric sensor values and one optional PNG or JPEG up to 4 MiB. |
| Actions | One to six choices. IDs are unique and labels must be unique ignoring case. Use labels up to 24 UTF-8 bytes. |
| Flow control | One pending selection per client. A concurrent call raises `CanvasError`. The native session rejects stale turn numbers and invalid choices. |
| Cancellation | Timeout raises `TimeoutError`. The window's cancel control raises `Cancelled`. Cancelling an asyncio task shuts down its canvas process so a late reply cannot become the next decision. |
| Timing | `client.shown` is an asyncio event for the pending presentation. `elapsed_ms` measures the native interval from window presentation to selection. It includes operator delay and cannot isolate model compute. |

The native interface uses local newline-delimited JSON over child process pipes. The canvas emits `ready` with protocol version 1. The client sends `present` with an increasing `turn` and an `observation`. The canvas responds with `shown`, then `choice` or `cancelled`. A failure emits `error`. These are local adapter events, independent of the [inferred Skydive schema](inbound-decoder.md).

## Decode a synthetic batch offline

```sh
swift build -c release
echo '{"type":"computer.commands","batch_seq":22,"updates":[{"op":"cancelled","command_id":"example"}]}' | .build/release/skydive-client decode
```

The CLI emits sequence, operation and kind summaries. It suppresses text, command IDs and arbitrary fields. Swift callers can use `CommandBatch.parse(data)` in SkydiveKit for the typed projection. The decoder recognizes 33 command names and projects selected fields for 11 kinds. Unrecognized or malformed nested commands are marked rejected. Preserve the original message separately for independent byte comparison. Never use this decoder as an action executor.

## Test evidence

On 2026-12-14 the release build passed four Swift tests. The Python suite passed 38 tests with jsonschema installed. Two opt-in native integration tests covered input rejection, cancellation and reopening. The signed wheel installed into a clean environment. Both demo commands ran outside the checkout.

| Trial | Evidence |
| --- | --- |
| Desktop participant requested | The standalone Skydive app had an active voice session. The accessible window exposed a backdrop and menus. The test instruction could not be submitted through a verified composer field. The waiting canvas timed out without receiving a decision. |
| Computer-use control, grid | Direct test clicks selected East and South. Python observed both actions and ended at (2, 2). |
| Computer-use control, sensors | Direct test input selected Remove one. Python changed 42 to 41 and exited successfully. |

The latter two tests verify the native window, Python return path and simulator state. No result demonstrates that Skydive chose an action or that the package can replace its network client.

```sh
swift test -c release
uv pip install 'jsonschema==4.26.0'
.venv/bin/python -m unittest discover -s tests
.venv/bin/python tests/native_integration.py
```

The last command launches temporary native windows. The other tests use local data or synthetic peers.
