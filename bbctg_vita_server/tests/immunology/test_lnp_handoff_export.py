"""只模拟中转列表与导出结果，不访问数据源或生成文件。"""

from unittest import TestCase
from unittest.mock import patch

from modules.immunology.serum import lnp_handoff_routes as routes
from modules.molecular_cell.lnp import handoff


class HandoffExportTests(TestCase):
    def test_selection_must_match_current_week_one_to_one(self):
        for available, requested in [
            (["A", "B"], ["A", "missing"]),
            (["A", "B"], ["B", "B"]),
            (["A", "A"], ["A"]),
            (["A"], ["missing"]),
        ]:
            with self.subTest(available=available, requested=requested):
                listed = {"items": [{"source_key": key} for key in available]}
                with patch.object(handoff, "list_handoff", return_value=listed), patch("utils.excel.build_list_workbook") as build:
                    with self.assertRaisesRegex(ValueError, "重新勾选"):
                        routes.export_rows(routes.ExportRequest(source_keys=requested), db=None)
                    build.assert_not_called()

    def test_export_selected_subset_in_screen_order(self):
        listed = {"items": [{"source_key": key, "project_code": key} for key in "ABC"]}
        data = routes.ExportRequest(week_start="2026-12-14", source_keys=["C", "A"])
        with (
            patch.object(handoff, "list_handoff", return_value=listed) as fetch,
            patch("utils.excel.build_list_workbook", return_value=(None, "mock.xlsx")) as build,
            patch.object(routes, "xlsx_response"),
        ):
            routes.export_rows(data, db=None)
        fetch.assert_called_once_with(None, "2026-12-14")
        sheet = build.call_args.kwargs
        index = sheet["headers"].index("项目号")
        self.assertEqual([row[index] for row in sheet["rows"]], ["C", "A"])

    def test_export_skips_deleted_rows(self):
        listed = {"items": [
            {"source_key": "A", "project_code": "A"},
            {"source_key": "B", "project_code": "B", "deleted": True},
            {"source_key": "C", "project_code": "C"},
        ]}
        data = routes.ExportRequest(week_start="2026-12-14", source_keys=["C", "B", "A"])
        with (
            patch.object(handoff, "list_handoff", return_value=listed),
            patch("utils.excel.build_list_workbook", return_value=(None, "mock.xlsx")) as build,
            patch.object(routes, "xlsx_response"),
        ):
            routes.export_rows(data, db=None)
        sheet = build.call_args.kwargs
        index = sheet["headers"].index("项目号")
        self.assertEqual([row[index] for row in sheet["rows"]], ["C", "A"])
