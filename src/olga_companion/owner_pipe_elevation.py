"""set_pipe_elevation on an owner GENKEY: how far one pipe rises or falls, its length kept.

A pipe written with LENGTH and ELEVATION gets only its ELEVATION number rewritten. A pipe drawn
by end coordinates turns about its start point in its own vertical plane (Y is up), keeping its
length and horizontal direction; every later pipe of the flowpath, and the outlet node when it
sat on the line end, move by the same offset. Units stay as written.
"""

from __future__ import annotations

import math

from .case_transaction_models import SemanticDiff, SetPipeElevation
from .owner_pipe_length import (
    _LIST, _TO_M, OwnerEditError, _blocks, _flowpath, _label_of, _outlet_node_edits, _pipe_start, _point,
    _render, _scalars, _Statement, _statements, _unit,
)

_EPS = 1e-9


def _chosen(text: str, block: list[_Statement], operation: SetPipeElevation) -> _Statement:
    chosen = [
        s for s in block
        if s.keyword == "PIPE" and (_label_of(text, s, "LABEL") or "").casefold() == operation.pipe.casefold()
    ]
    if len(chosen) != 1:
        raise OwnerEditError("unknown_target", f"Edit target does not exist: {operation.flowpath}/{operation.pipe}")
    return chosen[0]


def _length_of(text: str, pipe: _Statement, name: str) -> float:
    values = _scalars(text, pipe)
    if "LENGTH" in values:
        return values["LENGTH"].metres
    segments = _LIST.search(text, pipe.start, pipe.end)
    if segments is None:
        raise OwnerEditError("unsupported_operation", f"{name} has no LENGTH or LSEGMENT to read its length from.")
    numbers = [float(n) for n in segments.group("numbers").replace(",", " ").split()]
    return math.fsum(numbers) * _TO_M[_unit(segments.group("unit"))]


def _rise(text: str, block: list[_Statement], pipe: _Statement, name: str) -> tuple[float, float]:
    """(rise in m, length in m) of one pipe, or OwnerEditError when the edit cannot read it."""
    values = _scalars(text, pipe)
    end = _point(values, "END")
    if end is not None:
        start = _pipe_start(text, block, pipe)
        if start is None:
            raise OwnerEditError("unsupported_operation", f"The start point of {name} is not known.")
        return end[1] - start[1], math.dist(start, end)
    if "ELEVATION" in values:
        return values["ELEVATION"].metres, _length_of(text, pipe, name)
    raise OwnerEditError("unsupported_operation", f"{name} writes neither ELEVATION nor end coordinates.")


def owner_pipe_elevations(text: str) -> list[tuple[str, str, float]]:
    """(flowpath TAG, pipe LABEL, rise in m) of every pipe `apply_owner_pipe_elevation` can change."""
    found: list[tuple[str, str, float]] = []
    for block in _blocks(text, _statements(text)):
        tag = _label_of(text, block[0], "TAG")
        for statement in block:
            label = _label_of(text, statement, "LABEL") if statement.keyword == "PIPE" else None
            if not tag or not label:
                continue
            try:
                rise, _ = _rise(text, block, statement, label)
            except OwnerEditError:
                continue
            found.append((tag, label, rise))
    return found


def apply_owner_pipe_elevation(text: str, operation: SetPipeElevation) -> tuple[str, SemanticDiff]:
    statements = _statements(text)
    block = _flowpath(text, _blocks(text, statements), operation.flowpath)
    pipe = _chosen(text, block, operation)
    name = _label_of(text, pipe, "LABEL") or operation.pipe
    before, length = _rise(text, block, pipe, name)
    wanted = operation.elevation_m
    diff = SemanticDiff(f"flowpaths.{operation.flowpath}.pipes.{name}.elevation_m", before, wanted)
    if abs(wanted) > length + _EPS:
        raise OwnerEditError(
            "unsupported_operation", f"A rise or fall of {abs(wanted):g} m is longer than {name} ({length:g} m)."
        )
    if math.isclose(wanted, before, rel_tol=0.0, abs_tol=_EPS):
        return text, diff

    values = _scalars(text, pipe)
    end = _point(values, "END")
    later = [s for s in block if s.keyword == "PIPE" and s.start > pipe.start]
    edits: list[tuple[int, int, str]] = []
    if "ELEVATION" in values:
        elevation = values["ELEVATION"]
        edits.append((elevation.start, elevation.end, _render(wanted / _TO_M[elevation.unit])))
    shift: tuple[float, ...] | None = None
    if end is not None:
        start = _pipe_start(text, block, pipe)
        assert start is not None
        across = math.hypot(end[0] - start[0], end[2] - start[2])
        if across < _EPS:
            raise OwnerEditError(
                "unsupported_operation", f"{name} is vertical, so it has no horizontal direction to keep."
            )
        reach = math.sqrt(max(length * length - wanted * wanted, 0.0)) / across
        moved = (start[0] + (end[0] - start[0]) * reach, start[1] + wanted, start[2] + (end[2] - start[2]) * reach)
        shift = tuple(m - e for m, e in zip(moved, end))
        for statement in [pipe, *later]:
            coords = _scalars(text, statement)
            for axis, delta in zip("XYZ", shift):
                value = coords.get(f"{axis}END")
                if value is not None and abs(delta) > _EPS:
                    edits.append((value.start, value.end, _render(value.number + delta / _TO_M[value.unit])))
                elif value is None and abs(delta) > _EPS and statement is pipe:
                    raise OwnerEditError("unsupported_operation", f"{name} has no {axis}END to move.")
    elif any(_point(_scalars(text, s), "END") is not None for s in later):
        raise OwnerEditError("unsupported_operation", f"Later pipes are drawn by coordinates but {name} is not.")

    revised = text
    for begin, finish, replacement in sorted(edits + _outlet_node_edits(text, statements, block, shift), reverse=True):
        revised = revised[:begin] + replacement + revised[finish:]
    return revised, diff
