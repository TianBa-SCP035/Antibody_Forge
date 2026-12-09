"""每周 LNP 需求。确认前按免疫方案重算，确认后方案字段不可改。质控三列可另传。"""

from __future__ import annotations

import shutil
import tempfile
from datetime import date, datetime
from io import BytesIO
from pathlib import Path
from typing import Any

from openpyxl import load_workbook
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from core.errors import NotFoundError
from integrations.drm_service import decrypt_upload_file_if_available
from models.molecular_cell import MolecularLnpWeekly
from modules.molecular_cell.lnp.amount import week_monday
from modules.molecular_cell.lnp.drafts import weekly_drafts
from modules.molecular_cell.lnp.library_service import locations_for_target
from modules.molecular_cell.lnp.order_service import _scheme_dicts
from utils.clock import now_local
from utils.excel import build_list_workbook, xlsx_response
from utils.filter_values import like_contains
from utils.model_fields import clean_field, model_fields
from utils.normalize import parse_row_id
from utils.pagination import paginate_select
from utils.workbench_queue import lock_queue

_W = MolecularLnpWeekly
STATUS_OPEN = "待确认"
STATUS_DONE = "已确认"
STATUS_OPTIONS = (STATUS_OPEN, STATUS_DONE)
MISSING_ROW = "每周需求不存在"
REFRESH_KEYS = (
    "project_code",
    "dose_date",
    "target_name",
    "species",
    "single_amount",
    "immune_times",
    "lipid",
    "cage_position",
    "antigen_name",
    "gap_note",
    "stock_location",
)


def _current_monday() -> date:
    today = now_local().date()
    return week_monday(today)


def parse_week_start(value: Any) -> date:
    text = str(value or "").strip()
    if not text:
        return _current_monday()
    try:
        return week_monday(date.fromisoformat(text[:10]))
    except ValueError as exc:
        raise ValueError("周起始日期不正确") from exc


_WEEKLY_LIMITS = {
    "source_key": 512,
    "project_code": 64,
    "target_name": 128,
    "species": 64,
    "single_amount": 64,
    "lipid": 128,
    "cage_position": 255,
    "stock_location": 2000,
    "antigen_name": 255,
    "gap_note": 255,
}


def _clamp_weekly(key: str, value: Any) -> Any:
    if value is None or key not in _WEEKLY_LIMITS:
        return value
    text = str(value).strip()
    return text[: _WEEKLY_LIMITS[key]] if text else None


_REMARK = model_fields(
    _W,
    readonly=tuple(column.name for column in _W.__table__.columns if column.name != "remark"),
)["remark"]


def _apply_draft(row: _W, draft: dict[str, Any], stock_location: str | None) -> None:
    for key in REFRESH_KEYS:
        if key == "stock_location":
            row.stock_location = _clamp_weekly("stock_location", stock_location)
        else:
            setattr(row, key, _clamp_weekly(key, draft.get(key)))
    row.owner_name = None
    row.concentration = None


def generate_week(db: Session, week_start: date | None = None) -> dict[str, int]:
    monday = week_start or _current_monday()
    lock_queue(db, _W)
    projects, mice, antigens, steps = _scheme_dicts(db)
    drafts = weekly_drafts(projects, mice, antigens, steps, monday)
    keys = {_clamp_weekly("source_key", draft["source_key"]) for draft in drafts if draft.get("source_key")}
    existing_by_key: dict[str, _W] = (
        {row.source_key: row for row in db.scalars(select(_W).where(_W.source_key.in_(keys))).all() if row.source_key}
        if keys
        else {}
    )
    created = updated = unchanged = removed = 0
    seen: set[str] = set()
    for draft in drafts:
        skey = _clamp_weekly("source_key", draft["source_key"])
        seen.add(skey)
        row = existing_by_key.get(skey)
        if row is None:
            row = db.scalar(select(_W).where(_W.source_key == skey))
            if row is not None:
                existing_by_key[skey] = row
        location = locations_for_target(db, draft.get("target_name"))
        if row is not None and row.status == STATUS_DONE:
            unchanged += 1
            continue
        if row is None:
            row = _W(source_key=skey, week_start=monday, status=STATUS_OPEN)
            db.add(row)
            existing_by_key[skey] = row
            created += 1
        else:
            updated += 1
        _apply_draft(row, draft, location)
    stale = db.scalars(select(_W).where(_W.week_start == monday, _W.status == STATUS_OPEN)).all()
    for row in stale:
        if row.source_key not in seen:
            db.delete(row)
            removed += 1
    db.commit()
    return {"created": created, "updated": updated, "unchanged": unchanged, "removed": removed}


