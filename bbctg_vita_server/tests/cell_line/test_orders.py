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
        self.permissions = ["cell_line.page.order", "cell_line.order.create"]
        self.app.dependency_overrides[get_user_context] = lambda: UserContext(
            self.user.id, self.user.username, self.user.display_name or self.user.username, [], self.permissions,
        )
        self.client = TestClient(self.app)
        self.addCleanup(self.client.close)
        self.required = {"project_no": "P-01", "required_date": "2026-12-16", "test_requirements": "测试记录"}

    def test_list_and_create_require_login(self):
        del self.app.dependency_overrides[get_current_user]
        del self.app.dependency_overrides[get_user_context]
        self.assertEqual(self.client.get("/orders").status_code, 401)
        self.assertEqual(self.client.post("/orders", json=self.required).status_code, 401)

    def test_cell_line_permission_catalog_and_menus(self):
        permissions = {p["code"]: p for p in list_permissions() if p["module"] == "cell_line"}
        parent = FEATURE_INDEX["menu.cell_line"]["config"]["path"]
        self.assertEqual(parent, "/cell-line-construction")
        for key, path in (("order", "orders"), ("inventory", "inventory"), ("query", "query")):
            page = permissions[f"cell_line.page.{key}"]
            self.assertEqual(page["route_path"], f"{parent}/{path}")
            menu = FEATURE_INDEX[f"menu.cell_line.{key}"]["config"]
            self.assertEqual(menu["parent_code"], "menu.cell_line")
            self.assertEqual(menu["path"], page["route_path"])
        self.assertEqual(permissions["cell_line.order.create"]["parent_code"], "cell_line.page.order")

    def test_order_permissions_are_independent(self):
        for codes in ([], ["cell_line.page.inventory"], ["cell_line.page.query"], ["cell_line.order.create"]):
            with self.subTest(codes=codes):
                self.permissions[:] = codes
                self.assertEqual(self.client.get("/orders").status_code, 403)
                self.assertEqual(self.client.post("/orders/list", json={}).status_code, 403)
                self.assertEqual(self.client.post("/orders/column_values", json={"field": "category"}).status_code, 403)
                self.assertEqual(self.client.post("/orders", json=self.required).status_code, 403)
        self.permissions[:] = ["cell_line.page.order"]
        self.assertEqual(self.client.get("/orders").status_code, 200)
        self.assertEqual(self.client.post("/orders/list", json={}).status_code, 200)
        self.assertEqual(self.client.post("/orders/column_values", json={"field": "category"}).status_code, 200)
        self.assertEqual(self.client.post("/orders", json=self.required).status_code, 403)
        self.assertEqual(self.client.get("/orders").json()["data"]["total"], 0)

    def test_all_columns_round_trip_and_other_users_can_read(self):
        fields = {
            **self.required, "target": "示例", "registration_date": "2026-12-15",
            "ordered_by": "代填姓名", "category": "A", "cell_name": "记录一",
            "quantity": "2 份", "plasmid_name": "记录二", "plasmid_status": "待确认",
            "system_1": "甲", "system_2": "乙", "system_3": "丙",
            "infection_date": "2026-12-17", "remarks": "第一行\n第二行",
        }
        response = self.client.post("/orders", json={**fields, "created_by": 99, "id": 42})
        self.assertEqual(response.status_code, 200)
        row = self.db.scalars(select(CellLineOrder)).one()
        self.assertEqual(row.created_by, 8)
        self.assertNotEqual(row.id, 42)
        self.user = SysUser(id=9, username="reader")
        page = self.client.get("/orders").json()["data"]
        self.assertEqual(page["items"], [{"id": row.id, **fields}])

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
            self.client.post("/orders", json={**self.required, "project_no": code, "infection_date": day})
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
            "target", "registration_date", "project_no", "ordered_by", "category", "required_date",
            "cell_name", "quantity", "plasmid_name", "test_requirements", "plasmid_status",
            "system_1", "system_2", "system_3", "infection_date",
        ):
            self.assertEqual(self.client.get("/orders", params={"sort_field": field}).status_code, 200, field)
        for field, direction in (("remarks", "asc"), ("created_by", "desc"), ("unknown", "asc"), ("target", "bad")):
            response = self.client.get("/orders", params={"sort_field": field, "sort_dir": direction})
            self.assertEqual(response.status_code, 422)

    def test_invalid_inputs_do_not_create_records(self):
        for invalid in (
            {"project_no": " "}, {"required_date": None}, {"test_requirements": "\t"},
            {"required_date": "2026-02-30"}, {"infection_date": "bad"},
            {"remarks": "x" * 2001}, {"category": []},
        ):
            with self.subTest(invalid=list(invalid)):
                response = self.client.post("/orders", json={**self.required, **invalid})
                self.assertEqual(response.status_code, 422)
                self.assertEqual(response.json()["code"], 1)
        self.assertEqual(self.client.get("/orders").json()["data"]["total"], 0)

    def test_query_filters_and_column_values(self):
        self.client.post("/orders", json={
            **self.required,
            "project_no": "P-101",
            "target": "VISTA",
            "ordered_by": "张三",
            "category": "稳转",
            "test_requirements": "流式高表达",
        })
        self.client.post("/orders", json={
            **self.required,
            "project_no": "P-202",
            "target": "PD1",
            "ordered_by": "李四",
            "category": "瞬转",
            "remarks": "特殊批次",
        })
        by_kw = self.client.post("/orders/list", json={"keyword": "特殊批次"}).json()["data"]
        self.assertEqual([item["project_no"] for item in by_kw["items"]], ["P-202"])

        by_header = self.client.post("/orders/list", json={
            "field_filters": [{"field": "category", "values": ["稳转"]}],
            "page": 5,
            "limit": 20,
        }).json()["data"]
        self.assertEqual(by_header["page"], 1)
        self.assertEqual([item["project_no"] for item in by_header["items"]], ["P-101"])

        vals = self.client.post("/orders/column_values", json={
            "field": "category",
            "field_filters": [{"field": "category", "values": ["稳转"]}],
        }).json()["data"]
        self.assertEqual(
            [(item["value"], item["count"]) for item in vals["items"]],
            [("瞬转", 1), ("稳转", 1)],
        )
