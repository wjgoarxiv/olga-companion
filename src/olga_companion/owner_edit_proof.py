"""Check one owner edit against what was asked, from the two texts alone.

The edit code is not trusted here: the copy is read again, every changed value must be one the
operation may change, and the value that was asked for must read back as asked.
"""

from __future__ import annotations

import math

from . import genkey_text
from .case_changes import ChangeProofError, StatementChange, statement_changes
from .case_transaction_models import (
    SetCaseValue, SetIntegration, SetPipeElevation, SetPipeGeometry, SetPipeLength, SetPipeRoughness,
)
from .owner_case_values import find_case_value, holds_case_value
from .owner_end_time import owner_end_time
from .owner_pipe_elevation import pipe_rise
from .owner_pipe_length import OwnerEditError, OwnerPipe, find_flowpath, owner_flowpaths, pipe_length, read_length

_PipeOperation = SetPipeGeometry | SetPipeRoughness | SetPipeLength | SetPipeElevation
OwnerOperation = SetCaseValue | SetIntegration | _PipeOperation

_CODE = "unproven_change"
_ENDS = frozenset({"XEND", "YEND", "ZEND"})
_STARTS = frozenset({"XSTART", "YSTART", "ZSTART"})


def _read_back(text: str, operation: SetIntegration | _PipeOperation) -> tuple[float | None, float]:
    """(the value the copy now holds, the value that was asked), in the operation's unit."""
    document = genkey_text.parse(text)
    if isinstance(operation, SetIntegration):
        return owner_end_time(document), operation.end_time_s
    path = find_flowpath(owner_flowpaths(document), operation.flowpath)
    index = path.index_of(operation.pipe)
    pipe = path.pipes[index]
    if isinstance(operation, SetPipeLength):
        return pipe_length(path, index), operation.length_m
    if isinstance(operation, SetPipeElevation):
        return pipe_rise(pipe)[0], operation.elevation_m
    if isinstance(operation, SetPipeRoughness):
        key, wanted = "ROUGHNESS", operation.roughness_m
    else:
        assert operation.diameter_m is not None
        key, wanted = "DIAMETER", operation.diameter_m
    found = read_length(pipe.statement, key)
    return (found.metres if found is not None else None), wanted


def _may_change(before: str, operation: OwnerOperation, found: StatementChange) -> bool:
    statement, key = found.statement, found.change.key
    if isinstance(operation, SetIntegration):
        return statement.keyword == "INTEGRATION" and key == "ENDTIME"
    if isinstance(operation, SetCaseValue):
        named, value, _ = find_case_value(before, genkey_text.parse(before), operation)
        return statement.start == named.start and key == value.key
    chosen = _edited_pipe(before, operation).statement.start
    if isinstance(operation, (SetPipeGeometry, SetPipeRoughness)):
        wanted = "DIAMETER" if isinstance(operation, SetPipeGeometry) else "ROUGHNESS"
        return statement.start == chosen and key == wanted
    if statement.start == chosen:
        own = {"LSEGMENT", "LENGTH"} if isinstance(operation, SetPipeLength) else {"ELEVATION"}
        return key in own | _ENDS
    owner = statement.component
    if statement.keyword == "PARAMETERS":
        return owner is not None and owner.type != "FLOWPATH" and key in {"X", "Y", "Z"}
    return key in {"PIPE": _ENDS, "GEOMETRY": _STARTS}.get(statement.keyword, frozenset())


def _edited_pipe(text: str, operation: SetPipeGeometry | SetPipeRoughness | SetPipeLength | SetPipeElevation) -> OwnerPipe:
    path = find_flowpath(owner_flowpaths(genkey_text.parse(text)), operation.flowpath)
    return path.pipes[path.index_of(operation.pipe)]


def _check_same_move(
    before: str, after: str, operation: SetPipeLength | SetPipeElevation, changes: list[StatementChange]
) -> None:
    """Everything that moved with the pipe's end point moved exactly as far as that point."""
    old, new = _edited_pipe(before, operation), _edited_pipe(after, operation)
    if old.end is None or new.end is None:
        return
    shift = dict(zip("XYZ", (b - a for a, b in zip(old.end, new.end))))
    written = genkey_text.parse(after).statements
    for found in changes:
        key = found.change.key
        if found.statement.start == old.statement.start or key[:1] not in shift:
            continue
        a, b = read_length(found.statement, key), read_length(written[found.index], key)
        if a is None or b is None or abs(b.metres - a.metres - shift[key[0]]) > 1e-6:
            raise OwnerEditError(_CODE, f"{found.change.path} would not move with the end of the edited pipe.")
    lines = [find_flowpath(owner_flowpaths(genkey_text.parse(text)), operation.flowpath) for text in (before, after)]
    first = lines[0].index_of(operation.pipe)
    for a, b in zip(lines[0].pipes[first:], lines[1].pipes[first:]):
        ends = (a.end, b.end)
        if ends[0] is None or ends[1] is None:
            continue
        if any(abs(y - x - moved) > 1e-6 for x, y, moved in zip(ends[0], ends[1], shift.values())):
            raise OwnerEditError(_CODE, f"{a.label} would not move with the end of the edited pipe.")


def prove_owner_edit(before: str, after: str, operation: OwnerOperation) -> None:
    """Raise OwnerEditError unless the copy changed as asked and in nothing else."""
    try:
        changes = statement_changes(before, after)
    except ChangeProofError as exc:
        raise OwnerEditError(_CODE, str(exc)) from exc
    extra = [found.change for found in changes if not _may_change(before, operation, found)]
    if extra:
        raise OwnerEditError(
            _CODE, f"The edit would also change {extra[0].path} from {extra[0].before} to {extra[0].after}."
        )
    if isinstance(operation, (SetPipeLength, SetPipeElevation)):
        _check_same_move(before, after, operation, changes)
    if isinstance(operation, SetCaseValue):
        if not holds_case_value(after, operation):
            raise OwnerEditError(_CODE, f"The edited copy does not read {operation.value} for {operation.key}.")
        return
    found, wanted = _read_back(after, operation)
    if found is None or not math.isclose(found, wanted, rel_tol=1e-9, abs_tol=1e-9):
        raise OwnerEditError(_CODE, f"The edited copy reads {found} where {wanted} was asked.")
