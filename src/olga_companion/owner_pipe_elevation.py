"""set_pipe_elevation on an owner GENKEY: how far one pipe rises or falls, its length kept.

A pipe written with LENGTH and ELEVATION gets only its ELEVATION number rewritten. A pipe drawn
by end coordinates turns about its start point in its own vertical plane (Y is up), keeping its
length and horizontal direction; every later pipe of the flowpath, the outlet node when it sat
on the line end, and the flowpaths that start there move by the same offset. Units stay as written.
"""

from __future__ import annotations

import math

from pydantic import ValidationError

from . import genkey_text
from .case_transaction_models import SemanticDiff, SetPipeElevation
from .owner_line_move import LineMover
from .owner_pipe_length import (
    _EPS, Edit, OwnerEditError, OwnerFlowpath, OwnerPipe, Point, apply_edits, check_undrawn,
    find_flowpath, named_pipes, owner_flowpaths, read_length, read_lengths,
)


def pipe_rise(pipe: OwnerPipe) -> tuple[float, float]:
    """(rise in m, length in m) of one pipe, or OwnerEditError when the edit cannot read it."""
    written = {value.key for value in pipe.statement.values}
    elevation = read_length(pipe.statement, "ELEVATION")
    if not pipe.clear or ("ELEVATION" in written and elevation is None):
        raise OwnerEditError("unsupported_operation", f"The rise of {pipe.label} cannot be read exactly.")
    if pipe.drawn:
        if pipe.end is None or pipe.start is None:
            raise OwnerEditError("unsupported_operation", f"The start or end point of {pipe.label} is not known.")
        return pipe.end[1] - pipe.start[1], math.dist(pipe.start, pipe.end)
    if elevation is None:
        raise OwnerEditError("unsupported_operation", f"{pipe.label} writes neither ELEVATION nor end coordinates.")
    lengths = read_lengths(pipe.statement, "LENGTH" if "LENGTH" in written else "LSEGMENT")
    if not lengths:
        raise OwnerEditError(
            "unsupported_operation", f"{pipe.label} has no LENGTH or LSEGMENT to read its length from."
        )
    return elevation.metres, math.fsum(length.metres for length in lengths)


def _elevation_edit(
    mover: LineMover, path: OwnerFlowpath, index: int, wanted: float, length: float
) -> tuple[list[Edit], Point | None]:
    """The edit on the pipe's own ELEVATION and how far its end point moves."""
    pipe = path.pipes[index]
    elevation = read_length(pipe.statement, "ELEVATION")
    edits = [elevation.edit(wanted)] if elevation is not None else []
    start, end = pipe.start, pipe.end
    if not pipe.drawn or start is None or end is None:
        check_undrawn(path, index)
        return edits, None
    across = math.hypot(end[0] - start[0], end[2] - start[2])
    if across < _EPS:
        raise OwnerEditError(
            "unsupported_operation", f"{pipe.label} is vertical, so it has no horizontal direction to keep."
        )
    reach = math.sqrt(max(length * length - wanted * wanted, 0.0)) / across
    shift = (
        start[0] + (end[0] - start[0]) * reach - end[0],
        start[1] + wanted - end[1],
        start[2] + (end[2] - start[2]) * reach - end[2],
    )
    mover.check(path, index, shift)
    return edits, shift


def owner_pipe_elevations(document: genkey_text.Document) -> list[tuple[str, str, float]]:
    """(flowpath TAG, pipe LABEL, rise in m) of every pipe `apply_owner_pipe_elevation` can change."""
    found: list[tuple[str, str, float]] = []
    flowpaths = owner_flowpaths(document)
    mover = LineMover(document, flowpaths)
    for path, index in named_pipes(flowpaths):
        pipe, tag = path.pipes[index], path.component.tag
        try:
            rise, length = pipe_rise(pipe)
            # Any other rise the pipe allows: only a pipe the edit cannot turn is refused here.
            probe = SetPipeElevation(
                op="set_pipe_elevation", flowpath=tag, pipe=pipe.label, elevation_m=rise / 2 if rise else length / 2
            )
            _elevation_edit(mover, path, index, probe.elevation_m, length)
        except (OwnerEditError, ValidationError):
            continue
        found.append((tag, pipe.label, rise))
    return found


def apply_owner_pipe_elevation(text: str, operation: SetPipeElevation) -> tuple[str, SemanticDiff]:
    document = genkey_text.parse(text)
    flowpaths = owner_flowpaths(document)
    path = find_flowpath(flowpaths, operation.flowpath)
    index = path.index_of(operation.pipe)
    name = path.pipes[index].label
    before, length = pipe_rise(path.pipes[index])
    wanted = operation.elevation_m
    diff = SemanticDiff(f"flowpaths.{operation.flowpath}.pipes.{name}.elevation_m", before, wanted)
    if abs(wanted) > length + _EPS:
        raise OwnerEditError(
            "unsupported_operation", f"A rise or fall of {abs(wanted):g} m is longer than {name} ({length:g} m)."
        )
    if math.isclose(wanted, before, rel_tol=0.0, abs_tol=_EPS):
        return text, diff
    mover = LineMover(document, flowpaths)
    edits, shift = _elevation_edit(mover, path, index, wanted, length)
    if shift is not None:
        edits = edits + mover.edits(path, index, shift)
    return apply_edits(text, edits), diff
