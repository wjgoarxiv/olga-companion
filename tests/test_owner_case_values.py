"""set_case_value: every listed key changes exactly one number in the file's unit, or is refused."""

from __future__ import annotations

from pathlib import Path

import pytest

from olga_companion import case_edit_table, genkey_text
from olga_companion.case_changes import changed_values
from olga_companion.case_transaction_models import SetCaseValue
from olga_companion.owner_case_values import _ALLOWED, apply_owner_case_value, owner_case_values
from olga_companion.owner_edit_proof import prove_owner_edit
from olga_companion.owner_pipe_length import OwnerEditError
from olga_style_cases import VARIANTS, olga_text

# One small case that writes every listed key once. HAMBIENT and OPENING have no unit conversion to ask for.
_EVERY_KEY = """\
INTEGRATION ENDTIME=2 h, MAXDT=10 s, MINDT=1 ms, DTSTART=0.01 s
TREND DTPLOT=1 min
PROFILE DTPLOT=30 min
OUTPUT DTOUT=1 h
NETWORKCOMPONENT TYPE=FLOWPATH, TAG=FLOWPATH_1
 SOURCE LABEL=FEED, MASSFLOW=36000 kg/h, TEMPERATURE=20 C
 VALVE LABEL="Choke A", OPENING=0.5, DIAMETER=10 in
 INITIALCONDITIONS PRESSURE=50 bara, INPRESSURE=60 bara, OUTPRESSURE=40 bara, TEMPERATURE=10 C, \\
        INTEMPERATURE=12 C, OUTTEMPERATURE=8 C
 RESERVOIRCONTACT LABEL="Res-1", PRESSURE=200 bara, TEMPERATURE=80 C
 HEATTRANSFER LABEL=H, TAMBIENT=277.15 K, HAMBIENT=6.5 W/m2-C
ENDNETWORKCOMPONENT
NETWORKCOMPONENT TYPE=NODE, TAG=NODE_1
 PARAMETERS LABEL=Out, TYPE=PRESSURE, PRESSURE=20 barg, TEMPERATURE=15 C
ENDNETWORKCOMPONENT
NETWORKCOMPONENT TYPE=PIDCONTROLLER, TAG=PID_1
 PARAMETERS LABEL=PID, SETPOINT=(30) bara, AMPLIFICATION=(-0.02), INTEGRALCONST=(100) s, DERIVATIVECONST=(0) s
ENDNETWORKCOMPONENT
"""
# (keyword, key) -> (asked value, asked unit, the value as the file then writes it, a value out of range)
_CASES = {
    ("INTEGRATION", "ENDTIME"): (5400.0, "s", "1.5 h", 0.0),
    ("INTEGRATION", "MAXDT"): (0.5, "min", "30 s", -1.0),
    ("INTEGRATION", "MINDT"): (0.002, "s", "2 ms", 0.0),
    ("INTEGRATION", "DTSTART"): (20.0, "ms", "0.02 s", 0.0),
    ("TREND", "DTPLOT"): (30.0, "s", "0.5 min", 0.0),
    ("PROFILE", "DTPLOT"): (1.0, "h", "60 min", 0.0),
    ("OUTPUT", "DTOUT"): (90.0, "min", "1.5 h", 1e9),
    ("SOURCE", "MASSFLOW"): (12.5, "kg/s", "45000 kg/h", -1.0),
    ("SOURCE", "TEMPERATURE"): (298.15, "K", "25 C", -1.0),
    ("VALVE", "OPENING"): (25.0, "%", "0.25", 101.0),
    ("VALVE", "DIAMETER"): (203.2, "mm", "8 in", 0.0),
    ("INITIALCONDITIONS", "PRESSURE"): (5.5e6, "Pa", "55 bara", 0.0),
    ("INITIALCONDITIONS", "INPRESSURE"): (6.5, "MPa", "65 bara", 0.0),
    ("INITIALCONDITIONS", "OUTPRESSURE"): (4500.0, "kPa", "45 bara", 0.0),
    ("INITIALCONDITIONS", "TEMPERATURE"): (50.0, "F", "10 C", -460.0),
    ("INITIALCONDITIONS", "INTEMPERATURE"): (59.0, "F", "15 C", 5000.0),
    ("INITIALCONDITIONS", "OUTTEMPERATURE"): (282.15, "K", "9 C", 0.0),
    ("RESERVOIRCONTACT", "PRESSURE"): (2.1e7, "Pa", "210 bara", 2e9),
    ("RESERVOIRCONTACT", "TEMPERATURE"): (350.15, "K", "77 C", 1e4),
    ("HEATTRANSFER", "TAMBIENT"): (6.0, "C", "279.15 K", -300.0),
    ("HEATTRANSFER", "HAMBIENT"): (7.0, "W/m2-K", "7 W/m2-C", 0.0),
    ("PARAMETERS", "PRESSURE"): (25.5, "barg", "25.5 barg", -2.0),
    ("PARAMETERS", "TEMPERATURE"): (290.15, "K", "17 C", 0.0),
    ("PARAMETERS", "SETPOINT"): (3.5e6, "Pa", "(35) bara", 1e10),
    ("PARAMETERS", "AMPLIFICATION"): (-0.05, None, "(-0.05)", 0.0),
    ("PARAMETERS", "INTEGRALCONST"): (2.0, "min", "(120) s", 0.0),
    ("PARAMETERS", "DERIVATIVECONST"): (500.0, "ms", "(0.5) s", -1.0),
}


