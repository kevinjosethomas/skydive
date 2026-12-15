import unittest

from tools.check_public_references import compare_answers, compare_names


class PublicReferenceTests(unittest.TestCase):
    def test_distinguish_mentions_fields_and_diagnostic_names(self):
        groups = {"eventCandidates": ["sample.event"], "inDiagnosticText": ["session.started"],
                  "fieldCandidates": ["event_id", "id"]}
        doc = """Prose about sample.event
  - `type: "session.started" (default: "session.started")`
  - `type: "session.started"`
  - `type: "sample.event.delta"`
  - `event_id: optional string`"""
        result = compare_names(doc, groups, "session.started")
        self.assertEqual(result["distinct_dotted_types"], 2)
        self.assertEqual(result["event_matches"], [])
        self.assertEqual(result["diagnostic_matches"], ["session.started"])
        self.assertEqual(result["field_matches"], ["event_id"])
        self.assertEqual(result["candidate_mentions_anywhere"], ["sample.event"])
        updated = compare_names(doc + '\n- `type: "sample.event"`', groups, "session.started")
        self.assertEqual(updated["event_matches"], ["sample.event"])

    def test_missing_reference_fails_instead_of_reporting_zero(self):
        with self.assertRaises(ValueError):
            compare_names("session.started", {}, "session.started")
        with self.assertRaises(ValueError):
            compare_answers("", [])

    def test_compare_status_keys_and_transport_after_redaction(self):
        doc = '''#### 201 — WebRTC session created
```json
{"transport":{"sdp":"answer","type":"webrtc"},"session":{"id":"example"}}
```'''
        shape = {"session": {"id": "string"}, "transport": {"type": "webrtc", "sdp": "string"}}
        observations = [{"status": 201, "answer": shape}, {"status": 200, "answer": shape}]
        for replacement in ('"sip"', '"webrtc","extra":true'):
            self.assertEqual(compare_answers(doc.replace('"webrtc"', replacement), observations),
                             [False, False])
        self.assertEqual(compare_answers(doc, observations), [True, False])
        with self.assertRaises(ValueError):
            compare_answers(doc.replace('"answer"', 'null'), observations)
