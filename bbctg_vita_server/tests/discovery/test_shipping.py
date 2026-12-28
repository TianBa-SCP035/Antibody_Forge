from types import SimpleNamespace
from unittest.mock import patch

from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import select

from db.session import get_db
from models.discovery import DiscoverySynthesisOrder as Order
from models.shipping import ShippingRecord
from modules.shipping import service
from modules.shipping.routes import router
from modules.supernatant_receive.service import _mark_shipped
from support import DbTestCase


def item(number="A1", code=" SF001 ", day="2026-11-26", goods="上清"):
    return dict(orderNo=number, trackingNumber=code, sendOutDate=day, goods=goods)


class ShippingTest(DbTestCase):
    tables = (Order, ShippingRecord)

    def setUp(self):
        super().setUp()
        app = FastAPI()
        app.include_router(router)
        app.dependency_overrides[get_db] = lambda: self.db
        self.client = TestClient(app)
        self.addCleanup(self.client.close)
        self.settings = SimpleNamespace(shipping_receive_token="demo", shipping_receive_ips="",
                                        shipping_query_urls="", shipping_query_tokens="")
        for module in ("routes", "service"):
            mocked = patch(f"modules.shipping.{module}.get_settings", return_value=self.settings)
            mocked.start()
            self.addCleanup(mocked.stop)

    def order(self, corp="擎科", number="a1", status="合成中"):
        row = Order(synthesis_order_id=f"SYN-{corp}-{number}", order_no=number, synthetic_corp=corp,
                    priority="正常", order_kind="常规合成", supply_mode="合成到货", status=status,
                    target_type="分泌型", arrival_date="2026-11-30")
        self.db.add(row)
        self.db.commit()
        return row

    def post(self, *items):
        return self.client.post("/receive", headers={"X-Callback-Token": "demo"},
                                json={"corpName": "擎科", "data": items})

    def test_atomic_validation_and_auth(self):
        self.assertEqual(self.client.post("/receive", json={}).status_code, 401)
        for bad in [item(day="2026-02-30"), item(goods="未知"), item(code=" ")]:
            self.assertEqual(self.post(item(), bad).json()["code"], 0)
        self.assertIsNone(self.db.scalar(select(ShippingRecord)))
        self.settings.shipping_receive_token = ""
        self.assertEqual(self.post(item()).status_code, 503)

    def test_batch_replay_and_plate_after_shipping(self):
        row = self.order()
        other = self.order("君跻")
        second = self.order(number="A2")
        for _ in range(2):
            reply = self.post(item(), item("A2", goods="上清、质粒"), item(code="SF002", day="2026-11-24"))
            self.assertEqual(reply.json(), {"code": 1, "msg": "success", "data": None})
        self.assertEqual(row.tracking_number, "SF002、SF001")
        self.assertEqual(second.tracking_number, "SF001")
        self.assertIsNone(other.tracking_number)
        self.assertEqual(len(service.details(self.db, row)), 2)
        _mark_shipped(self.db, "A1", "2026-12-01", 98)
        self.assertEqual((row.arrival_date, row.arrival_count), ("2026-11-24", 98))
        self.post(item(code="SF002", day="2026-11-28"))
        self.assertEqual(row.arrival_date, "2026-11-26")

    def test_late_match_and_non_supernatant(self):
        self.post(item(goods="质粒、甘油菌"))
        row = self.order()
        service.pending(self.db)
        self.assertEqual(row.tracking_number, "SF001")
        self.assertEqual(row.arrival_date, "2026-11-30")
        self.assertIsNone(row.shipping_date)

    def test_order_change_and_manual_edit(self):
        row = self.order()
        self.post(item())
        service.synthesis._apply_fields(row, {"arrival_date": "2026-11-30"})
        self.assertEqual(row.arrival_date, "2026-11-26")
        service.synthesis._apply_fields(row, {"order_no": "A9"})
        self.assertIsNone(row.tracking_number)
        self.assertIsNone(row.arrival_date)

    def test_tracking_number_filters_and_export(self):
        row = self.order()
        self.order(number="A2")
        self.post(item(), item(code="SF002"))
        for filters in ({"keyword": "SF002"}, {"field_filters": [
            {"field": "tracking_number", "values": ["SF002"]}
        ]}):
            stmt = service.synthesis._apply_list_filters(select(Order), filters, db=self.db)
            self.assertEqual(self.db.scalars(stmt).all(), [row])
        self.assertIn(("快递单号", "tracking_number"), service.synthesis.EXPORT_COLUMNS)

    def test_supplier_names_match_vita_orders(self):
        for alias, corp in [("GentleGen", "君跻"), ("擎科生物", "擎科")]:
            row = self.order(corp)
            service.receive(self.db, {"corpName": alias, "data": [item()]})
            self.assertEqual(row.arrival_date, "2026-11-26")
            service.receive(self.db, {"corpName": corp, "data": [item()]})
            self.assertEqual(len(service.details(self.db, row)), 1)

    def test_completed_not_reopened(self):
        row = self.order(status="已完成")
        self.post(item())
        self.assertEqual((row.status, row.arrival_date), ("已完成", "2026-11-26"))

    @patch("modules.shipping.service.requests.post")
    def test_query_checks_order_and_backfills_estimate(self, post):
        self.settings.shipping_query_urls = "擎科=https://example.invalid/query"
        row = self.order()
        post.return_value.status_code = 200
        post.return_value.json.return_value = {"code": 1, "data": [item("A2")]}
        self.assertIn("其他订单", service.pull(self.db, "擎科", "A1"))
        self.assertIsNone(self.db.scalar(select(ShippingRecord)))
        post.return_value.json.return_value = {"code": 1, "data": [item()]}
        self.assertEqual(service.pending(self.db)["queried"], 1)
        self.assertEqual(row.arrival_date, "2026-11-26")
        self.assertEqual(service.pending(self.db)["queried"], 0)
