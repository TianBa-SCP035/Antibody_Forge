"""免疫 LNP 下单中转。按周看方案草稿，确认后才写入每周需求，状态直接是已确认。

手填的常规或冲击先记成待确认，不进每周列表。确认后才改成已确认。弹窗里的字按原文存，空着就空，不从方案猜。给药日期填了写入这一行 dose_date，空着就空，不从备注、项目号或方案步骤里猜。未确认行可在备注栏改备注；方案行默认带步骤备注，不带项目备注。确认后以当时备注写入每周，之后不能再改。点手填行可以再改其它字，方案带出的行其它列不能改。未确认的方案行和手填行可以删成已删除，行还留在中转列表；恢复改回待确认。已确认不能删。已删除不能确认、不能改备注，也不进每周列表。
"""

from __future__ import annotations

import re
import secrets
from datetime import date, datetime, timedelta
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from core.errors import ForbiddenError
from models.molecular_cell import MolecularLnpWeekly
from modules.molecular_cell.lnp.amount import format_quantity, parse_quantity, week_monday
from modules.molecular_cell.lnp.drafts import MANUAL_KINDS, is_manual_key, manual_kind, weekly_drafts
from modules.molecular_cell.lnp.library_service import locations_for_target
from modules.molecular_cell.lnp.order_service import _scheme_dicts, copy_weekly_lipid
from modules.molecular_cell.lnp.weekly_service import (
    DELETE_INSERT_MARK,
    HANDOFF_REMARK_STUB,
    STATUS_DELETED,
    STATUS_DONE,
    STATUS_OPEN,
    _REMARK,
    _apply_draft,
    _clamp_weekly,
    _yield_inputs_changed,
    attach_type_mismatch,
    is_handoff_remark_stub,
    parse_week_start,
    push_yield,
)
from utils.clock import now_local
from utils.model_fields import clean_field
from utils.workbench_queue import lock_queue

_W = MolecularLnpWeekly
HANDOFF_ALL = "李婉绮"
_DEMAND = re.compile(r"^[+-]?\d+(?:\.\d+)?$")
_DOSE_DATE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_REMARK_STUB = HANDOFF_REMARK_STUB


def week_span_label(monday: date) -> str:
    end = monday + timedelta(days=6)
    return f"{monday.month}.{monday.day}-{end.month}.{end.day}"


def _handoff_monday(value: Any) -> date:
    """中转仍按今天所在自然周。不传周起始时，周六、周日不切到下一周。"""
    text = str(value or "").strip()
    if not text:
        return week_monday(now_local().date())
    return parse_week_start(text)


def allows_handoff(owner_name: Any, actor: str | None) -> bool:
    name = (actor or "").strip()
    if not name:
        return False
    if name == HANDOFF_ALL:
        return True
    owner = str(owner_name or "").strip()
    return bool(owner and owner == name)


def _is_deleted(row: _W | None) -> bool:
    return row is not None and row.status == STATUS_DELETED


def _handoff_flags(owner_name: Any, viewer: str | None, *, confirmed: bool, deleted: bool) -> dict[str, bool]:
    allowed = allows_handoff(owner_name, viewer)
    return {
        "confirmed": confirmed,
        "deleted": deleted,
        "can_confirm": (not confirmed) and (not deleted) and allowed,
        "can_delete": (not confirmed) and (not deleted) and allowed,
        "can_restore": deleted and allowed,
    }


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


def _drop_orphan_remark_stubs(db: Session, monday: date, live_keys: set[str]) -> None:
    """方案行离开本周后，对应的未确认备注占位不再留着。"""
    stubs = [
        row for row in db.scalars(select(_W).where(_W.week_start == monday)).all()
        if is_handoff_remark_stub(row.source_key)
    ]
    gone = [
        row for row in stubs
        if str(row.source_key or "")[len(_REMARK_STUB):] not in live_keys
    ]
    if not gone:
        return
    lock_queue(db, _W)
    for row in gone:
        current = db.get(_W, row.id)
        if current is None or not is_handoff_remark_stub(current.source_key):
            continue
        original = str(current.source_key or "")[len(_REMARK_STUB):]
        if original not in live_keys:
            db.delete(current)
    db.commit()


