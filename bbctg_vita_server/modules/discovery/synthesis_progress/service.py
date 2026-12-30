from __future__ import annotations

import logging
import re
import secrets
import string
from collections import Counter, defaultdict
from dataclasses import replace
from datetime import date, datetime, timedelta
from functools import partial
from io import BytesIO
from typing import Any

from sqlalchemy import String, and_, case, cast, false, func, literal, not_, or_, select, update
from sqlalchemy.orm import Session, object_session

from core.errors import ForbiddenError, NotFoundError
from models.discovery import DiscoverySynthesisFile, DiscoverySynthesisOrder
from models.supernatant import SynthesisSupernatantWell
from models.target import Target
from modules.discovery.synthesis_progress import affinity_files, positive_rate
from modules.discovery.synthesis_progress.constants import (
    ACTIVE_STATUSES,
    AFFINITY_RESULT_OPTIONS,
    AFFINITY_STATUS_ASSAYING,
    AFFINITY_STATUS_COMPLETED,
    AFFINITY_STATUS_NOT_REQUIRED,
    AFFINITY_STATUS_OPTIONS,
    AFFINITY_STATUS_WAIT,
    CLAIM_RETURN_DAYS,
    DRIFT_COMPARE_FIELDS,
    ENG_METHOD_OPTIONS,
    ENG_TYPE_OPTIONS,
    FLOW_PAGE_DONE,
    FLOW_PAGE_FINISHED,
    FLOW_PAGE_HELD,
    FLOW_PAGE_LIST_STATUSES,
    FLOW_PAGE_NEED_RECHECK,
    FLOW_PAGE_PLANNED,
    FLOW_PAGE_PPT,
    FLOW_PAGE_RECHECK,
    FLOW_PAGE_RUNNING,
    FLOW_PAGE_UNCHECKED,
    FLOW_STATUS_COMPLETED,
    FLOW_STATUS_NOT_REQUIRED,
    FLOW_STATUS_OPTIONS,
    FLOW_STATUS_WAIT,
    INTERNAL_CORP,
    MOUSE_STRAIN_OPTIONS,
    ONE_AUTO_CREATE_SINCE,
    ONE_AUTO_CREATED_BY,
    ORDER_KIND_ENGINEERING,
    ORDER_KIND_NORMAL,
    ORDER_KIND_OPTIONS,
    RECHOOSE_OPTIONS,
    RECHOOSE_TOKEN,
    SELECTION_METHOD_OPTIONS,
    STATUS_ASSAYING,
    STATUS_CANCELLED,
    STATUS_COMPLETED,
    STATUS_OPTIONS,
    STATUS_SYNTHESIZING,
    STATUS_WAIT_ASSAY,
    STATUS_WAIT_ORDER,
    SUPPLY_MODE_ARRIVAL,
    SUPPLY_MODE_INTERNAL,
    SUPPLY_MODE_ISOTYPE,
    SUPPLY_MODE_OPTIONS,
    SYNTHETIC_CORP_OPTIONS,
    TARGET_COLOR_OPTIONS,
    TARGET_TYPE_OPTIONS,
    TRANSFECTION_ORDER_PREFIX,
    UNCLAIMED_OWNER,
)
from modules.discovery.synthesis_progress.one_sync import (
    SNAPSHOT_STORED_FIELDS,
    apply_remote_snapshot_to_row,
    check_remote_for_local_rows,
    collect_new_remote_orders,
    assay_shape,
    compute_drift_fields,
    effective_assay_only,
    is_vhh_sequence_eng,
    parse_one_target,
    sync_derived_statuses,
)
from utils.batch_save import check_expected, lock_rows_by_id, parse_batch_items
from utils.clock import now_local
from utils.excel import build_list_workbook
from utils.filter_values import (
    DEFAULT_RECORDED_TARGET_LIMIT,
    clean_field_text,
    combine_any,
    filter_terms,
    like_contains,
    match_any,
    recorded_target_clause,
    recorded_target_search,
    split_code_tokens,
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
    join_tokens,
    normalize_choice,
    normalize_date,
    normalize_positive_int,
    normalize_priority,
    normalize_target_codes,
    parse_row_id,
    split_tokens,
)
from utils.pagination import paginate_select
from utils.target_structure import parse_target_structure
from utils.workbench_queue import (
    DEFAULT_PRIORITY,
    PRIORITY_OPTIONS,
    PRIORITY_ORDER,
    QueueSpec,
    apply_queue,
    list_order_clauses,
    queued_sort,
    reorder_queue,
    repack_queue,
)
from utils.workbench_queue import (
    lock_queue as lock_workbench_queue,
)

logger = logging.getLogger(__name__)

MISSING_ROW = "合成与验证记录不存在"
SYNTHESIS_ID_PREFIX = "SYN"
SYNTHESIS_ID_RANDOM_LEN = 6
SYNTHESIS_ID_MAX_ATTEMPTS = 25
SYNTHESIS_ID_ALPHABET = string.ascii_uppercase + string.digits

AUTO_STATUS_FIELDS = frozenset(
    {
        "order_no",
        "supply_mode",
        "arrival_date",
        "affinity_owner",
        "affinity_date",
        "report_reason",
        "flow_date",
        "target_type",
        "target_codes",
        "affinity_status",
        "flow_status",
    }
)

QUEUE_LOCK_FIELDS = frozenset({"sort_order", "priority", "status", *AUTO_STATUS_FIELDS})

FIELDS = model_fields(
    DiscoverySynthesisOrder,
    readonly=(
        "synthesis_order_id",
        "source_one_type",
        "source_one_id",
        "order_sender",
        "assay_only",
        "owner_claimed_at",
        "source_snapshot",
        "supernatant_checked_at",
        "flow_plan_history",
        "tracking_number", "shipping_date", "shipping_checked_at",
    ),
)

# 一格多值的列：预设选项排在前面，自填的值跟在后面，用顿号拼成一格
CSV_JOINED_OPTIONS: dict[str, tuple[str, ...]] = {
    "mouse_strain": MOUSE_STRAIN_OPTIONS,
    "selection_method": SELECTION_METHOD_OPTIONS,
    "eng_type": ENG_TYPE_OPTIONS,
    "eng_method": ENG_METHOD_OPTIONS,
    "affinity_owner": (),
}

PM_EDIT_FIELDS = frozenset(
    {
        "priority",
        "sort_order",
        "order_kind",
        "supply_mode",
        "owner",
        "project_code",
        "study_type",
        "target_name",
        "target_codes",
        "mouse_strain",
        "eng_type",
        "eng_method",
        "eng_parent_seq",
        "eng_requirement",
        "strategy_url",
        "remark",
        "transient_cell_line",
        "tumor_cell_line",
    }
)

AFFINITY_EDIT_FIELDS = frozenset(
    {
        "affinity_owner",
        "affinity_result",
        "affinity_status",
        "affinity_date",
        "report_reason",
    }
)

FLOW_EDIT_FIELDS = frozenset({
    "flow_status",
    "flow_date",
    "flow_note",
    "flow_recheck",
    "flow_recheck_note",
    "flow_detect_item",
    "flow_tumor_line",
    "flow_has_cell",
    "flow_plan_date",
    "flow_plan_date_next",
    "flow_redetect",
})

CELL_LINE_EDIT_FIELDS = frozenset({"transient_cell_line", "tumor_cell_line"})
# 能打开表单的人都能改这一格；不进 PM / 细胞系等会连带放开别的字段的集合。
SYNTHESIS_REMARK_FIELD = "synthesis_remark"

ASSAY_EDIT_FIELDS = AFFINITY_EDIT_FIELDS | FLOW_EDIT_FIELDS
# 改造实验员只能改改造 / 内部转染 / 改亚型的工单，字段上除检测、负责人和靶点底色外都能改
ENG_EDIT_FIELDS = frozenset(FIELDS) - ASSAY_EDIT_FIELDS - {"owner", "target_color"}
ENG_SUPPLY_MODES = frozenset({SUPPLY_MODE_INTERNAL, SUPPLY_MODE_ISOTYPE})
ENG_ROW_MESSAGE = "改造实验员只能操作改造、内部转染或改亚型的工单"
SCOPE_EDIT_FIELDS = {
    "pm": PM_EDIT_FIELDS,
    "eng": ENG_EDIT_FIELDS,
    "affinity": AFFINITY_EDIT_FIELDS,
    "flow": FLOW_EDIT_FIELDS,
    "cell_line": CELL_LINE_EDIT_FIELDS,
}
# 同时有亲和力和流式权限的实验员：可把已完成的工单打回待检测，可把未取消的工单改为已取消
ASSAY_SCOPES = frozenset({"affinity", "flow"})
ASSAY_MAIN_STATUS_MESSAGE = "实验员只能把已完成的工单打回待检测，或把工单改为已取消"
COMPLETED_ASSAY_MESSAGE = "工单已完成，不能再改实验状态；需要重新检测请先打回待检测"
CLAIM_RETURN_EXPIRED_MESSAGE = f"认领已超过 {CLAIM_RETURN_DAYS} 天，不能退回「无人问津」"
CREATE_REQUIRED_FIELDS = (
    ("order_kind", "订单性质"),
    ("supply_mode", "供应方式"),
    ("mouse_strain", "小鼠品系"),
    ("pm", "PM"),
)
ENGINEERING_REQUIRED_FIELDS = (
    ("eng_type", "改造类型"),
    ("eng_method", "改造方式"),
    ("eng_parent_seq", "母本序列"),
    ("eng_requirement", "改造要求"),
)
CORP_MASK = "***"


class CompletionConfirmRequired(Exception):
    """保存会让工单整单变为已完成，需用户确认后带 confirm_complete 重提。"""


def _completion_confirm_message(row: DiscoverySynthesisOrder, scopes: frozenset[str]) -> str:
    label = " · ".join(
        part for part in (row.target_name, row.order_no or row.synthesis_code or row.batch_label) if part
    )
    subject = f"工单「{label}」" if label else "该工单"
    can_reopen = "full" in scopes or ASSAY_SCOPES <= scopes or _eng_covers(row, scopes)
    tail = "" if can_reopen else "完成后你将不能再改回，"
    return f"保存后{subject}将整单标记为「已完成」并移出排队，{tail}确认保存吗？"


def clean_actor_person_name(name: str | None) -> str | None:
    text = str(name or "").strip()
    if not text:
        return None
    first = text.split()[0].strip()
    return first[:64] if first else None


def _claimed_owner(row: DiscoverySynthesisOrder) -> str:
    owner = str(row.owner or "").strip()
    return "" if owner == UNCLAIMED_OWNER else owner


def pm_owns_row(row: DiscoverySynthesisOrder, actor_person: str | None) -> bool:
    """已认领的工单归负责人；没有负责人或「无人问津」时归 PM。"""
    if not actor_person:
        return False
    return actor_person == (_claimed_owner(row) or str(row.pm or "").strip())


def pm_ownership_message(row: DiscoverySynthesisOrder) -> str:
    owner = _claimed_owner(row)
    if owner:
        return f"该工单由 {owner} 负责，只有负责人可以操作"
    return "该工单还没有负责人，只有本人是 PM 时可以操作"


def _is_engineering_kind(order_kind: Any, supply_mode: Any) -> bool:
    return order_kind == ORDER_KIND_ENGINEERING or supply_mode in ENG_SUPPLY_MODES


def is_engineering_row(row: DiscoverySynthesisOrder) -> bool:
    """改造实验员负责的工单：订单性质为改造，或供应方式为内部转染 / 改亚型。"""
    return _is_engineering_kind(row.order_kind, row.supply_mode)


def _eng_covers(row: DiscoverySynthesisOrder, scopes: frozenset[str]) -> bool:
    return "eng" in scopes and is_engineering_row(row)


def _row_manage_error(
    row: DiscoverySynthesisOrder, scopes: frozenset[str], actor_person: str | None
) -> str | None:
    """删除、排序：全部编辑不限；改造实验员管改造类工单；PM 管归属本人的工单。"""
    if "full" in scopes or _eng_covers(row, scopes):
        return None
    if "pm" in scopes:
        return None if pm_owns_row(row, actor_person) else pm_ownership_message(row)
    return ENG_ROW_MESSAGE


def _touch_owner_claim(row: DiscoverySynthesisOrder, previous_owner: str | None) -> None:
    owner = str(row.owner or "").strip()
    if owner != str(previous_owner or "").strip():
        row.owner_claimed_at = now_local() if owner and owner != UNCLAIMED_OWNER else None


def _can_return_claim(row: DiscoverySynthesisOrder) -> bool:
    claimed_at = row.owner_claimed_at
    return claimed_at is not None and now_local() - claimed_at <= timedelta(days=CLAIM_RETURN_DAYS)


def _check_pm_owner_change(
    row: DiscoverySynthesisOrder,
    cur_owner: str,
    next_owner: str,
    actor_person: str | None,
) -> None:
    """PM 只能认领「无人问津」，或在认领 7 天内把本人负责的批次退回「无人问津」。"""
    if actor_person and cur_owner == UNCLAIMED_OWNER and next_owner == actor_person:
        return
    if actor_person and cur_owner == actor_person and next_owner == UNCLAIMED_OWNER:
        if _can_return_claim(row):
            return
        raise ForbiddenError(CLAIM_RETURN_EXPIRED_MESSAGE)
    raise ForbiddenError("负责人只能认领「无人问津」，或把本人负责的批次退回「无人问津」")


