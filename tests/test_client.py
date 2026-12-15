import asyncio
import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "python"))
from skydive_client import CanvasError, Client, Observation


class ClientTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.binary = Path(temp.name) / "test_peer"
        self.binary.write_text(f"#!{sys.executable}\n" + """
import json
import sys
print(json.dumps({"event":"ready","version":1}), flush=True)
for line in sys.stdin:
    request = json.loads(line)
    turn = request["turn"]
    mode = request["observation"]["prompt"]
    print(json.dumps({"event":"shown","turn":turn}), flush=True)
    if mode == "wait":
        continue
    print(json.dumps({"event":"choice","turn":turn-int(mode=="old"),
                      "id":"bad" if mode=="invalid" else "next","elapsed_ms":7.0}), flush=True)
""")
        self.binary.chmod(0o700)

    async def test_session(self):
        async with Client(binary=self.binary) as c:
            for turn in [1, 2]:
                reply = await c.select(Observation("test"), {"next": "Next"})
                self.assertEqual((reply.action, reply.turn), ("next", turn))
        with self.assertRaises(CanvasError):
            await c.select(Observation("test"), {"next": "Next"})

    async def test_cancellation_and_backpressure(self):
        async with Client(binary=self.binary) as c:
            task = asyncio.create_task(c.select(Observation("wait"), {"next": "Next"}))
            await asyncio.wait_for(c.shown.wait(), 5)
            with self.assertRaises(CanvasError):
                await c.select(Observation("other"), {"next": "Next"})
            task.cancel()
            with self.assertRaises(asyncio.CancelledError):
                await task
            self.assertFalse(c.shown.is_set())
            self.assertEqual((await c.select(Observation("test"), {"next": "Next"})).turn, 2)

    async def test_reject_bad_responses(self):
        async with Client(binary=self.binary) as c:
            for mode in ("old", "invalid"):
                with self.assertRaises(CanvasError):
                    await c.select(Observation(mode), {"next": "Next"})
            with self.assertRaises(TimeoutError):
                await c.select(Observation("wait"), {"next": "Next"}, timeout=0.25)

    async def test_schema_and_swift_agree(self):
        catalog = json.loads((ROOT / "catalog/commands.schema.json").read_text())
        names = catalog["$defs"]["command"]["properties"]["type"]["enum"]
        source = (ROOT / "Sources/SkydiveKit/CommandKinds.swift").read_text()
        self.assertEqual([line.strip().strip('",') for line in source.splitlines()
                          if line.strip().startswith('"')], names)
