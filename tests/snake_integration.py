"""Run with pygame-ce and the local checkout to exercise the complete Snake loop."""
import asyncio
import json
import os
import sys
import unittest
from argparse import Namespace
from pathlib import Path
from unittest.mock import patch

os.environ["SDL_VIDEODRIVER"] = "dummy"
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "examples"))

from skydive import SessionSignaler, SignalingError
from snake import Board, Game, Turn, control, parse_direction, parse_oiup, parse_turn, pg, play
from snake_peer import SnakePeer


class SnakeTests(unittest.IsolatedAsyncioTestCase):
    def test_input(self):
        self.assertEqual(parse_turn({"key": "ArrowUp"}), Turn.UP)
        self.assertEqual(parse_turn({"character": "a"}), Turn.LEFT)
        self.assertIsNone(parse_turn({"key": "escape"}))
        game = Game()
        self.assertFalse(game.steer(Turn.LEFT))
        self.assertTrue(game.steer(Turn.UP))
        self.assertFalse(game.steer(Turn.LEFT))
        game.step()
        self.assertEqual(game.snake[0], (8, 6))

    def test_oiup_only(self):
        for key, turn in zip("oiup", [Turn.UP, Turn.DOWN, Turn.LEFT, Turn.RIGHT]):
            self.assertEqual(parse_oiup({"character": key}), turn)
            self.assertEqual(parse_oiup({"key": key.upper()}), turn)
        for key in ("w", "a", "s", "d", "up", "ArrowRight"):
            self.assertIsNone(parse_oiup({"key": key}))

    def test_continuous_movement(self):
        game = Game()
        self.assertFalse(game.steer(Turn.RIGHT))
        game.step()
        game.step()
        self.assertEqual(game.snake[0], (10, 7))
        self.assertTrue(game.steer(Turn.UP))
        game.step()
        game.step()
        self.assertEqual(game.snake[0], (10, 5))
        self.assertEqual((game.steps, game.turns), (4, 1))

    def test_custom_direction(self):
        for turn in Turn:
            self.assertEqual(parse_direction({"direction": turn.name.lower()}), turn)
        for invalid in ({"key": "up"}, {"direction": "w"}, {"direction": []}):
            self.assertIsNone(parse_direction(invalid))

    def test_collision_and_growth(self):
        game = Game()
        game.food = (9, 7)
        game.step()
        self.assertEqual((game.score, len(game.snake)), (1, 4))
        for _ in range(9):
            game.step()
        self.assertEqual(game.end, "Game over")

    async def test_action_space_stays_local(self):
        pg.font.init()
        self.addCleanup(pg.font.quit)
        requests = []

        async def exchange(body):
            request = json.loads(body)
            self.assertNotIn("snake.turn", request["transport"].pop("sdp"))
            requests.append(request)
            return 400, b""

        async def signal(offer):
            self.assertEqual(offer.requested_actions, ())
            return await SessionSignaler(exchange, {"type": "skydive"})(offer)

        for mode in ("computer", "snake"):
            with self.assertRaises(SignalingError):
                await control(signal, Board(True, mode), Game(), mode)
        self.assertEqual(requests, [{"session": {"type": "skydive"},
                                      "transport": {"type": "webrtc", "dcid": 0}}] * 2)

    async def test_video_to_turn_to_receipt(self):
        await self.roundtrip("computer")

    async def test_custom_turn_roundtrip(self):
        await self.roundtrip("snake")

    async def roundtrip(self, actions):
        pg.display.init()
        pg.font.init()
        self.addCleanup(pg.quit)
        args = Namespace(trace=False, actions=actions, seed=42, human=False, signal=None, headless=True, steps=6, speed=3)
        peers = []

        def create_peer(*args):
            peer = SnakePeer(*args)
            peers.append(peer)
            return peer

        with patch("snake_peer.SnakePeer", create_peer):
            game = await asyncio.wait_for(play(args), timeout=15)
        self.assertEqual(game.steps, 6)
        self.assertEqual(game.score, 1)
        self.assertEqual(peers[0].results[0], {"command_id": "1", "status": "succeeded"})
        self.assertEqual(game.turns, 3)  # Up, right to the fruit, then toward the next one.
        self.assertLess(len(peers[0].results), game.steps)
        self.assertEqual(peers[0].peer.connectionState, "closed")


if __name__ == "__main__":
    unittest.main()
