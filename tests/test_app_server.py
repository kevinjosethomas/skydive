import json
import tempfile
import unittest
from pathlib import Path
from tools.check_app_server import inspect_profile


class SchemaChecks(unittest.TestCase):
    def test_differentiate_sdp_from_sd(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            (root / "ClientRequest.json").write_text('{"methods":["thread/realtime/start"]}')
            methods = ["thread/realtime/sdp", "thread/realtime/sdp"]
            (root / "ServerNotification.json").write_text(json.dumps(methods))
            result = inspect_profile(root)
            self.assertEqual(result["matching_file_counts"]["/realtime/sd"], 0)
            self.assertEqual(result["matching_file_counts"]["thread/realtime/sdp"], 1)
            self.assertEqual(result["methods"]["ServerNotification"], ["thread/realtime/sdp"])
            (root / "extra.json").write_text('["/realtime/sd", "COMPUTER.COMMANDS"]')
            updated = inspect_profile(root)
            self.assertEqual(updated["matching_file_counts"]["/realtime/sd"], 1)
            self.assertEqual(updated["matching_file_counts"]["computer.commands"], 1)

    def test_wrong_directory_is_not_a_negative_result(self):
        with tempfile.TemporaryDirectory() as folder:
            with self.assertRaises(ValueError):
                inspect_profile(Path(folder))
