"""Partial outbound JSON inferred from the pinned macOS client."""
from __future__ import annotations

import json
import math
from dataclasses import dataclass, field
from uuid import uuid4

from .actions import ProtocolError


@dataclass(frozen=True, slots=True)
class Outbound:
    event_id: str = field(repr=False)
    text: str = field(repr=False)


def _string(value: str) -> str:
    if not isinstance(value, str):
        raise ProtocolError("expected a string")
    return value


def _serialize(value: object) -> str:
    """Match observed macOS JSONSerialization spelling for this narrow value set."""
    if isinstance(value, str):
        return json.dumps(value, ensure_ascii=False).replace("/", r"\/")
    if isinstance(value, bool):
        raise ProtocolError("unsupported outbound value")
    if isinstance(value, int):
        return str(value)
    if isinstance(value, float) and math.isfinite(value):
        return format(value, ".17g")
    if isinstance(value, list):
        return "[" + ",".join(map(_serialize, value)) + "]"
    if isinstance(value, dict):
        pairs = (_serialize(_string(k)) + ":" + _serialize(v) for k, v in value.items())
        return "{" + ",".join(pairs) + "}"
    raise ProtocolError("unsupported outbound value")


def _encode(kind: str, **fields: object) -> Outbound:
    event_id = str(uuid4()).upper()
    text = _serialize({"type": kind, "event_id": event_id, **fields})
    try:
        text.encode("utf-8")
    except UnicodeEncodeError:
        raise ProtocolError("invalid outbound Unicode") from None
    return Outbound(event_id, text)


def typed_input(text: str, *, submission_id: str | None = None) -> Outbound:
    extra = {} if submission_id is None else {"submission_id": _string(submission_id)}
    return _encode("input.text.append", text=_string(text), source="typed", **extra)


def telemetry_report(records: list[dict]) -> Outbound:
    """One sanitized client telemetry report; records carry timings only."""
    return _encode("telemetry.report", records=records)


def result_fields(command_id: str, status: str, *, code: str | None = None,
                  timestamp: float | None = None) -> dict[str, object]:
    result: dict[str, object] = {"command_id": _string(command_id), "status": _string(status)}
    if code is not None:
        result["code"] = _string(code)
    if timestamp is not None:
        if status != "succeeded" or type(timestamp) not in (float, int):
            raise ProtocolError("expected a numeric success timestamp")
        try:
            number = float(timestamp)
        except OverflowError:
            raise ProtocolError("timestamp out of range") from None
        if not math.isfinite(number):
            raise ProtocolError("timestamp must be finite")
        result["timestamp"] = number
    return result


def command_result(command_id: str, status: str, *, code: str | None = None,
                   timestamp: float | None = None) -> Outbound:
    result = result_fields(command_id, status, code=code, timestamp=timestamp)
    return _encode("computer.command.results", results=[result])
