"""Opt-in local video and data channel round trip with the public native peer."""
import argparse
import asyncio
import json
import sys
from enum import StrEnum
from pathlib import Path
from tempfile import TemporaryDirectory

from aiortc.sdp import SessionDescription

from compare_native_offer import check, compile_peer
from skydive import ActionSpace, Answer, Client, Operation, VideoInput

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "examples"))
from media_roundtrip import frames


class Step(StrEnum):
    WAIT = "wait"
    LEFT = "left"
    RIGHT = "right"


async def trial(binary, right):
    child = await asyncio.create_subprocess_exec(
        binary, stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE,
    )

    async def signal(offer):
        local = SessionDescription.parse(offer.sdp)
        addresses = {c.ip for m in local.media for c in m.ice_candidates if c.type == "host"}
        check(addresses, "local addresses")
        child.stdin.write(offer.sdp.encode())
        await child.stdin.drain()
        child.stdin.close()
        line = await child.stdout.readline()
        check(line, "native answer")
        answer, = json.loads(line)
        remote = SessionDescription.parse(answer)
        check([m.kind for m in remote.media] == ["video", "application"], "video and data")
        check(remote.media[0].direction == "recvonly", "receive-only video")
        check({c.mimeType.lower() for c in remote.media[0].rtp.codecs} == {"video/h264", "video/rtx"},
              "native H.264 answer")
        for m in remote.media:
            m.ice_candidates = [c for c in m.ice_candidates
                                if c.type == "host" and c.protocol.lower() == "udp" and c.ip in addresses]
        check(remote.media[0].ice_candidates, "same-host UDP candidates")
        return Answer(str(remote), session_id="local-video")

    try:
        space = ActionSpace({"computer.text": lambda command: Step(command["text"])})
        async with asyncio.timeout(25), Client(signal, space, video=VideoInput(frames(right), fps=20)) as client:
            check(client.session.session_id == "local-video", "session gate")
            client.send_text("inspect")
            events = client.events()
            pending = await anext(events)
            check(not pending.binary and pending.action == Step.WAIT, "pending action")
            pending_id = pending.update.command_id
            client.send_text("interrupt")
            await client.wait_cancelled(pending_id)
            cancelled = await anext(events)
            check(cancelled.update.op == Operation.CANCELLED and cancelled.update.command_id == pending_id
                  and cancelled.action is None and not cancelled.binary, "matching cancellation")
            try:
                client.send_result(pending_id, "succeeded")
            except ValueError:
                pass
            else:
                raise AssertionError("cancelled result sent")
            event = await anext(events)
            check(event.binary and event.action == (Step.RIGHT if right else Step.LEFT), "binary decision")
            client.send_result(event.update.command_id, "succeeded")
            contrast = int(await child.stdout.readline())
            check(abs(contrast) > 100 and (contrast > 0) == right, "decoded frame contrast")
            await events.aclose()
        check(await asyncio.wait_for(child.wait(), 5) == 0, "native exit")
        print(f"Native receiver | luma contrast {contrast:+d} | {event.action} | cancellation and result verified")
    finally:
        if child.returncode is None:
            child.kill()
        _, errors = await child.communicate()
        for line in errors.decode(errors="replace").splitlines():
            if line.startswith("Native comparison failed at "):
                print(line, file=sys.stderr)


async def run(binary):
    for right in (True, False):
        await trial(binary, right)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("framework_dir", type=Path, help="directory containing LiveKitWebRTC.framework")
    args = parser.parse_args()
    with TemporaryDirectory() as temp:
        binary = Path(temp) / "native_video"
        compile_peer(args.framework_dir.resolve(), binary, "native_video.m")
        asyncio.run(run(binary))
