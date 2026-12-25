import hashlib
import math
import re
import secrets
import shutil
import string
from contextlib import contextmanager
from contextvars import ContextVar, Token
from datetime import datetime
from functools import wraps
from io import BytesIO
from pathlib import Path
from typing import Any, NamedTuple

from fastapi import UploadFile
from PIL import Image
from sqlalchemy import and_, false, func, not_, or_, select
from sqlalchemy.exc import IntegrityError
from modules.molecular_cell.menu_unread.service import remember_new, sync_scope
from modules.molecular_cell.module_manage import reject_remark_change
from modules.molecular_cell.permissions import (
    ClosedLibraryAccess,
    closed_library_access,
    closed_library_can_edit,
    closed_library_can_view,
)
from sqlalchemy.orm import Session

from core.config import get_settings
from core.errors import ConflictError, ForbiddenError, NotFoundError
from integrations import drm_service
from models.discovery import (
    DiscoveryCellBank, DiscoveryNgsRun, DiscoveryPhage, DiscoveryPhageLibrary, DiscoveryPhageSource, DiscoveryWorkbench,
)
from models.molecular_cell import (
    LIBRARY_PRIMER_REFERENCE_FIELDS,
    MolecularCellCheckoutItem,
    MolecularCellCheckoutRequest,
    MolecularLibraryInbound,
    MolecularLibraryInboundImage,
    MolecularLibraryOrder,
    MolecularLibraryResultFile,
    MolecularLibraryResultLink,
    MolecularLibraryResultPackage,
    MolecularPrimerIndexCatalog,
    MolecularTransfectionOrder,
)
from modules.discovery.phage import service as phage_service
from modules.discovery.workbench.constants import (
    MOUSE_STRAIN_OPTIONS,
    SCREENING_METHOD_BEACON,
    SCREENING_METHOD_DAPU,
    SCREENING_METHOD_PHAGE,
)
from modules.discovery.workbench.constants import (
    PLAN_STATUS_PLANNING as DISCOVERY_PLANNING,
)
from modules.discovery.workbench.constants import (
    PLAN_STATUS_SINGLE_CELL as DISCOVERY_SINGLE_CELL,
)
from modules.discovery.workbench.constants import (
    PLAN_STATUS_WAIT_BOOST as DISCOVERY_WAIT_BOOST,
)
from modules.discovery.workbench.constants import (
    PLAN_STATUS_WAIT_HARVEST as DISCOVERY_WAIT_HARVEST,
)
from modules.discovery.workbench.constants import (
    PLAN_STATUS_WAIT_LIBRARY as DISCOVERY_WAIT_LIBRARY,
)
from modules.discovery.workbench.constants import (
    PLAN_STATUS_WAIT_PHAGE as DISCOVERY_WAIT_PHAGE,
)
from modules.discovery.workbench.constants import (
    PLAN_STATUS_WAIT_SEQ as DISCOVERY_WAIT_SEQ,
)
from modules.discovery.workbench.constants import (
    PLAN_STATUS_OPTIONS as DISCOVERY_STATUS_OPTIONS,
)
from modules.discovery.workbench.constants import (
    TERMINAL_STATUSES as DISCOVERY_TERMINAL_STATUSES,
)
from modules.molecular_cell.library_orders.result_upload import (
    ARM_STATUSES,
    IMAGE_EXTENSIONS,
    MATCHED_STATUSES,
    READ_EXTENSIONS,
    ROLE_GEL,
    ROLE_READ,
    SEQUENCE_NOT_FOUND,
    TRACE_EXTENSIONS,
    clean_path_part,
    extension_of,
    is_short,
    library_code_stem,
    library_codes_in_name,
    longest_library_code,
    loose_file_role,
    month_directory,
    normalize_relative_path,
    other_directory,
    package_file_role,
    package_name,
    package_signature,
    plain_status,
    plan_upload_paths,
    read_direction,
    sequence_check,
    sequence_check_text,
)
from utils.batch_save import (
    check_expected,
    lock_rows_by_id,
    parse_batch_items,
)
from utils.clock import now_local, today_local
from utils.codes import is_duplicate_key
from utils.filter_values import (
    DEFAULT_RECORDED_TARGET_LIMIT,
    clean_field_text,
    code_search_clause,
    filter_terms,
    like_contains,
    match_any,
    recorded_target_clause,
    recorded_target_search,
)
from utils.header_filters import (
    HeaderColumn,
    csv_column,
    csv_token_clause,
    header_column_values,
    header_columns,
    header_filter_clauses,
    header_sort_clauses,
    json_array_column,
    target_column,
    without_header_fields,
)
from utils.model_fields import clean_field, clean_text, model_fields
from utils.normalize import (
    normalize_choice,
    normalize_plate_nos,
    normalize_priority,
    order_tokens,
    parse_date,
    parse_row_id,
    split_tokens,
)
from utils.pagination import paginate_select
from utils.uploads import read_limited, upload_filename
from utils.workbench_queue import DEFAULT_PRIORITY, PRIORITY_OPTIONS

MISSING_ROW = "文库构建工单不存在"
LIBRARY_CODE_CONFLICT = "建库编号已被其他工单使用，请刷新后重试"
MISSING_FILE = "结果文件不存在"
MISSING_DISCOVERY = "发现工作台记录不存在"
MISSING_CATALOG = "引物或Index字典记录不存在"
OUT_OF_SCOPE = "只能使用你可查看的建库类型"
EDIT_OUT_OF_SCOPE = "只能编辑你有权限的建库类型"
MANAGE_OUT_OF_SCOPE = "只能管理你有权限的建库类型"
_SCOPE_UNSET = object()

# 当前用户可见的建库类型：由路由按建库类型权限点算出，不取自请求；None 表示不限。
# 查看和修改共用这一个范围：范围外的已有工单按不存在处理，建成或改成范围外的类型按无权限拒绝。
TypeScope = frozenset[str] | None
# 未绑定时不收窄，已有测试和发现台交接以外的直接调用保持原样。
# None 是超级管理员：这四类不收窄。ClosedLibraryAccess 才按查看/编辑集合收。
_CLOSED_UNBOUND = object()
_closed_access: ContextVar[object] = ContextVar("library_closed_access", default=_CLOSED_UNBOUND)


def bind_closed_library(access: ClosedLibraryAccess | None) -> Token:
    return _closed_access.set(access)


def reset_closed_library(token: Token) -> None:
    _closed_access.reset(token)


@contextmanager
def bound_closed_library(permissions, is_superuser: bool, job_no: str | None):
    """按工号绑上这四类的范围。给文库页以外的交接入口用。"""
    token = bind_closed_library(closed_library_access(permissions, is_superuser, job_no))
    try:
        yield
    finally:
        reset_closed_library(token)


def using_closed(fn):
    """路由把 closed= 传进来时，在同一次调用里收窄。不传则保持原样，发现台交接不传。"""

    @wraps(fn)
    def wrapped(*args, **kwargs):
        if "closed" not in kwargs:
            return fn(*args, **kwargs)
        token = bind_closed_library(kwargs.pop("closed"))
        try:
            return fn(*args, **kwargs)
        finally:
            reset_closed_library(token)

    return wrapped


def _closed_bound() -> ClosedLibraryAccess | None:
    """未绑定返回一个不会用到的哨兵之外的 None，并用布尔区分。调用方先看 _closed_is_unbound。"""
    current = _closed_access.get()
    if current is _CLOSED_UNBOUND or current is None:
        return None
    return current  # type: ignore[return-value]


def _closed_is_unbound() -> bool:
    return _closed_access.get() is _CLOSED_UNBOUND


def _closed_view_ok(build_type: str | None, sample_type: str | None = None) -> bool:
    if _closed_is_unbound():
        return True
    return closed_library_can_view(_closed_bound(), build_type, sample_type)


def _closed_edit_ok(build_type: str | None, sample_type: str | None = None) -> bool:
    if _closed_is_unbound():
        return True
    return closed_library_can_edit(_closed_bound(), build_type, sample_type)


LIBRARY_ID_PREFIX = "LIB"
LIBRARY_ID_RANDOM_LEN = 6
LIBRARY_ID_MAX_ATTEMPTS = 20
LIBRARY_ID_ALPHABET = string.ascii_uppercase + string.digits

STATUS_PENDING = "待处理"
STATUS_IN_PROGRESS = "建库中"
STATUS_WAIT_QC = "待质检"
STATUS_QC_HOLD = "质检待确认"
STATUS_QC_PASS = "质检通过"
STATUS_WAIT_INBOUND = "待入库"
STATUS_DONE = "已完成"
STATUS_AWAIT_HANDOFF = "待交接"
STATUS_QC_FAIL = "质检不通过"
STATUS_CANCELLED = "已取消"
STATUS_OPTIONS = (
    STATUS_PENDING,
    STATUS_IN_PROGRESS,
    STATUS_WAIT_QC,
    STATUS_QC_HOLD,
    STATUS_QC_PASS,
    STATUS_WAIT_INBOUND,
    STATUS_DONE,
    STATUS_AWAIT_HANDOFF,
    STATUS_QC_FAIL,
    STATUS_CANCELLED,
)
QC_PASS = "通过"
QC_FAIL = "不通过"

BUILD_PLATE = "plate_single_cell"
BUILD_POOLED_BCR = "pooled_bcr"
BUILD_POOLED_BARCODE = "pooled_barcode"
BUILD_PLASMA_NGS = "plasma_ngs"
BUILD_PHAGE_DISPLAY = "phage_display"
BUILD_PHAGE_NGS = "phage_ngs"
BUILD_PERIPHERAL_BLOOD = "peripheral_blood_bcr"
BUILD_TYPE_ORDER = (
    BUILD_PLATE,
    BUILD_POOLED_BCR,
    BUILD_POOLED_BARCODE,
    BUILD_PERIPHERAL_BLOOD,
    BUILD_PLASMA_NGS,
    BUILD_PHAGE_DISPLAY,
    BUILD_PHAGE_NGS,
)
BUILD_TYPE_LABELS = {
    BUILD_PLATE: "单细胞孔板",
    BUILD_POOLED_BCR: "混管 H/K/L",
    BUILD_POOLED_BARCODE: "混管 Barcode",
    BUILD_PLASMA_NGS: "浆细胞 NGS",
    BUILD_PHAGE_DISPLAY: "噬菌体展示",
    BUILD_PHAGE_NGS: "噬菌体 NGS",
    BUILD_PERIPHERAL_BLOOD: "外周血 BCR",
}

SOURCE_BEACON = "beacon"
SOURCE_DAPU_PLATE = "dapu_plate"
SOURCE_BEACON_DAPU = "beacon_dapu"
SOURCE_DAPU_TUBE = "dapu_tube"
SOURCE_DIRECT = "direct"
SOURCE_PHAGE_DISPLAY = "phage_display"
SOURCE_PHAGE_PANNING = "phage_panning"
SOURCE_RETRO_BLOOD = "retro_orbital_blood"
SOURCE_OTHER_BLOOD = "other_blood"
SOURCE_SPLEEN = "spleen_grind"
SOURCE_PLASMA_DIRECT = "plasma_direct"
SOURCE_WHOLE_CELL_DIRECT = "whole_cell_direct"
SOURCE_EXTERNAL_SAMPLE = "external_sample"
SAMPLE_SOURCE_LABELS = {
    SOURCE_BEACON: "Beacon",
    SOURCE_DAPU_PLATE: "达普打板",
    SOURCE_BEACON_DAPU: "Beacon+达普打板",
    SOURCE_DAPU_TUBE: "达普打管",
    SOURCE_DIRECT: "细胞/核酸",
    SOURCE_PHAGE_DISPLAY: "噬菌体展示产物",
    SOURCE_PHAGE_PANNING: "噬菌体筛选产物",
    SOURCE_RETRO_BLOOD: "眼眶血",
    SOURCE_OTHER_BLOOD: "其他外周血",
    SOURCE_SPLEEN: "脾脏研磨",
    SOURCE_PLASMA_DIRECT: "浆细胞直测",
    SOURCE_WHOLE_CELL_DIRECT: "全细胞直测",
    SOURCE_EXTERNAL_SAMPLE: "外来样品",
}

SAMPLE_NANO = "nano"
SAMPLE_LITE = "lite"
SAMPLE_RNVM_BLOOD = "rnvm_blood"
SAMPLE_PHAGE = "phage"
SAMPLE_PHAGE_PLASMID = "phage_plasmid"
SAMPLE_TYPE_LABELS = {
    SAMPLE_NANO: "Nano",
    SAMPLE_LITE: "Lite",
    SAMPLE_RNVM_BLOOD: "RNVM眼眶血",
    SAMPLE_PHAGE: "噬菌体",
    SAMPLE_PHAGE_PLASMID: "噬菌体质粒",
}
AUTO_SAMPLE_TYPES = {
    "RL": SAMPLE_LITE,
    "RLB/C": SAMPLE_LITE,
    "RLSJL": SAMPLE_LITE,
    "RLKO": SAMPLE_LITE,
    "RLCKO": SAMPLE_LITE,
    "RLDF": SAMPLE_LITE,
    "RN": SAMPLE_NANO,
    "RNKO": SAMPLE_NANO,
    "RNVR": SAMPLE_NANO,
    "RNVM": SAMPLE_NANO,
    "RNVMKO": SAMPLE_NANO,
    "RNDF": SAMPLE_NANO,
}


def _normalize_mouse_strain(value: Any) -> str | None:
    kept: list[str] = []
    for item in order_tokens(split_tokens(value), MOUSE_STRAIN_OPTIONS):
        nxt = "、".join([*kept, item])
        if len(nxt) > 128:
            break
        kept.append(item)
    return "、".join(kept) or None


def _auto_sample_type(mouse_strain: Any) -> str | None:
    text = _normalize_mouse_strain(mouse_strain)
    if not text:
        return None
    return AUTO_SAMPLE_TYPES.get(text.split("、", 1)[0])


PHAGE_EXPERIMENT_TYPES = ("抗体发现", "亲和力改造")

INDEX_NONE = "none"
INDEX_I7 = "single_i7"
INDEX_I5 = "single_i5"
INDEX_DUAL = "dual"
INDEX_MODE_LABELS = {
    INDEX_NONE: "不加 Barcode",
    INDEX_I7: "i7",
    INDEX_I5: "i5",
    INDEX_DUAL: "双端 i7 + i5",
}
QC_RESULT_OPTIONS = ("待判定", "通过", "不通过")
CELL_TYPE_OPTIONS = ("全细胞", "浆细胞", "流穿液")
DEFAULT_PLASMA_CELL_TYPE = "浆细胞"
TARGET_FORM_OPTIONS = ("多穿", "分泌", "I型", "II型")
PROFILE_SOURCES = {
    BUILD_PLATE: (SOURCE_BEACON, SOURCE_DAPU_PLATE, SOURCE_BEACON_DAPU),
    BUILD_POOLED_BCR: (SOURCE_DAPU_TUBE,),
    BUILD_POOLED_BARCODE: (
        SOURCE_DAPU_TUBE,
        SOURCE_PLASMA_DIRECT,
        SOURCE_WHOLE_CELL_DIRECT,
        SOURCE_EXTERNAL_SAMPLE,
    ),
    BUILD_PLASMA_NGS: (SOURCE_SPLEEN,),
    BUILD_PHAGE_DISPLAY: (SOURCE_DIRECT,),
    BUILD_PHAGE_NGS: (SOURCE_PHAGE_DISPLAY, SOURCE_PHAGE_PANNING),
    BUILD_PERIPHERAL_BLOOD: (SOURCE_RETRO_BLOOD, SOURCE_OTHER_BLOOD),
}
PLASMA_SAMPLE_TYPES = (SAMPLE_NANO, SAMPLE_LITE)

INDEX_FIELDS = {
    "index_mode",
    "i7_catalog_id",
    "i7_name",
    "i7_sequence",
    "i5_catalog_id",
    "i5_name",
    "i5_sequence",
}
PLATE_FIELDS = {
    "instrument_on",
    "positive_cell_count",
    "plate_nos",
    "cdna_location",
    "mouse_nos",
    "library_batch_no",
}
POOLED_FIELDS = {
    "group_name",
    "instrument_on",
    "positive_cell_count",
    "rna_location",
    "cdna_location",
    "library_location",
    "cdna_concentration",
    "library_concentration",
    "fragment_size_bp",
    "h_forward_primer_id",
    "h_forward_primer_name",
    "h_reverse_primer_id",
    "h_reverse_primer_name",
    "h_primer_concentration",
    "k_forward_primer_id",
    "k_forward_primer_name",
    "k_reverse_primer_id",
    "k_reverse_primer_name",
    "k_primer_concentration",
    "l_forward_primer_id",
    "l_forward_primer_name",
    "l_reverse_primer_id",
    "l_reverse_primer_name",
    "l_primer_concentration",
    "library_batch_no",
}
POOLED_BARCODE_FIELDS = {
    "group_name",
    "instrument_on",
    "positive_cell_count",
    "rna_location",
    "cdna_location",
    "library_location",
    "cdna_concentration",
    "library_concentration",
    "fragment_size_bp",
    "library_batch_no",
} | INDEX_FIELDS
PLASMA_FIELDS = {
    "group_name",
    "instrument_on",
    "positive_cell_count",
    "cell_type",
    "rna_location",
    "cdna_location",
    "library_location",
    "library_concentration",
    "fragment_size_bp",
    "library_batch_no",
}
PHAGE_DISPLAY_FIELDS = {
    "group_name",
    "source_experiment_type",
    "project_goal",
    "instrument_on",
    "positive_cell_count",
    "cell_type",
    "library_batch_no",
    "target_forms",
    "rna_location",
    "cdna_location",
    "library_location",
    "initial_library_size",
    "effective_library_size",
}
PHAGE_NGS_FIELDS = {
    "group_name",
    "source_experiment_type",
    "project_goal",
    "library_batch_no",
    "library_location",
    "library_concentration",
    "fragment_size_bp",
    "sample_batch",
    "sample_concentration",
    "positive_rate",
    "sample_qc",
    "plasmid_handoff_person",
} | INDEX_FIELDS
# 有 phage_ngs 样品权限、又没有类型码的人，噬菌体 NGS 只进出这些样品项。
# 实验类型和样品类型不在这一列里，新建时由服务端补默认。靶点编号随靶点保存，不单独成列。
PHAGE_NGS_SAMPLE_FIELD_ORDER = (
    "received_on",
    "plasmid_handoff_person",
    "source_project_code",
    "mouse_strain",
    "target_name",
    "study_type",
    "pm",
    "priority",
    "sample_batch",
    "sample_concentration",
    "positive_rate",
    "sample_qc",
)
PHAGE_NGS_SAMPLE_FIELDS = frozenset(PHAGE_NGS_SAMPLE_FIELD_ORDER)
PHAGE_NGS_SAMPLE_CARRY = frozenset({"target_codes"})
PHAGE_NGS_SAMPLE_REQUIRED = (
    ("received_on", "质粒交接日期"),
    ("plasmid_handoff_person", "质粒交接人"),
    ("source_project_code", "项目编号"),
    ("mouse_strain", "小鼠品系"),
    ("target_name", "靶点"),
    ("study_type", "课题类型"),
    ("pm", "PM"),
    ("priority", "优先级"),
    ("sample_batch", "样品批次"),
    ("sample_concentration", "样品浓度"),
    ("positive_rate", "阳性率"),
    ("sample_qc", "质控结论"),
)
PHAGE_NGS_SAMPLE_PUBLIC = ("id", "build_type", *PHAGE_NGS_SAMPLE_FIELD_ORDER, *tuple(PHAGE_NGS_SAMPLE_CARRY))
PERIPHERAL_FIELDS = {
    "blood_collected_on",
    "immunization_stage",
    "positive_cell_count",
    "rna_location",
    "cdna_location",
    "library_location",
    "cdna_concentration",
    "library_concentration",
    "fragment_size_bp",
    "library_batch_no",
} | INDEX_FIELDS
PROFILE_FIELDS = {
    BUILD_PLATE: PLATE_FIELDS,
    BUILD_POOLED_BCR: POOLED_FIELDS,
    BUILD_POOLED_BARCODE: POOLED_BARCODE_FIELDS,
    BUILD_PLASMA_NGS: PLASMA_FIELDS,
    BUILD_PHAGE_DISPLAY: PHAGE_DISPLAY_FIELDS,
    BUILD_PHAGE_NGS: PHAGE_NGS_FIELDS,
    BUILD_PERIPHERAL_BLOOD: PERIPHERAL_FIELDS,
}
PROFILE_SCOPED_FIELDS = set().union(*PROFILE_FIELDS.values())

FIELDS = model_fields(
    MolecularLibraryOrder,
    readonly=("library_order_id", "source_discovery_id", "fridge_location"),
)
INSTRUMENT_DATE_BUILDS = frozenset({
    BUILD_PLATE,
    BUILD_POOLED_BCR,
    BUILD_POOLED_BARCODE,
    BUILD_PHAGE_DISPLAY,
})
POSITIVE_CELL_COUNT_BUILDS = frozenset({
    BUILD_PLATE,
    BUILD_POOLED_BCR,
    BUILD_POOLED_BARCODE,
    BUILD_PLASMA_NGS,
    BUILD_PERIPHERAL_BLOOD,
})


def positive_cell_count_label(build_type: str | None) -> str:
    """分类型表头。混在一张表里时调用方应继续用「阳性细胞数」。"""
    if build_type == BUILD_PLASMA_NGS:
        return "浆细胞数量"
    if build_type == BUILD_PHAGE_DISPLAY:
        return "全细胞数量"
    return "阳性细胞数"
FILLS_INSTRUMENT_ON = INSTRUMENT_DATE_BUILDS | {BUILD_PLASMA_NGS}
CELL_TYPE_CHOICE_BUILDS = frozenset({BUILD_PLASMA_NGS, BUILD_PHAGE_DISPLAY})

FILE_KIND_PCR_QC = "PCR检测报告"
FILE_KIND_GEL = "胶图"
FILE_KIND_PRIMER_QC = "引物质检文件"
FILE_KIND_OTHER = "其他"
MAX_FILE_BYTES = 50 * 1024 * 1024
MAX_BATCH_BYTES = 500 * 1024 * 1024
# Starlette 默认一次请求最多 1000 个文件、1000 个表单字段；每个文件另带一个 paths 字段，质检页还带 order_id。
MAX_UPLOAD_FILES = 990
GEL_EXTENSIONS = IMAGE_EXTENSIONS
PRIMER_QC_EXTENSIONS = READ_EXTENSIONS | {".clc", ".fasta", ".fa"}
INLINE_PREVIEW_EXTENSIONS = GEL_EXTENSIONS | {
    ".seq",
    ".txt",
    ".fa",
    ".fasta",
    ".md",
    ".log",
    ".xls",
    ".xlsx",
    ".csv",
    ".pdf",
    ".docx",
    ".mp4",
    ".webm",
    ".ogg",
    ".ogv",
    ".mov",
}
SEQUENCE_PATTERN = re.compile(r"^[ACGTRYSWKMBDHVN]+$", re.IGNORECASE)


