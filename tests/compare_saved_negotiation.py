"""Offline comparison. Never install saved SDP on a peer or print fields from a sample."""
import argparse
import asyncio
import json
from pathlib import Path

from aiortc.sdp import SessionDescription
from skydive import Offer, SessionSignaler
from test_media_offer import capture_offer


def require(ok):
    if not ok:
        raise ValueError("unexpected negotiation shape")


def extensions(media):
    if hasattr(media, "extmap"):
        return media.extmap
    return media.rtp.headerExtensions


def projection(raw):
    sdp = SessionDescription.parse(raw)
    audio, video, data = sdp.media
    require([m.kind for m in sdp.media] == ["audio", "video", "application"])
    primary, repair = video.rtp.codecs
    require(primary.mimeType.lower() == "video/h264" and repair.mimeType.lower() == "video/rtx")
    require(repair.parameters.get("apt") == primary.payloadType)
    return {
        "directions": [m.direction for m in (audio, video)],
        "streams": [m.msid for m in (audio, video)],
        "mids": [m.rtp.muxId for m in sdp.media],
        "bundle": [g.items for g in sdp.group if g.semantic == "BUNDLE"],
        "codecs": [(c.mimeType.lower(), c.clockRate, c.channels) for c in audio.rtp.codecs + video.rtp.codecs],
        "h264": primary.parameters,
        "sctp": (data.fmt, data.sctp_port, data.sctpCapabilities.maxMessageSize),
        "payload_numbers": [c.payloadType for c in audio.rtp.codecs + video.rtp.codecs],
        "opus_parameters": [c.parameters for c in audio.rtp.codecs],
        "extensions": [[(e.id, e.uri) for e in extensions(m)] for m in (audio, video)],
        "feedback": [[(f.type, f.parameter) for f in c.rtcpFeedback] for c in audio.rtp.codecs + video.rtp.codecs],
    }


async def compare(offers, response):
    # The synthetic session never imports the user's session, context, history or inputs.
    raw_answer = response.read_bytes()
    expected = json.loads(raw_answer)
    mismatches = []

    async def inspect(raw, _peer):
        generated = projection(raw)
        for path in offers:
            target = json.loads(path.read_bytes())["transport"]
            reference = projection(target["sdp"])
            changed = [name for name in generated if generated[name] != reference[name]]

            async def offline(body):
                actual = json.loads(body)["transport"]
                require(actual.pop("sdp") == raw)
                fields = {k: v for k, v in target.items() if k != "sdp"}
                if actual.keys() != fields.keys() or any(
                    type(v) is not type(fields[k]) or v != fields[k] for k, v in actual.items()
                ):
                    changed.append("transport_fields")
                return 201, raw_answer

            signal = SessionSignaler(offline, {"test": True}, instant_connect=target.get("instant_connect"))
            parsed = await signal(Offer(raw, "", 0, ()))
            require(parsed.session_id == expected["session"]["id"])
            require(parsed.sdp == expected["transport"]["sdp"])
            answer = SessionDescription.parse(parsed.sdp)
            require([m.kind for m in answer.media] == ["audio", "video", "application"])
            mismatches.append(changed)
            # Discard parsed answer. capture_offer aborts before setRemoteDescription.

    await capture_offer(inspect_offer=inspect)
    require(len(mismatches) == len(offers))
    return mismatches


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("response", type=Path, help="local HTTP 201 JSON body")
    parser.add_argument("offers", type=Path, nargs="+", help="local JSON offer bodies")
    args = parser.parse_args()
    try:
        results = asyncio.run(compare(args.offers, args.response))
    except Exception:
        raise SystemExit("Could not compare the saved negotiation. No sample details printed.") from None
    print("Saved response parsed offline. Offer differences by category")
    for number, changed in enumerate(results, 1):
        print(number, ", ".join(changed) or "none in selected fields")
    raise SystemExit(int(any(results)))
