"""Editing a case that already exists: the requested value changes exactly and is shown, or the
edit is refused with a reason and nothing is saved.

Each numbered group is one finding of plans/existing-case-edit-accuracy.md ("Current evidence").
The cases are synthetic (olga_style_cases.py). Real cases are read only when OLGA_REAL_CASES names
their folder; they are copied to a temporary workspace first.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import time
from pathlib import Path

import pytest

from olga_companion import (
    case_compiler, case_edit_table, case_publish, case_transactions, genkey_static, runner, workspace,
)
from olga_companion.agent import approval_display, tools
from olga_companion.case_transaction_models import TransactionFailure
from olga_companion.case_transactions import plan_case_edits_from_source
from case_spec_v2_support import PVT_TABLE_TEXT
from olga_style_cases import VARIANTS, feed_text, olga_text
from test_case_edit_routes import _plan as _route_plan
from test_case_edit_routes import _publish, _rows, client, ws  # noqa: F401
from test_casespec_v3 import _v3


def _sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _case(root: Path, content: bytes | str, name: str = "real.genkey") -> Path:
    path = root / name
    path.write_bytes(content.encode("utf-8") if isinstance(content, str) else content)
    return path


def _plan(root: Path, source: Path, *operations: dict):
    return plan_case_edits_from_source(
        source, list(operations), expected_hash=_sha(source), workspace_root=root,
        context_generation=workspace.context_generation(),
    )


def _ok(plan) -> str:
    assert not isinstance(plan, TransactionFailure), plan
    assert plan.publishable is True
    return plan.compiled_bytes.decode("utf-8")


def _changed_lines(before: bytes, after: bytes) -> list[tuple[bytes, bytes]]:
    old, new = before.split(b"\n"), after.split(b"\n")
    assert len(old) == len(new), "a line was added or lost"
    return [(a, b) for a, b in zip(old, new) if a != b]


def _app_case(root: Path, raw: dict, name: str = "app.genkey") -> Path:
    (root / "fluid.tab").write_text(PVT_TABLE_TEXT, encoding="utf-8")
    return _case(root, case_compiler.render_case_spec(raw), name)


def _source_spec(**extra: object) -> dict:
    raw = _v3()
    raw["massflow_sources"] = [{
        "label": "FEED", "flowpath": "FP_A", "pipe": "PA_1", "section": 2, "time_s": 0.0,
        "mass_flow_kg_s": 1.0, "temperature_c": 20.0, "gas_fraction": 0.0, "total_water_fraction": 0.0, **extra,
    }]
    return raw


DIAMETER_14 = {"op": "set_pipe_geometry", "flowpath": "FLOWPATH_1", "pipe": "Pipe-14", "diameter_m": 0.25}


# 1 ------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("variant", VARIANTS)
def test_1_the_edit_table_opens_an_olga_written_case(ws: Path, variant: str) -> None:  # noqa: F811
    rows = case_edit_table.editable_rows(_case(ws, VARIANTS[variant]))
    lengths = {row["target"]: row["value"] for row in rows["rows"] if row["field"] == "length_m"}
    assert lengths["FLOWPATH_1/Pipe-1"] == pytest.approx(300.0)
    assert lengths["FLOWPATH_1/Pipe-14"] == pytest.approx(300.0)


# 2 ------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("text", [olga_text(), feed_text()], ids=["closed_ends", "feed_file"])
def test_2_a_case_olga_runs_has_no_false_error(ws: Path, text: str) -> None:  # noqa: F811
    result = genkey_static.run_tool("validator", [str(_case(ws, text))])
    assert result.exit_code == 0, result.stdout


def test_2_an_edit_is_judged_by_the_errors_it_adds(ws: Path) -> None:  # noqa: F811
    # Pipe-1 is meshed 10 m short in the file already; the edit of another pipe does not add that.
    source = _case(ws, olga_text(replace={"LSEGMENT=(120, \\\n        180) m": "LSEGMENT=(120, \\\n        170) m"}))
    plan = _plan(ws, source, {**DIAMETER_14})
    assert "DIAMETER=250 mm" in _ok(plan)
    assert any("Pipe-1" in line for line in plan.validation.existing)


def test_2_a_case_with_no_pressure_and_no_inflow_still_fails(ws: Path) -> None:  # noqa: F811
    text = re.sub(r" (SOURCE|RESERVOIRCONTACT) LABEL=[^\r]*\\\r\n[^\r]*\r\n", "", olga_text())
    assert "SOURCE" not in text and "RESERVOIRCONTACT" not in text
    result = genkey_static.run_tool("validator", [str(_case(ws, text))])
    assert result.exit_code == 1 and "[B001]" in result.stdout


# 3 ------------------------------------------------------------------------------------------------

@pytest.mark.parametrize(("pipe", "old"), [("Pipe-14", "330.2"), ("RISER BASE", "330.2"), ("RISER", "254")])
def test_3_a_pipe_is_edited_under_its_whole_name(ws: Path, pipe: str, old: str) -> None:  # noqa: F811
    source = _case(ws, olga_text())
    plan = _plan(ws, source, {**DIAMETER_14, "pipe": pipe})
    changed = _changed_lines(source.read_bytes(), _ok(plan).encode("utf-8"))
    assert [(a.count(f"DIAMETER={old} mm".encode()), b.count(b"DIAMETER=250 mm")) for a, b in changed] == [(1, 1)]
    statement = _ok(plan).split("DIAMETER=250 mm")[0].rsplit(" PIPE ROUGHNESS", 1)[1]
    label = re.search(r'LABEL=("[^"]*"|[^,]*)', statement)
    assert label is not None and label.group(1).strip('"') == pipe


def test_3_every_offered_row_can_be_planned(ws: Path) -> None:  # noqa: F811
    source = _case(ws, olga_text())
    rows = case_edit_table.editable_rows(source)["rows"]
    assert {row["target"] for row in rows} >= {"FLOWPATH_1/Pipe-14", "FLOWPATH_1/RISER BASE", "FLOWPATH_2/Pipe-14"}
    for row in rows:
        plan = _plan(ws, source, {**row["op"], row["field"]: _nudged(row)})
        assert not isinstance(plan, TransactionFailure), (row, plan)


def _nudged(row: dict) -> float:
    """A new value close to the old one, so it stays inside every physical limit."""
    value = float(row["value"] or 0.0)
    return value * 0.99 if value else 0.5


# 4 ------------------------------------------------------------------------------------------------

def _modify(source: Path, keyword: str, key: str, value: str, label: str | None = None, **extra: str) -> dict:
    return genkey_static.modify_copy(str(source), keyword, key, value, label, **extra)


def _modified(result: dict) -> bytes:
    assert result["valid"] is True, result
    return Path(result["modified_copy"]).read_bytes()


def test_4_modify_replaces_a_whole_continued_value(ws: Path) -> None:  # noqa: F811
    source = _case(ws, olga_text())
    after = _modified(_modify(source, "PIPE", "LSEGMENT", "(15, 25) m", "RISER"))
    text = after.decode("utf-8")
    assert "LSEGMENT=(15, 25) m, XEND=700 m, YEND=40 m, DIAMETER=254 mm" in text
    assert " 20) m" not in text


def test_4_modify_keeps_full_precision_line_ends_and_comments(ws: Path) -> None:  # noqa: F811
    source = _case(ws, olga_text(replace={
        "FEEDNAME=Feed, FEEDMASSFLOW=123456.7 kg/h": "FEEDNAME=Feed", "MAXDT=1 s,": "MAXDT=1 s, \\\n       ",
    }))
    before = source.read_bytes()
    after = _modified(_modify(source, "SOURCE", "MASSFLOW", "136986.301369863 kg/h"))
    assert _changed_lines(before, after) == [(
        b"        MASSFLOW=123456.7 kg/h, FEEDNAME=Feed\r", b"        MASSFLOW=136986.301369863 kg/h, FEEDNAME=Feed\r",
    )]


def test_4_modify_keeps_cp949_text(ws: Path) -> None:  # noqa: F811
    source = _case(ws, VARIANTS["cp949"])
    after = _modified(_modify(source, "INTEGRATION", "ENDTIME", "2 d"))
    assert len(_changed_lines(source.read_bytes(), after)) == 1
    assert "해저 배관" in after.decode("cp949")


def test_4_modify_refuses_a_bare_number_where_the_file_has_a_unit(ws: Path) -> None:  # noqa: F811
    result = _modify(_case(ws, olga_text()), "INTEGRATION", "ENDTIME", "200000")
    assert result["valid"] is False and result["modified_copy"] is None
    assert "unit" in result["write"]["stderr"]


def test_4_modify_refuses_a_name_that_matches_twice(ws: Path) -> None:  # noqa: F811
    result = _modify(_case(ws, olga_text()), "PIPE", "DIAMETER", "250 mm", "Pipe-14")
    assert result["valid"] is False and result["modified_copy"] is None
    assert "FLOWPATH_1" in result["write"]["stderr"] and "FLOWPATH_2" in result["write"]["stderr"]


# 5 ------------------------------------------------------------------------------------------------

def test_5_a_value_in_a_comment_is_never_the_edited_one(ws: Path) -> None:  # noqa: F811
    source = _case(ws, olga_text(replace={
        "YEND=0 m, DIAMETER=330.2 mm\n PIPE ROUGHNESS=0.05 mm, LABEL=\"Pipe-14\"":
        "YEND=0 m ! was DIAMETER=999 mm\n PIPE ROUGHNESS=0.05 mm, LABEL=\"Pipe-14\"",
    }))
    ids = {row["id"] for row in case_edit_table.editable_rows(source)["rows"]}
    assert "flowpaths.FLOWPATH_1.pipes.Pipe-1.diameter_m" not in ids
    refused = _plan(ws, source, {**DIAMETER_14, "pipe": "Pipe-1"})
    assert isinstance(refused, TransactionFailure)


def test_5_a_commented_end_time_does_not_hide_the_live_one(ws: Path) -> None:  # noqa: F811
    source = _case(ws, olga_text(end_time="3600 s", replace={
        "DTSTART=0.001 s\n": "DTSTART=0.001 s ! was ENDTIME=9 s\n",
    }))
    after = _ok(_plan(ws, source, {"op": "set_integration", "end_time_s": 7200.0}))
    assert "INTEGRATION ENDTIME=7200 s" in after and "! was ENDTIME=9 s" in after


# 6 ------------------------------------------------------------------------------------------------

def test_6_a_new_end_time_leaves_the_written_output_intervals(ws: Path) -> None:  # noqa: F811
    source = _app_case(ws, {**_v3(), "integration": {"end_time_s": 3600.0}})
    assert b"TREND DTPLOT=60 s" in source.read_bytes()
    plan = _plan(ws, source, {"op": "set_integration", "end_time_s": 36000.0})
    assert len(_changed_lines(source.read_bytes(), _ok(plan).encode("utf-8"))) == 1


def test_6_new_sections_keep_the_source_at_its_place(ws: Path) -> None:  # noqa: F811
    # Section 2 of 4 on a 10 m pipe is centred at 3.75 m. Twelve sections have one centred there (5).
    source = _app_case(ws, _source_spec())
    plan = _plan(ws, source, {"op": "set_pipe_sections", "flowpath": "FP_A", "pipe": "PA_1", "sections": 12})
    assert 'POSITION LABEL="POS_FEED", PIPE=PA_1, SECTION=5' in _ok(plan)
    assert any("FEED" in change.path and (change.before, change.after) == (2, 5) for change in plan.semantic_diff), plan
    refused = _plan(ws, source, {"op": "set_pipe_sections", "flowpath": "FP_A", "pipe": "PA_1", "sections": 8})
    assert isinstance(refused, TransactionFailure) and "FEED" in refused.errors[0].message


def test_6_a_plain_flow_edit_does_not_flatten_a_series(ws: Path) -> None:  # noqa: F811
    point = {"temperature_c": 20.0, "gas_fraction": 0.0, "total_water_fraction": 0.0}
    series = [{"time_s": 0, "mass_flow_kg_s": 1, **point}, {"time_s": 5, "mass_flow_kg_s": 2, **point}]
    source = _app_case(ws, _source_spec(series=series))
    edit = {"op": "set_source_massflow", "label": "FEED", "mass_flow_kg_s": 3.0}
    refused = _plan(ws, source, edit)
    assert isinstance(refused, TransactionFailure) and "series" in refused.errors[0].message
    assert "MASSFLOW=(3, 3) kg/s" in _ok(_plan(ws, source, {**edit, "series": "set_all"}))


def test_6_a_longer_line_takes_the_next_flowpath_with_it(ws: Path) -> None:  # noqa: F811
    source = _case(ws, olga_text())
    plan = _plan(ws, source, {"op": "set_pipe_length", "flowpath": "FLOWPATH_1", "pipe": "Pipe-1", "length_m": 400.0})
    text = _ok(plan)
    assert 'GEOMETRY LABEL="GEOMETRY-2", XSTART=800 m, YSTART=40 m' in text
    assert "XEND=900 m, YEND=40 m, DIAMETER=200 mm" in text and "XEND=900 m, YEND=-60 m" in text
    shown = {(change.path, change.before, change.after) for change in plan.changes}
    assert ("FLOWPATH_2/GEOMETRY GEOMETRY-2/XSTART", "700 m", "800 m") in shown, shown


def test_6_a_lone_mass_flow_is_refused_when_the_feed_flow_is_written(ws: Path) -> None:  # noqa: F811
    for key in ("MASSFLOW", "FEEDMASSFLOW"):
        result = _modify(_case(ws, olga_text()), "SOURCE", key, "100000 kg/h")
        assert result["valid"] is False and result["modified_copy"] is None
        assert "MASSFLOW" in result["write"]["stderr"] and "FEEDMASSFLOW" in result["write"]["stderr"]


# 7 ------------------------------------------------------------------------------------------------

def test_7_the_approval_card_lists_the_changes_of_a_foreign_case(ws: Path) -> None:  # noqa: F811
    plan = _plan(ws, _case(ws, olga_text()), DIAMETER_14)
    display = approval_display.build("case_publish", {
        "transaction_id": plan.transaction_id, "source_hash": plan.source_hash,
        "compiled_hash": plan.compiled_hash, "destination_rel": "real.edit1.genkey",
        "context_generation": workspace.context_generation(),
    })
    assert display["changes"] == [{
        "target": "FLOWPATH_1/PIPE Pipe-14", "key": "DIAMETER", "before": "330.2 mm", "after": "250 mm",
    }]


# 8 ------------------------------------------------------------------------------------------------

def test_8_a_saved_file_is_read_back_before_it_counts_as_saved(ws: Path, monkeypatch: pytest.MonkeyPatch) -> None:  # noqa: F811
    source = _case(ws, olga_text())
    plan = _route_plan(_rows(source), [DIAMETER_14]).json()
    assert plan["publishable"] is True, plan
    real = case_publish._install_atomic

    def altered(destination: Path, content: bytes) -> None:
        real(destination, content)
        destination.write_bytes(destination.read_bytes() + b"!")

    monkeypatch.setattr(case_publish, "_install_atomic", altered)
    response = _publish(plan)
    assert response.status_code == 500 and response.json()["detail"]["code"] == "uncertain", response.text


def test_8_a_v3_case_without_its_table_is_refused_at_publish(tmp_path: Path) -> None:
    compiled = case_compiler.render_case_spec(_v3())
    with pytest.raises(case_publish.PublishRefusedError, match="pvt_companion"):
        case_publish.require_destination_companion(compiled, tmp_path / "copy.genkey")


# 9 ------------------------------------------------------------------------------------------------

@pytest.mark.parametrize(("end_time", "shown", "wanted", "written"), [
    ("1 d", 86400.0, 43200.0, "ENDTIME=0.5 d"),
    ("24 h", 86400.0, 7200.0, "ENDTIME=2 h"),
    ("90 min", 5400.0, 600.0, "ENDTIME=10 min"),
])
def test_9_an_end_time_keeps_its_written_unit(  # noqa: PLR0913
    ws: Path, end_time: str, shown: float, wanted: float, written: str  # noqa: F811
) -> None:
    source = _case(ws, olga_text(end_time=end_time))
    rows = case_edit_table.editable_rows(source)["rows"]
    row = next(row for row in rows if row["id"] == "integration.end_time_s")
    assert row["value"] == pytest.approx(shown)
    assert written in _ok(_plan(ws, source, {"op": "set_integration", "end_time_s": wanted}))


def test_9_a_foreign_case_offers_its_pressures_and_temperatures(ws: Path) -> None:  # noqa: F811
    source = _case(ws, olga_text())
    keywords = {row.get("keyword") for row in case_edit_table.editable_rows(source)["rows"]}
    assert {"INITIALCONDITIONS.INPRESSURE", "RESERVOIRCONTACT.PRESSURE", "SOURCE.TEMPERATURE"} <= keywords
    plan = _plan(ws, source, {
        "op": "set_case_value", "component": "FLOWPATH_2", "keyword": "RESERVOIRCONTACT", "name": "Res-1",
        "key": "PRESSURE", "value": 40.0, "unit": "bara",
    })
    assert _changed_lines(source.read_bytes(), _ok(plan).encode("utf-8")) == [(
        b'        PIPE="Pipe-14", SECTION=1, PRESSURE=35 bara, TEMPERATURE=75 C\r',
        b'        PIPE="Pipe-14", SECTION=1, PRESSURE=40 bara, TEMPERATURE=75 C\r',
    )]


# 10 -----------------------------------------------------------------------------------------------

def test_10_the_rows_read_the_case_once(ws: Path, monkeypatch: pytest.MonkeyPatch) -> None:  # noqa: F811
    from olga_companion import genkey_text

    calls: list[int] = []
    real = genkey_text.parse
    monkeypatch.setattr(genkey_text, "parse", lambda text: calls.append(1) or real(text))
    case_edit_table.editable_rows(_case(ws, olga_text()))
    assert len(calls) == 1


def test_10_the_rows_of_a_long_line_are_ready_soon(ws: Path) -> None:  # noqa: F811
    pipe = (
        " PIPE ROUGHNESS=0.05 mm, LABEL=P_{n}, WALL=MadeUpW, NSEGMENT=2, LSEGMENT=(5, 5) m, XEND={x} m, "
        "YEND=40 m, DIAMETER=254 mm\n"
    )
    last = "XEND=700 m, YEND=40 m, DIAMETER=254 mm\n"
    more = last + "".join(pipe.format(n=n, x=700 + 10 * n) for n in range(1, 401))
    source = _case(ws, olga_text(replace={last: more, "LSEGMENT=(20, \\\n        20) m": "LSEGMENT=(20, 20) m"}))
    started = time.monotonic()
    rows = case_edit_table.editable_rows(source)["rows"]
    assert time.monotonic() - started < 2.0
    assert sum(row["target"].startswith("FLOWPATH_1/P_") for row in rows) == 1600


# 11 -----------------------------------------------------------------------------------------------

@pytest.mark.parametrize("text", [olga_text(), feed_text()], ids=["closed_ends", "feed_file"])
def test_11_the_run_check_accepts_a_case_olga_runs(ws: Path, text: str) -> None:  # noqa: F811
    assert runner._validate_case(_case(ws, text))["valid"] is True


def test_11_mixed_time_units_are_compared_in_seconds(ws: Path) -> None:  # noqa: F811
    fine = _case(ws, olga_text(replace={"MINDT=0.001 s": "MINDT=100 ms"}), "fine.genkey")
    assert "[S006]" not in genkey_static.run_tool("validator", [str(fine)]).stdout
    wrong = _case(ws, olga_text(replace={"MAXDT=1 s": "MAXDT=100 ms", "MINDT=0.001 s": "MINDT=1 s"}), "wrong.genkey")
    assert "[S006]" in genkey_static.run_tool("validator", [str(wrong)]).stdout


def test_11_a_refused_edit_names_the_rule_it_breaks(ws: Path, monkeypatch: pytest.MonkeyPatch) -> None:  # noqa: F811
    source = _case(ws, olga_text())
    broken = "[X013] PIPE 'Pipe-14' says NSEGMENT=3 but lists 2 sections"
    real = getattr(case_transactions, "_validator_findings", None)
    monkeypatch.setattr(
        case_transactions, "_validator_findings",
        lambda content: real(content) if content == source.read_bytes()
        else case_transactions.ValidatorFindings((broken,), (), 0),
        raising=False,
    )
    refused = _plan(ws, source, DIAMETER_14)
    assert isinstance(refused, TransactionFailure) and broken in refused.errors[0].message


# Real cases ---------------------------------------------------------------------------------------

_REAL = Path(os.environ["OLGA_REAL_CASES"]) if os.environ.get("OLGA_REAL_CASES") else None


@pytest.mark.skipif(_REAL is None, reason="OLGA_REAL_CASES does not name a folder of real cases")
def test_every_row_of_every_real_case_changes_only_what_it_declares(
    ws: Path, monkeypatch: pytest.MonkeyPatch  # noqa: F811
) -> None:
    assert _REAL is not None
    cases = sorted(_REAL.glob("*.genkey"))
    assert cases, _REAL
    for number, original in enumerate(cases, start=1):
        digest = _sha(original)
        source = ws / f"case{number}.genkey"
        shutil.copyfile(original, source)
        rows = case_edit_table.editable_rows(source)["rows"]
        assert rows, number
        assert runner._validate_case(source)["valid"] is True, number
        assert not isinstance(_plan(ws, source, _op(rows[0])), TransactionFailure), number
        # The validator is a separate process; it ran once above, and the change proof runs for every row.
        with monkeypatch.context() as fast:
            fast.setattr(case_transactions, "_validator_findings",
                         lambda content: case_transactions.ValidatorFindings((), (), 0))
            fast.setattr(case_transactions, "persist_transaction", lambda *args, **kwargs: None)
            for row in rows:
                plan = _plan(ws, source, _op(row))
                assert not isinstance(plan, TransactionFailure), (number, row, plan)
                assert plan.changes, (number, row)
        assert _sha(original) == digest


def _op(row: dict) -> dict:
    return {**row["op"], row["field"]: _nudged(row)}


def test_the_tool_schema_knows_the_new_operation() -> None:
    schema = json.dumps(tools.TOOLS["case_edit_plan"].parameters)
    assert "set_case_value" in schema and "set_all" in schema
    assert client is not None
