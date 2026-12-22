"""分包统计：本地按靶点补三种鼠型，向 ONE 写入四项计数，页面维护预期和反馈。"""

from __future__ import annotations

from types import SimpleNamespace

from sqlalchemy import case, func, inspect, or_, select
from sqlalchemy.orm import Session

from core.errors import BusinessError, NotFoundError
from integrations import affinity_bind
from models.discovery import TargetProjectStatistics
from models.system import (
    SysPermissionBundle,
    SysPermissionBundleItem,
    SysRole,
    SysRolePermissionBundle,
    SysUser,
    SysUserPermissionOverride,
    SysUserRole,
)
from models.target import Target
from modules.discovery.package_stats import files, headers, snapshots
from utils.clock import now_local
from utils.target_structure import parse_target_structure

MOUSE_TYPES = affinity_bind.MOUSE_TYPES
LINKAGE_STATUSES = frozenset({"可补挑的都补完", "不可补挑"})
PROJECT_STATUSES = (
    "可补挑的都补完",
    "不可补挑",
    "可补未挑",
    "可补已挑未出结果",
    "已上机未挑选",
)
DEFAULT_HANDLERS = ("张琳", "汪梦俊", "苏正凤", "纪鑫")
HANDLERS = DEFAULT_HANDLERS
PACKAGE_STATS_EDIT_PERMISSION = "discovery.package_stats.edit"


def list_handlers(db: Session) -> list[str]:
    """动态查询持有 discovery.package_stats.edit 的在职启用人员；未建权限表或为空时回退默认名单。"""
    inspector = inspect(db.connection())
    required_tables = (
        SysUser.__tablename__,
        SysRole.__tablename__,
        SysUserRole.__tablename__,
        SysPermissionBundle.__tablename__,
        SysPermissionBundleItem.__tablename__,
        SysRolePermissionBundle.__tablename__,
        SysUserPermissionOverride.__tablename__,
    )
    if not all(inspector.has_table(t) for t in required_tables):
        return list(DEFAULT_HANDLERS)
    via_role = (
        select(SysUserRole.user_id)
        .join(SysRole, SysRole.id == SysUserRole.role_id)
        .join(SysRolePermissionBundle, SysRolePermissionBundle.role_id == SysRole.id)
        .join(SysPermissionBundle, SysPermissionBundle.code == SysRolePermissionBundle.bundle_code)
        .join(SysPermissionBundleItem, SysPermissionBundleItem.bundle_code == SysPermissionBundle.code)
        .where(
            SysRole.status == "active",
            SysPermissionBundle.status == "active",
            SysPermissionBundleItem.permission_code == PACKAGE_STATS_EDIT_PERMISSION,
        )
    )
    via_allow = select(SysUserPermissionOverride.user_id).where(
        SysUserPermissionOverride.permission_code == PACKAGE_STATS_EDIT_PERMISSION,
        SysUserPermissionOverride.effect == "allow",
    )
    denied = select(SysUserPermissionOverride.user_id).where(
        SysUserPermissionOverride.permission_code == PACKAGE_STATS_EDIT_PERMISSION,
        SysUserPermissionOverride.effect == "deny",
    )
    names = db.scalars(
        select(SysUser.display_name)
        .where(
            SysUser.status == "active",
            SysUser.employment_status != "resigned",
            SysUser.is_superuser.is_(False),
            or_(SysUser.id.in_(via_role), SysUser.id.in_(via_allow)),
            SysUser.id.not_in(denied),
        )
        .order_by(SysUser.id)
    ).all()
    cleaned = list(
        dict.fromkeys(
            text
            for name in names
            if (text := str(name or "").strip()) and len(text) <= 64
        )
    )
    if not cleaned:
        return list(DEFAULT_HANDLERS)
    return [h for h in DEFAULT_HANDLERS if h in cleaned] + [h for h in cleaned if h not in DEFAULT_HANDLERS]