def _today_stamp(now: datetime | None = None) -> str:
    return (now or now_local()).strftime("%y%m%d")


def generate_library_order_id(now: datetime | None = None) -> str:
    suffix = "".join(secrets.choice(LIBRARY_ID_ALPHABET) for _ in range(LIBRARY_ID_RANDOM_LEN))
    return f"{LIBRARY_ID_PREFIX}-{_today_stamp(now)}-{suffix}"


def _next_library_order_id(db: Session) -> str:
    for _ in range(LIBRARY_ID_MAX_ATTEMPTS):
        candidate = generate_library_order_id()
        exists = db.scalar(
            select(MolecularLibraryOrder.id).where(
                MolecularLibraryOrder.library_order_id == candidate
            )
        )
        if not exists:
            return candidate
    raise ValueError("无法分配文库工单号")


# 这些列涉及选项、联动或字典关联，由 _apply_fields 单独处理；其余列按模型列类型清洗。
CUSTOM_FIELDS = frozenset({
    "build_type",
    "status",
    "priority",
    "library_code",
    "target_codes",
    "target_forms",
    "plate_nos",
    "mouse_strain",
    "i7_sequence",
    "i5_sequence",
    "sample_type",
    "sample_source",
    "source_experiment_type",
    "index_mode",
    "qc_result",
    *(id_field for id_field, _, _ in LIBRARY_PRIMER_REFERENCE_FIELDS),
})
BREAK_FIELDS = frozenset({
    "positive_cell_count",
    "fragment_size_bp",
    "remark",
    "build_remark",
    "group_name",
    "mouse_nos",
    "qc_note",
    "project_goal",
    "library_location",
    "positive_rate",
    "sample_qc",
})


def _normalize_library_code(value: Any) -> str | None:
    text = clean_text(FIELDS["library_code"], value)
    return text.upper() if text else None


_PHAGE_LIBRARY_CODE_RE = re.compile(r"S\d+")
_PHAGE_CELL_KINDS = ("全细胞", "浆细胞", "流穿液")
_PHAGE_TARGET_FORM_BY_LABEL = {
    "多次穿膜": "多穿",
    "分泌型": "分泌",
    "I型跨膜": "I型",
    "II型跨膜": "II型",
}
PHAGE_HANDOFF_FIELDS = (
    ("library_code", "建库编号"),
    ("rna_location", "RNA位置"),
    ("cdna_location", "cDNA位置"),
    ("library_location", "文库位置"),
    ("initial_library_size", "初始库容"),
    ("effective_library_size", "有效库容"),
    ("qc_result", "质检结论"),
    ("qc_owner", "质检人"),
    ("notebook_no", "实验记录本号"),
)


def _normalize_string_list(value: Any, label: str) -> list[str]:
    if value in (None, "", []):
        return []
    if isinstance(value, str):
        values = re.split(r"[,，、]", value)
    elif isinstance(value, list):
        values = value
    else:
        raise ValueError(f"{label}必须是数组")
    result: list[str] = []
    for item in values:
        text = str(item).strip()
        if text and text not in result:
            result.append(text)
    return result


def _normalize_sequence(field: str, value: Any) -> str | None:
    text = clean_text(FIELDS[field], value)
    if not text:
        return None
    text = re.sub(r"\s+", "", text).upper()
    if not SEQUENCE_PATTERN.fullmatch(text):
        raise ValueError("Barcode序列只能包含IUPAC碱基字符")
    return text


def _normalize_target_form(value: Any) -> str | None:
    if isinstance(value, list):
        items = [str(item or "").strip() for item in value if str(item or "").strip()]
        if len(items) > 1:
            raise ValueError("靶点形式只能选一个")
        value = items[0] if items else None
    return normalize_choice(value, TARGET_FORM_OPTIONS, "靶点形式", nullable=True)


def _normalize_build_type(value: Any) -> str:
    result = normalize_choice(value, BUILD_TYPE_ORDER, "建库类型")
    return str(result)


def _normalize_status(value: Any) -> str:
    result = normalize_choice(value, STATUS_OPTIONS, "状态")
    return str(result)


def _current_status(row: MolecularLibraryOrder) -> str:
    return row.status


def _clear_inapplicable_fields(row: MolecularLibraryOrder, build_type: str) -> None:
    allowed = PROFILE_FIELDS[build_type]
    for field in PROFILE_SCOPED_FIELDS - allowed:
        if field == "plate_nos":
            setattr(row, field, [])
        else:
            setattr(row, field, None)


def _split_pooled_bcr_tube_name(
    positive_cell_count: str | None,
    group_name: str | None,
) -> tuple[str | None, str | None]:
    """混管 H/K/L：阳性细胞数按行拆。整段没有全角冒号则两列保持原样。

    有全角冒号时，该行以第一个全角冒号分，前半进分组名，后半留细胞数。
    没有全角冒号的行整行进分组名，半角冒号不拆。空行跳过。分组名已有内容不覆盖。
    """
    text = positive_cell_count if isinstance(positive_cell_count, str) else None
    if not text or "：" not in text:
        return positive_cell_count, group_name
    names: list[str] = []
    counts: list[str] = []
    for raw_line in text.split("\n"):
        line = raw_line.strip()
        if not line:
            continue
        if "：" not in line:
            names.append(line)
            continue
        prefix, suffix = line.split("：", 1)
        prefix = prefix.strip()
        suffix = suffix.strip()
        if prefix:
            names.append(prefix)
        if suffix:
            counts.append(suffix)
    if names and not str(group_name or "").strip():
        group_name = clean_text(FIELDS["group_name"], "\n".join(names), keep_breaks=True)
    return "\n".join(counts) or None, group_name


def _apply_catalog_reference(
    db: Session,
    row: MolecularLibraryOrder,
    data: dict[str, Any],
    id_field: str,
    name_field: str,
    sequence_field: str | None = None,
) -> None:
    if id_field not in data:
        if name_field not in data:
            return
        name = str(data.get(name_field) or "").strip()
        if not name:
            setattr(row, id_field, None)
            setattr(row, name_field, None)
            if sequence_field:
                setattr(row, sequence_field, None)
            return
        catalog = db.scalar(
            select(MolecularPrimerIndexCatalog).where(
                MolecularPrimerIndexCatalog.name == name,
                MolecularPrimerIndexCatalog.active.is_(True),
            )
        )
        if catalog is not None:
            setattr(row, id_field, catalog.id)
            setattr(row, name_field, catalog.name)
            if sequence_field:
                setattr(row, sequence_field, catalog.short_sequence)
            return
        setattr(row, id_field, None)
        if sequence_field and sequence_field not in data:
            setattr(row, sequence_field, None)
        return
    catalog_id = parse_row_id(data.get(id_field))
    if data.get(id_field) not in (None, "") and catalog_id is None:
        raise ValueError("引物或Index字典ID不正确")
    setattr(row, id_field, catalog_id)
    if catalog_id is None:
        if name_field not in data:
            setattr(row, name_field, None)
        if sequence_field and sequence_field not in data:
            setattr(row, sequence_field, None)
        return
    catalog = db.get(MolecularPrimerIndexCatalog, catalog_id)
    if not catalog or not catalog.active:
        raise ValueError(MISSING_CATALOG)
    setattr(row, name_field, catalog.name)
    if sequence_field:
        setattr(row, sequence_field, catalog.short_sequence)


def _guard_order_remark(row: MolecularLibraryOrder, data: dict[str, Any], *, can_manage_remark: bool) -> None:
    """工单备注只给模块管理人和总管理。建库备注不算。没改内容不算改。"""
    if "remark" not in data:
        return
    cleaned = clean_field(FIELDS["remark"], data.get("remark"), keep_breaks=True)
    reject_remark_change(can_manage_remark, row.remark, cleaned)


def _apply_fields(db: Session, row: MolecularLibraryOrder, data: dict[str, Any]) -> None:
    previous_type = str(row.build_type or "").strip()
    previous_status = _current_status(row)

    if "build_type" in data:
        next_type = _normalize_build_type(data.get("build_type"))
        if next_type != previous_type:
            if previous_status != STATUS_PENDING:
                raise ValueError("仅待处理状态可改建库类型")
            row.build_type = next_type
            _clear_inapplicable_fields(row, next_type)
            if row.sample_source not in PROFILE_SOURCES[next_type]:
                row.sample_source = None

    if "status" in data:
        row.status = _normalize_status(data.get("status"))

    if "priority" in data:
        row.priority = normalize_priority(data.get("priority"))
    if "library_code" in data:
        previous_code = _normalize_library_code(row.library_code)
        next_code = _normalize_library_code(data.get("library_code"))
        if (
            row.build_type == BUILD_PHAGE_DISPLAY
            and next_code != previous_code
            and next_code is not None
            and not _PHAGE_LIBRARY_CODE_RE.fullmatch(next_code)
        ):
            raise ValueError("噬菌体展示的建库编号必须是 S 加数字，例如 S111")
        row.library_code = next_code
    if "target_codes" in data:
        row.target_codes = _normalize_string_list(data.get("target_codes"), "靶点编号")
    if "target_forms" in data:
        row.target_forms = _normalize_target_form(data.get("target_forms"))
    if "plate_nos" in data:
        row.plate_nos = normalize_plate_nos(data.get("plate_nos"))

    if "mouse_strain" in data:
        row.mouse_strain = _normalize_mouse_strain(data.get("mouse_strain"))
    for field in ("i7_sequence", "i5_sequence"):
        if field in data:
            setattr(row, field, _normalize_sequence(field, data.get(field)))
    for field, spec in FIELDS.items():
        if field in data and field not in CUSTOM_FIELDS:
            setattr(row, field, clean_field(spec, data[field], keep_breaks=field in BREAK_FIELDS))
    if "sample_type" in data:
        row.sample_type = normalize_choice(
            data.get("sample_type"),
            SAMPLE_TYPE_LABELS,
            "样品类型",
            nullable=True,
        )
    elif "mouse_strain" in data and row.build_type != BUILD_PHAGE_NGS:
        auto_type = _auto_sample_type(row.mouse_strain)
        if auto_type:
            row.sample_type = auto_type
    if "sample_source" in data:
        row.sample_source = normalize_choice(
            data.get("sample_source"),
            SAMPLE_SOURCE_LABELS,
            "样品来源",
            nullable=True,
        )
    if "source_experiment_type" in data:
        row.source_experiment_type = normalize_choice(
            data.get("source_experiment_type"),
            PHAGE_EXPERIMENT_TYPES,
            "实验类型",
            nullable=True,
        )
    if "index_mode" in data:
        row.index_mode = normalize_choice(
            data.get("index_mode"),
            INDEX_MODE_LABELS,
            "Barcode方式",
            nullable=True,
        )
    if "qc_result" in data:
        row.qc_result = normalize_choice(
            data.get("qc_result"), QC_RESULT_OPTIONS, "质检结论", nullable=True
        )
    for id_field, name_field, sequence_field in LIBRARY_PRIMER_REFERENCE_FIELDS:
        _apply_catalog_reference(db, row, data, id_field, name_field, sequence_field)
    _validate_profile(row)
    if row.build_type == BUILD_POOLED_BCR and "positive_cell_count" in data:
        row.positive_cell_count, row.group_name = _split_pooled_bcr_tube_name(
            row.positive_cell_count,
            row.group_name,
        )
    if row.id and any(field in data for field in _SEQUENCE_RECHECK_FIELDS):
        _recheck_order_sequences(db, row)
    _stamp_phage_qc_on(row)
    _advance_order_status(
        db,
        row,
        status_chosen="status" in data,
    )
    _stamp_work_dates(row)


def _validate_profile(row: MolecularLibraryOrder) -> None:
    build_type = _normalize_build_type(row.build_type)
    _clear_inapplicable_fields(row, build_type)
    if row.sample_source and row.sample_source not in PROFILE_SOURCES[build_type]:
        raise ValueError("样品来源与建库类型不匹配")
    if build_type == BUILD_PLASMA_NGS and not str(row.cell_type or "").strip():
        row.cell_type = DEFAULT_PLASMA_CELL_TYPE
    if build_type in CELL_TYPE_CHOICE_BUILDS and row.cell_type:
        normalize_choice(row.cell_type, CELL_TYPE_OPTIONS, "细胞类型")
    if build_type == BUILD_PLASMA_NGS and row.sample_type not in (None, *PLASMA_SAMPLE_TYPES):
        raise ValueError("浆细胞 NGS 的样品类型只能是 Nano 或 Lite")
    mode = row.index_mode
    if mode in (None, INDEX_NONE):
        row.i7_catalog_id = row.i7_name = row.i7_sequence = None
        row.i5_catalog_id = row.i5_name = row.i5_sequence = None
    elif mode == INDEX_I7:
        row.i5_catalog_id = row.i5_name = row.i5_sequence = None
    elif mode == INDEX_I5:
        row.i7_catalog_id = row.i7_name = row.i7_sequence = None


def _text_filled(value: Any) -> bool:
    return bool(str(value or "").strip())


_SEQUENCE_RECHECK_FIELDS = frozenset({
    "build_type",
    "index_mode",
    *(
        field
        for id_field, name_field, sequence_field in LIBRARY_PRIMER_REFERENCE_FIELDS
        for field in (id_field, name_field, sequence_field)
        if field
    ),
})
_HKL_PRIMER_SLOTS = (
    ("hF", "h_forward_primer_id"),
    ("hR", "h_reverse_primer_id"),
    ("kF", "k_forward_primer_id"),
    ("kR", "k_reverse_primer_id"),
    ("lF", "l_forward_primer_id"),
    ("lR", "l_reverse_primer_id"),
)
_BARCODE_BUILDS = frozenset({
    BUILD_POOLED_BARCODE,
    BUILD_PHAGE_NGS,
    BUILD_PERIPHERAL_BLOOD,
})


def _configured_primers(db: Session, order: MolecularLibraryOrder) -> dict[str, str]:
    """只收录这份工单真正要核对的引物。不加、或这个方向没填，就不出现。"""
    primers: dict[str, str] = {}
    if order.build_type == BUILD_POOLED_BCR:
        for key, id_field in _HKL_PRIMER_SLOTS:
            catalog_id = getattr(order, id_field, None)
            if not catalog_id:
                continue
            catalog = db.get(MolecularPrimerIndexCatalog, catalog_id)
            sequence = str(getattr(catalog, "short_sequence", "") or "").strip().upper()
            if sequence:
                primers[key] = sequence
        return primers
    if order.build_type not in _BARCODE_BUILDS:
        return primers
    mode = order.index_mode or INDEX_NONE
    if mode in {INDEX_I5, INDEX_DUAL} and _text_filled(order.i5_sequence):
        primers["i5"] = re.sub(r"\s+", "", str(order.i5_sequence).upper())
    if mode in {INDEX_I7, INDEX_DUAL} and _text_filled(order.i7_sequence):
        primers["i7"] = re.sub(r"\s+", "", str(order.i7_sequence).upper())
    return primers


def _final_names(links) -> set[str]:
    return {link.original_name.casefold() for link in links if link.is_final_qc}


def _replaced_by_final(link: MolecularLibraryResultLink, final_names: set[str]) -> bool:
    """同名文件里另有一份标了最终时，这份不再参与质检。"""
    return not link.is_final_qc and link.original_name.casefold() in final_names


class QcFileFacts(NamedTuple):
    has_gel: bool
    has_read: bool
    conflict: bool
    all_matched: bool
    partial: bool
    checks_primers: bool
    arm_only: bool
    short: bool


def _qc_file_facts(db: Session, order: MolecularLibraryOrder) -> QcFileFacts:
    if not order.id:
        return QcFileFacts(False, False, False, False, False, False, False, False)
    links = db.scalars(
        select(MolecularLibraryResultLink).where(
            MolecularLibraryResultLink.order_id == order.id,
        )
    ).all()
    final_names = _final_names(links)
    has_gel = False
    has_read = False
    short = False
    by_target: dict[str, set[str]] = {}
    for link in links:
        if _replaced_by_final(link, final_names):
            continue
        suffix = extension_of(link.original_name)
        if suffix in GEL_EXTENSIONS:
            has_gel = True
        if suffix in READ_EXTENSIONS:
            has_read = True
        if (
            suffix not in TRACE_EXTENSIONS
            and link.sequence_target
            and link.sequence_status
        ):
            by_target.setdefault(link.sequence_target, set()).add(plain_status(link.sequence_status))
            short = short or is_short(link.sequence_status)
    statuses = [by_target.get(target, set()) for target in _configured_primers(db, order)]
    failed = {SEQUENCE_NOT_FOUND, *ARM_STATUSES}
    primer_conflict = any(found & failed for found in statuses)
    all_matched = all(found & MATCHED_STATUSES and not (found & failed) for found in statuses)
    return QcFileFacts(
        has_gel,
        has_read,
        primer_conflict or (short and all_matched),
        all_matched,
        any(found & MATCHED_STATUSES and found & failed for found in statuses),
        bool(statuses),
        any(found & ARM_STATUSES for found in statuses),
        short,
    )


def _materials_ready(row: MolecularLibraryOrder) -> bool:
    """混管 H/K/L 看 cDNA 位置和浓度；其余类型看 RNA 位置和 cDNA 位置。"""
    if row.build_type == BUILD_POOLED_BCR:
        return _text_filled(row.cdna_location) and _text_filled(row.cdna_concentration)
    return _text_filled(row.rna_location) and _text_filled(row.cdna_location)


def _inbound_ready(row: MolecularLibraryOrder) -> bool:
    return (
        _text_filled(row.library_batch_no)
        and _text_filled(row.library_code)
        and _materials_ready(row)
    )


def _apply_qc_pass(row: MolecularLibraryOrder) -> None:
    """质检通过后，批次、编号和位置都齐了才到待入库。库位置有字也不直接完成或待交接。"""
    row.status = STATUS_WAIT_INBOUND if _inbound_ready(row) else STATUS_QC_PASS


def _phage_qc_files(db: Session, order: MolecularLibraryOrder) -> tuple[bool, bool]:
    """噬菌体展示只看胶图和 .clc。不拿 .seq 引物匹配推状态。"""
    if not order.id:
        return False, False
    links = db.scalars(
        select(MolecularLibraryResultLink).where(
            MolecularLibraryResultLink.order_id == order.id,
        )
    ).all()
    final_names = _final_names(links)
    has_gel = False
    has_clc = False
    for link in links:
        if _replaced_by_final(link, final_names):
            continue
        suffix = extension_of(link.original_name)
        if suffix in GEL_EXTENSIONS:
            has_gel = True
        if suffix == ".clc":
            has_clc = True
    return has_gel, has_clc


def _advance_phage_display_status(
    db: Session,
    row: MolecularLibraryOrder,
    *,
    status_chosen: bool,
) -> None:
    """只推噬菌体展示这一行。不进待入库，也不用引物读段推状态。"""
    if row.status in {STATUS_CANCELLED, STATUS_DONE}:
        return
    if status_chosen and row.status == STATUS_AWAIT_HANDOFF:
        return
    if row.qc_result == QC_FAIL:
        row.status = STATUS_QC_FAIL
        return
    if row.qc_result == QC_PASS:
        has_gel, has_clc = _phage_qc_files(db, row)
        ready = (
            _text_filled(row.library_code)
            and _text_filled(row.rna_location)
            and _text_filled(row.cdna_location)
            and has_gel
            and has_clc
        )
        row.status = STATUS_AWAIT_HANDOFF if ready else STATUS_QC_PASS
        return
    if status_chosen:
        return
    has_gel, has_clc = _phage_qc_files(db, row)
    if has_gel and has_clc:
        row.status = STATUS_QC_HOLD
        return
    if _text_filled(row.rna_location) and _text_filled(row.cdna_location):
        row.status = STATUS_WAIT_QC
        return
    if _text_filled(row.library_code):
        row.status = STATUS_IN_PROGRESS
        return
    if row.status in {
        STATUS_IN_PROGRESS,
        STATUS_WAIT_QC,
        STATUS_QC_HOLD,
        STATUS_QC_PASS,
        STATUS_WAIT_INBOUND,
        STATUS_AWAIT_HANDOFF,
        STATUS_QC_FAIL,
    }:
        row.status = STATUS_PENDING


def _advance_order_status(
    db: Session,
    row: MolecularLibraryOrder,
    *,
    status_chosen: bool = False,
) -> None:
    """保存或质检时只推这一行。已完成、待交接、已取消不拉回去。

    待交接由库批次号上传图片写入。一键入库和传图都不写已完成，状态下拉仍可手改。
    噬菌体展示另走自己的优先级，不进待入库。
    """
    if row.build_type == BUILD_PHAGE_DISPLAY:
        _advance_phage_display_status(db, row, status_chosen=status_chosen)
        return
    if row.status in {STATUS_CANCELLED, STATUS_DONE, STATUS_AWAIT_HANDOFF}:
        return
    if row.qc_result == QC_FAIL:
        row.status = STATUS_QC_FAIL
        return
    if row.qc_result == QC_PASS:
        _apply_qc_pass(row)
        return
    if status_chosen or row.status == STATUS_QC_FAIL:
        return
    facts = _qc_file_facts(db, row)
    if facts.has_read and facts.conflict:
        row.status = STATUS_QC_HOLD
        return
    if facts.has_gel and facts.has_read and facts.all_matched:
        _apply_qc_pass(row)
        return
    if facts.has_gel or facts.has_read:
        row.status = STATUS_WAIT_QC
        return
    if _materials_ready(row):
        row.status = STATUS_WAIT_QC
        return
    if _text_filled(row.library_code) and row.status == STATUS_PENDING:
        row.status = STATUS_IN_PROGRESS
        return
    if row.status in {STATUS_WAIT_QC, STATUS_QC_HOLD, STATUS_QC_PASS, STATUS_WAIT_INBOUND}:
        row.status = STATUS_IN_PROGRESS if _text_filled(row.library_code) else STATUS_PENDING


def _stamp_phage_qc_on(row: MolecularLibraryOrder) -> None:
    """噬菌体展示填了通过或不通过、质检日期还空，就写今天。已有日期不改，清空结论也不擦日期。"""
    if row.build_type != BUILD_PHAGE_DISPLAY:
        return
    if row.qc_result in {QC_PASS, QC_FAIL} and row.qc_on is None:
        row.qc_on = today_local()


def _stamp_work_dates(row: MolecularLibraryOrder) -> None:
    """位置填上才记日期，已有日期不改，清空位置也不收回。噬菌体展示不因文库位置写完成时间。"""
    today = today_local()
    if row.started_at is None and (
        _text_filled(row.rna_location) or _text_filled(row.cdna_location)
    ):
        row.started_at = today
    if row.build_type == BUILD_PHAGE_DISPLAY:
        return
    if row.finished_at is None and _text_filled(row.library_location):
        row.finished_at = today


