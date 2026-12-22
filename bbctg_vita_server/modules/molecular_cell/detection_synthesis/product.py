"""检测单上的产物实验详情。只读写本单子表，不读不写效价表。"""

import copy
import hashlib
import json
import math
import re
import secrets
import shutil
import tempfile
from collections import OrderedDict
from pathlib import Path
from threading import Lock
from typing import Any

from fastapi import UploadFile
from sqlalchemy import select
from sqlalchemy.orm import Session

from core.config import get_settings
from core.errors import ConflictError, NotFoundError
from integrations.drm_service import decrypt_upload_file_if_available
from models.molecular_cell import (
    MolecularDetectionControl,
    MolecularDetectionElisa,
    MolecularDetectionFacsFile,
    MolecularDetectionFile,
    MolecularDetectionTarget,
)
from modules.molecular_cell.detection_synthesis.absorbance import apply_threshold, nc_threshold, parse_elisa_bytes
from modules.molecular_cell.detection_synthesis.facs_plate import is_facs_table, parse_facs_plate
from modules.molecular_cell.detection_synthesis.service import is_product_upload, load_order
from utils.batch_save import CONFLICT_MESSAGE
from utils.uploads import contained_path, read_limited, upload_filename

_Target = MolecularDetectionTarget
_Control = MolecularDetectionControl
_Elisa = MolecularDetectionElisa
_Facs = MolecularDetectionFacsFile
_File = MolecularDetectionFile

MISSING_PLATE = "ELISA板不存在"
MISSING_FILE = "这张板还没有Excel"
MISSING_PRODUCT_FILE = "测序文件不存在"
MISSING_FACS = "FACS结果不存在"
_WELL = re.compile(r"^([A-H])([1-9]|1[0-2])$")
_WELL_TOTAL_MAX = 2_147_483_647
_DETECT_TARGET_MAX = 500
MAX_TARGETS = 40
MAX_CONTROLS = 40
MAX_PLATES = 20
MAX_FACS = 30
DEFAULT_DILUTIONS = ["100", "500", "2500", "12500", "62500", "312500", "1562500", ""]
TARGET_FIELDS = (
    ("name", 128, "名称"),
    ("target_type", 64, "类型"),
    ("species", 64, "种属"),
    ("batch_no", 64, "批次"),
    ("passage", 64, "代次"),
    ("cell_amount", 64, "细胞量"),
    ("catalog_no", 64, "货号"),
    ("source", 128, "来源"),
)
CONTROL_FIELDS = (
    ("name", 128, "名称"),
    ("catalog_batch", 128, "货号批次"),
    ("source", 128, "来源"),
    ("concentration", 64, "浓度"),
)
ELISA_SUFFIXES = {".xlsx", ".xls", ".csv"}
FACS_SUFFIXES = {".xlsx", ".xls", ".csv", ".png", ".jpg", ".jpeg", ".gif", ".webp", ".pdf", ".tif", ".tiff", ".fcs"}
_OLE_MAGIC = b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"
_PLAIN_CACHE: OrderedDict[tuple[str, int, int], bytes] = OrderedDict()
_PLAIN_CACHE_LOCK = Lock()
_PLAIN_CACHE_MAX = 64
_PLAIN_CACHE_BYTES = 32_000_000


def _uploads_root() -> Path:
    return Path(get_settings().repository_root) / "uploads"


def _full_path(storage_path: str) -> Path:
    return contained_path(_uploads_root(), storage_path)


def _text(value: Any, limit: int, label: str) -> str | None:
    text = str(value or "").strip()
    if len(text) > limit:
        raise ValueError(f"{label}不能超过{limit}个字")
    return text or None


def _blank(text: str | None) -> str:
    return text or ""


def _dilutions(value: Any, *, use_default: bool) -> list[str]:
    if value is None:
        return list(DEFAULT_DILUTIONS) if use_default else [""] * 8
    if not isinstance(value, list):
        raise ValueError("稀释度要按八行填写")
    if len(value) > 8:
        raise ValueError("稀释度只有八行")
    rows = [""] * 8
    for index, item in enumerate(value):
        text = str(item or "").strip()
        if len(text) > 32:
            raise ValueError("稀释度不能超过32个字")
        rows[index] = text
    return rows


def _stored_dilutions(value: Any) -> list[str]:
    rows = _dilutions(value if isinstance(value, list) else None, use_default=False)
    if isinstance(value, list):
        return rows
    return list(DEFAULT_DILUTIONS)


def _row_payload(item: dict[str, Any], fields: tuple[tuple[str, int, str], ...]) -> dict[str, str | None] | None:
    payload = {key: _text(item.get(key), limit, label) for key, limit, label in fields}
    if all(value is None for value in payload.values()):
        return None
    return payload


