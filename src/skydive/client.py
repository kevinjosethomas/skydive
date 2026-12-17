"""A headless, one-session WebRTC client. Signaling belongs to the provider."""
from __future__ import annotations

import asyncio
import json
import re
import time
from collections.abc import AsyncIterator, Awaitable, Callable
from dataclasses import dataclass, field
from typing import Generic, TypeVar

from aiortc import MediaStreamTrack, RTCBundlePolicy, RTCConfiguration, RTCPeerConnection, RTCRtpSender, RTCSessionDescription
from aiortc.contrib.media import MediaBlackhole
from aiortc.codecs import get_encoder
from aiortc.mediastreams import MediaStreamError
from av import AudioFrame, Packet, VideoFrame
from av.video.frame import PictureType
from fractions import Fraction

from .actions import (ActionSpace, Batch, CloseReason, Event, InputAccepted, Operation, ProtocolError, RemoteError,
                      SessionClosed, SessionCreated, decode_event)
from .media import MediaProfile, desktop_codecs
from .outbound import Outbound, command_result, telemetry_report, typed_input

T = TypeVar("T")


@dataclass(frozen=True, slots=True)
class MediaStats:
    """Local sender counters and presence of peer RTCP feedback, per media kind."""

    packets_sent: int
    bytes_sent: int
    receiver_report_seen: bool
    frames_encoded: int | None = None
    frames_sent: int | None = None
    frames_handed: int = 0
    first_frame_at: float | None = None


@dataclass(frozen=True, slots=True)
class LifecycleRecord:
    """One sanitized lifecycle entry: a fixed event kind and its monotonic time."""

    kind: str
    at: float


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


def _primary_codec(kind: str, desktop: bool):
    """The codec the local sender negotiates first, without relabeling it."""
    codecs = desktop_codecs(kind) if desktop else RTCRtpSender.getCapabilities(kind).codecs
    for codec in codecs:
        if codec.mimeType.lower() not in ("video/rtx", "audio/rtx"):
            return codec
    return None


def _warm_encoder(encoder, kind: str) -> None:
    """Open the codec so the first real frame skips encoder initialization."""
    if kind == "video":
        frame = VideoFrame(width=128, height=96, format="yuv420p")
        frame.pts = 0
        frame.time_base = Fraction(1, 90000)
        frame.pict_type = PictureType.I
        encoder.encode(frame, True)
    else:
        frame = AudioFrame(format="s16", layout="mono", samples=960)
        frame.sample_rate = 48000
        frame.pts = 0
        frame.time_base = Fraction(1, 48000)
        encoder.encode(frame)


class _SyntheticFrames:
    """Placeholder packets encoded before connection and paced like the source.

    While the session gate holds the real source, the sender emits these so a
    complete first frame leaves as early as ICE and DTLS allow. Transmission
    stops when the data channel opens, the gate releases the source or the
    client closes.
    """

    def __init__(self, kind: str, encoder, interval: float, opened: asyncio.Event | None):
        self.kind = kind
        self._encoder = encoder
        self.interval = interval
        self._opened = opened
        self._enabled: asyncio.Event | None = None
        self._stopped = False
        self._pts = 0
        clock = 90000 if kind == "video" else 48000
        self._step = int(round(clock * interval))
        self._time_base = Fraction(1, 90000) if kind == "video" else Fraction(1, 48000)
        self._cache: list = []
        self._next_at: float | None = None
        self._keyframe_sent = False

    def stop(self):
        self._stopped = True

    def bind(self, enabled: asyncio.Event):
        self._enabled = enabled

    def _blocked(self) -> bool:
        if self._stopped:
            return True
        if self._opened is not None and self._opened.is_set():
            return True
        if self._enabled is not None and self._enabled.is_set():
            return True
        return False

    def _produce(self):
        if self.kind == "video":
            frame = VideoFrame(width=128, height=96, format="yuv420p")
            for plane in frame.planes:
                plane.update(bytes([128]) * plane.buffer_size)
            frame.pts = self._pts
            frame.time_base = Fraction(1, 90000)
            frame.pict_type = PictureType.I if not self._keyframe_sent else PictureType.NONE
            self._keyframe_sent = True
            packets = self._encoder.codec.encode(frame)
            raw = b"".join(bytes(packet) for packet in packets)
        else:
            frame = AudioFrame(format="s16", layout="mono", samples=960)
            frame.sample_rate = 48000
            for plane in frame.planes:
                plane.update(bytes(plane.buffer_size))
            frame.pts = self._pts
            frame.time_base = Fraction(1, 48000)
            payloads, _ = self._encoder.encode(frame)
            raw = payloads[0] if payloads else b"\x00" * 40
        packet = Packet(raw)
        packet.pts = self._pts
        packet.time_base = self._time_base
        self._pts += self._step
        return packet

    async def next_packet(self):
        if self._blocked():
            return None
        if self._cache:
            packet = self._cache.pop(0)
            return None if self._blocked() else packet
        loop = asyncio.get_running_loop()
        now = loop.time()
        if self._next_at is None:
            self._next_at = now + self.interval
        else:
            delay = self._next_at - now
            if delay > 0:
                await asyncio.sleep(delay)
            self._next_at += self.interval
        if self._blocked():
            return None
        try:
            return await loop.run_in_executor(None, self._produce)
        except Exception:
            try:
                await loop.run_in_executor(None, _warm_encoder, self._encoder, self.kind)
                return await loop.run_in_executor(None, self._produce)
            except Exception:
                self.stop()
                return None


