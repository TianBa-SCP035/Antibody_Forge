"""合成与验证抽屉的验证文件。zip 规则与检测测序文件相同，再传一份另留一份。"""

import io
import os
import re
import secrets
import shutil
import tempfile
import zipfile
import zlib
from datetime import date, datetime
from pathlib import Path, PurePosixPath
from typing import Any

from fastapi import UploadFile
from sqlalchemy import select
from sqlalchemy.orm import Session

from core.config import get_settings
from core.errors import NotFoundError
from integrations.drm_service import decrypt_upload_file_if_available, office_still_encrypted
from models.discovery import DiscoverySynthesisFile, DiscoverySynthesisOrder
from modules.discovery.synthesis_progress.constants import (
    FLOW_PAGE_DONE,
    FLOW_PAGE_NEED_RECHECK,
    FLOW_PAGE_PLANNED,
    FLOW_PAGE_UNCHECKED,
    FLOW_STATUS_WAIT,
    STATUS_CANCELLED,
    STATUS_COMPLETED,
)
from modules.discovery.synthesis_progress.one_sync import sync_derived_statuses
from utils.clock import now_local, today_local
from utils.uploads import contained_path, read_limited, safe_path_part, upload_filename
from utils.workbench_queue import lock_queue

_File = DiscoverySynthesisFile
_Order = DiscoverySynthesisOrder

MISSING_ROW = "合成与验证记录不存在"
MISSING_FILE = "验证文件不存在"
FILE_KIND_SUFFIXES = {
    "abi": {".ab1", ".abi"},
    "fast": {".fastq", ".fq", ".fasta", ".fa", ".fast"},
    "table": {".xlsx", ".xls", ".csv"},
    "clc": {".clc"},
}
ARCHIVE_KIND = "zip"
ARCHIVE_SUFFIX = ".zip"
OTHER_KIND = "other"
# 列表上的结果分组。和抽屉验证文件的 zip / abi / fast / table / clc / other 分开。
AFFINITY_RESULT_KIND = "affinity_excel"
# 新写上亲和力日期的时间。不进文件列表，不参与阳性率，也不当一份结果文件。
AFFINITY_TOUCH_KIND = "aff_touch"
AFFINITY_TOUCH_PATH = "affinity-touch/stamp"
AFFINITY_RAW_KIND = "affinity_raw"
# 这一天起，新上传亲和力报告且同单还没有原始数据时，只在当次响应里提醒上传人。不写库、不拦保存。
RAW_DATA_REMIND_FROM = date(2026, 12, 11)
RAW_DATA_NOTICE = "亲和力报告已保存，这张单还没有原始数据，请补传。"
FLOW_EXCEL_KIND = "flow_excel"
FLOW_PPT_KIND = "flow_ppt"
FUNC_EXP_KIND = "func_exp"
EXCEL_CHANNEL_KINDS = frozenset({AFFINITY_RESULT_KIND, FLOW_EXCEL_KIND})
FLOW_RESULT_KINDS = frozenset({FLOW_PPT_KIND, FLOW_EXCEL_KIND})
SHARED_RESULT_KINDS = frozenset({FUNC_EXP_KIND, "affinity_bulk", "affinity_small"})
CHANNEL_KINDS = SHARED_RESULT_KINDS | FLOW_RESULT_KINDS | {AFFINITY_RESULT_KIND, AFFINITY_RAW_KIND}
_BATCH_TOKEN = re.compile(r"^[0-9a-f]{16}$")
LIMITED_CHANNEL_SUFFIXES = {
    "flow_ppt": frozenset({".ppt", ".pptx"}),
    "flow_excel": frozenset({".xls", ".xlsx"}),
    "affinity_excel": frozenset({".xls", ".xlsx"}),
}
LIMITED_CHANNEL_MESSAGE = {
    "flow_ppt": "流式PPT只收 ppt、pptx",
    "flow_excel": "流式Excel只收 xls、xlsx",
    "affinity_excel": "亲和力结果只收 xls、xlsx",
}
MAX_ARCHIVE_ENTRIES = 2000
MAX_ARCHIVE_FILES = 500
_ARCHIVE_CHUNK = 1024 * 1024
_ALLOWED_COMPRESS = {zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED}
_JUNK_NAMES = {".DS_Store", "Thumbs.db"}


def _uploads_root() -> Path:
    return Path(get_settings().repository_root) / "uploads"


