# openai-skydive

An independent, unofficial Python client for Skydive sessions over WebRTC.
This project is not affiliated with or endorsed by OpenAI.

## Installation

Requires Python 3.11 or newer.

```sh
uv add openai-skydive
```

## Usage

Supply an authenticated signaling adapter and an asynchronous stream of PyAV video frames.
The adapter receives an `Offer` and returns an `Answer` with the remote SDP and session ID.
The client does not include credentials, a hosted endpoint, or access to a service.
Live service compatibility is unverified.

```python
from skydive import SkydiveSession, VideoInput, computer_actions

async def observe(signal, frames, instruction):
    async with SkydiveSession(
        signal,
        computer_actions(),
        video=VideoInput(frames, fps=20),
        instruction=instruction,
    ) as client:
        async for event in client.events():
            if event.action is not None:
                print(event.action.kind)
                client.send_result(event.update.command_id, "skipped")
```

This example only observes proposals. Your application decides whether to execute
each action and reports the actual outcome as `succeeded`, `failed`, or `skipped`.
For voice sessions, replace the instruction with an `AudioInput` track.

The client transmits the media you supply to the configured peer. Use a trusted
adapter and only stream content you intend to share.
