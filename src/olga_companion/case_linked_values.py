"""Values of an app-made case that depend on the edited one: keep them, move them along or refuse.

Also `same_as_written`, which compares two specs by what the compiler writes for them, so a value the
file states and the same value the compiler derives count as one.
"""

from __future__ import annotations

import math
from typing import Any

from .case_compiler import _number, derived_output_intervals
from .case_spec import CaseSpec
from .case_spec_types import DEFAULT_DTSTART_S, DEFAULT_MINDT_S, PipeSpec
from .case_transaction_apply import UnsupportedEditError
from .case_transaction_models import SemanticDiff, SetPipeSections

_INTERVALS = ("trend_interval_s", "profile_interval_s", "output_interval_s")


def with_written_intervals(spec: CaseSpec) -> CaseSpec:
    """State the output intervals the file already writes, so a new end time does not move them."""
    written = dict(zip(_INTERVALS, derived_output_intervals(spec.integration.end_time_s)))
    missing = {name: value for name, value in written.items() if getattr(spec.integration, name) is None}
    return spec.model_copy(update={"integration": spec.integration.model_copy(update=missing)})


def _boundary(position: float, sections: int) -> int:
    """The SECTIONBOUNDARY the compiler writes for a valve at this share of the pipe."""
    return min(sections, max(1, int(position * sections)))


def _section_edges(pipe: PipeSpec) -> list[float]:
    """Where each section ends, as a share of the pipe length; starts with 0."""
    if pipe.segment_lengths_m is None:
        return [index / pipe.sections for index in range(pipe.sections + 1)]
    total = math.fsum(pipe.segment_lengths_m)
    return [math.fsum(pipe.segment_lengths_m[:index]) / total for index in range(pipe.sections + 1)]


def carry_positions(
    before: CaseSpec, after: CaseSpec, operation: SetPipeSections
) -> tuple[CaseSpec, tuple[SemanticDiff, ...]]:
    """Keep what sits in a section of the re-meshed pipe where it was.

    A mass source must find a section centred at the same place, or the edit is refused. Observation
    points and controller measurements move to the section that now holds their old place, valves to
    the nearest section edge; each move is returned as a change of its own.
    """
    path = next(path for path in before.flowpaths if path.label == operation.flowpath)
    pipe = next(pipe for pipe in path.pipes if pipe.label == operation.pipe)
    old, new = pipe.sections, operation.sections
    if old == new and pipe.segment_lengths_m is None:
        return after, ()
    edges = _section_edges(pipe)
    changes: list[SemanticDiff] = []

    def centre(section: int) -> float:
        return (edges[section - 1] + edges[section]) / 2

    def holding(section: int) -> int:
        """The new section at the old one's centre; the first and last stay first and last."""
        if section == old:
            return new
        return 1 if section == 1 else min(new, max(1, math.ceil(centre(section) * new - 1e-9)))

    def moved(path_name: str, section: int, wanted: int) -> int:
        if wanted != section:
            changes.append(SemanticDiff(path_name, section, wanted))
        return wanted

    sources = []
    for source in after.massflow_sources:
        if (source.flowpath, source.pipe) == (operation.flowpath, operation.pipe):
            exact = centre(source.section) * new + 0.5
            if abs(exact - round(exact)) > 1e-6:
                raise UnsupportedEditError(
                    f"Source {source.label} sits {_number(centre(source.section) * pipe.length)} m along "
                    f"{pipe.label} (section {source.section} of {old}); no section of {new} is centred there, "
                    f"so it would move. {old * 3} sections keep its place."
                )
            source = source.model_copy(update={
                "section": moved(f"massflow_sources.{source.label}.section", source.section, round(exact)),
            })
        sources.append(source)

    points = []
    for point in after.trend_positions or ():
        if point.pipe == operation.pipe:
            point = point.model_copy(update={
                "section": moved(f"trend_positions.{point.label}.section", point.section, holding(point.section)),
            })
        points.append(point)

    loops = []
    for loop in after.controllers:
        measure = loop.measure
        if (measure.flowpath, measure.pipe) == (operation.flowpath, operation.pipe):
            section = moved(f"controllers.{loop.label}.measure.section", measure.section, holding(measure.section))
            loop = loop.model_copy(update={"measure": measure.model_copy(update={"section": section})})
        loops.append(loop)

    valves = []
    for valve in after.equipment:
        if (valve.flowpath, valve.pipe) == (operation.flowpath, operation.pipe):
            edge = _boundary(valve.position, old)
            wanted = new if edge == old else min(new, max(1, round(edges[edge] * new)))
            moved(f"equipment.{valve.label}.section_boundary", edge, wanted)
            if _boundary(valve.position, new) != wanted:
                valve = valve.model_copy(update={"position": 1.0 if wanted == new else (wanted + 0.5) / new})
        valves.append(valve)

    updates: dict[str, Any] = {
        "massflow_sources": tuple(sources), "controllers": tuple(loops), "equipment": tuple(valves),
    }
    if after.trend_positions:
        updates["trend_positions"] = tuple(points)
    return after.model_copy(update=updates), tuple(changes)


def _as_written(spec: CaseSpec) -> Any:
    raw = with_written_intervals(spec).model_dump(mode="json", by_alias=True)
    for name, default in (("min_dt_s", DEFAULT_MINDT_S), ("dt_start_s", DEFAULT_DTSTART_S)):
        if raw["integration"].get(name) is None:
            raw["integration"][name] = default
    raw["outputs"] = sorted(raw["outputs"])
    sections = {
        (path["label"], pipe["label"]): pipe["sections"] for path in raw["flowpaths"] for pipe in path["pipes"]
    }
    for valve in raw.get("equipment") or ():
        valve["position"] = _boundary(valve["position"], sections[valve["flowpath"], valve["pipe"]])

    def plain(value: Any) -> Any:
        if isinstance(value, dict):
            return {key: plain(item) for key, item in value.items() if item not in (None, [], {})}
        if isinstance(value, list):
            return [plain(item) for item in value]
        return _number(value) if isinstance(value, (int, float)) and not isinstance(value, bool) else value

    return plain(raw)


def same_as_written(one: CaseSpec, other: CaseSpec) -> bool:
    return _as_written(one) == _as_written(other)
