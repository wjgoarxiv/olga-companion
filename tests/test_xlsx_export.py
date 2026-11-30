"""A minimal Excel workbook written with the standard library: numbers stay numbers, text stays
text, every sheet opens, and nothing is overwritten."""

from __future__ import annotations

import zipfile
from pathlib import Path

import pytest

from olga_companion.pipe_table import _xlsx_rows
from olga_companion.xlsx_export import write_xlsx


def test_a_workbook_round_trips_numbers_and_text(tmp_path: Path) -> None:
    out = tmp_path / "book.xlsx"
    write_xlsx(out, [("Trend", [["time_s", "PT@OUTLET"], [0.0, 5e6], [3600, 5.12e6]])])
    rows, missing, sheet = _xlsx_rows(out, None)
    assert sheet == "Trend"
    assert rows == [["time_s", "PT@OUTLET"], [0.0, 5e6], [3600.0, 5.12e6]]
    assert missing == set()


def test_each_sheet_is_readable_by_name_and_text_is_escaped(tmp_path: Path) -> None:
    out = tmp_path / "book.xlsx"
    write_xlsx(out, [("A", [["x"]]), ("B & <C>", [["a < b & \"c\"", None, 1.5], ["관 길이", True]])])
    rows, _, sheet = _xlsx_rows(out, "B & <C>")
    assert sheet == "B & <C>"
    assert rows[0][0] == "a < b & \"c\"" and rows[0][2] == 1.5
    assert rows[1][0] == "관 길이"
    with zipfile.ZipFile(out) as archive:
        assert archive.testzip() is None
        assert "[Content_Types].xml" in archive.namelist()


def test_the_writer_refuses_bad_input_and_never_overwrites(tmp_path: Path) -> None:
    out = tmp_path / "book.xlsx"
    out.write_bytes(b"keep")
    with pytest.raises(FileExistsError):
        write_xlsx(out, [("A", [[1]])])
    assert out.read_bytes() == b"keep"
    with pytest.raises(ValueError, match="sheet"):
        write_xlsx(tmp_path / "none.xlsx", [])
    with pytest.raises(ValueError, match="sheet name"):
        write_xlsx(tmp_path / "bad.xlsx", [("a/b", [[1]])])
    with pytest.raises(ValueError, match="finite"):
        write_xlsx(tmp_path / "nan.xlsx", [("A", [[float("nan")]])])
    assert not (tmp_path / "nan.xlsx").exists()
