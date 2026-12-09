"""检测与合成：PCR 转染收完后建单，直接结题，或把合成质粒交到合成与验证。"""

import secrets
import string
from pathlib import Path
from typing import Any

from fastapi import UploadFile
from sqlalchemy import func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from core.config import get_settings
from core.errors import NotFoundError
from models.discovery import DiscoverySynthesisOrder
from models.molecular_cell import MolecularDetectionFile, MolecularDetectionOrder, MolecularLibraryOrder, MolecularTransfectionOrder
from modules.discovery.synthesis_progress import service as synthesis_service
from modules.discovery.synthesis_progress.constants import ORDER_KIND_NORMAL, SUPPLY_MODE_INTERNAL
from modules.molecular_cell.transfection.service import STATUS_CANCELLED, TYPE_PCR
from utils.clock import now_local
from utils.codes import is_duplicate_key
from utils.filter_values import like_contains
from utils.model_fields import clean_field, model_fields
from utils.pagination import paginate_select
from utils.uploads import contained_path, read_limited, upload_filename
from utils.workbench_queue import DEFAULT_PRIORITY, lock_queue

_O = MolecularDetectionOrder
_File = MolecularDetectionFile
_Tx = MolecularTransfectionOrder

MISSING_ROW = "检测单不存在"
MISSING_FILE = "测序文件不存在"
STATUS_OPEN = "进行中"
STATUS_CONCLUDED = "已结题"
CONCLUSION_DIRECT = "直接结题"
CONCLUSION_PLASMID = "合成质粒"
STATUS_OPTIONS = (STATUS_OPEN, STATUS_CONCLUDED)
PROGRESS_AWAIT = "待检测"
PROGRESS_OPTIONS = (PROGRESS_AWAIT, "检测中", "检测完成")
FILE_KINDS = ("abi", "fast", "table", "clc")
FILE_KIND_LABELS = {"abi": "ABI", "fast": "fast", "table": "表格", "clc": "CLC"}
FILE_KIND_SUFFIXES = {
    "abi": {".ab1", ".abi"},
    "fast": {".fastq", ".fq", ".fasta", ".fa", ".fast"},
    "table": {".xlsx", ".xls", ".csv"},
    "clc": {".clc"},
}
EDITABLE = ("species", "synthesis_subtype", "project_abbr", "source_status")
FIELDS = model_fields(_O, readonly=tuple(
    column.name for column in _O.__table__.columns if column.name not in EDITABLE
))

ORDER_ID_RANDOM_LEN = 6
ORDER_ID_MAX_ATTEMPTS = 20
ORDER_ID_ALPHABET = string.ascii_uppercase + string.digits
ORDER_PREFIX = "DET-"


def _next_order_id(db: Session) -> str:
    for _ in range(ORDER_ID_MAX_ATTEMPTS):
        suffix = "".join(secrets.choice(ORDER_ID_ALPHABET) for _ in range(ORDER_ID_RANDOM_LEN))
        candidate = f"{ORDER_PREFIX}{now_local().strftime('%y%m%d')}-{suffix}"
        if not db.scalar(select(_O.id).where(_O.detection_order_id == candidate)):
            return candidate
    raise ValueError("无法分配检测单号")


def _plate_numbers(rows: Any) -> list[str]:
    """板号按行里的 plate_no 去重后保持原顺序。"""
    if not isinstance(rows, list):
        return []
    seen: list[str] = []
    for item in rows:
        if not isinstance(item, dict):
            continue
        text = str(item.get("plate_no") or "").strip()
        if text and text not in seen:
            seen.append(text)
    return seen


def _plate_row_count(rows: Any) -> int:
    if not isinstance(rows, list):
        return 0
    return sum(
        1
        for item in rows
        if isinstance(item, dict) and str(item.get("plate_no") or "").strip()
    )


def _uploads_root() -> Path:
    return Path(get_settings().repository_root) / "uploads"


def _full_path(storage_path: str) -> Path:
    return contained_path(_uploads_root(), storage_path)


def load_order(db: Session, row_id: int, *, lock: bool = False) -> _O:
    stmt = select(_O).where(_O.id == row_id)
    row = db.scalar(stmt.with_for_update() if lock else stmt)
    if row is None:
        raise NotFoundError(MISSING_ROW)
    return row


def _clean_progress(value: Any) -> str:
    text = str(value or "").strip()
    if text not in PROGRESS_OPTIONS:
        raise ValueError("进度只允许待检测、检测中、检测完成")
    return text


