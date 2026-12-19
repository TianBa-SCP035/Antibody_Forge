"""抗原 LNP-mRNA 下单。浓度和项目负责人留空，不从免疫方案抄。"""

from __future__ import annotations

from collections import Counter
from collections.abc import Collection, Mapping
import re
import secrets
import string
from decimal import Decimal
from typing import Any

from sqlalchemy import case, func, inspect, or_, select, update
from sqlalchemy.orm import Session
from sqlalchemy.orm.attributes import set_committed_value

from core.errors import NotFoundError
from models.immunology import SerumImmAntigen, SerumImmMouse, SerumImmProject, SerumImmStep
from models.molecular_cell import MolecularLnpOrder, MolecularMrnaStock
from modules.molecular_cell.lnp.amount import format_quantity, parse_quantity
from modules.molecular_cell.lnp.drafts import project_step_labels, regular_drafts
from modules.molecular_cell.menu_unread.service import forget_now, pending_scope, remember_new, sync_scope
from modules.molecular_cell.module_manage import reject_remark_change
from modules.molecular_cell.order_list_headers import list_order
from utils.batch_save import check_expected, lock_rows_by_id, parse_batch_items
from utils.clock import now_local, today_local
from utils.filter_values import like_contains
from utils.header_filters import HeaderColumn, header_column_values, header_filter_clauses
from utils.model_fields import clean_field, model_fields
from utils.normalize import parse_row_id
from utils.pagination import paginate_select
from utils.workbench_queue import lock_queue

_O = MolecularLnpOrder
MISSING_ROW = "LNP 下单不存在"
_LIBRARY_SEQ = re.compile(r"^M(\d+)$")
ORDER_PREFIX = "LNP-"
ALPHABET = string.ascii_uppercase + string.digits

STATUS_NOT_STARTED = "未开始"
STATUS_BUILDING = "构建中"
STATUS_BUILT = "构建完成"
STATUS_PLASMID = "有质粒"
STATUS_LINEAR = "线性中"
STATUS_LINEAR_DONE = "线性完成"
STATUS_PARTIAL = "mRNA部分制备完成"
STATUS_PREP_DONE = "mRNA制备完成"
# 旧单上的名字留着。新点的按钮写构建中、构建完成。
STATUS_OPTIONS = (
    STATUS_NOT_STARTED,
    "策略构建中",
    "策略构建完成",
    STATUS_BUILDING,
    STATUS_BUILT,
    STATUS_PLASMID,
    STATUS_LINEAR,
    STATUS_LINEAR_DONE,
    STATUS_PARTIAL,
    STATUS_PREP_DONE,
)
# 同键当前已经走过构建：未开始且四个日期都空的单直接有质粒。未开始不算。
PLASMID_READY = (
    STATUS_BUILT,
    "策略构建完成",
    STATUS_LINEAR,
    STATUS_LINEAR_DONE,
    STATUS_PLASMID,
    STATUS_PARTIAL,
    STATUS_PREP_DONE,
)
# 同键还停在构建：跟随单写成构建中。策略构建中也算，不写成策略构建中。
BUILDING_FOLLOW = (STATUS_BUILDING, "策略构建中")
_STAMP_DATES = ("build_started_on", "build_finished_on", "linear_started_on", "linear_finished_on")
LEVEL_OPTIONS = ("普通", "加急")
# 下拉六项。手填的名字不进这里，下一单仍是这六项加「其他」。
MRNA_TYPES = ("mRNA", "mRNA加尾", "mRNA-3340", "mRNA加尾-3340", "CircRNA", "saRNA")
STAMP_ACTIONS = {
    "build_start": ("build_started_on", STATUS_BUILDING),
    "build_finish": ("build_finished_on", STATUS_BUILT),
    "linear_start": ("linear_started_on", STATUS_LINEAR),
    "linear_finish": ("linear_finished_on", STATUS_LINEAR_DONE),
}
KIND_OPTIONS = ("常规", "冲击")
EDITABLE = (
    "order_kind",
    "project_code",
    "experiment_id",
    "target_name",
    "species",
    "project_level",
    "mrna_type",
    "single_amount",
    "immune_times",
    "cage_position",
    "lipid",
    "other_component",
    "status",
    "antigen_name",
    "gap_note",
    "remark",
)
PULL_KEYS = (
    "project_code",
    "experiment_id",
    "target_name",
    "species",
    "cage_position",
    "antigen_name",
)
FIELDS = model_fields(_O, readonly=tuple(
    column.name for column in _O.__table__.columns if column.name not in EDITABLE
))
MAX_BATCH_SAVE_ITEMS = 500
_BATCH_ACTION_KEYS = frozenset({"action", "mark_started", "mark_finished", *_STAMP_DATES})
_BATCH_ALLOWED_KEYS = frozenset({"id", "_expected", *EDITABLE})


