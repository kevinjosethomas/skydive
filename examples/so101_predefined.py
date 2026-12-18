# /// script
# requires-python = ">=3.11,<3.14"
# dependencies = ["openai-skydive==0.1.0", "lerobot-env-so101==0.4.0", "mujoco>=3.4,<4"]
# [tool.uv.sources]
# openai-skydive = { path = ".." }
# ///
"""Skydive selects motions. The controller uses simulated cube and goal coordinates."""
import asyncio

import gymnasium as gym
import lerobot_env_so101 as so
import numpy as np
import mujoco as mj
from av import VideoFrame
from lerobot_env_so101.scripted.pick_place import (
    CAREFUL_SPEED, CLOSE_STEPS, GOAL_TOLERANCE, OPEN_STEPS, Phase, phase_target,
)

from skydive import ActionSpace, SkydiveSession, VideoInput
from _live import adapter, drive, key, options
from _so101 import native_launcher, simulation


SCALE = 0.02
PICK = {"h": Phase.HOVER, "d": Phase.DESCEND, "c": Phase.CLOSE, "l": Phase.LIFT, "o": Phase.OPEN}
PLACE = {**PICK, "t": Phase.TRAVERSE, "b": Phase.LOWER, "r": Phase.RETREAT}


class Arm:
    """One model-selected target at a time. No automatic phase transitions."""

    def __init__(self, task, seed, randomize):
        self.viewer = None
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

    def tick(self):
        if self.viewer and not self.viewer.is_running():
            return True
        if self.phase:
            self.step()
        if self.viewer:
            self.viewer.set_texts((None, None, f"SO-101   {self.status}", None))
            self.viewer.sync()
        return self.done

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

    def mark_goal(self, scene):
        if self.place:
            x, y = self.state[3:5]
            mj.mjv_initGeom(scene.geoms[scene.ngeom], mj.mjtGeom.mjGEOM_CYLINDER,
                            np.array([0.03, 0.001, 0.0]), np.array([x, y, 0.001]),
                            np.eye(3).ravel(), np.array([0.1, 1, 0.4, 0.8], np.float32))
            scene.ngeom += 1

    async def frames(self):
        while True:
            self.renderer.update_scene(self.env.unwrapped.data, camera="front")
            self.mark_goal(self.renderer.scene)
            yield VideoFrame.from_ndarray(self.renderer.render(), format="rgb24")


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
    with simulation(args, Arm) as arm:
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
