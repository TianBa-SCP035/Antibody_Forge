"""噬菌体独立记录与附件归档。附件仅保存原文件，不解析或解压。"""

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
from core.errors import ConflictError, NotFoundError
from models.discovery import DiscoveryPhage, DiscoveryPhageLibrary, DiscoveryWorkbench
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
# 页面已不再录入。列保留旧数据，历史纯文本仍可供噬菌体 NGS 交接带入。
RETIRED_FIELDS = ("ngs_round", "ngs_qc")
MAX_FILES = 20
PROJECT_STATUSES = ("未开始", "进行中", "项目结题-送测单克隆", "项目结题-送测NGS", "项目结题")
FIELDS = model_fields(
    DiscoveryPhage, readonly=("source_library_order_id", "display_handoff_status", *EXTENSIONS, *RETIRED_FIELDS),
)
SOURCE_FIELDS = ("project_code", "target_name", "target_type", "pm", "mouse_strain", "harvest_date")
EXPERIMENT_FIELDS = (
    "phage_code", "experiment_type", "objective", "project_level", "owner", "panning_time",
    "panning_antigen", "panning_io", "positive_rate", "submit_sample_name", "submit_date", "remark",
    "ngs_batch", "ngs_concentration", "ngs_date", "project_status", *EXTENSIONS,
)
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


def _field_text(value: object) -> str:
    if value is None or value == "":
        return ""
    if isinstance(value, Decimal):
        text = format(value, "f")
        return text.rstrip("0").rstrip(".") if "." in text else text
    return str(value)


def _record(row: DiscoveryPhage) -> dict:
    result = {key: _field_text(getattr(row, key)) for key in FIELDS}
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
    legacy_qc = getattr(row, "ngs_qc")
    if isinstance(legacy_qc, str):
        result["ngs_qc"] = legacy_qc
    # 同名附件替换也算变更，存储键不下发到浏览器。
    revision = sha256(json.dumps([row.id, result, keys], sort_keys=True).encode()).hexdigest()
    return {"id": row.id, **result, "files": files, "revision": revision}


def _library_revision(detail: DiscoveryPhageLibrary) -> str:
    values = [detail.id, detail.phage_id, detail.library_code, detail.effective_library_size,
              detail.library_completed_at, detail.handed_at]
    return sha256(json.dumps(values, default=str).encode()).hexdigest()


