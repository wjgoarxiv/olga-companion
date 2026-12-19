"""Closed tool-input contracts for atomic case edit and publish operations."""

from __future__ import annotations

from typing import Any, Final

from ..case_spec_dispatch_schema import inline_thermal_schema
from ..case_spec_types import OUTPUT_NAMES
from ..case_transaction_models import CONTROLLER_VALUE_FIELDS, THERMAL_VALUE_FIELDS, TIME_STEP_FIELDS
from .case_tool_schemas import CASE_SPEC_INLINE_SCHEMA
from .pipe_table_schemas import DRAFT_ID


def _object(properties: dict[str, Any], required: list[str]) -> dict[str, Any]:
    return {
        "type": "object",
        "additionalProperties": False,
        "properties": properties,
        "required": required,
    }


_TOKEN: Final = {
    "type": "string",
    "minLength": 1,
    "maxLength": 64,
    "pattern": r"^[A-Za-z][A-Za-z0-9_]*$",
}
# The name of a flowpath or pipe as an existing file writes it, such as Pipe-14 or RISER BASE.
_NAME: Final = {"type": "string", "minLength": 1, "maxLength": 128, "pattern": r'^[^"\x00-\x1f\x7f]+$'}
_HASH: Final = {"type": "string", "pattern": "^[0-9a-f]{64}$"}
_PATH: Final = {"type": "string", "minLength": 1, "maxLength": 4096}
DESTINATION_RULE: Final = (
    "destination_rel is relative to the workspace root. "
    "To save beside the active case, use the active case's workspace-relative folder "
    "plus the new file name. Use only the file name when the active case sits directly in the root."
)
_DESTINATION: Final = {**_PATH, "description": DESTINATION_RULE}
_DRAFT: Final = {
    **DRAFT_ID,
    "description": "Plans a new case from a pipe_table_import draft; never rebuild its spec by hand.",
}
_OPERATION: Final = _object(
    {
        "op": {
            "type": "string",
            "enum": [
                "set_integration",
                "set_time_step",
                "set_thermal_value",
                "set_pipe_geometry",
                "set_pipe_sections",
                "set_pipe_length",
                "set_pipe_elevation",
                "set_boundary_pressure",
                "set_boundary_temperature",
                "set_pipe_roughness",
                "set_thermal",
                "set_fluid",
                "set_outputs",
                "rename_node",
                "set_source_massflow",
                "set_valve_opening",
                "set_controller_value",
                "set_case_value",
            ],
        },
        "end_time_s": {"type": "number", "minimum": 1e-12, "maximum": 31_536_000},
        **{name: {"type": "number", "minimum": 1e-12, "maximum": 31_536_000} for name in TIME_STEP_FIELDS},
        "ambient_temperature_c": {"type": "number", "minimum": -273.15, "maximum": 1500},
        "outer_heat_transfer_coefficient_w_m2k": {"type": "number", "minimum": 1e-12, "maximum": 100_000},
        "wall_thickness_m": {"type": "number", "minimum": 1e-12, "maximum": 1},
        "wall_conductivity_w_mk": {"type": "number", "minimum": 1e-12, "maximum": 1000},
        "wall_heat_capacity_j_kgk": {"type": "number", "minimum": 1e-12, "maximum": 100_000},
        "wall_density_kg_m3": {"type": "number", "minimum": 1e-12, "maximum": 30_000},
        "flowpath": _NAME,
        "pipe": _NAME,
        "diameter_m": {"type": "number", "minimum": 1e-12, "maximum": 10},
        "elevation_offset_m": {"type": "number", "minimum": -10_000_000, "maximum": 10_000_000},
        "sections": {"type": "integer", "minimum": 1, "maximum": 5000},
        "length_m": {"type": "number", "exclusiveMinimum": 0, "maximum": 10_000_000},
        "elevation_m": {"type": "number", "minimum": -10_000_000, "maximum": 10_000_000},
        "node": _TOKEN,
        "pressure_pa": {"type": "number", "minimum": 1e-12, "maximum": 1_000_000_000},
        "temperature_c": {"type": "number", "minimum": -273.15, "maximum": 1_500},
        "roughness_m": {"type": "number", "minimum": 0, "maximum": 0.1},
        "thermal": inline_thermal_schema(),
        "fluid_label": {
            "type": "string",
            "minLength": 1,
            "maxLength": 66,
            "pattern": r"^\s*[A-Za-z0-9_][A-Za-z0-9_.-]{0,63}\s*$",
        },
        "outputs": {
            "type": "array",
            "items": {
                "type": "string",
                "enum": [*OUTPUT_NAMES, *(name.lower() for name in OUTPUT_NAMES)],
            },
            "minItems": 1,
            "maxItems": len(OUTPUT_NAMES),
            "uniqueItems": True,
        },
        "new_label": _TOKEN,
        "label": _TOKEN,
        "mass_flow_kg_s": {"type": "number", "minimum": 0, "maximum": 1_000_000},
        "gas_fraction": {"type": "number", "minimum": 0, "maximum": 1},
        "total_water_fraction": {"type": "number", "minimum": 0, "maximum": 1},
        "series": {
            "type": "string",
            "enum": ["set_all", "replace"],
            "description": "Only for a source with a flow time series, and only as the user said: set_all writes "
            "the flow at every time, replace drops the series for one constant flow.",
        },
        "opening": {"type": "number", "minimum": 0, "maximum": 1},
        "setpoint": {"type": "number", "minimum": -1e9, "maximum": 1e9},
        "gain": {"type": "number", "minimum": -1e6, "maximum": 1e6},
        "integral_s": {"type": "number", "minimum": 1e-9, "maximum": 1e10},
        "derivative_s": {"type": "number", "minimum": 0, "maximum": 1e10},
        "component": {**_NAME, "description": "TAG of the flowpath or node the statement is in."},
        "keyword": _TOKEN,
        "name": {**_NAME, "description": "LABEL of the statement."},
        "key": _TOKEN,
        "value": {"type": "number"},
        "unit": {"type": "string", "maxLength": 16},
    },
    ["op"],
)
_OP_FIELDS: Final = {
    "set_integration": ["end_time_s"],
    "set_time_step": list(TIME_STEP_FIELDS),
    "set_thermal_value": list(THERMAL_VALUE_FIELDS),
    "set_pipe_geometry": ["flowpath", "pipe", "diameter_m", "elevation_offset_m"],
    "set_pipe_sections": ["flowpath", "pipe", "sections"],
    "set_pipe_length": ["flowpath", "pipe", "length_m"],
    "set_pipe_elevation": ["flowpath", "pipe", "elevation_m"],
    "set_boundary_pressure": ["node", "pressure_pa"],
    "set_boundary_temperature": ["node", "temperature_c"],
    "set_pipe_roughness": ["flowpath", "pipe", "roughness_m"],
    "set_thermal": ["thermal"],
    "set_fluid": ["fluid_label"],
    "set_outputs": ["outputs"],
    "rename_node": ["node", "new_label"],
    "set_source_massflow": [
        "label",
        "mass_flow_kg_s",
        "temperature_c",
        "gas_fraction",
        "total_water_fraction",
        "series",
    ],
    "set_valve_opening": ["label", "opening"],
    "set_controller_value": ["label", *CONTROLLER_VALUE_FIELDS],
    "set_case_value": ["component", "keyword", "name", "key", "value", "unit"],
}
_OP_REQUIRED: Final = {
    **{name: fields for name, fields in _OP_FIELDS.items()},
    "set_pipe_geometry": ["flowpath", "pipe"],
    "set_source_massflow": ["label", "mass_flow_kg_s"],
    "set_time_step": [],
    "set_thermal_value": [],
    "set_controller_value": ["label"],
    "set_case_value": ["keyword", "key", "value"],
}
_OPERATION["allOf"] = [{
    "if": {"properties": {"op": {"const": op}}, "required": ["op"]},
    "then": _object(
        {"op": {"const": op}, **{field: _OPERATION["properties"][field] for field in fields}},
        ["op", *_OP_REQUIRED[op]],
    ),
} for op, fields in _OP_FIELDS.items()]


