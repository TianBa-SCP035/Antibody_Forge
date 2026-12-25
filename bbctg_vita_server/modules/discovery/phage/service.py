"""噬菌体来源、文库构建数据和产生数据。附件仅保存原文件，不解析或解压。"""

from __future__ import annotations

import json
import logging
from dataclasses import replace
from datetime import datetime
from decimal import Decimal, InvalidOperation
from hashlib import sha256
from pathlib import Path
from uuid import uuid4

from fastapi import UploadFile
from sqlalchemy import inspect, select
from sqlalchemy.orm import Session
from sqlalchemy.orm.attributes import set_committed_value

from core.config import get_settings
from core.errors import BusinessError, ConflictError, NotFoundError
from models.discovery import DiscoveryPhage, DiscoveryPhageLibrary, DiscoveryPhageSource, DiscoveryWorkbench
from models.molecular_cell import MolecularLibraryOrder
from models.system import SysOperationLog, SysOperationLogItem
from utils.batch_save import CONFLICT_MESSAGE
from utils.model_fields import clean_field, model_fields
from utils.normalize import split_tokens
from utils.uploads import contained_path, read_limited, upload_filename

DOCUMENTS = (".xls", ".xlsx", ".xlsm", ".xlsb", ".pdf", ".jpg", ".jpeg", ".png", ".gif",
             ".bmp", ".webp", ".tif", ".tiff", ".heic", ".avif")
FASTA = (".fasta", ".fa", ".fna", ".faa", ".fas", ".ffn", ".frn")
ARCHIVES = (".zip", ".rar", ".7z", ".tar", ".gz", ".tgz", ".bz2", ".tbz2",
            ".xz", ".txz", ".zst", ".lz", ".lzma", ".cab")
EXTENSIONS = {
    "detection_qc": DOCUMENTS + ARCHIVES,
    "sequencing_qc": (".spf", ".txt", ".clc") + FASTA + ARCHIVES,
}
RETIRED_FIELDS = ("ngs_round", "ngs_qc")
PHAGE_CODE_DUPLICATE = "phage_code_duplicate"
PHAGE_CODE_MISMATCH = "phage_code_mismatch"
MAX_FILES = 20
PROJECT_STATUSES = ("未开始", "进行中", "项目结题-送测单克隆", "项目结题-送测NGS", "项目结题")
SOURCE_FIELDS = ("project_code", "target_name", "target_type", "pm", "mouse_strain", "harvest_date")
LIBRARY_FIELDS = ("library_code", "effective_library_size", "library_completed_at")
EXPERIMENT_FIELDS = (
    "phage_code", "experiment_type", "objective", "project_level", "owner", "panning_time",
    "panning_antigen", "panning_io", "positive_rate", "submit_sample_name", "submit_date", "remark",
    "ngs_batch", "ngs_concentration", "ngs_date", "project_status", *EXTENSIONS,
)
SOURCE_WRITE = model_fields(DiscoveryPhageSource, readonly=("source_library_order_id", "display_handoff_status"))
LIBRARY_WRITE = model_fields(DiscoveryPhageLibrary, readonly=("source_id", "source_library_order_id", "handed_by", "handed_at"))
EXPERIMENT_WRITE = model_fields(DiscoveryPhage, readonly=("source_id", "library_id", *EXTENSIONS, *RETIRED_FIELDS))
FIELDS = {**SOURCE_WRITE, **LIBRARY_WRITE, **EXPERIMENT_WRITE}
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


def _field_text(value: object) -> str:
    if value is None or value == "":
        return ""
    if isinstance(value, Decimal):
        text = format(value, "f")
        return text.rstrip("0").rstrip(".") if "." in text else text
    if isinstance(value, datetime):
        return value.strftime("%Y-%m-%d %H:%M:%S")
    return str(value)


def _revision(parts: list[object]) -> str:
    return sha256(json.dumps(parts, sort_keys=True, default=str).encode()).hexdigest()


def _source_record(row: DiscoveryPhageSource) -> dict:
    result = {key: _field_text(getattr(row, key)) for key in SOURCE_FIELDS}
    result["display_handoff_status"] = row.display_handoff_status
    result["source_library_order_id"] = row.source_library_order_id or ""
    return {"id": row.id, **result, "revision": _revision([row.id, result])}