def _next_order_id(db: Session, used_ids: set[str] | None = None) -> str:
    for _ in range(20):
        suffix = "".join(secrets.choice(ALPHABET) for _ in range(6))
        candidate = f"{ORDER_PREFIX}{now_local().strftime('%y%m%d')}-{suffix}"
        if used_ids is not None and candidate in used_ids:
            continue
        if not db.scalar(select(_O.id).where(_O.lnp_order_id == candidate)):
            if used_ids is not None:
                used_ids.add(candidate)
            return candidate
    raise ValueError("无法分配 LNP 下单号")


def _library_column_ready(db: Session) -> bool:
    """用当前会话的连接看列在不在。不要向引擎另借连接，否则内存库事务会被拆掉。"""
    try:
        columns = inspect(db.connection()).get_columns(_O.__tablename__)
    except Exception:
        return False
    return any(str(column.get("name") or "") == "library_no" for column in columns)


def _max_library_seq(db: Session) -> int:
    highest = 0
    for value in db.scalars(select(_O.library_no)).all():
        match = _LIBRARY_SEQ.fullmatch(str(value or "").strip())
        if match:
            highest = max(highest, int(match.group(1)))
    return highest


def assign_blank_library_nos(db: Session) -> int:
    """只给还空的下单编库编号。已有编号不重编，不回填缺号。列不在就不查、不更新。

    按创建时间、再按 id。没有创建时间的排在后面。只写 library_no，更新时间保持原值。
    """
    if not _library_column_ready(db):
        return 0
    blanks = db.scalars(
        select(_O)
        .where(or_(_O.library_no.is_(None), func.trim(_O.library_no) == ""))
        .order_by(
            case((_O.created_at.is_(None), 1), else_=0),
            _O.created_at.asc(),
            _O.id.asc(),
        )
    ).all()
    if not blanks:
        return 0
    seq = _max_library_seq(db)
    for row in blanks:
        seq += 1
        number = f"M{seq}"
        db.execute(
            update(_O)
            .where(_O.id == row.id)
            .values(library_no=number, updated_at=_O.updated_at)
            .execution_options(synchronize_session=False)
        )
        set_committed_value(row, "library_no", number)
    return len(blanks)


def load_order(db: Session, row_id: int, *, lock: bool = False) -> _O:
    stmt = select(_O).where(_O.id == row_id)
    row = db.scalar(stmt.with_for_update() if lock else stmt)
    if row is None:
        raise NotFoundError(MISSING_ROW)
    return row


def _blank(value: Any) -> bool:
    return value is None or str(value).strip() == ""


def _quantity_text(value: Any, label: str) -> str | None:
    if _blank(value):
        return None
    number = parse_quantity(value)
    if number is None:
        raise ValueError(f"{label}要写成数字")
    return format_quantity(number)


def reverse_single_mrna(single_amount: Any, lipid: Any) -> Decimal | None:
    """单次 mRNA 质量。脂质体去掉首尾空格后整段等于 ALC：单次 LNP 需求量 × 2 + 136。其它脂质 × 2.5 + 141。脂质空或单次量不是数字就空。"""
    lipid_text = str(lipid or "").strip()
    if not lipid_text:
        return None
    base = parse_quantity(single_amount)
    if base is None or base < 0:
        return None
    if lipid_text == "ALC":
        return base * 2 + Decimal(136)
    return base * Decimal("2.5") + Decimal(141)


def mrna_total_text(single_amount: Any, immune_times: Any, lipid: Any) -> str | None:
    """单次 mRNA 质量乘免疫次数。次数空、单次量不是数字或脂质体空，就空。"""
    if immune_times is None:
        return None
    single = reverse_single_mrna(single_amount, lipid)
    if single is None:
        return None
    return format_quantity(single * Decimal(int(immune_times)))


def _assign_mrna_total(row: _O) -> None:
    row.mrna_total = mrna_total_text(row.single_amount, row.immune_times, row.lipid)


def _text(value: Any) -> str:
    return str(value or "").strip()


def _dates_blank(row: _O) -> bool:
    return all(getattr(row, name) is None for name in _STAMP_DATES)


def _follow_key(row: _O) -> tuple[str, str, str] | None:
    """mRNA 类型、靶点、种属去掉首尾空格。有一项空就对不上。不比项目号。手填按原文。"""
    key = (_text(row.mrna_type), _text(row.target_name), _text(row.species))
    if not all(key):
        return None
    return key


def _same_order(left: _O, right: _O) -> bool:
    if left is right:
        return True
    return left.id is not None and left.id == right.id


def _status_from_peers(statuses: list[str]) -> str | None:
    """有质粒优先于构建中。别的状态不加进匹配。"""
    if any(status in PLASMID_READY for status in statuses):
        return STATUS_PLASMID
    if any(status in BUILDING_FOLLOW for status in statuses):
        return STATUS_BUILDING
    return None


