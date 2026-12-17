"""Visual SO-101 teleoperation. Only the simulator scores the task."""
from contextlib import closing, contextmanager, ExitStack
import os
from pathlib import Path
import sys
import time

import gymnasium as gym
import lerobot_env_so101 as so
import numpy as np
import mujoco as mj
from av import VideoFrame
from lerobot_env_so101.gripper import normalized_to_ctrl
from lerobot_env_so101.mujoco_env import grasp_point_offset

from _live import key

# Overhead screen axes, height, downward pitch, axial roll and jaw opening.
KEYS = "wsadqerfzxoc"
STEP = np.array([-.015, .015, -.015, .015, .015, -.015,
                 np.pi/18, -np.pi/18, np.pi/18, -np.pi/18, 0.1, -0.1])


def control(cmd):
    action = cmd["type"].split(".")[-1]
    k = key(cmd)
    if k in set(KEYS) or (action == "release" and "key" not in cmd and "button" not in cmd):
        return action, k


class JointControl:
    """Keep LeRobot physics and scoring, bypass its fixed-orientation IK."""

    def apply_action(self, action):
        self.data.ctrl[:] = action
        mj.mj_step(self.model, self.data, nstep=self._n_substeps)


class Pick(JointControl, so.SO101PickCubeGymEnv):
    pass


class Place(JointControl, so.SO101PickPlaceGymEnv):
    pass


class Cartesian:
    """Solve for the jaw midpoint and two independent angles using robot geometry."""

    def __init__(self, model):
        self.model = model
        self.data = mj.MjData(model)
        site = model.site("gripperframe")
        self.offset = grasp_point_offset(model, site.id)
        self.body = int(site.bodyid[0])
        self.low, self.high = model.actuator_ctrlrange.T

    def pose(self, q):
        self.data.qpos[:5] = q[:5]
        mj.mj_forward(self.model, self.data)
        site = self.data.site("gripperframe")
        xyz = site.xpos + site.xmat.reshape(3, 3) @ self.offset
        return np.r_[xyz, q[1:4].sum(), q[4]]

    def solve(self, joints, delta):
        q = joints[:5].copy()
        target = self.pose(q) + delta
        jac = np.zeros((3, self.model.nv))
        # Scale angular errors to a 10 cm lever arm for damped least squares.
        for _ in range(12):
            pose = self.pose(q)
            error = target - pose
            error[3:] *= .1
            if np.linalg.norm(error) < .0002:
                return q
            mj.mj_jac(self.model, self.data, jac, None, pose[:3], self.body)
            j = np.vstack((jac[:, :5], [0, .1, .1, .1, 0], [0, 0, 0, 0, .1]))
            dq = np.linalg.solve(j.T @ j + .005**2 * np.eye(5), j.T @ error)
            q = np.clip(q + np.clip(dq, -.15, .15), self.low[:5], self.high[:5])
        return None


