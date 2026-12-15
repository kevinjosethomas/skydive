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

    def test_nested_names_and_prefix(self):
        command = SCHEMA["$defs"]["command"]
        self.assertEqual(command["properties"]["type"]["enum"],
                         ["computer." + k for k in GROUPS["Command.Kind"].values()])
        base = {"op": "ready", "command_id": "example"}
        self.assertTrue(self.valid(dict(base, command=None)))
        for kind in ("text", "computer.unknown", "computer."):
            self.assertFalse(self.valid(dict(base, command={"type": kind, "text": "demo"})))
        # A standalone command_type field is separate from the nested type.
        self.assertTrue(self.valid(dict(base, command_type="future")))

    def test_kind_specific_projections(self):
        cases = [
            ("click", "button", "example"), ("drag", "button", "example"),
            ("text", "text", "sample"),
            ("hotkey", "name", "example"), ("sleep", "ms", 1.25),
            ("wait", "timestamp", 1.5), ("canvas", "canvas_id", "example"),
            ("task.activate", "task_id", 1), ("task.dismiss", "task_id", 2),
            ("task.finish", "task_id", 3),
        ]
        for kind, key, value in cases:
            with self.subTest(kind=kind):
                cmd = {"type": "computer." + kind}
                update = {"op": "ready", "command_id": "example", "command": cmd}
                self.assertFalse(self.valid(update))
                cmd[key] = True
                self.assertFalse(self.valid(update))
                cmd[key] = value
                self.assertTrue(self.valid(update))

    def test_coordinate_read_order(self):
        def valid(**args):
            return self.valid({"op": "ready", "command_id": "sample", "command": args})

        move = {"type": "computer.move", "x": {"absolute": 0}}
        self.assertFalse(valid(**move))
        for y in ({"absolute": 2**64 - 1}, {"absolute": None, "relative": -(2**63)},
                  {"relative": 2**63 - 1}, {"absolute": 1, "relative": -1}):
            self.assertTrue(valid(**move, y=y))
        for y in (0, {}, {"absolute": -1, "relative": 1}, {"absolute": 2**64},
                  {"relative": 2**63}, {"relative": False}, {"absolute": None}):
            self.assertFalse(valid(**move, y=y))

        scroll = {"type": "computer.scroll", "dy": -1}
        self.assertTrue(valid(**scroll, dx=0))
        self.assertFalse(valid(**scroll))
        self.assertFalse(valid(**scroll, dx=-(2**63) - 1))
        self.assertFalse(valid(type="computer.scroll", dx=1))
