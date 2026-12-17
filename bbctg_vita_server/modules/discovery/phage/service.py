"""噬菌体独立记录与附件归档。附件仅保存原文件，不解析或解压。"""

import json
import logging
from dataclasses import replace
from datetime import datetime
from hashlib import sha256
from pathlib import Path
from shutil import copyfileobj
from uuid import uuid4

from fastapi import UploadFile
from sqlalchemy import inspect, select
from sqlalchemy.orm import Session

from core.config import get_settings
from core.errors import ConflictError, NotFoundError
from models.discovery import DiscoveryPhage, DiscoveryWorkbench
from models.molecular_cell import MolecularLibraryOrder
from utils.batch_save import CONFLICT_MESSAGE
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
PHAGE_PROJECT_CODE = replace(FIELDS["project_code"], label="来源")
WORKBENCH_DETAIL_FIELDS = (
    "project_code", "experiment_id", "pm", "study_type", "target_name", "target_codes",
    "mouse_strain_category", "mouse_strain", "cage_position", "mouse_count", "mouse_nos",
    "screening_methods", "immune_antigen", "screening_antigen", "prior_screening",
    "serum_titer", "positive_cell_count", "target_batch_no", "plate_nos",
    "harvest_date", "boost_date", "immune_owner", "cell_collector", "boost_antigen", "boost_cells", "remark",
)


def _root() -> Path:
    return get_settings().repository_root / "uploads" / "discovery_phage"


def _record(row: DiscoveryPhage) -> dict:
    result = {key: str(getattr(row, key) or "") for key in FIELDS}
    files = {}
    keys = {}
    for key in EXTENSIONS:
        entries = getattr(row, key)
        if isinstance(entries, str):
            result[key] = entries
        else:
            files[key] = [item["name"] for item in entries or []]
            keys[key] = [item["key"] for item in entries or []]
    # 同名附件替换也算变更，存储键不下发到浏览器。
    revision = sha256(json.dumps([row.id, result, keys], sort_keys=True).encode()).hexdigest()
    return {"id": row.id, **result, "files": files, "revision": revision}


def list_records(db: Session) -> dict:
    rows = db.scalars(select(DiscoveryPhage).order_by(DiscoveryPhage.id.desc()))
    return {
        "items": [_record(row) for row in rows],
        "upload": {"extensions": EXTENSIONS, "max_bytes": get_settings().upload_max_bytes, "max_files": MAX_FILES},
    }


def workbench_detail(db: Session, record_id: int) -> dict:
    """优先按建库工单定位来源；无来源时只认项目编号唯一匹配的安排。"""
    row = db.get(DiscoveryPhage, record_id)
    if row is None:
        raise NotFoundError("噬菌体记录不存在")
    source_id = None
    if row.library_code:
        source_id = db.scalar(select(MolecularLibraryOrder.source_discovery_id).where(
            MolecularLibraryOrder.library_code == row.library_code,
        ))
    query = select(DiscoveryWorkbench)
    if row.project_code:
        query = query.where(DiscoveryWorkbench.project_code == row.project_code)
    if source_id:
        query = query.where(DiscoveryWorkbench.discovery_id == source_id)
    elif not row.project_code:
        return {"item": None, "message": "未填写「来源」，也未关联发现安排"}
    matches = db.scalars(query.limit(2)).all()
    if not matches:
        return {"item": None, "message": "未找到匹配的发现安排"}
    if len(matches) > 1:
        return {"item": None, "message": "该项目有多条发现安排，请核对建库编号"}
    data = matches[0].to_dict()
    return {"item": {key: data[key] for key in WORKBENCH_DETAIL_FIELDS}}


def prepare_from_library(db: Session, library: MolecularLibraryOrder) -> tuple[DiscoveryPhage, list[str]]:
    """预检和提交都从来源安排取值，确认前不把记录加入会话。"""
    from modules.molecular_cell.transfection.service import infer_target_type

    source = db.scalar(
        select(DiscoveryWorkbench).where(DiscoveryWorkbench.discovery_id == library.source_discovery_id)
    )
    missing = [] if source else ["来源发现安排"]
    row = DiscoveryPhage(
        library_code=(library.library_code or "").strip() or None,
        effective_library_size=(library.effective_library_size or "").strip() or None,
        library_completed_at=datetime.combine(library.received_on, datetime.min.time()) if library.received_on else None,
        project_code=(source.project_code or "").strip() if source else "",
        target_name=source.target_name if source else None,
        target_type=infer_target_type(db, source.target_codes) if source else None,
        pm=source.pm if source else None,
        mouse_strain=source.mouse_strain if source else None,
        harvest_date=source.harvest_date if source else None,
    )
    if row.library_completed_at is None:
        missing.append("交接日期（建库完成时间）")
    for key in ("project_code", "target_name", "target_type", "pm", "mouse_strain", "harvest_date"):
        if not str(getattr(row, key) or "").strip():
            missing.append(FIELDS[key].label)
            if key != "project_code":
                setattr(row, key, None)
    return row, missing