def _missing_create_fields(row: DiscoverySynthesisOrder, payload: dict[str, Any]) -> list[str]:
    def blank(value: Any) -> bool:
        return not str(value or "").strip()

    missing = []
    for key, label in CREATE_REQUIRED_FIELDS:
        # 订单性质、供应方式建行时有默认值，必须在本次提交里明确传入
        value = payload.get(key) if key in {"order_kind", "supply_mode"} else getattr(row, key)
        if blank(value):
            missing.append(label)
    if blank(row.target_name) and not row.target_codes:
        missing.append("靶点")
    if row.order_kind == ORDER_KIND_ENGINEERING:
        missing.extend(label for key, label in ENGINEERING_REQUIRED_FIELDS if blank(getattr(row, key)))
    return missing


def generate_synthesis_order_id(now: datetime | None = None) -> str:
    stamp = (now or now_local()).strftime("%y%m%d")
    suffix = "".join(
        secrets.choice(SYNTHESIS_ID_ALPHABET) for _ in range(SYNTHESIS_ID_RANDOM_LEN)
    )
    return f"{SYNTHESIS_ID_PREFIX}-{stamp}-{suffix}"


def next_synthesis_order_id(db: Session) -> str:
    for _ in range(SYNTHESIS_ID_MAX_ATTEMPTS):
        candidate = generate_synthesis_order_id()
        exists = db.scalar(
            select(DiscoverySynthesisOrder.id).where(
                DiscoverySynthesisOrder.synthesis_order_id == candidate
            )
        )
        if not exists:
            return candidate
    raise ValueError("无法分配合成与验证单号")


def supernatant_summaries(db: Session, order_nos: list[Any]) -> dict[str, dict[str, Any]]:
    """按订单号（不区分大小写）汇总收到的上清：在板孔数、未合成样品数、首次接收时间。"""
    keys = {str(item or "").strip().upper() for item in order_nos} - {""}
    if not keys:
        return {}
    rows = db.execute(
        select(
            func.upper(SynthesisSupernatantWell.order_no),
            SynthesisSupernatantWell.not_synthesized,
            func.count(),
            func.min(SynthesisSupernatantWell.received_at),
        )
        .where(SynthesisSupernatantWell.order_no.in_(keys | {key.lower() for key in keys}))
        .group_by(func.upper(SynthesisSupernatantWell.order_no), SynthesisSupernatantWell.not_synthesized)
    ).all()
    out: dict[str, dict[str, Any]] = {}
    for order_no, not_synthesized, count, first_at in rows:
        item = out.setdefault(order_no, {"wells": 0, "not_synthesized": 0, "first_received_at": None})
        if not_synthesized:
            item["not_synthesized"] = int(count)
        else:
            item["wells"] = int(count)
            item["first_received_at"] = first_at.strftime("%Y-%m-%d %H:%M") if first_at else None
    return out


def _empty_supernatant() -> dict[str, Any]:
    return {"wells": 0, "not_synthesized": 0, "first_received_at": None}


# 去掉空白、大小写折完后，作用细胞里包含这些才算 T/B。单独的 NK、肿瘤细胞、免疫细胞不算。
_TB_EFFECT_MARKERS = (
    "t细胞",
    "tcell",
    "t-cell",
    "t淋巴细胞",
    "treg",
    "b细胞",
    "bcell",
    "b-cell",
    "b淋巴细胞",
)


def effect_cell_hits_tb(value: Any) -> bool:
    """作用细胞去掉空白后，大小写不敏感，包含列出的 T/B 写法才算命中。"""
    text = re.sub(r"\s+", "", str(value or "")).casefold()
    if not text:
        return False
    return any(marker in text for marker in _TB_EFFECT_MARKERS)


def _target_tb_cell_flags(db: Session | None, rows: list[DiscoverySynthesisOrder]) -> dict[int, bool]:
    """有编号只按编号对靶点库，多个里有一个命中即可；没有编号再按靶点名称对。对不上就是不命中。"""
    flags: dict[int, bool] = {}
    if db is None or not rows:
        return flags
    coded: list[tuple[int, list[str]]] = []
    named: list[tuple[int, str]] = []
    codes: set[str] = set()
    names: set[str] = set()
    for row in rows:
        row_id = getattr(row, "id", None)
        if row_id is None:
            continue
        row_codes = normalize_target_codes(row.target_codes, upper=True)
        if row_codes:
            coded.append((int(row_id), row_codes))
            codes.update(row_codes)
            continue
        name = str(row.target_name or "").strip().casefold()
        if name:
            named.append((int(row_id), name))
            names.add(name)
    effects_by_code: dict[str, list[Any]] = defaultdict(list)
    if codes:
        matched = db.execute(
            select(Target.snum, Target.effect_cell).where(func.upper(Target.snum).in_(tuple(codes)))
        )
        for snum, effect in matched:
            effects_by_code[str(snum or "").strip().upper()].append(effect)
    effects_by_name: dict[str, list[Any]] = defaultdict(list)
    if names:
        matched = db.execute(
            select(Target.name, Target.effect_cell).where(
                func.lower(func.trim(Target.name)).in_(tuple(names))
            )
        )
        for name, effect in matched:
            key = str(name or "").strip().casefold()
            if key in names:
                effects_by_name[key].append(effect)
    for row_id, row_codes in coded:
        flags[row_id] = any(
            effect_cell_hits_tb(effect)
            for code in row_codes
            for effect in effects_by_code.get(code, ())
        )
    for row_id, name in named:
        flags[row_id] = any(effect_cell_hits_tb(effect) for effect in effects_by_name.get(name, ()))
    return flags


def _fill_target_tb_cell(
    db: Session | None,
    rows: list[DiscoverySynthesisOrder],
    items: list[dict[str, Any]],
) -> None:
    flags = _target_tb_cell_flags(db, rows)
    for item in items:
        item["target_tb_cell"] = bool(flags.get(item.get("id")))


def serialize_order(
    row: DiscoverySynthesisOrder,
    supernatant: dict[str, Any] | None = None,
    *,
    include_tb_cell: bool = True,
) -> dict[str, Any]:
    data = row.to_dict()
    drifts = compute_drift_fields(row)
    data["drift_fields"] = drifts
    data["has_drift"] = bool(drifts)
    session = object_session(row)
    if supernatant is None:
        key = str(row.order_no or "").strip().upper()
        supernatant = supernatant_summaries(session, [key]).get(key) if session is not None and key else None
    data["supernatant"] = supernatant or _empty_supernatant()
    if include_tb_cell:
        _fill_target_tb_cell(session, [row], [data])
    return data


def serialize_orders(db: Session, rows: list[DiscoverySynthesisOrder]) -> list[dict[str, Any]]:
    affinity_files.apply_upload_dates(db, rows, commit=True, refill_cleared_flow=False)
    summaries = supernatant_summaries(db, [row.order_no for row in rows])
    items = [
        serialize_order(
            row,
            summaries.get(str(row.order_no or "").strip().upper()) or _empty_supernatant(),
            include_tb_cell=False,
        )
        for row in rows
    ]
    positive_rate.attach(db, items)
    affinity_files.attach_latest_excel(db, items)
    _fill_target_tb_cell(db, rows, items)
    return items


def mask_synthetic_corp(value: Any, *, keep_engineering_rows: bool = False) -> Any:
    """没有全部编辑权限时，行数据、来源快照、差异提示和 One 候选里的合成公司都换成 ***；
    改造实验员（keep_engineering_rows）保留改造类工单整行原值。"""
    if isinstance(value, list):
        return [mask_synthetic_corp(item, keep_engineering_rows=keep_engineering_rows) for item in value]
    if not isinstance(value, dict):
        return value
    if (
        keep_engineering_rows
        and "order_kind" in value
        and _is_engineering_kind(value.get("order_kind"), value.get("supply_mode"))
    ):
        return value
    masked = {
        key: CORP_MASK
        if key == "synthetic_corp" and item not in (None, "")
        else mask_synthetic_corp(item, keep_engineering_rows=keep_engineering_rows)
        for key, item in value.items()
    }
    if masked.get("field") == "synthetic_corp":
        for key in ("current", "remote"):
            if masked.get(key) not in (None, ""):
                masked[key] = CORP_MASK
    return masked


def without_corp_query(data: dict[str, Any] | None) -> dict[str, Any]:
    """看不到合成公司的人也不能按它筛选或排序，避免从结果反推。"""
    payload = without_header_fields(data or {}, {"synthetic_corp"})
    payload.pop("synthetic_corp", None)
    if payload.get("sort_field") == "synthetic_corp":
        payload.pop("sort_field")
    return payload


BREAK_FIELDS = frozenset({
    "flow_note",
    "flow_recheck_note",
    "report_reason",
    "remark",
    "synthesis_remark",
    "eng_parent_seq",
    "eng_requirement",
    "eng_result",
})


def _normalize_csv_joined(field: str, value: Any) -> str | None:
    return clean_text(FIELDS[field], join_tokens(value, CSV_JOINED_OPTIONS[field]))


def _normalize_status(value: Any) -> str:
    return normalize_choice(value, STATUS_OPTIONS, "状态", default=STATUS_WAIT_ORDER)


def _normalize_affinity_status(value: Any) -> str:
    return normalize_choice(value, AFFINITY_STATUS_OPTIONS, "亲和力状态")


def _normalize_flow_status(value: Any) -> str:
    return normalize_choice(value, (*FLOW_STATUS_OPTIONS, *FLOW_PAGE_HELD), "流式状态")


def _held_flow_status(value: Any) -> bool:
    try:
        return _normalize_flow_status(value) in FLOW_PAGE_HELD
    except ValueError:
        return False


def _normalize_flow_has_cell(value: Any) -> bool:
    if isinstance(value, bool):
        return value
    text = str(value if value is not None else "").strip().lower()
    if text in {"1", "true", "yes", "是", "有", "on"}:
        return True
    if text in {"", "0", "false", "no", "否", "无", "off"}:
        return False
    raise ValueError("是否有细胞只能填有或无")


def _flow_has_cell_match(_db: Session | None, terms: list[str]):
    flags: list[bool] = []
    for term in terms:
        text = str(term).strip()
        if text == "有":
            flags.append(True)
        elif text == "无":
            flags.append(False)
    if not flags:
        return false()
    return DiscoverySynthesisOrder.flow_has_cell.in_(tuple(dict.fromkeys(flags)))


def _flow_has_cell_values(db: Session, scoped, keyword: str) -> list[dict[str, Any]]:
    counts = {False: 0, True: 0}
    rows = db.execute(
        scoped(
            select(DiscoverySynthesisOrder.flow_has_cell, func.count()).group_by(
                DiscoverySynthesisOrder.flow_has_cell
            )
        )
    ).all()
    for flag, count in rows:
        counts[bool(flag)] += int(count)
    text = str(keyword or "").strip()
    items = []
    for label, flag in (("有", True), ("无", False)):
        if text and text not in label:
            continue
        if counts[flag]:
            items.append({"value": label, "count": counts[flag]})
    return items


def _normalize_flow_redetect(value: Any) -> bool | None:
    if value is None:
        return None
    if isinstance(value, bool):
        return value
    text = str(value).strip().lower()
    if text in {"", "null", "none"}:
        return None
    if text in {"1", "true", "yes", "是", "on"}:
        return True
    if text in {"0", "false", "no", "否", "off"}:
        return False
    raise ValueError("重新检测标记只能填是或否")


def _normalize_flow_recheck(value: Any) -> bool:
    if isinstance(value, bool):
        return value
    text = str(value if value is not None else "").strip().lower()
    if text in {"1", "true", "yes", "是", "on"}:
        return True
    if text in {"", "0", "false", "no", "否", "off"}:
        return False
    raise ValueError("流式重检勾选只能填是或否")


def flow_page_status_text(value: Any) -> str:
    """这一页上旧值只改显示：流式待检测看成未检测，流式已完成看成已完成。"""
    text = str(value or "").strip()
    if text == FLOW_STATUS_WAIT:
        return FLOW_PAGE_UNCHECKED
    if text == FLOW_STATUS_COMPLETED:
        return FLOW_PAGE_DONE
    return text


def _page_flow_write(payload: dict[str, Any]) -> bool:
    """流式页手改五态、勾重检，或合成页点太阳写成流式待检测。不拿它放行亲和力。"""
    if "affinity_status" in payload:
        return False
    if "flow_recheck" in payload:
        return True
    if _sun_redetect_payload(payload):
        return True
    return "flow_status" in payload and _held_flow_status(payload.get("flow_status"))


def _sun_redetect_payload(payload: dict[str, Any]) -> bool:
    """合成页点太阳：写成流式待检测、记上乌云，并清掉流式日期。不改主状态，也不清原计划日。"""
    if str(payload.get("flow_status") or "").strip() != FLOW_STATUS_WAIT:
        return False
    if "flow_redetect" not in payload:
        return False
    try:
        marked = _normalize_flow_redetect(payload.get("flow_redetect"))
    except ValueError:
        return False
    if not marked:
        return False
    return not str(payload.get("flow_date") or "").strip()


_CLOUD_NEXT_STATUSES = frozenset({FLOW_STATUS_WAIT, FLOW_PAGE_PPT, FLOW_PAGE_RUNNING})


def flow_plan_dates(row: DiscoverySynthesisOrder) -> list[str]:
    dates = [*(row.flow_plan_history or []), row.flow_plan_date, row.flow_plan_date_next]
    return list(dict.fromkeys(str(day)[:10] for day in dates if day))


def _begin_flow_recheck(row: DiscoverySynthesisOrder, payload: dict[str, Any]) -> None:
    """只在开始新一轮时归档，不把普通改期当成一次重检。"""
    status = payload.get("flow_status")
    checked = "flow_recheck" in payload and _normalize_flow_recheck(payload["flow_recheck"])
    requested = status in (FLOW_PAGE_RECHECK, FLOW_PAGE_NEED_RECHECK) and status != row.flow_status
    sun = _sun_redetect_payload(payload)
    if not (checked or requested or sun):
        return
    if checked or sun:
        payload.pop("flow_plan_date", None)
    if (checked and row.flow_recheck) or (sun and row.flow_redetect and not row.flow_date):
        return
    dates = flow_plan_dates(row)
    if dates:
        row.flow_plan_history = dates
        row.flow_plan_date_next = None


