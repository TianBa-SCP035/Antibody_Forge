"""检测与合成：PCR 转染或噬菌体交接后建单。检测单和检测与合成共用这一张。

发现工作台打开的检测单只改待检测、检测中、检测完成；结题、交接不建合成单。
检测与合成列表上的交接才在合成与验证新建常规合成。删除只删本单和子表，不改转染单。
"""

import io
import json
import re
import secrets
import string
import zipfile
import zlib
from datetime import date, datetime
from pathlib import Path, PurePosixPath
from shutil import copyfileobj
from typing import Any, BinaryIO

from fastapi import UploadFile
from sqlalchemy import and_, case, func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from core.config import get_settings
from core.errors import ConflictError, ForbiddenError, NotFoundError
from modules.molecular_cell.detection_synthesis.shared_mirror import (
    _zip_layout,
    decode_zip_filename,
    try_remove_order_from_shared,
    try_sync_order_to_shared,
)
from modules.molecular_cell.menu_unread.service import remember_new
from modules.molecular_cell.module_manage import reject_remark_change
from models.discovery import DiscoverySynthesisOrder, DiscoveryWorkbench
from models.molecular_cell import (
    MolecularDetectionControl,
    MolecularDetectionElisa,
    MolecularDetectionFacsFile,
    MolecularDetectionFile,
    MolecularDetectionOrder,
    MolecularDetectionTarget,
    MolecularLibraryOrder,
    MolecularTransfectionOrder,
)
from modules.discovery.synthesis_progress import service as synthesis_service
from modules.discovery.synthesis_progress.constants import ORDER_KIND_NORMAL, SUPPLY_MODE_INTERNAL
from modules.discovery.workbench.constants import PLAN_STATUS_OPTIONS, PLAN_STATUS_PLANNING
from modules.molecular_cell.transfection.service import STATUS_CANCELLED, TYPE_PCR
from utils.batch_save import check_expected, lock_rows_by_id, parse_batch_items
from utils.clock import now_local, today_local
from utils.codes import is_duplicate_key
from utils.filter_values import like_contains
from utils.header_filters import (
    HeaderColumn,
    header_column_values,
    header_columns,
    header_filter_clauses,
    header_sort_clauses,
    json_array_column,
    without_header_fields,
)
from utils.model_fields import clean_field, model_fields
from utils.normalize import normalize_plate_nos, normalize_positive_int, normalize_target_codes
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
STATUS_CLOSED = "结题"
STATUS_HANDED = "已合成"
CONCLUSION_DIRECT = "直接结题"
CONCLUSION_PLASMID = "合成质粒"
CONCLUSION_SCREEN = "检测完成"
STATUS_OPTIONS = (STATUS_OPEN, STATUS_CLOSED, STATUS_HANDED, STATUS_CONCLUDED)
_CLOSED_STATUSES = frozenset({STATUS_CLOSED, STATUS_CONCLUDED})
STATUS_ONLY_MESSAGE = "这个权限只能改状态"
PROGRESS_AWAIT = "待检测"
PROGRESS_TESTING = "检测中"
PROGRESS_READY = "可合成"
DISPLAY_CLOSED = "结题"
DISPLAY_FINISHED = "检测完成"
DISPLAY_SENDING = "送测中"
DISPLAY_SYNTHESIZED = "已合成"
DISPLAY_DONE = "已完成"
# 检测单手选这三档。已送测、可合成还可能留在旧的 source_status 里，不再写入。
MANUAL_PROGRESS = (PROGRESS_AWAIT, PROGRESS_TESTING, DISPLAY_FINISHED)
DISPLAY_OPTIONS = (
    PROGRESS_AWAIT, PROGRESS_TESTING, DISPLAY_CLOSED, DISPLAY_FINISHED,
    DISPLAY_SENDING, PROGRESS_READY, DISPLAY_SYNTHESIZED, DISPLAY_DONE,
)
# 同步时清掉工作台上这三项。列表保存只同步待检测、检测中；整屏交接、结题成功后再写检测完成、结题。
_SYNC_REPLACED = frozenset({PROGRESS_AWAIT, PROGRESS_TESTING, DISPLAY_FINISHED})
_SCREEN_PROGRESS = frozenset({PROGRESS_AWAIT, PROGRESS_TESTING})
_WORKBENCH_CLOSE_PROGRESS = frozenset({DISPLAY_FINISHED, STATUS_CLOSED})
# 检测单产物与进度走 status_edit（实际持码，不靠总管理或超管全码兜底）；列表结题/交接走 handoff 或管理人；列表删除走管理人。
STATUS_OPERATOR_PERMISSION = "molecular.detection_synthesis.status_edit"
HANDOFF_OPERATOR_PERMISSION = "molecular.detection_synthesis.handoff"
SCREEN_DENIED = "没有权限操作检测单产物与结果"
LIST_HANDOFF_DENIED = "没有权限结题或交接"
LIST_DELETE_DENIED = "没有权限删除"
PROGRESS_DENIED = "没有权限修改待检测、检测中、检测完成进度"
PROGRESS_LOCKED = "这张检测单已经结题或交接，不能再改进度"
FILE_KIND_SUFFIXES = {
    "abi": {".ab1", ".abi"},
    "fast": {".fastq", ".fq", ".fasta", ".fa", ".fast"},
    "table": {".xlsx", ".xls", ".csv"},
    "clc": {".clc"},
}
ARCHIVE_KIND = "zip"
ARCHIVE_SUFFIX = ".zip"
OTHER_KIND = "other"
RESULT_XLSX_KIND = "result_xlsx"
MAX_ARCHIVE_ENTRIES = 6000
MAX_ARCHIVE_FILES = 3000
PRODUCT_ARCHIVE_ENTRIES = 2000
PRODUCT_ARCHIVE_FILES = 500
SEQUENCING_UPLOAD_MAX_BYTES = 500 * 1024 * 1024
_ARCHIVE_CHUNK = 1024 * 1024
_ALLOWED_COMPRESS = {zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED}
_JUNK_NAMES = {".DS_Store", "Thumbs.db"}
EDITABLE = (
    "species",
    "synthesis_subtype",
    "project_abbr",
    "test_sent_on",
    "synthesis_on",
    "remark",
    "sequence_analyst",
    "source_status",
)
DATE_FIELDS = ("test_sent_on", "synthesis_on")
MAX_BATCH_SAVE_ITEMS = 500
_EXACT_DAY = re.compile(r"\d{4}-\d{2}-\d{2}")
FIELDS = model_fields(_O, readonly=tuple(
    column.name for column in _O.__table__.columns if column.name not in EDITABLE
))
PHAGE_SOURCE_FIELDS = {
    "source_transfection_order_id", "project_code", "target_name", "transfection_type",
    "instrument_on", "pm", "mouse_strain", "source_discovery_id",
}
PHAGE_FIELDS = {key: field for key, field in model_fields(_O).items() if key in PHAGE_SOURCE_FIELDS}
_LEGACY_PRODUCT_FILES = {
    "DET-261210-AT3AUY": frozenset({
        "IFNA-H-对照板.xlsx",
        "IFNA-H-BC-6.xlsx",
        "IFNA-H-BC-7.xlsx",
    }),
}


