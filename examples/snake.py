# /// script
# requires-python = ">=3.11,<3.14"
# dependencies = ["openai-skydive==0.1.0", "gymnasium-snake-game==0.2.1", "aiohttp"]
# ///
import asyncio
import random
from contextlib import closing

from gymnasium_snake_game import SnakeEnv
from skydive import ActionSpace, SkydiveSession, VideoInput
from _live import adapter, drive, frames, key, options


async def main(args):
    signal = adapter(args)
    random.seed(args.seed)
    keys = list("oiup") if args.actions == "oiup" else ["up", "down", "left", "right"]
    bindings = dict(zip(keys, range(4)))
    actions = ActionSpace({"computer.press": lambda cmd: bindings.get(key(cmd))})
    prompt = (f"Play Snake. Press {', '.join(keys)} for up, down, left, right respectively. "
              "Move the lime head to red fruit. Avoid walls and your body. Only press to turn.")
    with closing(SnakeEnv(render_mode="human", block_size=44, max_step=args.steps,
                          head_color=(202, 255, 92), food_color=(255, 86, 98))) as env:
        env.reset()
        turns = []

        def steer(turn):
            if turns or turn // 2 == env.snake.direction // 2:
                return False
            turns.append(turn)
            return True

        def tick():
            _, _, dead, limit, _ = env.step(turns.pop() if turns else env.snake.direction)
            return dead or limit

        async with SkydiveSession(signal, actions, video=VideoInput(frames(), fps=20), instruction=prompt) as session:
            await drive(session, steer, tick, args.speed, args.trace)
        print(f"tiles={env.snake.current_step} score={env.snake.score}")


if __name__ == "__main__":
    parser = options()
    parser.add_argument("--actions", choices=("computer", "oiup"), default="computer")
    parser.add_argument("--speed", type=int, choices=range(1, 11), default=1)
    parser.add_argument("--steps", type=int, default=200)
    asyncio.run(main(parser.parse_args()))
