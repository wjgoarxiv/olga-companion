from __future__ import annotations

from collections import Counter
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path

from . import genkey_edit, genkey_text
from .genkey_static import OlgaInputError, require_genkey_path


@dataclass(frozen=True, slots=True)
class SweepParameter:
    path: str
    keyword: str
    key: str
    # The value with its unit, as the case writes it.
    current: str = ""


def sweep_parameter_catalog(path: Path) -> tuple[tuple[SweepParameter, ...], tuple[str, ...]]:
    """One read of the case: the sweepable paths, and the paths that appear more than once
    (a sweep cannot tell which of those to change)."""
    source = require_genkey_path(str(path))
    try:
        text, _ = genkey_text.decode(source.read_bytes())
    except genkey_text.GenkeyTextError as exc:
        raise OlgaInputError(str(exc)) from exc
    candidates = tuple(_parameter_paths(text))
    counts = Counter(parameter.path for parameter in candidates)
    unique = tuple(parameter for parameter in candidates if counts[parameter.path] == 1)
    return unique, tuple(sorted(name for name, count in counts.items() if count > 1))


def discover_sweep_parameters(path: Path) -> tuple[SweepParameter, ...]:
    """Return unambiguous sweepable parameter paths found in a GENKEY case."""
    return sweep_parameter_catalog(path)[0]


def ambiguous_sweep_parameters(path: Path) -> tuple[str, ...]:
    """Paths that appear more than once, so a sweep cannot tell which one to change."""
    return sweep_parameter_catalog(path)[1]


def _parameter_paths(text: str) -> Iterator[SweepParameter]:
    for statement in genkey_text.parse(text).statements:
        for value in statement.values:
            # A bracketed list such as THICKNESS=(0.0127) m is not offered: a sweep value is one number.
            if value.kind not in ("list", "words"):
                yield SweepParameter(
                    f"{statement.keyword}.{value.key}", statement.keyword, value.key,
                    genkey_edit.written_value(text, value),
                )
