"""Local test peer. Choose a turn from the decoded picture without reading game state."""
import json
import struct
from collections import deque

import numpy as np

from media_roundtrip import LocalPeer
from skydive import Answer


def capture_ms(picture):
    for item in picture.side_data.values():
        data = bytes(item)
        if data.startswith(bytes.fromhex("768bb58b6d65473fa68d5354494d4503")):
            seconds, fraction = struct.unpack_from(">II", data, 16)
            return seconds * 1000 + ((fraction * 1000) >> 32)
    raise ValueError("No STIME timestamp on the received frame")


def choose(grid, head):
    """Find the shortest open path to food. Fall back to a free neighbor."""
    rows, cols = grid.shape
    queue = deque([(head, None)])
    seen = {head}
    fallback = None
    while queue:
        (x, y), first = queue.popleft()
        for key, pos in (("up", (x, y-1)), ("right", (x+1, y)),
                         ("down", (x, y+1)), ("left", (x-1, y))):
            a, b = pos
            if not (0 <= a < cols and 0 <= b < rows) or pos in seen or grid[b, a] == 2:
                continue
            if grid[b, a] == 3:
                return first or key
            fallback = fallback or key
            seen.add(pos)
            queue.append((pos, first or key))
    return fallback


class SnakePeer(LocalPeer):
    def __init__(self, cols, rows, cell, left, top, head, body, food, actions):
        super().__init__()
        self.x = left + np.arange(cols)*cell + cell//2
        self.y = top + np.arange(rows)*cell + cell//2
        self.palette = np.array([(24, 39, 55), head, body, food], dtype=np.int32)
        self.actions = actions
        self.results = []

    def send(self, kind, **data):
        self.channel.send(json.dumps(dict(type=kind, **data)))

    def receive(self, raw):
        event = json.loads(raw)
        if event["type"] == "session.close":
            return
        if event["type"] == "computer.command.results":
            self.results.extend(event["results"])
        self.send("input.accepted", delivery="inference_transport",
                  client_event_id=event["event_id"], submission_id=event.get("submission_id"))

    async def signal(self, offer):
        answer = await super().signal(offer)
        self.channel.on("message", self.receive)
        return Answer(answer.sdp, session_id="snake")

    async def run(self):
        await self.open.wait()
        self.send("session.created", session={"id": "snake"})
        previous = None
        heading = "right"
        seq = 0
        while True:
            picture = await self.tracks["video"].recv()
            pixels = picture.to_ndarray(format="rgb24")[np.ix_(self.y, self.x)]
            distance = ((pixels[:, :, None, :] - self.palette)**2).sum(axis=-1)
            grid = distance.argmin(axis=-1)
            heads = np.argwhere(grid == 1)
            if len(heads) != 1:
                continue
            head = tuple(reversed(heads[0]))
            if head == previous:
                continue
            if previous is not None:
                dx, dy = head[0] - previous[0], head[1] - previous[1]
                if dx == 0:
                    heading = "down" if dy > 0 else "up"
                elif dy == 0:
                    heading = "right" if dx > 0 else "left"
            previous = head
            key = choose(grid, head)
            if key and key != heading:
                command = ({"type": "snake.turn", "direction": key} if self.actions == "snake"
                           else {"type": "computer.press", "key": key})
                seq += 1
                self.send("computer.commands", batch_seq=seq, updates=[{
                    "op": "ready", "command_id": str(seq),
                    "input_video_capture_ntp_ms": capture_ms(picture),
                    "command": command,
                }])
