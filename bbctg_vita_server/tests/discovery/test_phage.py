import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import patch

from fastapi.testclient import TestClient

from db.session import get_db
from main import create_app
from models.discovery import DiscoveryPhage, DiscoveryWorkbench
from models.molecular_cell import MolecularDetectionFile, MolecularDetectionOrder, MolecularLibraryOrder
from models.system import SysFeatureFlag, SysOperationLog, SysOperationLogItem
from modules.auth.dependencies import get_current_user
from modules.auth.permissions import UserContext, get_user_context
from modules.discovery.phage import service
from modules.molecular_cell.detection_synthesis import service as detection
from modules.system.features import list_feature_flags
from modules.system.service import list_permissions
from support import DbTestCase, mock_download_drm, unpack_download

BASE = "/api/discovery/phage"


@mock_download_drm
class PhageTests(DbTestCase):
    tables = (
        DiscoveryPhage, DiscoveryWorkbench, MolecularLibraryOrder, MolecularDetectionOrder, MolecularDetectionFile,
        SysFeatureFlag, SysOperationLog, SysOperationLogItem,
    )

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

    def handoff(self, item):
        return self.client.post(f"{BASE}/{item['id']}/handoff-display", json={"revision": item["revision"]})

    def detection_handoff(self, item, **data):
        return self.client.post(f"{BASE}/{item['id']}/handoff-detection", json={
            "revision": item["revision"], "data": data,
        })

    def test_detection_handoff_independent_order_with_separate_file_copies(self):
        self.enterContext(patch.object(detection, "_uploads_root", return_value=self.root / "copies"))
        item = self.create([
            ("sequencing_qc", ("same.txt", b"first")), ("sequencing_qc", ("same.txt", b"second")),
            ("ngs_qc", ("other.zip", b"not included")), ("detection_qc", ("report.pdf", b"not included")),
        ], target_name="靶点甲", pm="项目员", mouse_strain="RN").json()["data"]
        self.assertEqual(self.detection_handoff(item).status_code, 403)
        self.permissions.extend(["discovery.phage.handoff", "discovery.phage.edit"])
        self.assertEqual(self.detection_handoff(item).status_code, 422)
        ready = self.handoff(item).json()["data"]["record"]
        self.assertEqual(self.detection_handoff(item).status_code, 409)
        self.assertEqual(self.detection_handoff(ready, source_transfection_id="1").status_code, 422)
        self.assertEqual(self.detection_handoff(ready, test_sent_on="无效日期").status_code, 422)
        self.assertEqual(self.detection_handoff(ready, source_discovery_id="D404").status_code, 422)
        self.assertEqual(self.db.query(MolecularDetectionOrder).count(), 0)
        self.db.add(DiscoveryWorkbench(discovery_id="D1", project_code="P1"))
        self.db.commit()
        response = self.detection_handoff(
            ready, target_codes="T1、T2", plate_nos="A\nB\nA", source_discovery_id="D1", species="甲",
            project_abbr="P", synthesis_subtype="乙", test_sent_on="2026-12-17", synthesis_on="2026-12-18",
            instrument_on="2026-12-16", remark="两行\n备注", sequence_analyst="分析员",
        )
        self.assertEqual(response.status_code, 200, response.text)
        order = self.db.query(MolecularDetectionOrder).one()
        self.assertEqual(response.json()["data"]["detection_order_id"], order.detection_order_id)
        self.assertTrue(order.detection_order_id.startswith("DET-"))
        self.assertEqual(order.source_phage_id, item["id"])
        self.assertIsNone(order.source_transfection_id)
        self.assertIsNone(order.source_transfection_order_id)
        self.assertEqual(order.transfection_type, "")
        self.assertEqual((order.project_code, order.target_name, order.pm, order.mouse_strain), ("P1", "靶点甲", "项目员", "RN"))
        self.assertEqual((order.target_codes, order.plate_nos, order.source_status), (["T1", "T2"], ["A", "B"], "待检测"))
        self.assertEqual((order.sequence_analyst, order.remark, str(order.test_sent_on)), ("分析员", "两行\n备注", "2026-12-17"))
        self.assertEqual(self.detection_handoff(ready).status_code, 409)
        self.assertEqual(self.db.query(MolecularDetectionOrder).count(), 1)
        files = detection.serialize_rows(self.db, [order])[0]["files"]
        self.assertEqual([file["original_name"] for file in files], ["same.txt", "same.txt"])
        self.assertEqual(self.update(ready, removed={"sequencing_qc": [0, 1]}).status_code, 200)
        self.assertEqual([detection.file_download(self.db, file["id"])[0].read_bytes() for file in files],
                         [b"first", b"second"])

    def test_detection_expanded_handoff_without_files_and_rollback_on_failure(self):
        self.enterContext(patch.object(detection, "_uploads_root", return_value=self.root / "copies"))
        self.permissions.append("discovery.phage.handoff")
        item = self.create(target_name="甲").json()["data"]
        expanded = self.expand(item).json()["data"]
        response = self.detection_handoff(expanded, source_transfection_order_id="手填编号")
        self.assertEqual(response.status_code, 200, response.text)
        order = self.db.query(MolecularDetectionOrder).one()
        self.assertEqual(order.source_phage_id, expanded["id"])
        self.assertIsNone(order.source_transfection_id)
        self.assertEqual(order.source_transfection_order_id, "手填编号")
        self.assertEqual(self.db.query(MolecularDetectionFile).count(), 0)
        another = self.expand(item, [("sequencing_qc", ("copy.txt", b"original"))]).json()["data"]
        with patch.object(self.db, "commit", side_effect=RuntimeError("commit failed")):
            with self.assertRaises(RuntimeError):
                self.detection_handoff(another)
        self.assertEqual(self.db.query(MolecularDetectionOrder).count(), 1)
        self.assertEqual(self.db.query(MolecularDetectionFile).count(), 0)
        self.assertFalse(any(p.is_file() for p in (self.root / "copies").rglob("*")))
        self.assertEqual(service.attachment(self.db, another["id"], "sequencing_qc", 0)[0].read_bytes(), b"original")

    def test_ngs_sample_handoff_checks_source_revision_and_saves_only_sample_fields(self):
        source = self.create(target_name="甲", pm="项目员", ngs_batch="B1").json()["data"]
        sample = {
            "received_on": "2026-12-17", "plasmid_handoff_person": "交接员", "source_project_code": "P1",
            "mouse_strain": "RN", "target_name": "甲", "target_codes": ["T1"], "study_type": "公司内部研发",
            "pm": "项目员", "priority": "正常", "sample_batch": "B1", "sample_concentration": "登记值",
            "positive_rate": "已登记", "sample_qc": "手填结论",
        }

        def submit(item, **changes):
            return self.client.post(f"{BASE}/{item['id']}/handoff-ngs", json={
                "revision": item["revision"], "sample": {**sample, **changes},
            })

        self.assertEqual(submit(source).status_code, 403)
        self.permissions.append("discovery.phage.handoff")
        self.assertEqual(submit(source).status_code, 422)
        ready = self.handoff(source).json()["data"]["record"]
        self.assertEqual(submit(source).status_code, 409)
        self.assertEqual(submit(ready, sample_qc="  ").status_code, 422)
        self.assertEqual(submit(ready, id="1").status_code, 422)
        self.assertEqual(submit(ready, target_codes="T1").status_code, 422)
        self.assertEqual(submit(ready, received_on="无效日期").status_code, 422)
        self.db.rollback()
        self.permissions.append("molecular.library.type.phage_display")
        self.assertEqual(submit(ready).status_code, 403)
        self.db.rollback()
        self.assertEqual(self.db.query(MolecularLibraryOrder).count(), 1)
        self.permissions.pop()
        response = submit(ready)
        self.assertEqual(response.status_code, 200, response.text)
        order = self.db.get(MolecularLibraryOrder, response.json()["data"]["id"])
        self.assertEqual(order.build_type, "phage_ngs")
        self.assertEqual({key: order.to_dict()[key] for key in sample}, sample)
        self.assertEqual(self.client.get(f"{BASE}/list").json()["data"]["items"], [ready])
        copy = self.expand(ready).json()["data"]
        self.permissions.extend(["molecular.library.type.phage_display", "molecular.library.phage_ngs.sample"])
        self.assertEqual(submit(copy, sample_batch="B2").status_code, 200)
        self.assertEqual(self.db.query(MolecularLibraryOrder).filter_by(build_type="phage_ngs").count(), 2)

    def test_manual_handoff_creates_an_independent_order_once(self):
        self.permissions.append("discovery.phage.handoff")
        self.db.add(MolecularLibraryOrder(library_order_id="OTHER", build_type="phage_display", source_project_code="P1"))
        self.db.commit()
        item = self.create(target_name="甲", target_type="分泌型", pm="项目员", mouse_strain="RN",
                           harvest_date="2026-12-02", experiment_type="抗体发现", objective="补充信息").json()["data"]
        self.assertEqual(item["display_handoff_status"], "pending")
        response = self.handoff(item)
        self.assertEqual(response.status_code, 200, response.text)
        result = response.json()["data"]
        self.assertTrue(result["created"])
        saved = result["record"]
        self.assertEqual(saved["display_handoff_status"], "done")
        self.assertNotEqual(item["revision"], saved["revision"])
        order = self.db.query(MolecularLibraryOrder).filter_by(library_order_id=result["library_order_id"]).one()
        self.assertNotEqual(order.library_order_id, "OTHER")
        self.assertEqual((order.build_type, order.source_project_code, order.target_name, order.pm),
                         ("phage_display", "P1", "甲", "项目员"))
        self.assertEqual((order.target_forms, order.mouse_strain, str(order.instrument_on)), ("分泌", "RN", "2026-12-02"))
        self.assertEqual((order.source_experiment_type, order.project_goal, order.created_by),
                         ("抗体发现", "补充信息", "测试员"))
        self.assertEqual(self.handoff(item).status_code, 409)
        self.assertFalse(self.handoff(saved).json()["data"]["created"])
        self.assertEqual(self.db.query(MolecularLibraryOrder).count(), 2)
        self.assertEqual(self.db.query(DiscoveryPhage).one().source_library_order_id, order.library_order_id)
        self.db.expire_all()
        self.assertEqual(self.client.get(f"{BASE}/list").json()["data"]["items"], [saved])

    def test_handoff_fills_only_linked_order_blanks_and_excludes_expansions(self):
        self.permissions.append("discovery.phage.handoff")
        order = MolecularLibraryOrder(library_order_id="O1", source_discovery_id="D1", build_type="phage_display",
                                      pm="原PM", status="进行中", source_project_code="P1", library_code="S101")
        row = DiscoveryPhage(project_code="P1", source_library_order_id="O1", pm="其他PM", objective="补齐目标")
        self.db.add_all([order, row])
        self.db.commit()
        item, = self.client.get(f"{BASE}/list").json()["data"]["items"]
        self.assertEqual(item["display_handoff_status"], "pending")
        result = self.handoff(item).json()["data"]
        self.assertFalse(result["created"])
        self.assertEqual((order.project_goal, order.pm, order.status, order.library_code), ("补齐目标", "原PM", "进行中", "S101"))
        copy = self.expand(result["record"]).json()["data"]
        self.assertEqual(copy["display_handoff_status"], "expanded")
        self.assertEqual(self.handoff(copy).status_code, 422)
        self.assertEqual(self.db.query(MolecularLibraryOrder).count(), 1)
        self.assertIsNone(self.db.get(DiscoveryPhage, copy["id"]).source_library_order_id)

    def test_legacy_expansion_is_resolved_without_rewriting_history(self):
        self.permissions.append("discovery.phage.handoff")
        source = DiscoveryPhage(project_code="P2")
        self.db.add(source)
        self.db.flush()
        source.display_handoff_status = None
        log = SysOperationLog(action="create", operation_name="展开并新增噬菌体记录", result="success")
        log.items.append(SysOperationLogItem(entity_type="DiscoveryPhage", table_name="discovery_phage",
                                             entity_id=str(source.id), change_type="create"))
        self.db.add(log)
        self.db.commit()
        item, = self.client.get(f"{BASE}/list").json()["data"]["items"]
        self.assertEqual(item["display_handoff_status"], "expanded")
        self.db.expire_all()
        self.assertEqual(self.handoff(item).status_code, 422)
        self.assertIsNone(self.db.query(DiscoveryPhage.display_handoff_status).scalar())
        self.assertEqual(self.db.query(MolecularLibraryOrder).count(), 0)

    def test_handoff_checks_permission_scope_and_validates_before_creation(self):
        self.assertEqual(self.create(display_handoff_status="done").status_code, 422)
        item = self.create(experiment_type="其他").json()["data"]
        self.assertEqual(self.handoff(item).status_code, 403)
        self.permissions[:] = ["discovery.phage.handoff"]
        self.assertEqual(self.handoff(item).status_code, 403)
        self.permissions.extend(["discovery.page.phage", "molecular.library.type.phage_ngs"])
        self.assertEqual(self.handoff(item).status_code, 403)
        self.permissions.pop()
        self.assertEqual(self.handoff(item).status_code, 422)
        self.assertEqual(self.db.query(MolecularLibraryOrder).count(), 0)
        self.assertEqual(self.db.get(DiscoveryPhage, item["id"]).display_handoff_status, "pending")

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

    def test_internal_library_link_is_not_writable_or_copied_on_expand(self):
        source = DiscoveryPhage(project_code="P1", source_library_order_id="O1")
        self.db.add(source)
        self.db.commit()
        item, = self.client.get(f"{BASE}/list").json()["data"]["items"]
        self.assertNotIn("source_library_order_id", item)
        self.permissions.append("discovery.phage.edit")
        self.assertEqual(self.create(source_library_order_id="O2").status_code, 422)
        self.assertEqual(self.update(item, source_library_order_id="O2").status_code, 422)
        copy = self.expand(item).json()["data"]
        self.assertIsNone(self.db.get(DiscoveryPhage, copy["id"]).source_library_order_id)
        self.assertEqual(source.source_library_order_id, "O1")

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

    def test_delete_requires_both_permissions_and_preserves_other_records_and_orders(self):
        item = self.create([("detection_qc", ("report.pdf", b"report"))], target_name="甲").json()["data"]
        other = self.expand(item).json()["data"]
        self.permissions.append("discovery.phage.handoff")
        handoff = self.handoff(item).json()["data"]
        url = f"{BASE}/{item['id']}/delete"
        body = {"revision": handoff["record"]["revision"]}
        for codes in (["discovery.page.phage", "discovery.phage.edit"], ["discovery.phage.delete"]):
            self.permissions[:] = codes
            self.assertEqual(self.client.post(url, json=body).status_code, 403)
        self.permissions[:] = ["discovery.page.phage", "discovery.phage.delete"]
        self.assertEqual(self.client.post(url, json={"revision": item["revision"]}).status_code, 409)
        original, _ = service.attachment(self.db, item["id"], "detection_qc", 0)
        self.assertTrue(original.is_file())
        response = self.client.post(url, json=body)
        self.assertEqual(response.status_code, 200, response.text)
        self.assertFalse(original.exists())
        self.assertEqual(self.client.post(url, json=body).status_code, 404)
        self.assertEqual(self.client.get(f"{BASE}/list").json()["data"]["items"], [other])
        copied, _ = service.attachment(self.db, other["id"], "detection_qc", 0)
        self.assertEqual(copied.read_bytes(), b"report")
        self.assertEqual(self.db.query(MolecularLibraryOrder).one().library_order_id, handoff["library_order_id"])

    def test_delete_keeps_files_if_commit_fails(self):
        item = self.create([("sequencing_qc", ("example.txt", b"content"))]).json()["data"]
        with patch.object(self.db, "commit", side_effect=RuntimeError("commit failed")):
            with self.assertRaises(RuntimeError):
                service.delete_record(self.db, item["id"], item["revision"])
        self.db.rollback()
        path, _ = service.attachment(self.db, item["id"], "sequencing_qc", 0)
        self.assertEqual(path.read_bytes(), b"content")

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
        self.assertEqual(self.create(project_status="已完成").status_code, 422)
        item = self.create(project_status="未开始").json()["data"]
        self.assertEqual(item["project_status"], "未开始")
        self.assertEqual(self.update(item, project_status="其他").status_code, 422)
        item = self.update(item, project_status="进行中").json()["data"]
        self.assertEqual(item["project_status"], "进行中")
        self.assertEqual(self.expand(item, project_status="其他").status_code, 422)
        for status in ("项目结题-送测单克隆", "项目结题-送测NGS", "项目结题"):
            copy = self.expand(item, project_status=status).json()["data"]
            self.assertEqual(copy["project_status"], status)
        self.assertEqual(self.update(item, project_status="").json()["data"]["project_status"], "")

    def test_legacy_project_status_can_be_kept_when_editing(self):
        self.permissions.append("discovery.phage.edit")
        self.db.add(DiscoveryPhage(project_code="P1", project_status="已完成", created_by="测试员"))
        self.db.commit()
        item, = self.client.get(f"{BASE}/list").json()["data"]["items"]
        saved = self.update(item, project_status="已完成", owner="甲").json()["data"]
        self.assertEqual(saved["project_status"], "已完成")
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

    def test_detection_qc_archives(self):
        extensions = self.client.get(f"{BASE}/list").json()["data"]["upload"]["extensions"]["detection_qc"]
        self.assertTrue({".zip", ".rar", ".7z", ".tar", ".gz"}.issubset(extensions))
        names = ["报告.ZIP", "附件.rar", "图片.7z", "资料.tar.gz"]
        files = [("detection_qc", (name, str(i).encode())) for i, name in enumerate(names)]
        item = self.create(files[:2]).json()["data"]
        self.permissions.append("discovery.phage.edit")
        saved = self.update(item, files[2:]).json()["data"]
        self.assertEqual(saved["files"]["detection_qc"], names)
        url = f"{BASE}/files/{item['id']}/detection_qc"
        for i in range(len(names)):
            self.assertEqual(unpack_download(self.client.get(f"{url}/{i}").content), str(i).encode())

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
        for name, content in (("a.zip.exe", b"invalid"), ("b.fa", b"text"), ("c.jpg", b""), ("d.zip", b"")):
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
        self.assertEqual(permissions["discovery.phage.handoff"]["parent_code"], page["code"])
        self.assertEqual(permissions["discovery.phage.delete"]["parent_code"], page["code"])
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
