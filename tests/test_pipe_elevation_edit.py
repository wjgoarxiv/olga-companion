"""set_pipe_elevation: change how far one pipe rises or falls (end height minus start height).

The pipe keeps its length and its horizontal direction; every later pipe of the flowpath, and
the outlet node when it sat on the line end, move with its end point, so the rest of the line
keeps its shape and the LSEGMENT sums stay right. Y is the vertical axis (OLGA convention).
"""

from __future__ import annotations

import math
from pathlib import Path

import pytest
from pydantic import ValidationError

from test_case_edit_routes import _install, _plan, _publish, _row, _rows, ws  # noqa: F401

from olga_companion import genkey_text
from olga_companion.case_spec_recovery import recover_case_spec
from olga_companion.case_transaction_apply import UnsupportedEditError, apply_operation
from olga_companion.case_transaction_models import SetPipeElevation
from olga_companion.owner_pipe_elevation import apply_owner_pipe_elevation, owner_pipe_elevations
from olga_companion.owner_pipe_length import OwnerEditError

_FIXTURE = Path(__file__).parent / "fixtures" / "cases" / "simple_pipeline.genkey"


def _op(pipe: str, elevation_m: float, flowpath: str = "FLOWPATH_1") -> SetPipeElevation:
    return SetPipeElevation(op="set_pipe_elevation", flowpath=flowpath, pipe=pipe, elevation_m=elevation_m)


def _ends(text: str) -> list[tuple[float, float]]:
    import re
    return [(float(x), float(y)) for x, y in re.findall(r"XEND=([-\d.e+]+) m, YEND=([-\d.e+]+) m", text)]


def test_the_model_refuses_a_non_finite_rise() -> None:
    with pytest.raises(ValidationError):
        _op("Pipe_1", float("nan"))


def test_a_coordinate_pipe_keeps_its_length_and_later_pipes_move_with_its_end() -> None:
    text = _FIXTURE.read_text(encoding="utf-8")
    revised, diff = apply_owner_pipe_elevation(text, _op("Pipe_2", 60.0))
    ends = _ends(revised)
    assert ends[0] == (100.0, 0.0)
    assert ends[1] == (180.0, 60.0)          # 100 m long: 80 m across, 60 m up
    assert ends[2] == (280.0, 60.0)          # Pipe_3 moved by the same offset
    assert math.isclose(math.dist(ends[0], ends[1]), 100.0)
    assert (diff.path, diff.before, diff.after) == ("flowpaths.FLOWPATH_1.pipes.Pipe_2.elevation_m", 0.0, 60.0)
    assert revised.count("LSEGMENT=(20, 20, 20, 20, 20) m") == 3


def test_the_outlet_node_follows_the_line_end() -> None:
    text = _FIXTURE.read_text(encoding="utf-8")
    revised, _ = apply_owner_pipe_elevation(text, _op("Pipe_3", -30.0))
    across = 200 + math.sqrt(100**2 - 30**2)
    assert _ends(revised)[2] == pytest.approx((across, -30.0))
    outlet = revised[revised.index("TAG=NODE_OUTLET"):]
    # Written with every digit the value needs (existing-case-edit-accuracy, finding 4: ten lose precision).
    assert f"X={across:.15g} m, Y=-30 m, Z=0 m" in outlet


def test_a_rise_longer_than_the_pipe_is_refused() -> None:
    text = _FIXTURE.read_text(encoding="utf-8")
    with pytest.raises(OwnerEditError, match="longer than"):
        apply_owner_pipe_elevation(text, _op("Pipe_1", 100.5))


