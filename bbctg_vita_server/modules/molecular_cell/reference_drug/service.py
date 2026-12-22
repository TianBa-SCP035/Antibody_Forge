"""对照药合成：列表直接改。新下单是等待合成。点完成写入结束时间并已入库。模板只收六列。"""

import re
import secrets
import shutil
import string
import tempfile
from collections.abc import Collection, Mapping
from datetime import datetime
from io import BytesIO
from pathlib import Path
from typing import Any

from openpyxl import load_workbook
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from core.errors import ConflictError, ForbiddenError, NotFoundError
from modules.molecular_cell.menu_unread.service import remember_new
from modules.molecular_cell.module_manage import reject_remark_change
from modules.molecular_cell.order_list_headers import list_order
from integrations.drm_service import decrypt_upload_file_if_available
from models.molecular_cell import MolecularReferenceDrug
from utils.batch_save import check_expected, lock_rows_by_id, parse_batch_items
from utils.clock import now_local
from utils.excel import build_list_workbook
from utils.filter_values import clean_field_text, like_contains
from utils.header_filters import HeaderColumn, header_column_values, header_filter_clauses
from utils.normalize import parse_row_id

_Row = MolecularReferenceDrug

STATUS_WAITING = "等待合成"
STATUS_RUNNING = "合成中"
STATUS_STORED = "已入库"
TERMINAL_STATUSES = frozenset({STATUS_STORED, "结题", "已完成"})
MISSING_ROW = "对照药记录不存在"
REF_PREFIX = "REF-"
REF_RANDOM_LEN = 6
REF_ALPHABET = string.ascii_uppercase + string.digits
REF_ATTEMPTS = 20
MAX_EXPORT_ROWS = 1000
MAX_IMPORT_ROWS = 2000
MAX_SEQUENCE = 20000

TEMPLATE_HEADERS = ("靶点", "抗体名称", "重链名称", "重链序列", "轻链名称", "轻链序列")
PAGE_HEADERS = (
    "内部编号",
    "靶点",
    "抗体名称",
    "重链名称",
    "重链序列",
    "轻链名称",
    "轻链序列",
    "下单人",
    "下单时间",
    "合成开始时间",
    "合成结束时间",
    "项目等级",
    "状态",
    "备注",
)
TEMPLATE_FIELDS = (
    "target_name",
    "antibody_name",
    "heavy_chain_name",
    "heavy_chain_seq",
    "light_chain_name",
    "light_chain_seq",
)
TEXT_LIMITS = {
    "target_name": 128,
    "antibody_name": 255,
    "heavy_chain_name": 255,
    "light_chain_name": 255,
    "ordered_by": 64,
}
TEXT_LABELS = {
    "target_name": "靶点",
    "antibody_name": "抗体名称",
    "heavy_chain_name": "重链名称",
    "light_chain_name": "轻链名称",
    "ordered_by": "下单人",
}
SEQUENCE_FIELDS = {"heavy_chain_seq", "light_chain_seq"}
PAGE_FIELDS = (
    "target_name",
    "antibody_name",
    "heavy_chain_name",
    "heavy_chain_seq",
    "light_chain_name",
    "light_chain_seq",
    "project_level",
)
TIME_FIELDS = ("synthesis_started_at", "synthesis_ended_at")
OWNER_FIELDS = ("ordered_by",)
BATCH_EDITABLE = (*PAGE_FIELDS, *TIME_FIELDS, *OWNER_FIELDS, "remark")
_ACTION_KEYS = frozenset({"mark_started", "mark_finished"})
_BATCH_ALLOWED_KEYS = frozenset({"id", "_expected", *BATCH_EDITABLE})
MAX_BATCH_SAVE_ITEMS = 500
PROJECT_LEVELS = frozenset({"普通", "加急"})
DATETIME_LABELS = {
    "synthesis_started_at": "合成开始时间",
    "synthesis_ended_at": "合成结束时间",
    "ordered_at": "下单时间",
}
DATETIME_FORMATS = ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M", "%Y-%m-%d")


def _actor(name: str | None) -> str | None:
    text = (name or "").strip()
    return text or None


def _next_ref_no(db: Session, reserved: set[str]) -> str:
    for _ in range(REF_ATTEMPTS):
        suffix = "".join(secrets.choice(REF_ALPHABET) for _ in range(REF_RANDOM_LEN))
        candidate = f"{REF_PREFIX}{now_local().strftime('%y%m%d')}-{suffix}"
        if candidate in reserved:
            continue
        if db.scalar(select(_Row.id).where(_Row.ref_no == candidate)):
            continue
        reserved.add(candidate)
        return candidate
    raise ValueError("无法分配对照药内部编号")