def _apply_follow_status(row: _O, statuses: list[str]) -> bool:
    """只改未开始且四个日期都空的单。不写日期。"""
    if row.status != STATUS_NOT_STARTED or not _dates_blank(row):
        return False
    status = _status_from_peers(statuses)
    if status is None or row.status == status:
        return False
    row.status = status
    return True


def _peer_statuses(rows: list[_O], row: _O) -> list[str]:
    key = _follow_key(row)
    if key is None:
        return []
    return [
        other.status
        for other in rows
        if not _same_order(other, row) and _follow_key(other) == key
    ]


def _maybe_plasmid(db: Session, row: _O) -> None:
    """新建时按同类型、同靶点、同种属的当前状态跟随。不写四个日期。"""
    if row.status != STATUS_NOT_STARTED or not _dates_blank(row) or _follow_key(row) is None:
        return
    rows = list(db.scalars(select(_O)).all())
    _apply_follow_status(row, _peer_statuses(rows, row))


def _sync_follow_statuses(db: Session) -> None:
    """打开列表时按当时的状态重算未开始的空日期单。改了就提交，没改不提交。"""
    rows = list(db.scalars(select(_O)).all())
    keys = [_follow_key(row) for row in rows]
    statuses = [row.status for row in rows]
    changed = False
    for index, row in enumerate(rows):
        key = keys[index]
        if key is None:
            continue
        peers = [
            statuses[other]
            for other, other_key in enumerate(keys)
            if other != index and other_key == key
        ]
        if _apply_follow_status(row, peers):
            changed = True
    if changed:
        db.commit()


def _follow_build_finish(db: Session, source: _O) -> None:
    """点构建结束：同键、仍在构建、四个日期都空的单改成构建完成。不写日期，不改成有质粒。"""
    key = _follow_key(source)
    if key is None:
        return
    for other in db.scalars(select(_O)).all():
        if _same_order(other, source) or _follow_key(other) != key:
            continue
        if other.status not in BUILDING_FOLLOW or not _dates_blank(other):
            continue
        other.status = STATUS_BUILT


def _stock_totals(db: Session) -> dict[tuple[str, str, str, str], Decimal | None]:
    """空的入库总量跳过。去掉空白后仍不是数字的，这一组当算不出来。

    项目编号、靶点、种属、区段去掉首尾空格后整段相等才加在一起。区段空记成空字符串。
    """
    totals: dict[tuple[str, str, str, str], Decimal | None] = {}
    broken: set[tuple[str, str, str, str]] = set()
    for stock in db.scalars(select(MolecularMrnaStock)).all():
        key = (
            _text(stock.project_code),
            _text(stock.target_name),
            _text(stock.species),
            _text(stock.segment),
        )
        raw = str(stock.inbound_total or "").strip()
        if not raw:
            continue
        number = parse_quantity(stock.inbound_total)
        if number is None:
            broken.add(key)
            totals[key] = None
            continue
        if key in broken:
            continue
        current = totals.get(key)
        totals[key] = (current or Decimal(0)) + number
    for key in broken:
        totals[key] = None
    return totals


def _apply_stock_status(
    db: Session,
    row: _O,
    totals: dict[tuple[str, str, str, str], Decimal | None],
    segments: dict[int, str] | None = None,
) -> bool:
    """点过线性结束才比库存。区段跟 mRNA 库下单量同一套。对不上或算不出不改。制备完成不退回。"""
    if row.linear_finished_on is None or row.status == STATUS_PREP_DONE:
        return False
    demand = parse_quantity(row.mrna_total)
    if demand is None or row.id is None:
        return False
    if segments is None:
        from modules.molecular_cell.lnp.library_service import _scheme_segments

        segments = _scheme_segments(db, [row])
    if int(row.id) not in segments:
        return False
    key = (
        _text(row.project_code),
        _text(row.target_name),
        _text(row.species),
        segments[int(row.id)],
    )
    # 区段可以是空字符串。空的项目编号、靶点或种属仍对不上。
    if not key[0] or not key[1] or not key[2] or key not in totals:
        return False
    inbound = totals[key]
    if inbound is None:
        return False
    status = STATUS_PREP_DONE if inbound >= demand else STATUS_PARTIAL
    if row.status == status:
        return False
    row.status = status
    return True


def _sync_prep_statuses(db: Session) -> None:
    rows = list(db.scalars(
        select(_O).where(_O.linear_finished_on.is_not(None), _O.status != STATUS_PREP_DONE)
    ).all())
    if not rows:
        return
    from modules.molecular_cell.lnp.library_service import _scheme_segments

    totals = _stock_totals(db)
    segments = _scheme_segments(db, rows)
    changed = False
    for row in rows:
        if _apply_stock_status(db, row, totals, segments):
            changed = True
    if changed:
        db.commit()


