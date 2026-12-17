"""Opt-in traffic between two controlled local peers without public ICE servers."""
import asyncio
import json
import sys
import unittest
from pathlib import Path

from aiortc import RTCSessionDescription
from aiortc.sdp import SessionDescription

from skydive import (
    ActionSpace, Answer, AudioInput, Axis, AxisMode, Client, CloseReason, Move, VideoInput,
    Operation, ProtocolError, RemoteError, Scroll,
)

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "examples"))
from media_roundtrip import LocalPeer, Step, frames, tone, trial


def heading(command):
    angle = command["heading"]
    if type(angle) is not int or not -180 <= angle <= 180:
        raise ValueError("invalid simulated heading")
    return angle


class PeerTests(unittest.IsolatedAsyncioTestCase):
    async def test_media_and_decision(self):
        for right, hz, dcid, binary, expected in (
            (True, 440, 0, False, Step.RIGHT), (False, 440, 0, True, Step.LEFT),
            (True, 440, None, False, Step.RIGHT), (False, 440, 4, True, Step.LEFT),
            (True, 880, 4, False, Step.LEFT), (False, 880, None, True, Step.RIGHT),
        ):
            with self.subTest(right=right, hz=hz, dcid=dcid, binary=binary):
                action, _, _ = await trial(right, hz, dcid, binary)
                self.assertEqual(action, expected)

    async def test_duplex_media_without_playback(self):
        peer = LocalPeer()
        self.addAsyncCleanup(peer.peer.close)
        return_audio = AudioInput(tone(440))
        self.addAsyncCleanup(return_audio.aclose)
        peer.peer.addTrack(return_audio)
        consumed = asyncio.Event()

        async def signal(offer):
            # Observe the receiver before the SDK starts consuming its audio.
            @client._peer.on("track")
            def observe(track):
                receive = track.recv

                async def counted():
                    frame = await receive()
                    consumed.set()
                    return frame

                track.recv = counted

            return await peer.signal(offer)

        client = Client(signal, ActionSpace({"computer.move": Move.parse}), audio=AudioInput(tone(880)))
        async with asyncio.timeout(10), client:
            await asyncio.gather(consumed.wait(), peer.tracks["audio"].recv())

    async def test_independently_configured_channel_zero(self):
        peer = LocalPeer()
        self.addAsyncCleanup(peer.peer.close)
        # Set up the other side before the offer. Do not mirror client options.
        channel = peer.peer.createDataChannel("", negotiated=True, id=0)
        incoming = asyncio.Queue()
        channel.on("message", incoming.put_nowait)
        announced = asyncio.Event()

        @channel.on("open")
        def opened():
            channel.send('{"type":"session.created","session":{"id":"synthetic"}}')
            announced.set()

        async def signal(offer):
            self.assertEqual((offer.label, offer.channel_id), ("", 0))
            await peer.peer.setRemoteDescription(RTCSessionDescription(sdp=offer.sdp, type="offer"))
            await peer.peer.setLocalDescription(await peer.peer.createAnswer())
            answer = SessionDescription.parse(peer.peer.localDescription.sdp)
            audio, video, _ = answer.media
            self.assertEqual({c.mimeType.lower() for c in audio.rtp.codecs}, {"audio/opus"})
            self.assertEqual({c.mimeType.lower() for c in video.rtp.codecs}, {"video/h264", "video/rtx"})
            return Answer(peer.peer.localDescription.sdp)

        async with asyncio.timeout(10):
            async with Client(signal, ActionSpace({"computer.move": Move.parse}),
                              audio=AudioInput(tone(550)), video=VideoInput(frames(True), fps=20),
                              wait_for_session=True) as client:
                self.assertTrue(announced.is_set())
                self.assertEqual(client.session.session_id, "synthetic")
                self.assertEqual(set(peer.tracks), {"audio", "video"})
                await asyncio.gather(*(track.recv() for track in peer.tracks.values()))
                submitted = client.send_text("step")
                self.assertEqual(json.loads(await incoming.get())["event_id"], submitted)
                self.assertIsNone(peer.channel, "unexpected in-band channel")

    async def test_input_receipt_while_consuming_actions(self):
        peer = LocalPeer()
        self.addAsyncCleanup(peer.peer.close)
        incoming = asyncio.Queue()
        async with asyncio.timeout(8):
            async with Client(peer.signal, ActionSpace({"computer.move": Move.parse}),
                              audio=AudioInput(tone(320))) as client:
                await peer.open.wait()
                peer.channel.on("message", incoming.put_nowait)
                waiter = asyncio.create_task(client.send_text_and_wait("step", submission_id="sim"))
                event = json.loads(await incoming.get())
                receipt = {"type": "input.accepted", "delivery": "inference_transport",
                           "client_event_id": "other", "submission_id": "sim"}
                peer.channel.send(json.dumps(receipt))
                peer.channel.send(json.dumps({"type": "computer.commands", "batch_seq": 1,
                    "updates": [{"op": "ready", "command_id": "step", "command": {
                        "type": "computer.move", "x": {"relative": 1}, "y": {"relative": 0},
                    }}]}))
                actions = client.actions()
                self.assertEqual((await anext(actions)).x.value, 1)
                self.assertFalse(waiter.done())
                receipt["client_event_id"] = event["event_id"]
                peer.channel.send(json.dumps(receipt))
                accepted = await waiter
                self.assertEqual(accepted.client_event_id, event["event_id"])
                self.assertEqual(accepted.submission_id, "sim")
                self.assertEqual(client.ignored_events, 1)
                await actions.aclose()

    async def test_typed_input_and_result(self):
        peer = LocalPeer()
        self.addAsyncCleanup(peer.peer.close)
        incoming = asyncio.Queue()
        async with asyncio.timeout(8):
            async with Client(peer.signal, ActionSpace({"computer.move": Move.parse}),
                              audio=AudioInput(tone(550)), channel_id=4) as client:
                await peer.open.wait()
                peer.channel.on("message", incoming.put_nowait)
                submitted = client.send_text("step / 雪", submission_id="sample")
                raw = await incoming.get()
                self.assertIsInstance(raw, str)
                self.assertEqual(json.loads(raw), {
                    "type": "input.text.append", "event_id": submitted, "text": "step / 雪",
                    "source": "typed", "submission_id": "sample",
                })
                peer.channel.send(json.dumps({"type": "computer.commands", "batch_seq": 1,
                    "updates": [{"op": "ready", "command_id": "step", "command": {
                        "type": "computer.move", "x": {"relative": 2}, "y": {"relative": -1},
                    }}]}))
                stream = client.events()
                event = await anext(stream)
                self.assertEqual((event.action.x.value, event.action.y.value), (2, -1))
                self.assertTrue(incoming.empty())
                sent = client.send_result(event.update.command_id, "succeeded", timestamp=12.375)
                self.assertNotEqual(sent, submitted)
                feedback = await incoming.get()
                self.assertIsInstance(feedback, str)
                self.assertEqual(json.loads(feedback), {
                    "type": "computer.command.results", "event_id": sent, "results": [
                        {"command_id": "step", "status": "succeeded", "timestamp": 12.375},
                    ],
                })
                await stream.aclose()

    async def test_interruption_after_delivery(self):
        peer = LocalPeer()
        self.addAsyncCleanup(peer.peer.close)
        actions = ActionSpace({"computer.move": Move.parse, "computer.scroll": Scroll.parse})

        def send(seq, *updates):
            peer.channel.send(json.dumps({
                "type": "computer.commands", "batch_seq": seq, "updates": updates,
            }).encode())

        async with asyncio.timeout(8):
            async with Client(peer.signal, actions, audio=AudioInput(tone(550))) as client:
                await peer.open.wait()
                send(1, {"op": "ready", "command_id": "move",
                         "command": {"type": "computer.move", "x": {"absolute": 15},
                                     "y": {"relative": -7}}})
                events = client.events()
                event = await anext(events)
                self.assertEqual(event.action, Move(Axis(AxisMode.ABSOLUTE, 15),
                                                    Axis(AxisMode.RELATIVE, -7)))
                waiter = asyncio.create_task(client.wait_cancelled(event.update.command_id))
                send(2, {"op": "cancelled", "command_id": "other"},
                     {"op": "ready", "command_id": "scroll",
                      "command": {"type": "computer.scroll", "dx": -1, "dy": 2}})
                self.assertEqual((await anext(events)).update.command_id, "other")
                self.assertEqual((await anext(events)).action, Scroll(-1, 2))
                self.assertFalse(waiter.done())
                send(3, {"op": "cancelled", "command_id": "move"})
                await waiter
                with self.assertRaises(ValueError):
                    client.send_result("move", "succeeded")
                self.assertEqual((await anext(events)).update.op, Operation.CANCELLED)
                await events.aclose()

    async def test_peer_advertises_simulation_action(self):
        peer = LocalPeer()
        self.addAsyncCleanup(peer.peer.close)

        async def signal(offer):
            self.assertEqual(offer.requested_actions, ("sim.heading",))
            answer = await peer.signal(offer)
            return Answer(answer.sdp, ("sim.heading",))

        async with asyncio.timeout(8):
            async with Client(signal, ActionSpace({"sim.heading": heading}),
                              audio=AudioInput(tone(550)), require_native_actions=True) as client:
                await peer.open.wait()
                await peer.tracks["audio"].recv()
                self.assertEqual(set(peer.tracks), {"audio"})
                peer.channel.send(json.dumps({
                    "type": "computer.commands", "batch_seq": 3,
                    "updates": [
                        {"op": "begin", "command_id": "turn"},
                        {"op": "ready", "command_id": "turn",
                         "command": {"type": "sim.heading", "heading": -30}},
                    ],
                }))
                actions = client.actions()
                self.assertEqual(await anext(actions), -30)
                await actions.aclose()

    async def test_session_creation_gate(self):
        for early in (False, True):
            peer = LocalPeer()
            async def announce():
                await peer.open.wait()
                session = {"type": "session.created", "session": {"id": "synthetic", "state_revision": 9}}
                batch = {"type": "computer.commands", "batch_seq": 1, "updates": []}
                peer.channel.send(json.dumps(batch if early else session))

            task = asyncio.create_task(announce())
            client = Client(peer.signal, ActionSpace({"sim.heading": heading}),
                            audio=AudioInput(tone(500)), wait_for_session=True, timeout=5)
            try:
                if early:
                    with self.assertRaisesRegex(ProtocolError, "batch before"):
                        async with client:
                            self.fail("unexpectedly opened")
                else:
                    async with client:
                        self.assertEqual(client.session.state_revision, 9)
                        self.assertNotIn("synthetic", repr(client.session))
                        self.assertIsNotNone(client.channel_opened_at)
                        self.assertIsNotNone(client.session_created_at)
                await task
            finally:
                task.cancel()
                await peer.peer.close()

    async def test_media_stats_survive_early_remote_error(self):
        peer = LocalPeer()
        self.addAsyncCleanup(peer.peer.close)
        client = Client(peer.signal, ActionSpace({"sim.heading": heading}),
                        audio=AudioInput(tone(440)), video=VideoInput(frames(True)))
        self.assertEqual(await client.media_stats(), {})
        async with asyncio.timeout(10):
            with self.assertRaises(RemoteError):
                async with client:
                    await peer.open.wait()
                    peer.channel.send('{"type":"session.created","session":{"id":"private-example"}}')
                    await asyncio.gather(*(track.recv() for track in peer.tracks.values()))
                    peer.channel.send('{"type":"error","error":{"code":"example","message":"private-detail"}}')
                    await anext(client.actions())
            self.assertGreaterEqual(client.remote_error_at, client.session_created_at)
            stats = await client.media_stats()
            self.assertEqual(set(stats), {"audio", "video"})
            for stream in stats.values():
                self.assertGreater(stream.packets_sent, 0)
                self.assertGreater(stream.bytes_sent, 0)
            self.assertNotIn("private", repr(stats))

    async def test_receiver_reports_are_distinct_from_local_counters(self):
        peer = LocalPeer()
        self.addAsyncCleanup(peer.peer.close)
        async with asyncio.timeout(10):
            async with Client(peer.signal, ActionSpace({"sim.heading": heading}),
                              audio=AudioInput(tone(440))) as client:
                await peer.tracks["audio"].recv()
                while not (await client.media_stats())["audio"].receiver_report_seen:
                    await asyncio.sleep(0.05)
            self.assertTrue((await client.media_stats())["audio"].receiver_report_seen)
            self.assertIsNone(client.remote_error_at)

    async def test_remote_shutdown_while_waiting(self):
        for failed in (False, True):
            with self.subTest(failed=failed):
                peer = LocalPeer()
                self.addAsyncCleanup(peer.peer.close)
                source = AudioInput(tone(400))
                async with asyncio.timeout(8):
                    async with Client(peer.signal, ActionSpace({"sim.heading": heading}),
                                      audio=source) as client:
                        await peer.open.wait()
                        actions = client.actions()
                        reader = asyncio.create_task(anext(actions))
                        await asyncio.sleep(0)
                        if failed:
                            peer.channel.send(json.dumps({"type": "error", "error": {
                                "code": "example", "message": "synthetic",
                            }}))
                            with self.assertRaises(RemoteError) as error:
                                await reader
                            self.assertEqual(error.exception.code, "example")
                            self.assertIsNone(client.session_closed)
                        else:
                            peer.channel.send(b'{"type":"session.closed","reason":"server_closed"}')
                            with self.assertRaises(StopAsyncIteration):
                                await reader
                            self.assertEqual(client.session_closed.reason, CloseReason.SERVER_CLOSED)
                        self.assertEqual(client.ignored_events, 0)
                    self.assertEqual(source.readyState, "ended")

    async def test_terminal_event_during_setup(self):
        peer = LocalPeer()
        self.addAsyncCleanup(peer.peer.close)

        async def close_early():
            await peer.open.wait()
            peer.channel.send('{"type":"session.closed","reason":"expired"}')

        async with asyncio.timeout(8):
            sender = asyncio.create_task(close_early())
            client = Client(peer.signal, ActionSpace({"sim.heading": heading}),
                            audio=AudioInput(tone(500)), wait_for_session=True)
            try:
                with self.assertRaisesRegex(ConnectionError, "expired"):
                    async with client:
                        self.fail("unexpectedly opened")
                self.assertEqual(client.session_closed.reason, CloseReason.EXPIRED)
                await sender
            finally:
                sender.cancel()

    async def test_invalid_event_closes_without_reader(self):
        peer = LocalPeer()
        self.addAsyncCleanup(peer.peer.close)
        stopped = asyncio.Event()
        source = AudioInput(tone(320))
        source.on("ended", stopped.set)
        async with asyncio.timeout(8):
            async with Client(peer.signal, ActionSpace({"sim.heading": heading}), audio=source) as client:
                await peer.open.wait()
                await peer.tracks["audio"].recv()
                peer.channel.send("not a JSON event")
                await stopped.wait()
                self.assertEqual(source.readyState, "ended")
                with self.assertRaises(ProtocolError):
                    await anext(client.actions())


if __name__ == "__main__":
    unittest.main()
