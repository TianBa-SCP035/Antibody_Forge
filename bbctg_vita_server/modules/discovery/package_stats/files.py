"""分包统计材料信息附件：按行存原名、路径、大小和上传人。"""

from __future__ import annotations

import secrets
from pathlib import Path

from fastapi import UploadFile
from sqlalchemy import select
from sqlalchemy.orm import Session

from core.config import get_settings
from core.errors import NotFoundError
from models.discovery import TargetProjectStatistics, TargetProjectStatisticsFile
from utils.uploads import contained_path, read_limited, upload_filename

MISSING_ROW = "没有这条分包统计"
MISSING_FILE = "材料信息不存在"


def _uploads_root() -> Path:
    return Path(get_settings().repository_root) / "uploads"


def _full_path(storage_path: str) -> Path:
    return contained_path(_uploads_root(), storage_path)


def _get_row(db: Session, row_id: int) -> TargetProjectStatistics:
    row = db.get(TargetProjectStatistics, row_id)
    if row is None:
        raise NotFoundError(MISSING_ROW)
    return row


def list_files(db: Session, stats_id: int) -> list[dict]:
    rows = db.scalars(
        select(TargetProjectStatisticsFile)
        .where(TargetProjectStatisticsFile.stats_id == stats_id)
        .order_by(TargetProjectStatisticsFile.id)
    ).all()
    return [row.to_dict() for row in rows]


def grouped(db: Session, stats_ids: list[int]) -> dict[int, list[dict]]:
    grouped_files: dict[int, list[dict]] = {int(stats_id): [] for stats_id in stats_ids}
    if not stats_ids:
        return grouped_files
    rows = db.scalars(
        select(TargetProjectStatisticsFile)
        .where(TargetProjectStatisticsFile.stats_id.in_(stats_ids))
        .order_by(TargetProjectStatisticsFile.id)
    ).all()
    for row in rows:
        grouped_files.setdefault(int(row.stats_id), []).append(row.to_dict())
    return grouped_files


def upload_file(
    db: Session,
    stats_id: int,
    upload: UploadFile,
    uploaded_by: str | None = None,
) -> list[dict]:
    name = upload_filename(upload.filename)
    content = read_limited(upload, label=name)
    row = _get_row(db, stats_id)
    suffix = Path(name).suffix
    storage_path = f"/package-stats/{row.id}/{secrets.token_hex(8)}{suffix}"
    path = _full_path(storage_path)
    record = TargetProjectStatisticsFile(
        stats_id=row.id,
        original_name=name,
        storage_path=storage_path,
        mime_type=(upload.content_type or "").strip() or None,
        byte_size=len(content),
        uploaded_by=(uploaded_by or "").strip() or None,
    )
    db.add(record)
    path.parent.mkdir(parents=True, exist_ok=True)
    try:
        path.write_bytes(content)
        db.commit()
    except Exception:
        db.rollback()
        path.unlink(missing_ok=True)
        raise
    return list_files(db, row.id)


def delete_file(db: Session, file_id: int) -> list[dict]:
    record = db.get(TargetProjectStatisticsFile, file_id)
    if record is None:
        raise NotFoundError(MISSING_FILE)
    stats_id = int(record.stats_id)
    storage_path = record.storage_path
    db.delete(record)
    db.commit()
    try:
        _full_path(storage_path).unlink(missing_ok=True)
    except ValueError:
        pass
    return list_files(db, stats_id)


def file_download(db: Session, file_id: int) -> tuple[Path, str]:
    record = db.get(TargetProjectStatisticsFile, file_id)
    if record is None:
        raise NotFoundError(MISSING_FILE)
    path = _full_path(record.storage_path)
    if not path.is_file():
        raise NotFoundError(MISSING_FILE)
    return path, record.original_name