def _display_status_expr():
    """列表这一列的显示词。后面的条件盖过前面的，不读、不写库里的新词。"""
    legacy_names = list(_LEGACY_PRODUCT_FILES["DET-261210-AT3AUY"])
    legacy_product = and_(
        _O.detection_order_id == "DET-261210-AT3AUY",
        _File.original_name.in_(legacy_names),
    )
    seq_after = (
        select(_File.id)
        .where(
            _File.order_id == _O.id,
            _File.created_at.is_not(None),
            func.date(_File.created_at) >= _O.test_sent_on,
            ~_File.storage_path.like("%/product/%"),
            ~legacy_product,
        )
        .correlate(_O)
        .exists()
    )
    handed = or_(
        _O.status == STATUS_HANDED,
        and_(_O.synthesis_order_id.is_not(None), _O.synthesis_order_id != ""),
    )
    finished = or_(
        _O.source_status == DISPLAY_FINISHED,
        _O.conclusion == CONCLUSION_SCREEN,
    )
    return case(
        (handed, DISPLAY_DONE),
        (_O.synthesis_on.is_not(None), DISPLAY_SYNTHESIZED),
        (and_(_O.test_sent_on.is_not(None), seq_after), PROGRESS_READY),
        (_O.test_sent_on.is_not(None), DISPLAY_SENDING),
        (_O.status.in_(tuple(_CLOSED_STATUSES)), DISPLAY_CLOSED),
        (finished, DISPLAY_FINISHED),
        (_O.source_status == PROGRESS_READY, PROGRESS_READY),
        (_O.source_status == "已送测", DISPLAY_SENDING),
        (_O.source_status == PROGRESS_TESTING, PROGRESS_TESTING),
        else_=PROGRESS_AWAIT,
    )


HEADER_COLUMNS = header_columns(
    FIELDS,
    detection_order_id=HeaderColumn(_O.detection_order_id),
    project_code=HeaderColumn(_O.project_code),
    target_name=HeaderColumn(_O.target_name),
    source_status=HeaderColumn(_display_status_expr(), order=DISPLAY_OPTIONS),
    status=HeaderColumn(_O.status, order=STATUS_OPTIONS),
    pm=HeaderColumn(_O.pm),
    mouse_strain=HeaderColumn(_O.mouse_strain),
    plate_nos=json_array_column(_O.plate_nos),
    source_discovery_id=HeaderColumn(_O.source_discovery_id),
)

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


_PLATE_SKIP = frozenset({"", "/", "板号从1开始"})
_PLATE_DATE = re.compile(r"^[0-9]+-")


def _stored_plates(value: Any) -> list[str]:
    if isinstance(value, str):
        try:
            value = json.loads(value)
        except ValueError:
            return []
    if not isinstance(value, list):
        return []
    return [str(item).strip() for item in value if str(item or "").strip()]


def plate_match_keys(value: Any) -> set[str]:
    """一块板的对照键：原文，以及去掉开头日期后的那一段。大小写折叠，不拆逗号，不做子串。"""
    text = str(value or "").strip()
    if not text or text in _PLATE_SKIP or len(text) > 200:
        return set()
    keys = {text.casefold()}
    stripped = _PLATE_DATE.sub("", text, count=1).strip()
    if stripped and stripped not in _PLATE_SKIP and stripped != text:
        keys.add(stripped.casefold())
    return keys


def _plate_hit(row: _O) -> dict[str, Any]:
    return {
        "id": row.id,
        "detection_order_id": row.detection_order_id,
        "target_name": row.target_name or "",
        "project_code": row.project_code or "",
        "plate_nos": _stored_plates(row.plate_nos),
        "source_discovery_id": row.source_discovery_id or "",
    }


def orders_for_plates(
    db: Session,
    plates: list[Any],
    discovery_id: str | None = None,
) -> list[dict[str, Any]]:
    """按一块或多块板精确对上检测单。传入发现安排号时，再精确对上来源发现 ID 相同的单。

    同一张单只回一次，不回整份列表。来源发现 ID 为空的不按安排号挂上。不拆逗号。
    没有发现安排号时仍只按板号。
    """
    wanted: set[str] = set()
    for plate in plates:
        wanted |= plate_match_keys(plate)
    discovery = str(discovery_id or "").strip()
    if len(discovery) > 32:
        discovery = ""
    if not wanted and not discovery:
        return []
    rows = db.scalars(select(_O).order_by(_O.id)).all()
    found: list[dict[str, Any]] = []
    for row in rows:
        held: set[str] = set()
        for item in _stored_plates(row.plate_nos):
            held |= plate_match_keys(item)
        same_discovery = bool(discovery) and str(row.source_discovery_id or "").strip() == discovery
        if (held & wanted) or same_discovery:
            found.append(_plate_hit(row))
    return found


def orders_for_plate(db: Session, plate: Any) -> list[dict[str, Any]]:
    """按一块板精确对上检测单。"""
    return orders_for_plates(db, [plate])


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


def _holds(context: Any, *codes: str, include_total_admin: bool = True) -> bool:
    holds = getattr(context, "holds", None)
    if callable(holds):
        return bool(holds(*codes, include_total_admin=include_total_admin))
    if getattr(context, "is_superuser", False):
        return False
    perms = set(getattr(context, "permissions", ()) or ())
    if not perms.isdisjoint(codes):
        return True
    return bool(include_total_admin and "molecular.total_admin" in perms)


def is_screen_operator(context: Any) -> bool:
    return _holds(context, STATUS_OPERATOR_PERMISSION, include_total_admin=False)


def is_list_handoff_operator(context: Any) -> bool:
    return _holds(context, HANDOFF_OPERATOR_PERMISSION, "molecular.detection_synthesis.manage", include_total_admin=True)


