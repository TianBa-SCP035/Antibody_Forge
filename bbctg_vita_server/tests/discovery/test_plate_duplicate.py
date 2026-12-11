"""新登板号重复：只对靶点名和板号。撞上就拒绝，不把重复板号存下去。"""

import unittest

from sqlalchemy import func, select

from core.errors import BusinessError
from models.discovery import DiscoveryLegacyWorkbench, DiscoveryWorkbench
from modules.discovery import plate_duplicate
from modules.discovery.legacy_workbench import service as legacy_service
from modules.discovery.workbench import service as workbench_service
from support import DbTestCase


class PlateIdentityTests(unittest.TestCase):
    def test_letter_segment_and_date_do_not_split_plates(self):
        left = plate_duplicate.plate_identity_keys("20210210-CD122-1,2,3")
        right = plate_duplicate.plate_identity_keys("20200101-CD122-BC-1")
        self.assertEqual(left, [("CD122", "1"), ("CD122", "2"), ("CD122", "3")])
        self.assertEqual(right, [("CD122", "1")])
        self.assertEqual(
            plate_duplicate.plate_identity_keys("19990101-cd122-d-1，2.3"),
            [("CD122", "1"), ("CD122", "2"), ("CD122", "3")],
        )
        self.assertEqual(plate_duplicate.plate_identity_keys("20210210-CD122-BS-B4"), [("CD122", "B4")])

    def test_target_names_stay_distinct_and_lettered_plates_stay_whole(self):
        self.assertEqual(plate_duplicate.plate_identity_keys("20200101-Xen-PL1"), [])
        self.assertEqual(plate_duplicate.plate_identity_keys("20200101-Xen-PL2-1"), [("XEN-PL2", "1")])
        self.assertEqual(plate_duplicate.plate_identity_keys("20200101-Xen-PL1-1"), [("XEN-PL1", "1")])
        self.assertEqual(plate_duplicate.plate_identity_keys("20200101-KIR2DL1-1"), [("KIR2DL1", "1")])
        self.assertEqual(plate_duplicate.plate_identity_keys("20200101-KIR2DL1&2-1"), [("KIR2DL1&2", "1")])
        self.assertEqual(
            plate_duplicate.plate_identity_keys("20231208-CD3-B4,B3"),
            [("CD3", "B4"), ("CD3", "B3")],
        )
        self.assertNotIn(("CD3", "4"), plate_duplicate.plate_identity_keys("20231208-CD3-B4"))

    def test_blank_slash_and_placeholder_are_ignored(self):
        for value in ("", "  ", "/", " / ", "板号从1开始", None):
            self.assertEqual(plate_duplicate.plate_identity_keys(value), [])
        self.assertEqual(
            plate_duplicate.plate_identity_keys("板号从1开始\n20210210-CD122-1\n/"),
            [("CD122", "1")],
        )


