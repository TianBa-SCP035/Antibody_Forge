"""A组构建：自己新建，或由合成与验证把改造单下过来；直接结题，或交到质粒转染。"""

from collections.abc import Collection, Mapping
import secrets
import string
from pathlib import Path
from typing import Any

from fastapi import UploadFile
from sqlalchemy import and_, func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from core.config import get_settings
from core.errors import ConflictError, ForbiddenError, NotFoundError
from modules.molecular_cell.menu_unread.service import remember_new
from modules.molecular_cell.order_list_headers import list_order
from models.discovery import DiscoverySynthesisOrder
from models.molecular_cell import (
    MolecularGroupAFile,
    MolecularGroupAOrder,
    MolecularTransfectionFile,
    MolecularTransfectionOrder,
)
from modules.discovery.synthesis_progress.constants import (
    ORDER_KIND_ENGINEERING,
    STATUS_ASSAYING,
    STATUS_BUILDING as SOURCE_BUILDING,
    STATUS_BUILD_DONE as SOURCE_BUILD_DONE,
    STATUS_CANCELLED,
    STATUS_COMPLETED,
    STATUS_TRANSFECTING,
    STATUS_WAIT_ASSAY,
    STATUS_WAIT_BUILD as SOURCE_WAIT_BUILD,
    STATUS_WAIT_TRANSFECTION,
    SUPPLY_MODE_INTERNAL,
)
from modules.molecular_cell.transfection.service import (
    STATUS_PENDING as TX_PENDING,
)
from modules.molecular_cell.transfection.service import (
    TYPE_PLASMID,
    _next_order_id as next_transfection_order_id,
)
from utils.batch_save import check_expected, lock_rows_by_id, parse_batch_items
from utils.clock import now_local, today_local
from utils.codes import is_duplicate_key
from utils.filter_values import like_contains
from utils.header_filters import HeaderColumn, header_column_values, header_filter_clauses
from utils.model_fields import clean_field, model_fields
from utils.normalize import normalize_target_codes, parse_row_id
from utils.pagination import paginate_select
from utils.uploads import contained_path, read_limited, upload_filename

_O = MolecularGroupAOrder
_File = MolecularGroupAFile
_Synthesis = DiscoverySynthesisOrder
_Tx = MolecularTransfectionOrder
_TxFile = MolecularTransfectionFile

MISSING_ROW = "A组工单不存在"
MISSING_FILE = "策略表格不存在"
MISSING_SYNTHESIS = "合成与验证工单不存在"

STATUS_PENDING = "待构建"
STATUS_BUILDING = "构建中"
STATUS_WAIT_HANDOFF = "待交接"
STATUS_CONCLUDED = "结题"
STATUS_HANDED = "已完成"
# 旧库存只在列表里换算，保存其它字段时不改写。
LEGACY_OPEN = "进行中"
LEGACY_CONCLUDED = "已结题"
LEGACY_HANDED = "已交转染"
TERMINAL_STATUSES = frozenset({STATUS_CONCLUDED, STATUS_HANDED, LEGACY_CONCLUDED, LEGACY_HANDED})
ACTIONABLE_STATUSES = frozenset({STATUS_PENDING, STATUS_BUILDING, STATUS_WAIT_HANDOFF, LEGACY_OPEN})
TILES = (STATUS_PENDING, STATUS_BUILDING, STATUS_WAIT_HANDOFF, STATUS_HANDED)
DONE_STORED = frozenset({STATUS_CONCLUDED, STATUS_HANDED, LEGACY_CONCLUDED, LEGACY_HANDED})

EDITABLE = (
    "system_order_no",
    "source_order_no",
    "synthesis_code",
    "batch_label",
    "detection_remark",
    "strategy_url",
    "project_code",
    "mouse_strain",
    "pm",
    "target_name",
    "target_codes",
    "eng_type",
    "eng_method",
    "eng_requirement",
    "eng_parent_seq",
    "start_date",
    "conclude_date",
)
BREAK_FIELDS = frozenset({"eng_requirement", "eng_parent_seq", "detection_remark"})
FILE_SUFFIXES = {".xlsx", ".xls", ".csv"}
SHEET_SUFFIXES = {".xlsx", ".xls"}
KIND_INBOUND = "入库单"
KIND_TX_SHEET = "转染单"
SHEET_KINDS = frozenset({KIND_INBOUND, KIND_TX_SHEET})
MAX_BATCH_SAVE_ITEMS = 500
_BATCH_MANAGE_DATES = frozenset({"start_date", "conclude_date"})
_BATCH_ACTION_KEYS = frozenset({"mark_started", "mark_finished"})
_BATCH_ALLOWED_KEYS = frozenset({"id", "_expected", *EDITABLE})
_MANAGE_DATES_MESSAGE = "没有A组抗体改造模块管理人权限"
_PAGE_REQUIRED_MESSAGE = "没有权限访问 A组抗体改造"

FIELDS = model_fields(_O, readonly=tuple(
    column.name for column in _O.__table__.columns if column.name not in EDITABLE
))

