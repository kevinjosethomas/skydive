"""A controlled peer chooses a simulated direction from decoded pixels and sound."""
import asyncio
import json
from enum import StrEnum

import numpy as np
from aiortc import RTCConfiguration, RTCPeerConnection, RTCSessionDescription
from av import VideoFrame

from skydive import ActionSpace, Answer, AudioInput, Client, VideoInput


class Step(StrEnum):
    LEFT = "left"
    RIGHT = "right"


async def frames(bright_right):
    pixels = np.full((120, 160, 3), 15, dtype=np.uint8)
    pixels[:, 80 if bright_right else 0:160 if bright_right else 80] = 235
    while True:
        yield VideoFrame.from_ndarray(pixels.copy(), format="rgb24")


async def tone(frequency):
    phase = 0
    while True:
        t = (np.arange(960) + phase) / 48_000
        yield (12_000 * np.sin(2 * np.pi * frequency * t)).astype("<i2").tobytes()
        phase += 960


class LocalPeer:
    """This fixture defines its own test behavior. No provider authentication or network API."""
    def __init__(self):
        self.peer = RTCPeerConnection(RTCConfiguration(iceServers=[]))
        self.tracks = {}
        self.channel = None
        self.open = asyncio.Event()
        self.peer.on("track", lambda track: self.tracks.update({track.kind: track}))
        self.peer.on("datachannel", self.attach)

    def attach(self, channel):
        self.channel = channel
        if channel.readyState == "open":
            self.open.set()
        else:
            channel.on("open", self.open.set)

    async def signal(self, offer):
        if offer.channel_id is not None:
            self.attach(self.peer.createDataChannel(offer.label, negotiated=True, id=offer.channel_id))
        await self.peer.setRemoteDescription(RTCSessionDescription(sdp=offer.sdp, type="offer"))
        await self.peer.setLocalDescription(await self.peer.createAnswer())
        return Answer(self.peer.localDescription.sdp)

    async def decide(self, *, binary):
        await self.open.wait()
        video, audio = await asyncio.gather(self.tracks["video"].recv(), self.tracks["audio"].recv())
        pixels = video.to_ndarray(format="rgb24").astype(float)
        contrast = pixels[:, 80:].mean() - pixels[:, :80].mean()
        samples = audio.to_ndarray().astype(float).reshape(-1, len(audio.layout.channels))[:, 0]
        peak = float(np.max(np.abs(samples)))
        frequency = float(np.fft.rfftfreq(len(samples), 1 / audio.sample_rate)[
            np.argmax(np.abs(np.fft.rfft(samples)))])
        if abs(contrast) < 100 or peak < 500:
            raise ValueError("media signal missing")
        # A low tone selects the bright half, a high one selects the dark half.
        name = "right" if (contrast > 0) == (frequency < 650) else "left"
        message = json.dumps({
            "type": "computer.commands", "batch_seq": 1,
            "updates": [{"op": "ready", "command_id": "test",
                         "command": {"type": "computer.text", "text": name}}],
        })
        self.channel.send(message.encode() if binary else message)
        return contrast, frequency


async def trial(bright_right=True, frequency=440, channel_id=None, binary=False):
    peer = LocalPeer()
    space = ActionSpace({"computer.text": lambda c: Step(c["text"])})
    try:
        async with asyncio.timeout(12):
            async with Client(peer.signal, space, video=VideoInput(frames(bright_right), fps=20),
                              audio=AudioInput(tone(frequency)), channel_id=channel_id) as client:
                contrast, detected = await peer.decide(binary=binary)
                async for event in client.events():
                    if event.binary != binary:
                        raise AssertionError("message kind changed")
                    expected = Step.RIGHT if bright_right == (frequency < 650) else Step.LEFT
                    if event.action != expected or abs(detected - frequency) > 60:
                        raise AssertionError("unexpected media or decision")
                    stats = await client.stats()
                    streams = {s.kind for s in stats.values()
                               if s.type == "outbound-rtp" and s.packetsSent > 0}
                    if streams != {"audio", "video"}:
                        raise AssertionError("missing outbound RTP stats")
                    return event.action, round(contrast), round(detected)
                raise AssertionError("session ended before a decision")
    finally:
        await peer.peer.close()


async def main():
    for bright, hz, channel, binary in ((True, 440, None, False), (False, 440, 4, True),
                                         (True, 880, 4, False), (False, 880, None, True)):
        action, contrast, detected = await trial(bright, hz, channel, binary)
        print(f"local peer | contrast {contrast:+d} | tone {detected} Hz | action {action}")


if __name__ == "__main__":
    asyncio.run(main())