def is_list_delete_operator(context: Any) -> bool:
    return _holds(context, "molecular.detection_synthesis.manage", include_total_admin=True)


def require_screen_operator(context: Any) -> None:
    if not is_screen_operator(context):
        raise ForbiddenError(SCREEN_DENIED)


def require_list_handoff_operator(context: Any) -> None:
    if not is_list_handoff_operator(context):
        raise ForbiddenError(LIST_HANDOFF_DENIED)


def require_list_delete_operator(context: Any) -> None:
    if not is_list_delete_operator(context):
        raise ForbiddenError(LIST_DELETE_DENIED)


def require_progress_operator(context: Any) -> None:
    if not is_screen_operator(context):
        raise ForbiddenError(PROGRESS_DENIED)


def file_is_product_upload(db: Session, file_id: int) -> bool:
    record = db.get(_File, file_id)
    if record is None:
        raise NotFoundError(MISSING_FILE)
    if record.file_kind == RESULT_XLSX_KIND:
        return False
    order = load_order(db, record.order_id)
    return is_product_upload(order.detection_order_id, record.storage_path, record.original_name)


def _handed_to_synthesis(row: _O) -> bool:
    return str(row.status or "").strip() == STATUS_HANDED or bool(str(row.synthesis_order_id or "").strip())


def _screen_handed(row: _O) -> bool:
    return str(row.conclusion or "").strip() == CONCLUSION_SCREEN or _handed_to_synthesis(row)


def _clean_progress(value: Any) -> str:
    text = str(value or "").strip()
    if text not in MANUAL_PROGRESS:
        raise ValueError("进度只允许待检测、检测中、检测完成")
    return text


def _sync_discovery_screen_progress(db: Session, discovery_id: Any, progress: str) -> None:
    """把发现安排里的待检测、检测中、检测完成换成当前这一项。对不上就不改，不报错。

    列表保存只同步待检测、检测中。整屏交接成功后同步检测完成，整屏结题成功后同步结题。
    送测中、可合成不写。其它已选状态按 PLAN_STATUS_OPTIONS 留下。不走交接那套
    「带了待测序或终态就整段不动」。
    """
    if progress not in _SCREEN_PROGRESS and progress not in _WORKBENCH_CLOSE_PROGRESS:
        return
    text = str(discovery_id or "").strip()
    if not text:
        return
    row = db.scalar(
        select(DiscoveryWorkbench)
        .where(DiscoveryWorkbench.discovery_id == text)
        .with_for_update()
    )
    if row is None:
        return
    tokens = [part.strip() for part in str(row.status or "").split(",") if part.strip()]
    chosen = {token for token in tokens if token not in _SYNC_REPLACED}
    chosen.add(progress)
    ordered = [option for option in PLAN_STATUS_OPTIONS if option in chosen]
    row.status = ",".join(ordered) or PLAN_STATUS_PLANNING


def _calendar_day(value: Any) -> date | None:
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    text = str(value or "").strip()
    if len(text) < 10:
        return None
    try:
        return date.fromisoformat(text[:10])
    except ValueError:
        return None


def _seq_file_after_send(order_no: str | None, sent_on: Any, file_row: dict[str, Any]) -> bool:
    """侧栏测序文件，并且上传日不早于送测日期。产物目录、热图和对照板不算。"""
    sent = _calendar_day(sent_on)
    if sent is None:
        return False
    if is_product_upload(order_no, file_row.get("storage_path"), file_row.get("original_name")):
        return False
    uploaded = _calendar_day(file_row.get("created_at"))
    return uploaded is not None and uploaded >= sent


def order_display_status(row: _O, files: list[dict[str, Any]]) -> str:
    """检测与合成这一列的显示词。后面的条件盖过前面的。不改 source_status，也不改结题状态。"""
    if _handed_to_synthesis(row):
        return DISPLAY_DONE
    progress = str(row.source_status or "").strip()
    shown = PROGRESS_TESTING if progress == PROGRESS_TESTING else PROGRESS_AWAIT
    if progress == "已送测":
        shown = DISPLAY_SENDING
    elif progress == PROGRESS_READY:
        shown = PROGRESS_READY
    if progress == DISPLAY_FINISHED or str(row.conclusion or "").strip() == CONCLUSION_SCREEN:
        shown = DISPLAY_FINISHED
    status = str(row.status or "").strip()
    if status in _CLOSED_STATUSES:
        shown = DISPLAY_CLOSED
    if row.test_sent_on:
        seq_after = any(
            _seq_file_after_send(row.detection_order_id, row.test_sent_on, item) for item in files
        )
        shown = PROGRESS_READY if seq_after else DISPLAY_SENDING
    if row.synthesis_on:
        shown = DISPLAY_SYNTHESIZED
    return shown


def _progress_locked(row: _O) -> bool:
    status = str(row.status or "").strip()
    return status in _CLOSED_STATUSES or _screen_handed(row)


def order_screen_status(row: _O, files: list[dict[str, Any]] | None = None) -> str:
    """发现工作台打开的检测单只显示待检测、检测中、检测完成。跟手选进度，不跟列表上的送测词。"""
    if _progress_locked(row):
        return DISPLAY_FINISHED
    progress = str(row.source_status or "").strip()
    if progress in (PROGRESS_TESTING, DISPLAY_FINISHED):
        return progress
    if progress in {"已送测", PROGRESS_READY, DISPLAY_SYNTHESIZED, DISPLAY_DONE}:
        return DISPLAY_FINISHED
    return PROGRESS_AWAIT


def _exact_day(value: Any, label: str) -> date | None:
    """只收 YYYY-MM-DD。空着存 NULL，斜杠、缺零和带时间的写法都拒绝。"""
    if value is None:
        return None
    if isinstance(value, datetime):
        raise ValueError(f"{label}格式不正确，应为 YYYY-MM-DD：{value}")
    if isinstance(value, date):
        return value
    text = str(value).strip()
    if not text:
        return None
    if _EXACT_DAY.fullmatch(text) is None:
        raise ValueError(f"{label}格式不正确，应为 YYYY-MM-DD：{text}")
    try:
        return date.fromisoformat(text)
    except ValueError as exc:
        raise ValueError(f"{label}格式不正确，应为 YYYY-MM-DD：{text}") from exc


