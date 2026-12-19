"""The GENKEY reader: nothing is lost, every span is exact, unclear text is marked and never raises."""

from __future__ import annotations

import os
from pathlib import Path

import pytest

from olga_companion import genkey_text
from olga_style_cases import VARIANTS, olga_text


def _one(text: str) -> genkey_text.Statement:
    (statement,) = genkey_text.parse(text).statements
    return statement


def _check_spans(text: str) -> None:
    for statement in genkey_text.parse(text).statements:
        for value in statement.values:
            written = text[value.start:value.end]
            assert written and written == written.strip()
            for item in value.items:
                assert text[item.start:item.end] == item.text
                assert value.start <= item.start <= item.end <= value.end
                if item.number is not None:
                    assert float(item.text) == item.number


@pytest.mark.parametrize("variant", VARIANTS)
def test_every_case_is_written_back_byte_for_byte(variant: str) -> None:
    content = VARIANTS[variant]
    text, encoding = genkey_text.decode(content)
    assert encoding == ("cp949" if variant == "cp949" else "utf-8")
    assert text.encode(encoding) == content
    document = genkey_text.parse(text)
    assert all(statement.readable for statement in document.statements)
    assert document.statements[0].keyword == "OPTIONS" and document.statements[-1].keyword == "ENDCASE"
    _check_spans(text)


@pytest.mark.parametrize("content", [b"CASE\x00", "CASE".encode("utf-16"), b"CASE TITLE=\xff\xff"])
def test_bytes_that_cannot_be_written_back_are_refused(content: bytes) -> None:
    with pytest.raises(genkey_text.GenkeyTextError, match="case file"):
        genkey_text.decode(content)


def test_a_continued_pipe_is_read_whole_under_its_owner() -> None:
    document = genkey_text.parse(olga_text())
    pipes = [s for s in document.statements if s.keyword == "PIPE"]
    owners = [(s.component.tag, s.component.label, s.word("LABEL")) for s in pipes if s.component]
    assert owners == [
        ("FLOWPATH_1", "Sea Line", "Pipe-1"), ("FLOWPATH_1", "Sea Line", "Pipe-14"),
        ("FLOWPATH_1", "Sea Line", "RISER BASE"), ("FLOWPATH_1", "Sea Line", "RISER"),
        ("FLOWPATH_2", "Well-1", "Pipe-1"), ("FLOWPATH_2", "Well-1", "Pipe-14"),
    ]
    segments = pipes[1].get("LSEGMENT")
    assert segments is not None and segments.kind == "list" and segments.unit == "m"
    assert [item.number for item in segments.items] == [100.0, 100.0, 100.0]


@pytest.mark.parametrize(("written", "kind", "number", "unit"), [
    ("1 d", "number", 1.0, "d"), ("0 -", "number", 0.0, "-"), ("50%", "number", 50.0, "%"),
    ("-2.5E-06 kg/s-Pa", "number", -2.5e-06, "kg/s-Pa"), ("3 1/C", "number", 3.0, "1/C"),
    ("7", "number", 7.0, None), ("OPEN %", "word", None, None), ("1.2.3", "word", None, None),
    ("1e999 m", "word", None, None), ("(2:50)", "words", None, None),
])
def test_a_value_is_read_exactly_or_not_as_a_number(
    written: str, kind: str, number: float | None, unit: str | None
) -> None:
    value = _one(f"X A={written}, B=1").get("A")
    assert value is not None
    assert (value.kind, value.items[0].number, value.unit) == (kind, number, unit)


def test_a_key_after_a_space_starts_a_new_value() -> None:
    statement = _one("INTEGRATION ENDTIME=10 s MAXDT=2 s")
    assert [(v.key, v.items[0].number, v.unit) for v in statement.values] == [("ENDTIME", 10.0, "s"), ("MAXDT", 2.0, "s")]


def test_comments_are_skipped_but_not_inside_quotes() -> None:
    statement = _one('CASE TITLE="a ! b", N=1 ! was N=9')
    assert statement.word("TITLE") == "a ! b"
    assert [value.key for value in statement.values] == ["TITLE", "N"]


@pytest.mark.parametrize("text", [
    'PIPE LABEL="open, DIAMETER=1 m', "PIPE A=1, \\\n! note\n B=2", "PIPE A=1, \\\n\n", "PIPE A=1, \\",
    "PIPE A=(1, 2", "PIPE A=", "PIPE A=1, loose", "= 3",
])
def test_unclear_statements_are_marked(text: str) -> None:
    statement = genkey_text.parse(text).statements[0]
    assert statement.readable is False and statement.get("A") is None


def test_a_key_written_twice_has_no_single_value() -> None:
    assert _one("PIPE A=1, A=2").get("A") is None


def test_nothing_after_endcase_is_read() -> None:
    assert [s.keyword for s in genkey_text.parse("CASE A=1\nENDCASE\nPIPE A=2\n").statements] == ["CASE", "ENDCASE"]


def test_cut_or_damaged_text_never_raises() -> None:
    text = olga_text()
    for cut in range(0, len(text), 11):
        _check_spans(text[:cut])
        _check_spans(text[cut:])
    for mark in ('"', "(", ")", "=", ",", "\\", "!", "\r"):
        for at in range(0, len(text), 97):
            _check_spans(text[:at] + mark + text[at:])


_REAL = os.environ.get("OLGA_REAL_CASES")


@pytest.mark.skipif(not _REAL, reason="OLGA_REAL_CASES does not name a folder of real cases")
def test_real_cases_are_written_back_byte_for_byte() -> None:
    cases = sorted(Path(_REAL or "").glob("*.genkey"))
    assert cases
    for path in cases:
        content = path.read_bytes()
        text, encoding = genkey_text.decode(content)
        assert text.encode(encoding) == content
        _check_spans(text)
        unclear = [s.keyword for s in genkey_text.parse(text).statements if not s.readable]
        assert not unclear, (path.name, unclear)