def _cloud_next_row(row: DiscoverySynthesisOrder) -> bool:
    """重检中只编辑本轮日期，不覆盖原计划。"""
    if row.flow_plan_history and row.flow_status in (FLOW_PAGE_RECHECK, FLOW_PAGE_NEED_RECHECK, FLOW_PAGE_UNCHECKED):
        return not _flow_plan_date_locked(row)
    return (
        bool(row.flow_redetect or row.flow_plan_history or row.flow_plan_date_next)
        and not str(row.flow_date or "").strip()
        and str(row.flow_status or "").strip() in _CLOUD_NEXT_STATUSES
    )


def _redirect_cloud_plan_write(row: DiscoverySynthesisOrder, payload: dict[str, Any]) -> None:
    """兼容表格和旧客户端通过原日期字段保存本轮计划。"""
    if not _cloud_next_row(row) or "flow_plan_date" not in payload:
        return
    incoming = str(payload.pop("flow_plan_date") or "").strip()[:10]
    if "flow_plan_date_next" in payload:
        return
    original = str(row.flow_plan_date or "").strip()[:10]
    if incoming != original:
        payload["flow_plan_date_next"] = incoming or None


def _flow_plan_date_locked(row: DiscoverySynthesisOrder) -> bool:
    """待做PPT、需重检可改。流式已完成，或主状态已完成且不是这两类，不能改。其它状态有流式日期也不能改。"""
    flow = str(row.flow_status or "").strip()
    if flow in {FLOW_PAGE_NEED_RECHECK, FLOW_PAGE_PPT}:
        return False
    if flow == FLOW_STATUS_COMPLETED:
        return True
    if str(row.status or "").strip() == STATUS_COMPLETED:
        return True
    return bool(str(row.flow_date or "").strip())


def _reject_locked_flow_plan_date(row: DiscoverySynthesisOrder, payload: dict[str, Any]) -> None:
    if "flow_plan_date" not in payload or not _flow_plan_date_locked(row):
        return
    if str(payload.get("flow_status") or "").strip() == FLOW_PAGE_NEED_RECHECK:
        return
    new = str(payload.get("flow_plan_date") or "").strip()[:10]
    old = str(row.flow_plan_date or "").strip()[:10]
    if new == old:
        return
    raise ValueError("流式已完成，计划检测日期不能修改；请先点太阳重新检测")


VHH_STATUS_ONLY = "VHH序列改造工单的状态只能改为待检测"
VHH_FLOW_ONLY = "VHH序列改造工单的流式状态只能改为流式待检测，或未检测、待检测、检测中、需重检、待做PPT、已完成、未检测（重检）"
_VHH_FLOW_ALLOWED = frozenset({FLOW_STATUS_WAIT, *FLOW_PAGE_HELD})
VHH_AFFINITY_ONLY = "VHH序列改造工单的亲和力状态只能改为亲和力不适用"
_VHH_STATUS_FIELDS = frozenset({"status", "affinity_status", "flow_status"})


def _vhh_eng_value(row: DiscoverySynthesisOrder, payload: dict[str, Any]) -> Any:
    return payload["eng_type"] if "eng_type" in payload else row.eng_type


def _choice_changed(row: DiscoverySynthesisOrder, payload: dict[str, Any], key: str, normalize) -> bool:
    if key not in payload:
        return False
    return str(normalize(payload[key]) or "") != str(getattr(row, key) or "")


def _reject_vhh_status_writes(row: DiscoverySynthesisOrder, payload: dict[str, Any]) -> None:
    """没改的字段不拦。改了的话，主状态只能到待检测，流式可到流式待检测或流式页五态，亲和力只能到亲和力不适用。"""
    if _choice_changed(row, payload, "status", _normalize_status):
        if _normalize_status(payload["status"]) != STATUS_WAIT_ASSAY:
            raise ValueError(VHH_STATUS_ONLY)
    if _choice_changed(row, payload, "flow_status", _normalize_flow_status):
        if _normalize_flow_status(payload["flow_status"]) not in _VHH_FLOW_ALLOWED:
            raise ValueError(VHH_FLOW_ONLY)
    if _choice_changed(row, payload, "affinity_status", _normalize_affinity_status):
        if _normalize_affinity_status(payload["affinity_status"]) != AFFINITY_STATUS_NOT_REQUIRED:
            raise ValueError(VHH_AFFINITY_ONLY)


def _keep_vhh_choice(
    row: DiscoverySynthesisOrder,
    payload: dict[str, Any],
    previous_status: str | None,
) -> None:
    """选了流式或亲和力不适用、主状态还不在检测里时，补成待检测。子状态本来就是这个值也要补。"""
    flow_chosen = "flow_status" in payload and str(row.flow_status or "") == FLOW_STATUS_WAIT
    affinity_chosen = "affinity_status" in payload and str(row.affinity_status or "") == AFFINITY_STATUS_NOT_REQUIRED
    if "status" not in payload and (flow_chosen or affinity_chosen) and previous_status not in {
        STATUS_WAIT_ASSAY,
        STATUS_ASSAYING,
        STATUS_CANCELLED,
    }:
        row.status = STATUS_WAIT_ASSAY


def _validate_assay_status_edits(
    row: DiscoverySynthesisOrder,
    payload: dict[str, Any],
    *,
    can_close_with_reason: bool = False,
) -> None:
    reason = payload["report_reason"] if "report_reason" in payload else row.report_reason
    target_type = payload["target_type"] if "target_type" in payload else row.target_type
    if "affinity_status" in payload:
        next_status = _normalize_affinity_status(payload["affinity_status"])
        if assay_shape(target_type) == "multipass":
            raise ValueError("多次穿膜靶点不需要亲和力实验")
        if next_status == AFFINITY_STATUS_NOT_REQUIRED:
            raise ValueError("亲和力不适用只用于多次穿膜靶点")
        closing = can_close_with_reason and next_status == AFFINITY_STATUS_COMPLETED
        if next_status != AFFINITY_STATUS_WAIT and str(reason or "").strip() and not closing:
            raise ValueError("请先清除未出报告原因，再修改亲和力状态")

    if "flow_status" in payload:
        _normalize_flow_status(payload["flow_status"])
        if assay_shape(target_type) == "secreted" and not _sun_redetect_payload(payload):
            raise ValueError("分泌型靶点不需要流式实验")


def _normalize_order_kind(value: Any) -> str:
    return normalize_choice(value, ORDER_KIND_OPTIONS, "订单性质", default=ORDER_KIND_NORMAL)


def _normalize_supply_mode(value: Any) -> str:
    return normalize_choice(value, SUPPLY_MODE_OPTIONS, "供应方式", default=SUPPLY_MODE_ARRIVAL)


def _normalize_affinity_result(value: Any) -> str | None:
    return normalize_choice(value, AFFINITY_RESULT_OPTIONS, "亲和力总结", nullable=True)


def _normalize_target_color(value: Any) -> str | None:
    text = str(value or "").strip().lower()
    if not text or text == "none":
        return None
    if text not in TARGET_COLOR_OPTIONS:
        raise ValueError("靶点颜色标记不在允许的选项中")
    return text


def _expected_row_values(row: DiscoverySynthesisOrder, scopes: frozenset[str]) -> dict[str, Any]:
    values = serialize_order(row)
    if "full" not in scopes:
        return mask_synthetic_corp(values, keep_engineering_rows="eng" in scopes)
    return values


def _code_search_clause(column, value: Any):
    tokens = split_code_tokens(value)
    if not tokens:
        return None
    if len(tokens) == 1:
        return like_contains(column, tokens[0])
    return column.in_(tokens)


def _status_filter_clause(data: dict[str, Any]):
    raw_terms = [
        *filter_terms(data.get("status")),
        *filter_terms(data.get("affinity_status")),
        *filter_terms(data.get("flow_status")),
    ]
    if not raw_terms:
        return None
    return _status_terms_clause(raw_terms)


def _assay_combo_term(affinity: Any, flow: Any) -> str:
    return f"{affinity}且{flow}"


# 表头、顶部筛选与统计交叉表用同一组显示文案，不改存库值。
_FLOW_FILTER_LABELS = (
    ("流-待测", (FLOW_PAGE_UNCHECKED, FLOW_STATUS_WAIT, FLOW_PAGE_PLANNED)),
    ("流-测中", (FLOW_PAGE_RUNNING,)),
    ("流-PPTing", (FLOW_PAGE_PPT,)),
    ("流-重测", (FLOW_PAGE_NEED_RECHECK, FLOW_PAGE_RECHECK)),
    ("流-完成", (FLOW_PAGE_DONE, FLOW_STATUS_COMPLETED)),
    ("流·不做", (FLOW_STATUS_NOT_REQUIRED,)),
)
_FLOW_FILTER_TO_STORED = {label: stored for label, stored in _FLOW_FILTER_LABELS}
_FLOW_LABEL_BY_VALUE = {value: label for label, stored in _FLOW_FILTER_LABELS for value in stored}
# 旧版缓存的组合仍精确匹配原值；新交叉表按显示组匹配。
ASSAY_COMBO_TERMS = {
    _assay_combo_term(affinity, flow): (affinity, flow)
    for affinity in AFFINITY_STATUS_OPTIONS
    for flow in (*_FLOW_FILTER_TO_STORED, *FLOW_STATUS_OPTIONS)
}


def _status_terms_clause(raw_terms: list[str]):
    """主状态之间取或；检测子状态只看待检测/检测中的行，亲和力与流式同时选时两者都要满足。

    「亲和力X且流式Y」是组合项，各组合之间、组合与其他项之间取或。
    """
    main_vals: list[str] = []
    aff_vals: list[str] = []
    flow_vals: list[str] = []
    combos: list[tuple[str, str]] = []
    for val in raw_terms:
        if val in STATUS_OPTIONS:
            main_vals.append(val)
        elif val in AFFINITY_STATUS_OPTIONS:
            aff_vals.append(val)
        elif val in _FLOW_FILTER_TO_STORED:
            flow_vals.extend(_FLOW_FILTER_TO_STORED[val])
        elif val in FLOW_STATUS_OPTIONS:
            flow_vals.append(val)
        elif val in ASSAY_COMBO_TERMS:
            combos.append(ASSAY_COMBO_TERMS[val])
        else:
            raise ValueError("状态不在允许的选项中")

    branches = []
    if main_vals:
        branches.append(DiscoverySynthesisOrder.status.in_(tuple(main_vals)))
    in_assay = DiscoverySynthesisOrder.status.in_((STATUS_WAIT_ASSAY, STATUS_ASSAYING))
    for affinity, flow in combos:
        branches.append(and_(
            in_assay,
            DiscoverySynthesisOrder.affinity_status == affinity,
            DiscoverySynthesisOrder.flow_status.in_(_FLOW_FILTER_TO_STORED.get(flow, (flow,))),
        ))
    if aff_vals or flow_vals:
        assay_parts = [in_assay]
        if aff_vals:
            assay_parts.append(
                DiscoverySynthesisOrder.affinity_status.in_(tuple(aff_vals))
            )
        if flow_vals:
            assay_parts.append(DiscoverySynthesisOrder.flow_status.in_(tuple(flow_vals)))
        branches.append(and_(*assay_parts))
    return branches[0] if len(branches) == 1 else or_(*branches)


def _contains_filter(column, value: Any):
    return combine_any(value, lambda text: like_contains(column, text))


def _unassigned_clause():
    return and_(
        DiscoverySynthesisOrder.status != STATUS_CANCELLED,
        DiscoverySynthesisOrder.owner == UNCLAIMED_OWNER,
    )


def _snapshot_text(field: str, *, dialect: str):
    extracted = func.json_extract(DiscoverySynthesisOrder.source_snapshot, f"$.{field}")
    if dialect == "mysql":
        # JSON null 经 JSON_UNQUOTE 会变成文本 null，不能当成来源有值。
        text = func.nullif(func.trim(func.json_unquote(extracted)), "")
        return case((func.json_type(extracted) == "NULL", None), else_=text)
    return func.nullif(func.trim(cast(extracted, String)), "")


def _column_text(column):
    return func.nullif(func.trim(cast(column, String)), "")


def _has_drift_clause(db: Session | None):
    """与 compute_drift_fields 同一口径：两侧都有值且不相等才算变更。"""
    dialect = db.bind.dialect.name if db is not None and db.bind is not None else "mysql"
    parts = []
    for field in DRIFT_COMPARE_FIELDS:
        local = _column_text(getattr(DiscoverySynthesisOrder, field))
        remote = _snapshot_text(field, dialect=dialect)
        differ = and_(local.is_not(None), remote.is_not(None), local != remote)
        if field == "order_no":
            differ = and_(
                differ,
                not_(and_(func.upper(local).like("CN%"), func.upper(remote).like("GS%"))),
            )
        parts.append(differ)
    return or_(*parts)


def _target_color_clause(tokens: list[str]):
    clauses = []
    valid = [c for c in tokens if c in TARGET_COLOR_OPTIONS]
    if valid:
        clauses.append(DiscoverySynthesisOrder.target_color.in_(valid))
    if "none" in tokens:
        clauses.append(
            or_(
                DiscoverySynthesisOrder.target_color.is_(None),
                DiscoverySynthesisOrder.target_color == "",
            )
        )
    if not clauses:
        return None
    return clauses[0] if len(clauses) == 1 else or_(*clauses)


