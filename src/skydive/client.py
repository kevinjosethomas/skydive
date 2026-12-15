"""A headless, one-session WebRTC client. Signaling belongs to the provider."""
from __future__ import annotations

import asyncio
import re
import time
from collections.abc import AsyncIterator, Awaitable, Callable
from dataclasses import dataclass, field
from typing import Generic, TypeVar

from aiortc import MediaStreamTrack, RTCBundlePolicy, RTCConfiguration, RTCPeerConnection, RTCSessionDescription
from aiortc.contrib.media import MediaBlackhole
from aiortc.mediastreams import MediaStreamError

from .actions import (ActionSpace, Batch, CloseReason, Event, InputAccepted, Operation, ProtocolError,
                      SessionClosed, SessionCreated, decode_event)
from .media import MediaProfile, desktop_codecs
from .outbound import Outbound, command_result, typed_input

T = TypeVar("T")


@dataclass(frozen=True, slots=True)
class Offer:
    sdp: str = field(repr=False)
    label: str
    channel_id: int | None
    requested_actions: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class Answer:
    sdp: str = field(repr=False)
    accepted_actions: tuple[str, ...] = ()
    session_id: str | None = field(default=None, repr=False)


Signaler = Callable[[Offer], Awaitable[Answer]]
Decoder = Callable[[str | bytes], Batch | SessionCreated | SessionClosed | InputAccepted | None]


class _Sender(MediaStreamTrack):
    def __init__(self, source: MediaStreamTrack, fail, enabled: asyncio.Event, *, track_id: str | None):
        super().__init__()
        self.kind = source.kind
        self.source = source
        self._fail = fail
        self._enabled = enabled
        self._track_id = track_id

    @property
    def id(self) -> str:
        return self._track_id or super().id

    async def recv(self):
        await self._enabled.wait()
        try:
            return await self.source.recv()
        except MediaStreamError:
            raise
        except Exception:
            self._fail(ProtocolError(f"{self.kind} input failed"))
            raise MediaStreamError from None