CONFIRMED = frozenset({"SUCCESS", "NO_DATA"})
COUNT_FIELDS = affinity_bind.COUNT_FIELDS
DEFAULT_SORT_FIELD = "human_existing_package_count"
CONFIRMED_SORT_FIELDS = frozenset((*COUNT_FIELDS, "human_package_gap", "human_monkey_package_gap"))
TEXT_SORT_FIELDS = frozenset({"name", "snum", "mouse_type", "owner", "project_status", "immune_reopen", "handler"})
SORT_FIELDS = CONFIRMED_SORT_FIELDS | TEXT_SORT_FIELDS | {
    "human_expected_package_count", "human_monkey_expected_package_count", "expedite",
}


def gap_value(expected: int, existing: int) -> int:
    return max(int(expected) - int(existing), 0)


def gap_hint(human_gap: int, dual_gap: int) -> str:
    parts = []
    if dual_gap > 0:
        parts.append(f"人猴数据包缺 {dual_gap} 个")
    if human_gap > 0:
        parts.append(f"人数据包缺 {human_gap} 个")
    return "，".join(parts)


def counts_confirmed(row: TargetProjectStatistics) -> bool:
    status = row.statistics_status or "PENDING"
    if status in CONFIRMED:
        return True
    return bool(row.statistics_time) and status in {"FAILED", "RUNNING"}


def needs_linkage(row: TargetProjectStatistics) -> bool:
    if not counts_confirmed(row):
        return False
    gap = (row.human_package_gap or 0) + (row.human_monkey_package_gap or 0)
    return gap > 0 and (row.project_status or "") in LINKAGE_STATUSES


def _pair(snum: str, mouse: str) -> tuple[str, str]:
    return (snum or "").strip().upper(), (mouse or "").strip().upper()


def _row_dicts(db: Session, rows: list[TargetProjectStatistics]) -> list[dict]:
    if not rows:
        return []
    # 与合成与验证共用主数据解析规则，同一页的不同鼠型按靶点编号一次取齐。
    codes = {row.snum.strip().upper() for row in rows}
    targets = db.query(Target.snum, Target.structural_properties, Target.structure_feature).filter(Target.snum.in_(codes))
    labels = {code.strip().upper(): parse_target_structure(prop, feature)["label"] for code, prop, feature in targets}
    attached = files.grouped(db, [int(row.id) for row in rows])
    items = []
    for row in rows:
        item = _row_dict(row, labels.get(row.snum.strip().upper()))
        item["files"] = attached.get(int(row.id), [])
        items.append(item)
    return items


def _row_dict(row: TargetProjectStatistics, target_type: str | None) -> dict:
    item = row.to_dict()
    item["target_type"] = target_type
    for key in ("immune_info", "discovery_info", "production_info", "affinity_info"):
        item[key] = (row.progress_detail or {}).get(key, {"total": 0, "statuses": []})
    confirmed = counts_confirmed(row)
    item["counts_confirmed"] = confirmed
    item["needs_linkage"] = needs_linkage(row)
    item["gap_hint"] = gap_hint(row.human_package_gap or 0, row.human_monkey_package_gap or 0) if confirmed else ""
    return item


def sync_base_rows(db: Session) -> dict:
    """按靶点主数据补 RM、RL、RN，并跟上名称。不改统计值和人工字段，不删历史行。"""
    targets = db.query(Target.snum, Target.name).all()
    existing = {
        (row.snum, row.mouse_type): row
        for row in db.query(TargetProjectStatistics).all()
    }
    inserted = 0
    renamed = 0
    seen: set[tuple[str, str]] = set()
    for snum, name in targets:
        code = (snum or "").strip()
        if not code:
            continue
        for mouse in MOUSE_TYPES:
            key = (code, mouse)
            if key in seen:
                continue
            seen.add(key)
            row = existing.get(key)
            if row is None:
                db.add(TargetProjectStatistics(snum=code, name=name or "", mouse_type=mouse, statistics_status="PENDING"))
                inserted += 1
            elif row.name != (name or ""):
                row.name = name or ""
                renamed += 1
    db.commit()
    return {"inserted": inserted, "renamed": renamed}