def _target_clause(db: Session | None, names: Any):
    return recorded_target_clause(
        db,
        DiscoverySynthesisOrder.target_name,
        DiscoverySynthesisOrder.target_codes,
        names,
        select(DiscoverySynthesisOrder.target_name, DiscoverySynthesisOrder.target_codes),
    )


def _status_values(db: Session, scoped, keyword: str, *, combos: bool) -> list[dict[str, Any]]:
    """主状态之后列出检测中/待检测行的亲和力、流式子状态，计数口径与筛选一致；combos 再列亲和力×流式组合。"""
    columns = (
        DiscoverySynthesisOrder.status,
        DiscoverySynthesisOrder.affinity_status,
        DiscoverySynthesisOrder.flow_status,
    )
    counts: Counter[str] = Counter()
    for status, affinity, flow, count in db.execute(scoped(select(*columns, func.count()).group_by(*columns))).all():
        counts[status] += count
        if status in (STATUS_WAIT_ASSAY, STATUS_ASSAYING):
            counts[affinity] += count
            label = _FLOW_LABEL_BY_VALUE.get(flow)
            if label:
                counts[label] += count
                if combos:
                    counts[_assay_combo_term(affinity, label)] += count
    text = keyword.lower()
    values = [*STATUS_OPTIONS, *AFFINITY_STATUS_OPTIONS, *_FLOW_FILTER_TO_STORED]
    if combos:
        values.extend(ASSAY_COMBO_TERMS)
    return [
        {"value": value, "count": counts[value]}
        for value in values
        if counts.get(value) and (not text or text in value.lower())
    ]


_O = DiscoverySynthesisOrder
HEADER_COLUMNS = header_columns(
    FIELDS,
    priority=HeaderColumn(_O.priority, order=tuple(PRIORITY_ORDER)),
    status=HeaderColumn(
        _O.status,
        "multi",
        order=tuple(STATUS_OPTIONS),
        match=lambda _db, terms: _status_terms_clause(terms),
        values=partial(_status_values, combos=False),
    ),
    target_name=target_column(_O.target_name, _O.target_codes, colors=_target_color_clause),
    target_codes=json_array_column(_O.target_codes),
    target_type=HeaderColumn(_O.target_type, order=tuple(TARGET_TYPE_OPTIONS)),
    mouse_strain=csv_column(_O.mouse_strain, tuple(MOUSE_STRAIN_OPTIONS)),
    selection_method=csv_column(_O.selection_method, tuple(SELECTION_METHOD_OPTIONS)),
    is_rechoose=HeaderColumn(_O.is_rechoose, order=RECHOOSE_OPTIONS),
    order_sender=HeaderColumn(_O.order_sender),
    tracking_number=csv_column(_O.tracking_number),
    affinity_owner=csv_column(_O.affinity_owner),
    affinity_result=HeaderColumn(_O.affinity_result, order=tuple(AFFINITY_RESULT_OPTIONS)),
    owner=HeaderColumn(_O.owner, order=(UNCLAIMED_OWNER,)),
    synthetic_corp=HeaderColumn(_O.synthetic_corp, order=tuple(SYNTHETIC_CORP_OPTIONS)),
    order_kind=HeaderColumn(_O.order_kind, order=tuple(ORDER_KIND_OPTIONS)),
    supply_mode=HeaderColumn(_O.supply_mode, order=tuple(SUPPLY_MODE_OPTIONS)),
    eng_type=csv_column(_O.eng_type, tuple(ENG_TYPE_OPTIONS)),
    eng_method=csv_column(_O.eng_method, tuple(ENG_METHOD_OPTIONS)),
    flow_has_cell=HeaderColumn(
        _O.flow_has_cell,
        "multi",
        match=_flow_has_cell_match,
        values=_flow_has_cell_values,
        blank=false(),
    ),
)
HEADER_COLUMNS.pop(SYNTHESIS_REMARK_FIELD, None)
# 待测视图子弹窗的计数：在状态列取值之外再按亲和力×流式组合计数，只供取值，不参与表头筛选和排序
STATUS_BREAKDOWN_FIELD = "status_breakdown"
VALUE_COLUMNS: dict[str, HeaderColumn] = {
    **HEADER_COLUMNS,
    STATUS_BREAKDOWN_FIELD: replace(HEADER_COLUMNS["status"], values=partial(_status_values, combos=True)),
}


def asks_for_cancelled(payload: dict[str, Any]) -> bool:
    """只有显式选值或勾回默认未选的「已取消」才纳入；排除其他状态不算。"""
    if STATUS_CANCELLED in filter_terms(payload.get("status")):
        return True
    raw_filters = payload.get("field_filters")
    if not isinstance(raw_filters, list):
        return False
    for item in raw_filters:
        if not isinstance(item, dict) or str(item.get("field") or "").strip() != "status":
            continue
        if STATUS_CANCELLED in filter_terms(item.get("values")):
            return True
        if STATUS_CANCELLED in filter_terms(item.get("include")):
            return True
    return False


def _flow_pending_locked(data: dict[str, Any] | None) -> bool:
    """流式待检测页的锁。只认明确的真值，合成与验证的普通列表不带这个条件。"""
    value = (data or {}).get("flow_pending")
    if value is True or value == 1:
        return True
    return isinstance(value, str) and value.strip().lower() in {"1", "true", "yes"}


def _apply_list_filters(
    stmt,
    data: dict[str, Any],
    *,
    apply_view: bool = True,
    apply_quick: bool = True,
    db: Session | None = None,
    header_except: str | None = None,
    status_options: bool = False,
):
    filters = []
    view_group = str(data.get("view_group") or "").strip()
    # 旧的 cancelled 视图等价于只看已取消，统计也遵守。状态菜单需列出可勾回的选项。
    if view_group == "cancelled":
        filters.append(DiscoverySynthesisOrder.status == STATUS_CANCELLED)
    elif not status_options and not asks_for_cancelled(data):
        filters.append(DiscoverySynthesisOrder.status != STATUS_CANCELLED)
    keyword = str(data.get("keyword") or "").strip()
    if keyword:
        like = f"%{keyword}%"
        filters.append(
            or_(
                DiscoverySynthesisOrder.synthesis_order_id.like(like),
                DiscoverySynthesisOrder.order_no.like(like),
                DiscoverySynthesisOrder.tracking_number.like(like),
                DiscoverySynthesisOrder.synthesis_code.like(like),
                DiscoverySynthesisOrder.batch_label.like(like),
                DiscoverySynthesisOrder.target_name.like(like),
                DiscoverySynthesisOrder.project_code.like(like),
                DiscoverySynthesisOrder.experiment_id.like(like),
                DiscoverySynthesisOrder.owner.like(like),
                DiscoverySynthesisOrder.pm.like(like),
                DiscoverySynthesisOrder.flow_note.like(like),
                DiscoverySynthesisOrder.report_reason.like(like),
                DiscoverySynthesisOrder.remark.like(like),
            )
        )

    target_clause = _target_clause(db, data.get("target_name"))
    if target_clause is not None:
        filters.append(target_clause)

    order_no_clause = _code_search_clause(DiscoverySynthesisOrder.order_no, data.get("order_no"))
    if order_no_clause is not None:
        filters.append(order_no_clause)

    syn_code_clause = _code_search_clause(
        DiscoverySynthesisOrder.synthesis_code, data.get("synthesis_code")
    )
    if syn_code_clause is not None:
        filters.append(syn_code_clause)

    batch_label_clause = _code_search_clause(
        DiscoverySynthesisOrder.batch_label, data.get("batch_label")
    )
    if batch_label_clause is not None:
        filters.append(batch_label_clause)

    status_clause = _status_filter_clause(data)
    if status_clause is not None:
        filters.append(status_clause)

    priority_clause = combine_any(
        data.get("priority"),
        lambda val: DiscoverySynthesisOrder.priority == normalize_priority(val),
    )
    if priority_clause is not None:
        filters.append(priority_clause)

    kind_clause = combine_any(
        data.get("order_kind"),
        lambda val: DiscoverySynthesisOrder.order_kind == _normalize_order_kind(val),
    )
    if kind_clause is not None:
        filters.append(kind_clause)

    supply_clause = combine_any(
        data.get("supply_mode"),
        lambda val: DiscoverySynthesisOrder.supply_mode == _normalize_supply_mode(val),
    )
    if supply_clause is not None:
        filters.append(supply_clause)

    target_type_clause = combine_any(
        data.get("target_type"),
        lambda val: (
            and_(
                DiscoverySynthesisOrder.target_type.is_not(None),
                DiscoverySynthesisOrder.target_type != "",
                ~DiscoverySynthesisOrder.target_type.like("%分泌%"),
            )
            if str(val).strip() == "非分泌型"
            else DiscoverySynthesisOrder.target_type == str(val).strip()
        ),
    )
    if target_type_clause is not None:
        filters.append(target_type_clause)

    corp_clause = match_any(DiscoverySynthesisOrder.synthetic_corp, data.get("synthetic_corp"))
    if corp_clause is not None:
        filters.append(corp_clause)

    owner_clause = match_any(DiscoverySynthesisOrder.owner, data.get("owner"))
    if owner_clause is not None:
        filters.append(owner_clause)

    pm_clause = match_any(DiscoverySynthesisOrder.pm, data.get("pm"))
    if pm_clause is not None:
        filters.append(pm_clause)

    sender_clause = match_any(DiscoverySynthesisOrder.order_sender, data.get("order_sender"))
    if sender_clause is not None:
        filters.append(sender_clause)

    aff_owner_terms = filter_terms(data.get("affinity_owner"))
    if aff_owner_terms:
        filters.append(or_(*[csv_token_clause(DiscoverySynthesisOrder.affinity_owner, t) for t in aff_owner_terms]))

    rechoose_clause = match_any(DiscoverySynthesisOrder.is_rechoose, data.get("is_rechoose"))
    if rechoose_clause is not None:
        filters.append(rechoose_clause)

    study_clause = match_any(DiscoverySynthesisOrder.study_type, data.get("study_type"))
    if study_clause is not None:
        filters.append(study_clause)

    aff_res_clause = combine_any(
        data.get("affinity_result"),
        lambda val: DiscoverySynthesisOrder.affinity_result == _normalize_affinity_result(val),
    )
    if aff_res_clause is not None:
        filters.append(aff_res_clause)

    for csv_key in ("mouse_strain", "selection_method", "eng_type", "eng_method"):
        tokens = split_code_tokens(data.get(csv_key))
        if tokens:
            col = getattr(DiscoverySynthesisOrder, csv_key)
            filters.append(or_(*[csv_token_clause(col, item) for item in tokens]))

    p_tokens = split_code_tokens(data.get("project_code"))
    if len(p_tokens) == 1:
        like_p = f"%{p_tokens[0]}%"
        filters.append(
            or_(
                DiscoverySynthesisOrder.project_code.like(like_p),
                DiscoverySynthesisOrder.experiment_id.like(like_p),
            )
        )
    elif len(p_tokens) > 1:
        filters.append(
            or_(
                DiscoverySynthesisOrder.project_code.in_(p_tokens),
                DiscoverySynthesisOrder.experiment_id.in_(p_tokens),
            )
        )

    for text_field in (
        "flow_note",
        "report_reason",
        "remark",
    ):
        clause = _contains_filter(getattr(DiscoverySynthesisOrder, text_field), data.get(text_field))
        if clause is not None:
            filters.append(clause)

    for date_col, start_key, end_key in (
        (DiscoverySynthesisOrder.synthetic_date, "synthetic_date_start", "synthetic_date_end"),
        (DiscoverySynthesisOrder.arrival_date, "arrival_date_start", "arrival_date_end"),
        (DiscoverySynthesisOrder.flow_date, "flow_date_start", "flow_date_end"),
        (DiscoverySynthesisOrder.affinity_date, "affinity_date_start", "affinity_date_end"),
    ):
        s_raw = data.get(start_key)
        e_raw = data.get(end_key)
        if s_raw not in (None, ""):
            filters.append(date_col >= normalize_date(s_raw))
        if e_raw not in (None, ""):
            filters.append(date_col <= normalize_date(e_raw))

    filters.extend(
        header_filter_clauses(
            db,
            HEADER_COLUMNS,
            data.get("field_filters"),
            except_field=header_except,
        )
    )

    if apply_view:
        if view_group == "wait_order":
            filters.append(DiscoverySynthesisOrder.status == STATUS_WAIT_ORDER)
        elif view_group == "synthesizing":
            filters.append(DiscoverySynthesisOrder.status == STATUS_SYNTHESIZING)
        elif view_group == "assay":
            filters.append(
                DiscoverySynthesisOrder.status.in_(
                    (STATUS_WAIT_ASSAY, STATUS_ASSAYING)
                )
            )
        elif view_group == "completed":
            filters.append(DiscoverySynthesisOrder.status == STATUS_COMPLETED)
        elif view_group == "engineering":
            filters.append(DiscoverySynthesisOrder.order_kind == ORDER_KIND_ENGINEERING)

    if apply_quick:
        quick_filter = str(data.get("quick_filter") or "").strip()
        if quick_filter == "unassigned":
            filters.append(_unassigned_clause())
        elif quick_filter == "has_drift":
            filters.append(_has_drift_clause(db))

    if _flow_pending_locked(data):
        filters.append(DiscoverySynthesisOrder.flow_status.in_(tuple(FLOW_PAGE_LIST_STATUSES)))

    if filters:
        return stmt.where(*filters)
    return stmt


_AFFINITY_EPOCH = literal("1000-01-01 00:00:00")


def _latest_affinity_file(kind: str, column):
    return (
        select(func.max(column))
        .where(
            DiscoverySynthesisFile.order_id == DiscoverySynthesisOrder.id,
            DiscoverySynthesisFile.file_kind == kind,
        )
        .correlate(DiscoverySynthesisOrder)
        .scalar_subquery()
    )


