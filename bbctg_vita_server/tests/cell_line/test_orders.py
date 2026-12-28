from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import select

from core.errors import setup_exception_handlers
from db.session import get_db
from models.cell_line import CellLineOrder
from models.system import SysUser
from modules.auth.dependencies import get_current_user
from modules.auth.permissions import UserContext, get_user_context
from modules.cell_line.routes import router
from modules.registry import FEATURE_INDEX
from modules.system.service import list_permissions
from support import DbTestCase
from utils.clock import today_local


class CellLineOrderTests(DbTestCase):
    tables = (CellLineOrder,)

    def setUp(self):
        super().setUp()
        self.app = FastAPI()
        setup_exception_handlers(self.app)
        self.app.include_router(router)
        self.app.dependency_overrides[get_db] = lambda: self.db
        self.user = SysUser(id=8, username="tester", display_name="测试用户")
        self.app.dependency_overrides[get_current_user] = lambda: self.user
        self.permissions = ["cell_line.page.order", "cell_line.order.create", "cell_line.order.edit", "cell_line.order.delete"]
        self.app.dependency_overrides[get_user_context] = lambda: UserContext(
            self.user.id, self.user.username, self.user.display_name or self.user.username, [], self.permissions,
        )
        self.client = TestClient(self.app)
        self.addCleanup(self.client.close)
        self.required = {
            "project_no": "P-01", "test_requirements": "测试记录",
            "target": "示例靶点", "cell_name": "示例细胞", "quantity": "2", "plasmid_name": "示例质粒",
        }

    def test_list_and_create_require_login(self):
        del self.app.dependency_overrides[get_current_user]
        del self.app.dependency_overrides[get_user_context]
        self.assertEqual(self.client.get("/orders").status_code, 401)
        self.assertEqual(self.client.post("/orders", json=self.required).status_code, 401)
        self.assertEqual(self.client.post("/orders/1/update", json={}).status_code, 401)
        self.assertEqual(self.client.post("/orders/1/delete").status_code, 401)

    def test_cell_line_permission_catalog_and_menus(self):
        permissions = {p["code"]: p for p in list_permissions() if p["module"] == "cell_line"}
        parent = FEATURE_INDEX["menu.cell_line"]["config"]["path"]
        self.assertEqual(parent, "/cell-line-construction")
        for key, path in (("order", "orders"), ("inventory", "inventory"), ("query", "query"), ("plasmid_library", "plasmid-library")):
            page = permissions[f"cell_line.page.{key}"]
            self.assertEqual(page["route_path"], f"{parent}/{path}")
            menu = FEATURE_INDEX[f"menu.cell_line.{key}"]["config"]
            self.assertEqual(menu["parent_code"], "menu.cell_line")
            self.assertEqual(menu["path"], page["route_path"])
        self.assertEqual(permissions["cell_line.order.create"]["parent_code"], "cell_line.page.order")
        self.assertEqual(permissions["cell_line.order.delete"]["parent_code"], "cell_line.page.order")
        self.assertEqual(permissions["cell_line.order.edit"]["parent_code"], "cell_line.page.order")

    def test_order_permissions_are_independent(self):
        for codes in ([], ["cell_line.page.inventory"], ["cell_line.page.query"], ["cell_line.page.plasmid_library"], ["cell_line.order.create"]):
            with self.subTest(codes=codes):
                self.permissions[:] = codes
                self.assertEqual(self.client.get("/orders").status_code, 403)
                self.assertEqual(self.client.post("/orders/list", json={}).status_code, 403)
                self.assertEqual(self.client.post("/orders/column_values", json={"field": "target"}).status_code, 403)
                self.assertEqual(self.client.post("/orders", json=self.required).status_code, 403)
                self.assertEqual(self.client.post("/orders/1/update", json={}).status_code, 403)
                self.assertEqual(self.client.post("/orders/1/delete").status_code, 403)
        self.permissions[:] = ["cell_line.page.order"]
        self.assertEqual(self.client.get("/orders").status_code, 200)
        self.assertEqual(self.client.post("/orders/list", json={}).status_code, 200)
        self.assertEqual(self.client.post("/orders/column_values", json={"field": "target"}).status_code, 200)
        self.assertEqual(self.client.post("/orders", json=self.required).status_code, 403)
        self.assertEqual(self.client.post("/orders/1/update", json={}).status_code, 403)
        self.assertEqual(self.client.post("/orders/1/delete").status_code, 403)
        self.assertEqual(self.client.get("/orders").json()["data"]["total"], 0)

    def test_all_columns_round_trip_and_other_users_can_read(self):
        fields = {
            **self.required, "target": "示例", "registration_date": "2026-12-15",
            "ordered_by": "代填姓名", "cell_name": "记录一",
            "quantity": "2 份", "plasmid_name": "记录二", "plasmid_status": "质粒大提完成",
            "infection_date": "2026-12-17", "basal_cell": "CHO-S", "experiment_status": "实验开始",
            "remarks": "第一行\n第二行",
        }
        response = self.client.post("/orders", json={**fields, "created_by": 99, "id": 42})
        self.assertEqual(response.status_code, 200)
        self.assertIsNone(response.json()["data"]["plasmid_status"])
        updated = self.client.post(f"/orders/{response.json()['data']['id']}/update", json={
            "plasmid_status": "质粒大提完成", "infection_date": "2026-12-17",
            "basal_cell": "CHO-S", "experiment_status": "实验开始", "remarks": "第一行\n第二行",
            "project_no": "不应改",
        })
        self.assertEqual(updated.status_code, 200)
        row = self.db.scalars(select(CellLineOrder)).one()
        self.assertEqual(row.created_by, 8)
        self.assertNotEqual(row.id, 42)
        self.assertEqual(row.project_no, "P-01")
        self.user = SysUser(id=9, username="reader")
        page = self.client.get("/orders").json()["data"]
        self.assertEqual(page["items"][0]["id"], row.id)
        for key, value in fields.items():
            self.assertEqual(page["items"][0][key], value)
        self.assertIsNone(page["items"][0]["required_date"])
        self.assertIsNone(page["items"][0]["category"])

    def test_defaults_and_newest_first_across_pages(self):
        for code in ("A", "B"):
            result = self.client.post("/orders", json={**self.required, "project_no": code}).json()["data"]
            self.assertEqual(result["registration_date"], today_local().isoformat())
            self.assertEqual(result["ordered_by"], "测试用户")
        for page, code in enumerate(("B", "A"), start=1):
            data = self.client.get("/orders", params={"page": page, "limit": 1}).json()["data"]
            self.assertEqual(data["total"], 2)
            self.assertEqual([item["project_no"] for item in data["items"]], [code])

    def test_sort_before_pagination_keeps_blanks_last_and_ties_newest_first(self):
        for code, day in (("C", "2026-12-01"), ("B", "2026-10-01"), ("A", "2026-12-01"), ("D", None)):
            created = self.client.post("/orders", json={**self.required, "project_no": code}).json()["data"]
            if day:
                self.client.post(f"/orders/{created['id']}/update", json={"infection_date": day})
        for field, direction, expected in (
            ("project_no", "asc", ["A", "B", "C", "D"]),
            ("infection_date", "asc", ["B", "A", "C", "D"]),
            ("infection_date", "desc", ["A", "C", "B", "D"]),
        ):
            codes = []
            for page in (1, 2):
                params = {"sort_field": field, "sort_dir": direction, "page": page, "limit": 2}
                data = self.client.get("/orders", params=params).json()["data"]
                codes.extend(row["project_no"] for row in data["items"])
            self.assertEqual(codes, expected)

    def test_sort_accepts_only_visible_columns_except_remarks(self):
        for field in (
            "target", "registration_date", "project_no", "ordered_by",
            "cell_name", "quantity", "plasmid_name", "test_requirements", "plasmid_status",
            "infection_date", "basal_cell", "experiment_status",
        ):
            self.assertEqual(self.client.get("/orders", params={"sort_field": field}).status_code, 200, field)
        for field, direction in (("remarks", "asc"), ("created_by", "desc"), ("unknown", "asc"), ("target", "bad")):
            response = self.client.get("/orders", params={"sort_field": field, "sort_dir": direction})
            self.assertEqual(response.status_code, 422)

    def test_invalid_inputs_do_not_create_records(self):
        for invalid in (
            {"project_no": "x" * 129},
            {"target": " "}, {"cell_name": None}, {"quantity": ""}, {"plasmid_name": "\t"},
        ):
            with self.subTest(invalid=list(invalid)):
                response = self.client.post("/orders", json={**self.required, **invalid})
                self.assertEqual(response.status_code, 422)
                self.assertEqual(response.json()["code"], 1)
        self.assertEqual(self.client.get("/orders").json()["data"]["total"], 0)
        created = self.client.post("/orders", json=self.required).json()["data"]
        for invalid in (
            {"infection_date": "bad"}, {"remarks": "x" * 2001}, {"basal_cell": []},
            {"plasmid_status": "待确认"}, {"basal_cell": "HEK293"}, {"experiment_status": "进行中"},
        ):
            with self.subTest(invalid=list(invalid)):
                response = self.client.post(f"/orders/{created['id']}/update", json=invalid)
                self.assertEqual(response.status_code, 422)
                self.assertEqual(response.json()["code"], 1)

    def test_create_allows_empty_test_requirements(self):
        payload = {key: value for key, value in self.required.items() if key != "test_requirements"}
        response = self.client.post("/orders", json=payload)
        self.assertEqual(response.status_code, 200)
        self.assertIsNone(response.json()["data"]["test_requirements"])
        blank = self.client.post("/orders", json={**payload, "project_no": "P-02", "test_requirements": "  "})
        self.assertEqual(blank.status_code, 200)
        self.assertIsNone(blank.json()["data"]["test_requirements"])

    def test_create_allows_missing_or_blank_project_no(self):
        payload = {key: value for key, value in self.required.items() if key != "project_no"}
        for extra in ({}, {"project_no": None}, {"project_no": " \t"}):
            with self.subTest(extra=extra):
                response = self.client.post("/orders", json={**payload, **extra})
                self.assertEqual(response.status_code, 200)
                self.assertIsNone(response.json()["data"]["project_no"])
        self.assertEqual(self.db.scalars(select(CellLineOrder.project_no)).all(), [None] * 3)

    def test_cho_k1_option_also_matches_legacy_rows(self):
        legacy = self.client.post("/orders", json=self.required).json()["data"]
        row = self.db.get(CellLineOrder, legacy["id"])
        row.basal_cell = "SHO-K1"
        self.db.commit()
        current = self.client.post("/orders", json=self.required).json()["data"]
        updated = self.client.post(f"/orders/{current['id']}/update", json={"basal_cell": "CHO-K1"})
        self.assertEqual(updated.status_code, 200)
        self.assertEqual(updated.json()["data"]["basal_cell"], "CHO-K1")
        query = self.client.post("/orders/list", json={
            "field_filters": [{"field": "basal_cell", "values": ["CHO-K1"]}],
        }).json()["data"]
        self.assertEqual([(item["id"], item["basal_cell"]) for item in query["items"]], [
            (current["id"], "CHO-K1"), (legacy["id"], "CHO-K1"),
        ])
        values = self.client.post("/orders/column_values", json={"field": "basal_cell"}).json()["data"]
        self.assertEqual(values["items"], [{"value": "CHO-K1", "count": 2}])
        self.assertEqual(row.basal_cell, "SHO-K1")

    def test_edit_clears_experiment_status_and_blank_filter_finds_it(self):
        cleared, active = [self.client.post("/orders", json=self.required).json()["data"]["id"] for _ in range(2)]
        for order_id in (cleared, active):
            response = self.client.post(f"/orders/{order_id}/update", json={"experiment_status": "实验开始"})
            self.assertEqual(response.status_code, 200)
        response = self.client.post(f"/orders/{cleared}/update", json={"experiment_status": None})
        self.assertEqual(response.status_code, 200)
        self.assertIsNone(response.json()["data"]["experiment_status"])
        blank = self.client.post("/orders/list", json={
            "field_filters": [{"field": "experiment_status", "values": [""]}],
        }).json()["data"]
        self.assertEqual([item["id"] for item in blank["items"]], [cleared])

    def test_delete_removes_one_order(self):
        created = self.client.post("/orders", json=self.required).json()["data"]
        missing = self.client.post("/orders/999999/delete")
        self.assertEqual(missing.status_code, 404)
        deleted = self.client.post(f"/orders/{created['id']}/delete")
        self.assertEqual(deleted.status_code, 200)
        self.assertEqual(deleted.json()["data"]["id"], created["id"])
        self.assertEqual(self.client.get("/orders").json()["data"]["total"], 0)
        self.permissions[:] = ["cell_line.page.order", "cell_line.order.create"]
        again = self.client.post("/orders", json=self.required).json()["data"]
        self.assertEqual(self.client.post(f"/orders/{again['id']}/delete").status_code, 403)
        self.assertEqual(self.client.get("/orders").json()["data"]["total"], 1)

    def test_query_filters_and_column_values(self):
        first = self.client.post("/orders", json={
            **self.required,
            "project_no": "P-101",
            "target": "VISTA",
            "ordered_by": "张三",
            "test_requirements": "流式高表达",
        }).json()["data"]
        self.client.post(f"/orders/{first['id']}/update", json={
            "basal_cell": "CHO-S", "plasmid_status": "质粒大提中",
        })
        second = self.client.post("/orders", json={
            **self.required,
            "project_no": "P-202",
            "target": "PD1",
            "ordered_by": "李四",
        }).json()["data"]
        self.client.post(f"/orders/{second['id']}/update", json={
            "basal_cell": "KOP293", "plasmid_status": "质粒大提完成", "remarks": "特殊批次",
        })
        by_kw = self.client.post("/orders/list", json={"keyword": "特殊批次"}).json()["data"]
        self.assertEqual([item["project_no"] for item in by_kw["items"]], ["P-202"])

        by_header = self.client.post("/orders/list", json={
            "field_filters": [{"field": "basal_cell", "values": ["CHO-S"]}],
            "page": 5,
            "limit": 20,
        }).json()["data"]
        self.assertEqual(by_header["page"], 1)
        self.assertEqual([item["project_no"] for item in by_header["items"]], ["P-101"])

        vals = self.client.post("/orders/column_values", json={
            "field": "basal_cell",
            "field_filters": [{"field": "basal_cell", "values": ["CHO-S"]}],
        }).json()["data"]
        self.assertEqual(
            [(item["value"], item["count"]) for item in vals["items"]],
            [("CHO-S", 1), ("KOP293", 1)],
        )
        blank = self.client.post("/orders", json={**self.required, "project_no": "P-303"}).json()["data"]
        self.assertIsNone(blank["plasmid_status"])
        by_blank = self.client.post("/orders/list", json={
            "field_filters": [{"field": "plasmid_status", "values": [""]}],
        }).json()["data"]
        self.assertEqual([item["project_no"] for item in by_blank["items"]], ["P-303"])
