"""在途统计按来源独立提交。批量和单行刷新共用取数、归组和防旧写规则。"""

import json
import logging

from sqlalchemy import or_, text, update
from sqlalchemy.orm import Session

from models.discovery import TargetProjectStatistics as Stats
from modules.discovery.package_stats import one_runs, progress
from modules.discovery.synthesis_progress import constants as synthesis
from utils.clock import now_local

logger = logging.getLogger(__name__)
BATCH_SIZE = 10000


def _vita_values(info):
    discovery = {item["status"]: item["count"] for item in info["discovery_info"]["statuses"]}
    production = {item["status"]: item["count"] for item in info["production_info"]["statuses"]}
    affinity = {item["status"]: item["count"] for item in info["affinity_info"]["statuses"]}
    return {
        "immune_ongoing_count": info["immune_info"]["total"],
        "discovery_ongoing_count": discovery.get("发现", 0),
        "library_ongoing_count": discovery.get("建库", 0),
        "ngs_ongoing_count": discovery.get("NGS", 0),
        "transfection_ongoing_count": sum(
            production.get(k, 0)
            for k in (
                "转染与表达",
                synthesis.STATUS_WAIT_TRANSFECTION,
                synthesis.STATUS_TRANSFECTING,
            )
        ),
        "detection_ongoing_count": production.get("检测与合成", 0),
        "construction_ongoing_count": sum(
            production.get(k, 0)
            for k in (
                "A组抗体改造",
                synthesis.STATUS_WAIT_BUILD,
                synthesis.STATUS_BUILDING,
                synthesis.STATUS_BUILD_DONE,
            )
        ),
        "synthesis_ongoing_count": sum(
            production.get(k, 0)
            for k in (
                synthesis.STATUS_WAIT_ORDER,
                synthesis.STATUS_SYNTHESIZING,
            )
        ),
        "affinity_pending_count": affinity.get(synthesis.AFFINITY_STATUS_WAIT, 0),
        "affinity_testing_count": affinity.get(synthesis.AFFINITY_STATUS_ASSAYING, 0),
        "progress_detail": info,
    }


def _one_values(info):
    return {
        "one_run_pending_count": info["total"],
        "one_run_detail": {key: value for key, value in info.items() if key != "tasks"},
    }


def _write_mysql(db, batch, stamp, started_at):
    # 每批一次往返。字段名只来自上面两组固定映射，业务值全部参数化。
    # 大部分组合的在途数都为零。相同汇总只传一次，避免持有行锁等待下一批网络传输。
    grouped = {}
    for row in batch:
        values = row["values"]
        key = json.dumps(values, ensure_ascii=False, separators=(",", ":"))
        group = grouped.setdefault(key, {"values": values, "keys": []})
        group["keys"].append([row["id"], row["snum"], row["mouse_type"]])
    payload = json.dumps(list(grouped.values()), ensure_ascii=False, separators=(",", ":"))
    fields = batch[0]["values"].keys()
    columns = ", ".join(
        f"{key} {'JSON' if key.endswith('_detail') else 'INT'} PATH '$.values.{key}' ERROR ON EMPTY ERROR ON ERROR"
        for key in fields
    )
    assignments = ", ".join(f"s.{key} = v.{key}" for key in fields)
    statement = text(f"""
        UPDATE target_project_statistics s JOIN JSON_TABLE(:payload, '$[*]' COLUMNS (
            {columns},
            NESTED PATH '$.keys[*]' COLUMNS (
                id BIGINT UNSIGNED PATH '$[0]', snum VARCHAR(100) PATH '$[1]', mouse_type VARCHAR(20) PATH '$[2]'
            )
        )) v ON s.id = v.id AND BINARY s.snum = BINARY v.snum AND BINARY s.mouse_type = BINARY v.mouse_type
        SET {assignments}, s.{stamp} = :ts, s.updated_at = s.updated_at
        WHERE s.{stamp} IS NULL OR s.{stamp} < :ts
    """)
    return db.execute(statement, {"payload": payload, "ts": started_at}).rowcount


def _write(db, rows, items, source, started_at):
    stamp, values = ("progress_updated_at", _vita_values) if source == "vita" else ("one_run_updated_at", _one_values)
    written = 0
    for offset in range(0, len(rows), BATCH_SIZE):
        batch = [
            {"id": row.id, "snum": row.snum, "mouse_type": row.mouse_type, "values": values(items[row.id])}
            for row in rows[offset : offset + BATCH_SIZE]
        ]
        if db.get_bind().dialect.name == "mysql" and len(batch) > 1:
            written += _write_mysql(db, batch, stamp, started_at)
        else:
            column = getattr(Stats, stamp)
            for row in batch:
                result = db.execute(
                    update(Stats.__table__)
                    .where(
                        Stats.id == row["id"],
                        Stats.snum == row["snum"],
                        Stats.mouse_type == row["mouse_type"],
                        or_(column.is_(None), column < started_at),
                    )
                    .values({**row["values"], stamp: started_at, "updated_at": Stats.updated_at})
                )
                written += result.rowcount
    db.commit()
    db.expire_all()
    return written


def refresh(db: Session, row_id: int | None = None) -> dict:
    full = row_id is None
    query = db.query(Stats.id, Stats.snum, Stats.name, Stats.mouse_type)
    if not full:
        query = query.filter(Stats.id == row_id)
    rows = query.order_by(Stats.id).all()
    db.commit()
    result = {"total": len(rows), "vita": 0, "one": 0, "errors": []}
    if not rows:
        return result

    for source, label in (("vita", "Vita 在途统计"), ("one", "ONE 上机统计")):
        try:
            # 取数之前读取主库时间，较慢的批次不能覆盖启动更晚的单行刷新。
            started_at = (
                db.scalar(text("SELECT CURRENT_TIMESTAMP(6)")) if db.get_bind().dialect.name == "mysql" else now_local()
            )
            if source == "vita":
                items = progress.collect(db, rows, full=full)
            else:
                runs = one_runs.collect(db, rows, full=full)
                if runs.get("unconfigured"):
                    result["errors"].append("ONE 未配置，上机统计未更新")
                    continue
                items = runs["items"]
            result[source] = _write(db, rows, items, source, started_at)
        except Exception as exc:
            db.rollback()
            # SQL 参数含整批在途数据，不打印语句或连接串。
            cause = getattr(exc, "orig", exc)
            code = cause.args[0] if cause.args and isinstance(cause.args[0], int) else None
            logger.error("%s刷新失败，row_id=%s，异常类型=%s，错误码=%s", label, row_id, type(cause).__name__, code)
            result["errors"].append(f"{label}刷新失败，保留上次结果")
    return result
