"""每周 LNP 需求。确认前按免疫方案重算，确认后方案字段不可改。质控三列可另传。"""

from __future__ import annotations

import shutil
import tempfile
from datetime import date, datetime
from decimal import Decimal
from io import BytesIO
from pathlib import Path
from typing import Any

from openpyxl import load_workbook
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from core.errors import NotFoundError
from integrations.drm_service import decrypt_upload_file_if_available
from models.molecular_cell import (
    MolecularLnpWeekly,
    MolecularLnpYieldFormula,
    MolecularMrnaCheckout,
    MolecularMrnaStock,
)
from modules.molecular_cell.lnp.amount import format_quantity, parse_quantity, stock_remaining, week_monday
from modules.molecular_cell.lnp.drafts import weekly_drafts
from modules.molecular_cell.lnp.library_service import (
    CHECKOUT_APPROVED,
    CHECKOUT_PENDING,
    locations_for_target,
    submit_checkout,
)
from modules.molecular_cell.lnp.yield_formula import FormulaError, parse_lnp_amount, require_invertible, reverse_mrna
from modules.molecular_cell.lnp.order_service import _scheme_dicts
from utils.clock import now_local
from utils.excel import build_list_workbook, xlsx_response
from utils.filter_values import like_contains
from utils.model_fields import clean_field, model_fields
from utils.normalize import parse_row_id
from utils.pagination import paginate_select
from utils.workbench_queue import lock_queue

_W = MolecularLnpWeekly
_F = MolecularLnpYieldFormula
_S = MolecularMrnaStock
_C = MolecularMrnaCheckout
_CHECKOUT_NOS_LIMIT = 2000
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
        clear_yield = row is not None and _yield_inputs_changed(row, draft)
        if row is None:
            row = _W(source_key=skey, week_start=monday, status=STATUS_OPEN)
            db.add(row)
            existing_by_key[skey] = row
            created += 1
        else:
            updated += 1
        _apply_draft(row, draft, location)
        if clear_yield:
            row.mrna_amount = None
            row.mrna_conc = None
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
    ("mrna_conc", "mRNA浓度"),
    ("mrna_amount", "mRNA量"),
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


def _yield_inputs_changed(row: _W, draft: dict[str, Any]) -> bool:
    new_amount = _clamp_weekly("single_amount", draft.get("single_amount"))
    new_lipid = _clamp_weekly("lipid", draft.get("lipid"))
    return row.single_amount != new_amount or row.lipid != new_lipid


def _note(row: _W, reason: str) -> dict[str, Any]:
    dose = row.dose_date.isoformat() if isinstance(row.dose_date, date) else None
    return {
        "project_code": row.project_code,
        "target_name": row.target_name,
        "dose_date": dose,
        "reason": reason,
    }


def _formula_plans(items: list[dict[str, Any]]) -> tuple[list[tuple[str, str | None]], dict[str, str]]:
    """同一脂质以后写的为准。不合法的不保存，按脂质记下原因，不打断其他脂质。"""
    decision: dict[str, tuple[str, str | None]] = {}
    order: list[str] = []
    for item in items:
        lipid = str((item or {}).get("lipid") or "").strip()
        if not lipid:
            continue
        if lipid not in decision:
            order.append(lipid)
        if len(lipid) > 128:
            decision[lipid] = ("bad", "脂质不能超过 128 个字符")
            continue
        formula = str((item or {}).get("formula") or "").strip()
        if len(formula) > 255:
            decision[lipid] = ("bad", "公式不能超过 255 个字符")
            continue
        if formula:
            try:
                require_invertible(formula)
            except FormulaError as exc:
                decision[lipid] = ("bad", str(exc))
                continue
        decision[lipid] = ("ok", formula or None)
    plans: list[tuple[str, str | None]] = []
    rejected: dict[str, str] = {}
    for lipid in order:
        kind, value = decision[lipid]
        if kind == "bad":
            rejected[lipid] = value or "这个公式反推不了"
        else:
            plans.append((lipid, value))
    return plans, rejected


def list_formulas(db: Session, week_start: Any) -> dict[str, Any]:
    monday = parse_week_start(week_start)
    week_rows = db.scalars(
        select(_W).where(_W.week_start == monday).order_by(_W.dose_date.asc(), _W.id.asc())
    ).all()
    week_lipids: list[str] = []
    seen: set[str] = set()
    for row in week_rows:
        lipid = str(row.lipid or "").strip()
        if not lipid or lipid in seen:
            continue
        seen.add(lipid)
        week_lipids.append(lipid)
    saved = db.scalars(select(_F).order_by(_F.lipid.asc())).all()
    saved_map = {str(row.lipid or "").strip(): row.formula for row in saved}
    items = [
        {"lipid": lipid, "formula": saved_map.get(lipid) or "", "in_week": True}
        for lipid in week_lipids
    ]
    for row in saved:
        lipid = str(row.lipid or "").strip()
        if lipid and lipid not in seen:
            items.append({"lipid": lipid, "formula": row.formula, "in_week": False})
    return {"week_start": monday.isoformat(), "items": items}