def _later(left, right):
    return case((left >= right, left), else_=right)


def _affinity_recency_clauses():
    """流式待检测没指定列排序时：最近做了亲和力的在最前。

    近不近看三样里最晚的：亲和力结果上传时间、亲和力日期、新写上日期的时刻。
    没有日期也没传过亲和力结果的排在后面。合成与验证的默认顺序不走这里。
    """
    # 都收成 YYYY-MM-DD[ HH:MM:SS] 再比。日期列没有时刻，字符串序仍是日历先后；同一天里上传时间更长，排在日期前面。
    upload_at = func.coalesce(
        cast(
            _latest_affinity_file(affinity_files.AFFINITY_RESULT_KIND, DiscoverySynthesisFile.created_at),
            String,
        ),
        _AFFINITY_EPOCH,
    )
    touch_at = func.coalesce(
        cast(
            _latest_affinity_file(affinity_files.AFFINITY_TOUCH_KIND, DiscoverySynthesisFile.created_at),
            String,
        ),
        _AFFINITY_EPOCH,
    )
    date_at = func.coalesce(cast(DiscoverySynthesisOrder.affinity_date, String), _AFFINITY_EPOCH)
    # 日期列和空字符串比，MySQL 会报 Incorrect DATE value。空白只认 NULL。
    has_date = DiscoverySynthesisOrder.affinity_date.is_not(None)
    has_result = _latest_affinity_file(
        affinity_files.AFFINITY_RESULT_KIND, DiscoverySynthesisFile.created_at
    ).is_not(None)
    in_front = or_(has_date, has_result)
    recency = _later(_later(upload_at, touch_at), date_at)
    action_id = _later(
        func.coalesce(
            _latest_affinity_file(affinity_files.AFFINITY_RESULT_KIND, DiscoverySynthesisFile.id),
            0,
        ),
        func.coalesce(
            _latest_affinity_file(affinity_files.AFFINITY_TOUCH_KIND, DiscoverySynthesisFile.id),
            0,
        ),
    )
    return (
        case((in_front, 0), else_=1),
        case((in_front, recency), else_=None).desc(),
        case((in_front, action_id), else_=0).desc(),
        DiscoverySynthesisOrder.id.desc(),
    )


def _synthesis_target_order():
    """同名记录相邻，组内先列有发货日期的，再按合成日期、ID 倒序。"""
    name = func.coalesce(func.trim(DiscoverySynthesisOrder.target_name), "")
    return (
        case((name == "", 1), else_=0),
        name.asc(),
        case((DiscoverySynthesisOrder.arrival_date.is_not(None), 0), else_=1),
        case((DiscoverySynthesisOrder.synthetic_date.is_not(None), 0), else_=1),
        DiscoverySynthesisOrder.synthetic_date.desc(),
        DiscoverySynthesisOrder.id.desc(),
    )


def _flow_pending_order():
    """没点列头时：已完成永远在最后。没完成的按靶点归在一起。

    没有流式日期的算没检测。同一靶点里，这些按发货日期从早到晚排在前面；
    没有发货日期的不插到有发货日期的前面；已经写了流式日期但还没完成的再往后。
    发货日期只用 arrival_date。日期只认 NULL，不和空字符串比，也不 CAST 成 DATETIME。
    """
    status = DiscoverySynthesisOrder.flow_status
    finished = status.in_(tuple(FLOW_PAGE_FINISHED))
    no_flow_date = DiscoverySynthesisOrder.flow_date.is_(None)
    has_arrival = DiscoverySynthesisOrder.arrival_date.is_not(None)
    # 0 没检测且有发货日期，1 没检测但没有发货日期，2 已写流式日期但还没完成。
    stage = case(
        (and_(no_flow_date, has_arrival), 0),
        (no_flow_date, 1),
        else_=2,
    )
    arrival_key = case(
        (and_(not_(finished), no_flow_date, has_arrival), DiscoverySynthesisOrder.arrival_date),
        else_=None,
    )
    return (
        case((finished, 1), else_=0).asc(),
        DiscoverySynthesisOrder.target_name.asc(),
        stage.asc(),
        arrival_key.asc(),
        DiscoverySynthesisOrder.id.asc(),
    )


def _list_order(data: dict[str, Any] | None = None):
    payload = data or {}
    field = str(payload.get("sort_field") or "").strip()
    direction = str(payload.get("sort_dir") or "desc").strip().lower()
    spec = HEADER_COLUMNS.get(field)
    if spec is not None and direction in {"asc", "desc"}:
        return header_sort_clauses(spec, direction, DiscoverySynthesisOrder.id)
    if field == "sort_order":
        return list_order_clauses(
            field,
            DiscoverySynthesisOrder.sort_order,
            DiscoverySynthesisOrder.id,
        )
    if not field:
        if _flow_pending_locked(payload):
            return _flow_pending_order()
        return _synthesis_target_order()
    return list_order_clauses(
        field,
        DiscoverySynthesisOrder.sort_order,
        DiscoverySynthesisOrder.id,
    )


def _is_terminal(status: str | None) -> bool:
    return str(status or "").strip() in {STATUS_COMPLETED, STATUS_CANCELLED}


QUEUE_SPEC = QueueSpec(
    model=DiscoverySynthesisOrder,
    active_stmt=lambda: select(DiscoverySynthesisOrder).where(
        DiscoverySynthesisOrder.status.notin_(
            (STATUS_COMPLETED, STATUS_CANCELLED)
        )
    ),
    missing_message=MISSING_ROW,
    is_terminal_row=lambda _db, row: _is_terminal(row.status),
)


def settle_queue_after_sync(db: Session, *, queue_locked: bool = False) -> None:
    """外部同步可能把行改成终态：在队列锁内让终态出队并重编，与同步改动同一次提交。"""
    if not queue_locked:
        lock_workbench_queue(db, DiscoverySynthesisOrder)
    db.flush()
    for row in db.scalars(
        select(DiscoverySynthesisOrder).where(
            DiscoverySynthesisOrder.status.in_((STATUS_COMPLETED, STATUS_CANCELLED)),
            DiscoverySynthesisOrder.sort_order.is_not(None),
        )
    ).all():
        row.sort_order = None
    repack_queue(db, QUEUE_SPEC)


def _list_stats(db: Session, payload: dict[str, Any]) -> dict[str, int]:
    stmt = _apply_list_filters(
        select(
            func.count(),
            func.coalesce(
                func.sum(
                    case((DiscoverySynthesisOrder.status == STATUS_WAIT_ORDER, 1), else_=0)
                ),
                0,
            ),
            func.coalesce(
                func.sum(
                    case((DiscoverySynthesisOrder.status == STATUS_SYNTHESIZING, 1), else_=0)
                ),
                0,
            ),
            func.coalesce(
                func.sum(
                    case(
                        (
                            DiscoverySynthesisOrder.status.in_(
                                (STATUS_WAIT_ASSAY, STATUS_ASSAYING)
                            ),
                            1,
                        ),
                        else_=0,
                    )
                ),
                0,
            ),
            func.coalesce(
                func.sum(
                    case((DiscoverySynthesisOrder.status == STATUS_COMPLETED, 1), else_=0)
                ),
                0,
            ),
            func.coalesce(
                func.sum(
                    case(
                        (DiscoverySynthesisOrder.order_kind == ORDER_KIND_ENGINEERING, 1),
                        else_=0,
                    )
                ),
                0,
            ),
            func.coalesce(
                func.sum(
                    case((DiscoverySynthesisOrder.status == STATUS_CANCELLED, 1), else_=0)
                ),
                0,
            ),
            func.coalesce(func.sum(case((_unassigned_clause(), 1), else_=0)), 0),
            func.coalesce(func.sum(case((_has_drift_clause(db), 1), else_=0)), 0),
        ).select_from(DiscoverySynthesisOrder),
        payload,
        apply_view=False,
        apply_quick=False,
        db=db,
    )
    row = db.execute(stmt).one()
    return {
        "all": int(row[0] or 0),
        "wait_order": int(row[1] or 0),
        "synthesizing": int(row[2] or 0),
        "assay": int(row[3] or 0),
        "completed": int(row[4] or 0),
        "engineering": int(row[5] or 0),
        "cancelled": int(row[6] or 0),
        "unassigned": int(row[7] or 0),
        "has_drift": int(row[8] or 0),
    }


def _advance_passed_plan_dates(db: Session) -> None:
    """还是检测中、没有流式日期、计划日早于今天的，改成待做PPT。已取消和已有流式日期的不动。
    点过太阳的乌云单不拿旧计划日判断；有新日期时只看新日期。"""
    today = date.today().isoformat()
    repeat_plan = or_(
        DiscoverySynthesisOrder.flow_redetect.is_(True),
        DiscoverySynthesisOrder.flow_plan_history.is_not(None),
        DiscoverySynthesisOrder.flow_plan_date_next.is_not(None),
    )
    cloud = and_(
        repeat_plan,
        DiscoverySynthesisOrder.flow_date.is_(None),
        DiscoverySynthesisOrder.flow_status.in_(tuple(_CLOUD_NEXT_STATUSES)),
    )
    db.execute(
        update(DiscoverySynthesisOrder)
        .where(
            DiscoverySynthesisOrder.status != STATUS_CANCELLED,
            DiscoverySynthesisOrder.flow_status == FLOW_PAGE_RUNNING,
            DiscoverySynthesisOrder.flow_plan_date.is_not(None),
            DiscoverySynthesisOrder.flow_plan_date < today,
            DiscoverySynthesisOrder.flow_date.is_(None),
            ~cloud,
        )
        .values(flow_status=FLOW_PAGE_PPT, updated_at=datetime.now())
    )
    db.execute(
        update(DiscoverySynthesisOrder)
        .where(
            DiscoverySynthesisOrder.status != STATUS_CANCELLED,
            DiscoverySynthesisOrder.flow_status == FLOW_PAGE_RUNNING,
            DiscoverySynthesisOrder.flow_plan_date_next.is_not(None),
            DiscoverySynthesisOrder.flow_plan_date_next < today,
            DiscoverySynthesisOrder.flow_date.is_(None),
        )
        .values(flow_status=FLOW_PAGE_PPT, updated_at=datetime.now())
    )
    db.expire_all()


def get_list(db: Session, data: dict[str, Any]) -> dict[str, Any]:
    _advance_passed_plan_dates(db)
    payload = data or {}
    stmt = _apply_list_filters(select(DiscoverySynthesisOrder), payload, db=db)
    count_stmt = _apply_list_filters(
        select(func.count()).select_from(DiscoverySynthesisOrder),
        payload,
        db=db,
    )
    return paginate_select(
        db,
        stmt,
        count_stmt,
        payload,
        order_by=_list_order(payload),
        serialize_rows=lambda rows: serialize_orders(db, list(rows)),
        stats=_list_stats(db, payload),
    )


def get_column_values(db: Session, data: dict[str, Any]) -> dict[str, Any]:
    _advance_passed_plan_dates(db)
    if data.get("field") == STATUS_BREAKDOWN_FIELD:
        data = {key: value for key, value in data.items() if key not in {"status", "affinity_status", "flow_status"}}
    return header_column_values(
        db,
        VALUE_COLUMNS,
        data,
        lambda stmt, payload, field: _apply_list_filters(
            stmt,
            payload,
            db=db,
            header_except="status" if field == STATUS_BREAKDOWN_FIELD else field,
            status_options=field == "status",
        ),
        id_column=DiscoverySynthesisOrder.id,
    )


def search_recorded_targets(db: Session, keyword: str = "", limit: int = DEFAULT_RECORDED_TARGET_LIMIT) -> list[dict]:
    return recorded_target_search(
        db,
        select(DiscoverySynthesisOrder.target_name, DiscoverySynthesisOrder.target_codes),
        keyword,
        limit,
    )


def get_options(db: Session) -> dict[str, Any]:
    def distinct_values(column, presets: tuple[str, ...] = ()) -> list[str]:
        found: set[str] = set()
        for val in db.scalars(select(column).where(column.is_not(None)).distinct()).all():
            text = str(val or "").strip()
            if text:
                found.add(text)
        ordered = list(presets)
        extras = sorted(item for item in found if item not in set(presets))
        return [*ordered, *extras]

    def distinct_csv_tokens(column, presets: tuple[str, ...] = ()) -> list[str]:
        found: set[str] = set()
        for val in db.scalars(select(column).where(column.is_not(None)).distinct()).all():
            found.update(split_tokens(val))
        ordered = list(presets)
        extras = sorted(item for item in found if item not in set(presets))
        return [*ordered, *extras]

    def used_names(column, presets: tuple[str, ...] = ()) -> list[str]:
        counts: Counter[str] = Counter()
        rows = db.execute(select(column, func.count()).where(func.coalesce(column, "") != "").group_by(column))
        for raw, count in rows.all():
            for name in split_tokens(raw):
                counts[name] += count
        ordered = sorted(counts, key=lambda name: (-counts[name], name))
        return [*presets, *(name for name in ordered if name not in presets)]

    return {
        "statuses": list(STATUS_OPTIONS),
        "affinity_statuses": list(AFFINITY_STATUS_OPTIONS),
        "flow_statuses": list(FLOW_STATUS_OPTIONS),
        "priorities": list(PRIORITY_OPTIONS),
        "order_kinds": list(ORDER_KIND_OPTIONS),
        "supply_modes": list(SUPPLY_MODE_OPTIONS),
        "affinity_results": list(AFFINITY_RESULT_OPTIONS),
        "target_types": distinct_values(
            DiscoverySynthesisOrder.target_type, TARGET_TYPE_OPTIONS
        ),
        "mouse_strains": list(MOUSE_STRAIN_OPTIONS),
        "selection_methods": distinct_csv_tokens(
            DiscoverySynthesisOrder.selection_method, SELECTION_METHOD_OPTIONS
        ),
        "synthetic_corps": distinct_values(
            DiscoverySynthesisOrder.synthetic_corp, SYNTHETIC_CORP_OPTIONS
        ),
        "eng_types": distinct_csv_tokens(DiscoverySynthesisOrder.eng_type, ENG_TYPE_OPTIONS),
        "eng_methods": distinct_csv_tokens(DiscoverySynthesisOrder.eng_method, ENG_METHOD_OPTIONS),
        "owners": used_names(DiscoverySynthesisOrder.owner, (UNCLAIMED_OWNER,)),
        "pms": used_names(DiscoverySynthesisOrder.pm),
        "order_senders": used_names(DiscoverySynthesisOrder.order_sender),
        "affinity_owners": used_names(DiscoverySynthesisOrder.affinity_owner),
    }


