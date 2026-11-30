"""A hand-written case offers each pipe's DIAMETER and ROUGHNESS in the edit table; a change
rewrites only that number, in the unit the file wrote it in."""

from __future__ import annotations

from pathlib import Path

from test_case_edit_routes import _plan, _publish, _row, _rows, ws  # noqa: F401

from olga_companion import case_edit_table
from olga_companion.case_lint import keyword_coverage

_FIXTURE = Path(__file__).parent / "fixtures" / "cases" / "simple_pipeline.genkey"


def _owner_case(ws: Path, text: str | None = None) -> Path:  # noqa: F811
    case = ws / "owner.genkey"
    case.write_text(text or _FIXTURE.read_text(encoding="utf-8"), encoding="utf-8")
    return case


def test_a_hand_written_case_offers_diameter_and_roughness_rows(ws: Path) -> None:  # noqa: F811
    rows = _rows(_owner_case(ws))
    for n in (1, 2, 3):
        diameter = _row(rows, f"flowpaths.FLOWPATH_1.pipes.Pipe_{n}.diameter_m")
        assert (diameter["value"], diameter["unit"], diameter["keyword"]) == (0.3, "m", "PIPE.DIAMETER")
        assert diameter["op"] == {"op": "set_pipe_geometry", "flowpath": "FLOWPATH_1", "pipe": f"Pipe_{n}"}
        roughness = _row(rows, f"flowpaths.FLOWPATH_1.pipes.Pipe_{n}.roughness_m")
        assert (roughness["value"], roughness["unit"], roughness["keyword"]) == (2.5e-05, "m", "PIPE.ROUGHNESS")
        assert roughness["op"] == {"op": "set_pipe_roughness", "flowpath": "FLOWPATH_1", "pipe": f"Pipe_{n}"}


def test_a_diameter_row_publishes_a_copy_with_only_that_number_changed(ws: Path) -> None:  # noqa: F811
    case = _owner_case(ws)
    before = case.read_bytes()
    rows = _rows(case)
    op = _row(rows, "flowpaths.FLOWPATH_1.pipes.Pipe_2.diameter_m")["op"]
    plan = _plan(rows, [{**op, "diameter_m": 0.25}]).json()
    assert plan["publishable"] is True, plan
    assert plan["semantic_diff"][0] == {
        "path": "flowpaths.FLOWPATH_1.pipes.Pipe_2.diameter_m", "before": "0.3", "after": "0.25",
    }
    assert _publish(plan).status_code == 200
    published = (ws / plan["destination_rel"]).read_text(encoding="utf-8")
    assert published.count("DIAMETER=0.25 m") == 1 and published.count("DIAMETER=0.3 m") == 2
    assert published.replace("DIAMETER=0.25 m", "DIAMETER=0.3 m") == before.decode("utf-8")
    assert case.read_bytes() == before


def test_a_roughness_keeps_the_unit_the_file_wrote(ws: Path) -> None:  # noqa: F811
    text = _FIXTURE.read_text(encoding="utf-8").replace("ROUGHNESS=2.5e-05 m", "ROUGHNESS=0.025 mm")
    rows = _rows(_owner_case(ws, text))
    row = _row(rows, "flowpaths.FLOWPATH_1.pipes.Pipe_1.roughness_m")
    assert row["value"] == 2.5e-05
    plan = _plan(rows, [{**row["op"], "roughness_m": 5e-05}]).json()
    assert plan["publishable"] is True, plan
    assert any(line.startswith("+") and "ROUGHNESS=0.05 mm" in line for line in plan["text_diff"])


def test_a_pipe_without_a_diameter_key_gets_no_diameter_row(ws: Path) -> None:  # noqa: F811
    text = _FIXTURE.read_text(encoding="utf-8").replace(
        "XEND=100 m, YEND=0 m, ZEND=0 m, \\\n        DIAMETER=0.3 m", "XEND=100 m, YEND=0 m, ZEND=0 m"
    )
    case = _owner_case(ws, text)
    ids = {row["id"] for row in _rows(case)["rows"]}
    assert "flowpaths.FLOWPATH_1.pipes.Pipe_1.diameter_m" not in ids
    assert "flowpaths.FLOWPATH_1.pipes.Pipe_2.diameter_m" in ids
    assert {"PIPE.DIAMETER", "PIPE.ROUGHNESS"} <= set(
        keyword_coverage(case, case_edit_table.editable_rows(case)["rows"])["table"]
    )


def test_an_elevation_change_on_a_hand_written_case_is_refused(ws: Path) -> None:  # noqa: F811
    case = _owner_case(ws)
    before = case.read_bytes()
    rows = _rows(case)
    op = _row(rows, "flowpaths.FLOWPATH_1.pipes.Pipe_2.diameter_m")["op"]
    plan = _plan(rows, [{**op, "elevation_offset_m": 5.0}]).json()
    assert plan["publishable"] is False
    assert plan["errors"][0]["code"] == "unsupported_operation"
    assert case.read_bytes() == before
