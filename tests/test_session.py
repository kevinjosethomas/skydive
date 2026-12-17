"""Offline protocol and encoder tests."""
import asyncio
import json
import struct
import unittest
from fractions import Fraction
from types import SimpleNamespace
from unittest.mock import patch

from av import VideoFrame
from aiortc.codecs.h264 import H264Encoder
from skydive import ActionSpace, SkydiveSession, ProtocolError, RemoteError, VideoInput, computer_actions, decode_batch
from skydive.command_stream import CommandStream
from skydive.frame_timing import FrameIndex, TimedH264Encoder, timing_nal


def batch(seq, *updates):
    return {"type": "computer.commands", "batch_seq": seq, "updates": list(updates)}


def ready(key, stamp, value="left"):
    return dict(op="ready", command_id=key, command={"type": "computer.text", "text": value},
                input_video_capture_ntp_ms=stamp)


def receipt(key, submission=None):
    return dict(type="input.accepted", client_event_id=key, delivery="inference_transport",
                submission_id=submission)


class FrameTests(unittest.TestCase):
    def test_session_vector_and_slice_position(self):
        stamp = 3_950_123_456_789
        nal = timing_nal(stamp, 0)
        self.assertEqual(nal[:3], bytes([6, 5, 40]))
        self.assertEqual(nal[-1], 128)
        for value in range(3):
            self.assertNotIn(bytes([0, 0, value]), nal)
        data = nal[1:-1].replace(bytes([0, 0, 3]), bytes([0, 0]))
        self.assertEqual(data[:18], bytes.fromhex("0528768bb58b6d65473fa68d5354494d4503"))
        seconds, fraction, micros, sentinel = struct.unpack(">IIQQ", data[18:])
        self.assertEqual((seconds, fraction, micros, sentinel), (3950123456, 3388729197, 0, 1 << 63))
        index = FrameIndex()
        enc = TimedH264Encoder(index, self.fail)
        parts = [bytes([103, 12]), bytes([104, 4]), bytes([101, 99, 11]), bytes([65, 20])]
        with patch.object(H264Encoder, "_encode_frame", return_value=iter(parts)):
            nals = list(enc._encode_frame(VideoFrame(64, 64), False))
        self.assertEqual(nals[:2] + nals[3:], parts)
        self.assertEqual(nals[2][:3], nal[:3])
        self.assertEqual(index.count, 1)

    def test_index_eviction_and_inflight_invalidation(self):
        index = FrameIndex()
        frame = VideoFrame(64, 64)
        frame.pts = 18
        with patch("time.monotonic_ns", return_value=index._start):
            stamps = [index.record(frame, 0).capture_ms for _ in range(65)]
        self.assertEqual(len(set(stamps)), 65)
        self.assertIsNone(index.lookup(stamps[0]))
        self.assertEqual(index.lookup(stamps[1]).pts, 18)
        index.invalidate()
        self.assertIsNone(index.lookup(stamps[1]))
        late = index.record(frame, 0)
        self.assertIsNone(index.lookup(late.capture_ms))

    def test_encoder_keeps_pts(self):
        enc = TimedH264Encoder(FrameIndex(), self.fail)
        frame = VideoFrame(64, 64)
        frame.pts, frame.time_base = 457, Fraction(1, 90000)
        packets, pts = enc.encode(frame, True)
        self.assertTrue(packets)
        self.assertEqual(pts, 457)