def _text(key: str, value: Any, *, keep_breaks: bool = False) -> str | None:
    text = clean_field_text(value, keep_breaks=keep_breaks)
    if not text:
        return None
    limit = TEXT_LIMITS[key]
    if len(text) > limit:
        raise ValueError(f"{TEXT_LABELS[key]}不能超过 {limit} 个字符")
    return text


def _sequence(value: Any) -> str | None:
    text = re.sub(r"\s+", "", clean_field_text(value, keep_breaks=True))
    if not text:
        return None
    if len(text) > MAX_SEQUENCE:
        raise ValueError(f"序列不能超过 {MAX_SEQUENCE} 个字符")
    return text


def _datetime(value: Any, label: str) -> datetime | None:
    if value is None or str(value).strip() == "":
        return None
    if isinstance(value, datetime):
        return value.replace(tzinfo=None)
    text = str(value).strip().replace("T", " ")
    for fmt in DATETIME_FORMATS:
        try:
            return datetime.strptime(text, fmt)
        except ValueError:
            continue
    raise ValueError(f"{label}格式不正确，应为 YYYY-MM-DD HH:MM:SS")


def _project_level(value: Any) -> str | None:
    text = clean_field_text(value)
    if not text:
        return None
    if text not in PROJECT_LEVELS:
        raise ValueError("项目等级只能选普通或加急")
    return text


def _remark_limit() -> int | None:
    """有 VARCHAR 且注释为备注的 remark 才允许写入。没有这一列就当没有。"""
    column = _Row.__table__.columns.get("remark")
    if column is None or (column.comment or "") != "备注":
        return None
    length = getattr(column.type, "length", None)
    if not isinstance(length, int) or length <= 0:
        return None
    return length


def _remark(value: Any) -> str | None:
    limit = _remark_limit()
    if limit is None:
        raise ValueError("备注列还没有")
    text = clean_field_text(value, keep_breaks=True)
    if not text:
        return None
    if len(text) > limit:
        raise ValueError(f"备注不能超过 {limit} 个字符")
    return text


def _owner_fields() -> tuple[str, ...]:
    if _remark_limit() is None:
        return OWNER_FIELDS
    return (*OWNER_FIELDS, "remark")


def _coerce(key: str, value: Any) -> Any:
    if key in SEQUENCE_FIELDS:
        return _sequence(value)
    if key in DATETIME_LABELS:
        return _datetime(value, DATETIME_LABELS[key])
    if key == "project_level":
        return _project_level(value)
    if key == "remark":
        return _remark(value)
    return _text(key, value)


def _collect(payload: dict[str, Any], *, owner: bool) -> dict[str, Any]:
    keys = PAGE_FIELDS + TIME_FIELDS
    if owner:
        keys = (*keys, *_owner_fields())
    return {key: _coerce(key, payload.get(key)) for key in keys if key in payload}


def _apply(row: _Row, payload: dict[str, Any], *, owner: bool = False) -> dict[str, Any]:
    updates = _collect(payload, owner=owner)
    for key, value in updates.items():
        setattr(row, key, value)
    return updates


def _is_flag(value: Any) -> bool:
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)):
        return value == 1
    return str(value or "").strip().lower() in {"1", "true", "yes"}


def _guard(
    row: _Row,
    payload: dict[str, Any],
    actor: str | None,
    can_edit: bool,
    *,
    mark_time: bool = False,
    can_manage_time: bool | None = None,
    can_manage_remark: bool = True,
    can_edit_order: bool = False,
) -> None:
    """下单人需同时具备编辑权限与模块管理人/总管理权限。备注和合成时间只给模块管理人和总管理。"""
    del actor
    allowed_time = can_edit if can_manage_time is None else can_manage_time
    if (mark_time or any(key in payload for key in TIME_FIELDS)) and not allowed_time:
        raise ForbiddenError("没有权限修改合成时间")
    if any(key in payload for key in OWNER_FIELDS) and not can_edit_order:
        raise ForbiddenError("没有权限修改下单人")
    if "remark" in payload:
        reject_remark_change(can_manage_remark, row.remark, _remark(payload.get("remark")))


def _new_row(db: Session, reserved: set[str], ordered_by: str | None) -> _Row:
    actor = _actor(ordered_by)
    row = _Row(
        ref_no=_next_ref_no(db, reserved),
        status=STATUS_WAITING,
        ordered_by=actor,
        ordered_at=now_local(),
        created_by=actor,
    )
    db.add(row)
    return row


