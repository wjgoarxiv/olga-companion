"""DIAMETER and ROUGHNESS of one pipe on an owner GENKEY: rewrite only that number, in its unit.

A pipe that does not write the key on its own PIPE statement (a default, or a WALL that sets it)
offers no row and refuses the edit, so the reviewed copy never gains a key the owner did not write.
"""

from __future__ import annotations

from pydantic import ValidationError

from . import genkey_text
from .case_transaction_models import SemanticDiff, SetPipeGeometry, SetPipeRoughness
from .owner_pipe_length import (
    OwnerEditError, apply_edits, find_flowpath, named_pipes, owner_flowpaths, read_length,
)

_KEYS = {"diameter_m": "DIAMETER", "roughness_m": "ROUGHNESS"}


def owner_pipe_values(document: genkey_text.Document) -> list[tuple[str, str, str, float]]:
    """(flowpath TAG, pipe LABEL, field, value in m) of every DIAMETER and ROUGHNESS the edit can change."""
    found: list[tuple[str, str, str, float]] = []
    for path, index in named_pipes(owner_flowpaths(document)):
        pipe, tag = path.pipes[index], path.component.tag
        try:
            SetPipeRoughness(op="set_pipe_roughness", flowpath=tag, pipe=pipe.label, roughness_m=0.0)
        except ValidationError:
            continue
        for field, key in _KEYS.items():
            value = read_length(pipe.statement, key)
            if value is not None:
                found.append((tag, pipe.label, field, value.metres))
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
    path = find_flowpath(owner_flowpaths(genkey_text.parse(text)), operation.flowpath)
    pipe = path.pipes[path.index_of(operation.pipe)]
    value = read_length(pipe.statement, _KEYS[field])
    if value is None:
        raise OwnerEditError(
            "unsupported_operation", f"{operation.pipe} does not write {_KEYS[field]} with a length unit."
        )
    return apply_edits(text, [value.edit(wanted)]), SemanticDiff(
        f"flowpaths.{operation.flowpath}.pipes.{pipe.label}.{field}", value.metres, wanted
    )
