"""NGS：测序单状态、文库交接、送合成。"""

import re
from types import SimpleNamespace
import unittest

from fastapi.testclient import TestClient

from core.errors import NotFoundError
from db.session import get_db
from models.discovery import DiscoveryNgsRun, DiscoverySynthesisOrder
from models.molecular_cell import MolecularLibraryOrder
from models.target import Target
from modules.auth.dependencies import get_current_user
from modules.auth.permissions import PERMISSIONS, UserContext, get_user_context
from modules.discovery.permissions import ACCESS
from modules.discovery.ngs import service
from modules.molecular_cell.library_orders import service as library_service
from server import app
from support import DbTestCase

RUN_ID_RE = re.compile(r"^NGS-\d{6}-[A-Z0-9]{6}$")


class NgsTests(DbTestCase):
    tables = (
        Target,
        DiscoverySynthesisOrder,
        DiscoveryNgsRun,
        MolecularLibraryOrder,
    )

    def _run(self, **fields):
        payload = {"sample_library": service.SAMPLE_NANO_LIB, **fields}
        return service.save(self.db, payload, created_by="张三")

    def _library(self, **fields):
        fridge = fields.pop("fridge_location", "3-4-4-G6")
        payload = {
            "build_type": library_service.BUILD_PLASMA_NGS,
            "sample_type": library_service.SAMPLE_NANO,
            "source_project_code": "P1",
            "study_type": "抗体发现",
            "target_name": "PD1",
            "target_codes": ["T1"],
            "pm": "李四",
            "mouse_strain": "RL",
            "library_code": "LIB-1",
            "positive_cell_count": "120",
            **fields,
        }
        if payload.get("build_type") == library_service.BUILD_PHAGE_DISPLAY:
            payload.update({
                "rna_location": payload.get("rna_location") or "RNA-1",
                "cdna_location": payload.get("cdna_location") or "CDNA-1",
                "library_location": payload.get("library_location") or "盒 A",
                "initial_library_size": payload.get("initial_library_size") or "1.00E+08",
                "effective_library_size": payload.get("effective_library_size") or "8.00E+07",
                "qc_result": payload.get("qc_result") or "通过",
                "qc_owner": payload.get("qc_owner") or "质检员",
                "notebook_no": payload.get("notebook_no") or "NB-1",
            })
        saved = library_service.save(self.db, payload)
        if fridge:
            row = self.db.get(MolecularLibraryOrder, saved["id"])
            row.fridge_location = fridge
            self.db.commit()
            saved["fridge_location"] = fridge
        return saved

    def test_permissions_registered(self):
        self.assertIn("discovery.page.ngs", PERMISSIONS)
        self.assertIn("discovery.ngs.edit", PERMISSIONS)
        self.assertIn("menu.discovery.ngs", {flag["code"] for flag in ACCESS.features})

    def test_save_assigns_id_and_date_moves_status(self):
        saved = self._run(ngs_run_id="NGS-000000-HACK00")
        self.assertRegex(saved["ngs_run_id"], RUN_ID_RE)
        self.assertEqual(saved["status"], service.STATUS_WAIT)
        self.assertEqual(saved["created_by"], "张三")
        dated = service.save(self.db, {"id": saved["id"], "sequencing_date": "2026-11-20"})
        self.assertEqual(dated["status"], service.STATUS_RUN)
        cleared = service.save(self.db, {"id": saved["id"], "sequencing_date": ""})
        self.assertIsNone(cleared["sequencing_date"])
        self.assertEqual(cleared["status"], service.STATUS_WAIT)
        with self.assertRaisesRegex(ValueError, "已送合成"):
            service.save(self.db, {"id": saved["id"], "status": service.STATUS_SENT})
        with self.assertRaisesRegex(ValueError, "样品库"):
            service.save(self.db, {})

    def test_library_handoff_copies_fields_and_allows_repeat(self):
        cell_count = "\n".join(f"达普打管-{index}：8.6E3" for index in range(1, 8))
        library = self._library(positive_cell_count=cell_count)
        first = service.handoff_from_library(self.db, library["id"], created_by="张三")
        second = service.handoff_from_library(self.db, library["id"], created_by="张三")
        self.assertNotEqual(first["ngs_run_id"], second["ngs_run_id"])
        self.assertEqual(first["sample_library"], service.SAMPLE_NANO_LIB)
        self.assertEqual(first["source_library_order_id"], library["library_order_id"])
        self.assertEqual(first["library_code"], "LIB-1")
        self.assertEqual(first["target_name"], "PD1")
        self.assertEqual(first["pm"], "李四")
        self.assertEqual(first["mouse_strain"], "RL")
        self.assertEqual(first["cell_count"], cell_count)
        self.assertEqual(first["status"], service.STATUS_WAIT)
        self.assertIsNone(first["group_name"])
        self.assertIsNone(first["remark"])

    def test_plasma_handoff_writes_group_name_not_remark(self):
        library = self._library(remark="RNKO-1", library_code="LIB-GROUP")
        saved = service.handoff_from_library(self.db, library["id"], created_by="张三")
        self.assertEqual(saved["group_name"], "RNKO-1")
        self.assertIsNone(saved["remark"])
        self.assertEqual(self.db.get(MolecularLibraryOrder, library["id"]).remark, "RNKO-1")
        edited = service.save(self.db, {"id": saved["id"], "group_name": "OTHER", "remark": "实验备注"})
        self.assertEqual(edited["group_name"], "RNKO-1")
        self.assertEqual(edited["remark"], "实验备注")

    def test_plasma_handoff_prefers_group_name_over_remark(self):
        library = self._library(
            group_name="RNKO-1",
            remark="来源说明",
            library_code="LIB-GROUP-COL",
        )
        row = self.db.get(MolecularLibraryOrder, library["id"])
        row.group_name = "浆" * 1005
        self.db.commit()
        saved = service.handoff_from_library(self.db, library["id"], created_by="张三")
        self.assertEqual(saved["group_name"], "浆" * 1000)
        self.assertIsNone(saved["remark"])
        kept = self.db.get(MolecularLibraryOrder, library["id"])
        self.assertEqual(kept.remark, "来源说明")
        self.assertEqual(kept.group_name, "浆" * 1005)

    def test_other_build_remark_is_not_group_name(self):
        for build_type, sample_type, code in (
            (library_service.BUILD_POOLED_BCR, None, "LIB-BCR-NOTE"),
            (library_service.BUILD_POOLED_BARCODE, None, "LIB-BC-NOTE"),
            (library_service.BUILD_PHAGE_DISPLAY, None, "S127"),
            (library_service.BUILD_PHAGE_NGS, library_service.SAMPLE_PHAGE, "LIB-PHAGE-NOTE"),
            (library_service.BUILD_PERIPHERAL_BLOOD, None, "LIB-BLOOD-NOTE"),
        ):
            library = self._library(
                build_type=build_type,
                sample_type=sample_type,
                library_code=code,
                remark="这是备注不是分组",
                project_goal="富集 PD1",
            )
            saved = service.handoff_from_library(self.db, library["id"])
            self.assertIsNone(saved["group_name"])
            self.assertIsNone(saved["remark"])
            self.assertEqual(self.db.get(MolecularLibraryOrder, library["id"]).remark, "这是备注不是分组")

    def test_filled_group_name_is_copied_without_touching_remarks(self):
        for build_type, sample_type, code in (
            (library_service.BUILD_POOLED_BCR, None, "LIB-BCR-GN"),
            (library_service.BUILD_POOLED_BARCODE, None, "LIB-BC-GN"),
            (library_service.BUILD_PLASMA_NGS, library_service.SAMPLE_LITE, "LIB-LITE-GN"),
            (library_service.BUILD_PHAGE_DISPLAY, None, "S148"),
            (library_service.BUILD_PHAGE_NGS, library_service.SAMPLE_PHAGE, "LIB-PHAGE-GN"),
        ):
            library = self._library(
                build_type=build_type,
                sample_type=sample_type,
                library_code=code,
                group_name="RNKO-1",
                remark="来源说明",
                project_goal="富集 PD1",
            )
            saved = service.handoff_from_library(self.db, library["id"])
            self.assertEqual(saved["group_name"], "RNKO-1")
            self.assertIsNone(saved["remark"])
            kept = self.db.get(MolecularLibraryOrder, library["id"])
            self.assertEqual(kept.group_name, "RNKO-1")
            self.assertEqual(kept.remark, "来源说明")

    def test_plate_and_cancelled_library_cannot_handoff(self):
        plate = self._library(build_type=library_service.BUILD_PLATE, sample_type=None, library_code="LIB-PLATE")
        with self.assertRaisesRegex(ValueError, "转染与表达"):
            service.handoff_from_library(self.db, plate["id"])
        cancelled = self._library(status=library_service.STATUS_CANCELLED, library_code="LIB-CANCEL")
        with self.assertRaisesRegex(ValueError, "已取消"):
            service.handoff_from_library(self.db, cancelled["id"])
        with self.assertRaises(NotFoundError):
            service.handoff_from_library(self.db, 999999)

    def test_phage_library_maps_to_phage_sample(self):
        library = self._library(
            build_type=library_service.BUILD_PHAGE_NGS,
            sample_type=library_service.SAMPLE_PHAGE,
            library_code="LIB-PHAGE",
            project_goal="富集 PD1",
        )
        saved = service.handoff_from_library(self.db, library["id"])
        self.assertEqual(saved["sample_library"], service.SAMPLE_PHAGE_LIB)
        self.assertEqual(saved["screening_goal"], "富集 PD1")

    def test_send_to_synthesis_then_lock_and_block_delete(self):
        saved = self._run(
            target_name="PD1",
            target_codes=["T1"],
            pm="李四",
            mouse_strain="RL",
            synthesis_code="20R489_RNBW01",
            project_code="P1",
            batch_name="B1",
        )
        with self.assertRaisesRegex(ValueError, "送合成转码"):
            service.handoff_to_synthesis(self.db, service.save(self.db, {"sample_library": service.SAMPLE_LITE_LIB})["id"])
        sent = service.handoff_to_synthesis(self.db, saved["id"], created_by="张三")
        self.assertRegex(sent["synthesis_order_id"], r"^SYN-")
        self.assertEqual(sent["order"]["status"], service.STATUS_SENT)
        order = self.db.query(DiscoverySynthesisOrder).filter_by(synthesis_order_id=sent["synthesis_order_id"]).one()
        self.assertEqual(order.order_kind, "常规合成")
        self.assertEqual(order.supply_mode, "合成到货")
        self.assertEqual(order.synthesis_code, "20R489_RNBW01")
        self.assertEqual(order.pm, "李四")
        self.assertEqual(order.batch_label, "B1")
        with self.assertRaisesRegex(ValueError, "不能再改"):
            service.save(self.db, {"id": saved["id"], "synthesis_code": "OTHER"})
        with self.assertRaisesRegex(ValueError, "不能删除"):
            service.delete_run(self.db, saved["id"])
        done = service.save(self.db, {"id": saved["id"], "status": service.STATUS_DONE})
        self.assertEqual(done["status"], service.STATUS_DONE)

    def test_list_stats_ignore_selected_status(self):
        self._run()
        dated = self._run(sample_library=service.SAMPLE_LITE_LIB)
        service.save(self.db, {"id": dated["id"], "sequencing_date": "2026-11-01"})
        listed = service.get_list(self.db, {"status": service.STATUS_WAIT})
        self.assertEqual(listed["total"], 1)
        self.assertEqual(listed["stats"][service.STATUS_WAIT], 1)
        self.assertEqual(listed["stats"][service.STATUS_RUN], 1)

    def test_http_permissions_and_library_scope(self):
        library = self._library(library_code="LIB-HTTP")
        perms = {"codes": frozenset()}
        job = {"no": None}

        def _override_db():
            yield self.db

        def _override_user():
            return SimpleNamespace(id=1, username="tester", display_name="测试员")

        def _override_ctx():
            return UserContext(
                id=1,
                username="tester",
                display_name="测试员",
                roles=[],
                permissions=list(perms["codes"]),
                is_superuser=False,
                job_no=job["no"],
            )

        app.dependency_overrides[get_db] = _override_db
        app.dependency_overrides[get_current_user] = _override_user
        app.dependency_overrides[get_user_context] = _override_ctx
        self.addCleanup(app.dependency_overrides.clear)

        client = TestClient(app)
        self.addCleanup(client.close)

        self.assertEqual(client.post("/api/discovery/ngs/list", json={}).status_code, 403)
        self.assertEqual(
            client.post("/api/discovery/ngs/save", json={"sample_library": service.SAMPLE_NANO_LIB}).status_code,
            403,
        )
        self.assertEqual(
            client.post("/api/discovery/ngs/handoff_library", json={"library_order_id": library["id"]}).status_code,
            403,
        )

        # 仅有页面权限：可查列表，不可写
        perms["codes"] = frozenset({"discovery.page.ngs"})
        self.assertEqual(client.post("/api/discovery/ngs/list", json={}).status_code, 200)
        self.assertEqual(
            client.post("/api/discovery/ngs/save", json={"sample_library": service.SAMPLE_NANO_LIB}).status_code,
            403,
        )

        # 仅文库普通编辑不能从文库单行交 NGS；文库管理人受建库类型范围限制：范围外返回 404，范围内允许交接
        perms["codes"] = frozenset({"molecular.library.edit", "molecular.library.type.plasma_ngs"})
        self.assertEqual(
            client.post("/api/discovery/ngs/handoff_library", json={"library_order_id": library["id"]}).status_code,
            403,
        )

        perms["codes"] = frozenset({"molecular.library.manage", "molecular.library.type.phage_ngs"})
        self.assertEqual(
            client.post("/api/discovery/ngs/handoff_library", json={"library_order_id": library["id"]}).status_code,
            404,
        )

        perms["codes"] = frozenset({"molecular.library.manage", "molecular.library.type.plasma_ngs"})
        # 浆细胞 Nano 不认管理人码和类型码。没有四个工号按不存在；纪鑫只能看，不能交。
        self.assertEqual(
            client.post("/api/discovery/ngs/handoff_library", json={"library_order_id": library["id"]}).status_code,
            404,
        )
        job["no"] = "BJ1113"
        self.assertEqual(
            client.post("/api/discovery/ngs/handoff_library", json={"library_order_id": library["id"]}).status_code,
            403,
        )
        job["no"] = "BJ1404"
        from models.molecular_cell import MolecularMenuPending
        from modules.molecular_cell.menu_unread import service as unread_service
        MolecularMenuPending.__table__.create(self.db.get_bind(), checkfirst=True)
        unread_service.remember_new(self.db, "library", library["id"])
        self.db.commit()
        self.assertEqual(
            self.db.query(MolecularMenuPending).filter_by(module_key="library", entity_id=library["id"], cleared_at=None).count(),
            1,
        )
        res = client.post("/api/discovery/ngs/handoff_library", json={"library_order_id": library["id"]})
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.json()["data"]["library_code"], "LIB-HTTP")
        self.assertEqual(
            self.db.query(MolecularMenuPending).filter_by(module_key="library", entity_id=library["id"], cleared_at=None).count(),
            0,
        )

        # NGS 编辑权限可保存测序单
        perms["codes"] = frozenset({"discovery.ngs.edit"})
        res = client.post("/api/discovery/ngs/save", json={"sample_library": service.SAMPLE_LITE_LIB})
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.json()["data"]["sample_library"], service.SAMPLE_LITE_LIB)


if __name__ == "__main__":
    unittest.main()
