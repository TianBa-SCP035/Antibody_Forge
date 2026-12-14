import hashlib
import json
import shutil
from collections import defaultdict
from io import BytesIO
from pathlib import Path
from typing import Any

from openpyxl import Workbook
from openpyxl.styles import Font
from openpyxl.utils import get_column_letter
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from core.config import get_settings
from core.errors import BusinessError, ConflictError, NotFoundError
from models.immunology import (
    SerumAntigenCheck,
    SerumElisaPlate,
    SerumFacsPlate,
    SerumFile,
    SerumImmAntigen,
    SerumImmMouse,
    SerumImmProject,
    SerumImmStep,
    SerumImmStepChoice,
    SerumImmWorkbench,
    SerumTiterOrder,
    SerumTiterPc,
    SerumTiterTarget,
)
from models.types import date_present
from modules.immunology.project_lock import lock_experiment_owner, lock_project_by_id
from modules.immunology.target_case import uppercase_target_name
from modules.immunology.titer.service import (
    PENDING_BLOOD_COLLECTION_STATUS,
    _normalize_owner_names,
    create_titer_order_for_blood_collection_if_absent,
)
from utils.clock import now_local
from utils.codes import insert_with_retry
from utils.filter_values import (
    DEFAULT_RECORDED_TARGET_LIMIT,
    clean_field_text,
    like_contains,
    recorded_target_clause,
    recorded_target_search,
    restrict,
)
from utils.header_filters import (
    HeaderColumn,
    csv_column,
    csv_token_clause,
    header_column_values,
    header_filter_clauses,
    header_sort_clauses,
    target_column,
    without_header_fields,
)
from utils.pagination import MAX_PAGE_LIMIT, parse_page_limit

SERUM_CAGE_NO_MOUSE = "SERUM_CAGE_NO_MOUSE"
TERMINAL_PROJECT_STATUSES = frozenset({"结题", "无效价处死"})
STATUS_AUTO_UPDATE_SKIP_STATUSES = TERMINAL_PROJECT_STATUSES | {"加免中"}
# 进行中状态包括自动推导的「待 X／已 X」阶段和手工设置的「加免中」。
ONGOING_STATUS_MARKS = ("待", "已")
ONGOING_FIXED_STATUSES = frozenset({"加免中"})


def is_ongoing_status(status: Any) -> bool:
    text = str(status or "")
    return text in ONGOING_FIXED_STATUSES or any(mark in text for mark in ONGOING_STATUS_MARKS)


STEP_CHOICE_LIPID = "lipid"
STEP_CHOICE_ADDITIVE = "additive"
STEP_CHOICE_RNA = "rna"
RNA_KIND_PRESETS = ("mRNA", "mRNA加尾", "mRNA-3340", "mRNA加尾-3340", "CircRNA", "saRNA")
STEP_CHOICE_PRESETS = (
    (STEP_CHOICE_LIPID, "SM102"),
    (STEP_CHOICE_LIPID, "ALC"),
    (STEP_CHOICE_ADDITIVE, "AA氨基酸"),
    (STEP_CHOICE_ADDITIVE, "ATP"),
    *((STEP_CHOICE_RNA, name) for name in RNA_KIND_PRESETS),
)
_STEP_CHOICE_FIELDS = {
    STEP_CHOICE_LIPID: "lipid_name",
    STEP_CHOICE_ADDITIVE: "other_component",
    STEP_CHOICE_RNA: "rna_kind",
}
_STEP_CHOICE_LIMIT = 64
_STEP_CHOICE_DASHES = frozenset({"-", "—", "–", "－"})


def normalize_step_rna_kind(rows: list[dict] | None) -> None:
    """RNA种类空着存空，超 64 字截断。不拒绝手填，也不改已存的字。"""
    for row in rows or []:
        if not isinstance(row, dict) or "rna_kind" not in row:
            continue
        text = str(row.get("rna_kind") or "").strip()
        if not text:
            row["rna_kind"] = None
            continue
        row["rna_kind"] = text[:_STEP_CHOICE_LIMIT]


def normalize_segment_choice(rows: list[dict] | None) -> None:
    """区段选择原文保存。空着存空，不猜默认区段。超过 64 个字截断。没传这格不改。"""
    for row in rows or []:
        if not isinstance(row, dict) or "segment_choice" not in row:
            continue
        text = str(row.get("segment_choice") or "").strip()
        row["segment_choice"] = text[:_STEP_CHOICE_LIMIT] or None


def _choice_text(raw: Any) -> str:
    text = str(raw or "").strip()
    if not text or text in _STEP_CHOICE_DASHES:
        return ""
    return text[:_STEP_CHOICE_LIMIT]


def remember_step_choices(
    db: Session,
    steps: list[dict] | None,
    antigens: list[dict] | None = None,
) -> None:
    """预设和这次抗原、步骤里的非空名字补进选项表。不删已有选项，横线不进。"""
    pending: list[tuple[str, str]] = list(STEP_CHOICE_PRESETS)
    for row in [*(steps or []), *(antigens or [])]:
        if not isinstance(row, dict):
            continue
        for kind, field in _STEP_CHOICE_FIELDS.items():
            text = _choice_text(row.get(field))
            if text:
                pending.append((kind, text))
    existing = {
        (row.kind, row.name)
        for row in db.scalars(select(SerumImmStepChoice)).all()
    }
    for kind, name in pending:
        if (kind, name) in existing:
            continue
        db.add(SerumImmStepChoice(kind=kind, name=name))
        existing.add((kind, name))


def step_choice_lists(db: Session) -> dict[str, list[str]]:
    grouped = {STEP_CHOICE_LIPID: [], STEP_CHOICE_ADDITIVE: [], STEP_CHOICE_RNA: []}
    seen = {STEP_CHOICE_LIPID: set(), STEP_CHOICE_ADDITIVE: set(), STEP_CHOICE_RNA: set()}
    for kind, name in STEP_CHOICE_PRESETS:
        grouped[kind].append(name)
        seen[kind].add(name)
    rows = db.scalars(select(SerumImmStepChoice).order_by(SerumImmStepChoice.id.asc())).all()
    for row in rows:
        kind = str(row.kind or "")
        name = str(row.name or "").strip()
        if kind not in grouped or not name or name in seen[kind]:
            continue
        grouped[kind].append(name)
        seen[kind].add(name)
    return grouped


