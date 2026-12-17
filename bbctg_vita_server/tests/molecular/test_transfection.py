"""转染与表达：工单状态、转染表导入规则、上下游交接。"""

import re
import unittest
from datetime import date
from io import BytesIO
from types import SimpleNamespace
from unittest.mock import patch

from fastapi import HTTPException
from fastapi.testclient import TestClient
from openpyxl import load_workbook

from core.errors import ConflictError, ForbiddenError, NotFoundError
from db.session import get_db
from main import create_app
from models.discovery import DiscoverySynthesisFile, DiscoverySynthesisOrder
from models.molecular_cell import (
    MolecularDetectionOrder,
    MolecularGroupAOrder,
    MolecularLibraryOrder,
    MolecularLibraryResultFile,
    MolecularLibraryResultLink,
    MolecularLibraryResultPackage,
    MolecularPrimerIndexCatalog,
    MolecularTransfectionFile,
    MolecularTransfectionItem,
    MolecularTransfectionOrder,
    MolecularTransfectionProtein,
)
from models.supernatant import SynthesisSupernatantWell
from models.system import SysFeatureFlag
from models.target import Target
from modules.auth.dependencies import get_current_user
from modules.auth.permissions import PermissionRequirement, UserContext, get_user_context
from modules.discovery.synthesis_progress import service as synthesis_service
from modules.molecular_cell.library_orders import service as library_service
from modules.discovery.synthesis_progress import order_files
from modules.molecular_cell.transfection import plate_layout, proteins, service
from modules.molecular_cell.transfection import routes as transfection_routes
from support import DbTestCase

ORDER_ID_RE = re.compile(r"^TRF-\d{6}-[A-Z0-9]{6}$")
TODAY = date(2026, 11, 17)


def _rows(*triples):
    return [
        {"row": index, "protein_name": name, "heavy_chain": heavy, "light_chain": light}
        for index, (name, heavy, light) in enumerate(triples, start=2)
    ]


