from modules.shipping.service import pending
from modules.system.features import run_recorded_job


def shipping_pull_job() -> None:
    run_recorded_job(
        "job.discovery_shipping_pull", "合成公司发货补查", pending,
        summarize=lambda r: f"关联 {r['matched']} 单，查询 {r['queried']} 单，{r.get('results', {})}",
    )
