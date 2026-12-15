import unittest

from skydive import Axis, AxisMode, Move, ProtocolError, Scroll


class Coordinates(unittest.TestCase):
    def test_mixed_modes(self):
        move = Move.parse({"type": "computer.move", "x": {"absolute": 0},
                           "y": {"absolute": None, "relative": -3}})
        self.assertEqual(move, Move(Axis(AxisMode.ABSOLUTE, 0), Axis(AxisMode.RELATIVE, -3)))
        self.assertEqual(Axis.parse({"absolute": 2**64 - 1}).value, 2**64 - 1)
        self.assertEqual(Axis.parse({"relative": -(2**63)}).value, -(2**63))

    def test_reject_ambiguous_or_invalid_axes(self):
        for value in (None, {}, [], 1, {"absolute": 0, "relative": 1}, {"absolute": -1},
                      {"absolute": 2**64}, {"relative": 2**63}, {"relative": -(2**63)-1},
                      {"relative": True}, {"absolute": "1"}, {"relative": 1.0}):
            with self.subTest(value=value), self.assertRaises(ProtocolError):
                Axis.parse(value)
        with self.assertRaises(ProtocolError):
            Move.parse({"type": "computer.move", "y": {"relative": 1}})
        with self.assertRaises(ProtocolError):
            Move.parse({"type": "computer.drag", "x": {"absolute": 1}, "y": {"relative": 1}})

    def test_signed_scroll(self):
        cmd = {"type": "computer.scroll", "dy": -2}
        self.assertEqual(Scroll.parse(dict(cmd, dx=1)), Scroll(1, -2))
        for invalid in (cmd, dict(cmd, dx=True), dict(cmd, dx=0, dy=None),
                        dict(cmd, dx=2**63), dict(cmd, dx=1, type="computer.move")):
            with self.assertRaises(ProtocolError):
                Scroll.parse(invalid)