def _apply(text: str, **fields: object) -> str:
    operation = SetCaseValue(op="set_case_value", **fields)  # type: ignore[arg-type]
    after, _ = apply_owner_case_value(text, operation)
    prove_owner_edit(text, after, operation)
    return after


def test_every_listed_key_has_a_case_here() -> None:
    assert set(_CASES) == {(keyword, key) for keyword, keys in _ALLOWED.items() for key in keys}


@pytest.mark.parametrize(("keyword", "key"), _CASES)
def test_a_listed_key_is_converted_to_the_written_unit_and_changes_alone(keyword: str, key: str) -> None:
    value, unit, written, outside = _CASES[keyword, key]
    after = _apply(_EVERY_KEY, keyword=keyword, key=key, value=value, unit=unit)
    changes = changed_values(_EVERY_KEY, after)
    if changes:
        assert [(change.key, change.after) for change in changes] == [(key, written)]
    else:
        assert f"{key}={written}" in _EVERY_KEY  # the asked value is the one already written
    with pytest.raises(OwnerEditError) as refused:
        _apply(_EVERY_KEY, keyword=keyword, key=key, value=outside, unit=unit)
    assert refused.value.code == "out_of_range"


@pytest.mark.parametrize(("fields", "reason"), [
    ({"keyword": "PIPE", "key": "DIAMETER", "value": 1.0, "unit": "m"}, "not a value this edit may change"),
    ({"keyword": "WALL", "key": "THICKNESS", "value": 1.0, "unit": "mm"}, "not a value this edit may change"),
    ({"keyword": "INTEGRATION", "key": "STARTTIME", "value": 1.0, "unit": "s"}, "not a value this edit may change"),
    ({"keyword": "INITIALCONDITIONS", "key": "TEMPERATURE", "component": "FLOWPATH_2", "value": 1.0, "unit": "C"}, "not found"),
    ({"keyword": "VALVE", "key": "OPENING", "value": 1.0}, "not found"),
    ({"keyword": "HEATTRANSFER", "key": "TAMBIENT", "value": 5.0, "unit": "C"}, "written in 2 places"),
    ({"keyword": "SOURCE", "key": "MASSFLOW", "value": 1.0, "unit": "kg/s"}, "FEEDMASSFLOW"),
    ({"keyword": "RESERVOIRCONTACT", "key": "PRESSURE", "value": 40.0}, "without a unit"),
    ({"keyword": "RESERVOIRCONTACT", "key": "PRESSURE", "value": 40.0, "unit": "barg"}, "does not fit"),
    ({"keyword": "RESERVOIRCONTACT", "key": "PRESSURE", "value": 40.0, "unit": "C"}, "does not fit"),
])
def test_anything_else_is_refused_with_the_reason(fields: dict[str, object], reason: str) -> None:
    with pytest.raises(OwnerEditError) as refused:
        _apply(olga_text(), **fields)
    assert reason in str(refused.value)


def test_a_series_is_not_a_single_number() -> None:
    text = _EVERY_KEY.replace("MASSFLOW=36000 kg/h", "MASSFLOW=(1, 2) kg/h")
    with pytest.raises(OwnerEditError, match="not a single number"):
        _apply(text, keyword="SOURCE", key="MASSFLOW", value=1.0, unit="kg/h")
    assert ("SOURCE", "MASSFLOW") not in {(v.keyword, v.key) for v in owner_case_values(genkey_text.parse(text))}


@pytest.mark.parametrize("variant", VARIANTS)
def test_every_offered_row_can_be_made(tmp_path: Path, variant: str) -> None:
    source = tmp_path / "case.genkey"
    source.write_bytes(VARIANTS[variant])
    text, _ = genkey_text.decode(VARIANTS[variant])
    rows = [row for row in case_edit_table.editable_rows(source)["rows"] if row["field"] == "value"]
    assert {"INITIALCONDITIONS.INPRESSURE", "RESERVOIRCONTACT.PRESSURE", "SOURCE.TEMPERATURE"} <= {row["keyword"] for row in rows}
    assert "SOURCE.MASSFLOW" not in {row["keyword"] for row in rows}  # FEEDMASSFLOW stands beside it
    for row in rows:
        operation = {name: value for name, value in row["op"].items() if name != "op"}
        assert len(changed_values(text, _apply(text, **operation, value=row["value"] * 0.99))) == 1, row


def test_rows_show_the_value_as_the_file_writes_it(tmp_path: Path) -> None:
    source = tmp_path / "case.genkey"
    source.write_bytes(VARIANTS["table_days"])
    rows = {row["id"]: row for row in case_edit_table.editable_rows(source)["rows"]}
    assert rows["integration.end_time_s"]["written"] == "1 d"
    assert rows["flowpaths.FLOWPATH_1.pipes.Pipe-14.diameter_m"]["written"] == "330.2 mm"
    assert rows["flowpaths.FLOWPATH_1.pipes.RISER.length_m"]["written"] == "(20, 20) m"
    row = rows["values.FLOWPATH_2/RESERVOIRCONTACT Res-1.PRESSURE"]
    assert (row["value"], row["unit"]) == (35.0, "bara")


def test_an_unreadable_case_says_so(tmp_path: Path) -> None:
    source = tmp_path / "case.genkey"
    source.write_bytes(b"\xff\xfeC\x00A\x00S\x00E\x00")
    assert case_edit_table.editable_rows(source) | {"source_hash": ""} == {
        "source_hash": "", "marked": False, "rows": [], "reason": "unreadable",
    }