def _sync_status(row: _Row, *, mark_stored: bool = False) -> None:
    """写入非空的合成结束时间就是入库。已入库后再改日期不倒退。"""
    if mark_stored:
        row.status = STATUS_STORED
        return
    if row.status == STATUS_STORED:
        return
    row.status = STATUS_RUNNING if row.synthesis_started_at else STATUS_WAITING


HEADER_COLUMNS = {
    "ref_no": HeaderColumn(_Row.ref_no),
    "project_level": HeaderColumn(_Row.project_level, order=("普通", "加急")),
    "target_name": HeaderColumn(_Row.target_name),
    "ordered_by": HeaderColumn(_Row.ordered_by),
    "ordered_at": HeaderColumn(func.date(_Row.ordered_at), "date"),
    "synthesis_started_at": HeaderColumn(func.date(_Row.synthesis_started_at), "date"),
    "synthesis_ended_at": HeaderColumn(func.date(_Row.synthesis_ended_at), "date"),
    "status": HeaderColumn(_Row.status, order=(STATUS_WAITING, STATUS_RUNNING, STATUS_STORED)),
    "remark": HeaderColumn(_Row.remark),
}


def _filters(data: dict[str, Any], *, header_except: str | None = None) -> list:
    filters = []
    keyword = str(data.get("keyword") or "").strip()
    if keyword:
        filters.append(or_(
            like_contains(_Row.ref_no, keyword),
            like_contains(_Row.target_name, keyword),
            like_contains(_Row.antibody_name, keyword),
            like_contains(_Row.heavy_chain_name, keyword),
            like_contains(_Row.light_chain_name, keyword),
            like_contains(_Row.ordered_by, keyword),
        ))
    filters.extend(header_filter_clauses(None, HEADER_COLUMNS, data.get("field_filters"), except_field=header_except))
    return filters


def get_list(db: Session, data: dict[str, Any]) -> dict[str, Any]:
    from utils.pagination import paginate_select

    payload = data or {}
    filters = _filters(payload)
    page = paginate_select(
        db,
        select(_Row).where(*filters),
        select(func.count()).select_from(_Row).where(*filters),
        payload,
        order_by=list_order(_Row, HEADER_COLUMNS, payload),
        clamp_page=True,
    )
    page["remark_limit"] = _remark_limit()
    return page


def get_column_values(db: Session, data: dict[str, Any]) -> dict[str, Any]:
    return header_column_values(
        db, HEADER_COLUMNS, data,
        lambda stmt, payload, field: stmt.where(*_filters(payload, header_except=field)),
        id_column=_Row.id,
    )


def _normalize_expected(expected: Any, fields: Collection[str]) -> dict[str, Any] | None:
    if expected is None:
        return None
    if not isinstance(expected, Mapping):
        raise ValueError("_expected 格式不正确")
    normalized = dict(expected)
    for key in fields:
        if key not in normalized or normalized[key] is None:
            continue
        value = normalized[key]
        if key == "remark" and isinstance(value, str):
            normalized[key] = value.replace("\r\n", "\n").replace("\r", "\n")
        elif key in SEQUENCE_FIELDS and isinstance(value, str):
            normalized[key] = re.sub(r"\s+", "", value) or None
        elif key in TIME_FIELDS:
            try:
                parsed = _datetime(value, DATETIME_LABELS[key])
            except ValueError:
                continue
            normalized[key] = parsed.strftime("%Y-%m-%d %H:%M:%S") if parsed else None
    return normalized


def validate_batch_keys(items: list[dict[str, Any]]) -> None:
    for item in items:
        if _ACTION_KEYS.intersection(item):
            raise ValueError("批量保存不支持开始或完成打点")
        if set(item) - _BATCH_ALLOWED_KEYS:
            raise ValueError("批量保存包含只读或不支持修改的字段")