def _filter_clauses(params: dict) -> list:
    clauses = []
    keyword = str(params.get("keyword") or "").strip()
    if keyword:
        like = f"%{keyword}%"
        clauses.append(or_(TargetProjectStatistics.name.like(like), TargetProjectStatistics.snum.like(like)))
    owner = str(params.get("owner") or "").strip()
    if owner:
        clauses.append(TargetProjectStatistics.owner.contains(owner, autoescape=True))
    raw_mouse = params.get("mouse_type")
    mice = [str(item).strip() for item in raw_mouse] if isinstance(raw_mouse, (list, tuple)) else [str(raw_mouse or "").strip()]
    mice = [item for item in mice if item]
    if len(mice) == 1:
        clauses.append(TargetProjectStatistics.mouse_type == mice[0])
    elif mice:
        clauses.append(TargetProjectStatistics.mouse_type.in_(mice))
    status = str(params.get("project_status") or "").strip()
    if status:
        clauses.append(TargetProjectStatistics.project_status == status)
    view = str(params.get("view") or "all")
    confirmed = or_(
        TargetProjectStatistics.statistics_status.in_(tuple(CONFIRMED)),
        TargetProjectStatistics.statistics_time.isnot(None),
    )
    has_gap = or_(
        TargetProjectStatistics.human_package_gap > 0,
        TargetProjectStatistics.human_monkey_package_gap > 0,
    )
    if view == "gap":
        clauses.extend((confirmed, has_gap))
    elif view == "human":
        clauses.extend((confirmed, TargetProjectStatistics.human_package_gap > 0))
    elif view == "dual":
        clauses.extend((confirmed, TargetProjectStatistics.human_monkey_package_gap > 0))
    elif view == "linkage":
        clauses.extend((confirmed, has_gap, TargetProjectStatistics.project_status.in_(tuple(LINKAGE_STATUSES))))
    elif view == "pending":
        clauses.append(TargetProjectStatistics.statistics_time.is_(None))
    return clauses


def _filtered(db: Session, params: dict, *, header_except: str | None = None):
    query = db.query(TargetProjectStatistics)
    clauses = _filter_clauses(params)
    if clauses:
        query = query.filter(*clauses)
    return headers.apply_header_filters(db, query, params.get("field_filters"), header_except=header_except)


def _apply_select_filters(stmt, db: Session, params: dict, header_except: str | None = None):
    clauses = _filter_clauses(params)
    if clauses:
        stmt = stmt.where(*clauses)
    return headers.apply_header_filters_stmt(db, stmt, params.get("field_filters"), header_except=header_except)


def _list_order(params: dict):
    stats = TargetProjectStatistics
    field = params.get("sort_field") or DEFAULT_SORT_FIELD
    direction = params.get("sort_dir") or "desc"
    if field not in SORT_FIELDS or direction not in ("asc", "desc"):
        field, direction = DEFAULT_SORT_FIELD, "desc"
    column = getattr(stats, field)
    if field in CONFIRMED_SORT_FIELDS:
        # 与页面显示一致，未统计的「—」排在真实的 0 之后，失败或统计中仍可用上次成功值。
        confirmed = or_(
            stats.statistics_status.in_(tuple(CONFIRMED)),
            stats.statistics_status.in_(("FAILED", "RUNNING")) & stats.statistics_time.isnot(None),
        )
        column = case((confirmed, column))
    elif field in TEXT_SORT_FIELDS:
        column = func.nullif(func.trim(column), "")
    elif field == "expedite":
        column = case((TargetProjectStatistics.expedite.is_(True), 1), else_=0)
    ordered = column.asc() if direction == "asc" else column.desc()
    return column.is_(None), ordered, stats.name, stats.mouse_type, stats.id