ORDER_ID_RANDOM_LEN = 6
ORDER_ID_MAX_ATTEMPTS = 20
ORDER_ID_ALPHABET = string.ascii_uppercase + string.digits
ORDER_PREFIX = "AGR-"
# 原单已经是构建完成、转染或待检测时，再点开始不能退回构建中。
_SOURCE_LATER = frozenset({
    SOURCE_BUILD_DONE,
    STATUS_WAIT_TRANSFECTION,
    STATUS_TRANSFECTING,
    STATUS_WAIT_ASSAY,
})
# 点结束只把还在构建阶段的来源改成构建完成，后面的状态不退回。
_SOURCE_PAST_BUILD = frozenset({
    STATUS_WAIT_TRANSFECTION,
    STATUS_TRANSFECTING,
    STATUS_WAIT_ASSAY,
    STATUS_ASSAYING,
    STATUS_COMPLETED,
    STATUS_CANCELLED,
})


def _next_order_id(db: Session) -> str:
    for _ in range(ORDER_ID_MAX_ATTEMPTS):
        suffix = "".join(secrets.choice(ORDER_ID_ALPHABET) for _ in range(ORDER_ID_RANDOM_LEN))
        candidate = f"{ORDER_PREFIX}{now_local().strftime('%y%m%d')}-{suffix}"
        if not db.scalar(select(_O.id).where(_O.group_a_order_id == candidate)):
            return candidate
    raise ValueError("无法分配 A组工单号")


def _uploads_root() -> Path:
    return Path(get_settings().repository_root) / "uploads"


def _full_path(storage_path: str) -> Path:
    return contained_path(_uploads_root(), storage_path)


def load_order(db: Session, row_id: int, *, lock: bool = False) -> _O:
    stmt = select(_O).where(_O.id == row_id)
    if lock:
        stmt = stmt.with_for_update().execution_options(populate_existing=True)
    row = db.scalar(stmt)
    if row is None:
        raise NotFoundError(MISSING_ROW)
    return row


def _files_by_order(db: Session, order_ids: list[int]) -> dict[int, list[dict[str, Any]]]:
    if not order_ids:
        return {}
    grouped: dict[int, list[dict[str, Any]]] = {order_id: [] for order_id in order_ids}
    rows = db.scalars(select(_File).where(_File.order_id.in_(order_ids)).order_by(_File.id)).all()
    for item in rows:
        grouped.setdefault(item.order_id, []).append(item.to_dict())
    return grouped


def _source_labels(db: Session, rows: list[_O]) -> dict[int, str]:
    """只取来源改造单号。原订单号用库存列，不用合成单的 order_no 盖掉。"""
    ids = [row.source_synthesis_order_id for row in rows if row.source_synthesis_order_id]
    if not ids:
        return {}
    found = db.execute(
        select(_Synthesis.id, _Synthesis.synthesis_order_id).where(_Synthesis.id.in_(ids))
    ).all()
    return {item.id: item.synthesis_order_id for item in found}


def display_status(status: str | None, start_date: Any, conclude_date: Any) -> str:
    """列表按固定优先级显示，不写回数据库。

    已交转染或已完成是已完成；已结题或结题是结题；
    否则有结束日期是待交接，否则有开始日期是构建中，否则待构建。
    """
    text = str(status or "").strip()
    if text in {STATUS_HANDED, LEGACY_HANDED}:
        return STATUS_HANDED
    if text in {STATUS_CONCLUDED, LEGACY_CONCLUDED}:
        return STATUS_CONCLUDED
    if conclude_date:
        return STATUS_WAIT_HANDOFF
    if start_date:
        return STATUS_BUILDING
    return STATUS_PENDING


def _verification_numbers(db: Session, rows: list[_O], sources: dict[int, str]) -> dict[int, str | None]:
    """验证单号不落库。有来源改造单就用那个号；没有来源的，等合成单订单号等于转染工单号再取合成单号。"""
    numbers: dict[int, str | None] = {}
    pending: list[tuple[_O, str]] = []
    for row in rows:
        source_no = sources.get(row.source_synthesis_order_id or 0)
        if source_no:
            numbers[row.id] = source_no
            continue
        code = str(row.transfection_order_id or "").strip()
        if code:
            pending.append((row, code))
        else:
            numbers[row.id] = None
    found: dict[str, str] = {}
    if pending:
        # 跟转染 _handoff_ids 的第一段一样：合成单订单号写的是转染工单号。不走孔位那一段。
        rows_found = db.execute(
            select(_Synthesis.order_no, _Synthesis.synthesis_order_id).where(
                _Synthesis.order_no.in_([code for _row, code in pending])
            )
        ).all()
        found = {code: synthesis_id for code, synthesis_id in rows_found if code and synthesis_id}
    for row, code in pending:
        numbers[row.id] = found.get(code)
    return numbers


