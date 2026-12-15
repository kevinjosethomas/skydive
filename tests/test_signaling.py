"""Check the observed offer/answer structure without any network access."""
import json
import unittest
from pathlib import Path
from unittest.mock import AsyncMock

from skydive import Offer, ProtocolError, SessionSignaler, SignalingError

OFFER = Offer("synthetic-local-sdp", "", 0, ())
ANSWER = {"session": {"id": "synthetic-id"},
          "transport": {"type": "webrtc", "sdp": "synthetic-remote-sdp"}}


class NegotiationTests(unittest.IsolatedAsyncioTestCase):
    async def test_observed_variants(self):
        observations = json.loads((Path(__file__).resolve().parents[1] /
                                   "catalog/negotiations.json").read_text())["observations"]
        for sample in observations:
            with self.subTest(at=sample["at"]):
                exchange = AsyncMock(return_value=(sample["status"], json.dumps(ANSWER).encode()))
                flag = False if "instant_connect" in sample["transport"] else None
                config = {"example": {"inputs": ["audio", "video"]}}
                signal = SessionSignaler(exchange, config, instant_connect=flag)
                config["example"]["inputs"].clear()
                answer = await signal(OFFER)
                body = json.loads(exchange.await_args.args[0])
                self.assertEqual(body["session"]["example"]["inputs"], ["audio", "video"])
                transport = body["transport"]
                self.assertEqual(transport["dcid"], 0)
                self.assertEqual(transport["sdp"], OFFER.sdp)
                if flag is not None:
                    self.assertIs(transport["instant_connect"], False)
                    transport["instant_connect"] = "boolean"
                transport.update(dcid="number", sdp="string")
                self.assertEqual(transport, sample["transport"])
                self.assertEqual(answer.session_id, "synthetic-id")
                self.assertEqual(answer.sdp, "synthetic-remote-sdp")
                self.assertNotIn("synthetic", repr(answer))

    async def test_numeric_channel_zero_and_optional_flag(self):
        for flag in (True, None):
            exchange = AsyncMock(return_value=(201, json.dumps(ANSWER).encode()))
            await SessionSignaler(exchange, {}, instant_connect=flag)(OFFER)
            body = json.loads(exchange.await_args.args[0])
            transport = body["transport"]
            self.assertIs(type(transport["dcid"]), int)
            self.assertEqual(transport["dcid"], 0)
            if flag is None:
                self.assertNotIn("instant_connect", transport)
            else:
                self.assertIs(transport["instant_connect"], True)

    async def test_invalid_channel_id_never_reaches_exchange(self):
        exchange = AsyncMock()
        for value in ("0", False, 0.0, -1, 65535):
            with self.subTest(value=value), self.assertRaises(ProtocolError):
                await SessionSignaler(exchange, {})(Offer("synthetic", "", value, ()))
        exchange.assert_not_awaited()

    async def test_in_band_and_unsupported_actions(self):
        exchange = AsyncMock(return_value=(201, json.dumps(ANSWER).encode()))
        signal = SessionSignaler(exchange, {})
        with self.assertRaises(ProtocolError):
            await signal(Offer("local", "", 0, ("example",)))
        exchange.assert_not_awaited()
        await signal(Offer("local", "events", None, ()))
        self.assertNotIn("dcid", json.loads(exchange.await_args.args[0])["transport"])

    async def test_errors_do_not_leak_bodies_or_retry(self):
        for status in [200, 302, 401, 403, 429, 503]:
            exchange = AsyncMock(return_value=(status, b"sensitive error detail"))
            with self.assertRaises(SignalingError) as caught:
                await SessionSignaler(exchange, {})(OFFER)
            exchange.assert_awaited_once()
            self.assertEqual(caught.exception.status, status)
            self.assertNotIn("sensitive", str(caught.exception))

    async def test_invalid_answer(self):
        for raw in (b"[]", b"{}", b"\xff", b" " * 1_048_577,
                    b'{"session":{"id":"a","id":"b"},"transport":{"type":"webrtc","sdp":"x"}}',
                    json.dumps(dict(ANSWER, session={"id": ""})).encode(),
                    json.dumps(dict(ANSWER, transport={"type": "webrtc", "sdp": 0})).encode(),
                    json.dumps(dict(ANSWER, transport={"type": "other", "sdp": "x"})).encode()):
            with self.assertRaises(ProtocolError):
                await SessionSignaler(AsyncMock(return_value=(201, raw)), {})(OFFER)