def _library_record(row: DiscoveryPhageLibrary) -> dict:
    result = {key: _field_text(getattr(row, key)) for key in LIBRARY_FIELDS}
    result["source_id"] = row.source_id
    result["source_library_order_id"] = row.source_library_order_id or ""
    return {"id": row.id, **result, "revision": _revision([row.id, result])}


def _experiment_files(row: DiscoveryPhage) -> tuple[dict, dict, dict]:
    result = {key: _field_text(getattr(row, key)) for key in EXPERIMENT_WRITE}
    files: dict[str, list[str]] = {}
    keys: dict[str, list[str]] = {}
    for key in EXTENSIONS:
        entries = getattr(row, key)
        if isinstance(entries, str):
            result[key] = entries
        else:
            files[key] = [item["name"] for item in entries or []]
            keys[key] = [item["key"] for item in entries or []]
    legacy_qc = getattr(row, "ngs_qc")
    if isinstance(legacy_qc, str):
        result["ngs_qc"] = legacy_qc
    return result, files, keys


def _record(
    row: DiscoveryPhage,
    source: DiscoveryPhageSource | None = None,
    library: DiscoveryPhageLibrary | None = None,
) -> dict:
    result, files, keys = _experiment_files(row)
    if source is not None:
        result.update({key: _field_text(getattr(source, key)) for key in SOURCE_FIELDS})
        result["display_handoff_status"] = source.display_handoff_status
        result["source_revision"] = _source_record(source)["revision"]
    if library is not None:
        result.update({key: _field_text(getattr(library, key)) for key in LIBRARY_FIELDS})
        result["library_revision"] = _library_record(library)["revision"]
    else:
        result.update({key: "" for key in LIBRARY_FIELDS})
    result["source_id"] = row.source_id
    result["library_id"] = row.library_id
    revision = _revision([row.id, row.source_id, row.library_id, result, keys])
    return {"id": row.id, **result, "files": files, "revision": revision}


def _joined(db: Session, row: DiscoveryPhage) -> dict:
    source = db.get(DiscoveryPhageSource, row.source_id)
    library = db.get(DiscoveryPhageLibrary, row.library_id) if row.library_id else None
    return _record(row, source, library)


def _resolve_legacy_status(db: Session, rows: list[DiscoveryPhageSource]) -> None:
    """旧记录没有状态，只按成功的展开创建日志识别，读取时不回写业务行。"""
    legacy = {str(row.id): row for row in rows if row.display_handoff_status is None}
    if not legacy:
        return
    expanded = set(db.scalars(
        select(SysOperationLogItem.entity_id)
        .join(SysOperationLog, SysOperationLog.id == SysOperationLogItem.log_id)
        .where(
            SysOperationLogItem.table_name.in_((DiscoveryPhageSource.__tablename__, DiscoveryPhage.__tablename__)),
            SysOperationLogItem.change_type == "create",
            SysOperationLogItem.entity_id.in_(legacy.keys()),
            SysOperationLog.operation_name == "展开并新增噬菌体记录",
            SysOperationLog.result == "success",
        )
    ))
    for key, row in legacy.items():
        set_committed_value(row, "display_handoff_status", "expanded" if key in expanded else "pending")


def list_records(db: Session, *, show_libraries: bool = False) -> dict:
    """按来源、文库、产生数据三表返回。未交接工单只给有文库权限的人看。"""
    sources = list(db.scalars(select(DiscoveryPhageSource).order_by(DiscoveryPhageSource.id.desc())))
    _resolve_legacy_status(db, sources)
    libraries = list(db.scalars(select(DiscoveryPhageLibrary).order_by(DiscoveryPhageLibrary.id)))
    experiments = list(db.scalars(select(DiscoveryPhage).order_by(DiscoveryPhage.id.desc())))
    source_map = {row.id: row for row in sources}
    library_map = {row.id: row for row in libraries}
    items = [_record(row, source_map.get(row.source_id), library_map.get(row.library_id) if row.library_id else None)
             for row in experiments]
    order_views = {}
    if show_libraries:
        transferred = {row.source_library_order_id for row in libraries if row.source_library_order_id}
        linked = select(
            DiscoveryPhageSource.id, MolecularLibraryOrder.library_code,
            MolecularLibraryOrder.effective_library_size, MolecularLibraryOrder.finished_at,
            MolecularLibraryOrder.library_order_id,
        ).join(
            MolecularLibraryOrder, MolecularLibraryOrder.library_order_id == DiscoveryPhageSource.source_library_order_id,
        ).where(MolecularLibraryOrder.build_type == "phage_display")
        for source_id, code, size, finished_at, order_id in db.execute(linked):
            if order_id in transferred:
                continue
            order_views[source_id] = {
                "library_code": code or "",
                "effective_library_size": size or "",
                "library_completed_at": finished_at.isoformat() if finished_at else "",
            }
    return {
        "sources": [_source_record(row) for row in sources],
        "libraries": [_library_record(row) for row in libraries],
        "items": items,
        "order_views": order_views,
        "upload": {"extensions": EXTENSIONS, "max_bytes": get_settings().upload_max_bytes, "max_files": MAX_FILES},
    }


