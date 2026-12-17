"""Offline checks for the examples. No auth, camera or robot hardware."""
import os
import sys
import unittest
from argparse import Namespace
from pathlib import Path
from unittest.mock import AsyncMock, patch

os.environ["SDL_VIDEODRIVER"] = "dummy"
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "examples"))

import snake
from skydive import Operation, Update
from _so101 import Arm, Phase, simulation


class SnakeTests(unittest.IsolatedAsyncioTestCase):
    async def test_bindings_and_continuous_movement(self):
        for mode, up, invalid in [("computer", "ArrowUp", "o"), ("oiup", "o", "up")]:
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


class ArmTests(unittest.IsolatedAsyncioTestCase):
    async def test_direct_camera(self):
        args = Namespace(task="place", headless=True, seed=42, randomize=False)
        with simulation(args) as arm:
            stream = arm.frames()
            first = await anext(stream)
            self.assertEqual((first.width, first.height), (640, 480))
            self.assertTrue(arm.start(Phase.HOVER))
            while arm.phase:
                arm.tick()
            second = await anext(stream)
            self.assertFalse((first.to_ndarray() == second.to_ndarray()).all())
            await stream.aclose()


    def test_motion_primitives(self):
        for task, keys in (("pick", "hdcl"), ("place", "hdcltbo")):
            with self.subTest(task=task):
                arm = Arm(task, 42, False)
                self.addCleanup(arm.close)
                arm.step()
                self.assertEqual(arm.steps, 0)
                for key in keys:
                    self.assertTrue(arm.start(arm.keys[key]))
                    self.assertFalse(arm.start(Phase.OPEN))
                    while arm.phase:
                        arm.step()
                self.assertTrue(arm.success)
                self.assertGreater(arm.peak_lift, 0.1 if task == "pick" else 0.03)
                self.assertFalse(arm.start(Phase.HOVER))
                self.assertEqual(arm.commands, len(keys))


if __name__ == "__main__":
    unittest.main()
