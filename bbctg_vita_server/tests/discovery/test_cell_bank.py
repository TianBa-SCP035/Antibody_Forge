"""发现工作台留存细胞冻存入库。"""

from datetime import datetime
from io import BytesIO
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from fastapi.testclient import TestClient
from openpyxl import Workbook

from core.errors import NotFoundError
from db.session import get_db
from models.discovery import DiscoveryCellBank, DiscoveryWorkbench
from models.molecular_cell import MolecularCellCheckoutItem, MolecularCellCheckoutRequest
from modules.auth.dependencies import get_current_user
from modules.auth.permissions import UserContext, get_user_context
from modules.discovery.workbench import cell_bank, service
from server import app
from support import DbTestCase


class CellBankTests(DbTestCase):
    tables = (DiscoveryWorkbench, DiscoveryCellBank, MolecularCellCheckoutRequest, MolecularCellCheckoutItem)

    def test_save_lists_and_deletes_for_one_arrangement(self):
        saved = service.save(self.db, {"project_code": "P1", "mouse_nos": "1、2"})
        record = cell_bank.save_record(
            self.db,
            {
                "workbench_id": saved["id"],
                "cell_kind": "脾细胞",
                "mouse_nos": "1",
                "tube_count": "2",
                "frozen_on": "2026/11/23",
                "box_location": "A-1",
            },
            created_by="张三",
        )
        self.assertEqual(record["discovery_id"], saved["discovery_id"])
        self.assertEqual((record["tube_count"], record["frozen_on"], record["created_by"]), (2, "2026-11-23", "张三"))
        listed = cell_bank.list_records(self.db, saved["id"])
        self.assertEqual([item["id"] for item in listed["items"]], [record["id"]])

        checked = cell_bank.checkout_record(self.db, record["id"], " 苏正凤 ")
        self.assertEqual(checked["checked_out_by"], "苏正凤")
        self.assertEqual(len(checked["checked_out_on"]), 10)
        with self.assertRaisesRegex(ValueError, "请填写出库人"):
            cell_bank.checkout_record(self.db, record["id"], " ")

        updated = cell_bank.save_record(
            self.db,
            {
                "id": record["id"],
                "workbench_id": saved["id"],
                "cell_kind": "淋巴结",
                "tube_count": "3",
                "box_location": "B-2",
            },
        )
        self.assertEqual(updated["id"], record["id"])
        self.assertEqual((updated["cell_kind"], updated["tube_count"], updated["box_location"]), ("淋巴结", 3, "B-2"))
        self.assertEqual(len(cell_bank.list_records(self.db, saved["id"])["items"]), 1)

        cell_bank.delete_record(self.db, record["id"])
        self.assertEqual(cell_bank.list_records(self.db, saved["id"])["items"], [])

    def test_pending_checkout_cannot_be_edited(self):
        saved = service.save(self.db, {"project_code": "P3"})
        record = cell_bank.save_record(self.db, {"workbench_id": saved["id"], "cell_kind": "脾细胞"})
        request = MolecularCellCheckoutRequest(request_no="CKO-TEST-EDIT", status="待审核", item_count=1)
        self.db.add(request)
        self.db.flush()
        self.db.add(MolecularCellCheckoutItem(request_id=request.id, cell_bank_id=record["id"]))
        self.db.commit()
        with self.assertRaisesRegex(ValueError, "出库审核中"):
            cell_bank.save_record(
                self.db,
                {"id": record["id"], "workbench_id": saved["id"], "cell_kind": "淋巴结"},
            )

    def test_rejects_unknown_arrangement_and_bad_count(self):
        with self.assertRaises(NotFoundError):
            cell_bank.list_records(self.db, 99)
        saved = service.save(self.db, {"project_code": "P2"})
        with self.assertRaisesRegex(ValueError, "管数必须是整数"):
            cell_bank.save_record(self.db, {"workbench_id": saved["id"], "cell_kind": "淋巴结", "tube_count": "两管"})
        with self.assertRaisesRegex(ValueError, "请填写细胞类型"):
            cell_bank.save_record(self.db, {"workbench_id": saved["id"], "cell_kind": "  "})

    def test_checkout_endpoint_requires_keeper_permission(self):
        saved = service.save(self.db, {"project_code": "P4"})
        record = cell_bank.save_record(self.db, {"workbench_id": saved["id"], "cell_kind": "脾细胞"})

        perms = {"codes": frozenset({"discovery.workbench.edit"})}

        def _override_db():
            yield self.db

        def _override_user():
            return SimpleNamespace(id=1, username="tester", full_name="测试员")

        def _override_ctx():
            return UserContext(
                id=1,
                username="tester",
                display_name="测试员",
                roles=[],
                permissions=list(perms["codes"]),
                is_superuser=False,
            )

        app.dependency_overrides[get_db] = _override_db
        app.dependency_overrides[get_current_user] = _override_user
        app.dependency_overrides[get_user_context] = _override_ctx
        self.addCleanup(app.dependency_overrides.clear)

        client = TestClient(app)
        self.addCleanup(client.close)

        # 仅有发现工作台编辑权限不能直接出库
        res = client.post(
            "/api/discovery/workbench/cell_bank/checkout",
            json={"id": record["id"], "checked_out_by": "张三"},
        )
        self.assertEqual(res.status_code, 403)

        # 拥有库管出库权限可以出库
        perms["codes"] = frozenset({"molecular.library.cell_checkout.review"})
        res = client.post(
            "/api/discovery/workbench/cell_bank/checkout",
            json={"id": record["id"], "checked_out_by": "张三"},
        )
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.json()["data"]["checked_out_by"], "张三")

    def test_import_excel_label_format_and_header_format(self):
        from datetime import datetime
        from io import BytesIO
        from openpyxl import Workbook

        saved = service.save(self.db, {"target_name": "DSG3"})
        wb = Workbook()
        ws = wb.active
        ws.append(["DSG3", "RNKO", datetime(2026, 11, 30), "全细胞5E8"])
        ws.append(["CACNG1", "RN", datetime(2026, 11, 30), "流穿液"])
        ws.append([None, None, None, None])
        ws.append(["DSG3", "RNKO-1", datetime(2026, 11, 30), "浆细胞4E6"])
        buf = BytesIO()
        wb.save(buf)

        res = cell_bank.import_excel(self.db, saved["id"], buf.getvalue(), "标签.xlsx", created_by="苏正凤")
        self.assertEqual(res["imported"], 3)
        self.assertEqual(res["items"][0]["cell_kind"], "全细胞")
        self.assertEqual(res["items"][0]["cell_count"], "5E8")
        self.assertEqual(res["items"][0]["remark"], "DSG3 / RNKO")
        self.assertEqual(res["items"][0]["frozen_on"], "2026-11-30")
        self.assertEqual(res["items"][0]["tube_count"], 1)
        self.assertIsNone(res["items"][0]["box_location"])
        self.assertEqual(res["items"][1]["cell_kind"], "流穿液")
        self.assertIsNone(res["items"][1]["cell_count"])
        self.assertEqual(res["items"][2]["cell_kind"], "浆细胞")
        self.assertEqual(res["items"][2]["cell_count"], "4E6")

        wb2 = Workbook()
        ws2 = wb2.active
        ws2.append(["细胞类型", "冻存日期", "管数", "细胞量", "备注"])
        ws2.append(["PBMC", "2026-12-01", 2, "1e7", "批次A"])
        buf2 = BytesIO()
        wb2.save(buf2)
        res2 = cell_bank.import_excel(self.db, saved["id"], buf2.getvalue(), "标准.xlsx", created_by="苏正凤")
        self.assertEqual(res2["imported"], 1)
        self.assertEqual(res2["items"][0]["cell_kind"], "PBMC")
        self.assertEqual(res2["items"][0]["tube_count"], 2)
        self.assertEqual(res2["items"][0]["remark"], "批次A")

    def _label_book(self) -> bytes:
        wb = Workbook()
        ws = wb.active
        ws.append(["SEZ6", "RNVR", datetime(2026, 12, 2), "全细胞7E8", "3-3-36F5"])
        ws.append([" sez6 ", "RN", datetime(2026, 12, 2), "浆细胞2.4E8", "1-1-1A"])
        ws.append(["APRIL", "RM", datetime(2026, 12, 2), "流穿液", "2-2-2B"])
        ws.append(["CD38", "RL", datetime(2026, 12, 2), "全细胞3.6E6", "4-4-4C"])
        buf = BytesIO()
        wb.save(buf)
        return buf.getvalue()

    def test_label_preview_matches_target_and_import_keeps_location(self):
        saved = service.save(self.db, {"target_name": "SE Z6", "mouse_nos": "M-1"})
        content = self._label_book()

        preview = cell_bank.preview_excel(self.db, saved["id"], content, "细胞冻存表.xlsx")
        self.assertEqual(cell_bank.list_records(self.db, saved["id"])["items"], [])
        self.assertEqual(preview["layout"], "label")
        self.assertEqual(preview["target_name"], "SE Z6")
        rows = preview["rows"]
        self.assertEqual([row["target"] for row in rows], ["SEZ6", "sez6", "APRIL", "CD38"])
        self.assertEqual([row["matches_target"] for row in rows], [True, True, False, False])
        self.assertEqual(rows[0]["strain"], "RNVR")
        self.assertEqual(rows[0]["frozen_on"], "2026-12-02")
        self.assertEqual(rows[0]["cell_kind"], "全细胞")
        self.assertEqual(rows[0]["cell_count"], "7E8")
        self.assertEqual(rows[0]["tube_count"], 1)
        self.assertEqual(rows[0]["box_location"], "3-3-36F5")
        self.assertEqual(rows[0]["remark"], "SEZ6 / RNVR")
        self.assertEqual(rows[2]["cell_kind"], "流穿液")
        self.assertIsNone(rows[2]["cell_count"])
        self.assertEqual(rows[3]["cell_count"], "3.6E6")

        blank = service.save(self.db, {"project_code": "NO-TARGET"})
        blank_preview = cell_bank.preview_excel(self.db, blank["id"], content, "细胞冻存表.xlsx")
        self.assertTrue(all(not row["matches_target"] for row in blank_preview["rows"]))
        self.assertEqual(cell_bank.list_records(self.db, blank["id"])["items"], [])

        imported = cell_bank.import_excel(
            self.db,
            saved["id"],
            content,
            "细胞冻存表.xlsx",
            created_by="苏正凤",
            row_indexes=[1, 2],
        )
        self.assertEqual(imported["imported"], 2)
        self.assertEqual([item["remark"] for item in imported["items"]], ["SEZ6 / RNVR", "sez6 / RN"])
        self.assertEqual([item["box_location"] for item in imported["items"]], ["3-3-36F5", "1-1-1A"])
        self.assertEqual({item["mouse_nos"] for item in imported["items"]}, {"M-1"})
        self.assertTrue(all(item["tube_count"] == 1 for item in imported["items"]))
        self.assertEqual(len(cell_bank.list_records(self.db, saved["id"])["items"]), 2)
        with self.assertRaisesRegex(ValueError, "请勾选要导入的行"):
            cell_bank.import_excel(self.db, saved["id"], content, "细胞冻存表.xlsx", row_indexes=[])

    def test_header_preview_checks_all_and_keeps_tube_count(self):
        saved = service.save(self.db, {"target_name": "SEZ6", "mouse_nos": "M-9"})
        wb = Workbook()
        ws = wb.active
        ws.append(["细胞类型", "冻存日期", "管数", "细胞量", "冻存位置", "备注"])
        ws.append(["PBMC", "2026-12-01", 2, "1e7", "盒A", "批次A"])
        buf = BytesIO()
        wb.save(buf)
        preview = cell_bank.preview_excel(self.db, saved["id"], buf.getvalue(), "标准.xlsx")
        self.assertEqual(preview["layout"], "header")
        self.assertEqual(len(preview["rows"]), 1)
        row = preview["rows"][0]
        self.assertTrue(row["matches_target"])
        self.assertEqual(row["target"], "")
        self.assertEqual((row["tube_count"], row["box_location"], row["remark"]), (2, "盒A", "批次A"))
        imported = cell_bank.import_excel(
            self.db,
            saved["id"],
            buf.getvalue(),
            "标准.xlsx",
            created_by="苏正凤",
            row_indexes=[row["index"]],
        )
        self.assertEqual(imported["imported"], 1)
        self.assertEqual(imported["items"][0]["tube_count"], 2)
        self.assertEqual(imported["items"][0]["mouse_nos"], "M-9")

    def test_unreadable_excel_mentions_decrypt(self):
        saved = service.save(self.db, {"project_code": "BAD"})
        with self.assertRaisesRegex(ValueError, "解密未成功"):
            cell_bank.import_excel(self.db, saved["id"], b"not-an-excel", "坏.xlsx")
        self.assertIsNone(cell_bank.parse_row_indexes(""))
        self.assertEqual(cell_bank.parse_row_indexes("1, 3"), [1, 3])
        with self.assertRaisesRegex(ValueError, "行序号必须是整数"):
            cell_bank.parse_row_indexes("1,a")

    def _editor_client(self):
        def _override_db():
            yield self.db

        def _override_user():
            return SimpleNamespace(id=1, username="tester", display_name="测试员", full_name="测试员")

        def _override_ctx():
            return UserContext(
                id=1,
                username="tester",
                display_name="测试员",
                roles=[],
                permissions=["discovery.workbench.edit"],
                is_superuser=False,
            )

        app.dependency_overrides[get_db] = _override_db
        app.dependency_overrides[get_current_user] = _override_user
        app.dependency_overrides[get_user_context] = _override_ctx
        self.addCleanup(app.dependency_overrides.clear)
        client = TestClient(app)
        self.addCleanup(client.close)
        return client

    def test_import_route_reads_bytes_after_decrypt(self):
        saved = service.save(self.db, {"target_name": "SEZ6", "mouse_nos": "M-1"})
        client = self._editor_client()
        seen: list[Path] = []

        def _rewrite(_db, path):
            seen.append(Path(path))
            wb = Workbook()
            ws = wb.active
            ws.append(["SEZ6", "RNVR", datetime(2026, 12, 2), "全细胞7E8", "3-3-36F5"])
            ws.append(["APRIL", "RM", datetime(2026, 12, 2), "流穿液", "2-2-2B"])
            wb.save(path)
            return True

        with patch(
            "modules.discovery.workbench.cell_bank.decrypt_upload_file_if_available",
            side_effect=_rewrite,
        ):
            preview = client.post(
                "/api/discovery/workbench/cell_bank/import/preview",
                data={"workbench_id": str(saved["id"])},
                files={"file": ("细胞冻存表.xlsx", b"encrypted-bytes", "application/octet-stream")},
            )
            self.assertEqual(preview.status_code, 200, preview.text)
            body = preview.json()["data"]
            self.assertEqual(cell_bank.list_records(self.db, saved["id"])["items"], [])
            self.assertEqual([row["matches_target"] for row in body["rows"]], [True, False])
            self.assertEqual(body["rows"][0]["box_location"], "3-3-36F5")
            imported = client.post(
                "/api/discovery/workbench/cell_bank/import",
                data={"workbench_id": str(saved["id"]), "row_indexes": "1"},
                files={"file": ("细胞冻存表.xlsx", b"encrypted-bytes", "application/octet-stream")},
            )
        self.assertEqual(imported.status_code, 200, imported.text)
        self.assertEqual(imported.json()["data"]["imported"], 1)
        item = imported.json()["data"]["items"][0]
        self.assertEqual(item["remark"], "SEZ6 / RNVR")
        self.assertEqual(item["box_location"], "3-3-36F5")
        self.assertEqual(item["tube_count"], 1)
        self.assertEqual(item["mouse_nos"], "M-1")
        self.assertEqual(len(cell_bank.list_records(self.db, saved["id"])["items"]), 1)
        self.assertTrue(seen)
        self.assertTrue(all(not path.exists() and not path.parent.exists() for path in seen))

    def test_import_route_keeps_plaintext_when_decrypt_skipped(self):
        saved = service.save(self.db, {"target_name": "SEZ6"})
        client = self._editor_client()
        content = self._label_book()
        with patch(
            "modules.discovery.workbench.cell_bank.decrypt_upload_file_if_available",
            return_value=False,
        ):
            res = client.post(
                "/api/discovery/workbench/cell_bank/import",
                data={"workbench_id": str(saved["id"]), "row_indexes": "1,2"},
                files={"file": ("细胞冻存表.xlsx", content, "application/octet-stream")},
            )
        self.assertEqual(res.status_code, 200, res.text)
        self.assertEqual(res.json()["data"]["imported"], 2)
        self.assertEqual(res.json()["data"]["items"][0]["box_location"], "3-3-36F5")
