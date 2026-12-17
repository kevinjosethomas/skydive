"""Compare decoded frames with available RTCP reports at a local test deadline."""
import asyncio

from media_roundtrip import LocalPeer, frames, tone
from skydive import ActionSpace, AudioInput, Client, RemoteError, VideoInput


async def trial(delay):
    peer = LocalPeer()
    client = Client(peer.signal, ActionSpace({"simulation": lambda _: None}),
                    audio=AudioInput(tone(440)), video=VideoInput(frames(True), fps=20),
                    wait_for_session=True)

    async def stop_peer():
        await peer.open.wait()
        peer.channel.send('{"type":"session.created","session":{"id":"example"}}')
        reads = {kind: asyncio.create_task(track.recv()) for kind, track in peer.tracks.items()}
        try:
            await asyncio.sleep(delay)
            decoded = {kind for kind, task in reads.items() if task.done() and task.result() is not None}
            peer.channel.send('{"type":"error","error":{"code":"example","message":"controlled shutdown"}}')
            return decoded
        finally:
            for task in reads.values():
                task.cancel()
            await asyncio.gather(*reads.values(), return_exceptions=True)

    stop = asyncio.create_task(stop_peer())
    try:
        async with asyncio.timeout(8):
            try:
                async with client:
                    await anext(client.actions())
            except RemoteError as exc:
                if exc.code != "example":
                    raise
            else:
                raise AssertionError("expected a controlled remote error")
            decoded = await stop
            stats = await client.media_stats()
            elapsed_ms = round((client.remote_error_at - client.session_created_at) * 1000)
            for kind in ("audio", "video"):
                print(f"{elapsed_ms} ms | {kind} | sent {stats[kind].packets_sent} packets | "
                      f"decoded {kind in decoded} | receiver report {stats[kind].receiver_report_seen}")
    finally:
        stop.cancel()
        await asyncio.gather(stop, return_exceptions=True)
        await peer.peer.close()


async def main():
    for delay in (0.2, 0.2, 0.2, 2.0):
        await trial(delay)


if __name__ == "__main__":
    asyncio.run(main())
