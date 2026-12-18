"""Shared CLI and real-time event loop for authenticated Skydive examples."""
import argparse
import asyncio
import importlib
from collections import Counter


def options():
    parser = argparse.ArgumentParser()
    parser.add_argument("--signal", metavar="MODULE:FUNCTION",
                        help="your authenticated async Skydive signaling adapter")
    parser.add_argument("--headless", action="store_true")
    parser.add_argument("--trace", action="store_true")
    parser.add_argument("--seed", type=int, default=42)
    return parser


def adapter(args, **settings):
    if not args.signal:
        from skydive import signaler
        return signaler(**settings)
    module, name = args.signal.split(":")
    return getattr(importlib.import_module(module), name)


def key(command):
    value = command.get("key") or command.get("character")
    return value.lower().removeprefix("arrow").strip("_") if isinstance(value, str) else ""


async def drive(session, accept, tick, hz, trace, *, failure_reason=None):
    """Queue a control input when it arrives. Advance the simulation on its own clock."""
    async def consume():
        async for event in session.events():
            if event.action is not None:
                status = "succeeded" if accept(event.action) else "failed"
                session.send_result(event.update.command_id, status,
                                    code="invalid_command" if status == "failed" else None)
                if trace:
                    detail = f" ({failure_reason()})" if failure_reason and status == "failed" else ""
                    print(f"tick={ticks} action={event.action} {status}{detail}", flush=True)

    def report():
        counts = Counter(r.kind for r in session.lifecycle)
        print(f"frames={session.frames.count} batches={counts['batch.received']} "
              f"mapped={counts['action.projected']} unmapped={counts['command.unmapped']} "
              f"stale={counts['command.stale']} receipts={counts['result.accepted']}", flush=True)

    ticks = 0
    listener = asyncio.create_task(consume())
    loop = asyncio.get_running_loop()
    next_report = loop.time() + 5
    deadline = loop.time() + 1 / hz
    try:
        while True:
            if listener.done():
                await listener
                raise ConnectionError("Session ended before the simulation finished")
            if trace and loop.time() >= next_report:
                report()
                next_report = loop.time() + 5
            if loop.time() >= deadline:
                ticks += 1
                if tick():
                    return
                deadline = loop.time() + 1 / hz
            await asyncio.sleep(0.01)
    finally:
        listener.cancel()
        await asyncio.gather(listener, return_exceptions=True)
        if trace:
            report()