def _filters(data: dict[str, Any], monday: date) -> list[Any]:
    filters = [_W.week_start == monday]
    keyword = str(data.get("keyword") or "").strip()
    if keyword:
        filters.append(or_(
            like_contains(_W.project_code, keyword),
            like_contains(_W.target_name, keyword),
            like_contains(_W.species, keyword),
            like_contains(_W.antigen_name, keyword),
            like_contains(_W.lipid, keyword),
        ))
    status = str(data.get("status") or "").strip()
    if status:
        if status not in STATUS_OPTIONS:
            raise ValueError("确认状态不正确")
        filters.append(_W.status == status)
    return filters


def _stats(db: Session, data: dict[str, Any], monday: date) -> dict[str, int]:
    filtered = {key: value for key, value in (data or {}).items() if key != "status"}
    counts = dict(db.execute(
        select(_W.status, func.count()).where(*_filters(filtered, monday)).group_by(_W.status)
    ).all())
    return {status: int(counts.get(status) or 0) for status in STATUS_OPTIONS}


def get_list(db: Session, data: dict[str, Any]) -> dict[str, Any]:
    payload = data or {}
    monday = parse_week_start(payload.get("week_start"))
    filters = _filters(payload, monday)
    result = paginate_select(
        db,
        select(_W).where(*filters),
        select(func.count()).select_from(_W).where(*filters),
        payload,
        order_by=(_W.dose_date.asc(), _W.id.asc()),
        serialize_rows=lambda rows: [row.to_dict() for row in rows],
        clamp_page=True,
        stats=_stats(db, payload, monday),
    )
    result["week_start"] = monday.isoformat()
    return result


def confirm(db: Session, data: dict[str, Any], confirmed_by: str | None = None) -> dict[str, Any]:
    row_id = parse_row_id((data or {}).get("id"))
    if row_id is None:
        raise ValueError("需求 ID 不正确")
    row = db.scalar(select(_W).where(_W.id == row_id).with_for_update())
    if row is None:
        raise NotFoundError(MISSING_ROW)
    if row.status == STATUS_DONE:
        raise ValueError("已经确认，不能再改")
    row.status = STATUS_DONE
    row.confirmed_by = (confirmed_by or "").strip() or None
    row.confirmed_at = now_local()
    db.commit()
    db.refresh(row)
    return row.to_dict()


def save_remark(db: Session, data: dict[str, Any]) -> dict[str, Any]:
    """只写备注。已确认的行也能改，不碰状态、确认人、浓度和其它列。"""
    payload = data or {}
    row_id = parse_row_id(payload.get("id"))
    if row_id is None:
        raise ValueError("需求 ID 不正确")
    row = db.scalar(select(_W).where(_W.id == row_id).with_for_update())
    if row is None:
        raise NotFoundError(MISSING_ROW)
    row.remark = clean_field(_REMARK, payload.get("remark"), keep_breaks=True)
    db.commit()
    db.refresh(row)
    return row.to_dict()


