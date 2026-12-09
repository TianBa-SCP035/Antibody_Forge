"""对照药合成：新下单是等待合成，结题后已入库，模板六列上传，上传不访问外部系统。"""

import re
import unittest
from datetime import datetime
from io import BytesIO
from types import SimpleNamespace
from unittest.mock import patch
from fastapi.testclient import TestClient
from openpyxl import Workbook, load_workbook

from db.session import get_db
from main import create_app
from models.molecular_cell import MolecularReferenceDrug
from models.system import SysFeatureFlag
from modules.auth.dependencies import get_current_user
from modules.auth.permissions import UserContext, get_user_context
from modules.molecular_cell.reference_drug import service
from support import DbTestCase

REF_RE = re.compile(r"^REF-\d{6}-[A-Z0-9]{6}$")
SERVICE_SOURCE = open(service.__file__, encoding="utf-8").read()


def _workbook(rows):
    book = Workbook()
    sheet = book.active
    for row in rows:
        sheet.append(list(row))
    output = BytesIO()
    book.save(output)
    return output.getvalue()


class ReferenceDrugTests(DbTestCase):
    tables = (MolecularReferenceDrug, SysFeatureFlag)

    def test_manual_create_waits_then_follows_start_date_and_conclude(self):
        created = service.save(self.db, {
            "target_name": " PD-1 ",
            "antibody_name": "对照-1",
            "heavy_chain_name": "H1",
            "heavy_chain_seq": "QVQL QV",
            "light_chain_name": "L1",
            "light_chain_seq": "DIQMT",
            "ordered_by": "别人",
            "ref_no": "REF-000000-HACK00",
            "status": "待审批",
            "project_level": "S",
        }, ordered_by="杨静")
        self.assertRegex(created["ref_no"], REF_RE)
        self.assertNotEqual(created["ref_no"], "REF-000000-HACK00")
        self.assertEqual(created["status"], service.STATUS_WAITING)
        self.assertEqual(created["ordered_by"], "杨静")
        self.assertEqual(created["created_by"], "杨静")
        self.assertTrue(created["ordered_at"])
        self.assertEqual(created["target_name"], "PD-1")
        self.assertEqual(created["heavy_chain_seq"], "QVQLQV")
        self.assertIsNone(created["synthesis_started_at"])
        self.assertIsNone(created["synthesis_ended_at"])
        self.assertEqual(created["project_level"], "S")

        ended_only = service.save(self.db, {
            "id": created["id"],
            "synthesis_ended_at": "2026-12-09 11:30:00",
        })
        self.assertEqual(ended_only["status"], service.STATUS_WAITING)
        self.assertIsNone(ended_only["synthesis_started_at"])
        self.assertEqual(ended_only["synthesis_ended_at"], "2026-12-09 11:30:00")

        running = service.save(self.db, {
            "id": created["id"],
            "status": "审批中",
            "ordered_by": "别人",
            "ref_no": "REF-000000-HACK00",
            "synthesis_started_at": "2026-12-09 10:00",
            "synthesis_ended_at": "2026-12-10",
            "project_level": " A ",
        })
        self.assertEqual(running["status"], service.STATUS_RUNNING)
        self.assertEqual(running["ordered_by"], "杨静")
        self.assertEqual(running["ref_no"], created["ref_no"])
        self.assertEqual(running["synthesis_started_at"], "2026-12-09 10:00:00")
        self.assertEqual(running["synthesis_ended_at"], "2026-12-10 00:00:00")
        self.assertEqual(running["project_level"], "A")

        waiting = service.save(self.db, {"id": created["id"], "synthesis_started_at": ""})
        self.assertEqual(waiting["status"], service.STATUS_WAITING)
        self.assertIsNone(waiting["synthesis_started_at"])
        self.assertEqual(waiting["synthesis_ended_at"], "2026-12-10 00:00:00")

        stored = service.conclude(self.db, created["id"])
        self.assertEqual(stored["status"], service.STATUS_STORED)
        cleared = service.save(self.db, {
            "id": created["id"],
            "status": "等待合成",
            "synthesis_started_at": "",
            "synthesis_ended_at": "",
        })
        self.assertEqual(cleared["status"], service.STATUS_STORED)
        self.assertIsNone(cleared["synthesis_started_at"])
        self.assertIsNone(cleared["synthesis_ended_at"])
        with self.assertRaisesRegex(ValueError, "已经入库"):
            service.conclude(self.db, created["id"])
        with self.assertRaisesRegex(ValueError, "格式不正确"):
            service.save(self.db, {"id": created["id"], "synthesis_started_at": "明天"})

    def test_existing_stored_row_stays_stored_when_dates_change(self):
        row = MolecularReferenceDrug(
            ref_no="REF-251201-OLD001",
            status=service.STATUS_STORED,
            ordered_by="旧人",
            antibody_name="旧抗体",
        )
        self.db.add(row)
        self.db.commit()
        kept = service.save(self.db, {
            "id": row.id,
            "synthesis_started_at": "2026-12-01",
            "synthesis_ended_at": "",
            "status": "等待合成",
        })
        self.assertEqual(kept["status"], service.STATUS_STORED)
        self.assertEqual(kept["ordered_by"], "旧人")
        self.assertEqual(kept["antibody_name"], "旧抗体")
        self.assertEqual(kept["synthesis_started_at"], "2026-12-01 00:00:00")
        self.assertEqual(self.db.query(MolecularReferenceDrug).count(), 1)

    def test_remark_keeps_breaks_and_leaves_status_and_times(self):
        created = service.save(self.db, {
            "antibody_name": "备注抗体",
            "synthesis_started_at": "2026-12-09 08:00:00",
            "synthesis_ended_at": "2026-12-09 18:00:00",
            "project_level": "普通",
        }, ordered_by="杨静")
        self.assertEqual(created["status"], service.STATUS_RUNNING)
        self.assertIsNone(created["remark"])
        noted = service.save(self.db, {"id": created["id"], "remark": " 第一行\n第二行 "})
        self.assertEqual(noted["remark"], "第一行\n第二行")
        self.assertEqual(noted["status"], service.STATUS_RUNNING)
        self.assertEqual(noted["ordered_by"], "杨静")
        self.assertEqual(noted["ordered_at"], created["ordered_at"])
        self.assertEqual(noted["synthesis_started_at"], "2026-12-09 08:00:00")
        self.assertEqual(noted["synthesis_ended_at"], "2026-12-09 18:00:00")
        self.assertEqual(noted["project_level"], "普通")
        listed = service.get_list(self.db, {})
        self.assertEqual(listed["items"][0]["remark"], "第一行\n第二行")
        long_ok = service.save(self.db, {"id": created["id"], "remark": "字" * 1000})
        self.assertEqual(len(long_ok["remark"]), 1000)
        with self.assertRaisesRegex(ValueError, "备注不能超过 1000"):
            service.save(self.db, {
                "id": created["id"],
                "remark": "字" * 1001,
                "project_level": "加急",
            })
        self.db.rollback()
        kept = self.db.query(MolecularReferenceDrug).filter_by(id=created["id"]).one()
        self.assertEqual(len(kept.remark), 1000)
        self.assertEqual(kept.project_level, "普通")
        self.assertEqual(kept.status, service.STATUS_RUNNING)
        self.assertEqual(kept.synthesis_started_at, datetime(2026, 12, 9, 8, 0, 0))
        self.assertEqual(kept.synthesis_ended_at, datetime(2026, 12, 9, 18, 0, 0))
        with self.assertRaisesRegex(ValueError, "靶点不能超过 128"):
            service.save(self.db, {
                "id": created["id"],
                "target_name": "靶" * 129,
                "remark": "不该落下",
            })
        self.db.rollback()
        kept = self.db.query(MolecularReferenceDrug).filter_by(id=created["id"]).one()
        self.assertEqual(len(kept.remark), 1000)
        self.assertIsNone(kept.target_name)
        cleared = service.save(self.db, {"id": created["id"], "remark": "  \n  "})
        self.assertIsNone(cleared["remark"])
        self.assertEqual(cleared["status"], service.STATUS_RUNNING)
        self.assertEqual(cleared["synthesis_started_at"], "2026-12-09 08:00:00")
        self.assertEqual(cleared["synthesis_ended_at"], "2026-12-09 18:00:00")
        self.assertEqual(cleared["ordered_by"], "杨静")
        self.assertEqual(cleared["project_level"], "普通")

        stored = MolecularReferenceDrug(
            ref_no="REF-251209-NOTE01",
            status=service.STATUS_STORED,
            ordered_by="旧人",
            ordered_at=datetime(2026, 12, 8, 9, 0, 0),
            synthesis_started_at=datetime(2026, 12, 1, 9, 0, 0),
            synthesis_ended_at=datetime(2026, 12, 2, 10, 0, 0),
            project_level="A",
            antibody_name="旧抗体",
        )
        self.db.add(stored)
        self.db.commit()
        only_note = service.save(self.db, {"id": stored.id, "remark": "入库后\n只改备注"})
        self.assertEqual(only_note["status"], service.STATUS_STORED)
        self.assertEqual(only_note["remark"], "入库后\n只改备注")
        self.assertEqual(only_note["ordered_by"], "旧人")
        self.assertEqual(only_note["ordered_at"], "2026-12-08 09:00:00")
        self.assertEqual(only_note["synthesis_started_at"], "2026-12-01 09:00:00")
        self.assertEqual(only_note["synthesis_ended_at"], "2026-12-02 10:00:00")
        self.assertEqual(only_note["project_level"], "A")
        self.assertEqual(only_note["antibody_name"], "旧抗体")
        exported, _name = service.export_workbook(self.db, {"ids": [stored.id]})
        sheet_rows = list(load_workbook(exported).active.iter_rows(values_only=True))
        self.assertEqual(sheet_rows[0][-1], "备注")
        self.assertEqual(list(sheet_rows[0]), list(service.PAGE_HEADERS))
        self.assertNotIn("备注", service.TEMPLATE_HEADERS)
        self.assertEqual(sheet_rows[1][-1], "入库后\n只改备注")
        self.assertEqual(sheet_rows[1][12], service.STATUS_STORED)

    def test_template_has_six_columns_and_upload_stores_rows(self):
        output, filename = service.template_workbook()
        self.assertEqual(filename, "对照药合成模板.xlsx")
        headers = [cell.value for cell in next(load_workbook(output).active.iter_rows(max_row=1))]
        self.assertEqual(headers, list(service.TEMPLATE_HEADERS))

        content = _workbook([
            service.TEMPLATE_HEADERS,
            ["VISTA", "Ab-1", "VH", "EVQL", "VL", "DIQM"],
            ["", "", "", "", "", ""],
            ["PD-1", "Ab-2", "VH2", "QVQL", "VL2", "EIVL"],
        ])
        result = service.import_workbook(self.db, content, "对照药.xlsx", ordered_by="杨静")
        self.assertEqual(result["created"], 2)
        rows = self.db.query(MolecularReferenceDrug).order_by(MolecularReferenceDrug.id).all()
        self.assertEqual(len(rows), 2)
        self.assertEqual(rows[0].target_name, "VISTA")
        self.assertEqual(rows[0].antibody_name, "Ab-1")
        self.assertEqual(rows[0].heavy_chain_name, "VH")
        self.assertEqual(rows[0].heavy_chain_seq, "EVQL")
        self.assertEqual(rows[0].light_chain_name, "VL")
        self.assertEqual(rows[0].light_chain_seq, "DIQM")
        self.assertEqual(rows[0].ordered_by, "杨静")
        self.assertIsNotNone(rows[0].ordered_at)
        self.assertIsNone(rows[0].synthesis_started_at)
        self.assertIsNone(rows[0].synthesis_ended_at)
        self.assertIsNone(rows[0].project_level)
        self.assertEqual(rows[0].status, service.STATUS_WAITING)
        self.assertRegex(rows[0].ref_no, REF_RE)
        self.assertEqual(rows[1].antibody_name, "Ab-2")

        with self.assertRaisesRegex(ValueError, "请先勾选"):
            service.export_workbook(self.db, {})
        exported, _name = service.export_workbook(self.db, {"ids": [rows[1].id]})
        sheet_rows = list(load_workbook(exported).active.iter_rows(values_only=True))
        self.assertEqual(list(sheet_rows[0]), list(service.PAGE_HEADERS))
        self.assertEqual(len(sheet_rows), 2)
        self.assertEqual(sheet_rows[1][1], "PD-1")
        self.assertEqual(sheet_rows[1][2], "Ab-2")
        self.assertEqual(sheet_rows[1][12], service.STATUS_WAITING)
        self.assertIn(sheet_rows[1][9], (None, ""))
        self.assertIn(sheet_rows[1][11], (None, ""))
        both, _name = service.export_workbook(self.db, {"ids": [rows[0].id, rows[1].id, rows[1].id]})
        both_rows = list(load_workbook(both).active.iter_rows(values_only=True))
        self.assertEqual([row[2] for row in both_rows[1:]], ["Ab-2", "Ab-1"])

        with self.assertRaisesRegex(ValueError, "模板列必须是"):
            service.import_workbook(self.db, _workbook([
                [*service.TEMPLATE_HEADERS, "项目等级"],
                ["VISTA", "Ab-3", "VH", "EVQL", "VL", "DIQM", "A"],
            ]), "多一列.xlsx", ordered_by="杨静")

    def test_upload_does_not_call_external_systems(self):
        for token in ("requests", "httpx", "urllib", "PROTEIN_GENE", "ONE_DB", "biocytogen", "陈国峰"):
            self.assertNotIn(token, SERVICE_SOURCE)
        content = _workbook([
            service.TEMPLATE_HEADERS,
            ["CD3", "Ab-9", "H", "AAAA", "L", "CCCC"],
        ])
        with patch("urllib.request.urlopen", side_effect=AssertionError("不应访问外部系统")) as opened:
            result = service.import_workbook(self.db, content, "对照.xlsx", ordered_by="测试员")
        opened.assert_not_called()
        self.assertEqual(result["created"], 1)
        row = self.db.query(MolecularReferenceDrug).one()
        self.assertEqual(row.status, service.STATUS_WAITING)
        self.assertEqual(row.antibody_name, "Ab-9")
        self.assertIsNone(row.project_level)


