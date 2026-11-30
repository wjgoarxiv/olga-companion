from __future__ import annotations

import csv
import math
import uuid
from collections.abc import Callable
from pathlib import Path
from typing import Any

from .genkey_static import CommandResult, OlgaInputError
from .result_export_paths import ExportsRoot, create_export_dir, safe_export_token
from .result_provenance import ensure_result_source_unchanged
from .xlsx_export import Cell, write_xlsx

HashFile = Callable[[Path], str]
ResolveResult = Callable[[str], Path]
RunTool = Callable[..., CommandResult]
SeriesReader = Callable[..., dict[str, Any]]
TokenValidator = Callable[[list[str], str], list[str]]

_UTF8_BOM = b"\xef\xbb\xbf"


def _cell(text: str) -> Cell:
    try:
        number = float(text)
    except ValueError:
        return text
    return number if math.isfinite(number) else text


def _workbook_beside(csv_path: Path, sheet: str) -> Path:
    """The CSV's rows as a .xlsx sibling, numbers as numeric cells."""
    with csv_path.open(encoding="utf-8-sig", newline="") as handle:
        rows = [[_cell(text) for text in row] for row in csv.reader(handle)]
    return write_xlsx(csv_path.with_suffix(".xlsx"), [(sheet, rows)])


def export_selected_series_csv(
    path_value: str,
    variable: str,
    position: str,
    *,
    value_unit: str | None,
    time_unit: str | None,
    quantity_kind: str,
    range_spec: dict[str, Any] | None,
    resolve_result: ResolveResult,
    hash_file: HashFile,
    exports_root: ExportsRoot,
    series_reader: SeriesReader,
    excel_bom: bool = False,
    workbook: bool = False,
) -> dict[str, Any]:
    """Export exactly one validated position-selected series; excel_bom starts it with a UTF-8 BOM
    and workbook adds the same rows as an .xlsx sibling, which then becomes the download."""
    path = resolve_result(path_value)
    before = hash_file(path)
    view_requested = (
        value_unit is not None
        or time_unit is not None
        or quantity_kind != "point"
        or range_spec is not None
    )
    requested_value_unit = value_unit
    requested_time_unit = time_unit
    if view_requested:
        series = series_reader(
            path_value,
            variable,
            position,
            value_unit=value_unit,
            time_unit=time_unit,
            quantity_kind=quantity_kind,
            range_spec=range_spec,
        )
    else:
        series = series_reader(path_value, variable, position)
    times = series.get("time")
    values = series.get("values")
    if not isinstance(times, list) or not isinstance(values, list) or len(times) != len(values):
        raise OlgaInputError("Selected result series has inconsistent time and value rows.")

    out_dir = create_export_dir(exports_root)
    safe_variable = safe_export_token(variable, "variable")
    safe_position = safe_export_token(series.get("position") or position, "position")
    series_label = f"{safe_variable}@{safe_position}"
    csv_path = out_dir / f"selected-series-{safe_variable}-{safe_position}-{uuid.uuid4().hex}.csv"
    resolved_time_unit = series.get("time_unit")
    time_header = f"time_{resolved_time_unit}" if resolved_time_unit else "time"
    with csv_path.open("w", encoding="utf-8-sig" if excel_bom else "utf-8", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow([time_header, series_label])
        writer.writerows(zip(times, values, strict=True))
    xlsx_path = _workbook_beside(csv_path, "Series") if workbook else None
    download = xlsx_path or csv_path

    after = ensure_result_source_unchanged(path, before, hash_file, discard_root=out_dir)
    provenance = {
        "kind": "selected_series",
        "source_path": str(path),
        "source_sha256": before,
        "variable": variable,
        "requested_position": position,
        "position": series.get("position"),
        "unit": series.get("unit"),
        "time_unit": resolved_time_unit,
        "safe_variable": safe_variable,
        "safe_position": safe_position,
    }
    if view_requested:
        provenance["view"] = {
            "value_unit": requested_value_unit,
            "time_unit": requested_time_unit,
            "quantity_kind": quantity_kind,
            "range": range_spec or {"mode": "full"},
        }
    return {
        "path": str(path),
        "ok": True,
        "csv": str(csv_path),
        "xlsx": str(xlsx_path) if xlsx_path else None,
        "download_path": str(download),
        "download_name": download.name,
        "series_label": series_label,
        "variable": series.get("variable") or variable,
        "position": series.get("position"),
        "unit": series.get("unit"),
        "time_unit": resolved_time_unit,
        "view": series.get("view"),
        "row_count": len(times),
        "excel_bom": excel_bom,
        "provenance": provenance,
        "source_sha256_before": before,
        "source_sha256_after": after,
        "source_mutated": before != after,
    }


def extract_csv(
    path_value: str,
    variables: list[str],
    branch: str | None,
    timestep: float | None,
    *,
    resolve_result: ResolveResult,
    hash_file: HashFile,
    exports_root: ExportsRoot,
    require_tokens: TokenValidator,
    run_tool: RunTool,
    result_scripts: dict[str, str],
    excel_bom: bool = False,
    workbook: bool = False,
) -> dict[str, Any]:
    path = resolve_result(path_value)
    names = require_tokens(variables, "variable")
    before = hash_file(path)
    out_dir = create_export_dir(exports_root)
    csv_path = out_dir / "export.csv"
    args = [str(path), "--variables", ",".join(names), "-o", str(csv_path)]
    if branch:
        args.extend(["--branch", require_tokens([branch], "branch")[0]])
    if timestep is not None:
        args.extend(["--timestep", str(timestep)])
    command = run_tool("data_exporter", args, names=result_scripts)
    ok = command.exit_code == 0 and csv_path.exists()
    if ok and excel_bom:
        data = csv_path.read_bytes()
        if not data.startswith(_UTF8_BOM):
            csv_path.write_bytes(_UTF8_BOM + data)
    xlsx_path = _workbook_beside(csv_path, "Profile" if path.suffix.lower() == ".ppl" else "Trend") if ok and workbook else None
    after = ensure_result_source_unchanged(path, before, hash_file, discard_root=out_dir)
    return {
        "path": str(path),
        "ok": ok,
        "csv": str(csv_path) if ok else None,
        "xlsx": str(xlsx_path) if xlsx_path else None,
        "excel_bom": excel_bom,
        "command": command.to_dict(),
        "source_sha256_before": before,
        "source_sha256_after": after,
        "source_mutated": before != after,
    }
