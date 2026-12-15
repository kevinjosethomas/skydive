"""Compare selected reflected models and key enums. Reads repository data only."""
from __future__ import annotations

import json
from pathlib import Path

CATALOG = Path(__file__).resolve().parents[1] / "catalog"


def compare(models: dict, coding: dict) -> dict:
    """Return name set differences without guessing raw values or key conversions."""
    if models["build"] != coding["build"]:
        raise ValueError("different builds")
    result = {}
    for name, evidence in coding["types"].items():
        if "CodingKey" not in evidence["found"]:
            continue
        parent = name.rsplit(".", 1)[0]
        model = models["types"][parent]
        keys = set(models["types"][name]["cases"])
        fields = model.get("fields")
        result[name] = {
            "key_count": len(keys),
            "raw_type": evidence.get("rawValue"),
            "parent_protocols": coding["types"][parent]["found"],
            "fields_only": None if fields is None else sorted(set(fields) - keys),
            "keys_only": None if fields is None else sorted(keys - set(fields)),
        }
    return result


def read(name):
    return json.loads((CATALOG / name).read_text(encoding="utf-8"))


if __name__ == "__main__":
    print(json.dumps(compare(read("types.json"), read("coding.json")), indent=2))