def phage_handoff_missing(row: MolecularLibraryOrder) -> list[str]:
    """噬菌体展示交 NGS 前缺的项。别的建库类型不走这里。"""
    missing: list[str] = []
    for field, label in PHAGE_HANDOFF_FIELDS:
        if not _text_filled(getattr(row, field, None)):
            missing.append(label)
    return missing


def _split_phage_cell_text(text: str | None) -> tuple[str | None, str | None]:
    """「全细胞 5E8」拆开。不是这三个词开头的，类型留空、数量留原文。流穿液数量留空。"""
    raw = str(text or "").strip()
    if not raw:
        return None, None
    for kind in _PHAGE_CELL_KINDS:
        if raw != kind and not raw.startswith(kind):
            continue
        rest = raw[len(kind):].strip()
        if rest and rest[:1].isalpha():
            break
        if kind == "流穿液":
            return kind, None
        return kind, rest or None
    return None, raw


def _phage_cells(
    text: str | None,
    kind: str | None,
    *,
    supplied: bool,
) -> tuple[str | None, str | None]:
    parsed_type, parsed_count = _split_phage_cell_text(text)
    if supplied or parsed_type:
        cell_type, count = parsed_type, parsed_count
    elif kind in _PHAGE_CELL_KINDS:
        cell_type = kind
        count = None if kind == "流穿液" else parsed_count
    else:
        cell_type, count = None, parsed_count
    if count:
        count = clean_text(FIELDS["positive_cell_count"], count, keep_breaks=True)
    return cell_type, count


def _infer_phage_target_form(db: Session, target_codes: Any) -> str | None:
    """按靶点库结构标签写靶点形式。对不上的留空，不猜。"""
    from modules.molecular_cell.transfection.service import infer_target_type

    label = infer_target_type(db, target_codes)
    if not label:
        return None
    return _PHAGE_TARGET_FORM_BY_LABEL.get(str(label).strip())


def _advance_linked_orders(db: Session, links: list[MolecularLibraryResultLink]) -> None:
    seen: set[int] = set()
    for link in links:
        if link.order_id in seen:
            continue
        seen.add(link.order_id)
        order = db.get(MolecularLibraryOrder, link.order_id)
        if order is not None:
            _advance_order_status(db, order)


def _qc_status_detail(
    status: str,
    *,
    has_gel: bool,
    has_read: bool,
    all_matched: bool,
    partial: bool = False,
    checks_primers: bool = False,
    arm_only: bool = False,
    short: bool = False,
) -> str:
    if status in {STATUS_QC_PASS, STATUS_WAIT_INBOUND, STATUS_DONE}:
        return "引物已对上" if checks_primers else ""
    if status == STATUS_QC_HOLD:
        if arm_only and not partial:
            return "引物错误"
        if short and all_matched:
            return "读段过短"
        return "有文件没对上引物" if partial else "引物未对上"
    if status != STATUS_WAIT_QC:
        return ""
    if not checks_primers:
        if has_gel and not has_read:
            return "还没有测序结果"
        if has_read and not has_gel:
            return "还没有胶图"
        return "质检材料还没齐"
    if all_matched and not has_gel:
        return "引物已对上，还没有胶图"
    if has_gel and not has_read:
        return "还没有测序结果"
    if has_read and not all_matched:
        return "引物还没对全"
    return "质检材料还没齐"


def _qc_order_rows(db: Session, order_ids: set[int]) -> list[dict[str, str]]:
    rows = []
    for order_id in order_ids:
        order = db.get(MolecularLibraryOrder, order_id)
        if order is None:
            continue
        code = str(order.library_code or "").strip().upper()
        if not code:
            continue
        facts = _qc_file_facts(db, order)
        status = order.status or ""
        rows.append({
            "id": order.id,
            "library_code": code,
            "status": status,
            "detail": _qc_status_detail(
                status,
                has_gel=facts.has_gel,
                has_read=facts.has_read,
                all_matched=facts.all_matched,
                partial=facts.partial,
                checks_primers=facts.checks_primers,
                arm_only=facts.arm_only,
                short=facts.short,
            ),
        })
    rows.sort(key=lambda row: row["library_code"])
    return rows


def _contains(column, value: Any, *, upper: bool = False):
    terms = [term.upper() if upper else term for term in filter_terms(value)]
    if not terms:
        return None
    clauses = [like_contains(column, term) for term in terms]
    if len(clauses) == 1:
        return clauses[0]
    return or_(*clauses)


def _append_contains(filters: list, column, value: Any, *, upper: bool = False) -> None:
    clause = _contains(column, value, upper=upper)
    if clause is not None:
        filters.append(clause)


def _append_date_range(filters: list, column, data: dict[str, Any], start_key: str, end_key: str) -> None:
    start = parse_date(data.get(start_key)) if data.get(start_key) else None
    end = parse_date(data.get(end_key)) if data.get(end_key) else None
    if start:
        filters.append(column >= start)
    if end:
        filters.append(column <= end)


def _type_in_scope(build_type: str | None, scope: TypeScope) -> bool:
    return scope is None or build_type in scope


def _in_scope(build_type: str | None, scope: TypeScope, sample_type: str | None = None) -> bool:
    return _type_in_scope(build_type, scope) and _closed_view_ok(build_type, sample_type)


def order_matches_scope(order, scope: TypeScope, *, write: bool = False) -> bool:
    """列表和按 id 打开看查看权；保存、删除、交接、质检和入库写入再要编辑权。"""
    if order is None:
        return False
    sample_type = getattr(order, "sample_type", None)
    build_type = getattr(order, "build_type", None)
    if not _in_scope(build_type, scope, sample_type):
        return False
    if write and not _closed_edit_ok(build_type, sample_type):
        return False
    return True


def _require_in_scope(build_type: str | None, scope: TypeScope, sample_type: str | None = None) -> None:
    if not _in_scope(build_type, scope, sample_type):
        raise ForbiddenError(OUT_OF_SCOPE)


def _resolve_scope(scope: TypeScope, override: TypeScope | object) -> TypeScope:
    return scope if override is _SCOPE_UNSET else override  # type: ignore[return-value]


def _write_scope(scope: TypeScope, edit_scope: TypeScope | object, sample_only: bool) -> TypeScope:
    """样品权限写噬菌体 NGS 时，编辑范围在原范围外多这一类，字段仍只收样品项。"""
    return _query_scope(_resolve_scope(scope, edit_scope), sample_only)


def _require_editable(
    build_type: str | None,
    edit_scope: TypeScope,
    sample_type: str | None = None,
) -> None:
    if not _type_in_scope(build_type, edit_scope) or not _closed_edit_ok(build_type, sample_type):
        raise ForbiddenError(EDIT_OUT_OF_SCOPE)


def require_closed_library_write(order, *, missing: str) -> None:
    """单行交接。未绑定时不收窄。看不见按不存在，只看不能改按无权限。"""
    build_type = getattr(order, "build_type", None)
    sample_type = getattr(order, "sample_type", None)
    if not _closed_view_ok(build_type, sample_type):
        raise NotFoundError(missing)
    if not _closed_edit_ok(build_type, sample_type):
        raise ForbiddenError(EDIT_OUT_OF_SCOPE)


def _require_managed(build_type: str | None, manage_scope: TypeScope | object) -> None:
    if manage_scope is _SCOPE_UNSET or manage_scope is None or build_type in manage_scope:  # type: ignore[operator]
        return
    raise ForbiddenError(MANAGE_OUT_OF_SCOPE)


def _remark_allowed(build_type: str | None, *, manage_scope: TypeScope | object, can_manage_remark: bool) -> bool:
    if manage_scope is _SCOPE_UNSET:
        return can_manage_remark
    if manage_scope is None:
        return True
    return build_type in manage_scope


def _query_scope(scope: TypeScope, sample_only: bool) -> TypeScope:
    """样品权限在原范围外多看见噬菌体 NGS 这一类，字段另做裁剪。"""
    if not sample_only or scope is None:
        return scope
    return frozenset(set(scope) | {BUILD_PHAGE_NGS})


def _readable(
    build_type: str | None,
    scope: TypeScope,
    sample_only: bool,
    sample_type: str | None = None,
) -> bool:
    if _in_scope(build_type, scope, sample_type):
        return True
    return bool(sample_only and build_type == BUILD_PHAGE_NGS)


def _require_readable(
    build_type: str | None,
    scope: TypeScope,
    sample_only: bool,
    sample_type: str | None = None,
) -> None:
    if not _readable(build_type, scope, sample_only, sample_type):
        raise ForbiddenError(OUT_OF_SCOPE)


def present_order(data: dict[str, Any], *, sample_only: bool) -> dict[str, Any]:
    """噬菌体 NGS 对样品权限只留下样品项、靶点编号和行身份，文库样品及其他字段不返回。"""
    if not sample_only or data.get("build_type") != BUILD_PHAGE_NGS:
        return data
    return {key: data.get(key) for key in PHAGE_NGS_SAMPLE_PUBLIC}


def _limit_phage_ngs_write(
    payload: dict[str, Any],
    *,
    sample_only: bool,
    existing_type: str | None,
    creating: bool,
) -> dict[str, Any]:
    """样品权限写噬菌体 NGS 时只收样品项。新建还要建库类型和样品来源，不能改已有单的类型。"""
    if not sample_only:
        return payload
    if creating:
        if payload.get("build_type") != BUILD_PHAGE_NGS:
            return payload
        allowed = PHAGE_NGS_SAMPLE_FIELDS | PHAGE_NGS_SAMPLE_CARRY | {
            "build_type",
            "sample_source",
            "id",
            "source_experiment_type",
            "sample_type",
        }
        return {key: value for key, value in payload.items() if key in allowed}
    if existing_type != BUILD_PHAGE_NGS:
        if payload.get("build_type") == BUILD_PHAGE_NGS:
            return {key: value for key, value in payload.items() if key != "build_type"}
        return payload
    return {
        key: value
        for key, value in payload.items()
        if key in PHAGE_NGS_SAMPLE_FIELDS or key in PHAGE_NGS_SAMPLE_CARRY or key == "id"
    }


def _sample_value_filled(value: Any) -> bool:
    return bool(str(value or "").strip())


def _guard_phage_ngs_sample_payload(
    payload: dict[str, Any],
    *,
    sample_only: bool,
    build_type: str | None,
    existing: MolecularLibraryOrder | None = None,
) -> None:
    """样品权限的噬菌体 NGS：只拦这次提交里空着的必填格。

    已有工单即使一次改多格，也只拒绝这次为空的格子，库里别的空着不拦。
    新建一次带上两格及以上，12 格有空的不能建成。没带这 12 格的新建可以先建成再逐格填。
    全量页不走这里。空值在写入前拒绝，库里已有的内容不动。
    """
    if not sample_only or build_type != BUILD_PHAGE_NGS:
        return
    present = [(key, label) for key, label in PHAGE_NGS_SAMPLE_REQUIRED if key in payload]
    if not present:
        return
    if existing is not None or len(present) == 1:
        missing = [label for key, label in present if not _sample_value_filled(payload.get(key))]
        if len(missing) == 1:
            raise ValueError(f"请填写{missing[0]}")
        if missing:
            raise ValueError("请填写" + "、".join(missing))
        return
    missing = [
        label
        for key, label in PHAGE_NGS_SAMPLE_REQUIRED
        if not _sample_value_filled(payload.get(key))
    ]
    if missing:
        raise ValueError("请填写" + "、".join(missing))


def _fill_phage_ngs_sample_defaults(
    payload: dict[str, Any],
    *,
    sample_only: bool,
    creating: bool,
) -> dict[str, Any]:
    """样品权限新建噬菌体 NGS：裁剪之后再补默认，不依赖页面把这两列画出来。全量新建不补。"""
    if not sample_only or not creating or payload.get("build_type") != BUILD_PHAGE_NGS:
        return payload
    if not str(payload.get("source_experiment_type") or "").strip():
        payload["source_experiment_type"] = "抗体发现"
    if not str(payload.get("sample_type") or "").strip():
        payload["sample_type"] = SAMPLE_PHAGE_PLASMID
    return payload


_SAMPLE_ONLY_BLOCKING_KEYS = (
    "library_code",
    "library_batch_no",
    "source_discovery_id",
    "cell_type",
    "notebook_no",
    "remark",
    "group_name",
    "mouse_nos",
    "sample_source",
    "sample_type",
    "status",
    "owner",
)
_SAMPLE_ONLY_BLOCKING_DATES = (
    "instrument_on_start",
    "instrument_on_end",
    "started_at_start",
    "started_at_end",
    "finished_at_start",
    "finished_at_end",
)
_SAMPLE_ONLY_VISIBLE_HEADER_FIELDS = PHAGE_NGS_SAMPLE_FIELDS | {"build_type"}


def _sample_only_hides_phage_ngs(data: dict[str, Any]) -> bool:
    """用看不见的字段筛选时，不要把噬菌体 NGS 算进结果，避免靠筛中与否反推内容。"""
    for key in _SAMPLE_ONLY_BLOCKING_KEYS:
        if [term for term in filter_terms(data.get(key)) if term != "all"]:
            return True
    for key in _SAMPLE_ONLY_BLOCKING_DATES:
        if data.get(key):
            return True
    sort_field = str(data.get("sort_field") or "").strip()
    if sort_field and sort_field not in _SAMPLE_ONLY_VISIBLE_HEADER_FIELDS:
        return True
    raw = data.get("field_filters")
    if isinstance(raw, list):
        for item in raw:
            if not isinstance(item, dict):
                continue
            field = str(item.get("field") or "").strip()
            if field and field not in _SAMPLE_ONLY_VISIBLE_HEADER_FIELDS:
                return True
    return False


def _closed_visible_clause():
    """能看见的工单。未绑定或这四类都能看时不额外加条件。"""
    if _closed_is_unbound() or _closed_bound() is None:
        return None
    access = _closed_bound()
    assert access is not None
    hidden = []
    if "pooled_bcr" not in access.view:
        hidden.append(MolecularLibraryOrder.build_type == BUILD_POOLED_BCR)
    if "pooled_barcode" not in access.view:
        hidden.append(MolecularLibraryOrder.build_type == BUILD_POOLED_BARCODE)
    nano = and_(
        MolecularLibraryOrder.build_type == BUILD_PLASMA_NGS,
        MolecularLibraryOrder.sample_type == SAMPLE_NANO,
    )
    lite = and_(
        MolecularLibraryOrder.build_type == BUILD_PLASMA_NGS,
        MolecularLibraryOrder.sample_type == SAMPLE_LITE,
    )
    other = and_(
        MolecularLibraryOrder.build_type == BUILD_PLASMA_NGS,
        or_(
            MolecularLibraryOrder.sample_type.is_(None),
            MolecularLibraryOrder.sample_type.not_in((SAMPLE_NANO, SAMPLE_LITE)),
        ),
    )
    if "plasma_nano" not in access.view:
        hidden.append(nano)
    if "plasma_lite" not in access.view:
        hidden.append(lite)
    # 空样品类型或不是 Nano/Lite 的，只给两个负责人，不给只看的人。
    if not ("plasma_nano" in access.edit and "plasma_lite" in access.edit):
        hidden.append(other)
    if not hidden:
        return None
    return not_(or_(*hidden))


def closed_checkout_exclusion():
    """出库申请里只要有一张来源工单属于看不见的这四类，整张申请不列出来。"""
    visible = _closed_visible_clause()
    if visible is None:
        return None
    outside = (
        select(MolecularCellCheckoutItem.request_id)
        .join(MolecularLibraryOrder, MolecularLibraryOrder.id == MolecularCellCheckoutItem.library_order_id)
        .where(not_(visible))
    )
    return MolecularCellCheckoutRequest.id.not_in(outside)


def _scope_clauses(scope: TypeScope) -> list:
    clauses = []
    if scope is None:
        pass
    elif not scope:
        clauses.append(false())
    else:
        clauses.append(MolecularLibraryOrder.build_type.in_(scope))
    closed = _closed_visible_clause()
    if closed is not None:
        clauses.append(closed)
    return clauses


def _narrow_closed_types(scope: TypeScope, *, edit: bool) -> list[str] | None:
    """选项里的建库类型。默认关闭、这个人完全看不到的类型从统计块拿掉；都能看时仍返回原来的 null。"""
    payload = _scope_payload(scope)
    if _closed_is_unbound() or _closed_bound() is None:
        return payload
    access = _closed_bound()
    assert access is not None
    allowed = access.edit if edit else access.view
    base = list(BUILD_TYPE_ORDER) if payload is None else list(payload)

    def keep(build_type: str) -> bool:
        if build_type == BUILD_POOLED_BCR:
            return "pooled_bcr" in allowed
        if build_type == BUILD_POOLED_BARCODE:
            return "pooled_barcode" in allowed
        if build_type == BUILD_PLASMA_NGS:
            return "plasma_nano" in allowed or "plasma_lite" in allowed
        return True

    narrowed = [build_type for build_type in base if keep(build_type)]
    if payload is None and narrowed == list(BUILD_TYPE_ORDER):
        return None
    return narrowed


def _scope_payload(scope: TypeScope) -> list[str] | None:
    """交给前端的可见类型（按建库类型顺序），前端据此收窄统计块和类型选项。"""
    return None if scope is None else [build_type for build_type in BUILD_TYPE_ORDER if build_type in scope]


def _library_target_pairs():
    return select(MolecularLibraryOrder.target_name, MolecularLibraryOrder.target_codes)


@using_closed
def search_recorded_targets(
    db: Session,
    keyword: str = "",
    limit: int = DEFAULT_RECORDED_TARGET_LIMIT,
    scope: TypeScope = None,
) -> list[dict]:
    return recorded_target_search(db, _library_target_pairs().where(*_scope_clauses(scope)), keyword, limit)


_L = MolecularLibraryOrder
HEADER_COLUMNS = header_columns(
    FIELDS,
    library_order_id=HeaderColumn(_L.library_order_id),
    source_discovery_id=HeaderColumn(_L.source_discovery_id),
    target_name=target_column(_L.target_name, _L.target_codes),
    build_type=HeaderColumn(_L.build_type, order=BUILD_TYPE_ORDER),
    sample_source=HeaderColumn(_L.sample_source, order=tuple(SAMPLE_SOURCE_LABELS)),
    sample_type=HeaderColumn(_L.sample_type, order=tuple(SAMPLE_TYPE_LABELS)),
    index_mode=HeaderColumn(_L.index_mode, order=tuple(INDEX_MODE_LABELS)),
    status=HeaderColumn(_L.status, order=STATUS_OPTIONS),
    priority=HeaderColumn(_L.priority, order=tuple(PRIORITY_OPTIONS)),
    mouse_strain=csv_column(_L.mouse_strain, tuple(MOUSE_STRAIN_OPTIONS)),
    cell_type=HeaderColumn(_L.cell_type, order=CELL_TYPE_OPTIONS),
    plate_nos=json_array_column(_L.plate_nos),
    target_forms=HeaderColumn(_L.target_forms, order=TARGET_FORM_OPTIONS),
    source_experiment_type=HeaderColumn(_L.source_experiment_type, order=PHAGE_EXPERIMENT_TYPES),
    qc_result=HeaderColumn(_L.qc_result, order=QC_RESULT_OPTIONS),
)
_VALUE_LABELS = {
    "build_type": BUILD_TYPE_LABELS,
    "sample_source": SAMPLE_SOURCE_LABELS,
    "sample_type": SAMPLE_TYPE_LABELS,
    "index_mode": INDEX_MODE_LABELS,
}


def _list_order(data: dict[str, Any]):
    spec = HEADER_COLUMNS.get(str(data.get("sort_field") or "").strip())
    direction = str(data.get("sort_dir") or "").strip()
    if spec is not None and direction in {"asc", "desc"}:
        return header_sort_clauses(spec, direction, MolecularLibraryOrder.id)
    return (MolecularLibraryOrder.id.desc(),)


def _apply_list_filters(
    stmt,
    data: dict[str, Any],
    *,
    db: Session | None = None,
    header_except: str | None = None,
    scope: TypeScope = None,
    sample_only: bool = False,
):
    filters = _scope_clauses(scope)
    if sample_only and _sample_only_hides_phage_ngs(data):
        filters.append(MolecularLibraryOrder.build_type != BUILD_PHAGE_NGS)
    for column, key, upper, label in (
        (MolecularLibraryOrder.library_code, "library_code", True, "建库编号"),
        (MolecularLibraryOrder.source_project_code, "source_project_code", False, "项目编号"),
        (MolecularLibraryOrder.library_batch_no, "library_batch_no", False, "库批次号"),
        (MolecularLibraryOrder.source_discovery_id, "source_discovery_id", True, "发现编号"),
    ):
        clause = code_search_clause(column, data.get(key), upper=upper, label=label)
        if clause is not None:
            filters.append(clause)
    target_clause = recorded_target_clause(
        db,
        MolecularLibraryOrder.target_name,
        MolecularLibraryOrder.target_codes,
        data.get("target_name"),
        _library_target_pairs(),
    )
    if target_clause is not None:
        filters.append(target_clause)
    for key, column in (
        ("study_type", MolecularLibraryOrder.study_type),
        ("pm", MolecularLibraryOrder.pm),
        ("cell_type", MolecularLibraryOrder.cell_type),
        ("notebook_no", MolecularLibraryOrder.notebook_no),
        ("remark", MolecularLibraryOrder.remark),
        ("group_name", MolecularLibraryOrder.group_name),
        ("mouse_nos", MolecularLibraryOrder.mouse_nos),
    ):
        _append_contains(filters, column, data.get(key))
    for key, column in (
        ("build_type", MolecularLibraryOrder.build_type),
        ("sample_source", MolecularLibraryOrder.sample_source),
        ("sample_type", MolecularLibraryOrder.sample_type),
        ("status", MolecularLibraryOrder.status),
        ("owner", MolecularLibraryOrder.owner),
    ):
        terms = [term for term in filter_terms(data.get(key)) if term != "all"]
        condition = match_any(column, terms)
        if condition is not None:
            filters.append(condition)
    strain_terms = [term for term in filter_terms(data.get("mouse_strain")) if term != "all"]
    if strain_terms:
        filters.append(or_(*(csv_token_clause(MolecularLibraryOrder.mouse_strain, term) for term in strain_terms)))
    priority_terms = [normalize_priority(term) for term in filter_terms(data.get("priority"))]
    priority = match_any(MolecularLibraryOrder.priority, priority_terms)
    if priority is not None:
        filters.append(priority)
    _append_date_range(
        filters,
        MolecularLibraryOrder.instrument_on,
        data,
        "instrument_on_start",
        "instrument_on_end",
    )
    _append_date_range(filters, MolecularLibraryOrder.started_at, data, "started_at_start", "started_at_end")
    _append_date_range(filters, MolecularLibraryOrder.finished_at, data, "finished_at_start", "finished_at_end")
    filters.extend(header_filter_clauses(db, HEADER_COLUMNS, data.get("field_filters"), except_field=header_except))
    return stmt.where(*filters) if filters else stmt


