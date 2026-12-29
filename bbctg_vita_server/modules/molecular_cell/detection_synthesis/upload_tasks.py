"""单进程上传任务。只保留当前会话需要的进度，不缓存附件或数据库会话。"""
import logging
from dataclasses import dataclass, field
from threading import Lock
from time import monotonic

from db.session import SessionLocal
from modules.molecular_cell.detection_synthesis.shared_mirror import sync_order_to_shared

logger = logging.getLogger(__name__)
_guard = Lock()
_tasks = {}
_TERMINAL = {"done", "cancelled", "failed", "sync_failed"}


@dataclass
class UploadTask:
    order_id: int
    state: str = "receiving"
    done: int = 0
    total: int = 0
    updated: float = field(default_factory=monotonic)
    mutex: Lock = field(default_factory=Lock)

    def snapshot(self):
        with self.mutex:
            return {"state": self.state, "done": self.done, "total": self.total}

    def check_cancel(self):
        if self.state == "cancelled":
            raise ValueError("已取消上传")

    def progress(self, state, done, total):
        with self.mutex:
            self.check_cancel()
            self.state, self.done, self.total = state, done, total
            self.updated = monotonic()

    def committing(self, total):
        self.progress("committing", total, total)

    def cancel(self):
        with self.mutex:
            if self.state in {"receiving", "saving"}:
                self.state = "cancelled"

    def fail(self):
        with self.mutex:
            if self.state not in {"saved", "cancelled"}:
                self.state = "failed"

    def schedule(self, background):
        with self.mutex:
            if self.state in {"saved", "sync_failed"}:
                self.state, self.done, self.total = "syncing", 0, 0
                background.add_task(self.sync)

    def sync(self):
        try:
            with SessionLocal() as db:
                sync_order_to_shared(db, self.order_id, progress=lambda i, n: self.progress("syncing", i, n))
            self.progress("done", self.total, self.total)
        except Exception:
            logger.exception("上传已保存，共享同步失败 order_id=%s", self.order_id)
            self.progress("sync_failed", self.done, self.total)


def lookup(user_id, task_id):
    with _guard:
        return _tasks.get((user_id, task_id))


def start(user_id, task_id, order_id):
    with _guard:
        now = monotonic()
        for key, task in list(_tasks.items()):
            if task.state in _TERMINAL and now - task.updated > 3600:
                del _tasks[key]
        key = user_id, task_id
        if key in _tasks:
            raise ValueError("该上传任务已提交，请查看上传记录")
        task = UploadTask(order_id)
        _tasks[key] = task
        return task
