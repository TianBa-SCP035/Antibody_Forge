"""发现旧工作台：表头或行数不对不灌，灌入后不写发现工作台。"""

from datetime import datetime
from pathlib import Path
import tempfile
import unittest

from openpyxl import Workbook
from sqlalchemy import func, select

from core.errors import ConflictError, NotFoundError
from models.discovery import DiscoveryLegacyWorkbench, DiscoveryWorkbench
from models.system import SysOperationLog
from modules.auth.permissions import PERMISSIONS
from modules.discovery.legacy_workbench import routes, service
from modules.discovery.permissions import ACCESS
from support import DbTestCase


def _write_book(directory: str, rows: list[list], headers: list[str] | None = None, sheet: str = service.SHEET_NAME) -> Path:
    workbook = Workbook()
    worksheet = workbook.active
    worksheet.title = sheet
    worksheet.append(headers or list(service.HEADER_LABELS))
    for values in rows:
        worksheet.append(values)
    if rows:
        worksheet.cell(2, 4).number_format = "mm-dd-yy"
    path = Path(directory) / "beacon.xlsx"
    workbook.save(path)
    workbook.close()
    return path


def _row(index: int, target: str = "CCR4") -> list:
    values = [None] * len(service.HEADER_LABELS)
    values[0] = "三级项目"
    values[1] = target
    values[3] = datetime(2021, 1, 4)
    values[4] = "RenMab KO"
    values[6] = "宋盼"
    values[7] = index
    return values


