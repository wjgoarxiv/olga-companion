"""set_pipe_length on an owner GENKEY: rewrite only the numbers that make up one pipe's length.

The pipe's LSEGMENT list scales with the new length (and LENGTH, when it has one). A pipe drawn
by end coordinates is stretched along its own direction, and every later pipe of the same
flowpath moves by the same offset (`owner_line_move` takes the joined flowpaths along), so the rest
of the line keeps its shape. Units stay as written.

The flowpath and pipe reading here is shared by the diameter, roughness and elevation edits.
"""

from __future__ import annotations

import math
from collections import Counter
from collections.abc import Iterable
from dataclasses import dataclass

from pydantic import ValidationError

from . import genkey_text
from .case_transaction_models import SemanticDiff, SetPipeLength

_TO_M = {"m": 1.0, "km": 1000.0, "cm": 0.01, "mm": 0.001, "ft": 0.3048, "in": 0.0254}
_EPS = 1e-9

Edit = tuple[int, int, str]
Point = tuple[float, float, float]


class OwnerEditError(Exception):
    """The edit cannot be made on this GENKEY; `code` is the transaction failure code."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code


@dataclass(frozen=True, slots=True)
class _Length:
    """One length as written: its number, the metres in its unit and the span of the number."""

    number: float
    factor: float
    start: int
    end: int

    @property
    def metres(self) -> float:
        return self.number * self.factor

    def edit(self, metres: float) -> Edit:
        return self.start, self.end, render_number(metres / self.factor)

    def moved(self, delta_m: float) -> Edit:
        return self.start, self.end, render_number(self.number + delta_m / self.factor)


@dataclass(frozen=True, slots=True)
class OwnerPipe:
    label: str
    statement: genkey_text.Statement
    ends: dict[str, _Length]
    # A drawn pipe has end coordinates; `clear` is False when one of them cannot be read exactly.
    drawn: bool
    clear: bool
    start: Point | None

    @property
    def end(self) -> Point | None:
        return point_of(self.ends) if self.clear else None


@dataclass(frozen=True, slots=True)
class OwnerFlowpath:
    component: genkey_text.Component
    pipes: tuple[OwnerPipe, ...]
    # Where GEOMETRY starts it: None when that cannot be read; `start_axes` holds what is written.
    start: Point | None
    start_axes: dict[str, _Length]

    @property
    def is_drawn(self) -> bool:
        return bool(self.start_axes) or any(pipe.drawn for pipe in self.pipes)

    def index_of(self, wanted: str) -> int:
        target = wanted.casefold()
        found = [i for i, pipe in enumerate(self.pipes) if pipe.label.casefold() == target]
        if len(found) != 1:
            reason = "Edit target does not exist" if not found else "More than one pipe has this name"
            raise OwnerEditError("unknown_target", f"{reason}: {self.component.tag}/{wanted}")
        return found[0]


def render_number(value: float) -> str:
    """The shortest form that keeps the value: ten digits when they are enough, up to fifteen."""
    text = ""
    for digits in range(10, 16):
        text = f"{value:.{digits}g}"
        if math.isclose(float(text), value, rel_tol=1e-14, abs_tol=1e-14):
            break
    return "0" if float(text) == 0 else text


def apply_edits(text: str, edits: Iterable[Edit]) -> str:
    for begin, finish, replacement in sorted(edits, reverse=True):
        text = text[:begin] + replacement + text[finish:]
    return text


def read_lengths(statement: genkey_text.Statement, key: str) -> list[_Length] | None:
    """The number or numbers of `key`, or None when they are missing or not exact lengths."""
    value = statement.get(key)
    if value is None or value.kind not in ("number", "list"):
        return None
    factor = _TO_M.get((value.unit or "m").lower())
    if factor is None:
        return None
    return [_Length(item.number, factor, item.start, item.end) for item in value.items if item.number is not None]


def read_length(statement: genkey_text.Statement, key: str) -> _Length | None:
    value = statement.get(key)
    found = read_lengths(statement, key) if value is not None and value.kind == "number" else None
    return found[0] if found else None


def point_axes(statement: genkey_text.Statement, suffix: str) -> tuple[dict[str, _Length], bool, bool]:
    """(X, Y and Z that can be read, whether any is written, whether every written one can be read)."""
    keys = {f"{axis}{suffix}": axis for axis in "XYZ"}
    written = {value.key for value in statement.values} & set(keys)
    found = {keys[key]: length for key in written if (length := read_length(statement, key)) is not None}
    return found, bool(written), statement.readable and len(found) == len(written)


def point_of(axes: dict[str, _Length]) -> Point | None:
    if "X" not in axes or "Y" not in axes:
        return None
    return axes["X"].metres, axes["Y"].metres, axes["Z"].metres if "Z" in axes else 0.0


def owner_flowpaths(document: genkey_text.Document) -> list[OwnerFlowpath]:
    found: list[OwnerFlowpath] = []
    owned: dict[int, list[genkey_text.Statement]] = {}
    for statement in document.statements:
        if statement.component is not None:
            owned.setdefault(id(statement.component), []).append(statement)
    for component in document.components:
        if component.type != "FLOWPATH":
            continue
        pipes: list[OwnerPipe] = []
        start: Point | None = None
        first: Point | None = (0.0, 0.0, 0.0)
        first_axes: dict[str, _Length] = {}
        for statement in owned.get(id(component), []):
            if statement.keyword == "GEOMETRY":
                axes, written, clear = point_axes(statement, "START")
                start = (point_of(axes) if written else (0.0, 0.0, 0.0)) if clear else None
                first, first_axes = start, axes
            elif statement.keyword == "PIPE":
                ends, drawn, clear = point_axes(statement, "END")
                pipe = OwnerPipe(statement.word("LABEL"), statement, ends, drawn, clear, start)
                pipes.append(pipe)
                start = pipe.end
        found.append(OwnerFlowpath(component, tuple(pipes), first, first_axes))
    return found


def find_flowpath(flowpaths: list[OwnerFlowpath], wanted: str) -> OwnerFlowpath:
    """The one FLOWPATH whose TAG or PARAMETERS LABEL is `wanted`."""
    target = wanted.casefold()
    matches = [
        path for path in flowpaths
        if target in (path.component.tag.casefold(), path.component.label.casefold())
    ]
    if len(matches) != 1:
        reason = "Edit target does not exist" if not matches else "More than one flowpath has this name"
        raise OwnerEditError("unknown_target", f"{reason}: flowpath {wanted}")
    return matches[0]


def named_pipes(flowpaths: list[OwnerFlowpath]) -> Iterable[tuple[OwnerFlowpath, int]]:
    """Every pipe that its flowpath TAG and its own LABEL name without doubt."""
    for path in flowpaths:
        try:
            if not path.component.tag or find_flowpath(flowpaths, path.component.tag) is not path:
                continue
        except OwnerEditError:
            continue
        labels = [pipe.label.casefold() for pipe in path.pipes]
        counts = Counter(labels)
        for index, label in enumerate(labels):
            if label and counts[label] == 1:
                yield path, index


def check_shift(path: OwnerFlowpath, index: int, shift: Point) -> None:
    """Refuse a move of one pipe's end point that some drawn pipe from there on cannot follow."""
    for pipe in path.pipes[index:]:
        if not pipe.clear:
            raise OwnerEditError("unsupported_operation", f"The end point of {pipe.label or 'a pipe'} cannot be read.")
        for axis, delta in zip("XYZ", shift):
            if pipe.drawn and abs(delta) > _EPS and axis not in pipe.ends:
                raise OwnerEditError("unsupported_operation", f"{pipe.label} has no {axis}END to move.")


