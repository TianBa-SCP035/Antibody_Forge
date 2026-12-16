"""文库构建冻存细胞出库申请、审核与库管质控。"""

import tempfile
from io import BytesIO
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from fastapi.testclient import TestClient

from core.config import get_settings
from core.errors import NotFoundError
from db.session import get_db
from models.discovery import DiscoveryCellBank, DiscoveryWorkbench
from models.molecular_cell import MolecularCellCheckoutItem, MolecularCellCheckoutRequest, MolecularLibraryOrder
from models.system import SysFeatureFlag
from modules.auth.dependencies import get_current_user
from modules.auth.permissions import UserContext, get_user_context
from modules.discovery.workbench import cell_bank
from modules.discovery.workbench import service as discovery_service
from modules.molecular_cell.library_orders import cell_checkout, service
from server import app
from support import DbTestCase, mock_download_drm, unpack_download

PNG = bytes.fromhex(
    "89504e470d0a1a0a0000000d49484452000000010000000108060000001f15c489"
    "0000000a49444154789c63000100000500010d0a2db40000000049454e44ae426082"
)


class _FakeUpload:
    def __init__(self, name, content):
        self.filename = name
        self.file = BytesIO(content)


class CellCheckoutTests(DbTestCase):
    tables = (
        DiscoveryWorkbench,
        DiscoveryCellBank,
        MolecularLibraryOrder,
        MolecularCellCheckoutRequest,
        MolecularCellCheckoutItem,
        SysFeatureFlag,
    )

    def setUp(self):
        super().setUp()
        temp_dir = tempfile.TemporaryDirectory()
        self.addCleanup(temp_dir.cleanup)
        root_patch = patch.object(get_settings(), "repository_root", temp_dir.name)
        root_patch.start()
        self.addCleanup(root_patch.stop)

    def _order_with_cells(self, code, *cells, build_type=service.BUILD_POOLED_BCR):
        arrangement = discovery_service.save(self.db, {"project_code": f"P-{code}", "mouse_strain": "RN"})
        order = service.save(self.db, {
            "build_type": build_type,
            "sample_source": service.SOURCE_DAPU_TUBE if build_type == service.BUILD_POOLED_BCR else None,
            "library_code": code,
            "target_name": "PD1",
            "mouse_strain": "RN",
            "instrument_on": "2026-11-20",
        })
        self.db.get(MolecularLibraryOrder, order["id"]).source_discovery_id = arrangement["discovery_id"]
        self.db.commit()
        banks = [
            cell_bank.save_record(self.db, {"workbench_id": arrangement["id"], **cell})
            for cell in cells
        ]
        return order, banks

    def test_filtered_codes_submit_one_request_and_approve_checks_out(self):
        first, first_banks = self._order_with_cells(
            "C101", {"cell_kind": "脾细胞", "cell_count": "1e7", "tube_count": 2, "remark": "RN 鼠"}, {"cell_kind": "淋巴结"}
        )
        _, second_banks = self._order_with_cells("C102", {"cell_kind": "骨髓", "cell_count": "5e6"})
        self._order_with_cells("D900", {"cell_kind": "PBMC"})

        with self.assertRaisesRegex(ValueError, "请先按建库编号筛选"):
            cell_checkout.candidates(self.db, {"filters": {}})
        found = cell_checkout.candidates(self.db, {"filters": {"library_code": "C101,C102"}})
        self.assertEqual(found["order_count"], 2)
        self.assertEqual(len(found["items"]), 3)
        detail = next(item for item in found["items"] if item["cell_bank_id"] == first_banks[0]["id"])
        self.assertEqual(
            (detail["library_code"], detail["target_name"], detail["instrument_on"], detail["mouse_strain"],
             detail["cell_count"], detail["sample_source"]),
            ("C101", "PD1", "2026-11-20", "RN", "1e7", "达普打管"),
        )

        bank_ids = [item["cell_bank_id"] for item in found["items"]]
        request = cell_checkout.submit(
            self.db, {"filters": {"library_code": "C101,C102"}, "cell_bank_ids": bank_ids}, "李四"
        )
        self.assertRegex(request["request_no"], r"^CKO-\d{6}-[A-Z0-9]{6}$")
        self.assertEqual((request["status"], request["applicant"], request["item_count"]), ("待审核", "李四", 3))
        self.assertEqual(len(request["items"]), 3)
        self.assertIn("RN 鼠", [item["remark"] for item in request["items"]])

        self.assertEqual(cell_checkout.candidates(self.db, {"order_ids": [first["id"]]})["items"], [])
        with self.assertRaisesRegex(ValueError, cell_checkout.STALE_SELECTION):
            cell_checkout.submit(self.db, {"order_ids": [first["id"]], "cell_bank_ids": [first_banks[0]["id"]]}, "王五")
        with self.assertRaisesRegex(ValueError, "出库审核中"):
            cell_bank.checkout_record(self.db, second_banks[0]["id"], "王五")
        with self.assertRaisesRegex(ValueError, "出库审核中"):
            cell_bank.delete_record(self.db, second_banks[0]["id"])

        listed = cell_checkout.list_requests(self.db, {"status": "待审核"})
        self.assertEqual([row["id"] for row in listed["items"]], [request["id"]])

        reviewed = cell_checkout.review(self.db, request["id"], True, "管理员")
        self.assertEqual((reviewed["status"], reviewed["reviewer"]), ("已通过", "管理员"))
        stored = self.db.get(DiscoveryCellBank, second_banks[0]["id"])
        self.assertEqual(stored.checked_out_by, "李四")
        self.assertIsNotNone(stored.checked_out_on)
        with self.assertRaisesRegex(ValueError, "申请单已审核"):
            cell_checkout.review(self.db, request["id"], False, "管理员")
        self.assertEqual(cell_checkout.list_requests(self.db, {"status": "待审核"})["items"], [])

    def test_reject_releases_cells_for_a_new_request(self):
        order, banks = self._order_with_cells("C201", {"cell_kind": "脾细胞"})
        request = cell_checkout.submit(self.db, {"order_ids": [order["id"]], "cell_bank_ids": [banks[0]["id"]]}, "李四")
        rejected = cell_checkout.review(self.db, request["id"], False, "管理员", "管数不对")
        self.assertEqual((rejected["status"], rejected["review_note"]), ("已驳回", "管数不对"))
        self.assertIsNone(self.db.get(DiscoveryCellBank, banks[0]["id"]).checked_out_on)
        self.assertEqual(len(cell_checkout.candidates(self.db, {"order_ids": [order["id"]]})["items"]), 1)
        with self.assertRaises(NotFoundError):
            cell_checkout.review(self.db, 999, True, "管理员")

    def test_approve_rejects_missing_or_already_checked_out_cell(self):
        order, banks = self._order_with_cells("C202", {"cell_kind": "脾细胞"})
        request = cell_checkout.submit(
            self.db,
            {"order_ids": [order["id"]], "cell_bank_ids": [banks[0]["id"]]},
            "李四",
        )
        self.db.get(DiscoveryCellBank, banks[0]["id"]).checked_out_on = "2026-12-01"
        self.db.commit()

        with self.assertRaisesRegex(ValueError, "已不存在或已出库"):
            cell_checkout.review(self.db, request["id"], True, "管理员")
        self.assertEqual(
            self.db.get(MolecularCellCheckoutRequest, request["id"]).status,
            "待审核",
        )

    def test_scope_hides_orders_of_other_build_types(self):
        order, banks = self._order_with_cells("C301", {"cell_kind": "脾细胞"})
        plate_only = frozenset({service.BUILD_PLATE})
        found = cell_checkout.candidates(self.db, {"order_ids": [order["id"]]}, plate_only)
        self.assertEqual((found["order_count"], found["items"]), (0, []))
        request = cell_checkout.submit(self.db, {"order_ids": [order["id"]], "cell_bank_ids": [banks[0]["id"]]}, "李四")
        self.assertEqual(cell_checkout.list_requests(self.db, {}, plate_only)["items"], [])
        with self.assertRaises(NotFoundError):
            cell_checkout.review(self.db, request["id"], True, "管理员", scope=plate_only)

    def test_empty_scope_hides_orders_but_review_stays_open(self):
        order, banks = self._order_with_cells("C302", {"cell_kind": "脾细胞"})
        request = cell_checkout.submit(
            self.db, {"order_ids": [order["id"]], "cell_bank_ids": [banks[0]["id"]]}, "李四",
        )
        blocked = frozenset()
        found = cell_checkout.candidates(self.db, {"order_ids": [order["id"]]}, blocked)
        self.assertEqual((found["order_count"], found["items"]), (0, []))
        listed = cell_checkout.list_requests(self.db, {}, blocked)
        self.assertEqual([row["id"] for row in listed["items"]], [request["id"]])
        reviewed = cell_checkout.review(self.db, request["id"], True, "管理员", scope=blocked)
        self.assertEqual(reviewed["status"], "已通过")

    def test_candidates_follow_build_type_cell_kind(self):
        arrangement = discovery_service.save(self.db, {"project_code": "P-KIND", "mouse_strain": "RN"})
        plasma = service.save(self.db, {
            "build_type": service.BUILD_PLASMA_NGS,
            "library_code": "KIND-P",
            "target_name": "KLK5",
        })
        phage = service.save(self.db, {
            "build_type": service.BUILD_PHAGE_DISPLAY,
            "library_code": "S180",
            "target_name": "KLK5",
        })
        tube = service.save(self.db, {
            "build_type": service.BUILD_POOLED_BCR,
            "sample_source": service.SOURCE_DAPU_TUBE,
            "library_code": "KIND-T",
            "target_name": "KLK5",
        })
        for order in (plasma, phage, tube):
            self.db.get(MolecularLibraryOrder, order["id"]).source_discovery_id = arrangement["discovery_id"]
        self.db.commit()
        cell_bank.save_record(self.db, {
            "workbench_id": arrangement["id"], "cell_kind": "浆细胞", "cell_count": "4.2E8", "remark": "KLK5 / RL-1",
        })
        cell_bank.save_record(self.db, {
            "workbench_id": arrangement["id"], "cell_kind": "全细胞", "cell_count": "1E9", "remark": "KLK5 / RMB/C",
        })
        flow_bank = cell_bank.save_record(self.db, {
            "workbench_id": arrangement["id"], "cell_kind": "流穿液", "cell_count": "3",
        })

        def kinds(order_ids):
            found = cell_checkout.candidates(self.db, {"order_ids": order_ids})
            return [item["cell_kind"] for item in found["items"]]

        self.assertEqual(kinds([plasma["id"]]), ["浆细胞"])
        self.assertEqual(kinds([phage["id"]]), ["全细胞"])
        self.assertEqual(kinds([tube["id"]]), ["浆细胞", "全细胞", "流穿液"])
        together = cell_checkout.candidates(self.db, {"order_ids": [plasma["id"], phage["id"]]})
        self.assertEqual(
            [(item["library_code"], item["cell_kind"], item["cell_count"]) for item in together["items"]],
            [("KIND-P", "浆细胞", "4.2E8"), ("S180", "全细胞", "1E9")],
        )
        self.assertNotIn(flow_bank["id"], [item["cell_bank_id"] for item in together["items"]])

    def test_item_qc_save_and_images_service(self):
        order, banks = self._order_with_cells("C401", {"cell_kind": "脾细胞"})
        request = cell_checkout.submit(
            self.db, {"order_ids": [order["id"]], "cell_bank_ids": [banks[0]["id"]]}, "李四"
        )
        item_id = request["items"][0]["id"]
        self.assertEqual(request["items"][0]["qc_images"], [])

        saved = cell_checkout.save_item_qc(self.db, item_id, "合格", "活率 95%")
        self.assertEqual((saved["qc_result"], saved["qc_note"]), ("合格", "活率 95%"))
        cleared = cell_checkout.save_item_qc(self.db, item_id, "", "")
        self.assertEqual((cleared["qc_result"], cleared["qc_note"]), (None, None))
        with self.assertRaisesRegex(ValueError, "质控结论只能选"):
            cell_checkout.save_item_qc(self.db, item_id, "待定", "")

        uploaded = cell_checkout.add_item_qc_image(self.db, item_id, _FakeUpload("qc1.png", PNG))
        self.assertEqual(len(uploaded["qc_images"]), 1)
        stored_name = uploaded["qc_images"][0]["file"]
        path, orig_name = cell_checkout.get_item_qc_image(self.db, item_id, stored_name)
        self.assertEqual(orig_name, "qc1.png")
        self.assertEqual(Path(path).read_bytes()[:8], PNG[:8])

        with self.assertRaisesRegex(ValueError, "请上传图片文件"):
            cell_checkout.add_item_qc_image(self.db, item_id, _FakeUpload("bad.txt", b"hello"))

        removed = cell_checkout.remove_item_qc_image(self.db, item_id, stored_name)
        self.assertEqual(removed["qc_images"], [])
        self.assertFalse(Path(path).exists())
        with self.assertRaises(NotFoundError):
            cell_checkout.get_item_qc_image(self.db, item_id, stored_name)

    def test_request_qc_image_replaces_and_item_images_stay_separate(self):
        order, banks = self._order_with_cells("C404", {"cell_kind": "脾细胞"})
        request = cell_checkout.submit(
            self.db, {"order_ids": [order["id"]], "cell_bank_ids": [banks[0]["id"]]}, "李四"
        )
        self.assertEqual(request["qc_images"], [])
        request_id = request["id"]
        item_id = request["items"][0]["id"]

        first = cell_checkout.add_request_qc_image(self.db, request_id, _FakeUpload("batch.png", PNG))
        self.assertEqual(len(first["qc_images"]), 1)
        first_name = first["qc_images"][0]["file"]
        first_path, first_label = cell_checkout.get_request_qc_image(self.db, request_id, first_name)
        self.assertEqual(first_label, "batch.png")
        self.assertTrue(Path(first_path).is_file())

        second = cell_checkout.add_request_qc_image(self.db, request_id, _FakeUpload("batch2.png", PNG))
        self.assertEqual(len(second["qc_images"]), 1)
        self.assertNotEqual(second["qc_images"][0]["file"], first_name)
        self.assertEqual(second["qc_images"][0]["name"], "batch2.png")
        self.assertFalse(Path(first_path).exists())
        listed = cell_checkout.list_requests(self.db, {})["items"]
        stored = next(row for row in listed if row["id"] == request_id)
        self.assertEqual(stored["qc_images"], second["qc_images"])

        with self.assertRaisesRegex(ValueError, "请上传图片文件"):
            cell_checkout.add_request_qc_image(self.db, request_id, _FakeUpload("bad.txt", b"hello"))
        kept = next(row for row in cell_checkout.list_requests(self.db, {})["items"] if row["id"] == request_id)
        self.assertEqual(kept["qc_images"], second["qc_images"])

        removed = cell_checkout.remove_request_qc_image(self.db, request_id, second["qc_images"][0]["file"])
        self.assertEqual(removed["qc_images"], [])

        one = cell_checkout.add_item_qc_image(self.db, item_id, _FakeUpload("a.png", PNG))
        two = cell_checkout.add_item_qc_image(self.db, item_id, _FakeUpload("b.png", PNG))
        self.assertEqual(len(two["qc_images"]), 2)
        self.assertEqual(two["qc_images"][0]["file"], one["qc_images"][0]["file"])
        self.assertEqual(self.db.get(MolecularCellCheckoutRequest, request_id).qc_images or [], [])

    def test_qc_and_list_http_permissions(self):
        # 孔板不在四类闭库里，这条只测出库审核权限，不靠工号放行。
        order, banks = self._order_with_cells(
            "C402", {"cell_kind": "脾细胞", "box_location": "A1-01"}, build_type=service.BUILD_PLATE,
        )
        request = cell_checkout.submit(
            self.db, {"order_ids": [order["id"]], "cell_bank_ids": [banks[0]["id"]]}, "李四"
        )
        item_id = request["items"][0]["id"]
        candidate_order, candidate_banks = self._order_with_cells(
            "C403", {"cell_kind": "淋巴结", "box_location": "B2-02"}, build_type=service.BUILD_PLATE,
        )

        perms = {"codes": frozenset()}

        def _override_db():
            yield self.db

        def _override_user():
            return SimpleNamespace(id=1, username="tester", display_name="库管", full_name="库管")

        def _override_ctx():
            return UserContext(
                id=1,
                username="tester",
                display_name="库管",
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

        # 无权限不可查列表
        res = client.get("/api/molecular-cell/library-orders/cell_checkout/list")
        self.assertEqual(res.status_code, 403)

        # 文库编辑人员可以申请出库，但候选与提交结果都不得返回冻存位置
        perms["codes"] = frozenset({"molecular.library.edit"})
        res = client.post(
            "/api/molecular-cell/library-orders/cell_checkout/candidates",
            json={"order_ids": [candidate_order["id"]]},
        )
        self.assertEqual(res.status_code, 200)
        self.assertIsNone(res.json()["data"]["items"][0]["box_location"])

        res = client.post(
            "/api/molecular-cell/library-orders/cell_checkout/submit",
            json={"order_ids": [candidate_order["id"]], "cell_bank_ids": [candidate_banks[0]["id"]]},
        )
        self.assertEqual(res.status_code, 200)
        self.assertIsNone(res.json()["data"]["items"][0]["box_location"])
        self.assertEqual(
            self.db.get(DiscoveryCellBank, candidate_banks[0]["id"]).box_location,
            "B2-02",
        )

        # 只有出库页面码不能看列表，也不能写质控
        perms["codes"] = frozenset({"molecular.page.cell_checkout"})
        res = client.get("/api/molecular-cell/library-orders/cell_checkout/list")
        self.assertEqual(res.status_code, 403)

        res = client.post(
            f"/api/molecular-cell/library-orders/cell_checkout/items/{item_id}/qc",
            json={"qc_result": "合格", "qc_note": "ok"},
        )
        self.assertEqual(res.status_code, 403)
        res = client.post(
            f"/api/molecular-cell/library-orders/cell_checkout/items/{item_id}/qc_images",
            files={"file": ("qc.png", PNG, "image/png")},
        )
        self.assertEqual(res.status_code, 403)
        res = client.post(
            f"/api/molecular-cell/library-orders/cell_checkout/requests/{request['id']}/qc_images",
            files={"file": ("batch.png", PNG, "image/png")},
        )
        self.assertEqual(res.status_code, 403)

        # 拥有库管权限：可保存质控、上传图片、读取图片、删除图片
        perms["codes"] = frozenset({"molecular.library.cell_checkout.review"})
        res = client.post(
            f"/api/molecular-cell/library-orders/cell_checkout/items/{item_id}/qc",
            json={"qc_result": "合格", "qc_note": "活率达标"},
        )
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.json()["data"]["qc_result"], "合格")

        res = client.post(
            f"/api/molecular-cell/library-orders/cell_checkout/items/{item_id}/qc_images",
            files={"file": ("qc.png", PNG, "image/png")},
        )
        self.assertEqual(res.status_code, 200)
        file_name = res.json()["data"]["qc_images"][0]["file"]

        # 只有出库页面码不能读质控图片
        perms["codes"] = frozenset({"molecular.page.cell_checkout"})
        res = client.post("/api/molecular-cell/library-orders/cell_checkout/list", json={})
        self.assertEqual(res.status_code, 403)
        res = client.get(f"/api/molecular-cell/library-orders/cell_checkout/items/{item_id}/qc_images/{file_name}")
        self.assertEqual(res.status_code, 403)

        # 页面查看权限不可删除图片，库管权限可查看冻存位置并删除图片
        res = client.delete(f"/api/molecular-cell/library-orders/cell_checkout/items/{item_id}/qc_images/{file_name}")
        self.assertEqual(res.status_code, 403)

        perms["codes"] = frozenset({"molecular.library.cell_checkout.review"})
        res = client.post("/api/molecular-cell/library-orders/cell_checkout/list", json={})
        self.assertEqual(res.status_code, 200)
        listed = res.json()["data"]["items"]
        original_request = next(row for row in listed if row["id"] == request["id"])
        self.assertEqual(original_request["items"][0]["box_location"], "A1-01")
        res = client.delete(f"/api/molecular-cell/library-orders/cell_checkout/items/{item_id}/qc_images/{file_name}")
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.json()["data"]["qc_images"], [])

        res = client.post(
            f"/api/molecular-cell/library-orders/cell_checkout/requests/{request['id']}/qc_images",
            files={"file": ("batch.png", PNG, "image/png")},
        )
        self.assertEqual(res.status_code, 200)
        batch_name = res.json()["data"]["qc_images"][0]["file"]
        self.assertEqual(len(res.json()["data"]["qc_images"]), 1)
        res = client.get(
            f"/api/molecular-cell/library-orders/cell_checkout/requests/{request['id']}/qc_images/{batch_name}",
            headers={"X-Vita-Preview": "1"},
        )
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.headers["content-disposition"], "inline")
        self.assertEqual(res.content[:8], PNG[:8])
        res = client.delete(
            f"/api/molecular-cell/library-orders/cell_checkout/requests/{request['id']}/qc_images/{batch_name}"
        )
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.json()["data"]["qc_images"], [])

    @mock_download_drm
    def test_cell_checkout_read_is_separate_from_mrna_and_review(self):
        from openpyxl import load_workbook

        # 使用不受额外范围限制的记录，单独校验分区读写权限。
        order, banks = self._order_with_cells(
            "C404", {"cell_kind": "脾细胞", "box_location": "C3-03"}, build_type=service.BUILD_PLATE,
        )
        request = cell_checkout.submit(
            self.db, {"order_ids": [order["id"]], "cell_bank_ids": [banks[0]["id"]]}, "李四"
        )
        item_id = request["items"][0]["id"]
        perms = {"codes": frozenset(), "superuser": False}

        def _override_db():
            yield self.db

        def _override_user():
            return SimpleNamespace(id=1, username="tester", display_name="库管", full_name="库管")

        def _override_ctx():
            return UserContext(
                id=1,
                username="tester",
                display_name="库管",
                roles=[],
                permissions=list(perms["codes"]),
                is_superuser=perms["superuser"],
            )

        app.dependency_overrides[get_db] = _override_db
        app.dependency_overrides[get_current_user] = _override_user
        app.dependency_overrides[get_user_context] = _override_ctx
        self.addCleanup(app.dependency_overrides.clear)

        client = TestClient(app)
        self.addCleanup(client.close)
        list_url = "/api/molecular-cell/library-orders/cell_checkout/list"
        review_url = "/api/molecular-cell/library-orders/cell_checkout/review"

        for codes in (frozenset(), frozenset({"molecular.page.cell_checkout"}), frozenset({"molecular.page.library"})):
            perms["codes"] = codes
            self.assertEqual(client.get(list_url).status_code, 403)
            self.assertEqual(client.post(list_url, json={}).status_code, 403)
            self.assertEqual(client.post(review_url, json={"id": request["id"], "approve": True}).status_code, 403)

        perms["codes"] = frozenset({"molecular.library.cell_checkout.review"})
        uploaded = client.post(
            f"/api/molecular-cell/library-orders/cell_checkout/items/{item_id}/qc_images",
            files={"file": ("qc.png", PNG, "image/png")},
        )
        self.assertEqual(uploaded.status_code, 200)
        file_name = uploaded.json()["data"]["qc_images"][0]["file"]
        batch = client.post(
            f"/api/molecular-cell/library-orders/cell_checkout/requests/{request['id']}/qc_images",
            files={"file": ("batch.png", PNG, "image/png")},
        )
        self.assertEqual(batch.status_code, 200)
        batch_name = batch.json()["data"]["qc_images"][0]["file"]

        for code in ("molecular.mrna.checkout.review", "molecular.mrna.checkout.view"):
            perms["codes"] = frozenset({code})
            self.assertEqual(client.get(list_url).status_code, 403)
            self.assertEqual(client.post(list_url, json={}).status_code, 403)
            self.assertEqual(client.post(
                "/api/molecular-cell/library-orders/cell_checkout/export", json={"ids": [request["id"]]},
            ).status_code, 403)
            self.assertEqual(client.get(
                f"/api/molecular-cell/library-orders/cell_checkout/items/{item_id}/qc_images/{file_name}"
            ).status_code, 403)

        perms["superuser"] = True
        perms["codes"] = frozenset({"molecular.library.cell_checkout.review"})
        admin_rows = client.get(list_url).json()["data"]["items"]
        admin_row = next(item for item in admin_rows if item["id"] == request["id"])
        self.assertEqual(admin_row["items"][0]["box_location"], "C3-03")
        self.assertEqual(client.post(review_url, json={"id": request["id"], "approve": True}).status_code, 403)
        perms["superuser"] = False
        perms["codes"] = frozenset({"molecular.cell_checkout.view"})
        listed = client.get(list_url)
        self.assertEqual(listed.status_code, 200)
        row = next(item for item in listed.json()["data"]["items"] if item["id"] == request["id"])
        self.assertIsNone(row["items"][0]["box_location"])
        posted = client.post(list_url, json={"status": "待审核"})
        self.assertEqual(posted.status_code, 200)
        self.assertIsNone(
            next(item for item in posted.json()["data"]["items"] if item["id"] == request["id"])["items"][0]["box_location"]
        )
        exported = client.post(
            "/api/molecular-cell/library-orders/cell_checkout/export",
            json={"ids": [request["id"]]},
        )
        self.assertEqual(exported.status_code, 200)
        header = [cell.value for cell in next(load_workbook(BytesIO(unpack_download(exported.content))).active.iter_rows(max_row=1))]
        self.assertNotIn("冻存位置", header)
        image = client.get(
            f"/api/molecular-cell/library-orders/cell_checkout/items/{item_id}/qc_images/{file_name}"
        )
        self.assertEqual(image.status_code, 200)
        self.assertEqual(unpack_download(image.content)[:8], PNG[:8])
        batch_image = client.get(
            f"/api/molecular-cell/library-orders/cell_checkout/requests/{request['id']}/qc_images/{batch_name}"
        )
        self.assertEqual(batch_image.status_code, 200)
        self.assertEqual(unpack_download(batch_image.content)[:8], PNG[:8])
        self.assertEqual(
            client.post(review_url, json={"id": request["id"], "approve": True}).status_code,
            403,
        )
        self.assertEqual(
            client.post(
                f"/api/molecular-cell/library-orders/cell_checkout/items/{item_id}/qc",
                json={"qc_result": "合格", "qc_note": "不该写成"},
            ).status_code,
            403,
        )
        self.assertEqual(
            client.post(
                f"/api/molecular-cell/library-orders/cell_checkout/items/{item_id}/qc_images",
                files={"file": ("extra.png", PNG, "image/png")},
            ).status_code,
            403,
        )
        self.assertEqual(
            client.delete(
                f"/api/molecular-cell/library-orders/cell_checkout/items/{item_id}/qc_images/{file_name}"
            ).status_code,
            403,
        )
        self.assertEqual(
            client.delete(
                f"/api/molecular-cell/library-orders/cell_checkout/requests/{request['id']}/qc_images/{batch_name}"
            ).status_code,
            403,
        )
        stored = self.db.get(MolecularCellCheckoutRequest, request["id"])
        self.assertEqual(stored.status, "待审核")
        self.assertIsNone(self.db.get(MolecularCellCheckoutItem, item_id).qc_result)
