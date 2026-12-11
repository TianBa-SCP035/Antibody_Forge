"""发现旧工作台：千鼠万抗 Beacon 上机表。列表只查，编辑只改已有行上提交的格子。"""

from datetime import date, datetime, time
from pathlib import Path
import re
from typing import Any

from openpyxl import load_workbook
from sqlalchemy import func, insert, select
from sqlalchemy.orm import Session

from core.errors import ConflictError, NotFoundError
from models.discovery import DiscoveryLegacyWorkbench
from models.system import SysOperationLog
from modules.discovery.plate_duplicate import raise_if_plate_duplicates
from utils.batch_save import check_expected, lock_rows_by_id, parse_batch_items
from utils.filter_values import like_contains
from utils.model_fields import clean_field, clean_text, model_fields
from utils.normalize import parse_row_id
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
_RUN_ON_YMD = re.compile(r"^(\d{4})[-/](\d{1,2})[-/](\d{1,2})$")
_RUN_ON_MDY = re.compile(r"^(\d{1,2})-(\d{1,2})-(\d{2})$")
# 级别和源行号留在库里，保存不接收。主键也不能改，也不能凭空新建。
LOCKED_FIELDS = frozenset({"grade", "source_row_no"})
# 阳性细胞数、板号、校正板号保留换行。别的文本列仍压成一行。不改校正板号清洗。
BREAK_FIELDS = frozenset({"positive_cell_count", "plate_no", "corrected_plate_no"})
WRITABLE = model_fields(_Row, readonly=tuple(LOCKED_FIELDS))
MISSING_ROW = "没有这条旧上机记录"
MAX_BATCH_SAVE_ITEMS = 500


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


def parse_run_on(value: Any) -> date | None:
    """认出年月日。两位年一律按 2000 年以后。认不出返回 None，不改原文。"""
    text = "" if value is None else str(value).strip()
    matched = _RUN_ON_YMD.match(text)
    if matched:
        year, month, day = (int(part) for part in matched.groups())
    else:
        matched = _RUN_ON_MDY.match(text)
        if not matched:
            return None
        month, day, year = (int(part) for part in matched.groups())
        year += 2000
    try:
        return date(year, month, day)
    except ValueError:
        return None


def display_run_on(value: Any) -> str | None:
    """页面上的上机日期。空仍空，认得出的写成 2022-09-07，认不出的原文照给。"""
    parsed = parse_run_on(value)
    if parsed:
        return parsed.isoformat()
    text = "" if value is None else str(value).strip()
    return text or None


def stored_run_on(value: Any) -> str | None:
    """保存这一格时落成 2022-09-07。空存空。认不出就拒绝，不把原文改成别的。"""
    if value is None or str(value).strip() == "":
        return None
    parsed = parse_run_on(value)
    if parsed is None:
        raise ValueError("上机日期请写成 2022-09-07")
    return parsed.isoformat()


def _run_on_lookup_values(day: date) -> list[str]:
    year_2 = f"{day.year % 100:02d}"
    values = [
        day.isoformat(),
        f"{day.year:04d}/{day.month:02d}/{day.day:02d}",
        f"{day.year}/{day.month}/{day.day}",
        f"{day.month:02d}-{day.day:02d}-{year_2}",
    ]
    return list(dict.fromkeys(values))


def _filters(data: dict[str, Any]) -> list:
    filters = []
    for field in FILTER_FIELDS:
        text = str(data.get(field) or "").strip()
        if not text:
            continue
        if field == "run_on":
            parsed = parse_run_on(text)
            if parsed is None:
                filters.append(like_contains(_Row.run_on, text))
            else:
                filters.append(_Row.run_on.in_(_run_on_lookup_values(parsed)))
            continue
        filters.append(like_contains(getattr(_Row, field), text))
    return filters


def _present(row: _Row) -> dict[str, Any]:
    data = row.to_dict()
    data["run_on"] = display_run_on(data.get("run_on"))
    return data


def get_list(db: Session, data: dict[str, Any] | None) -> dict[str, Any]:
    payload = data or {}
    filters = _filters(payload)
    result = paginate_select(
        db,
        select(_Row).where(*filters),
        select(func.count()).select_from(_Row).where(*filters),
        payload,
        order_by=(_Row.source_row_no.asc(),),
        clamp_page=True,
    )
    for item in result["items"]:
        item["run_on"] = display_run_on(item.get("run_on"))
    return result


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


