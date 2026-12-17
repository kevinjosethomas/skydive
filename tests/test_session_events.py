"""Invented cases for the partial session decoder and local shutdown policy."""
import asyncio
import json
import unittest

from skydive import (
    ActionSpace, AudioInput, Client, CloseReason, ProtocolError, RemoteError,
    SessionClosed, SessionCreated, decode_event,
)


def closed(reason):
    return json.dumps({"type": "session.closed", "reason": reason})


class DecoderTests(unittest.TestCase):
    def test_created(self):
        session = {"id": "example", "state_revision": -2, "history": {}, "window_index": 3}
        created = decode_event(json.dumps({"type": "session.created", "session": session}))
        self.assertEqual(created, SessionCreated("example", -2, True, 3))
        self.assertNotIn("example", repr(created))
        for key in ("state_revision", "window_index"):
            with self.assertRaises(ProtocolError):
                decode_event(json.dumps({"type": "session.created", "session": {**session, key: True}}))

    def test_reasons(self):
        for reason in ("client_closed", "expired", "protocol_error", "server_closed"):
            self.assertEqual(decode_event(closed(reason)), SessionClosed(CloseReason(reason)))
        for reason in (None, "clientClosed", 2, [], "invalid"):
            with self.assertRaises(ProtocolError):
                decode_event(closed(reason))
        event = decode_event(b'{"type":"session.closed","reason":"expired","frame_token_totals":{}}')
        self.assertTrue(event.has_frame_token_totals)

    def test_peer_fields_are_explicit(self):
        details = {"code": "demo-code", "message": "demo-message",
                   "client_event_id": "demo-id", "type": "demo-type"}
        with self.assertRaises(RemoteError) as caught:
            decode_event(json.dumps({"type": "error", "error": details}))
        err = caught.exception
        self.assertEqual((err.code, err.message, err.client_event_id, err.error_type),
                         ("demo-code", "demo-message", "demo-id", "demo-type"))
        self.assertNotIn("demo", repr(err))
        self.assertNotIn("demo", str(err))
        for item in (None, {}, dict(details, message=None), dict(details, type=2)):
            with self.assertRaises(ProtocolError) as invalid:
                decode_event(json.dumps({"type": "error", "error": item}))
            self.assertNotIsInstance(invalid.exception, RemoteError)


async def empty():
    for chunk in ():
        yield chunk


class ShutdownTests(unittest.IsolatedAsyncioTestCase):
    async def test_terminal_event_discards_stale_proposals(self):
        for reason in CloseReason:
            with self.subTest(reason=reason):
                client = Client(None, ActionSpace({"sim.step": lambda cmd: 1}), audio=AudioInput(empty()))
                self.addAsyncCleanup(client.close)
                client.connected_at = 1
                client._on_message(json.dumps({
                    "type": "computer.commands", "batch_seq": 1,
                    "updates": [{"command_id": "sample", "op": "ready",
                                 "command": {"type": "sim.step"}}],
                }))
                waiter = asyncio.create_task(client.wait_cancelled("sample"))
                await asyncio.sleep(0)
                client._on_message(closed(reason))
                self.assertEqual(client.session_closed.reason, reason)
                with self.assertRaises(ConnectionError):
                    await asyncio.wait_for(waiter, 1)
                if reason in (CloseReason.EXPIRED, CloseReason.PROTOCOL_ERROR):
                    with self.assertRaises(ConnectionError):
                        await anext(client.actions())
                else:
                    self.assertEqual([a async for a in client.actions()], [])
