"""A result export can also be saved as an Excel workbook (.xlsx) next to its CSV.

The workbook is opt-in, holds the same rows with numbers as numeric cells, and the CSV stays
byte-for-byte what it was without it.
"""
from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

import olga_companion.sidecar as sidecar_module
from olga_companion import result_csv_exports
from olga_companion.genkey_static import CommandResult, file_sha256
from olga_companion.pipe_table import _xlsx_rows


def _selected(tmp_path: Path, **options: Any) -> dict[str, Any]:
    source = tmp_path / "case.tpl"
    source.parent.mkdir(parents=True, exist_ok=True)
    source.write_bytes(b"source")
    series = {
        "variable": "PT", "position": "B", "unit": "bar", "time_unit": "s",
        "time": [0.0, 1.0], "values": [1.5, 2.5], "analysis": {}, "view": {},
    }
    return result_csv_exports.export_selected_series_csv(
        str(source), "PT", "B",
        value_unit=None, time_unit=None, quantity_kind="point", range_spec=None,
        resolve_result=Path, hash_file=file_sha256,
        exports_root=lambda: tmp_path / "exports",
        series_reader=lambda *_a, **_view: series,
        **options,
    )


def test_a_selected_series_workbook_holds_the_csv_rows_as_numbers(tmp_path: Path) -> None:
    plain = _selected(tmp_path / "a")
    assert plain["xlsx"] is None
    booked = _selected(tmp_path / "b", workbook=True)
    assert Path(booked["csv"]).read_bytes() == Path(plain["csv"]).read_bytes()
    workbook = Path(booked["xlsx"])
    assert workbook.suffix == ".xlsx" and workbook.parent == Path(booked["csv"]).parent
    assert (booked["download_path"], booked["download_name"]) == (str(workbook), workbook.name)
    rows, _, sheet = _xlsx_rows(workbook, None)
    assert (sheet, rows) == ("Series", [["time_s", "PT@B"], [0.0, 1.5], [1.0, 2.5]])
    assert booked["source_mutated"] is False


def test_a_profile_workbook_keeps_text_cells_and_reads_past_the_bom(tmp_path: Path) -> None:
    source = tmp_path / "case.ppl"
    source.write_bytes(b"source")

    def fake_tool(_key: str, args: list[str], **_kwargs: Any) -> CommandResult:
        Path(args[args.index("-o") + 1]).write_bytes(b"\xef\xbb\xbfposition_m,HOL\n10.0,0.4\n30.0,n/a\n")
        return CommandResult(script="data_exporter", args=args, exit_code=0, stdout="", stderr="", timed_out=False, elapsed_ms=1)

    exported = result_csv_exports.extract_csv(
        str(source), ["HOL"], "MAIN", None,
        resolve_result=Path, hash_file=file_sha256,
        exports_root=lambda: tmp_path / "exports",
        require_tokens=lambda values, _kind: values,
        run_tool=fake_tool, result_scripts={},
        workbook=True,
    )
    assert exported["ok"] is True
    rows, _, sheet = _xlsx_rows(Path(exported["xlsx"]), None)
    assert (sheet, rows) == ("Profile", [["position_m", "HOL"], [10.0, 0.4], [30.0, "n/a"]])


@pytest.mark.parametrize(
    ("body", "target"),
    [
        ({"path": "case.tpl", "variables": ["PT"], "position": "B"}, "export_selected_series_csv"),
        ({"path": "case.ppl", "variables": ["HOL"], "branch": "MAIN"}, "extract_csv"),
    ],
)
def test_route_forwards_the_workbook_choice(monkeypatch: pytest.MonkeyPatch, body: dict, target: str) -> None:
    seen: dict[str, Any] = {}

    def fake(*_args: Any, **kwargs: Any) -> dict[str, Any]:
        seen["kwargs"] = kwargs
        return {"ok": True}

    monkeypatch.setattr(sidecar_module, target, fake)
    client = TestClient(sidecar_module.app)
    assert client.post("/api/results/extract-csv", json=body).status_code == 200
    assert seen["kwargs"]["workbook"] is False
    assert client.post("/api/results/extract-csv", json={**body, "workbook": True}).status_code == 200
    assert seen["kwargs"]["workbook"] is True


def test_the_chat_tool_hands_back_the_workbook_as_an_xlsx_receipt(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from olga_companion.agent import result_artifact_tools, tool_read_tools
    from olga_companion.agent.tool_validation import PathBindings

    source = tmp_path / "source.tpl"
    source.write_bytes(b"stable result")
    exports = tmp_path / "exports"
    folder = exports / "results" / "request"
    folder.mkdir(parents=True)
    (folder / "export.csv").write_bytes(b"time_s,PT\n0,1\n")
    seen: dict[str, Any] = {}

    def fake_extract(*_args: Any, **kwargs: Any) -> dict[str, Any]:
        seen.update(kwargs)
        book = result_csv_exports._workbook_beside(folder / "export.csv", "Trend")
        return {"ok": True, "csv": str(folder / "export.csv"), "xlsx": str(book), "source_sha256_before": file_sha256(source)}

    monkeypatch.setattr(result_artifact_tools.result_artifacts, "exports_root", lambda: exports)
    monkeypatch.setattr(result_artifact_tools.workspace, "context_generation", lambda: 3)
    monkeypatch.setattr(result_artifact_tools.results, "extract_csv", fake_extract)
    paths = PathBindings(input_file=lambda value, _s: value, result_file=lambda _v: str(source), set_active_case=lambda _v: None)
    receipt = tool_read_tools.results_csv({"path": "workspace:source.tpl", "variables": ["PT"], "workbook": True}, paths)
    assert seen == {"workbook": True}
    assert (receipt["kind"], receipt["mime"]) == ("xlsx", "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
    assert receipt["suggested_filename"] == "export.xlsx"
    assert str(tmp_path) not in str(receipt)


def test_a_comparison_can_be_saved_as_a_workbook(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from olga_companion import reports

    ppl = Path(__file__).parent / "fixtures" / "results" / "eval_case.ppl"
    monkeypatch.setattr(reports, "exports_root", lambda: tmp_path / "exports")
    result = reports.compare_cases([str(ppl), str(ppl)], labels=["a", "b"], variables=["HOL"], branch="Pipeline", workbook=True)
    rows, _, sheet = _xlsx_rows(Path(result["xlsx"]), None)
    assert sheet == "Comparison"
    assert rows[0][:4] == ["label", "file", "variable", "branch"]
    assert [row[0] for row in rows[1:]] == ["a", "b"]
    assert Path(result["xlsx"]).is_relative_to(tmp_path / "exports")
    assert reports.compare_cases([str(ppl), str(ppl)], variables=["HOL"], branch="Pipeline")["xlsx"] is None
