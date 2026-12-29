"""检测与合成测序文件外挂共享盘同步。

不影响系统原有的 repository/uploads 存储、预览和 DRM 下载。
开启 DETECTION_SHARED_DIR 后，把存在测序文件的检测单按清晰目录和真实文件名同步一份明文副本到共享盘，
供生信服务器直接挂载读取，无需查数据库或处理终端密文。
"""

from __future__ import annotations

import argparse
import json
import logging
import re
import shutil
import tempfile
from threading import RLock
import zipfile
from collections.abc import Callable
from pathlib import Path, PurePosixPath
from typing import Any

from sqlalchemy import inspect as sa_inspect, select
from sqlalchemy.orm import Session

from core.config import get_settings
from integrations.drm_service import decrypt_upload_file_if_available
from models.molecular_cell import MolecularDetectionFile, MolecularDetectionOrder
from . import shared_archives
from utils.clock import now_local
from utils.uploads import contained_path

logger = logging.getLogger(__name__)

ORDER_INFO_FILENAME = "order_info.json"
ARCHIVE_KIND = "zip"
ARCHIVE_SUFFIX = ".zip"
RESULT_XLSX_KIND = "result_xlsx"
_JUNK_NAMES = {".DS_Store", "Thumbs.db"}
_FORBIDDEN_CHARS = re.compile(r'[<>:"/\\|?*\x00-\x1f]+')
_WHITESPACE = re.compile(r"\s+")
_WINDOWS_RESERVED = frozenset({
    "con", "prn", "aux", "nul",
    *(f"com{i}" for i in range(1, 10)),
    *(f"lpt{i}" for i in range(1, 10)),
})


def fix_mojibake_name(name: str | None) -> str:
    """无损还原按 cp437 解码过的 GBK 中文名（含被二次标上 UTF-8 标志位的条目）；正常中英文与希腊字母原样保留。"""
    text = str(name or "").strip()
    if not text or text.isascii():
        return text
    try:
        raw_bytes = text.encode("cp437")
    except UnicodeEncodeError:
        return text
    try:
        return raw_bytes.decode("utf-8")
    except UnicodeDecodeError:
        pass
    if not any(a >= 0xA1 and b >= 0xA1 for a, b in zip(raw_bytes, raw_bytes[1:])):
        return text
    try:
        decoded = raw_bytes.decode("gbk")
    except UnicodeDecodeError:
        return text
    return decoded if any("\u4e00" <= ch <= "\u9fff" for ch in decoded) else text


def decode_zip_filename(info: zipfile.ZipInfo) -> str:
    """兼容 Windows 未置 UTF-8 标志位的 GBK 中文文件名，以及已被二次存成 cp437 乱码的条目。"""
    raw_name = str(info.filename or "")
    if not raw_name:
        return raw_name
    if not (info.flag_bits & 0x800):
        try:
            raw_bytes = raw_name.encode("cp437")
            for encoding in ("utf-8", "gb18030"):
                try:
                    return raw_bytes.decode(encoding)
                except UnicodeDecodeError:
                    continue
        except UnicodeEncodeError:
            pass
    parts = raw_name.replace("\\", "/").split("/")
    fixed = "/".join(fix_mojibake_name(part) if part else "" for part in parts)
    return fixed


def _avoid_reserved(text: str) -> str:
    stem = text.split(".", 1)[0].strip().casefold()
    if stem in _WINDOWS_RESERVED:
        return f"_{text}"
    return text


def clean_dir_segment(raw: Any, *, max_len: int = 120) -> str:
    text = _FORBIDDEN_CHARS.sub("_", str(raw or ""))
    text = _WHITESPACE.sub(" ", text).strip().rstrip(". ")
    if not text or text in {".", ".."}:
        return ""
    text = _avoid_reserved(text)
    if len(text) > max_len:
        text = text[:max_len].rstrip(". _")
    return text


