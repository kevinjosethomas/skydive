# /// script
# requires-python = ">=3.11,<3.14"
# dependencies = ["openai-skydive==0.1.0", "lerobot-env-so101==0.4.0", "pygame-ce>=2.5", "aiohttp"]
# ///
"""Skydive selects motion primitives in LeRobot's third-party SO-101 MuJoCo environments."""
import asyncio
from contextlib import closing

import gymnasium as gym
import lerobot_env_so101 as so
import numpy as np
import pygame as pg
from lerobot_env_so101.scripted.pick_place import (
    CAREFUL_SPEED, CLOSE_STEPS, GOAL_TOLERANCE, OPEN_STEPS, Phase, phase_target,
)
from skydive import ActionSpace, SkydiveSession, VideoInput
from _live import adapter, drive, frames, key, options

SCALE = 0.02
PICK = {"h": Phase.HOVER, "d": Phase.DESCEND, "c": Phase.CLOSE, "l": Phase.LIFT, "o": Phase.OPEN}
PLACE = {**PICK, "t": Phase.TRAVERSE, "b": Phase.LOWER, "r": Phase.RETREAT}


class Arm:
    """One model-selected target at a time. No automatic phase transitions."""

    def __init__(self, task, seed, randomize):
        self.place = task == "place"
        self.keys = PLACE if self.place else PICK
        self.env = gym.make(so.PICK_PLACE_ENV_ID if self.place else so.ENV_ID,
                            top_down_ik=True, jaw_pads=True, action_scale=SCALE,
                            random_block_position=randomize,
                            render_spec=so.GymRenderingSpec(width=640, height=480))
        obs, _ = self.env.reset(seed=seed)
        self.state = obs["environment_state"]
        self.table = float(self.state[2])
        self.peak_lift = 0.0
        self.grip = 1.0
        self.phase = None
        self.status = "Ready"
        self.steps = self.commands = 0
        self.success = self.done = False

    def close(self):
        self.env.close()

    def start(self, phase):
        if self.phase is not None or self.done:
            return False
        self.phase = phase
        self.commands += 1
        self.status = f"Moving: {phase.name}"
        self.remaining = {Phase.CLOSE: CLOSE_STEPS, Phase.OPEN: OPEN_STEPS}.get(phase, 35)
        if phase in (Phase.CLOSE, Phase.OPEN):
            self.grip = float(phase == Phase.OPEN)
        return True

    def step(self):
        phase = self.phase
        if phase is None:
            return
        delta = np.zeros(3)
        if phase not in (Phase.CLOSE, Phase.OPEN):
            pos = self.env.unwrapped.ik_point_pos
            target = phase_target(phase, pos, self.state[:3], self.state[3:], self.table)
            if not self.place and phase == Phase.LIFT:
                target[2] = self.table + 0.14
            error = target - pos
            if np.linalg.norm(error) < GOAL_TOLERANCE:
                self.finish("Done")
                return
            limit = CAREFUL_SPEED if phase in (Phase.DESCEND, Phase.LIFT, Phase.LOWER) else 1
            delta = np.clip(error / SCALE, -limit, limit)
        action = np.array([*delta, self.grip], dtype=np.float32)
        obs, _, terminated, truncated, info = self.env.step(action)
        self.steps += 1
        self.state = obs["environment_state"]
        self.peak_lift = max(self.peak_lift, float(self.state[2]) - self.table)
        self.success = bool(info["succeed"])
        self.done = terminated or truncated
        self.remaining -= 1
        if self.done:
            self.finish("Success" if self.success else "Episode ended")
        elif not self.remaining:
            self.finish("Done" if phase in (Phase.OPEN, Phase.CLOSE) else "Target timeout")

    def finish(self, result):
        self.status = f"{result}: {self.phase.name}"
        self.phase = None

    def draw(self, screen, font):
        image = self.env.render()
        screen.fill("#101a25")
        screen.blit(pg.surfarray.make_surface(image.transpose(1, 0, 2)), (0, 0))
        if self.place:
            # The plugin's front camera omits the target. Project its 3 cm footprint.
            sim = self.env.unwrapped
            camera = sim.data.camera("front")
            focal = 240 / np.tan(np.deg2rad(sim.model.camera("front").fovy[0]) / 2)
            ring = []
            for angle in np.linspace(0, 2 * np.pi, 48, endpoint=False):
                point = self.state[3:] + np.array([0.03*np.cos(angle), 0.03*np.sin(angle), -self.table])
                x, y, z = (point - camera.xpos) @ camera.xmat.reshape(3, 3)
                ring.append((320 - focal*x/z, 240 + focal*y/z))
            pg.draw.lines(screen, "#61ffab", True, ring, 3)
        height = (self.state[2] - self.table) * 100
        for i, text in enumerate([
            f"SO-101    {self.status}    |    Cube lift {height:.1f} cm",
            "H hover    D descend    C close    L lift    O open",
            "T carry to goal    B lower    R retreat" if self.place else "Goal: lift cube over 10 cm",
        ]):
            screen.blit(font.render(text, True, "#adffcf" if i == 0 else "white"), (15, 493 + 32*i))
        pg.display.flip()


async def main(args):
    signal = adapter(args)
    pg.display.init()
    pg.font.init()
    screen = pg.display.set_mode((640, 600))
    pg.display.set_caption("SO-101 simulation | Skydive")
    font = pg.font.Font(None, 26)
    goal = "Lift the cube more than 10 cm." if args.task == "pick" else (
        "Pick up the cube, carry it to the green ring, lower it and release it there.")
    prompt = (f"Control the simulated SO-101 arm. {goal} Press a single letter from the legend "
              "for each motion. Start by pressing H to align over the cube. D moves to grasp height. "
              "The gripper starts open. Wait for each motion to finish before pressing another key. "
              "Choose motions until the task succeeds. Do not type text.")
    with closing(Arm(args.task, args.seed, args.randomize)) as arm:
        arm.draw(screen, font)
        actions = ActionSpace({"computer.press": lambda cmd: arm.keys.get(key(cmd))})

        def tick():
            if arm.phase:
                arm.step()
                arm.draw(screen, font)
            return arm.done

        try:
            async with SkydiveSession(signal, actions, video=VideoInput(frames(), fps=15),
                                      instruction=prompt) as session:
                async with asyncio.timeout(args.seconds):
                    await drive(session, arm.start, tick, 20, args.trace)
        except TimeoutError:
            print("Timed out")
        finally:
            print(f"task={args.task} commands={arm.commands} steps={arm.steps} "
                  f"peak_lift_cm={arm.peak_lift*100:.1f} success={arm.success} status={arm.status}")


if __name__ == "__main__":
    parser = options()
    parser.add_argument("--task", choices=["pick", "place"], default="place")
    parser.add_argument("--randomize", action="store_true")
    parser.add_argument("--seconds", type=int, default=60)
    try:
        asyncio.run(main(parser.parse_args()))
    finally:
        pg.quit()