def _children(db: Session, order_id: int, model, *, lock: bool) -> list:
    ordering = (model.id,) if model is _Facs else (model.sort_no, model.id)
    stmt = select(model).where(model.order_id == order_id).order_by(*ordering)
    if lock:
        # 附件按 ID 查到主单后可能已有读快照，写入必须看锁内的当前内容。
        stmt = stmt.with_for_update().execution_options(populate_existing=True)
    return list(db.scalars(stmt))


def _target_out(row: _Target) -> dict[str, Any]:
    return {
        "id": row.id,
        "sort_no": row.sort_no,
        "name": _blank(row.name),
        "target_type": _blank(row.target_type),
        "species": _blank(row.species),
        "batch_no": _blank(row.batch_no),
        "passage": _blank(row.passage),
        "cell_amount": _blank(row.cell_amount),
        "catalog_no": _blank(row.catalog_no),
        "source": _blank(row.source),
    }


def _control_out(row: _Control) -> dict[str, Any]:
    return {
        "id": row.id,
        "sort_no": row.sort_no,
        "name": _blank(row.name),
        "catalog_batch": _blank(row.catalog_batch),
        "source": _blank(row.source),
        "concentration": _blank(row.concentration),
    }


def _feature_table_ready(db: Session) -> bool:
    """没有功能开关表时不要去查，查失败会回滚当前事务。用当前会话连接，避免另开连接把未提交的写入回滚掉。"""
    try:
        from sqlalchemy import inspect as sa_inspect

        return "sys_feature_flag" in sa_inspect(db.connection()).get_table_names()
    except Exception:
        return False


def _looks_like_csv_plain(content: bytes) -> bool:
    if not content or b"\x00" in content[:4096]:
        return False
    sample = content[:4096]
    for encoding in ("utf-8-sig", "gbk"):
        try:
            text = sample.decode(encoding)
        except UnicodeDecodeError:
            continue
        if "," in text or "\t" in text or "\n" in text:
            return True
    return False


def _already_plain(content: bytes, filename: str) -> bool:
    suffix = Path(filename or "").suffix.lower()
    if suffix == ".xlsx":
        return content.startswith(b"PK")
    if suffix == ".xls":
        return content.startswith(_OLE_MAGIC)
    if suffix == ".csv":
        return _looks_like_csv_plain(content)
    return False


def _cacheable_plain(plain: bytes, filename: str) -> bool:
    return _already_plain(plain, filename)


def _plain_cache_key(path: Path) -> tuple[str, int, int] | None:
    try:
        stat = path.stat()
    except OSError:
        return None
    return (str(path), stat.st_mtime_ns, stat.st_size)


def _plain_cache_get(key: tuple[str, int, int] | None) -> bytes | None:
    if key is None:
        return None
    with _PLAIN_CACHE_LOCK:
        value = _PLAIN_CACHE.get(key)
        if value is not None:
            _PLAIN_CACHE.move_to_end(key)
        return value


def _plain_cache_put(key: tuple[str, int, int] | None, value: bytes) -> None:
    if key is None or not value:
        return
    with _PLAIN_CACHE_LOCK:
        _PLAIN_CACHE[key] = value
        _PLAIN_CACHE.move_to_end(key)
        while _PLAIN_CACHE and (
            len(_PLAIN_CACHE) > _PLAIN_CACHE_MAX
            or sum(len(item) for item in _PLAIN_CACHE.values()) > _PLAIN_CACHE_BYTES
        ):
            _PLAIN_CACHE.popitem(last=False)


def _plain_copy(db: Session, content: bytes, filename: str) -> bytes:
    """密文解密到临时副本再解析。原文件不改。已经是明文的表不再走 DRM。"""
    if not content:
        return content
    if _already_plain(content, filename):
        return content
    if not _feature_table_ready(db):
        return content
    suffix = Path(filename or "").suffix.lower()
    if suffix not in ELISA_SUFFIXES:
        return content
    temp_dir = Path(tempfile.mkdtemp(prefix="detection-elisa-"))
    path = temp_dir / f"plate{suffix}"
    try:
        path.write_bytes(content)
        decrypt_upload_file_if_available(db, path)
        return path.read_bytes()
    except Exception:
        return content
    finally:
        shutil.rmtree(temp_dir, ignore_errors=True)


def _parse_stored(db: Session, storage_path: str | None, name: str | None) -> dict[str, Any] | None:
    plain = _file_plain(db, storage_path, name)
    if not plain:
        return None
    try:
        return parse_elisa_bytes(plain, name or Path(storage_path or "").name)
    except Exception:
        return None