EXPERIMENT_CHILD_MODELS = (
    SerumImmMouse,
    SerumImmAntigen,
    SerumAntigenCheck,
    SerumImmStep,
    SerumTiterTarget,
    SerumTiterPc,
    SerumFacsPlate,
    SerumElisaPlate,
    SerumTiterOrder,
)
EXPERIMENT_RELATED_MODELS = (SerumFile, *EXPERIMENT_CHILD_MODELS)
PROJECT_FIELDS = (
    "experiment_id",
    "project_code",
    "project_name",
    "project_purpose",
    "start_date",
    "immunization_interval",
    "target_codes",
    "target_name",
    "target_type",
    "target_size",
    "owner",
    "pm",
    "study_type",
    "assay_method",
    "facs_plate_count",
    "elisa_plate_count",
    "project_status",
    "remark",
    "measure_blocking",
)

PROJECT_CHILD_FIELDS = (
    "mouse_groups",
    "antigens",
    "steps",
    "titer_targets",
    "titer_pcs",
)


def _sync_queue_if_terminal_status_changed(
    db: Session,
    experiment_id: str,
    previous_status: Any,
    current_status: Any,
) -> None:
    was_terminal = str(previous_status or "").strip() in TERMINAL_PROJECT_STATUSES
    is_terminal = str(current_status or "").strip() in TERMINAL_PROJECT_STATUSES
    if was_terminal == is_terminal:
        return
    from modules.immunology.workbench.service import sync_project_queue_status

    sync_project_queue_status(
        db,
        experiment_id,
        is_terminal=is_terminal,
    )


def _compact_identifier(raw: Any) -> str:
    return "".join(str(raw or "").split())


def _normalize_lab_notebook(raw: Any) -> str | None:
    return _compact_identifier(raw) or None


def _is_blank_search(raw: Any) -> bool:
    return str(raw or "").strip() == "空"


def _normalize_project_identifiers(data: dict[str, Any]) -> None:
    project_code = _compact_identifier(data.get("project_code"))
    if project_code:
        data["project_code"] = project_code
    experiment_id = _compact_identifier(data.get("experiment_id"))
    if experiment_id:
        data["experiment_id"] = experiment_id


def _steps_query(experiment_id: str):
    return (
        select(SerumImmStep)
        .where(SerumImmStep.experiment_id == experiment_id)
        .order_by(SerumImmStep.group_id.asc(), SerumImmStep.sort_order.asc(), SerumImmStep.step_id.asc())
    )


def _collect_titer_owners_by_experiment(db: Session, experiment_ids: list[str]) -> dict[str, list[str]]:
    ids = [str(exp_id).strip() for exp_id in experiment_ids if str(exp_id or "").strip()]
    if not ids:
        return {}
    owners_map: dict[str, list[str]] = {exp_id: [] for exp_id in ids}
    seen_map: dict[str, set[str]] = {exp_id: set() for exp_id in ids}
    for exp_id, owners_raw in db.execute(
        select(SerumTiterOrder.experiment_id, SerumTiterOrder.titer_owners).where(
            SerumTiterOrder.experiment_id.in_(ids)
        )
    ).all():
        exp = str(exp_id or "").strip()
        if exp not in owners_map:
            continue
        for name in _normalize_owner_names(owners_raw):
            if name not in seen_map[exp]:
                seen_map[exp].add(name)
                owners_map[exp].append(name)
    return owners_map


# 笼位由小鼠分组汇总显示，不注册为 SQL 表头列。
HEADER_COLUMNS: dict[str, HeaderColumn] = {
    "project_code": HeaderColumn(SerumImmProject.project_code),
    "project_name": HeaderColumn(SerumImmProject.project_name),
    "lab_notebook": HeaderColumn(SerumImmProject.lab_notebook),
    "reviewer": HeaderColumn(SerumImmProject.reviewer, "enum"),
    "mouse_strain_category": csv_column(SerumImmProject.mouse_strain_category),
    "remark": HeaderColumn(SerumImmProject.remark),
    "study_type": HeaderColumn(SerumImmProject.study_type, "enum"),
    "pm": HeaderColumn(SerumImmProject.pm, "enum"),
    "mouse_strain": csv_column(SerumImmProject.mouse_strain),
    "target_name": target_column(SerumImmProject.target_name, SerumImmProject.target_codes),
    "owner": HeaderColumn(SerumImmProject.owner, "enum"),
    "start_date": HeaderColumn(SerumImmProject.start_date, "date"),
    "project_status": HeaderColumn(SerumImmProject.project_status, "enum"),
}


def _project_order_by(data: dict[str, Any]) -> list:
    spec = HEADER_COLUMNS.get(str(data.get("sort_field") or ""))
    if spec is None:
        return [SerumImmProject.id.desc()]
    return list(header_sort_clauses(spec, str(data.get("sort_dir") or ""), SerumImmProject.id))


def _project_target_pairs():
    return select(SerumImmProject.target_name, SerumImmProject.target_codes).where(
        SerumImmProject.project_status != "deleted"
    )


def _project_field_value(field: str, value: Any) -> Any:
    if field == "target_name":
        return uppercase_target_name(value)
    return value


def join_strain_parts(groups: list[dict[str, Any]], key: str) -> str | None:
    values: list[str] = []
    seen: set[str] = set()
    for item in groups:
        for part in str(item.get(key) or "").split("、"):
            text = part.strip()
            if not text or text in seen:
                continue
            seen.add(text)
            values.append(text)
    return "、".join(values) or None


