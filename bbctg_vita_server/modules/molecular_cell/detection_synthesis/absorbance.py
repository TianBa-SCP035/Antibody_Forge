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
_WELL_LABEL = re.compile(r"^(NC|ISO|PC\d*)$", re.I)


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


def _label_at(rows: list[list[Any]], merges: list[tuple[int, int, int, int]], row_index: int, col_index: int) -> str:
    for min_row, min_col, max_row, max_col in merges:
        if min_row - 1 <= row_index <= max_row - 1 and min_col - 1 <= col_index <= max_col - 1:
            src_row = min_row - 1
            src_col = min_col - 1
            if 0 <= src_row < len(rows) and 0 <= src_col < len(rows[src_row]):
                return _cell_str(rows[src_row][src_col])
            return ""
    if 0 <= row_index < len(rows) and 0 <= col_index < len(rows[row_index]):
        return _cell_str(rows[row_index][col_index])
    return ""


def _header_labels(
    rows: list[list[Any]],
    merges: list[tuple[int, int, int, int]],
    header_index: int,
    column_start: int,
) -> list[str]:
    """1–12 上面几行里，写成 NC / ISO / PC 的表头。合并格盖住的列都算。

    这些字标的是 A 行那一孔，不是整列。对照板上 NC 盖住第 2、3 列，就是 A2、A3。
    """
    blank = [""] * 12
    if header_index <= 0:
        return blank
    for offset in range(1, 4):
        row_index = header_index - offset
        if row_index < 0:
            break
        found = [""] * 12
        any_label = False
        for well in range(12):
            text = _label_at(rows, merges, row_index, column_start + well)
            if _WELL_LABEL.fullmatch(text):
                found[well] = text.upper()
                any_label = True
        if any_label:
            return found
    return blank


def extract_plate(
    rows: list[list[Any]],
    merges: list[tuple[int, int, int, int]] | None = None,
) -> tuple[list[list[float | None]] | None, list[str]]:
    """按 A–H、1–12 取吸光度和表头。空孔留空，不写成 0。认不出矩阵时表头也空。"""
    used = list(merges or [])
    from_row = 0
    stop_row = len(rows)
    for index, row in enumerate(rows):
        first = _cell_str(row[0] if row else None)
        if first == "吸光值":
            from_row = index
        if first in {"样品", "已计算"}:
            stop_row = min(stop_row, index)
    column_start = 1
    header_index = None
    for index, row in enumerate(rows[from_row:stop_row], start=from_row):
        if not row:
            continue
        for start in range(4):
            left = _cell_str(row[start] if start < len(row) else None)
            right = _cell_str(row[start + 11] if start + 11 < len(row) else None)
            if left == "1" and right == "12":
                column_start = start
                header_index = index
    matrix: list[list[float | None]] = [[None] * 12 for _ in range(8)]
    found = False
    for row in rows[from_row:stop_row]:
        if not row:
            continue
        label = ""
        for index in (0, column_start - 1):
            if index < 0 or index >= len(row):
                continue
            candidate = _cell_str(row[index]).upper()
            if len(candidate) == 1 and candidate in PLATE_ROWS:
                label = candidate
                break
        if not label:
            continue
        row_index = ord(label) - 65
        for column in range(12):
            index = column_start + column
            value = _parse_od(row[index] if index < len(row) else None)
            if value is not None:
                matrix[row_index][column] = value
                found = True
    if not found:
        return None, [""] * 12
    headers = _header_labels(rows, used, header_index, column_start) if header_index is not None else [""] * 12
    return matrix, headers


def extract_matrix(rows: list[list[Any]]) -> list[list[float | None]] | None:
    matrix, _headers = extract_plate(rows)
    return matrix


def _sheet(
    index: int,
    label: str,
    rows: list[list[Any]],
    matrix: list[list[float | None]],
    headers: list[str],
) -> dict[str, Any]:
    return {
        "index": index,
        "label": label,
        "wavelength": _wavelength(rows),
        "matrix": matrix,
        "headers": headers,
    }


def _merges(worksheet: Any) -> list[tuple[int, int, int, int]]:
    ranges = getattr(getattr(worksheet, "merged_cells", None), "ranges", None)
    if not ranges:
        return []
    return [(item.min_row, item.min_col, item.max_row, item.max_col) for item in ranges]