def _source_for_detail(db: Session, record_id: int) -> DiscoveryPhageSource:
    source = db.get(DiscoveryPhageSource, record_id)
    if source is not None:
        return source
    experiment = db.get(DiscoveryPhage, record_id)
    if experiment is None:
        raise NotFoundError("噬菌体记录不存在")
    source = db.get(DiscoveryPhageSource, experiment.source_id)
    if source is None:
        raise NotFoundError("噬菌体记录不存在")
    return source


def workbench_detail(db: Session, record_id: int) -> dict:
    """优先按建库工单定位来源；无来源时只认项目编号唯一匹配的安排。"""
    row = _source_for_detail(db, record_id)
    libraries = list(db.scalars(select(DiscoveryPhageLibrary).where(DiscoveryPhageLibrary.source_id == row.id)))
    source_id = None
    if row.source_library_order_id:
        source_id = db.scalar(select(MolecularLibraryOrder.source_discovery_id).where(
            MolecularLibraryOrder.library_order_id == row.source_library_order_id,
        ))
        if not source_id:
            return {"item": None, "message": "未找到关联工单的发现安排"}
    elif any(item.library_code for item in libraries):
        codes = [item.library_code for item in libraries if item.library_code]
        source_id = db.scalar(select(MolecularLibraryOrder.source_discovery_id).where(
            MolecularLibraryOrder.library_code == codes[0],
        )) if len(codes) == 1 else None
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

    db.add(DiscoveryPhageSource(
        source_library_order_id=library.library_order_id,
        project_code=(source.project_code or "").strip(),
        target_name=source.target_name,
        target_type=infer_target_type(db, source.target_codes),
        pm=source.pm,
        mouse_strain=source.mouse_strain,
        harvest_date=source.harvest_date,
        created_by=library.created_by,
    ))


def _parse_datetime(value: str, label: str) -> datetime | None:
    if not value:
        return None
    try:
        return datetime.strptime(value, "%Y-%m-%d %H:%M:%S")
    except ValueError as exc:
        raise ValueError(f"{label}格式应为 YYYY-MM-DD HH:mm:ss") from exc


def _fields(payload: str) -> dict:
    try:
        data = json.loads(payload)
    except json.JSONDecodeError as exc:
        raise ValueError("表单格式不正确") from exc
    allowed = set(FIELDS) | {"source_id", "library_id"}
    if not isinstance(data, dict) or data.keys() - allowed:
        raise ValueError("表单包含无效字段")
    values: dict = {}
    for key, value in data.items():
        if key in {"source_id", "library_id"}:
            if value in ("", None):
                values[key] = None
            elif isinstance(value, int) or (isinstance(value, str) and value.isdigit()):
                values[key] = int(value)
            else:
                raise ValueError("表单格式不正确")
            continue
        field = PHAGE_PROJECT_CODE if key == "project_code" else FIELDS[key]
        if not isinstance(value, str):
            raise ValueError(f"{field.label}格式不正确")
        if key in ("library_completed_at", "panning_time"):
            values[key] = _parse_datetime(value, field.label)
        elif key == "ngs_concentration":
            text = value.strip()
            if not text:
                values[key] = None
            else:
                try:
                    number = Decimal(text)
                except InvalidOperation as exc:
                    raise ValueError(f"{field.label}必须是数字") from exc
                if not number.is_finite():
                    raise ValueError(f"{field.label}必须是数字")
                values[key] = number
        else:
            values[key] = clean_field(field, value)
    return values