class Commands(unittest.TestCase):
    def setUp(self):
        self.stream = CommandStream()

    def collect(self, seq, *updates):
        return self.stream.collect(decode_batch(json.dumps(batch(seq, *updates))), False)

    def test_cancel_and_replay(self):
        self.collect(0, dict(op="begin", command_id="a"), dict(op="cancelled", command_id="a"))
        with self.assertRaises(ProtocolError):
            self.collect(1, ready("a", 123))

    def test_missing_batch(self):
        self.collect(12)
        with self.assertRaises(ProtocolError):
            self.collect(14)

    def test_no_speculative_execution(self):
        self.collect(0, dict(op="begin", command_id="a", command_type="computer.text"),
                     dict(op="delta", command_id="a", field="text", append="hello"))
        with self.assertRaises(ProtocolError):
            self.collect(1, dict(op="ready", command_id="a"))

    def test_delta_bounds_and_type(self):
        for kind, field, fragment in [("computer.ink", "points", ["p"] * 4097),
                                      ("computer.move", "text", "x"), ("computer.text", "text", "x"*8193)]:
            self.stream = CommandStream()
            self.collect(0, dict(op="begin", command_id="a", command_type=kind))
            with self.assertRaises(ProtocolError):
                self.collect(1, dict(op="delta", command_id="a", field=field, append=fragment))

    def test_limits_and_conflicting_preview(self):
        with self.assertRaises(ProtocolError):
            self.collect(1, *(ready(str(i), 123) for i in range(129)))
        self.collect(1, dict(op="begin", command_id="a", command_type="computer.move"))
        with self.assertRaises(ProtocolError):
            self.collect(2, ready("a", 123))


async def empty():
    if False:
        yield


