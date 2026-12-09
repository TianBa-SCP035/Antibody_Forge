"""从上传的 ELISA Excel 抽出 8×12 吸光度，只给检测单预览。不读效价库。"""

import csv
import io
import math
import re
from typing import Any

from openpyxl import load_workbook

PLATE_ROWS = "ABCDEFGH"
_SHEET_NAME = re.compile(r"吸光度\s*(\d+)")
_WAVELENGTH = re.compile(r"波长[：:]\s*(\d+)\s*nm", re.I)


def _cell_str(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, bool):
        return str(value)
    if isinstance(value, float):
        if not math.isfinite(value):
            return ""
        if value.is_integer():
            return str(int(value))
    if isinstance(value, int):
        return str(value)
    return str(value).strip().strip('"')


def _parse_od(value: Any) -> float | None:
    if value is None or value == "":
        return None
    if isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        try:
            val = float(value)
        except (ValueError, OverflowError):
            return None
        return val if math.isfinite(val) else None
    raw = _cell_str(value)
    if not raw:
        return None
    try:
        val = float(raw)
    except (ValueError, OverflowError):
        return None
    return val if math.isfinite(val) else None


def _wavelength(rows: list[list[Any]]) -> int | None:
    for row in rows[:20]:
        if not row:
            continue
        match = _WAVELENGTH.search(_cell_str(row[0]))
        if match:
            return int(match.group(1))
    return None


def extract_matrix(rows: list[list[Any]]) -> list[list[float | None]] | None:
    """按 A–H、1–12 取吸光度。空孔留空，不写成 0。"""
    from_row = 0
    stop_row = len(rows)
    for index, row in enumerate(rows):
        first = _cell_str(row[0] if row else None)
        if first == "吸光值":
            from_row = index
        if first in {"样品", "已计算"}:
            stop_row = min(stop_row, index)
    column_start = 1
    for row in rows[from_row:stop_row]:
        if not row:
            continue
        for start in range(4):
            left = _cell_str(row[start] if start < len(row) else None)
            right = _cell_str(row[start + 11] if start + 11 < len(row) else None)
            if left == "1" and right == "12":
                column_start = start
    matrix: list[list[float | None]] = [[None] * 12 for _ in range(8)]
    found = False
    for row in rows[from_row:stop_row]:
        if not row:
            continue
        label = _cell_str(row[0]).upper()
        if len(label) != 1 or label not in PLATE_ROWS:
            continue
        row_index = ord(label) - 65
        for column in range(12):
            index = column_start + column
            value = _parse_od(row[index] if index < len(row) else None)
            if value is not None:
                matrix[row_index][column] = value
                found = True
    return matrix if found else None


def _sheet(index: int, label: str, rows: list[list[Any]], matrix: list[list[float | None]]) -> dict[str, Any]:
    return {
        "index": index,
        "label": label,
        "wavelength": _wavelength(rows),
        "matrix": matrix,
    }


def parse_elisa_bytes(content: bytes, filename: str) -> dict[str, Any] | None:
    """解析成功返回主表和全部吸光度页。认不出就返回 None，文件仍可下载。"""
    name = (filename or "").lower()
    sheets: list[dict[str, Any]] = []
    if name.endswith(".csv"):
        try:
            text = content.decode("utf-8-sig", errors="replace")
            rows = [list(row) for row in csv.reader(io.StringIO(text))]
            matrix = extract_matrix(rows)
            if matrix:
                sheets.append(_sheet(1, "吸光度 1", rows, matrix))
        except (csv.Error, Exception):
            return None
    elif name.endswith(".xlsx"):
        workbook = None
        try:
            workbook = load_workbook(io.BytesIO(content), data_only=True, read_only=True)
            named: list[dict[str, Any]] = []
            fallback: list[tuple[str, list[list[Any]], list[list[float | None]]]] = []
            for worksheet in workbook.worksheets:
                raw_rows = [
                    list(row)
                    for row in worksheet.iter_rows(max_row=501, max_col=41, values_only=True)
                ]
                if len(raw_rows) > 500 and any(_cell_str(val) != "" for val in raw_rows[500]):
                    return None
                if any(len(row) > 40 and _cell_str(row[40]) != "" for row in raw_rows):
                    return None
                rows = [row[:40] for row in raw_rows[:500]]
                matrix = extract_matrix(rows)
                if not matrix:
                    continue
                title = (worksheet.title or "").strip()
                match = _SHEET_NAME.search(title)
                if match:
                    named.append(_sheet(int(match.group(1)), title, rows, matrix))
                else:
                    fallback.append((title or "吸光度 1", rows, matrix))
            if named:
                sheets = sorted(named, key=lambda item: item["index"])
            elif fallback:
                title, rows, matrix = fallback[0]
                sheets = [_sheet(1, title, rows, matrix)]
        except Exception:
            return None
        finally:
            if workbook is not None:
                try:
                    workbook.close()
                except Exception:
                    pass
    if not sheets:
        return None
    primary = next((item for item in sheets if item["index"] == 1), sheets[0])
    return {
        "wavelength": primary["wavelength"],
        "matrix": primary["matrix"],
        "sheets": sheets,
    }
