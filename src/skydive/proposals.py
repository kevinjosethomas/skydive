"""Computer command proposals for simulation. No key, pointer or device dispatch."""
from __future__ import annotations

import re
from collections.abc import Mapping
from dataclasses import dataclass, field

from .actions import ActionSpace, ProtocolError
from .coordinates import Move, Scroll

_KINDS = ("move", "click", "scroll", "drag", "release", "press", "hotkey", "hold",
          "text", "label", "sleep", "ink", "annotations.clear")


@dataclass(frozen=True, slots=True)
class ComputerAction:
    """A ready proposal. Coordinates and annotations refer to the event's frame."""

    kind: str
    value: Move | Scroll | str | int | tuple[tuple[int, int], ...] | None = field(repr=False)


def _parse(command: Mapping) -> ComputerAction:
    kind = command["type"]
    key, char, button = (command.get(k) for k in ("key", "character", "button"))
    if kind == "computer.move":
        move = Move.parse(command)
        if all(abs(axis.value) < 2**53 for axis in (move.x, move.y)):
            return ComputerAction(kind, move)
    elif kind == "computer.scroll":
        scroll = Scroll.parse(command)
        if max(abs(scroll.dx), abs(scroll.dy)) < 2**53:
            return ComputerAction(kind, scroll)
    elif kind in ("computer.click", "computer.drag", "computer.release"):
        if not any(k in command for k in ("x", "y")) and char is None:
            if kind == "computer.release" and button is None:
                if key is None or isinstance(key, str) and re.fullmatch(r"[A-Za-z_]+", key):
                    return ComputerAction(kind, key)
            if key is None and (button == "left" or kind == "computer.click" and button == "right"):
                return ComputerAction(kind, button)
    elif kind in ("computer.text", "computer.label"):
        text = command.get("text")
        if (isinstance(text, str) and 0 < len(text.encode("utf-16-le")) <= 16384
                and (kind == "computer.text" or text.strip())):
            return ComputerAction(kind, text)
    elif kind in ("computer.press", "computer.hold", "computer.hotkey") and button is None:
        name = command.get("name")
        if kind == "computer.hotkey":
            if key is None and char is None and isinstance(name, str) and re.fullmatch(r"[A-Za-z0-9_]+", name):
                return ComputerAction(kind, name)
        elif name is None:
            if char is None and isinstance(key, str) and re.fullmatch(r"[A-Za-z0-9_+]+", key):
                return ComputerAction(kind, key)
            if kind == "computer.press" and key is None and isinstance(char, str) and re.fullmatch(r"[A-Za-z0-9]", char):
                return ComputerAction(kind, char)
    elif kind == "computer.sleep":
        ms = command.get("ms")
        if type(ms) is int and 0 <= ms < 2**53:
            return ComputerAction(kind, ms)
    elif kind == "computer.annotations.clear":
        return ComputerAction(kind, None)
    elif kind == "computer.ink":
        points = command.get("points")
        if isinstance(points, list) and 0 < len(points) <= 4096 and all(
            isinstance(p, str) and re.fullmatch(r"[0-9]{1,5},[0-9]{1,5}", p) for p in points
        ):
            return ComputerAction(kind, tuple((int(x), int(y)) for x, y in (p.split(",") for p in points)))
    raise ProtocolError("invalid computer command")


def computer_actions() -> ActionSpace[ComputerAction]:
    """Parse common proposals for observation. The full body stays on event.update."""
    return ActionSpace({"computer." + name: _parse for name in _KINDS})