def is_product_upload(order_no: str | None, storage_path: str | None, original_name: str | None) -> bool:
    """产物实验详情传的文件。新的放在 product 目录；这一单已经传进测序目录的三张表也算。"""
    path = str(storage_path or "").replace("\\", "/")
    if "/product/" in path:
        return True
    names = _LEGACY_PRODUCT_FILES.get(str(order_no or ""))
    return bool(names and original_name in names)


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


def _source_handoff_hints(db: Session, rows: list[_O]) -> dict[int, tuple[Any, Any, Any]]:
    """转染单上已有的送测转码、工单批次、合成个数。只给交接弹窗带出，不写入检测单。"""
    source_ids = [row.source_transfection_id for row in rows if row.source_transfection_id]
    if not source_ids:
        return {}
    found = db.execute(
        select(_Tx.id, _Tx.synthesis_code, _Tx.batch_label, _Tx.synthetic_count).where(_Tx.id.in_(source_ids))
    ).all()
    return {source_id: (code, batch, count) for source_id, code, batch, count in found}


def serialize_rows(db: Session, rows: list[_O]) -> list[dict[str, Any]]:
    files = _files_by_order(db, [row.id for row in rows])
    plates = _source_pcr_rows(db, rows)
    hints = _source_handoff_hints(db, rows)
    payload = []
    for row in rows:
        code, batch, count = hints.get(row.source_transfection_id, (None, None, None))
        order_files = files.get(row.id, [])
        for item in order_files:
            item["product_upload"] = is_product_upload(
                row.detection_order_id, item.get("storage_path"), item.get("original_name"),
            )
        result_file = next((item for item in order_files if item.get("file_kind") == RESULT_XLSX_KIND), None)
        payload.append({
            **row.to_dict(),
            "display_status": order_display_status(row, order_files),
            "screen_status": order_screen_status(row, order_files),
            "files": order_files,
            "result_excel": (result_file or {}).get("original_name") or "",
            "result_excel_id": (result_file or {}).get("id"),
            "pcr_rows": plates.get(row.source_transfection_id, []),
            "source_synthesis_code": code,
            "source_batch_label": batch,
            "source_synthetic_count": count,
        })
    return payload


def ensure_for_transfection(db: Session, row: _Tx, created_by: str | None = None) -> _O | None:
    """PCR 有完成日期且未取消时建一张检测单。已有则原样返回，不覆盖手填，也不改转染单。

    只由 PCR 的交接调用。保存和批量保存不再调用。
    """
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
            remember_new(db, "detection_synthesis", created.id)
            _sync_discovery_screen_progress(db, created.source_discovery_id, PROGRESS_AWAIT)
    except IntegrityError as exc:
        if not is_duplicate_key(exc):
            raise
        existing = db.scalar(select(_O).where(_O.source_transfection_id == row.id))
        if existing is None:
            raise
        return existing
    return created


def create_from_phage(
    db: Session, phage_id: int, data: dict[str, str], files: list[tuple[Path, str]], created_by: str,
) -> dict:
    """由锁定的噬菌体记录独立建单，测序文件只复制原件，不借用转染单或共享路径。"""
    existing = db.scalar(select(_O.detection_order_id).where(_O.source_phage_id == phage_id).with_for_update())
    if existing:
        raise ConflictError(f"本条记录已交接至检测单 {existing}")
    if data.keys() - PHAGE_SOURCE_FIELDS - set(EDITABLE) - {"target_codes", "plate_nos"}:
        raise ValueError("检测单包含无效字段")
    values = {key: clean_field(field, data.get(key)) for key, field in PHAGE_FIELDS.items()}
    if not values["project_code"] or not values["target_name"]:
        raise ValueError("请填写项目编号和靶点")
    if values["source_discovery_id"]:
        matched = db.scalar(select(DiscoveryWorkbench.id).where(
            DiscoveryWorkbench.discovery_id == values["source_discovery_id"],
            DiscoveryWorkbench.project_code == values["project_code"],
        ))
        if not matched:
            raise ValueError("来源发现 ID 与项目编号不匹配，请核对或留空")
    # 未填转染类型时不套用 PCR 工单默认值。
    values["transfection_type"] = values["transfection_type"] or ""
    row = _O(
        **values, source_phage_id=phage_id, detection_order_id=_next_order_id(db),
        target_codes=normalize_target_codes(data.get("target_codes", "").replace("\n", ",")),
        plate_nos=normalize_plate_nos(data.get("plate_nos")), source_status=PROGRESS_AWAIT,
        status=STATUS_OPEN, created_by=created_by,
    )
    for key, value in _prepare_updates(row, data, can_manage_remark=True).items():
        setattr(row, key, value)
    written: list[Path] = []
    try:
        db.add(row)
        db.flush()
        for source, filename in files:
            name = upload_filename(filename)
            suffix = Path(name).suffix.lower()
            storage = f"/detection_synthesis/{row.detection_order_id}/{secrets.token_hex(16)}{suffix}"
            path = _full_path(storage)
            path.parent.mkdir(parents=True, exist_ok=True)
            with source.open("rb") as reader, path.open("xb") as writer:
                written.append(path)
                copyfileobj(reader, writer)
            db.add(_File(
                order_id=row.id, file_kind=ARCHIVE_KIND if suffix == ARCHIVE_SUFFIX else _kind_for_name(name),
                original_name=name, storage_path=storage, byte_size=path.stat().st_size, uploaded_by=created_by,
            ))
        remember_new(db, "detection_synthesis", row.id)
        result = {"id": row.id, "detection_order_id": row.detection_order_id}
        db.commit()
        if files:
            try_sync_order_to_shared(db, row.id)
        return result
    except Exception:
        db.rollback()
        for path in written:
            path.unlink(missing_ok=True)
        raise


def _filters(db: Session, data: dict[str, Any], header_except: str | None = None) -> list[Any]:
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
    if status and header_except != "status":
        if status not in STATUS_OPTIONS:
            raise ValueError("结题状态不正确")
        filters.append(_O.status == status)
    source_status = str(data.get("source_status") or "").strip()
    if source_status and header_except != "source_status":
        if source_status != PROGRESS_READY:
            raise ValueError("进度不正确")
        filters.append(_O.source_status == PROGRESS_READY)
    filters.extend(header_filter_clauses(db, HEADER_COLUMNS, data.get("field_filters"), except_field=header_except))
    return filters


