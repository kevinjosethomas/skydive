import asyncio
import json
import unittest
from types import SimpleNamespace

from skydive import ActionSpace, AudioInput, Client, InputAccepted, ProtocolError, RemoteError, decode_event


def receipt(event_id, **extra):
    return json.dumps({"type": "input.accepted", "delivery": "inference_transport",
                       "client_event_id": event_id, **extra})


async def no_audio():
    for frame in ():
        yield frame


class ReceiptTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.client = Client(None, ActionSpace({"sim": lambda _: 0}),
                             audio=AudioInput(no_audio()), queue_limit=2)
        self.client.connected_at = 1
        self.sent = asyncio.Queue()
        self.client._channel = SimpleNamespace(
            readyState="open", bufferedAmount=0, send=self.sent.put_nowait)
        self.addAsyncCleanup(self.client.close)

    async def start(self):
        task = asyncio.create_task(self.client.send_text_and_wait("test", timeout=1))
        event_id = json.loads(await asyncio.wait_for(self.sent.get(), 1))["event_id"]
        return task, event_id

    def test_parse(self):
        event = decode_event(receipt("sample", submission_id="other").encode())
        self.assertEqual(event, InputAccepted("sample", "other"))
        self.assertNotIn("sample", repr(event))
        self.assertNotIn("other", repr(event))
        self.assertEqual(decode_event(receipt("id")), InputAccepted("id"))
        for message in (receipt(True), receipt("id", submission_id=3),
                        receipt("id", delivery="wrong"), '{"type":"input.accepted"}'):
            with self.assertRaises(ProtocolError):
                decode_event(message)

    async def test_reordered_and_duplicate(self):
        a, aid = await self.start()
        b, bid = await self.start()
        with self.assertRaises(BufferError):
            await self.client.send_text_and_wait("third")
        self.client._on_message(receipt(bid))
        self.client._on_message(receipt(bid))
        self.assertEqual(await b, InputAccepted(bid))
        self.assertFalse(a.done())
        self.client._on_message(receipt(aid))
        self.assertEqual(await a, InputAccepted(aid))
        self.assertEqual(self.client.ignored_events, 1)

    async def test_shutdown_and_peer_error(self):
        a, _ = await self.start()
        self.client._on_message('{"type":"error","error":{"code":"test","message":"test"}}')
        with self.assertRaises(RemoteError):
            await a

    async def test_peer_error_before_first_send_remains_visible(self):
        self.client._on_message('{"type":"session.created","session":{"id":"sample"}}')
        self.client._on_message(json.dumps({
            "type": "error",
            "error": {"code": "internal_error", "type": "service_unavailable_error",
                      "message": "private-example"},
        }))
        await self.client.close()
        self.assertGreaterEqual(self.client.remote_error_at, self.client.session_created_at)
        with self.assertRaises(RuntimeError) as stats:
            await self.client.stats()
        with self.assertRaises(ConnectionError) as sent:
            await self.client.send_text_and_wait("step")
        for exc in (stats.exception, sent.exception):
            self.assertIsInstance(exc.__cause__, RemoteError)
            self.assertEqual(exc.__cause__.code, "internal_error")
            self.assertEqual(exc.__cause__.error_type, "service_unavailable_error")
            self.assertNotIn("private-example", str(exc))
            self.assertNotIn("private-example", str(exc.__cause__))
        self.assertTrue(self.sent.empty())
        self.assertFalse(self.client._receipts)

    async def test_clean_close(self):
        a, _ = await self.start()
        await self.client.close()
        with self.assertRaises(ConnectionError):
            await a

    async def test_late_receipt_and_failed_send(self):
        task, eid = await self.start()
        task.cancel()
        with self.assertRaises(asyncio.CancelledError):
            await task
        self.client._on_message(receipt(eid))
        with self.assertRaises(TimeoutError):
            await self.client.send_text_and_wait("other", timeout=0.01)
        late = json.loads(self.sent.get_nowait())
        self.client._on_message(receipt(late["event_id"]))
        self.assertEqual(self.client.ignored_events, 2)
        self.client._channel.bufferedAmount = 1_048_576
        with self.assertRaises(BufferError):
            await self.client.send_text_and_wait("full")
        self.assertFalse(self.client._receipts)
