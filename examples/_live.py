"""Shared CLI and real-time event loop for authenticated Skydive examples."""
import argparse
import asyncio
import importlib
import os
from collections import Counter

import pygame
from av import VideoFrame


def options():
    parser = argparse.ArgumentParser()
    parser.add_argument("--signal", required=True, metavar="MODULE:FUNCTION",
                        help="your authenticated async Skydive signaling adapter")
    parser.add_argument("--headless", action="store_true")
    parser.add_argument("--trace", action="store_true")
    parser.add_argument("--seed", type=int, default=42)
    return parser


def adapter(args):
    if args.headless:
        os.environ["SDL_VIDEODRIVER"] = "dummy"
    module, name = args.signal.split(":")
    return getattr(importlib.import_module(module), name)


async def frames():
    """Only the example's Pygame surface is captured."""
    while pygame.display.get_surface() is not None:
        pixels = pygame.surfarray.array3d(pygame.display.get_surface())
        yield VideoFrame.from_ndarray(pixels.transpose(1, 0, 2), format="rgb24")


def key(command):
    value = command.get("key") or command.get("character")
    return value.lower().removeprefix("arrow").strip("_") if isinstance(value, str) else ""


async def drive(session, accept, tick, hz, trace):
    """Queue a control input when it arrives. Advance the simulation on its own clock."""
    async def consume():
        async for event in session.events():
            if event.action is not None:
                status = "succeeded" if accept(event.action) else "skipped"
                session.send_result(event.update.command_id, status)
                if trace:
                    print(f"tick={ticks} action={event.action} {status}", flush=True)

    ticks = 0
    listener = asyncio.create_task(consume())
    loop = asyncio.get_running_loop()
    deadline = loop.time() + 1 / hz
    try:
        while pygame.display.get_init():
            if listener.done():
                await listener
                raise ConnectionError("Session ended before the simulation finished")
            for event in pygame.event.get():
                if event.type == pygame.QUIT or event.type == pygame.KEYDOWN and event.key == pygame.K_ESCAPE:
                    return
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
            counts = Counter(r.kind for r in session.lifecycle)
            print(f"frames={session.frames.count} batches={counts['batch.received']} "
                  f"mapped={counts['action.projected']} unmapped={counts['command.unmapped']} "
                  f"stale={counts['command.stale']}")