class Arm:
    def __init__(self, task, seed, randomize):
        self.viewer = None
        self.place = task == "place"
        self.env = (Place if self.place else Pick)(
            control_dt=.05, top_down_ik=False, jaw_pads=True, random_block_position=randomize,
            render_spec=so.GymRenderingSpec(width=400, height=360))
        self.ik = Cartesian(self.env.model)
        self.env.action_space = gym.spaces.Box(self.ik.low, self.ik.high, dtype=np.float64)
        self.env.reset(seed=seed)
        self.grip_range = self.env.model.actuator("gripper").ctrlrange
        self.opening = 0.4
        self.target = np.array([0., -.3, .3, 1.15, 1.2, normalized_to_ctrl(self.opening, self.grip_range)])
        self.env.data.qpos[:6] = self.env.data.ctrl[:] = self.target
        mj.mj_forward(self.env.model, self.env.data)
        self.held = {}
        self.status = "Waiting for Skydive"
        self.last_action = None
        self.steps = self.commands = 0
        self.success = self.done = False
        self.cameras = []
        for az, el in [(180, -89.9), (90, -8)]:
            camera = mj.MjvCamera()
            mj.mjv_defaultCamera(camera)
            camera.azimuth, camera.elevation, camera.distance = az, el, .68
            camera.lookat[:] = [.21, 0, .12 if az == 90 else 0]
            self.cameras.append(camera)

    def move(self, k, scale=1):
        i = KEYS.index(k)
        axis = i // 2
        if axis == 5:
            self.opening = float(np.clip(self.opening + STEP[i] * scale, 0, 1))
            self.target[5] = normalized_to_ctrl(self.opening, self.grip_range)
        else:
            delta = np.zeros(5)
            delta[axis] = STEP[i] * scale
            q = self.ik.solve(self.target, delta)
            if q is None:
                self.status = f"{k.upper()} - IK found no pose within joint limits"
                return False
            self.target[:5] = q
        self.status = k.upper()
        return True

    def start(self, action):
        kind, k = action
        if self.done:
            return False
        if kind == "release":
            if k:
                self.held.pop(k, None)
            else:
                self.held.clear()
        elif not self.move(k):
            return False
        elif kind == "hold":
            self.held[k] = self.steps + 20  # cap a missing release at one second
        self.last_action = time.monotonic()
        self.commands += 1
        return True

    def tick(self):
        if self.viewer and not self.viewer.is_running():
            return True
        self.steps += 1
        for k, end in list(self.held.items()):
            if self.steps >= end or not self.move(k, .25):
                del self.held[k]
        _, _, terminated, truncated, info = self.env.step(self.target)
        self.success = bool(info["succeed"])
        self.done = terminated or truncated
        if self.viewer:
            status = f"{self.status}   |   Grip target {self.opening:.1%} open"
            if self.last_action is not None:
                status += f"   {time.monotonic() - self.last_action:.1f}s since last accepted input"
            if self.done:
                status = "Success" if self.success else "Episode ended"
            self.viewer.set_texts((None, None, f"SO-101   {status}   |   {self.commands} inputs", None))
            self.viewer.sync()
        return self.done

    def close(self):
        self.env.close()

    def mark_goal(self, scene):
        # The environment's drop zone is invisible by default. Paint it only in the scene.
        if self.place:
            x, y = self.env.goal_pos[:2]
            mj.mjv_initGeom(scene.geoms[scene.ngeom], mj.mjtGeom.mjGEOM_CYLINDER,
                            np.array([0.03, 0.001, 0.0]), np.array([x, y, 0.001]),
                            np.eye(3).ravel(), np.array([0.1, 1, 0.4, 0.8], np.float32))
            scene.ngeom += 1

    async def frames(self):
        while True:
            views = []
            for camera in self.cameras:
                self.renderer.update_scene(self.env.data, camera=camera)
                self.mark_goal(self.renderer.scene)
                views.append(self.renderer.render())
            image = np.hstack(views)
            if self.viewer and (viewport := self.viewer.viewport):
                stride = 1 if viewport.width >= 1600 and viewport.height >= 1100 else 2
                preview = image[::stride, ::stride]
                height, width = preview.shape[:2]
                self.viewer.set_images((mj.MjrRect(8, 8, width, height), preview))
            yield VideoFrame.from_ndarray(image, format="rgb24")


def native_launcher(args):
    # On macOS mjpython reserves the main Cocoa thread for MuJoCo's viewer.
    if sys.platform == "darwin" and not args.headless and not os.getenv("MJPYTHON_BIN"):
        # uv links its interpreter against @rpath/libpython outside the venv.
        fallback = os.getenv("DYLD_FALLBACK_LIBRARY_PATH", "/usr/local/lib:/usr/lib")
        os.environ["DYLD_FALLBACK_LIBRARY_PATH"] = f"{sys.base_prefix}/lib:{fallback}"
        launcher = Path(sys.executable).with_name("mjpython")
        os.execv(sys.executable, [sys.executable, str(launcher), *sys.argv])


@contextmanager
def simulation(args, arm_factory=Arm):
    with ExitStack() as stack:
        arm = stack.enter_context(closing(arm_factory(args.task, args.seed, args.randomize)))
        sim = arm.env.unwrapped
        if not args.headless:
            from mujoco.viewer import launch_passive
            view = stack.enter_context(launch_passive(sim.model, sim.data, show_left_ui=False,
                                                      show_right_ui=False))
            arm.viewer = view
            with view.lock():
                view.cam.lookat[:] = [0.18, 0, 0.13]
                view.cam.distance = 0.85
                view.cam.elevation = -28
                view.cam.azimuth = 145
                arm.mark_goal(view.user_scn)
            view.sync()
        arm.renderer = stack.enter_context(mj.Renderer(
            sim.model, height=sim.model.vis.global_.offheight, width=sim.model.vis.global_.offwidth))
        try:
            yield arm
        finally:
            print(f"task={args.task} commands={arm.commands} steps={arm.steps} "
                  f"success={arm.success} status={arm.status}", flush=True)
        if arm.viewer and arm.done:
            while arm.viewer.is_running():
                arm.viewer.sync()
                time.sleep(0.05)