class LegacyWorkbenchTests(DbTestCase):
    tables = (
        DiscoveryLegacyWorkbench,
        DiscoveryWorkbench,
        SysOperationLog,
    )

    def test_permissions_registered(self):
        self.assertIn("discovery.page.legacy_workbench", PERMISSIONS)
        edit = PERMISSIONS["discovery.legacy_workbench.edit"]
        self.assertEqual(edit.type, "action")
        self.assertTrue(edit.auditable)
        self.assertEqual(edit.parent_code, "discovery.page.legacy_workbench")
        self.assertNotIn("grade", service.WRITABLE)
        self.assertNotIn("source_row_no", service.WRITABLE)
        self.assertIn("corrected_plate_no", service.WRITABLE)
        self.assertIn("project_code", service.WRITABLE)
        self.assertIn("menu.discovery.legacy_workbench", {flag["code"] for flag in ACCESS.features})

    def test_wrong_header_does_not_insert(self):
        headers = list(service.HEADER_LABELS)
        headers[1] = "靶点名称"
        with tempfile.TemporaryDirectory() as directory:
            path = _write_book(directory, [_row(1)], headers=headers)
            with self.assertRaisesRegex(ValueError, "表头"):
                service.import_sheet(self.db, path)
        self.assertEqual(self._count(DiscoveryLegacyWorkbench), 0)
        self.assertEqual(self._count(DiscoveryWorkbench), 0)

    def test_wrong_row_count_does_not_insert(self):
        with tempfile.TemporaryDirectory() as directory:
            path = _write_book(directory, [_row(index) for index in range(3)])
            with self.assertRaisesRegex(ValueError, "不是"):
                service.import_sheet(self.db, path)
        self.assertEqual(self._count(DiscoveryLegacyWorkbench), 0)

    def test_import_expected_rows_and_skip_workbench(self):
        rows = [_row(index, "CCR4" if index == 1 else f"T{index}") for index in range(1, service.EXPECTED_DATA_ROWS + 1)]
        with tempfile.TemporaryDirectory() as directory:
            path = _write_book(directory, rows)
            inserted = service.import_sheet(self.db, path)
            with self.assertRaisesRegex(ValueError, "已有数据"):
                service.import_sheet(self.db, path)
        self.assertEqual(inserted, service.EXPECTED_DATA_ROWS)
        self.assertEqual(self._count(DiscoveryLegacyWorkbench), service.EXPECTED_DATA_ROWS)
        self.assertEqual(self._count(DiscoveryWorkbench), 0)
        first = self.db.scalar(select(DiscoveryLegacyWorkbench).where(DiscoveryLegacyWorkbench.source_row_no == 2))
        self.assertEqual(first.target_name, "CCR4")
        self.assertEqual(first.run_on, "01-04-21")
        self.assertEqual(first.mouse_count, "1")
        log = self.db.scalar(select(SysOperationLog))
        self.assertEqual(log.source, "system")
        self.assertEqual(log.operator_name, "九头虫（机器人）")
        self.assertEqual(log.affected_count, service.EXPECTED_DATA_ROWS)

    def test_filters(self):
        self.db.add(DiscoveryLegacyWorkbench(
            source_row_no=2,
            target_name="CCR4",
            run_on="01-04-21",
            mouse_type="RenMab KO",
            pm="宋盼",
        ))
        self.db.add(DiscoveryLegacyWorkbench(
            source_row_no=3,
            target_name="TIGIT",
            run_on="01-05-21",
            mouse_type="Renlite A",
            pm="陈云云",
        ))
        self.db.commit()
        matched = service.get_list(self.db, {"target_name": "CCR", "run_on": "01-04", "mouse_type": "RenMab", "pm": "宋"})
        self.assertEqual(matched["total"], 1)
        self.assertEqual(matched["items"][0]["target_name"], "CCR4")
        self.assertIsNone(matched["items"][0]["corrected_plate_no"])
        self.assertIn("grade", matched["items"][0])
        self.assertIsNone(matched["items"][0]["project_code"])
        self.assertEqual(service.get_list(self.db, {"target_name": "没有"})["total"], 0)

    def test_header_query_keeps_other_fields_and_ignores_page_for_values(self):
        for num, (project, owner, pm) in enumerate([
            ("P2", "甲", "张三"), ("P1", "甲", "张四"), ("P3", "乙", "张三"), ("P4", "甲", "李四"),
        ], 2):
            self.db.add(DiscoveryLegacyWorkbench(source_row_no=num, project_code=project, single_cell_owner=owner, pm=pm))
        self.db.commit()
        query = {
            "limit": 1, "pm": "张", "sort_field": "project_code", "sort_dir": "asc",
            "field_filters": [{"field": "single_cell_owner", "values": ["甲"]}],
        }
        result = service.get_list(self.db, query)
        self.assertEqual(result["total"], 2)
        self.assertEqual(result["items"][0]["project_code"], "P1")
        request = routes.ColumnValuesRequest(**query, field="single_cell_owner")
        values = service.get_column_values(self.db, request.model_dump())
        self.assertEqual({item["value"]: item["count"] for item in values["items"]}, {"甲": 2, "乙": 1})
        for field in ("grade", "source_row_no", "id"):
            with self.assertRaisesRegex(ValueError, "不支持"):
                service.get_column_values(self.db, {"field": field})

    def test_header_dates_group_sort_and_filter_by_display_without_changing_storage(self):
        for num, value in enumerate(["09-07-22", "2022/9/7", "2021-12-15", "？", None], 2):
            self.db.add(DiscoveryLegacyWorkbench(source_row_no=num, run_on=value))
        self.db.commit()
        query = {"field_filters": [{"field": "run_on", "condition": {"op": "gte", "value": "2022-09-01"}}]}
        self.assertEqual(service.get_list(self.db, query)["total"], 2)
        values = service.get_column_values(self.db, {**query, "field": "run_on"})
        self.assertEqual({i["value"]: i["count"] for i in values["items"]}, {
            "2022-09-07": 2, "2021-12-15": 1, "？": 1, "": 1,
        })
        rows = service.get_list(self.db, {
            "field_filters": [{"field": "run_on", "exclude": ["？"]}], "sort_field": "run_on", "sort_dir": "asc",
        })
        self.assertEqual([row["run_on"] for row in rows["items"]], ["2021-12-15", "2022-09-07", "2022-09-07", None])
        self.assertEqual(self.db.scalar(select(DiscoveryLegacyWorkbench.run_on).where(DiscoveryLegacyWorkbench.source_row_no == 2)), "09-07-22")

    def test_header_date_range_with_non_date_selections(self):
        for num, raw in enumerate(["？", None, "09-07-22", "2022/9/8", "2023-01-01"], 2):
            self.db.add(DiscoveryLegacyWorkbench(source_row_no=num, run_on=raw, project_code=f"P{num}"))
        self.db.flush()

        def days(**terms):
            query = {"field_filters": [{"field": "run_on", **terms}]}
            return [item["run_on"] for item in service.get_list(self.db, query)["items"]]

        interval = {"op": "between", "value": "2022-09-07", "value2": "2022-09-08"}
        self.assertEqual(days(exclude=["？"], condition=interval), ["2022-09-07", "2022-09-08"])
        self.assertEqual(days(values=["？", "2022-09-08"], condition=interval), ["2022-09-08"])
        self.assertEqual(days(values=["？"], condition={"op": "gte", "value": "2022-01-01"}), [])
        self.assertEqual(days(values=["？"]), ["？"])
        self.assertEqual(days(condition={"op": "blank"}), [None])
        self.assertEqual(days(values=["？"], condition={"op": "between"}), ["？"])
        with self.assertRaisesRegex(ValueError, "YYYY-MM-DD"):
            days(exclude=["？"], condition={**interval, "value2": "2022-02-30"})
        values = service.get_column_values(self.db, {
            "field": "project_code",
            "field_filters": [{"field": "run_on", "exclude": ["？", "2022-09-07"], "condition": interval}],
        })
        self.assertEqual(values["items"], [{"value": "P5", "count": 1}])

    def test_save_updates_only_the_submitted_cell(self):
        row = self._seed()
        saved = service.save(self.db, {"id": row.id, "corrected_plate_no": "  C1  "})
        self.assertEqual(saved["corrected_plate_no"], "C1")
        self.assertEqual(saved["target_name"], "CCR4")
        self.assertEqual(saved["grade"], "A")
        self.assertEqual(saved["plate_no"], "P1")
        self.assertEqual(saved["pm"], "宋盼")
        self.assertEqual(saved["source_row_no"], 2)
        self.assertEqual(saved["run_on"], "2021-01-04")
        self.assertEqual(self.db.get(DiscoveryLegacyWorkbench, row.id).run_on, "01-04-21")
        self.assertEqual(self._count(DiscoveryWorkbench), 0)

    def test_save_clear_does_not_blank_other_columns(self):
        row = self._seed()
        service.save(self.db, {"id": row.id, "corrected_plate_no": "C1"})
        saved = service.save(self.db, {"id": row.id, "corrected_plate_no": "  "})
        self.assertIsNone(saved["corrected_plate_no"])
        self.assertEqual(saved["target_name"], "CCR4")
        self.assertEqual(saved["plate_no"], "P1")
        self.assertEqual(saved["grade"], "A")

    def test_save_rejects_locked_fields_and_new_rows(self):
        row = self._seed()
        with self.assertRaisesRegex(ValueError, "级别"):
            service.save(self.db, {"id": row.id, "grade": "B", "pm": "新人"})
        with self.assertRaisesRegex(ValueError, "源行号"):
            service.save(self.db, {"id": row.id, "source_row_no": 9})
        with self.assertRaisesRegex(ValueError, "已有"):
            service.save(self.db, {"target_name": "新行"})
        with self.assertRaises(NotFoundError):
            service.save(self.db, {"id": 999, "pm": "没有"})
        self.db.rollback()
        fresh = self.db.get(DiscoveryLegacyWorkbench, row.id)
        self.assertEqual(fresh.grade, "A")
        self.assertEqual(fresh.pm, "宋盼")
        self.assertEqual(fresh.source_row_no, 2)
        self.assertEqual(self._count(DiscoveryLegacyWorkbench), 1)
        self.assertEqual(self._count(DiscoveryWorkbench), 0)

    def test_wrap_columns_keep_line_breaks_without_rewriting_other_cells(self):
        row = self._seed()
        service.save(self.db, {"id": row.id, "corrected_plate_no": "已有（旧板），B-1"})
        saved = service.save(self.db, {
            "id": row.id,
            "positive_cell_count": " 1E4\n2E4 ",
            "plate_no": "P-A\nP-B",
        })
        self.assertEqual(saved["positive_cell_count"], "1E4\n2E4")
        self.assertEqual(saved["plate_no"], "P-A\nP-B")
        self.assertEqual(saved["corrected_plate_no"], "已有（旧板），B-1")
        self.assertEqual(saved["target_name"], "CCR4")
        again = service.save(self.db, {"id": row.id, "corrected_plate_no": "C-1\nC-2"})
        self.assertEqual(again["corrected_plate_no"], "C-1\nC-2")
        self.assertEqual(again["plate_no"], "P-A\nP-B")
        self.assertEqual(again["positive_cell_count"], "1E4\n2E4")
        collapsed = service.save(self.db, {"id": row.id, "pm": "宋\n盼"})
        self.assertEqual(collapsed["pm"], "宋 盼")
        self.assertEqual(collapsed["corrected_plate_no"], "C-1\nC-2")
        self.assertEqual(collapsed["plate_no"], "P-A\nP-B")

    def test_wrap_column_overlong_does_not_write(self):
        row = self._seed()
        with self.assertRaisesRegex(ValueError, "板号"):
            service.save(self.db, {"id": row.id, "plate_no": "板\n" + "超" * 500})
        self.db.rollback()
        self.assertEqual(self.db.get(DiscoveryLegacyWorkbench, row.id).plate_no, "P1")
        self.assertIsNone(self.db.get(DiscoveryLegacyWorkbench, row.id).corrected_plate_no)

    def test_save_rejects_overlong_value_without_writing(self):
        row = self._seed()
        with self.assertRaisesRegex(ValueError, "项目等级"):
            service.save(self.db, {"id": row.id, "project_level": "超" * 65})
        self.db.rollback()
        self.assertEqual(self.db.get(DiscoveryLegacyWorkbench, row.id).project_level, "三级项目")

    def test_save_rejects_stale_cell(self):
        row = self._seed()
        with self.assertRaises(ConflictError):
            service.save(self.db, {"id": row.id, "pm": "新人", "_expected": {"pm": "旧人"}})
        self.db.rollback()
        self.assertEqual(self.db.get(DiscoveryLegacyWorkbench, row.id).pm, "宋盼")

    def test_batch_save_keeps_untouched_columns(self):
        first = self._seed()
        second = DiscoveryLegacyWorkbench(
            source_row_no=3,
            target_name="TIGIT",
            grade="B",
            pm="陈云云",
            plate_no="P2",
        )
        self.db.add(second)
        self.db.commit()
        saved = service.save_batch(self.db, [
            {"id": first.id, "pm": "甲"},
            {"id": second.id, "plate_no": " B2 "},
        ])
        by_id = {item["id"]: item for item in saved["items"]}
        self.assertEqual(by_id[first.id]["pm"], "甲")
        self.assertEqual(by_id[first.id]["target_name"], "CCR4")
        self.assertEqual(by_id[first.id]["plate_no"], "P1")
        self.assertEqual(by_id[second.id]["plate_no"], "B2")
        self.assertEqual(by_id[second.id]["pm"], "陈云云")
        self.assertEqual(by_id[second.id]["grade"], "B")
        self.assertEqual(self._count(DiscoveryWorkbench), 0)

    def test_run_on_displays_as_ymd_without_rewriting_rows(self):
        self.db.add(DiscoveryLegacyWorkbench(source_row_no=2, run_on="09-07-22", target_name="CCR4"))
        self.db.add(DiscoveryLegacyWorkbench(source_row_no=3, run_on="2022/09/07", target_name="已斜杠"))
        self.db.add(DiscoveryLegacyWorkbench(source_row_no=4, run_on="2022-09-08", target_name="已横线"))
        self.db.add(DiscoveryLegacyWorkbench(source_row_no=5, run_on="", target_name="空日期"))
        self.db.add(DiscoveryLegacyWorkbench(source_row_no=6, run_on="？", target_name="认不出"))
        self.db.commit()
        items = {item["target_name"]: item["run_on"] for item in service.get_list(self.db, {})["items"]}
        self.assertEqual(items["CCR4"], "2022-09-07")
        self.assertEqual(items["已斜杠"], "2022-09-07")
        self.assertEqual(items["已横线"], "2022-09-08")
        self.assertIsNone(items["空日期"])
        self.assertEqual(items["认不出"], "？")
        self.assertEqual(self.db.scalar(select(DiscoveryLegacyWorkbench.run_on).where(DiscoveryLegacyWorkbench.source_row_no == 2)), "09-07-22")

    def test_run_on_filter_matches_stored_month_day_year(self):
        self.db.add(DiscoveryLegacyWorkbench(source_row_no=2, run_on="09-07-22", target_name="CCR4"))
        self.db.add(DiscoveryLegacyWorkbench(source_row_no=3, run_on="2022-09-08", target_name="另一天"))
        self.db.commit()
        matched = service.get_list(self.db, {"run_on": "2022-09-07"})
        self.assertEqual(matched["total"], 1)
        self.assertEqual(matched["items"][0]["target_name"], "CCR4")
        self.assertEqual(matched["items"][0]["run_on"], "2022-09-07")
        also = service.get_list(self.db, {"run_on": "09-07-22"})
        self.assertEqual([item["target_name"] for item in also["items"]], ["CCR4"])
        self.assertEqual(service.get_list(self.db, {"run_on": "2022-09"})["total"], 2)
        self.assertEqual(service.get_list(self.db, {"run_on": "07-22"})["total"], 1)
        options = service.get_column_values(self.db, {"field": "target_name", "run_on": "2022-09"})
        self.assertEqual({item["value"] for item in options["items"]}, {"CCR4", "另一天"})

    def test_save_run_on_writes_ymd_text_only_on_that_cell(self):
        row = self._seed()
        saved = service.save(self.db, {"id": row.id, "run_on": "09-08-22", "_expected": {"run_on": "2021-01-04"}})
        self.assertEqual(saved["run_on"], "2022-09-08")
        fresh = self.db.get(DiscoveryLegacyWorkbench, row.id)
        self.assertEqual(fresh.run_on, "2022-09-08")
        self.assertEqual(fresh.target_name, "CCR4")
        self.assertEqual(fresh.plate_no, "P1")
        self.assertEqual(self._count(DiscoveryLegacyWorkbench), 1)

    def test_save_run_on_rejects_unparsed_text(self):
        row = self._seed()
        with self.assertRaisesRegex(ValueError, "上机日期"):
            service.save(self.db, {"id": row.id, "run_on": "下周二"})
        self.db.rollback()
        self.assertEqual(self.db.get(DiscoveryLegacyWorkbench, row.id).run_on, "01-04-21")

    def _seed(self) -> DiscoveryLegacyWorkbench:
        row = DiscoveryLegacyWorkbench(
            source_row_no=2,
            project_level="三级项目",
            target_name="CCR4",
            grade="A",
            run_on="01-04-21",
            plate_no="P1",
            pm="宋盼",
        )
        self.db.add(row)
        self.db.commit()
        return row

    def _count(self, model) -> int:
        return int(self.db.scalar(select(func.count()).select_from(model)) or 0)


if __name__ == "__main__":
    unittest.main()