def save(db: Session, data: dict[str, Any]) -> dict[str, Any]:
    row = _lock_row(db, _row_id(data))
    changes = _changes(data, row)
    if "corrected_plate_no" in changes:
        raise_if_plate_duplicates(db, [{
            "source": "legacy",
            "row_id": int(row.id),
            "old_text": row.corrected_plate_no,
            "new_text": changes.get("corrected_plate_no"),
        }])
    for key, value in changes.items():
        setattr(row, key, value)
    db.commit()
    db.refresh(row)
    return _present(row)


def save_batch(db: Session, items: list[dict[str, Any]]) -> dict[str, Any]:
    parsed, row_ids = parse_batch_items(
        items,
        invalid_id_message="只能改已有的旧上机记录",
        duplicate_message="同一行不能重复提交",
        require_id=True,
        allow_empty=False,
        empty_message="没有要保存的内容",
        max_items=MAX_BATCH_SAVE_ITEMS,
        too_many_message=f"单次最多保存 {MAX_BATCH_SAVE_ITEMS} 行",
    )
    rows_by_id = lock_rows_by_id(db, _Row, row_ids, missing_message=MISSING_ROW)
    planned: list[tuple[_Row, dict[str, Any]]] = []
    for item in parsed:
        row = rows_by_id[int(parse_row_id(item.get("id")))]
        try:
            planned.append((row, _changes(item, row)))
        except ConflictError:
            raise
        except ValueError as exc:
            raise ValueError(f"第 {row.source_row_no} 行：{exc}") from exc
    plate_updates = []
    for item, (row, changes) in zip(parsed, planned):
        if "corrected_plate_no" not in changes and "corrected_plate_no" not in item:
            continue
        plate_updates.append({
            "source": "legacy",
            "row_id": int(row.id),
            "old_text": row.corrected_plate_no,
            "new_text": changes.get("corrected_plate_no", row.corrected_plate_no),
        })
    raise_if_plate_duplicates(db, plate_updates)
    for row, changes in planned:
        for key, value in changes.items():
            setattr(row, key, value)
    db.commit()
    for row, _changes_applied in planned:
        db.refresh(row)
    return {"items": [_present(row) for row, _changes_applied in planned]}


def _row_id(data: dict[str, Any] | None) -> int:
    row_id = parse_row_id((data or {}).get("id"))
    if row_id is None:
        raise ValueError("只能改已有的旧上机记录")
    return row_id


def _lock_row(db: Session, row_id: int) -> _Row:
    row = db.scalar(select(_Row).where(_Row.id == row_id).with_for_update())
    if row is None:
        raise NotFoundError(MISSING_ROW)
    return row


def _apply_changes(row: _Row, data: dict[str, Any]) -> None:
    for key, value in _changes(data, row).items():
        setattr(row, key, value)


def _changes(data: dict[str, Any], row: _Row) -> dict[str, Any]:
    """只整理这次提交的键。没提交的列不出现，调用方就不会把它们写成空。"""
    payload = dict(data or {})
    expected = payload.pop("_expected", None)
    payload.pop("id", None)
    if LOCKED_FIELDS.intersection(payload):
        raise ValueError("不能改源行号或级别")
    unknown = set(payload) - set(WRITABLE)
    if unknown:
        raise ValueError("有不能改的字段")
    if not payload:
        raise ValueError("没有要保存的内容")
    current = row.to_dict()
    if isinstance(expected, dict) and "run_on" in expected:
        current = {**current, "run_on": display_run_on(current.get("run_on"))}
        expected = {**expected, "run_on": display_run_on(expected.get("run_on"))}
    check_expected(current, expected, fields=WRITABLE)
    changes: dict[str, Any] = {}
    for key, value in payload.items():
        if key == "run_on":
            changes[key] = stored_run_on(value)
            continue
        field = WRITABLE[key]
        if field.kind == "other":
            changes[key] = clean_text(field, value, keep_breaks=True)
        else:
            changes[key] = clean_field(field, value, keep_breaks=key in BREAK_FIELDS)
    return changes
