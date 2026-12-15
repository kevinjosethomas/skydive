import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "python"))
from skydive_client.examples.grid import Grid


class GridTests(unittest.TestCase):
    def test_actions_and_images(self):
        world = Grid()
        first = world.observe()
        self.assertTrue(first.image.startswith(b"\x89PNG"))
        world.step("east")
        second = world.observe()
        self.assertNotEqual(first.image, second.image)
        self.assertEqual(second.sensors["column"], 2)
        world.step("south")
        self.assertTrue(world.done)
        self.assertEqual(world.position, (2, 2))
        with self.assertRaises(ValueError):
            world.step("south")

    def test_unknown_and_wrong_choices_cannot_change_state(self):
        for action in ("not_an_action", "north"):
            world = Grid()
            with self.assertRaises(ValueError):
                world.step(action)
            self.assertEqual(world, Grid())
