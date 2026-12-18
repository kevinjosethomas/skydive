"""Local chess rules and rendering for the microphone example."""
from io import BytesIO
import re

import chess
import chess.svg
import pygame
import resvg_py
from av import VideoFrame


def parse(command):
    text = command.get("text") or command.get("character") or command.get("key")
    if isinstance(text, str):
        text = text.strip().lower()
        if re.fullmatch(r"[a-h][1-8][a-h][1-8][qrbn]?|[a-h1-8qrn]|backspace|enter|return", text):
            return text


class Board:
    def __init__(self):
        pygame.display.init()
        pygame.font.init()
        self.window = pygame.display.set_mode((640, 696))
        pygame.display.set_caption("Voice chess  /  Skydive")
        self.game = chess.Board()
        self.pending = ""
        self.draw("Connecting…")

    def draw(self, footer="Speak out your moves"):
        last = self.game.peek() if self.game.move_stack else None
        svg = chess.svg.board(self.game, lastmove=last, size=640,
                              colors={"margin": "#171717", "coord": "#cccccc"})
        image = pygame.image.load(BytesIO(resvg_py.svg_to_bytes(svg_string=svg)))
        self.window.fill("#171717")
        self.window.blit(image, (0, 0))
        label = pygame.font.Font(None, 27).render(footer, True, "#eeeeee")
        self.window.blit(label, label.get_rect(center=(320, 668)))
        pygame.display.flip()

    def accept(self, text):
        if text in ("enter", "return"):
            return not self.pending
        if text == "backspace":
            self.pending = self.pending[:-1]
        else:
            self.pending = text if len(text) >= 4 else self.pending + text
        if len(self.pending) >= 4:
            code, self.pending = self.pending, ""
            try:
                move = self.game.parse_uci(code)
                if self.game.is_game_over() or not move:
                    raise ValueError
            except ValueError:
                if any(m.uci().startswith(code) for m in self.game.legal_moves):
                    self.pending = code
                    return True
                print("Illegal move. Try again.", flush=True)
                return False
            self.game.push(move)
            self.draw()
            print(f"Played {move.uci()}", flush=True)
        return True

    def tick(self):
        for event in pygame.event.get():
            if event.type == pygame.QUIT or event.type == pygame.KEYDOWN and event.key == pygame.K_ESCAPE:
                return True
            if event.type == pygame.KEYDOWN and event.key == pygame.K_BACKSPACE:
                if not self.pending and self.game.move_stack:
                    self.game.pop()
                self.pending = ""
                self.draw()
        return False

    async def frames(self):
        while True:
            pixels = pygame.surfarray.array3d(self.window).transpose(1, 0, 2)
            yield VideoFrame.from_ndarray(pixels, format="rgb24")
