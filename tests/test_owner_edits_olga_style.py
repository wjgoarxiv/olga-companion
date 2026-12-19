"""Owner edits on text laid out as OLGA writes it: the named value changes and nothing else does."""

from __future__ import annotations

import time
from pathlib import Path

import pytest
from pydantic import ValidationError

from olga_companion import case_edit_table, genkey_text
from olga_companion.case_transaction_models import parse_operation
from olga_companion.owner_case_values import apply_owner_case_value
from olga_companion.owner_end_time import apply_owner_end_time, owner_end_time
from olga_companion.owner_pipe_elevation import apply_owner_pipe_elevation
from olga_companion.owner_pipe_length import OwnerEditError, apply_owner_pipe_length, render_number
from olga_companion.owner_pipe_values import apply_owner_pipe_value
from olga_style_cases import VARIANTS, olga_text

_APPLY = {
    "set_integration": apply_owner_end_time, "set_pipe_length": apply_owner_pipe_length,
    "set_pipe_elevation": apply_owner_pipe_elevation, "set_pipe_geometry": apply_owner_pipe_value,
    "set_pipe_roughness": apply_owner_pipe_value, "set_case_value": apply_owner_case_value,
}


def _apply(text: str, **operation: object) -> str:
    return _APPLY[str(operation["op"])](text, parse_operation(dict(operation)))[0]  # type: ignore[arg-type,index]


def _diameter(text: str, pipe: str, flowpath: str = "FLOWPATH_1") -> str:
    return _apply(text, op="set_pipe_geometry", flowpath=flowpath, pipe=pipe, diameter_m=0.25)


def _changed(before: str, after: str) -> list[tuple[str, str, str, str]]:
    """(owner, statement label, KEY, value as written after) of each value that differs."""
    old, new = genkey_text.parse(before).statements, genkey_text.parse(after).statements
    assert [s.keyword for s in old] == [s.keyword for s in new]
    found = []
    for a, b in zip(old, new):
        assert [v.key for v in a.values] == [v.key for v in b.values]
        for x, y in zip(a.values, b.values):
            if before[x.start:x.end] != after[y.start:y.end]:
                owner = b.component.tag if b.component else ""
                found.append((owner, b.word("LABEL"), y.key, " ".join(after[y.start:y.end].split())))
    return found


def _rows(tmp_path: Path, content: bytes) -> list[dict]:
    case = tmp_path / "case.genkey"
    case.write_bytes(content)
    return case_edit_table.editable_rows(case)["rows"]


@pytest.mark.parametrize("variant", VARIANTS)
def test_every_offered_row_is_applied_and_reads_back(tmp_path: Path, variant: str) -> None:
    content = VARIANTS[variant]
    text, encoding = genkey_text.decode(content)
    rows = _rows(tmp_path, content)
    # Every kind of value is offered at least once.
    assert {row["field"] for row in rows} == {"end_time_s", "length_m", "elevation_m", "diameter_m", "roughness_m", "value"}
    for row in rows:
        wanted = row["value"] * 0.75 if row["value"] else 1.5
        after = _apply(text, **{**row["op"], row["field"]: wanted})
        assert _changed(text, after), row
        again = {r["id"]: r["value"] for r in _rows(tmp_path, after.encode(encoding))}
        assert again[row["id"]] == pytest.approx(wanted, rel=1e-12), row


def test_vertical_pipes_offer_no_elevation_row(tmp_path: Path) -> None:
    rows = _rows(tmp_path, VARIANTS["table_days"])
    offered = {row["target"] for row in rows if row["field"] == "elevation_m"}
    assert offered == {"FLOWPATH_1/Pipe-1", "FLOWPATH_1/Pipe-14", "FLOWPATH_1/RISER BASE", "FLOWPATH_2/Pipe-1"}


@pytest.mark.parametrize("pipe", ["Pipe-14", "RISER BASE", "RISER"])
def test_a_pipe_is_found_under_its_whole_name(pipe: str) -> None:
    text = olga_text()
    assert _changed(text, _diameter(text, pipe)) == [("FLOWPATH_1", pipe, "DIAMETER", "250 mm")]


