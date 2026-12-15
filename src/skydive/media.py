"""Pull-based audio and video. Sources supply content, tracks own media clocks."""
from __future__ import annotations

import asyncio
from collections.abc import AsyncIterable
from enum import StrEnum
from fractions import Fraction

from aiortc import MediaStreamTrack, RTCRtpSender
from aiortc.mediastreams import MediaStreamError
from av import AudioFrame, VideoFrame


class MediaProfile(StrEnum):
    """Desktop offer based on saved negotiation samples, or the original generic sender."""

    DESKTOP = "desktop"
    SEND_ONLY = "sendonly"


def desktop_codecs(kind: str):
    """Select the desktop codec subset without relabeling encoder capabilities."""
    primary = {"audio": "audio/opus", "video": "video/h264"}[kind]
    codecs = []
    for codec in RTCRtpSender.getCapabilities(kind).codecs:
        mime = codec.mimeType.lower()
        if kind == "video" and mime == "video/rtx":
            codecs.append(codec)
        elif mime == primary:
            if kind == "video":
                params = codec.parameters
                if (str(params.get("profile-level-id", "")).lower() != "42e01f"
                        or str(params.get("packetization-mode")) != "1"
                        or str(params.get("level-asymmetry-allowed")) != "1"):
                    continue
            codecs.append(codec)
    if not any(c.mimeType.lower() == primary for c in codecs):
        detail = " 42e01f with packetization mode 1 and level asymmetry" if kind == "video" else ""
        raise RuntimeError(f"desktop media profile requires {primary}{detail}")
    return codecs


class _TimedTrack(MediaStreamTrack):
    def __init__(self, source: AsyncIterable, rate: int):
        super().__init__()
        self._source = aiter(source)
        self._clock = Fraction(1, rate)
        self._origin: float | None = None
        self._index = 0

    async def _next(self, pts: int):
        if self.readyState != "live":
            raise MediaStreamError
        try:
            value = await anext(self._source)
        except StopAsyncIteration:
            self.stop()
            raise MediaStreamError from None
        loop = asyncio.get_running_loop()
        if self._origin is None:
            self._origin = loop.time()
        delay = self._origin + float(pts * self._clock) - loop.time()
        if delay > 0:
            await asyncio.sleep(delay)
        elif delay < -0.1:
            # Do not burst a backlog after a slow producer or a suspended process.
            self._origin -= delay
        if self.readyState != "live":
            raise MediaStreamError
        self._index += 1
        return value

    async def aclose(self):
        self.stop()
        close = getattr(self._source, "aclose", None)
        if close is not None:
            await close()


class VideoInput(_TimedTrack):
    """An async iterable of fresh PyAV frames. Presentation timestamps are assigned here."""
    kind = "video"

    def __init__(self, frames: AsyncIterable[VideoFrame], *, fps: int = 30):
        if type(fps) is not int or not 1 <= fps <= 120:
            raise ValueError("fps must be an integer in 1..120")
        super().__init__(frames, 90_000)
        self.fps = fps

    async def recv(self) -> VideoFrame:
        pts = self._index * 90_000 // self.fps
        frame = await self._next(pts)
        if not isinstance(frame, VideoFrame) or frame.width < 2 or frame.height < 2:
            raise ValueError("expected a nonempty VideoFrame")
        frame.pts, frame.time_base = pts, self._clock
        return frame


class AudioInput(_TimedTrack):
    """20 ms chunks of signed, little-endian, mono 16-bit PCM."""
    kind = "audio"

    def __init__(self, chunks: AsyncIterable[bytes], *, sample_rate: int = 48_000):
        if type(sample_rate) is not int or sample_rate not in (8_000, 16_000, 24_000, 48_000):
            raise ValueError("sample_rate must be 8000, 16000, 24000 or 48000")
        super().__init__(chunks, sample_rate)
        self.sample_rate = sample_rate
        self.samples = sample_rate // 50

    async def recv(self) -> AudioFrame:
        pts = self._index * self.samples
        data = await self._next(pts)
        if not isinstance(data, bytes) or len(data) != self.samples * 2:
            raise ValueError(f"expected {self.samples * 2} PCM bytes per 20 ms")
        frame = AudioFrame(format="s16", layout="mono", samples=self.samples)
        frame.planes[0].update(data)
        frame.pts, frame.time_base, frame.sample_rate = pts, self._clock, self.sample_rate
        return frame
