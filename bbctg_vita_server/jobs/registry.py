import logging
import threading
from collections.abc import Callable

from apscheduler.schedulers.background import BackgroundScheduler
from sqlalchemy.exc import SQLAlchemyError

from db.session import SessionLocal
from jobs.lock import job_lock
from jobs.discovery_status import discovery_auto_update_status_job
from jobs.employee_profile_sync import employee_profile_sync_job
from jobs.labillion_status_sync import labillion_status_sync_job
from jobs.lnp_weekly import lnp_weekly_push_job
from jobs.serum_status import auto_update_status_job
from jobs.shipping_pull import shipping_pull_job
from jobs.supernatant_pull import supernatant_pull_job
from jobs.synthesis_order_sync import synthesis_order_sync_job
from jobs.package_statistics import package_progress_job, package_statistics_job
from jobs.target_master_sync import target_master_sync_job
from modules.system.audit_context import audit_scope
from modules.system.features import build_job_trigger, get_job_schedule

logger = logging.getLogger(__name__)
MANUAL_LOCK_WAIT_SECONDS = 10
_scheduler: BackgroundScheduler | None = None
SCHEDULED_JOBS = [
    {
        "id": "serum_auto_update_status",
        "name": "免疫状态自动更新",
        "resource": "project",
        "feature_code": "job.serum_auto_update_status",
        "func": auto_update_status_job,
    },
    {
        "id": "employee_profile_sync",
        "name": "员工资料同步",
        "resource": "user",
        "feature_code": "job.employee_profile_sync",
        "func": employee_profile_sync_job,
    },
    {
        "id": "target_master_sync",
        "name": "靶点同步",
        "resource": "target",
        "feature_code": "job.target_master_sync",
        "func": target_master_sync_job,
    },
    {
        "id": "discovery_auto_update_status",
        "name": "发现状态更新",
        "resource": "discovery_workbench",
        "feature_code": "job.discovery_auto_update_status",
        "func": discovery_auto_update_status_job,
    },
    {
        "id": "labillion_status_sync",
        "name": "镁伽状态同步",
        "resource": "flow_work_order",
        "feature_code": "job.mega_labillion_status_sync",
        "func": labillion_status_sync_job,
    },
    {
        "id": "discovery_synthesis_order_sync",
        "name": "合成与验证外部订单同步",
        "resource": "synthesis_progress",
        "feature_code": "job.discovery_synthesis_order_sync",
        "func": synthesis_order_sync_job,
    },
    {
        "id": "discovery_shipping_pull",
        "name": "合成公司发货补查",
        "resource": "synthesis_progress",
        "feature_code": "job.discovery_shipping_pull",
        "func": shipping_pull_job,
    },
    {
        "id": "discovery_supernatant_pull",
        "name": "合成公司上清补查",
        "resource": "synthesis_progress",
        "feature_code": "job.discovery_supernatant_pull",
        "func": supernatant_pull_job,
    },
    {
        "id": "lnp_weekly_push",
        "name": "每周LNP需求",
        "resource": "lnp_weekly",
        "feature_code": "job.lnp_weekly_push",
        "func": lnp_weekly_push_job,
    },
    {
        "id": "discovery_package_progress",
        "name": "分包在途统计",
        "resource": "package_stats",
        "feature_code": "job.discovery_package_progress",
        "func": package_progress_job,
    },
    {
        "id": "discovery_package_statistics",
        "name": "分包统计",
        "resource": "package_stats",
        "feature_code": "job.discovery_package_statistics",
        "func": package_statistics_job,
    },
]


def get_scheduler() -> BackgroundScheduler:
    global _scheduler
    if _scheduler is None:
        _scheduler = BackgroundScheduler(timezone="Asia/Shanghai")
        _scheduler.configure(
            job_defaults={
                "coalesce": True,
                "max_instances": 1,
                "misfire_grace_time": 300,
            }
        )
        for job in SCHEDULED_JOBS:
            enabled, schedule = _scheduled_job_config(job["feature_code"])
            if not enabled:
                continue
            _register_job(_scheduler, job, schedule)
    return _scheduler


def start_scheduler() -> None:
    scheduler = get_scheduler()
    if not scheduler.running:
        scheduler.start()


def scheduler_is_running() -> bool:
    return _scheduler is not None and _scheduler.running


def apply_job_schedule(job_code: str) -> bool:
    scheduler = _scheduler
    if scheduler is None or not scheduler.running:
        return False
    job = get_scheduled_job(job_code)
    if job is None:
        return False
    enabled, schedule = _scheduled_job_config(job["feature_code"])
    if not enabled:
        if scheduler.get_job(job["id"]):
            scheduler.remove_job(job["id"])
        return True
    if scheduler.get_job(job["id"]):
        scheduler.reschedule_job(job["id"], trigger=build_job_trigger(schedule))
        return True
    _register_job(scheduler, job, schedule)
    return True


def get_scheduled_job(job_code: str) -> dict | None:
    code = str(job_code or "").strip()
    if not code:
        return None
    for job in SCHEDULED_JOBS:
        if job.get("feature_code") == code:
            return job
    return None


def run_scheduled_job_now(job_code: str) -> None:
    job = get_scheduled_job(job_code)
    if not job:
        raise ValueError("未知定时任务")
    func = job.get("func")
    if not callable(func):
        raise ValueError("定时任务未配置执行函数")
    # 后台线程取得锁后才回报结果，避免锁被其他进程抢占时接口仍报告成功。
    locked = threading.Event()
    outcome: list[bool] = []

    def on_lock(acquired: bool) -> None:
        outcome.append(acquired)
        locked.set()

    thread = threading.Thread(
        target=_run_job_with_audit,
        args=(job,),
        kwargs={"on_lock": on_lock},
        name=f"manual-{job['id']}",
        daemon=True,
    )
    thread.start()
    if not locked.wait(MANUAL_LOCK_WAIT_SECONDS):
        raise ValueError("任务启动超时，请稍后查看执行记录")
    if not outcome[0]:
        raise ValueError("该任务正在运行，请稍后再试")


def _run_job_with_audit(job: dict, on_lock: Callable[[bool], None] | None = None) -> None:
    func = job.get("func")
    if not callable(func):
        raise ValueError("定时任务未配置执行函数")
    action = str(job.get("feature_code") or job.get("id") or "job.unknown")
    name = str(job.get("name") or action)
    with job_lock(str(job.get("id") or action)) as acquired:
        if on_lock:
            on_lock(acquired)
        if not acquired:
            logger.warning("job %s skipped: already running in another process", action)
            return
        with audit_scope(
            action,
            name,
            source="job",
            operation_type="update",
            resource=job.get("resource"),
        ):
            func()


def _register_job(scheduler: BackgroundScheduler, job: dict, schedule: dict) -> None:
    scheduler.add_job(
        _run_job_with_audit,
        args=[job],
        trigger=build_job_trigger(schedule),
        id=job["id"],
        replace_existing=True,
    )


def _scheduled_job_config(feature_code: str) -> tuple[bool, dict]:
    """读不到开关就当关闭：库恢复后重启服务，或在系统管理里保存一次该任务即重新注册。"""
    db = SessionLocal()
    try:
        return get_job_schedule(db, feature_code)
    except SQLAlchemyError:
        logger.exception("job %s not scheduled: feature flag unreadable", feature_code)
        return False, {}
    finally:
        db.close()