def _user(permissions) -> UserContext:
    return UserContext(id=2, username="tester", display_name="测试员", roles=[], permissions=permissions, is_superuser=False)


class ReferenceDrugHttpTests(DbTestCase):
    tables = (MolecularReferenceDrug, SysFeatureFlag)

    def _client(self, permissions: set[str]) -> TestClient:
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

    def test_page_can_read_and_edit_can_store(self):
        denied = self._client(set())
        self.assertEqual(denied.post("/api/molecular-cell/reference-drug/list", json={}).status_code, 403)
        self.assertEqual(denied.post("/api/molecular-cell/reference-drug/save", json={}).status_code, 403)
        self.assertEqual(denied.post("/api/molecular-cell/reference-drug/conclude", json={"id": 1}).status_code, 403)
        self.assertEqual(denied.get("/api/molecular-cell/reference-drug/template").status_code, 403)

        page = self._client({"molecular.page.reference_drug"})
        self.assertEqual(page.post("/api/molecular-cell/reference-drug/list", json={}).status_code, 200)
        template = page.get("/api/molecular-cell/reference-drug/template")
        self.assertEqual(template.status_code, 200, template.text)
        headers = [cell.value for cell in next(load_workbook(BytesIO(template.content)).active.iter_rows(max_row=1))]
        self.assertEqual(headers, list(service.TEMPLATE_HEADERS))
        self.assertEqual(page.post("/api/molecular-cell/reference-drug/export", json={}).status_code, 422)
        self.assertEqual(page.post("/api/molecular-cell/reference-drug/save", json={}).status_code, 403)
        self.assertEqual(page.post("/api/molecular-cell/reference-drug/conclude", json={"id": 1}).status_code, 403)

        edit = self._client({"molecular.reference_drug.edit"})
        saved = edit.post("/api/molecular-cell/reference-drug/save", json={"antibody_name": "手建"})
        self.assertEqual(saved.status_code, 200, saved.text)
        body = saved.json()["data"]
        self.assertEqual(body["status"], service.STATUS_WAITING)
        self.assertEqual(body["ordered_by"], "测试员")
        self.assertRegex(body["ref_no"], REF_RE)
        self.assertTrue(body["ordered_at"])
        running = edit.post("/api/molecular-cell/reference-drug/save", json={
            "id": body["id"],
            "synthesis_started_at": "2026-12-09 09:00:00",
        })
        self.assertEqual(running.status_code, 200, running.text)
        self.assertEqual(running.json()["data"]["status"], service.STATUS_RUNNING)
        concluded = edit.post("/api/molecular-cell/reference-drug/conclude", json={"id": body["id"]})
        self.assertEqual(concluded.status_code, 200, concluded.text)
        self.assertEqual(concluded.json()["data"]["status"], service.STATUS_STORED)
        self.assertEqual(concluded.json()["data"]["synthesis_started_at"], "2026-12-09 09:00:00")
        self.assertIsNone(concluded.json()["data"]["synthesis_ended_at"])
        exported = page.post("/api/molecular-cell/reference-drug/export", json={"ids": [body["id"]]})
        self.assertEqual(exported.status_code, 200, exported.text)
        sheet_rows = list(load_workbook(BytesIO(exported.content)).active.iter_rows(values_only=True))
        self.assertEqual(list(sheet_rows[0]), list(service.PAGE_HEADERS))
        self.assertEqual(len(sheet_rows), 2)
        self.assertEqual(sheet_rows[1][2], "手建")
        self.assertEqual(sheet_rows[1][12], service.STATUS_STORED)
        content = _workbook([service.TEMPLATE_HEADERS, ["T", "上传抗体", "H", "QQQ", "L", "WWW"]])
        uploaded = edit.post(
            "/api/molecular-cell/reference-drug/import",
            files={"file": ("对照.xlsx", content, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")},
        )
        self.assertEqual(uploaded.status_code, 200, uploaded.text)
        self.assertEqual(uploaded.json()["data"]["created"], 1)


if __name__ == "__main__":
    unittest.main()