def clean_file_segment(raw: Any, *, max_len: int = 180) -> str:
    name = PurePosixPath(str(raw or "").replace("\\", "/")).name
    cleaned = _FORBIDDEN_CHARS.sub("_", name)
    cleaned = _WHITESPACE.sub(" ", cleaned).strip().rstrip(". ")
    if not cleaned or cleaned in {".", ".."}:
        return "file"
    suffix = Path(cleaned).suffix
    stem = cleaned[: len(cleaned) - len(suffix)].rstrip(". ") if suffix else cleaned
    if not stem:
        stem = "file"
    stem = _avoid_reserved(stem)
    budget = max(16, max_len - len(suffix))
    if len(stem) > budget:
        stem = stem[:budget].rstrip(". _") or "file"
    return f"{stem}{suffix}"


def build_order_dir_name(order: MolecularDetectionOrder) -> str:
    """构造工单目录名：{项目编号}_{靶点/项目缩写}_{种属}_{合成亚型}_{检测单号}。"""
    order_no = clean_dir_segment(order.detection_order_id, max_len=40) or f"ORDER-{order.id}"
    parts: list[str] = []
    project_code = clean_dir_segment(order.project_code, max_len=48)
    if project_code:
        parts.append(project_code)
    target = clean_dir_segment(order.target_name, max_len=64)
    abbr = clean_dir_segment(order.project_abbr, max_len=80)
    if abbr:
        if target and target.casefold() not in abbr.casefold():
            parts.append(target)
        parts.append(abbr)
    elif target:
        parts.append(target)
    species = clean_dir_segment(order.species, max_len=32)
    if species:
        parts.append(species)
    subtype = clean_dir_segment(order.synthesis_subtype, max_len=32)
    if subtype:
        parts.append(subtype)
    prefix = "_".join(part for part in parts if part)
    if not prefix:
        return order_no
    max_prefix = max(32, 190 - len(order_no))
    if len(prefix) > max_prefix:
        prefix = prefix[:max_prefix].rstrip("_. ")
    return f"{prefix}_{order_no}" if prefix else order_no


def _shared_root() -> Path | None:
    return get_settings().detection_shared_path


def _uploads_root() -> Path:
    return Path(get_settings().repository_root) / "uploads"


def _full_upload_path(storage_path: str) -> Path:
    return contained_path(_uploads_root(), storage_path)


def _skip_archive_entry(raw_name: str) -> bool:
    name = raw_name.replace("\\", "/").strip()
    if not name or name.endswith("/"):
        return True
    if name.startswith("__MACOSX/"):
        return True
    base = PurePosixPath(name).name
    return not base or base in _JUNK_NAMES or base.startswith(".")


def _package_prefix(zip_storage: str) -> str:
    path = str(zip_storage or "")
    if path.lower().endswith(ARCHIVE_SUFFIX):
        path = path[: -len(ARCHIVE_SUFFIX)]
    return path if path.endswith("/") else f"{path}/"


def _unique_rel_posix(raw_parts: list[str], used_lower: set[str]) -> str:
    dir_parts = [seg for part in raw_parts[:-1] if (seg := clean_dir_segment(part))]
    filename = clean_file_segment(raw_parts[-1] if raw_parts else "file")
    suffix = Path(filename).suffix
    stem = filename[: len(filename) - len(suffix)] if suffix else filename
    candidate_name = filename
    counter = 2
    while True:
        rel = "/".join([*dir_parts, candidate_name])
        if rel.casefold() not in used_lower:
            used_lower.add(rel.casefold())
            return rel
        candidate_name = f"{stem}_{counter}{suffix}"
        counter += 1


def _find_existing_order_dirs(shared_root: Path, order_no: str) -> list[Path]:
    if not shared_root.is_dir():
        return []
    suffix = f"_{order_no}".casefold()
    exact = order_no.casefold()
    matched: list[Path] = []
    for entry in shared_root.iterdir():
        if not entry.is_dir():
            continue
        low = entry.name.casefold()
        if low == exact or low.endswith(suffix):
            matched.append(entry)
    return sorted(matched, key=lambda item: item.name)