CASE_TRANSACTION_PARAMETER_SCHEMAS: Final = {
    "case_edit_plan": _object(
        {
            "source": _PATH,
            "source_hash": _HASH,
            "spec": CASE_SPEC_INLINE_SCHEMA,
            "spec_hash": _HASH,
            "draft_id": _DRAFT,
            "destination_rel": _DESTINATION,
            # Empty arrays reach allOf; owner mode there asks for at least one.
            "operations": {"type": "array", "items": _OPERATION, "minItems": 0, "maxItems": 20},
        },
        ["operations"],
    ),
    "case_publish": _object(
        {
            "transaction_id": {
                "type": "string",
                "minLength": 16,
                "maxLength": 128,
                "pattern": r"^[A-Za-z0-9_-]+$",
            },
            "source_hash": _HASH,
            "compiled_hash": _HASH,
            "destination_rel": _DESTINATION,
            "context_generation": {"type": "integer", "minimum": 0},
            "approval_token": {"type": "string", "minLength": 1, "maxLength": 4096},
            "idempotency_key": {"type": "string", "minLength": 1, "maxLength": 256},
        },
        [
            "transaction_id",
            "source_hash",
            "compiled_hash",
            "destination_rel",
            "context_generation",
            "approval_token",
            "idempotency_key",
        ],
    ),
}
CASE_TRANSACTION_PARAMETER_SCHEMAS["case_edit_plan"]["allOf"] = [
    {
        "if": {"required": ["source"]},
        "then": _object(
            {
                "source": _PATH,
                "source_hash": _HASH,
                "destination_rel": _DESTINATION,
                # The root "operations" property types every item; repeating it here spent the budget too.
                "operations": {"type": "array", "minItems": 1},
            },
            ["source", "source_hash", "operations"],
        ),
    },
    {
        "if": {"required": ["spec"]},
        "then": _object(
            {
                # The root "spec" property holds the full case schema and is checked as well;
                # repeating it here only spent the tool-schema budget.
                "spec": {"type": "object"},
                "spec_hash": _HASH,
                "destination_rel": _DESTINATION,
                "operations": {"type": "array"},
            },
            ["spec", "spec_hash", "operations"],
        ),
    },
    {
        # A draft_id of any real length (minLength 1) fails maxLength 0, so this clause
        # keeps meaning "no operations and no draft": the spec-free copy of a new case.
        "if": {
            "properties": {"operations": {"maxItems": 0}, "draft_id": {"maxLength": 0}},
            "required": ["operations"],
        },
        "then": _object(
            {
                # The root "spec" property holds the full case schema and is checked as well;
                # repeating it here only spent the tool-schema budget.
                "spec": {"type": "object"},
                "spec_hash": _HASH,
                "destination_rel": _DESTINATION,
                "operations": {"type": "array"},
            },
            ["spec", "spec_hash", "destination_rel", "operations"],
        ),
    },
    {
        "if": {"properties": {"draft_id": {"minLength": 1}}, "required": ["draft_id"]},
        # The root properties already type these fields; here only the allowed set matters.
        "then": _object(
            {
                "draft_id": {"type": "string"},
                "destination_rel": {"type": "string"},
                "operations": {"type": "array"},
            },
            ["draft_id", "destination_rel", "operations"],
        ),
    },
]