def test_a_continued_list_keeps_its_line_breaks() -> None:
    text = olga_text()
    after = _apply(text, op="set_pipe_length", flowpath="Sea Line", pipe="Pipe-1", length_m=600.0)
    assert "LSEGMENT=(240, \\\r\n        360) m, XEND=600 m" in after
    assert after.count("\r\n") == text.count("\r\n") == after.count("\n")


def test_a_comment_is_never_edited_or_offered(tmp_path: Path) -> None:
    text = olga_text(replace={
        "XEND=300 m, YEND=0 m, DIAMETER=330.2 mm": "XEND=300 m, YEND=0 m ! was DIAMETER=999 mm",
    })
    ids = {row["id"] for row in _rows(tmp_path, text.encode("utf-8"))}
    assert "flowpaths.FLOWPATH_1.pipes.Pipe-1.diameter_m" not in ids
    with pytest.raises(OwnerEditError, match="DIAMETER"):
        _diameter(text, "Pipe-1")


def test_a_name_used_twice_is_refused_and_not_offered(tmp_path: Path) -> None:
    text = olga_text(replace={'LABEL="RISER BASE"': 'LABEL="pipe-14"'})
    with pytest.raises(OwnerEditError, match="More than one pipe"):
        _diameter(text, "Pipe-14")
    targets = {row["target"].casefold() for row in _rows(tmp_path, text.encode("utf-8"))}
    assert "flowpath_1/pipe-14" not in targets and "flowpath_1/riser" in targets


def test_a_later_pipe_that_cannot_follow_stops_the_length_edit(tmp_path: Path) -> None:
    text = olga_text(replace={"20) m, XEND=700 m": "20) m, XEND=700 furlong"})
    edit = {"op": "set_pipe_length", "flowpath": "FLOWPATH_1", "pipe": "Pipe-1", "length_m": 400.0}
    with pytest.raises(OwnerEditError, match="RISER"):
        _apply(text, **edit)
    offered = {row["target"] for row in _rows(tmp_path, text.encode("utf-8")) if row["field"] == "length_m"}
    assert offered == {"FLOWPATH_2/Pipe-1", "FLOWPATH_2/Pipe-14"}


@pytest.mark.parametrize(("written", "seconds", "wanted", "after"), [
    ("1 d", 86400.0, 43200.0, "0.5 d"), ("24 h", 86400.0, 7200.0, "2 h"), ("90 min", 5400.0, 600.0, "10 min"),
    ("900.0 s", 900.0, 60.0, "60.0 s"), ("900", 900.0, 60.5, "60.5"),
])
def test_the_end_time_keeps_its_unit(written: str, seconds: float, wanted: float, after: str) -> None:
    text = olga_text(end_time=written)
    assert owner_end_time(genkey_text.parse(text)) == seconds
    assert _changed(text, _apply(text, op="set_integration", end_time_s=wanted)) == [("", "", "ENDTIME", after)]


@pytest.mark.parametrize("name", ['a"b', "a\nb", "a\x07", "", "  ", "x" * 129])
def test_a_name_that_could_break_the_file_is_refused(name: str) -> None:
    with pytest.raises(ValidationError):
        parse_operation({"op": "set_pipe_length", "flowpath": "FP", "pipe": name, "length_m": 1.0})


@pytest.mark.parametrize(("value", "text"), [
    (0.1 + 0.2, "0.3"), (2456.78901234567, "2456.78901234567"), (-0.0, "0"), (300.0, "300"), (1 / 3, "0.33333333333333"),
])
def test_a_number_keeps_its_digits_without_float_noise(value: float, text: str) -> None:
    assert render_number(value) == text


def test_a_long_line_is_read_soon(tmp_path: Path) -> None:
    last = "20) m, XEND=700 m, YEND=40 m, DIAMETER=254 mm\n"
    pipe = " PIPE ROUGHNESS=0.05 mm, LABEL=P_{n}, LSEGMENT=(5, 5) m, XEND={x} m, YEND=40 m, DIAMETER=254 mm\n"
    more = last + "".join(pipe.format(n=n, x=700 + 10 * n) for n in range(1, 401))
    content = olga_text(replace={last: more}).encode("utf-8")
    started = time.monotonic()
    rows = _rows(tmp_path, content)
    assert time.monotonic() - started < 2.0
    assert sum(row["target"].startswith("FLOWPATH_1/P_") for row in rows) == 1600
