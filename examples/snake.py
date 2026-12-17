# /// script
# requires-python = ">=3.11"
# dependencies = ["openai-skydive==0.1.0", "numpy>=1.26", "pygame-ce>=2.5,<3"]
# ///
"""Pygame Snake with a local WebRTC player, keyboard play or your own signaler."""
import argparse
import asyncio
import importlib
import os
import random
from collections import Counter
from enum import Enum

import pygame as pg
from av import VideoFrame

from skydive import ActionSpace, SkydiveSession, VideoInput

COLS, ROWS, CELL = 18, 14, 32
LEFT, TOP = 24, 88
SIZE = (2 * LEFT + COLS * CELL, TOP + ROWS * CELL + 56)
HEAD, BODY, FOOD = (202, 255, 92), (41, 193, 134), (255, 86, 98)
PROMPT = ("Play Snake. Steer the lime head toward the red fruit with arrow keys. "
          "Avoid walls and the green body. The snake moves right automatically. Press a key only to change direction.")


class Turn(Enum):
    UP = (0, -1)
    DOWN = (0, 1)
    LEFT = (-1, 0)
    RIGHT = (1, 0)


OIUP = {"o": Turn.UP, "i": Turn.DOWN, "u": Turn.LEFT, "p": Turn.RIGHT}


def parse_oiup(command):
    key = command.get("key") or command.get("character")
    return OIUP.get(key.lower()) if isinstance(key, str) else None


def parse_turn(command):
    key = command.get("key") or command.get("character")
    if isinstance(key, str):
        name = key.upper().removeprefix("ARROW").strip("_")
        return Turn.__members__.get({"W": "UP", "A": "LEFT", "S": "DOWN", "D": "RIGHT"}.get(name, name))
    return None


def parse_direction(command):
    direction = command.get("direction")
    if isinstance(direction, str) and direction in ("up", "down", "left", "right"):
        return Turn[direction.upper()]
    return None


def inside(pos):
    return 0 <= pos[0] < COLS and 0 <= pos[1] < ROWS


class Game:
    def __init__(self, seed=None):
        self.random = random.Random(seed)
        self.snake = [(8, 7), (7, 7), (6, 7)]
        self.food = (11, 5)
        self.direction = Turn.RIGHT
        self.pending = None
        self.steps = self.score = self.turns = 0
        self.running = False
        self.end = None

    def steer(self, turn):
        dx, dy = self.direction.value
        if self.end or self.pending or turn == self.direction or turn.value == (-dx, -dy):
            return False
        self.pending = turn
        return True

    def step(self):
        if self.pending:
            self.turns += 1
            self.direction = self.pending
        self.pending = None
        x, y = self.snake[0]
        dx, dy = self.direction.value
        head = x + dx, y + dy
        if not inside(head) or head in self.snake[:-1]:
            self.end = "Game over"
            return
        self.steps += 1
        self.snake.insert(0, head)
        if head != self.food:
            self.snake.pop()
            return
        self.score += 1
        occupied = set(self.snake)
        free = [(x, y) for y in range(ROWS) for x in range(COLS) if (x, y) not in occupied]
        self.food = self.random.choice(free) if free else None
        if not free:
            self.end = "Board cleared"


class Board:
    def __init__(self, headless, mode):
        self.screen = pg.Surface(SIZE) if headless else pg.display.set_mode(SIZE)
        self.headless = headless
        self.mode = mode
        self.title = pg.font.Font(None, 46)
        self.small = pg.font.Font(None, 24)
        self.grid = pg.Surface(SIZE)
        self.grid.fill("#0c1522")
        for y in range(ROWS):
            for x in range(COLS):
                pg.draw.rect(self.grid, "#192939" if (x + y) % 2 else "#162534",
                             (LEFT + x*CELL, TOP + y*CELL, CELL, CELL))

    def draw(self, game, status):
        screen = self.screen
        screen.blit(self.grid, (0, 0))
        screen.blit(self.title.render("Snake", True, HEAD), (LEFT, 24))
        screen.blit(self.small.render(self.mode, True, "#a5bbce"), (150, 36))
        score = self.title.render(f"{game.score:03}", True, "white")
        screen.blit(score, (SIZE[0] - LEFT - score.get_width(), 24))
        if game.food:
            x, y = game.food
            center = LEFT + x*CELL + 16, TOP + y*CELL + 16
            pg.draw.circle(screen, FOOD, center, 12)
            pg.draw.circle(screen, "#ffccd1", (center[0]-4, center[1]-5), 3)
        for i, (x, y) in enumerate(game.snake):
            rect = pg.Rect(LEFT + x*CELL + 1, TOP + y*CELL + 1, 30, 30)
            pg.draw.rect(screen, BODY if i else HEAD, rect, border_radius=9)
            if not i:
                dx, dy = game.direction.value
                for side in (-6, 6):
                    pg.draw.circle(screen, "#0c1522", (rect.centerx + 6*dx + side*dy,
                                                       rect.centery + 6*dy + side*dx), 3)
        screen.blit(self.small.render(status, True, "#c1d6e7"), (LEFT, SIZE[1]-36))
        if not self.headless:
            pg.display.flip()

    async def frames(self):
        while True:
            pixels = pg.surfarray.array3d(self.screen).transpose(1, 0, 2)
            yield VideoFrame.from_ndarray(pixels, format="rgb24")


