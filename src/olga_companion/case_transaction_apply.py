"""Pure ordered application of typed CaseSpec edit operations."""

from __future__ import annotations

import math

from dataclasses import dataclass
from typing_extensions import override
from .case_spec import CaseSpec
from .case_spec_types import AmbientThermal, FlowpathSpec, JunctionNode, Node, PipeSpec, SinkNode, SourceNode
from .case_spec_validation import JsonObject, JsonValue
from .case_transaction_models import (
    CONTROLLER_VALUE_FIELDS,
    EditOperation,
    RenameNode,
    SemanticDiff,
    SetBoundaryPressure,
    SetBoundaryTemperature,
    SetControllerValue,
    SetFluid,
    SetIntegration,
    SetOutputs,
    SetPipeGeometry,
    SetPipeElevation,
    SetPipeLength,
    SetPipeRoughness,
    SetPipeSections,
    SetSourceMassflow,
    SetThermal,
    SetThermalValue,
    SetTimeStep,
    SetValveOpening,
    THERMAL_VALUE_FIELDS,
    TIME_STEP_FIELDS,
)


@dataclass(frozen=True, slots=True)
class UnknownTargetError(RuntimeError):
    identity: str

    @override
    def __str__(self) -> str:
        return f"Edit target does not exist: {self.identity}"


class UnsupportedEditError(RuntimeError):
    """A typed edit that the target pipe or valve cannot take."""


def _replace_pipe(
    spec: CaseSpec, operation: SetPipeGeometry | SetPipeSections | SetPipeRoughness
) -> tuple[CaseSpec, PipeSpec]:
    replaced: PipeSpec | None = None
    flowpaths: list[FlowpathSpec] = []
    for flowpath in spec.flowpaths:
        if flowpath.label != operation.flowpath:
            flowpaths.append(flowpath)
            continue
        pipes: list[PipeSpec] = []
        for pipe in flowpath.pipes:
            if pipe.label != operation.pipe:
                pipes.append(pipe)
                continue
            match operation:
                case SetPipeGeometry(diameter_m=diameter, elevation_offset_m=offset):
                    points = pipe.centerline_m
                    if offset is not None and points is None:
                        raise UnsupportedEditError(
                            f"{operation.flowpath}/{operation.pipe} is a length/elevation pipe "
                            "with no coordinates to shift"
                        )
                    if offset is not None:
                        points = tuple((x, y + offset, z) for x, y, z in points)
                    updates: dict[str, JsonValue] = {"centerline_m": points}
                    if diameter is not None:
                        updates["diameter_m"] = diameter
                    replaced = pipe.model_copy(update=updates)
                case SetPipeSections(sections=sections):
                    # New even sections replace any graded lengths the pipe had.
                    replaced = pipe.model_copy(update={"sections": sections, "segment_lengths_m": None})
                case SetPipeRoughness(roughness_m=roughness):
                    replaced = pipe.model_copy(update={"roughness_m": roughness})
            pipes.append(replaced)
        flowpaths.append(flowpath.model_copy(update={"pipes": tuple(pipes)}))
    if replaced is None:
        raise UnknownTargetError(f"{operation.flowpath}/{operation.pipe}")
    return spec.model_copy(update={"flowpaths": tuple(flowpaths)}), replaced


