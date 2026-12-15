"""Compare invented events with macOS Foundation typed values and JSON spelling."""
import json
import subprocess
import tempfile
from pathlib import Path
from unittest.mock import patch
from uuid import UUID

from skydive.outbound import _serialize, command_result, typed_input


def main():
    fixture = Path(__file__).with_name("foundation_events.swift")
    with tempfile.TemporaryDirectory() as cache:
        output = subprocess.check_output(["swift", "-module-cache-path", cache, str(fixture)])
    lines = output.decode("utf-8").splitlines()
    timestamps = [12.375, 0, -0.0, 1, 0.1, 0.2, 1.1, 464.234, 3.14, 1765748123456.125,
                  1765748123.456, 1e-6, 2e-6, 3e-6, 0.333333, 0.000012, 0.000123456789, 1e16, 1e19]
    ids = [UUID(int=i + (4 << 76) + (8 << 60)) for i in [1] + [2] * len(timestamps)]
    with patch("skydive.outbound.uuid4", side_effect=ids):
        messages = [typed_input('雪 / 🧭\n\t"test"\\end', submission_id="sample")]
        messages.extend(command_result("step", "succeeded", timestamp=t) for t in timestamps)
    exact = 0
    for reference, message in zip(lines, messages, strict=True):
        expected = json.loads(reference, parse_int=float)
        if expected != json.loads(message.text, parse_int=float):
            raise ValueError("Foundation and Python structures differ")
        if _serialize(expected) != reference:
            raise ValueError("scalar spelling differs after matching object order")
        if json.loads(reference, parse_int=str, parse_float=str) != json.loads(
                message.text, parse_int=str, parse_float=str):
            raise ValueError("numeric tokens differ")
        exact += message.text == reference
    print(f"{len(lines)} values and ordered encodings matched. Original byte matches: {exact}.")


if __name__ == "__main__":
    main()
