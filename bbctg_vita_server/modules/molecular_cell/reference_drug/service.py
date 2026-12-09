"""对照药合成：新下单是等待合成。模板只收六列，不对接外部系统。"""

import re
import secrets
import shutil
import string
import tempfile
from datetime import datetime
from io import BytesIO
from pathlib import Path
from typing import Any

from openpyxl import load_workbook
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from core.errors import NotFoundError
from integrations.drm_service import decrypt_upload_file_if_available
from models.molecular_cell import MolecularReferenceDrug
from utils.clock import now_local
from utils.excel import build_list_workbook
from utils.filter_values import clean_field_text, like_contains
from utils.normalize import parse_row_id

_Row = MolecularReferenceDrug

STATUS_WAITING = "等待合成"
STATUS_RUNNING = "合成中"
STATUS_STORED = "已入库"
MISSING_ROW = "对照药记录不存在"
REF_PREFIX = "REF-"
REF_RANDOM_LEN = 6
REF_ALPHABET = string.ascii_uppercase + string.digits
REF_ATTEMPTS = 20
MAX_IMPORT_ROWS = 1000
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
    "project_level": 64,
    "remark": 1000,
}
TEXT_LABELS = {
    "target_name": "靶点",
    "antibody_name": "抗体名称",
    "heavy_chain_name": "重链名称",
    "light_chain_name": "轻链名称",
    "project_level": "项目等级",
    "remark": "备注",
}
SEQUENCE_FIELDS = {"heavy_chain_seq", "light_chain_seq"}
DATETIME_FIELDS = {"synthesis_started_at", "synthesis_ended_at"}
BREAK_FIELDS = frozenset({"remark"})
EDITABLE = (
    "target_name",
    "antibody_name",
    "heavy_chain_name",
    "heavy_chain_seq",
    "light_chain_name",
    "light_chain_seq",
    "synthesis_started_at",
    "synthesis_ended_at",
    "project_level",
    "remark",
)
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


def _prepared(key: str, value: Any) -> Any:
    if key in SEQUENCE_FIELDS:
        return _sequence(value)
    if key in DATETIME_FIELDS:
        label = "合成开始时间" if key == "synthesis_started_at" else "合成结束时间"
        return _datetime(value, label)
    return _text(key, value, keep_breaks=key in BREAK_FIELDS)


def _apply(row: _Row, payload: dict[str, Any]) -> None:
    """先校验再写入。任一字段超限或格式不对，这一次提交的字段都不改原值。"""
    updates = {
        key: _prepared(key, payload.get(key))
        for key in EDITABLE
        if key in payload
    }
    for key, value in updates.items():
        setattr(row, key, value)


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


def _sync_status(row: _Row) -> None:
    """未入库时按合成开始时间算出状态。已入库后再改日期不倒退。"""
    if row.status == STATUS_STORED:
        return
    row.status = STATUS_RUNNING if row.synthesis_started_at else STATUS_WAITING


def _filters(data: dict[str, Any]) -> list:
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
    return filters


def get_list(db: Session, data: dict[str, Any]) -> dict[str, Any]:
    from utils.pagination import paginate_select

    payload = data or {}
    filters = _filters(payload)
    return paginate_select(
        db,
        select(_Row).where(*filters),
        select(func.count()).select_from(_Row).where(*filters),
        payload,
        order_by=(_Row.id.desc(),),
        clamp_page=True,
    )


def save(db: Session, data: dict[str, Any], ordered_by: str | None = None) -> dict[str, Any]:
    """新建是等待合成。内部编号、下单人、下单时间和状态不接受客户端改写。"""
    payload = dict(data or {})
    row_id = parse_row_id(payload.get("id"))
    if payload.get("id") not in (None, "") and row_id is None:
        raise ValueError("记录 ID 不正确")
    if row_id is None:
        row = _new_row(db, set(), ordered_by)
    else:
        row = db.scalar(select(_Row).where(_Row.id == row_id).with_for_update())
        if row is None:
            raise NotFoundError(MISSING_ROW)
    _apply(row, payload)
    _sync_status(row)
    db.commit()
    db.refresh(row)
    return row.to_dict()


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
    if len(ids) > MAX_IMPORT_ROWS:
        raise ValueError(f"一次最多下载 {MAX_IMPORT_ROWS} 行")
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
    rows = db.scalars(select(_Row).where(_Row.id.in_(ids)).order_by(_Row.id.desc())).all()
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


def _sheet_rows(content: bytes, filename: str) -> list[list[Any]]:
    if filename and not filename.lower().endswith(".xlsx"):
        raise ValueError("仅支持 .xlsx 格式的 Excel 文件")
    try:
        book = load_workbook(BytesIO(content), data_only=True, read_only=True)
    except Exception as exc:
        raise ValueError(f"Excel 读取失败：{exc}。若是加密文件，解密未成功") from None
    try:
        sheet = book.active
        raw_rows = [list(row) for row in sheet.iter_rows(values_only=True)]
    finally:
        book.close()
    return [row for row in raw_rows if any(value is not None and str(value).strip() != "" for value in row)]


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
        raise ValueError(f"一次最多导入 {MAX_IMPORT_ROWS} 行")
    reserved: set[str] = set()
    for item in parsed:
        row = _new_row(db, reserved, ordered_by)
        _apply(row, item)
        _sync_status(row)
    db.commit()
    return {"created": len(parsed)}