def parse_elisa_bytes(content: bytes, filename: str) -> dict[str, Any] | None:
    """解析成功返回主表和全部吸光度页。认不出就返回 None，文件仍可下载。"""
    name = (filename or "").lower()
    sheets: list[dict[str, Any]] = []
    if name.endswith(".csv"):
        try:
            text = content.decode("utf-8-sig", errors="replace")
            rows = [list(row) for row in csv.reader(io.StringIO(text))]
            matrix, headers = extract_plate(rows)
            if matrix:
                sheets.append(_sheet(1, "吸光度 1", rows, matrix, headers))
        except (csv.Error, Exception):
            return None
    elif name.endswith(".xlsx"):
        workbook = None
        try:
            from openpyxl.chartsheet import Chartsheet

            workbook = load_workbook(io.BytesIO(content), data_only=True, read_only=False)
            named: list[dict[str, Any]] = []
            fallback: list[tuple[str, list[list[Any]], list[list[float | None]], list[str]]] = []
            for worksheet in workbook.worksheets:
                if isinstance(worksheet, Chartsheet):
                    continue
                raw_rows = [
                    list(row)
                    for row in worksheet.iter_rows(max_row=501, max_col=41, values_only=True)
                ]
                if len(raw_rows) > 500 and any(_cell_str(val) != "" for val in raw_rows[500]):
                    return None
                if any(len(row) > 40 and _cell_str(row[40]) != "" for row in raw_rows):
                    return None
                rows = [row[:40] for row in raw_rows[:500]]
                matrix, headers = extract_plate(rows, _merges(worksheet))
                if not matrix:
                    continue
                title = (worksheet.title or "").strip()
                match = _SHEET_NAME.search(title)
                if match:
                    named.append(_sheet(int(match.group(1)), title, rows, matrix, headers))
                else:
                    fallback.append((title or "吸光度 1", rows, matrix, headers))
            if named:
                sheets = sorted(named, key=lambda item: item["index"])
            elif fallback:
                title, rows, matrix, headers = fallback[0]
                sheets = [_sheet(1, title, rows, matrix, headers)]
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
        "headers": list(primary.get("headers") or [""] * 12),
        "sheets": sheets,
    }


def nc_threshold(parsed: dict[str, Any] | None) -> float | None:
    """对照板表头标成 NC 的 A 行孔，吸光度取平均再乘 2。没有正数 NC 均值就不判。"""
    if not isinstance(parsed, dict):
        return None
    headers = parsed.get("headers")
    matrix = parsed.get("matrix")
    if not isinstance(headers, list) or not isinstance(matrix, list) or not matrix or not isinstance(matrix[0], list):
        return None
    row = matrix[0]
    values: list[float] = []
    for column, label in enumerate(headers[:12]):
        if str(label or "").strip().upper() != "NC" or column >= len(row):
            continue
        value = row[column]
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            continue
        number = float(value)
        if not math.isfinite(number):
            continue
        values.append(number)
    if not values:
        return None
    avg = sum(values) / len(values)
    if avg <= 0:
        return None
    return avg * 2


def matrix_mask(matrix: Any, threshold: float | None) -> list[list[bool]] | None:
    """比阈值大的孔为真。等于阈值不标。没有阈值就不标。"""
    if threshold is None or not math.isfinite(threshold) or not isinstance(matrix, list):
        return None
    mask: list[list[bool]] = []
    for row in matrix[:8]:
        values = row if isinstance(row, list) else []
        flags: list[bool] = []
        for column in range(12):
            value = values[column] if column < len(values) else None
            is_pos = (
                isinstance(value, (int, float))
                and not isinstance(value, bool)
                and math.isfinite(float(value))
                and float(value) > threshold
            )
            flags.append(is_pos)
        mask.append(flags)
    while len(mask) < 8:
        mask.append([False] * 12)
    return mask


def apply_threshold(parsed: dict[str, Any] | None, threshold: float | None) -> None:
    if not isinstance(parsed, dict):
        return
    sheets = parsed.get("sheets")
    if isinstance(sheets, list):
        for sheet in sheets:
            if isinstance(sheet, dict):
                sheet["positive"] = matrix_mask(sheet.get("matrix"), threshold)
    parsed["positive"] = matrix_mask(parsed.get("matrix"), threshold)
