# /// script
# requires-python = ">=3.11,<3.14"
# dependencies = ["openai-skydive==0.1.0", "gymnasium-snake-game==0.2.1", "aiohttp"]
# ///
import asyncio
import random
from contextlib import closing

from _snake import Board, frames
from skydive import ActionSpace, SkydiveSession, VideoInput
from _live import adapter, drive, key, options


async def main(args):
    signal = adapter(args)
    random.seed(args.seed)
    keys = list("oiup") if args.actions == "oiup" else ["up", "down", "left", "right"]
    bindings = dict(zip(keys, range(4)))
    actions = ActionSpace({"computer.press": lambda cmd: bindings.get(key(cmd))})
    prompt = (f"Play Snake. Press {', '.join(keys)} for up, down, left, right respectively. "
              "Move the lime head to red fruit. Avoid walls and your body. Only press to turn.")
    with closing(Board(args)) as board:
        async with SkydiveSession(signal, actions, video=VideoInput(frames(), fps=20), instruction=prompt) as session:
            await drive(session, board.steer, board.tick, args.speed, args.trace)


if __name__ == "__main__":
    parser = options()
    parser.add_argument("--actions", choices=("computer", "oiup"), default="computer")
    parser.add_argument("--speed", type=int, choices=range(1, 11), default=1)
    parser.add_argument("--steps", type=int, default=200)
    asyncio.run(main(parser.parse_args()))