def _prepare_existing_updates(
    row: _Row,
    payload: dict[str, Any],
    *,
    expected: Any,
    ordered_by: str | None,
    can_edit: bool,
    can_manage_time: bool | None,
    can_manage_remark: bool,
    can_edit_order: bool = False,
    mark_started: bool = False,
    mark_finished: bool = False,
    enforce_edit: bool = False,
) -> tuple[dict[str, Any], bool]:
    if enforce_edit and not can_edit and any(key in payload for key in (*PAGE_FIELDS, *OWNER_FIELDS)):
        raise ForbiddenError("没有权限编辑对照药")
    _guard(
        row,
        payload,
        ordered_by,
        can_edit,
        mark_time=mark_started or mark_finished,
        can_manage_time=can_manage_time,
        can_manage_remark=can_manage_remark,
        can_edit_order=can_edit_order,
    )
    updates = _collect(payload, owner=True)
    starting = mark_started or (
        updates.get("synthesis_started_at") is not None
        and updates.get("synthesis_started_at") != row.synthesis_started_at
    )
    if starting and row.status in TERMINAL_STATUSES:
        raise ConflictError("当前状态不能再点开始")
    if expected is not None:
        checked_fields = set(updates)
        if mark_started:
            checked_fields.add("synthesis_started_at")
        if mark_finished:
            checked_fields.add("synthesis_ended_at")
        check_expected(
            row.to_dict(),
            _normalize_expected(expected, checked_fields),
            fields=checked_fields,
        )
    if starting:
        if row.synthesis_started_at is not None:
            updates.pop("synthesis_started_at", None)
        elif updates.get("synthesis_started_at") is None:
            updates["synthesis_started_at"] = now_local().replace(microsecond=0)
    finishing = mark_finished or updates.get("synthesis_ended_at") is not None
    if finishing:
        if row.synthesis_ended_at is not None:
            updates.pop("synthesis_ended_at", None)
        elif updates.get("synthesis_ended_at") is None:
            updates["synthesis_ended_at"] = now_local().replace(microsecond=0)
    return updates, finishing


def save(
    db: Session,
    data: dict[str, Any],
    ordered_by: str | None = None,
    *,
    can_edit: bool = True,
    can_manage_time: bool | None = None,
    can_manage_remark: bool = True,
    can_edit_order: bool = False,
) -> dict[str, Any]:
    """新建是等待合成，要有编辑权限。内部编号和状态不接受客户端改写。

    靶点、抗体、重轻链和项目等级由路由校验编辑权限。合成时间只给该模块管理人和总管理。
    下单人由同时具备编辑权限和模块管理人/总管理权限的账号修改。下单时间只在新建时写成当时，之后请求里带了也丢掉。
    备注只给模块管理人和总管理，没改内容不算改。请求里没带的字段保持原值。只改备注时不动下单人、下单时间、合成时间和状态。
    写入非空的合成结束时间时，状态改为已入库。
    """
    payload = dict(data or {})
    expected = payload.pop("_expected", None)
    payload.pop("ordered_at", None)
    mark_started = _is_flag(payload.pop("mark_started", False))
    mark_finished = _is_flag(payload.pop("mark_finished", False))
    row_id = parse_row_id(payload.get("id"))
    if payload.get("id") not in (None, "") and row_id is None:
        raise ValueError("记录 ID 不正确")
    if row_id is None:
        if not can_edit:
            raise ForbiddenError("没有权限下单")
        if expected is not None and not isinstance(expected, Mapping):
            raise ValueError("_expected 格式不正确")
        row = _new_row(db, set(), ordered_by)
        updates = _collect(payload, owner=False)
        starting = mark_started or updates.get("synthesis_started_at") is not None
        if starting and updates.get("synthesis_started_at") is None:
            updates["synthesis_started_at"] = now_local().replace(microsecond=0)
        finishing = mark_finished or updates.get("synthesis_ended_at") is not None
        if finishing and updates.get("synthesis_ended_at") is None:
            updates["synthesis_ended_at"] = now_local().replace(microsecond=0)
    else:
        row = db.scalar(select(_Row).where(_Row.id == row_id).with_for_update())
        if row is None:
            raise NotFoundError(MISSING_ROW)
        updates, finishing = _prepare_existing_updates(
            row,
            payload,
            expected=expected,
            ordered_by=ordered_by,
            can_edit=can_edit,
            can_manage_time=can_manage_time,
            can_manage_remark=can_manage_remark,
            can_edit_order=can_edit_order,
            mark_started=mark_started,
            mark_finished=mark_finished,
            enforce_edit=False,
        )
    for key, value in updates.items():
        setattr(row, key, value)
    _sync_status(row, mark_stored=finishing)
    if row_id is None:
        db.flush()
        remember_new(db, "reference_drug", row.id)
    db.commit()
    db.refresh(row)
    return row.to_dict()


