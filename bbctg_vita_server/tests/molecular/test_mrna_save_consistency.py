"""库存工作台的单条及整批乐观锁，只使用内存库。"""

from sqlalchemy import event

from core.errors import ConflictError, NotFoundError
from models.molecular_cell import MolecularLnpOrder, MolecularMrnaStock
from modules.molecular_cell.lnp import library_service as service
from modules.molecular_cell.lnp.library_routes import BatchSaveRequest, SaveRequest
from support import DbTestCase
from utils.batch_save import CONFLICT_MESSAGE


class MrnaSaveConsistencyTests(DbTestCase):
    tables = (MolecularMrnaStock, MolecularLnpOrder)

    def setUp(self):
        super().setUp()
        self.first = service.save(self.db, {"project_code": "P1", "library_no": "M1"})
        self.second = service.save(self.db, {"project_code": "P2", "library_no": "M2"})

    def test_single_rejects_stale_field_and_accepts_other_edits(self):
        row_id = self.first["id"]
        with self.Session() as other:
            service.save(other, {"id": row_id, "project_code": "P3"})
        request = SaveRequest.model_validate({
            "id": row_id, "project_code": "P4", "_expected": {"project_code": "P1"},
        })
        with self.assertRaisesRegex(ConflictError, CONFLICT_MESSAGE):
            service.save(self.db, request.model_dump(exclude_unset=True))
        self.db.rollback()
        saved = service.save(self.db, {
            "id": row_id, "library_no": "M3",
            "_expected": {"library_no": " M1 ", "stock_alert": True, "outbound_total": "旧值"},
        })
        self.assertEqual((saved["project_code"], saved["library_no"]), ("P3", "M3"))

    def test_batch_checks_every_baseline_before_any_write(self):
        request = BatchSaveRequest.model_validate({"items": [
            {"id": self.second["id"], "project_code": "P4", "_expected": {"project_code": "P2"}},
            {"id": self.first["id"], "locations": [], "_expected": {"locations": ["旧位置"]}},
        ]})
        writes = []

        @event.listens_for(self.db, "before_flush")
        def record_flush(session, *_):
            writes.extend(session.dirty)

        with self.assertRaisesRegex(ConflictError, CONFLICT_MESSAGE):
            service.save_batch(self.db, [item.model_dump(exclude_unset=True) for item in request.items])
        self.assertEqual(writes, [])
        self.assertEqual(service.load_stock(self.db, self.second["id"]).project_code, "P2")

    def test_batch_rejects_duplicates_and_missing_rows(self):
        change = {"id": self.first["id"], "project_code": "P3"}
        with self.assertRaisesRegex(ValueError, "不能重复提交"):
            service.save_batch(self.db, [change, dict(change, id=str(change["id"]))])
        with self.assertRaises(NotFoundError):
            service.save_batch(self.db, [change, {"id": 999}])
        self.assertEqual(service.load_stock(self.db, change["id"]).project_code, "P1")

    def test_batch_preserves_order_and_supports_legacy_writes(self):
        saved = service.save_batch(self.db, [
            {"id": self.second["id"], "locations": "", "_expected": {"locations": []}},
            {"id": self.first["id"], "project_code": "P3"},
            {"project_code": "P4"},
        ])["items"]
        self.assertEqual([row["project_code"] for row in saved], ["P2", "P3", "P4"])
        page = service.get_list(self.db, {"page": 99, "limit": 1, "keyword": "P3"})
        self.assertEqual(page["page"], 1)
        self.assertEqual([row["id"] for row in page["items"]], [self.first["id"]])
