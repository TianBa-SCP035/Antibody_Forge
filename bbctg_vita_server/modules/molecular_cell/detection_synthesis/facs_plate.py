"""FACS 结果里的 8×12 阳性率。规则与效价页 utils/facsExcelPositive.ts 一致，不改效价页。"""

import csv
import io
import math
import re
from typing import Any

from openpyxl import load_workbook

POSITIVE_RATE_THRESHOLD = 15
_ROWS = "ABCDEFGH"
_EXPERIMENT = re.compile(r"Experiment\s*:", re.I)


def _cell(value: Any) -> str:
    if value is None or isinstance(value, bool):
        return "" if value is None else str(value)
    if isinstance(value, float):
        if not math.isfinite(value):
            return ""
        if value.is_integer():
            return str(int(value))
    if isinstance(value, int):
        return str(value)
    return str(value).strip().strip('"')


def _number(value: Any) -> float | None:
    if isinstance(value, bool) or value is None or value == "":
        return None
    if isinstance(value, (int, float)):
        number = float(value)
        return number if math.isfinite(number) else None
    raw = _cell(value).replace("%", "").strip()
    if not raw:
        return None
    try:
        number = float(raw)
    except ValueError:
        return None
    return number if math.isfinite(number) else None


def _csv_text(content: bytes) -> str:
    """中文 Windows 的 Excel 把 csv 存成 GBK。UTF-8 读不成再按 GB18030，否则「统计项」会被换成乱码，热图就进了 ELISA。"""
    try:
        return content.decode("utf-8-sig")
    except UnicodeDecodeError:
        return content.decode("gb18030", errors="replace")


def _rows_from_bytes(content: bytes, filename: str) -> list[list[Any]] | None:
    name = (filename or "").lower()
    try:
        if name.endswith(".csv"):
            text = _csv_text(content)
            return [list(row) for row in csv.reader(io.StringIO(text))]
        if not name.endswith(".xlsx"):
            return None
        workbook = load_workbook(io.BytesIO(content), data_only=True, read_only=True)
        try:
            sheet = workbook.worksheets[0]
            return [list(row) for row in sheet.iter_rows(max_row=500, max_col=40, values_only=True)]
        finally:
            workbook.close()
    except Exception:
        return None


def _instrument(rows: list[list[Any]]) -> str | None:
    text = "\n".join(",".join(_cell(cell) for cell in row) for row in rows)
    if "统计项" in text:
        return "国产"
    if _EXPERIMENT.search(text):
        return "赛多利斯"
    return None


def _scan_from(rows: list[list[Any]]) -> int:
    for index, row in enumerate(rows):
        line = ",".join(_cell(cell) for cell in row)
        if "统计项" in line and "%Parent" in line:
            return index
    return 0


def _scan_stop(rows: list[list[Any]], start: int) -> int:
    for index in range(start, len(rows)):
        first = _cell(rows[index][0] if rows[index] else None)
        if first in {"样品", "已计算"}:
            return index
        if first == "统计项" and index > start:
            return index
    return len(rows)


def _column_start(rows: list[list[Any]], start: int, stop: int) -> int:
    for index in range(start, stop):
        row = rows[index]
        for offset in range(4):
            left = _cell(row[offset] if offset < len(row) else None)
            right = _cell(row[offset + 11] if offset + 11 < len(row) else None)
            if left == "1" and right == "12":
                return offset
    return 1


def is_facs_table(content: bytes, filename: str) -> bool:
    """国产（有「统计项」）或赛多利斯才是热图。认不出就留给 ELISA。"""
    rows = _rows_from_bytes(content, filename)
    return bool(rows and _instrument(rows))


def parse_facs_plate(content: bytes, filename: str) -> dict[str, Any] | None:
    """认得出仪器表才返回矩阵和按 15% 判的阳性。认不出就没有自动红，手改另记。

    只读第一块含 %Parent 的阳性率。后面的 Mean、散点图勾不看。
    每个孔自己跟 15 比，大于才阳，等于不阳。国产正数都不超过 1 时先乘 100，赛多利斯不乘。
    """
    rows = _rows_from_bytes(content, filename)
    if not rows:
        return None
    kind = _instrument(rows)
    if not kind:
        return None
    start = _scan_from(rows) if kind == "国产" else 0
    stop = _scan_stop(rows, start)
    offset = _column_start(rows, start, stop)
    matrix: list[list[float | None]] = [[None] * 12 for _ in range(8)]
    found = False
    for index in range(start, stop):
        row = rows[index]
        label = _cell(row[0] if row else None).upper()
        if len(label) != 1 or label not in _ROWS:
            continue
        target = matrix[_ROWS.index(label)]
        for column in range(12):
            cell_index = offset + column
            value = _number(row[cell_index] if cell_index < len(row) else None)
            if value is None:
                continue
            target[column] = value
            found = True
    if not found:
        return None
    if kind == "国产":
        numbers = [
            value for line in matrix for value in line
            if isinstance(value, (int, float)) and not isinstance(value, bool) and value > 0
        ]
        if numbers and max(numbers) <= 1:
            matrix = [
                [value * 100 if isinstance(value, (int, float)) and not isinstance(value, bool) and value > 0 else value for value in line]
                for line in matrix
            ]
    positive = [
        [
            isinstance(value, (int, float))
            and not isinstance(value, bool)
            and float(value) > POSITIVE_RATE_THRESHOLD
            for value in line
        ]
        for line in matrix
    ]
    return {"matrix": matrix, "positive": positive}
