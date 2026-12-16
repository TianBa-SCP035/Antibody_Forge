"""分包统计只读 ONE 上机任务。批量汇总与按需查询明细共用同一匹配规则。"""

from collections import Counter
from datetime import date
import re

from sqlalchemy import String, bindparam, func, text
from sqlalchemy.orm import Session

from db.external import open_one_db
from models.discovery import TargetProjectStatistics
from modules.discovery.synthesis_progress.one_sync import parse_one_target

# 统计该靶点和鼠型下所有未删除的上机任务。日期和挑选状态只用于展示。
_BASE_QUERY = """
    SELECT id, target, stmousetype, projectid, projectcode, synthesiscode,
           datatype, beacondate, gmdate, choosestate, maychoosenum
    FROM one_task_ngs_task
    WHERE COALESCE(isdelete, '0') = '0'
      AND UPPER(TRIM(stmousetype)) IN :mice
"""
_ALL_TASKS = text(_BASE_QUERY).bindparams(bindparam("mice", expanding=True, type_=String))
_TASKS = text(
    _BASE_QUERY
    + """
      AND (
        UPPER(SUBSTRING_INDEX(SUBSTRING_INDEX(TRIM(target), ']', 1), '[', -1)) IN :codes
        OR UPPER(SUBSTRING_INDEX(TRIM(projectcode), '_', 1)) IN :codes
        OR UPPER(SUBSTRING_INDEX(TRIM(synthesiscode), '_', 1)) IN :codes
        OR UPPER(TRIM(target)) IN :names
        OR target LIKE '%]%[%'
      )
"""
).bindparams(*(bindparam(key, expanding=True, type_=String) for key in ("mice", "codes", "names")))

_DATE = re.compile(r"(?<!\d)(\d{4})[-/.年](\d{1,2})[-/.月](\d{1,2})(?!\d)|(?<!\d)(\d{4})(\d{2})(\d{2})(?!\d)")


def _dates(raw: str | None) -> list[str]:
    # 历史上同一任务的 Beacon 日期可能填了两个，保留日期但不增加任务数。
    dates = set()
    for match in _DATE.finditer(raw or ""):
        parts = match.groups()
        try:
            dates.add(date(*map(int, parts[:3] if parts[0] else parts[3:])).isoformat())
        except ValueError:
            continue
    return sorted(dates, reverse=True)


def _summary(tasks: list[dict]) -> dict:
    tasks.sort(key=lambda task: (max(task["beacon_dates"] + task["gm_dates"], default=""), task["id"]), reverse=True)
    states = Counter(task["choosestate"] or "未填" for task in tasks)
    return {
        "total": len(tasks),
        "latest_beacon": max((d for task in tasks for d in task["beacon_dates"]), default=None),
        "latest_gm": max((d for task in tasks for d in task["gm_dates"]), default=None),
        "statuses": [{"status": status, "count": count} for status, count in states.most_common()],
        "tasks": tasks,
    }


def page_runs(db: Session, ids: list[int]) -> dict:
    stats = TargetProjectStatistics
    rows = db.query(stats.id, stats.snum, stats.name, stats.mouse_type).filter(stats.id.in_(ids)).all()
    return collect(db, rows, full=False)


def collect(db: Session, rows, *, full: bool) -> dict:
    stats = TargetProjectStatistics
    by_pair = {(r.snum.strip().upper(), r.mouse_type.strip().upper()): r.id for r in rows}
    if not by_pair:
        return {"items": {}}
    # 名称在整个分包表中只能对应一个编号，不能因为翻页让同一任务归到多个靶点。
    names = {r.name.strip().upper() for r in rows if r.name.strip()}
    name = func.upper(func.trim(stats.name))
    name_query = db.query(name, func.min(stats.snum))
    if not full:
        name_query = name_query.filter(name.in_(names))
    unique_names = {
        n: code.strip().upper()
        for n, code in name_query.group_by(name).having(func.count(func.distinct(stats.snum)) == 1)
        if n
    }
    # 远程读取期间释放主库连接。这里只使用已经取出的列值。
    db.rollback()
    codes = {code for code, _ in by_pair}
    params = {
        "mice": sorted({m for _, m in by_pair}),
        "codes": sorted(codes),
        "names": sorted(unique_names),
    }
    with open_one_db(connect_timeout=2, read_timeout=4) as one:
        if one is None:
            return {"unconfigured": True}
        records = one.execute(_ALL_TASKS if full else _TASKS, params).mappings().all()

    grouped = {row_id: [] for row_id in by_pair.values()}
    for row in records:
        target = (row["target"] or "").strip().upper()
        # 先按 ONE 记录的编号匹配，编号属于其他靶点时禁止用同名覆盖。
        targets, _ = parse_one_target(target, (row["projectcode"] or "").strip(), (row["synthesiscode"] or "").strip())
        if not targets:
            targets = [target if target in codes else unique_names.get(target, "")]
        beacon = _dates(row["beacondate"])
        gm = _dates(row["gmdate"])
        task = {
            "id": row["id"],
            "beacon_dates": beacon,
            "gm_dates": gm,
            **{
                key: str(row[key] if row[key] is not None else "").strip()
                for key in ("projectid", "projectcode", "synthesiscode", "datatype", "choosestate", "maychoosenum")
            },
        }
        for code in set(targets):
            row_id = by_pair.get((code, row["stmousetype"].strip().upper()))
            if row_id is not None:
                grouped[row_id].append(task)
    return {"items": {row_id: _summary(tasks) for row_id, tasks in grouped.items()}}