def _list_stats(db: Session, payload: dict[str, Any], scope: TypeScope, sample_only: bool = False) -> dict[str, int]:
    stats = {code: 0 for code in BUILD_TYPE_ORDER}
    for sample_type in PLASMA_SAMPLE_TYPES:
        stats[f"{BUILD_PLASMA_NGS}:{sample_type}"] = 0
    own = {"build_type", "sample_type"}
    filtered = without_header_fields({key: value for key, value in (payload or {}).items() if key not in own}, own)
    stmt = _apply_list_filters(
        select(
            MolecularLibraryOrder.build_type,
            func.count(),
        )
        .select_from(MolecularLibraryOrder)
        .group_by(MolecularLibraryOrder.build_type),
        filtered,
        db=db,
        scope=scope,
        sample_only=sample_only,
    )
    for build_type, count in db.execute(stmt).all():
        number = int(count or 0)
        if build_type in stats:
            stats[build_type] += number
    plasma_stmt = _apply_list_filters(
        select(
            MolecularLibraryOrder.sample_type,
            func.count(),
        )
        .select_from(MolecularLibraryOrder)
        .where(MolecularLibraryOrder.build_type == BUILD_PLASMA_NGS)
        .group_by(MolecularLibraryOrder.sample_type),
        filtered,
        db=db,
        scope=scope,
        sample_only=sample_only,
    )
    for sample_type, count in db.execute(plasma_stmt).all():
        key = f"{BUILD_PLASMA_NGS}:{sample_type}"
        if key in stats:
            stats[key] += int(count or 0)
    return stats


@using_closed
def get_options(
    db: Session,
    scope: TypeScope = None,
    sample_only: bool = False,
    *,
    edit_scope: TypeScope | object = _SCOPE_UNSET,
    manage_scope: TypeScope | object = _SCOPE_UNSET,
) -> dict[str, list[str] | bool | None]:
    people: set[str] = set()
    for column in (_L.owner, _L.pm, _L.qc_owner):
        for value in db.scalars(select(column).where(column.is_not(None)).distinct()).all():
            text = str(value or "").strip()
            if text:
                people.add(text)
    view_scope = _query_scope(scope, sample_only)
    edit_base = _resolve_scope(scope, edit_scope)
    result: dict[str, list[str] | bool | None] = {
        "statuses": list(STATUS_OPTIONS),
        "priorities": list(PRIORITY_OPTIONS),
        "qc_results": list(QC_RESULT_OPTIONS),
        "cell_types": list(CELL_TYPE_OPTIONS),
        "mouse_strains": list(MOUSE_STRAIN_OPTIONS),
        # 人员下拉未输入关键字时先列出文库工单中的人员，输入后再查询全部在职人员。
        "people": sorted(people),
        "build_type_scope": _narrow_closed_types(view_scope, edit=False),
        "build_type_edit_scope": _narrow_closed_types(_query_scope(edit_base, sample_only), edit=True),
        "phage_ngs_sample_only": sample_only,
    }
    if manage_scope is not _SCOPE_UNSET:
        result["build_type_manage_scope"] = _narrow_closed_types(manage_scope, edit=True)  # type: ignore[arg-type]
    return result


@using_closed
def get_list(db: Session, data: dict[str, Any], scope: TypeScope = None, sample_only: bool = False) -> dict[str, Any]:
    payload = data or {}
    query_scope = _query_scope(scope, sample_only)
    stmt = _apply_list_filters(
        select(MolecularLibraryOrder), payload, db=db, scope=query_scope, sample_only=sample_only
    )
    count_stmt = _apply_list_filters(
        select(func.count()).select_from(MolecularLibraryOrder),
        payload,
        db=db,
        scope=query_scope,
        sample_only=sample_only,
    )
    result = paginate_select(
        db,
        stmt,
        count_stmt,
        payload,
        order_by=_list_order(payload),
        clamp_page=True,
        stats=_list_stats(db, payload, query_scope, sample_only),
        serialize_rows=lambda rows: [present_order(row.to_dict(), sample_only=sample_only) for row in rows],
    )
    result["phage_ngs_sample_only"] = sample_only
    return result


@using_closed
def get_column_values(db: Session, data: dict[str, Any], scope: TypeScope = None, sample_only: bool = False) -> dict[str, Any]:
    query_scope = _query_scope(scope, sample_only)

    def apply(stmt, payload, field):
        filtered = _apply_list_filters(
            stmt, payload, db=db, header_except=field, scope=query_scope, sample_only=sample_only
        )
        if sample_only and field not in _SAMPLE_ONLY_VISIBLE_HEADER_FIELDS:
            filtered = filtered.where(MolecularLibraryOrder.build_type != BUILD_PHAGE_NGS)
        return filtered

    return header_column_values(
        db,
        HEADER_COLUMNS,
        data,
        apply,
        id_column=MolecularLibraryOrder.id,
        labels=_VALUE_LABELS,
    )


MAX_BATCH_SAVE_ITEMS = 500
def _ensure_unique_library_codes(
    db: Session,
    pairs: list[tuple[int | None, Any]],
) -> None:
    """有内容的建库编号不能和别的工单相同。空编号不占号。"""
    claims: dict[str, int | None] = {}
    for row_id, raw in pairs:
        code = _normalize_library_code(raw)
        if not code:
            continue
        if code in claims:
            raise ValueError(f"建库编号 {code} 重复")
        claims[code] = row_id
    if not claims:
        return
    rows = db.execute(
        select(MolecularLibraryOrder.id, MolecularLibraryOrder.library_code).where(
            MolecularLibraryOrder.library_code.in_(list(claims))
        )
    ).all()
    claimed_ids = {row_id for row_id in claims.values() if row_id}
    taken = sorted({
        str(code or "").strip().upper()
        for row_id, code in rows
        if row_id not in claimed_ids and str(code or "").strip().upper() in claims
    })
    if taken:
        raise ValueError(f"建库编号 {'、'.join(taken)} 已存在")


def _flush_library_codes(db: Session) -> None:
    """查重到写入之间别人可能抢先保存同一编号，由唯一键兜底。"""
    try:
        db.flush()
    except IntegrityError as exc:
        if is_duplicate_key(exc) and "library_code" in str(exc.orig):
            raise ConflictError(LIBRARY_CODE_CONFLICT) from exc
        raise


@using_closed
def save(
    db: Session,
    data: dict[str, Any],
    created_by: str | None = None,
    scope: TypeScope = None,
    sample_only: bool = False,
    *,
    can_manage_remark: bool = True,
    edit_scope: TypeScope | object = _SCOPE_UNSET,
    manage_scope: TypeScope | object = _SCOPE_UNSET,
) -> dict[str, Any]:
    payload = dict(data or {})
    write_scope = _write_scope(scope, edit_scope, sample_only)
    expected = payload.pop("_expected", None)
    row_id = parse_row_id(payload.get("id"))
    if payload.get("id") not in (None, "") and row_id is None:
        raise ValueError("工单 ID 不正确")
    if row_id is None:
        payload = _limit_phage_ngs_write(payload, sample_only=sample_only, existing_type=None, creating=True)
        payload = _fill_phage_ngs_sample_defaults(payload, sample_only=sample_only, creating=True)
        if "library_code" in payload:
            _ensure_unique_library_codes(db, [(None, payload.get("library_code"))])
        build_type = _normalize_build_type(payload.get("build_type"))
        row = MolecularLibraryOrder(
            library_order_id=_next_library_order_id(db),
            build_type=build_type,
            status=STATUS_PENDING,
            priority=DEFAULT_PRIORITY,
            target_codes=[],
            target_forms=None,
            plate_nos=[],
            created_by=(created_by or "").strip() or None,
        )
        db.add(row)
    else:
        row = db.scalar(
            select(MolecularLibraryOrder)
            .where(MolecularLibraryOrder.id == row_id)
            .with_for_update()
        )
        if not row or not _readable(row.build_type, scope, sample_only, row.sample_type):
            raise NotFoundError(MISSING_ROW)
        _require_editable(row.build_type, write_scope, row.sample_type)
        payload = _limit_phage_ngs_write(
            payload, sample_only=sample_only, existing_type=row.build_type, creating=False
        )
        check_expected(
            present_order(row.to_dict(), sample_only=sample_only),
            expected,
            fields=FIELDS,
        )
        if "library_code" in payload:
            _ensure_unique_library_codes(db, [(row_id, payload.get("library_code"))])
    _guard_order_remark(
        row,
        payload,
        can_manage_remark=_remark_allowed(
            row.build_type, manage_scope=manage_scope, can_manage_remark=can_manage_remark
        ),
    )
    _guard_phage_ngs_sample_payload(
        payload,
        sample_only=sample_only,
        build_type=row.build_type,
        existing=None if row_id is None else row,
    )
    _apply_fields(db, row, payload)
    _require_readable(row.build_type, scope, sample_only, row.sample_type)
    _require_editable(row.build_type, write_scope, row.sample_type)
    _flush_library_codes(db)
    if row_id is None:
        remember_new(db, "library", row.id, scope_key=row.build_type)
    else:
        sync_scope(db, "library", row.id, row.build_type)
    db.commit()
    db.refresh(row)
    return present_order(row.to_dict(), sample_only=sample_only)


@using_closed
def batch_save(
    db: Session,
    items: list[dict[str, Any]],
    scope: TypeScope = None,
    sample_only: bool = False,
    *,
    can_manage_remark: bool = True,
    edit_scope: TypeScope | object = _SCOPE_UNSET,
    manage_scope: TypeScope | object = _SCOPE_UNSET,
) -> dict[str, Any]:
    write_scope = _write_scope(scope, edit_scope, sample_only)
    parsed_items, row_ids = parse_batch_items(
        items,
        invalid_id_message="工单 ID 不正确",
        duplicate_message="同一工单不能重复提交",
        require_id=True,
        allow_empty=False,
        empty_message="没有需要保存的工单",
        max_items=MAX_BATCH_SAVE_ITEMS,
        too_many_message=f"单次最多保存 {MAX_BATCH_SAVE_ITEMS} 条工单",
    )
    payloads: list[tuple[int, dict[str, Any], Any]] = []
    for item in parsed_items:
        payload = dict(item)
        expected = payload.pop("_expected", None)
        row_id = int(parse_row_id(payload.get("id")))
        payloads.append((row_id, payload, expected))
    rows_by_id = lock_rows_by_id(
        db,
        MolecularLibraryOrder,
        row_ids,
        missing_message=MISSING_ROW,
    )
    if any(not _readable(row.build_type, scope, sample_only, row.sample_type) for row in rows_by_id.values()):
        raise NotFoundError(MISSING_ROW)
    if any(
        not _type_in_scope(row.build_type, write_scope) or not _closed_edit_ok(row.build_type, row.sample_type)
        for row in rows_by_id.values()
    ):
        raise ForbiddenError(EDIT_OUT_OF_SCOPE)
    payloads = [
        (
            row_id,
            _limit_phage_ngs_write(
                payload,
                sample_only=sample_only,
                existing_type=rows_by_id[row_id].build_type,
                creating=False,
            ),
            expected,
        )
        for row_id, payload, expected in payloads
    ]
    for row_id, _payload, expected in payloads:
        check_expected(
            present_order(rows_by_id[row_id].to_dict(), sample_only=sample_only),
            expected,
            fields=FIELDS,
        )
    _ensure_unique_library_codes(
        db,
        [
            (row_id, payload.get("library_code"))
            for row_id, payload, _expected in payloads
            if "library_code" in payload
        ],
    )
    recoded = [
        rows_by_id[row_id]
        for row_id, payload, _expected in payloads
        if "library_code" in payload
        and rows_by_id[row_id].library_code != _normalize_library_code(payload.get("library_code"))
    ]
    if len(recoded) > 1:
        # 唯一键逐行检查，互换编号时要先腾出旧编号
        for row in recoded:
            row.library_code = None
        db.flush()
    rows = []
    for row_id, payload, _expected in payloads:
        row = rows_by_id[row_id]
        _guard_order_remark(
            row,
            payload,
            can_manage_remark=_remark_allowed(
                row.build_type, manage_scope=manage_scope, can_manage_remark=can_manage_remark
            ),
        )
        try:
            _guard_phage_ngs_sample_payload(
                payload,
                sample_only=sample_only,
                build_type=row.build_type,
                existing=row,
            )
            _apply_fields(db, row, payload)
        except ValueError as exc:
            raise ValueError(f"{row.library_order_id}：{exc}") from exc
        if not _readable(row.build_type, scope, sample_only, row.sample_type):
            raise ForbiddenError(f"{row.library_order_id}：{OUT_OF_SCOPE}")
        if not _type_in_scope(row.build_type, write_scope) or not _closed_edit_ok(row.build_type, row.sample_type):
            raise ForbiddenError(f"{row.library_order_id}：{EDIT_OUT_OF_SCOPE}")
        rows.append(row)
    _flush_library_codes(db)
    db.commit()
    for row in rows:
        db.refresh(row)
    return {"items": [present_order(row.to_dict(), sample_only=sample_only) for row in rows]}


@using_closed
def delete_order(
    db: Session,
    row_id: int,
    scope: TypeScope = None,
    manage_scope: TypeScope | object = _SCOPE_UNSET,
) -> dict[str, int]:
    row = _load_order(db, row_id, scope=scope)
    _require_editable(row.build_type, scope, row.sample_type)
    _require_managed(row.build_type, manage_scope)
    transfection_id = db.scalar(
        select(MolecularTransfectionOrder.transfection_order_id).where(
            MolecularTransfectionOrder.source_library_order_id == row.library_order_id
        )
    )
    if transfection_id:
        raise ValueError(f"已交接为转染工单 {transfection_id}，不能删除")
    ngs_run_id = db.scalar(
        select(DiscoveryNgsRun.ngs_run_id).where(
            DiscoveryNgsRun.source_library_order_id == row.library_order_id
        )
    )
    if ngs_run_id:
        raise ValueError(f"已交接为 NGS 测序单 {ngs_run_id}，不能删除")
    checkout_request_no = db.scalar(
        select(MolecularCellCheckoutRequest.request_no)
        .join(
            MolecularCellCheckoutItem,
            MolecularCellCheckoutItem.request_id == MolecularCellCheckoutRequest.id,
        )
        .where(
            MolecularCellCheckoutItem.library_order_id == row.id,
            MolecularCellCheckoutRequest.status == "待审核",
        )
    )
    if checkout_request_no:
        raise ValueError(f"已提交冻存细胞出库申请 {checkout_request_no}，审核前不能删除")
    links = list(
        db.scalars(
            select(MolecularLibraryResultLink).where(
                MolecularLibraryResultLink.order_id == row.id
            )
        ).all()
    )
    records = {
        link.file_id: db.get(MolecularLibraryResultFile, link.file_id)
        for link in links
    }
    package_ids = {
        int(record.package_id)
        for record in records.values()
        if record and record.package_id
    }
    owned_packages = list(
        db.scalars(
            select(MolecularLibraryResultPackage).where(
                MolecularLibraryResultPackage.owner_order_id == row.id
            )
        ).all()
    )
    package_ids.update(int(package.id) for package in owned_packages)
    for package in owned_packages:
        package.owner_order_id = None
    for link in links:
        db.delete(link)
    db.flush()
    files_to_remove: list[Path] = []
    for file_id, record in records.items():
        remaining = _count_file_links(db, file_id)
        if not record or record.package_id or remaining:
            continue
        files_to_remove.append(_full_path(record.storage_path))
        db.delete(record)
    package_dirs_to_remove: list[Path] = []
    for package_id in package_ids:
        package = db.get(MolecularLibraryResultPackage, package_id)
        if not package:
            continue
        remaining = int(
            db.scalar(
                select(func.count())
                .select_from(MolecularLibraryResultLink)
                .join(
                    MolecularLibraryResultFile,
                    MolecularLibraryResultFile.id == MolecularLibraryResultLink.file_id,
                )
                .where(MolecularLibraryResultFile.package_id == package.id)
            )
            or 0
        )
        if remaining or package.owner_order_id is not None:
            continue
        package_dirs_to_remove.append(_full_path(package.storage_prefix))
        package_records = db.scalars(
            select(MolecularLibraryResultFile).where(
                MolecularLibraryResultFile.package_id == package.id
            )
        ).all()
        for package_record in package_records:
            db.delete(package_record)
        db.delete(package)
    inbound_rows = list(
        db.scalars(
            select(MolecularLibraryInbound).where(MolecularLibraryInbound.order_id == row.id)
        ).all()
    )
    batch_keys = {record.batch_key for record in inbound_rows}
    library_batch_pairs = {
        (record.batch_key, str(record.library_batch_no or "").strip())
        for record in inbound_rows
    }
    for record in inbound_rows:
        db.delete(record)
    db.flush()
    for batch_key in batch_keys:
        remaining = db.scalar(
            select(func.count())
            .select_from(MolecularLibraryInbound)
            .where(MolecularLibraryInbound.batch_key == batch_key)
        )
        if remaining:
            continue
        images = list(
            db.scalars(
                select(MolecularLibraryInboundImage).where(
                    MolecularLibraryInboundImage.batch_key == batch_key
                )
            ).all()
        )
        for image in images:
            files_to_remove.append(_full_path(image.storage_path))
            db.delete(image)
    from modules.molecular_cell.library_orders.inbound import discard_unused_library_batch_images

    for storage_path in discard_unused_library_batch_images(db, library_batch_pairs):
        files_to_remove.append(_full_path(storage_path))
    deleted_id = int(row.id)
    db.delete(row)
    db.commit()
    for path in files_to_remove:
        _remove_file_if_exists(path)
    for directory in package_dirs_to_remove:
        shutil.rmtree(directory, ignore_errors=True)
    return {"id": deleted_id}


def _load_discovery(
    db: Session,
    *,
    discovery_workbench_id: int | None = None,
    discovery_id: str | None = None,
) -> DiscoveryWorkbench:
    row = None
    if discovery_workbench_id:
        row = db.get(DiscoveryWorkbench, int(discovery_workbench_id))
    elif discovery_id:
        row = db.scalar(
            select(DiscoveryWorkbench).where(
                DiscoveryWorkbench.discovery_id == str(discovery_id).strip()
            )
        )
    if not row:
        raise NotFoundError(MISSING_DISCOVERY)
    return row


def _handoff_preview(row: DiscoveryWorkbench) -> dict[str, Any]:
    return {
        "id": row.id,
        "discovery_id": row.discovery_id,
        "project_code": row.project_code,
        "target_name": row.target_name,
        "target_codes": row.target_codes if isinstance(row.target_codes, list) else [],
        "pm": row.pm,
        "study_type": row.study_type,
        "mouse_strain": row.mouse_strain,
        "sample_type": _auto_sample_type(row.mouse_strain),
        "instrument_on": row.harvest_date,
        "positive_cell_count": row.positive_cell_count,
        "screening_methods": row.screening_methods,
        "priority": row.priority,
        "status": row.status,
    }


def _cell_bank_groups(
    db: Session, row: DiscoveryWorkbench, cell_kind: str, empty_label: str
) -> list[dict[str, Any]]:
    groups = db.scalars(
        select(DiscoveryCellBank)
        .where(
            DiscoveryCellBank.workbench_id == row.id,
            DiscoveryCellBank.cell_kind == cell_kind,
        )
        .order_by(DiscoveryCellBank.id.asc())
    ).all()
    return [
        {
            "id": group.id,
            "label": group.remark or group.mouse_nos or f"{empty_label} {index + 1}",
            "cell_kind": group.cell_kind,
            "mouse_nos": group.mouse_nos,
            "tube_count": group.tube_count,
            "cell_count": group.cell_count,
            "volume": group.volume,
            "box_location": group.box_location,
            "frozen_on": group.frozen_on,
            "remark": group.remark,
        }
        for index, group in enumerate(groups)
    ]


def _plasma_cell_groups(db: Session, row: DiscoveryWorkbench) -> list[dict[str, Any]]:
    return _cell_bank_groups(db, row, "浆细胞", "浆细胞组")


def _whole_cell_groups(db: Session, row: DiscoveryWorkbench) -> list[dict[str, Any]]:
    return _cell_bank_groups(db, row, "全细胞", "全细胞组")


def _suggested_handoff(
    row: DiscoveryWorkbench,
    existing: list[MolecularLibraryOrder],
) -> list[dict[str, str]]:
    existing_types = {
        item.build_type
        for item in existing
        if item.status != STATUS_CANCELLED
    }
    methods = {part.strip() for part in str(row.screening_methods or "").split(",") if part.strip()}
    suggested: list[dict[str, str]] = []
    has_beacon = SCREENING_METHOD_BEACON in methods
    has_dapu = SCREENING_METHOD_DAPU in methods
    if BUILD_PLATE not in existing_types:
        if has_beacon and has_dapu:
            suggested.append(
                {"build_type": BUILD_PLATE, "sample_source": SOURCE_BEACON_DAPU}
            )
        elif has_beacon:
            suggested.append(
                {"build_type": BUILD_PLATE, "sample_source": SOURCE_BEACON}
            )
    if SCREENING_METHOD_PHAGE in methods and BUILD_PHAGE_DISPLAY not in existing_types:
        suggested.append(
            {"build_type": BUILD_PHAGE_DISPLAY, "sample_source": SOURCE_DIRECT}
        )
    return suggested


def list_by_discovery(
    db: Session,
    discovery_id: str | None = None,
    discovery_workbench_id: int | None = None,
    scope: TypeScope = None,
    sample_only: bool = False,
    *,
    edit_scope: TypeScope | object = _SCOPE_UNSET,
) -> dict[str, Any]:
    row = _load_discovery(
        db,
        discovery_workbench_id=discovery_workbench_id,
        discovery_id=discovery_id,
    )
    items = db.scalars(
        select(MolecularLibraryOrder)
        .where(MolecularLibraryOrder.source_discovery_id == row.discovery_id)
        .order_by(MolecularLibraryOrder.id.desc())
    ).all()
    write_scope = _write_scope(scope, edit_scope, sample_only)
    return {
        "discovery": _handoff_preview(row),
        "items": [
            present_order(item.to_dict(), sample_only=sample_only)
            for item in items
            if _readable(item.build_type, scope, sample_only, item.sample_type)
        ],
        "plasma_cell_groups": _plasma_cell_groups(db, row),
        "whole_cell_groups": _whole_cell_groups(db, row),
        # 建议按全部已有工单算，范围外已建过的类型不会被重复建议。能看不能改的类型不出现在建议里。
        "suggested_items": [
            item for item in _suggested_handoff(row, items) if _readable(item["build_type"], write_scope, sample_only)
        ],
        "build_type_scope": _scope_payload(_query_scope(scope, sample_only)),
        "build_type_edit_scope": _scope_payload(_query_scope(write_scope, sample_only)),
        "phage_ngs_sample_only": sample_only,
    }