def _files_by_order(db: Session, order_ids: list[int]) -> dict[int, list[dict[str, Any]]]:
    if not order_ids:
        return {}
    grouped: dict[int, list[dict[str, Any]]] = {order_id: [] for order_id in order_ids}
    rows = db.scalars(select(_File).where(_File.order_id.in_(order_ids)).order_by(_File.id)).all()
    for item in rows:
        grouped.setdefault(item.order_id, []).append(item.to_dict())
    return grouped


def _source_pcr_rows(db: Session, rows: list[_O]) -> dict[int, list[Any]]:
    """来源 PCR 的板号行。只读附在返回值上，不写入检测单。"""
    source_ids = [row.source_transfection_id for row in rows if row.source_transfection_id]
    if not source_ids:
        return {}
    found = db.execute(select(_Tx.id, _Tx.pcr_rows).where(_Tx.id.in_(source_ids))).all()
    return {
        source_id: payload if isinstance(payload, list) else []
        for source_id, payload in found
    }


def serialize_rows(db: Session, rows: list[_O]) -> list[dict[str, Any]]:
    files = _files_by_order(db, [row.id for row in rows])
    plates = _source_pcr_rows(db, rows)
    return [
        {
            **row.to_dict(),
            "files": files.get(row.id, []),
            "pcr_rows": plates.get(row.source_transfection_id, []),
        }
        for row in rows
    ]


def ensure_for_transfection(db: Session, row: _Tx, created_by: str | None = None) -> _O | None:
    """PCR 有完成日期且未取消时建一张检测单。已有则原样返回，不覆盖手填，也不改转染单。"""
    if row.transfection_type != TYPE_PCR or not row.finished_on or row.status == STATUS_CANCELLED:
        return None
    existing = db.scalar(select(_O).where(_O.source_transfection_id == row.id))
    if existing is not None:
        return existing
    discovery_id = None
    if row.source_library_order_id:
        discovery_id = db.scalar(
            select(MolecularLibraryOrder.source_discovery_id).where(
                MolecularLibraryOrder.library_order_id == row.source_library_order_id
            )
        )
    created = _O(
        detection_order_id=_next_order_id(db),
        source_transfection_id=row.id,
        source_transfection_order_id=row.transfection_order_id,
        project_code=row.project_code,
        target_name=row.target_name,
        target_codes=list(row.target_codes or []),
        transfection_type=TYPE_PCR,
        instrument_on=row.instrument_on,
        source_status=PROGRESS_AWAIT,
        pm=row.pm,
        mouse_strain=row.mouse_strain,
        plate_nos=_plate_numbers(row.pcr_rows),
        source_discovery_id=discovery_id or None,
        status=STATUS_OPEN,
        created_by=(created_by or "").strip() or None,
    )
    try:
        with db.begin_nested():
            db.add(created)
            db.flush()
    except IntegrityError as exc:
        if not is_duplicate_key(exc):
            raise
        existing = db.scalar(select(_O).where(_O.source_transfection_id == row.id))
        if existing is None:
            raise
        return existing
    return created


def _filters(data: dict[str, Any]) -> list[Any]:
    filters = []
    keyword = str(data.get("keyword") or "").strip()
    if keyword:
        filters.append(or_(
            like_contains(_O.detection_order_id, keyword),
            like_contains(_O.project_code, keyword),
            like_contains(_O.target_name, keyword),
            like_contains(_O.pm, keyword),
            like_contains(_O.source_discovery_id, keyword),
            like_contains(_O.source_transfection_order_id, keyword),
        ))
    status = str(data.get("status") or "").strip()
    if status:
        if status not in STATUS_OPTIONS:
            raise ValueError("结题状态不正确")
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
        serialize_rows=lambda rows: serialize_rows(db, rows),
        clamp_page=True,
        stats=_stats(db, payload),
    )


def save(db: Session, data: dict[str, Any]) -> dict[str, Any]:
    row = load_order(db, int(data["id"]), lock=True)
    for key in EDITABLE:
        if key not in data:
            continue
        if key == "source_status":
            row.source_status = _clean_progress(data.get(key))
            continue
        setattr(row, key, clean_field(FIELDS[key], data.get(key)))
    db.commit()
    db.refresh(row)
    return serialize_rows(db, [row])[0]