def _fields(payload: str) -> dict:
    try:
        data = json.loads(payload)
    except json.JSONDecodeError as exc:
        raise ValueError("表单格式不正确") from exc
    if not isinstance(data, dict) or data.keys() - FIELDS.keys():
        raise ValueError("表单包含无效字段")
    values = {}
    for key, value in data.items():
        field = PHAGE_PROJECT_CODE if key == "project_code" else FIELDS[key]
        if not isinstance(value, str):
            raise ValueError(f"{field.label}格式不正确")
        if key in ("library_completed_at", "panning_time"):
            try:
                values[key] = datetime.strptime(value, "%Y-%m-%d %H:%M:%S") if value else None
            except ValueError as exc:
                raise ValueError(f"{field.label}格式应为 YYYY-MM-DD HH:mm:ss") from exc
        else:
            values[key] = clean_field(field, value)
    return values


def create_record(db: Session, payload: str, uploads: dict[str, list[UploadFile]], created_by: str) -> dict:
    values = _fields(payload)
    if not values.get("project_code"):
        raise ValueError(f"请填写{PHAGE_PROJECT_CODE.label}")
    return _save(db, DiscoveryPhage(**values, created_by=created_by), uploads, {})


def _checked_source(
    db: Session, record_id: int, revision: str, removed: str,
) -> tuple[DiscoveryPhage, dict]:
    try:
        removals = json.loads(removed)
    except json.JSONDecodeError as exc:
        raise ValueError("附件移除清单格式不正确") from exc
    if not isinstance(removals, dict) or removals.keys() - EXTENSIONS.keys():
        raise ValueError("附件移除清单格式不正确")
    row = db.scalar(select(DiscoveryPhage).where(DiscoveryPhage.id == record_id).with_for_update())
    if row is None:
        raise NotFoundError("噬菌体记录不存在")
    if _record(row)["revision"] != revision:
        raise ConflictError(CONFLICT_MESSAGE)
    return row, removals


def expand_record(
    db: Session, record_id: int, revision: str, payload: str, uploads: dict[str, list[UploadFile]],
    removed: str, created_by: str,
) -> dict:
    """以指定版本的记录为底稿，另存新行和独立附件。"""
    changes = _fields(payload)
    source, removals = _checked_source(db, record_id, revision, removed)
    values = {key: getattr(source, key) for key in FIELDS}
    values.update(changes)
    if not values.get("project_code"):
        raise ValueError(f"请填写{PHAGE_PROJECT_CODE.label}")
    row = DiscoveryPhage(**values, created_by=created_by)
    return _save(db, row, uploads, removals, copy_from=source)


def update_record(
    db: Session, record_id: int, revision: str, payload: str, uploads: dict[str, list[UploadFile]], removed: str,
) -> dict:
    values = _fields(payload)
    row, removals = _checked_source(db, record_id, revision, removed)
    if "project_code" in values and not values["project_code"]:
        if row.project_code:
            raise ValueError(f"请填写{PHAGE_PROJECT_CODE.label}")
        # 允许交接时已缺项目编号的记录先补其他字段。
        values["project_code"] = ""
    for key, value in values.items():
        setattr(row, key, value)
    return _save(db, row, uploads, removals)


def _save(
    db: Session, row: DiscoveryPhage, uploads: dict[str, list[UploadFile]], removals: dict,
    *, copy_from: DiscoveryPhage | None = None,
) -> dict:
    saved: list[Path] = []
    discarded: list[Path] = []
    try:
        # 旧记录未改状态时，允许保留原来的自由文本。
        if row.project_status and row.project_status not in ("进行中", "已完成", "未开始"):
            if inspect(row).attrs.project_status.history.has_changes():
                raise ValueError("项目运行状态只能选择「进行中」「已完成」或「未开始」")
        for field in EXTENSIONS:
            files = uploads.get(field, [])
            indices = removals.get(field, [])
            original = getattr(copy_from if copy_from is not None else row, field)
            existing = original if isinstance(original, list) else []
            if not isinstance(indices, list) or any(type(i) is not int or not 0 <= i < len(existing) for i in indices):
                raise ValueError("附件移除清单格式不正确")
            if not files and not indices and not (copy_from is not None and existing):
                if copy_from is not None and isinstance(original, str):
                    setattr(row, field, original)
                continue
            entries = [item for i, item in enumerate(existing) if i not in indices]
            if len(entries) + len(files) > MAX_FILES:
                raise ValueError(f"每列最多上传 {MAX_FILES} 个附件")
            if copy_from is None:
                discarded.extend(contained_path(_root(), existing[i]["key"]) for i in set(indices))
            else:
                # 仅复制保留项，避免任一记录移除附件后影响另一条记录。
                for index, item in enumerate(entries):
                    source = contained_path(_root(), item["key"])
                    if not source.is_file():
                        raise ValueError(f"原附件不存在，请移除后重试：{item['name']}")
                    path = _root() / uuid4().hex
                    with source.open("rb") as reader, path.open("xb") as writer:
                        saved.append(path)
                        copyfileobj(reader, writer)
                    entries[index] = {**item, "key": path.name}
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
    except Exception:
        db.rollback()
        for path in saved:
            path.unlink(missing_ok=True)
        raise
    for path in discarded:
        try:
            path.unlink(missing_ok=True)
        except OSError:
            logging.getLogger(__name__).warning("清理噬菌体旧附件失败，记录 %s", row.id, exc_info=True)
    return result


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