def _stats(db: Session, data: dict[str, Any]) -> dict[str, int]:
    tile_fields = {"status", "source_status"}
    filtered = without_header_fields({key: value for key, value in data.items() if key not in tile_fields}, tile_fields)
    filters = _filters(db, filtered)
    counts = dict(db.execute(select(_O.status, func.count()).where(*filters).group_by(_O.status)).all())
    stats = {status: int(counts.get(status) or 0) for status in STATUS_OPTIONS}
    ready = db.scalar(
        select(func.count()).select_from(_O).where(*filters, _O.source_status == PROGRESS_READY)
    )
    stats[PROGRESS_READY] = int(ready or 0)
    return stats


def get_list(db: Session, data: dict[str, Any]) -> dict[str, Any]:
    payload = data or {}
    filters = _filters(db, payload)
    spec = HEADER_COLUMNS.get(str(payload.get("sort_field") or "").strip())
    direction = str(payload.get("sort_dir") or "").strip()
    order = header_sort_clauses(spec, direction, _O.id) if spec and direction in {"asc", "desc"} else (_O.id.desc(),)
    return paginate_select(
        db,
        select(_O).where(*filters),
        select(func.count()).select_from(_O).where(*filters),
        payload,
        order_by=order,
        serialize_rows=lambda rows: serialize_rows(db, rows),
        clamp_page=True,
        stats=_stats(db, payload),
    )


def get_column_values(db: Session, data: dict[str, Any]) -> dict[str, Any]:
    return header_column_values(
        db,
        HEADER_COLUMNS,
        data,
        lambda stmt, payload, field: stmt.where(*_filters(db, payload, header_except=field)),
        id_column=_O.id,
    )


def require_status_only(data: dict[str, Any]) -> None:
    if set(EDITABLE).intersection(data) != {"source_status"}:
        raise ForbiddenError(STATUS_ONLY_MESSAGE)


def _prepare_updates(row: _O, data: dict[str, Any], *, can_manage_remark: bool) -> dict[str, Any]:
    updates: dict[str, Any] = {}
    for key in EDITABLE:
        if key not in data:
            continue
        if key == "source_status":
            if _progress_locked(row):
                raise ValueError(PROGRESS_LOCKED)
            updates[key] = _clean_progress(data.get(key))
        elif key in DATE_FIELDS:
            updates[key] = _exact_day(data.get(key), FIELDS[key].label)
        elif key == "remark":
            cleaned = clean_field(FIELDS[key], data.get(key), keep_breaks=True)
            reject_remark_change(can_manage_remark, row.remark, cleaned)
            updates[key] = cleaned
        else:
            updates[key] = clean_field(FIELDS[key], data.get(key))
    if data.get("_expected"):
        check_expected(row.to_dict(), data["_expected"], fields=updates)
    return updates


def save(
    db: Session,
    data: dict[str, Any],
    *,
    status_only: bool = False,
    can_manage_remark: bool = True,
) -> dict[str, Any]:
    if status_only:
        require_status_only(data)
    return batch_save(db, [data], can_manage_remark=can_manage_remark)["items"][0]


def batch_save(
    db: Session,
    items: list[dict[str, Any]],
    *,
    can_manage_remark: bool = True,
) -> dict[str, Any]:
    parsed, row_ids = parse_batch_items(
        items,
        invalid_id_message="检测单 ID 不正确",
        duplicate_message="同一检测单不能重复提交",
        require_id=True,
        allow_empty=False,
        empty_message="没有需要保存的检测单",
        max_items=MAX_BATCH_SAVE_ITEMS,
    )
    rows_by_id = lock_rows_by_id(db, _O, row_ids, missing_message=MISSING_ROW)
    rows = [rows_by_id[row_id] for row_id in row_ids]
    # 整批通过权限、字段和旧值校验后才改 ORM 对象。
    changes = [
        _prepare_updates(row, item, can_manage_remark=can_manage_remark)
        for row, item in zip(rows, parsed)
    ]
    for row, updates in zip(rows, changes):
        for key, value in updates.items():
            setattr(row, key, value)
        progress = updates.get("source_status")
        # 列表、粘贴、整屏点选都是保存。待检测、检测中不看 sync_discovery，值没变也同步。
        if progress in _SCREEN_PROGRESS:
            _sync_discovery_screen_progress(db, row.source_discovery_id, progress)
    db.flush()
    result = serialize_rows(db, rows)
    db.commit()
    for row in rows:
        try_sync_order_to_shared(db, row.id, metadata_only=True)
    return {"items": result}


def stamp_date(db: Session, row_id: int, field: str) -> dict[str, Any]:
    """送测日期或合成日期写成今天。已有日期再点仍写成今天，不改状态。"""
    key = str(field or "").strip()
    if key not in DATE_FIELDS:
        raise ValueError("只能填写送测日期或合成日期")
    row = load_order(db, row_id, lock=True)
    setattr(row, key, today_local())
    db.commit()
    db.refresh(row)
    try_sync_order_to_shared(db, row.id, metadata_only=True)
    return serialize_rows(db, [row])[0]


def conclude(db: Session, row_id: int, *, from_workbench: bool = False) -> dict[str, Any]:
    """结题：检测与合成状态改成结题。不建下游单，不改转染单，旧的已结题保持原样。

    检测单上点结题时，检测单自己仍显示检测完成。
    """
    row = load_order(db, row_id, lock=True)
    if row.status in _CLOSED_STATUSES:
        raise ValueError("这张检测单已经结题")
    if _handed_to_synthesis(row):
        raise ValueError("这张检测单已经交接")
    if from_workbench and order_screen_status(row) != DISPLAY_FINISHED:
        raise ValueError("只有检测完成时才能结题")
    row.status = STATUS_CLOSED
    if from_workbench:
        _sync_discovery_screen_progress(db, row.source_discovery_id, STATUS_CLOSED)
    db.commit()
    db.refresh(row)
    try_sync_order_to_shared(db, row.id, metadata_only=True)
    return serialize_rows(db, [row])[0]


def _drop_children(db: Session, order_id: int) -> list[str]:
    """先删子表再删主表。外键是 NO ACTION，不先清会删不掉。返回要清掉的文件路径。"""
    paths: list[str] = []
    for model in (_File, MolecularDetectionFacsFile):
        for item in db.scalars(select(model).where(model.order_id == order_id)):
            if item.storage_path:
                paths.append(item.storage_path)
            db.delete(item)
    for plate in db.scalars(select(MolecularDetectionElisa).where(MolecularDetectionElisa.order_id == order_id)):
        if plate.storage_path:
            paths.append(plate.storage_path)
        db.delete(plate)
    for model in (MolecularDetectionTarget, MolecularDetectionControl):
        for item in db.scalars(select(model).where(model.order_id == order_id)):
            db.delete(item)
    db.flush()
    return paths


