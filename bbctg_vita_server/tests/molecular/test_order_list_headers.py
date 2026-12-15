"""只检查三页生成的查询和路由依赖，不连接数据库。"""

import unittest
from unittest.mock import MagicMock

from fastapi import HTTPException
from sqlalchemy.dialects.mysql import dialect

from modules.auth.permissions import UserContext
from modules.molecular_cell.group_a import routes as group_a
from modules.molecular_cell.group_b import routes as group_b
from modules.molecular_cell.reference_drug import routes as reference


PAGES = (
    (group_a, "group_a_order_id", "pm"),
    (group_b, "group_b_order_id", "ordered_by"),
    (reference, "ref_no", "ordered_by"),
)


def sql(stmt):
    return str(stmt.compile(dialect=dialect(), compile_kwargs={"literal_binds": True}))


def session():
    db = MagicMock()
    db.scalar.return_value = 50
    db.scalars.return_value.all.return_value = []
    db.execute.return_value.all.return_value = []
    return db


class OrderListHeaderTests(unittest.TestCase):
    def test_column_values_require_only_corresponding_page_permission(self):
        for page, _, _ in PAGES:
            route = next(r for r in page.router.routes if r.path == "/column_values")
            self.assertEqual(route.methods, {"POST"})
            guard, = route.dependencies
            user = UserContext(1, "reader", "reader", [], [])
            with self.assertRaises(HTTPException) as denied:
                guard.dependency(user)
            self.assertEqual(denied.exception.status_code, 403)
            user.permissions.append(page.PAGE_PERMISSION)
            guard.dependency(user)

    def test_filters_apply_before_count_and_paging_and_candidates_skip_self(self):
        for page, number, owner in PAGES:
            db = session()
            payload = {
                "page": 2, "limit": 10, "keyword": "SEARCH",
                "sort_field": number, "sort_dir": "asc",
                "field_filters": [
                    {"field": owner, "values": ["OWNER"]},
                    {"field": number, "exclude": ["OMITTED"]},
                    {"field": "target_name", "condition": {"op": "contains", "value": "LABEL"}},
                ],
            }
            page.service.get_list(db, payload)
            rows = sql(db.scalars.call_args.args[0])
            count = sql(db.scalar.call_args.args[0])
            for stmt in (rows, count):
                self.assertIn("SEARCH", stmt)
                self.assertIn("OWNER", stmt)
                self.assertIn("OMITTED", stmt)
                self.assertIn("LABEL", stmt)
            if page is group_a:
                self.assertIn(".source_order_no LIKE", rows)
            self.assertIn(f".{number} ASC", rows)
            self.assertIn(".id DESC", rows)
            self.assertIn("LIMIT 10, 10", rows)
            self.assertNotIn("LIMIT", count)
            page.service.get_column_values(db, {**payload, "field": owner})
            choices = sql(db.execute.call_args.args[0])
            self.assertIn("SEARCH", choices)
            self.assertIn("OMITTED", choices)
            self.assertIn("LABEL", choices)
            self.assertNotIn("OWNER", choices)
            self.assertNotIn("LIMIT 10, 10", choices)
            page.service.get_column_values(db, {**payload, "field": "target_name"})
            choices = sql(db.execute.call_args.args[0])
            self.assertNotIn("LABEL", choices)
            self.assertIn("OWNER", choices)

    def test_group_stats_keep_other_columns_but_ignore_status(self):
        for page, status in ((group_a, "待交接"), (group_b, "已完成")):
            db = session()
            filters = [{"field": "project_code", "values": ["P01"]}]
            if page is group_b:
                filters.append({"field": "status", "values": ["已完成"]})
            payload = {"status": status, "field_filters": filters}
            page.service.get_list(db, payload)
            stats = sql(db.execute.call_args.args[0])
            self.assertIn("P01", stats)
            self.assertNotIn("结题", stats)
            self.assertNotIn("已完成", stats)
            self.assertIn("结题", sql(db.scalars.call_args.args[0]))
        group_b.service.get_column_values(db, {**payload, "field": "status"})
        choices = sql(db.execute.call_args.args[0])
        self.assertIn("P01", choices)
        self.assertNotIn("已完成", choices)
        group_b.service.get_list(db, {"field_filters": filters})
        exact = sql(db.scalars.call_args.args[0])
        self.assertIn("已完成", exact)
        self.assertNotIn("结题", exact)

    def test_reference_days_filter_but_full_timestamp_sorts_even_on_selected_export(self):
        db = session()
        payload = {
            "field_filters": [{"field": "ordered_at", "condition": {"op": "lte", "value": "2026-12-14"}}],
            "sort_field": "ordered_at", "sort_dir": "asc",
        }
        reference.service.get_list(db, payload)
        rows = sql(db.scalars.call_args.args[0])
        self.assertIn("date(molecular_reference_drug.ordered_at) <= '2026-12-14'", rows)
        self.assertIn(".ordered_at ASC", rows)
        with self.assertRaisesRegex(ValueError, "没有可下载"):
            reference.service.export_workbook(db, {**payload, "ids": [3, 7]})
        export = sql(db.scalars.call_args.args[0])
        self.assertIn(".id IN (3, 7)", export)
        self.assertIn(".ordered_at ASC", export)

    def test_unknown_or_computed_fields_are_not_queryable(self):
        for page, field in ((group_a, "status"), (group_a, "verification_order_no"),
                            (group_b, "id"), (reference, "heavy_chain_seq")):
            with self.assertRaisesRegex(ValueError, "不支持"):
                page.service.get_column_values(session(), {"field": field})
            with self.assertRaisesRegex(ValueError, "不支持"):
                page.service.get_list(session(), {"field_filters": [{"field": field, "values": ["X"]}]})
