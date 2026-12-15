"""Check static correspondences and invented samples without connecting to a peer."""
import json
import unittest
from pathlib import Path

try:
    from jsonschema import Draft202012Validator
except ModuleNotFoundError as error:
    if error.name != "jsonschema":
        raise
    Draft202012Validator = None

CATALOG = Path(__file__).resolve().parents[1] / "catalog"
NAMES = json.loads((CATALOG / "decoder-names.json").read_text())
SCHEMA = json.loads((CATALOG / "commands.schema.json").read_text())
GROUPS = NAMES["groups"]


class DecoderNames(unittest.TestCase):
    def test_correspondence_with_reflection(self):
        source = json.loads((CATALOG / "types.json").read_text())
        for key in ("build", "imageSHA256"):
            self.assertEqual(NAMES[key], source[key])
        self.assertEqual(sum(map(len, GROUPS.values())), 106)
        for suffix, mapping in GROUPS.items():
            cases = source["types"][NAMES["parent"] + "." + suffix]["cases"]
            self.assertEqual(list(mapping), cases)
            self.assertEqual(len(set(mapping.values())), len(cases))

    def test_schema_uses_selected_keys(self):
        event = GROUPS["Keys"]
        update = GROUPS["Update.Keys"]
        self.assertEqual(event["batch"], "batch_seq")
        self.assertEqual(event["id"], "id")
        self.assertEqual(update["id"], "command_id")
        self.assertEqual(set(SCHEMA["required"]), {event[k] for k in ("type", "batch", "updates")})
        item = SCHEMA["$defs"]["update"]
        self.assertEqual(set(item["properties"]), set(update.values()))
        self.assertEqual(item["properties"]["op"]["enum"], list(GROUPS["Update.Operation"].values()))


@unittest.skipUnless(Draft202012Validator, "install jsonschema for the synthetic schema checks")
class CommandSchema(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        Draft202012Validator.check_schema(SCHEMA)
        cls.validator = Draft202012Validator(SCHEMA)

    def valid(self, update, **event):
        message = {"type": "computer.commands", "batch_seq": 0, "updates": [update]}
        message.update(event)
        return self.validator.is_valid(message)

    def test_batch_and_identifiers(self):
        update = {"op": "cancelled", "command_id": "synthetic"}
        self.assertTrue(self.valid(update, batch_seq=2**64 - 1))
        for n in (-1, 2**64, True, "1", 0.5):
            self.assertFalse(self.valid(update, batch_seq=n))
        self.assertFalse(self.valid(update, type="other"))
        self.assertFalse(self.valid(update, updates={}))
        self.assertFalse(self.valid({"op": "begin", "id": "synthetic"}))
        self.assertFalse(self.valid(dict(update, op="unknown")))

    def test_conditional_append(self):
        base = {"op": "delta", "command_id": "synthetic"}
        self.assertTrue(self.valid(dict(base, field="text", append="雪")))
        self.assertTrue(self.valid(dict(base, field="text", append=None)))
        self.assertFalse(self.valid(dict(base, field="text", append=[])))
        self.assertTrue(self.valid(dict(base, field="points", append=["one", "two"])))
        for value in ("one", [1], None):
            self.assertFalse(self.valid(dict(base, field="points", append=value)))
        self.assertFalse(self.valid(dict(base, field="points")))
        self.assertTrue(self.valid(dict(base, future_field=True)))