def _plate_absorbance(db: Session, row: _Elisa) -> dict[str, Any] | None:
    stored = copy.deepcopy(row.absorbance) if isinstance(row.absorbance, dict) else None
    if isinstance(stored, dict) and "headers" in stored:
        return stored
    fresh = _parse_stored(db, row.storage_path, row.original_name)
    return fresh if fresh else stored


def _false_mask() -> list[list[bool]]:
    return [[False] * 12 for _ in range(8)]


def _numeric(value: Any) -> float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    number = float(value)
    return number if math.isfinite(number) else None


def _control_nc_row(detect_target: Any, mouse_strain: Any) -> int:
    """按检测靶标开头选对照板 NC 所在行。RABBIT、空靶标、human、cat、猫都看 A 行。"""
    if str(mouse_strain or "").strip().upper() == "RABBIT":
        return 0
    text = str(detect_target or "").strip()
    if not text:
        return 0
    folded = text.lower()
    if folded.startswith("cyno"):
        return 2
    if folded.startswith("mouse"):
        return 4
    if folded.startswith("dog"):
        return 6
    return 0


def _control_nc_threshold(matrix: Any, detect_target: Any = None, mouse_strain: Any = None) -> float | None:
    """嵌入对照板按检测靶标选两个 NC 孔，平均再乘 2。ISO、PC 不进来。没有数就不判。"""
    row_index = _control_nc_row(detect_target, mouse_strain)
    row = (
        matrix[row_index]
        if isinstance(matrix, list) and row_index < len(matrix) and isinstance(matrix[row_index], list)
        else None
    )
    if row is None:
        return None
    values: list[float] = []
    for column in (1, 2):
        number = _numeric(row[column] if column < len(row) else None)
        if number is not None:
            values.append(number)
    if not values:
        return None
    return sum(values) / len(values) * 2


def _rule_mask(matrix: Any, threshold: float | None) -> list[list[bool]]:
    mask = _false_mask()
    if threshold is None or not isinstance(matrix, list):
        return mask
    for row_index in range(8):
        row = matrix[row_index] if row_index < len(matrix) and isinstance(matrix[row_index], list) else []
        for column in range(12):
            number = _numeric(row[column] if column < len(row) else None)
            mask[row_index][column] = number is not None and number > threshold
    return mask


def _primary_matrix(parsed: Any) -> Any:
    if not isinstance(parsed, dict):
        return None
    matrix = parsed.get("matrix")
    return matrix if isinstance(matrix, list) else None


def _stored_well_total(value: Any) -> int | None:
    """空着、0 或不是正整数都存空，页面按 96 显示。"""
    if isinstance(value, bool) or value is None:
        return None
    if isinstance(value, int):
        number = value
    elif isinstance(value, float):
        if not value.is_integer():
            return None
        number = int(value)
    else:
        text = str(value).strip()
        if not text.isdigit():
            return None
        number = int(text)
    if number < 1 or number > _WELL_TOTAL_MAX:
        return None
    return number


def _is_control_plate(name: str | None) -> bool:
    return "对照板" in (name or "")


def _stored_overrides(value: Any) -> dict[str, bool] | None:
    if not isinstance(value, dict):
        return None
    cleaned: dict[str, bool] = {}
    for key, flag in value.items():
        match = _WELL.fullmatch(str(key).strip().upper())
        if match is None or type(flag) is not bool:
            continue
        cleaned[f"{match.group(1)}{int(match.group(2))}"] = flag
    return cleaned or None


def _sparse_overrides(value: Any, rule: list[list[bool]]) -> dict[str, bool] | None:
    if not isinstance(value, dict):
        raise ValueError("手改孔格式不对")
    if len(value) > 96:
        raise ValueError("手改孔太多了")
    cleaned: dict[str, bool] = {}
    for key, flag in value.items():
        match = _WELL.fullmatch(str(key).strip().upper())
        if match is None or type(flag) is not bool:
            raise ValueError("手改孔格式不对")
        code = f"{match.group(1)}{int(match.group(2))}"
        row_index = ord(code[0]) - 65
        column = int(code[1:]) - 1
        if flag == bool(rule[row_index][column]):
            continue
        cleaned[code] = flag
    return cleaned or None


def _plate_out(db: Session, row: _Elisa) -> dict[str, Any]:
    return {
        "id": row.id,
        "sort_no": row.sort_no,
        "qr_code": _blank(row.qr_code),
        "immune_stage": _blank(row.immune_stage),
        "dilutions": _stored_dilutions(row.dilutions),
        "absorbance": _plate_absorbance(db, row),
        "original_name": _blank(row.original_name),
        "mime_type": _blank(row.mime_type),
        "byte_size": row.byte_size or 0,
        "has_file": bool(row.storage_path),
        "positive_overrides": _stored_overrides(row.positive_overrides),
        "well_total": _stored_well_total(row.well_total),
        "detect_target": _blank(row.detect_target),
    }