def _handoff_needs_harvest_date(build_type: str, sample_source: str) -> bool:
    """混管 Barcode 的外来样品不卡剖鼠日期；打管、浆细胞直测、全细胞直测仍要。"""
    if build_type == BUILD_POOLED_BARCODE and sample_source == SOURCE_EXTERNAL_SAMPLE:
        return False
    return build_type in INSTRUMENT_DATE_BUILDS


def _validate_handoff_item(
    db: Session, row: DiscoveryWorkbench, item: dict[str, Any]
) -> tuple[str, str, str | None, str | None, str | None, str | None, str | None]:
    build_type = _normalize_build_type(item.get("build_type"))
    sample_source = str(
        normalize_choice(
            item.get("sample_source"),
            PROFILE_SOURCES[build_type],
            "样品来源",
            nullable=False,
        )
    )
    raw_sample_type = item.get("sample_type")
    sample_type = (
        normalize_choice(raw_sample_type, SAMPLE_TYPE_LABELS, "样品类型", nullable=True)
        if raw_sample_type not in (None, "")
        else None
    )
    if build_type == BUILD_PLASMA_NGS and sample_type not in (None, *PLASMA_SAMPLE_TYPES):
        raise ValueError("浆细胞 NGS 的样品类型只能是 Nano 或 Lite")
    if _handoff_needs_harvest_date(build_type, sample_source):
        if not str(row.harvest_date or "").strip():
            raise ValueError("请先在发现台填写剖鼠日期（将作为上机日期）")
    raw_cell_count = item.get("positive_cell_count")
    positive_cell_count = (
        clean_text(
            FIELDS["positive_cell_count"],
            row.positive_cell_count if raw_cell_count is None else raw_cell_count,
            keep_breaks=True,
        )
        if build_type in POSITIVE_CELL_COUNT_BUILDS
        else None
    )
    group_label = None
    group_name = None
    # 浆细胞 Nano/Lite，以及浆细胞直测（混管 Barcode + plasma_direct）。达普打管不走这里。
    uses_plasma_bank = item.get("plasma_cell_group_id") not in (None, "") and (
        build_type == BUILD_PLASMA_NGS
        or (build_type == BUILD_POOLED_BARCODE and sample_source == SOURCE_PLASMA_DIRECT)
    )
    if uses_plasma_bank:
        group_id = parse_row_id(item.get("plasma_cell_group_id"))
        group = db.scalar(
            select(DiscoveryCellBank).where(
                DiscoveryCellBank.id == group_id,
                DiscoveryCellBank.workbench_id == row.id,
                DiscoveryCellBank.cell_kind == "浆细胞",
            )
        )
        if not group:
            raise ValueError("浆细胞交接组别不存在或不属于当前发现安排")
        group_label = group.remark or group.mouse_nos or f"浆细胞组 {group.id}"
        # 浆细胞量只写入浆细胞 NGS。直测的阳性细胞数仍用发现台原文。
        if build_type == BUILD_PLASMA_NGS:
            positive_cell_count = group.cell_count
        # 冻存备注整段进分组名，去首尾空格，不按斜杠拆。没有备注不拿鼠号占位。
        group_name = clean_text(FIELDS["group_name"], group.remark, keep_breaks=True)
    # 全细胞直测按全细胞冻存组各建一单。阳性细胞数仍用发现台原文，不把全细胞量写进去。
    uses_whole_cell_bank = item.get("whole_cell_group_id") not in (None, "") and (
        build_type == BUILD_POOLED_BARCODE and sample_source == SOURCE_WHOLE_CELL_DIRECT
    )
    if uses_whole_cell_bank:
        group_id = parse_row_id(item.get("whole_cell_group_id"))
        group = db.scalar(
            select(DiscoveryCellBank).where(
                DiscoveryCellBank.id == group_id,
                DiscoveryCellBank.workbench_id == row.id,
                DiscoveryCellBank.cell_kind == "全细胞",
            )
        )
        if not group:
            raise ValueError("全细胞交接组别不存在或不属于当前发现安排")
        group_label = group.remark or group.mouse_nos or f"全细胞组 {group.id}"
        group_name = clean_text(FIELDS["group_name"], group.remark, keep_breaks=True)
    phage_cell_type = None
    if build_type == BUILD_PHAGE_DISPLAY:
        # 不复制发现台阳性细胞数。请求里已经写了全细胞数量的不覆盖。
        supplied_count = item.get("positive_cell_count")
        supplied = supplied_count not in (None, "")
        positive_cell_count = (
            clean_text(FIELDS["positive_cell_count"], supplied_count, keep_breaks=True)
            if supplied
            else None
        )
        cell_kind = None
        raw_group_id = item.get("whole_cell_group_id")
        if raw_group_id not in (None, ""):
            group_id = parse_row_id(raw_group_id)
            group = db.scalar(
                select(DiscoveryCellBank).where(
                    DiscoveryCellBank.id == group_id,
                    DiscoveryCellBank.workbench_id == row.id,
                    DiscoveryCellBank.cell_kind == "全细胞",
                )
            )
            if not group:
                raise ValueError("全细胞交接组别不存在或不属于当前发现安排")
            if not positive_cell_count:
                positive_cell_count = group.cell_count
                cell_kind = group.cell_kind
            # 备注整段进分组名，不按斜杠拆，也不把备注清空。
            group_name = clean_text(FIELDS["group_name"], group.remark, keep_breaks=True)
            group_label = clean_text(FIELDS["remark"], group.remark, keep_breaks=True)
        elif not positive_cell_count:
            # 没带组别：只有一组全细胞才抄细胞量，不写分组名。两组及以上不猜。
            groups = db.scalars(
                select(DiscoveryCellBank)
                .where(
                    DiscoveryCellBank.workbench_id == row.id,
                    DiscoveryCellBank.cell_kind == "全细胞",
                )
                .order_by(DiscoveryCellBank.id.asc())
            ).all()
            if len(groups) == 1:
                positive_cell_count = groups[0].cell_count
                cell_kind = groups[0].cell_kind
        phage_cell_type, positive_cell_count = _phage_cells(
            positive_cell_count,
            None if supplied else cell_kind,
            supplied=supplied,
        )
    if build_type == BUILD_POOLED_BCR:
        positive_cell_count, group_name = _split_pooled_bcr_tube_name(
            positive_cell_count,
            group_name,
        )
    return (
        build_type,
        sample_source,
        sample_type,
        positive_cell_count,
        group_label,
        group_name,
        phage_cell_type,
    )


def _is_single_cell_handoff(build_type: str, sample_source: str) -> bool:
    """达普单细胞孔板、Beacon 单细胞孔板、Beacon+达普打板。后者弹窗提示是 Beacon与达普同时打板。"""
    return build_type == BUILD_PLATE and sample_source in {
        SOURCE_BEACON,
        SOURCE_DAPU_PLATE,
        SOURCE_BEACON_DAPU,
    }


def _discovery_status_tokens(status: str | None) -> list[str]:
    return [part.strip() for part in str(status or "").split(",") if part.strip()]


def _write_discovery_statuses(row: DiscoveryWorkbench, tokens: list[str]) -> None:
    chosen = set(tokens)
    ordered = [option for option in DISCOVERY_STATUS_OPTIONS if option in chosen]
    row.status = ",".join(ordered) or DISCOVERY_PLANNING


def _apply_multi_discovery_status(
    row: DiscoveryWorkbench,
    tokens: list[str],
    created: list[tuple[str, str]],
) -> None:
    """多选时只替换早期状态，其它选中项留着。带了待测序或终态则整段不动。"""
    token_set = set(tokens)
    if token_set & DISCOVERY_TERMINAL_STATUSES or DISCOVERY_WAIT_SEQ in token_set:
        return
    created_types = [build_type for build_type, _sample_source in created]
    phage_from = {
        DISCOVERY_PLANNING,
        DISCOVERY_WAIT_BOOST,
        DISCOVERY_WAIT_HARVEST,
        DISCOVERY_WAIT_LIBRARY,
    }
    early = {DISCOVERY_PLANNING, DISCOVERY_WAIT_BOOST, DISCOVERY_WAIT_HARVEST}
    if BUILD_PHAGE_DISPLAY in created_types and token_set & phage_from:
        kept = [token for token in tokens if token not in phage_from]
        _write_discovery_statuses(row, [*kept, DISCOVERY_WAIT_PHAGE])
        return
    if not token_set & early:
        return
    kept = [token for token in tokens if token not in early]
    if created and all(
        _is_single_cell_handoff(build_type, sample_source) for build_type, sample_source in created
    ):
        _write_discovery_statuses(row, [*kept, DISCOVERY_SINGLE_CELL])
        return
    _write_discovery_statuses(row, [*kept, DISCOVERY_WAIT_LIBRARY])


def _apply_discovery_status(row: DiscoveryWorkbench, created: list[tuple[str, str]]) -> None:
    tokens = _discovery_status_tokens(row.status)
    if len(tokens) > 1:
        _apply_multi_discovery_status(row, tokens, created)
        return
    current = tokens[0] if tokens else ""
    if current in DISCOVERY_TERMINAL_STATUSES or current == DISCOVERY_WAIT_SEQ:
        return
    created_types = [build_type for build_type, _sample_source in created]
    if BUILD_PHAGE_DISPLAY in created_types and current in {
        DISCOVERY_PLANNING,
        DISCOVERY_WAIT_BOOST,
        DISCOVERY_WAIT_HARVEST,
        DISCOVERY_WAIT_LIBRARY,
    }:
        row.status = DISCOVERY_WAIT_PHAGE
        return
    early = {DISCOVERY_PLANNING, DISCOVERY_WAIT_BOOST, DISCOVERY_WAIT_HARVEST}
    if current not in early:
        return
    # 这一批里夹了别的工艺就不写成单细胞，仍走待建库。
    if created and all(
        _is_single_cell_handoff(build_type, sample_source) for build_type, sample_source in created
    ):
        row.status = DISCOVERY_SINGLE_CELL
        return
    row.status = DISCOVERY_WAIT_LIBRARY


def _handoff_mouse_nos(source: DiscoveryWorkbench, build_type: str) -> str | None:
    """只有单细胞孔板原样带上发现台鼠号，换行保留，超长截到列宽。"""
    if build_type != BUILD_PLATE:
        return None
    text = clean_field_text(source.mouse_nos, keep_breaks=True)
    limit = FIELDS["mouse_nos"].max_length or 1000
    return text[:limit] or None


def handoff(
    db: Session,
    data: dict[str, Any],
    created_by: str | None = None,
    scope: TypeScope = None,
    sample_only: bool = False,
    *,
    edit_scope: TypeScope | object = _SCOPE_UNSET,
) -> dict[str, Any]:
    payload = data or {}
    raw_items = payload.get("items") or []
    if not isinstance(raw_items, list) or not raw_items:
        raise ValueError("请选择本次要建的工艺")
    if any(not isinstance(item, dict) for item in raw_items):
        raise ValueError("交接工艺格式不正确")
    row = _load_discovery(
        db,
        discovery_workbench_id=parse_row_id(payload.get("discovery_workbench_id")),
        discovery_id=str(payload.get("discovery_id") or "").strip() or None,
    )
    if set(_discovery_status_tokens(row.status)) & DISCOVERY_TERMINAL_STATUSES:
        raise ValueError("已完成或已取消的发现安排不能交接")
    normalized = [_validate_handoff_item(db, row, item) for item in raw_items]
    write_scope = _write_scope(scope, edit_scope, sample_only)
    for build_type, _sample_source, sample_type, *_rest in normalized:
        _require_readable(build_type, scope, sample_only, sample_type)
        _require_editable(build_type, write_scope, sample_type)
    codes = row.target_codes if isinstance(row.target_codes, list) else []
    created: list[MolecularLibraryOrder] = []
    for raw, (
        build_type,
        sample_source,
        sample_type,
        positive_cell_count,
        group_label,
        group_name,
        phage_cell_type,
    ) in zip(raw_items, normalized):
        mouse_strain = _normalize_mouse_strain(row.mouse_strain)
        resolved_sample_type = sample_type or (
            None if build_type == BUILD_PHAGE_NGS else _auto_sample_type(mouse_strain)
        )
        if build_type == BUILD_PLASMA_NGS and resolved_sample_type not in (None, *PLASMA_SAMPLE_TYPES):
            resolved_sample_type = None
        cell_type = DEFAULT_PLASMA_CELL_TYPE if build_type == BUILD_PLASMA_NGS else None
        target_forms = None
        if build_type == BUILD_PHAGE_DISPLAY:
            cell_type = phage_cell_type
            requested_form = raw.get("target_forms")
            if requested_form not in (None, "", []):
                target_forms = _normalize_target_form(requested_form)
            else:
                target_forms = _infer_phage_target_form(db, codes)
        order = MolecularLibraryOrder(
            library_order_id=_next_library_order_id(db),
            build_type=build_type,
            sample_source=sample_source,
            source_discovery_id=row.discovery_id,
            source_project_code=row.project_code,
            study_type=row.study_type,
            target_name=row.target_name,
            target_codes=list(codes),
            pm=row.pm,
            mouse_strain=mouse_strain,
            sample_type=resolved_sample_type,
            instrument_on=(
                parse_date(row.harvest_date)
                if build_type in FILLS_INSTRUMENT_ON and str(row.harvest_date or "").strip()
                else None
            ),
            cell_type=cell_type,
            positive_cell_count=positive_cell_count,
            mouse_nos=_handoff_mouse_nos(row, build_type),
            group_name=group_name,
            remark=group_label,
            status=STATUS_PENDING,
            priority=row.priority,
            target_forms=target_forms,
            plate_nos=normalize_plate_nos(row.plate_nos) if "plate_nos" in PROFILE_FIELDS[build_type] else [],
            created_by=(created_by or "").strip() or None,
        )
        db.add(order)
        if build_type == BUILD_PHAGE_DISPLAY:
            phage_service.create_from_workbench(db, row, order)
        db.flush()
        remember_new(db, "library", order.id, scope_key=order.build_type)
        created.append(order)
    _apply_discovery_status(row, [(item[0], item[1]) for item in normalized])
    db.commit()
    return {
        "items": [present_order(item.to_dict(), sample_only=sample_only) for item in created],
        "discovery_status": row.status,
        "phage_created_count": sum(item.build_type == BUILD_PHAGE_DISPLAY for item in created),
    }


@using_closed
def handoff_to_phage(
    db: Session, order_id: int, *, scope: TypeScope, manage_scope: TypeScope, actor: str,
) -> dict[str, bool]:
    """单张展示工单交接到匹配的来源，只增改文库明细。"""
    order = _load_order(db, order_id, for_update=True, scope=scope)
    _require_managed(order.build_type, manage_scope)
    if order.build_type != BUILD_PHAGE_DISPLAY:
        raise ValueError("只有噬菌体展示工单可以交接到噬菌体")
    if order.status == STATUS_CANCELLED:
        raise ValueError("已取消的工单不能交接")
    project = (order.source_project_code or "").strip()
    target = (order.target_name or "").strip()
    if not project or not target:
        raise ValueError("交接前请填写项目编号和靶点")

    detail = db.scalar(select(DiscoveryPhageLibrary).where(
        DiscoveryPhageLibrary.source_library_order_id == order.library_order_id,
    ).with_for_update())
    candidates = db.scalars(select(DiscoveryPhageSource).where(
        DiscoveryPhageSource.project_code == project, DiscoveryPhageSource.target_name == target,
    ).order_by(DiscoveryPhageSource.id).with_for_update()).all()
    # MySQL 默认排序规则可能忽略大小写，不能把相似项目交给另一行。
    matches = [row for row in candidates if row.project_code == project and row.target_name == target]
    if not matches:
        raise ValueError("未找到项目编号和靶点均匹配的噬菌体来源，未交接")
    linked = next((row for row in matches if row.source_library_order_id == order.library_order_id), None)
    if detail:
        linked = next((row for row in matches if row.id == detail.source_id), None)
        if not linked:
            raise ValueError("原交接来源的项目编号或靶点已变化，请核对")
    if not linked and len({(r.target_type or "", r.pm or "", r.mouse_strain or "", r.harvest_date or "") for r in matches}) > 1:
        raise ValueError("项目编号和靶点对应多条不同的噬菌体来源，无法唯一匹配")

    source = linked or matches[0]
    created = detail is None
    if detail is None:
        code = (order.library_code or "").strip() or None
        if code:
            detail = db.scalar(select(DiscoveryPhageLibrary).where(
                DiscoveryPhageLibrary.source_id == source.id,
                DiscoveryPhageLibrary.library_code == code,
            ).with_for_update())
        if detail is None:
            detail = DiscoveryPhageLibrary(source_id=source.id, library_code=code)
            db.add(detail)
    detail.source_id = source.id
    detail.source_library_order_id = order.library_order_id
    detail.library_code = order.library_code
    detail.effective_library_size = order.effective_library_size
    detail.library_completed_at = order.finished_at
    detail.handed_by = actor
    detail.handed_at = now_local()
    db.commit()
    return {"created": created}


def handoff_from_phage(
    db: Session, source: DiscoveryPhageSource, experiment: DiscoveryPhage | None, created_by: str, scope: TypeScope,
) -> tuple[MolecularLibraryOrder, bool]:
    """只按关联工单号补空项。手工记录首次交接单独建单，由调用方统一提交。"""
    _require_editable(BUILD_PHAGE_DISPLAY, scope)
    order = None
    if source.source_library_order_id:
        order = db.scalar(
            select(MolecularLibraryOrder)
            .where(MolecularLibraryOrder.library_order_id == source.source_library_order_id)
            .with_for_update()
        )
        if order and order.build_type != BUILD_PHAGE_DISPLAY:
            raise ValueError("关联工单已不是噬菌体展示，请核对工单")
        if order and order.status == STATUS_CANCELLED:
            raise ValueError("关联展示工单已取消，不能交接")
    created = order is None
    if order is None:
        order = MolecularLibraryOrder(
            library_order_id=_next_library_order_id(db),
            build_type=BUILD_PHAGE_DISPLAY,
            sample_source=SOURCE_DIRECT,
            status=STATUS_PENDING,
            priority=DEFAULT_PRIORITY,
            target_codes=[],
            plate_nos=[],
            created_by=created_by,
        )

    values = {
        "source_project_code": source.project_code,
        "target_name": source.target_name,
        "pm": source.pm,
        "mouse_strain": source.mouse_strain,
        "instrument_on": source.harvest_date,
        "project_goal": experiment.objective if experiment is not None else None,
    }
    for key, value in values.items():
        if _text_filled(value) and not _text_filled(getattr(order, key)):
            setattr(order, key, clean_field(FIELDS[key], value, keep_breaks=key in BREAK_FIELDS))
    experiment_type = experiment.experiment_type if experiment is not None else None
    if experiment_type and not _text_filled(order.source_experiment_type):
        if experiment_type not in PHAGE_EXPERIMENT_TYPES:
            raise ValueError(f"文库构建的实验类型仅支持{'、'.join(PHAGE_EXPERIMENT_TYPES)}，请修改后再交接")
        order.source_experiment_type = experiment_type
    if source.target_type and not _text_filled(order.target_forms):
        order.target_forms = (source.target_type if source.target_type in TARGET_FORM_OPTIONS
                              else _PHAGE_TARGET_FORM_BY_LABEL.get(source.target_type))
    if created:
        order.sample_type = _auto_sample_type(order.mouse_strain)
        db.add(order)
        db.flush()
        remember_new(db, "library", order.id, scope_key=order.build_type)
    return order, created


def has_orders_for_discovery(db: Session, discovery_id: str) -> bool:
    if not discovery_id:
        return False
    exists = db.scalar(
        select(MolecularLibraryOrder.id).where(
            MolecularLibraryOrder.source_discovery_id == discovery_id,
        )
    )
    return bool(exists)


EXPORT_COLUMNS = (
    ("系统工单号", "library_order_id"),
    ("来源发现 ID", "source_discovery_id"),
    ("建库编号", "library_code"),
    ("库批次号", "library_batch_no"),
    ("库位置", "fridge_location"),
    ("建库备注", "build_remark"),
    ("建库类型", "build_type"),
    ("样品来源", "sample_source"),
    ("项目编号", "source_project_code"),
    ("课题类型", "study_type"),
    ("实验类型", "source_experiment_type"),
    ("实验目标", "project_goal"),
    ("靶点", "target_name"),
    ("靶点编号", "target_codes"),
    ("PM", "pm"),
    ("小鼠品系", "mouse_strain"),
    ("样品类型", "sample_type"),
    ("交接日期", "received_on"),
    ("样品批次", "sample_batch"),
    ("样品浓度 ng/ul", "sample_concentration"),
    ("阳性率", "positive_rate"),
    ("质控", "sample_qc"),
    ("上机日期", "instrument_on"),
    ("采血日期", "blood_collected_on"),
    ("免疫阶段", "immunization_stage"),
    ("阳性细胞数", "positive_cell_count"),
    ("板号", "plate_nos"),
    ("细胞类型", "cell_type"),
    ("靶点形式", "target_forms"),
    ("实验记录本号", "notebook_no"),
    ("状态", "status"),
    ("优先级", "priority"),
    ("负责人", "owner"),
    ("质粒交接人", "plasmid_handoff_person"),
    ("开始时间", "started_at"),
    ("完成时间", "finished_at"),
    ("RNA 位置", "rna_location"),
    ("cDNA 位置", "cdna_location"),
    ("文库位置", "library_location"),
    ("cDNA 浓度", "cdna_concentration"),
    ("文库浓度", "library_concentration"),
    ("初始库容", "initial_library_size"),
    ("有效库容", "effective_library_size"),
    ("片段大小", "fragment_size_bp"),
    ("H 正向引物", "h_forward_primer_name"),
    ("H 反向引物", "h_reverse_primer_name"),
    ("H 浓度", "h_primer_concentration"),
    ("K 正向引物", "k_forward_primer_name"),
    ("K 反向引物", "k_reverse_primer_name"),
    ("K 浓度", "k_primer_concentration"),
    ("L 正向引物", "l_forward_primer_name"),
    ("L 反向引物", "l_reverse_primer_name"),
    ("L 浓度", "l_primer_concentration"),
    ("Barcode 方式", "index_mode"),
    ("i7 名称", "i7_name"),
    ("i7 序列", "i7_sequence"),
    ("i5 名称", "i5_name"),
    ("i5 序列", "i5_sequence"),
    ("质检结论", "qc_result"),
    ("质检人", "qc_owner"),
    ("质检日期", "qc_on"),
    ("质检说明", "qc_note"),
    ("鼠号", "mouse_nos"),
    ("分组名", "group_name"),
    ("备注", "remark"),
)