class Client(Generic[T]):
    """One WebRTC peer and one event consumer. Each instance can be opened once."""

    def __init__(self, signal: Signaler, actions: ActionSpace[T], *,
                 video: MediaStreamTrack | None = None, audio: MediaStreamTrack | None = None,
                 channel_label: str = "", channel_id: int | None = 0,
                 configuration: RTCConfiguration | None = None,
                 media_profile: MediaProfile = MediaProfile.DESKTOP,
                 require_native_actions: bool = False, decoder: Decoder = decode_event,
                 wait_for_session: bool = False,
                 queue_limit: int = 128, timeout: float = 15):
        if video is None and audio is None:
            raise ValueError("provide video, audio or both")
        for track, kind in ((video, "video"), (audio, "audio")):
            if track is not None and track.kind != kind:
                raise ValueError(f"expected a {kind} track")
        if queue_limit < 1 or timeout <= 0:
            raise ValueError("limits must be positive")
        if channel_id is not None and (type(channel_id) is not int or not 0 <= channel_id < 65535):
            raise ValueError("invalid negotiated channel id")
        self._signal, self._space, self._decoder = signal, actions, decoder
        self._tracks = [t for t in (audio, video) if t is not None]
        self._desktop = MediaProfile(media_profile) == MediaProfile.DESKTOP
        policy = RTCBundlePolicy.MAX_BUNDLE if self._desktop else RTCBundlePolicy.BALANCED
        self._config = configuration or RTCConfiguration(iceServers=[], bundlePolicy=policy)
        self._sink = MediaBlackhole()
        self._label, self._id = channel_label, channel_id
        self._native, self._timeout = require_native_actions, timeout
        self._peer: RTCPeerConnection | None = None
        self._channel = None
        self._started = self._closed = self._consuming = False
        self._open = asyncio.Event()
        self._created = asyncio.Event()
        self._media_enabled = asyncio.Event()
        self._expected_session: str | None = None
        self._wait_for_session = wait_for_session
        self.session: SessionCreated | None = None
        self.session_closed: SessionClosed | None = None
        self.channel_opened_at: float | None = None
        self.session_created_at: float | None = None
        self._error: Exception | None = None
        self._shutdown: asyncio.Task | None = None
        self._queue = asyncio.Queue(maxsize=queue_limit)
        self._last_seq: int | None = None
        self._cancelled: set[str] = set()
        self._interrupts: dict[str, asyncio.Event] = {}
        self._ready: set[str] = set()
        self._pending_results: set[str] = set()
        self._receipts: dict[str, asyncio.Future[InputAccepted | None]] = {}
        self.ignored_events = 0
        self.connected_at: float | None = None

    async def __aenter__(self):
        if self._started or self._closed:
            raise RuntimeError("create a new client per session")
        self._started = True
        try:
            async with asyncio.timeout(self._timeout):
                pc = self._peer = RTCPeerConnection(self._config)
                pc.on("track", self._sink.addTrack)
                for track in self._tracks:
                    name = "audio" if track.kind == "audio" else "screen"
                    sender = _Sender(track, self._fail, self._media_enabled,
                                     track_id=name if self._desktop else None)
                    transceiver = pc.addTransceiver(sender, direction="sendrecv" if self._desktop else "sendonly")
                    if self._desktop:
                        transceiver.setCodecPreferences(desktop_codecs(track.kind))
                channel = self._channel = pc.createDataChannel(
                    self._label, ordered=True, negotiated=self._id is not None, id=self._id)
                channel.on("message", self._on_message)

                @channel.on("open")
                def channel_opened():
                    self.channel_opened_at = time.monotonic()
                    self._open.set()

                channel.on("close", lambda: self._fail(ConnectionError("data channel closed")))

                @pc.on("connectionstatechange")
                def state_changed():
                    if pc.connectionState in ("failed", "closed"):
                        self._fail(ConnectionError("WebRTC peer disconnected"))

                local = await pc.createOffer()
                if self._desktop:
                    # aiortc has no public stream ID setter. Only change our own
                    # media-level MSID lines, before committing the description.
                    local.sdp, count = re.subn(
                        r"(?m)^a=msid:[^ \r\n]+ (?=(?:audio|screen)\r?$)", "a=msid:skydive ", local.sdp,
                    )
                    if count != len(self._tracks):
                        raise ProtocolError("unexpected local media stream identifiers")
                await pc.setLocalDescription(local)
                requested = self._space.names if self._native else ()
                answer = await self._signal(Offer(pc.localDescription.sdp, self._label, self._id, requested))
                if not set(requested).issubset(answer.accepted_actions):
                    raise ProtocolError("provider did not accept the requested native actions")
                if answer.session_id is not None:
                    if not isinstance(answer.session_id, str) or not answer.session_id.strip():
                        raise ProtocolError("invalid signaling session ID")
                    self._expected_session = answer.session_id
                    self._wait_for_session = True
                if not self._wait_for_session:
                    self._media_enabled.set()
                await pc.setRemoteDescription(RTCSessionDescription(sdp=answer.sdp, type="answer"))
                await self._sink.start()
                await self._open.wait()
                if self._wait_for_session:
                    await self._created.wait()
                if self._error:
                    raise self._error
                if self._closed:
                    raise ConnectionError("closed during setup")
                self.connected_at = time.monotonic()
                self._media_enabled.set()
                return self
        except BaseException:
            await self.close()
            raise

    async def __aexit__(self, *_):
        await self.close()

    def _fail(self, error: Exception):
        if self._closed or self._error is not None:
            return
        self._error = error
        self._begin_shutdown()

    def _begin_shutdown(self):
        if self._shutdown is None:
            self._closed = True
            self._open.set()
            self._created.set()
            for interrupt in self._interrupts.values():
                interrupt.set()
            self._interrupts.clear()
            for waiter in self._receipts.values():
                if not waiter.done():
                    waiter.set_result(None)
            self._receipts.clear()
            self._discard()
            self._shutdown = asyncio.create_task(self._finish_shutdown())

    def _discard(self):
        while not self._queue.empty():
            self._queue.get_nowait()
        self._queue.put_nowait(None)

    def _on_message(self, message: bytes | str):
        if self._closed or self._error:
            return
        try:
            received = time.monotonic()
            if len(message) > 1_048_576 or (isinstance(message, str) and len(message.encode()) > 1_048_576):
                raise ProtocolError("message size limit exceeded")
            batch = self._decoder(message)
            if batch is None:
                self.ignored_events += 1
                return
            if isinstance(batch, InputAccepted):
                waiter = self._receipts.get(batch.client_event_id)
                if waiter is None or waiter.done():
                    self.ignored_events += 1
                else:
                    waiter.set_result(batch)
                return
            if isinstance(batch, SessionClosed):
                self.session_closed = batch
                if batch.reason in (CloseReason.PROTOCOL_ERROR, CloseReason.EXPIRED):
                    self._fail(ConnectionError(f"session ended ({batch.reason.value})"))
                else:
                    self._begin_shutdown()
                return
            if isinstance(batch, SessionCreated):
                if self.session is not None:
                    raise ProtocolError("unexpected second session")
                if self._expected_session is not None and self._expected_session != batch.session_id:
                    raise ProtocolError("signaling and data channel sessions differ")
                self.session = batch
                self.session_created_at = received
                self._created.set()
                return
            if self._wait_for_session and self.session is None:
                raise ProtocolError("batch before session.created")
            if self._last_seq is not None and batch.sequence <= self._last_seq:
                raise ProtocolError("repeated or out-of-order batch")
            self._last_seq = batch.sequence
            if len(batch.updates) > self._queue.maxsize - self._queue.qsize():
                raise ProtocolError("consumer queue full")
            for update in batch.updates:
                if update.op == Operation.CANCELLED:
                    self._cancelled.add(update.command_id)
                    self._pending_results.discard(update.command_id)
                    interrupt = self._interrupts.pop(update.command_id, None)
                    if interrupt is not None:
                        interrupt.set()
                if update.op == Operation.READY:
                    if update.command_id in self._ready:
                        raise ProtocolError("repeated ready command")
                    self._ready.add(update.command_id)
                if len(self._ready) + len(self._cancelled) > 65_536:
                    raise ProtocolError("session command limit exceeded")
                self._queue.put_nowait((batch.sequence, update, received, isinstance(message, bytes)))
        except ProtocolError as error:
            self._fail(error)
        except Exception:
            self._fail(ProtocolError("event decoder failed"))

    async def events(self) -> AsyncIterator[Event[T]]:
        if self.connected_at is None or self._consuming:
            raise RuntimeError("open a session and use a single event consumer")
        self._consuming = True
        try:
            while True:
                if self._error:
                    raise self._error
                if self._closed:
                    return
                item = await self._queue.get()
                if item is None:
                    if self._error:
                        raise self._error
                    return
                seq, update, received, binary = item
                try:
                    action = None if update.command_id in self._cancelled else self._space.project(update)
                except Exception:
                    self._fail(ProtocolError("action validation failed"))
                    raise self._error from None
                if action is not None:
                    self._pending_results.add(update.command_id)
                yield Event(seq, update, action, received, binary)
        finally:
            self._consuming = False

    async def actions(self) -> AsyncIterator[T]:
        stream = self.events()
        try:
            async for event in stream:
                if event.action is not None:
                    yield event.action
        finally:
            await stream.aclose()

    def _send(self, event: Outbound) -> str:
        if self.connected_at is None or self._closed or self._channel.readyState != "open":
            raise ConnectionError("data channel is not open")
        size = len(event.text.encode("utf-8"))
        if size > 65536:
            raise ValueError("outbound message exceeds local limit")
        if self._channel.bufferedAmount + size > 1_048_576:
            raise BufferError("outbound data channel full")
        self._channel.send(event.text)
        return event.event_id

    def send_text(self, text: str, *, submission_id: str | None = None) -> str:
        """Queue typed input. The returned event ID does not imply peer acceptance."""
        return self._send(typed_input(text, submission_id=submission_id))

    async def send_text_and_wait(self, text: str, *, submission_id: str | None = None,
                                 timeout: float | None = None) -> InputAccepted:
        """Wait for the transport receipt. Timeout does not retract the original input."""
        deadline = self._timeout if timeout is None else timeout
        if deadline <= 0:
            raise ValueError("timeout must be positive")
        if len(self._receipts) >= self._queue.maxsize:
            raise BufferError("too many pending input receipts")
        event = typed_input(text, submission_id=submission_id)
        waiter = self._receipts[event.event_id] = asyncio.get_running_loop().create_future()
        try:
            self._send(event)
            async with asyncio.timeout(deadline):
                receipt = await waiter
            if receipt is None:
                if self._error is not None:
                    raise self._error
                raise ConnectionError("session closed before input receipt")
            return receipt
        finally:
            self._receipts.pop(event.event_id, None)

    def send_result(self, command_id: str, status: str, *, code: str | None = None,
                    timestamp: float | None = None) -> str:
        """Queue one explicit simulator outcome for a delivered, uncancelled action."""
        if command_id not in self._pending_results:
            raise ValueError("no pending action for this command ID")
        event = command_result(command_id, status, code=code, timestamp=timestamp)
        event_id = self._send(event)
        self._pending_results.remove(command_id)
        return event_id

    async def wait_cancelled(self, command_id: str) -> None:
        """Watch a ready command without competing with the event consumer.

        Returns on explicit cancellation. Shutdown without cancellation raises
        ConnectionError. Use an asyncio timeout for the simulator's own deadline.
        """
        if command_id in self._cancelled:
            return
        if command_id not in self._ready:
            raise ValueError("expected a known ready command")
        if not self._closed:
            interrupt = self._interrupts.setdefault(command_id, asyncio.Event())
            await interrupt.wait()
        if command_id not in self._cancelled:
            raise ConnectionError("session closed before cancellation") from self._error

    async def stats(self):
        if self._peer is None or self._closed:
            raise RuntimeError("session is not open")
        return await self._peer.getStats()

    async def close(self):
        self._begin_shutdown()
        await asyncio.shield(self._shutdown)

    async def _finish_shutdown(self):
        try:
            await self._sink.stop()
            if self._peer is not None:
                await self._peer.close()
        finally:
            for track in self._tracks:
                track.stop()
            async with asyncio.TaskGroup() as group:
                for track in self._tracks:
                    closer = getattr(track, "aclose", None)
                    if closer:
                        group.create_task(closer())
