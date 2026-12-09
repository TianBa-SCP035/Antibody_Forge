"""B组抗原细胞系质粒构建：只有手工新建和直接结题。不交细胞系，不对接外部系统。"""

import secrets
import string
from typing import Any

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from core.errors import NotFoundError
from models.molecular_cell import MolecularGroupBOrder
from utils.clock import today_local
from utils.filter_values import like_contains
from utils.model_fields import clean_field, clean_text, model_fields
from utils.normalize import parse_row_id
from utils.pagination import paginate_select

_O = MolecularGroupBOrder

MISSING_ROW = "B组工单不存在"

STATUS_OPEN = "进行中"
STATUS_CONCLUDED = "已结题"
STATUS_OPTIONS = (STATUS_OPEN, STATUS_CONCLUDED)
TAG_OPTIONS = ("是", "否")

EDITABLE = (
    "project_code",
    "target_name",
    "ordered_by",
    "order_date",
    "eng_type",
    "need_tag",
    "eng_requirement",
    "plasmid_destination",
    "start_date",
    "conclude_date",
)
BREAK_FIELDS = frozenset({"eng_requirement"})

FIELDS = model_fields(_O, readonly=tuple(
    column.name for column in _O.__table__.columns if column.name not in EDITABLE
))

ORDER_ID_RANDOM_LEN = 6
ORDER_ID_MAX_ATTEMPTS = 20
ORDER_ID_ALPHABET = string.ascii_uppercase + string.digits
ORDER_PREFIX = "BGB-"


def _next_order_id(db: Session) -> str:
    for _ in range(ORDER_ID_MAX_ATTEMPTS):
        suffix = "".join(secrets.choice(ORDER_ID_ALPHABET) for _ in range(ORDER_ID_RANDOM_LEN))
        candidate = f"{ORDER_PREFIX}{today_local().strftime('%y%m%d')}-{suffix}"
        if not db.scalar(select(_O.id).where(_O.group_b_order_id == candidate)):
            return candidate
    raise ValueError("无法分配 B组工单号")


def load_order(db: Session, row_id: int, *, lock: bool = False) -> _O:
    stmt = select(_O).where(_O.id == row_id)
    row = db.scalar(stmt.with_for_update() if lock else stmt)
    if row is None:
        raise NotFoundError(MISSING_ROW)
    return row


def _clean_tag(value: Any) -> str | None:
    text = clean_text(FIELDS["need_tag"], value)
    if text is None:
        return None
    if text not in TAG_OPTIONS:
        raise ValueError("是否需要标签只能填是或否")
    return text


def _apply_fields(row: _O, payload: dict[str, Any]) -> None:
    for key in EDITABLE:
        if key not in payload:
            continue
        if key == "need_tag":
            row.need_tag = _clean_tag(payload.get(key))
        else:
            setattr(row, key, clean_field(FIELDS[key], payload.get(key), keep_breaks=key in BREAK_FIELDS))


def _filters(data: dict[str, Any]) -> list[Any]:
    filters = []
    keyword = str(data.get("keyword") or "").strip()
    if keyword:
        filters.append(or_(
            like_contains(_O.group_b_order_id, keyword),
            like_contains(_O.project_code, keyword),
            like_contains(_O.target_name, keyword),
            like_contains(_O.ordered_by, keyword),
            like_contains(_O.eng_type, keyword),
            like_contains(_O.plasmid_destination, keyword),
        ))
    status = str(data.get("status") or "").strip()
    if status:
        if status not in STATUS_OPTIONS:
            raise ValueError("状态不正确")
        filters.append(_O.status == status)
    return filters


def _stats(db: Session, data: dict[str, Any]) -> dict[str, int]:
    filtered = {key: value for key, value in (data or {}).items() if key != "status"}
    counts = dict(db.execute(select(_O.status, func.count()).where(*_filters(filtered)).group_by(_O.status)).all())
    return {status: int(counts.get(status) or 0) for status in STATUS_OPTIONS}


def get_list(db: Session, data: dict[str, Any]) -> dict[str, Any]:
    payload = data or {}
    filters = _filters(payload)
    return paginate_select(
        db,
        select(_O).where(*filters),
        select(func.count()).select_from(_O).where(*filters),
        payload,
        order_by=(_O.id.desc(),),
        serialize_rows=lambda rows: [row.to_dict() for row in rows],
        clamp_page=True,
        stats=_stats(db, payload),
    )


def save(db: Session, data: dict[str, Any], created_by: str | None = None) -> dict[str, Any]:
    """新建或改手填字段。内部工单号在这里生成，状态只能由直接结题改。"""
    payload = dict(data or {})
    row_id = parse_row_id(payload.get("id"))
    if payload.get("id") not in (None, "") and row_id is None:
        raise ValueError("工单 ID 不正确")
    if row_id is None:
        row = _O(
            group_b_order_id=_next_order_id(db),
            status=STATUS_OPEN,
            created_by=(created_by or "").strip() or None,
        )
        db.add(row)
    else:
        row = load_order(db, row_id, lock=True)
    _apply_fields(row, payload)
    db.commit()
    db.refresh(row)
    return row.to_dict()


def conclude(db: Session, row_id: int) -> dict[str, Any]:
    """直接结题：只改这张单的状态。结题日期空着就填今天。不建下游单。"""
    row = load_order(db, row_id, lock=True)
    if row.status == STATUS_CONCLUDED:
        raise ValueError("这张单已经结题")
    if row.status != STATUS_OPEN:
        raise ValueError("这张单不能结题")
    row.status = STATUS_CONCLUDED
    if row.conclude_date is None:
        row.conclude_date = today_local()
    db.commit()
    db.refresh(row)
    return row.to_dict()
