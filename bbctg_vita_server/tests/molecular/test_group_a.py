"""A组构建：只收改造单，不抄改造结果，系统订单号不自动填。下单和结题用两套权限。"""

import re
import tempfile
import unittest
from datetime import date
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from sqlalchemy import event
from sqlalchemy.orm import Session

from core.errors import ConflictError, ForbiddenError, NotFoundError
from db.session import get_db
from main import create_app
from models.discovery import DiscoverySynthesisOrder
from models.molecular_cell import (
    MolecularDetectionOrder,
    MolecularGroupAFile,
    MolecularGroupAOrder,
    MolecularTransfectionFile,
    MolecularTransfectionItem,
    MolecularTransfectionOrder,
    MolecularTransfectionProtein,
)
from models.supernatant import SynthesisSupernatantWell
from models.target import Target
from modules.molecular_cell.transfection import service as transfection_service
from models.system import SysFeatureFlag
from modules.auth.dependencies import get_current_user
from modules.auth.permissions import UserContext, get_user_context
from modules.molecular_cell.group_a import routes, service
from modules.system.audit_routes import route_audit
from support import DbTestCase, mock_download_drm, unpack_download
from utils.clock import today_local

AGR_RE = re.compile(r"^AGR-\d{6}-[A-Z0-9]{6}$")
TRF_RE = re.compile(r"^TRF-\d{6}-[A-Z0-9]{6}$")


def _protein_xlsx(rows=(("Ab1", "H1", "L1"),)):
    from io import BytesIO

    from openpyxl import Workbook

    book = Workbook()
    sheet = book.active
    sheet.append(["抗体名称", "重链名称", "轻链名称"])
    for row in rows:
        sheet.append(list(row))
    buffer = BytesIO()
    book.save(buffer)
    return buffer.getvalue()