def apply_project_filters(
    stmt,
    data: dict[str, Any],
    *,
    db: Session | None = None,
    header_except: str | None = None,
):
    p_code = data.get("project_code")
    p_codes = data.get("project_codes")
    p_name = data.get("project_name")
    lab_notebook = data.get("lab_notebook")
    cage_position = data.get("cage_position")
    owner = data.get("owner")
    reviewer = data.get("reviewer")
    status = data.get("project_status")
    target_name = data.get("target_name")
    study_type = data.get("study_type")
    pm = data.get("pm")
    mouse_strain = data.get("mouse_strain")
    mouse_strain_category = data.get("mouse_strain_category")

    stmt = stmt.where(SerumImmProject.project_status != "deleted")
    if p_codes:
        stmt = stmt.where(
            or_(
                SerumImmProject.project_code.in_(p_codes),
                SerumImmProject.experiment_id.in_(p_codes),
            )
        )
    elif p_code:
        stmt = stmt.where(
            or_(
                like_contains(SerumImmProject.project_code, p_code),
                like_contains(SerumImmProject.experiment_id, p_code),
            )
        )
    if p_name:
        stmt = stmt.where(like_contains(SerumImmProject.project_name, p_name))
    if lab_notebook:
        if _is_blank_search(lab_notebook):
            stmt = stmt.where(
                or_(
                    SerumImmProject.lab_notebook.is_(None),
                    SerumImmProject.lab_notebook == "",
                )
            )
        else:
            stmt = stmt.where(like_contains(SerumImmProject.lab_notebook, lab_notebook))
    if cage_position:
        if _is_blank_search(cage_position):
            stmt = stmt.where(
                ~select(SerumImmMouse.id)
                .where(
                    SerumImmMouse.experiment_id == SerumImmProject.experiment_id,
                    SerumImmMouse.cage_position.is_not(None),
                    SerumImmMouse.cage_position != "",
                )
                .exists()
            )
        else:
            stmt = stmt.where(
                SerumImmProject.experiment_id.in_(
                    select(SerumImmMouse.experiment_id).where(
                        like_contains(SerumImmMouse.cage_position, cage_position)
                    )
                )
            )
    stmt = restrict(stmt, owner, lambda value: SerumImmProject.owner == value)
    stmt = restrict(stmt, reviewer, lambda value: SerumImmProject.reviewer == value)
    stmt = restrict(stmt, status, _project_status_clause)
    target_clause = recorded_target_clause(
        db,
        SerumImmProject.target_name,
        SerumImmProject.target_codes,
        target_name,
        _project_target_pairs(),
    )
    if target_clause is not None:
        stmt = stmt.where(target_clause)
    stmt = restrict(stmt, study_type, lambda value: SerumImmProject.study_type == value)
    stmt = restrict(stmt, pm, lambda value: SerumImmProject.pm == value)
    stmt = restrict(stmt, mouse_strain, lambda value: csv_token_clause(SerumImmProject.mouse_strain, value))
    stmt = restrict(
        stmt,
        mouse_strain_category,
        lambda value: csv_token_clause(SerumImmProject.mouse_strain_category, value),
    )
    return stmt.where(*header_filter_clauses(db, HEADER_COLUMNS, data.get("field_filters"), except_field=header_except))


def _project_status_clause(status: str):
    if status == "ongoing":
        return or_(
            *(SerumImmProject.project_status.contains(mark) for mark in ONGOING_STATUS_MARKS),
            SerumImmProject.project_status.in_(tuple(ONGOING_FIXED_STATUSES)),
        )
    if status == "completed":
        return SerumImmProject.project_status.in_(tuple(TERMINAL_PROJECT_STATUSES))
    return SerumImmProject.project_status == status


def get_stats(db: Session, data: dict[str, Any] | None = None) -> dict:
    """统计块跟随列表筛选；状态和负责人是统计块自己切换的维度，顶部和表头的这两项都不参与。"""
    own = {"project_status", "owner"}
    scope = without_header_fields({key: value for key, value in (data or {}).items() if key not in own}, own)
    scoped = _project_list_stmt(db, scope).subquery()
    status_counts = db.execute(
        select(scoped.c.project_status, func.count()).group_by(scoped.c.project_status)
    ).all()
    status_dict = {status: count for status, count in status_counts}
    total = sum(status_dict.values())
    ongoing_count = sum(count for status, count in status_dict.items() if is_ongoing_status(status))
    completed_count = sum(count for status, count in status_dict.items() if status in TERMINAL_PROJECT_STATUSES)
    owner_counts = db.execute(select(scoped.c.owner, func.count()).group_by(scoped.c.owner)).all()
    return {
        "total": total,
        "status_counts": {**status_dict, "ongoing": ongoing_count, "completed": completed_count},
        "owner_counts": [{"name": owner or "Unknown", "value": count} for owner, count in owner_counts],
    }


def generate_next_id(db: Session, project_code: str, skip: int = 0) -> str | None:
    """项目编号 + 第 skip+1 个空闲两位序号。

    撞号重试时同一事务的快照看不到别人刚提交的号，所以靠 skip 往后让，而不是重新查。
    """
    project_code = _compact_identifier(project_code)
    if not project_code:
        return None
    existing_suffixes: set[int] = set()
    for experiment_id in db.scalars(
        select(SerumImmProject.experiment_id).where(SerumImmProject.experiment_id.like(f"{project_code}%"))
    ).all():
        suffix = (experiment_id or "")[len(project_code) :]
        if suffix.isdigit():
            existing_suffixes.add(int(suffix))
    for experiment_id in db.scalars(
        select(SerumImmWorkbench.experiment_id).where(
            SerumImmWorkbench.experiment_id.like(f"{project_code}%")
        )
    ).all():
        suffix = (experiment_id or "")[len(project_code) :]
        if suffix.isdigit():
            existing_suffixes.add(int(suffix))
    next_suffix = 0
    for _ in range(max(skip, 0) + 1):
        next_suffix += 1
        while next_suffix in existing_suffixes:
            next_suffix += 1
    return f"{project_code}{next_suffix:02d}"


def _apply_start_date_range(stmt, data: dict[str, Any]):
    if data.get("start_date"):
        stmt = stmt.where(SerumImmProject.start_date >= data["start_date"])
    if data.get("end_date"):
        stmt = stmt.where(SerumImmProject.start_date <= data["end_date"])
    return stmt


def _project_list_stmt(db: Session, data: dict[str, Any]):
    return _apply_start_date_range(apply_project_filters(select(SerumImmProject), data, db=db), data)


def get_column_values(db: Session, data: dict[str, Any] | None) -> dict[str, Any]:
    def apply_filters(stmt, payload: dict[str, Any], field: str):
        return _apply_start_date_range(apply_project_filters(stmt, payload, db=db, header_except=field), payload)

    return header_column_values(db, HEADER_COLUMNS, data, apply_filters, id_column=SerumImmProject.id)


def _cages_by_experiment(db: Session, experiment_ids: list[str]) -> dict[str, str]:
    ids = [str(exp_id).strip() for exp_id in experiment_ids if str(exp_id or "").strip()]
    if not ids:
        return {}
    grouped: dict[str, set[str]] = {}
    for exp_id, cage in db.execute(
        select(SerumImmMouse.experiment_id, SerumImmMouse.cage_position).where(
            SerumImmMouse.experiment_id.in_(ids)
        )
    ).all():
        key = str(exp_id or "").strip()
        value = str(cage or "").strip()
        if not key or not value:
            continue
        grouped.setdefault(key, set()).add(value)
    return {key: "、".join(sorted(cages)) for key, cages in grouped.items()}


MAX_LIST_LIMIT = MAX_PAGE_LIMIT


def get_list(db: Session, data: dict[str, Any]) -> dict:
    page, limit = parse_page_limit(data, max_limit=MAX_LIST_LIMIT)
    stmt = _project_list_stmt(db, data)

    total_stmt = select(func.count()).select_from(stmt.subquery())
    total = db.scalar(total_stmt) or 0
    projects = db.scalars(
        stmt.order_by(*_project_order_by(data))
        .offset((page - 1) * limit)
        .limit(limit)
    ).all()
    experiment_ids = [project.experiment_id for project in projects if project.experiment_id]
    titer_owners_map = _collect_titer_owners_by_experiment(db, experiment_ids)
    cages = _cages_by_experiment(db, experiment_ids)

    items = []
    for project in projects:
        item = project.to_dict()
        item["titer_owners"] = titer_owners_map.get(project.experiment_id or "", [])
        cage = cages.get(str(project.experiment_id or "").strip(), "")
        item["cage_position"] = cage
        item["cage_position_display"] = cage
        items.append(item)
    return {"items": items, "total": total}