class TransfectionTests(DbTestCase):
    tables = (
        Target,
        DiscoverySynthesisOrder,
        DiscoverySynthesisFile,
        MolecularGroupAOrder,
        MolecularLibraryOrder,
        MolecularPrimerIndexCatalog,
        MolecularLibraryResultPackage,
        MolecularLibraryResultFile,
        MolecularLibraryResultLink,
        MolecularTransfectionOrder,
        MolecularTransfectionProtein,
        MolecularTransfectionItem,
        MolecularTransfectionFile,
        MolecularDetectionOrder,
        SynthesisSupernatantWell,
    )

    def setUp(self):
        super().setUp()
        clock = patch("modules.molecular_cell.transfection.service.today_local", return_value=TODAY)
        clock.start()
        self.addCleanup(clock.stop)

    def _order(self, **fields):
        payload = {"transfection_type": service.TYPE_PLASMID, **fields}
        return service.save(self.db, payload, created_by="张三")

    def _history(self, name, heavy, light=None):
        self.db.add(MolecularTransfectionProtein(protein_name=name, heavy_chain=heavy, light_chain=light))
        self.db.commit()

    def _names(self, order_id):
        return [item["protein_name"] for item in proteins.order_proteins(self.db, order_id)["items"]]

    def _library(self, **fields):
        payload = {
            "build_type": library_service.BUILD_PLATE,
            "source_project_code": "P1",
            "study_type": "抗体发现",
            "target_name": "PD1",
            "target_codes": ["T1"],
            "pm": "李四",
            "mouse_strain": "RL",
            "plate_nos": ["B01", "B02"],
            "priority": "加急",
            **fields,
        }
        return library_service.save(self.db, payload)

    def _done_order(self, **fields):
        order = self._order(**{
            "project_code": "P9",
            "pm": "李四",
            "mouse_strain": "RN",
            "target_name": "PD1",
            "target_codes": ["T1"],
            "transfected_on": "2026-11-10",
            "finished_on": "2026-11-14",
            **fields,
        })
        proteins.import_proteins(self.db, order["id"], _rows(("A1", "H1", "L1"), ("A2", "H2", None)))
        return order

    def test_save_assigns_id_and_requires_type(self):
        saved = self._order(transfection_order_id="TRF-000000-HACK00")
        self.assertRegex(saved["transfection_order_id"], ORDER_ID_RE)
        self.assertEqual(saved["status"], service.STATUS_PENDING)
        self.assertEqual(saved["created_by"], "张三")
        self.assertEqual(saved["protein_count"], 0)
        self.assertIsNone(saved["synthesis_order_id"])
        with self.assertRaisesRegex(ValueError, "转染类型"):
            service.save(self.db, {})

    def test_pcr_rows_trim_drop_blank_and_check_quantity(self):
        order = self._order(transfection_type=service.TYPE_PCR)
        self.assertEqual(order["pcr_rows"], [])
        saved = service.save(self.db, {"id": order["id"], "pcr_rows": [
            {"plate_no": " B01 ", "heavy_chain": "H1", "light_chain": "L1", "quantity": "3"},
            {"plate_no": "", "heavy_chain": " ", "light_chain": None, "quantity": ""},
            {"plate_no": "B02", "quantity": None},
        ]})
        self.assertEqual(saved["pcr_rows"], [
            {"plate_no": "B01", "heavy_chain": "H1", "light_chain": "L1", "quantity": 3},
            {"plate_no": "B02", "heavy_chain": "", "light_chain": "", "quantity": None},
        ])
        with self.assertRaisesRegex(ValueError, "第 1 行数量必须是非负整数"):
            service.save(self.db, {"id": order["id"], "pcr_rows": [{"plate_no": "B01", "quantity": "-1"}]})
        self.db.rollback()
        with self.assertRaisesRegex(ValueError, "板号行格式不正确"):
            service.save(self.db, {"id": order["id"], "pcr_rows": "B01"})

    def test_status_follows_dates_and_explicit_status_fills_dates(self):
        order = self._order()
        saved = service.save(self.db, {"id": order["id"], "transfected_on": "2026-11-10"})
        self.assertEqual(saved["status"], service.STATUS_RUNNING)
        saved = service.save(self.db, {"id": order["id"], "status": service.STATUS_DONE})
        self.assertEqual((saved["status"], saved["finished_on"]), (service.STATUS_DONE, "2026-11-17"))
        saved = service.save(self.db, {"id": order["id"], "status": service.STATUS_RUNNING})
        self.assertEqual((saved["transfected_on"], saved["finished_on"]), ("2026-11-10", None))
        saved = service.save(self.db, {"id": order["id"], "status": service.STATUS_CANCELLED})
        self.assertEqual((saved["status"], saved["transfected_on"]), (service.STATUS_CANCELLED, "2026-11-10"))
        saved = service.save(self.db, {"id": order["id"], "finished_on": "2026-11-12"})
        self.assertEqual(saved["status"], service.STATUS_CANCELLED)
        saved = service.save(self.db, {"id": order["id"], "status": service.STATUS_PENDING})
        self.assertEqual(
            (saved["status"], saved["transfected_on"], saved["finished_on"]), (service.STATUS_PENDING, None, None)
        )
        with self.assertRaisesRegex(ValueError, "请先填写转染日期"):
            service.save(self.db, {"id": order["id"], "finished_on": "2026-11-12"})
        self.db.rollback()
        with self.assertRaisesRegex(ValueError, "完成日期不能早于转染日期"):
            service.save(self.db, {"id": order["id"], "transfected_on": "2026-11-12", "finished_on": "2026-11-11"})
        self.db.rollback()
        with self.assertRaisesRegex(ValueError, "请先填写转染日期"):
            service.save(self.db, {"id": order["id"], "status": service.STATUS_CANCELLED, "finished_on": "2026-11-12"})

    def test_pcr_finished_on_waits_for_handoff(self):
        self.assertEqual(
            service.PCR_STATUS_OPTIONS,
            (
                service.STATUS_PENDING,
                service.STATUS_RUNNING,
                service.STATUS_AWAIT_HANDOFF,
                service.STATUS_CONCLUDED,
                service.STATUS_CANCELLED,
            ),
        )
        self.assertIn(service.STATUS_AWAIT_HANDOFF, service.STATUS_OPTIONS)
        self.assertIn(service.STATUS_TESTING, service.STATUS_OPTIONS)
        self.assertNotIn(service.STATUS_DONE, service.PCR_STATUS_OPTIONS)
        self.assertNotIn(service.STATUS_AWAIT_HANDOFF, service.PLASMID_STATUS_OPTIONS)

        order = self._order(
            transfection_type=service.TYPE_PCR,
            project_code="P9",
            pm="李四",
            mouse_strain="RN",
            target_name="PD1",
            target_codes=["T1"],
            transfected_on="2026-11-10",
            finished_on="2026-11-14",
        )
        self.assertEqual(order["status"], service.STATUS_AWAIT_HANDOFF)
        saved = service.save(self.db, {"id": order["id"], "remark": "只改备注"})
        self.assertEqual(saved["status"], service.STATUS_AWAIT_HANDOFF)
        as_plasmid = service.save(self.db, {"id": order["id"], "transfection_type": service.TYPE_PLASMID})
        self.assertEqual(as_plasmid["status"], service.STATUS_DONE)
        back = service.save(self.db, {"id": order["id"], "transfection_type": service.TYPE_PCR})
        self.assertEqual(back["status"], service.STATUS_AWAIT_HANDOFF)

        fresh = self._order(transfection_type=service.TYPE_PCR)
        self.assertEqual(fresh["status"], service.STATUS_PENDING)
        filled = service.save(self.db, {"id": fresh["id"], "status": service.STATUS_AWAIT_HANDOFF})
        self.assertEqual(
            (filled["status"], filled["transfected_on"], filled["finished_on"]),
            (service.STATUS_AWAIT_HANDOFF, "2026-11-17", "2026-11-17"),
        )
        for status in (
            service.STATUS_AWAIT_TEST,
            service.STATUS_TESTING,
            service.STATUS_TEST_DONE,
            service.STATUS_SENT,
            service.STATUS_DONE,
        ):
            with self.assertRaisesRegex(ValueError, "状态不在允许的选项中"):
                service.save(self.db, {"id": fresh["id"], "status": status})
            self.db.rollback()

        concluded = service.save(self.db, {"id": order["id"], "status": service.STATUS_CONCLUDED})
        self.assertEqual(
            (concluded["status"], concluded["transfected_on"], concluded["finished_on"]),
            (service.STATUS_CONCLUDED, "2026-11-10", "2026-11-14"),
        )
        noted = service.save(self.db, {"id": order["id"], "finished_on": "2026-11-16", "remark": "结题后改日期"})
        self.assertEqual((noted["status"], noted["finished_on"]), (service.STATUS_CONCLUDED, "2026-11-16"))
        cancelled = service.save(self.db, {"id": order["id"], "status": service.STATUS_CANCELLED})
        self.assertEqual(cancelled["status"], service.STATUS_CANCELLED)
        still = service.save(self.db, {"id": order["id"], "finished_on": "2026-11-12"})
        self.assertEqual(still["status"], service.STATUS_CANCELLED)

        legacy = self._order(
            transfection_type=service.TYPE_PCR,
            transfected_on="2026-11-10",
            finished_on="2026-11-14",
        )
        row = self.db.get(MolecularTransfectionOrder, legacy["id"])
        row.status = service.STATUS_TESTING
        self.db.commit()
        kept = service.save(self.db, {
            "id": legacy["id"],
            "remark": "旧检测中只改备注",
            "status": service.STATUS_TESTING,
        })
        self.assertEqual((kept["status"], kept["finished_on"]), (service.STATUS_TESTING, "2026-11-14"))
        shifted = service.save(self.db, {"id": legacy["id"], "transfected_on": "2026-11-11"})
        self.assertEqual((shifted["status"], shifted["transfected_on"]), (service.STATUS_AWAIT_HANDOFF, "2026-11-11"))
        row.status = service.STATUS_AWAIT_TEST
        self.db.commit()
        held = service.save(self.db, {"id": legacy["id"], "owner": "杨静"})
        self.assertEqual(held["status"], service.STATUS_AWAIT_TEST)
        cleared = service.save(self.db, {"id": legacy["id"], "finished_on": None})
        self.assertEqual(
            (cleared["status"], cleared["finished_on"], cleared["transfected_on"]),
            (service.STATUS_RUNNING, None, "2026-11-11"),
        )

        running = service.save(self.db, {"id": fresh["id"], "status": service.STATUS_RUNNING})
        self.assertEqual((running["status"], running["transfected_on"], running["finished_on"]), (
            service.STATUS_RUNNING, "2026-11-17", None,
        ))
        pending = service.save(self.db, {"id": fresh["id"], "status": service.STATUS_PENDING})
        self.assertEqual(
            (pending["status"], pending["transfected_on"], pending["finished_on"]),
            (service.STATUS_PENDING, None, None),
        )

    def test_pcr_legacy_done_stays_until_finished_on_changes(self):
        order = self._order(transfection_type=service.TYPE_PCR, transfected_on="2026-11-10")
        row = self.db.get(MolecularTransfectionOrder, order["id"])
        row.status = service.STATUS_DONE
        row.finished_on = date(2026, 11, 14)
        self.db.commit()
        saved = service.save(self.db, {"id": order["id"], "remark": "旧单只改备注"})
        self.assertEqual((saved["status"], saved["finished_on"]), (service.STATUS_DONE, "2026-11-14"))
        shifted = service.save(self.db, {"id": order["id"], "transfected_on": "2026-11-09"})
        self.assertEqual((shifted["status"], shifted["finished_on"]), (service.STATUS_DONE, "2026-11-14"))
        saved = service.save(self.db, {"id": order["id"], "finished_on": "2026-11-16"})
        self.assertEqual(saved["status"], service.STATUS_AWAIT_HANDOFF)

    def test_pcr_handoff_goes_to_detection_and_marks_done(self):
        order = self._order(
            transfection_type=service.TYPE_PCR,
            project_code="P9",
            pm="李四",
            mouse_strain="RN",
            target_name="PD1",
            target_codes=["T1"],
        )
        self.assertEqual(self.db.query(MolecularDetectionOrder).count(), 0)
        handed = service.handoff_to_detection(self.db, order["id"], created_by="王五")
        self.assertEqual(handed["order"]["status"], service.STATUS_DONE)
        self.assertEqual(
            (handed["order"]["transfected_on"], handed["order"]["finished_on"]),
            ("2026-11-17", "2026-11-17"),
        )
        self.assertTrue(handed["detection_order_id"].startswith("DET-"))
        self.assertEqual(handed["order"]["detection_order_id"], handed["detection_order_id"])
        self.assertIsNone(handed["order"]["synthesis_order_id"])
        with self.assertRaisesRegex(ValueError, "已交接到检测与合成，不能再改状态"):
            service.save(self.db, {"id": order["id"], "status": service.STATUS_AWAIT_HANDOFF})
        self.db.rollback()
        with self.assertRaisesRegex(ValueError, "已交接到检测与合成，不能再改"):
            service.save(self.db, {"id": order["id"], "finished_on": "2026-11-18"})
        self.db.rollback()
        noted = service.save(self.db, {"id": order["id"], "remark": "交接后改备注"})
        self.assertEqual(noted["status"], service.STATUS_DONE)
        self.assertEqual(self.db.query(DiscoverySynthesisOrder).count(), 0)
        detection = self.db.query(MolecularDetectionOrder).one()
        self.assertEqual(detection.source_status, "待检测")
        self.assertEqual(detection.project_code, "P9")
        self.assertEqual(detection.pm, "李四")
        self.assertEqual(detection.mouse_strain, "RN")
        with self.assertRaisesRegex(ValueError, f"已交接到检测与合成 {detection.detection_order_id}"):
            service.handoff_to_detection(self.db, order["id"])
        self.db.rollback()
        with self.assertRaisesRegex(ConflictError, "已交接生成下游检测单，不能删除"):
            service.delete_order(self.db, order["id"])
        self.db.rollback()
        deletable = self._order(transfection_type=service.TYPE_PCR)
        seen_selects = []
        real_scalar = self.db.scalar

        def spy_scalar(stmt, *args, **kwargs):
            seen_selects.append(stmt)
            return real_scalar(stmt, *args, **kwargs)

        with patch.object(self.db, "scalar", side_effect=spy_scalar):
            service.delete_order(self.db, deletable["id"])
        detection_checks = [
            stmt for stmt in seen_selects
            if "molecular_detection_order" in str(stmt)
        ]
        self.assertEqual(len(detection_checks), 1)
        self.assertIsNotNone(detection_checks[0]._for_update_arg)
        with self.assertRaisesRegex(ValueError, "检测与合成"):
            service.handoff_to_synthesis(self.db, order["id"])
        cancelled = service.save(self.db, {"transfection_type": service.TYPE_PCR, "status": service.STATUS_CANCELLED})
        with self.assertRaisesRegex(ValueError, "已取消"):
            service.handoff_to_detection(self.db, cancelled["id"])
        self.assertEqual(self.db.query(MolecularDetectionOrder).count(), 1)

    def test_conclude_sticks_and_does_not_create_downstream(self):
        pcr = self._order(transfection_type=service.TYPE_PCR)
        concluded = service.conclude(self.db, pcr["id"])
        self.assertEqual(
            (concluded["status"], concluded["transfected_on"], concluded["finished_on"], concluded["detection_order_id"]),
            (service.STATUS_CONCLUDED, None, None, None),
        )
        self.assertEqual(self.db.query(MolecularDetectionOrder).count(), 0)
        self.assertEqual(self.db.query(DiscoverySynthesisOrder).count(), 0)
        noted = service.save(self.db, {
            "id": pcr["id"],
            "remark": "结题后改备注",
            "transfected_on": "2026-11-10",
            "finished_on": "2026-11-12",
        })
        self.assertEqual(noted["status"], service.STATUS_CONCLUDED)
        self.assertEqual((noted["transfected_on"], noted["finished_on"]), ("2026-11-10", "2026-11-12"))
        self.assertEqual(self.db.query(MolecularDetectionOrder).count(), 0)
        with self.assertRaisesRegex(ValueError, "已经结题"):
            service.conclude(self.db, pcr["id"])
        left = service.save(self.db, {"id": pcr["id"], "status": service.STATUS_PENDING})
        self.assertEqual((left["status"], left["transfected_on"], left["finished_on"]), (service.STATUS_PENDING, None, None))

        bare = self._order(pm="李四", mouse_strain="RN", target_name="PD1")
        proteins.import_proteins(self.db, bare["id"], _rows(("A1", "H1", "L1")))
        picked = service.save(self.db, {"id": bare["id"], "status": service.STATUS_CONCLUDED})
        self.assertEqual(
            (picked["status"], picked["transfected_on"], picked["finished_on"]),
            (service.STATUS_CONCLUDED, None, None),
        )
        handed = service.handoff_to_synthesis(self.db, bare["id"])
        self.assertEqual(handed["order"]["status"], service.STATUS_DONE)
        self.assertEqual(
            (handed["order"]["transfected_on"], handed["order"]["finished_on"]),
            ("2026-11-17", "2026-11-17"),
        )
        self.assertTrue(handed["synthesis_order_id"])
        again = service.conclude(self.db, bare["id"])
        self.assertEqual(again["status"], service.STATUS_CONCLUDED)
        self.assertEqual(again["synthesis_order_id"], handed["synthesis_order_id"])
        self.assertEqual(self.db.query(DiscoverySynthesisOrder).count(), 1)
        with self.assertRaisesRegex(ValueError, "不能再改状态"):
            service.save(self.db, {"id": bare["id"], "status": service.STATUS_PENDING})
        self.db.rollback()
        self.assertEqual(self.db.get(MolecularTransfectionOrder, bare["id"]).status, service.STATUS_CONCLUDED)

    def test_plasmid_finished_on_stays_done_and_rejects_pcr_statuses(self):
        order = self._order(transfected_on="2026-11-10", finished_on="2026-11-14")
        self.assertEqual(order["status"], service.STATUS_DONE)
        saved = service.save(self.db, {"id": order["id"], "remark": "质粒备注"})
        self.assertEqual(saved["status"], service.STATUS_DONE)
        with self.assertRaisesRegex(ValueError, "状态不在允许的选项中"):
            service.save(self.db, {"id": order["id"], "status": service.STATUS_AWAIT_TEST})
        self.db.rollback()
        with self.assertRaisesRegex(ValueError, "状态不在允许的选项中"):
            service.save(self.db, {"id": order["id"], "status": service.STATUS_SENT})
        self.db.rollback()
        with self.assertRaisesRegex(ValueError, "状态不在允许的选项中"):
            service.save(self.db, {"id": order["id"], "status": service.STATUS_AWAIT_HANDOFF})

    def test_plasmid_checkout_statuses_are_manual_and_stick(self):
        bare = service.save(
            self.db,
            {"transfection_type": service.TYPE_PLASMID, "status": service.STATUS_AWAIT_CHECKOUT},
            created_by="张三",
        )
        self.assertEqual(
            (bare["status"], bare["transfected_on"], bare["finished_on"]),
            (service.STATUS_AWAIT_CHECKOUT, None, None),
        )
        noted = service.save(self.db, {"id": bare["id"], "remark": "日期仍空"})
        self.assertEqual(
            (noted["status"], noted["transfected_on"], noted["finished_on"]),
            (service.STATUS_AWAIT_CHECKOUT, None, None),
        )
        dated = service.save(self.db, {"id": bare["id"], "transfected_on": "2026-11-10", "finished_on": "2026-11-12"})
        self.assertEqual(
            (dated["status"], dated["transfected_on"], dated["finished_on"]),
            (service.STATUS_AWAIT_CHECKOUT, "2026-11-10", "2026-11-12"),
        )
        moved = service.save(self.db, {
            "id": bare["id"],
            "status": service.STATUS_CHECKED_OUT,
            "finished_on": "2026-11-16",
        })
        self.assertEqual((moved["status"], moved["finished_on"]), (service.STATUS_CHECKED_OUT, "2026-11-16"))
        kept = service.save(self.db, {"id": bare["id"], "owner": "杨静"})
        self.assertEqual(kept["status"], service.STATUS_CHECKED_OUT)
        cleared = service.save(self.db, {"id": bare["id"], "finished_on": None})
        self.assertEqual(
            (cleared["status"], cleared["finished_on"], cleared["transfected_on"]),
            (service.STATUS_CHECKED_OUT, None, "2026-11-10"),
        )
        running = service.save(self.db, {"id": bare["id"], "status": service.STATUS_RUNNING})
        self.assertEqual(
            (running["status"], running["transfected_on"], running["finished_on"]),
            (service.STATUS_RUNNING, "2026-11-10", None),
        )
        done = service.save(self.db, {"id": bare["id"], "finished_on": "2026-11-14"})
        self.assertEqual((done["status"], done["finished_on"]), (service.STATUS_DONE, "2026-11-14"))

        fresh = self._order()
        checked = service.save(self.db, {"id": fresh["id"], "status": service.STATUS_CHECKED_OUT})
        self.assertEqual(
            (checked["status"], checked["transfected_on"], checked["finished_on"]),
            (service.STATUS_CHECKED_OUT, None, None),
        )
        pcr = self._order(transfection_type=service.TYPE_PCR)
        for status in (service.STATUS_AWAIT_CHECKOUT, service.STATUS_CHECKED_OUT):
            with self.assertRaisesRegex(ValueError, "状态不在允许的选项中"):
                service.save(self.db, {"id": pcr["id"], "status": status})
            self.db.rollback()

    def test_plasmid_handoff_marks_done_from_checkout(self):
        order = self._done_order()
        service.save(self.db, {"id": order["id"], "status": service.STATUS_AWAIT_CHECKOUT})
        handed = service.handoff_to_synthesis(self.db, order["id"])
        self.assertEqual(handed["order"]["status"], service.STATUS_DONE)
        self.assertEqual(handed["order"]["finished_on"], "2026-11-14")
        self.assertTrue(handed["synthesis_order_id"])

    def test_import_registers_proteins_in_file_order(self):
        order = self._order()
        self._history("OLD1", "VH-OLD", "VK-OLD")
        result = proteins.import_proteins(
            self.db, order["id"], _rows(("B2", "H2", None), ("old1", "VH-OLD", "VK-OLD"), ("A1", "H1", "L1"))
        )
        self.assertEqual((result["total"], result["created"]), (3, 2))
        self.assertEqual(result["order"]["protein_count"], 3)
        listed = proteins.order_proteins(self.db, order["id"])["items"]
        self.assertEqual([item["protein_name"] for item in listed], ["B2", "OLD1", "A1"])
        self.assertEqual([item["registered_here"] for item in listed], [True, False, True])

    def test_import_rejects_whole_file_and_lists_every_problem(self):
        order = self._order()
        self._history("OLD1", "VH-OLD", None)
        with self.assertRaises(ValueError) as caught:
            proteins.import_proteins(
                self.db,
                order["id"],
                _rows(
                    ("A1", "H1", None),
                    ("a1", "H9", None),
                    ("", "H3", None),
                    ("A4", "", "L4"),
                    ("OLD1", "VH-OLD", "VK-NEW"),
                    ("A6", "H" * 129, None),
                ),
            )
        message = str(caught.exception)
        self.assertTrue(message.startswith("文件有 5 处问题，整个文件未导入"))
        for line in (
            "第 3 行：蛋白名称 a1 与第 2 行重复",
            "第 4 行：缺少蛋白名称",
            "第 5 行：缺少重链",
            "第 6 行：OLD1 已登记为 重链 VH-OLD、轻链 无，与文件不一致",
            "第 7 行：重链不能超过 128 个字符",
        ):
            self.assertIn(line, message)
        self.db.rollback()
        self.assertEqual(self._names(order["id"]), [])
        self.assertEqual(proteins.list_proteins(self.db)["total"], 1)

    def test_import_fills_name_only_rows_from_table_then_gene_api(self):
        gene = proteins.protein_gene
        order = self._order()
        self._history("OLD1", "VH-OLD", "VK-OLD")
        with patch.object(gene, "lookup", return_value=({"N1": ("VH-N1", "VK-N1")}, {})) as lookup:
            result = proteins.import_proteins(
                self.db, order["id"], _rows(("old1", "", None), ("N1", None, ""), ("A1", "H1", None))
            )
        lookup.assert_called_once_with(["N1"])
        self.assertEqual((result["from_table"], result["from_api"], result["created"]), (1, 1, 2))
        listed = {
            item["protein_name"]: (item["heavy_chain"], item["light_chain"])
            for item in proteins.order_proteins(self.db, order["id"])["items"]
        }
        self.assertEqual(listed, {"OLD1": ("VH-OLD", "VK-OLD"), "N1": ("VH-N1", "VK-N1"), "A1": ("H1", None)})

        other = self._order()
        with patch.object(gene, "lookup", side_effect=AssertionError("已登记的不再查接口")):
            result = proteins.import_proteins(self.db, other["id"], _rows(("n1", "", "")))
        self.assertEqual((result["from_table"], result["from_api"]), (1, 0))

        mixed_src = self._order()
        proteins.import_proteins(self.db, mixed_src["id"], _rows(("Muc1-His", "VH-MUC1", "VL-MUC1")))
        mixed_dst = self._order()
        with patch.object(gene, "lookup", side_effect=AssertionError("混合大小写已登记不应查接口")):
            mixed_res = proteins.import_proteins(self.db, mixed_dst["id"], _rows(("muc1-his", "", "")))
        self.assertEqual((mixed_res["from_table"], mixed_res["from_api"]), (1, 0))
        with self.assertRaisesRegex(ValueError, "Muc1-His 已登记为 重链 VH-MUC1、轻链 VL-MUC1"):
            proteins.import_proteins(self.db, mixed_dst["id"], _rows(("muc1-his", "VH-OTHER", "VL-MUC1")))
        self.db.rollback()

        unavailable = gene.ProteinGeneUnavailable("基因名接口密钥无效")
        with patch.object(gene, "lookup", side_effect=unavailable), self.assertRaises(ValueError) as caught:
            proteins.import_proteins(self.db, other["id"], _rows(("X9", "", ""), ("X8", "H8", None)))
        self.assertIn("第 2 行：X9 只填了名称，转染表里没有，基因名接口密钥无效，没能查重轻链", str(caught.exception))
        self.db.rollback()
        self.db.rollback()
        issues = {"X7": "接口只在 NGS 查到基因名 G7，分不出重轻链"}
        with patch.object(gene, "lookup", return_value=({}, issues)), self.assertRaises(ValueError) as caught:
            proteins.import_proteins(self.db, other["id"], _rows(("X9", "", ""), ("X7", "", "")))
        message = str(caught.exception)
        self.assertIn("第 2 行：X9 只填了名称，转染表里没有，基因名接口也查不到重轻链", message)
        self.assertIn("第 3 行：X7 只填了名称，转染表里没有，接口只在 NGS 查到基因名 G7，分不出重轻链，请在文件里填上重轻链", message)

    def test_reimport_overwrites_and_drops_only_own_unshared_proteins(self):
        first = self._order()
        second = self._order()
        self._history("OLD1", "VH-OLD")
        proteins.import_proteins(
            self.db, first["id"], _rows(("A1", "H1", None), ("A2", "H2", None), ("A3", "H3", None), ("OLD1", "VH-OLD", None))
        )
        proteins.import_proteins(self.db, second["id"], _rows(("A3", "H3", None)))

        result = proteins.import_proteins(self.db, first["id"], _rows(("A1", "H1-NEW", "L1")))
        self.assertEqual((result["updated"], result["removed"]), (1, 1))
        library = {item["protein_name"]: item for item in proteins.list_proteins(self.db)["items"]}
        self.assertEqual(sorted(library), ["A1", "A3", "OLD1"])
        self.assertEqual((library["A1"]["heavy_chain"], library["A1"]["light_chain"]), ("H1-NEW", "L1"))
        self.assertEqual(library["A3"]["source_order"], first["transfection_order_id"])

        with self.assertRaisesRegex(ValueError, "A3 已登记为 重链 H3"):
            proteins.import_proteins(self.db, first["id"], _rows(("A3", "H3-NEW", None)))

    def test_clear_drops_only_own_unshared_proteins(self):
        first = self._order()
        second = self._order()
        self._history("OLD1", "VH-OLD")
        proteins.import_proteins(
            self.db, first["id"], _rows(("A1", "H1", None), ("A2", "H2", None), ("OLD1", "VH-OLD", None))
        )
        proteins.import_proteins(self.db, second["id"], _rows(("A2", "H2", None)))

        result = proteins.clear_proteins(self.db, first["id"])
        self.assertEqual((result["total"], result["removed"], result["order"]["protein_count"]), (3, 1, 0))
        self.assertEqual(self._names(first["id"]), [])
        self.assertEqual(sorted(item["protein_name"] for item in proteins.list_proteins(self.db)["items"]), ["A2", "OLD1"])
        with self.assertRaisesRegex(ValueError, "本单还没有蛋白"):
            proteins.clear_proteins(self.db, first["id"])

    def test_order_export_uses_import_format(self):
        order = self._order()
        proteins.import_proteins(self.db, order["id"], _rows(("B2", "H2", None), ("A1", "H1", "L1")))
        output, filename = proteins.export_order_proteins(self.db, order["id"])
        self.assertTrue(filename.startswith(f"转染蛋白_{order['transfection_order_id']}_"))
        sheet = load_workbook(output).active
        self.assertEqual(
            [[cell or "" for cell in row] for row in sheet.iter_rows(values_only=True)],
            [["抗体名称", "重链名称", "轻链名称"], ["B2", "H2", ""], ["A1", "H1", "L1"]],
        )
        pcr = self._order(transfection_type=service.TYPE_PCR)
        proteins.import_proteins(self.db, pcr["id"], _rows(("B2", "H2", None), ("A1", "H1", "L1")))
        pcr_output, _ = proteins.export_order_proteins(self.db, pcr["id"])
        pcr_sheet = load_workbook(pcr_output).active
        self.assertEqual(
            [[cell or "" for cell in row] for row in pcr_sheet.iter_rows(values_only=True)],
            [["抗体名称", "重链名称", "轻链名称"], ["B2", "H2", ""], ["A1", "H1", "L1"]],
        )

    def test_plasmid_export_follows_layout_and_reimport_refreshes_brought_fields(self):
        self.db.add(Target(external_id=91, snum="T9", name="CD19", structural_properties="单次跨膜"))
        self.db.add(Target(external_id=92, snum="T8", name="VISTA", structural_properties="分泌型"))
        self.db.commit()
        self._synthesis(
            synthesis_order_id="SYN-A",
            order_no="CN-9",
            target_name="CD19",
            target_codes=["T9"],
            mouse_strain="RL",
            synthesis_code="SC-9",
            batch_label="批次九",
            order_sender="杨静",
            pm="王五",
        )
        self._synthesis(
            synthesis_order_id="SYN-B",
            order_no="CN-8",
            target_name="VISTA",
            target_codes=["T8"],
            mouse_strain="RN",
            synthesis_code="SC-8",
            batch_label="批次八",
            order_sender="苏正凤",
            pm="李四",
        )
        self._well("Ab1", "CN-9", plate_no="板A", well_no="H12")
        self._well("Ab2", "CN-9", plate_no="板A", well_no="C03")
        self._well("Ab3", "CN-9", plate_no="板B", well_no="A02")
        self._well("Bb1", "CN-8", plate_no="P1", well_no="B02")
        self._well("Bb2", "CN-8", plate_no="P1", well_no="A01")

        order = self._order()
        kept = service.save(self.db, {
            "id": order["id"],
            "remark": "保留备注",
            "owner": "张三",
            "transfected_on": "2026-11-10",
            "synthetic_date": "2026-08-01",
            "arrival_date": "2026-08-02",
        })
        imported = proteins.import_proteins(
            self.db, order["id"], _rows(("Ab1", "H1", "L1"), ("Ab2", "H2", None), ("Ab3", "H3", "L3"))
        )
        row = imported["order"]
        self.assertEqual(row["source_order_no"], "CN-9")
        self.assertEqual(row["target_name"], "CD19")
        self.assertEqual(row["target_codes"], ["T9"])
        self.assertEqual(row["target_type"], "单次跨膜")
        self.assertEqual(row["pm"], "王五")
        self.assertEqual(row["synthetic_count"], 3)
        self.assertEqual(row["remark"], "保留备注")
        self.assertEqual(row["owner"], "张三")
        self.assertEqual(row["transfected_on"], kept["transfected_on"])
        self.assertEqual(row["synthetic_date"], "2026-08-01")
        self.assertEqual(row["arrival_date"], "2026-08-02")
        self.assertEqual(row["status"], kept["status"])
        self.assertEqual(row["transfection_type"], service.TYPE_PLASMID)

        output, _filename = proteins.export_order_proteins(self.db, order["id"])
        exported = [[cell or "" for cell in line] for line in load_workbook(output).active.iter_rows(values_only=True)]
        self.assertEqual(exported, [
            ["抗体名称", "重链名称", "轻链名称"],
            ["Ab2", "H2", ""],
            ["Ab1", "H1", "L1"],
            ["Ab3", "H3", "L3"],
        ])
        layout, _layout_name = plate_layout.export_workbook(self.db, order["id"])
        self.assertEqual([line[0] for line in exported[1:]], [name for _plate, _well, name in _occupied(layout)])

        duplicate = self._order()
        self._synthesis(synthesis_order_id="SYN-DUP", order_no="CN-DUP", target_name="CD19")
        self._well("Dp1", "CN-DUP", plate_no="板A", well_no="H12")
        self._well("Dp1", "CN-DUP", plate_no="板A", well_no="C03")
        self._well("Dp2", "CN-DUP", plate_no="板A", well_no="A01")
        proteins.import_proteins(self.db, duplicate["id"], _rows(("Dp1", "H1", "L1"), ("Dp2", "H2", None)))
        dup_output, _dup_name = proteins.export_order_proteins(self.db, duplicate["id"])
        dup_rows = [
            [cell or "" for cell in line]
            for line in load_workbook(dup_output).active.iter_rows(values_only=True)
        ]
        self.assertEqual(dup_rows, [
            ["抗体名称", "重链名称", "轻链名称"],
            ["Dp2", "H2", ""],
            ["Dp1", "H1", "L1"],
        ])

        again = proteins.import_proteins(
            self.db, order["id"], _rows(("Bb1", "HB1", "LB1"), ("Bb2", "HB2", None))
        )
        row = again["order"]
        self.assertEqual(row["source_order_no"], "CN-8")
        self.assertEqual(row["target_name"], "VISTA")
        self.assertEqual(row["target_codes"], ["T8"])
        self.assertEqual(row["target_type"], "分泌型")
        self.assertEqual(row["mouse_strain"], "RN")
        self.assertEqual(row["synthesis_code"], "SC-8")
        self.assertEqual(row["batch_label"], "批次八")
        self.assertEqual(row["order_sender"], "苏正凤")
        self.assertEqual(row["pm"], "李四")
        self.assertEqual(row["synthetic_count"], 2)
        self.assertEqual(row["remark"], "保留备注")
        self.assertEqual(row["synthetic_date"], "2026-08-01")
        self.assertEqual(row["arrival_date"], "2026-08-02")
        self.assertEqual(row["transfected_on"], kept["transfected_on"])

        self._well("Both", "CN-9", plate_no="板C", well_no="A01")
        self._well("Both", "CN-8", plate_no="P2", well_no="A01")
        missed = proteins.import_proteins(self.db, order["id"], _rows(("Both", "HB", "LB")))
        row = missed["order"]
        self.assertIsNone(row["source_order_no"])
        self.assertIsNone(row["target_name"])
        self.assertEqual(row["target_codes"], [])
        self.assertIsNone(row["target_type"])
        self.assertIsNone(row["mouse_strain"])
        self.assertIsNone(row["synthesis_code"])
        self.assertIsNone(row["batch_label"])
        self.assertIsNone(row["order_sender"])
        self.assertIsNone(row["pm"])
        self.assertEqual(row["synthetic_count"], 1)
        self.assertEqual(row["remark"], "保留备注")
        self.assertEqual(row["owner"], "张三")
        self.assertEqual(row["synthetic_date"], "2026-08-01")
        self.assertEqual(row["arrival_date"], "2026-08-02")
        self.assertEqual(row["supply_mode"], "内部转染")
        self.assertEqual(row["status"], kept["status"])

        brought = proteins.import_proteins(
            self.db, order["id"], _rows(("Bb2", "HB2", None), ("Bb1", "HB1", "LB1"))
        )
        self.assertEqual(brought["order"]["target_type"], "分泌型")
        self.assertEqual(brought["order"]["source_order_no"], "CN-8")
        wiped = proteins.clear_proteins(self.db, order["id"])
        self.assertEqual(wiped["total"], 2)
        self.assertIsNone(wiped["order"]["target_type"])
        self.assertIsNone(wiped["order"]["source_order_no"])
        self.assertIsNone(wiped["order"]["target_name"])
        self.assertEqual(wiped["order"]["target_codes"], [])
        self.assertIsNone(wiped["order"]["synthetic_count"])
        self.assertEqual(wiped["order"]["remark"], "保留备注")
        self.assertEqual(wiped["order"]["synthetic_date"], "2026-08-01")
        self.assertEqual(wiped["order"]["supply_mode"], "内部转染")

        proteins.import_proteins(self.db, order["id"], _rows(("Bb2", "HB2", None), ("Bb1", "HB1", "LB1")))
        service.save(self.db, {"id": order["id"], "target_type": "胞内蛋白", "supply_mode": "改亚型"})
        cleared = proteins.clear_proteins(self.db, order["id"])
        row = cleared["order"]
        self.assertEqual((row["total"] if "total" in row else cleared["total"], row["protein_count"]), (2, 0))
        self.assertIsNone(row["source_order_no"])
        self.assertIsNone(row["target_name"])
        self.assertEqual(row["target_codes"], [])
        self.assertIsNone(row["pm"])
        self.assertIsNone(row["mouse_strain"])
        self.assertIsNone(row["synthesis_code"])
        self.assertIsNone(row["batch_label"])
        self.assertIsNone(row["order_sender"])
        self.assertIsNone(row["synthetic_count"])
        self.assertEqual(row["target_type"], "胞内蛋白")
        self.assertEqual(row["supply_mode"], "改亚型")
        self.assertEqual(row["remark"], "保留备注")
        self.assertEqual(row["owner"], "张三")
        self.assertEqual(row["transfection_type"], service.TYPE_PLASMID)
        self.assertEqual(row["synthetic_date"], "2026-08-01")
        self.assertEqual(row["arrival_date"], "2026-08-02")
        self.assertEqual(row["transfected_on"], kept["transfected_on"])
        self.assertEqual(row["status"], kept["status"])

    def test_delete_keeps_proteins_other_orders_still_use(self):
        first = self._order()
        second = self._order()
        proteins.import_proteins(self.db, first["id"], _rows(("A1", "H1", None), ("A2", "H2", None)))
        proteins.import_proteins(self.db, second["id"], _rows(("A2", "H2", None)))
        service.delete_order(self.db, first["id"])
        listed = proteins.list_proteins(self.db)
        self.assertEqual([item["protein_name"] for item in listed["items"]], ["A2"])
        self.assertIsNone(listed["items"][0]["source_order"])
        self.assertEqual(listed["stats"], {"total": 1, proteins.SOURCE_ORDER: 0, proteins.SOURCE_HISTORY: 1})
        self.assertEqual(self._names(second["id"]), ["A2"])

    def test_protein_query_shows_using_orders_and_filters_by_order(self):
        first = self._order()
        second = self._order()
        self._history("OLD1", "VH-OLD")
        proteins.import_proteins(self.db, first["id"], _rows(("A1", "H1", None), ("OLD1", "VH-OLD", None)))
        proteins.import_proteins(self.db, second["id"], _rows(("A1", "H1", None)))

        listed = proteins.list_proteins(self.db)
        self.assertEqual(listed["stats"], {"total": 2, proteins.SOURCE_ORDER: 1, proteins.SOURCE_HISTORY: 1})
        by_name = {item["protein_name"]: item for item in listed["items"]}
        self.assertEqual(by_name["A1"]["orders"], [first["transfection_order_id"], second["transfection_order_id"]])
        history = proteins.list_proteins(self.db, {"source": proteins.SOURCE_HISTORY})
        self.assertEqual([item["protein_name"] for item in history["items"]], ["OLD1"])
        self.assertEqual(history["stats"]["total"], 2)
        by_order = proteins.list_proteins(self.db, {"order_code": second["transfection_order_id"].lower()})
        self.assertEqual([item["protein_name"] for item in by_order["items"]], ["A1"])
        found = service.get_list(self.db, {"protein_name": "OLD"})
        self.assertEqual([item["id"] for item in found["items"]], [first["id"]])

        output, _ = proteins.export_workbook(self.db, {"protein_name": "A1"})
        rows = list(load_workbook(output, read_only=True).active.iter_rows(values_only=True))
        self.assertEqual(rows[0], proteins.EXPORT_HEADERS)
        self.assertEqual(rows[1][:8], ("A1", "H1", None, None, None, None, first["transfection_order_id"],
                                       f"{first['transfection_order_id']}、{second['transfection_order_id']}"))

    def _target(self, external_id, snum, name):
        self.db.add(Target(external_id=external_id, snum=snum, name=name))
        self.db.commit()

    def _protein(self, name):
        return next(item for item in proteins.list_proteins(self.db)["items"] if item["protein_name"] == name)

    def test_protein_targets_follow_first_filled_order(self):
        self._target(1, "T1", "PD-1")
        self._target(2, "T2", "CTLA4")
        first = self._order()
        second = self._order(target_name="PDCD1", target_codes=["T1"], mouse_strain="RL")
        self._history("OLD1", "VH-OLD")
        proteins.import_proteins(self.db, first["id"], _rows(("A1", "H1", None), ("OLD1", "VH-OLD", None)))
        self.assertEqual(
            {key: self._protein("A1")[key] for key in service.PROTEIN_SYNC_FIELDS},
            {"target_name": None, "target_codes": [], "mouse_strain": None},
        )

        proteins.import_proteins(self.db, second["id"], _rows(("A1", "H1", None)))
        a1 = self._protein("A1")
        self.assertEqual((a1["target_name"], a1["target_codes"], a1["mouse_strain"]), ("PD-1", ["T1"], "RL"))

        service.save(self.db, {"id": first["id"], "target_name": "双抗", "target_codes": ["T1", "T2"]})
        a1 = self._protein("A1")
        self.assertEqual((a1["target_name"], a1["target_codes"], a1["mouse_strain"]), ("PD-1&CTLA4", ["T1", "T2"], "RL"))
        self.assertEqual(self._protein("OLD1")["target_codes"], ["T1", "T2"])

        service.batch_save(self.db, [{"id": first["id"], "target_name": "新靶点", "target_codes": [], "mouse_strain": "RN"}])
        a1 = self._protein("A1")
        self.assertEqual((a1["target_name"], a1["target_codes"], a1["mouse_strain"]), ("新靶点", [], "RN"))

        service.delete_order(self.db, first["id"])
        a1 = self._protein("A1")
        self.assertEqual((a1["target_name"], a1["target_codes"], a1["mouse_strain"]), ("PD-1", ["T1"], "RL"))
        filtered = proteins.list_proteins(self.db, {"field_filters": [{"field": "target_name", "values": ["PD-1"]}]})
        self.assertEqual([item["protein_name"] for item in filtered["items"]], ["A1"])

    def test_list_stats_by_status_ignore_status_filter(self):
        self._order()
        self._order(transfected_on="2026-11-10")
        listed = service.get_list(self.db, {"status": service.STATUS_RUNNING})
        self.assertEqual(listed["total"], 1)
        self.assertEqual(listed["stats"][service.STATUS_PENDING], 1)
        self.assertEqual(listed["stats"][service.STATUS_RUNNING], 1)

    def test_library_plate_order_hands_off_once(self):
        library = self._library()
        created = service.handoff_from_library(self.db, library["id"], created_by="王五")
        self.assertEqual(created["transfection_type"], service.TYPE_PCR)
        self.assertEqual(created["source_library_order_id"], library["library_order_id"])
        self.assertEqual(
            (created["project_code"], created["study_type"], created["pm"], created["mouse_strain"], created["priority"]),
            ("P1", "抗体发现", "李四", "RL", "加急"),
        )
        self.assertEqual(
            (created["target_name"], created["target_codes"], created["plate_nos"]),
            ("PD1", ["T1"], ["B01", "B02"]),
        )
        with self.assertRaisesRegex(ValueError, f"已交接为转染工单 {created['transfection_order_id']}"):
            service.handoff_from_library(self.db, library["id"])
        with self.assertRaisesRegex(ValueError, f"已交接为转染工单 {created['transfection_order_id']}，不能删除"):
            library_service.delete_order(self.db, library["id"])

    def test_library_handoff_only_takes_live_plate_orders_in_scope(self):
        pooled = self._library(build_type=library_service.BUILD_POOLED_BCR, plate_nos=[])
        with self.assertRaisesRegex(ValueError, "只有单细胞孔板"):
            service.handoff_from_library(self.db, pooled["id"])
        cancelled = self._library(status=library_service.STATUS_CANCELLED)
        with self.assertRaisesRegex(ValueError, "已取消"):
            service.handoff_from_library(self.db, cancelled["id"])
        with self.assertRaises(NotFoundError):
            service.handoff_from_library(self.db, pooled["id"], scope=frozenset({library_service.BUILD_PLATE}))

    def test_pcr_handoff_copies_instrument_on_and_save_cannot_change_it(self):
        dated = self._library(instrument_on="2026-12-08")
        created = service.handoff_from_library(self.db, dated["id"], created_by="王五")
        self.assertEqual(created["transfection_type"], service.TYPE_PCR)
        self.assertEqual(created["instrument_on"], "2026-12-08")

        library_row = self.db.get(MolecularLibraryOrder, dated["id"])
        library_row.instrument_on = date(2026, 12, 1)
        self.db.commit()
        listed = service.get_list(self.db, {"transfection_order_id": created["transfection_order_id"]})
        self.assertEqual(listed["items"][0]["instrument_on"], "2026-12-08")

        saved = service.save(self.db, {"id": created["id"], "instrument_on": "2026-01-01", "remark": "只改备注"})
        self.assertEqual(saved["instrument_on"], "2026-12-08")
        self.assertEqual(saved["remark"], "只改备注")
        batched = service.batch_save(self.db, [{"id": created["id"], "instrument_on": "2026-02-02"}])
        self.assertEqual(batched["items"][0]["instrument_on"], "2026-12-08")

        empty = service.handoff_from_library(self.db, self._library()["id"])
        self.assertIsNone(empty["instrument_on"])

        plasmid = self._order(instrument_on="2026-03-03")
        self.assertIsNone(plasmid["instrument_on"])
        ignored = service.save(self.db, {"id": plasmid["id"], "instrument_on": "2026-03-04"})
        self.assertIsNone(ignored["instrument_on"])

        output, _filename = service.export_list_workbook(
            self.db, {"transfection_order_id": created["transfection_order_id"]}
        )
        rows = list(load_workbook(output, read_only=True).active.iter_rows(values_only=True))
        headers = list(rows[0])
        self.assertIn("上机日期", headers)
        self.assertEqual(rows[1][headers.index("上机日期")], "2026-12-08")

    def test_pcr_handoff_copies_source_discovery_id_and_save_cannot_change_it(self):
        library = self._library()
        library_row = self.db.get(MolecularLibraryOrder, library["id"])
        library_row.source_discovery_id = "DSC-261107-VHMD"
        self.db.commit()
        created = service.handoff_from_library(self.db, library["id"], created_by="王五")
        self.assertEqual(created["transfection_type"], service.TYPE_PCR)
        self.assertEqual(created["source_discovery_id"], "DSC-261107-VHMD")

        library_row.source_discovery_id = "DSC-261201-OTHER"
        self.db.commit()
        listed = service.get_list(self.db, {"transfection_order_id": created["transfection_order_id"]})
        self.assertEqual(listed["items"][0]["source_discovery_id"], "DSC-261107-VHMD")

        saved = service.save(self.db, {
            "id": created["id"],
            "source_discovery_id": "DSC-HACK",
            "remark": "只改备注",
        })
        self.assertEqual(saved["source_discovery_id"], "DSC-261107-VHMD")
        self.assertEqual(saved["remark"], "只改备注")
        batched = service.batch_save(self.db, [{"id": created["id"], "source_discovery_id": "DSC-BATCH"}])
        self.assertEqual(batched["items"][0]["source_discovery_id"], "DSC-261107-VHMD")

        empty = service.handoff_from_library(self.db, self._library()["id"])
        self.assertIsNone(empty["source_discovery_id"])

        plasmid = self._order(source_discovery_id="DSC-PLASMID")
        self.assertEqual(plasmid["transfection_type"], service.TYPE_PLASMID)
        self.assertIsNone(plasmid["source_discovery_id"])
        ignored = service.save(self.db, {"id": plasmid["id"], "source_discovery_id": "DSC-NOPE"})
        self.assertIsNone(ignored["source_discovery_id"])

        self_pcr = self._order(transfection_type=service.TYPE_PCR, source_discovery_id="DSC-SELF")
        self.assertIsNone(self_pcr["source_discovery_id"])

    def test_synthesis_handoff_creates_internal_row_waiting_for_assay(self):
        order = self._done_order(
            study_type="抗体发现",
            priority="加急",
            synthetic_date="2026-11-01",
            arrival_date="2026-11-02",
        )
        result = service.handoff_to_synthesis(self.db, order["id"], created_by="王五")
        synthesis = self.db.query(DiscoverySynthesisOrder).one()
        self.assertEqual(result["synthesis_order_id"], synthesis.synthesis_order_id)
        self.assertEqual(result["order"]["synthesis_order_id"], synthesis.synthesis_order_id)
        self.assertEqual(synthesis.order_no, order["transfection_order_id"])
        self.assertEqual(
            (synthesis.order_kind, synthesis.supply_mode, synthesis.status, synthesis.synthetic_corp),
            ("常规合成", "内部转染", "待检测", "内部"),
        )
        self.assertEqual((synthesis.synthetic_count, synthesis.arrival_count), (2, 2))
        self.assertEqual((str(synthesis.synthetic_date), str(synthesis.arrival_date)), ("2026-11-10", "2026-11-14"))
        self.assertEqual(
            (synthesis.project_code, synthesis.study_type, synthesis.pm, synthesis.mouse_strain, synthesis.priority),
            ("P9", "抗体发现", "李四", "RN", "加急"),
        )
        self.assertEqual((synthesis.target_name, synthesis.target_codes), ("PD1", ["T1"]))

        with self.assertRaisesRegex(ValueError, f"已交接到合成与验证 {synthesis.synthesis_order_id}"):
            service.handoff_to_synthesis(self.db, order["id"])
        self.db.rollback()
        with self.assertRaisesRegex(ValueError, "不能再改状态"):
            service.save(self.db, {"id": order["id"], "status": service.STATUS_CANCELLED})
        self.db.rollback()
        with self.assertRaisesRegex(ValueError, "不能再改完成日期"):
            service.batch_save(self.db, [{"id": order["id"], "finished_on": "2026-11-15"}])
        self.db.rollback()
        self.assertEqual(service.save(self.db, {"id": order["id"], "remark": "已送检"})["remark"], "已送检")
        with self.assertRaisesRegex(ValueError, "蛋白清单不能再改"):
            proteins.import_proteins(self.db, order["id"], _rows(("A1", "H1", "L1")))
        self.db.rollback()
        with self.assertRaisesRegex(ValueError, "蛋白清单不能再改"):
            proteins.clear_proteins(self.db, order["id"])
        self.db.rollback()
        with self.assertRaisesRegex(ValueError, "不能删除"):
            service.delete_order(self.db, order["id"])

    def test_synthesis_order_no_from_transfection_is_handoff_only(self):
        order = self._done_order()
        synthesis_id = service.handoff_to_synthesis(self.db, order["id"])["synthesis_order_id"]
        synthesis = self.db.query(DiscoverySynthesisOrder).one()
        for value in ("CN001", ""):
            with self.assertRaisesRegex(ValueError, "转染工单号，不能修改"):
                synthesis_service.save(self.db, {"id": synthesis.id, "order_no": value})
            self.db.rollback()
        with self.assertRaisesRegex(ValueError, "只能由转染与表达交接写入"):
            synthesis_service.save(self.db, {"order_kind": "常规合成", "order_no": "trf-261117-abcdef"})
        self.db.rollback()
        self.assertEqual(synthesis_service.save(self.db, {"id": synthesis.id, "remark": "已送检"})["remark"], "已送检")

        self.db.delete(self.db.get(DiscoverySynthesisOrder, synthesis.id))
        self.db.commit()
        self.assertIsNone(service.get_list(self.db, {})["items"][0]["synthesis_order_id"])
        self.assertNotEqual(service.handoff_to_synthesis(self.db, order["id"])["synthesis_order_id"], synthesis_id)

    def test_synthesis_handoff_needs_finished_order_with_proteins_and_required_fields(self):
        pending = self._order(pm="李四", mouse_strain="RN", target_name="PD1")
        with self.assertRaisesRegex(ValueError, "请先导入转染蛋白"):
            service.handoff_to_synthesis(self.db, pending["id"])
        self.db.rollback()
        empty = self._order(
            pm="李四", mouse_strain="RN", target_name="PD1", transfected_on="2026-11-10", finished_on="2026-11-11"
        )
        with self.assertRaisesRegex(ValueError, "请先导入转染蛋白"):
            service.handoff_to_synthesis(self.db, empty["id"])
        self.db.rollback()
        missing = self._done_order(pm="", mouse_strain="")
        with self.assertRaisesRegex(ValueError, "请先填写必填项：小鼠品系、PM"):
            service.handoff_to_synthesis(self.db, missing["id"])
        self.db.rollback()
        self.assertEqual(self.db.query(DiscoverySynthesisOrder).count(), 0)

    def test_group_a_source_reused_on_handoff_and_detection_remark_is_separate(self):
        source = DiscoverySynthesisOrder(
            synthesis_order_id="SYN-A",
            status="待转染",
            priority="正常",
            order_kind="改造",
            supply_mode="合成到货",
            order_no="CN-KEEP",
            remark="合成备注",
            project_code="P9",
            target_name="PD1",
            pm="李四",
            mouse_strain="RN",
        )
        self.db.add(source)
        self.db.commit()
        self.db.refresh(source)
        order = self._order(
            project_code="P9",
            pm="李四",
            mouse_strain="RN",
            target_name="PD1",
            remark="转染备注",
            detection_remark="检测\n备注",
        )
        self.db.add(MolecularGroupAOrder(
            group_a_order_id="AGR-261209-TEST01",
            source_synthesis_order_id=source.id,
            transfection_order_id=order["transfection_order_id"],
            status="已交转染",
            detection_remark="检测\n备注",
        ))
        self.db.commit()
        kept = service.save(self.db, {"id": order["id"], "remark": "只改备注"})
        self.assertEqual(kept["remark"], "只改备注")
        self.assertEqual(kept["detection_remark"], "检测\n备注")
        typed = service.save(self.db, {"id": order["id"], "detection_remark": " 新\n备注 "})
        self.assertEqual(typed["detection_remark"], "新\n备注")
        self.assertEqual(typed["remark"], "只改备注")
        blanked = service.save(self.db, {"id": order["id"], "detection_remark": " \n "})
        self.assertIsNone(blanked["detection_remark"])
        self.assertEqual(blanked["remark"], "只改备注")
        restored = service.save(self.db, {"id": order["id"], "detection_remark": "新\n备注"})
        self.assertEqual(restored["detection_remark"], "新\n备注")
        with self.assertRaisesRegex(ValueError, "1000"):
            service.save(self.db, {"id": order["id"], "detection_remark": "字" * 1001})
        self.db.rollback()
        self.assertEqual(self.db.get(MolecularTransfectionOrder, order["id"]).detection_remark, "新\n备注")

        running = service.save(self.db, {"id": order["id"], "transfected_on": "2026-11-10"})
        self.assertEqual(running["status"], service.STATUS_RUNNING)
        self.db.refresh(source)
        self.assertEqual(source.status, "转染中")
        self.assertEqual(source.order_no, "CN-KEEP")
        self.assertEqual(source.remark, "合成备注")
        checkout = service.save(self.db, {"id": order["id"], "status": service.STATUS_AWAIT_CHECKOUT})
        self.assertEqual(checkout["status"], service.STATUS_AWAIT_CHECKOUT)
        self.db.refresh(source)
        self.assertEqual(source.status, "转染中")
        finished = service.save(self.db, {"id": order["id"], "status": service.STATUS_DONE, "finished_on": "2026-11-14"})
        self.assertEqual(finished["status"], service.STATUS_DONE)
        self.db.refresh(source)
        self.assertEqual(source.status, "转染中")

        proteins.import_proteins(self.db, order["id"], _rows(("A1", "H1", "L1")))
        before = self.db.query(DiscoverySynthesisOrder).count()
        handed = service.handoff_to_synthesis(self.db, order["id"])
        self.assertEqual(handed["synthesis_order_id"], "SYN-A")
        self.assertEqual(handed["order"]["status"], service.STATUS_DONE)
        self.assertEqual(self.db.query(DiscoverySynthesisOrder).count(), before)
        self.db.refresh(source)
        self.assertEqual(source.status, "待检测")
        self.assertEqual(source.order_no, "CN-KEEP")
        self.assertEqual(source.order_kind, "改造")
        self.assertEqual(source.remark, "合成备注")
        self.assertEqual(source.supply_mode, "内部转染")
        self.assertEqual((source.synthetic_count, source.arrival_count), (1, 1))
        self.assertEqual((str(source.synthetic_date), str(source.arrival_date)), ("2026-11-10", "2026-11-14"))
        self.assertIsNone(source.assay_only)
        self.assertEqual((source.affinity_status, source.flow_status), ("亲和力待检测", "流式待检测"))
        self.assertEqual(handed["order"]["synthesis_order_id"], "SYN-A")
        with self.assertRaisesRegex(ValueError, "不能再改状态"):
            service.save(self.db, {"id": order["id"], "status": service.STATUS_RUNNING})
        self.db.rollback()
        self.assertGreater(
            self.db.query(SynthesisSupernatantWell).filter_by(order_no=order["transfection_order_id"]).count(),
            0,
        )
        with self.assertRaisesRegex(ValueError, "已交接到合成与验证 SYN-A"):
            service.handoff_to_synthesis(self.db, order["id"])
        self.db.rollback()

        other = self._done_order()
        created = service.handoff_to_synthesis(self.db, other["id"])
        self.assertNotEqual(created["synthesis_order_id"], "SYN-A")
        self.assertEqual(
            self.db.query(DiscoverySynthesisOrder).filter_by(order_no=other["transfection_order_id"]).count(),
            1,
        )

    def test_detection_remark_assigns_assay_only_by_phrase(self):
        def handed(remark):
            order = self._done_order(detection_remark=remark, remark="只检测流式")
            service.handoff_to_synthesis(self.db, order["id"])
            return self.db.query(DiscoverySynthesisOrder).filter_by(order_no=order["transfection_order_id"]).one()

        for text in (
            "  只检测流式  ",
            "只检测流式。",
            "只检测流式，加亲和力",
            "只检流式",
            "检测流式",
            "只检流式，不检测亲和力",
        ):
            flow = handed(text)
            self.assertEqual((flow.assay_only, flow.status, flow.flow_status), ("流式", "待检测", "流式待检测"), text)
            self.assertIsNone(flow.affinity_status, text)
        for text in ("只检测亲和力", "只检亲和力", "检测亲和力", "不检测流式，只检测亲和力"):
            affinity = handed(text)
            self.assertEqual(
                (affinity.assay_only, affinity.status, affinity.affinity_status),
                ("亲和力", "待检测", "亲和力待检测"),
                text,
            )
            self.assertIsNone(affinity.flow_status, text)
        for text in (
            "只检测流式\n只检测亲和力",
            "检测流式，检测亲和力",
            "不检测流式",
            "不要检测流式",
            "不用检测流式",
            "未检测流式",
            "非检测流式",
            "不只检测流式",
            "无需检测亲和力",
            "无须检测亲和力",
            "流式",
            "亲和力",
            None,
        ):
            row = handed(text)
            self.assertIsNone(row.assay_only, text)
            self.assertEqual((row.affinity_status, row.flow_status), ("亲和力待检测", "流式待检测"), text)
        secreted = self._done_order(detection_remark="只检测流式", target_type="分泌型")
        service.handoff_to_synthesis(self.db, secreted["id"])
        secreted_row = self.db.query(DiscoverySynthesisOrder).filter_by(
            order_no=secreted["transfection_order_id"]
        ).one()
        self.assertEqual(secreted_row.assay_only, "流式")
        self.assertEqual(secreted_row.flow_status, "流式不适用")
        self.assertEqual(secreted_row.affinity_status, "亲和力待检测")

        source = DiscoverySynthesisOrder(
            synthesis_order_id="SYN-ONLY",
            status="待转染",
            priority="正常",
            order_kind="改造",
            supply_mode="合成到货",
            order_no="CN-ONLY",
            target_type="I型跨膜",
        )
        self.db.add(source)
        self.db.commit()
        self.db.refresh(source)
        linked = self._done_order(detection_remark="只检测亲和力", remark="原来的备注")
        self.db.add(MolecularGroupAOrder(
            group_a_order_id="AGR-261209-ONLY01",
            source_synthesis_order_id=source.id,
            transfection_order_id=linked["transfection_order_id"],
            status="已交转染",
        ))
        self.db.commit()
        before = self.db.query(DiscoverySynthesisOrder).count()
        reused = service.handoff_to_synthesis(self.db, linked["id"])
        self.assertEqual(reused["synthesis_order_id"], "SYN-ONLY")
        self.assertEqual(self.db.query(DiscoverySynthesisOrder).count(), before)
        self.db.refresh(source)
        self.assertEqual(source.status, "待检测")
        self.assertEqual(source.order_no, "CN-ONLY")
        self.assertEqual(source.order_kind, "改造")
        self.assertEqual(source.assay_only, "亲和力")
        self.assertIsNone(source.flow_status)
        self.assertEqual(source.affinity_status, "亲和力待检测")
        self.assertIsNone(source.remark)
        self.assertEqual(source.target_type, "I型跨膜")
        self.assertEqual(source.project_code, "P9")
        self.assertEqual(source.supply_mode, "内部转染")
        self.assertEqual((source.synthetic_count, source.arrival_count), (2, 2))
        self.assertEqual((str(source.synthetic_date), str(source.arrival_date)), ("2026-11-10", "2026-11-14"))

    def test_plasmid_autofill_fields_override_and_handoff(self):
        self.db.add(Target(external_id=10, snum="T10", name="PD-L1", structural_properties="单次跨膜"))
        self.db.commit()

        order = self._order(
            target_name="PD-L1",
            target_codes=["T10"],
            mouse_strain="RN",
            synthesis_code="SC-2026-01",
            batch_label="批次A",
            order_sender="杨静",
            pm="李四",
            transfected_on="2026-11-10",
            finished_on="2026-11-14",
        )
        self.assertEqual(order["supply_mode"], "内部转染")
        self.assertEqual(order["target_type"], "单次跨膜")
        self.assertIsNone(order["synthetic_count"])

        # 导入转染表自动回填合成个数
        imported = proteins.import_proteins(self.db, order["id"], _rows(("P1", "H1", "L1"), ("P2", "H2", None)))
        self.assertEqual(imported["order"]["protein_count"], 2)
        self.assertEqual(imported["order"]["synthetic_count"], 2)

        # 支持手动覆盖靶点类型、合成个数、供应方式
        edited = service.save(
            self.db,
            {"id": order["id"], "target_type": "分泌型", "synthetic_count": 5, "supply_mode": "改亚型"},
        )
        self.assertEqual((edited["target_type"], edited["synthetic_count"], edited["supply_mode"]), ("分泌型", 5, "改亚型"))

        # 质粒交接：订单号仍是转染工单号；个数用蛋白数；日期用转染、完成；供应方式固定内部转染
        service.handoff_to_synthesis(self.db, order["id"], created_by="王五")
        synthesis = self.db.query(DiscoverySynthesisOrder).one()
        self.assertEqual(synthesis.order_no, order["transfection_order_id"])
        self.assertEqual(synthesis.synthesis_code, "SC-2026-01")
        self.assertEqual(synthesis.batch_label, "批次A")
        self.assertEqual(synthesis.order_sender, "杨静")
        self.assertEqual(synthesis.target_type, "分泌型")
        self.assertEqual((synthesis.synthetic_count, synthesis.arrival_count), (2, 2))
        self.assertEqual(synthesis.supply_mode, "内部转染")
        self.assertEqual((str(synthesis.synthetic_date), str(synthesis.arrival_date)), ("2026-11-10", "2026-11-14"))

        # 清空蛋白清单时清空合成个数
        other = self._order(target_name="PD-L1", target_codes=["T10"])
        proteins.import_proteins(self.db, other["id"], _rows(("P3", "H3", None)))
        cleared = proteins.clear_proteins(self.db, other["id"])
        self.assertIsNone(cleared["order"]["synthetic_count"])

    def _well(self, sample_name, order_no, plate_no="P1", well_no="A01"):
        self.db.add(SynthesisSupernatantWell(
            order_no=order_no,
            corp_name="擎科",
            plate_no=plate_no,
            well_no=well_no,
            sample_name=sample_name,
        ))
        self.db.commit()

    def test_plasmid_import_fills_blank_source_fields_and_keeps_manual_values(self):
        self.db.add(Target(external_id=19, snum="T9", name="CD19", structural_properties="单次跨膜"))
        self.db.commit()
        self._synthesis(
            synthesis_order_id="SYN-SRC",
            order_no=" CN-9 ",
            target_name="CD19",
            target_codes=["T9"],
            target_type="分泌型",
            mouse_strain="RL",
            synthesis_code="SC-9",
            batch_label="批次九",
            order_sender="杨静",
            pm="王五",
            synthetic_count=99,
            synthetic_date="2026-01-01",
            arrival_date="2026-01-02",
        )
        self._well(" Ab1 ", " CN-9 ", well_no="A01")
        self._well("Ab2", "CN-9", well_no="B01")
        order = self._order(target_name="手填靶点", pm="手填PM", mouse_strain="RN")
        imported = proteins.import_proteins(
            self.db, order["id"], _rows(("Ab1", "H1", "L1"), ("Ab2", "H2", None), ("Nope", "H3", "L3"))
        )
        row = imported["order"]
        self.assertEqual(row["source_order_no"], "CN-9")
        self.assertEqual(row["target_name"], "手填靶点")
        self.assertEqual(row["pm"], "手填PM")
        self.assertEqual(row["mouse_strain"], "RN")
        self.assertEqual(row["synthesis_code"], "SC-9")
        self.assertEqual(row["batch_label"], "批次九")
        self.assertEqual(row["order_sender"], "杨静")
        self.assertEqual(row["target_codes"], ["T9"])
        self.assertEqual(row["target_type"], "单次跨膜")
        self.assertEqual(row["synthetic_count"], 3)
        self.assertIsNone(row["synthetic_date"])
        self.assertIsNone(row["arrival_date"])
        self.assertEqual(row["supply_mode"], "内部转染")

        edited = service.save(self.db, {"id": order["id"], "source_order_no": " CN-MANUAL "})
        self.assertEqual(edited["source_order_no"], "CN-MANUAL")
        service.save(self.db, {
            "id": order["id"],
            "transfected_on": "2026-11-10",
            "finished_on": "2026-11-14",
            "synthetic_count": 8,
            "supply_mode": "改亚型",
            "synthetic_date": "2026-08-01",
            "arrival_date": "2026-08-02",
        })
        service.handoff_to_synthesis(self.db, order["id"])
        synthesis = self.db.query(DiscoverySynthesisOrder).filter_by(order_no=order["transfection_order_id"]).one()
        self.assertEqual(synthesis.order_no, order["transfection_order_id"])
        self.assertNotEqual(synthesis.order_no, "CN-MANUAL")
        self.assertEqual((synthesis.synthetic_count, synthesis.arrival_count), (3, 3))
        self.assertEqual(synthesis.supply_mode, "内部转染")
        self.assertEqual((str(synthesis.synthetic_date), str(synthesis.arrival_date)), ("2026-11-10", "2026-11-14"))
        self.assertEqual(synthesis.target_name, "手填靶点")
        self.assertEqual(synthesis.target_codes, ["T9"])
        self.assertEqual(synthesis.synthesis_code, "SC-9")

    def test_plasmid_import_skips_fill_when_proteins_match_different_orders(self):
        self._synthesis(
            synthesis_order_id="SYN-1", order_no="CN-1", target_name="靶点一",
            target_codes=["T1"], mouse_strain="RN", synthesis_code="S1",
            batch_label="批次一", order_sender="甲", pm="乙",
        )
        self._synthesis(
            synthesis_order_id="SYN-2", order_no="CN-2", target_name="靶点二",
            target_codes=["T2"], mouse_strain="RL", synthesis_code="S2",
            batch_label="批次二", order_sender="丙", pm="丁",
        )
        self._well("Ab1", "CN-1", well_no="A01")
        self._well("Ab2", "CN-2", plate_no="P2", well_no="A01")
        order = self._order(target_name="保留")
        imported = proteins.import_proteins(self.db, order["id"], _rows(("Ab1", "H1", "L1"), ("Ab2", "H2", None)))
        row = imported["order"]
        self.assertIsNone(row["source_order_no"])
        self.assertEqual(row["target_name"], "保留")
        self.assertEqual(row["target_codes"], [])
        self.assertIsNone(row["mouse_strain"])
        self.assertIsNone(row["synthesis_code"])
        self.assertIsNone(row["batch_label"])
        self.assertIsNone(row["order_sender"])
        self.assertIsNone(row["pm"])

        same = self._order()
        self._well("Ab1", "CN-2", plate_no="P3", well_no="A02")
        split = proteins.import_proteins(self.db, same["id"], _rows(("Ab1", "H1", "L1")))
        self.assertIsNone(split["order"]["source_order_no"])
        self.assertIsNone(split["order"]["target_name"])

        self._synthesis(
            synthesis_order_id="SYN-CASE", order_no="CN-CASE", target_name="大小写",
            target_codes=["T1"], mouse_strain="RN", synthesis_code="S-CASE", pm="戊",
        )
        self._well("cd19-ab", "CN-CASE", plate_no="P9", well_no="A01")
        cased = self._order()
        missed = proteins.import_proteins(self.db, cased["id"], _rows(("Cd19-Ab", "Hx", "Lx")))
        self.assertIsNone(missed["order"]["source_order_no"])
        self.assertIsNone(missed["order"]["target_name"])
        self.assertEqual(missed["total"], 1)

    def test_pcr_import_does_not_fill_source_order_and_handoff_keeps_synthetic_dates(self):
        self._synthesis(
            synthesis_order_id="SYN-PCR",
            order_no="CN-PCR",
            target_name="不该带出",
            target_codes=["T1"],
            mouse_strain="RL",
            synthesis_code="SC-PCR",
            batch_label="批次PCR",
            order_sender="杨静",
            pm="王五",
        )
        self._well("Ab1", "CN-PCR")
        order = self._order(
            transfection_type=service.TYPE_PCR,
            project_code="P9",
            pm="李四",
            mouse_strain="RN",
            target_name="PD1",
            target_codes=["T1"],
            transfected_on="2026-11-10",
            finished_on="2026-11-14",
        )
        imported = proteins.import_proteins(self.db, order["id"], _rows(("Ab1", "H1", "L1"), ("Ab2", "H2", None)))
        self.assertIsNone(imported["order"]["source_order_no"])
        self.assertIsNone(imported["order"]["synthesis_code"])
        self.assertEqual(imported["order"]["target_name"], "PD1")
        self.assertEqual(imported["order"]["pm"], "李四")
        dated = service.save(self.db, {
            "id": order["id"],
            "synthetic_count": 5,
            "synthetic_date": "2026-11-01",
            "arrival_date": "2026-11-02",
            "supply_mode": "改亚型",
        })
        self.assertEqual(dated["status"], service.STATUS_AWAIT_HANDOFF)
        with self.assertRaisesRegex(ValueError, "检测与合成"):
            service.handoff_to_synthesis(self.db, order["id"])
        self.db.rollback()
        handed = service.handoff_to_detection(self.db, order["id"])
        self.assertEqual(handed["order"]["status"], service.STATUS_DONE)
        self.assertEqual(
            self.db.query(DiscoverySynthesisOrder).filter_by(order_no=order["transfection_order_id"]).count(),
            0,
        )
        self.assertEqual(
            self.db.query(SynthesisSupernatantWell).filter_by(order_no=order["transfection_order_id"]).count(),
            0,
        )
        self.assertEqual(self.db.query(MolecularDetectionOrder).filter_by(source_transfection_id=order["id"]).count(), 1)

    def _synthesis(self, **fields):
        row = DiscoverySynthesisOrder(
            synthesis_order_id=fields.pop("synthesis_order_id"),
            status=fields.pop("status", "待检测"),
            priority="正常",
            order_kind="常规合成",
            supply_mode=fields.pop("supply_mode", "合成到货"),
            **fields,
        )
        self.db.add(row)
        self.db.commit()
        self.db.refresh(row)
        return row

    def test_synthesis_code_autofill_unique_blank_only_and_handoff_dates(self):
        self.db.add(Target(external_id=11, snum="T11", name="HER2", structural_properties="单次跨膜"))
        self.db.commit()
        self._synthesis(
            synthesis_order_id="SYN-A",
            synthesis_code="CODE-1",
            order_no="CN-1",
            target_name="不应覆盖",
            target_codes=["T11"],
            target_type="分泌型",
            synthetic_count=7,
            synthetic_date="2026-10-01",
            arrival_date="2026-10-02",
        )
        self._synthesis(
            synthesis_order_id="SYN-B",
            synthesis_code="CODE-2",
            order_no="CN-2",
            target_name="另一条",
            target_codes=["T11"],
            target_type=None,
            synthetic_count=9,
            synthetic_date="2026-09-01",
            arrival_date="2026-09-02",
        )

        order = self._order(target_name="保留名称", mouse_strain="RN", pm="李四")
        saved = service.save(self.db, {"id": order["id"], "synthesis_code": " CODE-1 "})
        self.assertEqual(saved["synthesis_code"], "CODE-1")
        self.assertEqual(saved["target_codes"], ["T11"])
        self.assertEqual(saved["target_type"], "分泌型")
        self.assertEqual(saved["synthetic_count"], 7)
        self.assertEqual((saved["synthetic_date"], saved["arrival_date"]), ("2026-10-01", "2026-10-02"))
        self.assertEqual(saved["target_name"], "保留名称")
        self.assertEqual(saved["mouse_strain"], "RN")
        self.assertEqual(saved["supply_mode"], "内部转染")

        # 已有值不覆盖；手填优先
        kept = service.save(self.db, {"id": order["id"], "synthesis_code": "CODE-2", "synthetic_count": 3})
        self.assertEqual(kept["synthetic_count"], 3)
        self.assertEqual(kept["target_type"], "分泌型")
        self.assertEqual(kept["target_codes"], ["T11"])
        self.assertEqual(kept["arrival_date"], "2026-10-02")
        self.assertEqual(kept["synthetic_date"], "2026-10-01")
        self.assertEqual(kept["supply_mode"], "内部转染")

        # 类型两边都空时按靶点库推断，并且只补空字段
        blank_type = self._order()
        inferred = service.save(self.db, {"id": blank_type["id"], "synthesis_code": "CODE-2"})
        self.assertEqual(inferred["target_codes"], ["T11"])
        self.assertEqual(inferred["target_type"], "单次跨膜")
        self.assertEqual(inferred["synthetic_count"], 9)

        # 同一批里手填的编号不被带出覆盖
        pasted = self._order()
        batched = service.batch_save(self.db, [{
            "id": pasted["id"],
            "synthesis_code": "CODE-1",
            "target_codes": ["ZZ"],
            "synthetic_count": 4,
        }])
        item = batched["items"][0]
        self.assertEqual(item["target_codes"], ["ZZ"])
        self.assertIsNone(item["target_type"])
        self.assertEqual(item["synthetic_count"], 4)
        self.assertEqual(item["synthetic_date"], "2026-10-01")
        self.assertEqual(item["supply_mode"], "内部转染")

        # 多条、零条不写入、不拦下整批
        self._synthesis(synthesis_order_id="SYN-C1", synthesis_code="CODE-3", order_no="CN-3", target_codes=["T11"], synthetic_count=1)
        self._synthesis(synthesis_order_id="SYN-C2", synthesis_code="CODE-3", order_no="CN-4", target_codes=["T11"], synthetic_count=2)
        multi = service.batch_save(self.db, [
            {"id": order["id"], "synthesis_code": "CODE-3"},
            {"id": inferred["id"], "synthesis_code": "NO-SUCH"},
        ])
        by_id = {row["id"]: row for row in multi["items"]}
        self.assertEqual(by_id[order["id"]]["synthetic_count"], 3)
        self.assertEqual(by_id[order["id"]]["target_type"], "分泌型")
        self.assertEqual(by_id[order["id"]]["synthesis_code"], "CODE-3")
        self.assertEqual(by_id[inferred["id"]]["target_codes"], ["T11"])
        self.assertEqual(by_id[inferred["id"]]["synthetic_count"], 9)
        self.assertEqual(by_id[inferred["id"]]["synthesis_code"], "NO-SUCH")

        matches = service.synthesis_matches(self.db, " CODE-3 ")
        self.assertEqual(len(matches), 2)
        self.assertEqual(
            set(matches[0]),
            {
                "id", "synthesis_order_id", "order_no", "target_name", "target_codes",
                "target_type", "synthetic_count", "synthetic_date", "arrival_date",
            },
        )
        self.assertEqual(service.synthesis_matches(self.db, "  "), [])

        # 点选多条中的一条允许覆盖这五项；质粒交接日期用转染日期和完成日期
        chosen = service.save(self.db, {
            "id": order["id"],
            "target_codes": ["T11"],
            "target_type": "单次跨膜",
            "synthetic_count": 2,
            "synthetic_date": "2026-08-01",
            "arrival_date": "2026-08-02",
        })
        self.assertEqual((chosen["synthetic_date"], chosen["arrival_date"], chosen["target_name"]), ("2026-08-01", "2026-08-02", "保留名称"))
        proteins.import_proteins(self.db, order["id"], _rows(("P9", "H9", "L9")))
        service.save(self.db, {
            "id": order["id"],
            "transfected_on": "2026-11-10",
            "finished_on": "2026-11-14",
            "mouse_strain": "RN",
            "pm": "李四",
            "target_name": "保留名称",
        })
        service.handoff_to_synthesis(self.db, order["id"])
        synthesis = self.db.query(DiscoverySynthesisOrder).filter_by(order_no=order["transfection_order_id"]).one()
        self.assertEqual(synthesis.order_no, order["transfection_order_id"])
        self.assertEqual((str(synthesis.synthetic_date), str(synthesis.arrival_date)), ("2026-11-10", "2026-11-14"))
        self.assertEqual(synthesis.supply_mode, "内部转染")

    def _placed(self, order_id, fill_reserved=False):
        payload = plate_layout.preview(self.db, order_id, fill_reserved=fill_reserved)
        placed = []
        for plate in payload["plates"]:
            names = {
                well["label"]: well["name"]
                for row in plate["rows"]
                for well in row["wells"]
                if well["name"]
            }
            placed.append((plate["plate_no"], names))
        return payload, placed

    def _ready(self, rows, **fields):
        order = self._order(**{
            "project_code": "P9",
            "pm": "李四",
            "mouse_strain": "RN",
            "target_name": "CD19",
            "target_codes": ["T9"],
            "transfected_on": "2026-11-10",
            "finished_on": "2026-11-14",
            **fields,
        })
        return proteins.import_proteins(self.db, order["id"], rows)["order"]

    def test_skip_slots_leave_g12_h12_until_switch_on(self):
        class Protein:
            def __init__(self, name):
                self.protein_name = name

        plain = plate_layout.skip_wells([Protein(f"P{i}") for i in range(1, 96)], fill_reserved=False)
        self.assertEqual((plain[0].plate_no, plain[0].well_no, plain[0].sample_name), ("1", "A01", "P1"))
        self.assertEqual((plain[7].well_no, plain[8].well_no), ("H01", "A02"))
        self.assertEqual((plain[93].plate_no, plain[93].well_no, plain[93].sample_name), ("1", "F12", "P94"))
        self.assertEqual((plain[94].plate_no, plain[94].well_no, plain[94].sample_name), ("2", "A01", "P95"))
        self.assertFalse(any(item.plate_no == "1" and item.well_no in {"G12", "H12"} for item in plain))

        filled = plate_layout.skip_wells([Protein(f"P{i}") for i in range(1, 98)], fill_reserved=True)
        self.assertEqual((filled[94].plate_no, filled[94].well_no, filled[94].sample_name), ("1", "G12", "P95"))
        self.assertEqual((filled[95].plate_no, filled[95].well_no, filled[95].sample_name), ("1", "H12", "P96"))
        self.assertEqual((filled[96].plate_no, filled[96].well_no, filled[96].sample_name), ("2", "A01", "P97"))

    def test_plasmid_layout_exact_copies_wells_and_partial_does_not(self):
        self._synthesis(synthesis_order_id="SYN-LAYOUT", order_no="CN-9", target_name="CD19", target_codes=["T9"])
        self._well(" Ab1 ", "CN-9", plate_no="板A", well_no="H12")
        self._well("Ab2", "CN-9", plate_no="板A", well_no="C03")
        self._well("Ab3", "CN-9", plate_no="板B", well_no="A02")
        self.db.add(SynthesisSupernatantWell(
            order_no="CN-9", corp_name="擎科", sample_name="Ab0", not_synthesized=True,
        ))
        self.db.commit()

        exact = self._ready(_rows(("Ab1", "H1", "L1"), ("Ab2", "H2", None), ("Ab3", "H3", "L3")))
        self.assertEqual(exact["source_order_no"], "CN-9")
        payload, placed = self._placed(exact["id"], fill_reserved=True)
        self.assertEqual(payload["mode"], plate_layout.MODE_EXACT)
        self.assertFalse(payload["switch_enabled"])
        self.assertEqual(placed, [
            ("板A", {"H12": "Ab1", "C3": "Ab2"}),
            ("板B", {"A2": "Ab3"}),
        ])
        self.assertEqual(
            next(well["title"] for row in payload["plates"][0]["rows"] for well in row["wells"] if well["label"] == "H12"),
            "Ab1 · H1 · L1",
        )

        cleared = self.db.get(MolecularTransfectionOrder, exact["id"])
        cleared.source_order_no = None
        self.db.commit()
        payload, placed = self._placed(exact["id"])
        self.assertEqual(payload["mode"], plate_layout.MODE_SKIP)
        self.assertEqual(placed, [("1", {"A1": "Ab1", "B1": "Ab2", "C1": "Ab3"})])

        mixed = self._ready(_rows(("Ab1", "H1", "L1"), ("Ab2", "H2", None), ("Nope", "H4", "L4")))
        self.assertEqual(mixed["source_order_no"], "CN-9")
        payload, placed = self._placed(mixed["id"])
        self.assertEqual(payload["mode"], plate_layout.MODE_SKIP)
        self.assertTrue(payload["switch_enabled"])
        self.assertFalse(payload["fill_reserved"])
        self.assertEqual(placed, [("1", {"A1": "Ab1", "B1": "Ab2", "C1": "Nope"})])

        subset = self._ready(_rows(("Ab1", "H1", "L1")))
        self.assertEqual(subset["source_order_no"], "CN-9")
        _payload, placed = self._placed(subset["id"], fill_reserved=True)
        self.assertEqual(_payload["mode"], plate_layout.MODE_SKIP)
        self.assertEqual(placed, [("1", {"A1": "Ab1"})])

        self._well("Cd1", "CN-1", plate_no="P1", well_no="B02")
        self._well("Cd2", "CN-1", plate_no="P1", well_no="D04")
        self._well("Cd1", "CN-2", plate_no="P9", well_no="A01")
        split = self._ready(_rows(("Cd1", "Hx", "Lx"), ("Cd2", "Hy", None)))
        self.assertIsNone(split["source_order_no"])
        named = service.save(self.db, {"id": split["id"], "source_order_no": "CN-1"})
        self.assertEqual(named["source_order_no"], "CN-1")
        payload, placed = self._placed(split["id"])
        self.assertEqual(payload["mode"], plate_layout.MODE_EXACT)
        self.assertEqual(placed, [("P1", {"B2": "Cd1", "D4": "Cd2"})])
        service.save(self.db, {"id": split["id"], "source_order_no": "CN-2"})
        payload, placed = self._placed(split["id"])
        self.assertEqual(payload["mode"], plate_layout.MODE_SKIP)
        self.assertEqual(placed, [("1", {"A1": "Cd1", "B1": "Cd2"})])

    def test_plasmid_layout_strips_trailing_h1_suffix_before_exact_match(self):
        base = "20R086_RNBK01AAROEG"
        full = f"{base}_h1$0"
        self._synthesis(synthesis_order_id="SYN-SUFFIX", order_no="CN-SUF", target_name="CD19", target_codes=["T9"])
        self._well(f" {base} ", "CN-SUF", plate_no="板A", well_no="H12")
        self._well("Ab2", "CN-SUF", plate_no="板A", well_no="C03")
        self.db.add(SynthesisSupernatantWell(
            order_no="CN-SUF", corp_name="擎科", sample_name="未合成", not_synthesized=True, plate_no="板A", well_no="A01",
        ))
        self.db.commit()

        exact = self._ready(_rows((full, "H1", "L1"), ("Ab2_h1$0", "H2", None)))
        self.assertIsNone(exact["source_order_no"])
        service.save(self.db, {"id": exact["id"], "source_order_no": "CN-SUF"})
        payload, placed = self._placed(exact["id"], fill_reserved=True)
        self.assertEqual(payload["mode"], plate_layout.MODE_EXACT)
        self.assertFalse(payload["switch_enabled"])
        self.assertEqual(placed, [("板A", {"H12": full, "C3": "Ab2_h1$0"})])
        self.assertEqual(
            next(well["title"] for row in payload["plates"][0]["rows"] for well in row["wells"] if well["label"] == "H12"),
            f"{full} · H1 · L1",
        )

        partial = self._ready(_rows((full, "H1", "L1"), ("Nope", "H4", "L4")))
        service.save(self.db, {"id": partial["id"], "source_order_no": "CN-SUF"})
        payload, placed = self._placed(partial["id"], fill_reserved=True)
        self.assertEqual(payload["mode"], plate_layout.MODE_SKIP)
        self.assertEqual(placed, [("1", {"A1": full, "B1": "Nope"})])
        self.assertNotIn("G12", placed[0][1])
        self.assertNotIn("H12", placed[0][1])

        middle = self._ready(_rows((f"{base}_h1$0X", "H1", "L1"), ("Ab2", "H2", None)))
        service.save(self.db, {"id": middle["id"], "source_order_no": "CN-SUF"})
        payload, placed = self._placed(middle["id"])
        self.assertEqual(payload["mode"], plate_layout.MODE_SKIP)
        self.assertEqual(placed, [("1", {"A1": f"{base}_h1$0X", "B1": "Ab2"})])

        self._synthesis(synthesis_order_id="SYN-BOTH", order_no="CN-BOTH", target_name="CD19", target_codes=["T9"])
        self._well("Keep_h1$0", "CN-BOTH", plate_no="原板", well_no="A03")
        both = self._ready(_rows(("Keep_h1$0", "HK", "LK")))
        service.save(self.db, {"id": both["id"], "source_order_no": "CN-BOTH"})
        payload, placed = self._placed(both["id"], fill_reserved=True)
        self.assertEqual(payload["mode"], plate_layout.MODE_EXACT)
        self.assertEqual(placed, [("原板", {"A3": "Keep_h1$0"})])

        self._well("Twin", "CN-TWIN", plate_no="P1", well_no="B02")
        self._well("Twin_h1$0", "CN-TWIN", plate_no="P1", well_no="D04")
        twin = self._ready(_rows(("Twin", "Hx", "Lx"), ("Twin_h1$0", "Hy", None)))
        service.save(self.db, {"id": twin["id"], "source_order_no": "CN-TWIN"})
        payload, placed = self._placed(twin["id"])
        self.assertEqual(payload["mode"], plate_layout.MODE_SKIP)
        self.assertEqual(placed, [("1", {"A1": "Twin", "B1": "Twin_h1$0"})])

        trf = self._ready(_rows((full, "H1", "L1"), ("Ab2_h1$0", "H2", None)))
        service.save(self.db, {"id": trf["id"], "source_order_no": "TRF-261215-OW6FFX"})
        payload, placed = self._placed(trf["id"])
        self.assertEqual(payload["mode"], plate_layout.MODE_SKIP)
        self.assertEqual(placed, [("1", {"A1": full, "B1": "Ab2_h1$0"})])

        frozen_order = self._ready(
            _rows(("FreezeMe_h1$0", "HF", "LF"),),
            project_code="P9",
        )
        self._well("FreezeMe", "CN-FROZEN", plate_no="冻板", well_no="B04")
        service.save(self.db, {"id": frozen_order["id"], "source_order_no": "CN-FROZEN"})
        payload, placed = self._placed(frozen_order["id"], fill_reserved=True)
        self.assertEqual(payload["mode"], plate_layout.MODE_EXACT)
        self.assertEqual(placed, [("冻板", {"B4": "FreezeMe_h1$0"})])
        service.handoff_to_synthesis(self.db, frozen_order["id"], fill_reserved=True)
        protein = self.db.query(MolecularTransfectionProtein).filter_by(protein_name="FreezeMe_h1$0").one()
        protein.protein_name = "FreezeMe_h1$0-renamed"
        self.db.commit()
        frozen, placed = self._placed(frozen_order["id"], fill_reserved=True)
        self.assertEqual(frozen["mode"], plate_layout.MODE_FROZEN)
        self.assertEqual(placed, [("冻板", {"B4": "FreezeMe_h1$0"})])
        order_row = self.db.get(MolecularTransfectionOrder, frozen_order["id"])
        mode, _enabled, _hint, _wells = plate_layout.compute(self.db, order_row, fill_reserved=True)
        self.assertEqual(mode, plate_layout.MODE_SKIP)

    def test_plasmid_layout_handoff_matches_synthesis_download(self):
        self._synthesis(synthesis_order_id="SYN-KEEP", order_no="CN-9", target_name="CD19", target_codes=["T9"])
        self._well("AbZ", "CN-9", plate_no="原板", well_no="A03")
        order = self._ready(_rows(("AbZ", "HZ", "LZ")))
        self.assertEqual(order["source_order_no"], "CN-9")
        before, before_name = plate_layout.export_workbook(self.db, order["id"], fill_reserved=True)
        service.handoff_to_synthesis(self.db, order["id"], fill_reserved=True)
        synthesis = self.db.query(DiscoverySynthesisOrder).filter_by(order_no=order["transfection_order_id"]).one()
        self.assertEqual((synthesis.synthetic_count, synthesis.arrival_count), (1, 1))
        after, after_name = order_files.export_plate_layout(self.db, synthesis.id)
        self.assertEqual(before_name, after_name)
        self.assertEqual(_occupied(before), _occupied(after))
        self.assertEqual(_occupied(after), [("原板", "A03", "AbZ")])
        frozen, placed = self._placed(order["id"], fill_reserved=True)
        self.assertEqual(frozen["mode"], plate_layout.MODE_FROZEN)
        self.assertFalse(frozen["switch_enabled"])
        self.assertEqual(placed, [("原板", {"A3": "AbZ"})])

        again = self._order(target_name="CD19", target_codes=["T9"])
        imported = proteins.import_proteins(self.db, again["id"], _rows(("AbZ", "HZ", "LZ")))
        self.assertEqual(imported["order"]["source_order_no"], "CN-9")

        synthesis_service.delete(self.db, synthesis.id)
        self.assertEqual(
            self.db.query(SynthesisSupernatantWell).filter_by(order_no=order["transfection_order_id"]).count(),
            0,
        )
        restored, placed = self._placed(order["id"])
        self.assertEqual(restored["mode"], plate_layout.MODE_EXACT)
        self.assertEqual(placed, [("原板", {"A3": "AbZ"})])
        self.assertEqual(
            self.db.query(SynthesisSupernatantWell).filter_by(order_no="CN-9").count(),
            1,
        )

    def test_remark_requires_manager_detection_remark_does_not(self):
        order = self._order()
        with self.assertRaisesRegex(ForbiddenError, "没有权限修改备注"):
            service.save(
                self.db,
                {"id": order["id"], "remark": "不行", "pm": "被改"},
                can_manage_remark=False,
            )
        self.db.rollback()
        row = service.load_order(self.db, order["id"])
        self.assertIsNone(row.remark)
        self.assertNotEqual(row.pm, "被改")
        typed = service.save(
            self.db,
            {"id": order["id"], "detection_remark": "只检测流式"},
            can_manage_remark=False,
        )
        self.assertEqual(typed["detection_remark"], "只检测流式")
        self.assertIsNone(typed["remark"])
        service.save(self.db, {"id": order["id"], "remark": "可以\n甲"}, can_manage_remark=True)
        echoed = service.save(
            self.db,
            {"id": order["id"], "remark": "可以\n甲", "pm": "李四"},
            can_manage_remark=False,
        )
        self.assertEqual(echoed["remark"], "可以\n甲")
        self.assertEqual(echoed["pm"], "李四")
        self.assertEqual(echoed["detection_remark"], "只检测流式")

    def _manual(self, order_id, rows, header=None):
        return plate_layout.save_manual_layout(
            self.db,
            order_id,
            header or ["位置", "抗体名称", "重链名称", "轻链名称"],
            [
                {
                    "row": index,
                    "position": pos,
                    "protein_name": name,
                    "heavy_chain": heavy,
                    "light_chain": light,
                }
                for index, (pos, name, heavy, light) in enumerate(rows, start=2)
            ],
        )

    def test_manual_layout_uses_sheet_wells_and_leaves_master_alone(self):
        from sqlalchemy import func, select

        order = self._ready(_rows(("Ab1", "H1", "L1"), ("Ab2", "H2", None)))
        row = self.db.get(MolecularTransfectionOrder, order["id"])
        row.arrival_date = date(2026, 11, 1)
        self.db.commit()
        self._manual(order["id"], [
            ("H2-A1", "Ab2", "表重2", ""),
            ("H1-G12", "Ab1", "表重1", "表轻1"),
            ("H1-B2", "只有表上", "表外重", "表外轻"),
        ])
        saved = self.db.get(MolecularTransfectionOrder, order["id"])
        self.assertEqual(saved.arrival_date, date(2026, 11, 1))
        self.assertEqual(
            [(item["plate_no"], item["well_no"], item["protein_name"], item["heavy_chain"], item["light_chain"])
             for item in saved.manual_plate_layout],
            [("2", "A01", "Ab2", "表重2", ""), ("1", "G12", "Ab1", "表重1", "表轻1"), ("1", "B02", "只有表上", "表外重", "表外轻")],
        )
        masters = {
            item.protein_name: (item.heavy_chain, item.light_chain)
            for item in self.db.scalars(select(MolecularTransfectionProtein)).all()
        }
        self.assertEqual(masters["Ab1"], ("H1", "L1"))
        self.assertEqual(masters["Ab2"], ("H2", None))
        self.assertNotIn("只有表上", masters)
        self.assertEqual(self._names(order["id"]), ["Ab1", "Ab2"])

        payload, placed = self._placed(order["id"], fill_reserved=True)
        self.assertEqual(payload["mode"], plate_layout.MODE_MANUAL)
        self.assertFalse(payload["switch_enabled"])
        self.assertFalse(payload["fill_reserved"])
        self.assertIn("手搓", payload["hint"])
        self.assertEqual(placed, [
            ("1", {"G12": "Ab1", "B2": "只有表上"}),
            ("2", {"A1": "Ab2"}),
        ])
        titles = {
            well["label"]: well["title"]
            for plate in payload["plates"]
            for row in plate["rows"]
            for well in row["wells"]
            if well["name"]
        }
        self.assertEqual(titles["G12"], "Ab1 · 表重1 · 表轻1")
        self.assertEqual(titles["A1"], "Ab2 · 表重2")
        self.assertEqual(
            plate_layout.protein_rows_in_layout_order(self.db, saved),
            [["Ab2", "H2", None], ["Ab1", "H1", "L1"], ["只有表上", "表外重", "表外轻"]],
        )
        output, _filename = plate_layout.export_workbook(self.db, order["id"], fill_reserved=True)
        self.assertEqual(set(_occupied(output)), {("1", "G12", "Ab1"), ("1", "B02", "只有表上"), ("2", "A01", "Ab2")})

        before_orders = self.db.scalar(select(func.count()).select_from(DiscoverySynthesisOrder))
        plate_layout.write_handoff_layout(self.db, saved, fill_reserved=True)
        self.db.commit()
        saved = self.db.get(MolecularTransfectionOrder, order["id"])
        self.assertEqual(saved.arrival_date, date(2026, 11, 1))
        self.assertEqual(self.db.scalar(select(func.count()).select_from(DiscoverySynthesisOrder)), before_orders)
        wells = self.db.scalars(
            select(SynthesisSupernatantWell).where(SynthesisSupernatantWell.order_no == order["transfection_order_id"])
        ).all()
        self.assertEqual(
            {(item.plate_no, item.well_no, item.sample_name, item.corp_name, item.not_synthesized) for item in wells},
            {("1", "G12", "Ab1", "内部", False), ("1", "B02", "只有表上", "内部", False), ("2", "A01", "Ab2", "内部", False)},
        )
        echoed = service.save(self.db, {"id": order["id"], "pm": "王五", "manual_plate_layout": None})
        self.assertNotIn("manual_plate_layout", echoed)
        self.assertEqual(self.db.get(MolecularTransfectionOrder, order["id"]).pm, "王五")
        self.assertEqual(len(self.db.get(MolecularTransfectionOrder, order["id"]).manual_plate_layout), 3)

    def test_manual_layout_overrides_exact_until_protein_import(self):
        self._synthesis(synthesis_order_id="SYN-MANUAL", order_no="CN-M", target_name="CD19", target_codes=["T9"])
        self._well("Ab1", "CN-M", plate_no="板A", well_no="H12")
        self._well("Ab2", "CN-M", plate_no="板A", well_no="C03")
        order = self._ready(_rows(("Ab1", "H1", "L1"), ("Ab2", "H2", None)))
        self.assertEqual(self._placed(order["id"])[0]["mode"], plate_layout.MODE_EXACT)
        self._manual(order["id"], [("h1-c5", "Ab1", "表重", "")])
        payload, placed = self._placed(order["id"], fill_reserved=True)
        self.assertEqual(payload["mode"], plate_layout.MODE_MANUAL)
        self.assertEqual(placed, [("1", {"C5": "Ab1"})])
        proteins.import_proteins(self.db, order["id"], _rows(("Ab1", "H1", "L1"), ("Ab2", "H2", None)))
        self.assertIsNone(self.db.get(MolecularTransfectionOrder, order["id"]).manual_plate_layout)
        self.assertEqual(self._placed(order["id"])[0]["mode"], plate_layout.MODE_EXACT)
        self._manual(order["id"], [("H1-A1", "Ab1", "表重", "表轻")])
        proteins.clear_proteins(self.db, order["id"])
        self.assertIsNone(self.db.get(MolecularTransfectionOrder, order["id"]).manual_plate_layout)
        output, _filename = proteins.export_order_proteins(self.db, order["id"])
        book = load_workbook(BytesIO(output.getvalue()))
        self.assertEqual(book.active.title, "转染蛋白")
        self.assertEqual([cell.value for cell in book.active[1]], ["抗体名称", "重链名称", "轻链名称"])
        self.assertEqual(book.active.max_row, 1)

    def test_manual_layout_rejects_bad_file_pcr_and_handed_off(self):
        order = self._ready(_rows(("Ab1", "H1", "L1"), ("Ab2", "H2", None)))
        with self.assertRaisesRegex(ValueError, "表头必须是第一行"):
            self._manual(order["id"], [("H1-A1", "Ab1", "H", "L")], header=["位置", "蛋白名称", "重链名称", "轻链名称"])
        with self.assertRaisesRegex(ValueError, "整个文件未导入"):
            self._manual(order["id"], [("H1-A1", "Ab1", "H", "L"), ("H1-A01", "Ab2", "H", "L")])
        with self.assertRaisesRegex(ValueError, "缺少抗体名称"):
            self._manual(order["id"], [("H1-B1", "", "H", "")])
        with self.assertRaisesRegex(ValueError, "文件里没有抗体"):
            plate_layout.save_manual_layout(
                self.db, order["id"], ["位置", "抗体名称", "重链名称", "轻链名称"],
                [{"row": 2, "position": "", "protein_name": "", "heavy_chain": "", "light_chain": ""}],
            )
        self.assertIsNone(self.db.get(MolecularTransfectionOrder, order["id"]).manual_plate_layout)

        pcr = self._order(transfection_type=service.TYPE_PCR)
        with self.assertRaisesRegex(ValueError, "只有质粒转染可以手搓版布局"):
            self._manual(pcr["id"], [("H1-A1", "Ab1", "H", "L")])

        done = self._done_order()
        service.handoff_to_synthesis(self.db, done["id"])
        with self.assertRaisesRegex(ValueError, "已交接，不能手搓版布局"):
            self._manual(done["id"], [("H1-A1", "A1", "H1", "L1")])


