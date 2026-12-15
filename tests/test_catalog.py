"""Offline integrity checks on the published evidence, independent of the app."""
import json
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def unique_object(pairs):
    result = dict(pairs)
    if len(result) != len(pairs):
        raise ValueError("duplicate JSON keys")
    return result


def load(name):
    path = ROOT / "catalog" / (name + ".json")
    return json.loads(path.read_text(encoding="utf-8"), object_pairs_hook=unique_object)


CATALOG = load("types")
TYPES = CATALOG["types"]
EVIDENCE = load("evidence")
APP = "SkydiveTransceiver.SkydiveAppEvent"


class EvidenceTests(unittest.TestCase):
    def test_pinned_inventory(self):
        self.assertEqual(CATALOG["build"], EVIDENCE["build"])
        self.assertEqual(len(TYPES), 68)
        self.assertEqual(len({t["record"] for t in TYPES.values()}), len(TYPES))
        self.assertIn(CATALOG["imageSHA256"], (ROOT / "docs/connection-log.md").read_text())
        for item in TYPES.values():
            self.assertNotEqual("fields" in item, "cases" in item)
            cases = item.get("cases", [])
            self.assertEqual(len(cases), len(set(cases)))
            self.assertLessEqual(set(item.get("associatedTypes", {})), set(cases))

    def test_separate_command_and_update_representations(self):
        self.assertEqual(len(TYPES[APP]["cases"]), 17)
        self.assertEqual(TYPES[APP]["associatedTypes"]["commands"],
                         "(UInt64, [SkydiveAppEvent.Update])")
        update = TYPES[APP + ".Update"]["fields"]
        self.assertEqual({k for k, v in update.items() if not v.endswith("?")},
                         {"id", "op", "beginsTyping"})
        self.assertEqual(update["command"], "SkydiveAppEvent.Command?")
        self.assertEqual(TYPES[APP + ".Update.Operation"]["cases"],
                         ["begin", "delta", "ready", "cancelled"])
        self.assertEqual(len(TYPES[APP + ".Command.Keys"]["cases"]), 31)
        for name in (".Update", ".Command"):
            fields = set(TYPES[APP + name]["fields"])
            keys = set(TYPES[APP + name + ".Keys"]["cases"])
            self.assertTrue(fields - keys)
            self.assertTrue(keys - fields)

    def test_observed_subset(self):
        labels = EVIDENCE["confirmedLocally"]["firstRunReadyLabels"]
        kinds = TYPES[APP + ".Command.Kind"]["cases"]
        self.assertEqual(len(kinds), 33)
        self.assertEqual(len(labels), 11)
        self.assertEqual(sum(labels.values()), 1429)
        self.assertLess(set(labels), set(kinds))

    def test_answer_keys(self):
        answer = EVIDENCE["confirmedLocally"]["answerShape"]
        name = "SkydiveTransceiver.SkydiveAppBootstrap.Answer"
        self.assertEqual(set(answer), set(TYPES[name]["fields"]))
        for key, fields in answer.items():
            reflected = TYPES[name + "." + key.title()]["fields"]
            self.assertEqual(set(fields), set(reflected))
            self.assertEqual(set(reflected.values()), {"String"})

    def test_hypotheses_have_two_sources(self):
        groups = EVIDENCE["literalGroups"]
        candidates = set(groups["eventCandidates"] + groups["inDiagnosticText"])
        mappings = EVIDENCE["hypotheses"]
        self.assertEqual(len(mappings), 10)
        self.assertEqual(len({x["case"] for x in mappings}), len(mappings))
        for item in mappings:
            self.assertIn(item["case"], TYPES[APP]["cases"])
            self.assertIn(item["candidate"], candidates)
            self.assertTrue(item["basis"])

    def test_log_boundary(self):
        entry = TYPES["Skydive.WebSocketLog.Entry"]["fields"]
        self.assertEqual((entry["bytes"], entry["textBytes"]), ("Int?", "Data"))
        events = TYPES["SkydiveTransceiver.TransceiverPeer.AppLogEvent"]
        for direction in ("sent", "received"):
            self.assertEqual(events["associatedTypes"][direction], "(Data, TransceiverMoment)")
        self.assertIn("byteCount: Int", events["associatedTypes"]["rejected"])


if __name__ == "__main__":
    unittest.main()
