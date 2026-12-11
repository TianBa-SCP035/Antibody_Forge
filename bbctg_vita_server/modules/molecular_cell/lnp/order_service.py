"""抗原 LNP-mRNA 下单。浓度和项目负责人留空，不从免疫方案抄。"""

from __future__ import annotations

import secrets
import string
from typing import Any

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from core.errors import NotFoundError
from models.discovery import DiscoveryWorkbench
from models.immunology import SerumImmAntigen, SerumImmMouse, SerumImmProject, SerumImmStep
from models.molecular_cell import MolecularLnpOrder
from modules.molecular_cell.lnp.amount import format_quantity, parse_quantity
from modules.molecular_cell.lnp.drafts import boost_drafts, project_step_labels, regular_drafts
from modules.molecular_cell.menu_unread.service import remember_new
from modules.molecular_cell.module_manage import reject_remark_change
from utils.clock import now_local
from utils.filter_values import like_contains
from utils.model_fields import clean_field, model_fields
from utils.normalize import parse_row_id
from utils.pagination import paginate_select
from utils.workbench_queue import lock_queue

_O = MolecularLnpOrder
MISSING_ROW = "LNP 下单不存在"
ORDER_PREFIX = "LNP-"
ALPHABET = string.ascii_uppercase + string.digits

STATUS_OPTIONS = (
    "未开始",
    "策略构建中",
    "策略构建完成",
    "线性中",
    "线性完成",
    "mRNA部分制备完成",
    "mRNA制备完成",
)
KIND_OPTIONS = ("常规", "冲击")
EDITABLE = (
    "order_kind",
    "project_code",
    "experiment_id",
    "target_name",
    "species",
    "single_amount",
    "immune_times",
    "cage_position",
    "status",
    "antigen_name",
    "gap_note",
    "remark",
)
PULL_KEYS = (
    "project_code",
    "experiment_id",
    "target_name",
    "species",
    "cage_position",
    "antigen_name",
)
FIELDS = model_fields(_O, readonly=tuple(
    column.name for column in _O.__table__.columns if column.name not in EDITABLE
))


def _next_order_id(db: Session, used_ids: set[str] | None = None) -> str:
    for _ in range(20):
        suffix = "".join(secrets.choice(ALPHABET) for _ in range(6))
        candidate = f"{ORDER_PREFIX}{now_local().strftime('%y%m%d')}-{suffix}"
        if used_ids is not None and candidate in used_ids:
            continue
        if not db.scalar(select(_O.id).where(_O.lnp_order_id == candidate)):
            if used_ids is not None:
                used_ids.add(candidate)
            return candidate
    raise ValueError("无法分配 LNP 下单号")


def load_order(db: Session, row_id: int, *, lock: bool = False) -> _O:
    stmt = select(_O).where(_O.id == row_id)
    row = db.scalar(stmt.with_for_update() if lock else stmt)
    if row is None:
        raise NotFoundError(MISSING_ROW)
    return row


def _blank(value: Any) -> bool:
    return value is None or str(value).strip() == ""


def _quantity_text(value: Any, label: str) -> str | None:
    if _blank(value):
        return None
    number = parse_quantity(value)
    if number is None:
        raise ValueError(f"{label}要写成数字")
    return format_quantity(number)


def _apply_manual(row: _O, payload: dict[str, Any], *, can_manage_remark: bool = True) -> None:
    if "remark" in payload:
        cleaned = clean_field(FIELDS["remark"], payload.get("remark"), keep_breaks=True)
        reject_remark_change(can_manage_remark, row.remark, cleaned)
        row.remark = cleaned
    for key in EDITABLE:
        if key not in payload or key == "remark":
            continue
        if key == "status":
            status = str(payload.get(key) or "").strip()
            if status not in STATUS_OPTIONS:
                raise ValueError("状态不正确")
            row.status = status
        elif key == "order_kind":
            kind = str(payload.get(key) or "").strip()
            if kind not in KIND_OPTIONS:
                raise ValueError("下单类型不正确")
            row.order_kind = kind
        elif key == "single_amount":
            row.single_amount = _quantity_text(payload.get(key), "单次LNP需求量")
        elif key == "immune_times":
            row.immune_times = clean_field(FIELDS["immune_times"], payload.get(key))
        else:
            row.__setattr__(key, clean_field(FIELDS[key], payload.get(key)))


def _filters(data: dict[str, Any]) -> list[Any]:
    filters = []
    keyword = str(data.get("keyword") or "").strip()
    if keyword:
        filters.append(or_(
            like_contains(_O.lnp_order_id, keyword),
            like_contains(_O.project_code, keyword),
            like_contains(_O.target_name, keyword),
            like_contains(_O.species, keyword),
            like_contains(_O.antigen_name, keyword),
            like_contains(_O.cage_position, keyword),
        ))
    status = str(data.get("status") or "").strip()
    if status:
        if status not in STATUS_OPTIONS:
            raise ValueError("状态不正确")
        filters.append(_O.status == status)
    kind = str(data.get("order_kind") or "").strip()
    if kind:
        if kind not in KIND_OPTIONS:
            raise ValueError("下单类型不正确")
        filters.append(_O.order_kind == kind)
    return filters