def _full_path(storage_path: str) -> Path:
    return contained_path(_uploads_root(), storage_path)


def _require_kind(kind: str) -> str:
    text = str(kind or "").strip()
    if not text or len(text) > 16:
        raise ValueError("文件类型不能为空")
    return text


def _kind_for_name(filename: str) -> str:
    suffix = Path(filename).suffix.lower()
    for kind, suffixes in FILE_KIND_SUFFIXES.items():
        if suffix in suffixes:
            return _require_kind(kind)
    return _require_kind(OTHER_KIND)


def _skip_archive_entry(raw_name: str) -> bool:
    name = raw_name.replace("\\", "/").strip()
    if not name or name.endswith("/"):
        return True
    if name.startswith("__MACOSX/"):
        return True
    base = PurePosixPath(name).name
    return not base or base in _JUNK_NAMES or base.startswith(".")


def _member_byte_limit() -> int:
    return get_settings().upload_max_bytes * 4


def _read_capped(archive: zipfile.ZipFile, info: zipfile.ZipInfo, limit: int) -> bytes:
    """按小块读出成员。只认存储和 deflate，解压字节一超上限就停。"""
    if info.compress_type not in _ALLOWED_COMPRESS:
        raise ValueError("压缩包只接受未加密的普通 zip")
    if info.flag_bits & 0x1:
        raise ValueError("不支持加密压缩包")
    if info.file_size > limit:
        raise ValueError("超过大小限制")
    chunks: list[bytes] = []
    total = 0
    try:
        with archive.open(info, "r") as handle:
            while True:
                piece = handle.read(_ARCHIVE_CHUNK)
                if not piece:
                    break
                total += len(piece)
                if total > limit:
                    raise ValueError("压缩包解压后超过大小限制")
                chunks.append(piece)
    except ValueError:
        raise
    except (zipfile.BadZipFile, EOFError, zlib.error, RuntimeError) as exc:
        raise ValueError("压缩包打不开，请上传 zip") from exc
    return b"".join(chunks)


def _archive_members(content: bytes) -> list[tuple[str, str, bytes]]:
    """读出压缩包里的文件。认得出的后缀用原类型，其余记 other。不解析内容。"""
    try:
        archive = zipfile.ZipFile(io.BytesIO(content))
    except zipfile.BadZipFile as exc:
        raise ValueError("压缩包打不开，请上传 zip") from exc
    uncompressed_limit = _member_byte_limit()
    members: list[tuple[str, str, bytes]] = []
    seen: set[str] = set()
    total = 0
    with archive:
        infos = archive.infolist()
        if len(infos) > MAX_ARCHIVE_ENTRIES:
            raise ValueError("压缩包内条目过多")
        for info in infos:
            if ((info.external_attr >> 16) & 0o170000) == 0o120000:
                raise ValueError("压缩包内不能包含符号链接")
            raw_name = str(info.filename or "").replace("\\", "/")
            if info.is_dir() or raw_name.endswith("/"):
                continue
            parts = PurePosixPath(raw_name).parts
            if not parts or raw_name.startswith("/") or ".." in parts:
                raise ValueError("压缩包里的路径不合法")
            if _skip_archive_entry(raw_name):
                continue
            try:
                member_name = upload_filename(raw_name)
            except ValueError as exc:
                raise ValueError(f"压缩包里的文件名不合法：{PurePosixPath(raw_name).name}") from exc
            kind = _kind_for_name(member_name)
            if member_name in seen:
                raise ValueError(f"压缩包里有重名文件：{member_name}")
            seen.add(member_name)
            try:
                data = _read_capped(archive, info, uncompressed_limit - total)
            except ValueError as exc:
                text = str(exc)
                if text == "超过大小限制" or text == "压缩包解压后超过大小限制":
                    raise ValueError(f"{member_name} 超过大小限制") from exc
                raise
            if not data:
                raise ValueError(f"{member_name}：文件内容为空")
            total += len(data)
            members.append((member_name, kind, data))
            if len(members) > MAX_ARCHIVE_FILES:
                raise ValueError(f"压缩包里的文件不能超过 {MAX_ARCHIVE_FILES} 个")
    if not members:
        raise ValueError("压缩包里没有可上传的文件")
    return members


def _package_prefix(zip_storage: str) -> str:
    path = str(zip_storage or "")
    if path.lower().endswith(ARCHIVE_SUFFIX):
        path = path[: -len(ARCHIVE_SUFFIX)]
    return path if path.endswith("/") else f"{path}/"


