# /// script
# requires-python = ">=3.11,<3.14"
# dependencies = ["openai-skydive==0.1.0", "lerobot-env-so101==0.4.0", "mujoco>=3.4,<4"]
# [tool.uv.sources]
# openai-skydive = { path = ".." }
# ///
"""Skydive controls XYZ, pitch, roll and grip in LeRobot's third-party SO-101 MuJoCo environments."""
import asyncio

from skydive import ActionSpace, SkydiveSession, VideoInput
from _live import adapter, drive, options
from _so101 import control, native_launcher, simulation


async def main(args):
    signal = adapter(args)
    goal = "Lift the cube more than 10 cm." if args.task == "pick" else (
        "Pick up the cube, carry it to the green disc, lower it and release it there.")
    prompt = (f"Play the robot game. Start pressing letter keys now. {goal} "
              "Left overhead view: WASD moves up/left/down/right. Right side view: Q/E raise/lower. "
              "R/F tilt down/up, Z/X roll. Gripper starts 40% open. O opens and C closes by 10 percentage points per press. "
              "Check both views and keep adjusting until done.")
    with simulation(args) as arm:
        actions = ActionSpace({f"computer.{op}": control for op in ("press", "hold", "release")})
        async with SkydiveSession(signal, actions, video=VideoInput(arm.frames(), fps=15),
                                  instruction=prompt) as session:
            try:
                async with asyncio.timeout(args.seconds):
                    await drive(session, arm.start, arm.tick, 20, args.trace,
                                failure_reason=lambda: arm.status)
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