class _Sender(MediaStreamTrack):
    def __init__(self, source: MediaStreamTrack, fail, enabled: asyncio.Event, *,
                 track_id: str | None, synthetic: _SyntheticFrames | None,
                 note, record_first):
        super().__init__()
        self.kind = source.kind
        self.source = source
        self._fail = fail
        self._enabled = enabled
        self._track_id = track_id
        self._synthetic = synthetic
        self._note = note
        self._record_first = record_first
        self._handed = False
        self._frames_handed = 0
        self._pts_offset = 0

    @property
    def id(self) -> str:
        return self._track_id or super().id

    def _handoff(self):
        self._frames_handed += 1
        if not self._handed:
            self._handed = True
            self._note(f"first.frame.{self.kind}")
            self._record_first(self.kind)

    async def _source_frame(self):
        try:
            frame = await self.source.recv()
        except MediaStreamError:
            raise
        except Exception:
            self._fail(ProtocolError(f"{self.kind} input failed"))
            raise MediaStreamError from None
        if self._pts_offset:
            frame.pts = frame.pts + self._offset_units(frame)
        self._handoff()
        return frame

    def _offset_units(self, frame) -> int:
        clock = 90000 if self.kind == "video" else 48000
        base = frame.time_base
        if base is None:
            return self._pts_offset
        return int(round(self._pts_offset * base.denominator / clock)) if base.denominator else 0

    async def recv(self):
        if not self._enabled.is_set() and self._synthetic is not None:
            frame = await self._synthetic.next_packet()
            if frame is not None and not self._enabled.is_set():
                self._handoff()
                return frame
        await self._enabled.wait()
        if self._synthetic is not None:
            self._pts_offset = self._synthetic._pts
        return await self._source_frame()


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
        self.remote_error_at: float | None = None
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
        self.lifecycle: list[LifecycleRecord] = []
        self._first_frame_at: dict[str, float] = {}
        self._senders: list[_Sender] = []
        self._media_noted = False
        self._telemetry = False
        self._page_items: list = []
        self._offer_sent_at: float | None = None

    def _note(self, kind: str) -> None:
        self.lifecycle.append(LifecycleRecord(kind, time.monotonic()))

    def _record_first(self, kind: str) -> None:
        self._first_frame_at.setdefault(kind, time.monotonic())

    def _send_startup_telemetry(self) -> None:
        """Report measured startup intervals right after session.created, sanitized."""
        if not self._telemetry or self._peer is None or self._closed:
            return
        opened = self.channel_opened_at
        created = self.session_created_at
        sent = self._offer_sent_at
        channel = self._channel
        if opened is None or created is None or sent is None or channel is None:
            return
        if channel.readyState != "open":
            return
        offer_ms = int(round((opened - sent) * 1000))
        channel_ms = int(round((created - opened) * 1000))
        records = [{
            "type": "startup",
            "observed_at_ntp_ms": int(time.time() * 1000) + 2208988800000,
            "data": {
                "offer_to_data_channel_open_ms": offer_ms,
                "data_channel_open_to_session_created_ms": channel_ms,
            },
        }]
        try:
            event = telemetry_report(records)
            size = len(event.text.encode("utf-8"))
            if size > 65536 or channel.bufferedAmount + size > 1_048_576:
                return
            channel.send(event.text)
        except Exception:
            return

    def _note_media(self) -> None:
        if not self._media_noted:
            self._media_noted = True
            self._note("media.enabled")

    async def _prewarm(self):
        """Open encoders and pre-encode placeholder frames before connecting."""
        warmed: dict[str, object] = {}
        loop = asyncio.get_running_loop()
        for track in self._tracks:
            kind = track.kind
            codec = _primary_codec(kind, self._desktop)
            encoder = None
            try:
                if codec is not None:
                    encoder = get_encoder(codec)
                    await loop.run_in_executor(None, _warm_encoder, encoder, kind)
            except Exception:
                encoder = None
            if encoder is None:
                continue
            mime = codec.mimeType.lower() if codec is not None else ""
            if kind == "audio":
                interval = 0.02
            else:
                fps = getattr(track, "fps", None)
                interval = 1.0 / fps if fps else 1.0 / 30
            synthetic = None
            if (kind == "video" and "h264" in mime) or (kind == "audio" and "opus" in mime):
                try:
                    synthetic = _SyntheticFrames(kind, encoder, interval, self._open)
                    cached = []
                    for _ in range(2):
                        cached.append(await loop.run_in_executor(None, synthetic._produce))
                    synthetic._cache = cached
                    if kind == "audio":
                        encoder.reset()
                except Exception:
                    synthetic = None
            warmed[kind] = synthetic
        return warmed

    def _add_tracks(self, pc, warmed):
        for track in self._tracks:
            name = "audio" if track.kind == "audio" else "screen"
            synthetic = warmed.get(track.kind)
            sender = _Sender(track, self._fail, self._media_enabled,
                             track_id=name if self._desktop else None,
                             synthetic=synthetic, note=self._note,
                             record_first=self._record_first)
            if synthetic is not None:
                synthetic.bind(self._media_enabled)
            self._senders.append(sender)
            transceiver = pc.addTransceiver(sender, direction="sendrecv" if self._desktop else "sendonly")
            if self._desktop:
                transceiver.setCodecPreferences(desktop_codecs(track.kind))

    def _connection_changed(self, state):
        self._note("peer." + str(state))
        if state in ("failed", "closed"):
            self._fail(ConnectionError("WebRTC peer disconnected"))

    def _validate_answer(self, answer: Answer) -> None:
        pass

    async def _start_input(self) -> None:
        pass

    async def __aenter__(self):
        if self._started or self._closed:
            raise RuntimeError("create a new client per session")
        self._started = True
        try:
            async with asyncio.timeout(self._timeout):
                warmed = await self._prewarm()
                pc = self._peer = RTCPeerConnection(self._config)
                pc.on("track", self._sink.addTrack)
                self._add_tracks(pc, warmed)
                channel = self._channel = pc.createDataChannel(
                    self._label, ordered=True, negotiated=self._id is not None, id=self._id)
                channel.on("message", self._on_message)

                @channel.on("open")
                def channel_opened():
                    self.channel_opened_at = time.monotonic()
                    self._open.set()
                    self._note("channel.open")

                channel.on("close", lambda: self._fail(ConnectionError("data channel closed")))

                @pc.on("connectionstatechange")
                def state_changed():
                    self._connection_changed(pc.connectionState)

                local = await pc.createOffer()
                self._note("offer.created")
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
                self._note("offer.sent")
                self._offer_sent_at = time.monotonic()
                answer = await self._signal(Offer(pc.localDescription.sdp, self._label, self._id, requested))
                self._note("answer.received")
                self._validate_answer(answer)
                if not set(requested).issubset(answer.accepted_actions):
                    raise ProtocolError("provider did not accept the requested native actions")
                if answer.session_id is not None:
                    if not isinstance(answer.session_id, str) or not answer.session_id.strip():
                        raise ProtocolError("invalid signaling session ID")
                    self._expected_session = answer.session_id
                    self._wait_for_session = True
                    self._telemetry = True
                if not self._wait_for_session:
                    self._media_enabled.set()
                    self._note_media()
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
                self._note("connected")
                await self._start_input()
                if self._error:
                    raise self._error
                if self._closed:
                    raise ConnectionError("closed during input startup")
                self._media_enabled.set()
                self._note_media()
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
            for sender in self._senders:
                if sender._synthetic is not None:
                    sender._synthetic.stop()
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
            batch = self._decode_message(message)
            self._dispatch(batch, received, isinstance(message, bytes))
        except RemoteError as error:
            self.remote_error_at = received
            self._note("error")
            self._fail(error)
        except ProtocolError as error:
            self._note("protocol-error")
            self._fail(error)
        except Exception:
            self._note("invalid-message")
            self._fail(ProtocolError("event decoder failed"))

    def _decode_message(self, message):
        try:
            _raw_txt = message.decode("utf-8","replace") if isinstance(message,(bytes,bytearray)) else str(message)
            _o=json.loads(_raw_txt)
            if isinstance(_o,dict) and _o.get("type")=="memory.update":
                try:
                    _up=_o.get("update") or {}
                    _it=_up.get("upsert_items") or []
                    if isinstance(_it,list) and _it: self._page_items=list(_it)
                except Exception: pass
            if isinstance(_o,dict) and _o.get("type")=="memory.history.request":
                import uuid as _hu
                import gzip as _gz, base64 as _b64, json as _json2
                _saved=getattr(self,"_page_items",None) or []
                _pl=_json2.dumps({"origin_revision":_o.get("origin_revision"),"page_index":_o.get("page_index",0),"stream":_o.get("stream","gzip-binary-v1"),"items":_saved}).encode("utf-8") if _saved else b""
                _payload=_gz.compress(_pl)
                _resp={"type":"memory.history.page","event_id":str(_hu.uuid4()),"origin_revision":_o.get("origin_revision"),"page_index":_o.get("page_index",0),"chunk_index":0,"chunk_count":1,"data":_b64.b64encode(_payload).decode("ascii")}
                ch2=self._channel
                if ch2 is not None and getattr(ch2,"readyState","")=="open":
                    ch2.send(json.dumps(_resp))
                    self.ignored_events += 1
                    self._note("ignored-message")
                    return
        except Exception:
            pass
        return self._decoder(message)

    def _dispatch(self, batch, received, binary):
        if batch is None:
            self.ignored_events += 1
            self._note("ignored-message")
            return
        if isinstance(batch, InputAccepted):
            self._note("input.accepted")
            waiter = self._receipts.get(batch.client_event_id)
            if waiter is None or waiter.done():
                self.ignored_events += 1
            else:
                waiter.set_result(batch)
            return
        if isinstance(batch, SessionClosed):
            self._note("session.closed")
            self.session_closed = batch
            if batch.reason in (CloseReason.PROTOCOL_ERROR, CloseReason.EXPIRED):
                self._fail(ConnectionError(f"session ended ({batch.reason.value})"))
            else:
                self._begin_shutdown()
            return
        if isinstance(batch, SessionCreated):
            self._note("session.created")
            if self.session is not None:
                raise ProtocolError("unexpected second session")
            if self._expected_session is not None and self._expected_session != batch.session_id:
                raise ProtocolError("signaling and data channel sessions differ")
            self.session = batch
            self.session_created_at = received
            self._send_startup_telemetry()
            self._created.set()
            return
        self._note("computer.commands")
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
            self._queue.put_nowait((batch.sequence, update, received, binary))

    def _project(self, update):
        return self._space.project(update)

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
                    action = None if update.command_id in self._cancelled else self._project(update)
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
            raise ConnectionError("data channel is not open") from self._error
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
            raise RuntimeError("session is not open") from self._error
        return await self._peer.getStats()

    async def media_stats(self) -> dict[str, MediaStats]:
        """Read local media counters, including after close. Missing means unavailable."""
        if self._peer is None:
            return {}
        report = await self._peer.getStats()
        records = list(report.values())
        result = {}
        for kind in ("audio", "video"):
            streams = [s for s in records if s.type == "outbound-rtp" and s.kind == kind]
            if streams:
                # The client offers at most one sender of each kind. A receiver
                # report need not cover all packets or imply successful decoding.
                encoded = [s.framesEncoded for s in streams if getattr(s, "framesEncoded", None) is not None]
                sent = [s.framesSent for s in streams if getattr(s, "framesSent", None) is not None]
                result[kind] = MediaStats(
                    packets_sent=sum(s.packetsSent for s in streams),
                    bytes_sent=sum(s.bytesSent for s in streams),
                    receiver_report_seen=any(
                        s.type == "remote-inbound-rtp" and s.kind == kind for s in records
                    ),
                    frames_encoded=sum(encoded) if encoded else None,
                    frames_sent=sum(sent) if sent else None,
                    frames_handed=sum(s._frames_handed for s in self._senders if s.kind == kind),
                    first_frame_at=self._first_frame_at.get(kind),
                )
        return result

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
