"""Pygame window and capture for the Snake example."""
import os

from av import VideoFrame
from gymnasium_snake_game import SnakeEnv
import pygame


async def frames():
    """Only the example's Pygame surface is captured."""
    while pygame.display.get_surface() is not None:
        pixels = pygame.surfarray.array3d(pygame.display.get_surface())
        yield VideoFrame.from_ndarray(pixels.transpose(1, 0, 2), format="rgb24")


class Board:
    def __init__(self, args):
        if args.headless:
            os.environ["SDL_VIDEODRIVER"] = "dummy"
        self.env = SnakeEnv(render_mode="human", block_size=44, max_step=args.steps,
                            head_color=(202, 255, 92), food_color=(255, 86, 98))
        self.env.reset()
        self.pending = None

    def steer(self, turn):
        if self.pending is not None or turn // 2 == self.env.snake.direction // 2:
            return False
        self.pending = turn
        return True

    def tick(self):
        if not pygame.display.get_init():
            return True
        _, _, dead, limit, _ = self.env.step(self.pending)
        self.pending = None
        return dead or limit or not pygame.display.get_init()

    def close(self):
        print(f"tiles={self.env.snake.current_step} score={self.env.snake.score}")
        self.env.close()