def _stats(db: Session, data: dict[str, Any]) -> dict[str, int]:
    filtered = {key: value for key, value in (data or {}).items() if key != "status"}
    counts = dict(db.execute(select(_O.status, func.count()).where(*_filters(filtered)).group_by(_O.status)).all())
    return {status: int(counts.get(status) or 0) for status in STATUS_OPTIONS}


def _attach_step_face(db: Session, items: list[dict[str, Any]]) -> None:
    """列表上带出这一步的佐剂和定容体积。不写库，对不上留空。"""
    codes: set[str] = set()
    experiment_ids: set[str] = set()
    for item in items:
        code = str(item.get("project_code") or "").strip()
        experiment_id = str(item.get("experiment_id") or "").strip()
        if code:
            codes.add(code)
        if experiment_id:
            experiment_ids.add(experiment_id)
    labels = {}
    if codes or experiment_ids:
        projects, _mice, antigens, steps = _scheme_dicts(db, codes=codes, experiment_ids=experiment_ids)
        labels = project_step_labels(projects, antigens, steps)
    empty = {
        "lnp_prep_volume": None,
        "adjuvant_name": None,
        "lipid": None,
        "other_component": None,
        "rna_kind": None,
    }
    for item in items:
        code = str(item.get("project_code") or "").strip()
        experiment_id = str(item.get("experiment_id") or "").strip()
        face = labels.get(("code", code)) if code else None
        if face is None and experiment_id:
            face = labels.get(("exp", experiment_id))
        chosen = face or empty
        item["lnp_prep_volume"] = chosen["lnp_prep_volume"]
        item["adjuvant_name"] = chosen["adjuvant_name"]
        item["lipid"] = chosen["lipid"]
        item["other_component"] = chosen["other_component"]
        item["rna_kind"] = chosen["rna_kind"]


def get_list(db: Session, data: dict[str, Any]) -> dict[str, Any]:
    payload = data or {}
    filters = _filters(payload)

    def serialize(rows):
        items = [row.to_dict() for row in rows]
        _attach_step_face(db, items)
        return items

    return paginate_select(
        db,
        select(_O).where(*filters),
        select(func.count()).select_from(_O).where(*filters),
        payload,
        order_by=(_O.id.desc(),),
        serialize_rows=serialize,
        clamp_page=True,
        stats=_stats(db, payload),
    )


def save(
    db: Session,
    data: dict[str, Any],
    created_by: str | None = None,
    *,
    can_manage_remark: bool = True,
) -> dict[str, Any]:
    payload = dict(data or {})
    payload.pop("owner_name", None)
    payload.pop("concentration", None)
    row_id = parse_row_id(payload.get("id"))
    if payload.get("id") not in (None, "") and row_id is None:
        raise ValueError("工单 ID 不正确")
    if row_id is None:
        row = _O(
            lnp_order_id=_next_order_id(db),
            order_kind="常规",
            status=STATUS_OPTIONS[0],
            created_by=(created_by or "").strip() or None,
        )
        db.add(row)
    else:
        row = load_order(db, row_id, lock=True)
    _apply_manual(row, payload, can_manage_remark=can_manage_remark)
    if row_id is None:
        db.flush()
        remember_new(db, "lnp_order", row.id)
    db.commit()
    db.refresh(row)
    return row.to_dict()


def _scheme_dicts(
    db: Session,
    *,
    codes: set[str] | None = None,
    experiment_ids: set[str] | None = None,
) -> tuple[list[dict], list[dict], list[dict], list[dict]]:
    scoped = codes is not None or experiment_ids is not None
    if scoped:
        clauses = []
        if codes:
            clauses.append(SerumImmProject.project_code.in_(codes))
        if experiment_ids:
            clauses.append(SerumImmProject.experiment_id.in_(experiment_ids))
        if not clauses:
            return [], [], [], []
        project_rows = db.scalars(select(SerumImmProject).where(or_(*clauses))).all()
    else:
        project_rows = db.scalars(select(SerumImmProject)).all()
    projects = [
        {
            "id": row.id,
            "project_code": row.project_code,
            "experiment_id": row.experiment_id,
            "target_name": row.target_name,
            "owner": row.owner,
        }
        for row in project_rows
    ]
    if scoped:
        exp_ids = {str(row.experiment_id or "").strip() for row in project_rows if str(row.experiment_id or "").strip()}
        if not exp_ids:
            return projects, [], [], []
        mouse_rows = db.scalars(select(SerumImmMouse).where(SerumImmMouse.experiment_id.in_(exp_ids))).all()
        antigen_rows = db.scalars(select(SerumImmAntigen).where(SerumImmAntigen.experiment_id.in_(exp_ids))).all()
        step_rows = db.scalars(
            select(SerumImmStep).where(SerumImmStep.experiment_id.in_(exp_ids)).order_by(SerumImmStep.step_id)
        ).all()
    else:
        mouse_rows = db.scalars(select(SerumImmMouse)).all()
        antigen_rows = db.scalars(select(SerumImmAntigen)).all()
        step_rows = db.scalars(select(SerumImmStep).order_by(SerumImmStep.step_id)).all()
    mice = [
        {
            "experiment_id": row.experiment_id,
            "group_id": row.group_id,
            "mouse_strain": row.mouse_strain,
            "mouse_count": row.mouse_count,
            "cage_position": row.cage_position,
        }
        for row in mouse_rows
    ]
    antigens = [
        {
            "experiment_id": row.experiment_id,
            "antigen_id": row.antigen_id,
            "antigen_name": row.antigen_name,
            "antigen_type": row.antigen_type,
            "species": row.species,
            "stock_conc": row.stock_conc,
        }
        for row in antigen_rows
    ]
    steps = [
        {
            "step_id": row.step_id,
            "experiment_id": row.experiment_id,
            "group_id": row.group_id,
            "antigen_id": row.antigen_id,
            "antigen_dose": row.antigen_dose,
            "injection_volume": row.injection_volume,
            "lnp_prep_volume": row.lnp_prep_volume,
            "adjuvant_name": row.adjuvant_name,
            "lipid_name": row.lipid_name,
            "other_component": row.other_component,
            "rna_kind": row.rna_kind,
            "date_actual": row.date_actual,
            "stage_name": row.stage_name,
        }
        for row in step_rows
    ]
    return projects, mice, antigens, steps