def _infer_target_type(db: Session, target_codes: Any) -> str | None:
    codes = normalize_target_codes(target_codes, upper=True)
    if not codes:
        return None
    row = db.execute(
        select(Target.structural_properties, Target.structure_feature).where(
            Target.snum == codes[0]
        )
    ).first()
    return parse_target_structure(row[0], row[1])["label"] if row else None


def _is_transfection_order_no(value: Any) -> bool:
    return str(value or "").strip().upper().startswith(TRANSFECTION_ORDER_PREFIX)


def _copy_latest_flow_texts(db: Session, payload: dict[str, Any]) -> None:
    """新建工单带上最近一次写下的检测项目和肿瘤细胞系。已有工单不改。"""
    for key, column in (
        ("flow_detect_item", DiscoverySynthesisOrder.flow_detect_item),
        ("flow_tumor_line", DiscoverySynthesisOrder.flow_tumor_line),
    ):
        if str(payload.get(key) or "").strip():
            continue
        latest = db.scalar(
            select(column)
            .where(column.is_not(None), column != "")
            .order_by(DiscoverySynthesisOrder.updated_at.desc(), DiscoverySynthesisOrder.id.desc())
            .limit(1)
        )
        if latest:
            payload[key] = latest


def _sync_flow_recheck(row: DiscoverySynthesisOrder, payload: dict[str, Any]) -> None:
    """勾上写成未检测（重检），取消勾选回到未检测，备注不动。手选别的状态时把勾去掉。"""
    if "flow_recheck" in payload:
        if row.flow_recheck:
            row.flow_status = FLOW_PAGE_RECHECK
        elif row.flow_status == FLOW_PAGE_RECHECK:
            row.flow_status = FLOW_PAGE_UNCHECKED
        return
    if "flow_status" not in payload:
        return
    row.flow_recheck = row.flow_status == FLOW_PAGE_RECHECK


_CELL_LINE_FIELDS = ("transient_cell_line", "tumor_cell_line")


def _normalize_cell_line(field: str, value: Any) -> str | None:
    """一行一个。空行丢掉，换行拼进现有列，超过长度整次拒绝，不截断。"""
    spec = FIELDS[field]
    text = clean_field_text(value, keep_breaks=True)
    joined = "\n".join(line.strip() for line in text.split("\n") if line.strip())
    if not joined:
        return None
    limit = spec.max_length or 200
    if len(joined) > limit:
        raise ValueError(f"{spec.label}不能超过 {limit} 个字符")
    return joined


def _can_write_cell_line(
    row: DiscoverySynthesisOrder,
    field: str,
    scopes: frozenset[str],
    actor_person: str | None,
) -> bool:
    if field not in _CELL_LINE_FIELDS:
        return False
    if "full" in scopes or "cell_line" in scopes:
        return True
    if "pm" in scopes and field in PM_EDIT_FIELDS and pm_owns_row(row, actor_person):
        return True
    return _eng_covers(row, scopes) and field in ENG_EDIT_FIELDS


def _propagate_cell_line(
    db: Session,
    row: DiscoverySynthesisOrder,
    payload: dict[str, Any],
    scopes: frozenset[str],
    actor_person: str | None,
) -> None:
    """这一格提交后，靶点名称去掉首尾空白后相同的其他工单只改这一格。空靶点不互相带。改不了的跳过。"""
    fields = [key for key in _CELL_LINE_FIELDS if key in payload]
    if not fields:
        return
    target = str(row.target_name or "").strip()
    if not target:
        return
    clause = func.trim(DiscoverySynthesisOrder.target_name) == target
    if row.id is not None:
        clause = and_(clause, DiscoverySynthesisOrder.id != row.id)
    others = db.scalars(select(DiscoverySynthesisOrder).where(clause)).all()
    for other in others:
        for field in fields:
            if not _can_write_cell_line(other, field, scopes, actor_person):
                continue
            value = getattr(row, field)
            if getattr(other, field) == value:
                continue
            setattr(other, field, value)


def _apply_cloud_next_status(row: DiscoverySynthesisOrder) -> None:
    """乌云之后只按新日期判。空着保持流式待检测。早于今天是待做PPT，今天及以后是检测中。"""
    nxt = str(row.flow_plan_date_next or "").strip()[:10]
    if not nxt:
        row.flow_status = FLOW_STATUS_WAIT
        return
    row.flow_status = FLOW_PAGE_PPT if nxt < date.today().isoformat() else FLOW_PAGE_RUNNING
    row.flow_recheck = False


def _apply_flow_plan_date_rules(row: DiscoverySynthesisOrder, payload: dict[str, Any]) -> None:
    """重检时保留历史计划。没手选状态时，改计划日期或流式日期按五态写 flow_status。
    已经是需重检时，只改计划日期不离开；写入非空流式日期才离开，写成已完成。
    其余：有流式日期是已完成；没有流式日期且计划日早于今天是待做PPT（今天不算过了）；
    计划日是今天或以后是检测中；两个日期都空是未检测。手选的 flow_status 不覆盖。
    点过太阳且还没有新的流式日期时，不拿旧计划日改状态；只在写入新日期后按新的那天重判。"""
    if row.status == STATUS_CANCELLED:
        return
    if "flow_recheck" in payload and row.flow_recheck:
        return
    if "flow_status" in payload:
        return
    leaving = "flow_date" in payload and bool(str(row.flow_date or "").strip())
    if not leaving and row.flow_status != FLOW_PAGE_NEED_RECHECK and _cloud_next_row(row):
        if "flow_plan_date_next" in payload:
            _apply_cloud_next_status(row)
        return
    if "flow_plan_date" not in payload and "flow_date" not in payload:
        return
    if str(row.flow_status or "") == FLOW_PAGE_NEED_RECHECK:
        if "flow_date" in payload and str(row.flow_date or "").strip():
            row.flow_status = FLOW_PAGE_DONE
            row.flow_recheck = False
        return
    flow_date = str(row.flow_date or "").strip()
    plan = str(row.flow_plan_date or "").strip()[:10]
    if flow_date:
        row.flow_status = FLOW_PAGE_DONE
        row.flow_recheck = False
        return
    if plan:
        row.flow_status = FLOW_PAGE_PPT if plan < date.today().isoformat() else FLOW_PAGE_RUNNING
        row.flow_recheck = False
        return
    row.flow_status = FLOW_PAGE_UNCHECKED
    row.flow_recheck = False


_STRATEGY_LEADING = "".join(chr(code) for code in range(0x21))
_FORBIDDEN_STRATEGY_PREFIXES = ("javascript:", "data:", "vbscript:")


def _clean_strategy_url(value: Any) -> str | None:
    """去掉首尾空白后原样保存。空存 NULL。不限协议，不补 https。javascript、data、vbscript 拒绝。"""
    if value is None:
        return None
    text = str(value).strip()
    if not text:
        return None
    field = FIELDS["strategy_url"]
    if field.max_length and len(text) > field.max_length:
        raise ValueError(f"{field.label}不能超过 {field.max_length} 个字符")
    folded = text.replace("\t", "").replace("\n", "").replace("\r", "").lstrip(_STRATEGY_LEADING).lower()
    if folded.startswith(_FORBIDDEN_STRATEGY_PREFIXES):
        raise ValueError(f"{field.label}不能使用 javascript、data 或 vbscript")
    return text


def _apply_fields(
    row: DiscoverySynthesisOrder,
    data: dict[str, Any],
) -> None:
    prev_shipping_key = (row.order_no, row.synthetic_corp, row.supply_mode)
    prev_order_no = row.order_no
    for field, spec in FIELDS.items():
        if field not in data:
            continue
        raw = data.get(field)
        if field == "status":
            value: Any = _normalize_status(raw)
        elif field == "affinity_status":
            value = _normalize_affinity_status(raw)
        elif field == "flow_status":
            value = _normalize_flow_status(raw)
        elif field == "flow_recheck":
            value = _normalize_flow_recheck(raw)
        elif field == "flow_redetect":
            value = _normalize_flow_redetect(raw)
        elif field == "flow_has_cell":
            value = _normalize_flow_has_cell(raw)
        elif field == "priority":
            value = normalize_priority(raw)
        elif field == "sort_order":
            if raw in (None, "", "-"):
                continue
            value = normalize_positive_int(raw, "排序必须是正整数")
        elif field == "order_kind":
            value = _normalize_order_kind(raw)
        elif field == "supply_mode":
            value = _normalize_supply_mode(raw)
        elif field == "affinity_result":
            value = _normalize_affinity_result(raw)
        elif field == "target_color":
            value = _normalize_target_color(raw)
        elif field in _CELL_LINE_FIELDS:
            value = _normalize_cell_line(field, raw)
        elif field == "strategy_url":
            if row.order_kind != ORDER_KIND_ENGINEERING:
                continue
            value = _clean_strategy_url(raw)
        elif field == "is_rechoose":
            value = normalize_choice(raw, RECHOOSE_OPTIONS, "是否补挑", nullable=True)
        elif field == "target_codes":
            value = normalize_target_codes(raw, upper=True)
        elif field in CSV_JOINED_OPTIONS:
            value = _normalize_csv_joined(field, raw)
        else:
            value = clean_field(spec, raw, keep_breaks=field in BREAK_FIELDS)
        setattr(row, field, value)

    if "flow_date" in data and str(row.flow_date or "").strip() and "flow_redetect" not in data:
        row.flow_redetect = None

    if "affinity_date" in data and not row.affinity_date and "affinity_result" not in data:
        row.affinity_result = None

    _sync_flow_recheck(row, data)
    _apply_flow_plan_date_rules(row, data)

    if prev_shipping_key != (row.order_no, row.synthetic_corp, row.supply_mode):
        row.reset_shipping()
    elif row.shipping_date:
        row.arrival_date = row.shipping_date

    if row.order_no != prev_order_no:
        if _is_transfection_order_no(prev_order_no):
            raise ValueError("订单号是转染与表达交接时写入的转染工单号，不能修改")
        if _is_transfection_order_no(row.order_no):
            raise ValueError(f"{TRANSFECTION_ORDER_PREFIX} 开头的订单号只能由转染与表达交接写入")

    methods = split_tokens(row.selection_method)
    if "selection_method" in data and RECHOOSE_TOKEN in methods:
        row.selection_method = join_tokens([m for m in methods if m != RECHOOSE_TOKEN], SELECTION_METHOD_OPTIONS)
        if "is_rechoose" not in data:
            row.is_rechoose = "是"

    # 订单号决定关联哪笔 One 订单；工单批次、送测转码允许与 One 不一致，改了不解除关联。
    if row.source_one_id is not None and "order_no" in data and row.order_no != prev_order_no:
        row.source_one_type = None
        row.source_one_id = None
        row.order_sender = None
        if not any((row.order_no, row.synthesis_code, row.batch_label)):
            row.source_snapshot = None