class PlateDuplicateSaveTests(DbTestCase):
    tables = (DiscoveryWorkbench, DiscoveryLegacyWorkbench)

    def _count(self, model) -> int:
        return int(self.db.scalar(select(func.count()).select_from(model)) or 0)

    def test_workbench_save_rejects_duplicate_and_keeps_previous(self):
        self.db.add_all([
            DiscoveryLegacyWorkbench(
                source_row_no=2,
                target_name="CD122",
                corrected_plate_no="20210210-CD122-1,2,3",
            ),
            DiscoveryLegacyWorkbench(
                source_row_no=3,
                target_name="CD3",
                corrected_plate_no="20231208-CD3-B4",
            ),
            DiscoveryWorkbench(
                discovery_id="D-EXISTING",
                project_code="已有",
                plate_nos="20210210-CD122-1",
                status="规划中",
                priority="正常",
            ),
        ])
        self.db.commit()

        with self.assertRaises(BusinessError) as caught:
            workbench_service.save(self.db, {
                "project_code": "P1",
                "plate_nos": "20200101-CD122-BC-1\n20240101-CD3-BC-B4",
            })
        self.assertEqual(caught.exception.error_code, "plate_duplicate")
        self.assertEqual(
            str(caught.exception),
            "靶点 CD122 的板号 1 已在发现旧工作台校正板号、发现工作台板号里，请重新录入正确板号"
            "；靶点 CD3 的板号 B4 已在发现旧工作台校正板号里，请重新录入正确板号",
        )
        self.db.rollback()
        self.assertEqual(self._count(DiscoveryWorkbench), 1)

        saved = workbench_service.save(self.db, {
            "project_code": "P1",
            "plate_nos": "20200101-CD122-9",
        })
        self.assertNotIn("plate_warning", saved)
        self.assertEqual(saved["plate_nos"], "20200101-CD122-9")

        untouched = workbench_service.save(self.db, {"id": saved["id"], "remark": "只改备注"})
        self.assertEqual(untouched["plate_nos"], "20200101-CD122-9")
        self.assertEqual(untouched["remark"], "只改备注")

    def test_same_row_does_not_collide_with_itself(self):
        saved = workbench_service.save(self.db, {
            "project_code": "P1",
            "plate_nos": "20210210-CD122-1,2,3",
        })
        updated = workbench_service.save(self.db, {
            "id": saved["id"],
            "plate_nos": "20200101-CD122-BC-1",
        })
        self.assertEqual(updated["plate_nos"], "20200101-CD122-BC-1")

    def test_legacy_save_rejects_duplicate_and_leaves_the_cell(self):
        workbench_service.save(self.db, {
            "project_code": "P1",
            "plate_nos": "20210210-CD122-1,2,3",
        })
        row = DiscoveryLegacyWorkbench(source_row_no=8, target_name="CD122", plate_no="原文", pm="原来")
        self.db.add(row)
        self.db.commit()
        with self.assertRaises(BusinessError) as caught:
            legacy_service.save(self.db, {
                "id": row.id,
                "corrected_plate_no": "20200101-CD122-D-1",
            })
        self.assertEqual(
            str(caught.exception),
            "靶点 CD122 的板号 1 已在发现工作台板号里，请重新录入正确板号",
        )
        self.db.rollback()
        stored = self.db.get(DiscoveryLegacyWorkbench, row.id)
        self.assertIsNone(stored.corrected_plate_no)
        self.assertEqual(stored.plate_no, "原文")
        self.assertEqual(stored.pm, "原来")

        saved = legacy_service.save(self.db, {"id": row.id, "corrected_plate_no": "20200101-CD122-9"})
        self.assertEqual(saved["corrected_plate_no"], "20200101-CD122-9")
        quiet = legacy_service.save(self.db, {"id": row.id, "pm": "苏正凤"})
        self.assertEqual(quiet["pm"], "苏正凤")
        self.assertEqual(quiet["corrected_plate_no"], "20200101-CD122-9")

    def test_batch_rejects_the_whole_request_and_lettered_plates_stay_apart(self):
        existing = workbench_service.save(self.db, {
            "project_code": "P1",
            "plate_nos": "20210210-CD122-1",
        })
        with self.assertRaises(BusinessError) as caught:
            workbench_service.save_batch(self.db, {"items": [
                {"project_code": "P2", "plate_nos": "20240101-CD122-BS-1"},
                {"project_code": "P3", "plate_nos": "20240101-CD3-4"},
            ]})
        self.assertIn("靶点 CD122 的板号 1 已在发现工作台板号里，请重新录入正确板号", str(caught.exception))
        self.db.rollback()
        self.assertEqual(self._count(DiscoveryWorkbench), 1)
        self.assertEqual(self.db.get(DiscoveryWorkbench, existing["id"]).plate_nos, "20210210-CD122-1")

        created = workbench_service.save_batch(self.db, {"items": [
            {"project_code": "P3", "plate_nos": "20240101-CD3-4"},
        ]})
        self.assertEqual(created["items"][0]["plate_nos"], "20240101-CD3-4")
        self.assertNotIn("plate_warning", created["items"][0])

        left = workbench_service.save(self.db, {"project_code": "L", "plate_nos": "20210210-CD19-1"})
        right = workbench_service.save(self.db, {"project_code": "R", "plate_nos": "20210210-CD19-2"})
        swapped = workbench_service.save_batch(self.db, {"items": [
            {"id": left["id"], "plate_nos": "20210210-CD19-2"},
            {"id": right["id"], "plate_nos": "20210210-CD19-1"},
        ]})
        by_id = {item["id"]: item["plate_nos"] for item in swapped["items"]}
        self.assertEqual(by_id[left["id"]], "20210210-CD19-2")
        self.assertEqual(by_id[right["id"]], "20210210-CD19-1")

        with self.assertRaises(BusinessError):
            workbench_service.save_batch(self.db, {"items": [
                {"project_code": "A", "plate_nos": "20210210-CD20-1"},
                {"project_code": "B", "plate_nos": "20210210-CD20-BC-1"},
            ]})
        self.db.rollback()
        self.assertIsNone(self.db.scalar(
            select(DiscoveryWorkbench.id).where(DiscoveryWorkbench.project_code == "A")
        ))

        first = DiscoveryLegacyWorkbench(source_row_no=11, corrected_plate_no="20231208-CD3-B4", pm="原来")
        second = DiscoveryLegacyWorkbench(source_row_no=12, corrected_plate_no=None, pm="第二")
        self.db.add_all([first, second])
        self.db.commit()
        with self.assertRaises(BusinessError) as legacy_caught:
            legacy_service.save_batch(self.db, [
                {"id": second.id, "corrected_plate_no": "20251121-CD3-B4"},
                {"id": first.id, "pm": "不改板号"},
            ])
        self.assertEqual(
            str(legacy_caught.exception),
            "靶点 CD3 的板号 B4 已在发现旧工作台校正板号里，请重新录入正确板号",
        )
        self.db.rollback()
        self.assertIsNone(self.db.get(DiscoveryLegacyWorkbench, second.id).corrected_plate_no)
        self.assertEqual(self.db.get(DiscoveryLegacyWorkbench, first.id).pm, "原来")

        kept = legacy_service.save_batch(self.db, [
            {"id": second.id, "corrected_plate_no": "20251121-CD3-B3"},
            {"id": first.id, "pm": "不改板号"},
        ])
        kept_by_id = {item["id"]: item for item in kept["items"]}
        self.assertEqual(kept_by_id[second.id]["corrected_plate_no"], "20251121-CD3-B3")
        self.assertEqual(kept_by_id[first.id]["pm"], "不改板号")
        self.assertNotIn("plate_warning", kept_by_id[second.id])