def _occupied(output):
    book = load_workbook(BytesIO(output.getvalue()))
    detail = book.worksheets[1]
    found = []
    for index in range(2, detail.max_row + 1):
        name = detail.cell(index, 3).value
        if name and name != "\\":
            found.append((detail.cell(index, 1).value, detail.cell(index, 2).value, name))
    return found


def _user(permissions, superuser=False) -> UserContext:
    return UserContext(id=1, username="u", display_name="u", roles=[], permissions=permissions, is_superuser=superuser)


class TransfectionRouteTests(unittest.TestCase):
    def _requirement(self, path):
        route = next(route for route in transfection_routes.router.routes if route.path == path)
        return next(dep.dependency for dep in route.dependencies if isinstance(dep.dependency, PermissionRequirement))

    def test_library_editor_can_hand_off_within_library_type_scope(self):
        requirement = self._requirement("/handoff_library")
        requirement(_user(["molecular.library.edit"]))
        requirement(_user(["molecular.transfection.edit"]))
        with self.assertRaises(HTTPException):
            requirement(_user(["molecular.page.library", "molecular.page.transfection"]))
        plate = "molecular.library.type.plate_single_cell"
        self.assertEqual(
            transfection_routes._library_scope(_user(["molecular.library.edit", plate])),
            frozenset({library_service.BUILD_PLATE}),
        )
        self.assertIsNone(transfection_routes._library_scope(_user(["molecular.library.edit"])))

    def test_protein_import_and_remove_need_transfection_edit(self):
        for path in ("/proteins/import", "/proteins/clear", "/plate_layout/manual"):
            requirement = self._requirement(path)
            with self.assertRaises(HTTPException):
                requirement(_user(["molecular.page.transfection", "molecular.library.edit"]))