def list_records(db: Session, *, show_libraries: bool = False) -> dict:
    """关联展示工单的三项只读数据单独返回，不写入噬菌体表单或记录版本。"""
    rows = list(db.scalars(select(DiscoveryPhage).order_by(DiscoveryPhage.id.desc())))
    _resolve_legacy_status(db, rows)
    # 已交接的数据归噬菌体页面查看。独立明细不生成实验行，也不随工单后续编辑变化。
    handoffs: dict[int, list[dict]] = {}
    transferred = set()
    details = select(DiscoveryPhageLibrary).where(
        DiscoveryPhageLibrary.phage_id.is_not(None),
    ).order_by(DiscoveryPhageLibrary.id)
    for detail in db.scalars(details):
        transferred.add(detail.source_library_order_id)
        handoffs.setdefault(detail.phage_id, []).append({
            "id": detail.id,
            "revision": _library_revision(detail),
            "library_code": detail.library_code or "",
            "effective_library_size": detail.effective_library_size or "",
            "library_completed_at": detail.library_completed_at or "",
        })
    libraries = {}
    if show_libraries and any(row.source_library_order_id for row in rows):
        order = MolecularLibraryOrder
        linked = select(
            DiscoveryPhage.id, order.library_order_id, order.library_code, order.effective_library_size, order.finished_at,
        ).join(order, order.library_order_id == DiscoveryPhage.source_library_order_id).where(
            order.build_type == "phage_display",
        )
        for record_id, order_id, code, size, finished_at in db.execute(linked):
            if order_id in transferred:
                continue
            libraries[record_id] = {
                "library_code": code or "",
                "effective_library_size": size or "",
                "library_completed_at": finished_at.isoformat() if finished_at else "",
            }
    return {
        "items": [_record(row) for row in rows],
        "libraries": libraries,
        "library_handoffs": handoffs,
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
        raise ValueError("该历史记录不能交接至噬菌体展示")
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


def _locked_group(
    db: Session, record_id: int, revisions: dict[int, str], library_revisions: dict[int, str],
) -> tuple[list[DiscoveryPhage], list[DiscoveryPhageLibrary]]:
    source = db.get(DiscoveryPhage, record_id)
    if source is None:
        raise NotFoundError("噬菌体记录不存在")

    def group_key(row: DiscoveryPhage) -> tuple:
        return tuple(getattr(row, key) or "" for key in SOURCE_FIELDS)

    key = group_key(source)
    query = select(DiscoveryPhage)
    if source.project_code:
        target = DiscoveryPhage.target_name
        query = query.where(
            DiscoveryPhage.project_code == source.project_code,
            target == source.target_name if source.target_name else (target.is_(None) | (target == "")),
        )
    else:
        query = query.where(DiscoveryPhage.id == record_id)
    locked = db.scalars(query.order_by(DiscoveryPhage.id).with_for_update().execution_options(populate_existing=True))
    rows = [row for row in locked if group_key(row) == key]
    _resolve_legacy_status(db, rows)
    if record_id not in revisions or {row.id: _record(row)["revision"] for row in rows} != revisions:
        raise ConflictError(CONFLICT_MESSAGE)
    details = db.scalars(select(DiscoveryPhageLibrary).where(
        DiscoveryPhageLibrary.phage_id.in_(revisions.keys()),
    ).order_by(DiscoveryPhageLibrary.id).with_for_update().execution_options(populate_existing=True)).all()
    if {detail.id: _library_revision(detail) for detail in details} != library_revisions:
        raise ConflictError("文库构建数据已变化，请刷新后重试")
    return rows, list(details)


def _library_values(library_code: str, effective_library_size: str, library_completed_at: str) -> dict:
    return _fields(json.dumps({
        "library_code": library_code,
        "effective_library_size": effective_library_size,
        "library_completed_at": library_completed_at,
    }))


def _has_experiment(row: DiscoveryPhage) -> bool:
    return any(getattr(row, field) for field in EXPERIMENT_FIELDS)


def save_library(
    db: Session, record_id: int, *, revisions: dict[int, str], library_revisions: dict[int, str],
    record_ids: list[int], handoff_id: int | None, library_code: str, effective_library_size: str,
    library_completed_at: str,
) -> dict:
    """改一条文库构建数据。同编号的产生数据一起改，交接快照同步更新。"""
    values = _library_values(library_code, effective_library_size, library_completed_at)
    rows, details = _locked_group(db, record_id, revisions, library_revisions)
    selected = set(record_ids)
    if len(selected) != len(record_ids) or not selected.issubset(revisions):
        raise ValueError("文库构建数据范围不正确")
    detail = next((item for item in details if item.id == handoff_id), None) if handoff_id else None
    if handoff_id and detail is None:
        raise ValueError("文库构建数据范围不正确")
    if not selected and detail is None:
        raise ValueError("请选择要修改的文库构建数据")
    code = (values.get("library_code") or "").strip()
    if code:
        others = [
            row for row in rows
            if row.id not in selected and (row.library_code or "").strip() == code
        ]
        other_details = [
            item for item in details
            if item.id != handoff_id and (item.library_code or "").strip() == code
        ]
        if others or other_details:
            raise ValueError("建库编号不能重复")
    updated = []
    for row in rows:
        if row.id not in selected:
            continue
        for key, value in values.items():
            setattr(row, key, value)
        updated.append(_record(row))
    if detail is not None:
        detail.library_code = values.get("library_code") or None
        detail.effective_library_size = values.get("effective_library_size") or None
        completed = values.get("library_completed_at")
        detail.library_completed_at = completed.strftime("%Y-%m-%d") if completed else None
    db.commit()
    handoff = None
    if detail is not None:
        handoff = {
            "id": detail.id,
            "revision": _library_revision(detail),
            "library_code": detail.library_code or "",
            "effective_library_size": detail.effective_library_size or "",
            "library_completed_at": detail.library_completed_at or "",
            "phage_id": detail.phage_id,
        }
    return {"updated": updated, "handoff": handoff}


def _library_identity(row: DiscoveryPhage) -> tuple[str, str, str]:
    completed = row.library_completed_at.strftime("%Y-%m-%d %H:%M:%S") if row.library_completed_at else ""
    return ((row.library_code or "").strip(), row.effective_library_size or "", completed)


def _library_still_present(
    rows: list[DiscoveryPhage], details: list[DiscoveryPhageLibrary], identity: tuple[str, str, str], skip_id: int,
) -> bool:
    code, size, completed = identity
    if not (code or size or completed):
        return True
    if code and any(detail.phage_id and (detail.library_code or "").strip() == code for detail in details):
        return True
    for row in rows:
        if row.id == skip_id:
            continue
        current = _library_identity(row)
        if code and current[0] == code:
            return True
        if not code and current == identity:
            return True
    return False


def relocate_experiment(
    db: Session, record_id: int, revision: str, *, library_code: str, effective_library_size: str,
    library_completed_at: str, created_by: str,
) -> dict:
    """把一条产生数据改挂到目标文库；文库字段都空时改挂回主表来源。原库没有其他挂载时另留一条建库记录。"""
    row, _ = _checked_source(db, record_id, revision, "{}")
    if not _has_experiment(row):
        raise ValueError("只能移动噬菌体产生数据")
    if library_code.strip() or effective_library_size.strip() or library_completed_at.strip():
        if not library_code.strip():
            raise ValueError("该文库暂无建库编号，不能关联")
        values = _library_values(library_code.strip(), effective_library_size, library_completed_at)
    else:
        values = {"library_code": None, "effective_library_size": None, "library_completed_at": None}
    previous = _library_identity(row)

    def group_key(item: DiscoveryPhage) -> tuple:
        return tuple(getattr(item, key) or "" for key in SOURCE_FIELDS)

    key = group_key(row)
    query = select(DiscoveryPhage)
    if row.project_code:
        target = DiscoveryPhage.target_name
        query = query.where(
            DiscoveryPhage.project_code == row.project_code,
            target == row.target_name if row.target_name else (target.is_(None) | (target == "")),
        )
    else:
        query = query.where(DiscoveryPhage.id == record_id)
    locked = db.scalars(query.order_by(DiscoveryPhage.id).with_for_update().execution_options(populate_existing=True))
    rows = [item for item in locked if group_key(item) == key]
    current = next(item for item in rows if item.id == record_id)
    if _record(current)["revision"] != revision:
        raise ConflictError(CONFLICT_MESSAGE)
    details = list(db.scalars(select(DiscoveryPhageLibrary).where(
        DiscoveryPhageLibrary.phage_id.in_([item.id for item in rows]),
    ).with_for_update()))
    for field, value in values.items():
        setattr(current, field, value)
    updated = [_record(current)]
    created = None
    if not _library_still_present(rows, details, previous, current.id):
        kept = DiscoveryPhage(
            **{field: getattr(current, field) for field in SOURCE_FIELDS},
            library_code=previous[0] or None,
            effective_library_size=previous[1] or None,
            library_completed_at=datetime.strptime(previous[2], "%Y-%m-%d %H:%M:%S") if previous[2] else None,
            created_by=created_by,
        )
        db.add(kept)
        db.flush()
        created = _record(kept)
        updated.append(created)
    db.commit()
    return {"updated": updated, "created": created}


def delete_library(
    db: Session, record_id: int, *, revisions: dict[int, str], library_revisions: dict[int, str],
    record_ids: list[int], handoff_id: int | None,
) -> dict:
    """删除一条文库构建数据。产生数据保留；没有其他记录时只清掉建库字段。"""
    rows, details = _locked_group(db, record_id, revisions, library_revisions)
    selected = set(record_ids)
    if len(selected) != len(record_ids) or not selected.issubset(revisions):
        raise ValueError("文库构建数据范围不正确")
    detail = next((item for item in details if item.id == handoff_id), None) if handoff_id else None
    if handoff_id and detail is None:
        raise ValueError("文库构建数据范围不正确")
    if not selected and detail is None:
        raise ValueError("请选择要删除的文库构建数据")
    if detail is not None:
        db.delete(detail)
        db.flush()
    keep_ids = {row.id for row in rows if row.id not in selected}
    removed_ids = []
    cleared = []
    for row in rows:
        if row.id not in selected:
            continue
        if _has_experiment(row) or not keep_ids:
            cleared.append(row)
            keep_ids.add(row.id)
        else:
            removed_ids.append(row.id)
    if not keep_ids:
        raise ValueError("不能删除来源下的最后一条记录")
    updated = []
    for row in cleared:
        row.library_code = None
        row.effective_library_size = None
        row.library_completed_at = None
        updated.append(_record(row))
    for row in rows:
        if row.id in removed_ids:
            db.delete(row)
    db.commit()
    return {"removed_ids": removed_ids, "updated": updated, "handoff_id": handoff_id}


def delete_record(
    db: Session, record_id: int, *, mode: str, selected_ids: list[int],
    revisions: dict[int, str], library_revisions: dict[int, str],
) -> dict:
    """锁定并核对完整来源。勾选只移除产生数据，整组删除同时移除本模块的建库快照。"""
    selected = set(selected_ids)
    if mode == "selected":
        if not selected or len(selected) != len(selected_ids) or not selected.issubset(revisions):
            raise ValueError("请勾选当前来源下的噬菌体产生数据")
    elif mode != "all" or selected:
        raise ValueError("删除范围不正确")
    source = db.get(DiscoveryPhage, record_id)
    if source is None:
        raise NotFoundError("噬菌体记录不存在")

    # 与主表六项分组完全一致；MySQL 文本比较可能忽略大小写，锁定后再精确比对。
    def group_key(row: DiscoveryPhage) -> tuple:
        return tuple(getattr(row, key) or "" for key in SOURCE_FIELDS)

    key = group_key(source)
    query = select(DiscoveryPhage)
    if source.project_code:
        target = DiscoveryPhage.target_name
        query = query.where(
            DiscoveryPhage.project_code == source.project_code,
            target == source.target_name if source.target_name else (target.is_(None) | (target == "")),
        )
    else:
        query = query.where(DiscoveryPhage.id == record_id)
    locked = db.scalars(query.order_by(DiscoveryPhage.id).with_for_update().execution_options(populate_existing=True))
    rows = [row for row in locked if group_key(row) == key]
    _resolve_legacy_status(db, rows)
    if record_id not in revisions or {row.id: _record(row)["revision"] for row in rows} != revisions:
        raise ConflictError(CONFLICT_MESSAGE)
    details = db.scalars(select(DiscoveryPhageLibrary).where(
        DiscoveryPhageLibrary.phage_id.in_(revisions.keys()),
    ).order_by(DiscoveryPhageLibrary.id).with_for_update().execution_options(populate_existing=True)).all()
    if {detail.id: _library_revision(detail) for detail in details} != library_revisions:
        raise ConflictError("文库构建数据已变化，请刷新后重试")

    keep = set()
    if mode == "all":
        selected = set(revisions)
        for detail in details:
            db.delete(detail)
        db.flush()
    else:
        # 来源、手工建库信息和实验共用行。保留工单关联、快照挂载点和每个建库编号的最后一行。
        anchors = {detail.phage_id for detail in details}
        for row in rows:
            if row.id in selected and not any(getattr(row, field) for field in EXPERIMENT_FIELDS):
                raise ValueError("不能勾选没有产生数据的记录")
            if (row.id not in selected or row.id in anchors or row.source_library_order_id
                    or row.effective_library_size or row.library_completed_at):
                keep.add(row.id)
        codes = {(row.library_code or "").strip() for row in rows if row.id in keep}
        for row in rows:
            code = (row.library_code or "").strip()
            if code and code not in codes:
                keep.add(row.id)
                codes.add(code)
        if not keep:
            keep.add(record_id)

    paths = []
    removed_ids = []
    updated = []
    for row in rows:
        if row.id not in selected:
            continue
        for field in EXTENSIONS:
            files = getattr(row, field)
            if isinstance(files, list):
                paths.extend(contained_path(_root(), item["key"]) for item in files)
        if row.id in keep:
            for field in EXPERIMENT_FIELDS:
                setattr(row, field, None)
            updated.append(_record(row))
        else:
            removed_ids.append(row.id)
            db.delete(row)
    db.commit()
    for path in paths:
        try:
            path.unlink(missing_ok=True)
        except OSError:
            logging.getLogger(__name__).warning("清理噬菌体附件失败，记录 %s", record_id, exc_info=True)
    return {"removed_ids": removed_ids, "updated": updated}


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
    files = getattr(row, field) if row and field in (*EXTENSIONS, "ngs_qc") else None
    if not isinstance(files, list) or not 0 <= index < len(files):
        raise NotFoundError("附件不存在")
    item = files[index]
    path = contained_path(_root(), item["key"])
    if not path.is_file():
        raise NotFoundError("附件不存在")
    return path, item["name"]