def export_list_workbook(db: Session, data: dict[str, Any]) -> tuple[BytesIO, str]:
    from utils.excel import build_list_workbook

    projects = db.scalars(
        _project_list_stmt(db, data or {}).order_by(*_project_order_by(data or {}))
    ).all()
    cages = _cages_by_experiment(
        db, [project.experiment_id for project in projects if project.experiment_id]
    )
    headers = [
        "编号",
        "实验ID",
        "项目名称",
        "实验记录本",
        "审核人",
        "归类鼠型",
        "笼位",
        "实验备注",
        "课题类型",
        "PM",
        "鼠型",
        "靶点",
        "靶点编号",
        "靶点类型",
        "靶点大小",
        "负责人",
        "开始日期",
        "免疫间隔",
        "检测方法",
        "FACS板数",
        "ELISA板数",
        "状态",
        "制备状态",
        "项目目的",
    ]
    rows = []
    for project in projects:
        rows.append([
            project.project_code,
            project.experiment_id,
            project.project_name,
            project.lab_notebook,
            project.reviewer,
            project.mouse_strain_category,
            cages.get(str(project.experiment_id or "").strip(), ""),
            project.remark,
            project.study_type,
            project.pm,
            project.mouse_strain,
            project.target_name,
            ",".join(project.target_codes) if isinstance(project.target_codes, list) else "",
            project.target_type,
            project.target_size,
            project.owner,
            project.start_date,
            project.immunization_interval,
            project.assay_method,
            project.facs_plate_count,
            project.elisa_plate_count,
            project.project_status,
            project.prep_status,
            project.project_purpose,
        ])
    return build_list_workbook(
        sheet_title="免疫实验列表",
        filename_prefix="免疫实验列表",
        headers=headers,
        rows=rows,
    )


def _load_project_children(db: Session, experiment_id: str | None) -> dict[str, list[dict]]:
    return {
        "mouse_groups": [
            item.to_dict()
            for item in db.scalars(
                select(SerumImmMouse)
                .where(SerumImmMouse.experiment_id == experiment_id)
                .order_by(SerumImmMouse.id.asc())
            ).all()
        ],
        "antigens": [
            item.to_dict()
            for item in db.scalars(
                select(SerumImmAntigen)
                .where(SerumImmAntigen.experiment_id == experiment_id)
                .order_by(SerumImmAntigen.id.asc())
            ).all()
        ],
        "steps": [
            item.to_dict()
            for item in db.scalars(_steps_query(str(experiment_id or ""))).all()
        ],
        "titer_pcs": [
            item.to_dict()
            for item in db.scalars(
                select(SerumTiterPc)
                .where(SerumTiterPc.experiment_id == experiment_id)
                .order_by(SerumTiterPc.id.asc())
            ).all()
        ],
        "titer_targets": [
            item.to_dict()
            for item in db.scalars(
                select(SerumTiterTarget)
                .where(SerumTiterTarget.experiment_id == experiment_id)
                .order_by(SerumTiterTarget.id.asc())
            ).all()
        ],
    }


def _project_snapshot(db: Session, project: SerumImmProject) -> dict:
    snapshot = project.to_dict()
    snapshot.update(_load_project_children(db, project.experiment_id))
    return snapshot


def _project_revision(snapshot: dict) -> str:
    revision_input = {
        "header": {field: snapshot.get(field) for field in PROJECT_FIELDS},
        "children": {
            field: snapshot.get(field, [])
            for field in PROJECT_CHILD_FIELDS
        },
    }
    encoded = json.dumps(
        revision_input,
        ensure_ascii=False,
        sort_keys=True,
        default=str,
        separators=(",", ":"),
    ).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def get_detail(
    db: Session,
    project_id: int | None = None,
    experiment_id: str | None = None,
) -> dict | None:
    project = None
    if project_id:
        project = db.get(SerumImmProject, project_id)
    else:
        normalized = str(experiment_id or "").strip()
        compacted = "".join(normalized.split())
        if not compacted:
            return None
        project = db.scalar(
            select(SerumImmProject).where(
                SerumImmProject.experiment_id == normalized,
                SerumImmProject.project_status != "deleted",
            )
        )
        if project is None and compacted != normalized:
            project = db.scalar(
                select(SerumImmProject).where(
                    SerumImmProject.experiment_id == compacted,
                    SerumImmProject.project_status != "deleted",
                )
            )
        if project is None:
            project = db.scalar(
                select(SerumImmProject)
                .where(
                    SerumImmProject.project_code == compacted,
                    SerumImmProject.project_status != "deleted",
                )
                .order_by(SerumImmProject.id.desc())
            )
    if not project:
        return None
    exp_id = project.experiment_id
    data = _project_snapshot(db, project)
    data["project_revision"] = _project_revision(data)
    data["titer_owners"] = _collect_titer_owners_by_experiment(db, [exp_id]).get(exp_id, [])
    data["immuno_method"] = _immuno_method_for_experiment(db, exp_id)
    return data


def _immuno_method_for_experiment(db: Session, experiment_id: str | None) -> list[str]:
    eid = str(experiment_id or "").strip()
    if not eid:
        return []
    values = db.scalars(
        select(SerumImmWorkbench.immuno_method).where(SerumImmWorkbench.experiment_id == eid)
    ).all()
    found: list[str] = []
    for raw in values:
        for part in str(raw or "").split(","):
            text = part.strip()
            if text and text not in found:
                found.append(text)
    return found


def get_mouse_groups(db: Session, experiment_id: str) -> list[dict]:
    normalized = str(experiment_id or "").strip()
    if not normalized:
        raise ValueError("experiment_id 不能为空")
    rows = db.scalars(
        select(SerumImmMouse)
        .where(SerumImmMouse.experiment_id == normalized)
        .order_by(SerumImmMouse.id.asc())
    ).all()
    return [item.to_dict() for item in rows]


