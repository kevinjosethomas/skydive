"""Compare local copies of the public Live and Realtime Markdown with the catalog."""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import re

CATALOG = Path(__file__).resolve().parents[1] / "catalog"
TYPE = re.compile(r'^ *- `type: "([\w]+(?:\.[\w]+)+)"', re.M)
FIELD = re.compile(r"^ *- `(\w+):", re.M)
ANSWER = re.compile(r"^#### 201 [^\n]*WebRTC session created[^\n]*\n\s*```json\n(.*?)\n```", re.M | re.S)


def compare_names(markdown: str, groups: dict, sentinel: str) -> dict:
    names = set(TYPE.findall(markdown))
    if sentinel not in names:
        raise ValueError(f"Missing {sentinel} type declaration. Check source and Markdown format.")
    fields = set(FIELD.findall(markdown))
    return {
        "distinct_dotted_types": len(names),
        "event_matches": sorted(names.intersection(groups["eventCandidates"])),
        "diagnostic_matches": sorted(names.intersection(groups["inDiagnosticText"])),
        "field_matches": sorted(fields.intersection(groups["fieldCandidates"])),
        "candidate_mentions_anywhere": sorted(x for x in groups["eventCandidates"] if x in markdown),
    }


def compare_answers(markdown: str, observations: list[dict]) -> list[bool]:
    examples = ANSWER.findall(markdown)
    if len(examples) != 1:
        raise ValueError("Expected one Live 201 WebRTC example")
    answer = json.loads(examples[0])
    for parent, field in (("session", "id"), ("transport", "sdp")):
        if not isinstance(answer[parent][field], str):
            raise ValueError(f"Expected string for {parent}.{field}")
        answer[parent][field] = "string"
    return [o["status"] == 201 and o["answer"] == answer for o in observations]


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("live", type=Path)
    cli.add_argument("realtime", type=Path)
    args = cli.parse_args()
    groups = json.loads((CATALOG / "evidence.json").read_text())["literalGroups"]
    observations = json.loads((CATALOG / "negotiations.json").read_text())["observations"]
    report = {}
    for api, path, sentinel in (("live", args.live, "session.started"),
                                ("realtime", args.realtime, "session.created")):
        raw = path.read_bytes()
        markdown = raw.decode("utf-8").replace("\r\n", "\n")
        if not markdown.startswith(f"# {api.title()}\n"):
            raise ValueError(f"Expected the {api.title()} resource reference")
        report[api] = compare_names(markdown, groups, sentinel)
        report[api]["sha256"] = hashlib.sha256(raw).hexdigest()
        if api == "live":
            report[api]["answer_shape_matches"] = compare_answers(markdown, observations)
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