def _source_key(values: dict) -> tuple:
    return tuple(values.get(key) or "" for key in SOURCE_FIELDS)


def _find_source(db: Session, values: dict) -> DiscoveryPhageSource | None:
    source_id = values.get("source_id")
    if source_id:
        row = db.get(DiscoveryPhageSource, source_id)
        if row is None:
            raise NotFoundError("噬菌体来源不存在")
        return row
    project_code = (values.get("project_code") or "").strip()
    if not project_code:
        return None
    key = _source_key(values)
    rows = db.scalars(select(DiscoveryPhageSource).where(DiscoveryPhageSource.project_code == project_code)).all()
    matches = [row for row in rows if _source_key({field: getattr(row, field) for field in SOURCE_FIELDS}) == key]
    return matches[0] if len(matches) == 1 else None


def _phage_code_text(code: object) -> str:
    return str(code or "").strip()


def _ensure_phage_code_rules(
    db: Session, code: object, source_id: int, exclude_id: int | None = None,
) -> None:
    text = _phage_code_text(code)
    siblings = select(DiscoveryPhage.phage_code).where(DiscoveryPhage.source_id == source_id)
    if exclude_id is not None:
        siblings = siblings.where(DiscoveryPhage.id != exclude_id)
    if any(_phage_code_text(item) != text for item in db.scalars(siblings)):
        raise BusinessError("同一主表下的噬菌体实验号必须一致", error_code=PHAGE_CODE_MISMATCH)
    if not text:
        return
    query = select(DiscoveryPhage.id).where(
        DiscoveryPhage.source_id != source_id,
        DiscoveryPhage.phage_code == text,
    )
    if db.scalar(query) is not None:
        raise BusinessError(f"噬菌体实验号 {text} 已在其他主表使用，不能重复", error_code=PHAGE_CODE_DUPLICATE)


def _library_code(value: object) -> str | None:
    text = str(value or "").strip()
    return text or None


def _find_library(db: Session, source_id: int, values: dict) -> DiscoveryPhageLibrary | None:
    library_id = values.get("library_id")
    if library_id:
        row = db.get(DiscoveryPhageLibrary, library_id)
        if row is None or row.source_id != source_id:
            raise ValueError("文库构建数据不属于当前来源")
        return row
    code = _library_code(values.get("library_code"))
    if not code:
        return None
    return db.scalar(select(DiscoveryPhageLibrary).where(
        DiscoveryPhageLibrary.source_id == source_id,
        DiscoveryPhageLibrary.library_code == code,
    ))


def _has_experiment_values(values: dict, uploads: dict[str, list[UploadFile]]) -> bool:
    return any(values.get(field) not in (None, "") for field in EXPERIMENT_FIELDS if field not in EXTENSIONS) or any(
        uploads.get(field) for field in EXTENSIONS
    )


def _has_library_values(values: dict) -> bool:
    return any(values.get(field) not in (None, "") for field in LIBRARY_FIELDS)


def create_record(db: Session, payload: str, uploads: dict[str, list[UploadFile]], created_by: str) -> dict:
    values = _fields(payload)
    source = _find_source(db, values)
    if source is None:
        if not values.get("project_code"):
            raise ValueError(f"请填写{PHAGE_PROJECT_CODE.label}")
        source = DiscoveryPhageSource(
            **{key: values.get(key) for key in SOURCE_FIELDS},
            created_by=created_by,
        )
        db.add(source)
        db.flush()
    library = None
    if _has_library_values(values) or values.get("library_id"):
        library = _find_library(db, source.id, values)
        if library is None:
            code = _library_code(values.get("library_code"))
            library = DiscoveryPhageLibrary(
                source_id=source.id,
                library_code=code,
                effective_library_size=values.get("effective_library_size") or None,
                library_completed_at=values.get("library_completed_at"),
                created_by=created_by,
            )
            db.add(library)
            db.flush()
    if not _has_experiment_values(values, uploads):
        db.commit()
        result = _source_record(source)
        if library is not None:
            result.update({key: _field_text(getattr(library, key)) for key in LIBRARY_FIELDS})
            result["library_id"] = library.id
        result["source_id"] = source.id
        return result
    _ensure_phage_code_rules(db, values.get("phage_code"), source.id)
    row = DiscoveryPhage(
        source_id=source.id,
        library_id=library.id if library is not None else None,
        created_by=created_by,
        **{key: values.get(key) for key in EXPERIMENT_WRITE if key in values},
    )
    return _save(db, row, uploads, {})


