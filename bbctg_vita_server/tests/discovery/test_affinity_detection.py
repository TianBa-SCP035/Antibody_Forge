import json
import tempfile
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from fastapi.testclient import TestClient

from db.session import get_db
from main import create_app
from models.discovery import DiscoveryAffinityDetection, DiscoveryAffinityFile
from modules.auth.permissions import UserContext, get_user_context
from modules.discovery.affinity_detection import service
from support import DbTestCase, mock_download_drm, unpack_download

BASE = "/api/discovery/affinity-detection"
PAGE = "discovery.page.affinity_detection"
CREATE = "discovery.affinity_detection.create"
SCHEDULE = "discovery.affinity_detection.schedule"
RESULT = "discovery.affinity_detection.result"


class AffinityTests(DbTestCase):
    tables = (DiscoveryAffinityDetection, DiscoveryAffinityFile)

    def setUp(self):
        super().setUp()
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        settings = SimpleNamespace(repository_root=self.root, upload_max_bytes=16)
        config = patch.object(service, "get_settings", return_value=settings)
        config.start()
        self.addCleanup(config.stop)
        app = create_app()
        self.user = UserContext(1, "user", "测试用户", [], [PAGE, CREATE, SCHEDULE, RESULT])

        def session():
            with self.Session() as db:
                yield db

        app.dependency_overrides[get_db] = session
        app.dependency_overrides[get_user_context] = lambda: self.user
        self.client = TestClient(app)
        self.addCleanup(self.client.close)

    def create(self, files=None, **values):
        return self.client.post(BASE + "/create", data={
            "data": json.dumps({"target_name": "示例", "sample_count": 0, "is_customer_project": False, **values})
        }, files=files)

    def results(self, row, files=(), remove=()):
        return self.client.post(BASE + "/results", data={
            "id": row["id"], "version": row["version"], "remove_ids": list(remove),
        }, files=[("files", f) for f in files])

    def test_permissions_and_pagination(self):
        self.user.permissions = [CREATE]
        self.assertEqual(self.create().status_code, 403)
        self.assertEqual(self.client.post(BASE + "/list", json={}).status_code, 403)
        self.user.permissions = [PAGE]
        self.assertEqual(self.create().status_code, 403)
        self.assertEqual(self.client.post(BASE + "/schedule", json={}).status_code, 403)
        self.assertEqual(self.results({"id": 1, "version": 1}).status_code, 403)
        self.user.permissions.append(CREATE)
        self.assertEqual(self.create(target_name=" ").status_code, 422)
        self.assertEqual(self.create(created_by="fake").status_code, 422)
        for i in range(2):
            response = self.create(experiment_project_code=str(i))
            self.assertEqual(response.status_code, 200, response.text)
        page = self.client.post(BASE + "/list", json={"limit": 1, "page": 2}).json()["data"]
        self.assertEqual(page["total"], 2)
        self.assertEqual(page["items"][0]["experiment_project_code"], "0")
        self.assertIs(page["items"][0]["is_customer_project"], False)
        self.assertEqual(page["items"][0]["created_by"], "测试用户")

    @mock_download_drm
    def test_schedule_upload_reload_download_and_remove(self):
        response = self.create(files={"files": ("订单.docx", b"order")})
        self.assertEqual(response.status_code, 200, response.text)
        row = response.json()["data"]
        order = row["order_attachments"][0]
        schedule = dict(
            id=row["id"], version=row["version"], started_at="2026-12-18 23:30", ended_at="2026-12-19 01:00",
            experiment_owner="李紫燕", experiment_progress="未开始", experimenter="测试人员",
            experiment_project_category="8K", repeat=True, remark="备注",
        )
        for invalid in ({"ended_at": None}, {"ended_at": "2026-12-17 09:00"}, {"experiment_progress": "未知"}):
            self.assertEqual(self.client.post(BASE + "/schedule", json=schedule | invalid).status_code, 422)
        saved = self.client.post(BASE + "/schedule", json=schedule)
        self.assertEqual(saved.status_code, 200, saved.text)
        self.assertEqual(self.client.post(BASE + "/schedule", json=schedule).status_code, 409)
        row = saved.json()["data"]
        self.assertEqual(self.results(row, remove=[order["id"]]).status_code, 409)
        uploaded = self.results(row, [("结果.zip", b"a"), ("结果.zip", b"b"), ("记录.xlsx", b"c"), ("图片.PNG", b"d")])
        self.assertEqual(uploaded.status_code, 200, uploaded.text)
        self.assertEqual(self.results(row, [("旧.doc", b"x")]).status_code, 409)
        row = self.client.post(BASE + "/list", json={}).json()["data"]["items"][0]
        self.assertEqual(row, uploaded.json()["data"])
        self.assertEqual(row["estimated_duration"], "1.5 h")
        self.assertTrue(row["repeat"])
        self.assertEqual(row["remark"], "备注")
        self.assertEqual(row["order_attachments"], [order])
        files = row["experiment_result"]
        self.assertEqual(len(files), 4)
        self.assertNotIn("storage_path", files[0])
        url = BASE + "/files/" + str(files[1]["id"])
        self.assertEqual(unpack_download(self.client.get(url).content), b"b")
        other = self.create().json()["data"]
        self.assertEqual(self.results(other, remove=[files[1]["id"]]).status_code, 409)
        changed = self.results(row, [("新.doc", b"new")], [files[1]["id"]]).json()["data"]
        self.assertEqual(len(changed["experiment_result"]), 4)
        self.assertEqual(self.client.get(url).status_code, 404)
        cleared = self.results(changed, remove=[f["id"] for f in changed["experiment_result"]])
        self.assertEqual(cleared.json()["data"]["experiment_result"], [])

    def test_invalid_batch_rolls_back_new_files_and_removals(self):
        row = self.create().json()["data"]
        row = self.results(row, [("原件.doc", b"file")]).json()["data"]
        for invalid in [("a.xlsx.exe", b"x"), ("空.zip", b""), ("过大.doc", b"a" * 17)]:
            response = self.results(row, [("ok.png", b"x"), invalid], [row["experiment_result"][0]["id"]])
            self.assertEqual(response.status_code, 422, response.text)
        self.assertEqual(self.results(row, [("a.png", b"x")] * 20).status_code, 422)
        self.assertEqual(self.client.post(BASE + "/list", json={}).json()["data"]["items"], [row])
        self.assertEqual(len([p for p in self.root.rglob("*") if p.is_file()]), 1)

    def test_list_filters_and_ordered_at_range(self):
        first = self.create(
            target_name="PD-1", experiment_type="SPR", project_level="A", project_status="待排班",
            pm="张三", notebook_no="NB-101", ordered_at="2026-12-18 10:00:00",
        ).json()["data"]
        self.client.post(BASE + "/schedule", json={
            "id": first["id"], "version": first["version"], "started_at": None, "ended_at": None,
            "experiment_owner": "李紫燕", "experimenter": "甲同学", "experiment_progress": "进行中",
            "experiment_project_category": "T200", "repeat": False, "remark": None,
        })
        self.user.display_name = "其他人"
        second = self.create(
            target_name="CD47", experiment_type="BLI", project_level="B", project_status="已完成",
            pm="李四", notebook_no="NB-202", ordered_at="2026-12-20 15:00:00",
        ).json()["data"]
        self.user.display_name = "测试用户"
        for query in (
            {"target_name": "PD"},
            {"experiment_type": "SP"},
            {"experiment_progress": "进行中"},
            {"project_level": "A"},
            {"project_status": "待排"},
            {"experiment_owner": "李紫燕"},
            {"experimenter": "甲"},
            {"pm": "张"},
            {"created_by": "测试"},
            {"notebook_no": "101"},
            {"ordered_at_start": "2026-12-18 09:00:00", "ordered_at_end": "2026-12-18 12:00:00"},
        ):
            res = self.client.post(BASE + "/list", json=query)
            self.assertEqual(res.status_code, 200, res.text)
            items = res.json()["data"]["items"]
            self.assertEqual([item["id"] for item in items], [first["id"]], query)
        unscheduled = self.client.post(BASE + "/list", json={"experiment_progress": "未排班"})
        self.assertEqual(unscheduled.status_code, 200, unscheduled.text)
        self.assertEqual([item["id"] for item in unscheduled.json()["data"]["items"]], [second["id"]])
        bad = self.client.post(BASE + "/list", json={
            "ordered_at_start": "2026-12-20 00:00:00", "ordered_at_end": "2026-12-18 00:00:00",
        })
        self.assertEqual(bad.status_code, 422)
