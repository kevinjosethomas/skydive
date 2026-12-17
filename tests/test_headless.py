"""Unit tests use local data only. Run with the wheel installed or PYTHONPATH=src."""
import asyncio
import json
import unittest

from av import VideoFrame
from skydive import (ActionSpace, Answer, AudioInput, Client, Operation, ProtocolError,
                     VideoInput, decode_batch)


async def values(*items):
    for item in items:
        yield item


def encode(*updates, seq=1):
    return json.dumps({"type": "computer.commands", "batch_seq": seq, "updates": updates})


READY = {"op": "ready", "command_id": "one", "command": {"type": "computer.text", "text": "right"}}
CANCEL = {"op": "cancelled", "command_id": "one"}


def make_client(signal=None, **kwargs):
    return Client(signal, ActionSpace({"computer.text": lambda c: c["text"]}),
                  audio=AudioInput(values()), **kwargs)


class ProjectionTests(unittest.TestCase):
    def test_known_batch(self):
        message = encode(
            {"op": "begin", "command_id": "one", "command_type": "computer.text"},
            {"op": "delta", "command_id": "one", "field": "text", "append": "雪"},
            {"op": "delta", "command_id": "two", "field": "points", "append": ["a", "b"]},
            READY, CANCEL, seq=2**64 - 1)
        batch = decode_batch(message.encode())
        self.assertEqual(batch.sequence, 2**64 - 1)
        self.assertEqual(batch.updates[1].append, "雪")
        self.assertEqual(batch.updates[2].append, ("a", "b"))
        self.assertEqual(batch.updates[-1].op, Operation.CANCELLED)
        self.assertIsNone(decode_batch('{"type":"other"}'))

    def test_ambiguous_input(self):
        for raw in [b'\xff', '{"type":"x","type":"y"}', '{"type":"x","value":NaN}',
                    '{"type":"x","value":1e999}', encode(READY, seq=True), encode(READY, seq=-1),
                    encode(READY, seq=2**64), encode(dict(READY, command_id=7)),
                    encode(dict(READY, field="points", append="bad")), encode(dict(READY, op="go"))]:
            with self.subTest(raw=raw), self.assertRaises(ProtocolError):
                decode_batch(raw)

    def test_only_explicit_ready_actions_are_projected(self):
        space = ActionSpace({"computer.text": lambda cmd: cmd["text"]})
        for raw in [dict(READY, op="begin"), dict(READY, op="delta"), CANCEL,
                    dict(READY, command={"type": "unrecognized"})]:
            self.assertIsNone(space.project(decode_batch(encode(raw)).updates[0]))
        with self.assertRaises(ProtocolError):
            space.project(decode_batch(encode(dict(READY, command_type="other"))).updates[0])


class TransportTests(unittest.IsolatedAsyncioTestCase):
    async def test_audio_and_video_clocks(self):
        audio = AudioInput(values(bytes(640), bytes(640)), sample_rate=16_000)
        video = VideoInput(values(VideoFrame(80, 60), VideoFrame(80, 60)), fps=24)
        a, v = await asyncio.gather(audio.recv(), video.recv())
        self.assertEqual((a.pts, v.pts), (0, 0))
        a, v = await asyncio.gather(audio.recv(), video.recv())
        self.assertEqual((a.pts, v.pts), (320, 3750))
        self.assertAlmostEqual(a.time, 0.02)
        self.assertAlmostEqual(v.time, 1 / 24)
        with self.assertRaises(ValueError):
            await AudioInput(values(b"bad")).recv()
        await audio.aclose()
        await video.aclose()

    async def test_cancel_before_consume(self):
        c = make_client()
        c.connected_at = 1
        c._on_message(encode(READY).encode())
        c._on_message(encode(CANCEL, seq=2))
        stream = c.events()
        first = await anext(stream)
        self.assertTrue(first.binary)
        self.assertIsNone(first.action)
        self.assertEqual((await anext(stream)).update.op, Operation.CANCELLED)
        await c.close()
        self.assertEqual([x async for x in stream], [])

    async def test_fail_closed(self):
        cases = [[encode(READY, READY)], [encode(READY), encode(CANCEL)],
                 [encode(READY, CANCEL)], [b'bad']]
        for messages in cases:
            c = make_client(queue_limit=1 if messages == [encode(READY, CANCEL)] else 4)
            c.connected_at = 1
            for message in messages:
                c._on_message(message)
            with self.assertRaises(ProtocolError):
                await anext(c.actions())
            await c.close()

    async def test_typed_actions(self):
        c = make_client()
        c.connected_at = 1
        c._on_message('{"type":"ignored"}')
        c._on_message(encode(READY))
        stream = c.actions()
        self.assertEqual(await anext(stream), "right")
        self.assertEqual(c.ignored_events, 1)
        await stream.aclose()
        await c.close()

    async def test_unconfirmed_native_action_rejected_before_media(self):
        async def signal(offer):
            self.assertEqual(offer.requested_actions, ("computer.text",))
            return Answer("unused")

        c = make_client(signal, require_native_actions=True)
        with self.assertRaisesRegex(ProtocolError, "did not accept"):
            async with c:
                self.fail("unconfirmed action")
        self.assertTrue(c._closed)
        self.assertEqual(c._tracks[0].readyState, "ended")

    async def test_signaling_timeout(self):
        async def wait(_):
            await asyncio.Event().wait()

        c = make_client(wait, timeout=0.15)
        with self.assertRaises(TimeoutError):
            async with c:
                self.fail("no peer")
        self.assertTrue(c._closed)

    async def test_waiters_do_not_consume_events(self):
        client = make_client()
        self.addAsyncCleanup(client.close)
        client.connected_at = 1
        client._on_message(encode(READY))
        with self.assertRaises(ValueError):
            await client.wait_cancelled("unknown")
        async with asyncio.timeout(1):
            first, second = (asyncio.create_task(client.wait_cancelled("one")) for _ in range(2))
            await asyncio.sleep(0)
            first.cancel()
            with self.assertRaises(asyncio.CancelledError):
                await first
            self.assertFalse(second.done())
            client._on_message(encode(CANCEL, seq=2))
            await second
            await client.wait_cancelled("one")
            stream = client.events()
            self.assertIsNone((await anext(stream)).action)
            self.assertEqual((await anext(stream)).update.op, Operation.CANCELLED)
            await stream.aclose()

    async def test_close_is_distinct_from_cancel(self):
        client = make_client()
        client._on_message(encode(READY))
        waiter = asyncio.create_task(client.wait_cancelled("one"))
        await asyncio.sleep(0)
        await client.close()
        with self.assertRaises(ConnectionError):
            await asyncio.wait_for(waiter, 1)
        with self.assertRaises(ConnectionError):
            await client.wait_cancelled("one")
