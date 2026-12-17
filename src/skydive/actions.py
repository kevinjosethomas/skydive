"""Typed projections of command batches. Decoding never executes an action."""
from __future__ import annotations

import json
import math
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from enum import StrEnum
from types import MappingProxyType
from typing import Generic, TypeVar

T = TypeVar("T")


class ProtocolError(ValueError):
    pass


class RemoteError(ProtocolError):
    """Peer-supplied fields are available explicitly, outside default error output."""

    def __init__(self, code: str, message: str, client_event_id: str | None,
                 error_type: str | None):
        super().__init__("peer reported an error")
        self.code = code
        self.message = message
        self.client_event_id = client_event_id
        self.error_type = error_type


@dataclass(frozen=True, slots=True)
class InputAccepted:
    client_event_id: str = field(repr=False)
    submission_id: str | None = field(default=None, repr=False)


class CloseReason(StrEnum):
    CLIENT_CLOSED = "client_closed"
    EXPIRED = "expired"
    PROTOCOL_ERROR = "protocol_error"
    SERVER_CLOSED = "server_closed"


@dataclass(frozen=True, slots=True)
class SessionClosed:
    reason: CloseReason
    has_frame_token_totals: bool = False


class Operation(StrEnum):
    BEGIN = "begin"
    DELTA = "delta"
    READY = "ready"
    CANCELLED = "cancelled"


@dataclass(frozen=True, slots=True)
class Update:
    op: Operation
    command_id: str
    command: Mapping | None
    command_type: str | None
    field: str | None
    append: str | tuple[str, ...] | None
    capture_ms: int | None


@dataclass(frozen=True, slots=True)
class SessionCreated:
    session_id: str = field(repr=False)
    state_revision: int | None = None
    has_history: bool = False
    window_index: int | None = None


@dataclass(frozen=True, slots=True)
class Batch:
    sequence: int
    updates: tuple[Update, ...]


@dataclass(frozen=True, slots=True)
class Event(Generic[T]):
    sequence: int
    update: Update
    action: T | None
    received_at: float
    binary: bool


def _object(pairs):
    result = dict(pairs)
    if len(result) != len(pairs):
        raise ProtocolError("duplicate key")
    return result


def _nonfinite(_):
    raise ProtocolError("nonfinite number")


def _float(value):
    number = float(value)
    if not math.isfinite(number):
        raise ProtocolError("nonfinite number")
    return number


def _update(data) -> Update:
    if not isinstance(data, dict) or not isinstance(data.get("command_id"), str):
        raise ProtocolError("invalid command_id")
    try:
        op = Operation(data.get("op"))
    except ValueError:
        raise ProtocolError("unknown operation") from None
    field, kind = data.get("field"), data.get("command_type")
    if any(x is not None and not isinstance(x, str) for x in (field, kind)):
        raise ProtocolError("invalid update metadata")
    payload = data.get("command")
    if payload is not None:
        if not isinstance(payload, dict) or not isinstance(payload.get("type"), str):
            raise ProtocolError("invalid nested command")
        payload = MappingProxyType(payload)
    fragment = data.get("append")
    if field == "points":
        if not isinstance(fragment, list) or not all(isinstance(s, str) for s in fragment):
            raise ProtocolError("expected a list of point strings")
        fragment = tuple(fragment)
    elif field == "text":
        if fragment is not None and not isinstance(fragment, str):
            raise ProtocolError("expected appended text")
    else:
        fragment = None
    timestamp = data.get("input_video_capture_ntp_ms")
    if type(timestamp) is not int or not 0 < timestamp < 2**63:
        timestamp = None
    return Update(op, data["command_id"], payload, kind, field, fragment, timestamp)


def _optional_int(value: object) -> int | None:
    if value is None:
        return None
    if type(value) is not int or not -(2**63) <= value < 2**63:
        raise ProtocolError("invalid session integer")
    return value


def _parse_error(data: object) -> RemoteError:
    if not isinstance(data, dict):
        raise ProtocolError("missing error details")
    code, message = data.get("code"), data.get("message")
    event_id, kind = data.get("client_event_id"), data.get("type")
    if not isinstance(code, str) or not isinstance(message, str):
        raise ProtocolError("invalid error code or message")
    if any(x is not None and not isinstance(x, str) for x in (event_id, kind)):
        raise ProtocolError("invalid error metadata")
    return RemoteError(code, message, event_id, kind)


def _decode_json(message: str | bytes):
    try:
        if isinstance(message, bytes):
            message = message.decode("utf-8")
        obj = json.loads(message, object_pairs_hook=_object, parse_constant=_nonfinite, parse_float=_float)
    except (ValueError, RecursionError):
        raise ProtocolError("invalid UTF-8 JSON") from None
    return obj


def decode_event(message: str | bytes) -> Batch | SessionCreated | SessionClosed | InputAccepted | None:
    """Decode known events, raise RemoteError for peer errors and ignore unknown types."""
    return _decode_object(_decode_json(message))


def _decode_object(obj):
    if not isinstance(obj, dict) or not isinstance(obj.get("type"), str):
        raise ProtocolError("missing event type")
    if obj["type"] == "input.accepted":
        if obj.get("delivery") != "inference_transport":
            raise ProtocolError("invalid input receipt delivery")
        event_id, submission_id = obj.get("client_event_id"), obj.get("submission_id")
        if not isinstance(event_id, str) or (submission_id is not None and not isinstance(submission_id, str)):
            raise ProtocolError("invalid input receipt identifiers")
        return InputAccepted(event_id, submission_id)
    if obj["type"] == "session.created":
        session = obj.get("session")
        if not isinstance(session, dict) or not isinstance(session.get("id"), str):
            raise ProtocolError("invalid session metadata")
        return SessionCreated(session["id"], _optional_int(session.get("state_revision")),
                              session.get("history") is not None, _optional_int(session.get("window_index")))
    if obj["type"] == "session.closed":
        try:
            reason = CloseReason(obj.get("reason"))
        except ValueError:
            raise ProtocolError("unknown session close reason") from None
        return SessionClosed(reason, obj.get("frame_token_totals") is not None)
    if obj["type"] == "error":
        raise _parse_error(obj.get("error"))
    if obj["type"] != "computer.commands":
        return None
    seq, updates = obj.get("batch_seq"), obj.get("updates")
    if type(seq) is not int or not 0 <= seq < 2**64 or not isinstance(updates, list):
        raise ProtocolError("expected UInt64 batch_seq and updates array")
    return Batch(seq, tuple(_update(item) for item in updates))


def decode_batch(message: str | bytes) -> Batch | None:
    event = decode_event(message)
    return event if isinstance(event, Batch) else None


class ActionSpace(Generic[T]):
    """Local, allowlisted parsers. Parsers must be pure and validate their arguments."""
    def __init__(self, parsers: Mapping[str, Callable[[Mapping], T]]):
        if not parsers or not all(isinstance(k, str) and k and callable(v) for k, v in parsers.items()):
            raise ValueError("supply at least one named action parser")
        self._parsers = dict(parsers)

    @property
    def names(self) -> tuple[str, ...]:
        return tuple(self._parsers)

    def project(self, update: Update) -> T | None:
        if update.op != Operation.READY or update.command is None:
            return None
        kind = update.command["type"]
        if update.command_type is not None and update.command_type != kind:
            raise ProtocolError("conflicting action types")
        parser = self._parsers.get(kind)
        return None if parser is None else parser(update.command)
