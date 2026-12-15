"""只编译主列表和表头候选的查询，不连接数据库。"""

import unittest
from unittest.mock import MagicMock, patch

from sqlalchemy.dialects.mysql import dialect

from modules.molecular_cell.lnp import library_routes, order_routes
from modules.molecular_cell.order_list_headers import ColumnValuesRequest


def sql(stmt):
    return str(stmt.compile(dialect=dialect(), compile_kwargs={"literal_binds": True}))


class LnpListHeaderTests(unittest.TestCase):
    def setUp(self):
        self.db = MagicMock()
        self.db.scalar.return_value = 50
        self.db.scalars.return_value.all.return_value = []
        self.db.execute.return_value.all.return_value = []
        for name in ("_sync_prep_statuses", "_sync_follow_statuses", "_attach_step_face"):
            self.enterContext(patch.object(order_routes.service, name))
        self.enterContext(patch("modules.molecular_cell.lnp.weekly_service.attach_order_type_mismatch"))
        self.enterContext(patch.object(library_routes.service, "_alert_ids", return_value=[12, 15]))

    def test_filters_precede_count_and_paging_and_candidates_keep_only_other_filters(self):
        for page, key, other in (
            (order_routes, "lnp_order_id", "owner_name"),
            (library_routes, "library_no", "batch_no"),
        ):
            with self.subTest(key=key):
                data = {
                    "page": 2, "limit": 10, "keyword": "SEARCH",
                    "sort_field": key, "sort_dir": "asc",
                    "field_filters": [
                        {"field": key, "exclude": ["OMITTED"]},
                        {"field": other, "values": ["OTHER"]},
                        {"field": "project_code", "condition": {"op": "starts", "value": "P01"}},
                        {"field": "target_name", "condition": {"op": "contains", "value": "LABEL"}},
                    ],
                }
                page.service.get_list(self.db, data)
                rows = sql(self.db.scalars.call_args.args[0])
                count = sql(self.db.scalar.call_args.args[0])
                for stmt in (rows, count):
                    for term in ("SEARCH", "OMITTED", "OTHER", "P01", "LABEL"):
                        self.assertIn(term, stmt)
                self.assertIn(f".{key} ASC", rows)
                self.assertIn(".id DESC", rows)
                self.assertIn("LIMIT 10, 10", rows)
                self.assertNotIn("LIMIT", count)

                route = next(r for r in page.router.routes if r.path == "/column_values")
                self.assertEqual(route.methods, {"POST"})
                request = ColumnValuesRequest(**data, field=key, value_keyword="NEEDLE")
                route.endpoint(request, self.db)
                choices = sql(self.db.execute.call_args.args[0])
                for term in ("SEARCH", "OTHER", "P01", "LABEL", "NEEDLE"):
                    self.assertIn(term, choices)
                self.assertNotIn("OMITTED", choices)
                self.assertNotIn("LIMIT 10, 10", choices)
                route.endpoint(ColumnValuesRequest(**data, field="target_name"), self.db)
                choices = sql(self.db.execute.call_args.args[0])
                self.assertNotIn("LABEL", choices)
                self.assertIn("P01", choices)

    def test_order_date_range_and_status_counts(self):
        for key in ("build_started_on", "build_finished_on", "linear_started_on", "linear_finished_on"):
            order_routes.service.get_list(self.db, {
                "sort_field": key, "sort_dir": "desc",
                "field_filters": [
                    {"field": key, "condition": {"op": "between", "value": "2026-01-01", "value2": "2026-01-31"}},
                    {"field": "status", "values": ["未开始"]},
                ],
            })
            rows = sql(self.db.scalars.call_args.args[0])
            stats = sql(self.db.execute.call_args.args[0])
            for stmt in (rows, stats):
                self.assertIn(f".{key} >= '2026-01-01'", stmt)
                self.assertIn(f".{key} <= '2026-01-31'", stmt)
            self.assertIn(f".{key} DESC", rows)
            self.assertIn("未开始", rows)
            self.assertNotIn("未开始", stats)

    def test_stock_alert_scope_includes_blank_candidates(self):
        result = library_routes.service.get_column_values(self.db, {"field": "library_no", "alert": "1"})
        self.assertEqual(result["items"], [{"value": "", "count": 50}])
        for call in (self.db.execute, self.db.scalar):
            self.assertIn(".id IN (12, 15)", sql(call.call_args.args[0]))

    def test_unsupported_fields_rejected(self):
        for page in (order_routes, library_routes):
            with self.assertRaisesRegex(ValueError, "不支持"):
                page.service.get_column_values(self.db, {"field": "id"})
            with self.assertRaisesRegex(ValueError, "不支持"):
                page.service.get_list(self.db, {"field_filters": [{"field": "id", "values": ["1"]}]})