def list_handoff(db: Session, week_start: Any, viewer: str | None = None) -> dict[str, Any]:
    monday = _handoff_monday(week_start)
    keyed = _keyed(_drafts_for(db, monday))
    _drop_orphan_remark_stubs(db, monday, {skey for skey, _draft in keyed})
    keys = [skey for skey, _draft in keyed]
    existing = {
        row.source_key: row
        for row in db.scalars(select(_W).where(_W.source_key.in_(keys))).all()
    } if keys else {}
    stub_keys = [_stub_key(skey) for skey in keys]
    stubs = {
        row.source_key: row
        for row in db.scalars(select(_W).where(_W.source_key.in_(stub_keys))).all()
    } if stub_keys else {}
    items = []
    for skey, draft in keyed:
        row = existing.get(skey)
        confirmed = row is not None and row.status == STATUS_DONE
        deleted = _is_deleted(row)
        item = {
            "source_key": skey,
            "order_kind": "常规",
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
            "segment_choice": draft.get("segment_choice"),
            "remark": _scheme_remark(row, draft, confirmed, stubs.get(_stub_key(skey))),
            "antigen_name": draft.get("antigen_name"),
            **_handoff_flags(draft.get("owner_name"), viewer, confirmed=confirmed, deleted=deleted),
        }
        project_id = draft.get("project_id")
        if project_id is not None and str(project_id).strip() != "":
            item["project_id"] = project_id
        items.append(item)
    for row in _manual_rows(db, monday):
        items.append(_manual_item(row, viewer))
    attach_type_mismatch(db, items)
    return {
        "week_start": monday.isoformat(),
        "week_label": week_span_label(monday),
        "items": items,
        "total": len(items),
    }


def _demand_text(value: Any) -> str | None:
    if value is None or str(value).strip() == "":
        return None
    text = str(value).strip().replace(",", "").replace("，", "")
    if not _DEMAND.fullmatch(text):
        raise ValueError("免疫总量要写成数字")
    number = parse_quantity(text)
    if number is None or number < 0:
        raise ValueError("免疫总量要写成数字")
    return _clamp_weekly("single_amount", format_quantity(number))


def _clean_remark(value: Any) -> str | None:
    return clean_field(_REMARK, value, keep_breaks=True)


def _shown_dose_date(value: Any) -> str | None:
    if isinstance(value, datetime):
        return value.date().isoformat()
    if isinstance(value, date):
        return value.isoformat()
    return None


def _manual_dose_date(value: Any) -> date | None:
    """只认 YYYY-MM-DD。空着就空，非法日期拒绝，不截断、不从备注猜。"""
    if value is None or value == "":
        return None
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    if isinstance(value, bool):
        raise ValueError("给药日期格式不正确")
    text = str(value).strip()
    if not text:
        return None
    if not _DOSE_DATE.fullmatch(text):
        raise ValueError("给药日期格式不正确")
    try:
        return date.fromisoformat(text)
    except ValueError as exc:
        raise ValueError("给药日期格式不正确") from exc


def _shown_remark(value: Any) -> str | None:
    if value is None or value == "":
        return None
    return str(value)


def _stub_key(source_key: str) -> str:
    key = f"{_REMARK_STUB}{source_key}"
    if len(key) > 512:
        raise ValueError("这一周没有这条")
    return key


def _scheme_remark(
    row: _W | None, draft: dict[str, Any], confirmed: bool, stub: _W | None = None,
) -> str | None:
    """已确认只看每周行上的备注。未确认若中转改过就用改过的字，否则带步骤备注。"""
    if confirmed:
        return _shown_remark(None if row is None else row.remark)
    if row is not None and row.remark is not None:
        return _shown_remark(row.remark)
    if stub is not None and stub.remark is not None:
        return _shown_remark(stub.remark)
    return _shown_remark(draft.get("remark"))


def _override_remark(cleaned: str | None) -> str:
    """未确认方案行用空串表示人已经改过并清空，避免刷新后又带回步骤备注。"""
    return "" if cleaned is None else cleaned


def _manual_rows(db: Session, monday: date) -> list[_W]:
    return list(db.scalars(
        select(_W).where(_W.week_start == monday, _W.source_key.like("manual|%")).order_by(_W.id.asc())
    ).all())