def serialize_rows(db: Session, rows: list[_O]) -> list[dict[str, Any]]:
    files = _files_by_order(db, [row.id for row in rows])
    sources = _source_labels(db, rows)
    verification = _verification_numbers(db, rows, sources)
    items = []
    for row in rows:
        data = row.to_dict()
        data["status"] = display_status(row.status, row.start_date, row.conclude_date)
        data["source_synthesis_no"] = sources.get(row.source_synthesis_order_id or 0)
        data["verification_order_no"] = verification.get(row.id)
        data["files"] = files.get(row.id, [])
        items.append(data)
    return items


_STRATEGY_LEADING = "".join(chr(code) for code in range(0x21))
_FORBIDDEN_STRATEGY_PREFIXES = ("javascript:", "data:", "vbscript:")


def _clean_strategy_url(value: Any) -> str | None:
    """去掉首尾空白后原样保存。空存 NULL。javascript、data、vbscript 拒绝，不补协议。"""
    if value is None:
        return None
    text = str(value).strip()
    if not text:
        return None
    field = FIELDS["strategy_url"]
    if field.max_length and len(text) > field.max_length:
        raise ValueError(f"{field.label}不能超过 {field.max_length} 个字符")
    folded = text.replace("\t", "").replace("\n", "").replace("\r", "").lstrip(_STRATEGY_LEADING).lower()
    if folded.startswith(_FORBIDDEN_STRATEGY_PREFIXES):
        raise ValueError("项目策略地址不能使用 javascript、data 或 vbscript")
    return text


def _clean_codes(value: Any) -> list[str]:
    if isinstance(value, str):
        value = value.replace("&", ",")
    return normalize_target_codes(value)


def _clean_editable_updates(payload: Mapping[str, Any]) -> dict[str, Any]:
    updates: dict[str, Any] = {}
    for key in EDITABLE:
        if key not in payload:
            continue
        if key == "strategy_url":
            updates[key] = _clean_strategy_url(payload.get(key))
        elif key == "target_codes":
            updates[key] = _clean_codes(payload.get(key))
        else:
            updates[key] = clean_field(FIELDS[key], payload.get(key), keep_breaks=key in BREAK_FIELDS)
    return updates


def _apply_fields(row: _O, payload: dict[str, Any]) -> None:
    for key, value in _clean_editable_updates(payload).items():
        setattr(row, key, value)


# 状态和来源、验证单号均由 serialize_rows 换算，不能直接按原始列筛选。
HEADER_COLUMNS = {
    "group_a_order_id": HeaderColumn(_O.group_a_order_id),
    "system_order_no": HeaderColumn(_O.system_order_no),
    "source_order_no": HeaderColumn(_O.source_order_no),
    "synthesis_code": HeaderColumn(_O.synthesis_code),
    "batch_label": HeaderColumn(_O.batch_label),
    "project_code": HeaderColumn(_O.project_code),
    "target_name": HeaderColumn(_O.target_name),
    "pm": HeaderColumn(_O.pm),
    "start_date": HeaderColumn(_O.start_date, "date"),
    "conclude_date": HeaderColumn(_O.conclude_date, "date"),
    "transfection_order_id": HeaderColumn(_O.transfection_order_id),
}


def _filters(data: dict[str, Any], *, header_except: str | None = None) -> list[Any]:
    filters = []
    keyword = str(data.get("keyword") or "").strip()
    if keyword:
        source_ids = select(_Synthesis.id).where(or_(
            like_contains(_Synthesis.synthesis_order_id, keyword),
            like_contains(_Synthesis.order_no, keyword),
        ))
        filters.append(or_(
            like_contains(_O.group_a_order_id, keyword),
            like_contains(_O.system_order_no, keyword),
            like_contains(_O.source_order_no, keyword),
            like_contains(_O.project_code, keyword),
            like_contains(_O.target_name, keyword),
            like_contains(_O.pm, keyword),
            like_contains(_O.mouse_strain, keyword),
            like_contains(_O.transfection_order_id, keyword),
            _O.source_synthesis_order_id.in_(source_ids),
        ))
    status = str(data.get("status") or "").strip()
    if status:
        filters.append(_status_clause(status))
    filters.extend(header_filter_clauses(None, HEADER_COLUMNS, data.get("field_filters"), except_field=header_except))
    return filters


def _status_clause(status: str):
    """顶部四格，和 display_status 同一套优先级。已完成把结题和已完成都算进去。"""
    not_terminal = _O.status.notin_(tuple(DONE_STORED))
    if status == STATUS_PENDING:
        return and_(not_terminal, _O.conclude_date.is_(None), _O.start_date.is_(None))
    if status == STATUS_BUILDING:
        return and_(not_terminal, _O.conclude_date.is_(None), _O.start_date.is_not(None))
    if status == STATUS_WAIT_HANDOFF:
        return and_(not_terminal, _O.conclude_date.is_not(None))
    if status == STATUS_HANDED:
        return _O.status.in_(tuple(DONE_STORED))
    raise ValueError("状态不正确")


def _tile_key(status: str | None, start_date: Any, conclude_date: Any) -> str | None:
    label = display_status(status, start_date, conclude_date)
    if label in (STATUS_CONCLUDED, STATUS_HANDED):
        return STATUS_HANDED
    if label in TILES:
        return label
    return None


