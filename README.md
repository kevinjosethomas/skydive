<p align="center">
  <img src="assets/skydive.svg" alt="" width="88">
</p>

<h1 align="center">Skydive</h1>

<p align="center">An unofficial Python client for Skydive over WebRTC.</p>

<p align="center">
  <a href="https://pypi.org/project/openai-skydive/">PyPI</a> &bull;
  <a href="#typed-session">Quickstart</a> &bull;
  <a href="#examples">Examples</a> &bull;
  <a href="docs/API.md">API reference</a>
</p>

## Install

```sh
uv add openai-skydive
```

## Typed session

Supply an authenticated `signal` adapter and an async stream of PyAV video frames.

```python
from skydive import SkydiveSession, VideoInput, computer_actions

async def observe(signal, frames):
    async with SkydiveSession(
        signal,
        computer_actions(),
        video=VideoInput(frames, fps=20),
        instruction="Click the red square.",
    ) as session:
        async for event in session.events():
            if event.action is not None:
                print(event.action.kind)
                session.send_result(event.update.command_id, "skipped")
```

## Configuration

| Parameter | Usage |
| --- | --- |
| `signal` | Async adapter from `Offer` to `Answer` with a session ID |
| `action_space` | `computer_actions()` or a custom `ActionSpace` |
| `video` | `VideoInput(frames, fps=20)` |
| `instruction` | **Typed** · Initial text prompt |
| `audio` | **Voice** · Use `AudioInput(pcm_chunks)` instead of `instruction` |
| `configuration` | Optional WebRTC `RTCConfiguration` |
| `queue_limit` / `timeout` | Defaults to 128 updates and 15 seconds |

## Examples

<table>
  <tr>
    <td width="52%" align="center"><a href="examples/so101_predefined.py"><strong>SO-101 · Pick and place</strong></a></td>
    <td width="48%" align="center"><a href="examples/sawyer.py"><strong>Sawyer · Drawer and coffee machine</strong></a></td>
  </tr>
  <tr>
    <td><img src="assets/demos/so101_predefined-place.gif" width="100%" alt="SO-101 picks up a cube and places it on the green target"></td>
    <td>
      <img src="assets/demos/sawyer-drawer-open.gif" width="100%" alt="Overhead and angled views of Sawyer pulling a drawer open"><br>
      <img src="assets/demos/sawyer-coffee-button.gif" width="100%" alt="Sawyer presses the coffee machine button">
    </td>
  </tr>
</table>

Skydive selected predefined motions for SO-101 and steered Sawyer directly from two camera views.

- SO-101 in MuJoCo · [Cartesian controls](examples/so101.py) or [predefined motions using simulator coordinates](examples/so101_predefined.py).
- [Sawyer in Meta-World](examples/sawyer.py) · 14 manipulation tasks, including drawers, faucets, doors and a coffee machine.
- [Snake](examples/snake.py) · Steer with arrow keys or custom bindings.

## How Skydive works

<p align="center">
  <img src="assets/how-skydive-works.png" alt="HTTP session negotiation followed by WebRTC media, commands and results" width="720">
</p>

<p align="center"><a href="docs/API.md">HTTP endpoints, WebRTC events and action schemas →</a></p>