async def control(signal, board, game, actions, trace=False):
    if actions == "snake":
        space = ActionSpace({"snake.turn": parse_direction})
        prompt = ('Play Snake. Send {"type":"snake.turn","direction":"up"} with direction '
                  'up, down, left or right. Steer the lime head toward red fruit. '
                  'Avoid the walls and green body. The snake moves right automatically. Only send turns.')
    elif actions == "oiup":
        space = ActionSpace({"computer.press": parse_oiup})
        bindings = ", ".join(f"{key.upper()} = {turn.name.lower()}" for key, turn in OIUP.items())
        prompt = (f"Play Snake. The only controls are {bindings}. Use single letter key presses. "
                  "The lime head moves right automatically at the start and keeps moving. "
                  "Tap a key ONLY when changing direction. No arrows or WASD. "
                  "Eat as many red fruits as possible while avoiding walls and the green body.")
    else:
        space = ActionSpace({"computer.press": parse_turn})
        prompt = PROMPT
    async def connect(offer):
        if trace:
            print(f"Local parsers={space.names} requested_actions={offer.requested_actions}", flush=True)
        return await signal(offer)

    async with SkydiveSession(
        connect, space,
        video=VideoInput(board.frames(), fps=20), instruction=prompt,
    ) as client:
        game.running = True
        if trace:
            print("Session ready, instruction accepted", flush=True)
        try:
            async for event in client.events():
                if trace and event.update.op == "ready" and event.update.command is not None:
                    kind = event.update.command["type"]
                    if kind not in ("snake.turn", "computer.press", "computer.text", "computer.sleep",
                                    "computer.hold", "computer.release", "computer.move", "computer.click"):
                        kind = "other"
                    if event.action is None:
                        print(f"tick={game.steps} {kind} no turn", flush=True)
                if event.action is not None:
                    accepted = game.steer(event.action)
                    if trace:
                        key = next((k for k, v in OIUP.items() if v == event.action), "") if actions == "oiup" else ""
                        print(f"tick={game.steps} {key.upper()} {event.action.name} "
                              f"{'queued' if accepted else 'ignored'}", flush=True)
                    client.send_result(event.update.command_id, "succeeded" if accepted else "skipped")
        finally:
            if trace:
                video = (await client.media_stats()).get("video")
                counts = Counter(r.kind for r in client.lifecycle)
                print(f"frames={client.frames.count} receiver_report={bool(video and video.receiver_report_seen)} "
                      f"command_batches={counts['batch.received']} mapped={counts['action.projected']} "
                      f"unmapped={counts['command.unmapped']} stale={counts['command.stale']}", flush=True)


async def play(args):
    game = Game(args.seed)
    mode = "Keyboard" if args.human else "External peer" if args.signal else "Local bot (offline)"
    board = Board(args.headless, mode)
    peer = None
    tasks = []
    if not args.human:
        if args.signal:
            module, name = args.signal.split(":")
            signal = getattr(importlib.import_module(module), name)
        else:
            from snake_peer import SnakePeer
            peer = SnakePeer(COLS, ROWS, CELL, LEFT, TOP, HEAD, BODY, FOOD, args.actions)
            signal = peer.signal
            tasks.append(asyncio.create_task(peer.run()))
        print("External adapter" if args.signal else "Local scripted peer (no API call)", flush=True)
        tasks.append(asyncio.create_task(control(signal, board, game, args.actions, args.trace)))

    loop = asyncio.get_running_loop()
    game.running = args.human
    deadline = None
    try:
        while True:
            for task in tasks:
                if task.done():
                    await task
                    raise ConnectionError("Session ended")
            for event in pg.event.get():
                if event.type == pg.QUIT or event.type == pg.KEYDOWN and event.key == pg.K_ESCAPE:
                    return
                if args.human and event.type == pg.KEYDOWN:
                    turn = parse_turn({"key": pg.key.name(event.key)})
                    if turn:
                        game.steer(turn)
            now = loop.time()
            if deadline is None and game.running:
                deadline = now + 1 / args.speed
            if deadline is not None and now >= deadline and not game.end:
                game.step()
                deadline = now + 1 / args.speed
            status = "Connecting..."
            if deadline:
                status = f"{game.steps} tiles  /  {game.turns} turns"
            board.draw(game, (game.end or status) + "    /    Esc to exit")
            if game.end or args.steps and game.steps >= args.steps:
                print(f"{game.end or 'Complete'}: tiles={game.steps} turns={game.turns} score={game.score}")
                if peer:
                    print(f"Peer received {len(peer.results)} command results")
                if not args.headless:
                    await asyncio.sleep(1)
                return game
            await asyncio.sleep(1/60)
    finally:
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
        if peer:
            await peer.peer.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--human", action="store_true", help="play with arrow keys or WASD")
    mode.add_argument("--signal", metavar="MODULE:FUNCTION", help="use your own async signaling adapter")
    parser.add_argument("--actions", choices=("computer", "snake", "oiup"), default="computer",
                        help="expected command schema from the peer")
    parser.add_argument("--trace", action="store_true", help="show peer mode, offer action names and received command types")
    parser.add_argument("--headless", action="store_true")
    parser.add_argument("--steps", type=int, help="stop after this many moves")
    parser.add_argument("--seed", type=int)
    parser.add_argument("--speed", type=int, choices=range(1, 11), default=4, help="moves per second")
    args = parser.parse_args()
    if args.actions == "oiup" and not args.signal:
        parser.error("The OIUP instruction test requires --signal with an external adapter.")
    if args.headless and args.human or args.steps is not None and args.steps < 1:
        parser.error("Keyboard play requires a window and --steps must be positive.")
    if args.headless:
        os.environ["SDL_VIDEODRIVER"] = "dummy"
    pg.display.init()
    pg.font.init()
    pg.display.set_caption("Snake | Skydive")
    try:
        asyncio.run(play(args))
    finally:
        pg.quit()
