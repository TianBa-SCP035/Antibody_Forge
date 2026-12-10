"""合成与验证抽屉的验证文件。zip 规则与检测测序文件相同，再传一份另留一份。"""

import io
import secrets
import shutil
import tempfile
import zipfile
import zlib
from pathlib import Path, PurePosixPath
from typing import Any

from fastapi import UploadFile
from sqlalchemy import select
from sqlalchemy.orm import Session

from core.config import get_settings
from core.errors import NotFoundError
from integrations.drm_service import decrypt_upload_file_if_available
from models.discovery import DiscoverySynthesisFile, DiscoverySynthesisOrder
from utils.uploads import contained_path, read_limited, safe_path_part, upload_filename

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
FLOW_RESULT_KINDS = frozenset({"flow_ppt", "flow_excel"})
FULL_EDIT_KINDS = frozenset({"func_exp", "affinity_bulk", "affinity_small"})
CHANNEL_KINDS = FULL_EDIT_KINDS | FLOW_RESULT_KINDS | {AFFINITY_RESULT_KIND}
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


def _write_stored(relative: str, content: bytes, written: list[Path]) -> str:
    storage_path = f"/{relative.lstrip('/')}"
    path = _full_path(storage_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(content)
    written.append(path)
    return storage_path


def decrypt_affinity_excel(db: Session, content: bytes, suffix: str) -> bytes:
    """亲和力结果 Excel 先按现有 DRM 解密，再拿盘上的字节去存。

    解密没开、文件已是明文，或解密失败时，仍返回盘上的字节，不挡上传。
    """
    temp_dir = Path(tempfile.mkdtemp(prefix="synthesis-affinity-excel-"))
    path = temp_dir / f"upload{suffix or '.xlsx'}"
    try:
        path.write_bytes(content)
        decrypt_upload_file_if_available(db, path)
        return path.read_bytes()
    finally:
        shutil.rmtree(temp_dir, ignore_errors=True)


def latest_excel_by_order(db: Session, order_ids: list[int]) -> dict[int, dict[str, Any] | None]:
    """每张工单最新一份亲和力结果 Excel。没有就是 None。不是数据库列。"""
    ids = list(dict.fromkeys(int(item) for item in order_ids if item))
    found: dict[int, dict[str, Any] | None] = {item: None for item in ids}
    if not ids:
        return found
    rows = db.scalars(
        select(_File)
        .where(_File.order_id.in_(ids), _File.file_kind == AFFINITY_RESULT_KIND)
        .order_by(_File.id.desc())
    ).all()
    for record in rows:
        if found.get(record.order_id) is not None:
            continue
        found[record.order_id] = {
            "id": record.id,
            "original_name": record.original_name,
            "mime_type": record.mime_type or "",
        }
    return found


def attach_latest_excel(db: Session, items: list[dict[str, Any]]) -> None:
    found = latest_excel_by_order(db, [int(item["id"]) for item in items if item.get("id")])
    for item in items:
        item["affinity_excel_file"] = found.get(int(item["id"])) if item.get("id") else None


def load_order(db: Session, row_id: int, *, lock: bool = False) -> _Order:
    stmt = select(_Order).where(_Order.id == row_id)
    row = db.scalar(stmt.with_for_update() if lock else stmt)
    if row is None:
        raise NotFoundError(MISSING_ROW)
    return row


def list_files(db: Session, order_id: int) -> list[dict[str, Any]]:
    load_order(db, order_id)
    rows = db.scalars(select(_File).where(_File.order_id == order_id).order_by(_File.id)).all()
    return [item.to_dict() for item in rows]


def normalize_channel(value: str | None) -> str | None:
    text = str(value or "").strip()
    if not text:
        return None
    if text not in CHANNEL_KINDS:
        raise ValueError("上传类型不正确")
    return text


def requires_full_edit(kind: str | None) -> bool:
    """功能实验、蛋白亲和力（大体积、小体积）只有全部编辑能上传和删除。"""
    return str(kind or "") in FULL_EDIT_KINDS


def is_flow_result(kind: str | None) -> bool:
    """流式 PPT、流式 Excel：全部编辑或流式实验员可以上传和删除。"""
    return str(kind or "") in FLOW_RESULT_KINDS


def load_file(db: Session, file_id: int) -> _File:
    record = db.get(_File, file_id)
    if record is None:
        raise NotFoundError(MISSING_FILE)
    return record


def stored_file_kind(db: Session, file_id: int) -> str:
    return load_file(db, file_id).file_kind


def add_archive(
    db: Session,
    order_id: int,
    filename: str,
    content: bytes,
    uploaded_by: str | None = None,
    mime_type: str | None = None,
    channel: str | None = None,
) -> list[dict[str, Any]]:
    """存下 zip 或单个文件。再传一份另记一行，不删上一份，也不改工单上的其他字段。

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
    if channel == AFFINITY_RESULT_KIND:
        content = decrypt_affinity_excel(db, content, suffix)
    is_archive = channel is None and suffix == ARCHIVE_SUFFIX
    members = _archive_members(content) if is_archive else []
    outer_kind = channel or (ARCHIVE_KIND if is_archive else _kind_for_name(name))
    row = load_order(db, order_id, lock=True)
    actor = (uploaded_by or "").strip() or None
    token = secrets.token_hex(8)
    folder = f"synthesis_progress/{safe_path_part(row.synthesis_order_id, '工单号')}/{token}"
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
        db.commit()
    except Exception:
        db.rollback()
        for path in written:
            path.unlink(missing_ok=True)
        raise
    return list_files(db, row.id)


def upload_file(
    db: Session,
    order_id: int,
    upload: UploadFile,
    uploaded_by: str | None = None,
    channel: str | None = None,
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
    )


def delete_file(db: Session, file_id: int) -> list[dict[str, Any]]:
    record = db.get(_File, file_id)
    if record is None:
        raise NotFoundError(MISSING_FILE)
    order = load_order(db, record.order_id, lock=True)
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


def remove_order_files(db: Session, order_id: int) -> list[str]:
    """删工单前先摘掉附件行。外键是 NO ACTION，不摘会删不掉工单。"""
    rows = list(db.scalars(select(_File).where(_File.order_id == order_id)).all())
    paths = [row.storage_path for row in rows]
    for row in rows:
        db.delete(row)
    return paths


def unlink_stored(paths: list[str]) -> None:
    for storage in paths:
        try:
            _full_path(storage).unlink(missing_ok=True)
        except ValueError:
            continue
