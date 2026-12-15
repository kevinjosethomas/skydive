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

    def test_login_is_distinct_from_a_skydive_session(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            def method(name):
                return {"properties": {"method": {"enum": [name]}}}

            request = {"oneOf": [method("account/login/start")], "definitions": {
                "LoginAccountParams": {"oneOf": [{"properties": {"type": {"enum": ["chatgpt"]}}}]}
            }}
            notification = {"oneOf": [method("account/login/completed")], "definitions": {
                "AccountLoginCompletedNotification": {"properties": {"success": {}, "loginId": {}}}
            }}
            (root / "ClientRequest.json").write_text(json.dumps(request))
            (root / "ServerNotification.json").write_text(json.dumps(notification))
            report = inspect_profile(root)
            self.assertEqual(report["login"], {
                "start": True, "chatgpt_variant": True, "completed": True,
                "completion_fields": ["loginId", "success"],
            })
            self.assertFalse(any(report["matching_file_counts"].values()))
            (root / "experimental.json").write_text('["input.accepted", "inference_transport"]')
            counts = inspect_profile(root)["matching_file_counts"]
            self.assertEqual(counts["input.accepted"], 1)
            self.assertEqual(counts["inference_transport"], 1)
            (root / "ClientRequest.json").write_text('{"description":"account/login/start"}')
            self.assertFalse(inspect_profile(root)["login"]["start"])

    def test_wrong_directory_is_not_a_negative_result(self):
        with tempfile.TemporaryDirectory() as folder:
            with self.assertRaises(ValueError):
                inspect_profile(Path(folder))
