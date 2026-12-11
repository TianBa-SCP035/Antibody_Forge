"""免疫效价工单统计与列表筛选规则。"""

from types import SimpleNamespace

from fastapi import HTTPException
from fastapi.testclient import TestClient

from db.session import get_db
from models.immunology import (
    SerumBlockingAntigen,
    SerumBlockingConclusion,
    SerumBlockingPc,
    SerumBlockingSecondary,
    SerumImmMouse,
    SerumImmProject,
    SerumImmStep,
    SerumTiterOrder,
)
from models.mega_automation import MegaFlowWorkOrder
from modules.auth.dependencies import get_current_user
from modules.auth.permissions import UserContext, get_user_context
from modules.immunology.titer import service as titer
from modules.immunology.titer import routes as titer_routes
from server import app
from support import DbTestCase


class TiterStatsTests(DbTestCase):
    tables = (
        SerumImmProject,
        SerumImmMouse,
        SerumImmStep,
        SerumTiterOrder,
        SerumBlockingAntigen,
        SerumBlockingConclusion,
        SerumBlockingPc,
        SerumBlockingSecondary,
        MegaFlowWorkOrder,
    )

    def test_stats_apply_blood_collection_range_like_list(self):
        self.db.add(
            SerumImmProject(
                project_code="P1",
                experiment_id="E1",
                project_status="已采血",
            )
        )
        for code, blood in (("T1", "2026-10-01"), ("T2", "2026-10-20")):
            self.db.add(
                SerumTiterOrder(
                    experiment_id="E1",
                    titer_order_id=code,
                    blood_collection_date=blood,
                    serum_status="已采血",
                )
            )
        self.db.commit()

        scope = {
            "blood_collection_start": "2026-10-15",
            "blood_collection_end": "2026-10-31",
        }
        self.assertEqual(titer.get_titer_order_stats(self.db, {})["pending"], 2)
        self.assertEqual(titer.get_titer_order_stats(self.db, scope)["pending"], 1)
        self.assertEqual(
            titer.get_titer_order_stats(
                self.db,
                {**scope, "blood_collection_start": "2026-11-01"},
            )["pending"],
            0,
        )

    def test_invalid_date_filter_is_rejected_not_ignored(self):
        with self.assertRaisesRegex(ValueError, "日期筛选格式不正确"):
            titer.get_titer_order_stats(
                self.db,
                {"blood_collection_start": "2026/10/15"},
            )

    def test_empty_existing_order_save_requires_order_edit_permission(self):
        order = SerumTiterOrder(experiment_id="E-empty", titer_order_id="T-empty")
        self.db.add(order)
        self.db.commit()

        context = UserContext(
            id=1,
            username="tester",
            display_name="测试员",
            roles=[],
            permissions=[],
        )
        with self.assertRaises(HTTPException) as raised:
            titer_routes._validate_titer_order_save(
                self.db,
                SimpleNamespace(id=1, username="tester", full_name="测试员"),
                context,
                {"id": order.id},
            )
        self.assertEqual(raised.exception.status_code, 403)

    def test_header_filters_follow_displayed_mouse_count(self):
        for code in ("E1", "E2"):
            self.db.add(
                SerumImmProject(
                    project_code=code,
                    experiment_id=code,
                    project_status="已采血",
                )
            )
        self.db.add_all(
            [
                SerumImmMouse(experiment_id="E1", mouse_count=" 3 "),
                *(
                    SerumImmMouse(experiment_id="E1", mouse_count=text)
                    for text in ("/", "+2", "-1", "５", "10+2")
                ),
            ]
        )
        self.db.add(
            SerumTiterOrder(
                experiment_id="E1",
                titer_order_id="T1",
                serum_status="已采血",
            )
        )
        self.db.add(
            SerumTiterOrder(
                experiment_id="E2",
                titer_order_id="T2",
                serum_status="已采血",
                mouse_count=5,
            )
        )
        self.db.commit()

        values = titer.get_titer_order_column_values(
            self.db,
            {"field": "mouse_count"},
        )["items"]
        self.assertEqual(values, [{"value": 3, "count": 1}, {"value": 5, "count": 1}])
        three = {"field_filters": [{"field": "mouse_count", "values": [3]}]}
        self.assertEqual(
            [
                (item["titer_order_id"], item["mouse_count"])
                for item in titer.get_titer_order_list(self.db, three)["items"]
            ],
            [("T1", 3)],
        )
        self.assertEqual(titer.get_titer_order_stats(self.db, three)["pending"], 1)
        tested = {
            "field_filters": [{"field": "serum_status", "values": ["已检测"]}]
        }
        self.assertEqual(titer.get_titer_order_list(self.db, tested)["total"], 0)
        self.assertEqual(titer.get_titer_order_stats(self.db, tested)["pending"], 2)

    def test_titer_order_http_permissions(self):
        self.db.add(SerumImmProject(project_code="P-HTTP", experiment_id="E-HTTP", project_status="已采血"))
        order = SerumTiterOrder(experiment_id="E-HTTP", titer_order_id="T-HTTP", serum_status="已采血")
        self.db.add(order)
        self.db.commit()

        perms = {"codes": frozenset()}

        def _override_db():
            yield self.db

        def _override_user():
            return SimpleNamespace(id=1, username="tester", display_name="测试员")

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

        # 无权限拒绝列表、空载荷保存与删除
        self.assertEqual(client.post("/api/serum/titer/order/list", json={}).status_code, 403)
        self.assertEqual(client.post("/api/serum/titer/order/save", json={"id": order.id}).status_code, 403)
        self.assertEqual(client.post("/api/serum/titer/order/delete", json={"id": order.id}).status_code, 403)

        # 仅有页面查看权限：可查列表，仍不可保存或删除
        perms["codes"] = frozenset({"serum.page.titer_order"})
        self.assertEqual(client.post("/api/serum/titer/order/list", json={}).status_code, 200)
        self.assertEqual(client.post("/api/serum/titer/order/save", json={"id": order.id}).status_code, 403)
        self.assertEqual(client.post("/api/serum/titer/order/delete", json={"id": order.id}).status_code, 403)

        # 拥有工单编辑权限可保存，删除仍需独立删除权限
        perms["codes"] = frozenset({"serum.titer_order.edit"})
        self.assertEqual(client.post("/api/serum/titer/order/save", json={"id": order.id}).status_code, 200)
        self.assertEqual(client.post("/api/serum/titer/order/delete", json={"id": order.id}).status_code, 403)

        perms["codes"] = frozenset({"serum.titer_order.delete"})
        self.assertEqual(client.post("/api/serum/titer/order/delete", json={"id": order.id}).status_code, 200)