def _clean_manual_updates(
    row: _O,
    payload: Mapping[str, Any],
    *,
    can_manage_remark: bool = True,
) -> dict[str, Any]:
    updates: dict[str, Any] = {}
    if "remark" in payload:
        cleaned = clean_field(FIELDS["remark"], payload.get("remark"), keep_breaks=True)
        reject_remark_change(can_manage_remark, row.remark, cleaned)
        updates["remark"] = cleaned
    for key in EDITABLE:
        if key not in payload or key == "remark":
            continue
        if key == "status":
            status = str(payload.get(key) or "").strip()
            if status not in STATUS_OPTIONS:
                raise ValueError("状态不正确")
            updates[key] = status
        elif key == "order_kind":
            kind = str(payload.get(key) or "").strip()
            if kind not in KIND_OPTIONS:
                raise ValueError("下单类型不正确")
            updates[key] = kind
        elif key == "single_amount":
            updates[key] = _quantity_text(payload.get(key), "单次LNP需求量")
        elif key == "immune_times":
            updates[key] = clean_field(FIELDS["immune_times"], payload.get(key))
        elif key == "project_level":
            level = str(payload.get(key) or "").strip()
            if level and level not in LEVEL_OPTIONS:
                raise ValueError("项目等级只能是普通或加急")
            updates[key] = level or None
        elif key == "mrna_type":
            # 六项和手填都存原文，不截断。空着存 NULL。超过列长拒绝。
            updates[key] = clean_field(FIELDS["mrna_type"], payload.get(key))
        else:
            updates[key] = clean_field(FIELDS[key], payload.get(key))
    return updates


def _apply_manual(row: _O, payload: dict[str, Any], *, can_manage_remark: bool = True) -> None:
    for key, value in _clean_manual_updates(row, payload, can_manage_remark=can_manage_remark).items():
        setattr(row, key, value)


HEADER_COLUMNS = {
    "lnp_order_id": HeaderColumn(_O.lnp_order_id),
    "order_kind": HeaderColumn(_O.order_kind, order=KIND_OPTIONS),
    "project_code": HeaderColumn(_O.project_code),
    "project_level": HeaderColumn(_O.project_level, order=("普通", "加急")),
    "target_name": HeaderColumn(_O.target_name),
    "owner_name": HeaderColumn(_O.owner_name),
    "status": HeaderColumn(_O.status, order=STATUS_OPTIONS),
    **{key: HeaderColumn(getattr(_O, key), "date") for key in _STAMP_DATES},
}


def _filters(data: dict[str, Any], *, header_except: str | None = None) -> list[Any]:
    filters = []
    keyword = str(data.get("keyword") or "").strip()
    if keyword:
        filters.append(or_(
            like_contains(_O.lnp_order_id, keyword),
            like_contains(_O.project_code, keyword),
            like_contains(_O.target_name, keyword),
            like_contains(_O.species, keyword),
            like_contains(_O.antigen_name, keyword),
            like_contains(_O.cage_position, keyword),
        ))
    status = str(data.get("status") or "").strip()
    if status:
        if status not in STATUS_OPTIONS:
            raise ValueError("状态不正确")
        filters.append(_O.status == status)
    kind = str(data.get("order_kind") or "").strip()
    if kind:
        if kind not in KIND_OPTIONS:
            raise ValueError("下单类型不正确")
        filters.append(_O.order_kind == kind)
    filters.extend(header_filter_clauses(None, HEADER_COLUMNS, data.get("field_filters"), except_field=header_except))
    return filters


def get_column_values(db: Session, data: dict[str, Any]) -> dict[str, Any]:
    return header_column_values(
        db, HEADER_COLUMNS, data,
        lambda stmt, payload, field: stmt.where(*_filters(payload, header_except=field)),
        id_column=_O.id,
    )


def _stats(db: Session, data: dict[str, Any]) -> dict[str, int]:
    filtered = {key: value for key, value in (data or {}).items() if key != "status"}
    filters = _filters(filtered, header_except="status")
    counts = dict(db.execute(select(_O.status, func.count()).where(*filters).group_by(_O.status)).all())
    return {status: int(counts.get(status) or 0) for status in STATUS_OPTIONS}