def save_formulas(db: Session, items: list[dict[str, Any]]) -> dict[str, Any]:
    plans, rejected = _formula_plans(items or [])
    lock_queue(db, _F)
    saved = deleted = 0
    for lipid, formula in plans:
        existing = db.scalar(select(_F).where(_F.lipid == lipid))
        if not formula:
            if existing is not None:
                db.delete(existing)
                deleted += 1
            continue
        if existing is None:
            db.add(_F(lipid=lipid, formula=formula))
            saved += 1
        elif existing.formula != formula:
            existing.formula = formula
            saved += 1
    db.commit()
    return {
        "saved": saved,
        "deleted": deleted,
        "formula_errors": [{"lipid": lipid, "reason": reason} for lipid, reason in rejected.items()],
    }


def _reverse_row(row: _W, formulas: dict[str, str]) -> tuple[str | None, str | None]:
    lipid = str(row.lipid or "").strip()
    if not lipid:
        return None, "脂质空着"
    formula = formulas.get(lipid)
    if not formula:
        return None, "没有这个脂质的公式"
    lnp = parse_lnp_amount(row.single_amount)
    if lnp is None:
        return None, "单次免疫量算不出来"
    try:
        return reverse_mrna(formula, lnp), None
    except FormulaError as exc:
        return None, str(exc)


def calculate_week(db: Session, week_start: Any, formulas: list[dict[str, Any]] | None = None) -> dict[str, Any]:
    """只算这一周。某一行或某一条公式反推不了就这一行留空，不让整周失败。"""
    monday = parse_week_start(week_start)
    saved = save_formulas(db, formulas) if formulas is not None else {"formula_errors": []}
    rejected = {item["lipid"]: item["reason"] for item in saved.get("formula_errors") or []}
    lock_queue(db, _W)
    formulas = {
        str(row.lipid or "").strip(): row.formula
        for row in db.scalars(select(_F)).all()
        if str(row.lipid or "").strip()
    }
    rows = db.scalars(
        select(_W).where(_W.week_start == monday).order_by(_W.dose_date.asc(), _W.id.asc())
    ).all()
    calculated = 0
    failed: list[dict[str, Any]] = []
    for row in rows:
        lipid = str(row.lipid or "").strip()
        if lipid in rejected:
            row.mrna_amount = None
            row.mrna_conc = None
            failed.append(_note(row, rejected[lipid]))
            continue
        amount, reason = _reverse_row(row, formulas)
        if reason:
            row.mrna_amount = None
            row.mrna_conc = None
            failed.append(_note(row, reason))
            continue
        if row.mrna_amount != amount:
            row.mrna_conc = None
        row.mrna_amount = amount
        calculated += 1
    db.commit()
    return {
        "week_start": monday.isoformat(),
        "calculated": calculated,
        "failed": failed,
        "formula_errors": saved.get("formula_errors") or [],
    }


def _clear_conc(db: Session, row: _W) -> None:
    row.mrna_conc = None
    db.commit()


def _pending_nos(db: Session, row: _W) -> list[str]:
    nos = [part.strip() for part in str(row.checkout_request_nos or "").split(",") if part.strip()]
    if not nos:
        return []
    found = set(db.scalars(
        select(_C.request_no).where(_C.request_no.in_(nos), _C.status == CHECKOUT_PENDING)
    ).all())
    return [number for number in nos if number in found]


def _approved_checkout_state(db: Session, row: _W) -> tuple[list[str], Decimal]:
    nos = list(dict.fromkeys(part.strip() for part in str(row.checkout_request_nos or "").split(",") if part.strip()))
    if not nos:
        return [], Decimal(0)
    by_no: dict[str, Decimal] = {}
    for req_no, qty_text in db.execute(
        select(_C.request_no, _C.quantity).where(_C.request_no.in_(nos), _C.status == CHECKOUT_APPROVED)
    ).all():
        qty_val = parse_quantity(qty_text)
        by_no[str(req_no)] = qty_val if (qty_val is not None and qty_val > 0) else Decimal(0)
    ordered_nos = [number for number in nos if number in by_no]
    total_qty = sum((by_no[number] for number in ordered_nos), Decimal(0))
    return ordered_nos, total_qty


def _batch_sort_key(stock: _S) -> tuple[bool, str, int]:
    batch = str(stock.batch_no or "").strip()
    return (batch == "", batch, int(stock.id or 0))


def _match_stocks(stocks: list[_S], project: str, species: str) -> tuple[bool, list[_S]]:
    project_hit = False
    matched: list[_S] = []
    for stock in stocks:
        if str(stock.project_code or "").strip() != project:
            continue
        project_hit = True
        if str(stock.species or "").strip() == species:
            matched.append(stock)
    matched.sort(key=_batch_sort_key)
    return project_hit, matched


def _remember_checkout(db: Session, row_id: int, nos: list[str], conc: str | None) -> None:
    row = db.get(_W, row_id)
    if row is None:
        raise NotFoundError(MISSING_ROW)
    row.checkout_request_nos = ",".join(nos) if nos else None
    row.mrna_conc = conc if conc else None
    db.commit()