def _checked_experiment(db: Session, record_id: int, revision: str, removed: str) -> tuple[DiscoveryPhage, dict]:
    try:
        removals = json.loads(removed)
    except json.JSONDecodeError as exc:
        raise ValueError("附件移除清单格式不正确") from exc
    if not isinstance(removals, dict) or removals.keys() - EXTENSIONS.keys():
        raise ValueError("附件移除清单格式不正确")
    row = db.scalar(select(DiscoveryPhage).where(DiscoveryPhage.id == record_id).with_for_update())
    if row is None:
        raise NotFoundError("噬菌体记录不存在")
    if _joined(db, row)["revision"] != revision:
        raise ConflictError(CONFLICT_MESSAGE)
    return row, removals


def _handoff_source(db: Session, record_id: int) -> DiscoveryPhageSource:
    source = db.scalar(select(DiscoveryPhageSource).where(DiscoveryPhageSource.id == record_id).with_for_update())
    if source is not None:
        return source
    experiment = db.get(DiscoveryPhage, record_id)
    if experiment is None:
        raise NotFoundError("噬菌体记录不存在")
    source = db.scalar(select(DiscoveryPhageSource).where(
        DiscoveryPhageSource.id == experiment.source_id,
    ).with_for_update())
    if source is None:
        raise NotFoundError("噬菌体记录不存在")
    return source


def handoff_display(
    db: Session, record_id: int, revision: str, created_by: str, scope: frozenset[str] | None,
) -> dict:
    """锁定当前来源，展示工单、关联和交接状态一起提交。"""
    from modules.molecular_cell.library_orders import service as library_service

    source = _handoff_source(db, record_id)
    _resolve_legacy_status(db, [source])
    experiments = list(db.scalars(select(DiscoveryPhage).where(DiscoveryPhage.source_id == source.id)))
    current = _source_record(source)
    if revision not in {current["revision"], *(_joined(db, row)["revision"] for row in experiments)}:
        raise ConflictError(CONFLICT_MESSAGE)
    if source.display_handoff_status == "expanded":
        raise ValueError("该历史记录不能交接至噬菌体展示")
    sample = experiments[0] if len(experiments) == 1 else None
    order, created = library_service.handoff_from_phage(db, source, sample, created_by, scope)
    source.source_library_order_id = order.library_order_id
    source.display_handoff_status = "done"
    db.commit()
    result = _source_record(source)
    if sample is not None:
        result = _joined(db, sample)
    return {"record": result, "created": created, "library_order_id": order.library_order_id}


def handoff_ngs(
    db: Session, record_id: int, revision: str, sample: dict[str, str | list[str]], created_by: str,
    *, scope: frozenset[str] | None, sample_only: bool,
) -> dict:
    """只接收样品表单字段，按文库构建的保存规则新建工单，不改原记录。"""
    from modules.molecular_cell.library_orders import service as library_service

    row, _ = _checked_experiment(db, record_id, revision, "{}")
    source = db.get(DiscoveryPhageSource, row.source_id)
    if source is None or source.display_handoff_status not in ("done", "expanded"):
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

    row, _ = _checked_experiment(db, record_id, revision, "{}")
    source = db.get(DiscoveryPhageSource, row.source_id)
    if source is None or source.display_handoff_status not in ("done", "expanded"):
        raise ValueError("请先交接至噬菌体展示")
    values = {
        "project_code": source.project_code,
        "target_name": source.target_name or "",
        "pm": source.pm or "",
        "mouse_strain": source.mouse_strain or "",
        **data,
    }
    files = []
    if isinstance(row.sequencing_qc, list):
        files = [attachment(db, row.id, "sequencing_qc", index) for index in range(len(row.sequencing_qc))]
    return detection.create_from_phage(db, row.id, values, files, created_by)