def _stats(db: Session, data: dict[str, Any]) -> dict[str, int]:
    filtered = {key: value for key, value in (data or {}).items() if key != "status"}
    rows = db.execute(
        select(_O.status, _O.start_date, _O.conclude_date).where(*_filters(filtered))
    ).all()
    counts = {tile: 0 for tile in TILES}
    for status, start_date, conclude_date in rows:
        key = _tile_key(status, start_date, conclude_date)
        if key:
            counts[key] += 1
    return counts


def get_list(db: Session, data: dict[str, Any]) -> dict[str, Any]:
    payload = data or {}
    filters = _filters(payload)
    return paginate_select(
        db,
        select(_O).where(*filters),
        select(func.count()).select_from(_O).where(*filters),
        payload,
        order_by=list_order(_O, HEADER_COLUMNS, payload),
        serialize_rows=lambda rows: serialize_rows(db, rows),
        clamp_page=True,
        stats=_stats(db, payload),
    )


def get_column_values(db: Session, data: dict[str, Any]) -> dict[str, Any]:
    return header_column_values(
        db, HEADER_COLUMNS, data,
        lambda stmt, payload, field: stmt.where(*_filters(payload, header_except=field)),
        id_column=_O.id,
    )


def _is_flag(value: Any) -> bool:
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)):
        return value == 1
    return str(value or "").strip().lower() in {"1", "true", "yes"}


def _normalize_expected(expected: Any, fields: Collection[str]) -> dict[str, Any] | None:
    if expected is None:
        return None
    if not isinstance(expected, Mapping):
        raise ValueError("_expected 格式不正确")
    normalized = dict(expected)
    for key in fields:
        if key not in normalized or normalized[key] is None:
            continue
        if key == "target_codes":
            normalized[key] = _clean_codes(normalized[key])
        elif key in BREAK_FIELDS and isinstance(normalized[key], str):
            normalized[key] = normalized[key].replace("\r\n", "\n").replace("\r", "\n")
    return normalized


def save(db: Session, data: dict[str, Any], created_by: str | None = None) -> dict[str, Any]:
    """新建或改手填字段。内部工单号在这里生成，系统订单号只接受客户端传来的值。"""
    payload = dict(data or {})
    expected = payload.pop("_expected", None)
    mark_started = _is_flag(payload.pop("mark_started", False))
    mark_finished = _is_flag(payload.pop("mark_finished", False))
    row_id = parse_row_id(payload.get("id"))
    if payload.get("id") not in (None, "") and row_id is None:
        raise ValueError("工单 ID 不正确")
    if row_id is None:
        if expected is not None and not isinstance(expected, Mapping):
            raise ValueError("_expected 格式不正确")
        row = _O(
            group_a_order_id=_next_order_id(db),
            status=STATUS_PENDING,
            target_codes=[],
            created_by=(created_by or "").strip() or None,
        )
        db.add(row)
    else:
        row = load_order(db, row_id, lock=True)
        checked_fields = payload.keys() & set(EDITABLE)
        if expected is not None:
            check_expected(
                row.to_dict(),
                _normalize_expected(expected, checked_fields),
                fields=checked_fields,
            )
        incoming_start = (
            clean_field(FIELDS["start_date"], payload.get("start_date"))
            if "start_date" in payload
            else None
        )
        start_changed = incoming_start is not None and incoming_start != row.start_date
        if (mark_started or start_changed) and row.status in TERMINAL_STATUSES:
            raise ConflictError("当前状态不能再点开始")
    stamped_start = clean_field(FIELDS["start_date"], payload.pop("start_date", None)) if mark_started else None
    stamped_conclude = clean_field(FIELDS["conclude_date"], payload.pop("conclude_date", None)) if mark_finished else None
    _apply_fields(row, payload)
    if mark_started and row.start_date is None:
        row.start_date = stamped_start or today_local()
    if mark_finished and row.conclude_date is None:
        row.conclude_date = stamped_conclude or today_local()
    if mark_started and row.status not in TERMINAL_STATUSES:
        _move_source_status(db, row.source_synthesis_order_id, SOURCE_BUILDING, keep=_SOURCE_LATER)
        if row.conclude_date or row.status == STATUS_WAIT_HANDOFF:
            row.status = STATUS_WAIT_HANDOFF
        else:
            row.status = STATUS_BUILDING
    if mark_finished and row.status not in TERMINAL_STATUSES:
        row.status = STATUS_WAIT_HANDOFF
        _move_source_status(db, row.source_synthesis_order_id, SOURCE_BUILD_DONE, keep=_SOURCE_PAST_BUILD)
    if row_id is None:
        db.flush()
        remember_new(db, "group_a", row.id)
    db.commit()
    db.refresh(row)
    return serialize_rows(db, [row])[0]


