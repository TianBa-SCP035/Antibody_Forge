"""B组抗原细胞系质粒构建：主表直接改。点开始按改造类型开工，点完成写成结题。操作栏结题把结束日期写成当天。不交细胞系，不对接外部系统。"""

import secrets
import string
from collections.abc import Collection, Mapping
from typing import Any

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from core.errors import ConflictError, NotFoundError
from modules.molecular_cell.menu_unread.service import remember_new
from modules.molecular_cell.module_manage import reject_remark_change
from modules.molecular_cell.order_list_headers import list_order
from models.molecular_cell import MolecularGroupBOrder
from utils.batch_save import check_expected, lock_rows_by_id, parse_batch_items
from utils.clock import today_local
from utils.filter_values import like_contains
from utils.header_filters import HeaderColumn, header_column_values, header_filter_clauses
from utils.model_fields import clean_field, clean_text, model_fields
from utils.normalize import parse_row_id
from utils.pagination import paginate_select

_O = MolecularGroupBOrder

MISSING_ROW = "B组工单不存在"

STATUS_PENDING = "待开展"
STATUS_BUILDING = "质粒构建中"
STATUS_SYNTHESIZING = "质粒合成中"
STATUS_CLOSED = "结题"
STATUS_DONE = "已完成"
STATUS_RUNNING = "进行中"
TERMINAL_STATUSES = frozenset({STATUS_CLOSED, STATUS_DONE})
STATUS_OPTIONS = (STATUS_PENDING, STATUS_BUILDING, STATUS_SYNTHESIZING, STATUS_CLOSED, STATUS_DONE)
# 顶部三格。进行中、已完成是筛选口径，不是行上的状态文字。
TILE_FILTERS = {
    STATUS_PENDING: (STATUS_PENDING,),
    STATUS_RUNNING: (STATUS_BUILDING, STATUS_SYNTHESIZING),
    STATUS_DONE: (STATUS_CLOSED, STATUS_DONE),
}
EXACT_STATUS_FILTERS = frozenset({STATUS_PENDING, STATUS_BUILDING, STATUS_SYNTHESIZING, STATUS_CLOSED})
ENG_SYNTH = "合成"
ENG_BUILD = "改造"
ENG_OPTIONS = (ENG_SYNTH, ENG_BUILD)
STATUS_BY_ENG = {ENG_SYNTH: STATUS_SYNTHESIZING, ENG_BUILD: STATUS_BUILDING}
TAG_OPTIONS = ("是", "否")
BUILD_NEED_OPTIONS = ("报告细胞系", "稳转细胞系", "瞬转细胞系")
LEVEL_OPTIONS = ("普通", "加急")

# 请求里没带就不写，避免改别的格子时被清空。这四项都要编辑权限。
EDIT_FIELDS = frozenset({
    "eng_requirement",
    "plasmid_destination",
    "start_date",
    "conclude_date",
})
EDITABLE = (
    "project_code",
    "project_level",
    "target_name",
    "ordered_by",
    "order_date",
    "eng_type",
    "need_tag",
    "eng_requirement",
    "plasmid_destination",
    "build_need_type",
    "inbound_plasmid_name",
    "remark",
    "start_date",
    "conclude_date",
)
BREAK_FIELDS = frozenset({"eng_requirement", "remark"})
MAX_BATCH_SAVE_ITEMS = 500
_ACTION_KEYS = frozenset({"mark_started", "mark_finished"})
_BATCH_ALLOWED_KEYS = frozenset({"id", "_expected", *EDITABLE})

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


def _is_flag(value: Any) -> bool:
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)):
        return value == 1
    return str(value or "").strip().lower() in {"1", "true", "yes"}


def _clean_choice(value: Any, *, field: str, options: tuple[str, ...], message: str) -> str | None:
    text = clean_text(FIELDS[field], value)
    if text is None:
        return None
    if text not in options:
        raise ValueError(message)
    return text


def _clean_editable_value(key: str, value: Any) -> Any:
    if key == "need_tag":
        return _clean_choice(
            value, field=key, options=TAG_OPTIONS, message="是否需要标签只能填是或否",
        )
    if key == "eng_type":
        return _clean_choice(
            value, field=key, options=ENG_OPTIONS, message="改造类型只能是合成或改造",
        )
    if key == "build_need_type":
        return _clean_choice(
            value,
            field=key,
            options=BUILD_NEED_OPTIONS,
            message="质粒构建需求类型只能是报告细胞系、稳转细胞系或瞬转细胞系",
        )
    if key == "project_level":
        return _clean_choice(
            value,
            field=key,
            options=LEVEL_OPTIONS,
            message="项目等级只能是普通或加急",
        )
    return clean_field(FIELDS[key], value, keep_breaks=key in BREAK_FIELDS)


