import json
import secrets
import tempfile
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from fastapi.testclient import TestClient

from core.errors import NotFoundError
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
        settings = SimpleNamespace(repository_root=self.root, upload_max_bytes=16, affinity_oss_base_url="")
        config = patch.object(service, "get_settings", return_value=settings)
        config.start()
        self.addCleanup(config.stop)
        self.oss = {}

        def fetch_oss(path):
            if path not in self.oss:
                raise NotFoundError("无法从 OSS 读取附件")
            return self.oss[path]

        oss = patch.object(service, "fetch_oss", side_effect=fetch_oss)
        oss.start()
        self.addCleanup(oss.stop)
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

    def create(self, files=(), **values):
        payload = {
            "target_name": "示例", "sample_count": 0, "is_customer_project": False,
            "created_by": self.user.display_name or self.user.username, **values,
        }
        received = self.receive(payload, files)
        if received.status_code != 200:
            return received
        order_id = received.json()["data"]["id"]
        listed = self.client.post(BASE + "/list", json={"limit": 200})
        row = next(item for item in listed.json()["data"]["items"] if item["id"] == order_id)
        received._content = json.dumps({"code": 0, "data": row}, ensure_ascii=False).encode()
        return received

    def results(self, row, files=(), remove=(), raw_files=()):
        return self.client.post(BASE + "/results", data={
            "id": row["id"], "version": row["version"], "remove_ids": list(remove),
        }, files=[("files", f) for f in files] + [("raw_files", f) for f in raw_files])

    def file_item(self, item):
        if isinstance(item, dict):
            return item
        name = str(item).rsplit("/", 1)[-1]
        return {"fileName": name, "filePath": item}

    def receive(self, values, files=()):
        body = {"data": values}
        payload = [self.file_item(item) for item in files]
        for entry in payload:
            path = entry.get("filePath")
            if isinstance(path, str) and path:
                self.oss.setdefault(path, b"oss:" + path.encode())
        if payload:
            body["files"] = payload[0] if len(payload) == 1 else payload
        return self.client.post(BASE + "/receive", headers=self.token_headers(), json=body)

    def test_receive_requires_dedicated_token(self):
        url = BASE + "/receive"
        self.assertEqual(self.client.post(url).status_code, 401)
        self.assertEqual(self.client.post(url, headers=self.token_headers("wrong")).status_code, 401)
        self.external.affinity_receive_token = ""
        self.assertEqual(self.client.post(url, headers=self.token_headers("unused")).status_code, 503)
        self.assertEqual(self.db.query(DiscoveryAffinityDetection).count(), 0)

    def test_receive_openapi_describes_native_json_fields(self):
        operation = self.client.app.openapi()["paths"][BASE + "/receive"]["post"]
        content = operation["requestBody"]["content"]
        self.assertEqual(set(content), {"application/json"})
        properties = content["application/json"]["schema"]["properties"]
        self.assertEqual(properties["data"]["type"], "object")
        self.assertEqual(properties["files"]["anyOf"][1]["items"]["required"], ["fileName", "filePath"])

    def test_experiment_progress_is_not_an_affinity_field(self):
        openapi = self.client.app.openapi()
        for endpoint in ("/list", "/schedule"):
            schema = openapi["paths"][BASE + endpoint]["post"]["requestBody"]["content"]["application/json"]["schema"]
            properties = openapi["components"]["schemas"][schema["$ref"].rsplit("/", 1)[-1]]["properties"]
            self.assertNotIn("experiment_progress", properties)
        self.assertNotIn("experiment_progress", DiscoveryAffinityDetection.__table__.columns)

    def test_receive_token_still_validates_requests_and_keeps_page_routes_private(self):
        self.client.app.dependency_overrides.pop(get_user_context)
        self.assertEqual(self.client.post(
            BASE + "/receive", headers=self.token_headers(), files={"data": (None, "{}")},
        ).status_code, 415)
        self.assertEqual(self.receive({"sample_count": -1}).status_code, 422)
        self.assertEqual(self.receive({}, [{"fileName": "invalid.exe", "filePath": "oss/invalid.exe"}]).status_code, 422)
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
        files = [
            {"fileName": "材料.zip", "filePath": "oss/材料.zip"},
            {"fileName": "表.xlsx", "filePath": "oss/表.xlsx"},
            {"fileName": "文档.docx", "filePath": "oss/文档.docx"},
            {"fileName": "订单.PDF", "filePath": "https://oss.example/订单.PDF"},
        ]
        contents = [b"zip", b"sheet", b"doc", b"%PDF-1.7"]
        for item, content in zip(files, contents):
            self.oss[item["filePath"]] = content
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
        self.assertEqual([file["name"] for file in row["order_attachments"]], ["材料.zip", "表.xlsx", "文档.docx", "订单.PDF"])
        stored = self.db.query(DiscoveryAffinityFile).order_by(DiscoveryAffinityFile.id).all()
        self.assertEqual([file.storage_path for file in stored], [item["filePath"] for item in files])
        self.assertEqual([file.original_name for file in stored], [item["fileName"] for item in files])
        self.assertFalse(any(p.is_file() for p in self.root.rglob("*")))
        pdf = row["order_attachments"][-1]
        self.assertEqual(pdf["uploaded_by"], values["created_by"])
        self.assertEqual(unpack_download(self.client.get(f"{BASE}/files/{pdf['id']}").content), contents[-1])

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
            BASE + "/receive", headers=self.token_headers() | {"Content-Type": "application/json; charset=utf-8"},
            json={"files": {"fileName": "仅附件.pdf", "filePath": "oss/仅附件.pdf"}},
        )
        self.assertEqual(response.status_code, 200, response.text)
        result = response.json()["data"]
        self.assertEqual(result["attachment_count"], 1)
        file = self.db.query(DiscoveryAffinityFile).one()
        self.assertEqual(
            (file.detection_id, file.original_name, file.storage_path),
            (result["id"], "仅附件.pdf", "oss/仅附件.pdf"),
        )

        response = self.receive({"experiment_project_code": "E03"}, [{"fileName": "测试.rar", "filePath": "bucket/测试.rar"}])
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(response.json()["data"]["attachment_count"], 1)

    def test_receive_updates_existing_experiment_project_code(self):
        first = self.receive(
            {"experiment_project_code": "E-UPD", "target_name": "原靶点", "pm": "原PM", "created_by": "原创建人"},
            [{"fileName": "旧.pdf", "filePath": "oss/旧.pdf"}],
        )
        self.assertEqual(first.status_code, 200, first.text)
        order_id = first.json()["data"]["id"]
        row = self.db.get(DiscoveryAffinityDetection, order_id)
        row.experimenter = "排班人员"
        row.remark = "已排班"
        self.db.commit()
        old_file_id = self.db.query(DiscoveryAffinityFile).one().id

        updated = self.receive(
            {"experiment_project_code": "E-UPD", "target_name": "新靶点"},
            [{"fileName": "新.pdf", "filePath": "oss/新.pdf"}],
        )
        self.assertEqual(updated.status_code, 200, updated.text)
        self.assertEqual(updated.json()["data"], {
            "id": order_id, "experiment_project_code": "E-UPD", "attachment_count": 1,
        })
        self.db.expire_all()
        self.assertEqual(self.db.query(DiscoveryAffinityDetection).count(), 1)
        row = self.db.get(DiscoveryAffinityDetection, order_id)
        self.assertEqual((row.target_name, row.pm, row.created_by), ("新靶点", "原PM", "原创建人"))
        self.assertEqual((row.experimenter, row.remark), ("排班人员", "已排班"))
        self.assertEqual(row.version, 2)
        files = self.db.query(DiscoveryAffinityFile).order_by(DiscoveryAffinityFile.id).all()
        self.assertEqual(len(files), 2)
        self.assertIsNotNone(files[0].removed_at)
        self.assertEqual((files[1].original_name, files[1].storage_path, files[1].removed_at), ("新.pdf", "oss/新.pdf", None))
        self.user.permissions = [PAGE]
        self.assertEqual(self.client.get(f"{BASE}/files/{old_file_id}").status_code, 404)

        kept = self.receive({"experiment_project_code": "E-UPD", "pm": "新PM"})
        self.assertEqual(kept.status_code, 200, kept.text)
        self.assertEqual(kept.json()["data"]["attachment_count"], 1)
        self.db.expire_all()
        self.assertEqual(self.db.get(DiscoveryAffinityDetection, order_id).pm, "新PM")
        self.assertEqual(self.db.query(DiscoveryAffinityFile).filter_by(removed_at=None).one().original_name, "新.pdf")

        created = self.receive({"experiment_project_code": "E-NEW", "target_name": "另一单"})
        self.assertEqual(created.status_code, 200, created.text)
        self.assertNotEqual(created.json()["data"]["id"], order_id)
        self.assertEqual(self.db.query(DiscoveryAffinityDetection).count(), 2)

    def test_receive_ignores_empty_files_array(self):
        order = self.receive({"experiment_project_code": "E-KEEP"}, ["oss/保留.pdf"]).json()["data"]
        res = self.client.post(
            BASE + "/receive", headers=self.token_headers(),
            json={"data": {"experiment_project_code": "E-KEEP"}, "files": []},
        )
        self.assertEqual(res.status_code, 200, res.text)
        self.assertEqual(res.json()["data"], order)

    def test_receive_rejects_invalid_json_and_field_shapes(self):
        url = BASE + "/receive"
        headers = self.token_headers()
        for body in (
            {}, [], {"files": []}, {"data": "{}"}, {"data": None},
            {"data": {}, "other": ""}, {"data": {}, "files": "[]"},
            {"data": {}, "files": None}, {"data": {}, "files": ["oss/附件.pdf"]},
            {"data": {}, "files": {"fileName": "附件.pdf", "filePath": "oss/附件.pdf", "content": "base64"}},
            {"data": {"files": [{"fileName": "a.pdf", "filePath": "a.pdf"}]}},
        ):
            with self.subTest(body=body):
                self.assertEqual(self.client.post(url, headers=headers, json=body).status_code, 422)
        json_headers = headers | {"Content-Type": "application/json; charset=utf-8"}
        self.assertEqual(self.client.post(url, headers=json_headers, content=b"{").status_code, 422)
        self.assertEqual(self.client.post(
            url, headers=json_headers, content=b'{"data":{}}' + b" " * (2 * 1024 * 1024),
        ).status_code, 413)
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
        for item in (
            {"fileName": "图.png", "filePath": "oss/图.png"},
            {"fileName": "a.pdf", "filePath": "file:///tmp/a.pdf"},
            {"fileName": "a.zip", "filePath": "ftp://oss.example/a.zip"},
            {"fileName": "表.xlsx.exe", "filePath": "oss/表.xlsx.exe"},
            {"fileName": "缺路径.pdf"},
        ):
            self.assertEqual(self.receive(values, [{"fileName": "第一份.pdf", "filePath": "oss/第一份.pdf"}, item]).status_code, 422)
        too_many = [{"fileName": f"{i}.xls", "filePath": f"oss/{i}.xls"} for i in range(21)]
        self.assertEqual(self.receive(values, too_many).status_code, 422)
        self.assertEqual(self.db.query(DiscoveryAffinityDetection).count(), 0)
        self.assertEqual(self.db.query(DiscoveryAffinityFile).count(), 0)
        self.assertFalse(any(p.is_file() for p in self.root.rglob("*")))
        res = self.receive(values)
        self.assertEqual(res.status_code, 200, res.text)
        self.assertEqual(res.json()["data"]["attachment_count"], 0)
        self.assertIsNotNone(self.db.get(DiscoveryAffinityDetection, res.json()["data"]["id"]).ordered_at)

    def test_permissions_and_pagination(self):
        self.user.permissions = [CREATE]
        self.assertEqual(self.client.post(BASE + "/create", data={"data": "{}"}).status_code, 403)
        self.assertEqual(self.client.post(BASE + "/list", json={}).status_code, 403)
        self.assertEqual(self.client.post(BASE + "/monthly-stats", json={}).status_code, 403)
        self.user.permissions = [PAGE]
        self.assertEqual(self.client.post(BASE + "/create", data={"data": "{}"}).status_code, 403)
        self.assertEqual(self.client.post(BASE + "/schedule", json={}).status_code, 403)
        self.assertEqual(self.results({"id": 1, "version": 1}).status_code, 403)
        self.assertEqual(self.results({"id": 1, "version": 1}, raw_files=[("原始.zip", b"x")]).status_code, 403)
        self.user.permissions.append(CREATE)
        closed = self.client.post(BASE + "/create", data={"data": json.dumps({"target_name": "示例"})})
        self.assertEqual(closed.status_code, 403)
        self.assertIn("页面新增已关闭", closed.json()["message"])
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
        response = self.create(files=["订单.docx"], instrument="原仪器")
        self.assertEqual(response.status_code, 200, response.text)
        row = response.json()["data"]
        order = row["order_attachments"][0]
        schedule = dict(
            id=row["id"], version=row["version"], started_at="2026-12-18 23:30", ended_at="2026-12-19 01:00",
            experiment_owner="李紫燕", experimenter="测试人员",
            notebook_no="NB-排班",
            experiment_project_category="8K", repeat=True, remark="备注",
        )
        for invalid in ({"ended_at": None}, {"ended_at": "2026-12-17 09:00"}, {"experiment_progress": "未知"}):
            self.assertEqual(self.client.post(BASE + "/schedule", json=schedule | invalid).status_code, 422)
        saved = self.client.post(BASE + "/schedule", json=schedule)
        self.assertEqual(saved.status_code, 200, saved.text)
        self.assertEqual(self.client.post(BASE + "/schedule", json=schedule).status_code, 409)
        row = saved.json()["data"]
        self.assertNotIn("experiment_progress", row)
        self.assertEqual(self.results(row, remove=[order["id"]]).status_code, 409)
        uploaded = self.results(
            row, [("结果.zip", b"a"), ("结果.zip", b"b"), ("记录.xlsx", b"c"), ("报告.DOCX", b"d")],
            raw_files=[("原始.xls", b"excel"), ("原始.zip", b"zip")],
        )
        self.assertEqual(uploaded.status_code, 200, uploaded.text)
        self.assertEqual(self.results(row, [("旧.doc", b"x")]).status_code, 409)
        row = self.client.post(BASE + "/list", json={}).json()["data"]["items"][0]
        self.assertEqual(row, uploaded.json()["data"])
        self.assertEqual(row["estimated_duration"], "1.5 h")
        self.assertTrue(row["repeat"])
        self.assertEqual(row["remark"], "备注")
        self.assertEqual((row["notebook_no"], row["instrument"]), ("NB-排班", "原仪器"))
        self.assertEqual(row["order_attachments"], [order])
        files = row["experiment_result"]
        self.assertEqual(len(files), 4)
        self.assertNotIn("storage_path", files[0])
        raw_files = row["raw_data"]
        self.assertEqual([file["name"] for file in raw_files], ["原始.xls", "原始.zip"])
        self.assertNotIn("storage_path", raw_files[0])
        raw_url = BASE + "/files/" + str(raw_files[0]["id"])
        self.assertEqual(unpack_download(self.client.get(raw_url).content), b"excel")
        url = BASE + "/files/" + str(files[1]["id"])
        self.assertEqual(unpack_download(self.client.get(url).content), b"b")
        other = self.create().json()["data"]
        self.assertEqual(self.results(other, remove=[files[1]["id"]]).status_code, 409)
        self.assertEqual(self.results(other, remove=[raw_files[0]["id"]]).status_code, 409)
        changed = self.results(
            row, [("新.doc", b"new")], [files[1]["id"], raw_files[0]["id"]], [("新原始.doc", b"raw")],
        ).json()["data"]
        self.assertEqual(len(changed["experiment_result"]), 4)
        self.assertEqual([file["name"] for file in changed["raw_data"]], ["原始.zip", "新原始.doc"])
        self.assertEqual(self.client.get(url).status_code, 404)
        self.assertEqual(self.client.get(raw_url).status_code, 404)
        cleared = self.results(changed, remove=[f["id"] for f in changed["experiment_result"]])
        self.assertEqual(cleared.json()["data"]["experiment_result"], [])
        self.assertEqual(cleared.json()["data"]["raw_data"], changed["raw_data"])

    @mock_download_drm
    def test_raw_only_upload_preserves_legacy_result(self):
        row = self.create().json()["data"]
        relative = f"{row['id']}/result/{'a' * 32}.png"
        path = service._file_path(relative)
        path.parent.mkdir(parents=True)
        path.write_bytes(b"image")
        legacy = DiscoveryAffinityFile(
            detection_id=row["id"], kind="result", original_name="旧图片.png", storage_path=relative,
            byte_size=5, uploaded_by="测试用户",
        )
        self.db.add(legacy)
        self.db.commit()
        response = self.results(row, raw_files=[("采集记录.docx", b"raw")])
        self.assertEqual(response.status_code, 200, response.text)
        saved = response.json()["data"]
        self.assertEqual([file["name"] for file in saved["raw_data"]], ["采集记录.docx"])
        self.assertEqual([file["id"] for file in saved["experiment_result"]], [legacy.id])
        self.assertEqual(unpack_download(self.client.get(f"{BASE}/files/{legacy.id}").content), b"image")

    def test_invalid_batch_rolls_back_new_files_and_removals(self):
        row = self.create().json()["data"]
        row = self.results(row, [("原件.doc", b"file")], raw_files=[("原始.zip", b"file")]).json()["data"]
        remove = [row["experiment_result"][0]["id"], row["raw_data"][0]["id"]]
        for invalid in [("a.xlsx.exe", b"x"), ("空.zip", b""), ("过大.doc", b"a" * 17), ("图片.png", b"x")]:
            with self.subTest(invalid=invalid):
                response = self.results(row, [("结果.docx", b"x")], remove, [("原始.xls", b"x"), invalid])
                self.assertEqual(response.status_code, 422, response.text)
        self.assertEqual(self.results(row, [("图片.png", b"x")]).status_code, 422)
        self.assertEqual(self.client.post(BASE + "/list", json={}).json()["data"]["items"], [row])
        self.assertEqual(len([p for p in self.root.rglob("*") if p.is_file()]), 2)

    def test_result_and_raw_counts_are_limited_separately(self):
        row = self.create().json()["data"]
        results = [("结果.zip", b"x")] * 20
        raw_files = [("原始.xls", b"x")] * 20
        self.assertEqual(self.results(row, results, raw_files=raw_files + raw_files[:1]).status_code, 422)
        self.assertEqual(self.results(row, results + results[:1], raw_files=raw_files).status_code, 422)
        uploaded = self.results(row, results, raw_files=raw_files)
        self.assertEqual(uploaded.status_code, 200, uploaded.text)
        saved = uploaded.json()["data"]
        self.assertEqual((len(saved["experiment_result"]), len(saved["raw_data"])), (20, 20))
        removed = saved["experiment_result"][0]["id"]
        self.assertEqual(self.results(saved, remove=[removed], raw_files=raw_files[:1]).status_code, 422)
        self.assertEqual(self.results(saved, results[:1], [removed]).status_code, 200)

    def test_schedule_saves_multiple_people_and_filters_by_each_name(self):
        row = self.create().json()["data"]
        other = self.create().json()["data"]
        schedule = {
            "id": row["id"], "version": row["version"], "started_at": None, "ended_at": None,
            "experiment_owner": "李紫燕、 王磊 、申钰、王磊", "experimenter": "都璐珩、杨芯怡",
            "experiment_project_category": "T200", "repeat": False, "remark": None,
        }
        invalid = self.client.post(BASE + "/schedule", json=schedule | {"experiment_owner": "李紫燕、名单外"})
        self.assertEqual(invalid.status_code, 422, invalid.text)
        response = self.client.post(BASE + "/schedule", json=schedule)
        self.assertEqual(response.status_code, 200, response.text)
        saved = response.json()["data"]
        self.assertEqual(saved["experiment_owner"], "李紫燕、王磊、申钰")
        self.assertEqual(saved["experimenter"], "都璐珩、杨芯怡")
        for field in ("experiment_owner", "experimenter"):
            for name in saved[field].split("、"):
                with self.subTest(field=field, name=name):
                    page = self.client.post(BASE + "/list", json={field: name}).json()["data"]
                    self.assertEqual([item["id"] for item in page["items"]], [row["id"]])
        for partial in ("王", "%"):
            page = self.client.post(BASE + "/list", json={"experiment_owner": partial}).json()["data"]
            self.assertEqual(page["items"], [])
        cleared = self.client.post(BASE + "/schedule", json=schedule | {
            "version": saved["version"], "experiment_owner": None, "experimenter": None,
        })
        self.assertEqual(cleared.status_code, 200, cleared.text)
        self.assertIsNone(cleared.json()["data"]["experiment_owner"])
        self.assertIsNone(cleared.json()["data"]["experimenter"])
        page = self.client.post(BASE + "/list", json={}).json()["data"]
        self.assertEqual([item["id"] for item in page["items"]], [other["id"], row["id"]])

    def test_schedule_updates_project_status_and_preserves_it_when_omitted(self):
        row = self.create(project_status="待排班").json()["data"]
        schedule = {
            "id": row["id"], "version": row["version"], "started_at": None, "ended_at": None,
            "experiment_owner": None, "experimenter": None, "experiment_project_category": None,
            "repeat": False, "remark": "排班备注",
        }
        self.user.permissions = [PAGE]
        forbidden = self.client.post(BASE + "/schedule", json=schedule | {"project_status": "执行中"})
        self.assertEqual(forbidden.status_code, 403, forbidden.text)
        self.user.permissions.append(SCHEDULE)
        invalid = self.client.post(BASE + "/schedule", json=schedule | {"project_status": "状" * 65})
        self.assertEqual(invalid.status_code, 422, invalid.text)
        unchanged = self.client.post(BASE + "/schedule", json=schedule)
        self.assertEqual(unchanged.status_code, 200, unchanged.text)
        self.assertEqual(unchanged.json()["data"]["project_status"], "待排班")
        schedule["version"] = unchanged.json()["data"]["version"]
        updated = self.client.post(BASE + "/schedule", json=schedule | {"project_status": "执行中"})
        self.assertEqual(updated.status_code, 200, updated.text)
        saved = updated.json()["data"]
        self.assertEqual(saved["project_status"], "执行中")
        self.assertEqual(saved["remark"], "排班备注")
        self.assertEqual(self.client.post(BASE + "/schedule", json=schedule | {"project_status": "完成"}).status_code, 409)
        listed = self.client.post(BASE + "/list", json={"project_status": "执行中"})
        self.assertEqual(listed.json()["data"]["items"], [saved])
        cleared = self.client.post(BASE + "/schedule", json=schedule | {
            "version": saved["version"], "project_status": None,
        })
        self.assertEqual(cleared.status_code, 200, cleared.text)
        self.assertIsNone(cleared.json()["data"]["project_status"])
        listed = self.client.post(BASE + "/list", json={"project_status": "执行中"})
        self.assertEqual(listed.json()["data"]["items"], [])

    def test_project_status_counts_include_all_pages_and_follow_other_filters(self):
        complete = self.create(target_name="PD-1", project_status="完成").json()["data"]
        legacy = self.create(target_name="PD-1", project_status="已完成").json()["data"]
        self.create(target_name="PD-1", project_status="完成")
        unset = self.create(target_name="PD-1").json()["data"]
        self.create(target_name="CD47", project_status="执行中")

        def list_data(**query):
            res = self.client.post(BASE + "/list", json=query)
            self.assertEqual(res.status_code, 200, res.text)
            data = res.json()["data"]
            return data, data["stats"]["project_status_counts"]

        for page in (1, 2):
            data, counts = list_data(page=page, limit=1)
            self.assertEqual(data["page"], page)
            self.assertEqual(len(data["items"]), 1)
            self.assertEqual(data["total"], 5)
            self.assertEqual(counts, {"完成": 2, "已完成": 1, "": 1, "执行中": 1})

        for query, ids in (
            ({"project_status_exact": "完成", "page": 2, "limit": 1}, [complete["id"]]),
            ({"project_status_exact": ""}, [unset["id"]]),
            ({"project_status_exact": "已完成"}, [legacy["id"]]),
            ({"project_status": "已完"}, [legacy["id"]]),
            ({"project_status_exact": "暂停"}, []),
        ):
            data, counts = list_data(target_name="PD", **query)
            self.assertEqual([item["id"] for item in data["items"]], ids)
            self.assertEqual(counts, {"完成": 2, "已完成": 1, "": 1})
        data, counts = list_data(target_name="不存在")
        self.assertEqual(data["total"], 0)
        self.assertEqual(counts, {})

    def test_monthly_stats_count_exact_status_by_order_year_and_month(self):
        for target, status, date in (
            ("PD-1", "完成", "2026-01-01 00:00:00"),
            ("PD-1", "完成", "2026-01-31 23:59:59"),
            ("PD-1", "完成", "2026-02-01 00:00:00"),
            ("PD-1", "完成", "2019-12-31 23:59:59"),
            ("PD-1", "已完成", "2026-02-02 00:00:00"),
            ("PD-1", None, "2024-01-01 00:00:00"),
            ("CD47", "完成", "2026-01-01 00:00:00"),
        ):
            res = self.create(target_name=target, project_status=status, ordered_at=date)
            self.assertEqual(res.status_code, 200, res.text)
        self.user.permissions = [PAGE]

        def monthly(**filters):
            res = self.client.post(BASE + "/monthly-stats", json={"target_name": "PD", **filters})
            self.assertEqual(res.status_code, 200, res.text)
            return [(row["year"], row["month"], row["count"]) for row in res.json()["data"]["months"]]

        self.assertEqual(monthly(project_status_exact="完成"), [(2026, 1, 2), (2026, 2, 1), (2019, 12, 1)])
        self.assertEqual(monthly(), [(2026, 1, 2), (2026, 2, 2), (2024, 1, 1), (2019, 12, 1)])
        self.assertEqual(monthly(project_status_exact="", limit=1, page=2), [(2024, 1, 1)])
        self.assertEqual(monthly(project_status_exact="暂停"), [])
        self.assertEqual(monthly(
            project_status_exact="完成", ordered_at_start="2026-01-31 23:59:59", ordered_at_end="2026-02-01 00:00:00",
        ), [(2026, 1, 1), (2026, 2, 1)])
        self.assertEqual(self.client.post(BASE + "/monthly-stats", json={
            "ordered_at_start": "2026-02-01 00:00:00", "ordered_at_end": "2026-01-31 23:59:59",
        }).status_code, 422)

    def test_list_filters_and_ordered_at_range(self):
        first = self.create(
            target_name="PD-1", experiment_type="SPR", project_level="A", project_status="待排班",
            pm="张三", notebook_no="NB-101", ordered_at="2026-12-18 10:00:00",
        ).json()["data"]
        scheduled = self.client.post(BASE + "/schedule", json={
            "id": first["id"], "version": first["version"], "started_at": None, "ended_at": None,
            "experiment_owner": "李紫燕", "experimenter": "甲同学",
            "experiment_project_category": "T200", "repeat": False, "remark": None,
        })
        self.assertEqual(scheduled.status_code, 200, scheduled.text)
        self.user.display_name = "其他人"
        second = self.create(
            target_name="CD47", experiment_type="BLI", project_level="B", project_status="已完成",
            pm="李四", notebook_no="NB-202", ordered_at="2026-12-20 15:00:00",
        ).json()["data"]
        self.user.display_name = "测试用户"
        for query in (
            {"target_name": "PD"},
            {"experiment_type": "SP"},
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
        listed = self.client.post(BASE + "/list", json={})
        self.assertEqual(listed.status_code, 200, listed.text)
        items = listed.json()["data"]["items"]
        self.assertEqual([item["id"] for item in items], [second["id"], first["id"]])
        self.assertTrue(all("experiment_progress" not in item for item in items))
        bad = self.client.post(BASE + "/list", json={
            "ordered_at_start": "2026-12-20 00:00:00", "ordered_at_end": "2026-12-18 00:00:00",
        })
        self.assertEqual(bad.status_code, 422)
