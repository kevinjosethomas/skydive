"""Opt-in projections of movement commands. Units are deliberately unspecified."""
from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from enum import StrEnum

from .actions import ProtocolError


class AxisMode(StrEnum):
    ABSOLUTE = "absolute"
    RELATIVE = "relative"


def _integer(value: object, *, unsigned: bool = False) -> int:
    lo, hi = (0, 2**64) if unsigned else (-(2**63), 2**63)
    if type(value) is not int or not lo <= value < hi:
        raise ProtocolError("invalid coordinate integer")
    return value


@dataclass(frozen=True, slots=True)
class Axis:
    mode: AxisMode
    value: int

    @classmethod
    def parse(cls, data: object) -> Axis:
        if not isinstance(data, Mapping):
            raise ProtocolError("expected a nested axis")
        absolute = data.get("absolute")
        if absolute is not None:
            if data.get("relative") is not None:
                raise ProtocolError("ambiguous axis")
            return cls(AxisMode.ABSOLUTE, _integer(absolute, unsigned=True))
        return cls(AxisMode.RELATIVE, _integer(data.get("relative")))


@dataclass(frozen=True, slots=True)
class Move:
    x: Axis
    y: Axis

    @classmethod
    def parse(cls, command: Mapping) -> Move:
        if command.get("type") != "computer.move":
            raise ProtocolError("expected a move command")
        return cls(Axis.parse(command.get("x")), Axis.parse(command.get("y")))


@dataclass(frozen=True, slots=True)
class Scroll:
    dx: int
    dy: int

    @classmethod
    def parse(cls, command: Mapping) -> Scroll:
        if command.get("type") != "computer.scroll":
            raise ProtocolError("expected a scroll command")
        return cls(_integer(command.get("dx")), _integer(command.get("dy")))
