# /// script
# requires-python = ">=3.11,<3.14"
# dependencies = ["openai-skydive==0.1.0", "lerobot-env-so101==0.4.0", "mujoco>=3.4,<4", "aiohttp"]
# ///
"""Skydive selects motion primitives in LeRobot's third-party SO-101 MuJoCo environments."""
import asyncio

from skydive import ActionSpace, SkydiveSession, VideoInput
from _live import adapter, drive, key, options
from _so101 import native_launcher, simulation


async def main(args):
    signal = adapter(args)
    goal = "Lift the cube more than 10 cm." if args.task == "pick" else (
        "Pick up the cube, carry it to the green disc, lower it and release it there.")
    controls = "C closes, O opens, L lifts. "
    if args.task == "place":
        controls += "T transports to goal, B lowers, R retreats. "
    prompt = (f"Control the simulated SO-101 arm. {goal} Press a single letter "
              "for each motion. Start by pressing H to align over the cube. D moves to grasp height. "
              f"{controls}The gripper starts open. Wait for each motion to finish before pressing another key. "
              "Choose motions until the task succeeds. Do not type text.")
    with simulation(args) as arm:
        actions = ActionSpace({"computer.press": lambda cmd: arm.keys.get(key(cmd))})
        async with SkydiveSession(signal, actions, video=VideoInput(arm.frames(), fps=15),
                                  instruction=prompt) as session:
            try:
                async with asyncio.timeout(args.seconds):
                    await drive(session, arm.start, arm.tick, 20, args.trace)
            except TimeoutError:
                print("Timed out")


if __name__ == "__main__":
    parser = options()
    parser.add_argument("--task", choices=["pick", "place"], default="place")
    parser.add_argument("--randomize", action="store_true")
    parser.add_argument("--seconds", type=int, default=60)
    args = parser.parse_args()
    native_launcher(args)
    asyncio.run(main(args))