def checkout_week(db: Session, week_start: Any, applicant: str | None = None) -> dict[str, Any]:
    """按项目编号和种属整段对库存，同种属按批号文本从前往后续。申请时不扣库存。"""
    monday = parse_week_start(week_start)
    lock_queue(db, _W)
    row_ids = list(db.scalars(
        select(_W.id).where(_W.week_start == monday).order_by(_W.dose_date.asc(), _W.id.asc())
    ).all())
    created = 0
    notes: list[dict[str, Any]] = []
    for row_id in row_ids:
        count, note = _checkout_row(db, int(row_id), applicant)
        created += count
        if note:
            notes.append(note)
    return {"week_start": monday.isoformat(), "created": created, "notes": notes}


def _checkout_row(db: Session, row_id: int, applicant: str | None) -> tuple[int, dict[str, Any] | None]:
    row = db.get(_W, row_id)
    if row is None:
        return 0, None
    pending = _pending_nos(db, row)
    if pending:
        return 0, _note(row, "已经有待审核：" + "、".join(pending))
    amount_text = str(row.mrna_amount or "").strip()
    if not amount_text:
        note = _note(row, "没有反推出 mRNA 量")
        _clear_conc(db, row)
        return 0, note
    try:
        need = Decimal(amount_text)
    except Exception:
        need = Decimal(0)
    if not need.is_finite() or need <= 0:
        note = _note(row, "反推的 mRNA 量不是正数")
        _clear_conc(db, row)
        return 0, note
    approved_nos, approved_qty = _approved_checkout_state(db, row)
    if approved_qty >= need:
        return 0, _note(row, "已经有已通过出库：" + "、".join(approved_nos))
    if approved_qty > 0:
        need -= approved_qty
    project = str(row.project_code or "").strip()
    if not project:
        note = _note(row, "项目编号空着")
        _clear_conc(db, row)
        return 0, note
    species = str(row.species or "").strip()
    if not species:
        note = _note(row, "种属空着")
        _clear_conc(db, row)
        return 0, note
    stocks = list(db.scalars(select(_S)).all())
    project_hit, matched = _match_stocks(stocks, project, species)
    if not project_hit:
        note = _note(row, "库存没有这个项目编号")
        _clear_conc(db, row)
        return 0, note
    if not matched:
        note = _note(row, "种属对不上")
        _clear_conc(db, row)
        return 0, note
    matched_ids = [int(stock.id) for stock in matched if stock.id is not None]
    pending_by_stock: dict[int, Decimal] = {}
    if matched_ids:
        for sid, qty_text in db.execute(
            select(_C.stock_id, _C.quantity).where(
                _C.stock_id.in_(matched_ids),
                _C.status == CHECKOUT_PENDING,
            )
        ).all():
            qty_val = parse_quantity(qty_text)
            if sid is not None and qty_val is not None and qty_val > 0:
                pending_by_stock[int(sid)] = pending_by_stock.get(int(sid), Decimal(0)) + qty_val
    original = need
    plans: list[dict[str, Any]] = []
    for stock in matched:
        raw_left = stock_remaining(stock.inbound_total, stock.outbound_total)
        if raw_left is None:
            continue
        left = raw_left - pending_by_stock.get(int(stock.id or 0), Decimal(0))
        if left <= 0:
            continue
        take = left if left < need else need
        text = format_quantity(take)
        try:
            submitted = Decimal(text)
        except Exception:
            continue
        if submitted <= 0:
            continue
        plans.append({"stock_id": stock.id, "quantity": text, "conc": stock.conc})
        need -= submitted
        if need <= 0:
            break
    if not plans:
        note = _note(row, f"库存不够，还差 {format_quantity(original)}")
        _clear_conc(db, row)
        return 0, note
    nos: list[str] = []
    submitted_total = Decimal(0)
    stopped = False
    try:
        for plan in plans:
            projected = ",".join([*approved_nos, *nos, "X" * 32])
            if len(projected) > _CHECKOUT_NOS_LIMIT:
                stopped = True
                break
            created = submit_checkout(
                db,
                {"stock_id": plan["stock_id"], "quantity": plan["quantity"]},
                applicant=applicant,
                commit=False,
            )
            nos.append(str(created["request_no"]))
            submitted_total += Decimal(plan["quantity"])
        used = len(nos)
        combined_nos = [*approved_nos, *nos]
        total_batches = len(combined_nos)
        conc = None
        if total_batches == 1 and used == 1:
            raw_conc = plans[0]["conc"]
            conc = str(raw_conc).strip() if raw_conc is not None and str(raw_conc).strip() else None
        _remember_checkout(db, row_id, combined_nos, conc)
    except Exception:
        db.rollback()
        raise
    shortfall = original - submitted_total
    reasons: list[str] = []
    if total_batches > 1:
        reasons.append(f"用了 {total_batches} 批，浓度空着")
    if shortfall > 0:
        reasons.append(f"还差 {format_quantity(shortfall)}")
    if stopped:
        reasons.append("后面的批次没有提")
    if not reasons:
        return used, None
    final = db.get(_W, row_id)
    return used, _note(final, "，".join(reasons))
