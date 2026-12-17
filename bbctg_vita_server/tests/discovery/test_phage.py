import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import patch

from fastapi.testclient import TestClient

from db.session import get_db
from main import create_app
from models.discovery import DiscoveryPhage, DiscoveryWorkbench
from models.molecular_cell import MolecularLibraryOrder
from models.system import SysFeatureFlag
from modules.auth.dependencies import get_current_user
from modules.auth.permissions import UserContext, get_user_context
from modules.discovery.phage import service
from modules.system.features import list_feature_flags
from modules.system.service import list_permissions
from support import DbTestCase, mock_download_drm, unpack_download

BASE = "/api/discovery/phage"


@mock_download_drm
class PhageTests(DbTestCase):
    tables = (DiscoveryPhage, DiscoveryWorkbench, MolecularLibraryOrder, SysFeatureFlag)

    def setUp(self):
        super().setUp()
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.enterContext(patch.object(service, "_root", return_value=self.root))
        self.permissions = ["discovery.page.phage", "discovery.phage.create"]
        app = create_app()
        app.dependency_overrides[get_db] = lambda: self.db
        app.dependency_overrides[get_current_user] = lambda: SimpleNamespace(
            id=2, username="tester", display_name="测试员", is_superuser=False,
        )
        app.dependency_overrides[get_user_context] = lambda: UserContext(2, "tester", "测试员", [], self.permissions)
        self.client = TestClient(app)
        self.addCleanup(self.client.close)

    def create(self, files=(), **fields):
        payload = json.dumps({"project_code": " P1 ", **fields})
        return self.client.post(f"{BASE}/create", data={"payload": payload}, files=files)

    def update(self, item, files=(), removed=None, **fields):
        return self.client.post(f"{BASE}/update", data={
            "record_id": item["id"], "revision": item["revision"], "payload": json.dumps(fields),
            "removed": json.dumps(removed or {}),
        }, files=files)

    def expand(self, item, files=(), removed=None, **fields):
        return self.client.post(f"{BASE}/expand", data={
            "record_id": item["id"], "revision": item["revision"], "payload": json.dumps(fields),
            "removed": json.dumps(removed or {}),
        }, files=files)

    def test_expand_creates_independent_record_and_files(self):
        item = self.create([
            ("detection_qc", ("a.pdf", b"first")), ("detection_qc", ("a.pdf", b"second")),
            ("ngs_qc", ("b.zip", b"original")),
        ], owner="原负责人", library_code="L1", library_completed_at="2026-12-16 10:15:20").json()["data"]
        response = self.expand(item, [("detection_qc", ("new.pdf", b"new"))], {"detection_qc": [0]},
                               owner="新负责人", phage_code="P2")
        self.assertEqual(response.status_code, 200, response.text)
        copy = response.json()["data"]
        self.assertNotEqual(copy["id"], item["id"])
        self.assertEqual((copy["owner"], copy["phage_code"]), ("新负责人", "P2"))
        for key in ("project_code", "library_code", "library_completed_at"):
            self.assertEqual(copy[key], item[key])
        self.assertEqual(copy["files"]["detection_qc"], ["a.pdf", "new.pdf"])
        self.assertEqual(copy["files"]["ngs_qc"], ["b.zip"])
        self.assertEqual(self.client.get(f"{BASE}/list").json()["data"]["items"], [copy, item])
        self.assertEqual(service.attachment(self.db, copy["id"], "detection_qc", 0)[0].read_bytes(), b"second")
        self.permissions.append("discovery.phage.edit")
        self.assertEqual(self.update(copy, removed={"detection_qc": [0], "ngs_qc": [0]}).status_code, 200)
        for field, index, content in (("detection_qc", 0, b"first"), ("detection_qc", 1, b"second"),
                                      ("ngs_qc", 0, b"original")):
            self.assertEqual(service.attachment(self.db, item["id"], field, index)[0].read_bytes(), content)

    def test_expand_checks_create_permission_revision_and_rolls_back_files(self):
        item = self.create([("detection_qc", ("a.pdf", b"original"))]).json()["data"]
        for codes in (["discovery.page.phage"], ["discovery.page.phage", "discovery.phage.edit"],
                      ["discovery.phage.create"]):
            self.permissions[:] = codes
            self.assertEqual(self.expand(item).status_code, 403)
        self.permissions[:] = ["discovery.page.phage", "discovery.phage.create"]
        existing = set(self.root.iterdir())
        self.assertEqual(self.expand({**item, "id": 99999}).status_code, 404)
        self.assertEqual(self.expand({**item, "revision": "0" * 64}).status_code, 409)
        self.assertEqual(self.expand(item, project_code=" ").status_code, 422)
        self.assertEqual(self.expand(item, removed={"detection_qc": [1]}).status_code, 422)
        self.assertEqual(self.expand(item, [("ngs_qc", ("bad.exe", b"bad"))]).status_code, 422)
        self.assertEqual(set(self.root.iterdir()), existing)
        self.assertEqual(self.client.get(f"{BASE}/list").json()["data"]["items"], [item])

    def test_expand_incomplete_record_requires_project_and_preserves_legacy_text(self):
        self.db.add(DiscoveryPhage(project_code="", created_by="交接人", sequencing_qc="旧文本"))
        self.db.commit()
        item, = self.client.get(f"{BASE}/list").json()["data"]["items"]
        self.assertEqual(self.expand(item).status_code, 422)
        copy = self.expand(item, project_code="P2").json()["data"]
        self.assertEqual(copy["sequencing_qc"], "旧文本")
        self.assertEqual(self.db.get(DiscoveryPhage, copy["id"]).created_by, "测试员")
        self.assertEqual(self.client.get(f"{BASE}/list").json()["data"]["items"], [copy, item])

    def test_workbench_detail_uses_library_source_and_checks_both_pages(self):
        item = self.create(library_code="L1", pm="快照", target_type="当前记录").json()["data"]
        schedule = {
            "harvest_date": "2026-12-01", "boost_date": None, "immune_owner": "测试员甲",
            "cell_collector": "测试员乙", "boost_antigen": "占位甲", "boost_cells": "占位乙", "remark": "日程备注",
        }
        self.db.add_all([
            DiscoveryWorkbench(discovery_id="D1", project_code="P1", pm="其他安排"),
            DiscoveryWorkbench(discovery_id="D2", project_code="P1", pm="工作台", target_codes=["T1", "T2"],
                               mouse_count=0, screening_methods="A,B", **schedule),
            MolecularLibraryOrder(library_order_id="O1", library_code="L1", build_type="phage_display",
                                  source_discovery_id="D2"),
        ])
        self.db.commit()
        url = f"{BASE}/{item['id']}/workbench"
        for page in ("discovery.page.phage", "discovery.page.workbench"):
            self.permissions[:] = [page]
            self.assertEqual(self.client.get(url).status_code, 403)
        self.permissions[:] = ["discovery.page.phage", "discovery.page.workbench"]
        result = self.client.get(url).json()["data"]["item"]
        self.assertEqual(result["pm"], "工作台")
        self.assertEqual(result["target_codes"], ["T1", "T2"])
        self.assertEqual(result["mouse_count"], 0)
        self.assertEqual(result["screening_methods"], ["A", "B"])
        self.assertEqual({key: result[key] for key in schedule}, schedule)
        self.assertFalse({"target_type", "library_code", "created_by"} & result.keys())
        self.assertEqual(self.client.get(f"{BASE}/list").json()["data"]["items"], [item])

    def test_workbench_detail_only_falls_back_to_unique_project(self):
        self.permissions.append("discovery.page.workbench")
        item = self.create().json()["data"]
        url = f"{BASE}/{item['id']}/workbench"
        self.assertEqual(self.client.get(f"{BASE}/99999/workbench").status_code, 404)
        self.assertIsNone(self.client.get(url).json()["data"]["item"])
        self.db.add(DiscoveryWorkbench(discovery_id="D1", project_code="P1", experiment_id="E1"))
        self.db.add(MolecularLibraryOrder(library_order_id="O2", library_code="L2", build_type="phage_display",
                                          source_discovery_id="D2"))
        self.db.add(DiscoveryWorkbench(discovery_id="D2", project_code="P2"))
        self.db.commit()
        self.assertEqual(self.client.get(url).json()["data"]["item"]["experiment_id"], "E1")
        wrong = self.create(library_code="L2").json()["data"]
        self.assertIsNone(self.client.get(f"{BASE}/{wrong['id']}/workbench").json()["data"]["item"])
        self.db.add(DiscoveryWorkbench(discovery_id="D3", project_code="P1"))
        self.db.commit()
        result = self.client.get(url).json()["data"]
        self.assertIsNone(result["item"])
        self.assertIn("多条", result["message"])

    def test_edit_only_changes_selected_record_and_checks_revision(self):
        item = self.create(target_name="甲", owner="原负责人").json()["data"]
        other = self.create(target_name="乙").json()["data"]
        for codes in (["discovery.page.phage"], ["discovery.page.phage", "discovery.phage.create"],
                      ["discovery.phage.edit"]):
            self.permissions[:] = codes
            self.assertEqual(self.update(item, owner="无权限").status_code, 403)
        self.permissions[:] = ["discovery.page.phage", "discovery.phage.edit"]
        self.assertEqual(self.create().status_code, 403)
        self.assertEqual(self.update({**item, "id": 99999}).status_code, 404)
        for fields in ({"project_code": " "}, {"created_by": "他人"}, {"id": other["id"]},
                       {"panning_time": "12:00"}, {"library_code": "1" * 65}, {"ngs_qc": "test"}):
            self.assertEqual(self.update(item, **fields).status_code, 422)
        response = self.update(item, owner="", target_name=" 修改 ", harvest_date="2026-11-01",
                               library_completed_at="2026-12-15 11:12:13")
        self.assertEqual(response.status_code, 200, response.text)
        edited = response.json()["data"]
        self.assertEqual((edited["id"], edited["project_code"], edited["target_name"]), (item["id"], "P1", "修改"))
        self.assertEqual(edited["library_completed_at"], "2026-12-15 11:12:13")
        self.assertEqual(edited["owner"], "")
        self.assertEqual(self.update(item, owner="过期").status_code, 409)
        self.db.expire_all()
        self.assertEqual(self.client.get(f"{BASE}/list").json()["data"]["items"], [other, edited])

    def test_project_status_choices(self):
        self.permissions.append("discovery.phage.edit")
        self.assertEqual(self.create(project_status="其他").status_code, 422)
        item = self.create(project_status="未开始").json()["data"]
        self.assertEqual(item["project_status"], "未开始")
        self.assertEqual(self.update(item, project_status="其他").status_code, 422)
        item = self.update(item, project_status="进行中").json()["data"]
        self.assertEqual(item["project_status"], "进行中")
        self.assertEqual(self.expand(item, project_status="其他").status_code, 422)
        copy = self.expand(item, project_status="已完成").json()["data"]
        self.assertEqual(copy["project_status"], "已完成")
        self.assertEqual(self.update(item, project_status="").json()["data"]["project_status"], "")

    def test_legacy_project_status_can_be_kept_when_editing(self):
        self.permissions.append("discovery.phage.edit")
        self.db.add(DiscoveryPhage(project_code="P1", project_status="旧状态", created_by="测试员"))
        self.db.commit()
        item, = self.client.get(f"{BASE}/list").json()["data"]["items"]
        saved = self.update(item, project_status="旧状态", owner="甲").json()["data"]
        self.assertEqual(saved["project_status"], "旧状态")
        self.assertEqual(self.expand(saved).status_code, 422)

    def test_edit_incomplete_handoff_keeps_creator_and_legacy_text(self):
        self.db.add(DiscoveryPhage(project_code="", created_by="交接人", sequencing_qc="旧记录"))
        self.db.commit()
        self.permissions.append("discovery.phage.edit")
        item, = self.client.get(f"{BASE}/list").json()["data"]["items"]
        saved = self.update(item, project_code="", effective_library_size="补录").json()["data"]
        self.assertEqual(saved["sequencing_qc"], "旧记录")
        self.assertEqual(saved["effective_library_size"], "补录")
        self.assertEqual(self.update(saved, project_code="P2").json()["data"]["project_code"], "P2")
        self.assertEqual(self.db.get(DiscoveryPhage, item["id"]).created_by, "交接人")

    def test_edit_attachments_preserves_unmodified_files_and_rolls_back_on_failure(self):
        item = self.create([("detection_qc", ("a.pdf", b"first")), ("detection_qc", ("a.pdf", b"second")),
                            ("ngs_qc", ("b.zip", b"opaque"))]).json()["data"]
        self.permissions.append("discovery.phage.edit")
        existing = set(self.root.iterdir())
        for removed in ({"detection_qc": [-1]}, {"ngs_qc": [1]}, {"owner": [0]}, {"ngs_qc": "0"}):
            self.assertEqual(self.update(item, removed=removed).status_code, 422)
        self.assertEqual(self.update(item, [("detection_qc", ("a.pdf", b"extra"))] * 19).status_code, 422)
        removed = {"detection_qc": [0]}
        uploads = [("detection_qc", ("a.pdf", b"third"))]
        failed = self.update(item, [*uploads, ("ngs_qc", ("bad.exe", b"bad"))], removed, owner="不应写入")
        self.assertEqual(failed.status_code, 422)
        self.assertEqual(set(self.root.iterdir()), existing)
        self.assertEqual(self.client.get(f"{BASE}/list").json()["data"]["items"], [item])
        edited = self.update(item, uploads, removed).json()["data"]
        self.assertEqual(edited["files"], item["files"])
        self.assertNotEqual(edited["revision"], item["revision"])
        self.assertEqual(self.update(item, removed=removed).status_code, 409)
        self.assertEqual(len(set(self.root.iterdir()) & existing), 2)
        for field, index, content in (("detection_qc", 0, b"second"), ("detection_qc", 1, b"third"), ("ngs_qc", 0, b"opaque")):
            url = f"{BASE}/files/{item['id']}/{field}/{index}"
            self.assertEqual(unpack_download(self.client.get(url).content), content)
        cleared = self.update(edited, removed={"ngs_qc": [0]}).json()["data"]
        self.assertEqual(cleared["files"]["ngs_qc"], [])

    def test_round_trip_and_download(self):
        self.assertEqual(self.client.get(f"{BASE}/list").json()["data"]["items"], [])
        files = [
            ("detection_qc", ("a.XLSX", b"first")), ("detection_qc", ("a.XLSX", b"second")),
            ("ngs_qc", ("b.fasta", b"opaque")), ("ngs_qc", ("c.tif", b"image")),
            ("ngs_qc", ("d.7z", b"archive")), ("ngs_qc", ("e.pdf", b"doc")),
        ]
        response = self.create(files, harvest_date="2026-10-01", ngs_date="2026-11-02",
                               panning_time="2026-11-01 14:20:31")
        self.assertEqual(response.status_code, 200, response.text)
        item = response.json()["data"]
        self.assertEqual(item["project_code"], "P1")
        self.assertEqual(item["files"]["detection_qc"], ["a.XLSX", "a.XLSX"])
        self.assertEqual(item["files"]["sequencing_qc"], [])
        self.db.expire_all()
        self.permissions.remove("discovery.phage.create")
        self.assertEqual(self.client.get(f"{BASE}/list").json()["data"]["items"], [item])
        url = f"{BASE}/files/{item['id']}"
        self.assertEqual(unpack_download(self.client.get(f"{url}/detection_qc/1").content), b"second")
        self.assertEqual(unpack_download(self.client.get(f"{url}/ngs_qc/2").content), b"archive")
        for path in ("ngs_qc/-1", "ngs_qc/4", "created_by/0"):
            self.assertEqual(self.client.get(f"{url}/{path}").status_code, 404)

    def test_library_fields_round_trip_and_optional_values(self):
        fields = {
            "library_code": "0001",
            "effective_library_size": "待登记",
            "library_completed_at": "2026-12-16 12:30:01",
        }
        response = self.create(**fields)
        self.assertEqual(response.status_code, 200, response.text)
        item = response.json()["data"]
        self.assertEqual({key: item[key] for key in fields}, fields)
        self.db.expire_all()
        self.assertEqual(self.client.get(f"{BASE}/list").json()["data"]["items"], [item])
        for payload in ({}, dict.fromkeys(fields, "")):
            row = self.create(**payload).json()["data"]
            self.assertTrue(all(row[key] == "" for key in fields))
            saved = self.db.get(DiscoveryPhage, row["id"])
            self.assertTrue(all(getattr(saved, key) is None for key in fields))

    def test_sequencing_attachments(self):
        names = ["a.SPF", "说明.txt", "c.FASTA", "d.clc", "e.ZIP", "f.7z", "g.rar", "h.tar.gz"]
        names.extend(["x" * 150 + ".fa"] * 12)
        files = [("sequencing_qc", (name, str(i).encode())) for i, name in enumerate(names)]
        self.assertEqual(self.create(files + files[:1]).status_code, 422)
        response = self.create(files)
        self.assertEqual(response.status_code, 200, response.text)
        item = response.json()["data"]
        self.assertEqual(item["files"]["sequencing_qc"], names)
        self.db.expire_all()
        entries = self.db.get(DiscoveryPhage, item["id"]).sequencing_qc
        self.assertIsInstance(entries, list)
        self.assertEqual([entry["name"] for entry in entries], names)
        self.assertEqual({entry["key"] for entry in entries}, {path.name for path in self.root.iterdir()})
        self.assertEqual(self.client.get(f"{BASE}/list").json()["data"]["items"], [item])
        url = f"{BASE}/files/{item['id']}/sequencing_qc"
        for index in (0, 3, 7, 19):
            self.assertEqual(unpack_download(self.client.get(f"{url}/{index}").content), str(index).encode())
        self.assertEqual(self.client.get(f"{url}/20").status_code, 404)

    def test_legacy_sequencing_text_is_not_a_download(self):
        self.db.add(DiscoveryPhage(project_code="P0", sequencing_qc="001"))
        self.db.commit()
        item = self.client.get(f"{BASE}/list").json()["data"]["items"][0]
        self.assertEqual(item["sequencing_qc"], "001")
        self.assertEqual(self.client.get(f"{BASE}/files/{item['id']}/sequencing_qc/0").status_code, 404)

    def test_validation_and_cleanup(self):
        missing_source = self.create(project_code=" ")
        self.assertEqual(missing_source.status_code, 422)
        self.assertEqual(missing_source.json()["message"], "请填写来源")
        for fields in ({"ngs_date": "2026-02-30"}, {"panning_time": "12:00"},
                       {"library_code": "A" * 65}, {"effective_library_size": "B" * 65},
                       {"library_completed_at": "2026-02-30 10:00:00"},
                       {"created_by": "other"}, {"ngs_qc": "file"}, {"sequencing_qc": "file"}, {"pm": "A" * 129}):
            self.assertEqual(self.create(**fields).status_code, 422)
        for name, content in (("a.zip", b"zip"), ("b.fa", b"text"), ("c.jpg", b"")):
            files = [("detection_qc", ("a.pdf", b"valid")), ("detection_qc", (name, content))]
            self.assertEqual(self.create(files).status_code, 422)
        for name, content in (("a.exe", b"invalid"), ("b.txt", b"")):
            self.assertEqual(self.create([("sequencing_qc", (name, content))]).status_code, 422)
        with patch.object(self.db, "commit", side_effect=RuntimeError("commit failed")):
            with self.assertRaises(RuntimeError):
                self.create([("sequencing_qc", ("a.spf", b"opaque")), ("ngs_qc", ("test.zip", b"archive"))])
        self.assertEqual(list(self.root.iterdir()), [])
        self.assertEqual(self.db.query(DiscoveryPhage).count(), 0)

    def test_permission_and_menu_catalog(self):
        permissions = {item["code"]: item for item in list_permissions()}
        page = permissions["discovery.page.phage"]
        self.assertEqual(page["route_path"], "/discovery/phage")
        create = permissions["discovery.phage.create"]
        self.assertEqual(create["parent_code"], page["code"])
        self.assertEqual(create["action"], "create")
        self.assertEqual(create["resource"], "discovery_phage")
        edit = permissions["discovery.phage.edit"]
        self.assertEqual(edit["parent_code"], page["code"])
        self.assertEqual(edit["action"], "edit")
        flags = {item["code"]: item for item in list_feature_flags(self.db)}
        menu = flags["menu.discovery.phage"]
        self.assertEqual(menu["config"]["parent_code"], "menu.discovery")
        self.assertEqual(menu["config"]["path"], page["route_path"])

    def test_permissions_and_no_attachments(self):
        workbench = ["discovery.page.workbench", "discovery.workbench.edit", "discovery.workbench.immune_edit"]
        for codes in ([], workbench, ["discovery.phage.create"]):
            with self.subTest(codes=codes):
                self.permissions[:] = codes
                self.assertEqual(self.client.get(f"{BASE}/list").status_code, 403)
                self.assertEqual(self.client.get(f"{BASE}/files/1/ngs_qc/0").status_code, 403)
                self.assertEqual(self.create().status_code, 403)
        self.permissions[:] = ["discovery.page.phage", *workbench]
        self.assertEqual(self.client.get(f"{BASE}/list").status_code, 200)
        self.assertEqual(self.create([("detection_qc", ("test.pdf", b"doc"))]).status_code, 403)
        self.assertEqual(list(self.root.iterdir()), [])
        self.assertEqual(self.db.query(DiscoveryPhage).count(), 0)
        self.permissions[:] = ["discovery.page.phage", "discovery.phage.create"]
        response = self.create()
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(response.json()["data"]["files"], {"ngs_qc": [], "detection_qc": [], "sequencing_qc": []})