_PHAGE_NGS_SAMPLE_EXPORT_LABELS = {
    "received_on": "质粒交接日期",
    "plasmid_handoff_person": "质粒交接人",
    "source_project_code": "项目编号",
    "mouse_strain": "小鼠品系",
    "target_name": "靶点",
    "study_type": "课题类型",
    "pm": "PM",
    "priority": "优先级",
    "sample_batch": "样品批次",
    "sample_concentration": "样品浓度 ng/ul",
    "positive_rate": "阳性率",
    "sample_qc": "质控结论",
}
_PHAGE_NGS_SAMPLE_EXPORT = tuple(
    (_PHAGE_NGS_SAMPLE_EXPORT_LABELS[key], key) for key in PHAGE_NGS_SAMPLE_FIELD_ORDER
)
_PHAGE_NGS_ONLY_EXPORT_KEYS = frozenset({
    "sample_batch",
    "sample_concentration",
    "positive_rate",
    "sample_qc",
    "plasmid_handoff_person",
})


def export_columns_for(build_type: str | None, *, sample_only: bool = False) -> tuple[tuple[str, str], ...]:
    """只筛一种建库类型时改浓度表头。混管 H/K/L 去掉文库浓度列，字段仍在。"""
    if sample_only and build_type == BUILD_PHAGE_NGS:
        return _PHAGE_NGS_SAMPLE_EXPORT
    columns = EXPORT_COLUMNS
    if build_type and build_type != BUILD_PHAGE_NGS:
        columns = tuple(item for item in columns if item[1] not in _PHAGE_NGS_ONLY_EXPORT_KEYS)
    if build_type == BUILD_POOLED_BCR:
        labels = {
            "cdna_concentration": "cDNA 浓度 ng/ul",
            "h_primer_concentration": "H 浓度 ng/ul",
            "k_primer_concentration": "K 浓度 ng/ul",
            "l_primer_concentration": "L 浓度 ng/ul",
        }
        return tuple(
            (labels.get(key, label), key)
            for label, key in columns
            if key != "library_concentration"
        )
    if build_type == BUILD_POOLED_BARCODE:
        return tuple(
            ("文库浓度 ng/ul" if key == "library_concentration" else label, key)
            for label, key in columns
        )
    return columns


@using_closed
def export_list_workbook(db: Session, data: dict[str, Any], scope: TypeScope = None, sample_only: bool = False):
    from utils.excel import build_list_workbook, cell_text

    payload = data or {}
    query_scope = _query_scope(scope, sample_only)
    rows = db.scalars(
        _apply_list_filters(
            select(MolecularLibraryOrder), payload, db=db, scope=query_scope, sample_only=sample_only
        )
        .order_by(*_list_order(payload))
    ).all()
    type_terms = [term for term in filter_terms(payload.get("build_type")) if term != "all"]
    single_type = type_terms[0] if len(type_terms) == 1 else None
    columns = export_columns_for(single_type, sample_only=sample_only)
    table_rows = []
    for row in rows:
        item = present_order(row.to_dict(), sample_only=sample_only)
        item["build_type"] = BUILD_TYPE_LABELS.get(item.get("build_type"), item.get("build_type"))
        if "sample_source" in item:
            item["sample_source"] = SAMPLE_SOURCE_LABELS.get(
                item["sample_source"], item["sample_source"]
            )
        if "sample_type" in item:
            item["sample_type"] = SAMPLE_TYPE_LABELS.get(
                item["sample_type"], item["sample_type"]
            )
        if "index_mode" in item:
            item["index_mode"] = INDEX_MODE_LABELS.get(item["index_mode"], item["index_mode"])
        if "plate_nos" in item:
            item["plate_nos"] = cell_text(item["plate_nos"], "\n")
        table_rows.append(
            [cell_text(item.get(key)) for _, key in columns]
        )
    count_label = positive_cell_count_label(single_type) if single_type else "阳性细胞数"
    headers = [
        count_label if key == "positive_cell_count" else label
        for label, key in columns
    ]
    return build_list_workbook(
        sheet_title="文库构建",
        filename_prefix="文库构建",
        headers=headers,
        rows=table_rows,
    )


def _full_path(relative_path: str) -> Path:
    return Path(get_settings().repository_root) / "uploads" / relative_path.lstrip("/")


def _infer_file_kind(filename: str) -> str:
    suffix = extension_of(filename)
    if suffix in GEL_EXTENSIONS:
        return FILE_KIND_GEL
    if suffix in PRIMER_QC_EXTENSIONS:
        return FILE_KIND_PRIMER_QC
    if suffix in {".xlsx", ".xls", ".csv", ".ppt", ".pptx"}:
        return FILE_KIND_PCR_QC
    return FILE_KIND_OTHER


def _load_order(
    db: Session,
    order_id: int,
    *,
    for_update: bool = False,
    scope: TypeScope = None,
) -> MolecularLibraryOrder:
    row = (
        db.scalar(
            select(MolecularLibraryOrder)
            .where(MolecularLibraryOrder.id == int(order_id))
            .with_for_update()
        )
        if for_update
        else db.get(MolecularLibraryOrder, int(order_id))
    )
    if not row or not _in_scope(row.build_type, scope, row.sample_type):
        raise NotFoundError(MISSING_ROW)
    return row


def _link_payload(
    link: MolecularLibraryResultLink,
    record: MolecularLibraryResultFile,
    linked_order_count: int,
) -> dict[str, Any]:
    return {
        "id": link.id,
        "package_id": record.package_id,
        "result_kind": _infer_file_kind(link.original_name),
        "original_name": link.original_name,
        "is_final_qc": bool(link.is_final_qc),
        "qc_regions": link.qc_regions if isinstance(link.qc_regions, list) else [],
        "uploaded_by": link.uploaded_by,
        "sequence_status": link.sequence_status,
        "sequence_target": link.sequence_target,
        "sequence_check": sequence_check_text(
            link.sequence_status,
            link.sequence_target,
        ),
        "order_id": link.order_id,
        "created_at": link.to_dict()["created_at"],
        "mime_type": record.mime_type,
        "byte_size": record.byte_size,
        "linked_order_count": int(linked_order_count),
    }


def _sequencing_packages(
    db: Session,
    order: MolecularLibraryOrder,
) -> list[dict[str, Any]]:
    linked_package_ids = (
        select(MolecularLibraryResultFile.package_id)
        .join(
            MolecularLibraryResultLink,
            MolecularLibraryResultLink.file_id == MolecularLibraryResultFile.id,
        )
        .where(
            MolecularLibraryResultLink.order_id == order.id,
            MolecularLibraryResultFile.package_id.is_not(None),
        )
    )
    rows = db.scalars(
        select(MolecularLibraryResultPackage)
        .where(
            or_(
                MolecularLibraryResultPackage.owner_order_id == order.id,
                MolecularLibraryResultPackage.id.in_(linked_package_ids),
            )
        )
        .order_by(MolecularLibraryResultPackage.id.desc())
    ).all()
    packages = []
    for package in rows:
        records = db.scalars(
            select(MolecularLibraryResultFile)
            .where(MolecularLibraryResultFile.package_id == package.id)
            .order_by(
                MolecularLibraryResultFile.relative_path,
                MolecularLibraryResultFile.id,
            )
        ).all()
        record_ids = [record.id for record in records]
        own_links = db.scalars(
            select(MolecularLibraryResultLink).where(
                MolecularLibraryResultLink.order_id == order.id,
                MolecularLibraryResultLink.file_id.in_(record_ids),
            )
        ).all() if record_ids else []
        own_by_file = {link.file_id: link for link in own_links}
        linked_orders = set(
            db.scalars(
                select(MolecularLibraryResultLink.order_id)
                .join(
                    MolecularLibraryResultFile,
                    MolecularLibraryResultFile.id == MolecularLibraryResultLink.file_id,
                )
                .where(
                    MolecularLibraryResultFile.package_id == package.id,
                )
                .distinct()
            ).all()
        )
        if package.owner_order_id:
            linked_orders.add(package.owner_order_id)
        files = []
        for record in records:
            own = own_by_file.get(record.id)
            relative = record.relative_path or Path(record.storage_path).name
            display_name = own.original_name if own else relative.rsplit("/", 1)[-1]
            files.append(
                {
                    "file_id": record.id,
                    "link_id": own.id if own else None,
                    "original_name": display_name,
                    "relative_path": relative,
                    "byte_size": record.byte_size,
                    "mime_type": record.mime_type,
                    "result_kind": _infer_file_kind(display_name),
                    "sequence_status": own.sequence_status if own else None,
                    "sequence_target": own.sequence_target if own else None,
                    "sequence_check": (
                        sequence_check_text(own.sequence_status, own.sequence_target)
                        if own else None
                    ),
                    "for_qc": own is not None,
                }
            )
        packages.append(
            {
                "id": package.id,
                "name": package.original_name,
                "file_count": len(files),
                "qc_count": sum(
                    1
                    for item in files
                    if item["for_qc"]
                    and extension_of(item["original_name"]) in READ_EXTENSIONS
                ),
                "linked_count": sum(1 for item in files if item["for_qc"]),
                "shared": len(linked_orders) > 1,
                "linked_order_count": len(linked_orders),
                "owned": package.owner_order_id == order.id,
                "created_at": package.to_dict()["created_at"],
                "files": files,
            }
        )
    return packages


def _refresh_listed_sequences(
    db: Session,
    order: MolecularLibraryOrder,
    rows: list,
) -> bool:
    """打开质检页时按当前算法重核。核对结果没变就不改记录。"""
    primers = _configured_primers(db, order)
    changed = False
    for link, record, _count in rows:
        previous = (link.sequence_status, link.sequence_target)
        _recheck_link_sequence(link, record, order, primers)
        if (link.sequence_status, link.sequence_target) != previous:
            changed = True
    if changed:
        _advance_order_status(db, order)
    return changed


@using_closed
def list_files(
    db: Session,
    order_id: int,
    scope: TypeScope = None,
    *,
    sample_only: bool = False,
) -> dict[str, Any]:
    if sample_only:
        order = db.get(MolecularLibraryOrder, int(order_id))
        if not order or not _readable(order.build_type, scope, True, order.sample_type):
            raise NotFoundError(MISSING_ROW)
        # 质检文件不给样品权限的噬菌体 NGS，避免详情把裁掉的字段和胶图再打开。
        if order.build_type == BUILD_PHAGE_NGS:
            return {
                "order": present_order(order.to_dict(), sample_only=True),
                "phage_ngs_sample_only": True,
                "primer_sequences": {},
                "items": [],
                "packages": [],
            }
    else:
        order = _load_order(db, order_id, scope=scope)
    link_counts = (
        select(
            MolecularLibraryResultLink.file_id.label("file_id"),
            func.count().label("linked_order_count"),
        )
        .group_by(MolecularLibraryResultLink.file_id)
        .subquery()
    )
    rows = db.execute(
        select(
            MolecularLibraryResultLink,
            MolecularLibraryResultFile,
            link_counts.c.linked_order_count,
        )
        .join(
            MolecularLibraryResultFile,
            MolecularLibraryResultFile.id == MolecularLibraryResultLink.file_id,
        )
        .join(link_counts, link_counts.c.file_id == MolecularLibraryResultLink.file_id)
        .where(
            MolecularLibraryResultLink.order_id == order.id,
        )
        .order_by(
            MolecularLibraryResultLink.is_final_qc.desc(),
            MolecularLibraryResultLink.id.desc(),
        )
    ).all()
    changed = _refresh_listed_sequences(db, order, rows)
    final_names = _final_names(link for link, _record, _count in rows)
    items = [
        {
            **_link_payload(link, record, linked_order_count),
            "replaced": _replaced_by_final(link, final_names),
        }
        for link, record, linked_order_count in rows
    ]
    payload = {
        "order": present_order(order.to_dict(), sample_only=sample_only),
        "phage_ngs_sample_only": sample_only,
        "primer_sequences": _configured_primers(db, order),
        "items": items,
        "packages": _sequencing_packages(db, order),
    }
    if changed:
        db.commit()
    return payload


def _hash_bytes(content: bytes) -> str:
    return hashlib.sha256(content).hexdigest()