def _set_pipe_length(spec: CaseSpec, operation: SetPipeLength) -> tuple[CaseSpec, SemanticDiff]:
    """Stretch one pipe along its own direction; the pipes after it move with its end point."""
    flowpaths: list[FlowpathSpec] = []
    before: float | None = None
    for flowpath in spec.flowpaths:
        if flowpath.label != operation.flowpath:
            flowpaths.append(flowpath)
            continue
        pipes: list[PipeSpec] = []
        shift: tuple[float, float, float] | None = None
        for pipe in flowpath.pipes:
            if shift is not None and pipe.centerline_m is not None:
                pipe = pipe.model_copy(update={"centerline_m": tuple(
                    (x + shift[0], y + shift[1], z + shift[2]) for x, y, z in pipe.centerline_m
                )})
            if pipe.label == operation.pipe:
                before = pipe.length
                ratio = operation.length_m / before
                updates: dict[str, JsonValue] = {}
                if pipe.segment_lengths_m is not None:
                    updates["segment_lengths_m"] = tuple(length * ratio for length in pipe.segment_lengths_m)
                if pipe.centerline_m is not None:
                    start, end = pipe.centerline_m
                    moved = tuple(a + (b - a) * ratio for a, b in zip(start, end))
                    shift = (moved[0] - end[0], moved[1] - end[1], moved[2] - end[2])
                    updates["centerline_m"] = (start, moved)
                else:
                    if abs(float(pipe.elevation_m or 0.0)) > operation.length_m:
                        raise UnsupportedEditError(
                            f"{operation.flowpath}/{operation.pipe} rises or falls more than "
                            f"{operation.length_m:g} m"
                        )
                    updates["length_m"] = operation.length_m
                pipe = pipe.model_copy(update=updates)
            pipes.append(pipe)
        flowpaths.append(flowpath.model_copy(update={"pipes": tuple(pipes)}))
    if before is None:
        raise UnknownTargetError(f"{operation.flowpath}/{operation.pipe}")
    return spec.model_copy(update={"flowpaths": tuple(flowpaths)}), SemanticDiff(
        f"flowpaths.{operation.flowpath}.pipes.{operation.pipe}.length_m", before, operation.length_m
    )


def _set_pipe_elevation(spec: CaseSpec, operation: SetPipeElevation) -> tuple[CaseSpec, SemanticDiff]:
    """Turn one pipe about its start in its vertical plane (y is up), keeping its length; the
    pipes after it move with its end point."""
    wanted = operation.elevation_m
    flowpaths: list[FlowpathSpec] = []
    before: float | None = None
    for flowpath in spec.flowpaths:
        if flowpath.label != operation.flowpath:
            flowpaths.append(flowpath)
            continue
        pipes: list[PipeSpec] = []
        shift: tuple[float, float, float] | None = None
        for pipe in flowpath.pipes:
            if shift is not None and pipe.centerline_m is not None:
                pipe = pipe.model_copy(update={"centerline_m": tuple(
                    (x + shift[0], y + shift[1], z + shift[2]) for x, y, z in pipe.centerline_m
                )})
            if pipe.label == operation.pipe:
                length = pipe.length
                if abs(wanted) > length + 1e-9:
                    raise UnsupportedEditError(
                        f"{operation.flowpath}/{operation.pipe}: a rise or fall of {abs(wanted):g} m is longer "
                        f"than the pipe ({length:g} m)"
                    )
                if pipe.centerline_m is None:
                    before = float(pipe.elevation_m or 0.0)
                    pipe = pipe.model_copy(update={"elevation_m": wanted})
                else:
                    start, end = pipe.centerline_m
                    before = end[1] - start[1]
                    across = math.hypot(end[0] - start[0], end[2] - start[2])
                    if abs(wanted - before) > 1e-9:
                        if across < 1e-9:
                            raise UnsupportedEditError(
                                f"{operation.flowpath}/{operation.pipe} is vertical, so it has no horizontal "
                                "direction to keep"
                            )
                        reach = math.sqrt(max(length * length - wanted * wanted, 0.0)) / across
                        moved = (start[0] + (end[0] - start[0]) * reach, start[1] + wanted,
                                 start[2] + (end[2] - start[2]) * reach)
                        shift = (moved[0] - end[0], moved[1] - end[1], moved[2] - end[2])
                        pipe = pipe.model_copy(update={"centerline_m": (start, moved)})
            pipes.append(pipe)
        flowpaths.append(flowpath.model_copy(update={"pipes": tuple(pipes)}))
    if before is None:
        raise UnknownTargetError(f"{operation.flowpath}/{operation.pipe}")
    return spec.model_copy(update={"flowpaths": tuple(flowpaths)}), SemanticDiff(
        f"flowpaths.{operation.flowpath}.pipes.{operation.pipe}.elevation_m", before, wanted
    )


