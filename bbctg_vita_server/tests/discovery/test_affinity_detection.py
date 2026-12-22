import json
import secrets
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
        self.client = TestClient(app, client=("192.0.2.10", 50000))
        self.addCleanup(self.client.close)
        self.external = SimpleNamespace(affinity_receive_token=secrets.token_urlsafe(32))
        caller = patch("modules.auth.external.get_settings", return_value=self.external)
        caller.start()
        self.addCleanup(caller.stop)

    def token_headers(self, token=None):
        return {"X-Callback-Token": self.external.affinity_receive_token if token is None else token}

    def create(self, files=None, **values):
        return self.client.post(BASE + "/create", data={
            "data": json.dumps({"target_name": "示例", "sample_count": 0, "is_customer_project": False, **values})
        }, files=files)

    def results(self, row, files=(), remove=()):
        return self.client.post(BASE + "/results", data={
            "id": row["id"], "version": row["version"], "remove_ids": list(remove),
        }, files=[("files", f) for f in files])

    def receive(self, values, files=(), **extra):
        return self.client.post(
            BASE + "/receive", headers=self.token_headers(),
            files=[("data", (None, json.dumps(values, ensure_ascii=False))), *[("files", f) for f in files], *extra.items()],
        )

    def test_receive_requires_dedicated_token(self):
        url = BASE + "/receive"
        self.assertEqual(self.client.post(url).status_code, 401)
        self.assertEqual(self.client.post(url, headers=self.token_headers("wrong")).status_code, 401)
        self.external.affinity_receive_token = ""
        self.assertEqual(self.client.post(url, headers=self.token_headers("unused")).status_code, 503)
        self.assertEqual(self.db.query(DiscoveryAffinityDetection).count(), 0)

    def test_receive_token_still_validates_requests_and_keeps_page_routes_private(self):
        self.client.app.dependency_overrides.pop(get_user_context)
        self.assertEqual(self.client.post(BASE + "/receive", headers=self.token_headers(), json={}).status_code, 415)
        self.assertEqual(self.receive({"sample_count": -1}).status_code, 422)
        self.assertEqual(self.receive({}, [("invalid.exe", b"test")]).status_code, 422)
        self.assertEqual(self.db.query(DiscoveryAffinityDetection).count(), 0)
        for path in ("/list", "/create", "/schedule", "/results"):
            with self.subTest(path=path):
                self.assertEqual(self.client.post(BASE + path, headers=self.token_headers(), json={}).status_code, 401)
        self.assertEqual(self.client.get(BASE + "/files/1", headers=self.token_headers()).status_code, 401)

    @mock_download_drm
    def test_receive_stores_all_fields_and_files_without_page_login(self):
        self.client.app.dependency_overrides.pop(get_user_context)
        values = {
            "target_name": "示例靶点", "project_group_code": "G01", "experiment_project_code": "E01",
            "notebook_no": "N01", "is_customer_project": False, "created_by": "外部创建人",
            "experiment_type": "类型一", "experiment_category": "分类一", "sample_count": 0,
            "project_status": "待开展", "ordered_at": "2026-12-22 12:30:00", "instrument": "设备一",
            "project_level": "一级", "pm": "项目经理", "group_task_code": "T01",
            "group_task_name": "任务一", "sd": "负责人", "analysis_requirements": "需求\n第二行",
            "experiment_description": "外部订单说明",
        }
        files = [("材料.zip", b"zip"), ("表.xlsx", b"sheet"), ("文档.docx", b"doc"), ("订单.PDF", b"%PDF-1.7")]
        res = self.receive(values, files)
        self.assertEqual(res.status_code, 200, res.text)
        order_id = res.json()["data"]["id"]
        self.assertEqual(res.json(), {"code": 0, "data": {
            "id": order_id, "experiment_project_code": "E01", "attachment_count": 4,
        }})
        self.assertEqual(self.client.post(BASE + "/list", json={}).status_code, 401)
        self.user.permissions = [PAGE]
        self.client.app.dependency_overrides[get_user_context] = lambda: self.user
        row = self.client.post(BASE + "/list", json={"created_by": "外部创建人"}).json()["data"]["items"][0]
        self.assertEqual({key: row[key] for key in values}, values)
        self.assertEqual(row["id"], order_id)
        self.assertEqual(row["experiment_result"], [])
        self.assertEqual([file["name"] for file in row["order_attachments"]], [name for name, _ in files])
        pdf = row["order_attachments"][-1]
        self.assertEqual(pdf["uploaded_by"], values["created_by"])
        self.assertEqual(unpack_download(self.client.get(f"{BASE}/files/{pdf['id']}").content), files[-1][1])

    def test_receive_all_fields_optional_including_files(self):
        for values in (
            {}, {"experiment_project_code": "E02"}, {"target_name": None, "created_by": None},
            {"target_name": " ", "created_by": "", "ordered_at": "", "sample_count": "", "is_customer_project": ""},
        ):
            with self.subTest(values=values):
                response = self.receive(values)
                self.assertEqual(response.status_code, 200, response.text)
                result = response.json()["data"]
                self.assertEqual(result["attachment_count"], 0)
                row = self.db.get(DiscoveryAffinityDetection, result["id"])
                self.assertEqual((row.target_name, row.created_by), ("", ""))
                self.assertEqual(row.experiment_project_code, values.get("experiment_project_code"))
                self.assertIsNotNone(row.ordered_at)

        response = self.client.post(
            BASE + "/receive", headers=self.token_headers(),
            files={"files": ("仅附件.pdf", b"%PDF-1.7")},
        )
        self.assertEqual(response.status_code, 200, response.text)
        result = response.json()["data"]
        self.assertEqual(result["attachment_count"], 1)
        file = self.db.query(DiscoveryAffinityFile).one()
        self.assertEqual((file.detection_id, file.original_name), (result["id"], "仅附件.pdf"))

    def test_receive_ignores_unselected_files_and_keeps_rar(self):
        res = self.receive({"experiment_project_code": "E03"}, [(None, b""), ("测试.rar", b"rar"), (None, b"")])
        self.assertEqual(res.status_code, 200, res.text)
        self.assertEqual(res.json()["data"]["attachment_count"], 1)
        file = self.db.query(DiscoveryAffinityFile).one()
        self.assertEqual(file.original_name, "测试.rar")
        self.assertEqual((self.root / "uploads/affinity-detection" / file.storage_path).read_bytes(), b"rar")

        res = self.receive({}, [(None, b"")])
        self.assertEqual(res.status_code, 200, res.text)
        self.assertEqual(res.json()["data"]["attachment_count"], 0)

    def test_receive_empty_filename_only_skips_empty_content(self):
        for content, expected in [(b"", 200), (b"rar", 422)]:
            with self.subTest(content=content):
                body = (
                    b'--order\r\nContent-Disposition: form-data; name="data"\r\n\r\n{}\r\n'
                    b'--order\r\nContent-Disposition: form-data; name="files"; filename=""\r\n'
                    b'Content-Type: application/octet-stream\r\n\r\n' + content + b"\r\n--order--\r\n"
                )
                res = self.client.post(BASE + "/receive", content=body, headers={
                    "Content-Type": "multipart/form-data; boundary=order",
                    **self.token_headers(),
                })
                self.assertEqual(res.status_code, expected, res.text)
        self.assertEqual(self.db.query(DiscoveryAffinityDetection).count(), 1)
        self.assertEqual(self.db.query(DiscoveryAffinityFile).count(), 0)

    def test_receive_rejects_text_instead_of_file_and_invalid_form_fields(self):
        res = self.receive({}, [("保留.pdf", b"pdf"), (None, "测试.rar")])
        self.assertEqual(res.status_code, 422)
        self.assertIn("File", res.json()["message"])
        self.assertEqual(self.client.post(
            BASE + "/receive", headers=self.token_headers(), files={"files": (None, b"")},
        ).status_code, 422)
        self.assertEqual(self.receive({}, data=(None, "{}")).status_code, 422)
        self.assertEqual(self.receive({}, other=(None, "")).status_code, 422)
        res = self.receive({}, [(None, b"")] * (service.MAX_FILES + 1))
        self.assertEqual(res.status_code, 400)
        self.assertIn("表单文本项过多", res.json()["message"])
        res = self.receive({}, [(None, b"x" * (1024 * 1024 + 1))])
        self.assertEqual(res.status_code, 400)
        self.assertIn("文件名", res.json()["message"])
        self.assertEqual(self.db.query(DiscoveryAffinityDetection).count(), 0)
        self.assertEqual(self.db.query(DiscoveryAffinityFile).count(), 0)
        self.assertFalse(any(p.is_file() for p in self.root.rglob("*")))

    def test_receive_rejects_invalid_orders_and_rolls_back_attachments(self):
        values = {"target_name": "示例", "created_by": "上游"}
        for invalid in (
            {"created_by": "a" * 129}, {"target_name": "a" * 256}, {"sample_count": -1}, {"sample_count": "5"},
            {"is_customer_project": "false"}, {"ordered_at": "2026-12-22T00:00:00Z"},
            {"experiment_progress": "已完成"}, {"version": 1}, {"pm": "a" * 129},
        ):
            with self.subTest(invalid=invalid):
                self.assertEqual(self.receive(values | invalid).status_code, 422)
        for file in [("图.png", b"x"), ("空.zip", b""), ("大.doc", b"x" * 17), ("表.xlsx.exe", b"x")]:
            self.assertEqual(self.receive(values, [("第一份.pdf", b"pdf"), file]).status_code, 422)
        self.assertEqual(self.receive(values, attachment=("丢失.pdf", b"pdf")).status_code, 422)
        self.assertEqual(self.receive(values, [("表.xls", b"x")] * 21).status_code, 400)
        self.assertEqual(self.db.query(DiscoveryAffinityDetection).count(), 0)
        self.assertEqual(self.db.query(DiscoveryAffinityFile).count(), 0)
        self.assertFalse(any(p.is_file() for p in self.root.rglob("*")))
        res = self.receive(values)
        self.assertEqual(res.status_code, 200, res.text)
        self.assertEqual(res.json()["data"]["attachment_count"], 0)
        self.assertIsNotNone(self.db.get(DiscoveryAffinityDetection, res.json()["data"]["id"]).ordered_at)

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