def save_mouse_registry(db: Session, data: dict[str, Any]) -> dict:
    experiment_id = str(data.get("experiment_id") or "").strip()
    if not experiment_id:
        raise ValueError("experiment_id 不能为空")
    if not lock_experiment_owner(db, experiment_id):
        raise ValueError("项目不存在或实验 ID 已变更")

    row = None
    raw_id = data.get("id")
    if raw_id not in (None, ""):
        row = db.scalar(
            select(SerumImmMouse).where(
                SerumImmMouse.id == int(raw_id),
                SerumImmMouse.experiment_id == experiment_id,
            )
        )
    if row is None:
        group_id = str(data.get("group_id") or "").strip()
        if not group_id:
            raise ValueError("缺少 id 或 group_id")
        row = db.scalar(
            select(SerumImmMouse).where(
                SerumImmMouse.experiment_id == experiment_id,
                SerumImmMouse.group_id == group_id,
            )
        )
    if not row:
        raise NotFoundError("小鼠分组不存在")

    if "mouse_registry" in data:
        row.mouse_registry = data.get("mouse_registry")
    if "mouse_no_list" in data:
        row.mouse_no_list = str(data.get("mouse_no_list") or "")
    db.commit()
    db.refresh(row)
    return row.to_dict()


def _update_fields(obj, item: dict[str, Any], skip: set[str]) -> None:
    for key, value in item.items():
        if key not in skip and hasattr(obj, key):
            setattr(obj, key, value)


def incremental_update(db: Session, model_class, items: list[dict], experiment_id: str, id_field: str = "id") -> list:
    if not isinstance(items, list):
        raise ValueError("子表数据格式不正确")
    if any(not isinstance(item, dict) for item in items):
        raise ValueError("子表数据格式不正确")
    existing = list(
        db.scalars(
            select(model_class).where(model_class.experiment_id == experiment_id)
        ).all()
    )
    existing_by_id = {
        int(getattr(item, id_field)): item
        for item in existing
    }
    supplied_ids: list[int] = []
    for item in items:
        raw_id = item.get(id_field)
        if raw_id in (None, ""):
            continue
        try:
            item_id = int(raw_id)
        except (TypeError, ValueError) as exc:
            raise ValueError("子表记录 ID 不正确") from exc
        if item_id <= 0:
            raise ValueError("子表记录 ID 不正确")
        supplied_ids.append(item_id)
    if len(supplied_ids) != len(set(supplied_ids)):
        raise ValueError("子表记录 ID 重复")
    if any(item_id not in existing_by_id for item_id in supplied_ids):
        raise ValueError("子表记录不属于当前项目")

    submitted_ids: set[int] = set()
    inserted = []
    for item in items:
        values = dict(item)
        raw_id = values.pop(id_field, None)
        if raw_id not in (None, ""):
            item_id = int(raw_id)
            obj = existing_by_id[item_id]
            _update_fields(obj, values, {"experiment_id"})
            obj.experiment_id = experiment_id
            submitted_ids.add(item_id)
            continue
        values["experiment_id"] = experiment_id
        obj = model_class(**values)
        db.add(obj)
        inserted.append(obj)

    for item_id, obj in existing_by_id.items():
        if item_id not in submitted_ids:
            db.delete(obj)
    return inserted


def bulk_insert(db: Session, model_class, items: list[dict], experiment_id: str, id_field: str = "id") -> list:
    inserted = []
    for item in items:
        item_data = {key: value for key, value in item.items() if key != id_field}
        item_data["experiment_id"] = experiment_id
        obj = model_class(**item_data)
        db.add(obj)
        inserted.append(obj)
    return inserted


def _titer_upload_root() -> Path:
    return Path(get_settings().repository_root) / "uploads" / "titer_files"


def _next_available_path(path: Path) -> Path:
    if not path.exists():
        return path
    stamp = now_local().strftime("%Y%m%d%H%M%S")
    candidate = path.with_name(f"{path.stem}_{stamp}{path.suffix}")
    index = 1
    while candidate.exists():
        candidate = path.with_name(f"{path.stem}_{stamp}_{index}{path.suffix}")
        index += 1
    return candidate


def _move_titer_experiment_dir(old_eid: str, new_eid: str) -> dict[str, str]:
    upload_root = _titer_upload_root()
    old_dir = upload_root / old_eid
    new_dir = upload_root / new_eid
    path_map: dict[str, str] = {}
    if not old_dir.exists():
        return path_map
    if not new_dir.exists():
        new_dir.parent.mkdir(parents=True, exist_ok=True)
        shutil.move(str(old_dir), str(new_dir))
        return path_map

    for source in old_dir.rglob("*"):
        if not source.is_file():
            continue
        relative = source.relative_to(old_dir).as_posix()
        target = _next_available_path(new_dir / relative)
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.move(str(source), str(target))
        path_map[relative] = f"/titer_files/{new_eid}/{target.relative_to(new_dir).as_posix()}"
    return path_map


def _rewrite_titer_file_path(file_path: str | None, old_eid: str, new_eid: str, path_map: dict[str, str]) -> str | None:
    if not file_path:
        return file_path
    old_prefix = f"/titer_files/{old_eid}/"
    if not file_path.startswith(old_prefix):
        return file_path
    relative = file_path[len(old_prefix) :]
    return path_map.get(relative, f"/titer_files/{new_eid}/{relative}")


def rename_experiment_related_records(db: Session, old_eid: str | None, new_eid: str | None) -> None:
    if not old_eid or not new_eid or old_eid == new_eid:
        return
    path_map = _move_titer_experiment_dir(old_eid, new_eid)
    for record in db.scalars(select(SerumFile).where(SerumFile.experiment_id == old_eid)).all():
        record.file_path = _rewrite_titer_file_path(record.file_path, old_eid, new_eid, path_map)
        record.experiment_id = new_eid
    for model in EXPERIMENT_CHILD_MODELS:
        for record in db.scalars(select(model).where(model.experiment_id == old_eid)).all():
            record.experiment_id = new_eid


def update_project_identifiers(
    db: Session,
    project: SerumImmProject,
    project_code: Any,
    experiment_id: Any = None,
) -> str:
    code = _compact_identifier(project_code)
    if not code:
        raise ValueError("项目编号不能为空")

    stored_eid = str(project.experiment_id or "")
    compact_eid = _compact_identifier(stored_eid)
    requested_eid = _compact_identifier(experiment_id)
    code_changed = code != _compact_identifier(project.project_code)
    if code_changed and (not requested_eid or requested_eid == compact_eid):
        requested_eid = generate_next_id(db, code) or ""
    new_eid = requested_eid or compact_eid
    if not new_eid:
        raise ValueError("实验 ID 不能为空")

    eid_changed = stored_eid != new_eid
    if eid_changed:
        if db.scalar(
            select(SerumImmProject).where(
                SerumImmProject.experiment_id == new_eid,
                SerumImmProject.id != project.id,
            )
        ):
            raise ValueError("实验 ID 已存在")
        if db.scalar(
            select(SerumImmWorkbench).where(SerumImmWorkbench.experiment_id == new_eid)
        ):
            raise ValueError("实验 ID 已被工作台记录占用")

    project.project_code = code
    project.experiment_id = new_eid
    if eid_changed:
        rename_experiment_related_records(db, stored_eid, new_eid)
    if code_changed or eid_changed:
        if stored_eid:
            for workbench in db.scalars(
                select(SerumImmWorkbench).where(
                    SerumImmWorkbench.experiment_id == stored_eid
                )
            ).all():
                workbench.project_code = code
                workbench.experiment_id = new_eid
        db.flush()
    return new_eid