def check_undrawn(path: OwnerFlowpath, index: int) -> None:
    """Refuse a pipe without end coordinates when a later pipe has them."""
    if any(pipe.drawn or not pipe.clear for pipe in path.pipes[index:]):
        raise OwnerEditError(
            "unsupported_operation",
            f"Later pipes are drawn by coordinates but {path.pipes[index].label} is not.",
        )


@dataclass(frozen=True, slots=True)
class _LengthEdit:
    edits: list[Edit]
    before: float
    shift: Point | None


def _length_edit(path: OwnerFlowpath, index: int, length_m: float) -> _LengthEdit:
    """The edits on the pipe's own LSEGMENT and LENGTH, its old length in m and how far its end moves."""
    pipe = path.pipes[index]
    segments = read_lengths(pipe.statement, "LSEGMENT")
    if not segments:
        raise OwnerEditError("unsupported_operation", f"{pipe.label} has no LSEGMENT list to scale.")
    written = {value.key for value in pipe.statement.values}
    length = read_length(pipe.statement, "LENGTH")
    elevation = read_length(pipe.statement, "ELEVATION")
    if ("LENGTH" in written and length is None) or ("ELEVATION" in written and elevation is None) or not pipe.clear:
        raise OwnerEditError("unsupported_operation", f"The length of {pipe.label} cannot be read exactly.")
    end = pipe.end
    if pipe.drawn and (end is None or pipe.start is None):
        raise OwnerEditError("unsupported_operation", f"The start or end point of {pipe.label} is not known.")
    if length is not None:
        before = length.metres
    elif end is not None and pipe.start is not None:
        before = math.dist(pipe.start, end)
    else:
        before = math.fsum(segment.metres for segment in segments)
    if before <= 0:
        raise OwnerEditError("unsupported_operation", f"{pipe.label} has no length to scale.")
    if elevation is not None and abs(elevation.metres) > length_m + _EPS:
        raise OwnerEditError(
            "unsupported_operation",
            f"{pipe.label} rises or falls {abs(elevation.metres):g} m, more than {length_m:g} m.",
        )

    ratio = length_m / before
    edits = [segment.edit(segment.metres * ratio) for segment in segments]
    last = segments[-1]
    rest = math.fsum(s.number for s in segments) * ratio - math.fsum(float(text) for _, _, text in edits[:-1])
    edits[-1] = (last.start, last.end, render_number(rest))
    if length is not None:
        edits.append(length.edit(length_m))
    if end is None or pipe.start is None:
        check_undrawn(path, index)
        return _LengthEdit(edits, before, None)
    x, y, z = ((b - a) * (ratio - 1) for a, b in zip(pipe.start, end))
    return _LengthEdit(edits, before, (x, y, z))