def _attach_step_face(db: Session, items: list[dict[str, Any]]) -> None:
    """列表上带出这一步的佐剂和定容体积。不写库，对不上留空。"""
    codes: set[str] = set()
    experiment_ids: set[str] = set()
    for item in items:
        code = str(item.get("project_code") or "").strip()
        experiment_id = str(item.get("experiment_id") or "").strip()
        if code:
            codes.add(code)
        if experiment_id:
            experiment_ids.add(experiment_id)
    labels = {}
    if codes or experiment_ids:
        projects, _mice, antigens, steps = _scheme_dicts(db, codes=codes, experiment_ids=experiment_ids)
        labels = project_step_labels(projects, antigens, steps)
    empty = {
        "lnp_prep_volume": None,
        "adjuvant_name": None,
        "lipid": None,
        "other_component": None,
        "rna_kind": None,
    }
    for item in items:
        code = str(item.get("project_code") or "").strip()
        experiment_id = str(item.get("experiment_id") or "").strip()
        antigen_name = str(item.get("antigen_name") or "").strip()
        face = labels.get(("code-antigen", code, antigen_name)) if code and antigen_name else None
        if face is None and code:
            face = labels.get(("code", code))
        if face is None and experiment_id and antigen_name:
            face = labels.get(("exp-antigen", experiment_id, antigen_name))
        if face is None and experiment_id:
            face = labels.get(("exp", experiment_id))
        chosen = face or empty
        item["lnp_prep_volume"] = chosen["lnp_prep_volume"]
        item["adjuvant_name"] = chosen["adjuvant_name"]
        item["rna_kind"] = chosen["rna_kind"]


def _display_rows(db: Session, rows) -> list[dict[str, Any]]:
    """列表与写后回包使用同一组展示字段；关联为空时也要明确清掉旧值。"""
    from modules.molecular_cell.lnp.weekly_service import attach_order_type_mismatch

    items = [row.to_dict() for row in rows]
    _attach_step_face(db, items)
    attach_order_type_mismatch(db, items)
    return items


def get_list(db: Session, data: dict[str, Any]) -> dict[str, Any]:
    if assign_blank_library_nos(db):
        db.commit()
    _sync_prep_statuses(db)
    _sync_follow_statuses(db)
    payload = data or {}
    filters = _filters(payload)

    return paginate_select(
        db,
        select(_O).where(*filters),
        select(func.count()).select_from(_O).where(*filters),
        payload,
        order_by=list_order(_O, HEADER_COLUMNS, payload),
        serialize_rows=lambda rows: _display_rows(db, rows),
        clamp_page=True,
        stats=_stats(db, payload),
    )


def save(
    db: Session,
    data: dict[str, Any],
    created_by: str | None = None,
    *,
    can_manage_remark: bool = True,
) -> dict[str, Any]:
    payload = dict(data or {})
    payload.pop("owner_name", None)
    payload.pop("concentration", None)
    row_id = parse_row_id(payload.get("id"))
    if payload.get("id") not in (None, "") and row_id is None:
        raise ValueError("工单 ID 不正确")
    if row_id is None:
        row = _O(
            lnp_order_id=_next_order_id(db),
            order_kind="常规",
            status=STATUS_OPTIONS[0],
            created_by=(created_by or "").strip() or None,
        )
        db.add(row)
    else:
        row = load_order(db, row_id, lock=True)
        if "_expected" in payload:
            expected = payload.pop("_expected")
            if expected is not None:
                checked_fields = payload.keys() & set(EDITABLE)
                check_expected(
                    row.to_dict(),
                    _normalize_expected(expected, checked_fields),
                    fields=checked_fields,
                )
    _apply_manual(row, payload, can_manage_remark=can_manage_remark)
    _assign_mrna_total(row)
    if row.status == STATUS_NOT_STARTED:
        _maybe_plasmid(db, row)
    _apply_stock_status(db, row, _stock_totals(db))
    if row_id is None:
        db.flush()
        remember_new(
            db, "lnp_order", row.id,
            scope_key="plasmid" if row.status == STATUS_PLASMID else None,
        )
    assign_blank_library_nos(db)
    db.commit()
    db.refresh(row)
    return _display_rows(db, [row])[0]


def validate_batch_keys(items: list[dict[str, Any]]) -> None:
    for item in items:
        if not isinstance(item, Mapping):
            raise ValueError("批量保存行数据格式不正确")
        if _BATCH_ACTION_KEYS.intersection(item):
            raise ValueError("批量保存不支持构建或线性日期打点")
        extra = set(item) - _BATCH_ALLOWED_KEYS
        if extra:
            raise ValueError("批量保存包含只读或不支持修改的字段")


def _normalize_expected(expected: Any, fields: Collection[str]) -> dict[str, Any] | None:
    if expected is None:
        return None
    if not isinstance(expected, Mapping):
        raise ValueError("_expected 格式不正确")
    normalized = dict(expected)
    if "remark" in fields and isinstance(normalized.get("remark"), str):
        normalized["remark"] = normalized["remark"].replace("\r\n", "\n").replace("\r", "\n")
    return normalized


