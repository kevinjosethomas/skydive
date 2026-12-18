"""Run separately from SO-101 because Meta-World pins MuJoCo 3.3."""
from contextlib import closing
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "examples"))

import mujoco as mj
import numpy as np
from sawyer import Controls, TASKS, frames, scene


class SawyerTests(unittest.IsolatedAsyncioTestCase):
    async def test_scenes(self):
        for task in TASKS:
            with self.subTest(task=task), closing(scene(task, 42)) as env:
                arm = Controls(env)
                with mj.Renderer(env.model, height=400, width=480) as renderer:
                    stream = frames(env, renderer)
                    first = await anext(stream)
                    self.assertEqual((first.width, first.height), (960, 400))
                    start = env.data.mocap_pos.copy()
                    self.assertTrue(arm.press("w"))
                    np.testing.assert_allclose(env.data.mocap_pos[0] - start[0], (0, .03, 0), atol=1e-6)
                    second = await anext(stream)
                    self.assertFalse(np.array_equal(first.to_ndarray(), second.to_ndarray()))
                    await stream.aclose()
                for k in "sadqeco":
                    self.assertTrue(arm.press(k))
                self.assertEqual(arm.steps, 64)
                self.assertEqual(arm.grip, -1)


if __name__ == "__main__":
    unittest.main()
