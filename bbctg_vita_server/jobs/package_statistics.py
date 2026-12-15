from sqlalchemy.orm import Session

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
