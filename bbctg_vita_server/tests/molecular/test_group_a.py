"""A组构建：只收改造单，不抄改造结果，系统订单号不自动填。下单和结题用两套权限。"""

import re
import tempfile
import unittest
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from fastapi.testclient import TestClient

from core.errors import ConflictError, NotFoundError
from db.session import get_db
from main import create_app
from models.discovery import DiscoverySynthesisOrder
from models.molecular_cell import MolecularGroupAFile, MolecularGroupAOrder, MolecularTransfectionOrder
from models.system import SysFeatureFlag
from modules.auth.dependencies import get_current_user
from modules.auth.permissions import UserContext, get_user_context
from modules.molecular_cell.group_a import service
from support import DbTestCase
from utils.clock import today_local

AGR_RE = re.compile(r"^AGR-\d{6}-[A-Z0-9]{6}$")
TRF_RE = re.compile(r"^TRF-\d{6}-[A-Z0-9]{6}$")


class GroupATests(DbTestCase):
    tables = (
        DiscoverySynthesisOrder,
        MolecularGroupAOrder,
        MolecularGroupAFile,
        MolecularTransfectionOrder,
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

    def test_only_engineering_orders_hand_off_and_skip_result(self):
        self.assertNotIn("eng_result", MolecularGroupAOrder.__table__.columns)
        normal = self._synthesis(synthesis_order_id="SYN-N", order_kind="常规合成", order_no="CN-N")
        with self.assertRaisesRegex(ValueError, "只有改造单"):
            service.handoff_from_synthesis(self.db, normal.id)
        self.db.rollback()
        stamp = datetime(2026, 12, 1, 8, 30, 0)
        source = self._synthesis(
            synthesis_order_id="SYN-E",
            order_no="CN-E",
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
        )
        source.updated_at = stamp
        self.db.commit()
        saved = service.handoff_from_synthesis(self.db, source.id, created_by="杨静")
        self.db.refresh(source)
        self.assertEqual(source.eng_result, "不要抄")
        self.assertEqual(source.updated_at, stamp)
        self.assertNotIn("eng_result", saved)
        self.assertIsNone(saved["system_order_no"])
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
        self.assertEqual(saved["status"], service.STATUS_OPEN)
        with self.assertRaisesRegex(ValueError, "已经交过"):
            service.handoff_from_synthesis(self.db, source.id)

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
        self.assertEqual(created["status"], service.STATUS_OPEN)
        today = today_local().isoformat()
        started = service.save(self.db, {"id": created["id"], "start_date": today})
        self.assertEqual(started["start_date"], today)
        self.assertEqual(started["conclude_date"], "2026-01-02")
        self.assertEqual(started["status"], service.STATUS_OPEN)
        stamped = service.save(self.db, {"id": created["id"], "conclude_date": today})
        self.assertEqual(stamped["start_date"], today)
        self.assertEqual(stamped["conclude_date"], today)
        self.assertEqual(stamped["status"], service.STATUS_OPEN)
        self.assertIsNone(stamped["transfection_order_id"])
        again = service.save(self.db, {"id": created["id"], "start_date": today, "conclude_date": today})
        self.assertEqual(again["start_date"], today)
        self.assertEqual(again["conclude_date"], today)
        self.assertEqual(again["status"], service.STATUS_OPEN)
        done = service.conclude(self.db, created["id"])
        self.assertEqual(done["status"], service.STATUS_CONCLUDED)
        self.assertEqual(done["start_date"], today)
        self.assertEqual(done["conclude_date"], today)
        blank = service.save(self.db, {"project_code": "P-blank"})
        self.assertIsNone(blank["start_date"])
        self.assertIsNone(blank["conclude_date"])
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
        linked = service.save(self.db, {"id": created["id"], "strategy_url": "https://example.com/plan"})
        self.assertEqual(linked["strategy_url"], "https://example.com/plan")
        with self.assertRaisesRegex(ValueError, "http"):
            service.save(self.db, {"id": created["id"], "strategy_url": "ftp://files/plan"})

    def test_conclude_does_not_create_transfection_and_plasmid_handoff_is_not_pcr(self):
        blank = service.save(self.db, {"project_code": "P2", "target_name": "CD3", "target_codes": "T1&T2", "pm": "王", "mouse_strain": "RL"})
        self.assertEqual(blank["target_codes"], ["T1", "T2"])
        done = service.conclude(self.db, blank["id"])
        self.assertEqual(done["status"], service.STATUS_CONCLUDED)
        self.assertIsNone(done["transfection_order_id"])
        self.assertEqual(self.db.query(MolecularTransfectionOrder).count(), 0)
        with self.assertRaisesRegex(ValueError, "已经结题"):
            service.handoff_to_transfection(self.db, blank["id"])

        source = self._synthesis(
            synthesis_order_id="SYN-P",
            project_code="P3",
            target_name="PD1",
            target_codes=["T9"],
            mouse_strain="RNKO",
            pm="李四",
            eng_result="仍不抄",
        )
        order = service.handoff_from_synthesis(self.db, source.id)
        handed = service.handoff_to_transfection(self.db, order["id"], created_by="杨静")
        self.assertEqual(handed["status"], service.STATUS_HANDED)
        self.assertRegex(handed["transfection_order_id"], TRF_RE)
        tx = self.db.query(MolecularTransfectionOrder).one()
        self.assertEqual(tx.transfection_type, "质粒转染")
        self.assertNotEqual(tx.transfection_type, "PCR转染")
        self.assertEqual(tx.status, "待转染")
        self.assertEqual(tx.transfection_order_id, handed["transfection_order_id"])
        self.assertEqual(tx.project_code, "P3")
        self.assertEqual(tx.target_name, "PD1")
        self.assertEqual(tx.target_codes, ["T9"])
        self.assertEqual(tx.mouse_strain, "RNKO")
        self.assertEqual(tx.pm, "李四")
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
        self.assertEqual(second["start_date"], "2026-01-10")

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
        service.handoff_to_transfection(self.db, handed["id"])
        with self.assertRaisesRegex(ConflictError, "当前状态不能再点开始"):
            service.save(self.db, {"id": handed["id"], "mark_started": True})
        self.db.rollback()


def _user(permissions) -> UserContext:
    return UserContext(id=2, username="tester", display_name="测试员", roles=[], permissions=permissions, is_superuser=False)


class GroupAHttpPermissionTests(DbTestCase):
    tables = (
        DiscoverySynthesisOrder,
        MolecularGroupAOrder,
        MolecularGroupAFile,
        MolecularTransfectionOrder,
        SysFeatureFlag,
    )

    def _make_client(self, permissions: set[str]) -> TestClient:
        def _override_db():
            yield self.db

        def _override_user():
            return SimpleNamespace(id=2, username="tester", display_name="测试员", is_superuser=False)

        def _override_ctx():
            return _user(permissions)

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

    def test_page_can_create_but_conclude_and_plasmid_need_handoff(self):
        denied = self._make_client(set())
        self.assertEqual(denied.post("/api/molecular-cell/group-a/list", json={}).status_code, 403)
        self.assertEqual(denied.post("/api/molecular-cell/group-a/save", json={}).status_code, 403)

        page = self._make_client({"molecular.page.group_a"})
        self.assertEqual(page.post("/api/molecular-cell/group-a/list", json={}).status_code, 200)
        saved = page.post("/api/molecular-cell/group-a/save", json={"project_code": "P1"})
        self.assertEqual(saved.status_code, 200, saved.text)
        body = saved.json()["data"]
        self.assertIsNone(body["system_order_no"])
        self.assertRegex(body["group_a_order_id"], AGR_RE)
        blocked = page.post("/api/molecular-cell/group-a/handoff_synthesis", json={"synthesis_id": 1})
        self.assertEqual(blocked.status_code, 403)
        for path, payload in (
            ("/conclude", {"id": body["id"]}),
            ("/handoff_transfection", {"id": body["id"]}),
        ):
            response = page.post(f"/api/molecular-cell/group-a{path}", json=payload)
            self.assertEqual(response.status_code, 403, path)

        handoff = self._make_client({"molecular.group_a.handoff"})
        still_blocked = handoff.post("/api/molecular-cell/group-a/handoff_synthesis", json={"synthesis_id": 1})
        self.assertEqual(still_blocked.status_code, 403)
        for path, payload in (
            ("/conclude", {"id": 99999}),
            ("/handoff_transfection", {"id": 99999}),
        ):
            response = handoff.post(f"/api/molecular-cell/group-a{path}", json=payload)
            self.assertNotEqual(response.status_code, 403, path)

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
            project_code="P9",
            eng_type="序列",
            eng_method="点突变",
            eng_requirement="改CDR",
            eng_parent_seq="QVQL",
            eng_result="不要抄",
        )
        created = place.post("/api/molecular-cell/group-a/handoff_synthesis", json={"synthesis_id": source.id})
        self.assertEqual(created.status_code, 200, created.text)
        body = created.json()["data"]
        self.assertIsNone(body["system_order_no"])
        self.assertNotIn("eng_result", body)
        self.assertEqual(body["eng_type"], "序列")
        self.assertEqual(body["eng_parent_seq"], "QVQL")
        self.assertEqual(body["source_synthesis_order_id"], source.id)
        again = place.post("/api/molecular-cell/group-a/handoff_synthesis", json={"synthesis_id": source.id})
        self.assertEqual(again.status_code, 422)
        self.assertIn("已经交过", again.json()["message"])
        conclude = place.post("/api/molecular-cell/group-a/conclude", json={"id": body["id"]})
        self.assertEqual(conclude.status_code, 403)


if __name__ == "__main__":
    unittest.main()