def remove_order_from_shared(order_no: str) -> None:
    shared_root = _shared_root()
    if shared_root is None or not order_no:
        return
    for folder in _find_existing_order_dirs(shared_root, clean_dir_segment(order_no, max_len=40) or order_no):
        shutil.rmtree(folder, ignore_errors=True)


def try_remove_order_from_shared(order_no: str, order_id: int) -> None:
    try:
        with _mirror_locks[order_id % len(_mirror_locks)]:
            remove_order_from_shared(order_no)
    except Exception:
        logger.warning("清理共享盘检测单目录失败 order_no=%s", order_no, exc_info=True)


def _feature_table_ready(db: Session) -> bool:
    try:
        return "sys_feature_flag" in sa_inspect(db.connection()).get_table_names()
    except Exception:
        return False


def _write_decrypted(
    db: Session,
    populate_temp: Callable[[Path], None],
    dest: Path,
    suffix: str,
    *,
    can_decrypt: bool,
) -> None:
    safe_suffix = suffix if (suffix and len(suffix) <= 20 and suffix[1:].isalnum()) else ".bin"
    temp_dir = Path(tempfile.mkdtemp(prefix="det-shared-"))
    temp_file = temp_dir / f"payload{safe_suffix}"
    try:
        populate_temp(temp_file)
        if can_decrypt:
            decrypt_upload_file_if_available(db, temp_file)
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(temp_file, dest)
    finally:
        shutil.rmtree(temp_dir, ignore_errors=True)


def _zip_layout(zip_path: Path) -> list[tuple[int, list[str], zipfile.ZipInfo]]:
    """按上传解包相同的过滤顺序读取 zip 内的相对目录结构。"""
    if not zip_path.is_file():
        return []
    entries: list[tuple[int, list[str], zipfile.ZipInfo]] = []
    try:
        with zipfile.ZipFile(zip_path) as archive:
            member_idx = 0
            for info in archive.infolist():
                if ((info.external_attr >> 16) & 0o170000) == 0o120000:
                    continue
                decoded = decode_zip_filename(info).replace("\\", "/")
                if info.is_dir() or decoded.endswith("/"):
                    continue
                parts = list(PurePosixPath(decoded).parts)
                if not parts or decoded.startswith("/") or ".." in parts:
                    continue
                if _skip_archive_entry(decoded):
                    continue
                entries.append((member_idx, parts, info))
                member_idx += 1
    except Exception:
        logger.warning("读取测序压缩包结构失败 path=%s", zip_path, exc_info=True)
        return []
    return entries


def _read_existing_manifest(target_dir: Path) -> dict[str, str]:
    info_path = target_dir / ORDER_INFO_FILENAME
    if not info_path.is_file():
        return {}
    try:
        payload = json.loads(info_path.read_text(encoding="utf-8"))
        synced = payload.get("synced_files")
        if isinstance(synced, dict):
            return {str(k): str(v) for k, v in synced.items() if isinstance(k, str) and isinstance(v, str)}
    except Exception:
        return {}
    return {}


def _prune_empty_parents(path: Path, root: Path) -> None:
    current = path.parent
    resolved_root = root.resolve()
    while current.exists() and current.resolve() != resolved_root:
        try:
            current.rmdir()
        except OSError:
            break
        current = current.parent