def list_rows(db: Session, params: dict | None = None) -> dict:
    params = params or {}
    query = _filtered(db, params)
    total = query.count()
    page = max(int(params.get("page") or 1), 1)
    limit = min(max(int(params.get("limit") or 50), 1), 200)
    sort_field = str(params.get("sort_field") or "")
    sort_dir = str(params.get("sort_dir") or "desc")
    if sort_field in headers.DISPLAY_SORT_FIELDS and sort_dir in ("asc", "desc"):
        ordered = headers.sort_display_rows(db, query.all(), sort_field, sort_dir)
        rows = ordered[(page - 1) * limit: page * limit]
    else:
        rows = (
            query.order_by(*_list_order(params))
            .offset((page - 1) * limit)
            .limit(limit)
            .all()
        )
    confirmed = or_(
        TargetProjectStatistics.statistics_status.in_(tuple(CONFIRMED)),
        TargetProjectStatistics.statistics_time.isnot(None),
    )
    # 卡片跟随查询条件，但不受当前选中的卡片或页码影响。
    summary_query = _filtered(db, {**params, "view": "all"})
    scoped = summary_query.filter(confirmed)
    human_gap, dual_gap, human_existing, human_expected, dual_existing, dual_expected = scoped.with_entities(
        func.coalesce(func.sum(TargetProjectStatistics.human_package_gap), 0),
        func.coalesce(func.sum(TargetProjectStatistics.human_monkey_package_gap), 0),
        func.coalesce(func.sum(TargetProjectStatistics.human_existing_package_count), 0),
        func.coalesce(func.sum(TargetProjectStatistics.human_expected_package_count), 0),
        func.coalesce(func.sum(TargetProjectStatistics.human_monkey_existing_package_count), 0),
        func.coalesce(func.sum(TargetProjectStatistics.human_monkey_expected_package_count), 0),
    ).one()
    linkage = scoped.filter(
        or_(TargetProjectStatistics.human_package_gap > 0, TargetProjectStatistics.human_monkey_package_gap > 0),
        TargetProjectStatistics.project_status.in_(tuple(LINKAGE_STATUSES)),
    ).count()
    group_count, target_count = summary_query.with_entities(
        func.count(TargetProjectStatistics.id), func.count(func.distinct(TargetProjectStatistics.snum))
    ).one()
    return {
        "items": _row_dicts(db, rows),
        "total": total,
        "page": page,
        "limit": limit,
        "summary": {
            "rows": group_count,
            "targets": target_count,
            "human_gap": int(human_gap or 0),
            "dual_gap": int(dual_gap or 0),
            "human_existing": int(human_existing or 0),
            "human_expected": int(human_expected or 0),
            "dual_existing": int(dual_existing or 0),
            "dual_expected": int(dual_expected or 0),
            "linkage": linkage,
        },
    }


def get_column_values(db: Session, params: dict | None = None) -> dict:
    payload = params or {}
    return headers.get_column_values(
        db,
        payload,
        lambda stmt, data, field: _apply_select_filters(stmt, db, data, field),
    )


def _get_row(db: Session, row_id: int) -> TargetProjectStatistics:
    row = db.get(TargetProjectStatistics, row_id)
    if row is None:
        raise NotFoundError("没有这条分包统计")
    return row


def _apply_gaps(row: TargetProjectStatistics) -> None:
    row.human_package_gap = gap_value(row.human_expected_package_count or 0, row.human_existing_package_count or 0)
    row.human_monkey_package_gap = gap_value(
        row.human_monkey_expected_package_count or 0, row.human_monkey_existing_package_count or 0
    )


def _expedite(value) -> bool:
    if isinstance(value, bool):
        return value
    if isinstance(value, int):
        if value in (0, 1):
            return bool(value)
        raise BusinessError("催加急只能勾选或不勾")
    text_value = str(value or "").strip()
    if text_value in {"", "0"}:
        return False
    if text_value == "1":
        return True
    raise BusinessError("催加急只能勾选或不勾")