def delete_order(db: Session, row_id: int) -> dict[str, int]:
    """只删这一张检测单和它的子表。不删来源转染单，也不改转染状态。"""
    row = load_order(db, row_id, lock=True)
    paths = _drop_children(db, row.id)
    deleted_id = int(row.id)
    deleted_order_no = str(row.detection_order_id or "")
    db.delete(row)
    db.commit()
    for storage in paths:
        try:
            _full_path(storage).unlink(missing_ok=True)
        except ValueError:
            continue
    try_remove_order_from_shared(deleted_order_no, deleted_id)
    return {"id": deleted_id}


def _required_text(key: str, value: Any, label: str) -> str:
    text = clean_field(synthesis_service.FIELDS[key], value)
    if not text:
        raise ValueError(f"请填写{label}")
    return text


def _required_count(value: Any) -> int:
    if isinstance(value, bool) or (isinstance(value, float) and not float(value).is_integer()):
        raise ValueError("合成个数必须是正整数")
    return normalize_positive_int(value, "合成个数必须是正整数")


def handoff_screen(
    db: Session,
    row_id: int,
    *,
    created_by: str | None = None,
) -> dict[str, Any]:
    """检测单交接：检测与合成改成检测完成。不弹送测转码，不在合成与验证新建工单。"""
    row = load_order(db, row_id, lock=True)
    if _handed_to_synthesis(row):
        raise ValueError("这张检测单已经交接")
    if row.status in _CLOSED_STATUSES:
        raise ValueError("这张检测单已经结题")
    if _screen_handed(row):
        raise ValueError("这张检测单已经交接")
    if order_screen_status(row) != DISPLAY_FINISHED:
        raise ValueError("只有检测完成时才能交接")
    row.source_status = DISPLAY_FINISHED
    row.conclusion = CONCLUSION_SCREEN
    _sync_discovery_screen_progress(db, row.source_discovery_id, DISPLAY_FINISHED)
    db.commit()
    db.refresh(row)
    from modules.molecular_cell.detection_synthesis.result_xlsx import try_attach_handoff_result

    try_attach_handoff_result(db, row.id, created_by)
    db.refresh(row)
    try_sync_order_to_shared(db, row.id, metadata_only=True)
    return {
        "synthesis_order_id": None,
        "order": serialize_rows(db, [row])[0],
    }


def handoff_plasmid(
    db: Session,
    row_id: int,
    *,
    synthesis_code: Any,
    synthetic_count: Any,
    batch_label: Any,
    created_by: str | None = None,
    from_workbench: bool = False,
) -> dict[str, Any]:
    """交接。检测单只改检测完成；检测与合成列表才在合成与验证新建常规合成。"""
    if from_workbench:
        return handoff_screen(db, row_id, created_by=created_by)
    code = _required_text("synthesis_code", synthesis_code, "送测转码")
    count = _required_count(synthetic_count)
    batch = _required_text("batch_label", batch_label, "工单批次")
    lock_queue(db, DiscoverySynthesisOrder)
    row = load_order(db, row_id, lock=True)
    if row.synthesis_order_id or row.status == STATUS_HANDED:
        raise ValueError("这张检测单已经交接")
    if row.status in _CLOSED_STATUSES:
        raise ValueError("这张检测单已经结题")
    if row.source_phage_id:
        raise ValueError("该检测单来自噬菌体，未关联 PCR 转染单")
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
            "synthesis_code": code,
            "batch_label": batch,
            "priority": source.priority or DEFAULT_PRIORITY,
            "synthetic_count": count,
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
    row.status = STATUS_HANDED
    row.conclusion = CONCLUSION_PLASMID
    row.synthesis_order_id = synthesis.synthesis_order_id
    db.commit()
    db.refresh(row)
    try_sync_order_to_shared(db, row.id, metadata_only=True)
    return {
        "synthesis_order_id": synthesis.synthesis_order_id,
        "order": serialize_rows(db, [row])[0],
    }


def _kind_for_name(filename: str) -> str:
    suffix = Path(filename).suffix.lower()
    for kind, suffixes in FILE_KIND_SUFFIXES.items():
        if suffix in suffixes:
            return kind
    return OTHER_KIND


def _skip_archive_entry(raw_name: str) -> bool:
    name = raw_name.replace("\\", "/").strip()
    if not name or name.endswith("/"):
        return True
    if name.startswith("__MACOSX/"):
        return True
    base = PurePosixPath(name).name
    return not base or base in _JUNK_NAMES or base.startswith(".")


def _is_product_placement(placement: str | None) -> bool:
    return (placement or "").strip() == "product"


def _outer_byte_limit(placement: str | None) -> int:
    """测序文件单文件 500MB。产物位置仍用全局上传上限。"""
    if _is_product_placement(placement):
        return get_settings().upload_max_bytes
    return SEQUENCING_UPLOAD_MAX_BYTES


def _member_byte_limit(placement: str | None = None) -> int:
    """测序文件解压后的合计上限，单个成员也不能超过它。产物位置仍用全局上限的 4 倍。"""
    if _is_product_placement(placement):
        return get_settings().upload_max_bytes * 4
    return SEQUENCING_UPLOAD_MAX_BYTES


def _archive_plan(archive: zipfile.ZipFile, placement: str | None):
    """先核对目录，再逐项解压。测序附件允许跨目录同名，产物保持原规则。"""
    product = _is_product_placement(placement)
    file_limit = PRODUCT_ARCHIVE_FILES if product else MAX_ARCHIVE_FILES
    entry_limit = PRODUCT_ARCHIVE_ENTRIES if product else MAX_ARCHIVE_ENTRIES
    if len(archive.infolist()) > entry_limit:
        raise ValueError(f"压缩包内条目过多，含目录最多 {entry_limit} 项")
    seen = set()
    members = []
    total = 0
    for info in archive.infolist():
        if ((info.external_attr >> 16) & 0o170000) == 0o120000:
            raise ValueError("压缩包内不能包含符号链接")
        raw = decode_zip_filename(info).replace(chr(92), "/")
        if info.is_dir() or raw.endswith("/"):
            continue
        parts = PurePosixPath(raw).parts
        if not parts or raw.startswith("/") or ".." in parts or ":" in parts[0]:
            raise ValueError("压缩包里的路径不合法")
        if _skip_archive_entry(raw):
            continue
        name = upload_filename(raw)
        key = name if product else "/".join((*parts[:-1], name)).casefold()
        if key in seen:
            raise ValueError(f"压缩包里有重名文件：{raw}")
        seen.add(key)
        if info.compress_type not in _ALLOWED_COMPRESS:
            raise ValueError("压缩包只接受未加密的普通 zip")
        if info.flag_bits & 1:
            raise ValueError("不支持加密压缩包")
        if not info.file_size:
            raise ValueError(f"{name}：文件内容为空")
        total += info.file_size
        if total > _member_byte_limit(placement):
            raise ValueError(f"{name} 超过大小限制")
        members.append((name, info))
        if len(members) > file_limit:
            raise ValueError(f"压缩包里的文件不能超过 {file_limit} 个")
    if not members:
        raise ValueError("压缩包里没有可上传的文件")
    return members