def validate_batch_keys(items: list[dict[str, Any]]) -> None:
    for item in items:
        if not isinstance(item, Mapping):
            raise ValueError("批量保存行数据格式不正确")
        if _BATCH_ACTION_KEYS.intersection(item):
            raise ValueError("批量保存不支持开始或完成打点")
        extra = set(item) - _BATCH_ALLOWED_KEYS
        if extra:
            raise ValueError("批量保存包含只读或不支持修改的字段")


def _require_batch_expected(expected: Any, fields: Collection[str]) -> dict[str, Any]:
    if not isinstance(expected, Mapping):
        raise ValueError("_expected 格式不正确")
    missing = [key for key in fields if key not in expected]
    if missing:
        raise ValueError(f"_expected 缺少字段：{', '.join(missing)}")
    return _normalize_expected(expected, fields) or {}


def _prepare_batch_updates(
    row: _O,
    item: Mapping[str, Any],
    *,
    can_manage_dates: bool = True,
    allow_ordinary_fields: bool = True,
) -> tuple[dict[str, Any], bool]:
    write_fields = [key for key in EDITABLE if key in item]
    updates = _clean_editable_updates(item)
    date_touched = any(
        key in updates and updates[key] != getattr(row, key)
        for key in _BATCH_MANAGE_DATES
    )
    if date_touched and not can_manage_dates:
        raise ForbiddenError(_MANAGE_DATES_MESSAGE)
    has_ordinary = bool(set(write_fields) - _BATCH_MANAGE_DATES)
    if not allow_ordinary_fields and (has_ordinary or not date_touched):
        raise ForbiddenError(_PAGE_REQUIRED_MESSAGE)
    expected = _require_batch_expected(item.get("_expected"), write_fields)
    if write_fields:
        check_expected(row.to_dict(), expected, fields=write_fields)
    incoming_start = updates.get("start_date") if "start_date" in updates else None
    if incoming_start is not None and incoming_start != row.start_date and row.status in TERMINAL_STATUSES:
        raise ConflictError("当前状态不能再点开始")
    return updates, date_touched


