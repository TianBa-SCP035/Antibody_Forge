"""对照药合成：直接入库，模板六列上传，上传不访问外部系统。"""

import re
import unittest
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

    def test_manual_create_is_stored_without_approval(self):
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
        self.assertEqual(created["status"], service.STATUS_STORED)
        self.assertEqual(created["ordered_by"], "杨静")
        self.assertEqual(created["created_by"], "杨静")
        self.assertTrue(created["ordered_at"])
        self.assertEqual(created["target_name"], "PD-1")
        self.assertEqual(created["heavy_chain_seq"], "QVQLQV")
        self.assertIsNone(created["synthesis_started_at"])
        self.assertIsNone(created["synthesis_ended_at"])
        self.assertEqual(created["project_level"], "S")

        blocked = service.save(self.db, {
            "id": created["id"],
            "status": "审批中",
            "ordered_by": "别人",
            "ref_no": "REF-000000-HACK00",
            "synthesis_started_at": "2026-12-09 10:00",
            "synthesis_ended_at": "2026-12-10",
            "project_level": " A ",
        })
        self.assertEqual(blocked["status"], service.STATUS_STORED)
        self.assertEqual(blocked["ordered_by"], "杨静")
        self.assertEqual(blocked["ref_no"], created["ref_no"])
        self.assertEqual(blocked["synthesis_started_at"], "2026-12-09 10:00:00")
        self.assertEqual(blocked["synthesis_ended_at"], "2026-12-10 00:00:00")
        self.assertEqual(blocked["project_level"], "A")
        with self.assertRaisesRegex(ValueError, "格式不正确"):
            service.save(self.db, {"id": created["id"], "synthesis_started_at": "明天"})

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
        self.assertEqual(rows[0].status, service.STATUS_STORED)
        self.assertRegex(rows[0].ref_no, REF_RE)
        self.assertEqual(rows[1].antibody_name, "Ab-2")

        exported, _name = service.export_workbook(self.db, {})
        sheet_rows = list(load_workbook(exported).active.iter_rows(values_only=True))
        self.assertEqual(list(sheet_rows[0]), list(service.PAGE_HEADERS))
        self.assertEqual(sheet_rows[1][1], "PD-1")
        self.assertEqual(sheet_rows[1][12], service.STATUS_STORED)
        self.assertIn(sheet_rows[1][9], (None, ""))
        self.assertIn(sheet_rows[1][11], (None, ""))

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
        self.assertEqual(row.status, service.STATUS_STORED)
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
        self.assertEqual(denied.get("/api/molecular-cell/reference-drug/template").status_code, 403)

        page = self._client({"molecular.page.reference_drug"})
        self.assertEqual(page.post("/api/molecular-cell/reference-drug/list", json={}).status_code, 200)
        template = page.get("/api/molecular-cell/reference-drug/template")
        self.assertEqual(template.status_code, 200, template.text)
        headers = [cell.value for cell in next(load_workbook(BytesIO(template.content)).active.iter_rows(max_row=1))]
        self.assertEqual(headers, list(service.TEMPLATE_HEADERS))
        exported = page.post("/api/molecular-cell/reference-drug/export", json={})
        self.assertEqual(exported.status_code, 200, exported.text)
        self.assertEqual(page.post("/api/molecular-cell/reference-drug/save", json={}).status_code, 403)

        edit = self._client({"molecular.reference_drug.edit"})
        saved = edit.post("/api/molecular-cell/reference-drug/save", json={"antibody_name": "手建"})
        self.assertEqual(saved.status_code, 200, saved.text)
        body = saved.json()["data"]
        self.assertEqual(body["status"], service.STATUS_STORED)
        self.assertEqual(body["ordered_by"], "测试员")
        self.assertRegex(body["ref_no"], REF_RE)
        content = _workbook([service.TEMPLATE_HEADERS, ["T", "上传抗体", "H", "QQQ", "L", "WWW"]])
        uploaded = edit.post(
            "/api/molecular-cell/reference-drug/import",
            files={"file": ("对照.xlsx", content, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")},
        )
        self.assertEqual(uploaded.status_code, 200, uploaded.text)
        self.assertEqual(uploaded.json()["data"]["created"], 1)


if __name__ == "__main__":
    unittest.main()
