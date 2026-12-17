"""Opt-in HTTPS and WebRTC tests using an ephemeral local issuer and peer.

No account, proxy, system trust change, external server, or device input.
"""
import asyncio
import datetime
import ipaddress
import json
import secrets
import ssl
import sys
import tempfile
import unittest
from pathlib import Path

import aiohttp
from aiohttp import web
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.x509.oid import NameOID

from skydive import (
    ActionSpace, AudioInput, Client, Move, Offer, ProtocolError, SessionSignaler,
    SignalingError, VideoInput,
)

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "examples"))
from media_roundtrip import LocalPeer, frames, tone


def loopback_tls():
    key = ec.generate_private_key(ec.SECP256R1())
    subject = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "localhost")])
    now = datetime.datetime.now(datetime.timezone.utc)
    cert = (x509.CertificateBuilder().subject_name(subject).issuer_name(subject)
            .public_key(key.public_key()).serial_number(x509.random_serial_number())
            .not_valid_before(now - datetime.timedelta(minutes=1))
            .not_valid_after(now + datetime.timedelta(minutes=10))
            .add_extension(x509.SubjectAlternativeName(
                [x509.IPAddress(ipaddress.ip_address("127.0.0.1"))]), critical=False)
            .sign(key, hashes.SHA256()))
    pem = cert.public_bytes(serialization.Encoding.PEM)
    server = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "fixture.pem"
        path.write_bytes(pem + key.private_bytes(
            serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()))
        server.load_cert_chain(path)
    client = ssl.create_default_context(cadata=pem.decode("ascii"))
    return server, client


class SignalingTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.peer = LocalPeer()
        self.addAsyncCleanup(self.peer.peer.close)
        self.session_id = secrets.token_hex(8)
        self.token = secrets.token_urlsafe()
        self.expires = asyncio.get_running_loop().time() + 30
        self.permitted = True
        self.requests = 0
        self.reads = {"audio": 0, "video": 0}
        server_tls, self.tls = loopback_tls()
        app = web.Application()
        app.router.add_post("/session", self.accept)
        runner = web.AppRunner(app, access_log=None)
        await runner.setup()
        self.addAsyncCleanup(runner.cleanup)
        site = web.TCPSite(runner, "127.0.0.1", 0, ssl_context=server_tls)
        await site.start()
        self.url = f"https://127.0.0.1:{runner.addresses[0][1]}/session"

    async def accept(self, request):
        self.requests += 1
        if (not secrets.compare_digest(request.headers.get("Authorization", ""), "Bearer " + self.token)
                or asyncio.get_running_loop().time() >= self.expires):
            return web.Response(status=401, text="fixture private detail")
        if not self.permitted:
            return web.Response(status=403, text="fixture private detail")
        self.expires = 0
        payload = await request.json()
        transport = payload["transport"]
        if payload["session"] != {"type": "simulation"} or transport["dcid"] != 0:
            return web.Response(status=400)
        answer = await self.peer.signal(Offer(transport["sdp"], "", 0, ()))
        return web.json_response({"session": {"id": self.session_id},
                                  "transport": {"type": "webrtc", "sdp": answer.sdp}}, status=201)

    async def counted(self, kind, source):
        async for frame in source:
            self.reads[kind] += 1
            yield frame

    def client(self, token, *, timeout=5):
        async def exchange(body):
            headers = {"Content-Type": "application/json", "Authorization": "Bearer " + token}
            async with aiohttp.ClientSession(trust_env=False, cookie_jar=aiohttp.DummyCookieJar()) as http:
                async with http.post(self.url, ssl=self.tls, headers=headers, data=body,
                                     allow_redirects=False) as response:
                    return response.status, await response.read()

        return Client(SessionSignaler(exchange, {"type": "simulation"}),
                      ActionSpace({"computer.move": Move.parse}),
                      video=VideoInput(self.counted("video", frames(True)), fps=20),
                      audio=AudioInput(self.counted("audio", tone(440))), timeout=timeout)

    async def test_unauthorized_expired_and_forbidden(self):
        for token, expiration, permitted, status in [
            ("unissued", self.expires, True, 401), (self.token, 0, True, 401),
            (self.token, self.expires, False, 403),
        ]:
            self.expires, self.permitted = expiration, permitted
            with self.assertRaises(SignalingError) as error:
                async with self.client(token):
                    self.fail("denied offer established a session")
            self.assertEqual(error.exception.status, status)
            self.assertNotIn("private detail", str(error.exception))
        self.assertEqual(self.requests, 3)
        self.assertEqual(self.reads, {"video": 0, "audio": 0})

    async def announce(self, sid):
        await self.peer.open.wait()
        self.peer.channel.send(json.dumps({"type": "session.created", "session": {"id": sid}}))

    async def test_no_announcement_times_out_before_media(self):
        client = self.client(self.token, timeout=1.5)
        with self.assertRaises(TimeoutError):
            async with client:
                self.fail("missing session announcement")
        self.assertTrue(self.peer.open.is_set())
        self.assertEqual(self.reads, {"video": 0, "audio": 0})
        self.assertIsNone(client.connected_at)

    async def test_wrong_session_never_pulls_media(self):
        task = asyncio.create_task(self.announce("different"))
        try:
            with self.assertRaisesRegex(ProtocolError, "sessions differ"):
                async with self.client(self.token):
                    self.fail("wrong session opened")
            await task
            self.assertEqual(self.reads, {"video": 0, "audio": 0})
        finally:
            task.cancel()

    async def test_authorized_media_action_result(self):
        task = asyncio.create_task(self.announce(self.session_id))
        try:
            async with asyncio.timeout(10):
                async with self.client(self.token) as client:
                    await task
                    self.assertEqual(client.session.session_id, self.session_id)
                    # The desktop profile can send grey frames and silence while
                    # waiting for session.created. Verify the actual sources on the wire.
                    async def source_arrived(track):
                        while True:
                            frame = await track.recv()
                            if track.kind == "video":
                                if (frame.width, frame.height) == (160, 120):
                                    pixels = frame.to_ndarray(format="rgb24")
                                    self.assertGreater(pixels[:, 80:].mean() - pixels[:, :80].mean(), 100)
                                    return
                            elif abs(frame.to_ndarray().astype(float)).max() > 500:
                                return

                    await asyncio.gather(*(source_arrived(t) for t in self.peer.tracks.values()))
                    self.assertGreater(min(self.reads.values()), 0)
                    remote = self.peer.channel
                    results = asyncio.Queue()
                    remote.on("message", results.put_nowait)
                    remote.send(json.dumps({"type": "computer.commands", "batch_seq": 1,
                        "updates": [{"op": "ready", "command_id": "move",
                                     "command": {"type": "computer.move",
                                                 "x": {"relative": 4}, "y": {"relative": -2}}}]}))
                    stream = client.events()
                    event = await anext(stream)
                    self.assertEqual((event.action.x.value, event.action.y.value), (4, -2))
                    client.send_result(event.update.command_id, "succeeded")
                    feedback = json.loads(await results.get())
                    self.assertEqual(feedback["results"], [{"command_id": "move", "status": "succeeded"}])
                    await stream.aclose()
                self.assertEqual(self.requests, 1)
        finally:
            task.cancel()


if __name__ == "__main__":
    unittest.main()
