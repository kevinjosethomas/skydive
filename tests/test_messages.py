"""Only synthetic, deliberately generic messages. No Skydive endpoint is involved."""
import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from tools.compare_messages import Message, compare, read_directory


def sent(raw):
    return Message("sent", raw)


def received(raw):
    return Message("received", raw)


class FidelityTests(unittest.TestCase):
    def test_exact_match_preserves_repetitions(self):
        xs = [sent(b'{}'), received(b'[]'), received(b'[]')]
        self.assertTrue(compare(xs, xs.copy())["exact_ordered_match"])
        self.assertFalse(compare(xs, xs[:-1])["exact_ordered_match"])

    def test_json_equivalence_is_not_byte_identity(self):
        a = sent('{"a":"☃","b":1}'.encode())
        b = sent(rb'{ "b":1.0, "a":"\u2603" }')
        diff = compare([a], [b])["differences"][0]
        self.assertFalse(diff["same_bytes"])
        self.assertTrue(diff["same_json_value"])

    def test_exact_numbers_types_null_and_arrays(self):
        cases = [(b'1', b'true'), (b'{}', b'{"note":null}'),
                 (b'[1,2]', b'[2,1]'), (b'9007199254740993', b'9007199254740992'),
                 (b'0.100000000000000001', b'0.1')]
        for a, b in cases:
            with self.subTest(a=a):
                self.assertFalse(compare([sent(a)], [sent(b)])["differences"][0]["same_json_value"])

    def test_no_silent_normalization_of_ambiguous_or_non_json(self):
        for b in (b'{"k":1,"k":1}', b'NaN', b'\xff', b'{}{}', b'[] trailing'):
            report = compare([sent(b)], [sent(b)])
            self.assertTrue(report["exact_ordered_match"])
            self.assertEqual(report["unscored_json_positions"], [1])

    def test_direction_order_and_boundaries(self):
        self.assertFalse(compare([sent(b'1')], [received(b'1')])["exact_ordered_match"])
        pair = [sent(b'1'), sent(b'2')]
        self.assertFalse(compare(pair, pair[::-1])["exact_ordered_match"])
        self.assertFalse(compare(pair, [sent(b'12')])["exact_ordered_match"])

    def test_no_content_in_report(self):
        result = compare([sent(b'{"fixture_key":"private_marker"}')], [sent(b'{}')])
        for marker in ("fixture_key", "private_marker"):
            self.assertNotIn(marker, json.dumps(result))

    def test_reject_vacuous_comparison(self):
        with self.assertRaises(ValueError):
            compare([], [])
        with self.assertRaises(ValueError):
            compare([Message("unknown", b'1')], [sent(b'1')])

    def test_read_exact_bytes_and_detect_gaps(self):
        with TemporaryDirectory() as folder:
            root = Path(folder)
            (root / "000001.sent.bin").write_bytes(b'{}\r\n')
            self.assertEqual(read_directory(root), [sent(b'{}\r\n')])
            (root / "000003.received.bin").write_bytes(b'2')
            with self.assertRaises(ValueError):
                read_directory(root)