class TransfectionHttpPermissionTests(DbTestCase):
    tables = (
        Target,
        MolecularLibraryOrder,
        MolecularTransfectionOrder,
        MolecularTransfectionProtein,
        MolecularTransfectionItem,
        MolecularTransfectionFile,
        MolecularDetectionOrder,
        DiscoverySynthesisOrder,
        SynthesisSupernatantWell,
        SysFeatureFlag,
    )

    def _make_client(self, permissions: set[str]) -> TestClient:
        def _override_db():
            yield self.db

        def _override_user():
            return SimpleNamespace(id=2, username="tester", display_name="测试员", is_superuser=False)

        def _override_ctx():
            return UserContext(
                id=2,
                username="tester",
                display_name="测试员",
                roles=[],
                permissions=permissions,
                is_superuser=False,
            )

        app = create_app()
        app.dependency_overrides[get_db] = _override_db
        app.dependency_overrides[get_current_user] = _override_user
        app.dependency_overrides[get_user_context] = _override_ctx
        return TestClient(app)

    def test_transfection_routes_enforce_403_and_allow_matching_permissions(self):
        no_perm = self._make_client(set())
        for method, path, body in (
            ("GET", "/api/molecular-cell/transfection/options", None),
            ("GET", "/api/molecular-cell/transfection/recorded_targets", None),
            ("POST", "/api/molecular-cell/transfection/list", {}),
            ("POST", "/api/molecular-cell/transfection/synthesis_matches", {"synthesis_code": "CODE-1"}),
            ("POST", "/api/molecular-cell/transfection/save", {"transfection_type": service.TYPE_PLASMID}),
            ("POST", "/api/molecular-cell/transfection/delete", {"id": 1}),
            ("POST", "/api/molecular-cell/transfection/handoff_library", {"library_order_id": 1}),
            ("POST", "/api/molecular-cell/transfection/conclude", {"id": 1}),
            ("POST", "/api/molecular-cell/transfection/handoff_detection", {"id": 1}),
            ("POST", "/api/molecular-cell/transfection/handoff_synthesis", {"id": 1}),
            ("GET", "/api/molecular-cell/transfection/plate_layout?order_id=1", None),
            ("GET", "/api/molecular-cell/transfection/plate_layout/export?order_id=1", None),
            ("POST", "/api/molecular-cell/transfection/proteins/list", {}),
            ("POST", "/api/molecular-cell/transfection/proteins/clear", {"id": 1}),
            ("POST", "/api/molecular-cell/transfection/plate_layout/manual", {"order_id": 1, "header": [], "items": []}),
        ):
            self.assertEqual(no_perm.request(method, path, json=body).status_code, 403, f"{method} {path}")

        page_only = self._make_client({"molecular.page.transfection"})
        self.assertEqual(page_only.get("/api/molecular-cell/transfection/options").status_code, 200)
        self.assertEqual(page_only.get("/api/molecular-cell/transfection/recorded_targets").status_code, 200)
        self.assertEqual(page_only.post("/api/molecular-cell/transfection/list", json={}).status_code, 200)
        self.assertEqual(
            page_only.post("/api/molecular-cell/transfection/synthesis_matches", json={"synthesis_code": ""}).status_code,
            200,
        )
        self.assertEqual(page_only.post("/api/molecular-cell/transfection/proteins/list", json={}).status_code, 200)
        self.assertEqual(
            page_only.post(
                "/api/molecular-cell/transfection/save",
                json={"transfection_type": service.TYPE_PLASMID},
            ).status_code,
            403,
        )
        self.assertEqual(
            page_only.post("/api/molecular-cell/transfection/handoff_library", json={"library_order_id": 1}).status_code,
            403,
        )
        self.assertEqual(page_only.post("/api/molecular-cell/transfection/conclude", json={"id": 1}).status_code, 403)
        self.assertEqual(
            page_only.post("/api/molecular-cell/transfection/handoff_detection", json={"id": 1}).status_code,
            403,
        )
        self.assertEqual(
            page_only.post("/api/molecular-cell/transfection/proteins/clear", json={"id": 1}).status_code,
            403,
        )
        self.assertEqual(
            page_only.post(
                "/api/molecular-cell/transfection/plate_layout/manual",
                json={"order_id": 1, "header": [], "items": []},
            ).status_code,
            403,
        )

        # 文库编辑不能交接；文库模块管理人可以点交接，缺这张工单时不是 403
        lib_edit = self._make_client({"molecular.library.edit"})
        self.assertEqual(
            lib_edit.post("/api/molecular-cell/transfection/proteins/clear", json={"id": 1}).status_code,
            403,
        )
        self.assertEqual(
            lib_edit.post("/api/molecular-cell/transfection/handoff_library", json={"library_order_id": 9999}).status_code,
            403,
        )
        lib_manage = self._make_client({"molecular.library.manage"})
        self.assertNotEqual(
            lib_manage.post("/api/molecular-cell/transfection/handoff_library", json={"library_order_id": 9999}).status_code,
            403,
        )

        # 转染编辑权限可新建工单
        editor = self._make_client({"molecular.transfection.edit"})
        saved = editor.post(
            "/api/molecular-cell/transfection/save",
            json={"transfection_type": service.TYPE_PLASMID, "target_name": "CD3"},
        )
        self.assertEqual(saved.status_code, 200)