def _apply_fields(row: _O, payload: dict[str, Any]) -> None:
    for key in EDITABLE:
        if key not in payload:
            continue
        setattr(row, key, _clean_editable_value(key, payload.get(key)))


def _normalize_expected(expected: Any, fields: Collection[str]) -> dict[str, Any] | None:
    if expected is None:
        return None
    if not isinstance(expected, Mapping):
        raise ValueError("_expected 格式不正确")
    normalized = dict(expected)
    for key in fields:
        if key not in normalized or normalized[key] is None:
            continue
        if key in BREAK_FIELDS and isinstance(normalized[key], str):
            normalized[key] = normalized[key].replace("\r\n", "\n").replace("\r", "\n")
    return normalized


def validate_batch_keys(items: list[dict[str, Any]]) -> None:
    for item in items:
        if _ACTION_KEYS.intersection(item):
            raise ValueError("批量保存不支持开始或完成打点")
        if set(item) - _BATCH_ALLOWED_KEYS:
            raise ValueError("批量保存包含只读或不支持修改的字段")


def _mark_started(row: _O) -> None:
    """点列表的开始：日期空着才写成当天，状态按改造类型重算。终态不能再点开始。"""
    if row.status in TERMINAL_STATUSES:
        raise ConflictError("当前状态不能再点开始")
    status = STATUS_BY_ENG.get((row.eng_type or "").strip())
    if status is None:
        raise ValueError("请先选择改造类型")
    if row.start_date is None:
        row.start_date = today_local()
    row.status = status


def _mark_finished(row: _O) -> None:
    """点列表的完成：结束日期空着才写成当天。已完成的旧单保持已完成，其它写成结题。"""
    if row.conclude_date is None:
        row.conclude_date = today_local()
    if row.status != STATUS_DONE:
        row.status = STATUS_CLOSED


def _guard_remark(row: _O, payload: dict[str, Any], *, can_manage_remark: bool) -> None:
    """备注只给模块管理人和总管理。没改内容的原样带回不算改。"""
    if "remark" not in payload:
        return
    new_value = clean_field(FIELDS["remark"], payload.get("remark"), keep_breaks=True)
    if new_value == row.remark:
        payload.pop("remark")
        return
    reject_remark_change(can_manage_remark, row.remark, new_value)


def _guard_inbound_plasmid_name(row: _O, payload: dict[str, Any], *, can_manage_remark: bool) -> None:
    """入库质粒名称和备注同一套。单行，不保留换行，超长按质粒去向拒绝。"""
    if "inbound_plasmid_name" not in payload:
        return
    new_value = clean_field(FIELDS["inbound_plasmid_name"], payload.get("inbound_plasmid_name"))
    if new_value == row.inbound_plasmid_name:
        payload.pop("inbound_plasmid_name")
        return
    reject_remark_change(
        can_manage_remark,
        row.inbound_plasmid_name,
        new_value,
        message="没有权限修改入库质粒名称",
    )


def needs_edit_permission(payload: dict[str, Any] | None) -> bool:
    """新建、点开始、点完成，以及具体改造要求、质粒去向、开始日期、结束日期，仍要编辑权限。"""
    data = payload or {}
    if data.get("id") in (None, ""):
        return True
    if _is_flag(data.get("mark_started")) or _is_flag(data.get("mark_finished")):
        return True
    return any(key in data for key in EDIT_FIELDS)


HEADER_COLUMNS = {
    "group_b_order_id": HeaderColumn(_O.group_b_order_id),
    "project_code": HeaderColumn(_O.project_code),
    "project_level": HeaderColumn(_O.project_level, order=LEVEL_OPTIONS),
    "target_name": HeaderColumn(_O.target_name),
    "ordered_by": HeaderColumn(_O.ordered_by),
    "order_date": HeaderColumn(_O.order_date, "date"),
    "status": HeaderColumn(_O.status, order=STATUS_OPTIONS),
    "start_date": HeaderColumn(_O.start_date, "date"),
    "conclude_date": HeaderColumn(_O.conclude_date, "date"),
    "remark": HeaderColumn(_O.remark),
}