def batch_save(
    db: Session,
    items: list[dict[str, Any]],
    ordered_by: str | None = None,
    *,
    can_edit: bool = True,
    can_manage_time: bool | None = None,
    can_manage_remark: bool = True,
    can_edit_order: bool = False,
    commit: bool = True,
) -> dict[str, Any]:
    parsed_items, row_ids = parse_batch_items(
        items,
        invalid_id_message="记录 ID 不正确",
        duplicate_message="同一记录不能重复提交",
        require_id=True,
        allow_empty=False,
        empty_message="没有需要保存的记录",
        max_items=MAX_BATCH_SAVE_ITEMS,
        too_many_message=f"单次最多保存 {MAX_BATCH_SAVE_ITEMS} 条记录",
    )
    validate_batch_keys(parsed_items)
    rows_by_id = lock_rows_by_id(db, _Row, row_ids, missing_message=MISSING_ROW)
    rows = [rows_by_id[row_id] for row_id in row_ids]
    # 整批通过权限、字段、终态和旧值校验后才改 ORM 对象。
    planned: list[tuple[_Row, dict[str, Any], bool]] = []
    for row, item in zip(rows, parsed_items):
        payload = dict(item)
        expected = payload.pop("_expected", None)
        updates, finishing = _prepare_existing_updates(
            row,
            payload,
            expected=expected,
            ordered_by=ordered_by,
            can_edit=can_edit,
            can_manage_time=can_manage_time,
            can_manage_remark=can_manage_remark,
            can_edit_order=can_edit_order,
            mark_started=False,
            mark_finished=False,
            enforce_edit=True,
        )
        planned.append((row, updates, finishing))
    for item, (row, updates, _) in zip(parsed_items, planned):
        expected = item.get("_expected")
        changed = {key for key, value in updates.items() if value != getattr(row, key)}
        if not isinstance(expected, Mapping) or not changed <= expected.keys():
            raise ValueError("批量保存缺少待写字段的原值，请刷新后重试")
    for row, updates, finishing in planned:
        for key, value in updates.items():
            setattr(row, key, value)
        _sync_status(row, mark_stored=finishing)
    db.flush()
    db.scalars(select(_Row).where(_Row.id.in_(row_ids)).execution_options(populate_existing=True)).all()
    saved = [row.to_dict() for row in rows]
    if commit:
        db.commit()
    return {"items": saved}


def conclude(db: Session, row_id: int) -> dict[str, Any]:
    """结题这一行：写成已入库。不改日期，也不建下游单。"""
    row = db.scalar(select(_Row).where(_Row.id == row_id).with_for_update())
    if row is None:
        raise NotFoundError(MISSING_ROW)
    if row.status == STATUS_STORED:
        raise ValueError("这条对照药已经入库")
    row.status = STATUS_STORED
    db.commit()
    db.refresh(row)
    return row.to_dict()


def delete_row(db: Session, row_id: int) -> dict[str, int]:
    """只删这一张对照药单。不删别的表。"""
    row = db.scalar(select(_Row).where(_Row.id == row_id).with_for_update())
    if row is None:
        raise NotFoundError(MISSING_ROW)
    deleted_id = int(row.id)
    db.delete(row)
    db.commit()
    return {"id": deleted_id}


def _selected_ids(data: dict[str, Any]) -> list[int]:
    raw = data.get("ids")
    if not isinstance(raw, list) or not raw:
        raise ValueError("请先勾选要下载的行")
    ids: list[int] = []
    seen: set[int] = set()
    for item in raw:
        row_id = parse_row_id(item)
        if row_id is None or row_id in seen:
            continue
        seen.add(row_id)
        ids.append(row_id)
    if not ids:
        raise ValueError("请先勾选要下载的行")
    if len(ids) > MAX_EXPORT_ROWS:
        raise ValueError(f"一次最多下载 {MAX_EXPORT_ROWS} 行")
    return ids


def template_workbook() -> tuple[BytesIO, str]:
    output, _filename = build_list_workbook(
        sheet_title="对照药合成模板",
        filename_prefix="对照药合成模板",
        headers=list(TEMPLATE_HEADERS),
        rows=[],
    )
    return output, "对照药合成模板.xlsx"


def export_workbook(db: Session, data: dict[str, Any] | None = None) -> tuple[BytesIO, str]:
    """只导出勾选的行，列与当前列表一致。没勾选不导出。"""
    ids = _selected_ids(data or {})
    order = list_order(_Row, HEADER_COLUMNS, data or {})
    rows = db.scalars(select(_Row).where(_Row.id.in_(ids)).order_by(*order)).all()
    if not rows:
        raise ValueError("没有可下载的对照药")
    return build_list_workbook(
        sheet_title="对照药合成",
        filename_prefix="对照药合成",
        headers=list(PAGE_HEADERS),
        rows=[_export_values(row) for row in rows],
    )


