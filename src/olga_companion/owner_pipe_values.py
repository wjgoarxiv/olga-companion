"""DIAMETER and ROUGHNESS of one pipe on an owner GENKEY: rewrite only that number, in its unit.

A pipe that does not write the key on its own PIPE statement (a default, or a WALL that sets it)
offers no row and refuses the edit, so the reviewed copy never gains a key the owner did not write.
"""

from __future__ import annotations

import math
import re

from .case_transaction_models import SemanticDiff, SetPipeGeometry, SetPipeRoughness
from .owner_pipe_length import (
    _NUMBER, _TO_M, OwnerEditError, _blocks, _flowpath, _label_of, _render, _Statement, _statements,
)

_KEYS = {"diameter_m": "DIAMETER", "roughness_m": "ROUGHNESS"}


def _value(text: str, statement: _Statement, key: str) -> tuple[float, str, int, int] | None:
    """(number, unit, start, end) of `key` on one PIPE statement, or None when it is not there once."""
    pattern = re.compile(
        rf"(?<![A-Za-z0-9_]){key}\s*=\s*(?P<number>{_NUMBER})(?:\s*(?P<unit>[A-Za-z]+)\b(?!\s*=))?", re.IGNORECASE
    )
    found = list(pattern.finditer(text, statement.start, statement.end))
    if len(found) != 1:
        return None
    unit = (found[0].group("unit") or "m").lower()
    number = float(found[0].group("number"))
    if unit not in _TO_M or not math.isfinite(number):
        return None
    return number, unit, found[0].start("number"), found[0].end("number")


def owner_pipe_values(text: str) -> list[tuple[str, str, str, float]]:
    """(flowpath TAG, pipe LABEL, field, value in m) of every DIAMETER and ROUGHNESS the edit can change."""
    found: list[tuple[str, str, str, float]] = []
    for block in _blocks(text, _statements(text)):
        tag = _label_of(text, block[0], "TAG")
        for statement in block:
            label = _label_of(text, statement, "LABEL") if statement.keyword == "PIPE" else None
            if not tag or not label:
                continue
            for field, key in _KEYS.items():
                value = _value(text, statement, key)
                if value is not None:
                    found.append((tag, label, field, value[0] * _TO_M[value[1]]))
    return found


def apply_owner_pipe_value(
    text: str, operation: SetPipeGeometry | SetPipeRoughness
) -> tuple[str, SemanticDiff]:
    if isinstance(operation, SetPipeGeometry):
        if operation.elevation_offset_m is not None or operation.diameter_m is None:
            raise OwnerEditError(
                "unsupported_operation", "On a hand-written case only a pipe's diameter can be changed here."
            )
        field, wanted = "diameter_m", operation.diameter_m
    else:
        field, wanted = "roughness_m", operation.roughness_m
    block = _flowpath(text, _blocks(text, _statements(text)), operation.flowpath)
    chosen = [
        s for s in block
        if s.keyword == "PIPE" and (_label_of(text, s, "LABEL") or "").casefold() == operation.pipe.casefold()
    ]
    if len(chosen) != 1:
        raise OwnerEditError("unknown_target", f"Edit target does not exist: {operation.flowpath}/{operation.pipe}")
    value = _value(text, chosen[0], _KEYS[field])
    if value is None:
        raise OwnerEditError(
            "unsupported_operation", f"{operation.pipe} does not write {_KEYS[field]} with a length unit."
        )
    number, unit, start, end = value
    label = _label_of(text, chosen[0], "LABEL") or operation.pipe
    revised = text[:start] + _render(wanted / _TO_M[unit]) + text[end:]
    return revised, SemanticDiff(
        f"flowpaths.{operation.flowpath}.pipes.{label}.{field}", number * _TO_M[unit], wanted
    )