def batch_save(
    db: Session,
    items: list[dict[str, Any]],
    *,
    can_manage_dates: bool = True,
    allow_ordinary_fields: bool = True,
    managed_ids: list[int] | None = None,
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
    # 整批通过权限、字段、旧值和终态校验后才改 ORM 对象。
    planned = [
        (
            row,
            *_prepare_batch_updates(
                row,
                item,
                can_manage_dates=can_manage_dates,
                allow_ordinary_fields=allow_ordinary_fields,
            ),
        )
        for row, item in zip(rows, parsed_items)
    ]
    for row, updates, _touched in planned:
        for key, value in updates.items():
            setattr(row, key, value)
    db.flush()
    db.scalars(select(_O).where(_O.id.in_(row_ids)).execution_options(populate_existing=True)).all()
    saved = serialize_rows(db, rows)
    changed_dates = [row_id for row_id, (_, _, touched) in zip(row_ids, planned) if touched]
    if commit:
        db.commit()
    if managed_ids is not None:
        managed_ids.extend(changed_dates)
    return {"items": saved}


def _already_handed(db: Session, synthesis_id: int) -> _O | None:
    return db.scalar(select(_O).where(_O.source_synthesis_order_id == synthesis_id))


def _snapshot_text(value: Any) -> str | None:
    text = "" if value is None else str(value)
    return text if text.strip() else None


def _snapshot_remark(value: Any) -> str | None:
    """合成单备注抄进检测备注：空白存 NULL，有字则原样保留换行，不截断。"""
    if value is None:
        return None
    text = str(value)
    return text if text.strip() else None


def _move_source_status(db: Session, source_id: int | None, status: str, *, keep: frozenset[str] = frozenset()) -> None:
    """只改来源序列改造单的 status。没有来源、或已经在 keep 里，就不动。"""
    if not source_id:
        return
    source = db.get(_Synthesis, source_id)
    if source is None or source.status in keep or source.status == status:
        return
    source.status = status


def handoff_from_synthesis(db: Session, synthesis_id: int, created_by: str | None = None) -> dict[str, Any]:
    """改造单下成一张 A组单，A组状态为待构建。仍抄备注到检测备注。

    原订单号先抄进 source_order_no，再把生成的内部工单号写回来源单 order_no。
    来源单的策略地址原样抄进新 A组单；空着就是空。已经下过的不回填，也不改已有 A组单的策略地址。
    来源单 status 改成待构建。手填新建不走这里。
    """
    source = db.get(_Synthesis, synthesis_id)
    if source is None:
        raise NotFoundError(MISSING_SYNTHESIS)
    if source.order_kind != ORDER_KIND_ENGINEERING:
        raise ValueError("只有改造单可以交到 A组抗体改造")
    existing = _already_handed(db, source.id)
    if existing is not None:
        raise ValueError(f"这张改造单已经交过 {existing.group_a_order_id}")
    codes = list(source.target_codes) if isinstance(source.target_codes, list) else []
    row = _O(
        group_a_order_id=_next_order_id(db),
        system_order_no=None,
        source_order_no=_snapshot_text(source.order_no),
        synthesis_code=_snapshot_text(source.synthesis_code),
        batch_label=_snapshot_text(source.batch_label),
        detection_remark=_snapshot_remark(source.remark),
        source_synthesis_order_id=source.id,
        project_code=source.project_code,
        mouse_strain=source.mouse_strain,
        pm=source.pm,
        target_name=source.target_name,
        target_codes=codes,
        eng_type=source.eng_type,
        eng_method=source.eng_method,
        eng_requirement=source.eng_requirement,
        eng_parent_seq=source.eng_parent_seq,
        strategy_url=source.strategy_url,
        status=STATUS_PENDING,
        created_by=(created_by or "").strip() or None,
    )
    db.add(row)
    try:
        db.flush()
    except IntegrityError as exc:
        if is_duplicate_key(exc):
            raise ConflictError("这张改造单已经交过") from exc
        raise
    remember_new(db, "group_a", row.id)
    source.order_no = row.group_a_order_id
    _move_source_status(db, source.id, SOURCE_WAIT_BUILD)
    db.commit()
    db.refresh(row)
    return serialize_rows(db, [row])[0]


def _require_open(row: _O) -> None:
    if row.status in (STATUS_CONCLUDED, LEGACY_CONCLUDED):
        raise ValueError("这张 A组单已经结题")
    if row.status in (STATUS_HANDED, LEGACY_HANDED) or row.transfection_order_id:
        raise ValueError("这张 A组单已经交过转染")
    if row.status not in ACTIONABLE_STATUSES:
        raise ValueError("这张 A组单不能再交接")


def _latest_file(db: Session, order_id: int, kind: str) -> _File | None:
    return db.scalar(
        select(_File)
        .where(_File.order_id == order_id, _File.file_kind == kind)
        .order_by(_File.id.desc())
        .limit(1)
    )


def _require_sheet(db: Session, order_id: int, kind: str) -> _File:
    record = _latest_file(db, order_id, kind)
    if record is None:
        raise ValueError(f"请先上传{kind}")
    return record


def conclude(db: Session, row_id: int) -> dict[str, Any]:
    """直接结题：必须已有入库单。A组状态写成结题。不写开始日期和结题日期，不建下游单，不改来源合成单。上传文件不会自动结题。"""
    row = load_order(db, row_id, lock=True)
    _require_open(row)
    _require_sheet(db, row.id, KIND_INBOUND)
    row.status = STATUS_CONCLUDED
    db.commit()
    db.refresh(row)
    return serialize_rows(db, [row])[0]


def _new_transfection(db: Session, row: _O, created_by: str | None, *, order_id: str | None = None) -> _Tx:
    tx = _Tx(
        transfection_order_id=order_id or next_transfection_order_id(db),
        transfection_type=TYPE_PLASMID,
        project_code=row.project_code,
        target_name=row.target_name,
        target_codes=list(row.target_codes or []),
        mouse_strain=row.mouse_strain,
        pm=row.pm,
        source_order_no=row.source_order_no,
        synthesis_code=row.synthesis_code,
        batch_label=row.batch_label,
        detection_remark=_snapshot_remark(row.detection_remark),
        supply_mode=SUPPLY_MODE_INTERNAL,
        status=TX_PENDING,
        priority="加急",
        plate_nos=[],
        pcr_rows=[],
        created_by=(created_by or "").strip() or None,
    )
    db.add(tx)
    try:
        db.flush()
    except IntegrityError as exc:
        if is_duplicate_key(exc):
            raise ConflictError("转染工单号刚被占用，请再试一次") from exc
        raise
    return tx


def _stage_sheet(tx: _Tx, sheet: _File, content: bytes, created_by: str | None) -> tuple[_TxFile, Path]:
    suffix = Path(sheet.original_name).suffix.lower() or ".xlsx"
    relative = f"transfection/{tx.transfection_order_id}/{secrets.token_hex(8)}{suffix}"
    storage_path = f"/{relative}"
    copied = _TxFile(
        order_id=tx.id,
        original_name=sheet.original_name,
        storage_path=storage_path,
        mime_type=sheet.mime_type,
        byte_size=len(content),
        uploaded_by=(created_by or sheet.uploaded_by or "").strip() or None,
    )
    return copied, _full_path(storage_path)


def _read_sheet_bytes(sheet: _File) -> bytes:
    source_path = _full_path(sheet.storage_path)
    if not source_path.is_file():
        raise NotFoundError("转染单文件不存在")
    return source_path.read_bytes()


def _parsed_sheet(db: Session, content: bytes):
    """解析转染表。查重轻链会结束当前读事务，调用方之后要重新加载工单。"""
    from modules.molecular_cell.transfection.proteins import (
        _problem_message,
        items_from_workbook,
        resolve_import_rows,
    )

    try:
        items = items_from_workbook(content)
    except ValueError:
        db.rollback()
        raise
    parsed, problems, from_table, from_api = resolve_import_rows(db, items)
    if problems:
        raise ValueError(_problem_message(problems))
    return parsed, from_table, from_api


def _apply_sheet(db: Session, tx: _Tx, parsed, from_table: int, from_api: int, created_by: str | None) -> None:
    from modules.molecular_cell.transfection.plate_layout import write_handoff_layout
    from modules.molecular_cell.transfection.proteins import apply_import

    apply_import(db, tx.id, parsed, [], from_table, from_api, created_by, commit=False)
    write_handoff_layout(db, tx)


def handoff_to_transfection(db: Session, row_id: int, created_by: str | None = None) -> dict[str, Any]:
    """交到质粒转染，A组状态写成已完成。入库单和转染单都要有。

    转染单 Excel 整份抄到转染工单的附件，并按抗体名称、重链名称、轻链名称导入蛋白清单。
    合成个数和蛋白数都是导入成功的行数。导入成功后立刻把版布局写到这张转染工单号上。
    解析或导入失败则整次交接失败，不留下蛋白为 0 的单。入库单不解析、不带过去。
    带上原订单号、送测转码、工单批次，检测备注写进转染的检测备注，不写进转染备注。
    优先级写成加急。有来源改造单时把它改成待转染。不建 PCR，不写上机日期和来源发现 ID。
    同一张 A组单只能交一次。上传文件不会自动交接。
    """
    row = load_order(db, row_id, lock=True)
    _require_open(row)
    _require_sheet(db, row.id, KIND_INBOUND)
    sheet = _require_sheet(db, row.id, KIND_TX_SHEET)
    content = _read_sheet_bytes(sheet)
    parsed, from_table, from_api = _parsed_sheet(db, content)
    row = load_order(db, row_id, lock=True)
    _require_open(row)
    _require_sheet(db, row.id, KIND_INBOUND)
    sheet = _require_sheet(db, row.id, KIND_TX_SHEET)
    if _read_sheet_bytes(sheet) != content:
        raise ValueError("转染单刚被替换，请再交接一次")
    tx = _new_transfection(db, row, created_by)
    copied, dest = _stage_sheet(tx, sheet, content, created_by)
    db.add(copied)
    db.flush()
    try:
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(content)
        remember_new(db, "transfection", tx.id)
        row.status = STATUS_HANDED
        row.transfection_order_id = tx.transfection_order_id
        _move_source_status(db, row.source_synthesis_order_id, STATUS_WAIT_TRANSFECTION)
        _apply_sheet(db, tx, parsed, from_table, from_api, created_by)
        db.commit()
    except Exception:
        db.rollback()
        dest.unlink(missing_ok=True)
        raise
    db.refresh(row)
    return serialize_rows(db, [row])[0]


def _sheet_bytes_for_reimport(db: Session, tx: _Tx | None, group: _O | None) -> bytes:
    if tx is not None:
        attached = db.scalar(select(_TxFile).where(_TxFile.order_id == tx.id))
        if attached is not None:
            path = _full_path(attached.storage_path)
            if path.is_file():
                return path.read_bytes()
    if group is None:
        raise ValueError("这张转染单没有交接上来的 Excel")
    return _read_sheet_bytes(_require_sheet(db, group.id, KIND_TX_SHEET))


def reimport_handoff_sheet(db: Session, transfection_order_id: str, created_by: str | None = None) -> dict[str, Any]:
    """已交过的质粒转染单：用转染表 Excel 再导入蛋白并写版布局。

    单还在就整份替换清单和孔。单已经被删、但 A组仍记着这个单号和转染单文件时，
    按交接同样的字段重建这张单再导入。不写死单号。失败整次回滚，不留下半截。可重复调用。
    已经交到合成与验证的不再改。
    """
    from modules.molecular_cell.transfection.service import handed_off_to, serialize_rows as serialize_tx

    code = str(transfection_order_id or "").strip()
    if not code:
        raise ValueError("缺少转染工单号")
    tx = db.scalar(select(_Tx).where(_Tx.transfection_order_id == code))
    group = db.scalar(select(_O).where(_O.transfection_order_id == code))
    if tx is None and group is None:
        raise NotFoundError("转染工单不存在")
    if tx is not None and tx.transfection_type != TYPE_PLASMID:
        raise ValueError("只有质粒转染可以按转染表导入")
    if tx is not None:
        sealed = handed_off_to(db, tx)
        if sealed:
            raise ValueError(f"已交接到合成与验证 {sealed}，蛋白清单不能再改")
    content = _sheet_bytes_for_reimport(db, tx, group)
    parsed, from_table, from_api = _parsed_sheet(db, content)
    tx = db.scalar(select(_Tx).where(_Tx.transfection_order_id == code))
    group = db.scalar(select(_O).where(_O.transfection_order_id == code))
    if tx is not None:
        sealed = handed_off_to(db, tx)
        if sealed:
            raise ValueError(f"已交接到合成与验证 {sealed}，蛋白清单不能再改")
    dest: Path | None = None
    created = False
    try:
        if tx is None:
            if group is None:
                raise NotFoundError("转染工单不存在")
            sheet = _require_sheet(db, group.id, KIND_TX_SHEET)
            tx = _new_transfection(db, group, created_by, order_id=code)
            copied, dest = _stage_sheet(tx, sheet, content, created_by)
            db.add(copied)
            db.flush()
            created = True
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_bytes(content)
            remember_new(db, "transfection", tx.id)
        elif db.scalar(select(_TxFile.id).where(_TxFile.order_id == tx.id)) is None and group is not None:
            sheet = _require_sheet(db, group.id, KIND_TX_SHEET)
            copied, dest = _stage_sheet(tx, sheet, content, created_by)
            db.add(copied)
            db.flush()
            created = True
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_bytes(content)
        _apply_sheet(db, tx, parsed, from_table, from_api, created_by)
        db.commit()
    except Exception:
        db.rollback()
        if created and dest is not None:
            dest.unlink(missing_ok=True)
        raise
    db.refresh(tx)
    return serialize_tx(db, [tx])[0]


def _normalize_kind(file_kind: str | None) -> str | None:
    text = str(file_kind or "").strip()
    if not text or text == "策略":
        return None
    if text not in SHEET_KINDS:
        raise ValueError("文件种类只接受入库单或转染单")
    return text


def _check_suffix(filename: str, kind: str | None = None) -> str:
    suffix = Path(filename).suffix.lower()
    if kind:
        if suffix not in SHEET_SUFFIXES:
            raise ValueError("入库单和转染单只接受 .xlsx、.xls")
        return suffix
    if suffix not in FILE_SUFFIXES:
        raise ValueError("策略表格只接受 .xlsx、.xls、.csv")
    return suffix


def add_file(
    db: Session,
    order_id: int,
    filename: str,
    content: bytes,
    uploaded_by: str | None = None,
    mime_type: str | None = None,
    file_kind: str | None = None,
) -> dict[str, Any]:
    kind = _normalize_kind(file_kind)
    name = upload_filename(filename)
    suffix = _check_suffix(name, kind)
    if not content:
        raise ValueError(f"{name}：文件内容为空")
    row = load_order(db, order_id, lock=True)
    previous = []
    if kind:
        previous = list(db.scalars(select(_File).where(_File.order_id == row.id, _File.file_kind == kind)))
    relative = f"group_a/{row.group_a_order_id}/{secrets.token_hex(8)}{suffix}"
    storage_path = f"/{relative}"
    path = _full_path(storage_path)
    record = _File(
        order_id=row.id,
        file_kind=kind,
        original_name=name,
        storage_path=storage_path,
        mime_type=(mime_type or "").strip() or None,
        byte_size=len(content),
        uploaded_by=(uploaded_by or "").strip() or None,
    )
    db.add(record)
    db.flush()
    old_paths = [item.storage_path for item in previous if item.storage_path]
    for item in previous:
        db.delete(item)
    path.parent.mkdir(parents=True, exist_ok=True)
    try:
        path.write_bytes(content)
        db.commit()
    except Exception:
        path.unlink(missing_ok=True)
        raise
    for storage in old_paths:
        if storage == storage_path:
            continue
        try:
            _full_path(storage).unlink(missing_ok=True)
        except ValueError:
            continue
    db.refresh(row)
    return serialize_rows(db, [row])[0]


def upload_file(
    db: Session,
    order_id: int,
    upload: UploadFile,
    uploaded_by: str | None = None,
    file_kind: str | None = None,
) -> dict[str, Any]:
    name = upload_filename(upload.filename)
    content = read_limited(upload, label=name)
    return add_file(
        db,
        order_id,
        name,
        content,
        uploaded_by=uploaded_by,
        mime_type=upload.content_type,
        file_kind=file_kind,
    )


def delete_file(db: Session, file_id: int) -> dict[str, Any]:
    record = db.get(_File, file_id)
    if record is None:
        raise NotFoundError(MISSING_FILE)
    order = load_order(db, record.order_id, lock=True)
    path = _full_path(record.storage_path)
    db.delete(record)
    db.commit()
    path.unlink(missing_ok=True)
    db.refresh(order)
    return serialize_rows(db, [order])[0]


def delete_order(db: Session, row_id: int) -> dict[str, int]:
    """只删这一张 A组单，以及它的策略表格、入库单、转染单。先删文件行再删主行，提交成功后再清磁盘。不删来源改造单，不改来源状态，不删已经交出去的转染单。"""
    row = load_order(db, row_id, lock=True)
    files = list(db.scalars(select(_File).where(_File.order_id == row.id)))
    paths = [item.storage_path for item in files if item.storage_path]
    for item in files:
        db.delete(item)
    db.flush()
    deleted_id = int(row.id)
    db.delete(row)
    db.commit()
    for storage in paths:
        try:
            _full_path(storage).unlink(missing_ok=True)
        except ValueError:
            continue
    return {"id": deleted_id}


def file_download(db: Session, file_id: int) -> tuple[Path, str]:
    record = db.get(_File, file_id)
    if record is None:
        raise NotFoundError(MISSING_FILE)
    path = _full_path(record.storage_path)
    if not path.is_file():
        raise NotFoundError(MISSING_FILE)
    return path, record.original_name
