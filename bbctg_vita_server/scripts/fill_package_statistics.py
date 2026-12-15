"""按 ONE 候选清单把分包统计写回 target_project_statistics。

与定时任务同一套计算：先按靶点补齐 RM、RL、RN，再逐行请求并写回四项计数和缺口。
不改预期包数、负责人、课题状态和 PM 反馈。清单失败或为空时不改已有计数。

在仓库根执行，APP_ENV 与正在使用的后端一致：

    APP_ENV=prod python bbctg_vita_server/scripts/fill_package_statistics.py
    APP_ENV=local python bbctg_vita_server/scripts/fill_package_statistics.py
"""

from __future__ import annotations

import sys
from pathlib import Path

SERVER_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SERVER_ROOT))

from db.session import SessionLocal  # noqa: E402
from integrations import affinity_bind  # noqa: E402
from modules.discovery.package_stats.service import run_batch  # noqa: E402


def main() -> int:
    if not affinity_bind.configured():
        print("没有配置亲和力分包接口。需要 ONE_AFFINITY_BIND_BASE_URL 和 PROTEIN_GENE_API_KEY。", file=sys.stderr)
        return 1
    db = SessionLocal()
    try:
        result = run_batch(db, on_item=lambda message: print(message, flush=True))
    finally:
        db.close()
    if result.get("skipped") is True:
        print(result.get("message") or "本批未写入", file=sys.stderr)
        return 1
    print(
        "完成："
        f"新增 {result.get('inserted', 0)} 行，改名 {result.get('renamed', 0)} 行，"
        f"成功 {result.get('success', 0)}，无记录 {result.get('no_data', 0)}，"
        f"失败 {result.get('failed', 0)}，跳过 {result.get('skipped', 0)}"
    )
    return 0 if not result.get("failed") else 2


if __name__ == "__main__":
    raise SystemExit(main())
