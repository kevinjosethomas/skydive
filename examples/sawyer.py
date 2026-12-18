# /// script
# requires-python = ">=3.11,<3.14"
# dependencies = ["openai-skydive==0.1.0", "metaworld==3.1.2", "packaging"]
# [tool.uv.sources]
# openai-skydive = { path = ".." }
# ///
"""Vision-only Skydive control of Meta-World's Sawyer arm."""
import asyncio
from contextlib import ExitStack, closing, contextmanager

import metaworld
import mujoco as mj
import numpy as np
from av import VideoFrame
from skydive import ActionSpace, SkydiveSession, VideoInput

from _live import adapter, drive, key, options

TASKS = {
    "drawer-open": "Pull the drawer open.",
    "drawer-close": "Push the drawer shut.",
    "door-open": "Pull the hinged door open.",
    "door-close": "Push the hinged door shut.",
    "window-open": "Slide the window open.",
    "window-close": "Slide the window shut.",
    "faucet-open": "Turn the faucet on.",
    "faucet-close": "Turn the faucet off.",
    "coffee-button": "Press the coffee machine button.",
    "button-press-topdown": "Press the button down from above.",
    "dial-turn": "Rotate the dial.",
    "lever-pull": "Pull the lever up.",
    "plate-slide": "Slide the plate into the slot.",
    "basketball": "Pick up the ball and put it in the hoop.",
}
MOVES = {"w": (0, 1, 0), "s": (0, -1, 0), "a": (-1, 0, 0),
         "d": (1, 0, 0), "q": (0, 0, 1), "e": (0, 0, -1)}


def scene(task, seed):
    env = metaworld.ALL_V3_ENVIRONMENTS_GOAL_OBSERVABLE[f"{task}-v3-goal-observable"](seed=seed)
    env.reset(seed=seed)
    return env


def camera(azimuth, elevation):
    cam = mj.MjvCamera()
    mj.mjv_defaultCamera(cam)
    cam.lookat[:] = [0, .68, .14]
    cam.azimuth, cam.elevation, cam.distance = azimuth, elevation, 1.05
    return cam


@contextmanager
def window(env, task):
    """Render both MuJoCo cameras on the main thread, including on macOS."""
    import glfw

    if not glfw.init():
        raise RuntimeError("GLFW initialization failed")
    view = glfw.create_window(960, 400, f"Skydive | Sawyer | {task}", None, None)
    if not view:
        raise RuntimeError("Cannot open the simulation window")
    try:
        glfw.make_context_current(view)
        context = mj.MjrContext(env.model, mj.mjtFontScale.mjFONTSCALE_100)
        try:
            yield view, context
        finally:
            glfw.make_context_current(view)
            context.free()
    finally:
        glfw.destroy_window(view)


def show(viewer, scene, panel):
    import glfw

    view, context = viewer
    glfw.make_context_current(view)
    width, height = glfw.get_framebuffer_size(view)
    if width and height:
        mj.mjr_render(mj.MjrRect(panel * (width // 2), 0, width // 2, height), scene, context)
    if panel:
        glfw.swap_buffers(view)


async def frames(env, renderer, viewer=None):
    cameras = [camera(90, -88), camera(145, -22)]
    while True:
        views = []
        for cam in cameras:
            renderer.update_scene(env.data, camera=cam)
            views.append(renderer.render())
            if viewer:
                show(viewer, renderer.scene, len(views) - 1)
        yield VideoFrame.from_ndarray(np.hstack(views), format="rgb24")


class Controls:
    def __init__(self, env):
        self.env = env
        self.grip = -1
        self.steps = 0
        self.done = self.success = False

    def press(self, k):
        if self.done:
            return False
        if k in ("o", "c"):
            self.grip = 1 if k == "c" else -1
        # Three 1 cm deltas, then allow the arm to settle. Idle time costs no steps.
        for i in range(8):
            xyz = MOVES.get(k, (0, 0, 0)) if i < 3 else (0, 0, 0)
            _, _, ended, truncated, info = self.env.step(np.array([*xyz, self.grip], dtype=float))
            self.steps += 1
            self.success = bool(info["success"])
            self.done = self.success or ended or truncated
            if self.done:
                break
        return True


async def main(args):
    signal = adapter(args)
    prompt = (f"{TASKS[args.task]} Start pressing keys now. Left view overhead, right view angled. "
              "W/S/A/D move the gripper up/down/left/right in the overhead image. "
              "Q raises, E lowers. Each press moves 3 cm. C closes, O opens. "
              "Keep pressing individual keys and checking both views.")
    keys = {k: k for k in (*MOVES, "o", "c")}
    actions = ActionSpace({"computer.press": lambda cmd: keys.get(key(cmd))})
    with ExitStack() as stack:
        env = stack.enter_context(closing(scene(args.task, args.seed)))
        arm = Controls(env)
        viewer = None if args.headless else stack.enter_context(window(env, args.task))

        def tick():
            if viewer:
                import glfw
                glfw.poll_events()
                if glfw.window_should_close(viewer[0]):
                    return True
            return arm.done

        renderer = stack.enter_context(mj.Renderer(env.model, height=400, width=480))
        video = VideoInput(frames(env, renderer, viewer), fps=15)
        async with SkydiveSession(signal, actions, video=video, instruction=prompt) as session:
            try:
                async with asyncio.timeout(args.seconds):
                    await drive(session, arm.press, tick, 20, args.trace)
            except TimeoutError:
                print("Timed out")
        print(f"task={args.task} steps={arm.steps} success={arm.success}")


if __name__ == "__main__":
    parser = options()
    parser.add_argument("--task", choices=TASKS, default="drawer-close")
    parser.add_argument("--seconds", type=int, default=60)
    args = parser.parse_args()
    asyncio.run(main(args))
