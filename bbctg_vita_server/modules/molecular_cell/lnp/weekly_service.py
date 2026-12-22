"""每周 LNP 需求。列表只出已确认。库里的未确认行留着，不在这页显示，周一刷新也不删。中转删掉的行状态是已删除，这页不显示，周一刷新也不改。管理人可以单独删掉一行。持有 molecular.lnp_weekly.reject、molecular.lnp_weekly.manage 或 molecular.total_admin 可以把已确认驳回成待确认，行不删。负责人从免疫方案写入。每周页的确认码只能确认自己负责且未确认的行。确认后方案字段不可改。"""

from __future__ import annotations

import re
import hmac
import json
import shutil
import tempfile
from datetime import date, datetime, timedelta
from decimal import ROUND_CEILING, ROUND_DOWN, Decimal
from io import BytesIO
from pathlib import Path
from typing import Any

from openpyxl import Workbook, load_workbook
from openpyxl.styles import Alignment, Font
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session, load_only

from core.config import get_settings
from core.errors import ConflictError, ForbiddenError, NotFoundError
from integrations.drm_service import decrypt_upload_file_if_available
from models.immunology import SerumImmAntigen, SerumImmProject, SerumImmStep
from models.molecular_cell import (
    MolecularLnpOrder,
    MolecularLnpWeekly,
    MolecularLnpYieldFormula,
    MolecularMrnaCheckout,
    MolecularMrnaStock,
)
from modules.molecular_cell.lnp.amount import (
    _split_ids as _split_antigen_ids,
    date_text,
    format_quantity,
    is_lnp_text,
    parse_quantity,
    stock_remaining,
    week_monday,
)
from modules.molecular_cell.lnp.drafts import is_manual_key, manual_kind, weekly_drafts
from modules.molecular_cell.lnp.library_service import (
    CHECKOUT_APPROVED,
    CHECKOUT_PENDING,
    serialize_stock,
    submit_checkout,
)
from modules.molecular_cell.lnp.yield_formula import FormulaError, require_invertible
from modules.molecular_cell.lnp.order_service import (
    _choose_order,
    _scheme_dicts,
    attach_order_components,
    copy_weekly_lipid,
    reverse_single_mrna,
)
from modules.molecular_cell.module_manage import reject_remark_change
from utils.clock import now_local, today_local
from utils.excel import (
    BODY_ALIGN,
    BODY_FONT,
    HEADER_ALIGN,
    HEADER_FILL,
    HEADER_FONT,
    THIN_BORDER,
    auto_fit_worksheet_columns,
    xlsx_response,
)
from utils.filter_values import like_contains
from utils.header_filters import HeaderColumn, header_column_values, header_filter_clauses, header_sort_clauses
from utils.model_fields import clean_field, model_fields
from utils.normalize import parse_row_id
from utils.pagination import paginate_select, parse_page_limit
from utils.workbench_queue import lock_queue

_W = MolecularLnpWeekly
_F = MolecularLnpYieldFormula
_S = MolecularMrnaStock
_C = MolecularMrnaCheckout
_CHECKOUT_NOS_LIMIT = 2000
STATUS_OPEN = "待确认"
STATUS_DONE = "已确认"
STATUS_DELETED = "已删除"
STATUS_OPTIONS = (STATUS_OPEN, STATUS_DONE)
# 方案行删除时新插入的每周行。首次确认要抄下单脂质。驳回会清掉确认人，不会带这个记号。
DELETE_INSERT_MARK = "handoff-delete-insert"
HANDOFF_REMARK_STUB = "handoff-remark|"
REJECT_PERMISSION = "molecular.lnp_weekly.reject"
WEEKLY_MANAGE_PERMISSION = "molecular.lnp_weekly.manage"
HANDOVER_SUFFIX = "LNP-mRNA交接单"
_BARE_PREP_VOLUME = re.compile(r"^(\d+(?:\.\d+)?)\s*/\s*(\d+(?:\.\d+)?)$")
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
    """周一到周五是今天所在自然周，周六、周日是下一自然周。返回该周周一。"""
    today = now_local().date()
    monday = week_monday(today)
    if today.weekday() >= 5:
        return monday + timedelta(days=7)
    return monday


def is_handoff_remark_stub(source_key: Any) -> bool:
    return str(source_key or "").startswith(HANDOFF_REMARK_STUB)


def _without_remark_stubs(rows: list[_W]) -> list[_W]:
    return [row for row in rows if not is_handoff_remark_stub(row.source_key)]


def _weekly_work_rows(rows: list[_W]) -> list[_W]:
    """质控、得率、出库只处理还在每周流程里的行。备注占位和中转已删除的行跳过。"""
    return [row for row in _without_remark_stubs(rows) if row.status != STATUS_DELETED]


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
    "adjuvant_name": 64,
    "lnp_prep_volume": 64,
    "mouse_count": 64,
    "other_component": 64,
    "rna_kind": 64,
    "segment_choice": 64,
    "stock_location": 2000,
    "antigen_name": 255,
    "gap_note": 255,
    "owner_name": 64,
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
    row.owner_name = _clamp_weekly("owner_name", draft.get("owner_name"))
    row.concentration = None


def generate_week(db: Session, week_start: date | None = None) -> dict[str, int]:
    """刷新库里已有的未确认行。不新建、不删除。已确认和已删除的行不改。阶段以「冲击」开头的步骤不写入。"""
    monday = week_start or _current_monday()
    lock_queue(db, _W)
    projects, mice, antigens, steps = _scheme_dicts(db)
    drafts = weekly_drafts(projects, mice, antigens, steps, monday, skip_boost=True)
    keys = {_clamp_weekly("source_key", draft["source_key"]) for draft in drafts if draft.get("source_key")}
    existing_by_key: dict[str, _W] = (
        {row.source_key: row for row in db.scalars(select(_W).where(_W.source_key.in_(keys))).all() if row.source_key}
        if keys
        else {}
    )
    created = updated = unchanged = removed = 0
    stocks = list(db.scalars(select(_S)).all())
    draft_map = {
        _clamp_weekly("source_key", draft.get("source_key")): draft
        for draft in drafts
        if draft.get("source_key")
    }
    for draft in drafts:
        skey = _clamp_weekly("source_key", draft["source_key"])
        row = existing_by_key.get(skey)
        if row is None:
            row = db.scalar(select(_W).where(_W.source_key == skey))
            if row is not None:
                existing_by_key[skey] = row
        if row is None:
            continue
        if row.status in (STATUS_DONE, STATUS_DELETED):
            unchanged += 1
            continue
        clear_yield = _yield_inputs_changed(row, draft)
        _apply_draft(row, draft, None)
        _fill_scheme_labels(row, draft)
        if clear_yield:
            row.mrna_amount = None
            row.mrna_conc = None
            row.mrna_volume = None
        _assign_plan_fields(row, _row_plan_parts(db, row, stocks, draft_map))
        updated += 1
    db.commit()
    return {"created": created, "updated": updated, "unchanged": unchanged, "removed": removed}


def sees_confirmed_only(context: Any = None) -> bool:
    if context is None:
        return False
    holds = getattr(context, "holds", None)
    if callable(holds):
        return bool(holds(WEEKLY_MANAGE_PERMISSION))
    return False


HEADER_COLUMNS = {
    "dose_date": HeaderColumn(_W.dose_date, "date"),
    "project_code": HeaderColumn(_W.project_code),
    "target_name": HeaderColumn(_W.target_name),
    "species": HeaderColumn(_W.species),
    "owner_name": HeaderColumn(_W.owner_name),
}


def _filters(
    data: dict[str, Any], monday: date, _viewer: str | None = None, *, header_except: str | None = None,
) -> list[Any]:
    filters = [_W.week_start == monday, _W.status == STATUS_DONE]
    keyword = str(data.get("keyword") or "").strip()
    if keyword:
        filters.append(or_(
            like_contains(_W.project_code, keyword),
            like_contains(_W.target_name, keyword),
            like_contains(_W.species, keyword),
            like_contains(_W.antigen_name, keyword),
            like_contains(_W.lipid, keyword),
            like_contains(_W.owner_name, keyword),
            like_contains(_W.rna_kind, keyword),
        ))
    exported = data.get("export_status")
    if exported == "已导出":
        filters.append(_W.exported_on.is_not(None))
    elif exported == "未导出":
        filters.append(_W.exported_on.is_(None))
    elif exported:
        raise ValueError("导出状态不正确")
    filters.extend(header_filter_clauses(None, HEADER_COLUMNS, data.get("field_filters"), except_field=header_except))
    return filters