def update_record(
    db: Session, record_id: int, revision: str, payload: str, uploads: dict[str, list[UploadFile]], removed: str,
) -> dict:
    values = _fields(payload)
    row, removals = _checked_experiment(db, record_id, revision, removed)
    source = db.get(DiscoveryPhageSource, row.source_id)
    if source is None:
        raise NotFoundError("噬菌体记录不存在")
    if "project_code" in values and not values["project_code"]:
        if source.project_code:
            raise ValueError(f"请填写{PHAGE_PROJECT_CODE.label}")
        values["project_code"] = ""
    for key in SOURCE_FIELDS:
        if key in values:
            setattr(source, key, values[key])
    if "library_id" in values or any(key in values for key in LIBRARY_FIELDS):
        library = _find_library(db, source.id, {**values, "library_id": values.get("library_id", row.library_id)})
        if library is None and _has_library_values(values):
            library = DiscoveryPhageLibrary(
                source_id=source.id,
                library_code=_library_code(values.get("library_code")),
                effective_library_size=values.get("effective_library_size") or None,
                library_completed_at=values.get("library_completed_at"),
                created_by=row.created_by,
            )
            db.add(library)
            db.flush()
        row.library_id = library.id if library is not None else None
    if "phage_code" in values and str(values.get("phage_code") or "").strip() != str(row.phage_code or "").strip():
        _ensure_phage_code_rules(db, values.get("phage_code"), row.source_id, row.id)
    for key in EXPERIMENT_WRITE:
        if key in values:
            setattr(row, key, values[key])
    return _save(db, row, uploads, removals)


def _locked_source(
    db: Session, source_id: int, source_revision: str, library_revisions: dict[int, str],
) -> tuple[DiscoveryPhageSource, list[DiscoveryPhageLibrary], list[DiscoveryPhage]]:
    source = db.scalar(select(DiscoveryPhageSource).where(DiscoveryPhageSource.id == source_id).with_for_update())
    if source is None:
        experiment = db.get(DiscoveryPhage, source_id)
        if experiment is None:
            raise NotFoundError("噬菌体记录不存在")
        source = db.scalar(select(DiscoveryPhageSource).where(
            DiscoveryPhageSource.id == experiment.source_id,
        ).with_for_update())
    if source is None:
        raise NotFoundError("噬菌体记录不存在")
    _resolve_legacy_status(db, [source])
    if _source_record(source)["revision"] != source_revision:
        raise ConflictError(CONFLICT_MESSAGE)
    libraries = list(db.scalars(select(DiscoveryPhageLibrary).where(
        DiscoveryPhageLibrary.source_id == source.id,
    ).order_by(DiscoveryPhageLibrary.id).with_for_update()))
    if {row.id: _library_record(row)["revision"] for row in libraries} != library_revisions:
        raise ConflictError("文库构建数据已变化，请刷新后重试")
    experiments = list(db.scalars(select(DiscoveryPhage).where(
        DiscoveryPhage.source_id == source.id,
    ).order_by(DiscoveryPhage.id).with_for_update()))
    return source, libraries, experiments


def save_library(
    db: Session, record_id: int, *, revision: str, library_revisions: dict[int, str],
    library_id: int, library_code: str, effective_library_size: str, library_completed_at: str,
) -> dict:
    """改一条文库构建数据。产生数据通过 library_id 跟随，不再逐行抄写。"""
    values = _fields(json.dumps({
        "library_code": library_code,
        "effective_library_size": effective_library_size,
        "library_completed_at": library_completed_at,
    }))
    source, libraries, _experiments = _locked_source(db, record_id, revision, library_revisions)
    library = next((item for item in libraries if item.id == library_id), None)
    if library is None:
        raise ValueError("请选择要修改的文库构建数据")
    code = _library_code(values.get("library_code"))
    if code and any(item.id != library.id and item.library_code == code for item in libraries):
        raise ValueError("建库编号不能重复")
    library.library_code = code
    library.effective_library_size = values.get("effective_library_size") or None
    library.library_completed_at = values.get("library_completed_at")
    db.commit()
    return {"library": _library_record(library), "source": _source_record(source)}


def relocate_experiment(
    db: Session, record_id: int, revision: str, *, library_id: int | None, created_by: str,
) -> dict:
    """把一条产生数据改挂到目标文库；library_id 为空时挂回当前来源。"""
    row, _ = _checked_experiment(db, record_id, revision, "{}")
    if library_id:
        library = db.get(DiscoveryPhageLibrary, library_id)
        if library is None or library.source_id != row.source_id:
            raise ValueError("文库构建数据不属于当前来源")
        if not (library.library_code or "").strip():
            raise ValueError("该文库暂无建库编号，不能关联")
        row.library_id = library.id
    else:
        row.library_id = None
    db.commit()
    return {"updated": [_joined(db, row)], "created": None}


