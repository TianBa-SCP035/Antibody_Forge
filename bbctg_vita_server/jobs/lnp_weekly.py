from modules.molecular_cell.lnp.weekly_service import generate_week
from modules.system.features import run_recorded_job

JOB_CODE = "job.lnp_weekly_push"
JOB_NAME = "每周LNP需求"


def lnp_weekly_push_job() -> None:
    run_recorded_job(JOB_CODE, JOB_NAME, generate_week)