def get_column_values(db: Session, data: dict[str, Any]) -> dict[str, Any]:
    monday = parse_week_start(data.get("week_start"))
    return header_column_values(
        db, HEADER_COLUMNS, data,
        lambda stmt, payload, field: stmt.where(*_filters(payload, monday, header_except=field)),
        id_column=_W.id,
    )


def _header_order(data: dict[str, Any]) -> tuple:
    column = HEADER_COLUMNS.get(str(data.get("sort_field") or ""))
    direction = data.get("sort_dir")
    if column is not None and direction in ("asc", "desc"):
        return header_sort_clauses(column, direction, _W.id)
    return ()


def _stats(db: Session, data: dict[str, Any], monday: date, viewer: str | None = None) -> dict[str, int]:
    filtered = {key: value for key, value in (data or {}).items() if key != "status"}
    counts = dict(db.execute(
        select(_W.status, func.count()).where(*_filters(filtered, monday, viewer)).group_by(_W.status)
    ).all())
    return {status: int(counts.get(status) or 0) for status in STATUS_OPTIONS}


def fill_blank_owners(db: Session, monday: date) -> None:
    """未确认且负责人为空的行，按当周草稿补上。已确认和已删除的不改。对不上或负责人为空仍空着。"""
    rows = _without_remark_stubs(list(db.scalars(select(_W).where(
        _W.week_start == monday,
        _W.status != STATUS_DONE,
        _W.status != STATUS_DELETED,
        ~_W.source_key.like("manual|%"),
        or_(_W.owner_name.is_(None), _W.owner_name == ""),
    )).all()))
    if not rows:
        return
    codes: set[str] = set()
    experiment_ids: set[str] = set()
    for row in rows:
        code = str(row.project_code or "").strip()
        if code:
            codes.add(code)
        parts = str(row.source_key or "").split("|")
        if len(parts) >= 2 and parts[1].startswith("exp:"):
            exp_id = parts[1][4:].strip()
            if exp_id:
                experiment_ids.add(exp_id)
    projects, mice, antigens, steps = _scheme_dicts(db, codes=codes, experiment_ids=experiment_ids)
    if not projects:
        return
    drafts = {
        _clamp_weekly("source_key", draft.get("source_key")): draft
        for draft in weekly_drafts(projects, mice, antigens, steps, monday)
        if draft.get("source_key")
    }
    changed = False
    for row in rows:
        draft = drafts.get(row.source_key)
        if draft is None:
            continue
        owner = _clamp_weekly("owner_name", draft.get("owner_name"))
        if not owner or (row.owner_name or "").strip():
            continue
        row.owner_name = owner
        changed = True
    if changed:
        db.commit()


def week_progress(db: Session, monday: date) -> dict[str, Any]:
    """按免疫中转站这一周的方案课题计，同一负责人放一起。

    还没写入每周表的也算未确认。每周行是已确认才算确认；没有这一行，或这一行不是已确认，都算未确认。
    中转已删除的方案行不计入。手填不计入。不按每周表里多出来的行计。
    """
    from modules.molecular_cell.lnp.handoff import list_handoff

    buckets: dict[str, list[int]] = {}
    blank = 0
    for item in list_handoff(db, monday.isoformat()).get("items") or []:
        if item.get("manual") or item.get("deleted"):
            continue
        done = bool(item.get("confirmed"))
        text = str(item.get("owner_name") or "").strip()
        if not text:
            if not done:
                blank += 1
            continue
        confirmed, pending = buckets.get(text, [0, 0])
        if done:
            confirmed += 1
        else:
            pending += 1
        buckets[text] = [confirmed, pending]
    owners = [
        {"owner_name": name, "confirmed": confirmed, "pending": pending}
        for name, (confirmed, pending) in sorted(buckets.items())
    ]
    pending_owners = [
        {"owner_name": item["owner_name"], "count": item["pending"]}
        for item in owners
        if item["pending"]
    ]
    return {
        "all_confirmed": not pending_owners and blank == 0,
        "pending_owners": pending_owners,
        "blank_owner": blank,
        "owners": owners,
    }


def _is_boost_stage(stage: Any) -> bool:
    return str(stage or "").strip().startswith("冲击")


def _blank_last(value: Any) -> tuple[int, str]:
    text = str(value or "").strip()
    return (1, "") if not text else (0, text)


def _confirmed_only_sort_key(row: _W, is_boost: bool) -> tuple:
    dose = row.dose_date or date.max
    return (
        0 if is_boost else 1,
        _blank_last(row.lipid),
        str(row.target_name or "").strip(),
        _blank_last(row.species),
        dose,
        row.id or 0,
    )


def boost_row_ids(db: Session, rows: list[_W]) -> set[int]:
    """冲击免看免疫步骤阶段名，阶段以「冲击」开头（冲击、冲击免疫）。中转手填的冲击同样算。不另建状态。"""
    if not rows:
        return set()
    marked: set[int] = set()
    scheme_rows: list[_W] = []
    for row in rows:
        if manual_kind(row.source_key) == "冲击":
            if row.id is not None:
                marked.add(row.id)
            continue
        scheme_rows.append(row)
    codes: set[str] = set()
    experiment_ids: set[str] = set()
    for row in scheme_rows:
        code = str(row.project_code or "").strip()
        if code:
            codes.add(code)
            continue
        parts = str(row.source_key or "").split("|")
        if len(parts) >= 2 and parts[1].startswith("exp:"):
            experiment_ids.add(parts[1][4:].strip())
    projects: list[SerumImmProject] = []
    if codes:
        projects.extend(db.scalars(
            select(SerumImmProject).where(SerumImmProject.project_code.in_(codes))
        ).all())
    if experiment_ids:
        projects.extend(db.scalars(
            select(SerumImmProject).where(SerumImmProject.experiment_id.in_(experiment_ids))
        ).all())
    experiments_for_code: dict[str, set[str]] = {}
    for project in projects:
        experiment_id = str(project.experiment_id or "").strip()
        code = str(project.project_code or "").strip()
        if not experiment_id:
            continue
        experiment_ids.add(experiment_id)
        if code:
            experiments_for_code.setdefault(code, set()).add(experiment_id)
    if not experiment_ids:
        return marked
    steps = db.scalars(select(SerumImmStep).where(SerumImmStep.experiment_id.in_(experiment_ids))).all()
    antigens = db.scalars(select(SerumImmAntigen).where(SerumImmAntigen.experiment_id.in_(experiment_ids))).all()
    antigen_by_id = {
        (str(antigen.experiment_id or "").strip(), str(antigen.antigen_id or "").strip()): antigen
        for antigen in antigens
        if str(antigen.antigen_id or "").strip()
    }
    events: set[tuple[str, str, str]] = set()
    for step in steps:
        if not _is_boost_stage(step.stage_name):
            continue
        day = date_text(step.date_actual)
        experiment_id = str(step.experiment_id or "").strip()
        if not day or not experiment_id:
            continue
        for antigen_id in _split_antigen_ids(step.antigen_id):
            antigen = antigen_by_id.get((experiment_id, antigen_id))
            if antigen is None or not is_lnp_text(getattr(antigen, "antigen_type", None)):
                continue
            name = str(getattr(antigen, "antigen_name", None) or "").strip()
            if name:
                events.add((experiment_id, day, name))
    for row in scheme_rows:
        day = row.dose_date.isoformat() if isinstance(row.dose_date, date) else date_text(row.dose_date)
        name = str(row.antigen_name or "").strip()
        if not day or not name:
            continue
        code = str(row.project_code or "").strip()
        candidates = experiments_for_code.get(code, set()) if code else set()
        if not candidates:
            parts = str(row.source_key or "").split("|")
            if len(parts) >= 2 and parts[1].startswith("exp:"):
                candidates = {parts[1][4:].strip()}
        if any((experiment_id, day, name) in events for experiment_id in candidates):
            marked.add(row.id)
    return marked


def _attach_order_kind(db: Session, items: list[dict[str, Any]], rows: list[_W] | None = None) -> None:
    """打开列表就给已有行补类型。冲击或常规，不写库，也不另建状态。"""
    if not items:
        return
    if rows is None:
        ids = [item.get("id") for item in items if item.get("id")]
        rows = list(db.scalars(select(_W).where(_W.id.in_(ids))).all()) if ids else []
    marked = boost_row_ids(db, rows)
    for item in items:
        item["order_kind"] = "冲击" if item.get("id") in marked else "常规"