def _export_values(row: _Row) -> list[Any]:
    data = row.to_dict()
    return [
        data["ref_no"],
        data["target_name"],
        data["antibody_name"],
        data["heavy_chain_name"],
        data["heavy_chain_seq"],
        data["light_chain_name"],
        data["light_chain_seq"],
        data["ordered_by"],
        data["ordered_at"],
        data["synthesis_started_at"],
        data["synthesis_ended_at"],
        data["project_level"],
        data["status"],
        data["remark"],
    ]


def _read_upload(db: Session, content: bytes) -> bytes:
    if not content:
        raise ValueError("请上传非空的 Excel 文件")
    temp_dir = Path(tempfile.mkdtemp(prefix="reference-drug-"))
    path = temp_dir / "upload.xlsx"
    try:
        path.write_bytes(content)
        decrypt_upload_file_if_available(db, path)
        return path.read_bytes()
    finally:
        shutil.rmtree(temp_dir, ignore_errors=True)


def _has_cell(row: list[Any]) -> bool:
    return any(value is not None and str(value).strip() != "" for value in row)


def _sheet_rows(content: bytes, filename: str) -> list[list[Any]]:
    if filename and not filename.lower().endswith(".xlsx"):
        raise ValueError("仅支持 .xlsx 格式的 Excel 文件")
    try:
        book = load_workbook(BytesIO(content), data_only=True, read_only=True)
    except Exception as exc:
        raise ValueError(f"Excel 读取失败：{exc}。若是加密文件，解密未成功") from None
    try:
        sheet = book.active
        if sheet is None:
            raise ValueError("上传文件缺少工作表")
        try:
            raw_rows = [list(row) for row in sheet.iter_rows(max_row=2003, max_col=25, values_only=True)]
        except Exception as exc:
            raise ValueError(f"Excel 读取失败：{exc}") from None
    finally:
        book.close()
    overflow = raw_rows[2002:]
    rows = [row for row in raw_rows[:2002] if _has_cell(row)]
    if any(_has_cell(row) for row in overflow):
        if rows:
            indexes = _header_index(rows[0])
            has_data = any(
                any(idx < len(row) and row[idx] is not None and str(row[idx]).strip() != "" for idx in indexes.values())
                for row in overflow
            )
        else:
            has_data = True
        if has_data:
            raise ValueError("单次最多导入 2000 行数据，请分批上传")
    return rows


def _header_index(header: list[Any]) -> dict[str, int]:
    labels = [str(value).strip() if value is not None else "" for value in header]
    names = [label for label in labels if label]
    if names != list(TEMPLATE_HEADERS):
        joined = "、".join(TEMPLATE_HEADERS)
        raise ValueError(f"模板列必须是：{joined}")
    return {label: index for index, label in enumerate(labels) if label}


def import_workbook(
    db: Session,
    content: bytes,
    filename: str,
    ordered_by: str | None = None,
) -> dict[str, int]:
    """按模板六列新建等待合成的记录。合成时间和项目等级留空，不访问外部系统。"""
    rows = _sheet_rows(_read_upload(db, content), filename)
    if not rows:
        raise ValueError("Excel 中没有可导入的数据行")
    indexes = _header_index(rows[0])
    parsed: list[dict[str, Any]] = []
    for offset, values in enumerate(rows[1:], start=2):
        record = {
            field: values[indexes[label]] if indexes[label] < len(values) else None
            for label, field in zip(TEMPLATE_HEADERS, TEMPLATE_FIELDS, strict=True)
        }
        if not any(str(value or "").strip() for value in record.values()):
            continue
        try:
            parsed.append({field: (
                _sequence(record[field]) if field in SEQUENCE_FIELDS else _text(field, record[field])
            ) for field in TEMPLATE_FIELDS})
        except ValueError as exc:
            raise ValueError(f"第 {offset} 行：{exc}") from exc
    if not parsed:
        raise ValueError("Excel 中没有可导入的数据行")
    if len(parsed) > MAX_IMPORT_ROWS:
        raise ValueError("单次最多导入 2000 行数据，请分批上传")
    reserved: set[str] = set()
    for item in parsed:
        row = _new_row(db, reserved, ordered_by)
        _apply(row, item)
        _sync_status(row)
        db.flush()
        remember_new(db, "reference_drug", row.id)
    db.commit()
    return {"created": len(parsed)}
