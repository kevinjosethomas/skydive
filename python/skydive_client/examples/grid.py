"""Two-turn simulator. Run from an environment with the wheel installed."""
import asyncio
import struct
import zlib
from dataclasses import dataclass

from skydive_client import Client, Observation

DIRECTIONS = {"north": (0, -1), "east": (1, 0), "south": (0, 1), "west": (-1, 0)}


def grid_png(player, goal):
    """Draw only synthetic pixels. No screen capture or image dependencies."""
    def chunk(tag, data):
        return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", zlib.crc32(tag + data))

    pixels = bytearray()
    for y in range(240):
        pixels.append(0)
        for x in range(400):
            cell = (x // 80, y // 80)
            color = (40, 53, 75)
            if min(x % 80, y % 80) < 4:
                color = (14, 21, 34)
            elif cell == player:
                color = (40, 185, 255)
            elif cell == goal:
                color = (255, 195, 38)
            pixels.extend(color)
    header = struct.pack(">IIBBBBB", 400, 240, 8, 2, 0, 0, 0)
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", header) + chunk(b"IDAT", zlib.compress(pixels)) + chunk(b"IEND", b"")


@dataclass
class Grid:
    position: tuple[int, int] = (1, 1)
    steps: int = 0
    goals = ((2, 1), (2, 2))

    @property
    def done(self):
        return self.steps == len(self.goals)

    def observe(self):
        x, y = self.position
        return Observation(
            "Move the blue square onto the gold square. Choose one direction. North is up.",
            sensors={"column": x, "row": y, "steps left": len(self.goals) - self.steps},
            image=grid_png(self.position, self.goals[self.steps]),
        )

    def step(self, action):
        if self.done or action not in DIRECTIONS:
            raise ValueError("Inactive or unknown action")
        x, y = self.position
        dx, dy = DIRECTIONS[action]
        candidate = (x + dx, y + dy)
        if candidate != self.goals[self.steps]:
            raise ValueError("Incorrect move, simulation ended")
        self.position = candidate
        self.steps += 1


async def run(timeout=180):
    grid = Grid()
    async with Client() as client:
        while not grid.done:
            decision = await client.select(grid.observe(), {k: k.title() for k in DIRECTIONS}, timeout=timeout)
            print(f"Turn {decision.turn} · {decision.action} · {decision.elapsed_ms:.0f} ms", flush=True)
            grid.step(decision.action)
    print(f"Completed {grid.steps} moves at {grid.position}", flush=True)


if __name__ == "__main__":
    asyncio.run(run())