def validate_scheme_graph(payload: dict[str, Any]) -> None:
    mouse_groups = payload["mouse_groups"]
    antigens = payload["antigens"]
    steps = payload["steps"]
    group_ids = [str(item.get("group_id") or "").strip() for item in mouse_groups]
    antigen_ids = [str(item.get("antigen_id") or "").strip() for item in antigens]

    if any(not item for item in group_ids):
        raise ValueError("小鼠分组的组别不能为空")
    if len(group_ids) != len(set(group_ids)):
        raise ValueError("小鼠分组的组别不能重复")
    if any(not item for item in antigen_ids):
        raise ValueError("抗原 ID 不能为空")
    if len(antigen_ids) != len(set(antigen_ids)):
        raise ValueError("抗原 ID 不能重复")

    group_set = set(group_ids)
    antigen_set = set(antigen_ids)
    for step in steps:
        group_id = str(step.get("group_id") or "").strip()
        if not group_id or group_id not in group_set:
            raise ValueError("免疫步骤引用了不存在的小鼠分组")
        raw_antigens = step.get("antigen_id")
        if isinstance(raw_antigens, list):
            refs = [str(item).strip() for item in raw_antigens if str(item).strip()]
        else:
            refs = [
                item.strip()
                for item in str(raw_antigens or "").replace("，", ",").split(",")
                if item.strip()
            ]
        if any(item != "N/A" and item not in antigen_set for item in refs):
            raise ValueError("免疫步骤引用了不存在的抗原")


def _coerce_measure_blocking(value: object) -> str:
    text = str(value if value is not None else "").strip()
    if text in {"", "否"}:
        return "否"
    if text == "是":
        return "是"
    raise ValueError("是否测阻断实验只能填写“是”或“否”")


def save_serum(db: Session, data: dict[str, Any]) -> dict:
    data = dict(data or {})
    for field in PROJECT_CHILD_FIELDS:
        if field not in data or not isinstance(data[field], list):
            raise ValueError(f"项目数据不完整：缺少 {field}")
    validate_scheme_graph(data)
    normalize_step_rna_kind(data.get("steps"))
    normalize_step_rna_kind(data.get("antigens"))
    normalize_segment_choice(data.get("steps"))
    normalize_segment_choice(data.get("antigens"))
    expected_revision = str(data.pop("project_revision", "") or "").strip()
    _normalize_project_identifiers(data)
    project_id = data.get("id")
    new_eid = data.get("experiment_id")
    new_mice = new_antigens = new_steps = new_targets = new_pcs = []

    if project_id:
        project = lock_project_by_id(db, int(project_id))
        if not project:
            raise NotFoundError("项目不存在")
        if not expected_revision:
            raise ValueError("项目版本缺失，请刷新后重试")
        if expected_revision != _project_revision(_project_snapshot(db, project)):
            raise ConflictError("项目已被其他用户修改，请刷新后重试")
        previous_project_status = str(project.project_status or "").strip()
        new_eid = update_project_identifiers(
            db,
            project,
            data.get("project_code"),
            new_eid,
        )
        data["project_code"] = project.project_code
        data["experiment_id"] = new_eid
        if "measure_blocking" in data:
            data["measure_blocking"] = _coerce_measure_blocking(data.get("measure_blocking"))
        else:
            data["measure_blocking"] = "是" if str(project.measure_blocking or "").strip() == "是" else "否"
        for field in PROJECT_FIELDS:
            if field in {"project_code", "experiment_id"}:
                continue
            setattr(project, field, _project_field_value(field, data.get(field)))
        new_mice = incremental_update(db, SerumImmMouse, data["mouse_groups"], new_eid)
        new_antigens = incremental_update(db, SerumImmAntigen, data["antigens"], new_eid)
        new_steps = incremental_update(db, SerumImmStep, data["steps"], new_eid, id_field="step_id")
        new_targets = incremental_update(db, SerumTiterTarget, data["titer_targets"], new_eid)
        new_pcs = incremental_update(db, SerumTiterPc, data["titer_pcs"], new_eid)
    else:
        if not _compact_identifier(data.get("project_code")):
            raise ValueError("项目编号不能为空，无法生成实验 ID")
        if "measure_blocking" in data:
            data["measure_blocking"] = _coerce_measure_blocking(data.get("measure_blocking"))
        else:
            data["measure_blocking"] = "否"
        project = SerumImmProject(
            **{field: _project_field_value(field, data.get(field)) for field in PROJECT_FIELDS}
        )

        def assign_experiment_id(attempt: int) -> None:
            project.experiment_id = generate_next_id(db, data.get("project_code"), skip=attempt)

        insert_with_retry(db, project, assign_experiment_id, conflict_message="实验 ID 分配冲突，请重试")
        new_eid = project.experiment_id
        new_mice = bulk_insert(db, SerumImmMouse, data["mouse_groups"], new_eid)
        new_antigens = bulk_insert(db, SerumImmAntigen, data["antigens"], new_eid)
        new_steps = bulk_insert(db, SerumImmStep, data["steps"], new_eid, id_field="step_id")
        new_targets = bulk_insert(db, SerumTiterTarget, data["titer_targets"], new_eid)
        new_pcs = bulk_insert(db, SerumTiterPc, data["titer_pcs"], new_eid)

    remember_step_choices(db, data.get("steps"), data.get("antigens"))
    mouse_groups = data.get("mouse_groups", [])
    project.mouse_strain = join_strain_parts(mouse_groups, "mouse_strain") or ""
    project.mouse_strain_category = join_strain_parts(mouse_groups, "mouse_strain_category") or ""
    db.flush()
    if project_id:
        _sync_queue_if_terminal_status_changed(
            db,
            str(project.experiment_id or ""),
            previous_project_status,
            project.project_status,
        )
    _create_titer_order_for_saved_project(db, project)
    project_revision = _project_revision(_project_snapshot(db, project))
    db.commit()

    response = {
        "id": project.id,
        "experiment_id": project.experiment_id,
        "project_code": project.project_code,
        "project_revision": project_revision,
    }
    if new_mice:
        response["new_mouse_records"] = [item.to_dict() for item in new_mice]
    if new_antigens:
        response["new_antigen_records"] = [item.to_dict() for item in new_antigens]
    if new_steps:
        response["new_step_records"] = [item.to_dict() for item in new_steps]
    if new_targets:
        response["new_target_records"] = [item.to_dict() for item in new_targets]
    if new_pcs:
        response["new_pc_records"] = [item.to_dict() for item in new_pcs]
    return response