def apply_operation(
    spec: CaseSpec, operation: EditOperation
) -> tuple[CaseSpec, SemanticDiff]:
    """Apply one typed operation without prematurely validating the whole graph."""
    match operation:
        case SetPipeLength():
            return _set_pipe_length(spec, operation)
        case SetPipeElevation():
            return _set_pipe_elevation(spec, operation)
        case SetIntegration(end_time_s=end_time):
            before = spec.integration.end_time_s
            updated = spec.model_copy(update={
                "integration": spec.integration.model_copy(update={"end_time_s": end_time})
            })
            return updated, SemanticDiff("integration.end_time_s", before, end_time)
        case SetTimeStep():
            changes = {name: value for name in TIME_STEP_FIELDS if (value := getattr(operation, name)) is not None}
            before_values = {name: getattr(spec.integration, name) for name in changes}
            updated = spec.model_copy(update={"integration": spec.integration.model_copy(update=changes)})
            if len(changes) == 1:
                (name, value), = changes.items()
                return updated, SemanticDiff(f"integration.{name}", before_values[name], value)
            return updated, SemanticDiff("integration.time_step", before_values, changes)
        case SetPipeGeometry(flowpath=flowpath, pipe=pipe):
            parent = next((item for item in spec.flowpaths if item.label == flowpath), None)
            previous = next((item for item in parent.pipes if item.label == pipe), None) if parent else None
            updated, replacement = _replace_pipe(spec, operation)
            geometry_before: JsonObject = {
                "diameter_m": previous.diameter_m,
                "centerline_m": previous.centerline_m,
            } if previous else {}
            after: JsonObject = {
                "diameter_m": replacement.diameter_m,
                "centerline_m": replacement.centerline_m,
            }
            return updated, SemanticDiff(
                f"flowpaths.{flowpath}.pipes.{pipe}.geometry", geometry_before, after
            )
        case SetPipeSections(flowpath=flowpath, pipe=pipe):
            parent = next((item for item in spec.flowpaths if item.label == flowpath), None)
            previous = next((item for item in parent.pipes if item.label == pipe), None) if parent else None
            updated, replacement = _replace_pipe(spec, operation)
            return updated, SemanticDiff(
                f"flowpaths.{flowpath}.pipes.{pipe}.sections",
                previous.sections if previous else None, replacement.sections,
            )
        case SetBoundaryPressure(node=label, pressure_pa=pressure):
            found = False
            nodes: list[Node] = []
            pressure_before: float | None = None
            for node in spec.nodes:
                if node.label != label:
                    nodes.append(node)
                    continue
                match node:
                    case SourceNode() | SinkNode():
                        pressure_before = node.pressure_pa
                        nodes.append(node.model_copy(update={"pressure_pa": pressure}))
                        found = True
                    case JunctionNode():
                        raise UnknownTargetError(f"boundary:{label}")
            if not found:
                raise UnknownTargetError(f"boundary:{label}")
            return spec.model_copy(update={"nodes": tuple(nodes)}), SemanticDiff(
                f"nodes.{label}.pressure_pa", pressure_before, pressure
            )
        case SetPipeRoughness(flowpath=flowpath, pipe=pipe):
            parent = next((item for item in spec.flowpaths if item.label == flowpath), None)
            previous = next((item for item in parent.pipes if item.label == pipe), None) if parent else None
            updated, replacement = _replace_pipe(spec, operation)
            return updated, SemanticDiff(
                f"flowpaths.{flowpath}.pipes.{pipe}.roughness_m",
                previous.roughness_m if previous else None, replacement.roughness_m,
            )
        case SetBoundaryTemperature(node=label, temperature_c=temperature):
            nodes_t: list[Node] = []
            temperature_before: float | None = None
            for node in spec.nodes:
                if node.label != label:
                    nodes_t.append(node)
                    continue
                match node:
                    case SourceNode() | SinkNode():
                        temperature_before = node.temperature_c
                        nodes_t.append(node.model_copy(update={"temperature_c": temperature}))
                    case JunctionNode():
                        raise UnknownTargetError(f"boundary:{label}")
            if temperature_before is None:
                raise UnknownTargetError(f"boundary:{label}")
            return spec.model_copy(update={"nodes": tuple(nodes_t)}), SemanticDiff(
                f"nodes.{label}.temperature_c", temperature_before, temperature
            )
        case SetThermalValue():
            thermal = spec.thermal
            if not isinstance(thermal, AmbientThermal):
                raise UnknownTargetError("thermal (the case is adiabatic)")
            changes = {name: value for name in THERMAL_VALUE_FIELDS if (value := getattr(operation, name)) is not None}
            material = thermal.wall.material
            before = {
                "ambient_temperature_c": thermal.ambient_temperature_c,
                "outer_heat_transfer_coefficient_w_m2k": thermal.outer_heat_transfer_coefficient_w_m2k,
                "wall_thickness_m": thermal.wall.thickness_m,
                "wall_conductivity_w_mk": material.conductivity_w_mk,
                "wall_heat_capacity_j_kgk": material.heat_capacity_j_kgk,
                "wall_density_kg_m3": material.density_kg_m3,
            }
            material = material.model_copy(update={
                key: changes[f"wall_{key}"] for key in ("conductivity_w_mk", "heat_capacity_j_kgk", "density_kg_m3")
                if f"wall_{key}" in changes
            })
            wall = thermal.wall.model_copy(update={
                "material": material,
                **({"thickness_m": changes["wall_thickness_m"]} if "wall_thickness_m" in changes else {}),
            })
            updated_thermal = thermal.model_copy(update={
                "wall": wall,
                **{key: changes[key] for key in ("ambient_temperature_c", "outer_heat_transfer_coefficient_w_m2k") if key in changes},
            })
            updated = spec.model_copy(update={"thermal": updated_thermal})
            if len(changes) == 1:
                (name, value), = changes.items()
                return updated, SemanticDiff(f"thermal.{name}", before[name], value)
            return updated, SemanticDiff("thermal.values", {name: before[name] for name in changes}, changes)
        case SetThermal(thermal=thermal):
            return spec.model_copy(update={"thermal": thermal}), SemanticDiff(
                "thermal",
                spec.thermal.model_dump(mode="json"),
                thermal.model_dump(mode="json"),
            )
        case SetFluid(fluid_label=fluid_label):
            return spec.model_copy(update={"fluid_label": fluid_label}), SemanticDiff(
                "fluid_label", spec.fluid_label, fluid_label
            )
        case SetOutputs(outputs=outputs):
            return spec.model_copy(update={"outputs": outputs}), SemanticDiff(
                "outputs", list(spec.outputs), list(outputs)
            )
        case SetSourceMassflow(label=label):
            found = False
            sources = []
            before: JsonObject = {}
            after: JsonObject = {}
            point_update: dict[str, float] = {"mass_flow_kg_s": operation.mass_flow_kg_s}
            if operation.temperature_c is not None:
                point_update["temperature_c"] = operation.temperature_c
            if operation.gas_fraction is not None:
                point_update["gas_fraction"] = operation.gas_fraction
            if operation.total_water_fraction is not None:
                point_update["total_water_fraction"] = operation.total_water_fraction
            for source in spec.massflow_sources:
                if source.label != label:
                    sources.append(source)
                    continue
                if source.series and operation.series is None:
                    raise UnsupportedEditError(
                        f"Source {label} has a flow series of {len(source.series)} times. Say series=\"set_all\" to "
                        "write this flow at every time, or series=\"replace\" for one constant flow."
                    )
                before = {
                    "mass_flow_kg_s": source.mass_flow_kg_s,
                    "temperature_c": source.temperature_c,
                    "gas_fraction": source.gas_fraction,
                    "total_water_fraction": source.total_water_fraction,
                }
                if source.series:
                    before["series"] = [
                        point.model_dump(mode="json") for point in source.series
                    ]
                if source.series and operation.series == "set_all":
                    series = tuple(
                        point.model_copy(update=point_update) for point in source.series
                    )
                    first = series[0]
                    updated_source = source.model_copy(update={
                        "series": series,
                        "time_s": first.time_s,
                        "mass_flow_kg_s": first.mass_flow_kg_s,
                        "temperature_c": first.temperature_c,
                        "gas_fraction": first.gas_fraction,
                        "total_water_fraction": first.total_water_fraction,
                    })
                else:
                    updated_source = source.model_copy(update={**point_update, "series": None})
                after = {
                    "mass_flow_kg_s": updated_source.mass_flow_kg_s,
                    "temperature_c": updated_source.temperature_c,
                    "gas_fraction": updated_source.gas_fraction,
                    "total_water_fraction": updated_source.total_water_fraction,
                }
                if source.series or updated_source.series:
                    after["series"] = [
                        point.model_dump(mode="json")
                        for point in (updated_source.series or ())
                    ]
                sources.append(updated_source)
                found = True
            if not found:
                raise UnknownTargetError(f"massflow:{label}")
            return spec.model_copy(update={"massflow_sources": tuple(sources)}), SemanticDiff(
                f"massflow_sources.{label}", before, after
            )
        case SetValveOpening(label=label, opening=opening):
            found_valve = False
            valves = []
            opening_before: float | JsonObject | None = None
            opening_after: float | JsonObject = opening
            for valve in spec.equipment:
                if valve.label != label:
                    valves.append(valve)
                    continue
                opening_before = valve.opening
                if valve.schedule:
                    # Show on the approval card that the schedule goes away.
                    opening_before = {
                        "opening": valve.opening,
                        "schedule": [point.model_dump(mode="json") for point in valve.schedule],
                    }
                    opening_after = {"opening": opening, "schedule": None}
                # A fixed opening replaces any schedule the valve had.
                valves.append(valve.model_copy(update={"opening": opening, "schedule": None}))
                found_valve = True
            if not found_valve:
                raise UnknownTargetError(f"valve:{label}")
            return spec.model_copy(update={"equipment": tuple(valves)}), SemanticDiff(
                f"equipment.{label}.opening", opening_before, opening_after
            )
        case SetControllerValue(label=label):
            loop = next((item for item in spec.controllers if item.label == label), None)
            if loop is None:
                raise UnknownTargetError(f"controller:{label}")
            changes = {name: value for name in CONTROLLER_VALUE_FIELDS if (value := getattr(operation, name)) is not None}
            controllers = tuple(item.model_copy(update=changes) if item is loop else item for item in spec.controllers)
            updated = spec.model_copy(update={"controllers": controllers})
            if len(changes) == 1:
                (name, value), = changes.items()
                return updated, SemanticDiff(f"controllers.{label}.{name}", getattr(loop, name), value)
            return updated, SemanticDiff(
                f"controllers.{label}.values", {name: getattr(loop, name) for name in changes}, changes
            )
        case RenameNode(node=label, new_label=new_label):
            if not any(node.label == label for node in spec.nodes):
                raise UnknownTargetError(f"node:{label}")
            topology_nodes = tuple(
                node.model_copy(update={"label": new_label}) if node.label == label else node
                for node in spec.nodes
            )
            flowpaths = tuple(
                flowpath.model_copy(update={
                    "from_node": new_label if flowpath.from_node == label else flowpath.from_node,
                    "to_node": new_label if flowpath.to_node == label else flowpath.to_node,
                })
                for flowpath in spec.flowpaths
            )
            return spec.model_copy(
                update={"nodes": topology_nodes, "flowpaths": flowpaths}
            ), SemanticDiff(
                f"nodes.{label}.label", label, new_label
            )
