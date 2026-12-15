"""Read local Codex app-server schema bundles without starting a server."""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import re

# Match exact tokens so /realtime/sd never matches thread/realtime/sdp.
TERMS = (
    "skydive", "SkydiveAppEvent", "computer.commands", "computer.command.results",
    "computer.input.nack", "skydive_v1_event", "native_wire_events", "/realtime/sd",
    "instant_connect", "dcid", "session.created", "Connection Log", "command_extensions",
    "transceiver", "input.accepted", "inference_transport", "thread/realtime/sdp",
)
PATTERN = re.compile(r"(?<!\w)(?:" + "|".join(map(re.escape, TERMS)) + r")(?!\w)", re.I)


def inspect_profile(root: Path) -> dict:
    counts = dict.fromkeys(TERMS, 0)
    spellings = {term.casefold(): term for term in TERMS}
    methods = {}
    login = {}
    files = sorted(root.rglob("*.json"))
    for path in files:
        text = path.read_text(encoding="utf-8")
        schema = json.loads(text)
        for hit in {m.group().casefold() for m in PATTERN.finditer(text)}:
            counts[spellings[hit]] += 1
        if path.parent == root and path.name in {"ClientRequest.json", "ServerNotification.json"}:
            definitions = schema.get("definitions", {}) if isinstance(schema, dict) else {}
            declared = {
                name
                for variant in (schema.get("oneOf", []) if isinstance(schema, dict) else [])
                for name in variant.get("properties", {}).get("method", {}).get("enum", [])
            }
            if path.stem == "ClientRequest":
                login["start"] = "account/login/start" in declared
                variants = definitions.get("LoginAccountParams", {}).get("oneOf", [])
                login["chatgpt_variant"] = any(
                    "chatgpt" in v.get("properties", {}).get("type", {}).get("enum", [])
                    for v in variants
                )
            else:
                login["completed"] = "account/login/completed" in declared
                notification = definitions.get("AccountLoginCompletedNotification", {})
                login["completion_fields"] = sorted(notification.get("properties", {}))
            methods[path.stem] = sorted(set(re.findall(r'"(thread/realtime/[a-zA-Z/]+)"', text)))
    if len(methods) != 2:
        raise ValueError("Expected ClientRequest and ServerNotification schemas at bundle root")
    return {"file_count": len(files), "matching_file_counts": counts, "methods": methods, "login": login}


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("bundle", type=Path)
    print(json.dumps(inspect_profile(cli.parse_args().bundle), indent=2, sort_keys=True))
