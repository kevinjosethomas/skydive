"""Typed and voice session behavior for a caller-supplied Skydive signaling adapter."""
from __future__ import annotations

import asyncio
import json
from typing import TypeVar
from uuid import uuid4

from aiortc import MediaStreamTrack, RTCBundlePolicy, RTCConfiguration

from .actions import (ActionSpace, Batch, InputAccepted, Operation, ProtocolError,
                      SessionClosed, SessionCreated, _decode_json, _decode_object)
from .client import Answer, Client, Signaler, _Sender
from .command_stream import CommandStream, TERMINAL, identifier
from .frame_timing import FrameIndex, TimedH264Encoder
from .media import MediaProfile, desktop_codecs
from .outbound import Outbound, result_fields
from .proposals import ComputerAction

T = TypeVar("T")


def _event(kind, **fields):
    event_id = str(uuid4())
    return Outbound(event_id, json.dumps({"type": kind, "event_id": event_id, **fields},
                                        ensure_ascii=False, allow_nan=False, separators=(",", ":")))


def _validate(text):
    if not isinstance(text, str) or not text.strip() or len(text.encode("utf-16-le")) > 16384:
        raise ValueError("expected an instruction of 1..8192 UTF-16 units")


class SkydiveSession(Client[T]):
    """Voice uses audio + video. Typed mode uses an instruction + video.

    The caller provides signaling and decides how to evaluate projected actions.
    No command injects OS input or controls hardware.
    """

    def __init__(self, signal: Signaler, action_space: ActionSpace[T], *, video: MediaStreamTrack,
                 audio: MediaStreamTrack | None = None, instruction: str | None = None,
                 configuration: RTCConfiguration | None = None, queue_limit: int = 128,
                 timeout: float = 15):
        if video is None or (audio is None) == (instruction is None):
            raise ValueError("supply video and exactly one of audio or instruction")
        if instruction is not None:
            _validate(instruction)
        config = configuration or RTCConfiguration(iceServers=[], bundlePolicy=RTCBundlePolicy.MAX_BUNDLE)
        super().__init__(signal, action_space, audio=audio, video=video, configuration=config,
                         media_profile=MediaProfile.SEND_ONLY, wait_for_session=True,
                         queue_limit=queue_limit, timeout=timeout)
        self._instruction = instruction
        self._voice = audio is not None
        self._active = False
        self._pending: tuple[str, str] | None = None
        self._results: set[str] = set()
        self._deadline: asyncio.TimerHandle | None = None
        self._recovery: asyncio.TimerHandle | None = None
        self._commands = CommandStream()
        self._queued: dict[str, None] = {}
        self.frames = FrameIndex()
        self.label: str | None = None
        self._closing = False

    async def _prewarm(self):
        # No placeholder packets. Start the clock at peer setup.
        self.frames = FrameIndex()
        return {}

    def _add_tracks(self, pc, warmed):
        if not self._voice:
            audio = pc.addTransceiver("audio", direction="sendonly")
            audio.setCodecPreferences(desktop_codecs("audio"))
        for track in self._tracks:
            video = track.kind == "video"
            sender = _Sender(track, self._fail, self._media_enabled,
                             track_id="screen" if video else "mic", synthetic=None,
                             note=self._note, record_first=self._record_first)
            self._senders.append(sender)
            transceiver = pc.addTransceiver(sender, direction="sendonly" if video else "sendrecv")
            transceiver.setCodecPreferences(desktop_codecs(track.kind))
            if video:
                loop = asyncio.get_running_loop()
                encoder = TimedH264Encoder(self.frames, lambda e: loop.call_soon_threadsafe(self._fail, e))
                encoder.install(transceiver.sender)

    def _validate_answer(self, answer: Answer):
        identifier(answer.session_id)

    def _send_startup_telemetry(self):
        # This profile only exchanges session, input and command events.
        pass

    async def _start_input(self):
        if not self._voice:
            text, self._instruction = self._instruction, None
            await self.send_text_and_wait(text)

    def _connection_changed(self, state):
        super()._connection_changed(state)
        if self._closed:
            return
        if state == "disconnected":
            if not self._active or self._pending:
                self._fail(ConnectionError("disconnected during handshake"))
            elif self._recovery is None:
                try:
                    self._interrupt()
                except Exception:
                    self._fail(ProtocolError("could not suspend commands"))
                    return
                self._recovery = asyncio.get_running_loop().call_later(
                    self._timeout, self._fail, ConnectionError("peer recovery timeout"))
        elif state == "connected" and self._recovery:
            self._recovery.cancel()
            self._recovery = None
            self.frames.invalidate()

    def _submit(self, text, submission_id, timeout):
        _validate(text)
        if self._pending or self._recovery or self._closing or self.session is None:
            raise RuntimeError("session unavailable or input pending")
        if timeout <= 0:
            raise ValueError("timeout must be positive")
        submission = str(uuid4()) if submission_id is None else identifier(submission_id)
        event = _event("input.text.append", source="typed", text=text, submission_id=submission)
        loop = asyncio.get_running_loop()
        waiter = loop.create_future()
        self._send(event)
        if self._active:
            try:
                self._interrupt()
            except Exception:
                self._fail(ProtocolError("failed to interrupt previous instruction"))
                raise self._error from None
        self._pending = (event.event_id, submission)
        self._receipts[event.event_id] = waiter
        self._deadline = loop.call_later(timeout, self._fail, TimeoutError("input receipt timeout"))
        self._note("input.sent")
        return event.event_id, waiter

    def send_text(self, text, *, submission_id=None):
        return self._submit(text, submission_id, self._timeout)[0]

    async def send_text_and_wait(self, text, *, submission_id=None, timeout=None):
        _, waiter = self._submit(text, submission_id, self._timeout if timeout is None else timeout)
        receipt = await asyncio.shield(waiter)
        if receipt is None:
            raise self._error or ConnectionError("closed before input receipt")
        return receipt

    def _accept(self, receipt: InputAccepted):
        key = receipt.client_event_id
        if self._active and receipt.submission_id is None and key in self._results:
            self._results.remove(key)
            self._note("result.accepted")
            return
        if self._voice and self._active and self._pending is None:
            self.ignored_events += 1
            return
        if not self._pending or key != self._pending[0] or receipt.submission_id not in (None, self._pending[1]):
            raise ProtocolError("mismatched input receipt")
        self._deadline.cancel()
        self._deadline = None
        self._pending = None
        self._active = True
        self._note("input.accepted")
        self._receipts.pop(key).set_result(receipt)

    def _result(self, event):
        if len(self._results) >= 65536:
            raise ProtocolError("unacknowledged result limit reached")
        key = self._send(event)
        self._results.add(key)
        return key

    def _report(self, **result):
        return self._result(_event("computer.command.results", results=[result], held_modifiers=[]))

    def send_result(self, command_id, status, *, code=None, timestamp=None):
        if command_id not in self._pending_results:
            raise ValueError("no pending action for this command ID")
        if status not in ("succeeded", "failed", "skipped"):
            raise ValueError("unknown command status")
        result = result_fields(command_id, status, code=code, timestamp=timestamp)
        key = self._report(**result)
        self._pending_results.remove(command_id)
        return key

    def _interrupt(self):
        self._commands.interrupt()
        self.frames.invalidate()
        self._cancelled.update(self._queued.keys() | self._pending_results)
        if self._channel.readyState == "open":
            for key in self._queued:
                self._report(command_id=key, status="skipped", code="stale_context")
        self._pending_results.clear()
        for key in self._cancelled.intersection(self._interrupts):
            self._interrupts.pop(key).set()
        self._queued.clear()
        while not self._queue.empty():
            self._queue.get_nowait()
        self._note("commands.interrupted")

    def _decode_message(self, message):
        if not isinstance(message, str) or len(message.encode()) > 65536:
            raise ProtocolError("expected a text event up to 65536 bytes")
        obj = _decode_json(message)
        if not isinstance(obj, dict) or not isinstance(obj.get("type"), str):
            raise ProtocolError("invalid event")
        if obj["type"] == "closed":
            if not self._active or obj.get("reason") != "server_closed":
                raise ProtocolError("unexpected session end")
            obj["type"] = "session.closed"
        if obj["type"] == "computer.commands":
            updates = obj.get("updates")
            if not isinstance(updates, list) or len(updates) > 128:
                raise ProtocolError("invalid updates array")
            for item in updates:
                if not isinstance(item, dict):
                    raise ProtocolError("invalid update")
                if "input_video_capture_ntp_ms" in item:
                    stamp = item["input_video_capture_ntp_ms"]
                    if type(stamp) is not int or not 0 < stamp < 2**53:
                        raise ProtocolError("invalid frame reference")
        return _decode_object(obj) or obj

    def _dispatch(self, event, received, binary):
        if isinstance(event, (SessionCreated, SessionClosed)):
            super()._dispatch(event, received, binary)
            if isinstance(event, SessionCreated):
                self._active = self._voice
            return
        if isinstance(event, InputAccepted):
            self._accept(event)
            return
        if isinstance(event, dict) and event["type"] in ("memory.update", "memory.history.request", "telemetry.frame"):
            # Observed on the Python path. Never store, replay or log the body.
            self.ignored_events += 1
            if self.ignored_events == 1:
                self._note(event["type"])
            return
        if not self._active:
            raise ProtocolError("command before session ready")
        blocked = bool(self._pending or self._recovery)
        if isinstance(event, Batch):
            self._note("batch.received")
            batch = self._commands.collect(event, blocked)
            self._deliver(batch, received)
            return
        kind = event["type"]
        if kind in ("computer.safety.started", "computer.safety.finished"):
            self._commands.safety(event)
            self._note(kind)
            if self._commands.check:
                self._interrupt()
        elif kind == "computer.label.updated":
            label = event.get("label", event.get("text"))
            if isinstance(label, dict):
                label = label.get("text")
            if not blocked and isinstance(label, str) and label.strip() and len(label) <= 8192:
                self.label = label
                self._note(kind)
        elif kind == "tool.call":
            self._result(_event("tool.result.submit", call_id=identifier(event.get("call_id")),
                                status="failed", output="Tool not declared by Skydive."))
        else:
            raise ProtocolError("unsupported session event")

    def _deliver(self, batch, received):
        for update in batch.updates:
            if update.op != Operation.READY:
                continue
            kind = update.command["type"] if update.command else None
            if kind in TERMINAL:
                self._interrupt()
                self._note(kind)
                self._report(command_id=update.command_id, status="succeeded")
                if kind == "computer.hangup" or not self._voice:
                    self._begin_shutdown()
                return
            self._queued[update.command_id] = None
        super()._dispatch(batch, received, False)

    def _project(self, update):
        if update.op != Operation.READY:
            return None
        self._queued.pop(update.command_id, None)
        frame = self.frames.lookup(update.capture_ms)
        if update.command is None or frame is None:
            self._note("command.stale")
            self._report(command_id=update.command_id, status="skipped", code="stale_context")
            return None
        action = self._space.project(update)
        if isinstance(action, ComputerAction) and action.kind == "computer.ink":
            if any(x >= frame.width or y >= frame.height for x, y in action.value):
                raise ProtocolError("ink outside picture")
        if action is None:
            self._report(command_id=update.command_id, status="failed", code="invalid_command")
            self._note("command.unmapped")
        else:
            self._note("action.projected")
        return action

    def _begin_shutdown(self):
        if self._shutdown is None:
            for handle in (self._deadline, self._recovery):
                if handle:
                    handle.cancel()
            if (self._active or self._pending) and not self._error and not self.session_closed:
                try:
                    self._send(_event("session.close"))
                    self._closing = True
                except (ConnectionError, BufferError):
                    pass
        super()._begin_shutdown()

    async def _finish_shutdown(self):
        if self._closing:
            # Allow aiortc to flush the final result and close event before DTLS teardown.
            try:
                async with asyncio.timeout(0.25):
                    while self._channel.bufferedAmount:
                        await asyncio.sleep(0.005)
            except TimeoutError:
                pass
        await super()._finish_shutdown()
