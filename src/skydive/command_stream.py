"""Validate command previews and completions."""
from __future__ import annotations

from dataclasses import dataclass, replace

from .actions import Batch, Operation, ProtocolError, Update

TERMINAL = {"computer.stop", "computer.hangup"}
_TEXT = {"computer.text", "computer.label", "computer.ink"}


def identifier(value: str) -> str:
    if not isinstance(value, str) or not value.strip() or len(value) > 256:
        raise ProtocolError("invalid event identifier")
    return value


@dataclass(slots=True)
class _Preview:
    kind: str | None
    stamp: int | None
    text_length: int = 0
    points: int = 0
    interrupted: bool = False


class CommandStream:
    """Single-consumer state machine. Preview content never becomes a command."""

    def __init__(self):
        self._pending: dict[str, _Preview] = {}
        self._completed: set[str] = set()
        self._last: int | None = None
        self.check: str | None = None

    def interrupt(self):
        for preview in self._pending.values():
            preview.interrupted = True

    def safety(self, event):
        check = identifier(event.get("check_id"))
        if event["type"] == "computer.safety.started":
            if self.check is not None:
                raise ProtocolError("overlapping safety checks")
            self.check = check
            self.interrupt()
        elif check != self.check or event.get("outcome") != "allowed":
            raise ProtocolError("safety check did not allow execution")
        else:
            self.check = None

    def collect(self, batch: Batch, blocked: bool) -> Batch:
        if self.check is not None:
            raise ProtocolError("commands during safety check")
        if (batch.sequence >= 2**53 or len(batch.updates) > 128 or
                self._last is not None and batch.sequence != self._last + 1):
            raise ProtocolError("invalid command batch size or sequence")
        self._last = batch.sequence
        updates = []
        for update in batch.updates:
            item = self._collect(update, blocked)
            updates.append(item)
            if item.op == Operation.READY and item.command and item.command["type"] in TERMINAL:
                break
        return Batch(batch.sequence, tuple(updates))

    def _collect(self, update: Update, blocked: bool) -> Update:
        key = identifier(update.command_id)
        if key in self._completed:
            raise ProtocolError("command already ended")
        previous = self._pending.get(key)
        if len(self._completed) >= 65536 or (previous is None and len(self._pending) >= 128):
            raise ProtocolError("command limit reached")
        if update.op == Operation.BEGIN:
            if previous is not None:
                raise ProtocolError("duplicate command preview")
            self._pending[key] = _Preview(update.command_type, update.capture_ms, interrupted=blocked)
        elif update.op == Operation.DELTA:
            if previous is None:
                raise ProtocolError("delta without begin")
            if blocked or previous.interrupted:
                previous.interrupted = True
            elif update.field == "points" and previous.kind == "computer.ink":
                previous.points += len(update.append)
                if previous.points > 4096:
                    raise ProtocolError("ink preview limit exceeded")
            elif (update.field == "text" and isinstance(update.append, str)
                  and (previous.kind is None or previous.kind in _TEXT)):
                previous.text_length += len(update.append.encode("utf-16-le")) // 2
                if previous.text_length > 8192:
                    raise ProtocolError("text preview limit exceeded")
            else:
                raise ProtocolError("invalid command preview")
        else:
            self._pending.pop(key, None)
            self._completed.add(key)
            if update.op == Operation.READY:
                kind = update.command["type"] if update.command else None
                if kind not in TERMINAL and (blocked or previous and previous.interrupted):
                    return replace(update, command=None)
                if not kind or update.command_type not in (None, kind):
                    raise ProtocolError("missing or conflicting ready command")
                if previous:
                    if previous.kind not in (None, kind) or (previous.text_length and kind not in _TEXT):
                        raise ProtocolError("preview and ready types differ")
                    if update.capture_ms is None:
                        update = replace(update, capture_ms=previous.stamp)
                if kind not in TERMINAL and (update.capture_ms is None or update.capture_ms >= 2**53):
                    raise ProtocolError("missing or invalid frame reference")
        return update