def _confirmed_only_page(db: Session, filters: list[Any], payload: dict[str, Any]) -> dict[str, Any]:
    order = _header_order(payload)
    rows = list(db.scalars(select(_W).where(*filters).order_by(*order)).all())
    boost_ids = boost_row_ids(db, rows)
    if not order:
        rows.sort(key=lambda row: _confirmed_only_sort_key(row, row.id in boost_ids))
    page, limit = parse_page_limit(payload)
    total = len(rows)
    last_page = max(1, (total + limit - 1) // limit)
    if page > last_page:
        page = last_page
    page_rows = rows[(page - 1) * limit: page * limit]
    items = []
    for row in page_rows:
        item = row.to_dict()
        if row.id in boost_ids:
            item["boost_label"] = "冲击"
        items.append(item)
    return {"items": items, "total": total, "page": page, "limit": limit}


def get_list(
    db: Session,
    data: dict[str, Any],
    viewer: str | None = None,
    *,
    refresh: bool = True,
    manager_view: bool = False,
) -> dict[str, Any]:
    payload = data or {}
    monday = parse_week_start(payload.get("week_start"))
    if refresh:
        fill_blank_owners(db, monday)
        refresh_week_yield(db, monday)
    filters = _filters(payload, monday, viewer)
    if manager_view:
        result = _confirmed_only_page(db, filters, payload)
    else:
        result = paginate_select(
            db,
            select(_W).where(*filters),
            select(func.count()).select_from(_W).where(*filters),
            payload,
            order_by=_header_order(payload) or (_W.dose_date.asc(), _W.id.asc()),
            serialize_rows=lambda rows: [row.to_dict() for row in rows],
            clamp_page=True,
            stats=_stats(db, payload, monday, viewer),
        )
    if manager_view:
        result["stats"] = _stats(db, payload, monday, viewer)
        result["progress"] = week_progress(db, monday)
    shown = result.get("items") or []
    _present_week(db, shown, monday)
    _attach_order_kind(db, shown)
    attach_type_mismatch(db, shown)
    result["week_start"] = monday.isoformat()
    return result


def display_prep_volume(value: Any) -> str | None:
    """数字/数字且两边都没有单位时，显示成数字ug/数字ul。已经带单位的原样返回。不写库。"""
    text = str(value or "").strip()
    if not text:
        return None
    matched = _BARE_PREP_VOLUME.fullmatch(text)
    if matched is None:
        return text
    return f"{matched.group(1)}ug/{matched.group(2)}ul"


def _attach_prep_volume(db: Session, items: list[dict[str, Any]], monday: date) -> None:
    """方案行按当周这一步带出定容体积、区段选择和其它添加组分。手填行定容体积留库里存的数。不写库。对不上留空。已确认行的其它列不动。"""
    if not items:
        return
    projects, mice, antigens, steps = _scheme_dicts(db)
    drafts = weekly_drafts(projects, mice, antigens, steps, monday, skip_boost=True, with_handoff=True)
    by_key = {}
    for draft in drafts:
        skey = _clamp_weekly("source_key", draft.get("source_key"))
        if skey:
            by_key[skey] = draft
    for item in items:
        draft = by_key.get(item.get("source_key"))
        if draft is None:
            if not is_manual_key(item.get("source_key")):
                item["lnp_prep_volume"] = None
            item["segment_choice"] = None
            item["other_component"] = None
            continue
        item["lnp_prep_volume"] = draft.get("lnp_prep_volume")
        item["segment_choice"] = draft.get("segment_choice")
        item["other_component"] = draft.get("other_component")


def _present_week(db: Session, items: list[dict[str, Any]], monday: date) -> None:
    """先放方案这一步，下单对应格有字再盖上。定容体积只改显示。不写方案，也不写下单。"""
    _attach_prep_volume(db, items, monday)
    attach_order_components(db, items)
    for item in items:
        item["lnp_prep_volume"] = display_prep_volume(item.get("lnp_prep_volume"))


def _owns(row: _W, actor: str | None) -> bool:
    owner = (row.owner_name or "").strip()
    name = (actor or "").strip()
    return bool(owner and name and owner == name)


def confirm(db: Session, data: dict[str, Any], confirmed_by: str | None = None) -> dict[str, Any]:
    row_id = parse_row_id((data or {}).get("id"))
    if row_id is None:
        raise ValueError("需求 ID 不正确")
    row = db.scalar(select(_W).where(_W.id == row_id).with_for_update())
    if row is None:
        raise NotFoundError(MISSING_ROW)
    if row.status == STATUS_DONE:
        raise ValueError("已经确认，不能再改")
    if row.status == STATUS_DELETED:
        raise ValueError("已删除，先恢复再确认")
    if is_manual_key(row.source_key):
        raise ValueError("手填的行要在免疫LNP下单中转确认")
    if not _owns(row, confirmed_by):
        raise ForbiddenError("只能确认自己负责的行")
    if row.confirmed_by == DELETE_INSERT_MARK:
        copy_weekly_lipid(db, row)
    row.status = STATUS_DONE
    row.confirmed_by = (confirmed_by or "").strip() or None
    row.confirmed_at = now_local()
    db.flush()
    from modules.molecular_cell.menu_unread.service import remember_new
    remember_new(db, "lnp_weekly", row.id)
    db.commit()
    db.refresh(row)
    return row.to_dict()


def _confirm_week(week_start: Any) -> date:
    monday = parse_week_start(week_start)
    if week_start != monday.isoformat():
        raise ValueError("请指定预览周的周一日期")
    return monday


def _pending_query(monday: date, name: str):
    return (
        select(_W)
        .options(load_only(
            _W.id, _W.source_key, _W.updated_at, _W.status, _W.owner_name,
            _W.project_code, _W.dose_date, _W.target_name, _W.species,
            _W.antigen_name, _W.lipid, _W.confirmed_by,
        ))
        .where(
            _W.week_start == monday,
            _W.status.in_((STATUS_OPEN, "未确认")),
            _W.owner_name == name,
            ~_W.source_key.like("manual|%"),
            ~_W.source_key.startswith(HANDOFF_REMARK_STUB, autoescape=True),
        )
        .order_by(_W.id.asc())
        .execution_options(populate_existing=True)
    )


def _preview_token(monday: date, actor_id: int, name: str, rows: list[_W]) -> str:
    # 无需保存预览状态。签名只覆盖预览过的行，新来的行不参与确认。
    versions = [
        (r.id, r.source_key, r.updated_at, r.status, r.project_code, r.dose_date, r.target_name, r.species)
        for r in rows
    ]
    payload = json.dumps(["lnp-weekly-confirm", monday, actor_id, name, versions], default=str)
    return hmac.digest(get_settings().secret_key.encode(), payload.encode(), "sha256").hex()


def preview_confirm_batch(db: Session, week_start: str, *, actor: str, actor_id: int) -> dict[str, Any]:
    monday = _confirm_week(week_start)
    name = actor.strip()
    rows = [r for r in db.scalars(_pending_query(monday, name)) if _owns(r, name)] if name else []
    return {
        "week_start": monday.isoformat(),
        "items": [
            {
                "id": r.id, "project_code": r.project_code, "dose_date": r.dose_date.isoformat() if r.dose_date else None,
                "target_name": r.target_name, "species": r.species,
            }
            for r in rows
        ],
        "preview_token": _preview_token(monday, actor_id, name, rows) if rows else None,
    }


def confirm_batch(
    db: Session, week_start: str, *, actor: str, actor_id: int, ids: list[int], preview_token: str,
) -> dict[str, Any]:
    """事务内只锁定、校验预览的明确范围，任何一行失效都不写。"""
    monday = _confirm_week(week_start)
    name = actor.strip()
    if not name or not preview_token or not ids:
        raise ValueError("请先预览待确认行")
    if any(type(i) is not int or not 0 < i < 2**63 for i in ids) or len(set(ids)) != len(ids):
        raise ValueError("待确认行 ID 无效或重复，请重新预览")
    rows = list(db.scalars(_pending_query(monday, name).where(_W.id.in_(ids)).with_for_update()))
    if (
        len(rows) != len(ids)
        or any(not _owns(row, name) for row in rows)
        or not hmac.compare_digest(_preview_token(monday, actor_id, name, rows), preview_token)
    ):
        db.rollback()
        raise ConflictError("待确认范围已变化，未确认任何行，请重新预览")
    now = now_local()
    from modules.molecular_cell.menu_unread.service import remember_new
    for row in rows:
        if row.confirmed_by == DELETE_INSERT_MARK:
            copy_weekly_lipid(db, row)
        row.status = STATUS_DONE
        row.confirmed_by = name
        row.confirmed_at = now
        db.flush()
        remember_new(db, "lnp_weekly", row.id)
    db.commit()
    return {"confirmed": len(rows), "week_start": monday.isoformat()}


def save_remark(db: Session, data: dict[str, Any], *, can_manage_remark: bool = True) -> dict[str, Any]:
    """只写备注。已确认的行也能改，不碰状态、确认人、浓度和其它列。只有模块管理人和总管理能改。"""
    payload = data or {}
    row_id = parse_row_id(payload.get("id"))
    if row_id is None:
        raise ValueError("需求 ID 不正确")
    row = db.scalar(select(_W).where(_W.id == row_id).with_for_update())
    if row is None:
        raise NotFoundError(MISSING_ROW)
    cleaned = clean_field(_REMARK, payload.get("remark"), keep_breaks=True)
    reject_remark_change(can_manage_remark, row.remark, cleaned)
    row.remark = cleaned
    db.commit()
    db.refresh(row)
    payload = row.to_dict()
    if payload.get("confirmed_by") == DELETE_INSERT_MARK:
        payload["confirmed_by"] = None
    return payload


def delete_row(db: Session, row_id: int) -> dict[str, int]:
    """只删这一行每周需求。待确认和已确认都能删。不改免疫步骤，也不改下单。"""
    row = db.scalar(select(_W).where(_W.id == row_id).with_for_update())
    if row is None:
        raise NotFoundError(MISSING_ROW)
    deleted_id = int(row.id)
    db.delete(row)
    db.commit()
    return {"id": deleted_id}


def can_reject_weekly(context: Any) -> bool:
    if context is None:
        return False
    holds = getattr(context, "holds", None)
    if callable(holds):
        return bool(holds(WEEKLY_MANAGE_PERMISSION, REJECT_PERMISSION))
    return False


def reject_row(db: Session, row_id: int, *, can_reject: bool = False) -> dict[str, Any]:
    """已确认改回待确认。确认人和确认时间清掉。不删行，不另起一行，其它列不动。"""
    if not can_reject:
        raise ForbiddenError("没有权限驳回每周需求")
    row = db.scalar(select(_W).where(_W.id == row_id).with_for_update())
    if row is None:
        raise NotFoundError(MISSING_ROW)
    if row.status != STATUS_DONE:
        raise ValueError("还没确认，不用驳回")
    row.status = STATUS_OPEN
    row.confirmed_by = None
    row.confirmed_at = None
    db.commit()
    db.refresh(row)
    return row.to_dict()


EXPORT_COLUMNS = (
    ("order_kind", "类型"),
    ("dose_date", "要打的日期"),
    ("project_code", "项目编号"),
    ("target_name", "靶点"),
    ("species", "种属"),
    ("single_amount", "单次免疫量"),
    ("immune_times", "免疫次数"),
    ("lipid", "脂质"),
    ("other_component", "其它添加组分"),
    ("cage_position", "笼位"),
    ("stock_location", "库存位置"),
    ("owner_name", "项目负责人"),
    ("qc_encapsulation", "包封率"),
    ("qc_concentration", "质控浓度"),
    ("qc_particle_size", "粒径"),
    ("status", "状态"),
    ("mrna_conc", "mRNA浓度"),
    ("mrna_amount", "mRNA量"),
    ("mrna_volume", "mRNA体积"),
    ("rna_kind", "mRNA类型"),
)
QC_COLUMNS = (
    ("qc_encapsulation", "包封率"),
    ("qc_concentration", "质控浓度"),
    ("qc_particle_size", "粒径"),
)
QC_IMPORT_HEADERS = ("要打的日期", "项目编号", "靶点", "种属", "包封率", "质控浓度", "粒径")
_QC_LIMIT = 64
_IMPORT_LIMIT = 2000


def _export_ids(value: Any) -> list[int]:
    if not isinstance(value, (list, tuple)) or not value:
        raise ValueError("先勾选要导出的行")
    ids: list[int] = []
    for item in value:
        row_id = parse_row_id(item)
        if row_id is None:
            raise ValueError("导出的行不正确")
        if row_id not in ids:
            ids.append(row_id)
    if not ids:
        raise ValueError("先勾选要导出的行")
    return ids


def _handover_value(item: dict[str, Any], key: str, handover_on: date | None) -> Any:
    if key == "handover_date":
        return handover_on.isoformat() if handover_on else item.get("exported_on")
    value = item.get(key)
    if isinstance(value, datetime):
        return value.date().isoformat()
    if isinstance(value, date):
        return value.isoformat()
    return value


def _handover_book(items: list[dict[str, Any]], stamp: str, handover_on: date | None) -> BytesIO:
    headers = [label for _key, label in EXPORT_COLUMNS] + ["交接日期"]
    keys = [key for key, _label in EXPORT_COLUMNS] + ["handover_date"]
    book = Workbook()
    sheet = book.active
    sheet.title = stamp[:31]
    title_font = Font(name="微软雅黑", size=14, bold=True, color="303133")
    sheet.merge_cells(start_row=1, start_column=1, end_row=1, end_column=len(headers))
    title = sheet.cell(row=1, column=1, value=stamp)
    title.font = title_font
    title.alignment = Alignment(horizontal="left", vertical="center")
    sheet.row_dimensions[1].height = 24
    for col, label in enumerate(headers, start=1):
        cell = sheet.cell(row=2, column=col, value=label)
        cell.font = HEADER_FONT
        cell.fill = HEADER_FILL
        cell.alignment = HEADER_ALIGN
        cell.border = THIN_BORDER
    sheet.row_dimensions[2].height = 22
    for offset, row in enumerate(items):
        for col, key in enumerate(keys, start=1):
            cell = sheet.cell(row=3 + offset, column=col, value=_handover_value(row, key, handover_on) or "")
            cell.font = BODY_FONT
            cell.alignment = BODY_ALIGN
            cell.border = THIN_BORDER
            if isinstance(cell.value, str):
                cell.number_format = "@"
        sheet.row_dimensions[3 + offset].height = 18
    sheet.freeze_panes = "A3"
    auto_fit_worksheet_columns(sheet)
    output = BytesIO()
    book.save(output)
    output.seek(0)
    return output


def export_week(db: Session, data: dict[str, Any], *, record_export: bool = True):
    """只读副本沿用已保存的数据，不加写锁、不回填、不登记导出。

    正式导出可以重复。已经有首次日期的行再导不改这一天，也不改这一行其它字段。
    """
    ids = _export_ids((data or {}).get("ids"))
    query = select(_W).where(_W.id.in_(ids), _W.status == STATUS_DONE).order_by(_W.dose_date.asc(), _W.id.asc())
    if data.get("week_start"):
        query = query.where(_W.week_start == parse_week_start(data["week_start"]))
    query = query.execution_options(populate_existing=True)
    chosen = db.scalars(query.with_for_update() if record_export else query).all()
    if not chosen:
        raise ValueError("没有可导出的已确认行")
    if data.get("week_start") and len(chosen) != len(ids):
        raise ConflictError("导出范围已变化，请刷新后重试")
    handover_on = today_local()
    stamp = f"{handover_on.strftime('%Y%m%d')}{HANDOVER_SUFFIX}"
    if not record_export:
        stamp += "-当前数据副本"
    pending = [row for row in chosen if row.exported_on is None] if record_export else []
    if pending:
        drafts = _draft_map(db, pending[0].week_start)
        stocks = list(db.scalars(select(_S)).all())
        for row in pending:
            _assign_plan_fields(row, _row_plan_parts(db, row, stocks, drafts))
    items = [row.to_dict() for row in chosen]
    grouped: dict[str, list[dict[str, Any]]] = {}
    for item in items:
        grouped.setdefault(str(item.get("week_start") or ""), []).append(item)
    for week, group in grouped.items():
        _present_week(db, group, parse_week_start(week))
    _attach_order_kind(db, items, list(chosen))
    attach_type_mismatch(db, items)
    output = _handover_book(items, stamp, handover_on if record_export else None)
    response = xlsx_response(db, output, f"{stamp}.xlsx")
    if pending:
        exported_ids = [row.id for row in pending]
        for row in pending:
            row.exported_on = handover_on
        from modules.molecular_cell.menu_unread.service import forget_now
        forget_now(db, "lnp_weekly", exported_ids, commit=False)
        db.commit()
    return response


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
    existing = _weekly_work_rows(list(
        db.scalars(select(_W).where(_W.week_start == monday).with_for_update()).all()
    ))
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
    week_rows = _weekly_work_rows(list(db.scalars(
        select(_W).where(_W.week_start == monday).order_by(_W.dose_date.asc(), _W.id.asc())
    ).all()))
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


def calculate_week(db: Session, week_start: Any, formulas: list[dict[str, Any]] | None = None) -> dict[str, Any]:
    """只算这一周。mRNA 量用单次质量，不用脂质公式表覆盖。算不出的行留空，不让整周失败。"""
    monday = parse_week_start(week_start)
    saved = save_formulas(db, formulas) if formulas is not None else {"formula_errors": []}
    lock_queue(db, _W)
    rows = _weekly_work_rows(list(db.scalars(
        select(_W).where(_W.week_start == monday).order_by(_W.dose_date.asc(), _W.id.asc())
    ).all()))
    drafts = _draft_map(db, monday)
    stocks = list(db.scalars(select(_S)).all())
    calculated = 0
    failed: list[dict[str, Any]] = []
    for row in rows:
        _fill_scheme_labels(row, drafts.get(row.source_key))
        solved = reverse_single_mrna(row.single_amount, row.lipid)
        if solved is None:
            row.mrna_amount = None
            failed.append(_note(row, "反推不了"))
        else:
            row.mrna_amount = format_quantity(solved)
            calculated += 1
        _assign_plan_fields(row, _row_plan_parts(db, row, stocks, drafts))
    db.commit()
    return {
        "week_start": monday.isoformat(),
        "calculated": calculated,
        "failed": failed,
        "formula_errors": saved.get("formula_errors") or [],
    }


def _text(value: Any) -> str:
    return str(value or "").strip()


def _draft_map(db: Session, monday: date) -> dict[str, dict[str, Any]]:
    projects, mice, antigens, steps = _scheme_dicts(db)
    drafts = weekly_drafts(projects, mice, antigens, steps, monday, skip_boost=True, with_handoff=True)
    by_key: dict[str, dict[str, Any]] = {}
    for draft in drafts:
        skey = _clamp_weekly("source_key", draft.get("source_key"))
        if skey:
            by_key[skey] = draft
    return by_key


def _fill_scheme_labels(row: _W, draft: dict[str, Any] | None) -> bool:
    """方案行上还空着的 RNA 种类和区段，用这一步原文补上。手填行不动。已有字不覆盖。"""
    if draft is None or is_manual_key(row.source_key):
        return False
    changed = False
    if not _text(row.segment_choice):
        segment = _clamp_weekly("segment_choice", draft.get("segment_choice"))
        if segment:
            row.segment_choice = segment
            changed = True
    if not _text(row.rna_kind):
        kind = _clamp_weekly("rna_kind", draft.get("rna_kind"))
        if kind:
            row.rna_kind = kind
            changed = True
    return changed


def _conc_text(parts: list[dict[str, Any]]) -> str | None:
    if not parts:
        return None
    if len(parts) == 1:
        text = _text(parts[0].get("conc"))
        return text[:64] or None
    joined = "+".join(_text(part.get("conc")) for part in parts)
    return joined[:64] or None


def _volume_term(qty: Decimal, conc: Any) -> str:
    number = parse_quantity(conc)
    if number is None or number <= 0:
        return ""
    try:
        return format_quantity(qty / number)
    except Exception:
        return ""


def _volume_text(parts: list[dict[str, Any]]) -> str | None:
    if not parts:
        return None
    terms = [term for term in (_volume_term(part["qty"], part.get("conc")) for part in parts) if term]
    if not terms:
        return None
    if len(terms) == 1:
        return terms[0]
    total = Decimal(0)
    for term in terms:
        parsed = parse_quantity(term)
        if parsed is not None:
            total += parsed
    shown = "+".join(terms) + "=" + format_quantity(total)
    return shown[:255]


def _location_text(parts: list[dict[str, Any]]) -> str | None:
    codes: list[str] = []
    for part in parts:
        for code in part.get("locations") or []:
            text = str(code or "").strip()
            if text and text not in codes:
                codes.append(text)
    joined = "、".join(codes)
    return joined[:2000] or None


def _need_mrna(row: _W) -> Decimal | None:
    """单次 mRNA 量：已有 mrna_amount 用原文；空着才按这一行的单次免疫量和脂质反推。"""
    if _text(row.mrna_amount):
        stored = parse_quantity(row.mrna_amount)
        if stored is None or not stored.is_finite() or stored <= 0:
            return None
        return stored
    solved = reverse_single_mrna(row.single_amount, row.lipid)
    if solved is None or not solved.is_finite() or solved <= 0:
        return None
    return solved


def _assign_plan_fields(row: _W, parts: list[dict[str, Any]]) -> bool:
    """对上批次就写浓度、体积和这次算进去的库存位置。对不上不改手填浓度。没有可算的体积就留空。"""
    changed = False
    if parts:
        conc = _conc_text(parts)
        if row.mrna_conc != conc:
            row.mrna_conc = conc
            changed = True
    volume = _volume_text(parts)
    if row.mrna_volume != volume:
        row.mrna_volume = volume
        changed = True
    location = _clamp_weekly("stock_location", _location_text(parts))
    if row.stock_location != location:
        row.stock_location = location
        changed = True
    return changed


def _own_checkout_qty(db: Session, row: _W) -> dict[int, Decimal]:
    nos = [part.strip() for part in str(row.checkout_request_nos or "").split(",") if part.strip()]
    if not nos:
        return {}
    owned: dict[int, Decimal] = {}
    for sid, qty_text in db.execute(
        select(_C.stock_id, _C.quantity).where(
            _C.request_no.in_(nos),
            _C.status.in_((CHECKOUT_PENDING, CHECKOUT_APPROVED)),
        )
    ).all():
        qty = parse_quantity(qty_text)
        if sid is not None and qty is not None and qty > 0:
            owned[int(sid)] = owned.get(int(sid), Decimal(0)) + qty
    return owned


def _pending_by_stock(db: Session, stock_ids: list[int]) -> dict[int, Decimal]:
    pending: dict[int, Decimal] = {}
    if not stock_ids:
        return pending
    for sid, qty_text in db.execute(
        select(_C.stock_id, _C.quantity).where(
            _C.stock_id.in_(stock_ids),
            _C.status == CHECKOUT_PENDING,
        )
    ).all():
        qty = parse_quantity(qty_text)
        if sid is not None and qty is not None and qty > 0:
            pending[int(sid)] = pending.get(int(sid), Decimal(0)) + qty
    return pending


def _live_checkout_parts(db: Session, row: _W) -> list[dict[str, Any]] | None:
    """已经提出库的行，浓度、体积和位置按待审核或已通过的出库量写，不按剩余量重算。"""
    nos = list(dict.fromkeys(part.strip() for part in str(row.checkout_request_nos or "").split(",") if part.strip()))
    if not nos:
        return None
    found: dict[str, tuple[Any, Any]] = {}
    for req_no, qty_text, stock_id in db.execute(
        select(_C.request_no, _C.quantity, _C.stock_id).where(
            _C.request_no.in_(nos),
            _C.status.in_((CHECKOUT_PENDING, CHECKOUT_APPROVED)),
        )
    ).all():
        found[str(req_no)] = (qty_text, stock_id)
    parts: list[dict[str, Any]] = []
    for number in nos:
        pair = found.get(number)
        if pair is None:
            continue
        qty = parse_quantity(pair[0])
        if qty is None or qty <= 0:
            continue
        stock = db.get(_S, pair[1]) if pair[1] is not None else None
        parts.append({
            "qty": qty,
            "conc": stock.conc if stock is not None else None,
            "stock_id": pair[1],
            "locations": list(stock.locations or []) if stock is not None else [],
        })
    return parts or None


def _row_plan_parts(
    db: Session, row: _W, stocks: list[_S], drafts: dict[str, dict[str, Any]] | None = None,
) -> list[dict[str, Any]]:
    live = _live_checkout_parts(db, row)
    if live is not None:
        return live
    return _plan_parts(db, row, _matched_for(row, stocks, drafts))


def _plan_parts(db: Session, row: _W, matched: list[_S]) -> list[dict[str, Any]]:
    """按批号从前往后分这一行的 mRNA 量。靠前的不够就整批算上，剩下用后面的批。把自己已有的出库加回，避免打开页面把体积算没。"""
    need = _need_mrna(row)
    if need is None or not matched:
        return []
    stock_ids = [int(stock.id) for stock in matched if stock.id is not None]
    pending = _pending_by_stock(db, stock_ids)
    owned = _own_checkout_qty(db, row)
    parts: list[dict[str, Any]] = []
    for stock in matched:
        raw_left = stock_remaining(stock.inbound_total, stock.outbound_total)
        if raw_left is None:
            continue
        sid = int(stock.id or 0)
        left = raw_left - pending.get(sid, Decimal(0)) + owned.get(sid, Decimal(0))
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
        parts.append({
            "qty": submitted,
            "conc": stock.conc,
            "stock_id": stock.id,
            "locations": list(stock.locations or []),
        })
        need -= submitted
        if need <= 0:
            break
    return parts


def refresh_week_yield(db: Session, monday: date) -> None:
    """打开每周页时，给已确认行补区段和 RNA 种类，并按库存写出浓度、体积和库存位置。不扣库存。"""
    rows = list(db.scalars(
        select(_W).where(_W.week_start == monday, _W.status == STATUS_DONE)
    ).all())
    if not rows:
        return
    drafts = _draft_map(db, monday)
    stocks = list(db.scalars(select(_S)).all())
    changed = False
    for row in rows:
        if _fill_scheme_labels(row, drafts.get(row.source_key)):
            changed = True
        if _assign_plan_fields(row, _row_plan_parts(db, row, stocks, drafts)):
            changed = True
    if changed:
        db.commit()


def push_yield(db: Session, row: _W) -> None:
    """中转确认推进每周后写 mRNA 量和对应的浓度、体积、库存位置。不提出库。"""
    solved = reverse_single_mrna(row.single_amount, row.lipid)
    row.mrna_amount = format_quantity(solved) if solved is not None else None
    stocks = list(db.scalars(select(_S)).all())
    _assign_plan_fields(row, _row_plan_parts(db, row, stocks))


def attach_type_mismatch(db: Session, items: list[dict[str, Any]]) -> None:
    """对上下单且 RNA 种类和 mRNA 类型原文不同时标不一致。没有对上的下单不标。"""
    if not items:
        return
    codes = {_text(item.get("project_code")) for item in items}
    codes.discard("")
    grouped: dict[str, list[MolecularLnpOrder]] = {}
    if codes:
        for order in db.scalars(select(MolecularLnpOrder).where(MolecularLnpOrder.project_code.in_(codes))).all():
            grouped.setdefault(_text(order.project_code), []).append(order)
    for item in items:
        chosen = _choose_order(
            grouped.get(_text(item.get("project_code"))) or [],
            item.get("target_name"),
            item.get("species"),
            item.get("antigen_name"),
        )
        item["type_mismatch"] = bool(
            chosen is not None and _text(item.get("rna_kind")) != _text(chosen.mrna_type)
        )


def attach_order_type_mismatch(db: Session, items: list[dict[str, Any]]) -> None:
    """下单页：已确认的每周行对上这张单，且类型原文不同，才标不一致。"""
    if not items:
        return
    codes = {_text(item.get("project_code")) for item in items}
    codes.discard("")
    if not codes:
        for item in items:
            item["type_mismatch"] = False
        return
    grouped: dict[str, list[MolecularLnpOrder]] = {}
    for order in db.scalars(select(MolecularLnpOrder).where(MolecularLnpOrder.project_code.in_(codes))).all():
        grouped.setdefault(_text(order.project_code), []).append(order)
    bad_ids: set[int] = set()
    weeklies = db.scalars(
        select(_W).where(_W.project_code.in_(codes), _W.status == STATUS_DONE)
    ).all()
    for weekly in weeklies:
        chosen = _choose_order(
            grouped.get(_text(weekly.project_code)) or [],
            weekly.target_name,
            weekly.species,
            weekly.antigen_name,
        )
        if chosen is not None and chosen.id is not None and _text(weekly.rna_kind) != _text(chosen.mrna_type):
            bad_ids.add(int(chosen.id))
    for item in items:
        item["type_mismatch"] = item.get("id") in bad_ids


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


def _approved_parts(db: Session, approved_nos: list[str]) -> list[dict[str, Any]]:
    if not approved_nos:
        return []
    found: dict[str, tuple[Any, Any]] = {}
    for req_no, qty_text, stock_id in db.execute(
        select(_C.request_no, _C.quantity, _C.stock_id).where(
            _C.request_no.in_(approved_nos),
            _C.status == CHECKOUT_APPROVED,
        )
    ).all():
        found[str(req_no)] = (qty_text, stock_id)
    parts: list[dict[str, Any]] = []
    for number in approved_nos:
        pair = found.get(number)
        if pair is None:
            continue
        qty = parse_quantity(pair[0])
        if qty is None or qty <= 0:
            continue
        stock = db.get(_S, pair[1]) if pair[1] is not None else None
        parts.append({
            "qty": qty,
            "conc": stock.conc if stock is not None else None,
            "locations": list(stock.locations or []) if stock is not None else [],
        })
    return parts


def _batch_sort_key(stock: _S) -> tuple[bool, str, int]:
    batch = str(stock.batch_no or "").strip()
    return (batch == "", batch, int(stock.id or 0))


def _match_stocks(
    stocks: list[_S], project: str, target: str, species: str, segment: str, rna_kind: str,
) -> tuple[str | None, list[_S]]:
    """项目编号、靶点、种属、区段、mRNA 类型五项同时相等才算对上。区段两边去首尾空格后都空也算对上。项目编号、靶点、种属、mRNA 类型一边空着对不上。"""
    project_rows = [stock for stock in stocks if _text(stock.project_code) == project]
    if not project_rows:
        return "库存没有这个项目编号", []
    if not target:
        return "靶点对不上", []
    target_rows = [stock for stock in project_rows if _text(stock.target_name) == target]
    if not target_rows:
        return "靶点对不上", []
    if not species:
        return "种属对不上", []
    species_rows = [stock for stock in target_rows if _text(stock.species) == species]
    if not species_rows:
        return "种属对不上", []
    segment_rows = [stock for stock in species_rows if _text(stock.segment) == segment]
    if not segment_rows:
        return "区段对不上", []
    if not rna_kind:
        return "mRNA类型空着", []
    matched = [stock for stock in segment_rows if _text(stock.mrna_category) == rna_kind]
    if not matched:
        return "mRNA类型对不上", []
    matched.sort(key=_batch_sort_key)
    return None, matched


def _segment_text(row: _W, drafts: dict[str, dict[str, Any]] | None = None) -> str:
    """方案行用这一步现在的区段，和每周页盖上去的显示一致。手填行用库里的原文。"""
    draft = (drafts or {}).get(row.source_key)
    if draft is not None and not is_manual_key(row.source_key):
        live = _text(draft.get("segment_choice"))
        if live:
            return live
    return _text(row.segment_choice)


def _matched_for(row: _W, stocks: list[_S], drafts: dict[str, dict[str, Any]] | None = None) -> list[_S]:
    project = _text(row.project_code)
    target = _text(row.target_name)
    species = _text(row.species)
    segment = _segment_text(row, drafts)
    rna_kind = _text(row.rna_kind)
    if not project or not target or not species or not rna_kind:
        return []
    _reason, matched = _match_stocks(stocks, project, target, species, segment, rna_kind)
    return matched


def _remember_checkout(db: Session, row_id: int, nos: list[str], parts: list[dict[str, Any]]) -> None:
    row = db.get(_W, row_id)
    if row is None:
        raise NotFoundError(MISSING_ROW)
    row.checkout_request_nos = ",".join(nos) if nos else None
    _assign_plan_fields(row, parts)
    db.commit()


def _whole_tube_take(left: Decimal, tube_mass: Any, need: Decimal) -> Decimal | None:
    """按整管出够还差的量。剩余不够一管就跳过这一批。"""
    tube = parse_quantity(tube_mass)
    if tube is None or tube <= 0 or left < tube or need <= 0:
        return None
    available = (left / tube).to_integral_value(rounding=ROUND_DOWN)
    if available <= 0:
        return None
    wanted = (need / tube).to_integral_value(rounding=ROUND_CEILING)
    if wanted <= 0:
        wanted = Decimal(1)
    take_tubes = available if available < wanted else wanted
    taken = take_tubes * tube
    return taken if taken > 0 else None


def checkout_week(
    db: Session, week_start: Any, applicant: str | None = None, ids: list[int] | None = None,
) -> dict[str, Any]:
    """按五项对库存，整管出够单次 mRNA 量。申请时不扣库存。ids 有值时只出勾中的已确认行。"""
    monday = parse_week_start(week_start)
    lock_queue(db, _W)
    drafts = _draft_map(db, monday)
    wanted = None if ids is None else {int(item) for item in ids}
    if ids is not None and not wanted:
        raise ValueError("先勾选要出库的已确认行")
    row_ids = [
        int(row_id)
        for row_id, source_key, status in db.execute(
            select(_W.id, _W.source_key, _W.status).where(_W.week_start == monday).order_by(_W.dose_date.asc(), _W.id.asc())
        ).all()
        if (
            not is_handoff_remark_stub(source_key)
            and status == STATUS_DONE
            and (wanted is None or int(row_id) in wanted)
        )
    ]
    created = 0
    notes: list[dict[str, Any]] = []
    for row_id in row_ids:
        count, note = _checkout_row(db, int(row_id), applicant, drafts)
        created += count
        if note:
            notes.append(note)
    return {"week_start": monday.isoformat(), "created": created, "notes": notes}


def _checkout_row(
    db: Session, row_id: int, applicant: str | None, drafts: dict[str, dict[str, Any]] | None = None,
) -> tuple[int, dict[str, Any] | None]:
    row = db.get(_W, row_id)
    if row is None:
        return 0, None
    pending = _pending_nos(db, row)
    if pending:
        return 0, _note(row, "已经有待审核：" + "、".join(pending))
    need = _need_mrna(row)
    if need is None:
        if not _text(row.mrna_amount):
            return 0, _note(row, "没有算出 mRNA 量")
        return 0, _note(row, "mRNA 量不是正数")
    approved_nos, approved_qty = _approved_checkout_state(db, row)
    if approved_qty >= need:
        return 0, _note(row, "已经有已通过出库：" + "、".join(approved_nos))
    if approved_qty > 0:
        need -= approved_qty
    project = _text(row.project_code)
    if not project:
        return 0, _note(row, "项目编号空着")
    target = _text(row.target_name)
    if not target:
        return 0, _note(row, "靶点空着")
    species = _text(row.species)
    if not species:
        return 0, _note(row, "种属空着")
    segment = _segment_text(row, drafts)
    rna_kind = _text(row.rna_kind)
    if not rna_kind:
        return 0, _note(row, "mRNA类型空着")
    stocks = list(db.scalars(select(_S)).all())
    reason, matched = _match_stocks(stocks, project, target, species, segment, rna_kind)
    if reason:
        return 0, _note(row, reason)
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
        take = _whole_tube_take(left, stock.tube_mass, need)
        if take is None:
            continue
        text = format_quantity(take)
        try:
            submitted = Decimal(text)
        except Exception:
            continue
        if submitted <= 0:
            continue
        plans.append({
            "stock_id": stock.id,
            "quantity": text,
            "conc": stock.conc,
            "locations": list(stock.locations or []),
        })
        need -= submitted
        if need <= 0:
            break
    if not plans:
        missing_tube = all(parse_quantity(stock.tube_mass) in (None, Decimal(0)) for stock in matched)
        if missing_tube:
            return 0, _note(row, "单管质量空着")
        return 0, _note(row, f"库存不够，还差 {format_quantity(original)}")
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
        used_plans = plans[:used]
        parts = _approved_parts(db, approved_nos) + [
            {
                "qty": Decimal(plan["quantity"]),
                "conc": plan["conc"],
                "locations": plan.get("locations") or [],
            }
            for plan in used_plans
        ]
        _remember_checkout(db, row_id, combined_nos, parts)
    except Exception:
        db.rollback()
        raise
    shortfall = original - submitted_total
    reasons: list[str] = []
    if shortfall > 0:
        reasons.append(f"还差 {format_quantity(shortfall)}")
    if stopped:
        reasons.append("后面的批次没有提")
    if not reasons:
        return used, None
    final = db.get(_W, row_id)
    return used, _note(final, "，".join(reasons))


_RETURN_FIELDS = (
    "project_code",
    "library_no",
    "target_name",
    "species",
    "segment",
    "batch_no",
    "location_text",
    "order_qty",
    "conc",
    "tube_volume",
    "tube_count",
    "inbound_total",
    "outbound_total",
    "stock_total",
    "stock_alert",
)


class _ReturnPlan:
    __slots__ = ("kind", "amount", "amount_text", "stock", "reason")

    def __init__(
        self,
        kind: str,
        amount: Decimal | None = None,
        amount_text: str | None = None,
        stock: _S | None = None,
        reason: str | None = None,
    ) -> None:
        self.kind = kind
        self.amount = amount
        self.amount_text = amount_text
        self.stock = stock
        self.reason = reason


def _orders_for_returns(db: Session, rows: list[_W]) -> dict[str, list[MolecularLnpOrder]]:
    codes = {_text(row.project_code) for row in rows}
    codes.discard("")
    grouped: dict[str, list[MolecularLnpOrder]] = {}
    if not codes:
        return grouped
    for order in db.scalars(select(MolecularLnpOrder).where(MolecularLnpOrder.project_code.in_(codes))).all():
        grouped.setdefault(_text(order.project_code), []).append(order)
    return grouped


def _pick_return_stock(
    row: _W, stocks: list[_S], drafts: dict[str, dict[str, Any]] | None,
) -> tuple[_S | None, str | None]:
    """和一键出库同一套对法。多批时取先扣的那一批：批号文本升序，空批号最后。"""
    project = _text(row.project_code)
    target = _text(row.target_name)
    species = _text(row.species)
    segment = _segment_text(row, drafts)
    if not project:
        return None, "项目编号空着"
    if not target:
        return None, "靶点空着"
    if not species:
        return None, "种属空着"
    rna_kind = _text(row.rna_kind)
    if not rna_kind:
        return None, "mRNA类型空着"
    reason, matched = _match_stocks(stocks, project, target, species, segment, rna_kind)
    if reason or not matched:
        return None, reason or "对不上库存"
    return matched[0], None


def _approved_checkout_takes(db: Session, row: _W) -> list[tuple[_S, Decimal]]:
    nos = list(dict.fromkeys(part.strip() for part in str(row.checkout_request_nos or "").split(",") if part.strip()))
    if not nos:
        return []
    found: dict[str, tuple[Any, Any]] = {}
    for req_no, stock_id, qty_text in db.execute(
        select(_C.request_no, _C.stock_id, _C.quantity).where(
            _C.request_no.in_(nos), _C.status == CHECKOUT_APPROVED,
        )
    ).all():
        found[str(req_no)] = (stock_id, qty_text)
    takes: list[tuple[_S, Decimal]] = []
    for number in nos:
        pair = found.get(number)
        if pair is None or pair[0] is None:
            continue
        qty = parse_quantity(pair[1])
        if qty is None or qty <= 0:
            continue
        stock = db.get(_S, int(pair[0]))
        if stock is not None:
            takes.append((stock, qty))
    return takes


def _checkout_stock_for_return(db: Session, row: _W) -> _S | None:
    takes = _approved_checkout_takes(db, row)
    if not takes:
        return None
    return takes[-1][0]


def _return_allocations(db: Session, row: _W, amount: Decimal) -> tuple[list[tuple[_S, Decimal]], str | None]:
    """多批整管时多出来的量常在后一批，从后往前按这次出库量减。"""
    takes = _approved_checkout_takes(db, row)
    if not takes:
        return [], "还没有已通过的出库"
    left = amount
    alloc: list[tuple[_S, Decimal]] = []
    for stock, qty in reversed(takes):
        raw = stock.outbound_total
        text = _text(raw)
        parsed = parse_quantity(raw) if text else Decimal(0)
        if text and parsed is None:
            return [], "出库总量不是数字，减不掉"
        current = parsed if parsed is not None else Decimal(0)
        can = min(qty, current, left)
        if can > 0:
            alloc.append((stock, can))
            left -= can
        if left <= 0:
            break
    if left > 0:
        return [], f"出库总量不够减，还差 {format_quantity(left)}"
    return alloc, None


def _usage_gap(db: Session, row: _W) -> tuple[Decimal | None, str | None, str | None]:
    """退回量 = 这一次已通过出库总量 − 需求量。需求量是这一行的单次 mRNA 量。大于 0 才回库。"""
    need = _need_mrna(row)
    reasons: list[str] = []
    if need is None:
        if not _text(row.mrna_amount):
            reasons.append("需求量算不出")
        else:
            reasons.append("需求量不是数字")
    _approved_nos, outbound = _approved_checkout_state(db, row)
    if outbound <= 0:
        reasons.append("还没有已通过的出库")
    if reasons or need is None:
        return None, None, "，".join(reasons) or "退回量算不出"
    gap = outbound - need
    if gap <= 0:
        return None, None, None
    shown = format_quantity(gap)
    try:
        amount = Decimal(shown)
    except Exception:
        return None, None, "退回量算不出"
    if amount <= 0:
        return None, None, None
    return amount, shown[:64], None


def _plan_return(
    db: Session,
    row: _W,
    orders: dict[str, list[MolecularLnpOrder]],
    stocks: list[_S],
    drafts: dict[str, dict[str, Any]] | None,
) -> _ReturnPlan:
    stock = _checkout_stock_for_return(db, row)
    stock_reason = None
    if stock is None:
        stock, stock_reason = _pick_return_stock(row, stocks, drafts)
    if row.return_at is not None:
        return _ReturnPlan("returned", amount_text=row.return_amount, stock=stock, reason=stock_reason)
    amount, shown, reason = _usage_gap(db, row)
    if reason:
        if "还没有已通过的出库" in reason and "需求量" not in reason:
            return _ReturnPlan("skip")
        return _ReturnPlan("missing", reason=reason)
    if amount is None or shown is None:
        return _ReturnPlan("skip")
    return _ReturnPlan("ready", amount=amount, amount_text=shown, stock=stock, reason=stock_reason)


def _return_item(row: _W, plan: _ReturnPlan, drafts: dict[str, dict[str, Any]] | None) -> dict[str, Any]:
    if plan.stock is not None:
        shown = serialize_stock(plan.stock)
    else:
        segment = _segment_text(row, drafts) or None
        shown = {
            "project_code": row.project_code,
            "library_no": None,
            "target_name": row.target_name,
            "species": row.species,
            "segment": segment,
            "batch_no": None,
            "location_text": None,
            "order_qty": None,
            "conc": None,
            "tube_volume": None,
            "tube_count": None,
            "inbound_total": None,
            "outbound_total": None,
            "stock_total": None,
            "stock_alert": None,
        }
    dose = row.dose_date.isoformat() if isinstance(row.dose_date, date) else None
    when = row.return_at.strftime("%Y-%m-%d %H:%M:%S") if isinstance(row.return_at, datetime) else None
    item = {
        "weekly_id": row.id,
        "dose_date": dose,
        "return_amount": plan.amount_text,
        "returned": row.return_at is not None,
        "return_by": row.return_by,
        "return_at": when,
        "stock_id": plan.stock.id if plan.stock is not None else None,
        "reason": None if row.return_at is not None else plan.reason,
    }
    for key in _RETURN_FIELDS:
        item[key] = shown.get(key)
    return item


def _return_context(
    db: Session, rows: list[_W], monday: date,
) -> tuple[dict[str, list[MolecularLnpOrder]], list[_S], dict[str, dict[str, Any]]]:
    if not rows:
        return {}, [], {}
    return _orders_for_returns(db, rows), list(db.scalars(select(_S)).all()), _draft_map(db, monday)


def list_returns(db: Session, week_start: Any) -> dict[str, Any]:
    """列出这一周已确认、退回量大于 0 的行。不改出库总量，不改库存位置，也不写回库三列。"""
    monday = parse_week_start(week_start)
    rows = list(db.scalars(
        select(_W).where(_W.week_start == monday, _W.status == STATUS_DONE).order_by(
            _W.dose_date.asc(), _W.id.asc(),
        )
    ).all())
    orders, stocks, drafts = _return_context(db, rows, monday)
    items: list[dict[str, Any]] = []
    notes: list[dict[str, Any]] = []
    for row in rows:
        plan = _plan_return(db, row, orders, stocks, drafts)
        if plan.kind == "missing":
            notes.append(_note(row, plan.reason or "退回量算不出"))
            continue
        if plan.kind in {"ready", "returned"}:
            items.append(_return_item(row, plan, drafts))
    return {"week_start": monday.isoformat(), "items": items, "notes": notes}


def _reduce_outbound(stock: _S, amount: Decimal) -> str | None:
    raw = stock.outbound_total
    text = _text(raw)
    parsed = parse_quantity(raw) if text else Decimal(0)
    if text and parsed is None:
        return "出库总量不是数字，减不掉"
    current = parsed if parsed is not None else Decimal(0)
    if current < amount:
        short = format_quantity(amount - current)
        return f"出库总量不够减，还差 {short}"
    stock.outbound_total = format_quantity(current - amount)
    return None


def _commit_return(db: Session, weekly_id: Any, actor: str | None, *, report_quiet: bool) -> dict[str, Any]:
    row_id = parse_row_id(weekly_id)
    if row_id is None:
        raise ValueError("每周需求 ID 不正确")
    lock_queue(db, _W)
    row = db.scalar(select(_W).where(_W.id == row_id).with_for_update())
    if row is None:
        db.rollback()
        raise NotFoundError(MISSING_ROW)
    if row.status != STATUS_DONE:
        note = _note(row, "还没确认，不能回库")
        db.rollback()
        return {"ok": False, "note": note} if not report_quiet else {"silent": True}
    if row.return_at is not None:
        note = _note(row, "已经回库过")
        db.rollback()
        if report_quiet:
            return {"already": True, "silent": True}
        return {"ok": True, "already": True, "note": note}
    monday = row.week_start
    orders, stocks, drafts = _return_context(db, [row], monday)
    plan = _plan_return(db, row, orders, stocks, drafts)
    if plan.kind == "missing":
        note = _note(row, plan.reason or "退回量算不出")
        db.rollback()
        return {"silent": True} if report_quiet else {"ok": False, "note": note}
    if plan.kind != "ready" or plan.amount is None or plan.stock is None or plan.stock.id is None:
        reason = plan.reason or ("退回量不大于 0" if plan.kind == "skip" else "对不上库存")
        note = _note(row, reason)
        db.rollback()
        if plan.kind == "skip" and report_quiet:
            return {"silent": True}
        if plan.kind == "skip":
            return {"ok": False, "note": note}
        return {"ok": False, "note": note}
    alloc, blocked = _return_allocations(db, row, plan.amount)
    if blocked or not alloc:
        note = _note(row, blocked or plan.reason or "对不上库存")
        db.rollback()
        return {"ok": False, "note": note}
    locked: dict[int, _S] = {}
    for stock, _qty in sorted(alloc, key=lambda item: int(item[0].id or 0)):
        held = db.scalar(
            select(_S)
            .where(_S.id == stock.id)
            .with_for_update()
            .execution_options(populate_existing=True)
        )
        if held is None:
            note = _note(row, plan.reason or "对不上库存")
            db.rollback()
            return {"ok": False, "note": note}
        locked[int(held.id)] = held
    for stock, qty in alloc:
        held = locked.get(int(stock.id or 0))
        if held is None:
            note = _note(row, plan.reason or "对不上库存")
            db.rollback()
            return {"ok": False, "note": note}
        blocked = _reduce_outbound(held, qty)
        if blocked:
            note = _note(row, blocked)
            db.rollback()
            return {"ok": False, "note": note}
    row.return_amount = plan.amount_text
    row.return_by = _text(actor)[:64] or None
    row.return_at = now_local()
    db.commit()
    return {"ok": True, "confirmed": True, "already": False}


def confirm_return(db: Session, weekly_id: Any, actor: str | None = None) -> dict[str, Any]:
    """点确认才把退回量从这次出库的批次里减掉，多批从后往前减。减完不能小于 0。孔位不动。"""
    return _commit_return(db, weekly_id, actor, report_quiet=False)


def confirm_return_batch(db: Session, week_start: Any, actor: str | None = None) -> dict[str, Any]:
    """这一周还没回库、退回量大于 0 的都走同一套。能过的过，对不上或减不掉的跳过。"""
    monday = parse_week_start(week_start)
    row_ids = list(db.scalars(
        select(_W.id).where(_W.week_start == monday, _W.status == STATUS_DONE).order_by(
            _W.dose_date.asc(), _W.id.asc(),
        )
    ).all())
    confirmed = 0
    notes: list[dict[str, Any]] = []
    for row_id in row_ids:
        outcome = _commit_return(db, int(row_id), actor, report_quiet=True)
        if outcome.get("confirmed"):
            confirmed += 1
        elif outcome.get("note"):
            notes.append(outcome["note"])
    listed = list_returns(db, monday)
    return {
        "week_start": listed["week_start"],
        "confirmed": confirmed,
        "notes": notes,
        "items": listed["items"],
        "missing": listed["notes"],
    }