def _facs_parsed(db: Session, row: _Facs) -> dict[str, Any] | None:
    if not row.storage_path:
        return None
    try:
        name = row.original_name or ""
        if Path(name).suffix.lower() in {".csv", ".xlsx"}:
            plain = _file_plain(db, row.storage_path, name)
        else:
            path = _full_path(row.storage_path)
            if not path.is_file() or path.stat().st_size > 8_000_000:
                return None
            plain = path.read_bytes()
        if not plain:
            return None
        return parse_facs_plate(plain, name)
    except Exception:
        return None


def _facs_out(db: Session, row: _Facs) -> dict[str, Any]:
    parsed = _facs_parsed(db, row)
    return {
        "id": row.id,
        "original_name": row.original_name,
        "mime_type": _blank(row.mime_type),
        "byte_size": row.byte_size,
        "uploaded_by": _blank(row.uploaded_by),
        "created_at": row.created_at.strftime("%Y-%m-%d %H:%M:%S") if row.created_at else "",
        "matrix": parsed.get("matrix") if isinstance(parsed, dict) else None,
        "positive": parsed.get("positive") if isinstance(parsed, dict) else None,
        "positive_overrides": _stored_overrides(row.positive_overrides),
    }


def _version_body(detail: dict[str, Any], plates: list[_Elisa]) -> dict[str, Any]:
    """同名同大小的替换也要改变版本。只将随机文件标识纳入摘要，不返回路径、不读文件。"""
    body = {key: detail[key] for key in ("targets", "controls", "elisa", "facs_files", "facs_positive_overrides")}
    body["read_overrides"] = [
        {
            "file_id": item.get("file_id"),
            "wells": item.get("positive_overrides"),
            **({"well_total": item.get("well_total")} if "well_total" in item else {}),
            **({"detect_target": item.get("detect_target")} if "detect_target" in item else {}),
        }
        for item in [*(detail.get("elisa_reads") or []), *(detail.get("facs_reads") or [])]
    ]
    identities = [Path(row.storage_path).name for row in plates if row.storage_path]
    if identities:
        body["file_ids"] = identities
    return body