def save_business(db: Session, payload: dict) -> dict:
    row = _get_row(db, int(payload["id"]))
    handler = None
    if "handler" in payload:
        handler = str(payload.get("handler") or "").strip()
        allowed_handlers = list_handlers(db)
        if handler and handler not in allowed_handlers:
            raise BusinessError(f"处理人只能选{'、'.join(allowed_handlers)}")
    expedite = _expedite(payload.get("expedite")) if "expedite" in payload else None
    reopen = str(payload.get("immune_reopen") or "").strip() or None if "immune_reopen" in payload else None
    if "human_expected_package_count" in payload:
        row.human_expected_package_count = _count(payload["human_expected_package_count"], "人预期数据包")
    if "human_monkey_expected_package_count" in payload:
        row.human_monkey_expected_package_count = _count(payload["human_monkey_expected_package_count"], "人猴预期数据包")
    if "project_status" in payload:
        status = str(payload.get("project_status") or "").strip()
        if status and status not in PROJECT_STATUSES:
            raise BusinessError("课题状态不在可选范围内")
        row.project_status = status or None
    if "owner" in payload:
        owner = str(payload.get("owner") or "").strip()
        if len(owner) > 64:
            raise BusinessError("负责人不能超过 64 个字")
        row.owner = owner or None
    if "expedite" in payload:
        row.expedite = expedite
    if "immune_reopen" in payload:
        row.immune_reopen = reopen
    if "handler" in payload:
        row.handler = handler or None
    _apply_gaps(row)
    db.commit()
    db.refresh(row)
    return _row_dicts(db, [row])[0]


def _count(value, label: str) -> int:
    try:
        number = int(value)
    except (TypeError, ValueError) as exc:
        raise BusinessError(f"{label}要填非负整数") from exc
    if number < 0:
        raise BusinessError(f"{label}要填非负整数")
    return number


def _claim(db: Session, row: TargetProjectStatistics, version: int) -> bool:
    updated = (
        db.query(TargetProjectStatistics)
        .filter(
            TargetProjectStatistics.id == row.id,
            TargetProjectStatistics.snum == row.snum,
            TargetProjectStatistics.mouse_type == row.mouse_type,
            TargetProjectStatistics.statistics_version == version,
        )
        .update(
            {"statistics_version": version + 1, "statistics_status": "RUNNING", "statistics_error": None},
            synchronize_session=False,
        )
    )
    db.commit()
    return updated == 1


def _write_counts(db: Session, row: TargetProjectStatistics, claimed: int, counts: dict[str, int], status: str) -> bool:
    values = {
        "human_binding_clone_count": counts["human_binding_clone_count"],
        "human_monkey_binding_clone_count": counts["human_monkey_binding_clone_count"],
        "human_existing_package_count": counts["human_existing_package_count"],
        "human_monkey_existing_package_count": counts["human_monkey_existing_package_count"],
        "statistics_time": now_local(),
        "statistics_status": status,
        "statistics_error": None,
    }
    expected = db.query(
        TargetProjectStatistics.human_expected_package_count,
        TargetProjectStatistics.human_monkey_expected_package_count,
    ).filter(TargetProjectStatistics.id == row.id).one()
    values["human_package_gap"] = gap_value(expected[0] or 0, counts["human_existing_package_count"])
    values["human_monkey_package_gap"] = gap_value(expected[1] or 0, counts["human_monkey_existing_package_count"])
    updated = (
        db.query(TargetProjectStatistics)
        .filter(
            TargetProjectStatistics.id == row.id,
            TargetProjectStatistics.snum == row.snum,
            TargetProjectStatistics.mouse_type == row.mouse_type,
            TargetProjectStatistics.statistics_version == claimed,
            TargetProjectStatistics.statistics_status == "RUNNING",
        )
        .update(values, synchronize_session=False)
    )
    db.commit()
    return updated == 1


def _write_failure(db: Session, row: TargetProjectStatistics, claimed: int, message: str) -> bool:
    updated = (
        db.query(TargetProjectStatistics)
        .filter(
            TargetProjectStatistics.id == row.id,
            TargetProjectStatistics.snum == row.snum,
            TargetProjectStatistics.mouse_type == row.mouse_type,
            TargetProjectStatistics.statistics_version == claimed,
            TargetProjectStatistics.statistics_status == "RUNNING",
        )
        .update(
            {"statistics_status": "FAILED", "statistics_error": (message or "统计失败")[:500]},
            synchronize_session=False,
        )
    )
    db.commit()
    return updated == 1


