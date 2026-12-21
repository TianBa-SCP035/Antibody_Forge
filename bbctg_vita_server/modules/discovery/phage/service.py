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
from sqlalchemy.orm.attributes import set_committed_value

from core.config import get_settings
from core.errors import ConflictError, NotFoundError
from models.discovery import DiscoveryPhage, DiscoveryWorkbench
from models.molecular_cell import MolecularLibraryOrder
from models.system import SysOperationLog, SysOperationLogItem
from utils.batch_save import CONFLICT_MESSAGE
from utils.model_fields import clean_field, model_fields
from utils.uploads import contained_path, read_limited, upload_filename

DOCUMENTS = (".xls", ".xlsx", ".xlsm", ".xlsb", ".pdf", ".jpg", ".jpeg", ".png", ".gif",
             ".bmp", ".webp", ".tif", ".tiff", ".heic", ".avif")
FASTA = (".fasta", ".fa", ".fna", ".faa", ".fas", ".ffn", ".frn")
ARCHIVES = (".zip", ".rar", ".7z", ".tar", ".gz", ".tgz", ".bz2", ".tbz2",
            ".xz", ".txz", ".zst", ".lz", ".lzma", ".cab")
EXTENSIONS = {
    "detection_qc": DOCUMENTS + ARCHIVES,
    "sequencing_qc": (".spf", ".txt", ".clc") + FASTA + ARCHIVES,
    "ngs_qc": DOCUMENTS + (".gel",) + FASTA + ARCHIVES,
}
MAX_FILES = 20
PROJECT_STATUSES = ("未开始", "进行中", "项目结题-送测单克隆", "项目结题-送测NGS", "项目结题")
FIELDS = model_fields(DiscoveryPhage, readonly=("source_library_order_id", "display_handoff_status", *EXTENSIONS))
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


def _resolve_legacy_status(db: Session, rows: list[DiscoveryPhage]) -> None:
    """旧记录没有状态，只按成功的展开创建日志识别，读取时不回写业务行。"""
    legacy = {str(row.id): row for row in rows if row.display_handoff_status is None}
    if not legacy:
        return
    expanded = set(db.scalars(
        select(SysOperationLogItem.entity_id)
        .join(SysOperationLog, SysOperationLog.id == SysOperationLogItem.log_id)
        .where(
            SysOperationLogItem.table_name == DiscoveryPhage.__tablename__,
            SysOperationLogItem.change_type == "create",
            SysOperationLogItem.entity_id.in_(legacy.keys()),
            SysOperationLog.operation_name == "展开并新增噬菌体记录",
            SysOperationLog.result == "success",
        )
    ))
    for key, row in legacy.items():
        set_committed_value(row, "display_handoff_status", "expanded" if key in expanded else "pending")


def _record(row: DiscoveryPhage) -> dict:
    result = {key: str(getattr(row, key) or "") for key in FIELDS}
    result["display_handoff_status"] = row.display_handoff_status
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
    rows = list(db.scalars(select(DiscoveryPhage).order_by(DiscoveryPhage.id.desc())))
    _resolve_legacy_status(db, rows)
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
    if row.source_library_order_id:
        source_id = db.scalar(select(MolecularLibraryOrder.source_discovery_id).where(
            MolecularLibraryOrder.library_order_id == row.source_library_order_id,
        ))
        if not source_id:
            return {"item": None, "message": "未找到关联工单的发现安排"}
    elif row.library_code:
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


def create_from_workbench(db: Session, source: DiscoveryWorkbench, library: MolecularLibraryOrder) -> None:
    """随展示工单一起提交，只保存工作台六项快照和内部关联。"""
    from modules.molecular_cell.transfection.service import infer_target_type

    db.add(DiscoveryPhage(
        source_library_order_id=library.library_order_id,
        project_code=(source.project_code or "").strip(),
        target_name=source.target_name,
        target_type=infer_target_type(db, source.target_codes),
        pm=source.pm,
        mouse_strain=source.mouse_strain,
        harvest_date=source.harvest_date,
        created_by=library.created_by,
    ))


def fill_from_library(row: DiscoveryPhage, library: MolecularLibraryOrder) -> None:
    """只回填本工单的三项建库信息，重复交接时不以空值清除已有内容。"""
    if code := (library.library_code or "").strip():
        row.library_code = code
    if size := (library.effective_library_size or "").strip():
        row.effective_library_size = size
    if library.received_on:
        row.library_completed_at = datetime.combine(library.received_on, datetime.min.time())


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
    _resolve_legacy_status(db, [row])
    if _record(row)["revision"] != revision:
        raise ConflictError(CONFLICT_MESSAGE)
    return row, removals


