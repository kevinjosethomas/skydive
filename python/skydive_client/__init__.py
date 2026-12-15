"""Local, one-turn-at-a-time adapter for a visible Skydive desktop session."""
from __future__ import annotations

import asyncio
import base64
import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Mapping

__all__ = ["Client", "Observation", "Decision", "CanvasError", "Cancelled"]


class CanvasError(Exception):
    """A turn failed before a usable choice arrived."""


class Cancelled(CanvasError):
    """The Cancel button or Escape interrupted the current turn."""


@dataclass(frozen=True)
class Observation:
    prompt: str
    sensors: Mapping[str, float] = field(default_factory=dict)
    image: bytes | None = None

    def as_payload(self, choices: Mapping[str, str]) -> dict:
        if self.image is not None and len(self.image) > 4_194_304:
            raise ValueError("Image exceeds 4 MiB")
        return {
            "prompt": self.prompt, "sensors": dict(self.sensors),
            "image": None if self.image is None else base64.b64encode(self.image).decode("ascii"),
            "choices": [{"id": key, "label": value} for key, value in choices.items()],
        }


@dataclass(frozen=True)
class Decision:
    turn: int
    action: str
    elapsed_ms: float


def _binary() -> Path:
    here = Path(__file__).resolve()
    bundled = here.parent / "SkydiveCanvas.app/Contents/MacOS/SkydiveCanvas"
    if bundled.is_file():
        return bundled
    if here.parents[1].name == "python" and (here.parents[2] / "Package.swift").is_file():
        return here.parents[2] / ".build/release/skydive-client"
    raise CanvasError("Missing native canvas. Install the macOS wheel.")


class Client:
    """Use with async with. Only the foreground canvas receives desktop choices."""

    def __init__(self, *, binary: Path | None = None):
        self._binary = binary or _binary()
        self._process: asyncio.subprocess.Process | None = None
        self._turn = 0
        self._pending = False
        self._opened = False
        self.shown = asyncio.Event()

    async def __aenter__(self):
        if self._opened:
            raise CanvasError("Session already open")
        self._opened = True
        return self

    async def __aexit__(self, *args):
        await self.close()

    @staticmethod
    async def _read(proc):
        line = await proc.stdout.readline()
        if not line:
            raise CanvasError("Canvas closed")
        response = json.loads(line)
        if response["event"] == "error":
            raise CanvasError(response["code"])
        return response

    async def _start(self):
        if self._process is None or self._process.returncode is not None:
            self._process = await asyncio.create_subprocess_exec(
                str(self._binary), "desktop", stdin=asyncio.subprocess.PIPE,
                stdout=asyncio.subprocess.PIPE,
            )
            if await self._read(self._process) != {"event": "ready", "version": 1}:
                raise CanvasError("Incompatible native client")
        return self._process

    async def _shutdown(self):
        proc, self._process = self._process, None
        if proc is None:
            return
        proc.stdin.close()
        try:
            await asyncio.wait_for(proc.wait(), timeout=2)
        except asyncio.TimeoutError:
            if proc.returncode is None:
                proc.kill()
            await proc.wait()

    async def close(self):
        self._opened = False
        self.shown.clear()
        await self._shutdown()

    async def select(self, observation: Observation, choices: Mapping[str, str],
                     *, timeout: float = 60) -> Decision:
        """Display one observation and await a local selection. Cancel this coroutine to abort."""
        if not self._opened:
            raise CanvasError("Use async with Client()")
        if self._pending:
            raise CanvasError("A turn is already pending")
        allowed = dict(choices)
        self._pending = True
        self._turn += 1
        turn = self._turn
        self.shown.clear()
        try:
            async with asyncio.timeout(timeout):
                request = {"op": "present", "turn": turn, "observation": observation.as_payload(allowed)}
                line = json.dumps(request, allow_nan=False, ensure_ascii=False).encode() + b"\n"
                proc = await self._start()
                if not self._opened:
                    raise CanvasError("Session closed")
                proc.stdin.write(line)
                await proc.stdin.drain()
                if await self._read(proc) != {"event": "shown", "turn": turn}:
                    raise CanvasError("Missing presentation acknowledgement")
                self.shown.set()
                result = await self._read(proc)
                if not self._opened or result.get("turn") != turn:
                    raise CanvasError("Stale decision")
                if result["event"] == "cancelled":
                    raise Cancelled("Turn cancelled")
                if result["event"] != "choice" or result.get("id") not in allowed:
                    raise CanvasError("Unrecognized decision")
                return Decision(turn, result["id"], result["elapsed_ms"])
        except BaseException:
            # A late event must never become the next decision.
            await self._shutdown()
            raise
        finally:
            self._pending = False
            self.shown.clear()