EXPORT_COLUMNS = (
    ("dose_date", "要打的日期"),
    ("project_code", "项目编号"),
    ("target_name", "靶点"),
    ("species", "种属"),
    ("single_amount", "单次免疫量"),
    ("immune_times", "免疫次数"),
    ("lipid", "脂质"),
    ("cage_position", "笼位"),
    ("stock_location", "库存位置"),
    ("owner_name", "项目负责人"),
    ("concentration", "浓度"),
    ("qc_encapsulation", "包封率"),
    ("qc_concentration", "质控浓度"),
    ("qc_particle_size", "粒径"),
    ("status", "状态"),
)
QC_COLUMNS = (
    ("qc_encapsulation", "包封率"),
    ("qc_concentration", "质控浓度"),
    ("qc_particle_size", "粒径"),
)
QC_IMPORT_HEADERS = ("要打的日期", "项目编号", "靶点", "种属", "包封率", "质控浓度", "粒径")
_QC_LIMIT = 64
_IMPORT_LIMIT = 2000


def export_week(db: Session, data: dict[str, Any]):
    items: list[dict[str, Any]] = []
    page = 1
    while page <= 40:
        payload = dict(data or {})
        payload["page"] = page
        payload["limit"] = 500
        listed = get_list(db, payload)
        batch = listed["items"]
        items.extend(batch)
        if len(items) >= int(listed.get("total") or 0) or not batch:
            break
        page += 1
    headers = [label for _key, label in EXPORT_COLUMNS]
    rows = [[item.get(key) for key, _label in EXPORT_COLUMNS] for item in items]
    output, filename = build_list_workbook(
        sheet_title="每周LNP需求",
        filename_prefix="每周LNP需求",
        headers=headers,
        rows=rows,
    )
    return xlsx_response(output, filename)


def _cell_filled(value: Any) -> bool:
    return value is not None and str(value).strip() != ""


def _plain_xlsx(db: Session, content: bytes, filename: str, prefix: str) -> bytes:
    if filename and not str(filename).lower().endswith(".xlsx"):
        raise ValueError("仅支持 .xlsx 格式的 Excel 文件")
    if not content:
        raise ValueError("请上传非空的 Excel 文件")
    temp_dir = Path(tempfile.mkdtemp(prefix=prefix))
    path = temp_dir / "upload.xlsx"
    try:
        path.write_bytes(content)
        decrypt_upload_file_if_available(db, path)
        return path.read_bytes()
    finally:
        shutil.rmtree(temp_dir, ignore_errors=True)


def _numbered_rows(content: bytes, filename: str, db: Session, prefix: str) -> list[tuple[int, list[Any]]]:
    plain = _plain_xlsx(db, content, filename, prefix)
    try:
        book = load_workbook(BytesIO(plain), data_only=True, read_only=True)
    except Exception as exc:
        raise ValueError(f"Excel 读取失败：{exc}。若是加密文件，解密未成功") from None
    try:
        sheet = book.active
        if sheet is None:
            raise ValueError("上传文件缺少工作表")
        numbered: list[tuple[int, list[Any]]] = []
        overflow = False
        for index, row in enumerate(sheet.iter_rows(max_row=_IMPORT_LIMIT + 3, max_col=30, values_only=True), start=1):
            values = list(row)
            if not any(_cell_filled(value) for value in values):
                continue
            if len(numbered) > _IMPORT_LIMIT:
                overflow = True
                break
            numbered.append((index, values))
    finally:
        book.close()
    if overflow:
        raise ValueError("单次最多导入 2000 行数据，请分批上传")
    return numbered


def _header_indexes(header: list[Any], required: tuple[str, ...]) -> dict[str, int]:
    mapping: dict[str, int] = {}
    for index, value in enumerate(header):
        label = str(value).strip() if value is not None else ""
        if label and label not in mapping:
            mapping[label] = index
    missing = [name for name in required if name not in mapping]
    if missing:
        raise ValueError("表头要有：" + "、".join(required))
    return mapping


def _at(row: list[Any], index: int) -> Any:
    if index >= len(row):
        return None
    return row[index]


def _key_text(value: Any) -> str:
    if value is None or isinstance(value, bool):
        return ""
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    if isinstance(value, int):
        return str(value)
    return str(value).strip()