def handoff_display(
    db: Session, record_id: int, revision: str, created_by: str, scope: frozenset[str] | None,
) -> dict:
    """锁定当前记录，展示工单、关联和交接状态一起提交。"""
    from modules.molecular_cell.library_orders import service as library_service

    row, _ = _checked_source(db, record_id, revision, "{}")
    if row.display_handoff_status == "expanded":
        raise ValueError("记录展开生成的记录不能交接至噬菌体展示")
    order, created = library_service.handoff_from_phage(db, row, created_by, scope)
    row.source_library_order_id = order.library_order_id
    row.display_handoff_status = "done"
    result = {"record": _record(row), "created": created, "library_order_id": order.library_order_id}
    db.commit()
    return result


def handoff_ngs(
    db: Session, record_id: int, revision: str, sample: dict[str, str | list[str]], created_by: str,
    *, scope: frozenset[str] | None, sample_only: bool,
) -> dict:
    """只接收样品表单字段，按文库构建的保存规则新建工单，不改原记录。"""
    from modules.molecular_cell.library_orders import service as library_service

    row, _ = _checked_source(db, record_id, revision, "{}")
    if row.display_handoff_status not in ("done", "expanded"):
        raise ValueError("请先交接至噬菌体展示")
    fields = library_service.PHAGE_NGS_SAMPLE_FIELDS
    if sample.keys() - fields - {"target_codes"} or not isinstance(sample.get("target_codes", []), list):
        raise ValueError("噬菌体样品表单包含无效字段")
    if any(not isinstance(sample[key], str) for key in fields & sample.keys()):
        raise ValueError("样品字段格式不正确")
    missing = [label for key, label in library_service.PHAGE_NGS_SAMPLE_REQUIRED if not str(sample.get(key, "")).strip()]
    if missing:
        raise ValueError("请填写" + "、".join(missing))
    if len(sample["mouse_strain"]) > library_service.FIELDS["mouse_strain"].max_length:
        raise ValueError("小鼠品系不能超过 128 个字符")
    payload = {
        **sample,
        "build_type": library_service.BUILD_PHAGE_NGS,
        "source_experiment_type": "抗体发现",
        "sample_type": library_service.SAMPLE_PHAGE_PLASMID,
    }
    order = library_service.save(db, payload, created_by=created_by, scope=scope, sample_only=sample_only)
    return {"id": order["id"]}


def handoff_detection(db: Session, record_id: int, revision: str, data: dict[str, str], created_by: str) -> dict:
    """按当前版本交接至检测与合成，文件来源只认本条记录的单克隆测序质控。"""
    from modules.molecular_cell.detection_synthesis import service as detection

    row, _ = _checked_source(db, record_id, revision, "{}")
    if row.display_handoff_status not in ("done", "expanded"):
        raise ValueError("请先交接至噬菌体展示")
    values = {
        "project_code": row.project_code,
        "target_name": row.target_name or "",
        "pm": row.pm or "",
        "mouse_strain": row.mouse_strain or "",
        **data,
    }
    files = []
    if isinstance(row.sequencing_qc, list):
        files = [attachment(db, row.id, "sequencing_qc", index) for index in range(len(row.sequencing_qc))]
    return detection.create_from_phage(db, row.id, values, files, created_by)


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
    row = DiscoveryPhage(**values, created_by=created_by, display_handoff_status="expanded")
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


def delete_record(db: Session, record_id: int, revision: str) -> dict:
    """按列表版本删除单条记录，事务提交后再清理该记录的独立附件。"""
    row, _ = _checked_source(db, record_id, revision, "{}")
    paths = []
    for field in EXTENSIONS:
        files = getattr(row, field)
        if isinstance(files, list):
            paths.extend(contained_path(_root(), item["key"]) for item in files)
    db.delete(row)
    db.commit()
    for path in paths:
        try:
            path.unlink(missing_ok=True)
        except OSError:
            logging.getLogger(__name__).warning("清理噬菌体附件失败，记录 %s", record_id, exc_info=True)
    return {"id": record_id}


def _save(
    db: Session, row: DiscoveryPhage, uploads: dict[str, list[UploadFile]], removals: dict,
    *, copy_from: DiscoveryPhage | None = None,
) -> dict:
    saved: list[Path] = []
    discarded: list[Path] = []
    try:
        # 旧记录未改状态时，允许保留原来的自由文本。
        if row.project_status and row.project_status not in PROJECT_STATUSES:
            if inspect(row).attrs.project_status.history.has_changes():
                raise ValueError("项目运行状态只能选择：" + "、".join(PROJECT_STATUSES))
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
