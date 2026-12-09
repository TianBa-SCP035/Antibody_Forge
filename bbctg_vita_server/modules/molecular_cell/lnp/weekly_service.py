"""每周 LNP 需求。确认前按免疫方案重算，确认后不可改。浓度和项目负责人不填。"""

from __future__ import annotations

from datetime import date
from typing import Any

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from core.errors import NotFoundError
from models.molecular_cell import MolecularLnpWeekly
from modules.molecular_cell.lnp.amount import week_monday
from modules.molecular_cell.lnp.drafts import weekly_drafts
from modules.molecular_cell.lnp.library_service import locations_for_target
from modules.molecular_cell.lnp.order_service import _scheme_dicts
from utils.clock import now_local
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
    row.qc_encapsulation = None
    row.qc_concentration = None
    row.qc_particle_size = None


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