def raw_folder_identity(storage_path: str, file_id: int) -> tuple[str, str]:
    """同一批、同一个文件夹名算一夹。路径对不上的旧行单独成一夹。返回 (分组键, 文件夹名)。"""
    parts = [part for part in str(storage_path or "").split("/") if part]
    if parts and parts[0] == "synthesis_progress" and len(parts) >= 5:
        return f"{parts[2]}/{parts[3]}", parts[3]
    return f"file-{file_id}", "文件夹"


def _raw_folder_mates(db: Session, record: _File) -> list[_File]:
    key, _label = raw_folder_identity(record.storage_path, int(record.id))
    rows = db.scalars(
        select(_File)
        .where(_File.order_id == record.order_id, _File.file_kind == AFFINITY_RAW_KIND)
        .order_by(_File.id)
    ).all()
    return [item for item in rows if raw_folder_identity(item.storage_path, int(item.id))[0] == key]


def _zip_member_name(original_name: str, used: set[str]) -> str:
    name = upload_filename(original_name)
    if name not in used:
        used.add(name)
        return name
    stem = Path(name).stem
    suffix = Path(name).suffix
    index = 2
    while True:
        candidate = f"{stem} ({index}){suffix}"
        if candidate not in used:
            used.add(candidate)
            return candidate
        index += 1