def _parse_dose_date(value: Any) -> date:
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    text = str(value or "").strip().replace(".", "-").replace("/", "-")
    text = text.split()[0] if text else ""
    parts = text.split("-")
    if len(parts) != 3 or not all(part.isdigit() for part in parts):
        raise ValueError("要打的日期格式不正确")
    try:
        return date(int(parts[0]), int(parts[1]), int(parts[2]))
    except ValueError as exc:
        raise ValueError("要打的日期格式不正确") from exc


def _qc_text(value: Any, label: str) -> str | None:
    if value is None or isinstance(value, bool):
        if isinstance(value, bool):
            raise ValueError(f"{label}格式不正确")
        return None
    if isinstance(value, float):
        text = str(int(value)) if value.is_integer() else format(value, "f").rstrip("0").rstrip(".")
    elif isinstance(value, int):
        text = str(value)
    else:
        text = str(value).strip()
    if not text:
        return None
    if len(text) > _QC_LIMIT:
        raise ValueError(f"{label}不能超过 {_QC_LIMIT} 个字符")
    return text


def _shown_date(value: Any) -> str:
    if isinstance(value, datetime):
        return value.date().isoformat()
    if isinstance(value, date):
        return value.isoformat()
    return _key_text(value)


def import_qc(db: Session, content: bytes, filename: str, week_start: Any) -> dict[str, Any]:
    """只在这一周里，四列同时有值并且只对上一条才写质控三列。任一问题整份不写。"""
    numbered = _numbered_rows(content, filename, db, "lnp-weekly-")
    if len(numbered) < 2:
        raise ValueError("Excel 中没有可导入的数据行")
    indexes = _header_indexes(numbered[0][1], QC_IMPORT_HEADERS)
    monday = parse_week_start(week_start)
    lock_queue(db, _W)
    existing = db.scalars(select(_W).where(_W.week_start == monday).with_for_update()).all()
    grouped: dict[tuple[str, date, str, str], list[_W]] = {}
    for row in existing:
        if row.dose_date is None:
            continue
        key = (
            str(row.project_code or "").strip(),
            row.dose_date,
            str(row.target_name or "").strip(),
            str(row.species or "").strip(),
        )
        grouped.setdefault(key, []).append(row)
    plans: list[tuple[_W, dict[str, str | None]]] = []
    errors: list[dict[str, Any]] = []
    for sheet_row, values in numbered[1:]:
        project = _key_text(_at(values, indexes["项目编号"]))
        target = _key_text(_at(values, indexes["靶点"]))
        species = _key_text(_at(values, indexes["种属"]))
        raw_date = _at(values, indexes["要打的日期"])
        item = {
            "row": sheet_row,
            "dose_date": _shown_date(raw_date),
            "project_code": project,
            "target_name": target,
            "species": species,
        }
        try:
            qc_values = {
                field: _qc_text(_at(values, indexes[label]), label)
                for field, label in QC_COLUMNS
            }
            if not project or not _cell_filled(raw_date) or not target or not species:
                raise ValueError("要打的日期、项目编号、靶点、种属要同时有值")
            dose = _parse_dose_date(raw_date)
        except ValueError as exc:
            item["reason"] = str(exc)
            errors.append(item)
            continue
        item["dose_date"] = dose.isoformat()
        hits = grouped.get((project, dose, target, species), [])
        if not hits:
            item["reason"] = "这一周没有对上"
            errors.append(item)
            continue
        if len(hits) > 1:
            item["reason"] = "同一周对上多行"
            errors.append(item)
            continue
        plans.append((hits[0], qc_values))
    if errors:
        db.rollback()
        return {"written": False, "updated": 0, "unchanged": 0, "errors": errors}
    updated = unchanged = 0
    for row, qc_values in plans:
        if not any(qc_values.values()):
            unchanged += 1
            continue
        for field, text in qc_values.items():
            if text:
                setattr(row, field, text)
        updated += 1
    db.commit()
    return {"written": True, "updated": updated, "unchanged": unchanged, "errors": []}