def _filters(data: dict[str, Any], *, header_except: str | None = None) -> list[Any]:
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
    if status and header_except != "status":
        filters.append(_status_clause(status))
    filters.extend(header_filter_clauses(None, HEADER_COLUMNS, data.get("field_filters"), except_field=header_except))
    return filters


def _status_clause(status: str):
    """顶部三格按口径筛。结题、质粒构建中、质粒合成中、待开展仍精确匹配。"""
    if status in (STATUS_RUNNING, STATUS_DONE):
        return _O.status.in_(TILE_FILTERS[status])
    if status in EXACT_STATUS_FILTERS:
        return _O.status == status
    raise ValueError("状态不正确")


def _stats(db: Session, data: dict[str, Any]) -> dict[str, int]:
    filters = _filters(data, header_except="status")
    counts = dict(db.execute(select(_O.status, func.count()).where(*filters).group_by(_O.status)).all())
    return {
        tile: sum(int(counts.get(name) or 0) for name in members)
        for tile, members in TILE_FILTERS.items()
    }


def get_list(db: Session, data: dict[str, Any]) -> dict[str, Any]:
    payload = data or {}
    filters = _filters(payload)
    return paginate_select(
        db,
        select(_O).where(*filters),
        select(func.count()).select_from(_O).where(*filters),
        payload,
        order_by=list_order(_O, HEADER_COLUMNS, payload),
        serialize_rows=lambda rows: [row.to_dict() for row in rows],
        clamp_page=True,
        stats=_stats(db, payload),
    )


def get_column_values(db: Session, data: dict[str, Any]) -> dict[str, Any]:
    return header_column_values(
        db, HEADER_COLUMNS, data,
        lambda stmt, payload, field: stmt.where(*_filters(payload, header_except=field)),
        id_column=_O.id,
    )


def _prepare_batch_updates(
    row: _O,
    item: dict[str, Any],
    *,
    can_manage_remark: bool,
) -> dict[str, Any]:
    if row.status in TERMINAL_STATUSES:
        raise ConflictError("下单完成后不能再改")
    expected = item.get("_expected")
    updates: dict[str, Any] = {}
    for key in EDITABLE:
        if key not in item:
            continue
        cleaned = _clean_editable_value(key, item.get(key))
        if key == "remark":
            if cleaned == row.remark:
                continue
            reject_remark_change(can_manage_remark, row.remark, cleaned)
        elif key == "inbound_plasmid_name":
            if cleaned == row.inbound_plasmid_name:
                continue
            reject_remark_change(
                can_manage_remark,
                row.inbound_plasmid_name,
                cleaned,
                message="没有权限修改入库质粒名称",
            )
        updates[key] = cleaned
    if expected is not None:
        checked_fields = set(item) & set(EDITABLE)
        check_expected(
            row.to_dict(),
            _normalize_expected(expected, checked_fields),
            fields=checked_fields,
        )
    return updates


def save(
    db: Session,
    data: dict[str, Any],
    created_by: str | None = None,
    *,
    can_manage_remark: bool = True,
) -> dict[str, Any]:
    """新建或改格子。状态不接受客户端直接改。

    新建时下单人、下单日期仍用登录显示名和当天。已有行可以改这两项。
    mark_started 表示点了列表的开始。mark_finished 表示点了列表的完成。
    """
    payload = dict(data or {})
    expected = payload.pop("_expected", None)
    mark_started = _is_flag(payload.pop("mark_started", False))
    mark_finished = _is_flag(payload.pop("mark_finished", False))
    if mark_started:
        payload.pop("start_date", None)
    if mark_finished:
        payload.pop("conclude_date", None)
    row_id = parse_row_id(payload.get("id"))
    if payload.get("id") not in (None, "") and row_id is None:
        raise ValueError("工单 ID 不正确")
    actor = (created_by or "").strip() or None
    if row_id is None:
        if expected is not None and not isinstance(expected, Mapping):
            raise ValueError("_expected 格式不正确")
        payload.pop("ordered_by", None)
        payload.pop("order_date", None)
        row = _O(
            group_b_order_id=_next_order_id(db),
            status=STATUS_PENDING,
            ordered_by=actor,
            order_date=today_local(),
            created_by=actor,
        )
        db.add(row)
        _guard_remark(row, payload, can_manage_remark=can_manage_remark)
        _guard_inbound_plasmid_name(row, payload, can_manage_remark=can_manage_remark)
    else:
        row = load_order(db, row_id, lock=True)
        if row.status in TERMINAL_STATUSES:
            raise ConflictError("下单完成后不能再改")
        checked_fields = set(payload) & set(EDITABLE)
        if mark_started:
            checked_fields.add("start_date")
        if mark_finished:
            checked_fields.add("conclude_date")
        _guard_remark(row, payload, can_manage_remark=can_manage_remark)
        _guard_inbound_plasmid_name(row, payload, can_manage_remark=can_manage_remark)
        if expected is not None:
            check_expected(
                row.to_dict(),
                _normalize_expected(expected, checked_fields),
                fields=checked_fields,
            )
    _apply_fields(row, payload)
    if mark_started:
        _mark_started(row)
    if mark_finished:
        _mark_finished(row)
    if row_id is None:
        db.flush()
        remember_new(db, "group_b", row.id)
    db.commit()
    db.refresh(row)
    return row.to_dict()


