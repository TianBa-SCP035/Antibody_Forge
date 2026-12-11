"""免疫 LNP 下单中转。按周看方案草稿，确认后才写入每周需求，状态直接是已确认。"""

from __future__ import annotations

from datetime import date, timedelta
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from core.errors import ForbiddenError
from models.molecular_cell import MolecularLnpWeekly
from modules.molecular_cell.lnp.drafts import weekly_drafts
from modules.molecular_cell.lnp.library_service import locations_for_target
from modules.molecular_cell.lnp.order_service import _scheme_dicts, copy_weekly_lipid
from modules.molecular_cell.lnp.weekly_service import (
    STATUS_DONE,
    _apply_draft,
    _clamp_weekly,
    _yield_inputs_changed,
    parse_week_start,
)
from utils.clock import now_local
from utils.workbench_queue import lock_queue

_W = MolecularLnpWeekly
HANDOFF_ALL = "李婉绮"


def week_span_label(monday: date) -> str:
    end = monday + timedelta(days=6)
    return f"{monday.month}.{monday.day}-{end.month}.{end.day}"


def allows_handoff(owner_name: Any, actor: str | None) -> bool:
    name = (actor or "").strip()
    if not name:
        return False
    if name == HANDOFF_ALL:
        return True
    owner = str(owner_name or "").strip()
    return bool(owner and owner == name)


def _drafts_for(db: Session, monday: date) -> list[dict[str, Any]]:
    projects, mice, antigens, steps = _scheme_dicts(db)
    return weekly_drafts(
        projects, mice, antigens, steps, monday, skip_boost=True, with_handoff=True,
    )


def _keyed(drafts: list[dict[str, Any]]) -> list[tuple[str, dict[str, Any]]]:
    keyed = []
    for draft in drafts:
        skey = _clamp_weekly("source_key", draft.get("source_key"))
        if skey:
            keyed.append((skey, draft))
    return keyed


def list_handoff(db: Session, week_start: Any, viewer: str | None = None) -> dict[str, Any]:
    monday = parse_week_start(week_start)
    keyed = _keyed(_drafts_for(db, monday))
    keys = [skey for skey, _draft in keyed]
    existing = {
        row.source_key: row
        for row in db.scalars(select(_W).where(_W.source_key.in_(keys))).all()
    } if keys else {}
    items = []
    for skey, draft in keyed:
        row = existing.get(skey)
        confirmed = row is not None and row.status == STATUS_DONE
        item = {
            "source_key": skey,
            "project_code": draft.get("project_code"),
            "target_name": draft.get("target_name"),
            "species": draft.get("species"),
            "single_amount": draft.get("single_amount"),
            "prepared_concentration": draft.get("prepared_concentration"),
            "adjuvant_name": draft.get("adjuvant_name"),
            "lnp_prep_volume": draft.get("lnp_prep_volume"),
            "owner_name": draft.get("owner_name"),
            "mouse_count": draft.get("mouse_count"),
            "cage_position": draft.get("cage_position"),
            "lipid": draft.get("lipid"),
            "other_component": draft.get("other_component"),
            "rna_kind": draft.get("rna_kind"),
            "confirmed": confirmed,
            "can_confirm": (not confirmed) and allows_handoff(draft.get("owner_name"), viewer),
        }
        project_id = draft.get("project_id")
        if project_id is not None and str(project_id).strip() != "":
            item["project_id"] = project_id
        items.append(item)
    return {
        "week_start": monday.isoformat(),
        "week_label": week_span_label(monday),
        "items": items,
        "total": len(items),
    }


def confirm_handoff(db: Session, source_key: Any, week_start: Any, actor: str | None = None) -> dict[str, Any]:
    monday = parse_week_start(week_start)
    wanted = _clamp_weekly("source_key", source_key)
    draft = next((item for skey, item in _keyed(_drafts_for(db, monday)) if skey == wanted), None)
    if draft is None or not wanted:
        raise ValueError("这一周没有这条")
    if not allows_handoff(draft.get("owner_name"), actor):
        raise ForbiddenError("只能确认自己负责的行")
    lock_queue(db, _W)
    row = db.scalar(select(_W).where(_W.source_key == wanted).with_for_update())
    if row is not None and row.status == STATUS_DONE:
        return row.to_dict()
    created = row is None
    if created:
        row = _W(source_key=wanted, week_start=monday, status=STATUS_DONE)
        db.add(row)
    clear_yield = not created and _yield_inputs_changed(row, draft)
    _apply_draft(row, draft, locations_for_target(db, draft.get("target_name")))
    if created:
        copy_weekly_lipid(db, row)
    if clear_yield:
        row.mrna_amount = None
        row.mrna_conc = None
    name = (actor or "").strip()
    row.status = STATUS_DONE
    row.confirmed_by = name or None
    row.confirmed_at = now_local()
    if created:
        db.flush()
        from modules.molecular_cell.menu_unread.service import remember_new
        remember_new(db, "lnp_weekly", row.id)
    db.commit()
    db.refresh(row)
    return row.to_dict()
