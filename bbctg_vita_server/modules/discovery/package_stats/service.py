"""分包统计：本地按靶点补三种鼠型，向 ONE 写入四项计数，页面维护预期和反馈。"""

from __future__ import annotations

import json
from collections import Counter
from types import SimpleNamespace

from sqlalchemy import String, cast, func, or_
from sqlalchemy.orm import Session

from core.errors import BusinessError, NotFoundError
from integrations import affinity_bind
from models.discovery import TargetProjectStatistics
from models.immunology import SerumImmProject
from models.target import Target
from utils.clock import now_local
from utils.filter_values import coerce_target_codes
from utils.normalize import split_tokens

MOUSE_TYPES = affinity_bind.MOUSE_TYPES
LINKAGE_STATUSES = frozenset({"可补挑的都补完", "不可补挑"})
PROJECT_STATUSES = (
    "可补挑的都补完",
    "不可补挑",
    "可补未挑",
    "可补已挑未出结果",
    "已上机未挑选",
)
CONFIRMED = frozenset({"SUCCESS", "NO_DATA"})
COUNT_FIELDS = affinity_bind.COUNT_FIELDS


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


def _immune_counts(db: Session, rows: list[TargetProjectStatistics]) -> dict[tuple[str, str], Counter[str]]:
    """只查当前页的靶点。一个实验在每个靶点、鼠型组合下只计一次。"""
    counts = {_pair(row.snum, row.mouse_type): Counter() for row in rows}
    if not counts:
        return counts

    codes = sorted({code for code, _ in counts if code})
    project = SerumImmProject
    projects = db.query(
        project.target_codes, project.mouse_strain_category, project.mouse_strain, project.project_status
    ).filter(
        or_(project.project_status.is_(None), project.project_status != "deleted"),
        func.json_overlaps(func.upper(func.nullif(cast(project.target_codes, String), "null")), json.dumps(codes)),
    )
    for target_codes, category, strain, status in projects:
        targets = {code.upper() for code in coerce_target_codes(target_codes)}
        # 归类鼠型可同时含 RN、RN-KO、RN-VM 等，老记录可能只填了品系。
        mice = {part[:2].upper() for part in (split_tokens(category) or split_tokens(strain))}
        for code in targets:
            for mouse in mice.intersection(MOUSE_TYPES):
                if (code, mouse) in counts:
                    counts[code, mouse][(status or "").strip() or "未填状态"] += 1
    return counts


def _row_dict(row: TargetProjectStatistics, immune_counts: Counter[str]) -> dict:
    item = row.to_dict()
    item["immune_info"] = {
        "total": sum(immune_counts.values()),
        "statuses": [
            {"status": status, "count": count}
            for status, count in sorted(immune_counts.items(), key=lambda pair: (-pair[1], pair[0]))
        ],
    }
    confirmed = counts_confirmed(row)
    item["counts_confirmed"] = confirmed
    item["needs_linkage"] = needs_linkage(row)
    item["gap_hint"] = gap_hint(row.human_package_gap or 0, row.human_monkey_package_gap or 0) if confirmed else ""
    return item


def _row_dicts(db: Session, rows: list[TargetProjectStatistics]) -> list[dict]:
    counts = _immune_counts(db, rows)
    return [_row_dict(row, counts[_pair(row.snum, row.mouse_type)]) for row in rows]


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


def _filtered(db: Session, params: dict):
    query = db.query(TargetProjectStatistics)
    keyword = str(params.get("keyword") or "").strip()
    if keyword:
        like = f"%{keyword}%"
        query = query.filter(or_(TargetProjectStatistics.name.like(like), TargetProjectStatistics.snum.like(like)))
    owner = str(params.get("owner") or "").strip()
    if owner:
        query = query.filter(TargetProjectStatistics.owner.contains(owner, autoescape=True))
    mouse = str(params.get("mouse_type") or "").strip()
    if mouse:
        query = query.filter(TargetProjectStatistics.mouse_type == mouse)
    status = str(params.get("project_status") or "").strip()
    if status:
        query = query.filter(TargetProjectStatistics.project_status == status)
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
        query = query.filter(confirmed, has_gap)
    elif view == "human":
        query = query.filter(confirmed, TargetProjectStatistics.human_package_gap > 0)
    elif view == "dual":
        query = query.filter(confirmed, TargetProjectStatistics.human_monkey_package_gap > 0)
    elif view == "linkage":
        query = query.filter(confirmed, has_gap, TargetProjectStatistics.project_status.in_(tuple(LINKAGE_STATUSES)))
    elif view == "pending":
        query = query.filter(TargetProjectStatistics.statistics_time.is_(None))
    return query


def list_rows(db: Session, params: dict | None = None) -> dict:
    params = params or {}
    query = _filtered(db, params)
    total = query.count()
    page = max(int(params.get("page") or 1), 1)
    limit = min(max(int(params.get("limit") or 50), 1), 200)
    rows = (
        query.order_by(TargetProjectStatistics.name, TargetProjectStatistics.mouse_type, TargetProjectStatistics.id)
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


def save_business(db: Session, payload: dict) -> dict:
    row = _get_row(db, int(payload["id"]))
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
    if "pm_feedback" in payload:
        row.pm_feedback = str(payload.get("pm_feedback") or "").strip() or None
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
    # 同步 HTTP 请求前归还连接，避免外部接口慢响应期间占住数据库连接或事务。
    db.close()
    try:
        counts = fetcher(target.snum, target.mouse_type)
    except affinity_bind.AffinityBindError as exc:
        _write_failure(db, target, claimed, str(exc))
        raise BusinessError(str(exc)) from exc
    wrote = _write_counts(db, target, claimed, counts, "SUCCESS")
    db.expire_all()
    return {"skipped": not wrote, "item": _row_dicts(db, [_get_row(db, target.id)])[0]}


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