def _manual_item(row: _W, viewer: str | None) -> dict[str, Any]:
    confirmed = row.status == STATUS_DONE
    deleted = _is_deleted(row)
    return {
        "source_key": row.source_key,
        "order_kind": manual_kind(row.source_key) or "常规",
        "project_code": row.project_code,
        "target_name": row.target_name,
        "species": row.species,
        "single_amount": row.single_amount,
        "prepared_concentration": None,
        "adjuvant_name": row.adjuvant_name,
        "lnp_prep_volume": row.lnp_prep_volume,
        "owner_name": row.owner_name,
        "mouse_count": row.mouse_count,
        "cage_position": row.cage_position,
        "lipid": row.lipid,
        "other_component": row.other_component,
        "rna_kind": row.rna_kind,
        "segment_choice": row.segment_choice,
        "dose_date": _shown_dose_date(row.dose_date),
        "remark": row.remark,
        "antigen_name": row.antigen_name,
        **_handoff_flags(row.owner_name, viewer, confirmed=confirmed, deleted=deleted),
        "manual": True,
    }


_MANUAL_TEXT = (
    "target_name",
    "species",
    "cage_position",
    "lipid",
    "adjuvant_name",
    "lnp_prep_volume",
    "mouse_count",
    "other_component",
    "rna_kind",
    "segment_choice",
)


def _manual_kind(value: Any) -> str:
    kind = str(value or "").strip()
    if kind not in MANUAL_KINDS:
        raise ValueError("类型要选常规或冲击")
    return kind


def _retag_manual_key(source_key: str, kind: str) -> str:
    parts = str(source_key or "").split("|")
    if len(parts) < 4 or parts[0] != "manual":
        raise ValueError("系统带出的行不能改")
    parts[2] = kind
    return "|".join(parts)


def _manual_fields(data: dict[str, Any], actor: str | None, *, creating: bool) -> dict[str, Any]:
    project_code = _clamp_weekly("project_code", data.get("project_code"))
    if not project_code:
        raise ValueError("先填项目号")
    name = (actor or "").strip()
    if not name:
        raise ValueError("先登录再手填")
    fields = {"project_code": project_code}
    if creating or "single_amount" in data:
        fields["single_amount"] = _demand_text(data.get("single_amount"))
    for key in _MANUAL_TEXT:
        if creating or key in data:
            fields[key] = _clamp_weekly(key, data.get(key))
    if "owner_name" in data:
        fields["owner_name"] = _clamp_weekly("owner_name", data.get("owner_name"))
    elif creating:
        fields["owner_name"] = _clamp_weekly("owner_name", name)
    if creating or "remark" in data:
        fields["remark"] = _clean_remark(data.get("remark"))
    if creating or "dose_date" in data:
        fields["dose_date"] = _manual_dose_date(data.get("dose_date"))
    return fields


def _apply_manual_fields(row: _W, fields: dict[str, Any]) -> None:
    for key, value in fields.items():
        setattr(row, key, value)


def add_manual(db: Session, payload: dict[str, Any] | None, actor: str | None = None) -> dict[str, Any]:
    """手填一行，或按 source_key 改已有手填行。空着就空，不从方案猜。给药日期空着就空。没有剂量，浓度留空。"""
    data = payload or {}
    source_key = _clamp_weekly("source_key", data.get("source_key"))
    if source_key:
        return _update_manual(db, data, source_key, actor)
    monday = _handoff_monday(data.get("week_start"))
    kind = _manual_kind(data.get("order_kind"))
    fields = _manual_fields(data, actor, creating=True)
    source_key = f"manual|{monday.isoformat()}|{kind}|{secrets.token_hex(8)}"
    lock_queue(db, _W)
    row = _W(
        source_key=source_key,
        week_start=monday,
        status=STATUS_OPEN,
        concentration=None,
    )
    _apply_manual_fields(row, fields)
    db.add(row)
    db.commit()
    db.refresh(row)
    return _manual_item(row, (actor or "").strip())


