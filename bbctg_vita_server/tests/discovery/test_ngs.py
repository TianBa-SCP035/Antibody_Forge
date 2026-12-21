"""NGS：测序单状态、文库交接、送合成。"""

import re
from types import SimpleNamespace
import unittest

from fastapi.testclient import TestClient

from core.errors import NotFoundError
from db.session import get_db
from models.discovery import DiscoveryNgsRun, DiscoveryPhage, DiscoverySynthesisOrder, DiscoveryWorkbench
from models.molecular_cell import MolecularLibraryOrder
from models.target import Target
from modules.auth.dependencies import get_current_user
from modules.auth.permissions import PERMISSIONS, UserContext, get_user_context
from modules.discovery.permissions import ACCESS
from modules.discovery.ngs import service
from modules.discovery.phage import service as phage_service
from modules.molecular_cell.library_orders import inbound, service as library_service
from server import app
from support import DbTestCase

RUN_ID_RE = re.compile(r"^NGS-\d{6}-[A-Z0-9]{6}$")


class NgsTests(DbTestCase):
    tables = (
        Target,
        DiscoverySynthesisOrder,
        DiscoveryNgsRun,
        DiscoveryPhage,
        DiscoveryWorkbench,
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

    def test_barcode_direct_and_external_handoff_follow_sample_type(self):
        nano = self._library(
            build_type=library_service.BUILD_POOLED_BARCODE,
            sample_source=library_service.SOURCE_WHOLE_CELL_DIRECT,
            sample_type=library_service.SAMPLE_NANO,
            library_code="LIB-WCD",
        )
        lite = self._library(
            build_type=library_service.BUILD_POOLED_BARCODE,
            sample_source=library_service.SOURCE_EXTERNAL_SAMPLE,
            sample_type=library_service.SAMPLE_LITE,
            library_code="LIB-EXT",
        )
        nano_run = service.handoff_from_library(self.db, nano["id"], created_by="张三")
        lite_run = service.handoff_from_library(self.db, lite["id"], created_by="张三")
        self.assertEqual(nano_run["sample_library"], service.SAMPLE_SEQ)
        self.assertEqual(nano_run["sample_source"], "全细胞直测")
        self.assertEqual(lite_run["sample_library"], service.SAMPLE_EXTERNAL)
        self.assertEqual(lite_run["sample_source"], "外来样品")

    def test_handoff_maps_eight_sample_libraries(self):
        cases = (
            ({"build_type": library_service.BUILD_PLASMA_NGS, "sample_type": library_service.SAMPLE_NANO, "library_code": "LIB-MAP-NANO"}, service.SAMPLE_NANO_LIB),
            ({"build_type": library_service.BUILD_PLASMA_NGS, "sample_type": library_service.SAMPLE_LITE, "library_code": "LIB-MAP-LITE"}, service.SAMPLE_LITE_LIB),
            ({"build_type": library_service.BUILD_POOLED_BCR, "sample_type": None, "library_code": "LIB-MAP-BCR"}, service.SAMPLE_DAPU),
            ({"build_type": library_service.BUILD_POOLED_BARCODE, "sample_source": library_service.SOURCE_DAPU_TUBE, "sample_type": library_service.SAMPLE_NANO, "library_code": "LIB-MAP-TUBE"}, service.SAMPLE_DAPU),
            ({"build_type": library_service.BUILD_POOLED_BARCODE, "sample_source": None, "sample_type": library_service.SAMPLE_LITE, "library_code": "LIB-MAP-EMPTY"}, service.SAMPLE_DAPU),
            ({"build_type": library_service.BUILD_POOLED_BARCODE, "sample_source": library_service.SOURCE_PLASMA_DIRECT, "sample_type": library_service.SAMPLE_NANO, "library_code": "LIB-MAP-PD"}, service.SAMPLE_SEQ),
            ({"build_type": library_service.BUILD_POOLED_BARCODE, "sample_source": library_service.SOURCE_EXTERNAL_SAMPLE, "sample_type": library_service.SAMPLE_LITE, "library_code": "LIB-MAP-EXT"}, service.SAMPLE_EXTERNAL),
            ({"build_type": library_service.BUILD_PERIPHERAL_BLOOD, "sample_type": None, "library_code": "LIB-MAP-BLOOD"}, service.SAMPLE_PERIPHERAL),
            ({"build_type": library_service.BUILD_PERIPHERAL_BLOOD, "sample_type": library_service.SAMPLE_RNVM_BLOOD, "library_code": "LIB-MAP-RNVM"}, service.SAMPLE_PERIPHERAL),
            ({"build_type": library_service.BUILD_PHAGE_DISPLAY, "sample_type": None, "library_code": "S201", "project_goal": "富集 PD1"}, service.SAMPLE_PHAGE_LIB),
            ({"build_type": library_service.BUILD_PHAGE_NGS, "sample_type": library_service.SAMPLE_PHAGE, "library_code": "LIB-MAP-PHAGE", "project_goal": "富集 PD1"}, service.SAMPLE_PHAGE_LIB),
        )
        for fields, expected in cases:
            saved = service.handoff_from_library(self.db, self._library(**fields)["id"])
            self.assertEqual(saved["sample_library"], expected, fields["library_code"])
            self.assertNotEqual(saved["sample_library"], service.SAMPLE_RND)
        manual = service.save(self.db, {"sample_library": service.SAMPLE_RND})
        self.assertEqual(manual["sample_library"], service.SAMPLE_RND)
        self.assertEqual(service.get_options(self.db)["sample_libraries"], list(service.SAMPLE_LIBRARIES))

    def test_handoff_copies_barcode_fragment_and_reads_harvest_and_fridge(self):
        library = self._library(
            build_type=library_service.BUILD_POOLED_BARCODE,
            sample_source=library_service.SOURCE_DAPU_TUBE,
            sample_type=library_service.SAMPLE_NANO,
            library_code="LIB-COPY",
        )
        row = self.db.get(MolecularLibraryOrder, library["id"])
        row.source_discovery_id = "DSC-1"
        row.i7_name = "I7-A"
        row.i7_sequence = "ACGTACGT"
        row.i5_name = "I5-A"
        row.i5_sequence = "TGCATGCA"
        row.fragment_size_bp = "450"
        row.fridge_location = "3-4-4-G6"
        self.db.add(DiscoveryWorkbench(discovery_id="DSC-1", project_code="P1", harvest_date="2026-12-01"))
        self.db.commit()
        saved = service.handoff_from_library(self.db, library["id"])
        self.assertEqual(saved["i7_name"], "I7-A")
        self.assertEqual(saved["i7_sequence"], "ACGTACGT")
        self.assertEqual(saved["i5_name"], "I5-A")
        self.assertEqual(saved["i5_sequence"], "TGCATGCA")
        self.assertEqual(saved["fragment_size"], "450")
        self.assertIsNone(saved["barcode"])
        self.assertIsNone(saved["sequencing_library_checked"])
        self.assertIsNone(saved["screening_library_code"])
        self.assertEqual(saved["harvest_date"], "2026-12-01")
        self.assertEqual(saved["fridge_location"], "3-4-4-G6")
        self.assertIsNone(saved["row_uid"])
        listed = service.get_list(self.db, {"ngs_run_id": saved["ngs_run_id"]})
        self.assertEqual(listed["items"][0]["harvest_date"], "2026-12-01")
        self.db.get(DiscoveryWorkbench, self.db.query(DiscoveryWorkbench).one().id).harvest_date = None
        self.db.commit()
        again = service.get_list(self.db, {"ngs_run_id": saved["ngs_run_id"]})
        self.assertIsNone(again["items"][0]["harvest_date"])

    def test_handoff_rejects_overlong_fragment_size(self):
        library = self._library(
            build_type=library_service.BUILD_POOLED_BARCODE,
            sample_source=library_service.SOURCE_DAPU_TUBE,
            sample_type=library_service.SAMPLE_NANO,
            library_code="LIB-LONG-FRAG",
        )
        row = self.db.get(MolecularLibraryOrder, library["id"])
        row.fragment_size_bp = "1" * 33
        self.db.commit()
        with self.assertRaisesRegex(ValueError, "片段大小"):
            service.handoff_from_library(self.db, library["id"])
        self.assertEqual(self.db.query(DiscoveryNgsRun).count(), 0)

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

    def test_phage_display_handoff_updates_only_linked_record_and_preserves_snapshot(self):
        saved = self._library(build_type=library_service.BUILD_PHAGE_DISPLAY, sample_type=None,
                              library_code="S123", received_on="2026-12-03", effective_library_size="登记值")
        library = self.db.get(MolecularLibraryOrder, saved["id"])
        library.source_discovery_id = "D2"
        source = DiscoveryWorkbench(
            discovery_id="D2", project_code="P2", target_name="靶点乙", target_codes=["T2"],
            study_type="课题类别", pm="项目经理乙", mouse_strain="品系乙", harvest_date="2026-11-29",
        )
        self.db.add_all([
            DiscoveryWorkbench(discovery_id="D1", project_code="P2", target_name="同项目其他安排"),
            source, Target(external_id=2, snum="T2", name="靶点乙", structural_properties="Secreted"),
        ])
        self.db.commit()
        library.created_by = "工作台交接人"
        phage_service.create_from_workbench(self.db, source, library)
        self.db.commit()
        original = self.db.query(DiscoveryPhage).one()
        original.owner = "已补充"
        self.assertEqual(phage_service.workbench_detail(self.db, original.id)["item"]["pm"], "项目经理乙")
        source.pm = "新负责人"
        source.target_codes = []
        self.db.commit()

        check = service.handoff_from_library(self.db, library.id, preview=True)
        self.assertEqual(check, {"missing": [], "updates_phage": True})
        self.assertIsNone(original.library_code)
        first = service.handoff_from_library(self.db, library.id, created_by="交接人")
        self.assertTrue(first["phage_updated"])
        self.assertEqual(first["project_code"], "P1")
        self.assertEqual(self.db.query(DiscoveryPhage).one().created_by, "工作台交接人")
        item, = phage_service.list_records(self.db)["items"]
        expected = {
            "id": original.id, "owner": "已补充",
            "library_code": "S123", "effective_library_size": "登记值", "library_completed_at": "2026-12-03 00:00:00",
            "project_code": "P2", "target_name": "靶点乙", "target_type": "分泌型",
            "pm": "项目经理乙", "mouse_strain": "品系乙", "harvest_date": "2026-11-29",
        }
        self.assertEqual({key: item[key] for key in expected}, expected)

        library.received_on = None
        self.db.commit()
        check = service.handoff_from_library(self.db, library.id, preview=True)
        self.assertEqual(check["missing"], ["交接日期（建库完成时间）"])
        service.handoff_from_library(self.db, library.id, confirmed_missing=check["missing"])
        self.assertEqual(phage_service.list_records(self.db)["items"], [item])
        library.effective_library_size = "更新值"
        other = DiscoveryPhage(project_code="P2", source_library_order_id="另一张工单")
        self.db.add(other)
        self.db.commit()
        self.assertEqual(len(inbound.handoff_checked(self.db, [library.id])["handed"]), 1)
        self.assertEqual(original.effective_library_size, "更新值")
        self.assertIsNone(other.effective_library_size)
        self.assertEqual(self.db.query(DiscoveryPhage).count(), 2)

    def test_unlinked_legacy_and_manual_orders_never_create_phage(self):
        saved = self._library(build_type=library_service.BUILD_PHAGE_DISPLAY, sample_type=None, library_code="S124")
        library = self.db.get(MolecularLibraryOrder, saved["id"])
        library.source_discovery_id = "D404"
        self.db.commit()
        self.assertFalse(service.handoff_from_library(self.db, library.id, preview=True)["updates_phage"])
        self.assertTrue(service.handoff_from_library(self.db, library.id)["ngs_run_id"])
        self.db.add(DiscoveryWorkbench(discovery_id="D404", project_code="P1"))
        self.db.commit()
        self.assertTrue(service.handoff_from_library(self.db, library.id)["ngs_run_id"])
        self.assertEqual(self.db.query(DiscoveryPhage).count(), 0)

        library.source_discovery_id = None
        self.db.commit()
        self.assertTrue(service.handoff_from_library(self.db, library.id)["ngs_run_id"])
        self.assertEqual(self.db.query(DiscoveryPhage).count(), 0)

    def test_display_order_from_manual_phage_fills_original_without_workbench(self):
        original = phage_service.create_record(self.db, '{"project_code":"P100"}', {}, "录入人")
        result = phage_service.handoff_display(self.db, original["id"], original["revision"], "交接人", None)
        order = self.db.query(MolecularLibraryOrder).one()
        self.assertEqual(order.library_order_id, result["library_order_id"])
        self.assertIsNone(order.source_discovery_id)
        order.library_code = "S128"
        order.effective_library_size = "补录值"
        self.db.commit()
        check = service.handoff_from_library(self.db, order.id, preview=True)
        self.assertTrue(check["updates_phage"])
        service.handoff_from_library(self.db, order.id, confirmed_missing=check["missing"])
        row = self.db.query(DiscoveryPhage).one()
        self.assertEqual((row.id, row.library_code, row.effective_library_size), (original["id"], "S128", "补录值"))

    def test_phage_handoff_requires_confirmation_for_each_missing_field(self):
        saved = self._library(build_type=library_service.BUILD_PHAGE_DISPLAY, sample_type=None,
                              library_code="S126", received_on="2026-12-03")
        library = self.db.get(MolecularLibraryOrder, saved["id"])
        library.source_discovery_id = "D6"
        library.effective_library_size = None
        item = DiscoveryPhage(source_library_order_id=library.library_order_id, project_code="")
        self.db.add(item)
        self.db.commit()
        check = service.handoff_from_library(self.db, library.id, preview=True)
        self.assertEqual(check["missing"], ["有效库容"])
        self.assertEqual(inbound.handoff_checked(self.db, [library.id])["handed"], [])
        library.qc_owner = None
        self.db.commit()
        with self.assertRaisesRegex(ValueError, "质检人"):
            service.handoff_from_library(self.db, library.id, confirmed_missing=check["missing"])
        self.assertEqual(self.db.query(DiscoveryNgsRun).count(), 0)
        self.assertIsNone(item.library_code)
        self.assertEqual(library.status, saved["status"])
        latest = service.handoff_from_library(self.db, library.id, preview=True)
        service.handoff_from_library(self.db, library.id, confirmed_missing=latest["missing"])
        item = self.db.query(DiscoveryPhage).one()
        self.assertEqual(item.library_code, "S126")
        self.assertEqual(item.project_code, "")
        self.assertIsNone(item.pm)
        self.assertIsNone(item.effective_library_size)
        self.assertEqual(self.db.query(DiscoveryNgsRun).count(), 1)
        self.assertEqual(library.status, library_service.STATUS_DONE)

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
        self.assertEqual(self.db.query(DiscoveryPhage).count(), 0)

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

    def test_list_stats_by_library_keep_other_filters_and_ignore_page(self):
        self._run()
        self._run(status=service.STATUS_PENDING_BIO)
        self._run(sample_library=service.SAMPLE_LITE_LIB, status=service.STATUS_PENDING_BIO)
        listed = service.get_list(self.db, {"sample_library": "Nano", "limit": 1, "page": 2})
        self.assertEqual(listed["total"], 2)
        self.assertEqual(len(listed["items"]), 1)
        self.assertEqual(set(listed["stats"]), set(service.SAMPLE_LIBRARIES))
        self.assertEqual(listed["stats"]["Nano"], 2)
        self.assertEqual(listed["stats"]["Lite"], 1)
        self.assertEqual(listed["pending_bio"]["Nano"], 1)
        self.assertEqual(listed["pending_bio"]["Lite"], 1)
        self.assertEqual(listed["pending_bio"][service.SAMPLE_EXTERNAL], 0)
        filtered = service.get_list(self.db, {
            "field_filters": [{"field": "sample_library", "values": ["Lite"]}],
            "status": service.STATUS_PENDING_BIO,
        })
        self.assertEqual(filtered["total"], 1)
        self.assertEqual(filtered["items"][0]["sample_library"], "Lite")
        self.assertEqual(filtered["stats"]["Nano"], 1)
        self.assertEqual(filtered["stats"], filtered["pending_bio"])
        waiting = service.get_list(self.db, {"field_filters": [{"field": "status", "values": [service.STATUS_WAIT]}]})
        self.assertEqual(waiting["stats"]["Nano"], 1)
        self.assertEqual(waiting["stats"]["Lite"], 0)
        self.assertEqual(sum(waiting["pending_bio"].values()), 0)

    def test_screening_library_code_query_filters_multiple_codes(self):
        self._run(screening_library_code="SCR-A")
        self._run(screening_library_code="SCR-B")
        self._run(screening_library_code="SCR-C")
        listed = service.get_list(self.db, {"screening_library_code": "SCR-A,SCR-B"})
        self.assertEqual(listed["total"], 2)
        self.assertEqual({item["screening_library_code"] for item in listed["items"]}, {"SCR-A", "SCR-B"})

    def test_legacy_phage_library_counts_as_phage_lib(self):
        self.db.add(DiscoveryNgsRun(ngs_run_id="NGS-261214-LEGACY1", status=service.STATUS_WAIT, sample_library="噬菌体"))
        self.db.commit()
        listed = service.get_list(self.db, {"sample_library": service.SAMPLE_PHAGE_LIB})
        self.assertEqual(listed["total"], 1)
        self.assertEqual(listed["items"][0]["sample_library"], service.SAMPLE_PHAGE_LIB)
        self.assertEqual(listed["stats"][service.SAMPLE_PHAGE_LIB], 1)
        saved = service.save(self.db, {"id": listed["items"][0]["id"], "remark": "旧噬菌体"})
        self.assertEqual(saved["sample_library"], service.SAMPLE_PHAGE_LIB)
        self.assertEqual(self.db.get(DiscoveryNgsRun, saved["id"]).sample_library, "噬菌体")
        renamed = service.save(self.db, {"id": saved["id"], "sample_library": service.SAMPLE_PHAGE_LIB})
        self.assertEqual(renamed["sample_library"], service.SAMPLE_PHAGE_LIB)
        self.assertEqual(self.db.get(DiscoveryNgsRun, saved["id"]).sample_library, service.SAMPLE_PHAGE_LIB)

    def test_pending_bio_is_manual_and_survives_unrelated_edits(self):
        statuses = service.get_options(self.db)["statuses"]
        self.assertEqual(statuses[statuses.index(service.STATUS_RUN) + 1], "待生信")
        row = self._run()
        saved = service.save(self.db, {"id": row["id"], "status": "待生信"})
        self.assertEqual(saved["status"], "待生信")
        edited = service.save(self.db, {"id": row["id"], "remark": "test"})
        self.assertEqual(edited["status"], "待生信")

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

        phage = self._library(build_type=library_service.BUILD_PHAGE_DISPLAY, sample_type=None, library_code="S125")
        self.db.get(MolecularLibraryOrder, phage["id"]).source_discovery_id = "D3"
        self.db.add(DiscoveryWorkbench(discovery_id="D3", project_code="P3"))
        linked = DiscoveryPhage(source_library_order_id=phage["library_order_id"], project_code="P3")
        self.db.add(linked)
        self.db.commit()
        job["no"] = None
        perms["codes"] = frozenset({"discovery.page.phage"})
        url = "/api/discovery/ngs/handoff_library"
        params = {"library_order_id": phage["id"]}
        self.assertEqual(client.get(f"{url}/check", params=params).status_code, 403)
        self.assertEqual(client.post(url, json={"library_order_id": phage["id"]}).status_code, 403)
        self.assertIsNone(linked.library_code)
        perms["codes"] = frozenset({"molecular.library.manage_type.phage_display"})
        unread_service.remember_new(self.db, "library", phage["id"])
        self.db.commit()
        check = client.get(f"{url}/check", params=params).json()["data"]
        self.assertIn("交接日期（建库完成时间）", check["missing"])
        self.assertEqual(client.post(url, json=params).status_code, 422)
        self.assertIsNone(linked.library_code)
        pending = self.db.query(MolecularMenuPending).filter_by(module_key="library", entity_id=phage["id"], cleared_at=None)
        self.assertEqual(pending.count(), 1)
        res = client.post(url, json={**params, "confirmed_missing": check["missing"]})
        self.assertEqual(res.status_code, 200, res.text)
        self.assertTrue(res.json()["data"]["phage_updated"])
        self.assertEqual(self.db.query(DiscoveryPhage).one().library_code, "S125")
        self.assertEqual(pending.count(), 0)
        perms["codes"] = frozenset({"discovery.page.phage"})
        item, = client.get("/api/discovery/phage/list").json()["data"]["items"]
        self.assertEqual((item["project_code"], item["library_code"]), ("P3", "S125"))

        # NGS 编辑权限可保存测序单
        perms["codes"] = frozenset({"discovery.ngs.edit"})
        res = client.post("/api/discovery/ngs/save", json={"sample_library": service.SAMPLE_LITE_LIB})
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.json()["data"]["sample_library"], service.SAMPLE_LITE_LIB)


if __name__ == "__main__":
    unittest.main()
