"""Outbound behavior on sample data, without opening a peer connection."""
import json
import unittest
from types import SimpleNamespace
from unittest.mock import Mock
from uuid import UUID

from skydive import ActionSpace, AudioInput, Client, ProtocolError
from skydive.outbound import command_result, typed_input


class Shapes(unittest.TestCase):
    def test_input(self):
        msg = typed_input('雪 / 🧭\n\t"test"\\end', submission_id="sample")
        self.assertEqual(UUID(msg.event_id).version, 4)
        self.assertEqual(msg.event_id, msg.event_id.upper())
        self.assertNotIn("sample", repr(msg))
        self.assertIn(r"\/", msg.text)
        self.assertEqual(json.loads(msg.text), {
            "type": "input.text.append", "source": "typed", "event_id": msg.event_id,
            "text": '雪 / 🧭\n\t"test"\\end', "submission_id": "sample",
        })
        second = typed_input("test")
        self.assertNotEqual(msg.event_id, second.event_id)
        self.assertNotIn("submission_id", json.loads(second.text))

    def test_result(self):
        msg = command_result("sim", "succeeded", timestamp=12.375)
        self.assertEqual(json.loads(msg.text), {
            "type": "computer.command.results", "event_id": msg.event_id,
            "results": [{"command_id": "sim", "status": "succeeded", "timestamp": 12.375}],
        })
        other = command_result("sim", "example", code="sim-only")
        self.assertEqual(json.loads(other.text)["results"][0]["code"], "sim-only")

    def test_timestamp_spelling(self):
        for number, token in [(0.1, "0.10000000000000001"), (12.0, "12"), (-0.0, "-0")]:
            message = command_result("test", "succeeded", timestamp=number)
            self.assertEqual(json.loads(message.text, parse_float=str, parse_int=str)
                             ["results"][0]["timestamp"], token)

    def test_invalid_input(self):
        for bad in (None, 3, True, "\ud800"):
            with self.assertRaises(ProtocolError):
                typed_input(bad)
        for bad in (float("inf"), float("nan"), True, 10**400, "abc"):
            with self.assertRaises(ProtocolError):
                command_result("test", "succeeded", timestamp=bad)
        with self.assertRaises(ProtocolError):
            command_result("test", "example", timestamp=1.0)


async def no_audio():
    for frame in ():
        yield frame


class SendPolicy(unittest.IsolatedAsyncioTestCase):
    async def test_queue_limits_and_retries(self):
        client = Client(None, ActionSpace({"sim": lambda c: 0}), audio=AudioInput(no_audio()))
        self.addAsyncCleanup(client.close)
        with self.assertRaises(ConnectionError):
            client.send_text("early")
        client.connected_at = 1
        channel = client._channel = SimpleNamespace(readyState="open", bufferedAmount=0, send=Mock())
        with self.assertRaises(ValueError):
            client.send_text("雪" * 23000)
        client._on_message(json.dumps({"type": "computer.commands", "batch_seq": 0, "updates": [
            {"command_id": "id", "op": "ready", "command": {"type": "sim"}},
        ]}))
        with self.assertRaises(ValueError):
            client.send_result("id", "succeeded")
        stream = client.events()
        self.assertEqual((await anext(stream)).action, 0)
        await stream.aclose()
        channel.bufferedAmount = 1048576
        with self.assertRaises(BufferError):
            client.send_result("id", "succeeded")
        channel.send.assert_not_called()
        channel.bufferedAmount = 0
        client.send_result("id", "succeeded")
        channel.send.assert_called_once()
        with self.assertRaises(ValueError):
            client.send_result("id", "succeeded")
        await client.close()
        with self.assertRaises(ConnectionError):
            client.send_text("late")