def _order_info_payload(
    order: MolecularDetectionOrder,
    display_status: str,
    synced_files: dict[str, str],
) -> dict[str, Any]:
    data = order.to_dict()
    return {
        "detection_order_id": order.detection_order_id,
        "project_code": order.project_code,
        "target_name": order.target_name,
        "target_codes": data.get("target_codes", []),
        "project_abbr": order.project_abbr,
        "species": order.species,
        "synthesis_subtype": order.synthesis_subtype,
        "mouse_strain": order.mouse_strain,
        "plate_nos": data.get("plate_nos", []),
        "pm": order.pm,
        "sequence_analyst": order.sequence_analyst,
        "transfection_type": order.transfection_type,
        "instrument_on": data.get("instrument_on"),
        "test_sent_on": data.get("test_sent_on"),
        "synthesis_on": data.get("synthesis_on"),
        "source_transfection_order_id": order.source_transfection_order_id,
        "source_discovery_id": order.source_discovery_id,
        "status": order.status,
        "display_status": display_status,
        "conclusion": order.conclusion,
        "synthesis_order_id": order.synthesis_order_id,
        "remark": order.remark,
        "synced_at": now_local().strftime("%Y-%m-%d %H:%M:%S"),
        "synced_files": synced_files,
    }


def _plan_order_items(
    db: Session,
    order: MolecularDetectionOrder,
    seq_rows: list[MolecularDetectionFile],
    result_rows: list[MolecularDetectionFile],
    *,
    can_decrypt: bool,
) -> list[tuple[str, str, str, Callable[[Path], None]]]:
    """返回 [(sync_key, rel_posix_path, suffix, populate_temp_fn), ...]。"""
    used_lower: set[str] = {ORDER_INFO_FILENAME.casefold()}
    used_zip_dirs: set[str] = set()
    planned: list[tuple[str, str, str, Callable[[Path], None]]] = []

    zips = [row for row in seq_rows if row.file_kind == ARCHIVE_KIND]
    claimed_ids: set[int] = {row.id for row in zips}

    for zip_row in zips:
        zip_orig = fix_mojibake_name(zip_row.original_name)
        base_dir = clean_dir_segment(Path(zip_orig).stem or "archive", max_len=100) or "archive"
        zip_dir = base_dir
        seq_no = 2
        while zip_dir.casefold() in used_zip_dirs:
            zip_dir = f"{base_dir}_{seq_no}"
            seq_no += 1
        used_zip_dirs.add(zip_dir.casefold())

        prefix = _package_prefix(zip_row.storage_path)
        children = [
            row for row in seq_rows
            if row.id != zip_row.id and str(row.storage_path).startswith(prefix)
        ]
        for child in children:
            claimed_ids.add(child.id)

        zip_disk_path = _full_upload_path(zip_row.storage_path)
        entries = _zip_layout(zip_disk_path)
        entries_by_idx = {idx: (parts, info) for idx, parts, info in entries}
        strip_top = bool(entries) and all(
            len(parts) >= 2 and clean_dir_segment(parts[0]).casefold() == base_dir.casefold()
            for _, parts, _ in entries
        )

        extracted_dir = _uploads_root() / prefix.lstrip("/").rstrip("/")
        if children or extracted_dir.is_dir():
            for child in children:
                src_path = _full_upload_path(child.storage_path)
                if not src_path.is_file():
                    continue
                stem_text = Path(child.storage_path).stem
                member_idx = int(stem_text) if stem_text.isdigit() else -1
                entry = entries_by_idx.get(member_idx)
                if entry is not None:
                    parts, _ = entry
                    raw_parts = [zip_dir, *(parts[1:] if strip_top else parts)]
                else:
                    raw_parts = [zip_dir, fix_mojibake_name(child.original_name)]
                rel_posix = _unique_rel_posix(raw_parts, used_lower)
                suffix = Path(rel_posix).suffix.lower()
                planned.append((
                    f"file:{child.id}",
                    rel_posix,
                    suffix,
                    lambda temp_path, src=src_path: shutil.copyfile(src, temp_path),
                ))
        elif zip_disk_path.is_file():
            # 噬菌体交接直接复制的原始 zip（未拆分子记录）
            for member_idx, parts, info in entries:
                raw_parts = [zip_dir, *(parts[1:] if strip_top else parts)]
                rel_posix = _unique_rel_posix(raw_parts, used_lower)
                suffix = Path(rel_posix).suffix.lower()

                def _extract_one(temp_path: Path, zp: Path = zip_disk_path, member_name: str = info.filename) -> None:
                    with zipfile.ZipFile(zp) as zf, zf.open(member_name, "r") as reader, temp_path.open("wb") as writer:
                        shutil.copyfileobj(reader, writer)

                planned.append((f"zip:{zip_row.id}:{member_idx}", rel_posix, suffix, _extract_one))

    for row in seq_rows:
        if row.id in claimed_ids:
            continue
        src_path = _full_upload_path(row.storage_path)
        if not src_path.is_file():
            continue
        rel_posix = _unique_rel_posix([fix_mojibake_name(row.original_name)], used_lower)
        suffix = Path(rel_posix).suffix.lower()
        planned.append((
            f"file:{row.id}",
            rel_posix,
            suffix,
            lambda temp_path, src=src_path: shutil.copyfile(src, temp_path),
        ))

    for row in result_rows:
        src_path = _full_upload_path(row.storage_path)
        if not src_path.is_file():
            continue
        rel_posix = _unique_rel_posix([fix_mojibake_name(row.original_name)], used_lower)
        suffix = Path(rel_posix).suffix.lower()
        planned.append((
            f"file:{row.id}",
            rel_posix,
            suffix,
            lambda temp_path, src=src_path: shutil.copyfile(src, temp_path),
        ))

    return planned


