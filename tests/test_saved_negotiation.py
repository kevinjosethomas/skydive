"""Exercise the offline checker with invented local data only."""
import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from aiortc import RTCPeerConnection

from compare_saved_negotiation import compare
from test_media_offer import capture_offer


class SavedNegotiationTests(unittest.IsolatedAsyncioTestCase):
    async def test_no_remote_description_and_strict_channel_type(self):
        generated, _ = await capture_offer()
        raw = str(generated)
        with TemporaryDirectory() as directory:
            root = Path(directory)
            answer = root / "answer"
            answer.write_text(json.dumps({"session": {"id": "synthetic"},
                                          "transport": {"type": "webrtc", "sdp": raw}}))
            requests = []
            for index, channel in enumerate((0, "0", False)):
                path = root / str(index)
                path.write_text(json.dumps({"transport": {"type": "webrtc", "dcid": channel, "sdp": raw}}))
                requests.append(path)
            with patch.object(RTCPeerConnection, "setRemoteDescription") as remote:
                self.assertEqual(await compare(requests, answer),
                                 [[], ["transport_fields"], ["transport_fields"]])
                remote.assert_not_called()
