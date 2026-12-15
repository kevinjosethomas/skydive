"""Inspect synthetic local offers. No endpoint, session credentials or SDP output."""
import unittest
from unittest.mock import patch

from aiortc import RTCBundlePolicy, RTCConfiguration, RTCIceGatherer
from aiortc.sdp import SessionDescription
from skydive import ActionSpace, AudioInput, Client, MediaProfile, VideoInput
from skydive.media import desktop_codecs


class Captured(Exception):
    pass


async def empty():
    for item in ():
        yield item


async def capture_offer(*, inspect_offer=None, **kwargs):
    captured = None

    async def signal(offer):
        nonlocal captured
        peer = client._peer
        transports = {t.sender.transport for t in peer.getTransceivers()}
        transports.add(peer.sctp.transport)
        if inspect_offer:
            await inspect_offer(offer.sdp, peer)
        captured = SessionDescription.parse(offer.sdp), len(transports)
        raise Captured

    client = Client(signal, ActionSpace({"sim": lambda _: None}),
                    video=VideoInput(empty()), audio=AudioInput(empty()), **kwargs)
    # These checks need the offer before ICE candidate gathering, never network I/O.
    with patch.object(RTCIceGatherer, "gather", return_value=None):
        try:
            async with client:
                raise AssertionError("unexpected peer connection")
        except Captured:
            return captured


class OfferTests(unittest.IsolatedAsyncioTestCase):
    async def test_desktop_profile(self):
        sdp, transports = await capture_offer()
        self.assertEqual([m.kind for m in sdp.media], ["audio", "video", "application"])
        audio, video, data = sdp.media
        self.assertEqual([audio.direction, video.direction], ["sendrecv", "sendrecv"])
        self.assertEqual(audio.msid, "skydive audio")
        self.assertEqual(video.msid, "skydive screen")
        self.assertEqual([c.mimeType.lower() for c in audio.rtp.codecs], ["audio/opus"])
        self.assertEqual({c.mimeType.lower() for c in video.rtp.codecs}, {"video/h264", "video/rtx"})
        h264 = {c.payloadType for c in video.rtp.codecs if c.mimeType.lower() == "video/h264"}
        self.assertTrue(all(c.parameters["apt"] in h264 for c in video.rtp.codecs
                            if c.mimeType.lower() == "video/rtx"))
        self.assertEqual(transports, 1)
        self.assertEqual(data.fmt, ["webrtc-datachannel"])

    async def test_generic_profile(self):
        sdp, _ = await capture_offer(media_profile=MediaProfile.SEND_ONLY)
        for m in sdp.media[:2]:
            self.assertEqual(m.direction, "sendonly")
            self.assertNotEqual(m.msid.split()[0], "skydive")
        self.assertIn("video/vp8", [c.mimeType.lower() for c in sdp.media[1].rtp.codecs])

    async def test_configuration_override(self):
        config = RTCConfiguration(iceServers=[], bundlePolicy=RTCBundlePolicy.MAX_COMPAT)
        _, transports = await capture_offer(configuration=config)
        self.assertEqual(config.bundlePolicy, RTCBundlePolicy.MAX_COMPAT)
        self.assertEqual(transports, 3)

    def test_no_silent_fallback(self):
        with patch("skydive.media.RTCRtpSender.getCapabilities") as caps:
            caps.return_value.codecs = []
            with self.assertRaisesRegex(RuntimeError, "video/h264"):
                desktop_codecs("video")