def _update_manual(db: Session, data: dict[str, Any], source_key: str, actor: str | None) -> dict[str, Any]:
    """只改手填行上的表单字段。不改确认状态，也不改方案带出的行。"""
    if not is_manual_key(source_key):
        raise ValueError("系统带出的行不能改")
    monday = _handoff_monday(data.get("week_start"))
    kind = _manual_kind(data.get("order_kind"))
    fields = _manual_fields(data, actor, creating=False)
    lock_queue(db, _W)
    row = db.scalar(select(_W).where(_W.source_key == source_key).with_for_update())
    if row is None or row.week_start != monday or not is_manual_key(row.source_key):
        raise ValueError("这一周没有这条")
    if row.status == STATUS_DELETED:
        raise ValueError("已删除不能改")
    if row.status == STATUS_DONE and "remark" in fields and fields["remark"] != row.remark:
        raise ValueError("确认后不能再改备注")
    if row.status == STATUS_DONE:
        fields.pop("remark", None)
    new_key = _retag_manual_key(row.source_key, kind)
    if new_key != row.source_key:
        taken = db.scalar(select(_W.id).where(_W.source_key == new_key))
        if taken is not None:
            raise ValueError("类型没改成")
        row.source_key = new_key
    _apply_manual_fields(row, fields)
    db.commit()
    db.refresh(row)
    return _manual_item(row, (actor or "").strip())


def _confirm_manual(db: Session, source_key: str, monday: date, actor: str | None) -> dict[str, Any]:
    lock_queue(db, _W)
    row = db.scalar(select(_W).where(_W.source_key == source_key).with_for_update())
    if row is None or row.week_start != monday:
        raise ValueError("这一周没有这条")
    if not allows_handoff(row.owner_name, actor):
        raise ForbiddenError("只能确认自己负责的行")
    if row.status == STATUS_DELETED:
        raise ValueError("已删除，先恢复再确认")
    if row.status == STATUS_DONE:
        return row.to_dict()
    row.status = STATUS_DONE
    row.confirmed_by = (actor or "").strip() or None
    row.confirmed_at = now_local()
    push_yield(db, row)
    db.flush()
    from modules.molecular_cell.menu_unread.service import remember_new
    remember_new(db, "lnp_weekly", row.id)
    db.commit()
    db.refresh(row)
    return row.to_dict()


def save_handoff_remark(
    db: Session, source_key: Any, week_start: Any, remark: Any, actor: str | None = None,
) -> dict[str, Any]:
    """未确认行在中转备注栏改字。只改这一行每周备注，不写回步骤或项目备注。确认后拒绝。"""
    monday = _handoff_monday(week_start)
    wanted = _clamp_weekly("source_key", source_key)
    if not wanted:
        raise ValueError("这一周没有这条")
    cleaned = _clean_remark(remark)
    name = (actor or "").strip()
    if not name:
        raise ValueError("先登录再改备注")
    if is_manual_key(wanted):
        lock_queue(db, _W)
        row = db.scalar(select(_W).where(_W.source_key == wanted).with_for_update())
        if row is None or row.week_start != monday or not is_manual_key(row.source_key):
            raise ValueError("这一周没有这条")
        if row.status == STATUS_DONE:
            raise ValueError("确认后不能再改备注")
        if row.status == STATUS_DELETED:
            raise ValueError("已删除不能改备注")
        row.remark = cleaned
        db.commit()
        db.refresh(row)
        return _manual_item(row, name)
    draft = next((item for skey, item in _keyed(_drafts_for(db, monday)) if skey == wanted), None)
    if draft is None:
        raise ValueError("这一周没有这条")
    lock_queue(db, _W)
    row = db.scalar(select(_W).where(_W.source_key == wanted).with_for_update())
    if row is not None and row.status == STATUS_DONE:
        raise ValueError("确认后不能再改备注")
    if row is not None and row.status == STATUS_DELETED:
        raise ValueError("已删除不能改备注")
    stored = _override_remark(cleaned)
    if row is None:
        stub_key = _stub_key(wanted)
        stub = db.scalar(select(_W).where(_W.source_key == stub_key).with_for_update())
        if stub is None:
            db.add(_W(source_key=stub_key, week_start=monday, status=STATUS_OPEN, remark=stored))
        else:
            stub.remark = stored
    else:
        row.remark = stored
    db.commit()
    listed = list_handoff(db, monday.isoformat(), viewer=name)
    item = next((entry for entry in listed["items"] if entry.get("source_key") == wanted), None)
    if item is None:
        raise ValueError("这一周没有这条")
    return item