def test_a_length_elevation_pipe_rewrites_only_its_elevation_number() -> None:
    text = (
        "NETWORKCOMPONENT TYPE=FLOWPATH, TAG=FP\n"
        " GEOMETRY LABEL=G\n"
        " PIPE LABEL=P1, LENGTH=500 m, ELEVATION=10 m, NSEGMENT=2, LSEGMENT=(250, 250) m, DIAMETER=0.2 m\n"
        " PIPE LABEL=P2, LENGTH=1 km, ELEVATION=-5 m, NSEGMENT=1, LSEGMENT=1000 m, DIAMETER=0.2 m\n"
        "ENDNETWORKCOMPONENT\n"
    )
    assert owner_pipe_elevations(genkey_text.parse(text)) == [("FP", "P1", 10.0), ("FP", "P2", -5.0)]
    revised, diff = apply_owner_pipe_elevation(text, _op("P1", -20.0, "FP"))
    assert revised == text.replace("ELEVATION=10 m", "ELEVATION=-20 m")
    assert (diff.before, diff.after) == (10.0, -20.0)
    with pytest.raises(OwnerEditError, match="longer than"):
        apply_owner_pipe_elevation(text, _op("P1", 600.0, "FP"))


def test_a_vertical_pipe_has_no_direction_to_keep() -> None:
    text = _FIXTURE.read_text(encoding="utf-8").replace("XEND=100 m, YEND=0 m", "XEND=0 m, YEND=100 m")
    text = text.replace("XEND=200 m, YEND=0 m", "XEND=100 m, YEND=100 m").replace("XEND=300 m, YEND=0 m", "XEND=200 m, YEND=100 m")
    with pytest.raises(OwnerEditError, match="vertical"):
        apply_owner_pipe_elevation(text, _op("Pipe_1", 50.0))
    revised, _ = apply_owner_pipe_elevation(text, _op("Pipe_1", 100.0))
    assert revised == text


def test_the_owner_table_offers_an_elevation_row_per_pipe(ws: Path) -> None:  # noqa: F811
    case = ws / "owner.genkey"
    case.write_text(_FIXTURE.read_text(encoding="utf-8"), encoding="utf-8")
    rows = _rows(case)
    for n in (1, 2, 3):
        row = _row(rows, f"flowpaths.FLOWPATH_1.pipes.Pipe_{n}.elevation_m")
        assert (row["value"], row["unit"], row["field"]) == (0.0, "m", "elevation_m")
        assert row["op"] == {"op": "set_pipe_elevation", "flowpath": "FLOWPATH_1", "pipe": f"Pipe_{n}"}


def test_an_owner_elevation_row_publishes_a_reviewed_copy(ws: Path) -> None:  # noqa: F811
    case = ws / "owner.genkey"
    case.write_text(_FIXTURE.read_text(encoding="utf-8"), encoding="utf-8")
    before = case.read_bytes()
    rows = _rows(case)
    op = _row(rows, "flowpaths.FLOWPATH_1.pipes.Pipe_2.elevation_m")["op"]
    plan = _plan(rows, [{**op, "elevation_m": 60.0}]).json()
    assert plan["publishable"] is True, plan
    assert _publish(plan).status_code == 200
    published = (ws / plan["destination_rel"]).read_text(encoding="utf-8")
    assert _ends(published)[1] == (180.0, 60.0)
    assert case.read_bytes() == before


def test_an_app_case_offers_and_applies_an_elevation_row(ws: Path) -> None:  # noqa: F811
    case = _install(ws, "valve-shut-in")
    spec = recover_case_spec(case)
    path = spec.flowpaths[0]
    pipe = path.pipes[0]
    rows = _rows(case)
    row = _row(rows, f"flowpaths.{path.label}.pipes.{pipe.label}.elevation_m")
    assert row["op"] == {"op": "set_pipe_elevation", "flowpath": path.label, "pipe": pipe.label}
    wanted = min(pipe.length / 2, 5.0)
    updated, diff = apply_operation(spec, _op(pipe.label, wanted, path.label))
    changed = updated.flowpaths[0].pipes[0]
    assert math.isclose(changed.length, pipe.length)
    if changed.centerline_m is not None:
        start, end = changed.centerline_m
        assert math.isclose(end[1] - start[1], wanted)
    else:
        assert changed.elevation_m == wanted
    assert diff.after == wanted
    with pytest.raises(UnsupportedEditError):
        apply_operation(spec, _op(pipe.label, pipe.length + 1.0, path.label))
    plan = _plan(rows, [{**row["op"], "elevation_m": wanted}]).json()
    assert plan["publishable"] is True, plan