def _require_batch_expected(expected: Any, fields: Collection[str]) -> dict[str, Any]:
    if not isinstance(expected, Mapping):
        raise ValueError("_expected 格式不正确")
    missing = [key for key in fields if key not in expected]
    if missing:
        raise ValueError(f"_expected 缺少字段：{', '.join(missing)}")
    return _normalize_expected(expected, fields) or {}


def _prepare_batch_updates(
    row: _O,
    item: Mapping[str, Any],
    *,
    can_manage_remark: bool = True,
) -> dict[str, Any]:
    write_fields = [key for key in EDITABLE if key in item]
    updates = _clean_manual_updates(row, item, can_manage_remark=can_manage_remark)
    expected = _require_batch_expected(item.get("_expected"), write_fields)
    if write_fields:
        check_expected(row.to_dict(), expected, fields=write_fields)
    return updates


def batch_save(
    db: Session,
    items: list[dict[str, Any]],
    *,
    can_manage_remark: bool = True,
) -> dict[str, Any]:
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
    validate_batch_keys(parsed_items)
    rows_by_id = lock_rows_by_id(db, _O, row_ids, missing_message=MISSING_ROW)
    rows = [rows_by_id[row_id] for row_id in row_ids]
    # 整批通过权限、字段和旧值校验后才改 ORM 对象。
    planned = [
        (row, _prepare_batch_updates(row, item, can_manage_remark=can_manage_remark))
        for row, item in zip(rows, parsed_items)
    ]
    for row, updates in planned:
        for key, value in updates.items():
            setattr(row, key, value)
        _assign_mrna_total(row)
    db.flush()
    follow_candidates = [
        (row, key) for row in rows
        if row.status == STATUS_NOT_STARTED and _dates_blank(row) and (key := _follow_key(row)) is not None
    ]
    if follow_candidates:
        by_key = {key: Counter() for _, key in follow_candidates}
        for other in db.scalars(select(_O)):
            key = _follow_key(other)
            if key in by_key:
                by_key[key][other.status] += 1
        # 只判断同组是否存在某状态；先排除自身，再按提交顺序把最新状态放回。
        for row, key in follow_candidates:
            counts = by_key[key]
            counts[row.status] -= 1
            _apply_follow_status(row, [status for status, count in counts.items() if count > 0])
            counts[row.status] += 1
    stock_candidates = [
        row for row in rows
        if row.linear_finished_on is not None
        and row.status != STATUS_PREP_DONE
        and parse_quantity(row.mrna_total) is not None
    ]
    if stock_candidates:
        from modules.molecular_cell.lnp.library_service import _scheme_segments

        totals = _stock_totals(db)
        segments = _scheme_segments(db, stock_candidates)
        for row in stock_candidates:
            _apply_stock_status(db, row, totals, segments)
    db.flush()
    assign_blank_library_nos(db)
    db.scalars(select(_O).where(_O.id.in_(row_ids)).execution_options(populate_existing=True)).all()
    saved = _display_rows(db, rows)
    db.commit()
    return {"items": saved}


def delete_order(db: Session, row_id: int) -> dict[str, int]:
    """只删这一张下单。不删每周需求、mRNA 库存和免疫方案。"""
    row = load_order(db, row_id, lock=True)
    deleted_id = int(row.id)
    db.delete(row)
    db.commit()
    return {"id": deleted_id}


