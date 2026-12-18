<p align="center">
  <img src="assets/skydive.svg" alt="" width="88">
</p>

<h1 align="center">Skydive</h1>

<p align="center">An unofficial Python client for using the Skydive API over WebRTC</p>

<p align="center">
  <a href="https://pypi.org/project/openai-skydive/">PyPI</a> &bull;
  <a href="#install">Quickstart</a> &bull;
  <a href="#examples">Examples</a> &bull;
  <a href="docs/API.md">API reference</a>
</p>

## Install

This library is an abstract client for the Skydive API, allowing you to set up custom environments (video games, robotics, evals, etc) to use Skydive outside of the ChatGPT desktop app. You can stream frames directly from your environment and map Skydive’s commands to local actions, so you can run evals and experiments without capturing your desktop or injecting keystrokes.

```sh
uv add openai-skydive
```

## Examples

From the repo, try Snake. The first run opens your browser to sign in with the public client ID of the open-source Codex CLI, so the consent screen names Codex. This package is unofficial and saves the token in a file that only your user can read.

```sh
uv run examples/snake.py
```

To sign in again, run `uv run openai-skydive login`, or `login --token` to paste a token. If you already set `SKYDIVE_TOKEN`, sign-in is skipped.

[Voice chess](examples/voice_chess.py) streams the board and your microphone to Skydive. Say “E two to E four” and dictate both sides. Backspace undoes a move. Esc stops the session.

```sh
uv run examples/voice_chess.py
```

<table>
  <tr>
    <td width="28%" align="center"><a href="examples/so101_predefined.py">SO-101</a></td>
    <td width="26%" align="center"><a href="examples/sawyer.py">Sawyer</a></td>
    <td width="23%" align="center"><a href="examples/snake.py">Snake</a></td>
    <td width="23%" align="center"><a href="examples/voice_chess.py">Voice chess</a></td>
  </tr>
  <tr>
    <td><img src="assets/demos/so101_predefined-place.gif" width="100%" alt="SO-101 picks up a cube and places it on the green target"></td>
    <td>
      <img src="assets/demos/sawyer-drawer-open.gif" width="100%" alt="Overhead and angled views of Sawyer pulling a drawer open"><br>
      <img src="assets/demos/sawyer-coffee-button.gif" width="100%" alt="Sawyer presses the coffee machine button">
    </td>
    <td><img src="assets/demos/snake-oiup.gif" width="100%" alt="Skydive steers the snake to a red fruit using O, I, U and P"></td>
    <td><img src="assets/demos/voice-chess.gif" width="100%" alt="Skydive plays six moves dictated by synthesized speech, with pauses shortened"></td>
  </tr>
</table>

## Custom environments

Your game or simulator runs its own loop. It sends frames to Skydive and decides how to apply each command.

| Component | What it does |
| --- | --- |
| `VideoInput` | Streams an async sequence of PyAV frames from your game or simulator camera. |
| `ActionSpace` | Maps Skydive commands to local actions. For example, a Q keypress can raise a gripper. |
| `SkydiveSession` | Connects the video and controls to Skydive. Give it a text `instruction` or stream voice with `AudioInput`. |

In [Snake](examples/snake.py), the prompt explains the key bindings. The game moves automatically and Skydive only steers.

```python
from skydive import ActionSpace, VideoInput

turns = {"w": 0, "s": 1, "a": 2, "d": 3}  # up, down, left, right
actions = ActionSpace({"computer.pre"ss": lambda cmd: turns.get(cmd.get("key", "").lower())})
video = VideoInput(frames(), fps=20)
```

## How Skydive works

Based on [OpenAI's deployment safety blog](https://deploymentsafety.openai.com/gpt-6-1-terra/skydive), it seems like Skydive is powered by 6.1 Terra. The model receives a live stream of images and, when you speak, audio tokens. It can start acting mid-sentence and see the screen change while an action is still running.

This client uses [one WebRTC connection](docs/API.md#webrtc) to stream video and optional microphone audio from your environment. Skydive sends commands back over a data channel. Your code executes each command and reports the result while video keeps flowing.

<p align="center">
  <img src="assets/live-session.gif" alt="Your environment streams video, optional voice and action results to Skydive. Skydive sends commands back." width="960">
</p>

Earlier computer use worked one screenshot at a time. To open a menu and select an item, the model had to click, request another screenshot, then locate the item. With Skydive, the menu appears in the incoming video as it opens.

![On the same timeline, Skydive finishes both clicks before the screenshot loop requests its second image. Timing is illustrative.](assets/computer-use.gif)

<p align="center"><a href="docs/API.md">HTTP endpoints, WebRTC events and action schemas →</a></p>
