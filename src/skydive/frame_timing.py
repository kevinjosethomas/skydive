"""STIME v3 H.264 timing for frame-accurate action references."""
from __future__ import annotations

import struct
import threading
import time
from collections import deque
from dataclasses import dataclass

from aiortc.codecs.h264 import H264Encoder
from av import VideoFrame

from .actions import ProtocolError

_HEADER = bytes.fromhex("0528768bb58b6d65473fa68d5354494d4503")
_NTP_OFFSET_MS = 2_208_988_800_000


def timing_nal(ntp_ms: int, elapsed_us: int) -> bytes:
    """Return a single escaped SEI NAL without the Annex B start code."""
    seconds, ms = divmod(ntp_ms, 1000)
    fraction = ((ms << 32) + 999) // 1000
    data = _HEADER + struct.pack(">IIQQ", seconds & 0xffffffff, fraction, elapsed_us, 1 << 63)
    nal = bytearray([6])
    zeros = 0
    for byte in data:
        if zeros == 2 and byte <= 3:
            nal.append(3)
            zeros = 0
        nal.append(byte)
        zeros = zeros + 1 if byte == 0 else 0
    nal.append(0x80)
    return bytes(nal)


@dataclass(frozen=True, slots=True)
class FrameStamp:
    capture_ms: int
    elapsed_us: int
    width: int
    height: int
    pts: int | None


class FrameIndex:
    """Shared between the encoder worker and the event loop. Never stores pixels."""

    def __init__(self):
        self._lock = threading.Lock()
        self._start = time.monotonic_ns()
        self._ntp = time.time_ns() // 1_000_000 + _NTP_OFFSET_MS
        self._recent: deque[FrameStamp] = deque(maxlen=64)
        self._generation = self._count = self._last = 0

    @property
    def count(self) -> int:
        with self._lock:
            return self._count

    @property
    def generation(self) -> int:
        with self._lock:
            return self._generation

    def invalidate(self):
        with self._lock:
            self._recent.clear()
            self._generation += 1

    def lookup(self, capture_ms: int) -> FrameStamp | None:
        with self._lock:
            return next((s for s in reversed(self._recent) if s.capture_ms == capture_ms), None)

    def record(self, frame: VideoFrame, generation: int) -> FrameStamp:
        with self._lock:
            elapsed = (time.monotonic_ns() - self._start) // 1000
            stamp = max(self._last + 1, self._ntp + elapsed // 1000)
            self._last = stamp
            self._count += 1
            entry = FrameStamp(stamp, elapsed, frame.width, frame.height, frame.pts)
            if generation == self._generation:
                self._recent.append(entry)
            return entry


class TimedH264Encoder(H264Encoder):
    """Keep aiortc's keyframe, rate control and RTP fragmentation paths intact."""

    def __init__(self, frames: FrameIndex, failed):
        super().__init__()
        self.frames = frames
        self._failed = failed

    def _encode_frame(self, frame, force_keyframe):
        generation = self.frames.generation
        inserted = False
        for nal in super()._encode_frame(frame, force_keyframe):
            if not inserted and 1 <= (nal[0] & 31) <= 5:
                stamp = self.frames.record(frame, generation)
                yield timing_nal(stamp.capture_ms, stamp.elapsed_us)
                inserted = True
            yield nal

    def encode(self, frame, force_keyframe=False):
        try:
            return super().encode(frame, force_keyframe)
        except Exception:
            self._failed(ProtocolError("timed video encoding failed"))
            raise

    def pack(self, packet):
        error = ProtocolError("timed video requires raw VideoFrame input")
        self._failed(error)
        raise error

    def install(self, sender):
        # aiortc has no public per-sender encoder factory. Do not patch global codecs.
        slot = "_RTCRtpSender__encoder"
        if getattr(sender, slot, False) is not None or not hasattr(H264Encoder, "_encode_frame"):
            raise RuntimeError("incompatible aiortc H.264 sender")
        setattr(sender, slot, self)