def _scheme_dicts(
    db: Session,
    *,
    codes: set[str] | None = None,
    experiment_ids: set[str] | None = None,
) -> tuple[list[dict], list[dict], list[dict], list[dict]]:
    scoped = codes is not None or experiment_ids is not None
    if scoped:
        clauses = []
        if codes:
            clauses.append(SerumImmProject.project_code.in_(codes))
        if experiment_ids:
            clauses.append(SerumImmProject.experiment_id.in_(experiment_ids))
        if not clauses:
            return [], [], [], []
        project_rows = db.scalars(select(SerumImmProject).where(or_(*clauses))).all()
    else:
        project_rows = db.scalars(select(SerumImmProject)).all()
    projects = [
        {
            "id": row.id,
            "project_code": row.project_code,
            "experiment_id": row.experiment_id,
            "target_name": row.target_name,
            "owner": row.owner,
        }
        for row in project_rows
    ]
    if scoped:
        exp_ids = {str(row.experiment_id or "").strip() for row in project_rows if str(row.experiment_id or "").strip()}
        if not exp_ids:
            return projects, [], [], []
        mouse_rows = db.scalars(select(SerumImmMouse).where(SerumImmMouse.experiment_id.in_(exp_ids))).all()
        antigen_rows = db.scalars(select(SerumImmAntigen).where(SerumImmAntigen.experiment_id.in_(exp_ids))).all()
        step_rows = db.scalars(
            select(SerumImmStep).where(SerumImmStep.experiment_id.in_(exp_ids)).order_by(SerumImmStep.step_id)
        ).all()
    else:
        mouse_rows = db.scalars(select(SerumImmMouse)).all()
        antigen_rows = db.scalars(select(SerumImmAntigen)).all()
        step_rows = db.scalars(select(SerumImmStep).order_by(SerumImmStep.step_id)).all()
    mice = [
        {
            "experiment_id": row.experiment_id,
            "group_id": row.group_id,
            "mouse_strain": row.mouse_strain,
            "mouse_count": row.mouse_count,
            "cage_position": row.cage_position,
        }
        for row in mouse_rows
    ]
    antigens = [
        {
            "experiment_id": row.experiment_id,
            "antigen_id": row.antigen_id,
            "antigen_name": row.antigen_name,
            "antigen_type": row.antigen_type,
            "species": row.species,
            "stock_conc": row.stock_conc,
        }
        for row in antigen_rows
    ]
    steps = [
        {
            "step_id": row.step_id,
            "experiment_id": row.experiment_id,
            "group_id": row.group_id,
            "antigen_id": row.antigen_id,
            "antigen_dose": row.antigen_dose,
            "injection_volume": row.injection_volume,
            "lnp_prep_volume": row.lnp_prep_volume,
            "adjuvant_name": row.adjuvant_name,
            "lipid_name": row.lipid_name,
            "other_component": row.other_component,
            "rna_kind": row.rna_kind,
            "segment_choice": row.segment_choice,
            "date_actual": row.date_actual,
            "stage_name": row.stage_name,
            "remark": row.remark,
        }
        for row in step_rows
    ]
    return projects, mice, antigens, steps


_ORDER_LIMITS = {
    "source_key": 80,
    "project_code": 64,
    "experiment_id": 64,
    "target_name": 128,
    "species": 64,
    "single_amount": 64,
    "cage_position": 255,
    "lipid": 64,
    "other_component": 64,
    "source_discovery_id": 32,
    "antigen_name": 255,
    "gap_note": 255,
}


def _clamp_order(key: str, value: Any) -> Any:
    if value is None or key not in _ORDER_LIMITS:
        return value
    text = str(value).strip()
    return text[: _ORDER_LIMITS[key]] if text else None


def _fill_empty(row: _O, draft: dict[str, Any]) -> None:
    for key in PULL_KEYS:
        if _blank(getattr(row, key)) and not _blank(draft.get(key)):
            setattr(row, key, _clamp_order(key, draft.get(key)))
    if row.immune_times is None and draft.get("immune_times") is not None:
        row.immune_times = draft.get("immune_times")
    if _blank(row.single_amount):
        row.single_amount = _clamp_order("single_amount", draft.get("single_amount"))
        row.gap_note = _clamp_order("gap_note", draft.get("gap_note"))
    for key in ("lipid", "other_component"):
        if _blank(getattr(row, key)) and not _blank(draft.get(key)):
            setattr(row, key, _clamp_order(key, draft.get(key)))


def _upsert_draft(
    db: Session,
    draft: dict[str, Any],
    created_by: str | None,
    existing_by_key: dict[str, _O] | None = None,
    used_ids: set[str] | None = None,
) -> str:
    skey = _clamp_order("source_key", draft["source_key"])
    row = existing_by_key.get(skey) if existing_by_key is not None else None
    if row is None:
        row = db.scalar(select(_O).where(_O.source_key == skey))
        if row is not None and existing_by_key is not None:
            existing_by_key[skey] = row
    if row is None:
        row = _O(
            lnp_order_id=_next_order_id(db, used_ids=used_ids),
            source_key=skey,
            order_kind=draft["order_kind"],
            source_discovery_id=_clamp_order("source_discovery_id", draft.get("source_discovery_id")),
            status=STATUS_OPTIONS[0],
            created_by=(created_by or "").strip()[:64] or None,
        )
        db.add(row)
        if existing_by_key is not None and skey:
            existing_by_key[skey] = row
        _fill_empty(row, draft)
        _assign_mrna_total(row)
        _maybe_plasmid(db, row)
        db.flush()
        remember_new(
            db, "lnp_order", row.id,
            scope_key="plasmid" if row.status == STATUS_PLASMID else None,
        )
        return "created"
    _fill_empty(row, draft)
    _assign_mrna_total(row)
    _apply_stock_status(db, row, _stock_totals(db))
    return "updated"


