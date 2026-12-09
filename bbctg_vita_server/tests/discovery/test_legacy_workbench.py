"""发现旧工作台：表头或行数不对不灌，灌入后不写发现工作台。"""

from datetime import datetime
from pathlib import Path
import tempfile
import unittest

from openpyxl import Workbook
from sqlalchemy import func, select

from models.discovery import DiscoveryLegacyWorkbench, DiscoveryWorkbench
from models.system import SysOperationLog
from modules.auth.permissions import PERMISSIONS
from modules.discovery.legacy_workbench import service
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
        self.assertNotIn("discovery.legacy_workbench.edit", PERMISSIONS)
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
        self.assertEqual(service.get_list(self.db, {"target_name": "没有"})["total"], 0)

    def _count(self, model) -> int:
        return int(self.db.scalar(select(func.count()).select_from(model)) or 0)


if __name__ == "__main__":
    unittest.main()
