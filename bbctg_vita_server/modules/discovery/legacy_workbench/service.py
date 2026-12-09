"""发现旧工作台：只读列表，数据来自千鼠万抗 Beacon 上机表。"""

from datetime import datetime, time
from pathlib import Path
from typing import Any

from openpyxl import load_workbook
from sqlalchemy import func, insert, select
from sqlalchemy.orm import Session

from models.discovery import DiscoveryLegacyWorkbench
from models.system import SysOperationLog
from utils.filter_values import like_contains
from utils.pagination import paginate_select

_Row = DiscoveryLegacyWorkbench

SHEET_NAME = "21-24年上机"
# 表头在第 1 行，最后一条在 Excel 第 1546 行，非空数据 1545。任务书上的 1546 是末行号。
EXPECTED_DATA_ROWS = 1545
OPERATOR_NAME = "九头虫（机器人）"

COLUMNS: tuple[tuple[str, str], ...] = (
    ("project_level", "项目等级"),
    ("target_name", "靶点"),
    ("grade", "级别"),
    ("run_on", "上机日期"),
    ("mouse_type", "鼠型"),
    ("screening_method", "筛选方式"),
    ("pm", "PM"),
    ("mouse_count", "只数"),
    ("immune_antigen", "免疫用抗原"),
    ("mouse_id", "小鼠ID"),
    ("serum_titer", "血清效价"),
    ("boost_time", "冲击免疫时间"),
    ("titer_cell_provider", "效价冲击细胞提供人"),
    ("boost_method", "冲击免方式"),
    ("spleen_method", "脾脏处理方式"),
    ("run_cell_provider", "上机细胞/提供人"),
    ("screening_antigen", "筛选抗原"),
    ("positive_cell_count", "阳性细胞数"),
    ("plate_no", "板号"),
    ("rna", "RNA"),
    ("cdna_stored", "cDNA板是否已入库"),
    ("pcr_stored", "PCR板是否已入库"),
    ("single_cell_owner", "单细胞负责人"),
    ("remark", "备注"),
    ("sequencing_uploaded", "测序结果是否上传"),
)
HEADER_LABELS = [label for _field, label in COLUMNS]
FILTER_FIELDS = ("target_name", "run_on", "mouse_type", "pm")


def cell_text(value: Any, number_format: str | None = None) -> str | None:
    """按单元格显示格式转成文本。空单元格留空，不改日期写法。"""
    if value is None:
        return None
    if isinstance(value, str):
        if value.strip() == "":
            return None
        return value
    if isinstance(value, datetime):
        return _format_datetime(value, number_format or "")
    if isinstance(value, time):
        return f"{value.hour}:{value.minute:02d}"
    if isinstance(value, bool):
        return "TRUE" if value else "FALSE"
    if isinstance(value, int):
        return str(value)
    if isinstance(value, float):
        if value.is_integer():
            return str(int(value))
        return format(value, "f").rstrip("0").rstrip(".")
    return str(value)


def _format_datetime(value: datetime, number_format: str) -> str:
    fmt = number_format.split(";")[0].strip().lower()
    if "yyyy/mm/dd" in fmt or fmt.startswith("yyyy/mm/dd"):
        return value.strftime("%Y/%m/%d")
    if "yyyy/m/d" in fmt:
        return f"{value.year}/{value.month}/{value.day}"
    if "mm-dd-yy" in fmt:
        return value.strftime("%m-%d-%y")
    if "yyyy-mm-dd" in fmt:
        return value.strftime("%Y-%m-%d")
    return value.strftime("%Y/%m/%d")


def _filters(data: dict[str, Any]) -> list:
    filters = []
    for field in FILTER_FIELDS:
        text = str(data.get(field) or "").strip()
        if text:
            filters.append(like_contains(getattr(_Row, field), text))
    return filters


def get_list(db: Session, data: dict[str, Any] | None) -> dict[str, Any]:
    payload = data or {}
    filters = _filters(payload)
    return paginate_select(
        db,
        select(_Row).where(*filters),
        select(func.count()).select_from(_Row).where(*filters),
        payload,
        order_by=(_Row.source_row_no.asc(),),
        clamp_page=True,
    )


def import_sheet(db: Session, path: str | Path) -> int:
    """表头或行数不对就不插。表里已有行也不再插。"""
    existing = int(db.scalar(select(func.count()).select_from(_Row)) or 0)
    if existing:
        raise ValueError("发现旧工作台已有数据，不再灌入")
    rows = read_sheet(path)
    if len(rows) != EXPECTED_DATA_ROWS:
        raise ValueError(f"数据行是 {len(rows)}，不是 {EXPECTED_DATA_ROWS}")
    db.execute(insert(_Row), rows)
    db.add(SysOperationLog(
        source="system",
        operator_name=OPERATOR_NAME,
        action="import",
        operation_name="灌入发现旧工作台",
        operation_type="import",
        target_type="discovery_legacy_workbench",
        target_label=SHEET_NAME,
        result="success",
        affected_count=len(rows),
        detail={"sheet": SHEET_NAME, "rows": len(rows)},
    ))
    db.commit()
    return len(rows)


def read_sheet(path: str | Path) -> list[dict[str, Any]]:
    workbook = load_workbook(path, data_only=True)
    try:
        if SHEET_NAME not in workbook.sheetnames:
            raise ValueError(f"没有工作表 {SHEET_NAME}")
        sheet = workbook[SHEET_NAME]
        header = _header_labels(sheet)
        if header != HEADER_LABELS:
            raise ValueError("表头和原表不一致")
        return _data_rows(sheet)
    finally:
        workbook.close()


def _header_labels(sheet) -> list[str]:
    labels: list[str | None] = []
    for cell in next(sheet.iter_rows(min_row=1, max_row=1)):
        if cell.value is None:
            labels.append(None)
        else:
            labels.append(str(cell.value).strip())
    while labels and labels[-1] is None:
        labels.pop()
    if any(label is None for label in labels):
        raise ValueError("表头中间有空列")
    return [label for label in labels if label is not None]


def _data_rows(sheet) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    seen_blank = False
    for excel_row in sheet.iter_rows(min_row=2):
        values: dict[str, Any] = {}
        empty = True
        for (field, _label), cell in zip(COLUMNS, excel_row, strict=False):
            text = cell_text(cell.value, cell.number_format)
            if text is not None:
                empty = False
            values[field] = text
        if empty:
            seen_blank = True
            continue
        if seen_blank:
            raise ValueError("数据中间有空行")
        values["source_row_no"] = excel_row[0].row
        rows.append(values)
    return rows