def confirm_handoff(db: Session, source_key: Any, week_start: Any, actor: str | None = None) -> dict[str, Any]:
    monday = _handoff_monday(week_start)
    wanted = _clamp_weekly("source_key", source_key)
    if is_manual_key(wanted):
        return _confirm_manual(db, wanted, monday, actor)
    draft = next((item for skey, item in _keyed(_drafts_for(db, monday)) if skey == wanted), None)
    if draft is None or not wanted:
        raise ValueError("这一周没有这条")
    if not allows_handoff(draft.get("owner_name"), actor):
        raise ForbiddenError("只能确认自己负责的行")
    lock_queue(db, _W)
    row = db.scalar(select(_W).where(_W.source_key == wanted).with_for_update())
    stub = db.scalar(select(_W).where(_W.source_key == _stub_key(wanted)).with_for_update())
    if row is not None and row.status == STATUS_DELETED:
        raise ValueError("已删除，先恢复再确认")
    if row is not None and row.status == STATUS_DONE:
        return row.to_dict()
    created = row is None
    from_delete_insert = (not created) and row.confirmed_by == DELETE_INSERT_MARK
    if created:
        row = _W(source_key=wanted, week_start=monday, status=STATUS_DONE)
        db.add(row)
    clear_yield = not created and _yield_inputs_changed(row, draft)
    _apply_draft(row, draft, locations_for_target(db, draft.get("target_name")))
    if created or from_delete_insert:
        copy_weekly_lipid(db, row)
    if clear_yield:
        row.mrna_amount = None
        row.mrna_conc = None
        row.mrna_volume = None
    row.rna_kind = _clamp_weekly("rna_kind", draft.get("rna_kind"))
    row.segment_choice = _clamp_weekly("segment_choice", draft.get("segment_choice"))
    row.remark = _clean_remark(_scheme_remark(row, draft, False, stub))
    if stub is not None:
        db.delete(stub)
    name = (actor or "").strip()
    row.status = STATUS_DONE
    row.confirmed_by = name or None
    row.confirmed_at = now_local()
    push_yield(db, row)
    db.flush()
    from modules.molecular_cell.menu_unread.service import remember_new
    remember_new(db, "lnp_weekly", row.id)
    db.commit()
    db.refresh(row)
    return row.to_dict()


def _listed_item(db: Session, monday: date, source_key: str, viewer: str | None) -> dict[str, Any]:
    listed = list_handoff(db, monday.isoformat(), viewer=viewer)
    item = next((entry for entry in listed["items"] if entry.get("source_key") == source_key), None)
    if item is None:
        raise ValueError("这一周没有这条")
    return item


def _fill_scheme_row(db: Session, row: _W, draft: dict[str, Any]) -> None:
    _apply_draft(row, draft, locations_for_target(db, draft.get("target_name")))
    copy_weekly_lipid(db, row)
    row.rna_kind = _clamp_weekly("rna_kind", draft.get("rna_kind"))
    row.segment_choice = _clamp_weekly("segment_choice", draft.get("segment_choice"))


def delete_handoff(db: Session, source_key: Any, week_start: Any, actor: str | None = None) -> dict[str, Any]:
    """未确认行标成已删除，不物理删。方案行还没有每周行时按原来源键插入一行。"""
    monday = _handoff_monday(week_start)
    wanted = _clamp_weekly("source_key", source_key)
    name = (actor or "").strip()
    if not name:
        raise ValueError("先登录再删除")
    if not wanted:
        raise ValueError("这一周没有这条")
    if is_manual_key(wanted):
        lock_queue(db, _W)
        row = db.scalar(select(_W).where(_W.source_key == wanted).with_for_update())
        if row is None or row.week_start != monday or not is_manual_key(row.source_key):
            raise ValueError("这一周没有这条")
        if not allows_handoff(row.owner_name, name):
            raise ForbiddenError("只能删除自己负责的行")
        if row.status == STATUS_DONE:
            raise ValueError("确认后不能删除")
        if row.status != STATUS_DELETED:
            row.status = STATUS_DELETED
            db.commit()
            db.refresh(row)
        return _manual_item(row, name)
    draft = next((item for skey, item in _keyed(_drafts_for(db, monday)) if skey == wanted), None)
    if draft is None:
        raise ValueError("这一周没有这条")
    if not allows_handoff(draft.get("owner_name"), name):
        raise ForbiddenError("只能删除自己负责的行")
    lock_queue(db, _W)
    row = db.scalar(select(_W).where(_W.source_key == wanted).with_for_update())
    if row is not None and row.status == STATUS_DONE:
        raise ValueError("确认后不能删除")
    if row is None:
        row = _W(source_key=wanted, week_start=monday, status=STATUS_DELETED, confirmed_by=DELETE_INSERT_MARK)
        db.add(row)
        _fill_scheme_row(db, row, draft)
        stub = db.scalar(select(_W).where(_W.source_key == _stub_key(wanted)).with_for_update())
        if stub is not None and stub.remark is not None:
            row.remark = stub.remark
    elif row.status != STATUS_DELETED:
        row.status = STATUS_DELETED
    db.commit()
    return _listed_item(db, monday, wanted, name)


