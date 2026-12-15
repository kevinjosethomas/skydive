"""Opt-in traffic between two controlled local peers without public ICE servers."""
import asyncio
import json
import sys
import unittest
from pathlib import Path

from skydive import ActionSpace, Answer, AudioInput, Client, ProtocolError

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