def pipe_length(path: OwnerFlowpath, index: int) -> float:
    """The length of one pipe in m, read the way the edit reads it."""
    return _length_edit(path, index, 10_000_000.0).before


def owner_pipe_lengths(document: genkey_text.Document) -> list[tuple[str, str, float]]:
    """(flowpath TAG, pipe LABEL, length in m) of every pipe `apply_owner_pipe_length` can change."""
    from .owner_line_move import LineMover

    found: list[tuple[str, str, float]] = []
    flowpaths = owner_flowpaths(document)
    mover = LineMover(document, flowpaths)
    for path, index in named_pipes(flowpaths):
        pipe = path.pipes[index]
        try:
            # The longest allowed length: no pipe rises more than that, so only a pipe the
            # edit cannot read or rewrite is refused here.
            probe = SetPipeLength(
                op="set_pipe_length", flowpath=path.component.tag, pipe=pipe.label, length_m=10_000_000.0
            )
            planned = _length_edit(path, index, probe.length_m)
            if planned.shift is not None:
                mover.check(path, index, planned.shift)
        except (OwnerEditError, ValidationError):
            continue
        found.append((path.component.tag, pipe.label, planned.before))
    return found


def apply_owner_pipe_length(text: str, operation: SetPipeLength) -> tuple[str, SemanticDiff]:
    from .owner_line_move import LineMover

    document = genkey_text.parse(text)
    flowpaths = owner_flowpaths(document)
    path = find_flowpath(flowpaths, operation.flowpath)
    index = path.index_of(operation.pipe)
    planned = _length_edit(path, index, operation.length_m)
    edits = planned.edits
    if planned.shift is not None:
        mover = LineMover(document, flowpaths)
        mover.check(path, index, planned.shift)
        edits = edits + mover.edits(path, index, planned.shift)
    return apply_edits(text, edits), SemanticDiff(
        f"flowpaths.{operation.flowpath}.pipes.{path.pipes[index].label}.length_m",
        planned.before, operation.length_m,
    )
