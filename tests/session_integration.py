"""Exercise real local WebRTC, retrieving the stamp from the remote decoder."""
import asyncio
import json
import struct
import sys
import unittest
from pathlib import Path

from skydive import Answer, AudioInput, SkydiveSession, RemoteError, VideoInput, computer_actions

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "examples"))
from media_roundtrip import LocalPeer, frames, tone


def read_stamp(picture):
    for item in picture.side_data.values():
        data = bytes(item)
        if data.startswith(bytes.fromhex("768bb58b6d65473fa68d5354494d4503")):
            seconds, fraction, elapsed, sentinel = struct.unpack(">IIQQ", data[16:])
            if sentinel != 1 << 63 or not elapsed:
                raise AssertionError("invalid STIME fields")
            return seconds * 1000 + ((fraction * 1000) >> 32)
    raise AssertionError("missing STIME in decoded H.264")


class TimingRoundTrip(unittest.IsolatedAsyncioTestCase):
    async def roundtrip(self, voice):
        peer = LocalPeer()
        self.addAsyncCleanup(peer.peer.close)
        incoming = asyncio.Queue()

        async def signal(offer):
            self.assertEqual((offer.channel_id, offer.label), (0, ""))
            audio, video, _ = offer.sdp.split("m=")[1:]
            self.assertIn("a=sendrecv" if voice else "a=sendonly", audio)
            self.assertIn("a=sendonly", video)
            self.assertIn("H264/", video)
            self.assertNotIn("VP8/", video)
            answer = await peer.signal(offer)
            peer.channel.on("message", lambda data: incoming.put_nowait(json.loads(data)))
            return Answer(answer.sdp, session_id="fixture")

        def send(kind, **fields):
            peer.channel.send(json.dumps(dict(type=kind, **fields)))

        options = {"audio": AudioInput(tone(440))} if voice else {"instruction": "pick the bright side"}
        client = SkydiveSession(signal, computer_actions(),
                               video=VideoInput(frames(voice), fps=20), **options)
        self.addAsyncCleanup(client.close)
        opening = asyncio.create_task(client.__aenter__())
        opened = asyncio.create_task(peer.open.wait())
        try:
            await asyncio.wait((opening, opened), return_when=asyncio.FIRST_COMPLETED)
            if opening.done():
                await opening
                self.fail("client opened before session.created")
            await opened
            self.assertEqual(client.frames.count, 0)
            send("session.created", session={"id": "fixture"})
            if not voice:
                request = await incoming.get()
                self.assertEqual(request["type"], "input.text.append")
                self.assertEqual(request["text"], "pick the bright side")
                self.assertFalse(opening.done())
                self.assertEqual(client.frames.count, 0)
                send("input.accepted", delivery="inference_transport", client_event_id=request["event_id"],
                     submission_id=request["submission_id"])
            await opening
            if voice:
                self.assertGreater((await peer.tracks["audio"].recv()).samples, 0)
            picture = await peer.tracks["video"].recv()
            stamp = read_stamp(picture)
            self.assertGreater(read_stamp(await peer.tracks["video"].recv()), stamp)
            local = client.frames.lookup(stamp)
            self.assertEqual((local.width, local.height), (picture.width, picture.height))
            pixels = picture.to_ndarray(format="rgb24")
            value = "left" if pixels[:, :80].mean() > pixels[:, 80:].mean() else "right"
            send("computer.commands", batch_seq=3, updates=[
                dict(op="begin", command_id="x", command_type="computer.text", input_video_capture_ntp_ms=stamp),
                dict(op="delta", command_id="x", field="text", append="ignore me")])
            send("computer.commands", batch_seq=4, updates=[
                dict(op="ready", command_id="x", command=dict(type="computer.text", text=value))])
            async for event in client.events():
                if event.action is not None:
                    self.assertEqual(event.action.kind, "computer.text")
                    self.assertEqual(event.action.value, "right" if voice else "left")
                    self.assertEqual(event.update.capture_ms, stamp)
                    result = client.send_result(event.update.command_id, "succeeded")
                    break
            else:
                self.fail("closed without action")
            reply = await incoming.get()
            self.assertEqual(reply, dict(type="computer.command.results", held_modifiers=[], event_id=result,
                                        results=[dict(command_id="x", status="succeeded")]))
            send("input.accepted", client_event_id=result, delivery="inference_transport")
            send("computer.commands", batch_seq=5, updates=[
                dict(op="ready", command_id="end", command=dict(type="computer.hangup"))])
            self.assertEqual((await incoming.get())["results"][0]["command_id"], "end")
            self.assertEqual((await incoming.get())["type"], "session.close")
            self.assertIn("result.accepted", [entry.kind for entry in client.lifecycle])
        finally:
            if not opening.done():
                opening.cancel()
            opened.cancel()
            await asyncio.gather(opening, opened, return_exceptions=True)

    async def test_error_before_receipt_is_preserved_without_retry(self):
        peer = LocalPeer()
        self.addAsyncCleanup(peer.peer.close)
        submissions = []
        attempts = []

        def reply(message):
            event = json.loads(message)
            if event["type"] == "input.text.append":
                submissions.append(event["type"])
                peer.channel.send(json.dumps({"type": "memory.update"}))
                peer.channel.send(json.dumps({"type": "error", "error": {
                    "type": "service_unavailable_error", "code": "internal_error", "message": "fixture"}}))

        async def signal(offer):
            attempts.append(1)
            answer = await peer.signal(offer)
            peer.channel.on("message", reply)
            peer.channel.on("open", lambda: peer.channel.send(json.dumps({
                "type": "session.created", "session": {"id": "fixture"}})))
            return Answer(answer.sdp, session_id="fixture")

        client = SkydiveSession(signal, computer_actions(), video=VideoInput(frames(True)), instruction="pick")
        async with asyncio.timeout(8):
            with self.assertRaises(RemoteError) as exc:
                async with client:
                    self.fail("session opened without receipt")
        self.assertEqual((exc.exception.error_type, exc.exception.code),
                         ("service_unavailable_error", "internal_error"))
        self.assertEqual(submissions, ["input.text.append"])
        self.assertEqual(attempts, [1])
        self.assertEqual(client.frames.count, 0)
        self.assertIsNotNone(client.remote_error_at)
        self.assertNotIn("media.enabled", [r.kind for r in client.lifecycle])

    async def test_typed(self):
        async with asyncio.timeout(8):
            await self.roundtrip(False)

    async def test_voice(self):
        async with asyncio.timeout(8):
            await self.roundtrip(True)


if __name__ == "__main__":
    unittest.main()