def delete_serum(db: Session, project_id: int) -> None:
    project = lock_project_by_id(db, project_id)
    if not project:
        raise NotFoundError("项目不存在")
    exp_id = project.experiment_id
    for model in EXPERIMENT_RELATED_MODELS:
        for record in db.scalars(select(model).where(model.experiment_id == exp_id)).all():
            db.delete(record)
    db.delete(project)
    db.commit()


def update_status(db: Session, project_id: int, project_status: str) -> None:
    project_status = clean_field_text(project_status)
    if not project_status:
        raise ValueError("状态不能为空")
    if project_status == "deleted":
        raise ValueError("删除请使用删除操作")
    if len(project_status) > 64:
        raise ValueError("状态不能超过 64 个字符")
    project = db.get(SerumImmProject, project_id)
    if not project:
        raise NotFoundError("项目不存在")
    previous_project_status = str(project.project_status or "").strip()
    project.project_status = project_status
    _sync_queue_if_terminal_status_changed(
        db,
        str(project.experiment_id or ""),
        previous_project_status,
        project_status,
    )
    db.commit()


def update_lab_notebook(db: Session, project_id: int, lab_notebook: str | None) -> str | None:
    project = db.get(SerumImmProject, project_id)
    if not project:
        raise NotFoundError("项目不存在")
    value = _normalize_lab_notebook(lab_notebook)
    if value and len(value) > 64:
        raise ValueError("实验记录本号过长")
    project.lab_notebook = value
    db.commit()
    return value


def update_reviewer(db: Session, project_id: int, reviewer: str | None) -> str | None:
    project = db.get(SerumImmProject, project_id)
    if not project:
        raise NotFoundError("项目不存在")
    value = str(reviewer or "").strip() or None
    if value and len(value) > 64:
        raise ValueError("审核人不能超过 64 个字")
    project.reviewer = value
    db.commit()
    return value


def update_cage_position(db: Session, project_id: int, cage_position: str | None) -> None:
    project = lock_project_by_id(db, project_id)
    if not project:
        raise NotFoundError("项目不存在")
    mice = db.scalars(
        select(SerumImmMouse).where(SerumImmMouse.experiment_id == project.experiment_id)
    ).all()
    if not mice:
        raise BusinessError("鼠鼠不存在", error_code=SERUM_CAGE_NO_MOUSE)
    for mouse in mice:
        mouse.cage_position = cage_position
    db.commit()


def update_prep_status(db: Session, experiment_id: str, prep_status: str | None) -> None:
    project = db.scalar(select(SerumImmProject).where(SerumImmProject.experiment_id == experiment_id))
    if not project:
        raise NotFoundError("项目不存在")
    project.prep_status = prep_status
    db.commit()


def _next_scheduled_status(rec: dict[str, Any], today: str) -> str | None:
    if today < rec["min_d"]:
        return f"待{rec['min_stage']}"
    if rec.get("next_stage"):
        return f"待{rec['next_stage']}"
    return None


def _build_immunization_schedule(db: Session, experiment_ids: list[str], today: str) -> dict[str, dict[str, Any]]:
    if not experiment_ids:
        return {}
    steps = db.execute(
        select(SerumImmStep.experiment_id, SerumImmStep.date_actual, SerumImmStep.stage_name).where(
            SerumImmStep.experiment_id.in_(experiment_ids),
            date_present(SerumImmStep.date_actual),
            SerumImmStep.stage_name.is_not(None),
            SerumImmStep.stage_name != "",
        )
    )
    info: dict[str, dict[str, Any]] = {}
    for exp, date_value, stage in steps:
        date_value = (date_value or "").strip()
        stage = (stage or "").strip()
        rec = info.setdefault(
            exp,
            {"min_d": date_value, "min_stage": stage, "max_d": date_value, "next_d": None, "next_stage": None},
        )
        if date_value < rec["min_d"]:
            rec["min_d"], rec["min_stage"] = date_value, stage
        if date_value > rec["max_d"]:
            rec["max_d"] = date_value
        if date_value > today and (rec["next_d"] is None or date_value < rec["next_d"]):
            rec["next_d"], rec["next_stage"] = date_value, stage
    return info


def _create_titer_order_for_saved_project(db: Session, project: SerumImmProject) -> None:
    """保存正在提交的这一单时，按 auto_update_status 同一套条件建采血空单。

    下一步是待采血且 next_d 有值才建。结题、无效价处死不建。同一次数已有则由
    create_titer_order_for_blood_collection_if_absent 跳过。不扫其他项目。
    """
    experiment_id = str(project.experiment_id or "").strip()
    if not experiment_id or (project.project_status or "") in TERMINAL_PROJECT_STATUSES:
        return
    today = now_local().strftime("%Y-%m-%d")
    rec = _build_immunization_schedule(db, [experiment_id], today).get(experiment_id)
    if not rec or today >= rec["max_d"]:
        return
    if _next_scheduled_status(rec, today) == PENDING_BLOOD_COLLECTION_STATUS and rec.get("next_d"):
        create_titer_order_for_blood_collection_if_absent(db, project, rec["next_d"])


def auto_update_status(db: Session, filters: dict[str, Any] | None = None) -> dict:
    filters = filters or {}
    proj_stmt = apply_project_filters(select(SerumImmProject), filters, db=db)
    if filters.get("start_date"):
        proj_stmt = proj_stmt.where(SerumImmProject.start_date >= filters["start_date"])
    if filters.get("end_date"):
        proj_stmt = proj_stmt.where(SerumImmProject.start_date <= filters["end_date"])
    projects = db.scalars(proj_stmt).all()
    if not projects:
        return {"message": "未找到符合条件的项目", "updated_count": 0, "titer_order_created_count": 0}

    today = now_local().strftime("%Y-%m-%d")
    schedule_exp_ids = [
        project.experiment_id
        for project in projects
        if project.experiment_id and (project.project_status or "") not in TERMINAL_PROJECT_STATUSES
    ]
    schedule = _build_immunization_schedule(db, schedule_exp_ids, today)

    updated_count = 0
    titer_order_created_count = 0
    dry_run = bool(filters.get("dry_run"))
    for project in projects:
        if not project.experiment_id:
            continue
        status = project.project_status or ""
        rec = schedule.get(project.experiment_id)
        if not rec or today >= rec["max_d"]:
            continue

        next_status = _next_scheduled_status(rec, today)

        if status not in TERMINAL_PROJECT_STATUSES:
            if not dry_run and next_status == PENDING_BLOOD_COLLECTION_STATUS and rec.get("next_d"):
                if create_titer_order_for_blood_collection_if_absent(db, project, rec["next_d"]):
                    titer_order_created_count += 1

        if status in STATUS_AUTO_UPDATE_SKIP_STATUSES:
            continue
        if next_status and project.project_status != next_status:
            if not dry_run:
                project.project_status = next_status
            updated_count += 1
    if dry_run:
        db.rollback()
    else:
        db.commit()
    return {
        "message": "状态更新成功",
        "updated_count": updated_count,
        "titer_order_created_count": titer_order_created_count,
    }


