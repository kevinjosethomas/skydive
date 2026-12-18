"""Offline checks for the examples. No auth, camera or robot hardware."""
import asyncio
import os
import sys
import unittest
from argparse import Namespace
from pathlib import Path
from unittest.mock import AsyncMock, Mock, patch

os.environ["SDL_VIDEODRIVER"] = "dummy"
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "examples"))

import numpy as np
import snake
import so101_predefined as predefined
from skydive import Operation, Update
from _live import drive
from _so101 import Arm, control, simulation


class SnakeTests(unittest.IsolatedAsyncioTestCase):
    async def test_bindings_and_continuous_movement(self):
        for mode, up, invalid in [("wasd", "W", "o"), ("computer", "ArrowUp", "o"), ("oiup", "o", "up")]:
            args = Namespace(signal="snake:main", headless=True, seed=42, steps=3,
                             speed=1, trace=False, actions=mode)
            async def check(session, steer, tick, hz, trace):
                self.assertFalse(tick())  # automatic motion
                self.assertTrue(steer(0))
                self.assertFalse(steer(2))  # no second turn on one tick
                self.assertFalse(tick())
                self.assertFalse(steer(1))  # no reversal
                self.assertTrue(tick())

            with patch.object(snake, "SkydiveSession") as session, patch.object(
                snake, "drive", new=AsyncMock(side_effect=check)
            ) as drive:
                await snake.main(args)
                drive.assert_awaited_once()
                space = session.call_args.args[1]

                def project(value):
                    cmd = {"type": "computer.press", "key": value}
                    return space.project(Update(Operation.READY, "1", cmd, None, None, None, 1))

                self.assertEqual(project(up), 0)
                self.assertIsNone(project(invalid))


class LiveTests(unittest.IsolatedAsyncioTestCase):
    async def test_rejected_move_reports_failure_and_keeps_listening(self):
        async def events():
            for i in range(2):
                yield Namespace(action=i, update=Namespace(command_id=str(i)))
            await asyncio.Event().wait()

        session = Namespace(events=events, send_result=Mock())
        await drive(session, bool, lambda: True, 50, False)
        self.assertEqual(session.send_result.call_count, 2)
        session.send_result.assert_any_call("0", "failed", code="invalid_command")
        session.send_result.assert_any_call("1", "succeeded", code=None)


class ArmTests(unittest.IsolatedAsyncioTestCase):
    async def test_direct_camera(self):
        args = Namespace(task="place", headless=True, seed=42, randomize=False)
        with simulation(args) as arm:
            stream = arm.frames()
            first = await anext(stream)
            self.assertEqual((first.width, first.height), (800, 360))
            self.assertTrue(arm.start(("press", "q")))
            for _ in range(10):
                arm.tick()
            second = await anext(stream)
            self.assertFalse((first.to_ndarray() == second.to_ndarray()).all())
            await stream.aclose()

    def test_cartesian_axes(self):
        arm = Arm("pick", 42, True)
        self.addCleanup(arm.close)
        for axis, pair in enumerate(("sw", "da", "qe", "rf", "zx")):
            for sign, k in zip((1, -1), pair):
                before = arm.ik.pose(arm.target)
                self.assertTrue(arm.start(control({"type": "computer.press", "key": k.upper()})))
                expected = np.zeros(5)
                expected[axis] = sign * (.015 if axis < 3 else np.pi / 18)
                np.testing.assert_allclose(arm.ik.pose(arm.target) - before, expected, atol=.0003)
        low, high = arm.ik.low[5], arm.ik.high[5]
        self.assertAlmostEqual((arm.env.data.qpos[5] - low) / (high - low), .4)
        for keys, opening in (("o", .5), ("c", .4), ("c" * 6, 0), ("o" * 12, 1)):
            for k in keys:
                self.assertTrue(arm.start(("press", k)))
            self.assertAlmostEqual((arm.target[5] - low) / (high - low), opening)
        arm.start(("hold", "c"))
        arm.tick()
        self.assertAlmostEqual(arm.opening, .875)
        arm.start(("release", "c"))
        arm.tick()
        self.assertAlmostEqual(arm.opening, .875)
        self.assertIsNone(control({"type": "computer.press", "key": "h"}))

    def test_hold_release_and_limits(self):
        arm = Arm("place", 1, True)
        self.addCleanup(arm.close)
        arm.start(("hold", "q"))
        before = arm.target.copy()
        arm.tick()
        self.assertFalse(np.array_equal(arm.target, before))
        arm.start(control({"type": "computer.release"}))
        stopped = arm.target.copy()
        arm.tick()
        np.testing.assert_array_equal(arm.target, stopped)
        for _ in range(40):
            if not arm.start(("press", "q")):
                break
        else:
            self.fail("expected an unreachable target")
        self.assertTrue(np.all(arm.target <= arm.ik.high))
        self.assertTrue(np.all(arm.target >= arm.ik.low))


    def test_motion_primitives(self):
        for task, keys in (("pick", "hdcl"), ("place", "hdcltbo")):
            with self.subTest(task=task):
                arm = predefined.Arm(task, 42, False)
                self.addCleanup(arm.close)
                arm.step()
                self.assertEqual(arm.steps, 0)
                for key in keys:
                    self.assertTrue(arm.start(arm.keys[key]))
                    self.assertFalse(arm.start(predefined.Phase.OPEN))
                    while arm.phase:
                        arm.step()
                self.assertTrue(arm.success)
                self.assertGreater(arm.peak_lift, 0.1 if task == "pick" else 0.03)
                self.assertFalse(arm.start(predefined.Phase.HOVER))
                self.assertEqual(arm.commands, len(keys))


if __name__ == "__main__":
    unittest.main()