def batch_save(
    db: Session,
    items: list[dict[str, Any]],
    *,
    can_manage_remark: bool = True,
    commit: bool = True,
) -> dict[str, Any]:
    parsed_items, row_ids = parse_batch_items(
        items,
        invalid_id_message="工单 ID 不正确",
        duplicate_message="同一工单不能重复提交",
        require_id=True,
        allow_empty=False,
        empty_message="没有需要保存的工单",
        max_items=MAX_BATCH_SAVE_ITEMS,
        too_many_message=f"单次最多保存 {MAX_BATCH_SAVE_ITEMS} 条工单",
    )
    validate_batch_keys(parsed_items)
    rows_by_id = lock_rows_by_id(db, _O, row_ids, missing_message=MISSING_ROW)
    rows = [rows_by_id[row_id] for row_id in row_ids]
    # 整批通过终态、权限、字段和旧值校验后才改 ORM 对象。
    planned = [
        (row, _prepare_batch_updates(row, item, can_manage_remark=can_manage_remark))
        for row, item in zip(rows, parsed_items)
    ]
    for item, (_, updates) in zip(parsed_items, planned):
        expected = item.get("_expected")
        if not isinstance(expected, Mapping) or not updates.keys() <= expected.keys():
            raise ValueError("批量保存缺少待写字段的原值，请刷新后重试")
    for row, updates in planned:
        for key, value in updates.items():
            setattr(row, key, value)
    db.flush()
    db.scalars(select(_O).where(_O.id.in_(row_ids)).execution_options(populate_existing=True)).all()
    saved = [row.to_dict() for row in rows]
    if commit:
        db.commit()
    return {"items": saved}


def conclude(db: Session, row_id: int) -> dict[str, Any]:
    """直接结题：状态改为已完成。结题日期空着就填今天。不建下游单。"""
    row = load_order(db, row_id, lock=True)
    if row.status == STATUS_CLOSED:
        raise ConflictError("下单完成后不能再改")
    if row.status == STATUS_DONE:
        raise ValueError("这张单已经完成")
    row.status = STATUS_DONE
    if row.conclude_date is None:
        row.conclude_date = today_local()
    db.commit()
    db.refresh(row)
    return row.to_dict()


def close_status(db: Session, row_id: int) -> dict[str, Any]:
    """操作栏结题：结束日期写成当天（已有也改成当天），状态改成结题。不走直接结题。"""
    row = load_order(db, row_id, lock=True)
    if row.status == STATUS_CLOSED:
        raise ValueError("这张单已经结题")
    if row.status == STATUS_DONE:
        raise ValueError("这是旧的已完成，不能改成结题")
    row.conclude_date = today_local()
    row.status = STATUS_CLOSED
    db.commit()
    db.refresh(row)
    return row.to_dict()


def delete_order(db: Session, row_id: int) -> dict[str, int]:
    """只删这一张 B组单。不删别的表，不建下游。"""
    row = load_order(db, row_id, lock=True)
    if row.status in TERMINAL_STATUSES:
        raise ConflictError("下单完成后不能再改")
    deleted_id = int(row.id)
    db.delete(row)
    db.commit()
    return {"id": deleted_id}
