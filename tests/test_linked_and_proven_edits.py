"""Values tied to the edited one move along or stop the edit, and a wrong edit is caught by reading the copy.

Pure text and spec checks; nothing is saved and no program is started.
"""

from __future__ import annotations

import pytest

from olga_companion import genkey_text
from olga_companion.case_changes import ChangeProofError, changed_values, listed_changes
from olga_companion.case_compiler import render_case_spec
from olga_companion.case_linked_values import carry_positions, same_as_written, with_written_intervals
from olga_companion.case_spec import normalize_case_spec
from olga_companion.case_transaction_apply import UnsupportedEditError, apply_operation
from olga_companion.case_transaction_models import parse_operation
from olga_companion.owner_edit_proof import prove_owner_edit
from olga_companion.owner_pipe_elevation import apply_owner_pipe_elevation
from olga_companion.owner_pipe_length import OwnerEditError, apply_owner_pipe_length, owner_pipe_lengths
from olga_companion.owner_pipe_values import apply_owner_pipe_value
from olga_style_cases import olga_text
from test_casespec_v3 import _v3, _valve

LONGER = {"op": "set_pipe_length", "flowpath": "FLOWPATH_1", "pipe": "Pipe-1", "length_m": 400.0}
RISER = {"op": "set_pipe_elevation", "flowpath": "FLOWPATH_1", "pipe": "Pipe-14", "elevation_m": 10.0}
DIAMETER = {"op": "set_pipe_geometry", "flowpath": "FLOWPATH_1", "pipe": "Pipe-14", "diameter_m": 0.25}

# A second line that ends at the same junction as FLOWPATH_1, drawn to the same point.
_MERGE = """\
NETWORKCOMPONENT TYPE=FLOWPATH, TAG=FLOWPATH_3
 GEOMETRY LABEL="GEOMETRY-3", XSTART=700 m, YSTART=140 m
 PIPE ROUGHNESS=0.05 mm, LABEL="Pipe-1", WALL=MadeUpW, NSEGMENT=2, LSEGMENT=(50, 50) m, XEND=700 m, YEND=40 m, DIAMETER=200 mm
ENDNETWORKCOMPONENT
CONNECTION TERMINALS = (FLOWPATH_3 OUTLET, JUNCTIONNODE_1 FLOWTERM_2)
"""


def _edit(text: str, raw: dict) -> str:
    operation = parse_operation(raw)
    apply = {"set_pipe_length": apply_owner_pipe_length, "set_pipe_elevation": apply_owner_pipe_elevation}
    after, _ = apply.get(raw["op"], apply_owner_pipe_value)(text, operation)  # type: ignore[operator]
    prove_owner_edit(text, after, operation)
    return after


# Foreign cases: what is drawn joined stays joined -------------------------------------------------

def test_a_longer_pipe_takes_the_joined_flowpath_along() -> None:
    before = olga_text()
    shown = {(change.path, change.before, change.after) for change in changed_values(before, _edit(before, LONGER))}
    assert shown == {
        ("FLOWPATH_1/PIPE Pipe-1/LSEGMENT", "(120, 180) m", "(160, 240) m"),
        ("FLOWPATH_1/PIPE Pipe-1/XEND", "300 m", "400 m"),
        ("FLOWPATH_1/PIPE Pipe-14/XEND", "600 m", "700 m"),
        ("FLOWPATH_1/PIPE RISER BASE/XEND", "700 m", "800 m"),
        ("FLOWPATH_1/PIPE RISER/XEND", "700 m", "800 m"),
        ("FLOWPATH_2/GEOMETRY GEOMETRY-2/XSTART", "700 m", "800 m"),
        ("FLOWPATH_2/PIPE Pipe-1/XEND", "800 m", "900 m"),
        ("FLOWPATH_2/PIPE Pipe-14/XEND", "800 m", "900 m"),
    }


def test_a_turned_pipe_takes_the_joined_flowpath_along() -> None:
    after = _edit(olga_text(), RISER)
    starts = [s for s in genkey_text.parse(after).statements if s.keyword == "GEOMETRY"]
    assert starts[1].get("YSTART").items[0].number == pytest.approx(50.0)


def test_a_flowpath_drawn_somewhere_else_stays_there() -> None:
    text = olga_text(replace={"XSTART=700 m, YSTART=40 m": "XSTART=0 m, YSTART=0 m"})
    assert not any(change.path.startswith("FLOWPATH_2") for change in changed_values(text, _edit(text, LONGER)))


