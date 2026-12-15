"""Opt-in integration test for the installed wheel. Opens a synthetic local window."""
import asyncio
import unittest

from skydive_client import CanvasError, Client, Observation


class NativeCanvasTests(unittest.IsolatedAsyncioTestCase):
    async def test_invalid_inputs(self):
        async with Client() as client:
            with self.assertRaisesRegex(CanvasError, "invalidImage"):
                await client.select(Observation("Check image", image=b"invalid"), {"ok": "OK"})
            with self.assertRaisesRegex(CanvasError, "invalidObservation"):
                await client.select(Observation("Duplicate labels"), {"a": "X", "b": "x"})

    async def test_cancel_and_reopen(self):
        async with Client() as client:
            for _ in range(2):
                pending = asyncio.create_task(client.select(
                    Observation("Cancellation test. No action required."), {"ok": "OK"}))
                await asyncio.wait_for(client.shown.wait(), 10)
                pending.cancel()
                with self.assertRaises(asyncio.CancelledError):
                    await pending
                self.assertFalse(client.shown.is_set())


if __name__ == "__main__":
    unittest.main()
