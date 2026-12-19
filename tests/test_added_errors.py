"""An edit is judged by the errors it adds; the rules accept the cases OLGA runs and no more."""

from __future__ import annotations

import re
import sys
from pathlib import Path

import pytest

from olga_companion.case_compiler_toolkit import validator_errors
from olga_companion.case_transactions import ValidatorFindings
from olga_style_cases import VARIANTS, feed_text, olga_text

sys.path.insert(0, str(Path(__file__).parents[1] / "resources" / "olga-toolkit" / "scripts"))
# The toolkit folder ships as it is, so importing from it must leave no compiled files there.
_keep_bytecode = sys.dont_write_bytecode
sys.dont_write_bytecode = True
try:
    from genkey_parser import GenkeyParser  # noqa: E402
    from genkey_validator import GenkeyValidator  # noqa: E402
finally:
    sys.dont_write_bytecode = _keep_bytecode


def _report(tmp_path: Path, content: bytes | str) -> str:
    case = tmp_path / "case.genkey"
    case.write_bytes(content.encode("utf-8") if isinstance(content, str) else content)
    validator = GenkeyValidator(GenkeyParser(str(case)))
    validator.validate()
    return validator.summary()


def _rules(tmp_path: Path, content: bytes | str) -> set[str]:
    return set(re.findall(r"^\[(\w+)\]", _report(tmp_path, content), re.MULTILINE))


def _findings(*errors: tuple[str, str]) -> ValidatorFindings:
    return ValidatorFindings(tuple(e[0] for e in errors), (), 0, tuple(e[1] for e in errors))


@pytest.mark.parametrize("variant", VARIANTS)
def test_a_case_laid_out_by_olga_has_no_error(tmp_path: Path, variant: str) -> None:
    assert validator_errors(_report(tmp_path, VARIANTS[variant])) == ()


def test_a_case_nothing_feeds_still_needs_a_pressure(tmp_path: Path) -> None:
    text = re.sub(r" (SOURCE|RESERVOIRCONTACT) LABEL=[^\r]*\\\r\n[^\r]*\r\n", "", olga_text())
    assert "SOURCE" not in text and "RESERVOIRCONTACT" not in text
    assert "B001" in _rules(tmp_path, text)


def test_a_feed_file_needs_compositional_tracking(tmp_path: Path) -> None:
    assert "G002" not in _rules(tmp_path, feed_text())
    assert "G002" in _rules(tmp_path, olga_text(files="FEEDFILE=./fluid.mfl"))
    assert "G002" in _rules(tmp_path, olga_text(files="RESTARTFILE=./x.rsw", compositional="ON"))


@pytest.mark.parametrize(("maxdt", "mindt", "wrong"), [
    ("1 s", "100 ms", False), ("100 ms", "1 s", True), ("1 min", "30 s", False), ("1 s", "1 min", True),
])
def test_time_steps_are_compared_in_seconds(tmp_path: Path, maxdt: str, mindt: str, wrong: bool) -> None:
    text = olga_text(replace={"MAXDT=1 s": f"MAXDT={maxdt}", "MINDT=0.001 s": f"MINDT={mindt}"})
    assert ("S006" in _rules(tmp_path, text)) is wrong


def test_an_end_time_in_hours_is_after_a_start_in_seconds(tmp_path: Path) -> None:
    assert "S002" not in _rules(tmp_path, olga_text(end_time="1 h", replace={"STARTTIME=0 s": "STARTTIME=60 s"}))
    assert "S002" in _rules(tmp_path, olga_text(end_time="1 min", replace={"STARTTIME=0 s": "STARTTIME=90 s"}))


def test_a_wrong_section_count_is_still_an_error_with_its_place(tmp_path: Path) -> None:
    errors = validator_errors(_report(tmp_path, olga_text(replace={"NSEGMENT=3": "NSEGMENT=4"})))
    assert errors and all(line.startswith("[") and place for line, place in errors)
    assert any("Pipe-14" in line for line, _ in errors)


def test_only_new_errors_count_as_added() -> None:
    old = _findings(("[X014] spans 120 m", "L / P1"), ("[X014] spans 90 m", "L / P2"))
    assert old.added_to(old) == ()
    # The same error with another number is still the old one.
    assert _findings(("[X014] spans 130 m", "L / P1")).added_to(old) == ()
    assert _findings(("[X014] spans 5 m", "L / P3")).added_to(old) == ("[X014] spans 5 m",)
    assert _findings(("[X013] count", "L / P1")).added_to(old) == ("[X013] count",)
    twice = _findings(("[X014] a", "L / P1"), ("[X014] b", "L / P1"))
    assert twice.added_to(old) == ("[X014] b",)
