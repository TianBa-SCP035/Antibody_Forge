from sqlalchemy.orm import Session

from modules.discovery.package_stats import snapshots
from modules.discovery.package_stats.service import run_batch
from modules.system.features import run_recorded_job

JOB_CODE = "job.discovery_package_statistics"
JOB_NAME = "分包统计"


def _sync(db: Session) -> dict:
    return run_batch(db)


def _summary(result: dict) -> str:
    if result.get("skipped") is True:
        return str(result.get("message") or "已跳过")
    return (
        f"新增 {result.get('inserted', 0)} 行，改名 {result.get('renamed', 0)} 行，"
        f"成功 {result.get('success', 0)}，无记录 {result.get('no_data', 0)}，"
        f"失败 {result.get('failed', 0)}，跳过 {result.get('skipped', 0)}"
    )


def package_statistics_job() -> None:
    run_recorded_job(JOB_CODE, JOB_NAME, _sync, summarize=_summary)


def _progress_summary(result: dict) -> str:
    return f"共 {result['total']} 行，Vita 更新 {result['vita']} 行，ONE 更新 {result['one']} 行"


def _refresh_progress(db: Session) -> dict:
    result = snapshots.refresh(db)
    if result["errors"]:
        # 已成功来源独立提交，失败记录同时报告两路更新行数。
        raise RuntimeError("，".join([_progress_summary(result), *result["errors"]]))
    return result


def package_progress_job() -> None:
    run_recorded_job("job.discovery_package_progress", "分包在途统计", _refresh_progress, summarize=_progress_summary)
