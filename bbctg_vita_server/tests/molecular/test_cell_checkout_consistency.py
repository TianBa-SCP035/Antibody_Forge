"""仅用内存模拟列表和过期会话，锁语句按 MySQL 方言编译检查。"""

from types import SimpleNamespace
from unittest.mock import patch

from sqlalchemy.dialects import mysql

from models.molecular_cell import MolecularCellCheckoutItem, MolecularCellCheckoutRequest, MolecularLibraryOrder
from modules.molecular_cell.library_orders import cell_checkout, routes, service
from support import DbTestCase


class CellCheckoutConsistencyTests(DbTestCase):
    tables = (MolecularCellCheckoutRequest, MolecularCellCheckoutItem, MolecularLibraryOrder)

    def test_get_and_post_use_identical_scoped_pages_and_preserve_legacy_list(self):
        self.db.add_all([
            MolecularCellCheckoutRequest(id=i, request_no=f"R{i}", status="待审核" if i < 204 else "已通过")
            for i in range(1, 205)
        ])
        self.db.add_all([
            MolecularLibraryOrder(id=1, library_order_id="O1", build_type="B"),
            MolecularCellCheckoutItem(request_id=202, library_order_id=1, cell_bank_id=2),
            MolecularCellCheckoutItem(request_id=1, cell_bank_id=1, box_location="hidden"),
        ])
        self.db.commit()
        args = dict(db=self.db, context=SimpleNamespace(allows=lambda _: False), scope=frozenset({"A"}))
        query = {"status": "待审核", "page": 99, "limit": 50}
        with patch.object(service, "closed_checkout_exclusion", return_value=MolecularCellCheckoutRequest.id != 203):
            legacy = routes.cell_checkout_list_get(status="待审核", **args)["data"]
            self.assertEqual(set(legacy), {"items"})
            self.assertEqual([row["id"] for row in legacy["items"]], list(range(201, 1, -1)))
            self.assertEqual(legacy, routes.cell_checkout_list(routes.CellCheckoutListRequest(status="待审核"), **args)["data"])
            page = routes.cell_checkout_list_get(**query, **args)["data"]
            self.assertEqual(page, routes.cell_checkout_list(routes.CellCheckoutListRequest(**query), **args)["data"])
        self.assertEqual((page["total"], page["page"], page["limit"]), (201, 5, 50))
        self.assertEqual([row["id"] for row in page["items"]], [1])
        self.assertIsNone(page["items"][0]["items"][0]["box_location"])

    def test_locked_read_refreshes_cached_pending_before_decision(self):
        cached = MolecularCellCheckoutRequest(id=1, request_no="R1", status="待审核")
        self.db.add(cached)
        self.db.commit()
        with self.Session() as other:
            cell_checkout.review(other, 1, False, "first")
        self.assertEqual(cached.status, "待审核")
        with patch.object(self.db, "scalar", wraps=self.db.scalar) as scalar:
            with self.assertRaisesRegex(ValueError, "已审核"):
                cell_checkout.review(self.db, 1, True, "second")
        stmt = scalar.call_args_list[0].args[0]
        self.assertIn("FOR UPDATE", str(stmt.compile(dialect=mysql.dialect())))
        self.assertEqual((cached.status, cached.reviewer), ("已驳回", "first"))