class GroupATests(DbTestCase):
    tables = (
        DiscoverySynthesisOrder,
        MolecularGroupAOrder,
        MolecularGroupAFile,
        MolecularTransfectionOrder,
        MolecularTransfectionFile,
        MolecularTransfectionProtein,
        MolecularTransfectionItem,
        MolecularDetectionOrder,
        SynthesisSupernatantWell,
        Target,
    )

    def _synthesis(self, **fields):
        row = DiscoverySynthesisOrder(
            synthesis_order_id=fields.pop("synthesis_order_id", "SYN-A"),
            status=fields.pop("status", "待下单"),
            priority="正常",
            order_kind=fields.pop("order_kind", "改造"),
            supply_mode=fields.pop("supply_mode", "合成到货"),
            **fields,
        )
        self.db.add(row)
        self.db.commit()
        self.db.refresh(row)
        return row

    def _uploads(self):
        if getattr(self, "_upload_ready", False):
            return
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        root = Path(folder.name)
        for target in (
            "modules.molecular_cell.group_a.service._uploads_root",
            "modules.molecular_cell.transfection.service._uploads_root",
        ):
            patcher = patch(target, return_value=root)
            patcher.start()
            self.addCleanup(patcher.stop)
        self._upload_ready = True

    def _mark_sheet(self, order_id, kind=service.KIND_INBOUND):
        self.db.add(MolecularGroupAFile(
            order_id=order_id,
            file_kind=kind,
            original_name=f"{kind}.xlsx",
            storage_path=f"/group_a/{order_id}/{kind}.xlsx",
            byte_size=4,
        ))
        self.db.commit()

    def _attach(self, order_id, *kinds):
        self._uploads()
        saved = None
        names = {service.KIND_INBOUND: "入库单.xlsx", service.KIND_TX_SHEET: "转染单.xls"}
        bodies = {service.KIND_INBOUND: b"INBOUND", service.KIND_TX_SHEET: _protein_xlsx()}
        for kind in kinds:
            saved = service.add_file(self.db, order_id, names[kind], bodies[kind], file_kind=kind)
        return saved

    def test_only_engineering_orders_hand_off_and_skip_result(self):
        self.assertNotIn("eng_result", MolecularGroupAOrder.__table__.columns)
        normal = self._synthesis(synthesis_order_id="SYN-N", order_kind="常规合成", order_no="CN-N")
        with self.assertRaisesRegex(ValueError, "只有改造单"):
            service.handoff_from_synthesis(self.db, normal.id)
        self.db.rollback()
        source = self._synthesis(
            synthesis_order_id="SYN-E",
            order_no="CN-E",
            synthesis_code="SC-E",
            batch_label="批E",
            project_code="P9",
            mouse_strain="RN",
            pm="杨静",
            target_name="VISTA",
            target_codes=["20R062", "20R063"],
            eng_type="序列",
            eng_method="点突变",
            eng_requirement="改CDR",
            eng_parent_seq="QVQL",
            eng_result="不要抄",
            remark="  检测备注\n下一行  ",
            status="合成中",
        )
        saved = service.handoff_from_synthesis(self.db, source.id, created_by="杨静")
        self.db.refresh(source)
        self.assertEqual(source.eng_result, "不要抄")
        self.assertEqual(source.status, "待构建")
        self.assertEqual(source.order_no, saved["group_a_order_id"])
        self.assertEqual(source.remark, "检测备注\n下一行")
        self.assertNotIn("eng_result", saved)
        self.assertIsNone(saved["system_order_no"])
        self.assertEqual(saved["source_order_no"], "CN-E")
        self.assertEqual(saved["synthesis_code"], "SC-E")
        self.assertEqual(saved["batch_label"], "批E")
        self.assertEqual(saved["detection_remark"], "检测备注\n下一行")
        self.assertRegex(saved["group_a_order_id"], AGR_RE)
        self.assertEqual(saved["source_synthesis_order_id"], source.id)
        self.assertEqual(saved["source_synthesis_no"], "SYN-E")
        self.assertEqual(saved["project_code"], "P9")
        self.assertEqual(saved["mouse_strain"], "RN")
        self.assertEqual(saved["pm"], "杨静")
        self.assertEqual(saved["target_name"], "VISTA")
        self.assertEqual(saved["target_codes"], ["20R062", "20R063"])
        self.assertEqual(saved["eng_type"], "序列")
        self.assertEqual(saved["eng_method"], "点突变")
        self.assertEqual(saved["eng_requirement"], "改CDR")
        self.assertEqual(saved["eng_parent_seq"], "QVQL")
        self.assertIsNone(saved["strategy_url"])
        self.assertEqual(saved["status"], service.STATUS_PENDING)
        source.order_no = "CN-LATER"
        source.synthesis_code = "SC-LATER"
        source.batch_label = "批后"
        source.remark = "改过的备注"
        self.db.commit()
        listed = next(item for item in service.get_list(self.db, {})["items"] if item["id"] == saved["id"])
        self.assertEqual(listed["source_order_no"], "CN-E")
        self.assertEqual(listed["synthesis_code"], "SC-E")
        self.assertEqual(listed["batch_label"], "批E")
        self.assertEqual(listed["detection_remark"], "检测备注\n下一行")
        self.assertEqual(listed["source_synthesis_no"], "SYN-E")
        with self.assertRaisesRegex(ValueError, "已经交过"):
            service.handoff_from_synthesis(self.db, source.id)

    def test_handoff_copies_strategy_url_and_leaves_existing_rows(self):
        kept = service.save(self.db, {"project_code": "P-KEEP", "strategy_url": "keep.example/a"})
        source = self._synthesis(
            synthesis_order_id="SYN-URL",
            order_no="CN-URL",
            strategy_url="pan.example.com/share/abc",
        )
        created = service.handoff_from_synthesis(self.db, source.id)
        self.assertEqual(created["strategy_url"], "pan.example.com/share/abc")
        self.assertEqual(self.db.get(MolecularGroupAOrder, kept["id"]).strategy_url, "keep.example/a")
        blank = self._synthesis(synthesis_order_id="SYN-URL-BLANK", order_no="CN-BLANK")
        empty = service.handoff_from_synthesis(self.db, blank.id)
        self.assertIsNone(empty["strategy_url"])
        source.strategy_url = "changed.example/b"
        self.db.commit()
        with self.assertRaisesRegex(ValueError, "已经交过"):
            service.handoff_from_synthesis(self.db, source.id)
        self.assertEqual(self.db.get(MolecularGroupAOrder, created["id"]).strategy_url, "pan.example.com/share/abc")
        self.assertEqual(self.db.get(MolecularGroupAOrder, kept["id"]).strategy_url, "keep.example/a")

    def test_verification_number_copies_source_or_follows_new_synthesis(self):
        self.assertNotIn("verification_order_no", MolecularGroupAOrder.__table__.columns)
        fresh = service.save(self.db, {"project_code": "P-VER", "verification_order_no": "不许手填"})
        self.assertIsNone(fresh["source_synthesis_no"])
        self.assertIsNone(fresh["transfection_order_id"])
        self.assertIsNone(fresh["verification_order_no"])

        source = self._synthesis(synthesis_order_id="SYN-SRC", order_no="CN-SRC")
        from_source = service.handoff_from_synthesis(self.db, source.id)
        self.assertEqual(from_source["source_synthesis_no"], "SYN-SRC")
        self.assertEqual(from_source["verification_order_no"], "SYN-SRC")
        self.assertIsNone(from_source["transfection_order_id"])

        self._attach(from_source["id"], service.KIND_INBOUND, service.KIND_TX_SHEET)
        handed_source = service.handoff_to_transfection(self.db, from_source["id"], created_by="杨静")
        self._synthesis(
            synthesis_order_id="SYN-OTHER",
            order_kind="常规合成",
            order_no=handed_source["transfection_order_id"],
        )
        listed_source = next(
            item for item in service.get_list(self.db, {"limit": 50})["items"] if item["id"] == from_source["id"]
        )
        self.assertEqual(listed_source["verification_order_no"], "SYN-SRC")
        self.assertEqual(listed_source["source_synthesis_no"], "SYN-SRC")

        created = service.save(self.db, {"project_code": "P-MADE"})
        self.assertIsNone(created["verification_order_no"])
        self._attach(created["id"], service.KIND_INBOUND, service.KIND_TX_SHEET)
        handed = service.handoff_to_transfection(self.db, created["id"], created_by="杨静")
        self.assertTrue(handed["transfection_order_id"])
        self.assertIsNone(handed["source_synthesis_no"])
        self.assertIsNone(handed["verification_order_no"])
        self._synthesis(
            synthesis_order_id="SYN-MADE",
            order_kind="内部转染",
            order_no=handed["transfection_order_id"],
            supply_mode="内部转染",
        )
        listed = next(item for item in service.get_list(self.db, {"limit": 50})["items"] if item["id"] == created["id"])
        self.assertEqual(listed["verification_order_no"], "SYN-MADE")
        self.assertIsNone(listed["source_synthesis_no"])

    def test_save_writes_dates_and_conclude_does_not_fill_them(self):
        self.assertIn("start_date", MolecularGroupAOrder.__table__.columns)
        self.assertIn("conclude_date", MolecularGroupAOrder.__table__.columns)
        self.assertNotIn("end_date", MolecularGroupAOrder.__table__.columns)
        self.assertIn("start_date", service.EDITABLE)
        self.assertIn("conclude_date", service.EDITABLE)
        created = service.save(self.db, {
            "project_code": "P-date",
            "start_date": "2026-01-01",
            "conclude_date": "2026-01-02",
            "end_date": "2026-12-09",
        })
        self.assertEqual(created["start_date"], "2026-01-01")
        self.assertEqual(created["conclude_date"], "2026-01-02")
        self.assertNotIn("end_date", created)
        self.assertEqual(created["status"], service.STATUS_WAIT_HANDOFF)
        self.assertEqual(self.db.get(MolecularGroupAOrder, created["id"]).status, service.STATUS_PENDING)
        today = today_local().isoformat()
        started = service.save(self.db, {"id": created["id"], "start_date": today})
        self.assertEqual(started["start_date"], today)
        self.assertEqual(started["conclude_date"], "2026-01-02")
        self.assertEqual(started["status"], service.STATUS_WAIT_HANDOFF)
        stamped = service.save(self.db, {"id": created["id"], "conclude_date": today})
        self.assertEqual(stamped["start_date"], today)
        self.assertEqual(stamped["conclude_date"], today)
        self.assertEqual(stamped["status"], service.STATUS_WAIT_HANDOFF)
        self.assertIsNone(stamped["transfection_order_id"])
        again = service.save(self.db, {"id": created["id"], "start_date": today, "conclude_date": today})
        self.assertEqual(again["start_date"], today)
        self.assertEqual(again["conclude_date"], today)
        self.assertEqual(again["status"], service.STATUS_WAIT_HANDOFF)
        self.assertEqual(self.db.get(MolecularGroupAOrder, created["id"]).status, service.STATUS_PENDING)
        self._mark_sheet(created["id"])
        done = service.conclude(self.db, created["id"])
        self.assertEqual(done["status"], service.STATUS_CONCLUDED)
        self.assertEqual(done["start_date"], today)
        self.assertEqual(done["conclude_date"], today)
        blank = service.save(self.db, {"project_code": "P-blank"})
        self.assertIsNone(blank["start_date"])
        self.assertIsNone(blank["conclude_date"])
        self._mark_sheet(blank["id"])
        concluded = service.conclude(self.db, blank["id"])
        self.assertEqual(concluded["status"], service.STATUS_CONCLUDED)
        self.assertIsNone(concluded["start_date"])
        self.assertIsNone(concluded["conclude_date"])

    def test_system_order_no_stays_empty_until_typed(self):
        created = service.save(self.db, {
            "project_code": "P1",
            "order_no": "CN-9",
            "eng_result": "X",
            "group_a_order_id": "AGR-000000-HACK00",
        }, created_by="张三")
        self.assertIsNone(created["system_order_no"])
        self.assertRegex(created["group_a_order_id"], AGR_RE)
        self.assertNotEqual(created["group_a_order_id"], "AGR-000000-HACK00")
        self.assertEqual(created["created_by"], "张三")
        filled = service.save(self.db, {"id": created["id"], "system_order_no": " SO-1 "})
        self.assertEqual(filled["system_order_no"], "SO-1")
        self.assertIsNone(filled["source_order_no"])
        self.assertIsNone(filled["synthesis_code"])
        self.assertIsNone(filled["batch_label"])
        self.assertIsNone(filled["detection_remark"])
        linked = service.save(self.db, {"id": created["id"], "strategy_url": "https://example.com/plan"})
        self.assertEqual(linked["strategy_url"], "https://example.com/plan")
        ftp = service.save(self.db, {"id": created["id"], "strategy_url": "ftp://files/plan"})
        self.assertEqual(ftp["strategy_url"], "ftp://files/plan")
        cloud = service.save(self.db, {"id": created["id"], "strategy_url": "  pan.example.com/share/abc  "})
        self.assertEqual(cloud["strategy_url"], "pan.example.com/share/abc")
        for blocked in ("javascript:alert(1)", "data:text/html,hi", "vbscript:msgbox(1)"):
            with self.assertRaisesRegex(ValueError, "javascript"):
                service.save(self.db, {"id": created["id"], "strategy_url": blocked})
        self.assertEqual(self.db.get(MolecularGroupAOrder, created["id"]).strategy_url, "pan.example.com/share/abc")
        with self.assertRaisesRegex(ValueError, "1000"):
            service.save(self.db, {"id": created["id"], "strategy_url": "a" * 1001})
        self.assertEqual(self.db.get(MolecularGroupAOrder, created["id"]).strategy_url, "pan.example.com/share/abc")
        cleared = service.save(self.db, {"id": created["id"], "strategy_url": "  "})
        self.assertIsNone(cleared["strategy_url"])

    def test_order_code_and_batch_are_hand_filled_without_changing_status(self):
        for key in ("source_order_no", "synthesis_code", "batch_label", "detection_remark"):
            self.assertIn(key, service.EDITABLE)
        created = service.save(self.db, {
            "project_code": "P-code",
            "start_date": "2026-12-01",
            "conclude_date": "2026-12-02",
        })
        self.assertIsNone(created["source_order_no"])
        self.assertIsNone(created["synthesis_code"])
        self.assertIsNone(created["batch_label"])
        self.assertIsNone(created["detection_remark"])
        self.assertEqual(created["status"], service.STATUS_WAIT_HANDOFF)
        filled = service.save(self.db, {
            "id": created["id"],
            "source_order_no": " CN-1 ",
            "synthesis_code": " SC-1 ",
            "batch_label": " 批1 ",
            "detection_remark": " 第一行\n第二行 ",
        })
        self.assertEqual(filled["source_order_no"], "CN-1")
        self.assertEqual(filled["synthesis_code"], "SC-1")
        self.assertEqual(filled["batch_label"], "批1")
        self.assertEqual(filled["detection_remark"], "第一行\n第二行")
        self.assertEqual(filled["status"], service.STATUS_WAIT_HANDOFF)
        self.assertEqual(filled["start_date"], "2026-12-01")
        self.assertEqual(filled["conclude_date"], "2026-12-02")
        self.assertEqual(filled["project_code"], "P-code")
        cleared = service.save(self.db, {
            "id": created["id"],
            "source_order_no": "  ",
            "synthesis_code": "",
            "batch_label": None,
            "detection_remark": " \n ",
        })
        self.assertIsNone(cleared["source_order_no"])
        self.assertIsNone(cleared["synthesis_code"])
        self.assertIsNone(cleared["batch_label"])
        self.assertIsNone(cleared["detection_remark"])
        self.assertEqual(cleared["status"], service.STATUS_WAIT_HANDOFF)
        self.assertEqual(cleared["start_date"], "2026-12-01")
        self.assertEqual(cleared["conclude_date"], "2026-12-02")
        kept = service.save(self.db, {
            "id": created["id"],
            "source_order_no": "KEEP",
            "synthesis_code": "KEEP-SC",
            "batch_label": "KEEP-B",
            "detection_remark": "KEEP\n备注",
        })
        self.assertEqual(kept["status"], service.STATUS_WAIT_HANDOFF)
        with self.assertRaisesRegex(ValueError, "原订单号不能超过 64"):
            service.save(self.db, {"id": created["id"], "source_order_no": "x" * 65})
        self.db.rollback()
        with self.assertRaisesRegex(ValueError, "送测转码不能超过 64"):
            service.save(self.db, {"id": created["id"], "synthesis_code": "y" * 65})
        self.db.rollback()
        with self.assertRaisesRegex(ValueError, "工单批次不能超过 255"):
            service.save(self.db, {"id": created["id"], "batch_label": "z" * 256})
        self.db.rollback()
        with self.assertRaisesRegex(ValueError, "检测备注不能超过 1000"):
            service.save(self.db, {"id": created["id"], "detection_remark": "测\n" + ("字" * 1000)})
        self.db.rollback()
        fresh = self.db.get(MolecularGroupAOrder, created["id"])
        self.assertEqual(fresh.source_order_no, "KEEP")
        self.assertEqual(fresh.synthesis_code, "KEEP-SC")
        self.assertEqual(fresh.batch_label, "KEEP-B")
        self.assertEqual(fresh.detection_remark, "KEEP\n备注")
        self.assertEqual(fresh.status, service.STATUS_PENDING)
        self.assertEqual(fresh.start_date.isoformat(), "2026-12-01")
        self.assertEqual(fresh.conclude_date.isoformat(), "2026-12-02")
        self._mark_sheet(created["id"])
        done = service.conclude(self.db, created["id"])
        self.assertEqual(done["status"], service.STATUS_CONCLUDED)
        self.assertEqual(done["source_order_no"], "KEEP")
        self.assertEqual(done["synthesis_code"], "KEEP-SC")
        self.assertEqual(done["batch_label"], "KEEP-B")
        self.assertEqual(done["detection_remark"], "KEEP\n备注")
        self.assertEqual(done["start_date"], "2026-12-01")
        self.assertEqual(done["conclude_date"], "2026-12-02")
        other = service.save(self.db, {
            "project_code": "P-tx",
            "source_order_no": "TX-1",
            "synthesis_code": "TX-SC",
            "batch_label": "TX-B",
            "detection_remark": "不要带去\n转染",
        })
        self._attach(other["id"], service.KIND_INBOUND, service.KIND_TX_SHEET)
        handed = service.handoff_to_transfection(self.db, other["id"])
        self.assertEqual(handed["status"], service.STATUS_HANDED)
        self.assertEqual(handed["source_order_no"], "TX-1")
        self.assertEqual(handed["synthesis_code"], "TX-SC")
        self.assertEqual(handed["batch_label"], "TX-B")
        self.assertEqual(handed["detection_remark"], "不要带去\n转染")
        tx = self.db.query(MolecularTransfectionOrder).filter_by(
            transfection_order_id=handed["transfection_order_id"]
        ).one()
        self.assertEqual(tx.project_code, "P-tx")
        self.assertEqual(tx.source_order_no, "TX-1")
        self.assertEqual(tx.synthesis_code, "TX-SC")
        self.assertEqual(tx.batch_label, "TX-B")
        self.assertEqual(tx.detection_remark, "不要带去\n转染")
        self.assertEqual(tx.priority, "加急")
        self.assertIsNone(tx.remark)
        blank_source = self._synthesis(
            synthesis_order_id="SYN-BLANK",
            order_no="  ",
            synthesis_code="",
            batch_label=None,
            remark=" \n\t ",
        )
        blank = service.handoff_from_synthesis(self.db, blank_source.id)
        self.db.refresh(blank_source)
        self.assertEqual(blank_source.order_no, blank["group_a_order_id"])
        self.assertIsNone(blank["source_order_no"])
        self.assertIsNone(blank["synthesis_code"])
        self.assertIsNone(blank["batch_label"])
        self.assertIsNone(blank["detection_remark"])
        long_text = "上\n" + ("测" * 998)
        long_source = self._synthesis(synthesis_order_id="SYN-LONG", remark=long_text)
        copied = service.handoff_from_synthesis(self.db, long_source.id)
        self.assertEqual(copied["detection_remark"], long_text)
        self.assertEqual(len(copied["detection_remark"]), 1000)
        self.assertIsNone(blank["system_order_no"])

    def test_conclude_does_not_create_transfection_and_plasmid_handoff_is_not_pcr(self):
        blank = service.save(self.db, {"project_code": "P2", "target_name": "CD3", "target_codes": "T1&T2", "pm": "王", "mouse_strain": "RL"})
        self.assertEqual(blank["target_codes"], ["T1", "T2"])
        self._mark_sheet(blank["id"])
        done = service.conclude(self.db, blank["id"])
        self.assertEqual(done["status"], service.STATUS_CONCLUDED)
        self.assertIsNone(done["transfection_order_id"])
        self.assertEqual(self.db.query(MolecularTransfectionOrder).count(), 0)
        self._mark_sheet(blank["id"])
        with self.assertRaisesRegex(ValueError, "已经结题"):
            service.handoff_to_transfection(self.db, blank["id"])

        source = self._synthesis(
            synthesis_order_id="SYN-P",
            project_code="P3",
            target_name="PD1",
            target_codes=["T9"],
            mouse_strain="RNKO",
            pm="李四",
            order_no="CN-P",
            synthesis_code="SC-P",
            batch_label="批P",
            remark="检测\n备注",
            eng_result="仍不抄",
        )
        order = service.handoff_from_synthesis(self.db, source.id)
        self._attach(order["id"], service.KIND_INBOUND, service.KIND_TX_SHEET)
        handed = service.handoff_to_transfection(self.db, order["id"], created_by="杨静")
        self.assertEqual(handed["status"], service.STATUS_HANDED)
        self.assertRegex(handed["transfection_order_id"], TRF_RE)
        tx = self.db.query(MolecularTransfectionOrder).one()
        self.assertEqual(tx.transfection_type, "质粒转染")
        self.assertNotEqual(tx.transfection_type, "PCR转染")
        self.assertEqual(tx.status, "待转染")
        self.assertEqual(tx.priority, "加急")
        self.assertEqual(tx.transfection_order_id, handed["transfection_order_id"])
        self.assertEqual(tx.project_code, "P3")
        self.assertEqual(tx.target_name, "PD1")
        self.assertEqual(tx.target_codes, ["T9"])
        self.assertEqual(tx.mouse_strain, "RNKO")
        self.assertEqual(tx.pm, "李四")
        self.assertEqual(tx.source_order_no, "CN-P")
        self.assertEqual(tx.synthesis_code, "SC-P")
        self.assertEqual(tx.batch_label, "批P")
        self.assertEqual(tx.detection_remark, "检测\n备注")
        self.assertIsNone(tx.remark)
        self.assertEqual(handed["detection_remark"], "检测\n备注")
        self.db.refresh(source)
        self.assertEqual(source.status, "待转染")
        self.assertEqual(source.order_no, order["group_a_order_id"])
        self.assertEqual(source.remark, "检测\n备注")
        self.assertEqual(source.eng_result, "仍不抄")
        self.assertIsNone(tx.instrument_on)
        self.assertIsNone(tx.source_discovery_id)
        self.assertIsNone(tx.source_library_order_id)
        self.assertEqual(self.db.query(MolecularTransfectionOrder).count(), 1)
        with self.assertRaisesRegex(ValueError, "已经交过"):
            service.handoff_to_transfection(self.db, order["id"])
        with self.assertRaisesRegex(ValueError, "已经交过"):
            service.conclude(self.db, order["id"])

    def test_strategy_file_stores_sheet_and_rejects_other_types(self):
        order = service.save(self.db, {})
        with tempfile.TemporaryDirectory() as folder:
            with patch("modules.molecular_cell.group_a.service._uploads_root", return_value=Path(folder)):
                with self.assertRaisesRegex(ValueError, "xlsx"):
                    service.add_file(self.db, order["id"], "note.txt", b"abc")
                self.db.rollback()
                saved = service.add_file(self.db, order["id"], "策略.xlsx", b"PK")
                file_id = saved["files"][0]["id"]
                disk_path, download_name = service.file_download(self.db, file_id)
                self.assertEqual(download_name, "策略.xlsx")
                Path(disk_path).unlink()
                with self.assertRaisesRegex(NotFoundError, service.MISSING_FILE):
                    service.file_download(self.db, file_id)
        self.assertEqual(saved["files"][0]["original_name"], "策略.xlsx")
        self.assertTrue(saved["files"][0]["storage_path"].startswith("/group_a/"))

    def test_terminal_order_rejects_start_and_stamps_preserve_existing_dates(self):
        order = service.save(self.db, {"project_code": "P-STAMP"})
        first = service.save(self.db, {"id": order["id"], "start_date": "2026-01-10", "mark_started": True})
        second = service.save(self.db, {"id": order["id"], "start_date": "2026-01-20", "mark_started": True})
        self.assertEqual(first["start_date"], "2026-01-10")
        self.assertEqual(first["status"], service.STATUS_BUILDING)
        self.assertEqual(second["start_date"], "2026-01-10")
        self.assertEqual(second["status"], service.STATUS_BUILDING)

        self._mark_sheet(order["id"])
        concluded = service.conclude(self.db, order["id"])
        self.assertEqual(concluded["status"], service.STATUS_CONCLUDED)
        with self.assertRaisesRegex(ConflictError, "当前状态不能再点开始"):
            service.save(self.db, {"id": order["id"], "mark_started": True})
        self.db.rollback()
        with self.assertRaisesRegex(ConflictError, "当前状态不能再点开始"):
            service.save(self.db, {"id": order["id"], "start_date": "2026-02-01"})
        self.db.rollback()
        echoed = service.save(self.db, {"id": order["id"], "start_date": "2026-01-10", "project_code": "P-ECHO"})
        self.assertEqual(echoed["project_code"], "P-ECHO")

        handed = service.save(self.db, {"project_code": "P-HAND"})
        self._attach(handed["id"], service.KIND_INBOUND, service.KIND_TX_SHEET)
        service.handoff_to_transfection(self.db, handed["id"])
        with self.assertRaisesRegex(ConflictError, "当前状态不能再点开始"):
            service.save(self.db, {"id": handed["id"], "mark_started": True})
        self.db.rollback()

    def test_source_status_moves_on_place_and_start_but_not_on_conclude(self):
        source = self._synthesis(
            synthesis_order_id="SYN-ST",
            order_no="CN-ST",
            remark="检测\n备注",
            status="合成中",
        )
        order = service.handoff_from_synthesis(self.db, source.id)
        self.db.refresh(source)
        self.assertEqual(source.status, "待构建")
        self.assertEqual(source.order_no, order["group_a_order_id"])
        self.assertEqual(source.remark, "检测\n备注")
        service.save(self.db, {"id": order["id"], "mark_started": True})
        self.db.refresh(source)
        self.assertEqual(source.status, "构建中")
        source.status = "待检测"
        self.db.commit()
        service.save(self.db, {"id": order["id"], "mark_started": True})
        self.db.refresh(source)
        self.assertEqual(source.status, "待检测")
        self.assertEqual(source.order_no, order["group_a_order_id"])
        self._mark_sheet(order["id"])
        done = service.conclude(self.db, order["id"])
        self.assertEqual(done["status"], service.STATUS_CONCLUDED)
        self.db.refresh(source)
        self.assertEqual(source.status, "待检测")

    def test_finish_moves_source_to_build_done_without_rewinding(self):
        source = self._synthesis(synthesis_order_id="SYN-FIN", order_no="CN-FIN", status="合成中")
        order = service.handoff_from_synthesis(self.db, source.id)
        service.save(self.db, {"id": order["id"], "mark_started": True})
        finished = service.save(self.db, {"id": order["id"], "mark_finished": True})
        self.db.refresh(source)
        self.assertEqual(finished["status"], service.STATUS_WAIT_HANDOFF)
        self.assertEqual(source.status, "构建完成")
        self.assertEqual(source.order_no, order["group_a_order_id"])
        service.save(self.db, {"id": order["id"], "mark_started": True})
        self.db.refresh(source)
        self.assertEqual(source.status, "构建完成")
        for later in ("待转染", "转染中", "待检测", "检测中", "已完成", "已取消"):
            source.status = later
            self.db.commit()
            again = service.save(self.db, {"id": order["id"], "mark_finished": True})
            self.db.refresh(source)
            self.assertEqual(again["status"], service.STATUS_WAIT_HANDOFF)
            self.assertEqual(source.status, later)

        bare = service.save(self.db, {"project_code": "P-NOSRC"})
        self.assertEqual(
            service.save(self.db, {"id": bare["id"], "mark_finished": True})["status"],
            service.STATUS_WAIT_HANDOFF,
        )

        cancelled = self._synthesis(synthesis_order_id="SYN-CXL", status="已取消")
        cancelled_order = service.handoff_from_synthesis(self.db, cancelled.id)
        cancelled.status = "已取消"
        self.db.commit()
        closed = service.save(self.db, {"id": cancelled_order["id"], "mark_finished": True})
        self.db.refresh(cancelled)
        self.assertEqual(closed["status"], service.STATUS_WAIT_HANDOFF)
        self.assertEqual(cancelled.status, "已取消")

    def test_start_and_finish_write_new_statuses_without_touching_plain_dates(self):
        created = service.save(self.db, {"project_code": "P-FLOW"})
        self.assertEqual(created["status"], service.STATUS_PENDING)
        self.assertIsNone(created["start_date"])
        today = today_local().isoformat()
        started = service.save(self.db, {"id": created["id"], "mark_started": True})
        self.assertEqual(started["status"], service.STATUS_BUILDING)
        self.assertEqual(started["start_date"], today)
        finished = service.save(self.db, {"id": created["id"], "mark_finished": True})
        self.assertEqual(finished["status"], service.STATUS_WAIT_HANDOFF)
        self.assertEqual(finished["conclude_date"], today)
        self.assertEqual(finished["start_date"], today)
        stored = self.db.get(MolecularGroupAOrder, created["id"])
        self.assertEqual(stored.status, service.STATUS_WAIT_HANDOFF)

        closed = service.save(self.db, {"project_code": "P-CLOSED"})
        self._mark_sheet(closed["id"])
        concluded = service.conclude(self.db, closed["id"])
        self.assertEqual(concluded["status"], service.STATUS_CONCLUDED)
        self.assertIsNone(concluded["conclude_date"])
        stamped = service.save(self.db, {"id": closed["id"], "mark_finished": True})
        self.assertEqual(stamped["status"], service.STATUS_CONCLUDED)
        self.assertEqual(stamped["conclude_date"], today)
        stored_closed = self.db.get(MolecularGroupAOrder, closed["id"])
        self.assertEqual(stored_closed.status, service.STATUS_CONCLUDED)

    def test_legacy_statuses_display_as_new_rules_without_rewriting(self):
        bare = MolecularGroupAOrder(group_a_order_id="AGR-LEGACY-BARE", status="进行中", target_codes=[])
        started = MolecularGroupAOrder(
            group_a_order_id="AGR-LEGACY-START",
            status="进行中",
            start_date=date(2026, 12, 1),
            target_codes=[],
        )
        ended = MolecularGroupAOrder(
            group_a_order_id="AGR-LEGACY-END",
            status="进行中",
            conclude_date=date(2026, 12, 2),
            target_codes=[],
        )
        closed = MolecularGroupAOrder(group_a_order_id="AGR-LEGACY-CLOSED", status="已结题", target_codes=[])
        handed = MolecularGroupAOrder(group_a_order_id="AGR-LEGACY-HANDED", status="已交转染", target_codes=[])
        self.db.add_all([bare, started, ended, closed, handed])
        self.db.commit()
        for row in (bare, started, ended, closed, handed):
            self.db.refresh(row)

        listed = {
            item["group_a_order_id"]: item
            for item in service.get_list(self.db, {"limit": 50})["items"]
        }
        self.assertEqual(listed["AGR-LEGACY-BARE"]["status"], "待构建")
        self.assertEqual(listed["AGR-LEGACY-START"]["status"], "构建中")
        self.assertEqual(listed["AGR-LEGACY-END"]["status"], "待交接")
        self.assertEqual(listed["AGR-LEGACY-CLOSED"]["status"], "结题")
        self.assertEqual(listed["AGR-LEGACY-HANDED"]["status"], "已完成")

        saved = service.save(self.db, {"id": bare.id, "project_code": "P-LEGACY"})
        self.assertEqual(saved["status"], "待构建")
        self.assertEqual(saved["project_code"], "P-LEGACY")
        self.db.refresh(bare)
        self.db.refresh(started)
        self.db.refresh(ended)
        self.db.refresh(closed)
        self.db.refresh(handed)
        self.assertEqual(bare.status, "进行中")
        self.assertEqual(started.status, "进行中")
        self.assertEqual(ended.status, "进行中")
        self.assertEqual(closed.status, "已结题")
        self.assertEqual(handed.status, "已交转染")

        stats = service.get_list(self.db, {})["stats"]
        self.assertEqual(stats["待构建"], 1)
        self.assertEqual(stats["构建中"], 1)
        self.assertEqual(stats["待交接"], 1)
        self.assertEqual(stats["已完成"], 2)
        pending = service.get_list(self.db, {"status": "待构建", "limit": 50})
        self.assertEqual([item["group_a_order_id"] for item in pending["items"]], ["AGR-LEGACY-BARE"])
        building = service.get_list(self.db, {"status": "构建中", "limit": 50})
        self.assertEqual([item["group_a_order_id"] for item in building["items"]], ["AGR-LEGACY-START"])
        waiting = service.get_list(self.db, {"status": "待交接", "limit": 50})
        self.assertEqual([item["group_a_order_id"] for item in waiting["items"]], ["AGR-LEGACY-END"])
        done = service.get_list(self.db, {"status": "已完成", "limit": 50})
        self.assertEqual(
            sorted(item["group_a_order_id"] for item in done["items"]),
            ["AGR-LEGACY-CLOSED", "AGR-LEGACY-HANDED"],
        )
        self.assertEqual(done["stats"]["已完成"], 2)
        self.assertEqual(done["stats"]["待构建"], 1)

    def test_display_priority_is_terminal_then_dates_and_does_not_rewrite(self):
        specs = (
            ("AGR-PRI-DONE", "已完成", None, None, "已完成"),
            ("AGR-PRI-HANDED", "已交转染", date(2026, 1, 1), date(2026, 1, 2), "已完成"),
            ("AGR-PRI-CLOSED", "结题", None, date(2026, 1, 2), "结题"),
            ("AGR-PRI-OLD", "已结题", date(2026, 1, 1), None, "结题"),
            ("AGR-PRI-END", "待构建", None, date(2026, 1, 2), "待交接"),
            ("AGR-PRI-BOTH", "构建中", date(2026, 1, 1), date(2026, 1, 2), "待交接"),
            ("AGR-PRI-START", "待交接", date(2026, 1, 1), None, "构建中"),
            ("AGR-PRI-BARE", "构建中", None, None, "待构建"),
            ("AGR-PRI-OPEN", "进行中", None, None, "待构建"),
        )
        rows = []
        for order_id, status, start_date, conclude_date, _shown in specs:
            row = MolecularGroupAOrder(
                group_a_order_id=order_id,
                status=status,
                start_date=start_date,
                conclude_date=conclude_date,
                target_codes=[],
            )
            rows.append(row)
        self.db.add_all(rows)
        self.db.commit()
        listed = {
            item["group_a_order_id"]: item
            for item in service.get_list(self.db, {"limit": 50})["items"]
        }
        for order_id, status, _start, _end, shown in specs:
            self.assertEqual(listed[order_id]["status"], shown, order_id)
        saved = service.save(self.db, {"id": rows[4].id, "project_code": "P-PRI"})
        self.assertEqual(saved["status"], "待交接")
        self.db.refresh(rows[4])
        self.assertEqual(rows[4].status, "待构建")
        self.assertEqual(rows[4].project_code, "P-PRI")
        stats = service.get_list(self.db, {})["stats"]
        self.assertEqual(stats["待构建"], 2)
        self.assertEqual(stats["构建中"], 1)
        self.assertEqual(stats["待交接"], 2)
        self.assertEqual(stats["已完成"], 4)
        waiting = service.get_list(self.db, {"status": "待交接", "limit": 50})
        self.assertEqual(
            sorted(item["group_a_order_id"] for item in waiting["items"]),
            ["AGR-PRI-BOTH", "AGR-PRI-END"],
        )

    def test_sheets_gate_conclude_and_handoff_and_delete_keeps_source(self):
        bare = service.save(self.db, {"project_code": "P-BARE"})
        with self.assertRaisesRegex(ValueError, "请先上传入库单"):
            service.conclude(self.db, bare["id"])
        self.db.rollback()
        self.assertEqual(self.db.get(MolecularGroupAOrder, bare["id"]).status, service.STATUS_PENDING)

        self._uploads()
        with self.assertRaisesRegex(ValueError, "xlsx"):
            service.add_file(self.db, bare["id"], "入库.csv", b"a,b", file_kind=service.KIND_INBOUND)
        self.db.rollback()
        service.add_file(self.db, bare["id"], "策略.csv", b"a,b")
        replaced = service.add_file(self.db, bare["id"], "入库单.xlsx", b"INBOUND", file_kind=service.KIND_INBOUND)
        replaced = service.add_file(self.db, bare["id"], "入库单2.xlsx", b"IN2", file_kind=service.KIND_INBOUND)
        inbound = [item for item in replaced["files"] if item["file_kind"] == service.KIND_INBOUND]
        strategy = [item for item in replaced["files"] if not item["file_kind"]]
        self.assertEqual(len(inbound), 1)
        self.assertEqual(inbound[0]["original_name"], "入库单2.xlsx")
        self.assertEqual(len(strategy), 1)
        self.assertEqual(replaced["status"], service.STATUS_PENDING)
        done = service.conclude(self.db, bare["id"])
        self.assertEqual(done["status"], service.STATUS_CONCLUDED)
        self.assertEqual(self.db.query(MolecularTransfectionOrder).count(), 0)

        source = self._synthesis(synthesis_order_id="SYN-DEL", status="合成中", order_no="CN-DEL")
        order = service.handoff_from_synthesis(self.db, source.id)
        only_in = service.add_file(self.db, order["id"], "只有入库.xlsx", b"INBOUND", file_kind=service.KIND_INBOUND)
        self.assertEqual(only_in["status"], service.STATUS_PENDING)
        with self.assertRaisesRegex(ValueError, "请先上传转染单"):
            service.handoff_to_transfection(self.db, order["id"])
        self.db.rollback()
        self.assertEqual(self.db.query(MolecularTransfectionOrder).count(), 0)
        sheet_body = _protein_xlsx()
        service.add_file(self.db, order["id"], "转染单.xlsx", sheet_body, file_kind=service.KIND_TX_SHEET)
        handed = service.handoff_to_transfection(self.db, order["id"], created_by="杨静")
        self.assertEqual(handed["status"], service.STATUS_HANDED)
        self.assertEqual(self.db.query(MolecularTransfectionProtein).count(), 1)
        tx = self.db.query(MolecularTransfectionOrder).filter_by(transfection_order_id=handed["transfection_order_id"]).one()
        self.assertEqual(tx.synthetic_count, 1)
        sheet = self.db.query(MolecularTransfectionFile).one()
        self.assertEqual(sheet.order_id, tx.id)
        self.assertEqual(sheet.original_name, "转染单.xlsx")
        path, name = transfection_service.file_download(self.db, sheet.id)
        self.assertEqual(name, "转染单.xlsx")
        self.assertEqual(path.read_bytes(), sheet_body)
        self.assertEqual(self.db.query(MolecularTransfectionFile).count(), 1)
        group_paths = [service._full_path(item["storage_path"]) for item in handed["files"]]
        self.db.refresh(source)
        self.assertEqual(source.status, "待转染")
        source_status = source.status
        tx_status = tx.status
        removed = service.delete_order(self.db, order["id"])
        self.assertEqual(removed["id"], order["id"])
        self.assertIsNone(self.db.get(MolecularGroupAOrder, order["id"]))
        self.assertEqual(self.db.query(MolecularGroupAFile).filter_by(order_id=order["id"]).count(), 0)
        for group_path in group_paths:
            self.assertFalse(group_path.exists())
        self.db.refresh(source)
        self.assertEqual(source.status, source_status)
        self.assertEqual(source.order_no, order["group_a_order_id"])
        kept = self.db.get(MolecularTransfectionOrder, tx.id)
        self.assertEqual(kept.status, tx_status)
        self.assertEqual(transfection_service.file_download(self.db, sheet.id)[0].read_bytes(), sheet_body)
        old_code = order["group_a_order_id"]
        again = service.handoff_from_synthesis(self.db, source.id)
        self.db.refresh(source)
        self.assertNotEqual(again["group_a_order_id"], old_code)
        self.assertEqual(again["source_order_no"], old_code)
        self.assertEqual(source.order_no, again["group_a_order_id"])
        self.assertEqual(again["source_synthesis_order_id"], source.id)
        self.assertEqual(
            self.db.query(MolecularGroupAOrder).filter_by(source_synthesis_order_id=source.id).count(),
            1,
        )

    def test_handoff_imports_sheet_writes_layout_and_reimport_can_rebuild(self):
        plain = service.save(self.db, {"project_code": "P-LAY", "target_name": "CD19"})
        self._uploads()
        service.add_file(self.db, plain["id"], "入库.xlsx", b"INBOUND", file_kind=service.KIND_INBOUND)
        service.add_file(self.db, plain["id"], "坏的.xlsx", b"not-excel", file_kind=service.KIND_TX_SHEET)
        with self.assertRaisesRegex(ValueError, "不是能解析的 Excel"):
            service.handoff_to_transfection(self.db, plain["id"])
        self.db.rollback()
        self.assertIsNone(self.db.get(MolecularGroupAOrder, plain["id"]).transfection_order_id)
        self.assertEqual(self.db.query(MolecularTransfectionOrder).count(), 0)

        service.add_file(
            self.db,
            plain["id"],
            "重复.xlsx",
            _protein_xlsx((("Ab1", "H1", "L1"), ("Ab1", "H2", "L2"))),
            file_kind=service.KIND_TX_SHEET,
        )
        with self.assertRaisesRegex(ValueError, "重复"):
            service.handoff_to_transfection(self.db, plain["id"])
        self.db.rollback()
        self.assertEqual(self.db.query(MolecularTransfectionOrder).count(), 0)
        self.assertEqual(self.db.query(MolecularTransfectionProtein).count(), 0)

        service.add_file(
            self.db,
            plain["id"],
            "竖排.xlsx",
            _protein_xlsx((("V1", "HV1", "LV1"), ("V2", "HV2", ""))),
            file_kind=service.KIND_TX_SHEET,
        )
        vertical = service.handoff_to_transfection(self.db, plain["id"], created_by="杨静")
        vertical_tx = self.db.query(MolecularTransfectionOrder).filter_by(
            transfection_order_id=vertical["transfection_order_id"]
        ).one()
        self.assertEqual(vertical_tx.synthetic_count, 2)
        self.assertEqual(
            [
                row.well_no
                for row in self.db.query(SynthesisSupernatantWell)
                .filter_by(order_no=vertical_tx.transfection_order_id)
                .order_by(SynthesisSupernatantWell.id)
            ],
            ["A01", "B01"],
        )
        listed = transfection_service.get_list(self.db, {"transfection_order_id": vertical_tx.transfection_order_id})
        self.assertEqual(listed["items"][0]["protein_count"], 2)
        self.assertIsNone(listed["items"][0]["synthesis_order_id"])

        source = self._synthesis(synthesis_order_id="SYN-LAY", order_no="CN-LAY", status="构建完成")
        order = service.handoff_from_synthesis(self.db, source.id)
        for name, well in (("Exact1", "C03"), ("Exact2", "D04")):
            self.db.add(SynthesisSupernatantWell(
                order_no="CN-LAY",
                corp_name="内部",
                plate_no="S1",
                well_no=well,
                sample_name=name,
                not_synthesized=False,
            ))
        self.db.commit()
        service.add_file(self.db, order["id"], "入库.xlsx", b"INBOUND", file_kind=service.KIND_INBOUND)
        service.add_file(
            self.db,
            order["id"],
            "沿用.xlsx",
            _protein_xlsx((("Exact2", "H2", "L2"), ("Exact1", "H1", "L1"))),
            file_kind=service.KIND_TX_SHEET,
        )
        handed = service.handoff_to_transfection(self.db, order["id"], created_by="杨静")
        tx = self.db.query(MolecularTransfectionOrder).filter_by(
            transfection_order_id=handed["transfection_order_id"]
        ).one()
        self.assertEqual(tx.synthetic_count, 2)
        self.assertEqual(tx.source_order_no, "CN-LAY")
        self.assertEqual(tx.priority, "加急")
        copied = {
            (row.plate_no, row.well_no, row.sample_name)
            for row in self.db.query(SynthesisSupernatantWell).filter_by(order_no=tx.transfection_order_id)
        }
        self.assertEqual(copied, {("S1", "C03", "Exact1"), ("S1", "D04", "Exact2")})
        self.db.refresh(source)
        self.assertEqual(source.status, "待转染")
        open_row = transfection_service.get_list(self.db, {"transfection_order_id": tx.transfection_order_id})
        self.assertIsNone(open_row["items"][0]["synthesis_order_id"])

        again = service.reimport_handoff_sheet(self.db, tx.transfection_order_id, created_by="杨静")
        self.assertEqual((again["protein_count"], again["synthetic_count"]), (2, 2))
        self.assertEqual(
            self.db.query(SynthesisSupernatantWell).filter_by(order_no=tx.transfection_order_id).count(),
            2,
        )

        code = tx.transfection_order_id
        tx_id = tx.id
        for item in self.db.query(MolecularTransfectionItem).filter_by(order_id=tx_id):
            self.db.delete(item)
        self.db.flush()
        for protein in self.db.query(MolecularTransfectionProtein).filter(
            MolecularTransfectionProtein.source_order_id == tx_id
        ):
            self.db.delete(protein)
        file_row = self.db.query(MolecularTransfectionFile).filter_by(order_id=tx_id).one()
        disk = service._full_path(file_row.storage_path)
        self.db.delete(file_row)
        for well in self.db.query(SynthesisSupernatantWell).filter_by(order_no=code):
            self.db.delete(well)
        self.db.delete(tx)
        self.db.commit()
        disk.unlink(missing_ok=True)
        self.assertIsNone(self.db.query(MolecularTransfectionOrder).filter_by(transfection_order_id=code).one_or_none())

        rebuilt = service.reimport_handoff_sheet(self.db, code, created_by="杨静")
        self.assertEqual(rebuilt["transfection_order_id"], code)
        self.assertEqual(rebuilt["protein_count"], 2)
        self.assertEqual(rebuilt["synthetic_count"], 2)
        self.db.refresh(source)
        self.assertEqual(source.status, "待转染")
        restored = {
            (row.plate_no, row.well_no, row.sample_name)
            for row in self.db.query(SynthesisSupernatantWell).filter_by(order_no=code)
        }
        self.assertEqual(restored, {("S1", "C03", "Exact1"), ("S1", "D04", "Exact2")})

        rebuilt_row = self.db.query(MolecularTransfectionOrder).filter_by(transfection_order_id=code).one()
        moved = transfection_service.handoff_to_synthesis(self.db, rebuilt_row.id, created_by="杨静")
        self.assertEqual(moved["synthesis_order_id"], "SYN-LAY")
        self.db.refresh(source)
        self.assertEqual(source.status, "待检测")
        with self.assertRaisesRegex(ValueError, "已交接到合成与验证 SYN-LAY"):
            transfection_service.handoff_to_synthesis(self.db, rebuilt_row.id)
        self.db.rollback()
        with self.assertRaisesRegex(ValueError, "蛋白清单不能再改"):
            service.reimport_handoff_sheet(self.db, code)

    def test_deleting_plasmid_reopens_group_a_without_touching_source_or_files(self):
        source = self._synthesis(synthesis_order_id="SYN-REOPEN", status="构建完成", order_no="CN-REOPEN")
        order = service.handoff_from_synthesis(self.db, source.id)
        self._attach(order["id"], service.KIND_INBOUND, service.KIND_TX_SHEET)
        group = self.db.get(MolecularGroupAOrder, order["id"])
        group.start_date = date(2026, 12, 1)
        group.conclude_date = date(2026, 12, 2)
        self.db.commit()
        handed = service.handoff_to_transfection(self.db, order["id"], created_by="杨静")
        self.assertEqual(handed["status"], service.STATUS_HANDED)
        code = handed["transfection_order_id"]
        tx = self.db.query(MolecularTransfectionOrder).filter_by(transfection_order_id=code).one()
        file_ids = [item["id"] for item in handed["files"]]
        self.db.refresh(source)
        self.assertEqual(source.status, "待转染")
        source_updated = source.updated_at

        transfection_service.delete_order(self.db, tx.id)

        self.assertIsNone(self.db.get(MolecularTransfectionOrder, tx.id))
        reopened = self.db.get(MolecularGroupAOrder, order["id"])
        self.assertEqual(reopened.status, service.STATUS_WAIT_HANDOFF)
        self.assertIsNone(reopened.transfection_order_id)
        kept = self.db.query(MolecularGroupAFile).filter_by(order_id=order["id"]).order_by(MolecularGroupAFile.id).all()
        self.assertEqual([item.id for item in kept], file_ids)
        self.assertEqual(sorted(item.file_kind for item in kept), [service.KIND_INBOUND, service.KIND_TX_SHEET])
        self.db.refresh(source)
        self.assertEqual(source.status, "待转染")
        self.assertEqual(source.updated_at, source_updated)
        listed = service.get_list(self.db, {"keyword": order["group_a_order_id"], "limit": 20})
        self.assertEqual(listed["items"][0]["status"], service.STATUS_WAIT_HANDOFF)
        self.assertIsNone(listed["items"][0]["transfection_order_id"])

        again = service.handoff_to_transfection(self.db, order["id"], created_by="杨静")
        self.assertEqual(again["status"], service.STATUS_HANDED)
        self.assertTrue(again["transfection_order_id"])
        self.assertNotEqual(again["transfection_order_id"], code)
        self.db.refresh(source)
        self.assertEqual(source.status, "待转染")

    def test_delete_leaves_concluded_group_a_and_pcr_does_not_reopen(self):
        plasmid = transfection_service.save(self.db, {"transfection_type": transfection_service.TYPE_PLASMID})
        legacy = transfection_service.save(self.db, {"transfection_type": transfection_service.TYPE_PLASMID})
        concluded = MolecularGroupAOrder(
            group_a_order_id="AGR-KEEP-CLOSED",
            status=service.STATUS_CONCLUDED,
            transfection_order_id=plasmid["transfection_order_id"],
            target_codes=[],
        )
        old_closed = MolecularGroupAOrder(
            group_a_order_id="AGR-KEEP-OLD",
            status=service.LEGACY_CONCLUDED,
            transfection_order_id=legacy["transfection_order_id"],
            target_codes=[],
        )
        self.db.add_all([concluded, old_closed])
        self.db.commit()
        transfection_service.delete_order(self.db, plasmid["id"])
        transfection_service.delete_order(self.db, legacy["id"])
        self.db.refresh(concluded)
        self.db.refresh(old_closed)
        self.assertEqual(concluded.status, service.STATUS_CONCLUDED)
        self.assertEqual(concluded.transfection_order_id, plasmid["transfection_order_id"])
        self.assertEqual(old_closed.status, service.LEGACY_CONCLUDED)
        self.assertEqual(old_closed.transfection_order_id, legacy["transfection_order_id"])

        pcr = transfection_service.save(self.db, {"transfection_type": transfection_service.TYPE_PCR})
        linked = MolecularGroupAOrder(
            group_a_order_id="AGR-KEEP-PCR",
            status=service.STATUS_HANDED,
            transfection_order_id=pcr["transfection_order_id"],
            target_codes=[],
        )
        self.db.add(linked)
        self.db.commit()
        transfection_service.delete_order(self.db, pcr["id"])
        self.db.refresh(linked)
        self.assertEqual(linked.status, service.STATUS_HANDED)
        self.assertEqual(linked.transfection_order_id, pcr["transfection_order_id"])

    def test_save_checks_expected_only_for_submitted_fields_and_handles_codes_and_blanks(self):
        created = service.save(self.db, {
            "project_code": "P-OLD",
            "target_codes": ["20R062", "20R063"],
            "detection_remark": "第一行\n第二行",
        })
        row_id = created["id"]

        # 空值（None / 空串 / 空白）与空数组基线互通；未提交字段的过期 _expected 不阻塞本次字段保存
        filled_sys = service.save(self.db, {
            "id": row_id,
            "system_order_no": "SO-1",
            "_expected": {
                "system_order_no": "",
                "project_code": "已被别人改过的旧值",
                "group_a_order_id": "AGR-OTHER",
            },
        })
        self.assertEqual(filled_sys["system_order_no"], "SO-1")
        self.assertEqual(filled_sys["project_code"], "P-OLD")

        # 另一人已修改同一字段时拒绝静默覆盖
        with self.assertRaisesRegex(ConflictError, "记录已被其他用户修改"):
            service.save(self.db, {
                "id": row_id,
                "system_order_no": "SO-2",
                "_expected": {"system_order_no": None},
            })
        self.db.rollback()
        self.assertEqual(self.db.get(MolecularGroupAOrder, row_id).system_order_no, "SO-1")

        # target_codes 支持数组与 & 字符串两种旧值表示，不匹配时拒绝覆盖
        updated_codes = service.save(self.db, {
            "id": row_id,
            "target_codes": "T1&T2",
            "_expected": {"target_codes": "20R062&20R063"},
        })
        self.assertEqual(updated_codes["target_codes"], ["T1", "T2"])
        with self.assertRaisesRegex(ConflictError, "记录已被其他用户修改"):
            service.save(self.db, {
                "id": row_id,
                "target_codes": [],
                "_expected": {"target_codes": ["20R062", "20R063"]},
            })
        self.db.rollback()
        cleared_codes = service.save(self.db, {
            "id": row_id,
            "target_codes": "",
            "_expected": {"target_codes": ["T1", "T2"]},
        })
        self.assertEqual(cleared_codes["target_codes"], [])
        readded_codes = service.save(self.db, {
            "id": row_id,
            "target_codes": ["T9"],
            "_expected": {"target_codes": ""},
        })
        self.assertEqual(readded_codes["target_codes"], ["T9"])

        # 多行文本与非法 _expected 结构
        updated_remark = service.save(self.db, {
            "id": row_id,
            "detection_remark": "新备注",
            "_expected": {"detection_remark": "第一行\r\n第二行"},
        })
        self.assertEqual(updated_remark["detection_remark"], "新备注")
        with self.assertRaisesRegex(ValueError, "_expected"):
            service.save(self.db, {"id": row_id, "pm": "甲", "_expected": ["bad"]})
        self.db.rollback()

    def test_batch_save_locks_in_id_order_commits_once_and_preserves_request_order(self):
        source = self._synthesis(synthesis_order_id="SYN-BATCH-1", order_no="CN-B1")
        first = service.save(self.db, {
            "project_code": "P-A1",
            "target_codes": ["20R001", "20R002"],
            "detection_remark": "第一行\n第二行",
        })
        second = service.handoff_from_synthesis(self.db, source.id)
        self._mark_sheet(first["id"], service.KIND_INBOUND)

        lock_sql: list[str] = []

        def _capture_sql(_conn, _cursor, statement, _parameters, _context, _executemany):
            if "molecular_group_a_order" in statement and "ORDER BY" in statement:
                lock_sql.append(statement)

        event.listen(self.engine, "before_cursor_execute", _capture_sql)
        self.addCleanup(event.remove, self.engine, "before_cursor_execute", _capture_sql)

        managed_ids: list[int] = []
        with (
            patch.object(service, "lock_rows_by_id", wraps=service.lock_rows_by_id) as lock_spy,
            patch.object(self.db, "commit", wraps=self.db.commit) as commit_spy,
        ):
            saved = service.batch_save(
                self.db,
                [
                    {
                        "id": second["id"],
                        "_expected": {
                            "pm": None,
                            "conclude_date": None,
                        },
                        "pm": "李四",
                        "conclude_date": "2026-12-15",
                    },
                    {
                        "id": first["id"],
                        "_expected": {
                            "system_order_no": None,
                            "batch_label": None,
                            "target_codes": "20R001&20R002",
                            "detection_remark": "第一行\r\n第二行",
                            "strategy_url": None,
                        },
                        "system_order_no": "SYS-100",
                        "batch_label": "批次一",
                        "target_codes": "T10&T20",
                        "detection_remark": "更新\n备注",
                        "strategy_url": "https://example.com/plan",
                    },
                ],
                can_manage_dates=True,
                managed_ids=managed_ids,
            )

        lock_spy.assert_called_once()
        self.assertEqual(list(lock_spy.call_args.args[2]), [second["id"], first["id"]])
        self.assertTrue(any("ORDER BY molecular_group_a_order.id ASC" in sql for sql in lock_sql), lock_sql)
        commit_spy.assert_called_once()
        self.assertEqual(managed_ids, [second["id"]])

        items = saved["items"]
        self.assertEqual([item["id"] for item in items], [second["id"], first["id"]])
        self.assertEqual(items[0]["pm"], "李四")
        self.assertEqual(items[0]["conclude_date"], "2026-12-15")
        self.assertEqual(items[0]["status"], service.STATUS_WAIT_HANDOFF)
        self.assertEqual(items[0]["source_synthesis_no"], "SYN-BATCH-1")
        self.assertEqual(items[0]["verification_order_no"], "SYN-BATCH-1")
        self.assertEqual(items[1]["system_order_no"], "SYS-100")
        self.assertEqual(items[1]["batch_label"], "批次一")
        self.assertEqual(items[1]["target_codes"], ["T10", "T20"])
        self.assertEqual(items[1]["detection_remark"], "更新\n备注")
        self.assertEqual(items[1]["strategy_url"], "https://example.com/plan")
        self.assertEqual(len(items[1]["files"]), 1)

        # 不做专有打点动作：库存 status 与来源合成单 status 不被改写
        self.db.refresh(source)
        self.assertEqual(source.status, "待构建")
        self.assertEqual(self.db.get(MolecularGroupAOrder, second["id"]).status, service.STATUS_PENDING)

    def test_batch_save_isolated_transaction_rolls_back_all_rows_on_any_error(self):
        first = service.save(self.db, {"project_code": "P-KEEP-1", "pm": "甲"})
        second = service.save(self.db, {"project_code": "P-KEEP-2", "pm": "乙"})
        terminal = service.save(self.db, {"project_code": "P-TERM", "start_date": "2026-12-01"})
        self._mark_sheet(terminal["id"], service.KIND_INBOUND)
        service.conclude(self.db, terminal["id"])

        valid_first = {
            "id": first["id"],
            "_expected": {"project_code": "P-KEEP-1"},
            "project_code": "P-DIRTY",
        }

        invalid_cases = [
            # 缺少 _expected 或 _expected 缺少待写字段
            ([valid_first, {"id": second["id"], "pm": "丙"}], ValueError),
            ([valid_first, {"id": second["id"], "_expected": None, "pm": "丙"}], ValueError),
            ([valid_first, {"id": second["id"], "_expected": ["bad"], "pm": "丙"}], ValueError),
            ([valid_first, {"id": second["id"], "_expected": {}, "pm": "丙"}], ValueError),
            ([
                valid_first,
                {
                    "id": second["id"],
                    "_expected": {"pm": "乙"},
                    "pm": "丙",
                    "batch_label": "漏基线",
                },
            ], ValueError),
            # 重复工单号、非法/缺失 ID、空批、超过 500 条
            ([valid_first, {"id": first["id"], "_expected": {"project_code": "P-KEEP-1"}, "project_code": "DUP"}], ValueError),
            ([{"_expected": {"project_code": None}, "project_code": "NEW"}], ValueError),
            ([{"id": 0, "_expected": {}}], ValueError),
            ([{"id": "abc", "_expected": {}}], ValueError),
            ([], ValueError),
            ([{"id": idx, "_expected": {}} for idx in range(1, 502)], ValueError),
            # 专有动作与只读字段拒绝（即使布尔值为 False 也不得忽略）
            ([valid_first, {"id": second["id"], "_expected": {}, "mark_started": True}], ValueError),
            ([valid_first, {"id": second["id"], "_expected": {}, "mark_started": False}], ValueError),
            ([valid_first, {"id": second["id"], "_expected": {}, "mark_finished": False}], ValueError),
            ([valid_first, {"id": second["id"], "_expected": {}, "group_a_order_id": "AGR-HACK"}], ValueError),
            ([valid_first, {"id": second["id"], "_expected": {}, "status": "结题"}], ValueError),
            ([valid_first, {"id": second["id"], "_expected": {}, "source_synthesis_order_id": 1}], ValueError),
            ([valid_first, {"id": second["id"], "_expected": {}, "source_synthesis_no": "SYN-1"}], ValueError),
            ([valid_first, {"id": second["id"], "_expected": {}, "verification_order_no": "SYN-1"}], ValueError),
            ([valid_first, {"id": second["id"], "_expected": {}, "transfection_order_id": "TRF-1"}], ValueError),
            ([valid_first, {"id": second["id"], "_expected": {}, "files": []}], ValueError),
            ([valid_first, {"id": second["id"], "_expected": {}, "created_by": "hack"}], ValueError),
            ([valid_first, {"id": second["id"], "_expected": {}, "unknown_col": "x"}], ValueError),
            # 字段值校验失败
            ([
                valid_first,
                {
                    "id": second["id"],
                    "_expected": {"strategy_url": None},
                    "strategy_url": "javascript:alert(1)",
                },
            ], ValueError),
            # 终态修改 start_date 冲突
            ([
                valid_first,
                {
                    "id": terminal["id"],
                    "_expected": {"start_date": "2026-12-01"},
                    "start_date": "2026-12-05",
                },
            ], ConflictError),
            # 不存在工单
            ([valid_first, {"id": 999999, "_expected": {"pm": None}, "pm": "无"}], NotFoundError),
        ]

        for batch_items, exc_type in invalid_cases:
            with self.subTest(items=batch_items, exc_type=exc_type):
                with patch.object(self.db, "commit", wraps=self.db.commit) as commit_spy:
                    with self.assertRaises(exc_type):
                        service.batch_save(self.db, batch_items, can_manage_dates=True)
                    commit_spy.assert_not_called()
                    self.assertFalse(self.db.dirty)
                self.db.rollback()
                self.assertEqual(self.db.get(MolecularGroupAOrder, first["id"]).project_code, "P-KEEP-1")
                self.assertEqual(self.db.get(MolecularGroupAOrder, second["id"]).pm, "乙")

        # 服务层管理日期与仅管理码权限隔离：失败整批不落库
        for kwargs, bad_item in (
            (
                {"can_manage_dates": False},
                {"id": second["id"], "_expected": {"start_date": None}, "start_date": "2026-12-08"},
            ),
            (
                {"allow_ordinary_fields": False},
                {"id": second["id"], "_expected": {"pm": "乙"}, "pm": "越权普通列"},
            ),
        ):
            with self.subTest(kwargs=kwargs, bad_item=bad_item):
                with patch.object(self.db, "commit", wraps=self.db.commit) as commit_spy:
                    with self.assertRaises(ForbiddenError):
                        service.batch_save(self.db, [valid_first, bad_item], **kwargs)
                    commit_spy.assert_not_called()
                    self.assertFalse(self.db.dirty)
                self.db.rollback()
                self.assertEqual(self.db.get(MolecularGroupAOrder, first["id"]).project_code, "P-KEEP-1")
                self.assertEqual(self.db.get(MolecularGroupAOrder, second["id"]).pm, "乙")

        # 终态回显未修改的 start_date 仍可改普通字段
        echo_ok = service.batch_save(
            self.db,
            [{
                "id": terminal["id"],
                "_expected": {"start_date": "2026-12-01", "pm": None},
                "start_date": "2026-12-01",
                "pm": "终态回显",
            }],
            can_manage_dates=False,
        )
        self.assertEqual(echo_ok["items"][0]["pm"], "终态回显")

        # 独立会话并发抢先修改第二条后，整批冲突拒写，第一条也不得落库
        with Session(bind=self.engine) as other_db:
            other_row = other_db.get(MolecularGroupAOrder, second["id"])
            other_row.pm = "他人抢先改"
            other_db.commit()
        self.db.expire_all()

        with patch.object(self.db, "commit", wraps=self.db.commit) as commit_spy:
            with self.assertRaises(ConflictError):
                service.batch_save(self.db, [
                    valid_first,
                    {
                        "id": second["id"],
                        "_expected": {"pm": "乙"},
                        "pm": "覆盖失败",
                    },
                ])
            commit_spy.assert_not_called()
            self.assertFalse(self.db.dirty)
        self.db.rollback()
        self.assertEqual(self.db.get(MolecularGroupAOrder, first["id"]).project_code, "P-KEEP-1")
        self.assertEqual(self.db.get(MolecularGroupAOrder, second["id"]).pm, "他人抢先改")


