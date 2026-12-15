"""Compare two ordered lists of authorized, isolated message samples offline.

Each directory contains 000001.sent.bin, 000002.received.bin, ... with one
unchanged application message per file. No envelopes are guessed or stripped.
Use .text.bin or .binary.bin when the actual channel message kind is known.
"""
from __future__ import annotations

import argparse
import json
import re
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from pathlib import Path


@dataclass(frozen=True)
class Message:
    direction: str
    data: bytes
    kind: str | None = None

    def __post_init__(self):
        if self.kind not in {None, "text", "binary"}:
            raise ValueError("unknown channel message kind")
        if self.kind == "text":
            self.data.decode("utf-8", errors="strict")


def _object(items):
    if len(dict(items)) != len(items):
        raise ValueError("ambiguous duplicate key")
    return dict(items)


def _reject_constant(_value):
    raise ValueError("non-JSON constant")


def _typed(value):
    # Python considers True == 1. Preserve JSON types explicitly.
    if isinstance(value, dict):
        return ("object", {k: _typed(v) for k, v in value.items()})
    if isinstance(value, list):
        return ("array", [_typed(v) for v in value])
    return (type(value).__name__, value)


def json_value(data: bytes):
    try:
        return _typed(json.loads(
            data.decode("utf-8"), object_pairs_hook=_object,
            parse_int=Decimal, parse_float=Decimal, parse_constant=_reject_constant,
        ))
    except (ValueError, InvalidOperation, RecursionError):
        return None


def read_directory(path: Path) -> list[Message]:
    messages = []
    for position, entry in enumerate(sorted(path.iterdir()), start=1):
        name = re.fullmatch(r"([0-9]{6})\.(sent|received)(?:\.(text|binary))?\.bin", entry.name)
        if (not name or int(name[1]) != position or entry.is_symlink()
                or not entry.is_file()):
            raise ValueError("invalid message set")
        messages.append(Message(name[2], entry.read_bytes(), name[3]))
    return messages


def compare(reference: list[Message], candidate: list[Message]) -> dict:
    if not reference or not candidate:
        raise ValueError("both sides need at least one message")
    if any(m.direction not in {"sent", "received"} for seq in (reference, candidate) for m in seq):
        raise ValueError("unknown direction")
    mismatches = []
    unknown_json = []
    unknown_kind = []
    ordered_match = len(reference) == len(candidate)
    for index in range(max(len(reference), len(candidate))):
        position = index + 1
        if index >= min(len(reference), len(candidate)):
            side = "reference" if index >= len(reference) else "candidate"
            mismatches.append({"position": position, "missing": side})
            continue
        left, right = reference[index], candidate[index]
        a, b = json_value(left.data), json_value(right.data)
        if a is None or b is None:
            unknown_json.append(position)
        same_kind = None
        if left.kind is None or right.kind is None:
            unknown_kind.append(position)
        else:
            same_kind = left.kind == right.kind
        same_message = left.direction == right.direction and left.data == right.data
        ordered_match = ordered_match and same_message
        if not same_message or same_kind is False:
            mismatches.append({
                "position": position,
                "same_kind": same_kind,
                "same_direction": left.direction == right.direction,
                "same_bytes": left.data == right.data,
                "same_json_value": None if a is None or b is None else a == b,
                "lengths": [len(left.data), len(right.data)],
            })
    return {
        "reference_count": len(reference),
        "candidate_count": len(candidate),
        "exact_ordered_match": ordered_match,
        "exact_typed_match": False if mismatches else (None if unknown_kind else True),
        "unscored_kind_positions": unknown_kind,
        "unscored_json_positions": unknown_json,
        "differences": mismatches,
    }


def main() -> int:
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("reference", type=Path)
    cli.add_argument("candidate", type=Path)
    cli.add_argument("--require-kind", action="store_true",
                     help="Require a known and matching text or binary kind for every message")
    args = cli.parse_args()
    try:
        if args.reference.samefile(args.candidate):
            raise ValueError("identical paths")
        report = compare(read_directory(args.reference), read_directory(args.candidate))
    except (OSError, ValueError):
        cli.error("check sample directories, consecutive filenames and UTF-8 for text messages")
    print(json.dumps(report, indent=2))
    if report["differences"]:
        return 1
    if args.require_kind and report["exact_typed_match"] is None:
        return 3
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