def raw_folder_zip(db: Session, file_id: int) -> tuple[bytes, str]:
    """把这一夹里已有的原始数据打成一个 zip。不改库里的文件行，也不落临时文件。"""
    record = load_file(db, file_id)
    if record.file_kind != AFFINITY_RAW_KIND:
        raise NotFoundError(MISSING_FILE)
    mates = _raw_folder_mates(db, record)
    if not mates:
        raise NotFoundError(MISSING_FILE)
    _key, label = raw_folder_identity(record.storage_path, int(record.id))
    buffer = io.BytesIO()
    used: set[str] = set()
    with zipfile.ZipFile(buffer, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        for item in mates:
            path = _full_path(item.storage_path)
            if not path.is_file():
                raise NotFoundError(MISSING_FILE)
            archive.write(path, _zip_member_name(item.original_name, used))
    return buffer.getvalue(), f"{label}.zip"


def _write_stored(relative: str, content: bytes, written: list[Path]) -> str:
    storage_path = f"/{relative.lstrip('/')}"
    path = _full_path(storage_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(content)
    written.append(path)
    return storage_path


_OLE_MAGIC = b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"
DECRYPT_FAILED = "文件仍是加密的，解密没有成功"
_EXCEL_SUFFIXES = {".xls", ".xlsx", ".xlsm"}
_PPT_SUFFIXES = {".ppt", ".pptx"}


def _looks_like_office(content: bytes, suffix: str) -> bool:
    if suffix in {".xlsx", ".xlsm", ".pptx"}:
        return content.startswith(b"PK")
    if suffix in {".xls", ".ppt"}:
        return content.startswith(_OLE_MAGIC)
    return content.startswith(b"PK") or content.startswith(_OLE_MAGIC)


def decrypt_office_bytes(db: Session, content: bytes, suffix: str, *, must_unlock: bool) -> bytes:
    """先按现有 DRM 解密。Excel 解不开、结果仍是密文时不把密文交出去。"""
    temp_dir = Path(tempfile.mkdtemp(prefix="synthesis-office-"))
    path = temp_dir / f"upload{suffix or '.bin'}"
    try:
        path.write_bytes(content)
        decrypt_upload_file_if_available(db, path)
        data = path.read_bytes()
        still = office_still_encrypted(db, path)
        if must_unlock and still is True:
            raise ValueError(DECRYPT_FAILED)
        if must_unlock and still is None and not _looks_like_office(data, suffix):
            raise ValueError(DECRYPT_FAILED)
        return data
    finally:
        shutil.rmtree(temp_dir, ignore_errors=True)


_LIST_FILE_KINDS = (AFFINITY_RESULT_KIND, FLOW_PPT_KIND, FLOW_EXCEL_KIND, AFFINITY_RAW_KIND, FUNC_EXP_KIND)
_LIST_FILE_KEYS = {
    AFFINITY_RESULT_KIND: "affinity_excel_file",
    FLOW_PPT_KIND: "flow_ppt_file",
    FLOW_EXCEL_KIND: "flow_excel_file",
    AFFINITY_RAW_KIND: "affinity_raw_file",
    FUNC_EXP_KIND: "func_exp_file",
}
_DATE_SOURCES = (
    ("affinity_date", frozenset({AFFINITY_RESULT_KIND})),
    ("flow_date", FLOW_RESULT_KINDS),
)
# 流式待检测、未检测、待检测、需重检且日期为空时，列表和导出不再把结果文件的上传日写回去。
# 点过太阳（flow_redetect 仍在）且日期仍空，待做PPT、检测中、未检测（重检）同样不补回。
_CLEARED_FLOW_STATUSES = frozenset({
    FLOW_STATUS_WAIT,
    FLOW_PAGE_UNCHECKED,
    FLOW_PAGE_PLANNED,
    FLOW_PAGE_NEED_RECHECK,
})


def _file_marker(record: _File) -> dict[str, Any]:
    return {
        "id": record.id,
        "original_name": record.original_name,
        "mime_type": record.mime_type or "",
    }


def latest_files_by_order(db: Session, order_ids: list[int]) -> dict[int, dict[str, dict[str, Any]]]:
    """每张工单、每种列表文件的最新一份。没有的种类不放进去。不是数据库列。"""
    ids = list(dict.fromkeys(int(item) for item in order_ids if item))
    found: dict[int, dict[str, dict[str, Any]]] = {item: {} for item in ids}
    if not ids:
        return found
    rows = db.scalars(
        select(_File)
        .where(_File.order_id.in_(ids), _File.file_kind.in_(_LIST_FILE_KINDS))
        .order_by(_File.id.desc())
    ).all()
    for record in rows:
        found.setdefault(record.order_id, {}).setdefault(record.file_kind, _file_marker(record))
    return found


def _upload_day(record: _File) -> str | None:
    if record.created_at is None:
        return None
    return record.created_at.strftime("%Y-%m-%d")


def _latest_upload_day(files: list[_File], kinds: frozenset[str]) -> str | None:
    chosen: tuple[datetime, int, str] | None = None
    for item in files:
        if item.file_kind not in kinds:
            continue
        day = _upload_day(item)
        if day is None or item.created_at is None:
            continue
        stamp = (item.created_at, int(item.id or 0), day)
        if chosen is None or stamp[:2] > chosen[:2]:
            chosen = stamp
    return None if chosen is None else chosen[2]


def apply_upload_dates(
    db: Session,
    rows: list[_Order],
    *,
    commit: bool = False,
    refill_cleared_flow: bool = True,
) -> None:
    """亲和力日期、流式日期没填时，写成对应结果文件里上传时间最新的那一天。

    格子里的日期如果正好是这些文件里某一次的上传日，也改成最新的那一天。
    跟这些上传日都不同的手填日期不改。原始数据、功能实验、蛋白亲和力不参与。
    列表和导出传 refill_cleared_flow=False：上述已清空的流式状态，以及点过太阳后日期仍空的单，不补流式日期。
    新上传仍用默认值，按原规则补日期。
    """
    ids = [int(row.id) for row in rows if getattr(row, "id", None)]
    if not ids:
        return
    kinds = {kind for _, group in _DATE_SOURCES for kind in group}
    files = db.scalars(
        select(_File).where(_File.order_id.in_(ids), _File.file_kind.in_(kinds))
    ).all()
    now = datetime.now().replace(microsecond=0)
    for item in files:
        if item.created_at is None:
            item.created_at = now
    by_order: dict[int, list[_File]] = {}
    for item in files:
        by_order.setdefault(int(item.order_id), []).append(item)
    changed = False
    for row in rows:
        owned = by_order.get(int(row.id), [])
        touched: set[str] = set()
        for field, group in _DATE_SOURCES:
            latest = _latest_upload_day(owned, group)
            if not latest:
                continue
            current = str(getattr(row, field) or "").strip()
            if current == latest:
                continue
            flow_status = str(getattr(row, "flow_status") or "").strip()
            if (
                not refill_cleared_flow
                and field == "flow_date"
                and not current
                and (
                    flow_status in _CLEARED_FLOW_STATUSES
                    or bool(getattr(row, "flow_redetect", None))
                )
            ):
                continue
            days = {_upload_day(item) for item in owned if item.file_kind in group}
            days.discard(None)
            if current and current not in days:
                continue
            setattr(row, field, latest)
            touched.add(field)
        if touched:
            sync_derived_statuses(row, changed_fields=touched, preserve_flow_status=True)
            changed = True
    if changed:
        db.flush()
        if commit:
            db.commit()


def order_result_dates(db: Session, order_id: int) -> dict[str, str]:
    row = load_order(db, order_id)
    return {
        "affinity_date": row.affinity_date or "",
        "flow_date": row.flow_date or "",
        "affinity_status": row.affinity_status or "",
        "flow_status": row.flow_status or "",
        "status": row.status or "",
    }


def attach_latest_excel(db: Session, items: list[dict[str, Any]]) -> None:
    found = latest_files_by_order(db, [int(item["id"]) for item in items if item.get("id")])
    for item in items:
        markers = found.get(int(item["id"]), {}) if item.get("id") else {}
        for kind, key in _LIST_FILE_KEYS.items():
            item[key] = markers.get(kind)


def load_order(db: Session, row_id: int, *, lock: bool = False) -> _Order:
    stmt = select(_Order).where(_Order.id == row_id)
    row = db.scalar(stmt.with_for_update() if lock else stmt)
    if row is None:
        raise NotFoundError(MISSING_ROW)
    return row


def list_files(db: Session, order_id: int) -> list[dict[str, Any]]:
    load_order(db, order_id)
    rows = db.scalars(
        select(_File)
        .where(_File.order_id == order_id, _File.file_kind != AFFINITY_TOUCH_KIND)
        .order_by(_File.id)
    ).all()
    return [item.to_dict() for item in rows]


def stamp_affinity_touch(db: Session, row: _Order) -> None:
    """亲和力日期这次写成了新值：记下这个时刻，列表才能把这张工单推到最前。

    旧单没有这条记录，仍按已有的日期和亲和力结果上传时间排，不补历史名次。
    """
    db.flush()
    order_id = int(row.id)
    for item in db.scalars(
        select(_File).where(_File.order_id == order_id, _File.file_kind == AFFINITY_TOUCH_KIND)
    ).all():
        db.delete(item)
    db.flush()
    db.add(
        _File(
            order_id=order_id,
            file_kind=AFFINITY_TOUCH_KIND,
            original_name="affinity-touch",
            storage_path=AFFINITY_TOUCH_PATH,
            byte_size=0,
            created_at=now_local(),
        )
    )
    db.flush()


def normalize_channel(value: str | None) -> str | None:
    text = str(value or "").strip()
    if not text:
        return None
    if text not in CHANNEL_KINDS:
        raise ValueError("上传类型不正确")
    return text


def is_shared_result(kind: str | None) -> bool:
    """功能实验和蛋白亲和力大小表由全部编辑、PM、亲和力和流式实验员共同管理，包含旧的小表。"""
    return str(kind or "") in SHARED_RESULT_KINDS


def is_flow_result(kind: str | None) -> bool:
    """流式 PPT、流式 Excel：全部编辑或流式实验员可以上传和删除。"""
    return str(kind or "") in FLOW_RESULT_KINDS


def load_file(db: Session, file_id: int) -> _File:
    record = db.get(_File, file_id)
    if record is None or record.file_kind == AFFINITY_TOUCH_KIND:
        raise NotFoundError(MISSING_FILE)
    return record


def stored_file_kind(db: Session, file_id: int) -> str:
    return load_file(db, file_id).file_kind


def _batch_token(value: str | None) -> str:
    text = str(value or "").strip().lower()
    if not text:
        return secrets.token_hex(8)
    if _BATCH_TOKEN.fullmatch(text) is None:
        raise ValueError("上传批次不正确")
    return text


def _folder_label(value: str | None) -> str:
    text = str(value or "").replace("\\", "/").split("/")[0].strip()
    text = "".join(ch for ch in text if ch not in "/\\:\x00")
    if not text or text in {".", ".."}:
        return "文件夹"
    return text[:80]


def add_archive(
    db: Session,
    order_id: int,
    filename: str,
    content: bytes,
    uploaded_by: str | None = None,
    mime_type: str | None = None,
    channel: str | None = None,
    batch: str | None = None,
    folder_name: str | None = None,
) -> list[dict[str, Any]]:
    """存下 zip 或单个文件。再传一份另记一行，不删上一份。

    亲和力结果、流式结果会在对应日期还没手填时，把日期写成最新一次上传的那天。

    channel 为空时是抽屉验证文件，按后缀记 zip / abi / fast / table / clc / other，zip 会拆开。
    列表上的分组把这一份原样记成对应的 file_kind，不拆包，也不混进抽屉那一类。
    """
    name = upload_filename(filename)
    if not content:
        raise ValueError(f"{name}：文件内容为空")
    channel = normalize_channel(channel)
    suffix = Path(name).suffix.lower()
    limited = LIMITED_CHANNEL_SUFFIXES.get(channel or "")
    if channel and limited is not None and suffix not in limited:
        raise ValueError(LIMITED_CHANNEL_MESSAGE[channel])
    if channel in EXCEL_CHANNEL_KINDS:
        content = decrypt_office_bytes(db, content, suffix, must_unlock=True)
    elif channel == FLOW_PPT_KIND:
        content = decrypt_office_bytes(db, content, suffix, must_unlock=False)
    is_archive = channel is None and suffix == ARCHIVE_SUFFIX
    members = _archive_members(content) if is_archive else []
    outer_kind = channel or (ARCHIVE_KIND if is_archive else _kind_for_name(name))
    if channel == FLOW_PPT_KIND:
        # 可能触发队列重排，和批量保存一样先按主键锁队列，再锁单行。
        lock_queue(db, _Order)
    row = load_order(db, order_id, lock=True)
    actor = (uploaded_by or "").strip() or None
    order_part = safe_path_part(row.synthesis_order_id, "工单号")
    if channel == AFFINITY_RAW_KIND:
        token = _batch_token(batch)
        folder = f"synthesis_progress/{order_part}/{token}/{_folder_label(folder_name)}/{secrets.token_hex(4)}"
    else:
        token = secrets.token_hex(8)
        folder = f"synthesis_progress/{order_part}/{token}"
    written: list[Path] = []
    try:
        if is_archive:
            db.add(_File(
                order_id=row.id,
                file_kind=_require_kind(outer_kind),
                original_name=name,
                storage_path=_write_stored(f"{folder}.zip", content, written),
                mime_type=(mime_type or "").strip() or "application/zip",
                byte_size=len(content),
                uploaded_by=actor,
            ))
        else:
            db.add(_File(
                order_id=row.id,
                file_kind=_require_kind(outer_kind),
                original_name=name,
                storage_path=_write_stored(f"{folder}{suffix}", content, written),
                mime_type=(mime_type or "").strip() or None,
                byte_size=len(content),
                uploaded_by=actor,
            ))
        for index, (member_name, kind, data) in enumerate(members):
            member_suffix = Path(member_name).suffix.lower()
            db.add(_File(
                order_id=row.id,
                file_kind=_require_kind(channel or kind),
                original_name=member_name,
                storage_path=_write_stored(f"{folder}/{index:04d}{member_suffix}", data, written),
                mime_type=None,
                byte_size=len(data),
                uploaded_by=actor,
            ))
        db.flush()
        apply_upload_dates(db, [row])
        if channel == FLOW_PPT_KIND:
            if row.status == STATUS_CANCELLED:
                raise ValueError("已取消工单不可修改实验状态")
            row.flow_status = FLOW_PAGE_DONE
            row.flow_recheck = False
            # 有了新的流式日期就离开需重检。亲和力已完成时主状态才变成已完成；还没完成则不要写成已完成。
            if row.status != STATUS_COMPLETED:
                sync_derived_statuses(row, changed_fields={"flow_date", "flow_status"})
            if row.status == STATUS_COMPLETED:
                # 终态必须出队。这里不走 service.save，按同步改状态的同一条把队列号清掉并重编。
                from modules.discovery.synthesis_progress.service import settle_queue_after_sync

                settle_queue_after_sync(db, queue_locked=True)
        db.commit()
    except Exception:
        db.rollback()
        for path in written:
            path.unlink(missing_ok=True)
        raise
    return list_files(db, row.id)


def affinity_report_raw_notice(
    db: Session,
    order_id: int,
    channel: str | None,
    *,
    on: date | None = None,
) -> str | None:
    """新上传的亲和力报告若同单还没有原始数据，返回给当次上传人的提醒。

    2026-12-11 之前不提醒。不看历史报告，也不把提醒写进工单。
    """
    if channel != AFFINITY_RESULT_KIND:
        return None
    if (on or today_local()) < RAW_DATA_REMIND_FROM:
        return None
    found = db.scalar(
        select(_File.id)
        .where(_File.order_id == order_id, _File.file_kind == AFFINITY_RAW_KIND)
        .limit(1)
    )
    if found:
        return None
    return RAW_DATA_NOTICE


def with_raw_data_notice(
    payload: dict[str, Any],
    db: Session,
    order_id: int,
    channel: str | None,
    *,
    on: date | None = None,
) -> dict[str, Any]:
    notice = affinity_report_raw_notice(db, order_id, channel, on=on)
    if notice:
        payload["raw_data_notice"] = notice
    return payload


def upload_file(
    db: Session,
    order_id: int,
    upload: UploadFile,
    uploaded_by: str | None = None,
    channel: str | None = None,
    batch: str | None = None,
    folder_name: str | None = None,
) -> list[dict[str, Any]]:
    name = upload_filename(upload.filename)
    content = read_limited(upload, label=name)
    return add_archive(
        db,
        order_id,
        name,
        content,
        uploaded_by=uploaded_by,
        mime_type=upload.content_type,
        channel=channel,
        batch=batch,
        folder_name=folder_name,
    )


def delete_file(db: Session, file_id: int) -> list[dict[str, Any]]:
    record = db.get(_File, file_id)
    if record is None:
        raise NotFoundError(MISSING_FILE)
    order = load_order(db, record.order_id, lock=True)
    if record.file_kind == AFFINITY_RAW_KIND:
        targets = _raw_folder_mates(db, record) or [record]
    else:
        targets = [record]
        if str(record.storage_path or "").lower().endswith(ARCHIVE_SUFFIX):
            prefix = _package_prefix(record.storage_path)
            siblings = db.scalars(select(_File).where(_File.order_id == order.id, _File.id != record.id)).all()
            targets.extend(item for item in siblings if str(item.storage_path).startswith(prefix))
    paths = [item.storage_path for item in targets]
    for item in targets:
        db.delete(item)
    db.commit()
    unlink_stored(paths)
    return list_files(db, order.id)


def file_download(db: Session, file_id: int) -> tuple[Path, str]:
    record = db.get(_File, file_id)
    if record is None:
        raise NotFoundError(MISSING_FILE)
    path = _full_path(record.storage_path)
    if not path.is_file():
        raise NotFoundError(MISSING_FILE)
    return path, record.original_name


def open_client_file(db: Session, file_id: int) -> tuple[Path, str, Path | None]:
    """仅页面预览时解密。Excel 仍是密文就不交给预览器。第三个值是用完要删的临时文件。"""
    record = load_file(db, file_id)
    path, name = file_download(db, file_id)
    suffix = Path(name).suffix.lower()
    excel = record.file_kind in EXCEL_CHANNEL_KINDS or suffix in _EXCEL_SUFFIXES
    ppt = record.file_kind == FLOW_PPT_KIND or suffix in _PPT_SUFFIXES
    if not excel and not ppt:
        return path, name, None
    fd, temp_name = tempfile.mkstemp(prefix="synthesis-serve-", suffix=suffix or ".bin")
    os.close(fd)
    dest = Path(temp_name)
    try:
        shutil.copyfile(path, dest)
        decrypt_upload_file_if_available(db, dest)
        still = office_still_encrypted(db, dest)
        unlocked = still is False or (still is None and _looks_like_office(dest.read_bytes(), suffix))
        if excel and not unlocked:
            dest.unlink(missing_ok=True)
            raise ValueError(DECRYPT_FAILED)
        if ppt and still is True:
            dest.unlink(missing_ok=True)
            return path, name, None
        return dest, name, dest
    except ValueError:
        dest.unlink(missing_ok=True)
        raise
    except Exception:
        dest.unlink(missing_ok=True)
        if excel:
            raise ValueError(DECRYPT_FAILED) from None
        return path, name, None


def remove_order_files(db: Session, order_id: int) -> list[str]:
    """删工单前先摘掉附件行。外键是 NO ACTION，不摘会删不掉工单。"""
    rows = list(db.scalars(select(_File).where(_File.order_id == order_id)).all())
    paths = [row.storage_path for row in rows]
    for row in rows:
        db.delete(row)
    return paths


def unlink_stored(paths: list[str]) -> None:
    for storage in paths:
        if str(storage or "").replace("\\", "/") == AFFINITY_TOUCH_PATH:
            continue
        try:
            _full_path(storage).unlink(missing_ok=True)
        except ValueError:
            continue