def refresh_row(db: Session, row_id: int, *, fetcher=affinity_bind.package_statistics) -> dict:
    row = _get_row(db, row_id)
    target = SimpleNamespace(id=int(row.id), snum=row.snum, mouse_type=row.mouse_type)
    version = int(row.statistics_version or 0)
    if not _claim(db, target, version):
        raise BusinessError("这条统计正在被更新，请稍后再试")
    claimed = version + 1
    # 两路任务汇总独立提交，分包接口失败时仍保留已更新的结果。
    progress = snapshots.refresh(db, target.id)
    # 同步 HTTP 请求前归还连接，避免外部接口慢响应期间占住数据库连接或事务。
    db.close()
    try:
        counts = fetcher(target.snum, target.mouse_type)
    except affinity_bind.AffinityBindError as exc:
        _write_failure(db, target, claimed, str(exc))
        raise BusinessError("，".join([str(exc), *progress["errors"]])) from exc
    wrote = _write_counts(db, target, claimed, counts, "SUCCESS")
    db.expire_all()
    return {"skipped": not wrote, "item": _row_dicts(db, [_get_row(db, target.id)])[0], "progress": progress}


def _mark_no_data(db: Session, row: TargetProjectStatistics) -> str:
    version = int(row.statistics_version or 0)
    if not _claim(db, row, version):
        return "skipped"
    zeros = {field: 0 for field in COUNT_FIELDS}
    if _write_counts(db, row, version + 1, zeros, "NO_DATA"):
        return "no_data"
    return "skipped"


def _should_repost(row: TargetProjectStatistics) -> bool:
    if any(getattr(row, field) or 0 for field in COUNT_FIELDS):
        return True
    return (row.statistics_status or "PENDING") in {"FAILED", "RUNNING", "SUCCESS"}


def run_batch(db: Session, *, client=affinity_bind, on_item=None) -> dict:
    """补齐鼠型后按 ONE 候选清单统计。清单失败不改已有计数。"""

    def note(message: str) -> None:
        if on_item:
            on_item(message)
    base = sync_base_rows(db)
    if not client.configured():
        return {"skipped": True, "message": "未配置亲和力分包接口", **base}
    try:
        pairs = client.available_targets()
    except affinity_bind.AffinityBindError as exc:
        return {"skipped": True, "message": str(exc), **base}
    vita_rows = db.query(TargetProjectStatistics).filter(TargetProjectStatistics.mouse_type.in_(MOUSE_TYPES)).all()
    if vita_rows and not pairs:
        return {"skipped": True, "message": "候选清单为空，本批暂停，没有清零", **base}
    wanted = {_pair(snum, mouse) for snum, mouse in pairs}
    summary = {**base, "candidates": len(pairs), "success": 0, "no_data": 0, "failed": 0, "skipped": 0, "repost": 0}
    note(f"候选 {len(pairs)} 组，本地 {len(vita_rows)} 行")
    for index, row in enumerate(vita_rows, start=1):
        key = _pair(row.snum, row.mouse_type)
        if key in wanted or _should_repost(row):
            if key not in wanted:
                summary["repost"] += 1
            version = int(row.statistics_version or 0)
            if not _claim(db, row, version):
                summary["skipped"] += 1
                note(f"{index}/{len(vita_rows)} {row.snum} {row.mouse_type} 跳过")
                continue
            try:
                counts = client.package_statistics(row.snum, row.mouse_type)
            except affinity_bind.AffinityBindError as exc:
                _write_failure(db, row, version + 1, str(exc))
                summary["failed"] += 1
                note(f"{index}/{len(vita_rows)} {row.snum} {row.mouse_type} 失败：{exc}")
                if exc.stop_batch:
                    summary["message"] = str(exc)
                    return summary
                continue
            if _write_counts(db, row, version + 1, counts, "SUCCESS"):
                summary["success"] += 1
                note(f"{index}/{len(vita_rows)} {row.snum} {row.mouse_type} 已写入")
            else:
                summary["skipped"] += 1
                note(f"{index}/{len(vita_rows)} {row.snum} {row.mouse_type} 跳过")
            continue
        outcome = _mark_no_data(db, row)
        summary[outcome if outcome in summary else "skipped"] += 1
        note(f"{index}/{len(vita_rows)} {row.snum} {row.mouse_type} {outcome}")
    return summary
