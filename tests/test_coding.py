import unittest

from tools.compare_keys import compare, read


class CodingTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.models = read("types.json")
        cls.coding = read("coding.json")
        cls.delta = compare(cls.models, cls.coding)

    def test_model_coverage(self):
        names = {k for k in self.models["types"] if k.startswith("SkydiveTransceiver.")}
        self.assertEqual(names, set(self.coding["types"]))
        self.assertEqual(len(names), 53)
        protocols = [set(r["found"]) for r in self.coding["types"].values()]
        self.assertEqual(sum("Decodable" in p for p in protocols), 35)
        self.assertEqual(sum("Encodable" in p for p in protocols), 24)
        self.assertEqual(sum({"Encodable", "Decodable"} <= p for p in protocols), 17)
        for item in self.coding["types"].values():
            self.assertLessEqual(set(item["found"]), set(self.coding["checked"]))
            self.assertEqual("RawRepresentable" in item["found"],
                             item.get("rawValue") == "String")

    def test_key_differences(self):
        event = "SkydiveTransceiver.SkydiveAppEvent"
        self.assertEqual(len(self.delta), 4)
        self.assertEqual(self.delta[event + ".Keys"]["key_count"], 25)
        self.assertIsNone(self.delta[event + ".Keys"]["fields_only"])
        for result in self.delta.values():
            self.assertEqual(result["raw_type"], "String")
            self.assertIn("Decodable", result["parent_protocols"])
        style = self.delta[event + ".Style.CodingKeys"]
        self.assertEqual((style["fields_only"], style["keys_only"]), ([], []))
        command = self.delta[event + ".Command.Keys"]
        self.assertEqual(command["fields_only"], ["body", "ink", "kind", "waitTimestamp"])
        self.assertEqual(len(command["keys_only"]), 31)
        update = self.delta[event + ".Update.Keys"]
        self.assertEqual(update["fields_only"], ["beginsTyping", "inkPreview", "points"])
        self.assertEqual(update["keys_only"], ["commandType", "field"])

    def test_cross_build_comparison_fails(self):
        with self.assertRaises(ValueError):
            compare(self.models, dict(self.coding, build="different"))


if __name__ == "__main__":
    unittest.main()