def _discovery_dicts(db: Session) -> list[dict[str, Any]]:
    return [
        {
            "discovery_id": row.discovery_id,
            "project_code": row.project_code,
            "experiment_id": row.experiment_id,
            "target_name": row.target_name,
            "mouse_count": row.mouse_count,
            "boost_antigen": row.boost_antigen,
            "owner": row.owner,
            "immune_owner": row.immune_owner,
        }
        for row in db.scalars(select(DiscoveryWorkbench)).all()
    ]


_ORDER_LIMITS = {
    "source_key": 80,
    "project_code": 64,
    "experiment_id": 64,
    "target_name": 128,
    "species": 64,
    "single_amount": 64,
    "cage_position": 255,
    "source_discovery_id": 32,
    "antigen_name": 255,
    "gap_note": 255,
}


def _clamp_order(key: str, value: Any) -> Any:
    if value is None or key not in _ORDER_LIMITS:
        return value
    text = str(value).strip()
    return text[: _ORDER_LIMITS[key]] if text else None


def _fill_empty(row: _O, draft: dict[str, Any]) -> None:
    for key in PULL_KEYS:
        if _blank(getattr(row, key)) and not _blank(draft.get(key)):
            setattr(row, key, _clamp_order(key, draft.get(key)))
    if row.immune_times is None and draft.get("immune_times") is not None:
        row.immune_times = draft.get("immune_times")
    if _blank(row.single_amount):
        row.single_amount = _clamp_order("single_amount", draft.get("single_amount"))
        row.gap_note = _clamp_order("gap_note", draft.get("gap_note"))


def _upsert_draft(
    db: Session,
    draft: dict[str, Any],
    created_by: str | None,
    existing_by_key: dict[str, _O] | None = None,
    used_ids: set[str] | None = None,
) -> str:
    skey = _clamp_order("source_key", draft["source_key"])
    row = existing_by_key.get(skey) if existing_by_key is not None else None
    if row is None:
        row = db.scalar(select(_O).where(_O.source_key == skey))
        if row is not None and existing_by_key is not None:
            existing_by_key[skey] = row
    if row is None:
        row = _O(
            lnp_order_id=_next_order_id(db, used_ids=used_ids),
            source_key=skey,
            order_kind=draft["order_kind"],
            source_discovery_id=_clamp_order("source_discovery_id", draft.get("source_discovery_id")),
            status=STATUS_OPTIONS[0],
            created_by=(created_by or "").strip()[:64] or None,
        )
        db.add(row)
        if existing_by_key is not None and skey:
            existing_by_key[skey] = row
        _fill_empty(row, draft)
        db.flush()
        remember_new(db, "lnp_order", row.id)
        return "created"
    _fill_empty(row, draft)
    return "updated"


def pull_from_scheme(db: Session, created_by: str | None = None) -> dict[str, int]:
    lock_queue(db, _O)
    projects, mice, antigens, steps = _scheme_dicts(db)
    drafts = regular_drafts(projects, mice, antigens, steps)
    drafts.extend(boost_drafts(_discovery_dicts(db), projects, mice, antigens, steps))
    keys = {_clamp_order("source_key", draft["source_key"]) for draft in drafts if draft.get("source_key")}
    existing_by_key: dict[str, _O] = (
        {row.source_key: row for row in db.scalars(select(_O).where(_O.source_key.in_(keys))).all() if row.source_key}
        if keys
        else {}
    )
    used_ids: set[str] = set()
    created = updated = 0
    for draft in drafts:
        if "owner_name" in draft or "concentration" in draft:
            raise ValueError("带出草稿不能含浓度或项目负责人")
        kind = _upsert_draft(db, draft, created_by, existing_by_key=existing_by_key, used_ids=used_ids)
        if kind == "created":
            created += 1
        else:
            updated += 1
    db.commit()
    return {"created": created, "updated": updated}
