# /// script
# requires-python = ">=3.11,<3.14"
# dependencies = ["openai-skydive", "chess==1.11.2", "pygame-ce", "numpy", "sounddevice", "resvg-py"]
# [tool.uv.sources]
# openai-skydive = { path = "..", editable = true }
# ///
"""Dictate both sides of a chess game. Stream the board and mic audio to Skydive."""
import asyncio
import pygame
from skydive import ActionSpace, AudioInput, SkydiveSession, VideoInput
from _live import adapter, drive, options
from _voice_board import Board, parse

CONTEXT = ("Voice chess. Wait for the user to dictate a move. Enter only that move as "
           "four lowercase characters using computer.text. Add a promotion "
           "letter if needed. Never choose a reply. The user plays both sides.")


async def microphone():
    import sounddevice as sd

    loop = asyncio.get_running_loop()
    queue = asyncio.Queue(maxsize=5)

    def enqueue(data):
        if queue.full():
            queue.get_nowait()
        queue.put_nowait(data)

    def receive(data, frames, timing, status):
        loop.call_soon_threadsafe(enqueue, bytes(data))

    with sd.RawInputStream(samplerate=48000, channels=1, dtype="int16", blocksize=960,
                           callback=receive):
        print("Microphone live. Say a move, e.g. E two to E four. Esc stops sharing.", flush=True)
        while True:
            yield await queue.get()


async def main(args):
    signal = adapter(args, context=CONTEXT)
    actions = ActionSpace({"computer.text": parse, "computer.press": parse})
    try:
        board = Board()
        async with SkydiveSession(signal, actions, video=VideoInput(board.frames(), fps=12),
                                  audio=AudioInput(microphone())) as session:
            board.draw()
            await drive(session, board.accept, board.tick, 30, args.trace)
    finally:
        pygame.quit()


if __name__ == "__main__":
    parser = options()
    args = parser.parse_args()
    if args.headless:
        parser.error("Voice chess requires a visible window.")
    asyncio.run(main(args))