def save(
    db: Session,
    data: dict[str, Any],
    created_by: str | None = None,
    *,
    commit: bool = True,
    lock_queue: bool = True,
    scopes: frozenset[str] = frozenset({"full"}),
    require_fields: bool = False,
    confirm_complete: bool = True,
) -> dict[str, Any]:
    payload = dict(data or {})
    payload.pop("synthesis_order_id", None)
    expected = payload.pop("_expected", None)
    row_id = parse_row_id(payload.get("id"))
    if payload.get("id") not in (None, "") and row_id is None:
        raise ValueError("合成与验证记录 ID 不正确")

    actor_person = clean_actor_person_name(created_by)
    is_new = row_id is None
    writable_keys = {key for key in payload if key in FIELDS}
    eng_keys: set[str] = set()
    remark_only_write = (not is_new) and writable_keys == {SYNTHESIS_REMARK_FIELD}
    if "full" not in scopes and not remark_only_write:
        if is_new and not scopes.intersection({"pm", "eng"}):
            raise ForbiddenError("当前权限不能新建合成与验证工单")
        allowed_fields: set[str] = set()
        for scope, fields in SCOPE_EDIT_FIELDS.items():
            if scope in scopes:
                allowed_fields.update(fields)
        if scopes:
            allowed_fields.add(SYNTHESIS_REMARK_FIELD)
        if ASSAY_SCOPES <= scopes and not is_new:
            allowed_fields.add("status")
        if not allowed_fields:
            raise ForbiddenError("没有权限编辑合成与验证工单")
        if writable_keys - allowed_fields:
            raise ForbiddenError("当前权限不可修改该字段")
        if is_new and clean_text(FIELDS["owner"], payload.get("owner")):
            raise ForbiddenError("负责人需通过认领设置")

    if lock_queue and (is_new or QUEUE_LOCK_FIELDS.intersection(payload)):
        lock_workbench_queue(db, DiscoverySynthesisOrder)

    if is_new:
        row = DiscoverySynthesisOrder(
            synthesis_order_id=next_synthesis_order_id(db),
            status=STATUS_WAIT_ORDER,
            priority=DEFAULT_PRIORITY,
            sort_order=None,
            order_kind=ORDER_KIND_NORMAL,
            supply_mode=SUPPLY_MODE_ARRIVAL,
            created_by=(created_by or "").strip() or None,
        )
        db.add(row)
        previous_sort = None
        previous_priority = DEFAULT_PRIORITY
    else:
        row = (
            db.scalar(
                select(DiscoverySynthesisOrder)
                .where(DiscoverySynthesisOrder.id == row_id)
                .with_for_update()
            )
            if expected is not None
            else db.get(DiscoverySynthesisOrder, row_id)
        )
        if not row:
            raise NotFoundError(MISSING_ROW)
        if "full" not in scopes and not remark_only_write:
            pm_fields: frozenset[str] = frozenset()
            if "pm" in scopes:
                pm_fields = PM_EDIT_FIELDS if pm_owns_row(row, actor_person) else frozenset({"owner"})
            pm_keys = writable_keys & pm_fields
            if _eng_covers(row, scopes):
                eng_keys = (writable_keys - pm_keys) & ENG_EDIT_FIELDS
            assay_keys = set()
            if "affinity" in scopes:
                assay_keys |= AFFINITY_EDIT_FIELDS
            if "flow" in scopes:
                assay_keys |= FLOW_EDIT_FIELDS
            cell_line_keys = writable_keys & CELL_LINE_EDIT_FIELDS if "cell_line" in scopes else set()
            if ASSAY_SCOPES <= scopes and "status" in writable_keys - eng_keys:
                next_status = _normalize_status(payload["status"])
                # VHH 工单把原状态原样再存一次不算改状态，不要拦。
                vhh_unchanged = next_status == str(row.status or "") and is_vhh_sequence_eng(
                    _vhh_eng_value(row, payload)
                )
                back_to_assay = row.status == STATUS_COMPLETED and next_status == STATUS_WAIT_ASSAY
                to_cancelled = row.status != STATUS_CANCELLED and next_status == STATUS_CANCELLED
                if not vhh_unchanged and not (back_to_assay or to_cancelled):
                    raise ForbiddenError(ASSAY_MAIN_STATUS_MESSAGE)
                assay_keys.add("status")
            denied = writable_keys - pm_keys - eng_keys - assay_keys - cell_line_keys - {SYNTHESIS_REMARK_FIELD}
            if denied:
                pm_denied = "pm" in scopes and denied <= PM_EDIT_FIELDS
                raise ForbiddenError(pm_ownership_message(row) if pm_denied else ENG_ROW_MESSAGE)
            if "owner" in payload:
                cur_owner = str(row.owner or "").strip()
                next_owner = clean_text(FIELDS["owner"], payload.get("owner")) or ""
                if next_owner != cur_owner:
                    _check_pm_owner_change(row, cur_owner, next_owner, actor_person)
        check_expected(
            _expected_row_values(row, scopes),
            expected,
            fields=FIELDS,
        )
        previous_sort = queued_sort(row.sort_order)
        previous_priority = row.priority

    vhh = (not is_new) and is_vhh_sequence_eng(_vhh_eng_value(row, payload))
    if vhh:
        _reject_vhh_status_writes(row, payload)
    if "affinity_status" in payload or "flow_status" in payload:
        if is_new:
            raise ValueError("请先创建工单，再修改实验状态")
        if row.status == STATUS_CANCELLED:
            raise ValueError("已取消工单不可修改实验状态")
        # 没改子状态，或 VHH 这三项允许的写入，不按「已完成不能改实验状态」拒绝。
        if (
            row.status == STATUS_COMPLETED
            and "status" not in payload
            and not vhh
            and not _page_flow_write(payload)
        ):
            raise ValueError(COMPLETED_ASSAY_MESSAGE)
        if not vhh:
            _validate_assay_status_edits(
                row, payload, can_close_with_reason="full" in scopes or ASSAY_SCOPES <= scopes
            )
    if not is_new and row.status == STATUS_CANCELLED and "flow_recheck" in payload:
        raise ValueError("已取消工单不可修改实验状态")

    previous_target_type = (row.target_type or "").strip()
    previous_owner = row.owner
    previous_status = row.status
    previous_affinity_date = "" if is_new else str(row.affinity_date or "").strip()
    had_reason = bool(str(row.report_reason or "").strip())
    if is_new:
        _copy_latest_flow_texts(db, payload)
    else:
        _begin_flow_recheck(row, payload)
        _redirect_cloud_plan_write(row, payload)
        _reject_locked_flow_plan_date(row, payload)
    _apply_fields(row, payload)
    _touch_owner_claim(row, previous_owner)
    # 只替亲和力实验员补空的亲和力人员，管理员改状态不会把自己加进去
    if (
        actor_person
        and "affinity" in scopes
        and "full" not in scopes
        and "affinity_owner" not in payload
        and not row.affinity_owner
        and (
            ("affinity_date" in payload and row.affinity_date)
            or ("affinity_status" in payload and row.affinity_status == AFFINITY_STATUS_ASSAYING)
        )
    ):
        row.affinity_owner = actor_person
    if "target_codes" in payload and "target_type" not in payload:
        row.target_type = _infer_target_type(db, row.target_codes)
    shape = assay_shape(row.target_type)
    only = effective_assay_only(row)
    vhh_choice = (
        vhh
        and bool(_VHH_STATUS_FIELDS.intersection(payload))
        and not _sun_redetect_payload(payload)
    )
    if vhh_choice:
        # 不补另一项子状态，也不让自动推导把刚写上的三项改掉。
        _keep_vhh_choice(row, payload, previous_status)
    elif "status" in payload and row.status in {STATUS_WAIT_ASSAY, STATUS_ASSAYING}:
        # 手动进入检测阶段时两项实验从待测开始，之后改订单号、One 回填等不会退回合成阶段；
        # 从已完成打回即重做，两项一并回到待测（不做的那项保留），日期和人员留作记录。
        # 交接指定只做一项时，被藏起的那项不补成待检测，也不写成不适用。
        reopen = previous_status == STATUS_COMPLETED
        if shape == "multipass":
            row.affinity_status = AFFINITY_STATUS_NOT_REQUIRED
        elif only == "流式":
            if not row.affinity_status or row.affinity_status == AFFINITY_STATUS_WAIT:
                row.affinity_status = None
        elif reopen or not row.affinity_status or row.affinity_status == AFFINITY_STATUS_NOT_REQUIRED:
            row.affinity_status = AFFINITY_STATUS_WAIT
        if shape == "secreted":
            row.flow_status = FLOW_STATUS_NOT_REQUIRED
        elif only == "亲和力":
            if not row.flow_status or row.flow_status == FLOW_STATUS_WAIT:
                row.flow_status = None
        elif not row.flow_status or (reopen and row.flow_status != FLOW_STATUS_NOT_REQUIRED):
            row.flow_status = FLOW_STATUS_WAIT
    if (
        not vhh_choice
        and not _page_flow_write(payload)
        and "status" not in payload
        and (is_new or AUTO_STATUS_FIELDS.intersection(payload))
    ):
        changed = set(payload) - {"target_type"}
        if shape != assay_shape(previous_target_type):
            # 只有要不要做亲和力或流式变了才算靶点类型变化
            changed.add("target_type")
        reason_added = not had_reason and bool(str(row.report_reason or "").strip())
        sync_derived_statuses(row, changed_fields=changed, reason_added=reason_added)
    if "full" not in scopes and not is_engineering_row(row) and (
        eng_keys or (
            is_new
            and (
                "pm" not in scopes
                or (writable_keys & ENG_EDIT_FIELDS) - PM_EDIT_FIELDS - {SYNTHESIS_REMARK_FIELD}
            )
        )
    ):
        raise ForbiddenError(ENG_ROW_MESSAGE)

    eng_create = is_new and "full" not in scopes and _eng_covers(row, scopes)
    if eng_create:
        row.order_sender = (created_by or "").strip()[:128] or None
    if is_new and is_engineering_row(row) and not row.synthetic_corp:
        row.synthetic_corp = INTERNAL_CORP
    if actor_person and is_new and "full" not in scopes and not (eng_create and row.pm):
        row.pm = actor_person
    elif actor_person and not row.pm and (
        (is_new and row.order_kind == ORDER_KIND_ENGINEERING)
        or payload.get("order_kind") == ORDER_KIND_ENGINEERING
    ):
        row.pm = actor_person
    if is_new and require_fields:
        missing = _missing_create_fields(row, payload)
        if missing:
            raise ValueError(f"请先填写必填项：{'、'.join(missing)}")
    if (
        not (confirm_complete or is_new or "status" in payload)
        and previous_status != STATUS_COMPLETED
        and row.status == STATUS_COMPLETED
    ):
        raise CompletionConfirmRequired(_completion_confirm_message(row, scopes))

    written_affinity_date = str(row.affinity_date or "").strip()
    if "affinity_date" in payload and written_affinity_date and written_affinity_date != previous_affinity_date:
        affinity_files.stamp_affinity_touch(db, row)

    apply_queue(
        db,
        QUEUE_SPEC,
        row,
        previous_sort=previous_sort,
        previous_priority=previous_priority,
        target_sort=queued_sort(payload.get("sort_order")),
        is_new=is_new,
    )
    _propagate_cell_line(db, row, payload, scopes, actor_person)

    if commit:
        db.commit()
        db.refresh(row)
    else:
        db.flush()
    return serialize_order(row)


def save_batch(
    db: Session,
    data: dict[str, Any],
    created_by: str | None = None,
    *,
    scopes: frozenset[str] = frozenset({"full"}),
    require_fields: bool = False,
    confirm_complete: bool = True,
) -> dict[str, Any]:
    items, row_ids = parse_batch_items(
        data.get("items"),
        invalid_id_message="合成与验证记录 ID 不正确",
        duplicate_message="批量保存包含重复的记录",
        allow_empty=False,
        empty_message="批量保存数据格式不正确",
    )
    needs_lock = any(
        parse_row_id(item.get("id")) is None or QUEUE_LOCK_FIELDS.intersection(item)
        for item in items
    )
    if needs_lock:
        lock_workbench_queue(db, DiscoverySynthesisOrder)
    rows_by_id = lock_rows_by_id(
        db,
        DiscoverySynthesisOrder,
        row_ids,
        missing_message=MISSING_ROW,
    )
    for item in items:
        row_id = parse_row_id(item.get("id"))
        expected = item.pop("_expected", None)
        if row_id is not None:
            check_expected(
                _expected_row_values(rows_by_id[row_id], scopes),
                expected,
                fields=FIELDS,
            )

    saved_ids = [
        int(
            save(
                db,
                item,
                created_by=created_by,
                commit=False,
                lock_queue=False,
                scopes=scopes,
                require_fields=require_fields,
                confirm_complete=confirm_complete,
            )["id"]
        )
        for item in items
    ]
    db.commit()
    rows = [row for row in (db.get(DiscoverySynthesisOrder, row_id) for row_id in saved_ids) if row]
    return {"items": serialize_orders(db, rows)}


def claim_order(
    db: Session,
    row_id: int,
    actor_name: str | None,
    *,
    scopes: frozenset[str] = frozenset({"full"}),
) -> dict[str, Any]:
    """全部编辑权限在空白与「无人问津」间切换（开放/撤回认领）；PM 认领「无人问津」或在 7 天内退回本人批次，
    没有负责人也没有 PM 的批次认领为 PM。"""
    row = db.get(DiscoverySynthesisOrder, int(row_id), with_for_update=True)
    if not row:
        raise NotFoundError(MISSING_ROW)
    cur_owner = str(row.owner or "").strip()
    if "full" in scopes:
        if cur_owner not in {"", UNCLAIMED_OWNER}:
            raise ValueError(f"该批次已由 {cur_owner} 负责，如需调整请直接修改负责人")
        row.owner = None if cur_owner else UNCLAIMED_OWNER
    else:
        person = clean_actor_person_name(actor_name)
        if not person:
            raise ValueError("无法识别当前认领人姓名")
        if cur_owner == UNCLAIMED_OWNER:
            row.owner = person
        elif cur_owner == person:
            if not _can_return_claim(row):
                raise ValueError(CLAIM_RETURN_EXPIRED_MESSAGE)
            row.owner = UNCLAIMED_OWNER
        elif not cur_owner:
            if str(row.pm or "").strip():
                raise ValueError("该批次尚未开放认领，标记为「无人问津」后才能认领")
            row.pm = person
        else:
            raise ValueError(f"该批次已被 {cur_owner} 认领，不可重复认领")
    _touch_owner_claim(row, cur_owner)
    db.commit()
    db.refresh(row)
    return serialize_order(row)


def delete(
    db: Session,
    row_id: int,
    *,
    scopes: frozenset[str] = frozenset({"full"}),
    actor_name: str | None = None,
) -> None:
    lock_workbench_queue(db, DiscoverySynthesisOrder)
    row = db.get(DiscoverySynthesisOrder, int(row_id))
    if not row:
        raise NotFoundError(MISSING_ROW)
    if row.source_one_id is not None:
        raise ValueError("该工单已关联 One 订单，不能删除；不再需要时请把状态改为「已取消」")
    error = _row_manage_error(row, scopes, clean_actor_person_name(actor_name))
    if error:
        raise ForbiddenError(error)
    if "full" not in scopes and not _eng_covers(row, scopes) and row.status != STATUS_WAIT_ORDER:
        raise ForbiddenError("PM 权限只能删除待下单状态的工单")
    order_no = str(row.order_no or "").strip()
    if _is_transfection_order_no(order_no):
        # 质粒转染交接写上的版布局挂在转染工单号下，合成单删掉后一起去掉，再交接才按当时的清单重写。
        for well in db.scalars(
            select(SynthesisSupernatantWell).where(
                SynthesisSupernatantWell.order_no.in_({order_no, order_no.lower(), order_no.upper()})
            )
        ).all():
            db.delete(well)
    from modules.discovery.synthesis_progress.affinity_files import remove_order_files, unlink_stored

    stored_paths = remove_order_files(db, int(row.id))
    db.delete(row)
    db.flush()
    repack_queue(db, QUEUE_SPEC)
    db.commit()
    unlink_stored(stored_paths)