def _write_content(path: Path, content: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(content)


def _remove_file_if_exists(path: Path) -> bool:
    try:
        path.unlink(missing_ok=True)
        return True
    except OSError:
        return False


def _count_file_links(db: Session, file_id: int) -> int:
    return int(
        db.scalar(
            select(func.count())
            .select_from(MolecularLibraryResultLink)
            .where(MolecularLibraryResultLink.file_id == int(file_id))
        )
        or 0
    )


def _uploads_root() -> Path:
    return Path(get_settings().repository_root) / "uploads"


def _storage_path(relative: str) -> str:
    return f"/{relative.replace(chr(92), '/')}"


def _read_upload(file_obj: UploadFile, db: Session) -> tuple[str, str | None, bytes]:
    filename = upload_filename(file_obj.filename)
    content = read_limited(file_obj, MAX_FILE_BYTES, f"{filename}：文件")
    if not content:
        raise ValueError(f"{filename}：文件内容为空")
    extension = extension_of(filename)
    temp_path = _uploads_root() / "library_results" / ".tmp" / f"{secrets.token_hex(16)}{extension}"
    try:
        _write_content(temp_path, content)
        drm_service.decrypt_upload_file_if_available(db, temp_path)
        stored = temp_path.read_bytes()
    finally:
        _remove_file_if_exists(temp_path)
    if not stored:
        raise ValueError(f"{filename}：文件内容为空")
    if len(stored) > MAX_FILE_BYTES:
        raise ValueError(f"{filename}：文件不能超过 50MB")
    return filename, file_obj.content_type, stored


def _find_gel_record(db: Session, digest: str) -> MolecularLibraryResultFile | None:
    return db.scalar(
        select(MolecularLibraryResultFile).where(
            MolecularLibraryResultFile.dedupe_key == f"gel:{digest}"
        )
    )


def _place_bytes(
    relative: str,
    content: bytes,
    created_paths: list[Path],
) -> str:
    uploads_root = _uploads_root()
    target = uploads_root / relative
    if target.exists():
        path = Path(relative)
        relative = f"{path.parent.as_posix()}/{path.stem}-{secrets.token_hex(3)}{path.suffix}"
        target = uploads_root / relative
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(content)
    created_paths.append(target)
    return relative


def _place_shared_bytes(relative: str, content: bytes) -> bool:
    """按确定路径排他写入可复用文件；已存在时不覆盖。"""
    target = _uploads_root() / relative
    target.parent.mkdir(parents=True, exist_ok=True)
    try:
        with target.open("xb") as output:
            output.write(content)
        return True
    except FileExistsError:
        return False


def _get_or_create_gel_record(
    db: Session,
    entry: dict[str, Any],
    now: datetime,
    created_paths: list[Path],
) -> MolecularLibraryResultFile:
    digest = entry["digest"]
    record = _find_gel_record(db, digest)
    if record is not None:
        if not _full_path(record.storage_path).exists():
            _place_shared_bytes(record.storage_path.lstrip("/"), entry["content"])
        return record

    relative = f"{month_directory('gels', now)}/{digest}{extension_of(entry['filename'])}"
    created_path = _place_shared_bytes(relative, entry["content"])
    try:
        if db.get_bind().dialect.name == "sqlite":
            record = _new_file_record(
                db,
                relative,
                entry["content"],
                entry["mime_type"],
                digest,
                dedupe_key=f"gel:{digest}",
            )
        else:
            with db.begin_nested():
                record = _new_file_record(
                    db,
                    relative,
                    entry["content"],
                    entry["mime_type"],
                    digest,
                    dedupe_key=f"gel:{digest}",
                )
    except IntegrityError:
        record = _find_gel_record(db, digest)
        if record is None:
            raise
        if created_path and record.storage_path != _storage_path(relative):
            _remove_file_if_exists(_uploads_root() / relative)
            created_path = False
    if created_path:
        created_paths.append(_uploads_root() / relative)
    return record


def _orders_for_code(db: Session, code: str) -> list[MolecularLibraryOrder]:
    if not code:
        return []
    return list(db.scalars(
        select(MolecularLibraryOrder)
        .where(MolecularLibraryOrder.library_code == code)
        .with_for_update()
    ).all())


def _linked_same_file(
    db: Session,
    digest: str,
    order_id: int,
    filename: str,
) -> MolecularLibraryResultLink | None:
    return db.scalar(
        select(MolecularLibraryResultLink)
        .join(
            MolecularLibraryResultFile,
            MolecularLibraryResultFile.id == MolecularLibraryResultLink.file_id,
        )
        .where(
            MolecularLibraryResultFile.sha256 == digest,
            MolecularLibraryResultLink.order_id == order_id,
            MolecularLibraryResultLink.original_name == filename,
        )
    )


def _existing_link(
    db: Session,
    record: MolecularLibraryResultFile,
    order: MolecularLibraryOrder,
) -> MolecularLibraryResultLink | None:
    return db.scalar(
        select(MolecularLibraryResultLink).where(
            MolecularLibraryResultLink.file_id == record.id,
            MolecularLibraryResultLink.order_id == order.id,
        )
    )


def _attach_link(
    db: Session,
    record: MolecularLibraryResultFile,
    order: MolecularLibraryOrder,
    filename: str,
    user_name: str,
    sequence_status: str | None,
    sequence_target: str | None,
) -> MolecularLibraryResultLink:
    link = MolecularLibraryResultLink(
        file_id=record.id,
        order_id=order.id,
        original_name=filename,
        uploaded_by=(user_name or "").strip() or None,
        sequence_status=sequence_status,
        sequence_target=sequence_target,
    )
    db.add(link)
    db.flush()
    return link


def _new_file_record(
    db: Session,
    relative: str,
    content: bytes,
    mime_type: str | None,
    digest: str,
    *,
    package_id: int | None = None,
    relative_path: str | None = None,
    dedupe_key: str | None = None,
) -> MolecularLibraryResultFile:
    record = MolecularLibraryResultFile(
        package_id=package_id,
        relative_path=relative_path,
        storage_path=_storage_path(relative),
        mime_type=mime_type,
        byte_size=len(content),
        sha256=digest,
        dedupe_key=dedupe_key,
    )
    db.add(record)
    db.flush()
    return record


def _safe_inner_path(value: str) -> str:
    parts = [
        clean_path_part(part, "file")
        for part in normalize_relative_path(value, value).split("/")
    ]
    return "/".join(parts)


def _read_targets(
    filename: str,
    orders: list[MolecularLibraryOrder],
) -> tuple[list[MolecularLibraryOrder], str]:
    stem = library_code_stem(filename)
    if not stem:
        return [], "文件名里没有建库编号"
    code = longest_library_code(filename, [order.library_code for order in orders])
    if not code:
        return [], f"建库编号 {stem} 还没有对应工单"
    found = [order for order in orders if (order.library_code or "").upper() == code]
    if len(found) > 1:
        return [], f"建库编号 {code} 对应多个工单"
    return found, ""


def _orders_for_stems(
    db: Session,
    stems: set[str],
    *,
    lock: bool,
) -> list[MolecularLibraryOrder]:
    if not stems:
        return []
    query = select(MolecularLibraryOrder).where(or_(*(
        MolecularLibraryOrder.library_code.like(f"{stem}%")
        for stem in sorted(stems)
    )))
    if lock:
        query = query.with_for_update()
    return list(db.scalars(query).all())


def _resolve_upload_targets(
    role: str,
    filename: str,
    lookup,
) -> tuple[list[MolecularLibraryOrder], str]:
    if role != ROLE_GEL:
        return [], ""
    codes = [code for code in library_codes_in_name(filename) if code]
    if not codes:
        return [], "图片文件名里没有建库编号"
    targets: list[MolecularLibraryOrder] = []
    seen: set[int] = set()
    for code in codes:
        found = lookup(code)
        if len(found) > 1:
            return [], f"建库编号 {code} 对应多个工单"
        if len(found) == 1 and found[0].id not in seen:
            seen.add(found[0].id)
            targets.append(found[0])
    if targets:
        return targets, ""
    return [], f"建库编号 {codes[0]} 还没有对应工单"


def _upload_targets(
    db: Session,
    role: str,
    filename: str,
) -> tuple[list[MolecularLibraryOrder], str]:
    if role == ROLE_READ:
        stem = library_code_stem(filename)
        if not stem:
            return [], "文件名里没有建库编号"
        return _read_targets(filename, _orders_for_stems(db, {stem}, lock=True))
    return _resolve_upload_targets(
        role,
        filename,
        lambda code: _orders_for_code(db, code),
    )


def _scope_targets(
    targets: list[MolecularLibraryOrder],
    reason: str,
    scope: TypeScope,
) -> tuple[list[MolecularLibraryOrder], str]:
    """批量入口先按全部工单匹配再收窄：先收窄会把范围外工单的文件误判成别的编号或无主文件。"""
    viewable = [target for target in targets if _in_scope(target.build_type, scope, target.sample_type)]
    allowed = [target for target in viewable if _closed_edit_ok(target.build_type, target.sample_type)]
    if targets and not viewable:
        codes = "、".join(dict.fromkeys(str(target.library_code or "").strip().upper() for target in targets))
        return [], f"建库编号 {codes} 不在你可查看的建库类型内"
    if viewable and not allowed:
        codes = "、".join(dict.fromkeys(str(target.library_code or "").strip().upper() for target in viewable))
        return [], f"建库编号 {codes} 只能查看，不能改"
    return allowed, reason


def _issue_rows(reasons: list[str]) -> list[dict[str, Any]]:
    counts: dict[str, int] = {}
    for reason in reasons:
        if reason:
            counts[reason] = counts.get(reason, 0) + 1
    return [{"reason": reason, "count": count} for reason, count in counts.items()]


def _merge_preflight_summary(
    actual: list[dict[str, Any]],
    preliminary: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    by_key = {
        item.get("group_id") or item["name"]: item
        for item in actual
    }
    for preview in preliminary:
        current = by_key.get(preview.get("group_id") or preview["name"])
        if current is None:
            if preview["outcome"] == "skipped":
                actual.append(preview)
            continue
        for key in (
            "group_id",
            "kind",
            "source_path",
            "file_count",
            "accepted_count",
            "matched_count",
            "matched_codes",
            "matched_files",
        ):
            if key in preview:
                current[key] = preview[key]
        issue_counts = {
            issue["reason"]: int(issue["count"])
            for issue in current.get("issues", [])
        }
        for issue in preview.get("issues", []):
            reason = issue["reason"]
            issue_counts[reason] = max(
                issue_counts.get(reason, 0),
                int(issue["count"]),
            )
        current["issues"] = [
            {"reason": reason, "count": count}
            for reason, count in issue_counts.items()
        ]
    return actual


def _preflight_order_map(
    db: Session,
    codes: set[str],
) -> dict[str, list[MolecularLibraryOrder]]:
    if not codes:
        return {}
    rows = db.scalars(
        select(MolecularLibraryOrder).where(
            MolecularLibraryOrder.library_code.in_(sorted(codes))
        )
    ).all()
    result: dict[str, list[MolecularLibraryOrder]] = {}
    for row in rows:
        code = str(row.library_code or "").strip().upper()
        result.setdefault(code, []).append(row)
    return result


def _preflight_targets(
    role: str,
    filename: str,
    orders_by_code: dict[str, list[MolecularLibraryOrder]],
    read_orders: list[MolecularLibraryOrder],
    scope: TypeScope,
) -> tuple[list[MolecularLibraryOrder], str]:
    if role == ROLE_READ:
        return _scope_targets(*_read_targets(filename, read_orders), scope)
    return _scope_targets(
        *_resolve_upload_targets(role, filename, lambda code: orders_by_code.get(code, [])),
        scope,
    )


@using_closed
def preflight_upload(
    db: Session,
    relative_paths: list[str],
    scope: TypeScope = None,
) -> dict[str, Any]:
    """只检查批量入口的路径、文件名和工单匹配，不读取文件内容。"""
    if not relative_paths:
        raise ValueError("请选择文件")
    if len(relative_paths) > MAX_UPLOAD_FILES:
        raise ValueError(f"一次最多上传 {MAX_UPLOAD_FILES} 个文件")
    plan = plan_upload_paths(relative_paths)
    roles: dict[int, str] = {}
    names = {
        index: Path(path).name
        for index, path in enumerate(plan.paths)
    }
    codes: set[str] = set()
    stems: set[str] = set()

    for group in plan.packages:
        for index, inner_path in group.entries:
            role = package_file_role(inner_path)
            roles[index] = role
            if role == ROLE_READ:
                stem = library_code_stem(names[index])
                if stem:
                    stems.add(stem)
    for index in plan.loose_indexes:
        role = loose_file_role(plan.paths[index], current_order=False)
        roles[index] = role
        if role == ROLE_GEL:
            codes.update(code for code in library_codes_in_name(names[index]) if code)
        elif role == ROLE_READ:
            stem = library_code_stem(names[index])
            if stem:
                stems.add(stem)

    orders_by_code = _preflight_order_map(db, codes)
    read_orders = _orders_for_stems(db, stems, lock=False)
    accepted: set[int] = set()
    summary: list[dict[str, Any]] = []

    for group in plan.packages:
        prepared: list[int] = []
        reasons: list[str] = []
        matched_count = 0
        matched_codes: set[str] = set()
        matched_files: dict[str, int] = {}
        has_target = False
        for index, _inner_path in group.entries:
            role = roles[index]
            prepared.append(index)
            if role != ROLE_READ:
                continue
            targets, reason = _preflight_targets(role, names[index], orders_by_code, read_orders, scope)
            if targets:
                has_target = True
                matched_count += 1
                hit_codes = {
                    str(target.library_code or "").strip().upper()
                    for target in targets
                    if target.library_code
                }
                matched_codes.update(hit_codes)
                for code in hit_codes:
                    matched_files[code] = matched_files.get(code, 0) + 1
            elif reason:
                reasons.append(reason)
        if has_target:
            accepted.update(prepared)
        summary.append({
            "group_id": f"package:{group.root.casefold()}",
            "kind": "package",
            "source_path": group.root,
            "name": package_name(group.root),
            "outcome": "ready" if has_target else "skipped",
            "file_count": len(prepared),
            "accepted_count": len(prepared) if has_target else 0,
            "matched_count": matched_count,
            "matched_codes": sorted(matched_codes),
            "matched_files": [
                {"code": code, "count": matched_files[code]}
                for code in sorted(matched_files)
            ],
            "issues": _issue_rows(
                reasons or ([] if has_target else ["测序包里没有文件能唯一匹配工单"])
            ),
        })

    loose_reasons: list[str] = []
    loose_accepted = 0
    loose_matched_codes: set[str] = set()
    loose_matched_files: dict[str, int] = {}
    for index in plan.loose_indexes:
        role = roles[index]
        targets, reason = _preflight_targets(role, names[index], orders_by_code, read_orders, scope)
        if targets:
            accepted.add(index)
            loose_accepted += 1
            hit_codes = {
                str(target.library_code or "").strip().upper()
                for target in targets
                if target.library_code
            }
            loose_matched_codes.update(hit_codes)
            for code in hit_codes:
                loose_matched_files[code] = loose_matched_files.get(code, 0) + 1
        else:
            loose_reasons.append(reason or "无法按建库编号归入工单")
    if plan.loose_indexes:
        summary.append({
            "group_id": "loose",
            "kind": "loose",
            "name": "零散文件",
            "outcome": "ready" if loose_accepted else "skipped",
            "file_count": len(plan.loose_indexes),
            "accepted_count": loose_accepted,
            "matched_count": loose_accepted,
            "matched_codes": sorted(loose_matched_codes),
            "matched_files": [
                {"code": code, "count": loose_matched_files[code]}
                for code in sorted(loose_matched_files)
            ],
            "issues": _issue_rows(loose_reasons),
        })
    return {
        "accepted_indexes": sorted(accepted),
        "summary": summary,
    }


def _package_file_rows(
    db: Session,
    package_id: int,
) -> list[MolecularLibraryResultFile]:
    return list(db.scalars(
        select(MolecularLibraryResultFile)
        .where(MolecularLibraryResultFile.package_id == package_id)
        .order_by(MolecularLibraryResultFile.id)
    ).all())


def _ci_eq(db: Session, col, val):
    return (col.collate("NOCASE") if db.bind is not None and db.bind.dialect.name == "sqlite" else col) == val


def _same_named_packages(
    db: Session,
    name: str,
) -> list[MolecularLibraryResultPackage]:
    rows = db.scalars(
        select(MolecularLibraryResultPackage)
        .where(_ci_eq(db, MolecularLibraryResultPackage.original_name, name))
        .order_by(MolecularLibraryResultPackage.id.desc())
        .with_for_update()
    ).all()
    return list(rows)


def _extendable_package(
    db: Session,
    name: str,
    prepared: list[dict[str, Any]],
    scope: TypeScope,
) -> MolecularLibraryResultPackage | None:
    """同名包里的文件这次都原样还在（路径和内容都相同），才往里追加。"""
    incoming = {(entry["inner_path"].casefold(), entry["digest"]) for entry in prepared}
    best = None
    best_count = 0
    for candidate in _same_named_packages(db, name):
        if not _package_within_scope(db, candidate.id, scope):
            continue
        stored = {
            (str(record.relative_path or "").casefold(), record.sha256)
            for record in _package_file_rows(db, candidate.id)
        }
        if stored and stored <= incoming and len(stored) > best_count:
            best = candidate
            best_count = len(stored)
    return best


def _store_package(
    db: Session,
    *,
    root: str,
    entries: list[dict[str, Any]],
    current_order: MolecularLibraryOrder | None,
    user_name: str,
    created_paths: list[Path],
    now: datetime,
    scope: TypeScope,
) -> tuple[list[MolecularLibraryResultLink], dict[str, Any]]:
    name = package_name(root)
    prepared = []
    reasons: list[str] = []
    matched: list[tuple[dict[str, Any], MolecularLibraryOrder]] = []
    matched_keys: set[tuple[str, int]] = set()
    matched_order_ids: set[int] = set()
    for entry in entries:
        inner_path = entry["inner_path"]
        role = package_file_role(inner_path)
        entry["role"] = role
        prepared.append(entry)
        if current_order is not None:
            # 质检页将整包归入当前工单，但只关联编号属于当前工单的测序文件。
            if role != ROLE_READ:
                continue
            targets, _reason = _upload_targets(db, role, entry["filename"])
            if not any(target.id == current_order.id for target in targets):
                continue
            key = (entry["inner_path"], int(current_order.id))
            if key not in matched_keys:
                matched_keys.add(key)
                matched.append((entry, current_order))
            matched_order_ids.add(int(current_order.id))
            continue
        targets, reason = _scope_targets(*_upload_targets(db, role, entry["filename"]), scope)
        if role == ROLE_READ and not targets and reason:
            reasons.append(reason)
        for target in targets:
            key = (entry["inner_path"], int(target.id))
            if key not in matched_keys:
                matched_keys.add(key)
                matched.append((entry, target))
            matched_order_ids.add(int(target.id))

    if not prepared:
        return [], {
            "group_id": f"package:{root.casefold()}",
            "kind": "package",
            "source_path": root,
            "name": name,
            "outcome": "skipped",
            "linked": 0,
            "newly_linked": 0,
            "issues": _issue_rows(reasons or ["文件夹里没有可保存的文件"]),
        }
    normalized_paths = [entry["inner_path"].casefold() for entry in prepared]
    if len(normalized_paths) != len(set(normalized_paths)):
        raise ValueError(f"测序包 {name} 中存在重复相对路径")
    if current_order is None and not matched_order_ids:
        return [], {
            "group_id": f"package:{root.casefold()}",
            "kind": "package",
            "source_path": root,
            "name": name,
            "outcome": "skipped",
            "linked": 0,
            "newly_linked": 0,
            "issues": _issue_rows(reasons or ["测序包里没有文件能唯一匹配工单"]),
        }

    signature = package_signature(
        name,
        [
            (entry["inner_path"], entry["digest"], len(entry["content"]))
            for entry in prepared
        ],
    )
    package = db.scalar(
        select(MolecularLibraryResultPackage)
        .where(MolecularLibraryResultPackage.signature == signature)
        .with_for_update()
    )
    if package is None:
        package = _extendable_package(db, name, prepared, scope)
    created = False
    if package is None:
        folder = f"{clean_path_part(name, 'package')}--{signature[:8]}"
        storage_prefix = f"{month_directory('sequencing', now)}/{folder}"
        candidate = MolecularLibraryResultPackage(
            original_name=name,
            signature=signature,
            storage_prefix=_storage_path(storage_prefix),
            uploaded_by=(user_name or "").strip() or None,
        )
        try:
            if db.get_bind().dialect.name == "sqlite":
                db.add(candidate)
                db.flush()
            else:
                with db.begin_nested():
                    db.add(candidate)
                    db.flush()
            package = candidate
            created = True
        except IntegrityError:
            package = db.scalar(
                select(MolecularLibraryResultPackage)
                .where(MolecularLibraryResultPackage.signature == signature)
                .with_for_update()
            )
            if package is None:
                raise
    if (
        current_order is not None
        and not matched
        and package.owner_order_id not in {None, current_order.id}
    ):
        return [], {
            "group_id": f"package:{root.casefold()}",
            "kind": "package",
            "source_path": root,
            "name": name,
            "outcome": "skipped",
            "linked": 0,
            "newly_linked": 0,
            "issues": _issue_rows(["相同文件夹已挂在其他工单"]),
        }

    storage_prefix = package.storage_prefix.lstrip("/")
    stored = {} if created else {
        str(record.relative_path or "").casefold(): record
        for record in _package_file_rows(db, package.id)
    }
    added = False
    for entry in prepared:
        path_key = entry["inner_path"].casefold()
        record = stored.get(path_key)
        if record is not None:
            if not _full_path(record.storage_path).exists():
                _place_shared_bytes(record.storage_path.lstrip("/"), entry["content"])
            continue
        relative = _place_bytes(
            f"{storage_prefix}/{_safe_inner_path(entry['inner_path'])}",
            entry["content"],
            created_paths,
        )
        stored[path_key] = _new_file_record(
            db,
            relative,
            entry["content"],
            entry["mime_type"],
            entry["digest"],
            package_id=package.id,
            relative_path=entry["inner_path"],
        )
        added = True

    links: list[MolecularLibraryResultLink] = []
    new_link_count = 0
    for entry, target in matched:
        record = stored[entry["inner_path"].casefold()]
        link = _existing_link(db, record, target)
        if link is None:
            status, sequence_target = (
                sequence_check(
                    entry["filename"],
                    entry["content"],
                    _configured_primers(db, target),
                )
                if entry["role"] == ROLE_READ else (None, None)
            )
            link = _attach_link(
                db,
                record,
                target,
                entry["filename"],
                user_name,
                status,
                sequence_target,
            )
            new_link_count += 1
        links.append(link)

    owner_added = False
    if current_order is not None:
        owner_added = package.owner_order_id is None
        if owner_added:
            package.owner_order_id = current_order.id
        if created:
            outcome = "stored" if matched else "pinned"
        elif new_link_count or added:
            outcome = "reused"
        elif owner_added:
            outcome = "pinned"
        else:
            outcome = "already"
    else:
        outcome = "stored" if created else ("reused" if new_link_count or added else "already")

    return links, {
        "group_id": f"package:{root.casefold()}",
        "kind": "package",
        "source_path": root,
        "id": package.id,
        "name": name,
        "outcome": outcome,
        "linked": len(matched),
        "newly_linked": new_link_count,
        "issues": _issue_rows(reasons),
    }


def _restrict_qc_page_loose_targets(
    targets: list[MolecularLibraryOrder],
    current_order: MolecularLibraryOrder,
) -> tuple[list[MolecularLibraryOrder], str]:
    """质检页零散文件只挂当前工单。明确属于其他工单的不保存。"""
    own = [item for item in targets if item.id == current_order.id]
    if own:
        return own, ""
    others = [item for item in targets if item.id != current_order.id]
    if not others:
        return [current_order], ""
    codes: list[str] = []
    for item in others:
        code = str(item.library_code or "").strip().upper()
        if code and code not in codes:
            codes.append(code)
    label = "、".join(codes) if codes else "其他工单"
    return [], f"建库编号 {label} 属于其他工单"


def _store_loose(
    db: Session,
    *,
    entry: dict[str, Any],
    current_order: MolecularLibraryOrder | None,
    user_name: str,
    created_paths: list[Path],
    now: datetime,
    scope: TypeScope,
) -> tuple[list[MolecularLibraryResultLink], str, int]:
    role = loose_file_role(entry["path"], current_order=current_order is not None)
    filename = entry["filename"]
    targets, reason = _upload_targets(db, role, filename)
    if current_order is not None:
        targets, reason = _restrict_qc_page_loose_targets(targets, current_order)
    else:
        targets, reason = _scope_targets(targets, reason, scope)
    if not targets:
        return [], reason or "无法按建库编号归入工单", 0

    if role == ROLE_GEL:
        record = _get_or_create_gel_record(db, entry, now, created_paths)
        links = []
        new_count = 0
        for target in targets:
            link = _existing_link(db, record, target)
            if link is None:
                link = _attach_link(db, record, target, filename, user_name, None, None)
                new_count += 1
            links.append(link)
        return links, "", new_count

    links = []
    new_count = 0
    for target in targets:
        existing = _linked_same_file(
            db,
            entry["digest"],
            target.id,
            filename,
        )
        if existing is not None:
            links.append(existing)
            continue
        can_check = (
            role == ROLE_READ
            and bool(library_code_stem(filename))
            and read_direction(filename) in {"F", "R"}
        )
        status, sequence_target = (
            sequence_check(filename, entry["content"], _configured_primers(db, target))
            if can_check else (None, None)
        )
        new_count += 1
        relative = _place_bytes(
            f"{other_directory(target, now)}/{clean_path_part(filename, 'file')}",
            entry["content"],
            created_paths,
        )
        record = _new_file_record(
            db,
            relative,
            entry["content"],
            entry["mime_type"],
            entry["digest"],
        )
        links.append(
            _attach_link(
                db,
                record,
                target,
                filename,
                user_name,
                status,
                sequence_target,
            )
        )
    return links, "", new_count


@using_closed
def upload_batch(
    db: Session,
    files: list[UploadFile],
    relative_paths: list[str],
    user_name: str = "unknown",
    order_id: int | None = None,
    scope: TypeScope = None,
) -> dict[str, Any]:
    if not files:
        raise ValueError("请选择文件")
    if len(files) > MAX_UPLOAD_FILES:
        raise ValueError(f"一次最多上传 {MAX_UPLOAD_FILES} 个文件")
    raw_paths = [
        relative_paths[index] if index < len(relative_paths) else (file_obj.filename or "file")
        for index, file_obj in enumerate(files)
    ]
    preliminary_summary: list[dict[str, Any]] = []
    if order_id is None:
        preflight = preflight_upload(db, raw_paths, scope)
        accepted_indexes = preflight["accepted_indexes"]
        preliminary_summary = preflight["summary"]
        if not accepted_indexes:
            return {"items": [], "summary": preliminary_summary}
        files = [files[index] for index in accepted_indexes]
        raw_paths = [raw_paths[index] for index in accepted_indexes]

    prepared: list[dict[str, Any]] = []
    total_bytes = 0
    for index, file_obj in enumerate(files):
        filename, mime_type, content = _read_upload(file_obj, db)
        total_bytes += len(content)
        if total_bytes > MAX_BATCH_BYTES:
            raise ValueError("一次上传的文件总大小不能超过 500MB")
        raw_path = raw_paths[index] if index < len(raw_paths) else filename
        prepared.append({
            "filename": filename,
            "path": normalize_relative_path(raw_path, filename),
            "mime_type": mime_type,
            "content": content,
            "digest": _hash_bytes(content),
        })

    current_order = _load_order(db, order_id, for_update=True, scope=scope) if order_id else None
    if current_order is not None:
        _require_editable(current_order.build_type, scope, current_order.sample_type)
    paths = [entry["path"] for entry in prepared]
    path_plan = plan_upload_paths(paths)
    grouped = {
        group.root: [
            {**prepared[index], "inner_path": inner_path}
            for index, inner_path in group.entries
        ]
        for group in path_plan.packages
    }
    loose = [prepared[index] for index in path_plan.loose_indexes]

    created_paths: list[Path] = []
    links: list[MolecularLibraryResultLink] = []
    summary: list[dict[str, Any]] = []
    summary_order_ids: list[set[int]] = []
    now = now_local()
    try:
        for root, entries in grouped.items():
            stored_links, result = _store_package(
                db,
                root=root,
                entries=entries,
                current_order=current_order,
                user_name=user_name,
                created_paths=created_paths,
                now=now,
                scope=scope,
            )
            links.extend(stored_links)
            summary.append(result)
            summary_order_ids.append({int(link.order_id) for link in stored_links})
        loose_reasons: list[str] = []
        loose_links = []
        loose_new_count = 0
        for entry in loose:
            stored_links, reason, new_count = _store_loose(
                db,
                entry=entry,
                current_order=current_order,
                user_name=user_name,
                created_paths=created_paths,
                now=now,
                scope=scope,
            )
            loose_links.extend(stored_links)
            loose_new_count += new_count
            if reason:
                loose_reasons.append(reason)
        links.extend(loose_links)
        if loose or loose_reasons:
            summary.append({
                "group_id": "loose",
                "kind": "loose",
                "name": "零散文件",
                "outcome": (
                    "stored"
                    if loose_new_count
                    else "already"
                    if loose_links
                    else "skipped"
                ),
                "linked": len(loose_links),
                "newly_linked": loose_new_count,
                "issues": _issue_rows(loose_reasons),
            })
            summary_order_ids.append({int(link.order_id) for link in loose_links})
        _advance_linked_orders(db, links)
        for item, order_ids in zip(summary, summary_order_ids, strict=True):
            item["orders"] = _qc_order_rows(db, order_ids)
        db.commit()
    except Exception:
        db.rollback()
        for path in created_paths:
            try:
                relative = path.relative_to(_uploads_root()).as_posix()
                referenced = db.scalar(
                    select(MolecularLibraryResultFile.id).where(
                        MolecularLibraryResultFile.storage_path == _storage_path(relative)
                    )
                )
            except Exception:
                db.rollback()
                referenced = None
            if referenced is None:
                _remove_file_if_exists(path)
        raise
    items = []
    for link in links:
        db.refresh(link)
        record = db.get(MolecularLibraryResultFile, link.file_id)
        items.append(_link_payload(
            link,
            record,
            _count_file_links(db, record.id),
        ))
    return {
        "items": items,
        "summary": _merge_preflight_summary(summary, preliminary_summary),
    }


def _normalize_qc_region(value: Any) -> dict[str, float | str]:
    if not isinstance(value, dict):
        raise ValueError("质检区域格式不正确")
    try:
        region = {
            key: round(float(value[key]), 6)
            for key in ("x", "y", "width", "height")
        }
    except (KeyError, TypeError, ValueError) as exc:
        raise ValueError("质检区域格式不正确") from exc
    if not all(math.isfinite(number) for number in region.values()):
        raise ValueError("质检区域格式不正确")
    if (
        region["x"] < 0
        or region["y"] < 0
        or region["width"] <= 0
        or region["height"] <= 0
        or region["x"] + region["width"] > 1.000001
        or region["y"] + region["height"] > 1.000001
    ):
        raise ValueError("质检区域必须位于图片范围内")
    label = str(value.get("label") or "").strip()
    if len(label) > 24:
        raise ValueError("质检区域名称不能超过 24 个字符")
    if label:
        region["label"] = label
    return region


def _normalize_qc_regions(value: Any) -> list[dict[str, float | str]] | None:
    if value in (None, ""):
        return None
    values = [value] if isinstance(value, dict) else value
    if not isinstance(values, list):
        raise ValueError("质检区域格式不正确")
    if len(values) > 20:
        raise ValueError("单个文件最多框选 20 个质检区域")
    regions = [_normalize_qc_region(item) for item in values]
    return regions or None


def _normalize_result_filename(value: Any, current_name: str) -> str:
    name = str(value or "").strip()
    if not name or Path(name).name != name or len(name) > 255:
        raise ValueError("文件名不正确")
    current_suffix = Path(current_name or "").suffix
    next_suffix = Path(name).suffix
    if current_suffix and not next_suffix:
        name = f"{name}{current_suffix}"
    elif next_suffix.lower() != current_suffix.lower():
        raise ValueError("改名时不能修改文件扩展名")
    return name


def _recheck_link_sequence(
    link: MolecularLibraryResultLink,
    record: MolecularLibraryResultFile,
    order: MolecularLibraryOrder,
    primers: dict[str, str],
) -> None:
    if extension_of(link.original_name) not in READ_EXTENSIONS:
        link.sequence_status = None
        link.sequence_target = None
        return
    path = _full_path(record.storage_path)
    if not path.exists():
        return
    status, target = sequence_check(link.original_name, path.read_bytes(), primers)
    link.sequence_status = status
    link.sequence_target = target


def _recheck_order_sequences(
    db: Session,
    order: MolecularLibraryOrder,
) -> None:
    rows = db.execute(
        select(MolecularLibraryResultLink, MolecularLibraryResultFile)
        .join(
            MolecularLibraryResultFile,
            MolecularLibraryResultFile.id == MolecularLibraryResultLink.file_id,
        )
        .where(
            MolecularLibraryResultLink.order_id == order.id,
        )
    ).all()
    primers = _configured_primers(db, order)
    for link, record in rows:
        _recheck_link_sequence(link, record, order, primers)


@using_closed
def update_file_link(
    db: Session,
    link_id: int,
    order_id: int,
    data: dict[str, Any],
    scope: TypeScope = None,
) -> dict[str, Any]:
    order = _load_order(db, order_id, scope=scope)
    _require_editable(order.build_type, scope, order.sample_type)
    link = db.get(MolecularLibraryResultLink, int(link_id))
    if not link or link.order_id != order.id:
        raise NotFoundError(MISSING_FILE)
    if "qc_regions" in data:
        link.qc_regions = _normalize_qc_regions(data.get("qc_regions"))
    if "original_name" in data:
        link.original_name = _normalize_result_filename(
            data.get("original_name"),
            link.original_name,
        )
        record = db.get(MolecularLibraryResultFile, link.file_id)
        if record:
            _recheck_link_sequence(link, record, order, _configured_primers(db, order))
    if "is_final_qc" in data:
        link.is_final_qc = bool(data.get("is_final_qc"))
        if link.is_final_qc:
            others = db.scalars(
                select(MolecularLibraryResultLink).where(
                    MolecularLibraryResultLink.order_id == order.id,
                    MolecularLibraryResultLink.id != link.id,
                    MolecularLibraryResultLink.is_final_qc.is_(True),
                )
            ).all()
            for other in others:
                if other.original_name.casefold() == link.original_name.casefold():
                    other.is_final_qc = False
    if "original_name" in data or "is_final_qc" in data:
        db.flush()
        _advance_order_status(db, order)
    db.commit()
    db.refresh(link)
    record = db.get(MolecularLibraryResultFile, link.file_id)
    if not record:
        raise NotFoundError(MISSING_FILE)
    return _link_payload(
        link,
        record,
        _count_file_links(db, record.id),
    )


def _finish_file_delete(
    db: Session,
    orders: list[MolecularLibraryOrder | None],
    path: Path | None,
) -> bool:
    for order in orders:
        if order is not None:
            _advance_order_status(db, order)
    db.commit()
    return path is not None and _remove_file_if_exists(path)


@using_closed
def delete_file(
    db: Session,
    link_id: int,
    order_id: int | None = None,
    scope: TypeScope = None,
) -> dict[str, Any]:
    link = _scoped_link(db, link_id, scope)
    if order_id and link.order_id != int(order_id):
        raise NotFoundError(MISSING_FILE)
    linked_order = db.get(MolecularLibraryOrder, link.order_id)
    if linked_order is None:
        raise NotFoundError(MISSING_FILE)
    _require_editable(linked_order.build_type, scope, linked_order.sample_type)
    record = db.get(MolecularLibraryResultFile, link.file_id)
    in_package = bool(record and record.package_id)
    affected_order = db.get(MolecularLibraryOrder, link.order_id)
    full_path: Path | None = None
    db.delete(link)
    db.flush()
    if record and not in_package and not _count_file_links(db, link.file_id):
        full_path = _full_path(record.storage_path)
        db.delete(record)
    return {
        "id": int(link_id),
        "file_deleted": _finish_file_delete(db, [affected_order], full_path),
    }


@using_closed
def delete_stored_file(db: Session, order_id: int, file_id: int, scope: TypeScope = None) -> dict[str, Any]:
    """文件夹预览里删除：取消所有工单关联，并删除磁盘文件。"""
    order = _load_order(db, order_id, scope=scope)
    _require_editable(order.build_type, scope, order.sample_type)
    record = db.get(MolecularLibraryResultFile, int(file_id))
    if not record or not record.package_id:
        raise NotFoundError(MISSING_FILE)
    package = db.get(MolecularLibraryResultPackage, record.package_id)
    if not package:
        raise NotFoundError(MISSING_FILE)
    visible = package.owner_order_id == order.id or db.scalar(
        select(MolecularLibraryResultLink.id)
        .join(
            MolecularLibraryResultFile,
            MolecularLibraryResultFile.id == MolecularLibraryResultLink.file_id,
        )
        .where(
            MolecularLibraryResultFile.package_id == package.id,
            MolecularLibraryResultLink.order_id == order.id,
        )
        .limit(1)
    )
    if not visible:
        raise NotFoundError(MISSING_FILE)
    if not _package_within_scope(db, package.id, scope):
        raise ForbiddenError("该测序包还关联了你可查看范围外的工单，不能删除其中的文件")
    links = list(db.scalars(
        select(MolecularLibraryResultLink).where(
            MolecularLibraryResultLink.file_id == record.id
        )
    ).all())
    affected_ids = {int(link.order_id) for link in links}
    for link in links:
        db.delete(link)
    full_path = _full_path(record.storage_path)
    db.delete(record)
    db.flush()
    affected = [db.get(MolecularLibraryOrder, affected_id) for affected_id in affected_ids]
    return {
        "id": int(file_id),
        "file_deleted": _finish_file_delete(db, affected, full_path),
    }


@using_closed
def delete_package(db: Session, order_id: int, package_id: int, scope: TypeScope = None) -> dict[str, Any]:
    order = _load_order(db, order_id, scope=scope)
    _require_editable(order.build_type, scope, order.sample_type)
    package = db.get(MolecularLibraryResultPackage, int(package_id))
    if not package:
        raise NotFoundError(MISSING_FILE)
    records = list(db.scalars(
        select(MolecularLibraryResultFile).where(
            MolecularLibraryResultFile.package_id == package.id
        )
    ).all())
    record_ids = [record.id for record in records]
    own_links = list(db.scalars(
        select(MolecularLibraryResultLink).where(
            MolecularLibraryResultLink.order_id == order.id,
            MolecularLibraryResultLink.file_id.in_(record_ids),
        )
    ).all()) if record_ids else []
    owns_package = package.owner_order_id == order.id or bool(own_links)
    if not owns_package:
        raise NotFoundError(MISSING_FILE)
    for link in own_links:
        db.delete(link)
    if package.owner_order_id == order.id:
        package.owner_order_id = None
    db.flush()
    remaining_links = int(
        db.scalar(
            select(func.count())
            .select_from(MolecularLibraryResultLink)
            .join(
                MolecularLibraryResultFile,
                MolecularLibraryResultFile.id == MolecularLibraryResultLink.file_id,
            )
            .where(MolecularLibraryResultFile.package_id == package.id)
        )
        or 0
    )
    package_deleted = not remaining_links and package.owner_order_id is None
    storage_dir = _full_path(package.storage_prefix)
    if package_deleted:
        for record in records:
            db.delete(record)
        db.delete(package)
    _advance_order_status(db, order)
    db.commit()
    if package_deleted:
        shutil.rmtree(storage_dir, ignore_errors=True)
    return {
        "id": int(package_id),
        "package_deleted": package_deleted,
        "unlinked": len(own_links),
    }


def _package_build_types(db: Session, package_id: int) -> set[str | None]:
    """和 _sequencing_packages 同一口径：能看到这个包的工单 = 包的归属工单 + 包内文件关联的工单。"""
    owner = select(MolecularLibraryResultPackage.owner_order_id).where(MolecularLibraryResultPackage.id == package_id)
    linked = (
        select(MolecularLibraryResultLink.order_id)
        .join(MolecularLibraryResultFile, MolecularLibraryResultFile.id == MolecularLibraryResultLink.file_id)
        .where(MolecularLibraryResultFile.package_id == package_id)
    )
    return set(db.scalars(
        select(MolecularLibraryOrder.build_type)
        .where(or_(MolecularLibraryOrder.id.in_(owner), MolecularLibraryOrder.id.in_(linked)))
        .distinct()
    ).all())


def _package_orders(db: Session, package_id: int) -> list[MolecularLibraryOrder]:
    owner = select(MolecularLibraryResultPackage.owner_order_id).where(MolecularLibraryResultPackage.id == package_id)
    linked = (
        select(MolecularLibraryResultLink.order_id)
        .join(MolecularLibraryResultFile, MolecularLibraryResultFile.id == MolecularLibraryResultLink.file_id)
        .where(MolecularLibraryResultFile.package_id == package_id)
    )
    return list(db.scalars(
        select(MolecularLibraryOrder).where(or_(
            MolecularLibraryOrder.id.in_(owner),
            MolecularLibraryOrder.id.in_(linked),
        ))
    ).all())


def _package_visible(db: Session, package_id: int, scope: TypeScope) -> bool:
    if _closed_is_unbound():
        return scope is None or any(_type_in_scope(build_type, scope) for build_type in _package_build_types(db, package_id))
    orders = _package_orders(db, package_id)
    if not orders:
        return scope is None
    return any(_in_scope(order.build_type, scope, order.sample_type) for order in orders)


def _package_within_scope(db: Session, package_id: int, scope: TypeScope) -> bool:
    """测序包是多张工单共看的文件夹，改动包内容（追加、删除文件）要求这些工单都在范围内。"""
    if _closed_is_unbound():
        return scope is None or bool(scope) and all(
            _type_in_scope(build_type, scope) for build_type in _package_build_types(db, package_id)
        )
    orders = _package_orders(db, package_id)
    if scope is not None and not scope:
        return False
    return all(
        _in_scope(order.build_type, scope, order.sample_type)
        and _closed_edit_ok(order.build_type, order.sample_type)
        for order in orders
    )


@using_closed
def get_stored_file(db: Session, file_id: int, scope: TypeScope = None) -> tuple[str, Path]:
    record = db.get(MolecularLibraryResultFile, int(file_id))
    if not record or record.package_id is None or not _package_visible(db, record.package_id, scope):
        raise NotFoundError(MISSING_FILE)
    full_path = _full_path(record.storage_path)
    if not full_path.exists():
        raise NotFoundError("磁盘上找不到文件")
    name = (record.relative_path or Path(record.storage_path).name).rsplit("/", 1)[-1]
    return name, full_path


def _scoped_link(db: Session, link_id: int, scope: TypeScope) -> MolecularLibraryResultLink:
    link = db.get(MolecularLibraryResultLink, int(link_id))
    order = db.get(MolecularLibraryOrder, link.order_id) if link else None
    if not order or not _in_scope(order.build_type, scope, order.sample_type):
        raise NotFoundError(MISSING_FILE)
    return link


@using_closed
def get_download_record(
    db: Session,
    link_id: int,
    scope: TypeScope = None,
) -> tuple[MolecularLibraryResultLink, Path]:
    link = _scoped_link(db, link_id, scope)
    record = db.get(MolecularLibraryResultFile, link.file_id)
    if not record:
        raise NotFoundError(MISSING_FILE)
    full_path = _full_path(record.storage_path)
    if not full_path.exists():
        raise NotFoundError("磁盘上找不到文件")
    return link, full_path


def create_thumbnail(
    file_path: Path,
    width: int,
    height: int,
) -> tuple[BytesIO, str] | None:
    if file_path.suffix.lower() not in GEL_EXTENSIONS:
        return None
    try:
        with Image.open(file_path) as image:
            image.thumbnail((width, height), Image.Resampling.LANCZOS)
            output = BytesIO()
            image_format = image.format or "JPEG"
            image.save(output, format=image_format, quality=85)
    except (OSError, ValueError):
        return None
    output.seek(0)
    return output, f"image/{image_format.lower()}"


def read_trace_preview(file_path: Path) -> dict[str, Any]:
    try:
        from Bio import SeqIO

        with file_path.open("rb") as handle:
            record = SeqIO.read(handle, "abi")
        raw = record.annotations["abif_raw"]
        order_value = raw.get("FWO_1", b"GATC")
        order = (
            order_value.decode("ascii", "ignore")
            if isinstance(order_value, bytes)
            else str(order_value)
        )
        channels = {
            base: tuple(raw[f"DATA{9 + index}"])
            for index, base in enumerate(order[:4])
            if base in {"A", "C", "G", "T"} and f"DATA{9 + index}" in raw
        }
        if set(channels) != {"A", "C", "G", "T"}:
            raise ValueError("峰图中没有通道数据")
        sample_count = min(min(len(values) for values in channels.values()), 100_000)
        if sample_count < 2:
            raise ValueError("峰图通道数据不完整")
        base_calls = raw.get("PBAS2", bytes(str(record.seq), "ascii"))
        if isinstance(base_calls, bytes):
            base_calls = base_calls.decode("ascii", "ignore")
        base_positions = tuple(raw.get("PLOC2", ()))
        qualities = tuple(raw.get("PCON2", ()))
    except (KeyError, OSError, TypeError, ValueError) as exc:
        raise ValueError("ABI/AB1 峰图解析失败") from exc

    base_entries = [
        {
            "base": base,
            "position": int(position),
            "quality": int(qualities[index]) if index < len(qualities) else None,
        }
        for index, (base, position) in enumerate(zip(base_calls, base_positions))
        if 0 <= int(position) < sample_count
    ]
    percentile_step = max(1, sample_count // 20_000)
    values = sorted(
        value
        for channel in channels.values()
        for value in channel[:sample_count:percentile_step]
    )
    signal_max = max(values[min(int(len(values) * 0.995), len(values) - 1)], 1)
    average_spacing = (
        (base_entries[-1]["position"] - base_entries[0]["position"])
        / max(len(base_entries) - 1, 1)
        if len(base_entries) > 1
        else 12
    )
    return {
        "sample_count": sample_count,
        "signal_max": signal_max,
        "initial_window": min(
            sample_count - 1,
            max(300, int(average_spacing * 30)),
        ),
        "channels": {
            base: list(channels[base][:sample_count])
            for base in ("A", "C", "G", "T")
        },
        "bases": base_entries,
    }


# 按孔选引物只写名称和字典 ID。不写序列、浓度、文库位置，也不推状态或完成日期。
PRIMER_PLATE_NAME_FIELDS = {
    BUILD_POOLED_BCR: {
        "h_forward_primer_name": "h_forward_primer_id",
        "h_reverse_primer_name": "h_reverse_primer_id",
        "k_forward_primer_name": "k_forward_primer_id",
        "k_reverse_primer_name": "k_reverse_primer_id",
        "l_forward_primer_name": "l_forward_primer_id",
        "l_reverse_primer_name": "l_reverse_primer_id",
    },
    BUILD_POOLED_BARCODE: {
        "i5_name": "i5_catalog_id",
        "i7_name": "i7_catalog_id",
    },
    BUILD_PERIPHERAL_BLOOD: {
        "i5_name": "i5_catalog_id",
        "i7_name": "i7_catalog_id",
    },
    BUILD_PHAGE_NGS: {
        "i5_name": "i5_catalog_id",
        "i7_name": "i7_catalog_id",
    },
}
_PRIMER_PLATE_APPLY_LIMIT = 96


@using_closed
def apply_primer_plate_names(
    db: Session,
    items: list[dict[str, Any]],
    scope: TypeScope = None,
    sample_only: bool = False,
    *,
    edit_scope: TypeScope | object = _SCOPE_UNSET,
) -> dict[str, Any]:
    """把引物库里已有的名称写入勾选工单的指定引物格，并带上字典 ID。"""
    if not items:
        raise ValueError("没有要写入的引物")
    if len(items) > _PRIMER_PLATE_APPLY_LIMIT:
        raise ValueError("一次最多写入 96 个孔")
    write_scope = _write_scope(scope, edit_scope, sample_only)
    written: list[dict[str, Any]] = []
    for item in items:
        row_id = parse_row_id(item.get("id"))
        if row_id is None:
            raise ValueError("工单 ID 不正确")
        row = db.scalar(
            select(MolecularLibraryOrder)
            .where(MolecularLibraryOrder.id == row_id)
            .with_for_update()
        )
        if not row or not _readable(row.build_type, scope, sample_only, row.sample_type):
            raise NotFoundError(MISSING_ROW)
        _require_editable(row.build_type, write_scope, row.sample_type)
        if sample_only and row.build_type == BUILD_PHAGE_NGS:
            raise ForbiddenError("样品权限不能改噬菌体 NGS 的引物")
        slots = PRIMER_PLATE_NAME_FIELDS.get(row.build_type) or {}
        field = str(item.get("field") or "").strip()
        id_field = slots.get(field)
        if not id_field:
            raise ValueError("这个建库类型没有这一格引物")
        name = str(item.get("primer_name") or "").strip()
        if not name:
            raise ValueError("请选择引物")
        catalog = db.scalar(
            select(MolecularPrimerIndexCatalog).where(MolecularPrimerIndexCatalog.name == name)
        )
        if catalog is None:
            raise ValueError(f"引物库里没有「{name}」")
        setattr(row, field, catalog.name)
        setattr(row, id_field, catalog.id)
        written.append({
            "id": int(row.id),
            "field": field,
            "primer_name": catalog.name,
            "catalog_id": int(catalog.id),
        })
    db.commit()
    return {"items": written}


# 批量上传信息只改填了字的格子。不新建，不走会推状态的保存。
INFO_UPLOAD_LIMIT = 500
INFO_UPLOAD_HKL = (
    "h_primer_concentration",
    "k_primer_concentration",
    "l_primer_concentration",
)
INFO_UPLOAD_FIELDS = (
    "rna_location",
    "cdna_location",
    "cdna_concentration",
    "fragment_size_bp",
    *INFO_UPLOAD_HKL,
    "library_concentration",
    "library_batch_no",
    "build_remark",
)
_INFO_UPLOAD_CELLS = ("target_name", "library_code", *INFO_UPLOAD_FIELDS)
_INFO_MISS = "没对上"
_INFO_MANY = "对上多张"
_INFO_REQUIRED = "缺靶点或建库编号"
_INFO_HKL = "H、K、L 浓度没写"
_INFO_DENIED = "不能改"


def _info_text(value: Any) -> str:
    return clean_field_text(value)


def _info_row_no(item: dict[str, Any], fallback: int) -> int:
    try:
        number = int(item.get("row"))
    except (TypeError, ValueError):
        return fallback
    return number if number > 0 else fallback


def _info_result(item: dict[str, Any], fallback: int, reason: str) -> dict[str, Any]:
    return {
        "row": _info_row_no(item, fallback),
        "target_name": _info_text(item.get("target_name")),
        "library_code": _info_text(item.get("library_code")),
        "reason": reason,
    }


def _info_blank(item: dict[str, Any]) -> bool:
    return not any(_info_text(item.get(key)) for key in _INFO_UPLOAD_CELLS)


def _info_visible(order: MolecularLibraryOrder, scope: TypeScope, sample_only: bool) -> bool:
    return _readable(order.build_type, scope, sample_only, order.sample_type)


def _info_writable(
    order: MolecularLibraryOrder,
    scope: TypeScope,
    sample_only: bool,
    edit_scope: TypeScope | object,
) -> bool:
    """样品权限看得到噬菌体 NGS，但这张表的格子都不是样品项，不能写。"""
    if sample_only and order.build_type == BUILD_PHAGE_NGS:
        return False
    if not _info_visible(order, scope, sample_only):
        return False
    write_scope = _write_scope(scope, edit_scope, sample_only)
    return _type_in_scope(order.build_type, write_scope) and _closed_edit_ok(
        order.build_type, order.sample_type
    )


def _info_buckets(
    db: Session, codes: set[str]
) -> dict[tuple[str, str], list[MolecularLibraryOrder]]:
    if not codes:
        return {}
    found = db.scalars(
        select(MolecularLibraryOrder)
        .where(func.trim(MolecularLibraryOrder.library_code).in_(sorted(codes)))
        .with_for_update()
    ).all()
    buckets: dict[tuple[str, str], list[MolecularLibraryOrder]] = {}
    for order in found:
        target = _info_text(order.target_name)
        code = _info_text(order.library_code)
        if not target or not code:
            continue
        buckets.setdefault((target, code), []).append(order)
    return buckets


@using_closed
def upload_library_info(
    db: Session,
    items: list[dict[str, Any]],
    scope: TypeScope = None,
    sample_only: bool = False,
    *,
    edit_scope: TypeScope | object = _SCOPE_UNSET,
) -> dict[str, Any]:
    """按靶点和建库编号整段对上唯一一张已有工单，只写入填了字的格子。

    空行跳过。对不上或对上多张，这一行整行不写，其它行照常写入。
    空格子不覆盖。不新建，不改状态、完成日期和开始时间，也不写工单备注。
    H、K、L 浓度只写混管 H/K/L；别的类型这三格有字也不写，其余格子仍写。
    """
    if not items:
        raise ValueError("没有要写入的内容")
    if len(items) > INFO_UPLOAD_LIMIT:
        raise ValueError(f"一次最多上传 {INFO_UPLOAD_LIMIT} 行")
    pending = [
        (index, item)
        for index, item in enumerate(items, start=1)
        if not _info_blank(item)
    ]
    if not pending:
        raise ValueError("没有要写入的内容")

    skipped: list[dict[str, Any]] = []
    ready: list[tuple[int, dict[str, Any], str, str]] = []
    for index, item in pending:
        target = _info_text(item.get("target_name"))
        code = _info_text(item.get("library_code"))
        if not target or not code:
            skipped.append(_info_result(item, index, _INFO_REQUIRED))
            continue
        ready.append((index, item, target, code))

    buckets = _info_buckets(db, {code for _, _, _, code in ready})
    notices: list[dict[str, Any]] = []
    updated = 0
    for index, item, target, code in ready:
        visible = [
            order
            for order in buckets.get((target, code), [])
            if _info_visible(order, scope, sample_only)
        ]
        if len(visible) != 1:
            skipped.append(_info_result(item, index, _INFO_MISS if not visible else _INFO_MANY))
            continue
        order = visible[0]
        if not _info_writable(order, scope, sample_only, edit_scope):
            skipped.append(_info_result(item, index, _INFO_DENIED))
            continue
        ignore_hkl = order.build_type != BUILD_POOLED_BCR
        parsed: dict[str, str] = {}
        hkl_filled = False
        try:
            for field in INFO_UPLOAD_FIELDS:
                raw = item.get(field)
                if ignore_hkl and field in INFO_UPLOAD_HKL:
                    if _info_text(raw):
                        hkl_filled = True
                    continue
                text = clean_text(FIELDS[field], raw, keep_breaks=field in BREAK_FIELDS)
                if text:
                    parsed[field] = text
        except ValueError as exc:
            skipped.append(_info_result(item, index, str(exc)))
            continue
        for field, text in parsed.items():
            setattr(order, field, text)
        if parsed:
            updated += 1
        if hkl_filled:
            notices.append(_info_result(item, index, _INFO_HKL))
    if updated:
        db.commit()
    return {"updated": updated, "skipped": skipped, "notices": notices}