class GroupAHttpPermissionTests(DbTestCase):
    tables = (
        DiscoverySynthesisOrder,
        MolecularGroupAOrder,
        MolecularGroupAFile,
        MolecularTransfectionOrder,
        SysFeatureFlag,
    )

    def _make_client(self, permissions: set[str], *, is_superuser=False, job_no=None):
        from fastapi.testclient import TestClient

        def _override_db():
            yield self.db

        def _override_user():
            return SimpleNamespace(id=2, username="tester", display_name="测试员", is_superuser=is_superuser, job_no=job_no)

        def _override_ctx():
            return UserContext(**vars(_override_user()), roles=[], permissions=sorted(permissions))

        app = create_app()
        app.dependency_overrides[get_db] = _override_db
        app.dependency_overrides[get_current_user] = _override_user
        app.dependency_overrides[get_user_context] = _override_ctx
        return TestClient(app)

    def _synthesis(self, **fields):
        row = DiscoverySynthesisOrder(
            synthesis_order_id=fields.pop("synthesis_order_id", "SYN-HTTP"),
            status=fields.pop("status", "待下单"),
            priority="正常",
            order_kind=fields.pop("order_kind", "改造"),
            supply_mode=fields.pop("supply_mode", "合成到货"),
            **fields,
        )
        self.db.add(row)
        self.db.commit()
        self.db.refresh(row)
        return row

    def test_order_and_attachment_write_permissions(self):
        base = "/api/molecular-cell/group-a"
        page = "molecular.page.group_a"
        edit = "molecular.group_a.edit"
        manage = "molecular.group_a.manage"
        with (
            patch.object(service, "save", return_value={"id": 1}) as save,
            patch.object(service, "upload_file", return_value={}) as upload,
            patch.object(service, "delete_file", return_value={}) as delete,
        ):
            for codes, identity, expected in (
                ({page}, {}, 403),
                ({edit}, {}, 403),
                ({manage}, {}, 403),
                ({page, "molecular.group_a.handoff", "molecular.group_a.place_from_synthesis"}, {}, 403),
                ({page, edit}, {}, 200),
                ({page, manage}, {}, 200),
                ({page}, {"job_no": "BJ1404"}, 200),
                (set(), {"is_superuser": True}, 200),
            ):
                with self.subTest(codes=codes, identity=identity):
                    client = self._make_client(codes, **identity)
                    for mock in (save, upload, delete):
                        mock.reset_mock()
                    for payload in ({}, {"id": 1, "project_code": "P1"}):
                        self.assertEqual(client.post(f"{base}/save", json=payload).status_code, expected)
                    response = client.post(f"{base}/files/upload", data={"order_id": 1}, files={"file": ("a.csv", b"a")})
                    self.assertEqual(response.status_code, expected)
                    self.assertEqual(client.post(f"{base}/files/delete", json={"id": 1}).status_code, expected)
                    self.assertEqual((save.call_count, upload.call_count, delete.call_count),
                                     (2, 1, 1) if expected == 200 else (0, 0, 0))
                    if identity.get("is_superuser"):
                        self.assertEqual(client.post(f"{base}/save", json={"id": 1, "mark_started": True}).status_code, 403)

    @mock_download_drm
    def test_page_can_read_and_download_but_only_editors_can_save(self):
        denied = self._make_client(set())
        self.assertEqual(denied.post("/api/molecular-cell/group-a/list", json={}).status_code, 403)
        self.assertEqual(denied.post("/api/molecular-cell/group-a/save", json={}).status_code, 403)

        page = self._make_client({"molecular.page.group_a"})
        self.assertEqual(page.post("/api/molecular-cell/group-a/list", json={}).status_code, 200)
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "a.csv"
            path.write_bytes(b"a")
            with patch.object(service, "file_download", return_value=(path, path.name)):
                response = page.get("/api/molecular-cell/group-a/files/1")
                self.assertEqual(response.status_code, 200)
                self.assertEqual(unpack_download(response.content), b"a")
                self.assertEqual(path.read_bytes(), b"a")

        editor = self._make_client({"molecular.page.group_a", "molecular.group_a.edit"})
        saved = editor.post("/api/molecular-cell/group-a/save", json={"project_code": "P1"})
        self.assertEqual(saved.status_code, 200, saved.text)
        body = saved.json()["data"]
        self.assertIsNone(body["system_order_no"])
        self.assertIsNone(body["source_order_no"])
        self.assertIsNone(body["synthesis_code"])
        self.assertIsNone(body["batch_label"])
        self.assertIsNone(body["detection_remark"])
        self.assertRegex(body["group_a_order_id"], AGR_RE)
        typed = editor.post("/api/molecular-cell/group-a/save", json={
            "id": body["id"],
            "source_order_no": " H1 ",
            "synthesis_code": " S1 ",
            "batch_label": " B1 ",
            "detection_remark": " 检测\n备注 ",
        })
        self.assertEqual(typed.status_code, 200, typed.text)
        typed_body = typed.json()["data"]
        self.assertEqual(typed_body["source_order_no"], "H1")
        self.assertEqual(typed_body["synthesis_code"], "S1")
        self.assertEqual(typed_body["batch_label"], "B1")
        self.assertEqual(typed_body["detection_remark"], "检测\n备注")
        self.assertEqual(typed_body["status"], "待构建")
        self.assertEqual(typed_body["project_code"], "P1")
        for field in ("start_date", "conclude_date", "mark_started", "mark_finished"):
            value = True if field.startswith("mark_") else "2026-12-11"
            date_denied = editor.post("/api/molecular-cell/group-a/save", json={"id": body["id"], field: value})
            self.assertEqual(date_denied.status_code, 403)
        blocked = editor.post("/api/molecular-cell/group-a/handoff_synthesis", json={"synthesis_id": 1})
        self.assertEqual(blocked.status_code, 403)
        for path, payload in (
            ("/conclude", {"id": body["id"]}),
            ("/handoff_transfection", {"id": body["id"]}),
            ("/delete", {"id": body["id"]}),
        ):
            response = editor.post(f"/api/molecular-cell/group-a{path}", json=payload)
            self.assertEqual(response.status_code, 403, path)

        handoff = self._make_client({"molecular.group_a.handoff"})
        still_blocked = handoff.post("/api/molecular-cell/group-a/handoff_synthesis", json={"synthesis_id": 1})
        self.assertEqual(still_blocked.status_code, 403)
        for path, payload in (
            ("/conclude", {"id": 99999}),
            ("/handoff_transfection", {"id": 99999}),
            ("/delete", {"id": 99999}),
        ):
            response = handoff.post(f"/api/molecular-cell/group-a{path}", json=payload)
            self.assertEqual(response.status_code, 403, path)
        manage = self._make_client({"molecular.group_a.manage"})
        for path, payload in (
            ("/conclude", {"id": 99999}),
            ("/handoff_transfection", {"id": 99999}),
            ("/delete", {"id": 99999}),
        ):
            response = manage.post(f"/api/molecular-cell/group-a{path}", json=payload)
            self.assertNotEqual(response.status_code, 403, path)
        missing_sheet = manage.post("/api/molecular-cell/group-a/conclude", json={"id": body["id"]})
        self.assertEqual(missing_sheet.status_code, 422)
        self.assertIn("入库单", missing_sheet.json()["message"])
        # 仅有 manage 但无 page：点开始/改日期不能夹带修改普通字段或新建工单
        self.assertEqual(
            manage.post("/api/molecular-cell/group-a/save", json={"mark_started": True, "project_code": "NEW-SMUGGLE"}).status_code,
            403,
        )
        self.assertEqual(
            manage.post("/api/molecular-cell/group-a/save", json={"id": body["id"], "mark_started": True, "project_code": "SMUGGLE"}).status_code,
            403,
        )
        self.assertEqual(manage.post("/api/molecular-cell/group-a/save", json={"id": body["id"], "mark_started": True}).status_code, 200)
        self.assertEqual(manage.post("/api/molecular-cell/group-a/save", json={"id": body["id"], "conclude_date": "2026-12-11"}).status_code, 200)
        self.assertEqual(self.db.get(MolecularGroupAOrder, body["id"]).project_code, "P1")

    def test_place_from_synthesis_rejects_other_kinds_and_a_second_time(self):
        place = self._make_client({"molecular.group_a.place_from_synthesis"})
        normal = self._synthesis(
            synthesis_order_id="SYN-N",
            order_kind="常规合成",
            order_no="CN-N",
            supply_mode="内部转染",
        )
        rejected = place.post("/api/molecular-cell/group-a/handoff_synthesis", json={"synthesis_id": normal.id})
        self.assertEqual(rejected.status_code, 422)
        self.assertIn("只有改造单", rejected.json()["message"])

        source = self._synthesis(
            synthesis_order_id="SYN-E",
            order_no="CN-E",
            synthesis_code="SC-E",
            batch_label="批E",
            project_code="P9",
            eng_type="序列",
            eng_method="点突变",
            eng_requirement="改CDR",
            eng_parent_seq="QVQL",
            eng_result="不要抄",
            remark="检测\n备注",
            strategy_url="pan.example.com/share/abc",
        )
        created = place.post("/api/molecular-cell/group-a/handoff_synthesis", json={"synthesis_id": source.id})
        self.assertEqual(created.status_code, 200, created.text)
        body = created.json()["data"]
        self.assertIsNone(body["system_order_no"])
        self.assertEqual(body["source_order_no"], "CN-E")
        self.db.refresh(source)
        self.assertEqual(source.status, "待构建")
        self.assertEqual(source.order_no, body["group_a_order_id"])
        self.assertEqual(source.remark, "检测\n备注")
        self.assertEqual(body["synthesis_code"], "SC-E")
        self.assertEqual(body["batch_label"], "批E")
        self.assertEqual(body["detection_remark"], "检测\n备注")
        self.assertNotIn("eng_result", body)
        self.assertEqual(body["eng_type"], "序列")
        self.assertEqual(body["eng_parent_seq"], "QVQL")
        self.assertEqual(body["strategy_url"], "pan.example.com/share/abc")
        self.assertEqual(body["source_synthesis_order_id"], source.id)
        again = place.post("/api/molecular-cell/group-a/handoff_synthesis", json={"synthesis_id": source.id})
        self.assertEqual(again.status_code, 422)
        self.assertIn("已经交过", again.json()["message"])
        conclude = place.post("/api/molecular-cell/group-a/conclude", json={"id": body["id"]})
        self.assertEqual(conclude.status_code, 403)

    def test_http_save_returns_409_on_expected_conflict_for_editor_and_manager(self):
        editor = self._make_client({"molecular.page.group_a", "molecular.group_a.edit"})
        manage = self._make_client({"molecular.group_a.manage"})
        created = editor.post("/api/molecular-cell/group-a/save", json={"project_code": "P1"}).json()["data"]
        row_id = created["id"]

        ok = editor.post("/api/molecular-cell/group-a/save", json={
            "id": row_id,
            "project_code": "P2",
            "_expected": {"project_code": "P1"},
        })
        self.assertEqual(ok.status_code, 200, ok.text)
        conflict = editor.post("/api/molecular-cell/group-a/save", json={
            "id": row_id,
            "project_code": "P3",
            "_expected": {"project_code": "P1"},
        })
        self.assertEqual(conflict.status_code, 409, conflict.text)
        self.assertIn("记录已被其他用户修改", conflict.json()["message"])
        self.assertEqual(self.db.get(MolecularGroupAOrder, row_id).project_code, "P2")

        date_ok = manage.post("/api/molecular-cell/group-a/save", json={
            "id": row_id,
            "conclude_date": "2026-12-12",
            "_expected": {"conclude_date": None},
        })
        self.assertEqual(date_ok.status_code, 200, date_ok.text)
        date_conflict = manage.post("/api/molecular-cell/group-a/save", json={
            "id": row_id,
            "conclude_date": "2026-12-13",
            "_expected": {"conclude_date": None},
        })
        self.assertEqual(date_conflict.status_code, 409, date_conflict.text)
        self.assertEqual(self.db.get(MolecularGroupAOrder, row_id).conclude_date.isoformat(), "2026-12-12")

    def test_http_batch_save_permissions_audit_unread_and_conflicts(self):
        route = next(r for r in routes.router.routes if getattr(r, "path", None) == "/batch_save")
        spec = route_audit(route)
        self.assertIsNotNone(spec)
        self.assertTrue(spec.quiet)
        self.assertEqual(spec.fallback_name, "批量保存A组抗体改造")
        self.assertEqual(spec.fallback_resource, "group_a")

        page = "molecular.page.group_a"
        edit = "molecular.group_a.edit"
        manage = "molecular.group_a.manage"
        url = "/api/molecular-cell/group-a/batch_save"

        editor = self._make_client({page, edit})
        superuser = self._make_client(set(), is_superuser=True)
        manage_only = self._make_client({manage})
        page_manage = self._make_client({page, manage})
        total_admin = self._make_client({page}, job_no="BJ1404")

        first = editor.post("/api/molecular-cell/group-a/save", json={"project_code": "P1"}).json()["data"]
        second = editor.post("/api/molecular-cell/group-a/save", json={"project_code": "P2"}).json()["data"]

        for denied_perms in (
            set(),
            {page},
            {edit},
            {page, "molecular.group_a.handoff", "molecular.group_a.place_from_synthesis"},
        ):
            with self.subTest(denied_perms=denied_perms):
                client = self._make_client(denied_perms)
                res = client.post(url, json={"items": [
                    {"id": first["id"], "_expected": {"project_code": "P1"}, "project_code": "NO"},
                ]})
                self.assertEqual(res.status_code, 403, res.text)
        self.assertEqual(self.db.get(MolecularGroupAOrder, first["id"]).project_code, "P1")

        # 编辑与超管：可改普通列，不能改管理日期（整批 403 且不清未读）
        with patch.object(routes, "forget_now") as forget:
            ok_edit = editor.post(url, json={"items": [
                {"id": second["id"], "_expected": {"pm": None}, "pm": "王五"},
                {"id": first["id"], "_expected": {"project_code": "P1"}, "project_code": "P1-EDIT"},
            ]})
            self.assertEqual(ok_edit.status_code, 200, ok_edit.text)
            forget.assert_not_called()
            self.assertEqual(
                [item["id"] for item in ok_edit.json()["data"]["items"]],
                [second["id"], first["id"]],
            )

            for client in (editor, superuser):
                for date_field in ("start_date", "conclude_date"):
                    res = client.post(url, json={"items": [
                        {"id": first["id"], "_expected": {"project_code": "P1-EDIT"}, "project_code": "NO-WRITE"},
                        {"id": second["id"], "_expected": {date_field: None}, date_field: "2026-12-10"},
                    ]})
                    self.assertEqual(res.status_code, 403, res.text)
                    self.db.rollback()
                    self.assertEqual(self.db.get(MolecularGroupAOrder, first["id"]).project_code, "P1-EDIT")
            forget.assert_not_called()

        # 仅有 manage 无 page：只能改已有工单的开始/结题日期，夹带普通列或未实际改日期均 403
        with patch.object(routes, "forget_now") as forget:
            smuggle = manage_only.post(url, json={"items": [
                {
                    "id": first["id"],
                    "_expected": {"start_date": None, "project_code": "P1-EDIT"},
                    "start_date": "2026-12-10",
                    "project_code": "SMUGGLE",
                },
            ]})
            self.assertEqual(smuggle.status_code, 403, smuggle.text)
            forget.assert_not_called()

            date_ok = manage_only.post(url, json={"items": [
                {"id": first["id"], "_expected": {"start_date": None}, "start_date": "2026-12-10"},
            ]})
            self.assertEqual(date_ok.status_code, 200, date_ok.text)
            forget.assert_called_once_with(self.db, "group_a", [first["id"]], commit=False)

        # manage 无 page 回显未变日期（未实际改管理字段）也拒绝
        unchanged_date = manage_only.post(url, json={"items": [
            {"id": first["id"], "_expected": {"start_date": "2026-12-10"}, "start_date": "2026-12-10"},
        ]})
        self.assertEqual(unchanged_date.status_code, 403, unchanged_date.text)

        # page + manage 与总管理 BJ1404：可混改普通列与日期，仅日期实际变更行触发 forget_now；冲突时不触发
        with patch.object(routes, "forget_now") as forget:
            conflict_res = page_manage.post(url, json={"items": [
                {"id": second["id"], "_expected": {"conclude_date": None}, "conclude_date": "2026-12-11"},
                {"id": first["id"], "_expected": {"project_code": "过期旧值"}, "project_code": "NO-SAVE"},
            ]})
            self.assertEqual(conflict_res.status_code, 409, conflict_res.text)
            forget.assert_not_called()
            self.db.rollback()
            self.assertIsNone(self.db.get(MolecularGroupAOrder, second["id"]).conclude_date)

            mixed_ok = total_admin.post(url, json={"items": [
                {"id": first["id"], "_expected": {"project_code": "P1-EDIT"}, "project_code": "P1-ADMIN"},
                {"id": second["id"], "_expected": {"conclude_date": None}, "conclude_date": "2026-12-11"},
            ]})
            self.assertEqual(mixed_ok.status_code, 200, mixed_ok.text)
            forget.assert_called_once_with(self.db, "group_a", [second["id"]], commit=False)

        # 编辑回显未变的日期放行
        echo_res = editor.post(url, json={"items": [
            {
                "id": first["id"],
                "_expected": {"start_date": "2026-12-10", "batch_label": None},
                "start_date": "2026-12-10",
                "batch_label": "B-ECHO",
            },
        ]})
        self.assertEqual(echo_res.status_code, 200, echo_res.text)
        self.assertEqual(echo_res.json()["data"]["items"][0]["batch_label"], "B-ECHO")

        # 非法列、打点标志、缺 _expected、重复号、不存在行
        for payload, status_code in (
            ({"items": [{"id": first["id"], "_expected": {}, "mark_started": True}]}, 422),
            ({"items": [{"id": first["id"], "_expected": {}, "status": "结题"}]}, 422),
            ({"items": [{"id": first["id"], "_expected": {}, "project_code": "MISSING-EXP"}]}, 422),
            ({"items": [
                {"id": first["id"], "_expected": {"project_code": "P1-ADMIN"}, "project_code": "A"},
                {"id": first["id"], "_expected": {"project_code": "P1-ADMIN"}, "project_code": "B"},
            ]}, 422),
            ({"items": [
                {"id": first["id"], "_expected": {"project_code": "P1-ADMIN"}, "project_code": "NO-SAVE"},
                {"id": 999999, "_expected": {"pm": None}, "pm": "无"},
            ]}, 404),
            ({"items": []}, 422),
            ({"items": [{"project_code": "NEW"}]}, 422),
        ):
            with self.subTest(status_code=status_code, payload=payload):
                res = editor.post(url, json=payload)
                self.assertEqual(res.status_code, status_code, res.text)
                self.db.rollback()
                self.assertEqual(self.db.get(MolecularGroupAOrder, first["id"]).project_code, "P1-ADMIN")


if __name__ == "__main__":
    unittest.main()
