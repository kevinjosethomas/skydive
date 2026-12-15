"""Opt-in traffic between two controlled local peers without public ICE servers."""
import asyncio
import json
import sys
import unittest
from pathlib import Path

from skydive import (
    ActionSpace, Answer, AudioInput, Axis, AxisMode, Client, CloseReason, Move,
    Operation, ProtocolError, RemoteError, Scroll,
)

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "examples"))
from media_roundtrip import LocalPeer, Step, tone, trial


def heading(command):
    angle = command["heading"]
    if type(angle) is not int or not -180 <= angle <= 180:
        raise ValueError("invalid simulated heading")
    return angle


class PeerTests(unittest.IsolatedAsyncioTestCase):
    async def test_media_and_decision(self):
        for right, hz, dcid, binary, expected in (
            (True, 440, None, False, Step.RIGHT), (False, 440, 4, True, Step.LEFT),
            (True, 880, 4, False, Step.LEFT), (False, 880, None, True, Step.RIGHT),
        ):
            with self.subTest(right=right, hz=hz, dcid=dcid, binary=binary):
                action, _, _ = await trial(right, hz, dcid, binary)
                self.assertEqual(action, expected)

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