def test_a_line_that_would_be_left_behind_stops_the_edit_and_is_not_offered() -> None:
    text = olga_text(replace={"ENDCASE\n": _MERGE + "ENDCASE\n"})
    with pytest.raises(OwnerEditError, match="FLOWPATH_3 ends at the same point"):
        _edit(text, LONGER)
    assert {path for path, _, _ in owner_pipe_lengths(genkey_text.parse(text))} == {"FLOWPATH_2"}
    assert "DIAMETER=250 mm" in _edit(text, DIAMETER)


def test_a_joined_flowpath_whose_start_cannot_move_stops_the_edit() -> None:
    text = olga_text(replace={"XSTART=700 m, YSTART=40 m": "XSTART=700 furlong, YSTART=40 m"})
    with pytest.raises(OwnerEditError, match="FLOWPATH_2"):
        _edit(text, LONGER)


# Foreign cases: a wrong edit is caught ------------------------------------------------------------

@pytest.mark.parametrize(("wrong", "named"), [
    (("ENDTIME=1 d", "ENDTIME=2 d"), "INTEGRATION/ENDTIME"),
    (("TEMPERATURE=75 C", "TEMPERATURE=76 C"), "RESERVOIRCONTACT Res-1/TEMPERATURE"),
    (("DIAMETER=254 mm", "DIAMETER=255 mm"), "PIPE RISER/DIAMETER"),
])
def test_an_extra_change_is_named(wrong: tuple[str, str], named: str) -> None:
    before = olga_text()
    after = _edit(before, DIAMETER).replace(*wrong)
    with pytest.raises(OwnerEditError, match=named):
        prove_owner_edit(before, after, parse_operation(DIAMETER))


def test_a_change_that_was_not_made_is_caught() -> None:
    before = olga_text()
    with pytest.raises(OwnerEditError, match=r"reads 0\.3302 where 0\.25"):
        prove_owner_edit(before, before, parse_operation(DIAMETER))


@pytest.mark.parametrize("after", ["DIAMETER=250 m,", "DIAMETER=250 in,"])
def test_a_changed_unit_is_caught(after: str) -> None:
    before = olga_text(replace={"DIAMETER=254 mm": "DIAMETER=254 mm, YEND=40 m", "XEND=700 m, YEND=40 m, ": "XEND=700 m, "})
    with pytest.raises(ChangeProofError, match="unit"):
        changed_values(before, before.replace("DIAMETER=254 mm,", after))


def test_text_outside_the_values_may_not_change() -> None:
    before = olga_text()
    for after in (
        before.replace("Generated with", "generated with"), before.replace("\r\n", "\n"),
        before.replace(" VALVE ", "  VALVE "), before.replace("DTPLOT=60 s", "DTOUT=60 s"),
    ):
        with pytest.raises(ChangeProofError):
            changed_values(before, after)


def test_a_pipe_left_behind_is_caught() -> None:
    before = olga_text()
    after = _edit(before, LONGER).replace("XEND=700 m, \\\r\n        YEND=0 m", "XEND=600 m, \\\r\n        YEND=0 m")
    with pytest.raises(OwnerEditError, match="Pipe-14 would not move"):
        prove_owner_edit(before, after, parse_operation(LONGER))


def test_a_joined_flowpath_moved_too_far_is_caught() -> None:
    before = olga_text()
    after = _edit(before, LONGER).replace("XSTART=800 m", "XSTART=801 m")
    with pytest.raises(OwnerEditError, match="GEOMETRY-2/XSTART would not move"):
        prove_owner_edit(before, after, parse_operation(LONGER))


# App-made cases -----------------------------------------------------------------------------------

def _spec(**extra: object):
    raw = _v3()
    raw["massflow_sources"] = [{
        "label": "FEED", "flowpath": "FP_A", "pipe": "PA_1", "section": 2, "time_s": 0.0,
        "mass_flow_kg_s": 1.0, "temperature_c": 20.0, "gas_fraction": 0.0, "total_water_fraction": 0.0,
    }]
    return normalize_case_spec({**raw, **extra})


def _resection(spec, pipe: str, flowpath: str, sections: int):
    operation = parse_operation({"op": "set_pipe_sections", "flowpath": flowpath, "pipe": pipe, "sections": sections})
    after, _ = apply_operation(spec, operation)
    return carry_positions(spec, after, operation)


def test_a_source_moves_with_the_mesh_or_stops_the_edit() -> None:
    spec, moved = _resection(_spec(), "PA_1", "FP_A", 12)
    assert [(change.path, change.before, change.after) for change in moved] == [("massflow_sources.FEED.section", 2, 5)]
    assert b"PIPE=PA_1, SECTION=5" in render_case_spec(spec)
    with pytest.raises(UnsupportedEditError, match="Source FEED sits 3.75 m along PA_1"):
        _resection(_spec(), "PA_1", "FP_A", 8)