def reorder(
    db: Session,
    moved_id: Any,
    target_id: Any,
    *,
    scopes: frozenset[str] = frozenset({"full"}),
    actor_name: str | None = None,
) -> dict[str, Any]:
    actor_person = clean_actor_person_name(actor_name)

    def _authorize(moved: DiscoverySynthesisOrder) -> None:
        error = _row_manage_error(moved, scopes, actor_person)
        if error:
            raise ForbiddenError(error)

    rows = reorder_queue(db, QUEUE_SPEC, moved_id, target_id, authorize=_authorize)
    return {"items": serialize_orders(db, rows)}


def adopt_source(
    db: Session,
    row_id: int,
    fields: list[str] | None = None,
) -> dict[str, Any]:
    target_fields = (
        [f for f in fields if f in DRIFT_COMPARE_FIELDS]
        if fields
        else list(DRIFT_COMPARE_FIELDS)
    )
    if not target_fields:
        raise ValueError("未指定可采用的来源字段")
    rederive = "order_no" in target_fields
    if rederive:
        lock_workbench_queue(db, DiscoverySynthesisOrder)
    row = db.get(DiscoverySynthesisOrder, int(row_id))
    if not row:
        raise NotFoundError(MISSING_ROW)
    snapshot = row.source_snapshot if isinstance(row.source_snapshot, dict) else {}
    if not snapshot:
        raise ValueError("该记录没有可用的外部来源快照")

    for field in target_fields:
        remote_val = snapshot.get(field)
        if remote_val in (None, ""):
            continue
        setattr(row, field, remote_val)

    if rederive:
        previous_sort = queued_sort(row.sort_order)
        sync_derived_statuses(row)
        apply_queue(
            db,
            QUEUE_SPEC,
            row,
            previous_sort=previous_sort,
            previous_priority=row.priority,
            is_new=False,
        )
    db.commit()
    db.refresh(row)
    return serialize_order(row)


_SIBLING_COPY_FIELDS = ("priority", "pm", "project_code", "experiment_id", "study_type", "mouse_strain")
_STRAIN_KEY_TAIL_RE = re.compile(r"(?:[SAPCDM]\d+|\d+)$")


def _strain_key(synthesis_code: Any) -> str:
    """送测转码去掉靶点段与批次后缀后的品系标记，如 20R430_RM_C_W_S1 -> RMCW。"""
    parts = str(synthesis_code or "").split("_", 1)
    if len(parts) < 2:
        return ""
    return _STRAIN_KEY_TAIL_RE.sub("", re.sub(r"[^A-Z0-9]", "", parts[1].upper()))


def _mouse_strain_guesser(db: Session):
    counts: dict[str, Counter] = defaultdict(Counter)
    rows = db.execute(
        select(DiscoverySynthesisOrder.synthesis_code, DiscoverySynthesisOrder.mouse_strain).where(
            DiscoverySynthesisOrder.synthesis_code.is_not(None),
            DiscoverySynthesisOrder.mouse_strain.is_not(None),
        )
    ).all()
    for code, strain in rows:
        key = _strain_key(code)
        if key and strain in MOUSE_STRAIN_OPTIONS:
            counts[key][strain] += 1

    def guess(synthesis_code: Any) -> str | None:
        hits = counts.get(_strain_key(synthesis_code))
        return hits.most_common(1)[0][0] if hits else None

    return guess


def _payload_from_snapshot(db: Session, snap: dict[str, Any], guess_strain) -> dict[str, Any]:
    """One 新订单建行时的字段：执行信息取 One，项目信息沿用同批次已有行，靶点优先取 One。"""
    payload = {f: snap[f] for f in SNAPSHOT_STORED_FIELDS if snap.get(f) not in (None, "")}
    clauses = [
        column == value
        for column, value in (
            (DiscoverySynthesisOrder.batch_label, snap.get("batch_label")),
            (DiscoverySynthesisOrder.synthesis_code, snap.get("synthesis_code")),
        )
        if value
    ]
    sibling = (
        db.scalars(
            select(DiscoverySynthesisOrder)
            .where(or_(*clauses))
            .order_by(DiscoverySynthesisOrder.id.desc())
            .limit(1)
        ).first()
        if clauses
        else None
    )
    if sibling is not None:
        for field in _SIBLING_COPY_FIELDS:
            value = getattr(sibling, field)
            if value not in (None, ""):
                payload[field] = value

    codes, name = parse_one_target(snap.get("task_target"), snap.get("task_projectcode"), snap.get("synthesis_code"))
    if codes:
        known = db.scalar(select(Target.name).where(Target.snum == codes[0])) if len(codes) == 1 else None
        payload["target_codes"] = codes
        if known or name:
            payload["target_name"] = (known or name)[: FIELDS["target_name"].max_length]
    elif sibling is not None and sibling.target_name:
        payload["target_name"] = sibling.target_name
        payload["target_codes"] = sibling.target_codes
        if sibling.target_type:
            payload["target_type"] = sibling.target_type
    elif name:
        payload["target_name"] = name[: FIELDS["target_name"].max_length]

    if not payload.get("mouse_strain"):
        strain = guess_strain(snap.get("synthesis_code"))
        if strain:
            payload["mouse_strain"] = strain
    return payload


def _apply_new_remote_orders(
    db: Session,
    creates: list[dict[str, Any]],
    relinks: list[tuple[DiscoverySynthesisOrder, dict[str, Any]]],
) -> int:
    for row, snap in relinks:
        previous = dict(row.source_snapshot) if isinstance(row.source_snapshot, dict) else None
        row.source_one_type = snap["source_one_type"]
        row.source_one_id = snap["source_one_id"]
        apply_remote_snapshot_to_row(row, snap, replace_from_snapshot=previous)

    created = 0
    if creates:
        lock_workbench_queue(db, DiscoverySynthesisOrder)
        guess_strain = _mouse_strain_guesser(db)
        for snap in creates:
            try:
                with db.begin_nested():
                    saved = save(
                        db,
                        _payload_from_snapshot(db, snap, guess_strain),
                        created_by=ONE_AUTO_CREATED_BY,
                        commit=False,
                        lock_queue=False,
                    )
                    row = db.get(DiscoverySynthesisOrder, saved["id"])
                    row.source_one_type = snap["source_one_type"]
                    row.source_one_id = snap["source_one_id"]
                    apply_remote_snapshot_to_row(row, snap)
                    db.flush()
                created += 1
            except ValueError:
                logger.warning(
                    "skip auto-create from One %s:%s",
                    snap.get("source_one_type"),
                    snap.get("source_one_id"),
                    exc_info=True,
                )
    db.commit()
    return created


def sync_from_one(db: Session) -> dict[str, Any]:
    """核对并回填本地未完结工单，再把 One 新出现、本地还没有的订单建成新行。"""
    candidate_rows = list(
        db.scalars(
            select(DiscoverySynthesisOrder).where(
                DiscoverySynthesisOrder.status.in_(tuple(ACTIVE_STATUSES)),
                or_(
                    DiscoverySynthesisOrder.source_one_id.is_not(None),
                    DiscoverySynthesisOrder.supply_mode == SUPPLY_MODE_ARRIVAL,
                ),
            )
        ).all()
    )
    skipped = {"skipped": True, "message": "未配置或无法连接 ONE_DB_URL，已跳过外部同步"}
    total_linked = total_updated = 0
    if candidate_rows:
        res = check_remote_for_local_rows(
            db,
            rows=candidate_rows,
            connect_timeout=3,
            read_timeout=15,
            serialize_changed=False,
        )
        if not res.get("remote_available"):
            return skipped
        total_linked = int(res.get("linked") or 0)
        total_updated = int(res.get("updated") or 0)

    pending = collect_new_remote_orders(db, ONE_AUTO_CREATE_SINCE)
    if pending is None and not candidate_rows:
        return skipped
    creates, relinks = pending or ([], [])
    created = _apply_new_remote_orders(db, creates, relinks) if creates or relinks else 0

    total_checked = len(candidate_rows)
    return {
        "linked": total_linked + len(relinks),
        "created": created,
        "updated": total_updated,
        "unchanged": max(0, total_checked - total_linked - total_updated),
        "total": total_checked,
    }


EXPORT_COLUMNS = (
    ("排序", "sort_order"),
    ("优先级", "priority"),
    ("系统单号", "synthesis_order_id"),
    ("状态", "status"),
    ("靶点名称", "target_name"),
    ("靶点类型", "target_type"),
    ("小鼠品系", "mouse_strain"),
    ("挑选方式", "selection_method"),
    ("是否补挑", "is_rechoose"),
    ("送测转码", "synthesis_code"),
    ("订单号", "order_no"),
    ("工单批次", "batch_label"),
    ("合成个数", "synthetic_count"),
    ("合成日期", "synthetic_date"),
    ("发货个数", "arrival_count"),
    ("快递单号", "tracking_number"),
    ("发货日期", "arrival_date"),
    ("检测备注", "remark"),
    ("瞬转细胞系", "transient_cell_line"),
    ("肿瘤细胞系", "tumor_cell_line"),
    ("计划检测日期", "flow_plan_date"),
    ("亲和力状态", "affinity_status"),
    ("亲和力人员", "affinity_owner"),
    ("亲和力日期", "affinity_date"),
    ("亲和力总结", "affinity_result"),
    ("未出原因", "report_reason"),
    ("流式状态", "flow_status"),
    ("流式日期", "flow_date"),
    ("流式说明", "flow_note"),
    ("负责人", "owner"),
    ("合成公司", "synthetic_corp"),
    ("下单人", "order_sender"),
    ("订单性质", "order_kind"),
    ("供应方式", "supply_mode"),
    ("靶点编号", "target_codes"),
    ("项目编号", "project_code"),
    ("PM", "pm"),
    ("课题类型", "study_type"),
    ("改造类型", "eng_type"),
    ("改造方式", "eng_method"),
    ("改造序列或母本", "eng_parent_seq"),
    ("改造要求", "eng_requirement"),
    ("改造结果", "eng_result"),
)

# 流式待检测导出不带亲和力列和负责人。流式列和其他列留下。
_FLOW_PENDING_EXPORT_SKIP = frozenset({
    "affinity_status",
    "affinity_owner",
    "affinity_date",
    "affinity_result",
    "owner",
    "transient_cell_line",
    "tumor_cell_line",
})


def export_list_workbook(
    db: Session,
    data: dict[str, Any],
    *,
    hide_corp: bool = False,
    keep_engineering_rows: bool = False,
) -> tuple[BytesIO, str]:
    _advance_passed_plan_dates(db)
    payload = data or {}
    locked = _flow_pending_locked(payload)
    columns = [
        item for item in EXPORT_COLUMNS
        if not (locked and (item[1] in _FLOW_PENDING_EXPORT_SKIP or item[1] == "flow_plan_date"))
    ]
    if locked:
        with_flow_page: list[tuple[str, str]] = []
        for item in columns:
            with_flow_page.append(item)
            if item[1] == "flow_status":
                with_flow_page.append(("重检", "flow_recheck"))
                with_flow_page.append(("备注", "flow_recheck_note"))
                with_flow_page.append(("检测项目", "flow_detect_item"))
                with_flow_page.append(("肿瘤细胞系", "flow_tumor_line"))
                with_flow_page.append(("是否有细胞", "flow_has_cell"))
                with_flow_page.append(("计划检测日期", "flow_plan_date"))
        columns = with_flow_page
    stmt = _apply_list_filters(select(DiscoverySynthesisOrder), payload, db=db)
    rows = db.scalars(stmt.order_by(*_list_order(payload))).all()
    affinity_files.apply_upload_dates(db, rows, commit=True, refill_cleared_flow=False)
    headers = [header for header, _ in columns]

    def cell(row: DiscoverySynthesisOrder, field: str) -> Any:
        value = getattr(row, field)
        if field == "flow_plan_date":
            return " / ".join(flow_plan_dates(row))
        if locked and field == "flow_status":
            value = flow_page_status_text(value)
        elif locked and field == "flow_recheck":
            value = "是" if value else ""
        elif locked and field == "flow_has_cell":
            value = "有" if value else ""
        masked = hide_corp and not (keep_engineering_rows and is_engineering_row(row))
        return CORP_MASK if masked and field == "synthetic_corp" and value else value

    body = [[cell(row, field) for _, field in columns] for row in rows]
    title = "流式待检测" if locked else "合成与验证"
    return build_list_workbook(
        sheet_title=title,
        filename_prefix=title,
        headers=headers,
        rows=body,
    )


__all__ = [
    "AFFINITY_EDIT_FIELDS",
    "CompletionConfirmRequired",
    "CELL_LINE_EDIT_FIELDS",
    "FLOW_EDIT_FIELDS",
    "MISSING_ROW",
    "PM_EDIT_FIELDS",
    "adopt_source",
    "check_remote_for_local_rows",
    "claim_order",
    "delete",
    "export_list_workbook",
    "get_list",
    "get_options",
    "mask_synthetic_corp",
    "reorder",
    "save",
    "save_batch",
    "serialize_order",
    "sync_from_one",
    "without_corp_query",
]