def _content_version(detail: dict[str, Any], plates: list[_Elisa]) -> str:
    payload = json.dumps(_version_body(detail, plates), sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def _control_threshold(items: list[dict[str, Any]]) -> float | None:
    for item in items:
        if "对照板" not in str(item.get("original_name") or ""):
            continue
        value = nc_threshold(item.get("absorbance") if isinstance(item.get("absorbance"), dict) else None)
        if value is not None:
            return value
    return None


def _paint(items: list[dict[str, Any]], threshold: float | None) -> None:
    for item in items:
        parsed = item.get("absorbance") if isinstance(item.get("absorbance"), dict) else None
        apply_threshold(parsed, threshold)
        item["threshold"] = threshold
        item["positive"] = parsed.get("positive") if isinstance(parsed, dict) else None


def _file_plain(db: Session, storage_path: str | None, name: str | None) -> bytes | None:
    if not storage_path:
        return None
    try:
        path = _full_path(storage_path)
        if not path.is_file() or path.stat().st_size > 8_000_000:
            return None
        filename = name or path.name
        key = _plain_cache_key(path)
        cached = _plain_cache_get(key)
        if cached is not None:
            return cached
        plain = _plain_copy(db, path.read_bytes(), filename)
        if plain and _cacheable_plain(plain, filename):
            _plain_cache_put(key, plain)
        return plain
    except Exception:
        return None


def _product_sheets(db: Session, order, *, lock: bool = False) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """产物里的表格。热图进 FACS，真正的吸光度才进 ELISA。"""
    rows = _children(db, order.id, _File, lock=lock) if hasattr(_File, "sort_no") else list(
        db.scalars(
            select(_File).where(_File.order_id == order.id).order_by(_File.id).with_for_update().execution_options(populate_existing=True)
            if lock else select(_File).where(_File.order_id == order.id).order_by(_File.id)
        )
    )
    picked = [
        row for row in rows
        if is_product_upload(order.detection_order_id, row.storage_path, row.original_name)
        and row.file_kind != "result_xlsx"
        and Path(row.original_name or "").suffix.lower() in ELISA_SUFFIXES
    ]
    picked.sort(key=lambda row: (0 if "对照板" in (row.original_name or "") else 1, row.id))
    elisa: list[dict[str, Any]] = []
    facs: list[dict[str, Any]] = []
    for row in picked:
        name = row.original_name or ""
        item = {
            "file_id": row.id,
            "original_name": row.original_name,
            "created_at": row.created_at.strftime("%Y-%m-%d %H:%M:%S") if row.created_at else "",
            "positive_overrides": _stored_overrides(row.positive_overrides),
            "well_total": _stored_well_total(row.well_total),
            "detect_target": _blank(row.detect_target),
        }
        plain = _file_plain(db, row.storage_path, name)
        if plain and is_facs_table(plain, name):
            parsed = parse_facs_plate(plain, name) or {}
            item["matrix"] = parsed.get("matrix") if isinstance(parsed, dict) else None
            item["positive"] = parsed.get("positive") if isinstance(parsed, dict) else None
            facs.append(item)
            continue
        item["absorbance"] = parse_elisa_bytes(plain, name) if plain else None
        elisa.append(item)
    return elisa, facs


def _elisa_reads(db: Session, order, *, lock: bool = False) -> list[dict[str, Any]]:
    """产物实验详情里的吸光度，按文件解析成 8×12。热图不进这里。认不出的留文件，不让整页失败。"""
    elisa, _facs = _product_sheets(db, order, lock=lock)
    return elisa


def get_product(db: Session, order_id: int, *, lock: bool = False) -> dict[str, Any]:
    order = load_order(db, order_id)
    plates = _children(db, order.id, _Elisa, lock=lock)
    plate_items = [_plate_out(db, row) for row in plates]
    reads, heatmaps = _product_sheets(db, order, lock=lock)
    threshold = _control_threshold(reads)
    if threshold is None:
        threshold = _control_threshold(plate_items)
    _paint(reads, threshold)
    _paint(plate_items, threshold)
    detail = {
        "order_id": order.id,
        "detection_order_id": order.detection_order_id,
        "project_code": order.project_code or "",
        "target_name": order.target_name or "",
        "targets": [_target_out(row) for row in _children(db, order.id, _Target, lock=lock)],
        "controls": [_control_out(row) for row in _children(db, order.id, _Control, lock=lock)],
        "elisa": plate_items,
        "elisa_reads": reads,
        "facs_reads": heatmaps,
        "facs_files": [_facs_out(db, row) for row in _children(db, order.id, _Facs, lock=lock)],
        "facs_positive_overrides": _stored_overrides(order.facs_positive_overrides),
    }
    detail["content_version"] = _content_version(detail, plates)
    return detail


def _reject_stale(db: Session, order_id: int, expected: str | None) -> None:
    if expected is not None and expected != get_product(db, order_id, lock=True)["content_version"]:
        raise ConflictError(CONFLICT_MESSAGE)


def _commit_detail(db: Session, order_id: int) -> dict[str, Any]:
    # 在释放主单锁之前生成回包，不能把紧随其后的另一笔修改当作本次保存的版本。
    db.flush()
    detail = get_product(db, order_id, lock=True)
    db.commit()
    return detail


def _replace_children(db: Session, order_id: int, model, rows: list[dict[str, Any]]) -> None:
    for current in _children(db, order_id, model, lock=True):
        db.delete(current)
    db.flush()
    for sort_no, payload in enumerate(rows):
        db.add(model(order_id=order_id, sort_no=sort_no, **payload))


def _unlink(storage_path: str | None) -> None:
    if not storage_path:
        return
    _full_path(storage_path).unlink(missing_ok=True)


def save_product(db: Session, order_id: int, data: dict[str, Any]) -> dict[str, Any]:
    order = load_order(db, order_id, lock=True)
    raw_targets = data.get("targets") or []
    raw_controls = data.get("controls") or []
    raw_plates = data.get("elisa") or []
    if not isinstance(raw_targets, list) or not isinstance(raw_controls, list) or not isinstance(raw_plates, list):
        raise ValueError("产物详情格式不对")
    if len(raw_targets) > MAX_TARGETS or len(raw_controls) > MAX_CONTROLS or len(raw_plates) > MAX_PLATES:
        raise ValueError("行数太多了")
    _reject_stale(db, order.id, data.get("content_version"))
    targets = [row for item in raw_targets if isinstance(item, dict) and (row := _row_payload(item, TARGET_FIELDS))]
    controls = [row for item in raw_controls if isinstance(item, dict) and (row := _row_payload(item, CONTROL_FIELDS))]
    _replace_children(db, order.id, _Target, targets)
    _replace_children(db, order.id, _Control, controls)

    existing = {row.id: row for row in _children(db, order.id, _Elisa, lock=True)}
    removed_paths: list[str] = []
    seen: set[int] = set()
    for sort_no, item in enumerate(raw_plates):
        if not isinstance(item, dict):
            raise ValueError("ELISA板格式不对")
        plate_id = item.get("id")
        if plate_id:
            plate = existing.get(int(plate_id))
            if plate is None:
                raise ValueError(MISSING_PLATE)
            seen.add(plate.id)
        else:
            plate = _Elisa(order_id=order.id, dilutions=list(DEFAULT_DILUTIONS))
            db.add(plate)
        plate.sort_no = sort_no
        plate.qr_code = _text(item.get("qr_code"), 128, "二维码编号")
        plate.immune_stage = _text(item.get("immune_stage"), 64, "免疫阶段")
        plate.dilutions = _dilutions(item.get("dilutions"), use_default=plate_id is None)
        if "well_total" in item and not _is_control_plate(plate.original_name):
            plate.well_total = _stored_well_total(item.get("well_total"))
        if "detect_target" in item and not _is_control_plate(plate.original_name):
            plate.detect_target = _text(item.get("detect_target"), _DETECT_TARGET_MAX, "检测靶标")
    for plate in existing.values():
        if plate.id not in seen:
            if plate.storage_path:
                removed_paths.append(plate.storage_path)
            db.delete(plate)
    detail = _commit_detail(db, order.id)
    for storage_path in removed_paths:
        _unlink(storage_path)
    return detail


def _lock_attachment_order(db: Session, model, file_id: int, expected: str | None):
    order_id = db.scalar(select(model.order_id).where(model.id == file_id))
    if order_id is None:
        raise NotFoundError(MISSING_PLATE if model is _Elisa else MISSING_FACS)
    order = load_order(db, order_id, lock=True)
    _reject_stale(db, order_id, expected)
    return order


def _load_plate(db: Session, plate_id: int, *, lock: bool = False) -> _Elisa:
    stmt = select(_Elisa).where(_Elisa.id == plate_id)
    row = db.scalar(stmt.with_for_update().execution_options(populate_existing=True) if lock else stmt)
    if row is None:
        raise NotFoundError(MISSING_PLATE)
    return row


def _check_suffix(filename: str, allowed: set[str], label: str) -> str:
    suffix = Path(filename).suffix.lower()
    if suffix not in allowed:
        names = "、".join(sorted(allowed))
        raise ValueError(f"{label}只接受 {names}")
    return suffix


def _write_bytes(order_no: str, folder: str, filename: str, content: bytes) -> str:
    relative = f"detection_synthesis/{order_no}/{folder}/{secrets.token_hex(8)}{Path(filename).suffix.lower()}"
    storage_path = f"/{relative}"
    path = _full_path(storage_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(content)
    return storage_path


def upload_elisa(
    db: Session,
    plate_id: int,
    filename: str,
    content: bytes,
    uploaded_by: str | None = None,
    mime_type: str | None = None,
    content_version: str | None = None,
) -> dict[str, Any]:
    name = upload_filename(filename)
    _check_suffix(name, ELISA_SUFFIXES, "ELISA结果")
    if not content:
        raise ValueError(f"{name}：文件内容为空")
    order = _lock_attachment_order(db, _Elisa, plate_id, content_version)
    plate = _load_plate(db, plate_id, lock=True)
    parsed = parse_elisa_bytes(_plain_copy(db, content, name), name)
    storage_path = _write_bytes(order.detection_order_id, "elisa", name, content)
    previous = plate.storage_path
    plate.original_name = name
    plate.storage_path = storage_path
    plate.mime_type = (mime_type or "").strip() or None
    plate.byte_size = len(content)
    plate.uploaded_by = (uploaded_by or "").strip() or None
    plate.absorbance = parsed
    plate.positive_overrides = None
    plate.well_total = None
    try:
        detail = _commit_detail(db, order.id)
    except Exception:
        _unlink(storage_path)
        raise
    if previous and previous != storage_path:
        _unlink(previous)
    return {
        "plate": next(item for item in detail["elisa"] if item["id"] == plate_id),
        "parse_error": None if parsed else "文件已保存，没解析出吸光度，可以下载原文件看",
        "content_version": detail["content_version"],
    }


def upload_elisa_file(
    db: Session, plate_id: int, upload: UploadFile, uploaded_by: str | None = None, content_version: str | None = None,
) -> dict[str, Any]:
    name = upload_filename(upload.filename)
    content = read_limited(upload, label=name)
    return upload_elisa(db, plate_id, name, content, uploaded_by, upload.content_type, content_version)


def clear_elisa_file(db: Session, plate_id: int, content_version: str | None = None) -> dict[str, Any]:
    order = _lock_attachment_order(db, _Elisa, plate_id, content_version)
    plate = _load_plate(db, plate_id, lock=True)
    previous = plate.storage_path
    plate.original_name = None
    plate.storage_path = None
    plate.mime_type = None
    plate.byte_size = None
    plate.uploaded_by = None
    plate.absorbance = None
    plate.positive_overrides = None
    plate.well_total = None
    detail = _commit_detail(db, order.id)
    _unlink(previous)
    return {
        "plate": next(item for item in detail["elisa"] if item["id"] == plate_id),
        "content_version": detail["content_version"],
    }


def elisa_download(db: Session, plate_id: int) -> tuple[Path, str]:
    plate = _load_plate(db, plate_id)
    if not plate.storage_path or not plate.original_name:
        raise NotFoundError(MISSING_FILE)
    path = _full_path(plate.storage_path)
    if not path.is_file():
        raise NotFoundError(MISSING_FILE)
    return path, plate.original_name


def upload_facs(
    db: Session,
    order_id: int,
    filename: str,
    content: bytes,
    uploaded_by: str | None = None,
    mime_type: str | None = None,
    content_version: str | None = None,
) -> dict[str, Any]:
    name = upload_filename(filename)
    _check_suffix(name, FACS_SUFFIXES, "FACS结果")
    if not content:
        raise ValueError(f"{name}：文件内容为空")
    order = load_order(db, order_id, lock=True)
    _reject_stale(db, order.id, content_version)
    order.facs_positive_overrides = None
    count = len(_children(db, order.id, _Facs, lock=True))
    if count >= MAX_FACS:
        raise ValueError("FACS结果文件太多了")
    storage_path = _write_bytes(order.detection_order_id, "facs", name, content)
    record = _Facs(
        order_id=order.id,
        original_name=name,
        storage_path=storage_path,
        mime_type=(mime_type or "").strip() or None,
        byte_size=len(content),
        uploaded_by=(uploaded_by or "").strip() or None,
    )
    db.add(record)
    try:
        db.flush()
        file_id = record.id
        detail = _commit_detail(db, order.id)
    except Exception:
        _unlink(storage_path)
        raise
    return {
        "file": next(item for item in detail["facs_files"] if item["id"] == file_id),
        "content_version": detail["content_version"],
    }


def upload_facs_file(
    db: Session, order_id: int, upload: UploadFile, uploaded_by: str | None = None, content_version: str | None = None,
) -> dict[str, Any]:
    name = upload_filename(upload.filename)
    content = read_limited(upload, label=name)
    return upload_facs(db, order_id, name, content, uploaded_by, upload.content_type, content_version)


def delete_facs(db: Session, file_id: int, content_version: str | None = None) -> dict[str, Any]:
    order = _lock_attachment_order(db, _Facs, file_id, content_version)
    record = db.get(_Facs, file_id, with_for_update=True, populate_existing=True)
    if record is None:
        raise NotFoundError(MISSING_FACS)
    path = record.storage_path
    db.delete(record)
    detail = _commit_detail(db, order.id)
    _unlink(path)
    return {"id": file_id, "content_version": detail["content_version"]}


def facs_download(db: Session, file_id: int) -> tuple[Path, str]:
    record = db.get(_Facs, file_id)
    if record is None:
        raise NotFoundError(MISSING_FACS)
    path = _full_path(record.storage_path)
    if not path.is_file():
        raise NotFoundError(MISSING_FACS)
    return path, record.original_name


def _embedded_threshold(db: Session, order, detect_target: Any = None) -> float | None:
    strain = getattr(order, "mouse_strain", None)
    for item in _elisa_reads(db, order, lock=True):
        if "对照板" not in str(item.get("original_name") or ""):
            continue
        return _control_nc_threshold(_primary_matrix(item.get("absorbance")), detect_target, strain)
    for row in _children(db, order.id, _Elisa, lock=True):
        if "对照板" not in (row.original_name or ""):
            continue
        return _control_nc_threshold(_primary_matrix(_plate_absorbance(db, row)), detect_target, strain)
    return None


def _elisa_rule(db: Session, order, matrix: Any, detect_target: Any = None) -> list[list[bool]]:
    return _rule_mask(matrix, _embedded_threshold(db, order, detect_target))


def save_well_overrides(
    db: Session,
    record_id: int,
    kind: str,
    wells: Any,
    content_version: str | None = None,
) -> dict[str, Any]:
    """只记下和规则不同的孔。原始 Excel 不改。"""
    if kind == "order":
        order = load_order(db, record_id, lock=True)
        _reject_stale(db, order.id, content_version)
        order.facs_positive_overrides = _sparse_overrides(wells, _false_mask())
        return _commit_detail(db, order.id)
    if kind == "product":
        order_id = db.scalar(select(_File.order_id).where(_File.id == record_id))
        if order_id is None:
            raise NotFoundError(MISSING_PRODUCT_FILE)
        order = load_order(db, order_id, lock=True)
        _reject_stale(db, order.id, content_version)
        record = db.get(_File, record_id, with_for_update=True, populate_existing=True)
        if record is None:
            raise NotFoundError(MISSING_PRODUCT_FILE)
        if record.file_kind == "result_xlsx":
            raise ValueError("手改孔格式不对")
        name = record.original_name or ""
        plain = _file_plain(db, record.storage_path, name)
        if plain and is_facs_table(plain, name):
            parsed_facs = parse_facs_plate(plain, name)
            rule = (
                parsed_facs.get("positive")
                if isinstance(parsed_facs, dict) and isinstance(parsed_facs.get("positive"), list)
                else _false_mask()
            )
        else:
            parsed = parse_elisa_bytes(plain, name) if plain else None
            rule = _elisa_rule(db, order, _primary_matrix(parsed), record.detect_target)
        record.positive_overrides = _sparse_overrides(wells, rule)
        return _commit_detail(db, order.id)
    if kind == "elisa":
        order = _lock_attachment_order(db, _Elisa, record_id, content_version)
        plate = _load_plate(db, record_id, lock=True)
        plate.positive_overrides = _sparse_overrides(
            wells, _elisa_rule(db, order, _primary_matrix(_plate_absorbance(db, plate)), plate.detect_target),
        )
        return _commit_detail(db, order.id)
    if kind == "facs":
        order = _lock_attachment_order(db, _Facs, record_id, content_version)
        record = db.get(_Facs, record_id, with_for_update=True, populate_existing=True)
        if record is None:
            raise NotFoundError(MISSING_FACS)
        parsed = _facs_parsed(db, record)
        rule = parsed.get("positive") if isinstance(parsed, dict) and isinstance(parsed.get("positive"), list) else _false_mask()
        record.positive_overrides = _sparse_overrides(wells, rule)
        return _commit_detail(db, order.id)
    raise ValueError("手改孔格式不对")


def save_well_total(
    db: Session,
    record_id: int,
    kind: str,
    value: Any,
    content_version: str | None = None,
) -> dict[str, Any]:
    """记下这块检测板的总孔数。对照板不写，旧的 FACS 附件不写。热图产物文件按 product 记在这一行。"""
    stored = _stored_well_total(value)
    if kind == "product":
        order_id = db.scalar(select(_File.order_id).where(_File.id == record_id))
        if order_id is None:
            raise NotFoundError(MISSING_PRODUCT_FILE)
        order = load_order(db, order_id, lock=True)
        _reject_stale(db, order.id, content_version)
        record = db.get(_File, record_id, with_for_update=True, populate_existing=True)
        if record is None:
            raise NotFoundError(MISSING_PRODUCT_FILE)
        if _is_control_plate(record.original_name):
            raise ValueError("对照板总孔数不改")
        name = record.original_name or ""
        if (
            not is_product_upload(order.detection_order_id, record.storage_path, name)
            or record.file_kind == "result_xlsx"
            or Path(name).suffix.lower() not in ELISA_SUFFIXES
        ):
            raise ValueError("总孔数格式不对")
        record.well_total = stored
        return _commit_detail(db, order.id)
    if kind == "elisa":
        order = _lock_attachment_order(db, _Elisa, record_id, content_version)
        plate = _load_plate(db, record_id, lock=True)
        if _is_control_plate(plate.original_name):
            raise ValueError("对照板总孔数不改")
        plate.well_total = stored
        return _commit_detail(db, order.id)
    raise ValueError("总孔数格式不对")


def save_detect_target(
    db: Session,
    record_id: int,
    kind: str,
    value: Any,
    content_version: str | None = None,
) -> dict[str, Any]:
    """记下这块检测板的检测靶标手填。对照板不写，旧的 FACS 附件不写。"""
    stored = _text(value, _DETECT_TARGET_MAX, "检测靶标")
    if kind == "product":
        order_id = db.scalar(select(_File.order_id).where(_File.id == record_id))
        if order_id is None:
            raise NotFoundError(MISSING_PRODUCT_FILE)
        order = load_order(db, order_id, lock=True)
        _reject_stale(db, order.id, content_version)
        record = db.get(_File, record_id, with_for_update=True, populate_existing=True)
        if record is None:
            raise NotFoundError(MISSING_PRODUCT_FILE)
        if _is_control_plate(record.original_name):
            raise ValueError("对照板检测靶标不改")
        name = record.original_name or ""
        if (
            not is_product_upload(order.detection_order_id, record.storage_path, name)
            or record.file_kind == "result_xlsx"
            or Path(name).suffix.lower() not in ELISA_SUFFIXES
        ):
            raise ValueError("检测靶标格式不对")
        record.detect_target = stored
        return _commit_detail(db, order.id)
    if kind == "elisa":
        order = _lock_attachment_order(db, _Elisa, record_id, content_version)
        plate = _load_plate(db, record_id, lock=True)
        if _is_control_plate(plate.original_name):
            raise ValueError("对照板检测靶标不改")
        plate.detect_target = stored
        return _commit_detail(db, order.id)
    raise ValueError("检测靶标格式不对")