def test_a_source_on_another_pipe_does_not_stop_the_edit() -> None:
    _, moved = _resection(_spec(), "PA_2", "FP_A", 9)
    assert moved == ()


def test_observation_points_and_valves_keep_their_place() -> None:
    spec = _spec(
        massflow_sources=[], equipment=[_valve("V_1", position=0.625)],
        trend_positions=[
            {"label": "T_IN", "pipe": "PC_1", "section": 1}, {"label": "T_MID", "pipe": "PC_1", "section": 2},
            {"label": "T_OUT", "pipe": "PC_1", "section": 4},
        ],
    )
    after, moved = _resection(spec, "PC_1", "FP_C", 8)
    assert {change.path: (change.before, change.after) for change in moved} == {
        "trend_positions.T_MID.section": (2, 3), "trend_positions.T_OUT.section": (4, 8),
        "equipment.V_1.section_boundary": (2, 4),
    }
    assert b"SECTIONBOUNDARY=4," in render_case_spec(after)


def test_written_intervals_stay_when_the_end_time_changes() -> None:
    spec = normalize_case_spec({**_v3(), "integration": {"end_time_s": 3600.0}})
    stated = with_written_intervals(spec)
    assert render_case_spec(stated) == render_case_spec(spec)
    longer, _ = apply_operation(stated, parse_operation({"op": "set_integration", "end_time_s": 36000.0}))
    changes = listed_changes(render_case_spec(spec).decode(), render_case_spec(longer).decode())
    assert [(change.path, change.before, change.after) for change in changes] == [
        ("INTEGRATION/ENDTIME", "3600 s", "36000 s")
    ]


def test_a_series_is_never_flattened_silently() -> None:
    point = {"temperature_c": 20.0, "gas_fraction": 0.0, "total_water_fraction": 0.0}
    raw = _spec().model_dump(mode="json", by_alias=True)["massflow_sources"][0]
    series = [{"time_s": 0, "mass_flow_kg_s": 1, **point}, {"time_s": 5, "mass_flow_kg_s": 2, **point}]
    spec = _spec(massflow_sources=[{**raw, "series": series}])
    edit = {"op": "set_source_massflow", "label": "FEED", "mass_flow_kg_s": 3.0}
    for extra in ({}, point):
        with pytest.raises(UnsupportedEditError, match="series of 2 times"):
            apply_operation(spec, parse_operation({**edit, **extra}))
    every, _ = apply_operation(spec, parse_operation({**edit, **point, "series": "set_all"}))
    assert b"MASSFLOW=(3, 3) kg/s" in render_case_spec(every)
    constant, _ = apply_operation(spec, parse_operation({**edit, "series": "replace"}))
    assert b"MASSFLOW=(3) kg/s" in render_case_spec(constant)


def test_two_specs_are_the_same_when_the_file_is_the_same() -> None:
    spec = _spec(equipment=[_valve("V_1", position=0.5)], integration={"end_time_s": 0.1 + 0.2 + 600})
    stated = _spec(equipment=[_valve("V_1", position=0.6)],
                   integration={"end_time_s": 600.3, "min_dt_s": 0.001, "output_interval_s": 600.3})
    assert same_as_written(spec, stated)
    assert not same_as_written(spec, _spec(equipment=[_valve("V_1", position=0.8)], integration={"end_time_s": 600.3}))
    assert not same_as_written(spec, _spec(integration={"end_time_s": 600.3}))


@pytest.mark.parametrize("replace", [
    {"CONNECTION TERMINALS = (FLOWPATH_1 OUTLET, \\\n": "CONNECTION TERMINALS = (FLOWPATH_1 OUTLET, \\\n! note\n"},
    {"CONNECTION TERMINALS = (FLOWPATH_2 INLET, JUNCTIONNODE_1 FLOWTERM_1)":
     "CONNECTION TERMINALS = (FLOWPATH_2 INLET, \"JUNCTION NODE\" FLOWTERM_1)"},
    {" PARAMETERS LABEL=MadeUpJn\n": " PARAMETERS LABEL=MadeUpJn, \\\n! note\n X=700 m, Y=40 m\n"},
])
def test_a_line_is_not_moved_when_what_is_joined_to_it_cannot_be_read(replace: dict[str, str]) -> None:
    with pytest.raises(OwnerEditError, match="cannot be read exactly"):
        _edit(olga_text(replace=replace), LONGER)
    assert _edit(olga_text(replace=replace), DIAMETER)


def test_the_list_to_approve_is_never_cut_short() -> None:
    lines = [f"PIPE LABEL=P{n}, DIAMETER=1 m\n" for n in range(450)]
    before = "".join(lines)
    after = before.replace("=1 m", "=2 m") + "OUTPUT DTOUT=1 s\n"
    assert len(listed_changes(before, after)) == 451