def delete_library(
    db: Session, record_id: int, *, revision: str, library_revisions: dict[int, str], library_id: int,
) -> dict:
    """删除一条文库构建数据。其下产生数据保留，并挂回当前来源。"""
    _source, libraries, experiments = _locked_source(db, record_id, revision, library_revisions)
    library = next((item for item in libraries if item.id == library_id), None)
    if library is None:
        raise ValueError("请选择要删除的文库构建数据")
    for row in experiments:
        if row.library_id == library.id:
            row.library_id = None
    db.delete(library)
    db.commit()
    return {"removed_ids": [library_id], "updated": [_joined(db, row) for row in experiments if row.library_id is None]}


def delete_record(
    db: Session, record_id: int, *, mode: str, selected_ids: list[int],
    revision: str, library_revisions: dict[int, str], experiment_revisions: dict[int, str],
) -> dict:
    """删除产生数据或整组来源。整组删除同时移除该来源下的文库。"""
    source, libraries, experiments = _locked_source(db, record_id, revision, library_revisions)
    current = {row.id: _joined(db, row)["revision"] for row in experiments}
    if current != experiment_revisions:
        raise ConflictError(CONFLICT_MESSAGE)
    selected = set(selected_ids)
    if mode == "selected":
        if not selected or len(selected) != len(selected_ids) or not selected.issubset(current):
            raise ValueError("请勾选当前来源下的噬菌体产生数据")
    elif mode != "all" or selected:
        raise ValueError("删除范围不正确")
    else:
        selected = set(current)
    paths = []
    removed_ids = []
    for row in experiments:
        if row.id not in selected:
            continue
        for field in EXTENSIONS:
            files = getattr(row, field)
            if isinstance(files, list):
                paths.extend(contained_path(_root(), item["key"]) for item in files)
        removed_ids.append(row.id)
        db.delete(row)
    if mode == "all":
        for library in libraries:
            db.delete(library)
        db.delete(source)
    db.commit()
    for path in paths:
        try:
            path.unlink(missing_ok=True)
        except OSError:
            logging.getLogger(__name__).warning("清理噬菌体附件失败，记录 %s", record_id, exc_info=True)
    return {"removed_ids": removed_ids, "updated": []}


def _normalize_project_status(row: DiscoveryPhage) -> None:
    """编辑只能选一项。没改过的旧文本整段保留。"""
    history = inspect(row).attrs.project_status.history
    if not history.has_changes():
        return
    current = str(row.project_status or "").strip()
    previous = str((history.deleted[0] if history.deleted else "") or "").strip()
    if current == previous:
        row.project_status = current or None
        return
    tokens = split_tokens(current)
    if len(tokens) > 1 or any(token not in PROJECT_STATUSES for token in tokens):
        raise ValueError("项目运行状态只能选择一项：" + "、".join(PROJECT_STATUSES))
    row.project_status = tokens[0] if tokens else None


def _save(
    db: Session, row: DiscoveryPhage, uploads: dict[str, list[UploadFile]], removals: dict,
) -> dict:
    saved: list[Path] = []
    discarded: list[Path] = []
    try:
        _normalize_project_status(row)
        for field in EXTENSIONS:
            files = uploads.get(field, [])
            indices = removals.get(field, [])
            original = getattr(row, field)
            existing = original if isinstance(original, list) else []
            if not isinstance(indices, list) or any(type(i) is not int or not 0 <= i < len(existing) for i in indices):
                raise ValueError("附件移除清单格式不正确")
            if not files and not indices:
                continue
            entries = [item for i, item in enumerate(existing) if i not in indices]
            if len(entries) + len(files) > MAX_FILES:
                raise ValueError(f"每列最多上传 {MAX_FILES} 个附件")
            discarded.extend(contained_path(_root(), existing[i]["key"]) for i in set(indices))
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
        result = _joined(db, row)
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
    files = getattr(row, field) if row and field in (*EXTENSIONS, "ngs_qc") else None
    if not isinstance(files, list) or not 0 <= index < len(files):
        raise NotFoundError("附件不存在")
    item = files[index]
    path = contained_path(_root(), item["key"])
    if not path.is_file():
        raise NotFoundError("附件不存在")
    return path, item["name"]