def search_recorded_targets(db: Session, keyword: str = "", limit: int = DEFAULT_RECORDED_TARGET_LIMIT) -> list[dict]:
    return recorded_target_search(db, _project_target_pairs(), keyword, limit)


def get_filter_options(db: Session) -> dict:
    def distinct_values(column):
        rows = db.execute(select(column).distinct().where(column.is_not(None), column != "").order_by(column)).all()
        return [row[0] for row in rows if row[0]]

    def token_values(column):
        result: set[str] = set()
        for value in distinct_values(column):
            for part in str(value).split("、"):
                if part.strip():
                    result.add(part.strip())
        return sorted(result)

    return {
        "owners": distinct_values(SerumImmProject.owner),
        "reviewers": distinct_values(SerumImmProject.reviewer),
        "study_types": distinct_values(SerumImmProject.study_type),
        "pms": distinct_values(SerumImmProject.pm),
        "mouse_strains": token_values(SerumImmProject.mouse_strain),
        "mouse_strain_categories": token_values(SerumImmProject.mouse_strain_category),
        "statuses": distinct_values(SerumImmProject.project_status),
    }



def _cell_display_width(value: Any) -> float:
    if value is None:
        return 0.0
    if hasattr(value, "strftime"):
        return float(len(value.strftime("%Y-%m-%d")))
    width = 0.0
    for ch in str(value):
        width += 2.0 if ord(ch) > 127 else 1.0
    return width


def _auto_fit_worksheet_columns(
    ws,
    *,
    min_width: float = 8.0,
    max_width: float = 50.0,
    padding: float = 2.0,
) -> None:
    for col_idx in range(1, ws.max_column + 1):
        content_width = max(
            (_cell_display_width(ws.cell(row=row_idx, column=col_idx).value) for row_idx in range(1, ws.max_row + 1)),
            default=0.0,
        )
        letter = get_column_letter(col_idx)
        ws.column_dimensions[letter].width = min(max(content_width + padding, min_width), max_width)


def export_mouse_workbook(db: Session, data: dict[str, Any]) -> tuple[BytesIO, str]:
    stmt = apply_project_filters(select(SerumImmProject), data, db=db)
    projects = db.scalars(stmt.order_by(SerumImmProject.id.desc())).all()
    filename = f"小鼠免疫导出_{now_local().strftime('%Y%m%d_%H%M%S')}.xlsx"

    wb = Workbook()
    ws = wb.active
    ws.title = "血清实验数据导出"
    headers = ["项目编号", "实际日期", "靶点", "鼠型", "组别", "只数", "笼位", "抗原种属", "抗原类型", "抗原名称", "原液浓度", "剂量", "给药途径", "免疫阶段", "免疫备注", "备注", "免疫负责人"]
    ws.append(headers)
    for cell in ws[1]:
        cell.font = Font(name="微软雅黑", size=11, bold=True)
    ws.freeze_panes = "A2"

    exp_ids = [project.experiment_id for project in projects if project.experiment_id]
    if exp_ids:
        all_mice = db.scalars(select(SerumImmMouse).where(SerumImmMouse.experiment_id.in_(exp_ids))).all()
        all_antigens = db.scalars(select(SerumImmAntigen).where(SerumImmAntigen.experiment_id.in_(exp_ids))).all()
        steps_stmt = select(SerumImmStep).where(SerumImmStep.experiment_id.in_(exp_ids))
        if data.get("start_date"):
            steps_stmt = steps_stmt.where(SerumImmStep.date_actual >= data["start_date"])
        if data.get("end_date"):
            steps_stmt = steps_stmt.where(SerumImmStep.date_actual <= data["end_date"])
        all_steps = db.scalars(steps_stmt.order_by(SerumImmStep.date_actual.asc())).all()

        mice_by_exp = defaultdict(list)
        for mouse in all_mice:
            mice_by_exp[mouse.experiment_id].append(mouse)
        antigens_by_exp = defaultdict(dict)
        for antigen in all_antigens:
            antigens_by_exp[antigen.experiment_id][antigen.antigen_id] = antigen
        steps_by_exp = defaultdict(lambda: defaultdict(list))
        for step in all_steps:
            steps_by_exp[step.experiment_id][step.group_id].append(step)

        for project in projects:
            for mouse in mice_by_exp.get(project.experiment_id, []):
                for step in steps_by_exp.get(project.experiment_id, {}).get(mouse.group_id, []):
                    antigen_info = _resolve_antigen_info(antigens_by_exp.get(project.experiment_id, {}), step.antigen_id)
                    ws.append([
                        project.project_code,
                        step.date_actual,
                        project.target_name,
                        mouse.mouse_strain,
                        mouse.group_id,
                        mouse.mouse_count,
                        mouse.cage_position,
                        antigen_info.get("species", ""),
                        antigen_info.get("antigen_type", ""),
                        antigen_info.get("antigen_name", ""),
                        antigen_info.get("stock_conc", ""),
                        step.antigen_dose,
                        step.route,
                        step.stage_name,
                        step.remark,
                        project.remark,
                        project.owner or "",
                    ])

    _auto_fit_worksheet_columns(ws)

    output = BytesIO()
    wb.save(output)
    output.seek(0)
    return output, filename


def _resolve_antigen_info(antigen_dict: dict, antigen_id: str | None) -> dict:
    if not antigen_id:
        return {}
    if "," not in str(antigen_id):
        antigen = antigen_dict.get(antigen_id)
        return antigen.to_dict() if antigen else {}
    antigen_ids = [item.strip() for item in str(antigen_id).split(",") if item.strip()]
    antigens = [antigen_dict.get(item) for item in antigen_ids if antigen_dict.get(item)]
    return {
        "species": " + ".join([item.species or "" for item in antigens]),
        "antigen_type": " + ".join([item.antigen_type or "" for item in antigens]),
        "antigen_name": " + ".join([item.antigen_name or "" for item in antigens]),
        "stock_conc": " + ".join([item.stock_conc or "" for item in antigens]),
    }