def conclude(db: Session, row_id: int) -> dict[str, Any]:
    """直接结题：只把检测单标成已结题，不建下游单。"""
    row = load_order(db, row_id, lock=True)
    if row.status == STATUS_CONCLUDED:
        raise ValueError("这张检测单已经结题")
    row.status = STATUS_CONCLUDED
    row.conclusion = CONCLUSION_DIRECT
    db.commit()
    db.refresh(row)
    return serialize_rows(db, [row])[0]


def _synthetic_count(row: _Tx) -> int:
    if row.synthetic_count is not None:
        return int(row.synthetic_count)
    count = _plate_row_count(row.pcr_rows)
    return count or 1


def handoff_plasmid(db: Session, row_id: int, created_by: str | None = None) -> dict[str, Any]:
    """合成质粒：在合成与验证新建一张工单。订单号用检测单号，不改转染单。"""
    lock_queue(db, DiscoverySynthesisOrder)
    row = load_order(db, row_id, lock=True)
    if row.status == STATUS_CONCLUDED or row.synthesis_order_id:
        raise ValueError("这张检测单已经结题")
    source = db.get(_Tx, row.source_transfection_id)
    if source is None:
        raise ValueError("找不到对应的 PCR 转染单")
    supply_mode = str(source.supply_mode or "").strip() or SUPPLY_MODE_INTERNAL
    saved = synthesis_service.save(
        db,
        {
            "order_kind": ORDER_KIND_NORMAL,
            "supply_mode": supply_mode,
            "project_code": source.project_code,
            "study_type": source.study_type,
            "pm": source.pm,
            "target_name": source.target_name,
            "target_codes": list(source.target_codes or []),
            "target_type": source.target_type,
            "mouse_strain": source.mouse_strain,
            "synthesis_code": source.synthesis_code,
            "batch_label": source.batch_label,
            "priority": source.priority or DEFAULT_PRIORITY,
            "synthetic_count": _synthetic_count(source),
            "order_no": row.detection_order_id,
        },
        created_by,
        commit=False,
        lock_queue=False,
        require_fields=False,
    )
    synthesis = db.get(DiscoverySynthesisOrder, saved["id"])
    if synthesis is None:
        raise ValueError("合成与验证工单没有建成")
    synthesis.synthetic_date = None
    synthesis.arrival_date = None
    row.status = STATUS_CONCLUDED
    row.conclusion = CONCLUSION_PLASMID
    row.synthesis_order_id = synthesis.synthesis_order_id
    db.commit()
    db.refresh(row)
    return {
        "synthesis_order_id": synthesis.synthesis_order_id,
        "order": serialize_rows(db, [row])[0],
    }


def _check_kind(file_kind: str, filename: str) -> str:
    kind = str(file_kind or "").strip().lower()
    if kind not in FILE_KIND_SUFFIXES:
        raise ValueError("文件类型只允许 ABI、fast、表格、CLC")
    suffix = Path(filename).suffix.lower()
    allowed = FILE_KIND_SUFFIXES[kind]
    if suffix not in allowed:
        names = "、".join(sorted(allowed))
        raise ValueError(f"{FILE_KIND_LABELS[kind]} 只接受 {names}")
    return kind


def add_file(
    db: Session,
    order_id: int,
    file_kind: str,
    filename: str,
    content: bytes,
    uploaded_by: str | None = None,
    mime_type: str | None = None,
) -> dict[str, Any]:
    name = upload_filename(filename)
    kind = _check_kind(file_kind, name)
    if not content:
        raise ValueError(f"{name}：文件内容为空")
    row = load_order(db, order_id, lock=True)
    relative = f"detection_synthesis/{row.detection_order_id}/{secrets.token_hex(8)}{Path(name).suffix.lower()}"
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
    path.parent.mkdir(parents=True, exist_ok=True)
    try:
        path.write_bytes(content)
        db.commit()
    except Exception:
        path.unlink(missing_ok=True)
        raise
    db.refresh(row)
    return serialize_rows(db, [row])[0]


def upload_file(db: Session, order_id: int, file_kind: str, upload: UploadFile, uploaded_by: str | None = None) -> dict[str, Any]:
    name = upload_filename(upload.filename)
    content = read_limited(upload, label=name)
    return add_file(db, order_id, file_kind, name, content, uploaded_by=uploaded_by, mime_type=upload.content_type)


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


def file_download(db: Session, file_id: int) -> tuple[Path, str]:
    record = db.get(_File, file_id)
    if record is None:
        raise NotFoundError(MISSING_FILE)
    return _full_path(record.storage_path), record.original_name
