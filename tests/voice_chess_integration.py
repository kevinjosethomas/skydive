"""Run with uv run --with chess --with pygame-ce --with sounddevice --with resvg-py --with numpy python tests/voice_chess_integration.py"""
import os
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

os.environ["SDL_VIDEODRIVER"] = "dummy"
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "examples"))
import voice_chess as v


class VoiceChess(unittest.IsolatedAsyncioTestCase):
    async def test_audio(self):
        with patch("sounddevice.RawInputStream") as stream:
            def start():
                stream.call_args.kwargs["callback"](bytes(1920), 960, None, None)

            stream.return_value.__enter__.side_effect = start
            audio = v.AudioInput(v.microphone())
            frame = await v.asyncio.wait_for(audio.recv(), 1)
            self.assertEqual((frame.samples, frame.sample_rate), (960, 48000))
            await audio.aclose()
            stream.return_value.__exit__.assert_called_once()

    async def test_board(self):
        self.addCleanup(v.pygame.quit)
        board = v.Board()
        self.assertTrue(board.accept(v.parse({"text": "E2E4"})))
        self.assertFalse(board.accept("e2e5"))
        for key in "e7e5":
            self.assertTrue(board.accept(v.parse({"key": key})))
        self.assertEqual(board.game.peek().uci(), "e7e5")
        self.assertEqual((await anext(board.frames())).width, 640)
        for key in (v.pygame.K_BACKSPACE, v.pygame.K_ESCAPE):
            v.pygame.event.post(v.pygame.event.Event(v.pygame.KEYDOWN, key=key))
        self.assertTrue(board.tick())
        self.assertEqual(board.game.peek().uci(), "e2e4")
        board.game.set_fen("7k/P7/8/8/8/8/8/K7 w - - 0 1")
        self.assertTrue(board.accept("a7a8"))
        self.assertTrue(board.accept("q"))
        self.assertEqual(board.game.peek().uci(), "a7a8q")


if __name__ == "__main__":
    unittest.main()
