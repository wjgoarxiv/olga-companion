"""One value of a GENKEY text is replaced exactly, or the change is refused with what to do instead."""

from __future__ import annotations

import pytest

from olga_companion import genkey_text
from olga_companion.case_changes import replaced_values
from olga_companion.genkey_edit import GenkeyEditError, GenkeyTargetMissing, find_value, set_value, written_value
from olga_style_cases import olga_text

_PLAIN_FEED = {"FEEDNAME=Feed, FEEDMASSFLOW=123456.7 kg/h": "FEEDNAME=Feed"}


@pytest.mark.parametrize(("target", "value", "shown"), [
    (("INTEGRATION", "ENDTIME"), "2 d", ("INTEGRATION/ENDTIME", "1 d", "2 d")),
    (("integration", "endtime"), "36 h", ("INTEGRATION/ENDTIME", "1 d", "36 h")),
    (("PIPE", "LSEGMENT", "RISER"), "(15, 25) m", ("FLOWPATH_1/PIPE RISER/LSEGMENT", "(20, 20) m", "(15, 25) m")),
    (("PIPE", "DIAMETER", "pipe-14", "flowpath_2"), "250 mm", ("FLOWPATH_2/PIPE Pipe-14/DIAMETER", "200 mm", "250 mm")),
    (("PIPE", "DIAMETER", "Pipe-14", "Well-1"), "9.625 in", ("FLOWPATH_2/PIPE Pipe-14/DIAMETER", "200 mm", "9.625 in")),
    (("SOURCE", "MASSFLOW"), "136986.301369863 kg/h",
     ("FLOWPATH_1/SOURCE FEED/MASSFLOW", "123456.7 kg/h", "136986.301369863 kg/h")),
    (("FILES", "PVTFILE"), "./other.tab", ("FILES/PVTFILE", "./fluid.tab", "./other.tab")),
    (("CASE", "TITLE"), "New name", ("CASE/TITLE", '"Synthetic line and well"', '"New name"')),
    (("INITIALCONDITIONS", "VOIDFRACTION"), "0.5", ("FLOWPATH_1/INITIALCONDITIONS/VOIDFRACTION", "0 -", "0.5 -")),
])
def test_exactly_one_value_changes(target: tuple[str, ...], value: str, shown: tuple[str, str, str]) -> None:
    before = olga_text(replace=_PLAIN_FEED)
    keyword, key, *names = target
    after = set_value(before, keyword, key, value, *names)
    assert [(change.path, change.before, change.after) for change in replaced_values(before, after)] == [shown]


@pytest.mark.parametrize(("target", "value", "reason"), [
    (("INTEGRATION", "ENDTIME"), "200000", 'for example "200000 d"'),
    (("INTEGRATION", "ENDTIME"), "2 bara", "another quantity"),
    (("INTEGRATION", "ENDTIME"), "soon", "not a number"),
    (("INTEGRATION", "ENDTIME"), "(1, 2) d", "single number"),
    (("MATERIAL", "DENSITY"), "7850 m", "another quantity"),
    (("INITIALCONDITIONS", "VOIDFRACTION"), "5 m", "another quantity"),
    (("INTEGRATION", "ENDTIME"), "2 d, MAXDT=5 s", "not"),
    (("INTEGRATION", "ENDTIME"), "2 d ! note", "one line"),
    (("INTEGRATION", "ENDTIME"), "2 d\nPIPE X=1", "one line"),
    (("CASE", "TITLE"), 'a" b', "not one GENKEY value"),
    (("WALL", "THICKNESS"), "20 mm", "whole new list"),
    (("PIPE", "DIAMETER"), "250 mm", "written in 6 places"),
    (("PIPE", "DIAMETER", "Pipe-14"), "250 mm", "FLOWPATH_1/PIPE Pipe-14, FLOWPATH_2/PIPE Pipe-14"),
    (("SOURCE", "MASSFLOW"), "1 kg/s", "FEEDMASSFLOW=123456.7 kg/h"),
    (("SOURCE", "FEEDMASSFLOW"), "1 kg/s", "MASSFLOW=123456.7 kg/h"),
])
def test_a_change_that_is_not_exact_is_refused(target: tuple[str, ...], value: str, reason: str) -> None:
    keyword, key, *names = target
    with pytest.raises(GenkeyEditError) as refused:
        set_value(olga_text(), keyword, key, value, *names)
    assert reason in str(refused.value)


def test_a_value_that_is_not_written_is_missing_not_added() -> None:
    for target in (("INTEGRATION", "NOSUCH", "1 s"), ("PIPE", "DIAMETER", "1 m", "Pipe-99"), ("NOSUCH", "X", "1")):
        with pytest.raises(GenkeyTargetMissing):
            set_value(olga_text(), *target)


def test_a_value_in_a_comment_is_not_the_one_changed() -> None:
    before = olga_text(replace={"DTSTART=0.001 s\n": "DTSTART=0.001 s ! was ENDTIME=9 s\n"})
    assert "! was ENDTIME=9 s" in set_value(before, "INTEGRATION", "ENDTIME", "2 d")


# A comment line inside a continued statement: whether OLGA reads on after it is not known.
_UNCLEAR = {"LABEL=\"Pipe-14\", WALL=MadeUpW, NSEGMENT=2, LSEGMENT=(50, 50) m, \\\n":
            "LABEL=\"Pipe-14\", WALL=MadeUpW, NSEGMENT=2, LSEGMENT=(50, 50) m, \\\n! note\n"}


def test_a_statement_that_cannot_be_read_still_counts_as_a_second_place() -> None:
    with pytest.raises(GenkeyEditError, match="written in 2 places"):
        set_value(olga_text(replace=_UNCLEAR), "PIPE", "DIAMETER", "250 mm", "Pipe-14")


def test_the_shown_value_leaves_out_a_comment_inside_it() -> None:
    text = olga_text(replace={"LSEGMENT=(120, \\\n": "LSEGMENT=(120, \\ ! first part\n"})
    _, value = find_value(genkey_text.parse(text), "PIPE", "LSEGMENT", "Pipe-1", "FLOWPATH_1")
    assert written_value(text, value) == "(120, 180) m"