def pull_from_scheme(db: Session, created_by: str | None = None) -> dict[str, int]:
    """只带出常规。冲击免不再从发现工作台或方案里以「冲击」开头的步骤建单。旧冲击单不删、不改种属。"""
    lock_queue(db, _O)
    projects, mice, antigens, steps = _scheme_dicts(db)
    drafts = regular_drafts(projects, mice, antigens, steps)
    keys = {_clamp_order("source_key", draft["source_key"]) for draft in drafts if draft.get("source_key")}
    existing_by_key: dict[str, _O] = (
        {row.source_key: row for row in db.scalars(select(_O).where(_O.source_key.in_(keys))).all() if row.source_key}
        if keys
        else {}
    )
    used_ids: set[str] = set()
    created = updated = 0
    for draft in drafts:
        if "owner_name" in draft or "concentration" in draft:
            raise ValueError("带出草稿不能含浓度或项目负责人")
        kind = _upsert_draft(db, draft, created_by, existing_by_key=existing_by_key, used_ids=used_ids)
        if kind == "created":
            created += 1
        else:
            updated += 1
    assign_blank_library_nos(db)
    db.commit()
    return {"created": created, "updated": updated}


def stamp(db: Session, data: dict[str, Any]) -> dict[str, Any]:
    """点一次把当天写进对应日期，之后不能改。线性结束之后再按库存盖状态。"""
    payload = data or {}
    action = str(payload.get("action") or "").strip()
    if action not in STAMP_ACTIONS:
        raise ValueError("动作不正确")
    row_id = parse_row_id(payload.get("id"))
    if row_id is None:
        raise ValueError("工单 ID 不正确")
    row = load_order(db, row_id, lock=True)
    field, status = STAMP_ACTIONS[action]
    if getattr(row, field) is not None:
        raise ValueError("这个日期已经记过，不能再改")
    if action == "build_finish" and row.build_started_on is None:
        raise ValueError("要先点构建开始")
    if action == "linear_start" and row.build_started_on is not None and row.build_finished_on is None:
        raise ValueError("构建还没结束，不能点线性开始")
    if action == "linear_finish" and row.linear_started_on is None:
        raise ValueError("要先点线性开始")
    previous = row.status
    kept_done = previous == STATUS_PREP_DONE
    setattr(row, field, today_local())
    if not kept_done:
        row.status = status
    _assign_mrna_total(row)
    _apply_stock_status(db, row, _stock_totals(db))
    if action == "build_finish" and previous in BUILDING_FOLLOW:
        _follow_build_finish(db, row)
    if previous == STATUS_PLASMID:
        sync_scope(db, "lnp_order", row.id, "plasmid")
    plasmid_path = previous == STATUS_PLASMID or pending_scope(db, "lnp_order", row.id) == "plasmid"
    if action == "build_start" and not plasmid_path:
        forget_now(db, "lnp_order", [row.id], commit=False)
    elif action == "linear_start" and plasmid_path:
        forget_now(db, "lnp_order", [row.id], commit=False)
    db.commit()
    db.refresh(row)
    return _display_rows(db, [row])[0]


def _choose_order(rows: list[_O], target_name: Any, species: Any, antigen_name: Any = None) -> _O | None:
    if not rows:
        return None
    regular = [row for row in rows if row.order_kind == "常规"] or list(rows)
    target = _text(target_name)
    species_text = _text(species)
    matched = [
        row for row in regular
        if _text(row.target_name) == target and _text(row.species) == species_text
    ]
    pool = matched or regular
    wanted = _text(antigen_name)
    if wanted:
        named = [row for row in pool if _text(row.antigen_name) == wanted]
        if named:
            pool = named
    return max(pool, key=lambda row: row.id or 0)


def copy_weekly_lipid(db: Session, row: Any) -> None:
    """新写入的每周行，下单上脂质体有字就抄过来。没有下单或脂质体空着，就留方案原来的。"""
    code = _text(getattr(row, "project_code", None))
    if not code:
        return
    orders = db.scalars(select(_O).where(_O.project_code == code)).all()
    chosen = _choose_order(
        orders, getattr(row, "target_name", None), getattr(row, "species", None), getattr(row, "antigen_name", None),
    )
    if chosen is None:
        return
    lipid = _text(chosen.lipid)
    if lipid:
        row.lipid = lipid[:128]


def attach_order_components(db: Session, items: list[dict[str, Any]]) -> None:
    """脂质体和下单上有字的其它添加组分改显示。下单空着不盖掉方案这一步。不写库。"""
    if not items:
        return
    codes = {_text(item.get("project_code")) for item in items}
    codes.discard("")
    grouped: dict[str, list[_O]] = {}
    if codes:
        for row in db.scalars(select(_O).where(_O.project_code.in_(codes))).all():
            grouped.setdefault(_text(row.project_code), []).append(row)
    for item in items:
        chosen = _choose_order(
            grouped.get(_text(item.get("project_code"))) or [],
            item.get("target_name"),
            item.get("species"),
            item.get("antigen_name"),
        )
        if chosen is None:
            continue
        component = _text(chosen.other_component)
        if component:
            item["other_component"] = component
        if _text(chosen.lipid):
            item["lipid"] = chosen.lipid
