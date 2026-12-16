"""噬菌体独立记录与附件归档。附件仅保存原文件，不解析或解压。"""

import json
from datetime import datetime
from pathlib import Path
from uuid import uuid4

from fastapi import UploadFile
from sqlalchemy import select
from sqlalchemy.orm import Session

from core.config import get_settings
from core.errors import NotFoundError
from models.discovery import DiscoveryPhage
from utils.model_fields import clean_field, model_fields
from utils.uploads import contained_path, read_limited, upload_filename

DOCUMENTS = (".xls", ".xlsx", ".xlsm", ".xlsb", ".pdf", ".jpg", ".jpeg", ".png", ".gif",
             ".bmp", ".webp", ".tif", ".tiff", ".heic", ".avif")
FASTA = (".fasta", ".fa", ".fna", ".faa", ".fas", ".ffn", ".frn")
ARCHIVES = (".zip", ".rar", ".7z", ".tar", ".gz", ".tgz", ".bz2", ".tbz2",
            ".xz", ".txz", ".zst", ".lz", ".lzma", ".cab")
EXTENSIONS = {
    "detection_qc": DOCUMENTS,
    "sequencing_qc": (".spf", ".txt", ".clc") + FASTA + ARCHIVES,
    "ngs_qc": DOCUMENTS + (".gel",) + FASTA + ARCHIVES,
}
MAX_FILES = 20
FIELDS = model_fields(DiscoveryPhage, readonly=tuple(EXTENSIONS))


def _root() -> Path:
    return get_settings().repository_root / "uploads" / "discovery_phage"


def _record(row: DiscoveryPhage) -> dict:
    result = {key: str(getattr(row, key) or "") for key in FIELDS}
    files = {}
    for key in EXTENSIONS:
        entries = getattr(row, key)
        if isinstance(entries, str):
            result[key] = entries
        else:
            files[key] = [item["name"] for item in entries or []]
    return {"id": row.id, **result, "files": files}


def list_records(db: Session) -> dict:
    rows = db.scalars(select(DiscoveryPhage).order_by(DiscoveryPhage.id.desc()))
    return {
        "items": [_record(row) for row in rows],
        "upload": {"extensions": EXTENSIONS, "max_bytes": get_settings().upload_max_bytes, "max_files": MAX_FILES},
    }


def _fields(payload: str) -> dict:
    try:
        data = json.loads(payload)
    except json.JSONDecodeError as exc:
        raise ValueError("表单格式不正确") from exc
    if not isinstance(data, dict) or data.keys() - FIELDS.keys():
        raise ValueError("表单包含无效字段")
    values = {}
    for key, value in data.items():
        if not isinstance(value, str):
            raise ValueError(f"{FIELDS[key].label}格式不正确")
        if key == "panning_time":
            try:
                values[key] = datetime.strptime(value, "%Y-%m-%d %H:%M:%S") if value else None
            except ValueError as exc:
                raise ValueError("淘洗时间格式应为 YYYY-MM-DD HH:mm:ss") from exc
        else:
            values[key] = clean_field(FIELDS[key], value)
    if not values.get("project_code"):
        raise ValueError("请填写项目编号")
    return values


def create_record(db: Session, payload: str, uploads: dict[str, list[UploadFile]], created_by: str) -> dict:
    row = DiscoveryPhage(**_fields(payload), created_by=created_by)
    saved: list[Path] = []
    try:
        for field, files in uploads.items():
            if len(files) > MAX_FILES:
                raise ValueError(f"每列最多上传 {MAX_FILES} 个附件")
            entries = []
            for file in files:
                name = upload_filename(file.filename)
                if Path(name).suffix.lower() not in EXTENSIONS[field]:
                    raise ValueError(f"不支持的附件格式：{name}")
                content = read_limited(file, label=name)
                if not content:
                    raise ValueError(f"不能上传空文件：{name}")
                path = _root() / uuid4().hex
                path.parent.mkdir(parents=True, exist_ok=True)
                with path.open("xb") as stream:
                    saved.append(path)
                    stream.write(content)
                entries.append({"name": name, "key": path.name, "size": len(content)})
            setattr(row, field, entries)
        db.add(row)
        db.flush()
        result = _record(row)
        db.commit()
        return result
    except Exception:
        db.rollback()
        for path in saved:
            path.unlink(missing_ok=True)
        raise


def attachment(db: Session, record_id: int, field: str, index: int) -> tuple[Path, str]:
    row = db.get(DiscoveryPhage, record_id)
    files = getattr(row, field) if row and field in EXTENSIONS else None
    if not isinstance(files, list) or not 0 <= index < len(files):
        raise NotFoundError("附件不存在")
    item = files[index]
    path = contained_path(_root(), item["key"])
    if not path.is_file():
        raise NotFoundError("附件不存在")
    return path, item["name"]