def restore_handoff(db: Session, source_key: Any, week_start: Any, actor: str | None = None) -> dict[str, Any]:
    """已删除改回待确认。不另起一行，其它列不动。"""
    monday = _handoff_monday(week_start)
    wanted = _clamp_weekly("source_key", source_key)
    name = (actor or "").strip()
    if not name:
        raise ValueError("先登录再恢复")
    if not wanted:
        raise ValueError("这一周没有这条")
    if is_manual_key(wanted):
        lock_queue(db, _W)
        row = db.scalar(select(_W).where(_W.source_key == wanted).with_for_update())
        if row is None or row.week_start != monday or not is_manual_key(row.source_key):
            raise ValueError("这一周没有这条")
        if not allows_handoff(row.owner_name, name):
            raise ForbiddenError("只能恢复自己负责的行")
        if row.status != STATUS_DELETED:
            raise ValueError("还没删除，不用恢复")
        row.status = STATUS_OPEN
        db.commit()
        db.refresh(row)
        return _manual_item(row, name)
    draft = next((item for skey, item in _keyed(_drafts_for(db, monday)) if skey == wanted), None)
    if draft is None:
        raise ValueError("这一周没有这条")
    if not allows_handoff(draft.get("owner_name"), name):
        raise ForbiddenError("只能恢复自己负责的行")
    lock_queue(db, _W)
    row = db.scalar(select(_W).where(_W.source_key == wanted).with_for_update())
    if row is None or row.week_start != monday:
        raise ValueError("这一周没有这条")
    if row.status != STATUS_DELETED:
        raise ValueError("还没删除，不用恢复")
    row.status = STATUS_OPEN
    db.commit()
    return _listed_item(db, monday, wanted, name)


_EXPORT_COLUMNS = (
    ("order_kind", "类型"),
    ("project_code", "项目号"),
    ("target_name", "靶点"),
    ("species", "免疫种属"),
    ("single_amount", "免疫总量"),
    ("adjuvant_name", "佐剂"),
    ("lnp_prep_volume", "LNP定容体积"),
    ("owner_name", "免疫负责人"),
    ("mouse_count", "免疫只数"),
    ("cage_position", "笼位"),
    ("lipid", "脂质体"),
    ("other_component", "其它添加组分"),
    ("rna_kind", "RNA种类"),
    ("segment_choice", "区段选择"),
)


def export_handoff(db: Session, week_start: Any, source_keys: Any, *, require_all: bool = False):
    """按传入顺序导出。页面所选必须与本周列表一一对应，旧内部调用仍取有效键的交集。"""
    from utils.excel import build_list_workbook

    listed = list_handoff(db, week_start)
    deleted_keys = {
        item["source_key"]
        for item in listed["items"]
        if item.get("source_key") and item.get("deleted")
    }
    live_items = [item for item in listed["items"] if not item.get("deleted")]
    by_key = {
        item["source_key"]: item
        for item in live_items
        if item.get("source_key")
    }
    requested = [
        raw for raw in (source_keys or [])
        if str(raw or "").strip() not in deleted_keys
    ]
    chosen: list[dict[str, Any]] = []
    seen: set[str] = set()
    for raw in requested:
        key = str(raw or "").strip()
        if not key or key in seen or key not in by_key:
            continue
        seen.add(key)
        chosen.append(by_key[key])
    if require_all and (
        len(chosen) != len(requested)
        or sum(item.get("source_key") in seen for item in live_items) != len(chosen)
    ):
        raise ValueError("所选记录与本周列表不一致，请刷新后重新勾选导出")
    if not chosen:
        raise ValueError("没有可导出的行")
    rows = [[item.get(field) for field, _label in _EXPORT_COLUMNS] for item in chosen]
    return build_list_workbook(
        sheet_title="免疫LNP下单中转",
        filename_prefix="免疫LNP下单中转",
        headers=[label for _field, label in _EXPORT_COLUMNS],
        rows=rows,
    )