def _package_prefix(zip_storage: str) -> str:
    path = str(zip_storage or "")
    if path.lower().endswith(ARCHIVE_SUFFIX):
        path = path[: -len(ARCHIVE_SUFFIX)]
    return path if path.endswith("/") else f"{path}/"


def _store_stream(relative: str, stream: BinaryIO, written: list[Path], limit: int, task=None):
    storage = f"/{relative.lstrip('/')}"
    path = _full_path(storage)
    path.parent.mkdir(parents=True, exist_ok=True)
    size = 0
    with path.open("xb") as output:
        written.append(path)
        while chunk := stream.read(_ARCHIVE_CHUNK):
            if task:
                task.check_cancel()
            size += len(chunk)
            if size > limit:
                raise ValueError("压缩包解压后超过大小限制")
            output.write(chunk)
    return storage, size


def add_archive(
    db: Session,
    order_id: int,
    filename: str,
    content: bytes | BinaryIO,
    uploaded_by: str | None = None,
    mime_type: str | None = None,
    placement: str | None = None,
    *,
    task=None,
) -> dict[str, Any]:
    name = upload_filename(filename)
    stream = io.BytesIO(content) if isinstance(content, bytes) else content
    size = stream.seek(0, 2)
    stream.seek(0)
    if not size:
        raise ValueError(f"{name}：文件内容为空")
    limit = _outer_byte_limit(placement)
    if size > limit:
        raise ValueError(f"{name}不能超过 {limit // (1024 * 1024)}MB")
    row = load_order(db, order_id)
    folder = f"detection_synthesis/{row.detection_order_id}/"
    if _is_product_placement(placement):
        folder += "product/"
    folder += secrets.token_hex(8)
    written: list[Path] = []
    records = []
    actor = (uploaded_by or "").strip() or None
    suffix = Path(name).suffix.lower()
    packed = suffix == ARCHIVE_SUFFIX
    try:
        storage, size = _store_stream(folder + suffix, stream, written, limit, task)
        records.append(_File(
            order_id=order_id, file_kind=ARCHIVE_KIND if packed else _kind_for_name(name),
            original_name=name, storage_path=storage, byte_size=size, uploaded_by=actor,
            mime_type=(mime_type or "").strip() or ("application/zip" if packed else None),
        ))
        if packed:
            with zipfile.ZipFile(written[0]) as archive:
                members = _archive_plan(archive, placement)
                remaining = _member_byte_limit(placement)
                for index, (member_name, info) in enumerate(members):
                    if task:
                        task.progress("saving", index, len(members))
                    relative = f"{folder}/{index:04d}{Path(member_name).suffix.lower()}"
                    with archive.open(info) as source:
                        storage, size = _store_stream(relative, source, written, remaining, task)
                    remaining -= size
                    records.append(_File(
                        order_id=order_id, file_kind=_kind_for_name(member_name),
                        original_name=member_name, storage_path=storage, byte_size=size, uploaded_by=actor,
                    ))
        # 全包写完再锁单，避免解压期间阻塞其他编辑。
        row = load_order(db, order_id, lock=True)
        if task:
            task.committing(len(records) - int(packed))
        for start in range(0, len(records), 250):
            db.add_all(records[start:start + 250])
            db.flush()
        db.commit()
    except Exception as exc:
        db.rollback()
        for path in written:
            path.unlink(missing_ok=True)
        if packed and len(written) > 1:
            written[-1].parent.rmdir()
        if isinstance(exc, (zipfile.BadZipFile, EOFError, zlib.error, NotImplementedError)):
            raise ValueError("压缩包打不开，请上传 zip") from exc
        raise
    if task:
        task.progress("saved", task.total, task.total)
    elif not _is_product_placement(placement):
        try_sync_order_to_shared(db, row.id)
    db.refresh(row)
    return serialize_rows(db, [row])[0]


def upload_file(
    db: Session,
    order_id: int,
    upload: UploadFile,
    uploaded_by: str | None = None,
    placement: str | None = None,
    *,
    task=None,
) -> dict[str, Any]:
    name = upload_filename(upload.filename)
    stream = upload.file
    if not hasattr(stream, "seek"):
        stream = io.BytesIO(read_limited(upload, _outer_byte_limit(placement), label=name))
    return add_archive(db, order_id, name, stream, uploaded_by=uploaded_by,
                       mime_type=upload.content_type, placement=placement, task=task)