# 同单同步互斥，防止重试与新上传同时改写共享目录清单。
_mirror_locks = [RLock() for _ in range(64)]


def sync_order_to_shared(db: Session, order_id: int, **options) -> Path | None:
    with _mirror_locks[order_id % len(_mirror_locks)]:
        return _sync_locked(db, order_id, **options)


def _sync_locked(
    db: Session,
    order_id: int,
    *,
    metadata_only: bool = False,
    force: bool = False,
    progress: Callable[[int, int], None] | None = None,
) -> Path | None:
    """把指定检测单同步到共享目录。仅当存在测序文件时建目录，无测序文件时自动清理旧目录。"""
    shared_root = _shared_root()
    if shared_root is None:
        return None

    from modules.molecular_cell.detection_synthesis.service import is_product_upload, order_display_status

    order = db.get(MolecularDetectionOrder, order_id)
    if order is None:
        return None

    all_files = list(
        db.scalars(
            select(MolecularDetectionFile)
            .where(MolecularDetectionFile.order_id == order.id)
            .order_by(MolecularDetectionFile.id)
        )
    )
    seq_rows = [
        row for row in all_files
        if row.file_kind != RESULT_XLSX_KIND
        and not is_product_upload(order.detection_order_id, row.storage_path, row.original_name)
    ]
    result_rows = [row for row in all_files if row.file_kind == RESULT_XLSX_KIND]

    order_no_clean = clean_dir_segment(order.detection_order_id, max_len=40) or order.detection_order_id
    existing_dirs = _find_existing_order_dirs(shared_root, order_no_clean)

    if not seq_rows:
        for folder in existing_dirs:
            shutil.rmtree(folder, ignore_errors=True)
        return None

    shared_root.mkdir(parents=True, exist_ok=True)
    target_dir = shared_root / build_order_dir_name(order)

    if existing_dirs:
        primary = existing_dirs[0]
        if primary != target_dir:
            if target_dir.exists():
                shutil.rmtree(target_dir, ignore_errors=True)
            primary.rename(target_dir)
        for extra in existing_dirs[1:]:
            if extra != target_dir:
                shutil.rmtree(extra, ignore_errors=True)

    file_dicts = [row.to_dict() for row in all_files]
    display_status = order_display_status(order, file_dicts)

    prev_synced = _read_existing_manifest(target_dir) if target_dir.is_dir() else {}
    if metadata_only and target_dir.is_dir() and prev_synced and not force:
        info_payload = _order_info_payload(order, display_status, prev_synced)
        (target_dir / ORDER_INFO_FILENAME).write_text(
            json.dumps(info_payload, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
        return target_dir

    target_dir.mkdir(parents=True, exist_ok=True)
    can_decrypt = _feature_table_ready(db)
    planned = _plan_order_items(db, order, seq_rows, result_rows, can_decrypt=can_decrypt)
    desired_synced = {sync_key: rel_posix for sync_key, rel_posix, _, _ in planned}

    for index, (sync_key, rel_posix, suffix, populate_fn) in enumerate(planned):
        if progress:
            progress(index, len(planned))
        dest = contained_path(target_dir, rel_posix)
        if not force and prev_synced.get(sync_key) == rel_posix and dest.is_file():
            continue
        _write_decrypted(db, populate_fn, dest, suffix, can_decrypt=can_decrypt)

    def prepare(path: Path) -> None:
        if can_decrypt:
            decrypt_upload_file_if_available(db, path)

    try:
        desired_synced.update(shared_archives.expand_tracked(
            target_dir, desired_synced, prev_synced, prepare, force=force,
        ))
    except Exception:
        # 记录已同步的原件，保留旧清单供重试或删除附件时清理。
        info = _order_info_payload(order, display_status, {**prev_synced, **desired_synced})
        (target_dir / ORDER_INFO_FILENAME).write_text(
            json.dumps(info, ensure_ascii=False, indent=2) + "\n", encoding="utf-8",
        )
        raise
    retained = set(desired_synced.values())
    for old_rel in prev_synced.values():
        if old_rel in retained:
            continue
        try:
            old_target = contained_path(target_dir, old_rel)
            old_target.unlink(missing_ok=True)
            _prune_empty_parents(old_target, target_dir)
        except Exception:
            logger.warning("清理共享盘旧文件失败 path=%s", old_rel, exc_info=True)

    info_payload = _order_info_payload(order, display_status, desired_synced)
    (target_dir / ORDER_INFO_FILENAME).write_text(
        json.dumps(info_payload, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    return target_dir


def try_sync_order_to_shared(
    db: Session,
    order_id: int,
    *,
    metadata_only: bool = False,
) -> None:
    try:
        sync_order_to_shared(db, order_id, metadata_only=metadata_only)
    except Exception:
        logger.warning("同步检测单到共享盘失败 order_id=%s", order_id, exc_info=True)


def sync_all_orders_to_shared(db: Session, *, force: bool = False) -> dict[str, int]:
    shared_root = _shared_root()
    if shared_root is None:
        return {"orders_checked": 0, "orders_synced": 0}
    shared_root.mkdir(parents=True, exist_ok=True)
    order_ids = list(db.scalars(select(MolecularDetectionOrder.id).order_by(MolecularDetectionOrder.id)))
    synced = 0
    active_order_nos: set[str] = set()
    for oid in order_ids:
        order = db.get(MolecularDetectionOrder, oid)
        if order is not None:
            active_order_nos.add((clean_dir_segment(order.detection_order_id, max_len=40) or order.detection_order_id).casefold())
        result = sync_order_to_shared(db, oid, force=force)
        if result is not None:
            synced += 1
    # 清理库里已删除工单遗留的目录（仅匹配 _DET- 结尾的工单目录）
    for entry in shared_root.iterdir():
        if not entry.is_dir():
            continue
        match = re.search(r"(DET-\d{6}-[A-Z0-9]+)$", entry.name, flags=re.I)
        if match and match.group(1).casefold() not in active_order_nos:
            shutil.rmtree(entry, ignore_errors=True)
    return {"orders_checked": len(order_ids), "orders_synced": synced}


def main() -> None:
    parser = argparse.ArgumentParser(description="同步检测与合成测序文件到外挂共享盘")
    parser.add_argument("--force", action="store_true", help="强制重新解压解密全部文件")
    args = parser.parse_args()

    from db.session import SessionLocal

    with SessionLocal() as db:
        summary = sync_all_orders_to_shared(db, force=args.force)
        print(json.dumps(summary, ensure_ascii=False))


if __name__ == "__main__":
    main()
