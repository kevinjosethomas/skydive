"""Compare candidate-free, synthetic SDP with public LiveKit WebRTC on macOS."""
import argparse
import asyncio
import json
import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory

from aiortc import RTCSessionDescription
from aiortc.sdp import SessionDescription
from test_media_offer import capture_offer


def check(ok, stage):
    if not ok:
        raise AssertionError(stage)


def profile(raw, *, answer=False):
    session = SessionDescription.parse(raw)
    check([m.kind for m in session.media] == ["audio", "video", "application"], "media order")
    audio, video, data = session.media
    mids = [m.rtp.muxId for m in session.media]
    check(any(g.semantic == "BUNDLE" and g.items == mids for g in session.group), "BUNDLE")
    check(all(m.port and not m.ice_candidates for m in session.media), "active, candidate-free sections")
    check(data.fmt == ["webrtc-datachannel"] and data.sctp_port == 5000, "SCTP")
    direction = "recvonly" if answer else "sendrecv"
    check(audio.direction == video.direction == direction, "direction")
    if not answer:
        check((audio.msid, video.msid) == ("skydive audio", "skydive screen"), "stream and track IDs")
    check([c.mimeType.lower() for c in audio.rtp.codecs] == ["audio/opus"], "Opus")
    codecs = video.rtp.codecs
    check({c.mimeType.lower() for c in codecs} == {"video/h264", "video/rtx"}, "video codecs")
    primary = {c.payloadType: c.parameters for c in codecs if c.mimeType.lower() == "video/h264"}
    repairs = {c.parameters["apt"] for c in codecs if c.mimeType.lower() == "video/rtx"}
    check(repairs == primary.keys(), "RTX payload associations")
    check(all(p.get("packetization-mode") == "1" for p in primary.values()), "packetization")
    return [p["profile-level-id"] for p in primary.values()]


def compile_peer(framework_dir, output, source="native_offer.m"):
    subprocess.run([
        "xcrun", "clang", "-fobjc-arc", "-fmodules", f"-fmodules-cache-path={output.parent}/modules",
        f"-F{framework_dir}", "-framework", "Foundation", "-framework", "LiveKitWebRTC",
        f"-Wl,-rpath,{framework_dir}", str(Path(__file__).with_name(source)), "-o", str(output),
    ], check=True)


async def compare(executable):
    async def exchange(raw, peer):
        python = profile(raw)
        result = subprocess.run([executable], input=raw.encode(), capture_output=True, timeout=30)
        if result.returncode:
            stages = [line for line in result.stderr.decode(errors="replace").splitlines()
                      if line.startswith("Native comparison failed at ")]
            raise RuntimeError(stages[-1] if stages else "native peer failed")
        native, answer = json.loads(result.stdout)
        reference = profile(native)
        selection = profile(answer, answer=True)
        await peer.setRemoteDescription(RTCSessionDescription(sdp=answer, type="answer"))
        check(all(t.currentDirection == "sendonly" for t in peer.getTransceivers()), "answer direction")
        for name, values in (("Python offer", python), ("Native offer", reference), ("Native answer", selection)):
            print(f"{name} | H.264 {', '.join(values)}")
        print("Both stacks accepted the synthetic descriptions | Opus, H.264, RTX, SCTP")
    await capture_offer(inspect_offer=exchange)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("framework_dir", type=Path, help="directory containing LiveKitWebRTC.framework")
    args = parser.parse_args()
    with TemporaryDirectory() as temp:
        binary = Path(temp) / "native_offer"
        compile_peer(args.framework_dir.resolve(), binary)
        asyncio.run(compare(binary))