class Session(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.sent = []
        self.client = SkydiveSession(None, ActionSpace({"computer.text": lambda c: c["text"]}),
                                    video=VideoInput(empty()), instruction="start")
        self.addAsyncCleanup(self.client.close)
        self.client._expected_session = "local"
        self.client._channel = SimpleNamespace(readyState="open", bufferedAmount=0,
                                               send=lambda message: self.sent.append(json.loads(message)))
        self.client.connected_at = 1
        self.receive(dict(type="session.created", session={"id": "local"}))
        self.client.send_text("start")
        self.ack(self.sent[-1])

    def receive(self, event):
        self.client._on_message(json.dumps(event))

    def ack(self, event):
        self.receive(receipt(event["event_id"], event["submission_id"]))

    def stamp(self):
        index = self.client.frames
        return index.record(VideoFrame(64, 64), index.generation).capture_ms

    async def test_receipt_isolation(self):
        self.receive(batch(1, ready("a", self.stamp())))
        stream = self.client.events()
        self.assertEqual((await anext(stream)).action, "left")
        result = self.client.send_result("a", "succeeded")
        task = asyncio.create_task(self.client.send_text_and_wait("turn"))
        await asyncio.sleep(0)
        self.receive(receipt(result))
        await asyncio.sleep(0)
        self.assertFalse(task.done())
        with self.assertRaises(RuntimeError):
            self.client.send_text("again")
        self.ack(self.sent[-1])
        self.assertEqual((await task).submission_id, self.sent[-1]["submission_id"])
        await stream.aclose()

    async def test_wrong_submission(self):
        key = self.client.send_text("right")
        self.receive(receipt(key, "other"))
        self.assertIsInstance(self.client._error, ProtocolError)

    async def test_timeout_without_replay(self):
        with self.assertRaises(TimeoutError):
            await self.client.send_text_and_wait("right", timeout=0.01)
        self.assertEqual(len(self.sent), 2)

    async def test_stale_and_unmapped(self):
        stamp = self.stamp()
        other = ready("b", stamp)
        other["command"] = {"type": "computer.other"}
        self.receive(batch(0, ready("a", stamp-1), other))
        stream = self.client.events()
        self.assertIsNone((await anext(stream)).action)
        self.assertEqual(self.sent[-1]["results"][0]["code"], "stale_context")
        self.assertIsNone((await anext(stream)).action)
        self.assertEqual(self.sent[-1]["results"][0]["code"], "invalid_command")
        self.assertIn("command.unmapped", [r.kind for r in self.client.lifecycle])
        await stream.aclose()

    async def test_safety_revokes_pending_and_queued(self):
        stamp = self.stamp()
        self.receive(batch(1, ready("a", stamp), ready("b", stamp), dict(op="begin", command_id="c")))
        stream = self.client.events()
        self.assertEqual((await anext(stream)).action, "left")
        self.receive(dict(type="computer.safety.started", check_id="guard"))
        await self.client.wait_cancelled("a")
        with self.assertRaises(ValueError):
            self.client.send_result("a", "succeeded")
        self.receive(dict(type="computer.safety.finished", check_id="guard", outcome="allowed"))
        self.receive(batch(2, ready("c", self.stamp()), ready("d", self.stamp(), "right")))
        self.assertIsNone((await anext(stream)).action)
        self.assertEqual((await anext(stream)).action, "right")
        await stream.aclose()

    async def test_blocked_delivery(self):
        self.receive(dict(type="computer.safety.started", check_id="guard"))
        self.receive(batch(1, ready("x", self.stamp())))
        self.assertIsInstance(self.client._error, ProtocolError)

    async def test_denial(self):
        self.receive(dict(type="computer.safety.started", check_id="guard"))
        self.receive(dict(type="computer.safety.finished", check_id="guard", outcome="denied"))
        self.assertIsInstance(self.client._error, ProtocolError)

    async def test_link_interruption(self):
        stamp = self.stamp()
        self.client._connection_changed("disconnected")
        self.receive(batch(1, ready("x", stamp)))
        self.client._connection_changed("connected")
        self.assertIsNone(self.client.frames.lookup(stamp))
        self.assertIsNone((await anext(self.client.events())).action)
        self.assertEqual(len([e for e in self.sent if e["type"] == "input.text.append"]), 1)

    async def test_tool_label_and_close(self):
        self.receive(dict(type="memory.update"))
        self.receive(dict(type="computer.label.updated", label={"text": "marker"}))
        self.assertEqual(self.client.label, "marker")
        self.receive(dict(type="tool.call", call_id="a"))
        self.assertEqual(self.sent[-1]["status"], "failed")
        self.receive(dict(type="closed", reason="server_closed"))
        self.assertTrue(self.client._closed)
        self.assertIsNone(self.client._error)

    async def test_peer_error_preserves_category(self):
        self.receive(dict(type="error", error={"code":"internal_error", "type":"service_unavailable_error",
                                               "message":"sensitive"}))
        self.assertIsInstance(self.client._error, RemoteError)
        self.assertEqual(self.client._error.code, "internal_error")
        self.assertNotIn("sensitive", str(self.client._error))

    async def test_unknown_event(self):
        self.receive(dict(type="unrecognized"))
        self.assertIsInstance(self.client._error, ProtocolError)

    async def test_proposals(self):
        self.client._space = computer_actions()
        stamp = self.stamp()
        commands = [
            dict(type="computer.move", x={"absolute": 12}, y={"relative": -1}),
            dict(type="computer.click", button="left"),
            dict(type="computer.drag", button="left"),
            dict(type="computer.release"),
            dict(type="computer.scroll", dx=2, dy=-4),
            dict(type="computer.text", text="private text"),
            dict(type="computer.label", text="private label"),
            dict(type="computer.press", character="A"),
            dict(type="computer.hold", key="command"),
            dict(type="computer.hotkey", name="undo"),
            dict(type="computer.sleep", ms=100),
            dict(type="computer.ink", tool="pen", points=["0,0", "63,63"]),
            dict(type="computer.annotations.clear"),
        ]
        self.receive(batch(1, *(dict(ready(str(i), stamp), command=cmd) for i, cmd in enumerate(commands))))
        stream = self.client.events()
        for cmd in commands:
            event = await anext(stream)
            self.assertEqual(event.action.kind, cmd["type"])
            self.assertNotIn("private", repr(event.action))
            self.client.send_result(event.update.command_id, "skipped", code="stale_context")
        await stream.aclose()

    async def test_invalid_picture_coordinate(self):
        self.client._space = computer_actions()
        self.receive(batch(1, dict(ready("ink", self.stamp()),
                                   command=dict(type="computer.ink", tool="pen", points=["64,63"]))))
        with self.assertRaises(ProtocolError):
            await anext(self.client.events())

    async def test_interruption_skips_queued(self):
        self.receive(batch(1, ready("old", self.stamp())))
        self.client.send_text("new task")
        self.assertEqual(self.sent[-1]["results"], [dict(command_id="old", status="skipped", code="stale_context")])
        self.ack(self.sent[-2])
        self.assertIsNone(self.client._error)

    async def test_invalid_messages(self):
        for message in (b"{}", "x"*65537, '{"type":"computer.commands","updates":[1]}',
                        '{"type":"computer.commands","updates":[{"input_video_capture_ntp_ms":false}]}'):
            with self.assertRaises(ProtocolError):
                self.client._decode_message(message)
