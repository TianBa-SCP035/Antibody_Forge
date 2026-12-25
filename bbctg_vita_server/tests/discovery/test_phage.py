import json
from datetime import date
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import patch

from fastapi.testclient import TestClient

from db.session import get_db
from main import create_app
from models.discovery import DiscoveryPhage, DiscoveryPhageLibrary, DiscoveryPhageSource, DiscoveryWorkbench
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
LIBRARY_HANDOFF = "/api/molecular-cell/library-orders/handoff_phage"


def test_phage_column_comments_match_list_labels() -> None:
    columns = DiscoveryPhage.__table__.c
    keys = (
        "experiment_type", "objective", "detection_qc", "sequencing_qc",
        "submit_sample_name", "submit_date", "remark", "ngs_concentration", "ngs_date",
    )
    assert [columns[key].comment for key in keys] == [
        "实验类型", "目标", "检测质控", "质控", "送测样品名称", "送测日期", "备注",
        "NGS样品浓度（ng/ul）", "交接日期",
    ]
    assert columns["ngs_concentration"].type.precision == 16
    assert columns["ngs_concentration"].type.scale == 4


@mock_download_drm
class PhageTests(DbTestCase):
    tables = (
        DiscoveryPhageSource, DiscoveryPhage, DiscoveryPhageLibrary, DiscoveryWorkbench, MolecularLibraryOrder, MolecularDetectionOrder, MolecularDetectionFile,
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
        self._phage_seq = 0
        self._phage_codes = {}

    def create(self, files=(), **fields):
        source_key = tuple(
            str(fields.get(key, "P1" if key == "project_code" else "")).strip()
            for key in ("project_code", "target_name", "target_type", "pm", "mouse_strain", "harvest_date")
        )
        if "phage_code" not in fields:
            if source_key not in self._phage_codes:
                self._phage_seq += 1
                self._phage_codes[source_key] = f"T{self._phage_seq}"
            fields = {**fields, "phage_code": self._phage_codes[source_key]}
        else:
            self._phage_codes.setdefault(source_key, str(fields["phage_code"]).strip())
        payload = json.dumps({"project_code": " P1 ", **fields})
        return self.client.post(f"{BASE}/create", data={"payload": payload}, files=files)

    def seed(self, **fields):
        source = DiscoveryPhageSource(
            project_code=fields.pop("project_code", "P1"),
            source_library_order_id=fields.pop("source_library_order_id", None),
            display_handoff_status=fields.pop("display_handoff_status", "pending"),
            target_name=fields.pop("target_name", None),
            target_type=fields.pop("target_type", None),
            pm=fields.pop("pm", None),
            mouse_strain=fields.pop("mouse_strain", None),
            harvest_date=fields.pop("harvest_date", None),
            created_by=fields.get("created_by"),
        )
        self.db.add(source)
        self.db.flush()
        library = None
        library_code = fields.pop("library_code", None)
        size = fields.pop("effective_library_size", None)
        completed = fields.pop("library_completed_at", None)
        if library_code or size or completed:
            library = DiscoveryPhageLibrary(
                source_id=source.id, library_code=library_code, effective_library_size=size,
                library_completed_at=completed, created_by=fields.get("created_by"),
            )
            self.db.add(library)
            self.db.flush()
        row = DiscoveryPhage(source_id=source.id, library_id=library.id if library else None, **fields)
        self.db.add(row)
        self.db.flush()
        return row

    def update(self, item, files=(), removed=None, **fields):
        return self.client.post(f"{BASE}/update", data={
            "record_id": item["id"], "revision": item["revision"], "payload": json.dumps(fields),
            "removed": json.dumps(removed or {}),
        }, files=files)

    def legacy_record(self, files=(), **fields):
        item = self.create(files, **fields).json()["data"]
        source = self.db.get(DiscoveryPhageSource, item["source_id"])
        source.display_handoff_status = "expanded"
        self.db.commit()
        return service._joined(self.db, self.db.get(DiscoveryPhage, item["id"]))

    def handoff(self, item):
        return self.client.post(f"{BASE}/{item['id']}/handoff-display", json={"revision": item["revision"]})

    def group_payload(self, source_id, **extra):
        listed = self.client.get(f"{BASE}/list").json()["data"]
        source = next(row for row in listed["sources"] if row["id"] == source_id)
        return {
            "revision": source["revision"],
            "library_revisions": {row["id"]: row["revision"] for row in listed["libraries"] if row["source_id"] == source_id},
            "experiment_revisions": {row["id"]: row["revision"] for row in listed["items"] if row["source_id"] == source_id},
            **extra,
        }

    def detection_handoff(self, item, **data):
        return self.client.post(f"{BASE}/{item['id']}/handoff-detection", json={
            "revision": item["revision"], "data": data,
        })

    def test_detection_handoff_independent_order_with_separate_file_copies(self):
        self.enterContext(patch.object(detection, "_uploads_root", return_value=self.root / "copies"))
        item = self.create([
            ("sequencing_qc", ("same.txt", b"first")), ("sequencing_qc", ("same.txt", b"second")),
            ("detection_qc", ("report.pdf", b"not included")),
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
        expanded = self.legacy_record(target_name="甲")
        response = self.detection_handoff(expanded, source_transfection_order_id="手填编号")
        self.assertEqual(response.status_code, 200, response.text)
        order = self.db.query(MolecularDetectionOrder).one()
        self.assertEqual(order.source_phage_id, expanded["id"])
        self.assertIsNone(order.source_transfection_id)
        self.assertEqual(order.source_transfection_order_id, "手填编号")
        self.assertEqual(self.db.query(MolecularDetectionFile).count(), 0)
        another = self.legacy_record([("sequencing_qc", ("copy.txt", b"original"))], target_name="甲")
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
        copy = self.legacy_record(target_name="甲", pm="项目员", ngs_batch="B1")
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
        self.assertEqual(self.db.query(DiscoveryPhageSource).one().source_library_order_id, order.library_order_id)
        self.db.expire_all()
        self.assertEqual(self.client.get(f"{BASE}/list").json()["data"]["items"], [saved])

    def test_handoff_fills_only_linked_order_blanks_and_excludes_expansions(self):
        self.permissions.append("discovery.phage.handoff")
        order = MolecularLibraryOrder(library_order_id="O1", source_discovery_id="D1", build_type="phage_display",
                                      pm="原PM", status="进行中", source_project_code="P1", library_code="S101")
        self.seed(project_code="P1", source_library_order_id="O1", pm="其他PM", objective="补齐目标")
        self.db.add(order)
        self.db.commit()
        item, = self.client.get(f"{BASE}/list").json()["data"]["items"]
        self.assertEqual(item["display_handoff_status"], "pending")
        result = self.handoff(item).json()["data"]
        self.assertFalse(result["created"])
        self.assertEqual((order.project_goal, order.pm, order.status, order.library_code), ("补齐目标", "原PM", "进行中", "S101"))
        copy = self.legacy_record()
        self.assertEqual(copy["display_handoff_status"], "expanded")
        self.assertEqual(self.handoff(copy).status_code, 422)
        self.assertEqual(self.db.query(MolecularLibraryOrder).count(), 1)
        self.assertIsNone(self.db.get(DiscoveryPhageSource, copy["source_id"]).source_library_order_id)

    def test_legacy_expansion_is_resolved_without_rewriting_history(self):
        self.permissions.append("discovery.phage.handoff")
        row = self.seed(project_code="P2")
        source = self.db.get(DiscoveryPhageSource, row.source_id)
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
        self.assertIsNone(self.db.query(DiscoveryPhageSource.display_handoff_status).scalar())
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
        self.assertEqual(self.db.get(DiscoveryPhageSource, item["source_id"]).display_handoff_status, "pending")

    def test_new_record_in_same_library_has_independent_files(self):
        item = self.create([
            ("detection_qc", ("a.pdf", b"first")), ("detection_qc", ("a.pdf", b"second")),
            ("sequencing_qc", ("b.zip", b"original")),
        ], owner="原负责人", library_code="L1", library_completed_at="2026-12-16 10:15:20").json()["data"]
        response = self.create([("detection_qc", ("a.pdf", b"new")), ("sequencing_qc", ("b.zip", b"other"))],
                               library_code="L1", owner="新负责人", phage_code=item["phage_code"])
        self.assertEqual(response.status_code, 200, response.text)
        copy = response.json()["data"]
        self.assertNotEqual(copy["id"], item["id"])
        self.assertEqual((copy["owner"], copy["phage_code"]), ("新负责人", item["phage_code"]))
        for key in ("project_code", "library_code"):
            self.assertEqual(copy[key], item[key])
        self.assertEqual(copy["library_completed_at"], "2026-12-16 10:15:20")
        self.assertEqual(copy["files"]["detection_qc"], ["a.pdf"])
        self.assertEqual(copy["files"]["sequencing_qc"], ["b.zip"])
        self.assertEqual(self.client.get(f"{BASE}/list").json()["data"]["items"], [copy, item])
        self.assertEqual(service.attachment(self.db, copy["id"], "detection_qc", 0)[0].read_bytes(), b"new")
        self.permissions.append("discovery.phage.edit")
        self.assertEqual(self.update(copy, removed={"detection_qc": [0], "sequencing_qc": [0]}).status_code, 200)
        for field, index, content in (("detection_qc", 0, b"first"), ("detection_qc", 1, b"second"),
                                      ("sequencing_qc", 0, b"original")):
            self.assertEqual(service.attachment(self.db, item["id"], field, index)[0].read_bytes(), content)

    def test_removed_expand_route_cannot_duplicate_records_or_files(self):
        item = self.create([("detection_qc", ("a.pdf", b"original"))]).json()["data"]
        existing = set(self.root.iterdir())
        response = self.client.post(f"{BASE}/expand", data={
            "record_id": item["id"], "revision": item["revision"], "payload": "{}",
        })
        self.assertEqual(response.status_code, 404)
        self.assertEqual(self.create(display_handoff_status="expanded").status_code, 422)
        self.assertEqual(set(self.root.iterdir()), existing)
        self.assertEqual(self.client.get(f"{BASE}/list").json()["data"]["items"], [item])

    def test_new_record_requires_project_and_does_not_inherit_legacy_text(self):
        self.seed(project_code="", created_by="交接人", sequencing_qc="旧文本")
        self.db.commit()
        item, = self.client.get(f"{BASE}/list").json()["data"]["items"]
        self.assertEqual(self.create(project_code="").status_code, 422)
        copy = self.create(project_code="P2").json()["data"]
        self.assertEqual(item["sequencing_qc"], "旧文本")
        self.assertNotIn("sequencing_qc", copy)
        self.assertEqual(self.db.get(DiscoveryPhage, copy["id"]).created_by, "测试员")
        self.assertEqual(self.client.get(f"{BASE}/list").json()["data"]["items"], [copy, item])

    def test_library_handoff_updates_only_details_and_is_idempotent(self):
        original = self.create(target_name="靶点甲", pm="原PM", owner="原负责人").json()["data"]
        orders = [
            MolecularLibraryOrder(library_order_id=f"O{i}", build_type="phage_display", library_code=f"L{i}",
                                  source_project_code="P1", target_name="靶点甲", effective_library_size="原值",
                                  finished_at=date(2026, 12, 20), received_on=date(2026, 12, 11))
            for i in (1, 2)
        ]
        self.db.add_all(orders)
        self.db.commit()
        def submit(order):
            return self.client.post(LIBRARY_HANDOFF, json={"id": order.id})
        self.assertEqual(submit(orders[0]).status_code, 403)
        self.permissions.append("molecular.library.manage_type.phage_display")
        for order in orders:
            result = submit(order)
            self.assertEqual(result.status_code, 200, result.text)
            self.assertTrue(result.json()["data"]["created"])
        orders[0].effective_library_size = "更新值"
        self.db.commit()
        self.assertFalse(submit(orders[0]).json()["data"]["created"])
        orders[0].effective_library_size = "未交接的新值"
        self.db.commit()
        self.permissions[:] = ["discovery.page.phage"]
        data = self.client.get(f"{BASE}/list").json()["data"]
        self.assertEqual(data["items"], [original])
        details = data["libraries"]
        self.assertEqual([(d["library_code"], d["effective_library_size"], d["library_completed_at"]) for d in details],
                         [("L1", "更新值", "2026-12-20 00:00:00"), ("L2", "原值", "2026-12-20 00:00:00")])
        self.assertEqual(self.db.query(DiscoveryPhageLibrary).count(), 2)

    def test_library_handoff_requires_exact_unique_source_or_matching_link(self):
        self.permissions.append("molecular.library.manage")
        self.seed(project_code="P1", target_name="甲", mouse_strain="A")
        second = self.seed(project_code="P1", target_name="甲", mouse_strain="B")
        order = MolecularLibraryOrder(library_order_id="O1", build_type="phage_display", library_code="L1")
        self.db.add(order)
        self.db.commit()
        for project, target in [("", "甲"), ("P1", ""), ("P2", "甲"), ("P1", "乙"), ("P1", "甲")]:
            order.source_project_code, order.target_name = project, target
            self.db.commit()
            self.assertEqual(self.client.post(LIBRARY_HANDOFF, json={"id": order.id}).status_code, 422)
        self.db.get(DiscoveryPhageSource, second.source_id).source_library_order_id = "O1"
        for kind, status in [("phage_display", "已取消"), ("phage_ngs", "进行中")]:
            order.build_type, order.status = kind, status
            self.db.commit()
            self.assertEqual(self.client.post(LIBRARY_HANDOFF, json={"id": order.id}).status_code, 422)
        self.assertEqual(self.db.query(DiscoveryPhageLibrary).count(), 0)
        order.build_type = "phage_display"
        self.db.commit()
        self.assertEqual(self.client.post(LIBRARY_HANDOFF, json={"id": order.id}).status_code, 200)
        self.assertEqual(self.db.query(DiscoveryPhageLibrary).one().source_id, second.source_id)
        self.permissions.append("molecular.page.library")
        data = self.client.get(f"{BASE}/list").json()["data"]
        self.assertEqual(len(data["libraries"]), 1)
        self.assertEqual(data["libraries"][0]["source_id"], second.source_id)

    def test_list_only_shows_linked_display_library_fields_in_view_scope(self):
        first = self.seed(project_code="P1", source_library_order_id="O1")
        second = self.seed(project_code="P1", source_library_order_id="O2")
        self.seed(project_code="P1", source_library_order_id="O3")
        self.db.add_all([
            MolecularLibraryOrder(library_order_id="O1", build_type="phage_display", library_code="L1",
                                  effective_library_size="A", finished_at=date(2026, 12, 20)),
            MolecularLibraryOrder(library_order_id="O2", build_type="phage_display", library_code="L2"),
            MolecularLibraryOrder(library_order_id="O3", build_type="phage_ngs", library_code="L3"),
            MolecularLibraryOrder(library_order_id="O4", build_type="phage_display", source_project_code="P1"),
        ])
        self.db.commit()
        original = self.client.get(f"{BASE}/list").json()["data"]
        self.assertEqual(original["order_views"], {})
        self.permissions.extend(["molecular.page.library", "molecular.library.type.phage_ngs"])
        self.assertEqual(self.client.get(f"{BASE}/list").json()["data"]["order_views"], {})
        self.permissions.append("molecular.library.type.phage_display")
        result = self.client.get(f"{BASE}/list").json()["data"]
        self.assertEqual(result["items"], original["items"])
        self.assertEqual(result["order_views"], {
            str(first.source_id): {"library_code": "L1", "effective_library_size": "A", "library_completed_at": "2026-12-20"},
            str(second.source_id): {"library_code": "L2", "effective_library_size": "", "library_completed_at": ""},
        })
        self.assertIsNone(first.library_id)

    def test_internal_library_link_is_not_writable_or_inherited(self):
        source = self.seed(project_code="P1", source_library_order_id="O1")
        self.db.commit()
        item, = self.client.get(f"{BASE}/list").json()["data"]["items"]
        self.assertNotIn("source_library_order_id", item)
        self.permissions.append("discovery.phage.edit")
        self.assertEqual(self.create(source_library_order_id="O2").status_code, 422)
        self.assertEqual(self.update(item, source_library_order_id="O2").status_code, 422)
        copy = self.create(phage_code="").json()["data"]
        self.assertEqual(copy["source_id"], source.source_id)
        self.assertEqual(self.db.get(DiscoveryPhageSource, source.source_id).source_library_order_id, "O1")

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
        wrong = self.create(project_code="P9", library_code="L2").json()["data"]
        self.assertIsNone(self.client.get(f"{BASE}/{wrong['id']}/workbench").json()["data"]["item"])
        self.db.add(DiscoveryWorkbench(discovery_id="D3", project_code="P1"))
        self.db.commit()
        result = self.client.get(url).json()["data"]
        self.assertIsNone(result["item"])
        self.assertIn("多条", result["message"])

    def test_delete_requires_both_permissions_and_preserves_other_records_and_orders(self):
        item = self.create([("detection_qc", ("report.pdf", b"report"))], target_name="甲").json()["data"]
        other = self.create([("detection_qc", ("report.pdf", b"report"))], target_name="甲", pm="另一组").json()["data"]
        self.permissions.append("discovery.phage.handoff")
        handoff = self.handoff(item).json()["data"]
        url = f"{BASE}/{item['source_id']}/delete"
        body = self.group_payload(item["source_id"], mode="all", selected_ids=[])
        for codes in (["discovery.page.phage", "discovery.phage.edit"], ["discovery.phage.delete"]):
            self.permissions[:] = codes
            self.assertEqual(self.client.post(url, json=body).status_code, 403)
        self.permissions[:] = ["discovery.page.phage", "discovery.phage.delete"]
        self.assertEqual(self.client.post(url, json={"revision": item["revision"]}).status_code, 422)
        stale = {**body, "revision": item["revision"]}
        self.assertEqual(self.client.post(url, json=stale).status_code, 409)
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

    def test_delete_selected_across_libraries_then_delete_all(self):
        self.permissions.extend(["discovery.phage.delete", "molecular.library.manage_type.phage_display"])
        source = self.create([("detection_qc", ("a.pdf", b"a"))], target_name="甲", library_code="L1",
                             phage_code="A", project_status="进行中").json()["data"]
        extra = self.create(target_name="甲", library_code="L1", phage_code="A").json()["data"]
        manual = self.create(target_name="甲", library_code="L2", effective_library_size="原值",
                             owner="乙", panning_time="2026-12-01 00:00:00").json()["data"]
        other = self.create(target_name="甲", mouse_strain="另一组", phage_code="C").json()["data"]
        order = MolecularLibraryOrder(library_order_id="O1", build_type="phage_display", library_code="L1",
                                      source_project_code="P1", target_name="甲")
        self.db.add(order)
        self.db.get(DiscoveryPhageSource, source["source_id"]).source_library_order_id = "O1"
        self.db.commit()
        self.assertEqual(self.client.post(LIBRARY_HANDOFF, json={"id": order.id}).status_code, 200)
        url = f"{BASE}/{source['source_id']}/delete"
        body = self.group_payload(source["source_id"], mode="selected", selected_ids=[source["id"], manual["id"]])
        path, _ = service.attachment(self.db, source["id"], "detection_qc", 0)
        for ids in ([], [other["id"]], [extra["id"], extra["id"]]):
            self.assertEqual(self.client.post(url, json={**body, "selected_ids": ids}).status_code, 422)
        for changes in ({"library_revisions": {}}, {"experiment_revisions": {**body["experiment_revisions"], extra["id"]: "0" * 64}},
                        {"mode": "all", "selected_ids": [], "revision": source["revision"]},
                        {"experiment_revisions": {**body["experiment_revisions"], other["id"]: other["revision"]}}):
            self.assertEqual(self.client.post(url, json={**body, **changes}).status_code, 409)
        self.assertTrue(path.exists())
        result = self.client.post(url, json=body)
        self.assertEqual(result.status_code, 200, result.text)
        self.assertFalse(path.exists())
        self.assertEqual(sorted(result.json()["data"]["removed_ids"]), sorted([source["id"], manual["id"]]))
        self.assertEqual(self.db.get(DiscoveryPhage, extra["id"]).phage_code, "A")
        self.assertEqual(self.client.post(url, json=body).status_code, 409)
        body = self.group_payload(source["source_id"], mode="selected", selected_ids=[extra["id"]])
        result = self.client.post(url, json=body)
        self.assertEqual(result.json()["data"]["removed_ids"], [extra["id"]])
        self.assertEqual(self.db.query(DiscoveryPhageLibrary).count(), 2)
        self.assertEqual(self.db.query(DiscoveryPhage).count(), 1)
        body = self.group_payload(source["source_id"], mode="all", selected_ids=[])
        result = self.client.post(url, json=body)
        self.assertEqual(result.status_code, 200, result.text)
        self.assertEqual(self.db.query(DiscoveryPhageLibrary).count(), 0)
        self.assertEqual(self.db.query(MolecularLibraryOrder).one().library_order_id, "O1")
        self.assertEqual(self.client.get(f"{BASE}/list").json()["data"]["items"], [other])

    def test_selecting_every_experiment_keeps_one_source_and_each_library(self):
        self.permissions.append("discovery.phage.delete")
        rows = [self.create(library_code=code, phage_code="P").json()["data"]
                for code in ("A", "B", "B", "")]
        body = self.group_payload(rows[0]["source_id"], mode="selected", selected_ids=[row["id"] for row in rows])
        result = self.client.post(f"{BASE}/{rows[0]['source_id']}/delete", json=body)
        self.assertEqual(result.status_code, 200, result.text)
        listed = self.client.get(f"{BASE}/list").json()["data"]
        self.assertEqual(listed["items"], [])
        self.assertEqual(sorted(row["library_code"] for row in listed["libraries"]), ["A", "B"])
        self.assertEqual(listed["sources"][0]["project_code"], "P1")

    def test_delete_all_blank_source_does_not_merge_unrelated_records(self):
        self.permissions.append("discovery.phage.delete")
        self.seed(project_code="")
        self.seed(project_code="")
        self.db.commit()
        first, other = self.client.get(f"{BASE}/list").json()["data"]["items"]
        body = self.group_payload(first["source_id"], mode="all", selected_ids=[])
        self.assertEqual(self.client.post(f"{BASE}/{first['source_id']}/delete", json=body).status_code, 200)
        self.assertEqual(self.client.get(f"{BASE}/list").json()["data"]["items"], [other])

    def test_delete_keeps_files_if_commit_fails(self):
        item = self.create([("sequencing_qc", ("example.txt", b"content"))]).json()["data"]
        with patch.object(self.db, "commit", side_effect=RuntimeError("commit failed")):
            with self.assertRaises(RuntimeError):
                listed = service.list_records(self.db)
                source = listed["sources"][0]
                service.delete_record(
                    self.db, source["id"], mode="all", selected_ids=[], revision=source["revision"],
                    library_revisions={}, experiment_revisions={item["id"]: item["revision"]},
                )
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
        for status in ("项目结题-送测单克隆", "项目结题-送测NGS", "项目结题"):
            copy = self.create(project_status=status).json()["data"]
            self.assertEqual(copy["project_status"], status)
        cleared = self.update(item, project_status="").json()["data"]
        self.assertEqual(cleared["project_status"], "")
        saved = self.update(cleared, project_status="项目结题").json()["data"]
        self.assertEqual(saved["project_status"], "项目结题")
        self.assertEqual(self.update(saved, project_status="项目结题,未开始").status_code, 422)
        self.assertEqual(self.update(saved, project_status="进行中、其他").status_code, 422)

    def test_legacy_project_status_can_be_kept_when_editing(self):
        self.permissions.append("discovery.phage.edit")
        self.seed(project_code="P1", project_status="已完成", created_by="测试员")
        self.db.commit()
        item, = self.client.get(f"{BASE}/list").json()["data"]["items"]
        saved = self.update(item, project_status="已完成", owner="甲").json()["data"]
        self.assertEqual(saved["project_status"], "已完成")
        self.assertEqual(self.create(project_status=saved["project_status"], phage_code="").status_code, 422)

    def test_edit_incomplete_handoff_keeps_creator_and_legacy_text(self):
        self.seed(project_code="", created_by="交接人", sequencing_qc="旧记录")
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
                            ("sequencing_qc", ("b.zip", b"opaque"))]).json()["data"]
        self.permissions.append("discovery.phage.edit")
        existing = set(self.root.iterdir())
        for removed in ({"detection_qc": [-1]}, {"sequencing_qc": [1]}, {"owner": [0]}, {"sequencing_qc": "0"}):
            self.assertEqual(self.update(item, removed=removed).status_code, 422)
        self.assertEqual(self.update(item, [("detection_qc", ("a.pdf", b"extra"))] * 19).status_code, 422)
        removed = {"detection_qc": [0]}
        uploads = [("detection_qc", ("a.pdf", b"third"))]
        failed = self.update(item, [*uploads, ("sequencing_qc", ("bad.exe", b"bad"))], removed, owner="不应写入")
        self.assertEqual(failed.status_code, 422)
        self.assertEqual(set(self.root.iterdir()), existing)
        self.assertEqual(self.client.get(f"{BASE}/list").json()["data"]["items"], [item])
        edited = self.update(item, uploads, removed).json()["data"]
        self.assertEqual(edited["files"], item["files"])
        self.assertNotEqual(edited["revision"], item["revision"])
        self.assertEqual(self.update(item, removed=removed).status_code, 409)
        self.assertEqual(len(set(self.root.iterdir()) & existing), 2)
        for field, index, content in (("detection_qc", 0, b"second"), ("detection_qc", 1, b"third"), ("sequencing_qc", 0, b"opaque")):
            url = f"{BASE}/files/{item['id']}/{field}/{index}"
            self.assertEqual(unpack_download(self.client.get(url).content), content)
        cleared = self.update(edited, removed={"sequencing_qc": [0]}).json()["data"]
        self.assertEqual(cleared["files"]["sequencing_qc"], [])

    def test_round_trip_and_download(self):
        self.assertEqual(self.client.get(f"{BASE}/list").json()["data"]["items"], [])
        files = [
            ("detection_qc", ("a.XLSX", b"first")), ("detection_qc", ("a.XLSX", b"second")),
            ("sequencing_qc", ("b.fasta", b"opaque")), ("sequencing_qc", ("c.txt", b"image")),
            ("sequencing_qc", ("d.7z", b"archive")), ("sequencing_qc", ("e.clc", b"doc")),
        ]
        response = self.create(files, harvest_date="2026-10-01", ngs_date="2026-11-02",
                               panning_time="2026-11-01 14:20:31", submit_sample_name="样品甲",
                               submit_date="2026-11-03", remark="备注甲")
        self.assertEqual(response.status_code, 200, response.text)
        item = response.json()["data"]
        self.assertEqual(item["project_code"], "P1")
        self.assertEqual(item["files"]["detection_qc"], ["a.XLSX", "a.XLSX"])
        self.assertEqual(item["files"]["sequencing_qc"], ["b.fasta", "c.txt", "d.7z", "e.clc"])
        self.assertEqual((item["submit_sample_name"], item["submit_date"], item["remark"], item["ngs_date"]),
                         ("样品甲", "2026-11-03", "备注甲", "2026-11-02"))
        self.assertNotIn("ngs_round", item)
        self.assertNotIn("ngs_qc", item)
        self.db.expire_all()
        self.permissions.remove("discovery.phage.create")
        self.assertEqual(self.client.get(f"{BASE}/list").json()["data"]["items"], [item])
        url = f"{BASE}/files/{item['id']}"
        self.assertEqual(unpack_download(self.client.get(f"{url}/detection_qc/1").content), b"second")
        self.assertEqual(unpack_download(self.client.get(f"{url}/sequencing_qc/2").content), b"archive")
        for path in ("sequencing_qc/-1", "sequencing_qc/4", "created_by/0"):
            self.assertEqual(self.client.get(f"{url}/{path}").status_code, 404)

    def test_ngs_concentration_is_numeric(self):
        self.permissions.append("discovery.phage.edit")
        item = self.create(ngs_concentration="12.50").json()["data"]
        self.assertEqual(item["ngs_concentration"], "12.5")
        cleared = self.update(item, ngs_concentration="").json()["data"]
        self.assertEqual(cleared["ngs_concentration"], "")
        rejected = self.create(ngs_concentration="登记值")
        self.assertEqual(rejected.status_code, 422)
        self.assertEqual(rejected.json()["message"], "NGS样品浓度（ng/ul）必须是数字")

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
            self.assertIsNone(saved.library_id)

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
        self.seed(project_code="P0", sequencing_qc="001")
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
                       {"created_by": "other"}, {"ngs_qc": "file"}, {"ngs_round": "1"},
                       {"sequencing_qc": "file"}, {"submit_sample_name": "A" * 256},
                       {"submit_date": "2026-02-30"}, {"remark": "A" * 1001}, {"pm": "A" * 129},
                       {"ngs_concentration": "abc"}):
            self.assertEqual(self.create(**fields).status_code, 422)
        for name, content in (("a.zip.exe", b"invalid"), ("b.fa", b"text"), ("c.jpg", b""), ("d.zip", b"")):
            files = [("detection_qc", ("a.pdf", b"valid")), ("detection_qc", (name, content))]
            self.assertEqual(self.create(files).status_code, 422)
        for name, content in (("a.exe", b"invalid"), ("b.txt", b"")):
            self.assertEqual(self.create([("sequencing_qc", (name, content))]).status_code, 422)
        with patch.object(self.db, "commit", side_effect=RuntimeError("commit failed")):
            with self.assertRaises(RuntimeError):
                self.create([("sequencing_qc", ("a.spf", b"opaque")), ("sequencing_qc", ("test.zip", b"archive"))])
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
        self.assertEqual(response.json()["data"]["files"], {"detection_qc": [], "sequencing_qc": []})

    def test_library_popup_can_save_and_delete_without_dropping_experiments(self):
        source = self.create(target_name="甲", phage_code="A1").json()["data"]
        library = self.create(target_name="甲", library_code="L1", effective_library_size="旧值",
                              library_completed_at="2026-12-01 08:00:00", phage_code="A1").json()["data"]
        sibling = self.create(target_name="甲", library_code="L1", phage_code="A1").json()["data"]
        save = {
            **self.group_payload(source["source_id"]),
            "record_id": source["source_id"], "library_id": library["library_id"],
            "library_code": "L9", "effective_library_size": "新值",
            "library_completed_at": "2026-12-20 09:30:00",
        }
        save.pop("experiment_revisions")
        self.assertEqual(self.client.post(f"{BASE}/library/save", json=save).status_code, 403)
        self.permissions.append("discovery.phage.edit")
        saved = self.client.post(f"{BASE}/library/save", json=save)
        self.assertEqual(saved.status_code, 200, saved.text)
        self.assertEqual(saved.json()["data"]["library"]["library_code"], "L9")
        self.db.expire_all()
        items = {row["id"]: row for row in self.client.get(f"{BASE}/list").json()["data"]["items"]}
        self.assertEqual(items[sibling["id"]]["library_code"], "L9")
        self.assertEqual(items[sibling["id"]]["library_completed_at"], "2026-12-20 09:30:00")
        delete_body = {**self.group_payload(source["source_id"]), "library_id": library["library_id"]}
        delete_body.pop("experiment_revisions")
        self.assertEqual(self.client.post(f"{BASE}/{source['source_id']}/library-delete", json=delete_body).status_code, 403)
        self.permissions.append("discovery.phage.delete")
        deleted = self.client.post(f"{BASE}/{source['source_id']}/library-delete", json=delete_body)
        self.assertEqual(deleted.status_code, 200, deleted.text)
        self.db.expire_all()
        left = {row["id"]: row for row in self.client.get(f"{BASE}/list").json()["data"]["items"]}
        self.assertEqual(left[library["id"]]["phage_code"], "A1")
        self.assertEqual(left[library["id"]]["library_code"], "")
        self.assertEqual(left[sibling["id"]]["phage_code"], "A1")
        self.assertEqual(left[source["id"]]["project_code"], "P1")
        only = self.create(target_name="乙", library_code="L2").json()["data"]
        only_delete = {**self.group_payload(only["source_id"]), "library_id": only["library_id"]}
        only_delete.pop("experiment_revisions")
        only_deleted = self.client.post(f"{BASE}/{only['source_id']}/library-delete", json=only_delete)
        self.assertEqual(only_deleted.status_code, 200, only_deleted.text)
        kept = self.db.get(DiscoveryPhage, only["id"])
        self.assertIsNotNone(kept)
        self.assertIsNone(kept.library_id)
        bare = self.create(target_name="丙", phage_code="C1").json()["data"]
        self.assertEqual(bare["library_code"], "")
        self.assertEqual(bare["phage_code"], "C1")
        linked = self.update(bare, library_code="L3", effective_library_size="库容",
                             library_completed_at="2026-12-21 10:00:00")
        self.assertEqual(linked.status_code, 200, linked.text)
        saved = linked.json()["data"]
        self.assertEqual((saved["phage_code"], saved["library_code"], saved["effective_library_size"]),
                         ("C1", "L3", "库容"))
        moved = self.client.post(f"{BASE}/{saved['id']}/relocate", json={
            "revision": saved["revision"], "library_id": None,
        })
        self.assertEqual(moved.status_code, 200, moved.text)
        payload = moved.json()["data"]
        detached = next(row for row in payload["updated"] if row["id"] == saved["id"])
        self.assertEqual((detached["phage_code"], detached["library_code"]), ("C1", ""))
        self.assertIsNone(payload["created"])
        other = self.create(target_name="丙", library_code="L4", phage_code="C1").json()["data"]
        shifted = self.client.post(f"{BASE}/{detached['id']}/relocate", json={
            "revision": detached["revision"], "library_id": other["library_id"],
        })
        self.assertEqual(shifted.status_code, 200, shifted.text)
        self.assertEqual(shifted.json()["data"]["created"], None)
        self.assertEqual(next(row for row in shifted.json()["data"]["updated"] if row["id"] == detached["id"])["library_code"], "L4")
        self.assertEqual(self.db.get(DiscoveryPhage, other["id"]).library_id, other["library_id"])

    def test_phage_code_must_match_within_source_and_differ_across_sources(self):
        self.permissions.append("discovery.phage.edit")
        first = self.create(phage_code="EXP-1").json()["data"]
        same = self.create(library_code="L2", phage_code="EXP-1").json()["data"]
        self.assertEqual((same["source_id"], same["phage_code"]), (first["source_id"], "EXP-1"))
        mismatch = self.create(library_code="L3", phage_code="EXP-2")
        self.assertEqual(mismatch.status_code, 422)
        self.assertEqual(mismatch.json()["message"], "同一主表下的噬菌体实验号必须一致")
        self.assertEqual(mismatch.json()["errorCode"], "phage_code_mismatch")
        duplicate = self.create(target_name="另一来源", phage_code="EXP-1")
        self.assertEqual(duplicate.status_code, 422)
        self.assertEqual(duplicate.json()["message"], "噬菌体实验号 EXP-1 已在其他主表使用，不能重复")
        self.assertEqual(duplicate.json()["errorCode"], "phage_code_duplicate")
        blank_a = self.create(target_name="空号甲", phage_code="", owner="空A").json()["data"]
        blank_b = self.create(target_name="空号乙", phage_code="", owner="空B").json()["data"]
        self.assertEqual((blank_a["phage_code"], blank_b["phage_code"]), ("", ""))
        kept = self.update(first, owner="仍用原号", phage_code="EXP-1")
        self.assertEqual(kept.status_code, 200, kept.text)
        changed = self.update(same, phage_code="EXP-9")
        self.assertEqual(changed.status_code, 422)
        self.assertEqual(changed.json()["errorCode"], "phage_code_mismatch")