def _edit_sequence_zip(db, order, archive, siblings, *, incoming=None, actor=None, task=None, remove=None):
    """在新目录组装当前版本，提交前不动旧文件。调用方已锁定检测单。"""
    original = archive.storage_path
    prefix = _package_prefix(original)
    children = [f for f in siblings if f.storage_path.startswith(prefix)]
    layout = {idx: "/".join(parts) for idx, parts, _ in _zip_layout(_full_path(original))}
    if not children and (not _full_path(prefix).is_dir() or not _full_path(original).is_file()):
        raise ValueError("此附件未拆分，不能补传")
    if any(is_product_upload(order.detection_order_id, f.storage_path, f.original_name)
           for f in [archive, *children]):
        raise ValueError("产物附件不能作为测序包编辑")
    rows = []
    for child in children:
        if child is remove:
            continue
        stem = Path(child.storage_path).stem
        if not stem.isdigit() or int(stem) not in layout:
            raise ValueError("无法确认原目录，请重新打开压缩包")
        rows.append((layout[int(stem)], child, None))
    if incoming:
        for name, info in _archive_plan(incoming, None):
            path = PurePosixPath(decode_zip_filename(info).replace(chr(92), "/")).as_posix()
            if is_product_upload(order.detection_order_id, original, name):
                raise ValueError("不能补传产物附件")
            rows.append((path, _File(order_id=order.id, original_name=name,
                                     file_kind=_kind_for_name(name), uploaded_by=actor), info))
    if len(rows) > MAX_ARCHIVE_FILES:
        raise ValueError("补传后每包最多 3000 个文件")
    seen = set()
    dirs = set()
    for path, _, _ in rows:
        if len(PurePosixPath(path).parts) > 64:
            raise ValueError("目录层级过多")
        key = path.casefold()
        parents = {str(parent) for parent in PurePosixPath(key).parents}
        if key in seen or key in dirs or parents & seen:
            raise ValueError(f"路径冲突，请刷新后重新选择：{path}")
        seen.add(key)
        dirs.update(parents)

    folder = str(PurePosixPath(original).parent / secrets.token_hex(8))
    package = _full_path(folder + ".zip")
    directory = _full_path(folder)
    previous = [_full_path(f.storage_path) for f in [archive, *children]]
    written = []
    directory.mkdir()
    try:
        remaining = _member_byte_limit(None)
        with zipfile.ZipFile(package, "x", compression=zipfile.ZIP_DEFLATED, compresslevel=1) as output:
            written.append(package)
            for idx, (path, child, info) in enumerate(rows):
                if task:
                    task.progress("saving", idx, len(rows))
                relative = f"{folder}/{idx:04d}{Path(child.original_name).suffix.lower()}"
                source = incoming.open(info) if info else _full_path(child.storage_path).open("rb")
                with source:
                    storage, size = _store_stream(relative, source, written, remaining, task)
                remaining -= size
                output.write(written[-1], path)
                child.storage_path = storage
                child.byte_size = size
                if info:
                    db.add(child)
        if package.stat().st_size > _outer_byte_limit(None):
            raise ValueError("补传后压缩包超过大小限制")
        if task:
            task.committing(len(rows))
        archive.storage_path = folder + ".zip"
        archive.byte_size = package.stat().st_size
        if remove:
            db.delete(remove)
        db.commit()
    except Exception:
        db.rollback()
        for path in written:
            path.unlink(missing_ok=True)
        directory.rmdir()
        raise
    for path in previous:
        try:
            path.unlink(missing_ok=True)
        except OSError:
            pass
    try:
        _full_path(prefix).rmdir()
    except OSError:
        pass
    if task:
        task.progress("saved", task.total, task.total)
    else:
        try_sync_order_to_shared(db, order.id)
    return serialize_rows(db, [order])[0]


def supplement_archive(db, order_id, archive_id, stream, actor=None, task=None):
    order = load_order(db, order_id, lock=True)
    siblings = db.scalars(select(_File).where(_File.order_id == order.id)
                          .execution_options(populate_existing=True).with_for_update()).all()
    archive = next((f for f in siblings if f.id == archive_id and f.file_kind == ARCHIVE_KIND), None)
    if not archive:
        raise NotFoundError(MISSING_FILE)
    if stream.seek(0, 2) > _outer_byte_limit(None):
        raise ValueError("补传文件超过大小限制")
    stream.seek(0)
    try:
        with zipfile.ZipFile(stream) as incoming:
            return _edit_sequence_zip(db, order, archive, siblings, incoming=incoming, actor=actor, task=task)
    except zipfile.BadZipFile as exc:
        raise ValueError("补传压缩包无效") from exc


def delete_file(db: Session, file_id: int) -> dict[str, Any]:
    record = db.get(_File, file_id)
    if record is None:
        raise NotFoundError(MISSING_FILE)
    order = load_order(db, record.order_id, lock=True)
    siblings = db.scalars(select(_File).where(_File.order_id == order.id)
                          .execution_options(populate_existing=True).with_for_update()).all()
    if record not in siblings:
        raise NotFoundError(MISSING_FILE)
    if record.file_kind != ARCHIVE_KIND and not file_is_product_upload(db, file_id):
        for archive in siblings:
            if archive.file_kind == ARCHIVE_KIND and record.storage_path.startswith(_package_prefix(archive.storage_path)):
                return _edit_sequence_zip(db, order, archive, siblings, remove=record)
    targets = [record]
    if record.file_kind == ARCHIVE_KIND:
        prefix = _package_prefix(record.storage_path)
        targets.extend(item for item in siblings if str(item.storage_path).startswith(prefix))
    paths = [item.storage_path for item in targets]
    for item in targets:
        db.delete(item)
    db.commit()
    for storage in paths:
        try:
            _full_path(storage).unlink(missing_ok=True)
        except ValueError:
            continue
    db.refresh(order)
    try_sync_order_to_shared(db, order.id)
    return serialize_rows(db, [order])[0]


def archive_paths(db: Session, file_id: int) -> dict[int, str]:
    record = db.get(_File, file_id)
    if record is None or record.file_kind != ARCHIVE_KIND:
        raise NotFoundError(MISSING_FILE)
    path, _ = file_download(db, file_id)
    return {idx: "/".join(parts) for idx, parts, _ in _zip_layout(path)}


def file_download(db: Session, file_id: int) -> tuple[Path, str]:
    record = db.get(_File, file_id)
    if record is None:
        raise NotFoundError(MISSING_FILE)
    path = _full_path(record.storage_path)
    if not path.is_file():
        raise NotFoundError(MISSING_FILE)
    return path, record.original_name


_OFFICE_PREVIEW_SUFFIXES = {".xls", ".xlsx", ".ppt", ".pptx", ".docx"}


def open_client_file(db: Session, file_id: int) -> tuple[Path, str, Path | None]:
    """仅在线预览时按需解密副本；原盘文件不改动，临时副本由路由响应后清理。"""
    import os
    import shutil
    import tempfile

    from integrations.drm_service import decrypt_upload_file_if_available, office_still_encrypted

    path, name = file_download(db, file_id)
    suffix = Path(name).suffix.lower()
    if suffix not in _OFFICE_PREVIEW_SUFFIXES:
        return path, name, None
    fd, temp_name = tempfile.mkstemp(prefix="detection-preview-", suffix=suffix or ".bin")
    os.close(fd)
    dest = Path(temp_name)
    try:
        shutil.copyfile(path, dest)
        decrypt_upload_file_if_available(db, dest)
        if suffix in {".xls", ".xlsx"} and office_still_encrypted(db, dest) is True:
            dest.unlink(missing_ok=True)
            raise ValueError("该表格已加密，暂不支持在线预览，请下载后查看")
        return dest, name, dest
    except Exception:
        dest.unlink(missing_ok=True)
        raise
