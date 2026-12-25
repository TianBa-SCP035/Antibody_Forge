"""覆盖文库工单、字段规则、流转、导出与路由权限。"""

import hashlib
import re
import unittest
from datetime import date, datetime
from unittest.mock import patch

from fastapi import HTTPException
from starlette.routing import compile_path

from api import api_routes
from core.errors import ConflictError, ForbiddenError, NotFoundError

from models.discovery import DiscoveryCellBank, DiscoveryLegacyWorkbench, DiscoveryNgsRun, DiscoveryPhage, DiscoveryPhageLibrary, DiscoveryPhageSource, DiscoveryWorkbench
from models.target import Target
from models.molecular_cell import (
    MolecularCellCheckoutItem,
    MolecularCellCheckoutRequest,
    MolecularLibraryInbound,
    MolecularLibraryInboundImage,
    MolecularLibraryOrder,
    MolecularLibraryResultFile,
    MolecularLibraryResultLink,
    MolecularLibraryResultPackage,
    MolecularPrimerIndexCatalog,
    MolecularTransfectionOrder,
)
from modules.discovery.workbench import service as discovery_service
from modules.discovery.ngs import service as ngs_service
from modules.discovery.phage import service as phage_service
from modules.molecular_cell.library_orders import inbound
from modules.molecular_cell.library_orders import routes as order_routes
from modules.molecular_cell.library_orders import service
import modules.system.audit_middleware as audit_middleware
from modules.molecular_cell.library_orders.result_upload import (
    assembled_primer,
    library_code_stem,
    library_codes_in_name,
    parse_chain,
)
from modules.molecular_cell.module_manage import library_manage_scope
from modules.molecular_cell.permissions import (
    CLOSED_LIBRARY_EDIT_PERMISSION,
    CLOSED_LIBRARY_SLICES,
    CLOSED_LIBRARY_VIEW_PERMISSION,
    LIBRARY_SCOPE_TYPES,
    LIBRARY_TYPE_ALL_PERMISSION,
    LIBRARY_TYPE_PERMISSIONS,
    PHAGE_NGS_SAMPLE_PERMISSION,
    ClosedLibraryAccess,
    closed_library_access,
    checkout_review_closed_access,
    inbound_record_closed_access,
    library_edit_scope,
    library_type_scope,
    phage_ngs_sample_only,
)
from modules.auth.permissions import PermissionRequirement, UserContext
from modules.system.audit_context import AuditContext, reset_audit_context, set_audit_context
from support import DbTestCase, mock_download_drm, unpack_download


def _long_enough(sequence: str) -> bytes:
    if len(sequence) <= 400:
        sequence += "N" * (401 - len(sequence))
    return sequence.encode()


def _read(primer, direction="F"):
    return _long_enough(f"NN{assembled_primer(primer, direction)}NN")


LIBRARY_ID_RE = re.compile(r"^LIB-\d{6}-[A-Z0-9]{6}$")
TABLES = (
    Target,
    DiscoveryWorkbench,
    DiscoveryLegacyWorkbench,
    DiscoveryCellBank,
    DiscoveryNgsRun,
    DiscoveryPhageSource,
    DiscoveryPhage,
    DiscoveryPhageLibrary,
    MolecularCellCheckoutRequest,
    MolecularCellCheckoutItem,
    MolecularLibraryOrder,
    MolecularLibraryInbound,
    MolecularLibraryInboundImage,
    MolecularPrimerIndexCatalog,
    MolecularLibraryResultPackage,
    MolecularLibraryResultFile,
    MolecularLibraryResultLink,
    MolecularTransfectionOrder,
)


class LibraryOrderTests(DbTestCase):
    tables = TABLES

    def _discovery(self, **overrides):
        payload = {
            "project_code": "P1",
            "experiment_id": "E1",
            "target_name": "PD1",
            "target_codes": ["T1"],
            "study_type": "抗体发现",
            "pm": "张三",
            "mouse_strain_category": "RL-KO",
            "mouse_strain": "RN",
            "harvest_date": "2026-09-21",
            "positive_cell_count": "120",
            "screening_methods": "达普,噬菌体",
            "status": "待剖鼠",
            "priority": "加急",
            "owner": "发现员",
        }
        payload.update(overrides)
        return discovery_service.save(self.db, payload)

    def test_generate_library_order_id_format(self):
        value = service.generate_library_order_id(datetime(2026, 9, 21, 10, 0, 0))
        self.assertEqual(value[:11], "LIB-260921-")
        self.assertRegex(value, LIBRARY_ID_RE)

    def test_options_match_save_validation(self):
        service.save(self.db, {"build_type": service.BUILD_POOLED_BCR, "owner": " 王五 ", "pm": "张三"})
        service.save(self.db, {"build_type": service.BUILD_POOLED_BCR, "owner": "张三", "qc_owner": "李四"})
        options = service.get_options(self.db)
        self.assertEqual(options["statuses"], list(service.STATUS_OPTIONS))
        self.assertEqual(options["priorities"][0], "正常")
        self.assertEqual(options["qc_results"], list(service.QC_RESULT_OPTIONS))
        self.assertEqual(options["cell_types"], list(service.CELL_TYPE_OPTIONS))
        self.assertIn("RNVM", options["mouse_strains"])
        self.assertEqual(options["people"], sorted(["王五", "张三", "李四"]))

    def test_save_assigns_id_and_defaults(self):
        saved = service.save(
            self.db,
            {
                "build_type": service.BUILD_POOLED_BCR,
                "library_order_id": "LIB-260921-HACK01",
            },
        )
        self.assertRegex(saved["library_order_id"], LIBRARY_ID_RE)
        self.assertNotEqual(saved["library_order_id"], "LIB-260921-HACK01")
        self.assertEqual(saved["status"], service.STATUS_PENDING)
        self.assertEqual(saved["build_type"], service.BUILD_POOLED_BCR)

    def test_library_code_cannot_repeat(self):
        first = service.save(
            self.db,
            {"build_type": service.BUILD_POOLED_BCR, "library_code": "ce4689"},
        )
        self.assertEqual(first["library_code"], "CE4689")
        with self.assertRaisesRegex(ValueError, "建库编号 CE4689 已存在"):
            service.save(
                self.db,
                {"build_type": service.BUILD_PHAGE_DISPLAY, "library_code": "ce4689"},
            )
        service.save(self.db, {"id": first["id"], "library_code": "CE4689"})
        service.save(self.db, {"id": first["id"], "library_code": ""})
        second = service.save(
            self.db,
            {"build_type": service.BUILD_PHAGE_DISPLAY, "library_code": ""},
        )
        self.assertIsNone(second["library_code"])

    def test_list_is_newest_first_and_clamps_page(self):
        first = service.save(self.db, {"build_type": service.BUILD_POOLED_BCR, "library_code": "C1"})
        second = service.save(self.db, {"build_type": service.BUILD_POOLED_BCR, "library_code": "C2"})
        third = service.save(self.db, {"build_type": service.BUILD_POOLED_BCR, "library_code": "C3"})
        newest_first = service.get_list(self.db, {"page": 1, "limit": 2})
        self.assertEqual([item["id"] for item in newest_first["items"]], [third["id"], second["id"]])
        last_page = service.get_list(self.db, {"page": 99, "limit": 2})
        self.assertEqual(last_page["page"], 2)
        self.assertEqual([item["id"] for item in last_page["items"]], [first["id"]])

    def test_type_scope_limits_list_stats_values_and_export(self):
        from openpyxl import load_workbook

        service.save(self.db, {"build_type": service.BUILD_PLATE, "library_code": "P1"})
        service.save(self.db, {"build_type": service.BUILD_POOLED_BCR, "library_code": "B1"})
        plate_only = frozenset({service.BUILD_PLATE})

        listed = service.get_list(self.db, {}, plate_only)
        self.assertEqual([item["library_code"] for item in listed["items"]], ["P1"])
        self.assertEqual(listed["stats"][service.BUILD_PLATE], 1)
        self.assertEqual(listed["stats"][service.BUILD_POOLED_BCR], 0)
        self.assertEqual(service.get_list(self.db, {"build_type": service.BUILD_POOLED_BCR}, plate_only)["items"], [])
        values = service.get_column_values(self.db, {"field": "build_type"}, plate_only)["items"]
        self.assertEqual([item["value"] for item in values], [service.BUILD_PLATE])
        output, _ = service.export_list_workbook(self.db, {}, plate_only)
        rows = list(load_workbook(output, read_only=True).active.iter_rows(min_row=2, values_only=True))
        self.assertEqual(len(rows), 1)

        self.assertEqual(service.get_options(self.db, plate_only)["build_type_scope"], [service.BUILD_PLATE])
        self.assertIsNone(service.get_options(self.db)["build_type_scope"])
        self.assertEqual(len(service.get_list(self.db, {})["items"]), 2)
        blocked = frozenset()
        self.assertEqual(service.get_list(self.db, {}, blocked)["items"], [])
        self.assertEqual(service.get_options(self.db, blocked)["build_type_scope"], [])

    def test_type_scope_limits_edits_to_scoped_types(self):
        plate = service.save(self.db, {"build_type": service.BUILD_PLATE, "library_code": "P1"})
        bcr = service.save(self.db, {"build_type": service.BUILD_POOLED_BCR, "library_code": "B1"})
        plate_only = frozenset({service.BUILD_PLATE})

        self.assertEqual(service.save(self.db, {"id": plate["id"], "owner": "王五"}, scope=plate_only)["owner"], "王五")
        created = service.save(self.db, {"build_type": service.BUILD_PLATE}, scope=plate_only)
        self.assertEqual(created["build_type"], service.BUILD_PLATE)
        with self.assertRaisesRegex(NotFoundError, service.MISSING_ROW):
            service.save(self.db, {"id": bcr["id"], "owner": "王五"}, scope=plate_only)
        self.db.rollback()
        with self.assertRaisesRegex(ForbiddenError, service.OUT_OF_SCOPE):
            service.save(self.db, {"build_type": service.BUILD_POOLED_BCR}, scope=plate_only)
        self.db.rollback()
        plate_row = self.db.get(MolecularLibraryOrder, plate["id"])
        plate_row.status = service.STATUS_PENDING
        self.db.commit()
        with self.assertRaisesRegex(ForbiddenError, service.OUT_OF_SCOPE):
            service.save(self.db, {"id": plate["id"], "build_type": service.BUILD_POOLED_BCR}, scope=plate_only)
        self.db.rollback()

        with self.assertRaisesRegex(NotFoundError, service.MISSING_ROW):
            service.batch_save(self.db, [{"id": plate["id"]}, {"id": bcr["id"]}], plate_only)
        self.db.rollback()
        with self.assertRaisesRegex(ForbiddenError, f"{plate['library_order_id']}：{service.OUT_OF_SCOPE}"):
            service.batch_save(self.db, [{"id": plate["id"], "build_type": service.BUILD_POOLED_BCR}], plate_only)
        self.db.rollback()

        with self.assertRaisesRegex(NotFoundError, service.MISSING_ROW):
            service.delete_order(self.db, bcr["id"], plate_only)
        service.delete_order(self.db, created["id"], plate_only)
        self.assertEqual(
            {(item["library_code"], item["build_type"], item["owner"]) for item in service.get_list(self.db, {})["items"]},
            {("P1", service.BUILD_PLATE, "王五"), ("B1", service.BUILD_POOLED_BCR, None)},
        )

    def test_phage_manage_type_keeps_plate_visible_but_not_editable(self):
        plate = service.save(self.db, {"build_type": service.BUILD_PLATE, "library_code": "P1"})
        phage = service.save(self.db, {"build_type": service.BUILD_PHAGE_DISPLAY, "library_code": "S1"})
        view = frozenset({service.BUILD_PLATE, service.BUILD_PHAGE_DISPLAY})
        phage_only = frozenset({service.BUILD_PHAGE_DISPLAY})
        listed = service.get_list(self.db, {}, view)
        self.assertEqual({item["library_code"] for item in listed["items"]}, {"P1", "S1"})
        with self.assertRaisesRegex(ForbiddenError, service.EDIT_OUT_OF_SCOPE):
            service.save(
                self.db, {"id": plate["id"], "owner": "改"}, scope=view, edit_scope=phage_only, manage_scope=phage_only,
            )
        self.db.rollback()
        updated = service.save(
            self.db, {"id": phage["id"], "owner": "改", "remark": "注"},
            scope=view, edit_scope=phage_only, manage_scope=phage_only,
        )
        self.assertEqual(updated["owner"], "改")
        self.assertEqual(updated["remark"], "注")
        with self.assertRaisesRegex(ForbiddenError, service.EDIT_OUT_OF_SCOPE):
            service.save(self.db, {"build_type": service.BUILD_PLATE}, scope=view, edit_scope=phage_only)
        self.db.rollback()
        with self.assertRaisesRegex(ForbiddenError, service.MANAGE_OUT_OF_SCOPE):
            service.delete_order(self.db, plate["id"], view, manage_scope=phage_only)
        service.delete_order(self.db, phage["id"], view, manage_scope=phage_only)
        self.assertEqual(
            [item["library_code"] for item in service.get_list(self.db, {}, view)["items"]],
            ["P1"],
        )

    def test_type_scope_limits_handoff(self):
        row = self._discovery(
            screening_methods=",".join(
                (service.SCREENING_METHOD_BEACON, service.SCREENING_METHOD_DAPU, service.SCREENING_METHOD_PHAGE)
            )
        )
        service.handoff(self.db, {
            "discovery_workbench_id": row["id"],
            "items": [{"build_type": service.BUILD_POOLED_BCR, "sample_source": service.SOURCE_DAPU_TUBE}],
        })
        plate_only = frozenset({service.BUILD_PLATE})

        everything = service.list_by_discovery(self.db, discovery_workbench_id=row["id"])
        self.assertEqual(len(everything["items"]), 1)
        self.assertEqual(
            [item["build_type"] for item in everything["suggested_items"]],
            [service.BUILD_PLATE, service.BUILD_PHAGE_DISPLAY],
        )
        self.assertIsNone(everything["build_type_scope"])
        scoped = service.list_by_discovery(self.db, discovery_workbench_id=row["id"], scope=plate_only)
        self.assertEqual(scoped["items"], [])
        self.assertEqual([item["build_type"] for item in scoped["suggested_items"]], [service.BUILD_PLATE])
        self.assertEqual(scoped["build_type_scope"], [service.BUILD_PLATE])

        with self.assertRaisesRegex(ForbiddenError, service.OUT_OF_SCOPE):
            service.handoff(self.db, {
                "discovery_workbench_id": row["id"],
                "items": [{"build_type": service.BUILD_PHAGE_DISPLAY, "sample_source": service.SOURCE_DIRECT}],
            }, scope=plate_only)
        created = service.handoff(self.db, {
            "discovery_workbench_id": row["id"],
            "items": [{"build_type": service.BUILD_PLATE, "sample_source": service.SOURCE_BEACON_DAPU}],
        }, scope=plate_only)
        self.assertEqual([item["build_type"] for item in created["items"]], [service.BUILD_PLATE])

    def test_library_code_fill_rejects_a_code_used_by_another_order(self):
        service.save(self.db, {"build_type": service.BUILD_POOLED_BCR, "library_code": "C124"})
        target = service.save(self.db, {"build_type": service.BUILD_POOLED_BCR, "library_code": "C200"})
        with self.assertRaisesRegex(ValueError, "建库编号 C124 已存在"):
            service.batch_save(self.db, [
                {"id": target["id"], "library_code": "C124"},
            ])
        self.assertEqual(
            self.db.get(MolecularLibraryOrder, target["id"]).library_code,
            "C200",
        )

    def test_batch_save_can_swap_library_codes(self):
        first = service.save(self.db, {"build_type": service.BUILD_POOLED_BCR, "library_code": "C1"})
        second = service.save(self.db, {"build_type": service.BUILD_POOLED_BCR, "library_code": "C2"})
        saved = service.batch_save(self.db, [
            {"id": first["id"], "library_code": "C2"},
            {"id": second["id"], "library_code": "C1"},
        ])
        self.assertEqual([item["library_code"] for item in saved["items"]], ["C2", "C1"])

    def test_unique_key_catches_code_taken_after_the_check(self):
        service.save(self.db, {"build_type": service.BUILD_POOLED_BCR, "library_code": "C1"})
        target = service.save(self.db, {"build_type": service.BUILD_POOLED_BCR})
        with (
            patch.object(service, "_ensure_unique_library_codes"),
            self.assertRaisesRegex(ConflictError, service.LIBRARY_CODE_CONFLICT),
        ):
            service.save(self.db, {"id": target["id"], "library_code": "C1"})
        self.db.rollback()
        self.assertIsNone(self.db.get(MolecularLibraryOrder, target["id"]).library_code)

    def test_mouse_strain_input_is_normalized(self):
        saved = service.save(
            self.db,
            {"build_type": service.BUILD_POOLED_BCR, "mouse_strain": "RN、RLKO"},
        )
        self.assertEqual(saved["mouse_strain"], "RLKO、RN")
        custom = service.save(
            self.db,
            {"id": saved["id"], "mouse_strain": "自建品系、RL"},
        )
        self.assertEqual(custom["mouse_strain"], "RL、自建品系")
        pasted = service.save(
            self.db,
            {"id": saved["id"], "mouse_strain": "自建品系\nRL\tRN"},
        )
        self.assertEqual(pasted["mouse_strain"], "RL、RN、自建品系")

    def test_mouse_strain_sets_default_sample_type(self):
        cases = (
            ("RN", service.SAMPLE_NANO),
            ("RL", service.SAMPLE_LITE),
            ("RNVMKO", service.SAMPLE_NANO),
            ("RNDF", service.SAMPLE_NANO),
            ("RN、RLKO", service.SAMPLE_LITE),
            ("RMB/C", None),
        )
        for mouse_strain, expected in cases:
            with self.subTest(mouse_strain=mouse_strain):
                saved = service.save(
                    self.db,
                    {"build_type": service.BUILD_POOLED_BCR, "mouse_strain": mouse_strain},
                )
                self.assertEqual(saved["sample_type"], expected)

    def test_explicit_sample_type_overrides_strain_default(self):
        saved = service.save(
            self.db,
            {"build_type": service.BUILD_POOLED_BCR, "mouse_strain": "RNVM"},
        )
        manual = service.save(
            self.db,
            {"id": saved["id"], "sample_type": service.SAMPLE_RNVM_BLOOD},
        )
        self.assertEqual(manual["sample_type"], service.SAMPLE_RNVM_BLOOD)
        lite = service.save(self.db, {"id": saved["id"], "mouse_strain": "RL"})
        self.assertEqual(lite["sample_type"], service.SAMPLE_LITE)
        unmapped = service.save(self.db, {"id": saved["id"], "mouse_strain": "RM、RN"})
        self.assertEqual(unmapped["sample_type"], service.SAMPLE_LITE)
        typed = service.save(
            self.db,
            {"id": saved["id"], "sample_type": service.SAMPLE_PHAGE},
        )
        self.assertEqual(typed["sample_type"], service.SAMPLE_PHAGE)
        self.assertEqual(typed["mouse_strain"], "RM、RN")

    def test_experiment_type_is_phage_only(self):
        pooled = service.save(
            self.db,
            {
                "build_type": service.BUILD_POOLED_BCR,
                "source_experiment_type": "抗体发现",
            },
        )
        self.assertIsNone(pooled["source_experiment_type"])
        phage = service.save(
            self.db,
            {
                "build_type": service.BUILD_PHAGE_DISPLAY,
                "source_experiment_type": "亲和力改造",
            },
        )
        self.assertEqual(phage["source_experiment_type"], "亲和力改造")

    def test_notebook_is_shared_by_all_build_types(self):
        for build_type in service.BUILD_TYPE_ORDER:
            with self.subTest(build_type=build_type):
                saved = service.save(
                    self.db,
                    {
                        "build_type": build_type,
                        "notebook_no": f"NB-{build_type}",
                    },
                )
                self.assertEqual(saved["notebook_no"], f"NB-{build_type}")

        changed = service.save(
            self.db,
            {
                "build_type": service.BUILD_PHAGE_DISPLAY,
                "notebook_no": "NB-SHARED",
            },
        )
        changed = service.save(
            self.db,
            {"id": changed["id"], "build_type": service.BUILD_PLATE},
        )
        self.assertEqual(changed["notebook_no"], "NB-SHARED")

    def test_change_type_clears_profile_fields(self):
        saved = service.save(
            self.db,
            {
                "build_type": service.BUILD_PHAGE_DISPLAY,
                "sample_source": service.SOURCE_DIRECT,
                "initial_library_size": "3.1E+08",
                "effective_library_size": "2.4E+08",
            },
        )
        updated = service.save(
            self.db,
            {"id": saved["id"], "build_type": service.BUILD_POOLED_BCR},
        )
        self.assertEqual(updated["build_type"], service.BUILD_POOLED_BCR)
        self.assertIsNone(updated["initial_library_size"])
        self.assertIsNone(updated["effective_library_size"])
        self.assertIsNone(updated["sample_source"])

    def test_locations_and_qc_automatically_update_status(self):
        started = service.save(
            self.db,
            {"build_type": service.BUILD_PLATE, "cdna_location": "C-01"},
        )
        self.assertEqual(started["status"], service.STATUS_PENDING)
        coded = service.save(
            self.db,
            {"build_type": service.BUILD_POOLED_BCR, "library_code": "CE1001"},
        )
        self.assertEqual(coded["status"], service.STATUS_IN_PROGRESS)
        judged = service.save(
            self.db,
            {"build_type": service.BUILD_PHAGE_DISPLAY, "qc_result": "通过"},
        )
        self.assertEqual(judged["status"], service.STATUS_QC_PASS)
        finished = service.save(self.db, {"id": judged["id"], "library_location": "盒 A1"})
        self.assertEqual(finished["status"], service.STATUS_QC_PASS)
        parked = service.save(
            self.db,
            {"build_type": service.BUILD_PHAGE_NGS, "library_location": "盒 B1"},
        )
        self.assertEqual(parked["status"], service.STATUS_PENDING)

    def _wait_inbound(self, code):
        return service.save(
            self.db,
            {
                "build_type": service.BUILD_POOLED_BCR,
                "library_code": code,
                "library_batch_no": "B1",
                "cdna_location": "C1",
                "cdna_concentration": "12",
                "qc_result": "通过",
            },
        )

    def test_status_moves_to_wait_inbound_only_when_ready(self):
        partial = service.save(
            self.db,
            {
                "build_type": service.BUILD_POOLED_BCR,
                "library_code": "CE2001",
                "cdna_location": "C1",
            },
        )
        self.assertEqual(partial["status"], service.STATUS_IN_PROGRESS)
        ready_qc = service.save(
            self.db,
            {
                "id": partial["id"],
                "cdna_concentration": "12",
            },
        )
        self.assertEqual(ready_qc["status"], service.STATUS_WAIT_QC)
        other = service.save(
            self.db,
            {
                "build_type": service.BUILD_PLASMA_NGS,
                "sample_type": service.SAMPLE_NANO,
                "rna_location": "R1",
                "cdna_location": "C1",
            },
        )
        self.assertEqual(other["status"], service.STATUS_WAIT_QC)
        passed = service.save(
            self.db,
            {
                "build_type": service.BUILD_POOLED_BCR,
                "library_code": "CE2002",
                "cdna_location": "C1",
                "cdna_concentration": "12",
                "qc_result": "通过",
            },
        )
        self.assertEqual(passed["status"], service.STATUS_QC_PASS)
        waiting = service.save(self.db, {"id": passed["id"], "library_batch_no": "B2"})
        self.assertEqual(waiting["status"], service.STATUS_WAIT_INBOUND)
        located = service.save(self.db, {"id": waiting["id"], "library_location": "盒 A"})
        self.assertEqual(located["status"], service.STATUS_WAIT_INBOUND)
        self.assertIsNone(located["fridge_location"])
        done = service.save(self.db, {"id": located["id"], "status": service.STATUS_DONE, "qc_result": "不通过"})
        self.assertEqual(done["status"], service.STATUS_DONE)
        kept = service.save(self.db, {"id": done["id"], "remark": "仍是已完成"})
        self.assertEqual(kept["status"], service.STATUS_DONE)
        awaiting = service.save(self.db, {"id": kept["id"], "status": service.STATUS_AWAIT_HANDOFF})
        self.assertEqual(awaiting["status"], service.STATUS_AWAIT_HANDOFF)
        still_waiting = service.save(
            self.db,
            {"id": awaiting["id"], "qc_result": "通过", "remark": "仍是待交接"},
        )
        self.assertEqual(still_waiting["status"], service.STATUS_AWAIT_HANDOFF)
        noted = service.save(
            self.db,
            {"build_type": service.BUILD_PLATE, "build_remark": "甲\n乙", "library_batch_no": "B9"},
        )
        self.assertEqual(noted["build_remark"], "甲\n乙")
        self.assertEqual(noted["library_batch_no"], "B9")
        cleared = service.save(self.db, {"id": noted["id"], "build_remark": "  "})
        self.assertIsNone(cleared["build_remark"])

    def test_order_remark_requires_manager_build_remark_does_not(self):
        created = service.save(self.db, {"build_type": service.BUILD_PLATE, "remark": "原"})
        with self.assertRaisesRegex(ForbiddenError, "没有权限修改备注"):
            service.save(self.db, {
                "id": created["id"],
                "remark": "新",
                "build_remark": "建库",
                "pm": "被改",
            }, can_manage_remark=False)
        self.db.rollback()
        row = self.db.get(MolecularLibraryOrder, created["id"])
        self.assertEqual(row.remark, "原")
        self.assertIsNone(row.build_remark)
        self.assertNotEqual(row.pm, "被改")
        noted = service.save(
            self.db,
            {"id": created["id"], "build_remark": "建库\n甲"},
            can_manage_remark=False,
        )
        self.assertEqual(noted["build_remark"], "建库\n甲")
        self.assertEqual(noted["remark"], "原")
        same = service.save(
            self.db,
            {"id": created["id"], "remark": "原", "pm": "张三"},
            can_manage_remark=False,
        )
        self.assertEqual(same["remark"], "原")
        self.assertEqual(same["pm"], "张三")

    def test_list_does_not_push_status(self):
        saved = service.save(
            self.db,
            {"build_type": service.BUILD_POOLED_BCR, "library_code": "CE3001"},
        )
        row = self.db.get(MolecularLibraryOrder, saved["id"])
        row.status = service.STATUS_PENDING
        self.db.commit()
        service.get_list(self.db, {})
        self.assertEqual(self.db.get(MolecularLibraryOrder, saved["id"]).status, service.STATUS_PENDING)

    def test_inbound_starts_at_g6_and_skips(self):
        self.assertEqual(inbound.next_fridge_codes(set(), 1), ["3-4-4-G6"])
        self.assertEqual(inbound.next_fridge_codes({"3-4-4-H1"}, 1), ["3-4-4-H2"])
        self.assertEqual(inbound.extract_well_codes("C371-H:3-3-5-G5"), ["3-3-5-G5"])
        self.assertEqual(inbound.extract_well_codes("3-4-4-F10"), [])
        legacy = service.save(
            self.db,
            {
                "build_type": service.BUILD_POOLED_BCR,
                "library_code": "OLDLOC",
                "library_location": "C371-H:3-3-5-G5",
            },
        )
        legacy_text = legacy["library_location"]
        waiting = self._wait_inbound("WAIT1")
        self.assertEqual(waiting["status"], service.STATUS_WAIT_INBOUND)
        occupied = self._wait_inbound("HAVE1")
        occupied_row = self.db.get(MolecularLibraryOrder, occupied["id"])
        occupied_row.fridge_location = "3-4-4-G6"
        self.db.commit()
        pending = service.save(
            self.db,
            {"build_type": service.BUILD_POOLED_BCR, "library_code": "PEND1"},
        )
        result = inbound.inbound_checked(
            self.db,
            [waiting["id"], occupied["id"], pending["id"], legacy["id"]],
        )
        self.assertEqual([item["fridge_location"] for item in result["inbound"]], ["3-4-4-G7"])
        self.assertEqual(self.db.get(MolecularLibraryOrder, waiting["id"]).status, service.STATUS_WAIT_INBOUND)
        self.assertEqual(self.db.get(MolecularLibraryOrder, legacy["id"]).library_location, legacy_text)
        reasons = " ".join(item["reason"] for item in result["skipped"])
        self.assertIn("已有库位置", reasons)
        self.assertIn("不是待入库", reasons)
        records = inbound.list_records(self.db)
        legacy_groups = [group for group in records["groups"] if group["legacy"]]
        self.assertEqual(len(legacy_groups), 1)
        self.assertTrue(legacy_groups[0]["legacy"])
        self.assertEqual(legacy_groups[0]["items"][0]["location_text"], legacy_text)
        self.assertEqual(legacy_groups[0]["items"][0]["fridge_location"], legacy_text)
        self.assertIsNone(self.db.get(MolecularLibraryOrder, legacy["id"]).fridge_location)
        self.assertFalse(legacy_groups[0]["can_upload"])
        self.assertEqual(
            self.db.query(MolecularLibraryInbound).filter_by(order_id=legacy["id"]).count(),
            0,
        )
        bare = service.save(
            self.db,
            {"build_type": service.BUILD_POOLED_BCR, "library_code": "NOFRIDGE"},
        )
        with self.assertRaisesRegex(ValueError, "库位置"):
            ngs_service.handoff_from_library(self.db, bare["id"])
        fresh = self._wait_inbound("WAIT2")
        first = inbound.inbound_checked(self.db, [fresh["id"]])
        self.assertEqual(first["inbound"][0]["fridge_location"], "3-4-4-G8")
        handed = ngs_service.handoff_from_library(self.db, fresh["id"], created_by="张三")
        again = ngs_service.handoff_from_library(self.db, fresh["id"], created_by="张三")
        self.assertNotEqual(handed["ngs_run_id"], again["ngs_run_id"])

    def test_pooled_bcr_inbound_writes_one_line_per_filled_chain(self):
        self.assertEqual(
            inbound.extract_well_codes("HC716:3-4-4-G6\nLC716:3-4-4-G7"),
            ["3-4-4-G6", "3-4-4-G7"],
        )
        only_h = self._wait_inbound("C716")
        service.save(self.db, {"id": only_h["id"], "h_forward_primer_name": "HF"})
        both = self._wait_inbound("C717")
        service.save(
            self.db,
            {
                "id": both["id"],
                "h_reverse_primer_name": "HR",
                "l_forward_primer_name": "LF",
                "k_primer_concentration": "1",
            },
        )
        barcode = service.save(
            self.db,
            {
                "build_type": service.BUILD_POOLED_BARCODE,
                "library_code": "BC01",
                "library_batch_no": "BB",
                "rna_location": "R1",
                "cdna_location": "C1",
                "qc_result": "通过",
            },
        )
        self.assertEqual(barcode["status"], service.STATUS_WAIT_INBOUND)
        result = inbound.inbound_checked(self.db, [only_h["id"], both["id"], barcode["id"]])
        by_code = {item["library_code"]: item["fridge_location"] for item in result["inbound"]}
        self.assertEqual(by_code["C716"], "HC716:3-4-4-G6")
        self.assertEqual(by_code["C717"], "HC717:3-4-4-G7\nLC717:3-4-4-G8")
        self.assertFalse(any(line.startswith("K") for line in by_code["C717"].splitlines()))
        self.assertEqual(by_code["BC01"], "3-4-4-G9")
        h_row = self.db.get(MolecularLibraryOrder, only_h["id"])
        self.assertEqual(h_row.library_location, "HC716:3-4-4-G6")
        both_row = self.db.get(MolecularLibraryOrder, both["id"])
        self.assertEqual(both_row.library_location, "HC717:3-4-4-G7\nLC717:3-4-4-G8")
        self.assertIsNone(self.db.get(MolecularLibraryOrder, barcode["id"]).library_location)
        nxt = self._wait_inbound("C718")
        nxt_result = inbound.inbound_checked(self.db, [nxt["id"]])
        self.assertEqual(nxt_result["inbound"][0]["fridge_location"], "3-4-4-H1")
        legacy_ids = [
            item["order_id"]
            for group in inbound.list_records(self.db)["groups"]
            if group["legacy"]
            for item in group["items"]
        ]
        self.assertNotIn(only_h["id"], legacy_ids)
        self.assertNotIn(both["id"], legacy_ids)

    def test_inbound_records_show_chain_lines_not_truncated_fridge(self):
        legacy = service.save(
            self.db,
            {
                "build_type": service.BUILD_POOLED_BCR,
                "library_code": "OLDLOC2",
                "library_location": "C371-H:3-3-5-G5",
            },
        )
        only_h = self._wait_inbound("C716")
        service.save(self.db, {"id": only_h["id"], "h_forward_primer_name": "HF"})
        three = self._wait_inbound("C717LONGNAME12")
        service.save(
            self.db,
            {
                "id": three["id"],
                "h_forward_primer_name": "HF",
                "k_forward_primer_name": "KF",
                "l_reverse_primer_name": "LR",
            },
        )
        barcode = service.save(
            self.db,
            {
                "build_type": service.BUILD_POOLED_BARCODE,
                "library_code": "BC02",
                "library_batch_no": "BB",
                "rna_location": "R1",
                "cdna_location": "C1",
                "qc_result": "通过",
                "library_location": "盒 A\n盒 B",
            },
        )
        inbound.inbound_checked(self.db, [only_h["id"], three["id"], barcode["id"]])
        listed = {
            item["library_code"]: item
            for group in inbound.list_records(self.db)["groups"]
            if not group["legacy"]
            for item in group["items"]
        }
        h_row = self.db.get(MolecularLibraryOrder, only_h["id"])
        three_row = self.db.get(MolecularLibraryOrder, three["id"])
        self.assertEqual(h_row.library_location, "HC716:3-4-4-G6")
        self.assertNotIn("\n", h_row.library_location)
        self.assertEqual(listed["C716"]["location_text"], h_row.library_location)
        self.assertEqual(three_row.library_location.count("\n"), 2)
        self.assertNotEqual(three_row.fridge_location, three_row.library_location)
        self.assertEqual(listed["C717LONGNAME12"]["location_text"], three_row.library_location)
        self.assertEqual(listed["C717LONGNAME12"]["fridge_location"], three_row.fridge_location)
        self.assertTrue(listed["C717LONGNAME12"]["location_text"].startswith("H"))
        self.assertIn("\nK", listed["C717LONGNAME12"]["location_text"])
        self.assertIn("\nL", listed["C717LONGNAME12"]["location_text"])
        self.assertEqual(listed["BC02"]["location_text"], listed["BC02"]["fridge_location"])
        self.assertNotIn("\n", listed["BC02"]["location_text"])
        self.assertFalse(listed["BC02"]["location_text"].startswith(("H", "K", "L")))
        legacy_items = [
            item
            for group in inbound.list_records(self.db)["groups"]
            if group["legacy"]
            for item in group["items"]
            if item["order_id"] == legacy["id"]
        ]
        self.assertEqual(len(legacy_items), 1)
        self.assertEqual(legacy_items[0]["location_text"], "C371-H:3-3-5-G5")
        self.assertEqual(legacy_items[0]["library_location"], "")
        self.assertIn("C371", legacy_items[0]["location_text"])
        self.assertNotIn("、", legacy_items[0]["location_text"])

    def test_legacy_inbound_location_keeps_chain_prefix_lines(self):
        original = "HC1237: 3-4-2-E8\nKC1237: 3-4-2-E9"
        saved = service.save(
            self.db,
            {
                "build_type": service.BUILD_POOLED_BCR,
                "library_code": "C1237",
                "library_location": original,
            },
        )
        row = self.db.get(MolecularLibraryOrder, saved["id"])
        self.assertEqual(row.library_location, original)
        self.assertIsNone(row.fridge_location)
        self.assertFalse(row.library_batch_no)
        records = inbound.list_records(self.db)
        items = [
            item
            for group in records["groups"]
            if group["legacy"]
            for item in group["items"]
            if item["order_id"] == saved["id"]
        ]
        self.assertEqual(len(items), 1)
        self.assertEqual(items[0]["location_text"], original)
        self.assertNotIn(",", items[0]["location_text"])
        self.assertNotIn("、", items[0]["location_text"])
        self.assertEqual(
            self.db.query(MolecularLibraryInbound).filter_by(order_id=saved["id"]).count(),
            0,
        )
        self.db.expire_all()
        stored = self.db.get(MolecularLibraryOrder, saved["id"])
        self.assertEqual(stored.library_location, original)
        self.assertIsNone(stored.fridge_location)
        self.assertFalse(stored.library_batch_no)

    def test_library_batch_image_completes_only_matching_waiting_orders(self):
        import io
        import tempfile

        from fastapi import UploadFile

        from core.config import get_settings

        first = self._wait_inbound("STA1")
        service.save(self.db, {"id": first["id"], "library_batch_no": "BATCH-A"})
        second = self._wait_inbound("STA2")
        service.save(self.db, {"id": second["id"], "library_batch_no": "BATCH-A"})
        held = self._wait_inbound("STA3")
        service.save(self.db, {"id": held["id"], "library_batch_no": "BATCH-A"})
        other = self._wait_inbound("STA4")
        service.save(self.db, {"id": other["id"], "library_batch_no": "BATCH-B"})
        inbound.inbound_checked(self.db, [first["id"], second["id"], held["id"], other["id"]])
        for row_id in (first["id"], second["id"], held["id"], other["id"]):
            self.assertEqual(
                self.db.get(MolecularLibraryOrder, row_id).status,
                service.STATUS_WAIT_INBOUND,
            )
        held_row = self.db.get(MolecularLibraryOrder, held["id"])
        held_row.status = service.STATUS_IN_PROGRESS
        self.db.commit()
        listed = [group for group in inbound.list_records(self.db)["groups"] if not group["legacy"]]
        self.assertEqual(len(listed), 1)
        click_key = listed[0]["batch_key"]
        uploads = {row["library_batch_no"]: row for row in listed[0]["batch_uploads"]}
        image_key = uploads["BATCH-A"]["batch_key"]
        other_key = uploads["BATCH-B"]["batch_key"]
        self.assertTrue(image_key.startswith("LB#"))
        self.assertNotEqual(image_key, other_key)

        def status_of(row_id):
            self.db.expire_all()
            return self.db.get(MolecularLibraryOrder, row_id).status

        upload = UploadFile(filename="gel.png", file=io.BytesIO(b"png-bytes"))
        with tempfile.TemporaryDirectory() as temp_dir:
            with patch.object(get_settings(), "repository_root", temp_dir), patch.object(
                inbound, "decrypt_upload_file_if_available", return_value=False
            ):
                bad = UploadFile(filename="note.txt", file=io.BytesIO(b"nope"))
                with self.assertRaises(ValueError):
                    inbound.upload_images(self.db, image_key, [upload, bad])
                self.assertEqual(status_of(first["id"]), service.STATUS_WAIT_INBOUND)
                self.assertEqual(status_of(second["id"]), service.STATUS_WAIT_INBOUND)
                saved = inbound.upload_images(
                    self.db,
                    image_key,
                    [UploadFile(filename="gel.png", file=io.BytesIO(b"png-bytes"))],
                )
                self.assertEqual(status_of(first["id"]), service.STATUS_AWAIT_HANDOFF)
                self.assertEqual(status_of(second["id"]), service.STATUS_AWAIT_HANDOFF)
                self.assertEqual(status_of(held["id"]), service.STATUS_IN_PROGRESS)
                self.assertEqual(status_of(other["id"]), service.STATUS_WAIT_INBOUND)
                image = self.db.get(MolecularLibraryInboundImage, saved["images"][0]["id"])
                self.db.delete(image)
                self.db.commit()
                self.assertEqual(status_of(first["id"]), service.STATUS_AWAIT_HANDOFF)
                self.assertEqual(status_of(second["id"]), service.STATUS_AWAIT_HANDOFF)
                inbound.upload_images(
                    self.db,
                    click_key,
                    [UploadFile(filename="day.png", file=io.BytesIO(b"day-bytes"))],
                )
                self.assertEqual(status_of(other["id"]), service.STATUS_WAIT_INBOUND)
                self.assertEqual(status_of(held["id"]), service.STATUS_IN_PROGRESS)
                self.assertEqual(status_of(first["id"]), service.STATUS_AWAIT_HANDOFF)
                ngs_service.handoff_from_library(self.db, other["id"])
                inbound.upload_images(
                    self.db,
                    other_key,
                    [UploadFile(filename="handed.png", file=io.BytesIO(b"handed-bytes"))],
                )
                self.assertEqual(status_of(other["id"]), service.STATUS_WAIT_INBOUND)
                later = self._wait_inbound("STA5")
                service.save(self.db, {"id": later["id"], "library_batch_no": "BATCH-A"})
                inbound.inbound_checked(self.db, [later["id"]])
                self.assertEqual(status_of(later["id"]), service.STATUS_WAIT_INBOUND)
                inbound.upload_images(
                    self.db,
                    image_key,
                    [UploadFile(filename="again.png", file=io.BytesIO(b"again-bytes"))],
                )
                self.assertEqual(status_of(later["id"]), service.STATUS_WAIT_INBOUND)
                self.assertEqual(status_of(other["id"]), service.STATUS_WAIT_INBOUND)

    def test_inbound_images_hang_on_library_batch_row(self):
        import io
        import tempfile

        from fastapi import UploadFile

        from core.config import get_settings

        first = self._wait_inbound("IMG1")
        service.save(self.db, {"id": first["id"], "library_batch_no": "BATCH-A"})
        second = self._wait_inbound("IMG2")
        service.save(self.db, {"id": second["id"], "library_batch_no": "批次甲"})
        inbound.inbound_checked(self.db, [first["id"], second["id"]])
        listed = inbound.list_records(self.db)
        fresh = [group for group in listed["groups"] if not group["legacy"]]
        self.assertEqual(len(fresh), 1)
        uploads = {row["library_batch_no"]: row for row in fresh[0]["batch_uploads"]}
        click_key = fresh[0]["batch_key"]
        image_key = inbound.library_batch_image_key(click_key, "BATCH-A")
        self.assertEqual(set(uploads), {"BATCH-A", "批次甲"})
        self.assertEqual(uploads["BATCH-A"]["batch_key"], image_key)
        self.assertTrue(uploads["批次甲"]["batch_key"].startswith("LB#"))
        self.assertNotEqual(uploads["BATCH-A"]["batch_key"], uploads["批次甲"]["batch_key"])
        upload = UploadFile(filename="gel.png", file=io.BytesIO(b"png-bytes"))
        with tempfile.TemporaryDirectory() as temp_dir:
            with patch.object(get_settings(), "repository_root", temp_dir), patch.object(
                inbound, "decrypt_upload_file_if_available", return_value=False
            ):
                saved = inbound.upload_images(self.db, image_key, [upload])
                name, path = inbound.image_file(self.db, saved["images"][0]["id"])
                self.assertEqual(name, "gel.png")
                self.assertTrue(path.is_file())
                again = inbound.list_records(self.db)
                group = next(item for item in again["groups"] if item.get("batch_key") == click_key)
                rows = {row["library_batch_no"]: row for row in group["batch_uploads"]}
                self.assertEqual([image["original_name"] for image in rows["BATCH-A"]["images"]], ["gel.png"])
                self.assertEqual(rows["批次甲"]["images"], [])
                self.assertEqual(group["images"], [])
                third = self._wait_inbound("IMG3")
                service.save(self.db, {"id": third["id"], "library_batch_no": "BATCH-A"})
                inbound.inbound_checked(self.db, [third["id"]])
                later = [item for item in inbound.list_records(self.db)["groups"] if not item["legacy"]]
                other = next(item for item in later if item["batch_key"] != click_key)
                other_rows = {row["library_batch_no"]: row for row in other["batch_uploads"]}
                self.assertEqual(other_rows["BATCH-A"]["images"], [])
                plate_only = frozenset({service.BUILD_PLATE})
                self.assertEqual(
                    [item for item in inbound.list_records(self.db, plate_only)["groups"] if not item["legacy"]],
                    [],
                )
                with self.assertRaises(NotFoundError):
                    inbound.image_file(self.db, saved["images"][0]["id"], plate_only)
                service.delete_order(self.db, second["id"])
                self.assertEqual(
                    self.db.query(MolecularLibraryInboundImage).filter_by(batch_key=image_key).count(),
                    1,
                )
                service.delete_order(self.db, first["id"])
                self.assertEqual(
                    self.db.query(MolecularLibraryInboundImage).filter_by(batch_key=image_key).count(),
                    0,
                )

    def test_delete_one_inbound_image_keeps_row_location_and_status(self):
        import io
        import tempfile

        from fastapi import UploadFile

        from core.config import get_settings

        first = self._wait_inbound("IMGDEL1")
        service.save(self.db, {"id": first["id"], "library_batch_no": "BATCH-DEL"})
        second = self._wait_inbound("IMGDEL2")
        service.save(self.db, {"id": second["id"], "library_batch_no": "BATCH-DEL"})
        inbound.inbound_checked(self.db, [first["id"], second["id"]])
        listed = next(group for group in inbound.list_records(self.db)["groups"] if not group["legacy"])
        click_key = listed["batch_key"]
        image_key = inbound.library_batch_image_key(click_key, "BATCH-DEL")
        inbound_ids = {item["inbound_id"] for item in listed["items"]}
        first_fridge = self.db.get(MolecularLibraryOrder, first["id"]).fridge_location
        second_fridge = self.db.get(MolecularLibraryOrder, second["id"]).fridge_location
        first_location = self.db.get(MolecularLibraryOrder, first["id"]).library_location
        second_location = self.db.get(MolecularLibraryOrder, second["id"]).library_location

        def upload(name, content):
            return UploadFile(filename=name, file=io.BytesIO(content))

        with tempfile.TemporaryDirectory() as temp_dir:
            with patch.object(get_settings(), "repository_root", temp_dir), patch.object(
                inbound, "decrypt_upload_file_if_available", return_value=False
            ):
                saved = inbound.upload_images(
                    self.db,
                    image_key,
                    [upload("keep.png", b"png-keep"), upload("drop.png", b"png-drop")],
                )
                inbound.upload_images(self.db, click_key, [upload("day.png", b"png-day")])
                self.db.expire_all()
                self.assertEqual(self.db.get(MolecularLibraryOrder, first["id"]).status, service.STATUS_AWAIT_HANDOFF)
                self.assertEqual(self.db.get(MolecularLibraryOrder, second["id"]).status, service.STATUS_AWAIT_HANDOFF)
                keep_id = saved["images"][0]["id"]
                drop_id = saved["images"][1]["id"]
                drop_path = inbound.image_file(self.db, drop_id)[1]
                keep_path = inbound.image_file(self.db, keep_id)[1]
                self.assertTrue(drop_path.is_file())
                removed = inbound.delete_image(self.db, drop_id)
                self.assertEqual(removed["id"], drop_id)
                self.assertEqual(removed["original_name"], "drop.png")
                self.assertIsNone(self.db.get(MolecularLibraryInboundImage, drop_id))
                self.assertIsNotNone(self.db.get(MolecularLibraryInboundImage, keep_id))
                self.assertFalse(drop_path.is_file())
                self.assertTrue(keep_path.is_file())
                self.assertEqual(
                    self.db.query(MolecularLibraryInboundImage).filter_by(batch_key=image_key).count(),
                    1,
                )
                self.assertEqual(
                    self.db.query(MolecularLibraryInboundImage).filter_by(batch_key=click_key).count(),
                    1,
                )
                self.assertEqual(
                    {row.id for row in self.db.query(MolecularLibraryInbound).filter_by(batch_key=click_key)},
                    inbound_ids,
                )
                self.db.expire_all()
                opened = self.db.get(MolecularLibraryOrder, first["id"])
                other = self.db.get(MolecularLibraryOrder, second["id"])
                self.assertEqual(opened.status, service.STATUS_AWAIT_HANDOFF)
                self.assertEqual(other.status, service.STATUS_AWAIT_HANDOFF)
                self.assertEqual(opened.fridge_location, first_fridge)
                self.assertEqual(other.fridge_location, second_fridge)
                self.assertEqual(opened.library_location, first_location)
                self.assertEqual(other.library_location, second_location)
                self.assertEqual(opened.library_batch_no, "BATCH-DEL")
                last = inbound.delete_image(self.db, keep_id)
                self.assertEqual(last["original_name"], "keep.png")
                self.assertEqual(
                    self.db.query(MolecularLibraryInboundImage).filter_by(batch_key=image_key).count(),
                    0,
                )
                self.db.expire_all()
                self.assertEqual(self.db.get(MolecularLibraryOrder, first["id"]).status, service.STATUS_AWAIT_HANDOFF)
                self.assertEqual(self.db.get(MolecularLibraryOrder, first["id"]).fridge_location, first_fridge)
                self.assertEqual(
                    self.db.query(MolecularLibraryInbound).filter_by(batch_key=click_key).count(),
                    2,
                )
                plate_only = frozenset({service.BUILD_PLATE})
                day_id = (
                    self.db.query(MolecularLibraryInboundImage).filter_by(batch_key=click_key).one().id
                )
                with self.assertRaises(NotFoundError):
                    inbound.delete_image(self.db, day_id, scope=plate_only)
                self.assertEqual(
                    self.db.query(MolecularLibraryInboundImage).filter_by(batch_key=click_key).count(),
                    1,
                )
                with self.assertRaises(NotFoundError):
                    inbound.delete_image(self.db, 999999)

    def test_delete_removes_inbound_rows_and_keeps_shared_batch(self):
        first = self._wait_inbound("DEL1")
        second = self._wait_inbound("DEL2")
        result = inbound.inbound_checked(self.db, [first["id"], second["id"]])
        batch_key = result["batch_key"]
        service.delete_order(self.db, first["id"])
        self.assertIsNone(self.db.get(MolecularLibraryOrder, first["id"]))
        self.assertEqual(
            self.db.query(MolecularLibraryInbound).filter_by(order_id=first["id"]).count(),
            0,
        )
        kept = self.db.query(MolecularLibraryInbound).filter_by(order_id=second["id"]).one()
        self.assertEqual(kept.batch_key, batch_key)
        service.delete_order(self.db, second["id"])
        self.assertEqual(
            self.db.query(MolecularLibraryInbound).filter_by(batch_key=batch_key).count(),
            0,
        )

    def test_delete_one_inbound_row_reopens_order_and_allows_another_inbound(self):
        import io
        import tempfile

        from fastapi import UploadFile

        from core.config import get_settings
        from modules.molecular_cell.lnp.location import code_to_index

        first = self._wait_inbound("DELROW1")
        service.save(
            self.db,
            {"id": first["id"], "library_batch_no": "KEEP-1", "library_location": "备注位置"},
        )
        second = self._wait_inbound("DELROW2")
        service.save(self.db, {"id": second["id"], "library_batch_no": "KEEP-2"})
        third = self._wait_inbound("DELROW3")
        service.save(self.db, {"id": third["id"], "library_batch_no": "KEEP-3"})
        result = inbound.inbound_checked(self.db, [first["id"], second["id"], third["id"]])
        batch_key = result["batch_key"]
        listed = next(
            group for group in inbound.list_records(self.db)["groups"] if group["batch_key"] == batch_key
        )
        by_code = {item["library_code"]: item for item in listed["items"]}
        image_key = inbound.library_batch_image_key(batch_key, "KEEP-1")
        other_key = inbound.library_batch_image_key(batch_key, "KEEP-2")

        def upload(name, content):
            return UploadFile(filename=name, file=io.BytesIO(content))

        with tempfile.TemporaryDirectory() as temp_dir:
            with patch.object(get_settings(), "repository_root", temp_dir), patch.object(
                inbound, "decrypt_upload_file_if_available", return_value=False
            ):
                inbound.upload_images(self.db, image_key, [upload("a.png", b"png-a")])
                inbound.upload_images(self.db, other_key, [upload("b.png", b"png-b")])
                inbound.upload_images(self.db, batch_key, [upload("day.png", b"png-day")])
                self.db.expire_all()
                opened = self.db.get(MolecularLibraryOrder, first["id"])
                self.assertEqual(opened.status, service.STATUS_AWAIT_HANDOFF)
                kept_batch = opened.library_batch_no
                kept_location = opened.library_location
                second_fridge = self.db.get(MolecularLibraryOrder, second["id"]).fridge_location
                later_fridge = self.db.get(MolecularLibraryOrder, third["id"]).fridge_location
                removed = inbound.delete_records(self.db, inbound_id=by_code["DELROW1"]["inbound_id"])
                self.assertEqual([item["order_id"] for item in removed["deleted"]], [first["id"]])
                self.assertEqual(removed["skipped"], [])
                self.db.expire_all()
                reopened = self.db.get(MolecularLibraryOrder, first["id"])
                self.assertEqual(
                    self.db.query(MolecularLibraryInbound).filter_by(order_id=first["id"]).count(),
                    0,
                )
                self.assertIsNone(reopened.fridge_location)
                self.assertEqual(reopened.status, service.STATUS_WAIT_INBOUND)
                self.assertEqual(reopened.library_batch_no, kept_batch)
                self.assertEqual(reopened.library_location, kept_location)
                self.assertEqual(
                    self.db.query(MolecularLibraryInboundImage).filter_by(batch_key=image_key).count(),
                    0,
                )
                self.assertEqual(
                    self.db.query(MolecularLibraryInboundImage).filter_by(batch_key=other_key).count(),
                    1,
                )
                self.assertEqual(
                    self.db.query(MolecularLibraryInboundImage).filter_by(batch_key=batch_key).count(),
                    1,
                )
                self.assertEqual(self.db.get(MolecularLibraryOrder, second["id"]).fridge_location, second_fridge)
                self.assertEqual(self.db.get(MolecularLibraryOrder, second["id"]).status, service.STATUS_AWAIT_HANDOFF)
                self.assertEqual(self.db.get(MolecularLibraryOrder, third["id"]).status, service.STATUS_WAIT_INBOUND)
                self.assertEqual(self.db.get(MolecularLibraryOrder, third["id"]).fridge_location, later_fridge)
                self.assertEqual(
                    self.db.query(MolecularLibraryInbound).filter_by(order_id=second["id"]).count(),
                    1,
                )
                again = inbound.inbound_checked(self.db, [first["id"]])
                self.assertEqual(len(again["inbound"]), 1)
                self.assertNotEqual(again["batch_key"], batch_key)
                self.db.expire_all()
                reopened = self.db.get(MolecularLibraryOrder, first["id"])
                self.assertEqual(reopened.status, service.STATUS_WAIT_INBOUND)
                self.assertTrue(reopened.fridge_location)
                self.assertGreater(code_to_index(reopened.fridge_location), code_to_index(later_fridge))
                self.assertEqual(self.db.get(MolecularLibraryOrder, third["id"]).fridge_location, later_fridge)
                self.assertEqual(reopened.library_batch_no, "KEEP-1")
                self.assertEqual(reopened.library_location, "备注位置")

    def test_delete_inbound_row_clears_auto_pooled_bcr_chain_location(self):
        pooled = self._wait_inbound("C718")
        service.save(
            self.db,
            {
                "id": pooled["id"],
                "h_forward_primer_name": "HF",
                "k_forward_primer_name": "KF",
            },
        )
        inbound.inbound_checked(self.db, [pooled["id"]])
        rec = self.db.query(MolecularLibraryInbound).filter_by(order_id=pooled["id"]).one()
        self.db.expire_all()
        self.assertTrue(self.db.get(MolecularLibraryOrder, pooled["id"]).library_location)
        inbound.delete_records(self.db, inbound_id=rec.id)
        self.db.expire_all()
        reopened = self.db.get(MolecularLibraryOrder, pooled["id"])
        self.assertEqual(reopened.status, service.STATUS_WAIT_INBOUND)
        self.assertIsNone(reopened.fridge_location)
        self.assertIsNone(reopened.library_location)
        legacy_codes = [
            item["library_code"]
            for group in inbound.list_records(self.db)["groups"]
            if group["legacy"]
            for item in group["items"]
        ]
        self.assertNotIn("C718", legacy_codes)

    def test_delete_inbound_batch_only_removes_that_key_and_skips_blocked(self):
        import io
        import tempfile

        from fastapi import UploadFile

        from core.config import get_settings

        normal = self._wait_inbound("BATCHOK")
        service.save(self.db, {"id": normal["id"], "library_batch_no": "LOT-OK"})
        cancelled = self._wait_inbound("BATCHNO")
        service.save(self.db, {"id": cancelled["id"], "library_batch_no": "LOT-NO"})
        handed = self._wait_inbound("BATCHHAND")
        service.save(self.db, {"id": handed["id"], "library_batch_no": "LOT-HAND"})
        other = self._wait_inbound("BATCHELSE")
        service.save(self.db, {"id": other["id"], "library_batch_no": "LOT-ELSE"})
        first = inbound.inbound_checked(self.db, [normal["id"], cancelled["id"], handed["id"]])
        second = inbound.inbound_checked(self.db, [other["id"]])
        self.db.expire_all()
        blocked = self.db.get(MolecularLibraryOrder, cancelled["id"])
        blocked_fridge = blocked.fridge_location
        blocked.status = service.STATUS_CANCELLED
        self.db.commit()
        handed_fridge = self.db.get(MolecularLibraryOrder, handed["id"]).fridge_location
        ngs_service.handoff_from_library(self.db, handed["id"])
        image_key = inbound.library_batch_image_key(first["batch_key"], "LOT-OK")
        other_image = inbound.library_batch_image_key(second["batch_key"], "LOT-ELSE")

        def upload(name, content):
            return UploadFile(filename=name, file=io.BytesIO(content))

        with tempfile.TemporaryDirectory() as temp_dir:
            with patch.object(get_settings(), "repository_root", temp_dir), patch.object(
                inbound, "decrypt_upload_file_if_available", return_value=False
            ):
                inbound.upload_images(self.db, image_key, [upload("ok.png", b"png-ok")])
                inbound.upload_images(self.db, first["batch_key"], [upload("day.png", b"png-day")])
                inbound.upload_images(self.db, other_image, [upload("else.png", b"png-else")])
                inbound.upload_images(self.db, second["batch_key"], [upload("day2.png", b"png-day2")])
                self.db.expire_all()
                other_fridge = self.db.get(MolecularLibraryOrder, other["id"]).fridge_location
                other_status = self.db.get(MolecularLibraryOrder, other["id"]).status
                removed = inbound.delete_records(self.db, batch_key=first["batch_key"])
                self.assertEqual({item["order_id"] for item in removed["deleted"]}, {normal["id"]})
                reasons = {item["order_id"]: item["reason"] for item in removed["skipped"]}
                self.assertIn("已取消", reasons[cancelled["id"]])
                self.assertIn("已交接", reasons[handed["id"]])
                self.db.expire_all()
                reopened = self.db.get(MolecularLibraryOrder, normal["id"])
                self.assertIsNone(reopened.fridge_location)
                self.assertEqual(reopened.status, service.STATUS_WAIT_INBOUND)
                self.assertEqual(reopened.library_batch_no, "LOT-OK")
                self.assertEqual(
                    self.db.query(MolecularLibraryInbound).filter_by(order_id=normal["id"]).count(),
                    0,
                )
                self.assertEqual(
                    self.db.query(MolecularLibraryInboundImage).filter_by(batch_key=image_key).count(),
                    0,
                )
                self.assertEqual(
                    self.db.query(MolecularLibraryInboundImage).filter_by(batch_key=first["batch_key"]).count(),
                    1,
                )
                cancelled_row = self.db.get(MolecularLibraryOrder, cancelled["id"])
                self.assertEqual(cancelled_row.status, service.STATUS_CANCELLED)
                self.assertEqual(cancelled_row.fridge_location, blocked_fridge)
                self.assertEqual(
                    self.db.query(MolecularLibraryInbound).filter_by(order_id=cancelled["id"]).count(),
                    1,
                )
                handed_row = self.db.get(MolecularLibraryOrder, handed["id"])
                self.assertEqual(handed_row.fridge_location, handed_fridge)
                self.assertEqual(handed_row.status, service.STATUS_WAIT_INBOUND)
                self.assertEqual(handed_row.library_batch_no, "LOT-HAND")
                self.assertEqual(
                    self.db.query(MolecularLibraryInbound).filter_by(order_id=handed["id"]).count(),
                    1,
                )
                untouched = self.db.get(MolecularLibraryOrder, other["id"])
                self.assertEqual(untouched.fridge_location, other_fridge)
                self.assertEqual(untouched.status, other_status)
                self.assertEqual(untouched.library_batch_no, "LOT-ELSE")
                self.assertEqual(
                    self.db.query(MolecularLibraryInbound).filter_by(batch_key=second["batch_key"]).count(),
                    1,
                )
                self.assertEqual(
                    self.db.query(MolecularLibraryInboundImage).filter_by(batch_key=other_image).count(),
                    1,
                )
                plate_only = frozenset({service.BUILD_PLATE})
                with self.assertRaises(NotFoundError):
                    inbound.delete_records(
                        self.db,
                        inbound_id=self.db.query(MolecularLibraryInbound).filter_by(order_id=other["id"]).one().id,
                        scope=plate_only,
                    )
                self.assertEqual(
                    self.db.query(MolecularLibraryInboundImage).filter_by(batch_key=second["batch_key"]).count(),
                    1,
                )
                wiped = inbound.delete_records(self.db, batch_key=second["batch_key"])
                self.assertEqual([item["order_id"] for item in wiped["deleted"]], [other["id"]])
                self.assertEqual(wiped["skipped"], [])
                self.db.expire_all()
                self.assertEqual(
                    self.db.query(MolecularLibraryInbound).filter_by(batch_key=second["batch_key"]).count(),
                    0,
                )
                self.assertEqual(
                    self.db.query(MolecularLibraryInboundImage).filter_by(batch_key=second["batch_key"]).count(),
                    0,
                )
                self.assertEqual(
                    self.db.query(MolecularLibraryInboundImage).filter_by(batch_key=other_image).count(),
                    0,
                )
                self.assertIsNone(self.db.get(MolecularLibraryOrder, other["id"]).fridge_location)
                self.assertEqual(
                    self.db.get(MolecularLibraryOrder, other["id"]).status,
                    service.STATUS_WAIT_INBOUND,
                )
                self.assertEqual(
                    self.db.query(MolecularLibraryInbound).filter_by(batch_key=first["batch_key"]).count(),
                    2,
                )
                self.assertEqual(self.db.get(MolecularLibraryOrder, cancelled["id"]).fridge_location, blocked_fridge)

    def test_status_can_be_set_explicitly(self):
        saved = service.save(self.db, {"build_type": service.BUILD_PLATE})
        held = service.save(self.db, {"id": saved["id"], "status": service.STATUS_PENDING})
        self.assertEqual(held["status"], service.STATUS_PENDING)
        jumped = service.save(self.db, {"id": saved["id"], "status": service.STATUS_DONE})
        self.assertEqual(jumped["status"], service.STATUS_DONE)

    def test_status_transitions_stamp_dates(self):
        clock = patch.object(service, "today_local", return_value=date(2026, 11, 17))
        clock.start()
        self.addCleanup(clock.stop)
        expected_date = "2026-11-17"
        started = service.save(
            self.db,
            {"build_type": service.BUILD_PLATE, "cdna_location": "C-01"},
        )
        self.assertEqual(started["started_at"], expected_date)
        self.assertIsNone(started["finished_at"])
        dated = service.save(self.db, {"id": started["id"], "started_at": "2020-01-01"})
        self.assertEqual(dated["started_at"], "2020-01-01")
        judged = service.save(
            self.db,
            {"build_type": service.BUILD_PHAGE_DISPLAY, "qc_result": "通过"},
        )
        self.assertIsNone(judged["started_at"])
        self.assertIsNone(judged["finished_at"])
        finished = service.save(self.db, {"id": judged["id"], "library_location": "盒 A1"})
        self.assertIsNone(finished["started_at"])
        self.assertIsNone(finished["finished_at"])
        parked = service.save(
            self.db,
            {"build_type": service.BUILD_PHAGE_NGS, "library_location": "盒 B1"},
        )
        self.assertIsNone(parked["started_at"])
        self.assertEqual(parked["finished_at"], expected_date)

    def test_date_filters_include_exact_start_and_finish_days(self):
        matched = service.save(
            self.db,
            {
                "build_type": service.BUILD_POOLED_BCR,
                "started_at": "2026-01-15",
                "finished_at": "2026-02-20",
            },
        )
        service.save(
            self.db,
            {
                "build_type": service.BUILD_POOLED_BCR,
                "started_at": "2026-01-16",
                "finished_at": "2026-02-21",
            },
        )
        for field, value in (("started_at", "2026-01-15"), ("finished_at", "2026-02-20")):
            with self.subTest(field=field):
                result = service.get_list(
                    self.db,
                    {
                        f"{field}_start": value,
                        f"{field}_end": value,
                        "page": 1,
                        "limit": 20,
                    },
                )
                self.assertEqual([item["id"] for item in result["items"]], [matched["id"]])

    def test_cannot_change_type_after_started(self):
        saved = service.save(self.db, {"build_type": service.BUILD_POOLED_BCR})
        service.save(self.db, {"id": saved["id"], "status": service.STATUS_IN_PROGRESS})
        with self.assertRaisesRegex(ValueError, "仅待处理"):
            service.save(
                self.db,
                {"id": saved["id"], "build_type": service.BUILD_PHAGE_DISPLAY},
            )

    def test_batch_save_updates_all_rows(self):
        first = service.save(self.db, {"build_type": service.BUILD_POOLED_BCR})
        second = service.save(self.db, {"build_type": service.BUILD_PHAGE_DISPLAY})
        result = service.batch_save(
            self.db,
            [
                {"id": first["id"], "remark": "甲", "library_order_id": "LIB-HACK"},
                {"id": second["id"], "remark": "乙"},
            ],
        )
        self.assertEqual([item["remark"] for item in result["items"]], ["甲", "乙"])
        self.assertEqual(result["items"][0]["library_order_id"], first["library_order_id"])

    def test_batch_save_rejects_whole_batch_when_one_row_fails(self):
        first = service.save(self.db, {"build_type": service.BUILD_POOLED_BCR})
        started = service.save(self.db, {"build_type": service.BUILD_POOLED_BCR})
        service.save(self.db, {"id": started["id"], "status": service.STATUS_IN_PROGRESS})
        with self.assertRaisesRegex(ValueError, f"{started['library_order_id']}：仅待处理"):
            service.batch_save(
                self.db,
                [
                    {"id": first["id"], "remark": "不应写入"},
                    {"id": started["id"], "build_type": service.BUILD_PHAGE_DISPLAY},
                ],
            )
        self.db.rollback()
        self.assertIsNone(self.db.get(MolecularLibraryOrder, first["id"]).remark)

    def test_batch_save_requires_unique_existing_ids(self):
        saved = service.save(self.db, {"build_type": service.BUILD_POOLED_BCR})
        with self.assertRaisesRegex(ValueError, "重复"):
            service.batch_save(self.db, [{"id": saved["id"]}, {"id": saved["id"]}])
        with self.assertRaisesRegex(ValueError, service.MISSING_ROW):
            service.batch_save(self.db, [{"id": saved["id"] + 100, "remark": "x"}])
        with self.assertRaisesRegex(ValueError, "ID"):
            service.batch_save(self.db, [{"remark": "x"}])

    def test_expected_conflict_detection_single_and_batch(self):

        first = service.save(
            self.db,
            {"build_type": service.BUILD_POOLED_BCR, "remark": "初版", "qc_on": "2026-03-17"},
        )
        second = service.save(
            self.db,
            {"build_type": service.BUILD_PHAGE_DISPLAY, "remark": "二号"},
        )

        with self.assertRaises(ConflictError):
            service.batch_save(
                self.db,
                [
                    {"id": first["id"], "remark": "不应写入", "_expected": {"remark": "初版"}},
                    {"id": second["id"], "remark": "新版", "_expected": {"remark": "过期"}},
                ],
            )
        self.db.rollback()
        self.assertEqual(self.db.get(MolecularLibraryOrder, first["id"]).remark, "初版")

        updated = service.batch_save(
            self.db,
            [
                {
                    "id": first["id"],
                    "remark": "已改",
                    "_expected": {
                        "remark": " 初版 ",
                        "qc_on": date(2026, 3, 17),
                        "library_order_id": "IGNORED",
                    },
                }
            ],
        )
        self.assertEqual(updated["items"][0]["remark"], "已改")

        with self.assertRaises(ConflictError):
            service.save(
                self.db,
                {"id": first["id"], "remark": "冲突", "_expected": {"remark": "过期"}},
            )
        self.db.rollback()
        plain = service.save(self.db, {"id": first["id"], "remark": "无基线覆盖"})
        self.assertEqual(plain["remark"], "无基线覆盖")


    def test_list_rows_round_trip_as_expected(self):
        service.save(
            self.db,
            {
                "build_type": service.BUILD_POOLED_BCR,
                "plate_nos": ["P2", "P1"],
                "qc_on": "2026/3/17",
                "remark": "第一行\n第二行",
            },
        )
        service.save(self.db, {"build_type": service.BUILD_PHAGE_DISPLAY})
        items = service.get_list(self.db, {})["items"]
        for item in items:
            saved = service.save(self.db, {"id": item["id"], "remark": "单条", "_expected": dict(item)})
            self.assertEqual(saved["remark"], "单条")
        items = service.get_list(self.db, {})["items"]
        saved = service.batch_save(
            self.db,
            [{"id": item["id"], "remark": "批量", "_expected": dict(item)} for item in items],
        )
        self.assertEqual([row["remark"] for row in saved["items"]], ["批量", "批量"])

    def test_export_workbook_contains_backend_headers_and_data(self):
        from openpyxl import load_workbook

        service.save(
            self.db,
            {"build_type": service.BUILD_POOLED_BCR, "library_code": "EXPORT-1", "owner": "张三"},
        )
        output, _ = service.export_list_workbook(self.db, {"library_code": "EXPORT-1"})
        sheet = load_workbook(output, read_only=True).active
        self.assertEqual(
            [cell.value for cell in next(sheet.iter_rows())],
            [label for label, _ in service.EXPORT_COLUMNS],
        )
        row = [cell.value for cell in next(sheet.iter_rows(min_row=2, max_row=2))]
        values = dict(zip((key for _, key in service.EXPORT_COLUMNS), row))
        self.assertEqual(values["library_code"], "EXPORT-1")
        self.assertEqual(values["owner"], "张三")

    def test_export_positive_cell_count_header_follows_single_build_type(self):
        from openpyxl import load_workbook

        service.save(self.db, {"build_type": service.BUILD_PLASMA_NGS, "library_code": "PC-1"})
        service.save(self.db, {"build_type": service.BUILD_PHAGE_DISPLAY, "library_code": "S101"})

        def headers(payload):
            output, _ = service.export_list_workbook(self.db, payload)
            return [cell.value for cell in next(load_workbook(output, read_only=True).active.iter_rows(max_row=1))]

        mixed = headers({})
        self.assertIn("阳性细胞数", mixed)
        self.assertNotIn("浆细胞数量", mixed)
        self.assertNotIn("全细胞数量", mixed)
        plasma = headers({"build_type": service.BUILD_PLASMA_NGS})
        self.assertIn("浆细胞数量", plasma)
        self.assertNotIn("阳性细胞数", plasma)
        phage = headers({"build_type": service.BUILD_PHAGE_DISPLAY})
        self.assertIn("全细胞数量", phage)
        self.assertNotIn("阳性细胞数", phage)
        both = headers({"build_type": [service.BUILD_PLASMA_NGS, service.BUILD_PHAGE_DISPLAY]})
        self.assertIn("阳性细胞数", both)
        self.assertNotIn("浆细胞数量", both)

    def test_export_concentration_headers_follow_single_build_type(self):
        from openpyxl import load_workbook

        service.save(self.db, {"build_type": service.BUILD_POOLED_BCR, "library_code": "H1"})
        service.save(self.db, {"build_type": service.BUILD_POOLED_BARCODE, "library_code": "B1"})

        def headers(payload):
            output, _ = service.export_list_workbook(self.db, payload)
            return [cell.value for cell in next(load_workbook(output, read_only=True).active.iter_rows(max_row=1))]

        mixed = headers({})
        self.assertIn("文库浓度", mixed)
        self.assertIn("cDNA 浓度", mixed)
        self.assertNotIn("cDNA 浓度 ng/ul", mixed)
        bcr = headers({"build_type": service.BUILD_POOLED_BCR})
        self.assertIn("cDNA 浓度 ng/ul", bcr)
        self.assertIn("H 浓度 ng/ul", bcr)
        self.assertIn("K 浓度 ng/ul", bcr)
        self.assertIn("L 浓度 ng/ul", bcr)
        self.assertNotIn("文库浓度", bcr)
        self.assertNotIn("文库浓度 ng/ul", bcr)
        barcode = headers({"build_type": service.BUILD_POOLED_BARCODE})
        self.assertIn("文库浓度 ng/ul", barcode)
        self.assertNotIn("文库浓度", barcode)
        self.assertIn("cDNA 浓度", barcode)
        self.assertNotIn("cDNA 浓度 ng/ul", barcode)

    def test_plate_numbers_are_unique(self):
        saved = service.save(
            self.db,
            {
                "build_type": service.BUILD_PLATE,
                "plate_nos": ["P01", "P02"],
            },
        )
        self.assertEqual(saved["plate_nos"], ["P01", "P02"])
        located = service.save(self.db, {"id": saved["id"], "cdna_location": "C-01"})
        self.assertEqual(located["cdna_location"], "C-01")
        updated = service.save(
            self.db,
            {"id": saved["id"], "plate_nos": ["P01", "P01", "P03"]},
        )
        self.assertEqual(updated["plate_nos"], ["P01", "P03"])

    def test_plate_numbers_are_one_per_line_and_kept_verbatim(self):
        from openpyxl import load_workbook

        saved = service.save(self.db, {
            "build_type": service.BUILD_PLATE,
            "plate_nos": " 20261110-PD1-D-93,94 \r\n\n20261112-PTK7-BC-67.68、69\n20261110-PD1-D-93,94",
        })
        self.assertEqual(saved["plate_nos"], ["20261110-PD1-D-93,94", "20261112-PTK7-BC-67.68、69"])
        output, _ = service.export_list_workbook(self.db, {})
        sheet = load_workbook(output).active
        column = [cell.value for cell in sheet[1]].index("板号") + 1
        self.assertEqual(sheet.cell(row=2, column=column).value, "20261110-PD1-D-93,94\n20261112-PTK7-BC-67.68、69")

    def test_handoff_carries_plate_numbers_line_by_line_to_plate_orders(self):
        row = self._discovery(plate_nos="20261110-PD1-D-93,94\n20261112-PTK7-BC-67.68, 20261112-PTK7-D-69")
        created = service.handoff(self.db, {
            "discovery_workbench_id": row["id"],
            "items": [
                {"build_type": service.BUILD_PLATE, "sample_source": service.SOURCE_BEACON_DAPU},
                {"build_type": service.BUILD_POOLED_BCR, "sample_source": service.SOURCE_DAPU_TUBE},
            ],
        })["items"]
        self.assertEqual(
            {item["build_type"]: item["plate_nos"] for item in created},
            {
                service.BUILD_PLATE: ["20261110-PD1-D-93,94", "20261112-PTK7-BC-67.68, 20261112-PTK7-D-69"],
                service.BUILD_POOLED_BCR: [],
            },
        )

    def test_profile_rejects_wrong_route(self):
        with self.assertRaisesRegex(ValueError, "不匹配"):
            service.save(
                self.db,
                {
                    "build_type": service.BUILD_POOLED_BCR,
                    "sample_source": service.SOURCE_BEACON,
                },
            )

    def test_barcode_stays_only_on_profiles_that_record_it(self):
        saved = service.save(
            self.db,
            {
                "build_type": service.BUILD_PERIPHERAL_BLOOD,
                "index_mode": service.INDEX_DUAL,
                "i7_name": "UDP0205-R",
                "i7_sequence": "AGTCCGAGGA",
                "i5_name": "UDP0055V3-F",
                "i5_sequence": "TGCGCATAGC",
            },
        )
        pooled_barcode = service.save(
            self.db,
            {"id": saved["id"], "build_type": service.BUILD_POOLED_BARCODE},
        )
        self.assertEqual(pooled_barcode["index_mode"], service.INDEX_DUAL)
        self.assertEqual(pooled_barcode["i7_sequence"], "AGTCCGAGGA")
        self.assertEqual(pooled_barcode["i5_sequence"], "TGCGCATAGC")
        for build_type in (
            service.BUILD_PLATE,
            service.BUILD_POOLED_BCR,
            service.BUILD_PLASMA_NGS,
            service.BUILD_PHAGE_DISPLAY,
        ):
            with self.subTest(build_type=build_type):
                cleared = service.save(self.db, {"id": saved["id"], "build_type": build_type})
                self.assertIsNone(cleared["index_mode"])
                self.assertIsNone(cleared["i7_sequence"])
                self.assertIsNone(cleared["i5_sequence"])
                service.save(
                    self.db,
                    {
                        "id": saved["id"],
                        "build_type": service.BUILD_PERIPHERAL_BLOOD,
                        "index_mode": service.INDEX_DUAL,
                        "i7_name": "UDP0205-R",
                        "i7_sequence": "AGTCCGAGGA",
                        "i5_name": "UDP0055V3-F",
                        "i5_sequence": "TGCGCATAGC",
                    },
                )

    def test_phage_profiles_split_locations_and_barcode(self):
        display = service.save(
            self.db,
            {
                "build_type": service.BUILD_PHAGE_DISPLAY,
                "rna_location": "RNA-1",
                "cdna_location": "CDNA-1",
                "index_mode": service.INDEX_I7,
                "i7_name": "I7",
                "i7_sequence": "ACGT",
            },
        )
        self.assertEqual(display["rna_location"], "RNA-1")
        self.assertEqual(display["cdna_location"], "CDNA-1")
        self.assertIsNone(display["index_mode"])
        batched = service.save(
            self.db,
            {"id": display["id"], "library_batch_no": "PH-D-01"},
        )
        self.assertEqual(batched["library_batch_no"], "PH-D-01")
        ngs = service.save(
            self.db,
            {
                "build_type": service.BUILD_PHAGE_NGS,
                "rna_location": "RNA-2",
                "cdna_location": "CDNA-2",
                "library_location": "LIB-2",
                "index_mode": service.INDEX_I7,
                "i7_name": "I7",
                "i7_sequence": "ACGT",
            },
        )
        self.assertIsNone(ngs["rna_location"])
        self.assertIsNone(ngs["cdna_location"])
        self.assertEqual(ngs["library_location"], "LIB-2")
        self.assertEqual(ngs["i7_sequence"], "ACGT")

    def test_plasma_ngs_keeps_locations_and_only_nano_lite(self):
        saved = service.save(
            self.db,
            {
                "build_type": service.BUILD_PLASMA_NGS,
                "sample_source": service.SOURCE_SPLEEN,
                "sample_type": service.SAMPLE_NANO,
                "rna_location": "RNA-P",
                "cdna_location": "CDNA-P",
                "library_location": "LIB-P",
                "index_mode": service.INDEX_I7,
                "i7_name": "I7",
                "i7_sequence": "ACGT",
            },
        )
        self.assertEqual(saved["sample_type"], service.SAMPLE_NANO)
        self.assertEqual(saved["rna_location"], "RNA-P")
        self.assertEqual(saved["cdna_location"], "CDNA-P")
        self.assertEqual(saved["library_location"], "LIB-P")
        self.assertEqual(saved["cell_type"], "浆细胞")
        self.assertIsNone(saved["index_mode"])
        with self.assertRaisesRegex(ValueError, "Nano 或 Lite"):
            service.save(
                self.db,
                {
                    "build_type": service.BUILD_PLASMA_NGS,
                    "sample_type": service.SAMPLE_PHAGE,
                },
            )
        with self.assertRaisesRegex(ValueError, "Nano 或 Lite"):
            service.save(
                self.db,
                {
                    "build_type": service.BUILD_PLASMA_NGS,
                    "sample_type": service.SAMPLE_PHAGE_PLASMID,
                },
            )

    def test_plasma_stats_split_by_sample_type(self):
        service.save(
            self.db,
            {"build_type": service.BUILD_PLASMA_NGS, "sample_type": service.SAMPLE_NANO},
        )
        service.save(
            self.db,
            {"build_type": service.BUILD_PLASMA_NGS, "sample_type": service.SAMPLE_LITE},
        )
        service.save(
            self.db,
            {"build_type": service.BUILD_PLASMA_NGS, "sample_type": service.SAMPLE_LITE},
        )
        result = service.get_list(self.db, {"sample_type": service.SAMPLE_NANO})
        self.assertEqual(result["total"], 1)
        self.assertEqual(result["stats"]["plasma_ngs:nano"], 1)
        self.assertEqual(result["stats"]["plasma_ngs:lite"], 2)
        self.assertEqual(result["stats"][service.BUILD_PLASMA_NGS], 3)

    def test_plasma_handoff_uses_requested_sample_type(self):
        row = self._discovery()
        result = service.handoff(
            self.db,
            {
                "discovery_workbench_id": row["id"],
                "items": [
                    {
                        "build_type": service.BUILD_PLASMA_NGS,
                        "sample_source": service.SOURCE_SPLEEN,
                        "sample_type": service.SAMPLE_LITE,
                    }
                ],
            },
        )
        item = result["items"][0]
        self.assertEqual(item["sample_type"], service.SAMPLE_LITE)
        self.assertEqual(item["instrument_on"], "2026-09-21")
        self.assertEqual(item["positive_cell_count"], "120")
        self.assertEqual(item["cell_type"], "浆细胞")

    def test_plasma_handoff_splits_nano_and_lite_by_cell_bank_group(self):
        row = self._discovery()
        self.db.add_all(
            [
                DiscoveryCellBank(
                    workbench_id=row["id"],
                    discovery_id=row["discovery_id"],
                    cell_kind="浆细胞",
                    mouse_nos="M01,M02",
                    tube_count=2,
                    cell_count="3.2E6",
                    box_location="A01",
                    frozen_on="2026-12-01",
                    remark="RNKO-VLP",
                ),
                DiscoveryCellBank(
                    workbench_id=row["id"],
                    discovery_id=row["discovery_id"],
                    cell_kind="浆细胞",
                    mouse_nos="M03,M04",
                    tube_count=2,
                    cell_count="2.8E6",
                    box_location="A02",
                    remark="RNKO-HIS",
                ),
            ]
        )
        self.db.commit()

        preview = service.list_by_discovery(self.db, discovery_workbench_id=row["id"])
        self.assertEqual(
            [(item["label"], item["cell_count"]) for item in preview["plasma_cell_groups"]],
            [("RNKO-VLP", "3.2E6"), ("RNKO-HIS", "2.8E6")],
        )
        first = preview["plasma_cell_groups"][0]
        self.assertEqual(first["frozen_on"], "2026-12-01")
        self.assertEqual(first["cell_kind"], "浆细胞")
        self.assertEqual(first["remark"], "RNKO-VLP")
        self.assertEqual(first["tube_count"], 2)
        self.assertEqual(first["box_location"], "A01")

        result = service.handoff(
            self.db,
            {
                "discovery_workbench_id": row["id"],
                "items": [
                    {
                        "build_type": service.BUILD_PLASMA_NGS,
                        "sample_source": service.SOURCE_SPLEEN,
                        "sample_type": service.SAMPLE_NANO,
                        "plasma_cell_group_id": preview["plasma_cell_groups"][0]["id"],
                    },
                    {
                        "build_type": service.BUILD_PLASMA_NGS,
                        "sample_source": service.SOURCE_SPLEEN,
                        "sample_type": service.SAMPLE_NANO,
                        "plasma_cell_group_id": preview["plasma_cell_groups"][1]["id"],
                    },
                    {
                        "build_type": service.BUILD_PLASMA_NGS,
                        "sample_source": service.SOURCE_SPLEEN,
                        "sample_type": service.SAMPLE_LITE,
                        "plasma_cell_group_id": preview["plasma_cell_groups"][0]["id"],
                    },
                    {
                        "build_type": service.BUILD_PLASMA_NGS,
                        "sample_source": service.SOURCE_SPLEEN,
                        "sample_type": service.SAMPLE_LITE,
                        "plasma_cell_group_id": preview["plasma_cell_groups"][1]["id"],
                    },
                ],
            },
        )
        self.assertEqual(
            [
                (item["sample_type"], item["remark"], item["group_name"], item["positive_cell_count"])
                for item in result["items"]
            ],
            [
                (service.SAMPLE_NANO, "RNKO-VLP", "RNKO-VLP", "3.2E6"),
                (service.SAMPLE_NANO, "RNKO-HIS", "RNKO-HIS", "2.8E6"),
                (service.SAMPLE_LITE, "RNKO-VLP", "RNKO-VLP", "3.2E6"),
                (service.SAMPLE_LITE, "RNKO-HIS", "RNKO-HIS", "2.8E6"),
            ],
        )

    def test_plasma_handoff_group_name_keeps_slash_and_skips_blank_remark(self):
        row = self._discovery()
        self.db.add_all(
            [
                DiscoveryCellBank(
                    workbench_id=row["id"],
                    discovery_id=row["discovery_id"],
                    cell_kind="浆细胞",
                    mouse_nos="M01",
                    tube_count=1,
                    cell_count="1E4",
                    remark="KLK5 / RL-2",
                ),
                DiscoveryCellBank(
                    workbench_id=row["id"],
                    discovery_id=row["discovery_id"],
                    cell_kind="浆细胞",
                    mouse_nos="M03",
                    tube_count=1,
                    cell_count="3E4",
                    remark=None,
                ),
            ]
        )
        self.db.commit()
        preview = service.list_by_discovery(self.db, discovery_workbench_id=row["id"])
        groups = preview["plasma_cell_groups"]
        result = service.handoff(
            self.db,
            {
                "discovery_workbench_id": row["id"],
                "items": [
                    {
                        "build_type": service.BUILD_PLASMA_NGS,
                        "sample_source": service.SOURCE_SPLEEN,
                        "sample_type": service.SAMPLE_NANO,
                        "plasma_cell_group_id": groups[0]["id"],
                    },
                    {
                        "build_type": service.BUILD_PLASMA_NGS,
                        "sample_source": service.SOURCE_SPLEEN,
                        "sample_type": service.SAMPLE_LITE,
                        "plasma_cell_group_id": groups[1]["id"],
                    },
                    {
                        "build_type": service.BUILD_PLATE,
                        "sample_source": service.SOURCE_BEACON,
                    },
                    {
                        "build_type": service.BUILD_PERIPHERAL_BLOOD,
                        "sample_source": service.SOURCE_RETRO_BLOOD,
                    },
                ],
            },
        )
        items = result["items"]
        self.assertEqual(items[0]["group_name"], "KLK5 / RL-2")
        self.assertEqual(items[0]["remark"], "KLK5 / RL-2")
        self.assertNotEqual(items[0]["group_name"], "RL-2")
        self.assertIsNone(items[1]["group_name"])
        self.assertEqual(items[1]["remark"], "M03")
        self.assertIsNone(items[2]["group_name"])
        self.assertIsNone(items[3]["group_name"])

    def test_catalog_reference_copies_snapshot(self):
        catalog = MolecularPrimerIndexCatalog(
            name="UDP0205-R",
            family="UDP",
            direction="R",
            version="V1",
            short_sequence="AGTCCGAGGA",
            active=True,
        )
        self.db.add(catalog)
        self.db.commit()
        saved = service.save(
            self.db,
            {
                "build_type": service.BUILD_PHAGE_NGS,
                "index_mode": service.INDEX_I7,
                "i7_catalog_id": catalog.id,
            },
        )
        self.assertEqual(saved["i7_name"], "UDP0205-R")
        self.assertEqual(saved["i7_sequence"], "AGTCCGAGGA")

    def test_manual_catalog_name_clears_stale_reference_and_sequence(self):
        catalog = MolecularPrimerIndexCatalog(
            name="UDP0205-R",
            family="UDP",
            direction="R",
            short_sequence="AGTCCGAGGA",
            active=True,
        )
        self.db.add(catalog)
        self.db.commit()
        saved = service.save(
            self.db,
            {
                "build_type": service.BUILD_PHAGE_NGS,
                "index_mode": service.INDEX_I7,
                "i7_catalog_id": catalog.id,
            },
        )
        updated = service.save(
            self.db,
            {"id": saved["id"], "i7_name": "自定义引物"},
        )
        self.assertIsNone(updated["i7_catalog_id"])
        self.assertEqual(updated["i7_name"], "自定义引物")
        self.assertIsNone(updated["i7_sequence"])

    def test_clearing_catalog_id_clears_stale_snapshot(self):
        catalog = MolecularPrimerIndexCatalog(
            name="UDP0205-R",
            family="UDP",
            direction="R",
            short_sequence="AGTCCGAGGA",
            active=True,
        )
        self.db.add(catalog)
        self.db.commit()
        saved = service.save(
            self.db,
            {
                "build_type": service.BUILD_PHAGE_NGS,
                "index_mode": service.INDEX_I7,
                "i7_catalog_id": catalog.id,
            },
        )
        updated = service.save(
            self.db,
            {"id": saved["id"], "i7_catalog_id": None},
        )
        self.assertIsNone(updated["i7_catalog_id"])
        self.assertIsNone(updated["i7_name"])
        self.assertIsNone(updated["i7_sequence"])

    def test_clearing_barcode_mode_clears_index_values(self):
        saved = service.save(
            self.db,
            {
                "build_type": service.BUILD_PHAGE_NGS,
                "index_mode": service.INDEX_DUAL,
                "i7_name": "I7",
                "i7_sequence": "ACGT",
                "i5_name": "I5",
                "i5_sequence": "TGCA",
            },
        )
        updated = service.save(self.db, {"id": saved["id"], "index_mode": None})
        self.assertIsNone(updated["i7_name"])
        self.assertIsNone(updated["i7_sequence"])
        self.assertIsNone(updated["i5_name"])
        self.assertIsNone(updated["i5_sequence"])

    def test_primer_name_without_id_uses_the_active_catalog_row(self):
        catalog = MolecularPrimerIndexCatalog(
            name="UDP0055V3-F",
            family="UDP",
            direction="F",
            short_sequence="TGCGCATAGC",
            active=True,
        )
        self.db.add(catalog)
        self.db.commit()
        saved = service.save(
            self.db,
            {
                "build_type": service.BUILD_POOLED_BARCODE,
                "index_mode": service.INDEX_I5,
                "i5_name": "UDP0055V3-F",
            },
        )
        self.assertEqual(saved["i5_catalog_id"], catalog.id)
        self.assertEqual(saved["i5_name"], "UDP0055V3-F")
        self.assertEqual(saved["i5_sequence"], "TGCGCATAGC")
        pooled = service.save(
            self.db,
            {
                "build_type": service.BUILD_POOLED_BCR,
                "h_forward_primer_name": "UDP0055V3-F",
            },
        )
        self.assertEqual(pooled["h_forward_primer_id"], catalog.id)
        self.assertEqual(pooled["h_forward_primer_name"], "UDP0055V3-F")

    def test_concentrations_keep_experimentalist_text(self):
        saved = service.save(
            self.db,
            {
                "build_type": service.BUILD_POOLED_BCR,
                "cdna_concentration": "约12.5 ng/uL",
                "library_concentration": "ND",
                "h_primer_concentration": "10x",
            },
        )
        self.assertEqual(saved["cdna_concentration"], "约12.5 ng/uL")
        self.assertEqual(saved["library_concentration"], "ND")
        self.assertEqual(saved["h_primer_concentration"], "10x")

    def test_cell_count_and_fragment_keep_line_breaks(self):
        saved = service.save(
            self.db,
            {
                "build_type": service.BUILD_POOLED_BCR,
                "positive_cell_count": "约120\n>100",
                "fragment_size_bp": "450\n380",
            },
        )
        self.assertEqual(saved["positive_cell_count"], "约120\n>100")
        self.assertEqual(saved["fragment_size_bp"], "450\n380")
        with self.assertRaisesRegex(ValueError, "不能超过 64"):
            service.save(self.db, {"id": saved["id"], "fragment_size_bp": "1" * 65})
        long_count = "\n".join(f"达普打管-{i}:8.6E3" for i in range(1, 16))
        self.assertEqual(service.save(self.db, {"id": saved["id"], "positive_cell_count": long_count})["positive_cell_count"], long_count)
        with self.assertRaisesRegex(ValueError, "不能超过 1000"):
            service.save(self.db, {"id": saved["id"], "positive_cell_count": "1" * 1001})

    def test_target_forms_stay_a_single_choice(self):
        saved = service.save(self.db, {"build_type": service.BUILD_PHAGE_DISPLAY, "target_forms": "分泌"})
        self.assertEqual(saved["target_forms"], "分泌")
        with self.assertRaisesRegex(ValueError, "只能选一个"):
            service.save(self.db, {"id": saved["id"], "target_forms": ["分泌", "多穿"]})
        self.db.rollback()
        with self.assertRaisesRegex(ValueError, "靶点形式不在允许的选项中"):
            service.save(self.db, {"build_type": service.BUILD_PHAGE_DISPLAY, "target_forms": ["膜蛋白"]})

    def test_pooled_bcr_uses_forward_and_reverse_primer_pairs(self):
        forward = MolecularPrimerIndexCatalog(
            name="UDP0055V3-F",
            family="UDP",
            direction="F",
            short_sequence="TGCGCATAGC",
            active=True,
        )
        reverse = MolecularPrimerIndexCatalog(
            name="UDP0205-R",
            family="UDP",
            direction="R",
            short_sequence="AGTCCGAGGA",
            active=True,
        )
        self.db.add_all([forward, reverse])
        self.db.commit()
        saved = service.save(
            self.db,
            {
                "build_type": service.BUILD_POOLED_BCR,
                "cell_type": "浆细胞",
                "h_forward_primer_id": forward.id,
                "h_reverse_primer_id": reverse.id,
                "h_primer_concentration": "2.5",
            },
        )
        self.assertEqual(saved["h_forward_primer_name"], "UDP0055V3-F")
        self.assertEqual(saved["h_reverse_primer_name"], "UDP0205-R")
        self.assertEqual(saved["h_primer_concentration"], "2.5")

    def test_group_name_saved_on_six_builds_and_cleared_elsewhere(self):
        kept_types = (
            (service.BUILD_POOLED_BCR, None, "BCR-GN"),
            (service.BUILD_POOLED_BARCODE, None, "BC-GN"),
            (service.BUILD_PLASMA_NGS, service.SAMPLE_NANO, "NANO-GN"),
            (service.BUILD_PLASMA_NGS, service.SAMPLE_LITE, "LITE-GN"),
            (service.BUILD_PHAGE_DISPLAY, None, "S201"),
            (service.BUILD_PHAGE_NGS, service.SAMPLE_PHAGE, "PNGS-GN"),
        )
        first_id = None
        for build_type, sample_type, code in kept_types:
            saved = service.save(
                self.db,
                {
                    "build_type": build_type,
                    "sample_type": sample_type,
                    "library_code": code,
                    "group_name": "RNKO-1",
                    "remark": "备注不动",
                },
            )
            self.assertEqual(saved["group_name"], "RNKO-1")
            self.assertEqual(saved["remark"], "备注不动")
            if first_id is None:
                first_id = saved["id"]
        renamed = service.save(self.db, {"id": first_id, "group_name": "RNKO-2"})
        self.assertEqual(renamed["group_name"], "RNKO-2")
        self.assertEqual(renamed["remark"], "备注不动")
        for build_type, remark in (
            (service.BUILD_PLATE, "板备注"),
            (service.BUILD_PERIPHERAL_BLOOD, "血备注"),
        ):
            cleared = service.save(
                self.db,
                {"build_type": build_type, "group_name": "不应留下", "remark": remark},
            )
            self.assertIsNone(cleared["group_name"])
            self.assertEqual(cleared["remark"], remark)
        typed = self.db.get(MolecularLibraryOrder, first_id)
        typed.status = service.STATUS_PENDING
        self.db.commit()
        switched = service.save(self.db, {"id": first_id, "build_type": service.BUILD_PLATE})
        self.assertIsNone(switched["group_name"])
        self.assertEqual(switched["remark"], "备注不动")

    def test_mouse_nos_saved_on_plate_and_cleared_elsewhere(self):
        text = "RN-FC：1、2\n抗原类型：3、4"
        saved = service.save(
            self.db,
            {
                "build_type": service.BUILD_PLATE,
                "mouse_nos": text,
                "remark": "板备注",
                "group_name": "不应留下",
            },
        )
        self.assertEqual(saved["mouse_nos"], text)
        self.assertEqual(saved["remark"], "板备注")
        self.assertIsNone(saved["group_name"])
        for build_type, sample_type in (
            (service.BUILD_POOLED_BCR, None),
            (service.BUILD_POOLED_BARCODE, None),
            (service.BUILD_PLASMA_NGS, service.SAMPLE_NANO),
            (service.BUILD_PLASMA_NGS, service.SAMPLE_LITE),
            (service.BUILD_PHAGE_DISPLAY, None),
            (service.BUILD_PHAGE_NGS, None),
            (service.BUILD_PERIPHERAL_BLOOD, None),
        ):
            cleared = service.save(
                self.db,
                {"build_type": build_type, "sample_type": sample_type, "mouse_nos": text, "remark": "备注留着"},
            )
            self.assertIsNone(cleared["mouse_nos"])
            self.assertEqual(cleared["remark"], "备注留着")
        switched = service.save(self.db, {"id": saved["id"], "build_type": service.BUILD_POOLED_BCR})
        self.assertIsNone(switched["mouse_nos"])
        self.assertEqual(switched["remark"], "板备注")

    def test_plate_handoff_copies_mouse_nos_verbatim_and_keeps_breaks(self):
        text = "RN-FC：1、2\nFC：3、4"
        row = self._discovery(mouse_nos=text)
        created = service.handoff(
            self.db,
            {
                "discovery_workbench_id": row["id"],
                "items": [
                    {"build_type": service.BUILD_PLATE, "sample_source": service.SOURCE_BEACON_DAPU},
                    {"build_type": service.BUILD_POOLED_BCR, "sample_source": service.SOURCE_DAPU_TUBE},
                    {"build_type": service.BUILD_POOLED_BARCODE, "sample_source": service.SOURCE_DAPU_TUBE},
                    {
                        "build_type": service.BUILD_PLASMA_NGS,
                        "sample_source": service.SOURCE_SPLEEN,
                        "sample_type": service.SAMPLE_NANO,
                    },
                    {"build_type": service.BUILD_PHAGE_DISPLAY, "sample_source": service.SOURCE_DIRECT},
                    {"build_type": service.BUILD_PHAGE_NGS, "sample_source": service.SOURCE_PHAGE_PANNING},
                    {
                        "build_type": service.BUILD_PERIPHERAL_BLOOD,
                        "sample_source": service.SOURCE_RETRO_BLOOD,
                    },
                ],
            },
        )["items"]
        by_type = {item["build_type"]: item for item in created}
        plate = by_type[service.BUILD_PLATE]
        self.assertEqual(plate["mouse_nos"], text)
        self.assertNotIn(text, plate["remark"] or "")
        self.assertIsNone(plate["group_name"])
        for build_type, item in by_type.items():
            if build_type != service.BUILD_PLATE:
                self.assertIsNone(item["mouse_nos"])
        stored = self.db.get(DiscoveryWorkbench, row["id"])
        stored.mouse_nos = "鼠\n" + ("号" * 1005)
        self.db.commit()
        truncated = service.handoff(
            self.db,
            {
                "discovery_workbench_id": row["id"],
                "items": [
                    {"build_type": service.BUILD_PLATE, "sample_source": service.SOURCE_BEACON},
                ],
            },
        )["items"][0]
        self.assertEqual(truncated["mouse_nos"], ("鼠\n" + ("号" * 1005))[:1000])
        self.assertIn("\n", truncated["mouse_nos"])
        self.assertIsNone(truncated["remark"])
        self.assertIsNone(truncated["group_name"])

    def test_pooled_bcr_drops_cell_type_and_keeps_fragment_size(self):
        saved = service.save(
            self.db,
            {
                "build_type": service.BUILD_POOLED_BCR,
                "cell_type": "浆细胞",
                "fragment_size_bp": 450,
                "library_concentration": "12.5",
            },
        )
        self.assertIsNone(saved["cell_type"])
        self.assertEqual(saved["fragment_size_bp"], "450")
        self.assertEqual(saved["library_concentration"], "12.5")
        cleared = service.save(
            self.db,
            {"id": saved["id"], "build_type": service.BUILD_PLATE, "library_concentration": "1"},
        )
        self.assertIsNone(cleared["library_concentration"])

    def test_plasma_defaults_cell_type_and_rejects_unknown(self):
        saved = service.save(self.db, {"build_type": service.BUILD_PLASMA_NGS})
        self.assertEqual(saved["cell_type"], "浆细胞")
        with self.assertRaisesRegex(ValueError, "细胞类型"):
            service.save(
                self.db,
                {
                    "id": saved["id"],
                    "cell_type": "未知类型",
                },
            )

    def test_phage_display_cell_type_uses_the_three_options(self):
        saved = service.save(
            self.db,
            {"build_type": service.BUILD_PHAGE_DISPLAY, "cell_type": "全细胞"},
        )
        self.assertEqual(saved["cell_type"], "全细胞")
        cleared = service.save(self.db, {"id": saved["id"], "cell_type": ""})
        self.assertIsNone(cleared["cell_type"])
        with self.assertRaisesRegex(ValueError, "细胞类型"):
            service.save(self.db, {"id": saved["id"], "cell_type": "未知类型"})

    def test_handoff_requires_source_date_for_discovery_profiles(self):
        row = self._discovery(harvest_date="")
        with self.assertRaisesRegex(ValueError, "将作为上机日期"):
            service.handoff(
                self.db,
                {
                    "discovery_workbench_id": row["id"],
                    "items": [
                        {
                            "build_type": service.BUILD_POOLED_BCR,
                            "sample_source": service.SOURCE_DAPU_TUBE,
                        }
                    ],
                },
            )

    def test_handoff_requires_explicit_sample_source(self):
        row = self._discovery()
        with self.assertRaisesRegex(ValueError, "样品来源"):
            service.handoff(
                self.db,
                {
                    "discovery_workbench_id": row["id"],
                    "items": [{"build_type": service.BUILD_PLATE}],
                },
            )

    def test_normal_handoff_copies_snapshot_and_updates_status(self):
        row = self._discovery()
        result = service.handoff(
            self.db,
            {
                "discovery_workbench_id": row["id"],
                "items": [
                    {
                        "build_type": service.BUILD_POOLED_BCR,
                        "sample_source": service.SOURCE_DAPU_TUBE,
                    }
                ],
            },
        )
        item = result["items"][0]
        self.assertEqual(item["source_discovery_id"], row["discovery_id"])
        self.assertEqual(item["source_project_code"], "P1")
        self.assertEqual(item["study_type"], "抗体发现")
        self.assertEqual(item["mouse_strain"], "RN")
        self.assertEqual(item["sample_type"], service.SAMPLE_NANO)
        self.assertEqual(item["positive_cell_count"], "120")
        self.assertEqual(item["instrument_on"], "2026-09-21")
        self.assertIsNone(item["owner"])
        self.assertEqual(result["discovery_status"], service.DISCOVERY_WAIT_LIBRARY)

    def test_phage_display_handoff_updates_discovery_status(self):
        self.db.add(Target(external_id=1, snum="T1", name="PD1", structural_properties="Secreted"))
        self.db.commit()
        row = self._discovery()
        result = service.handoff(
            self.db,
            {
                "discovery_workbench_id": row["id"],
                "items": [
                    {
                        "build_type": service.BUILD_PHAGE_DISPLAY,
                        "sample_source": service.SOURCE_DIRECT,
                    }
                ],
            },
        )
        self.assertEqual(result["discovery_status"], service.DISCOVERY_WAIT_PHAGE)
        item = result["items"][0]
        phage = self.db.query(DiscoveryPhageSource).one()
        self.assertEqual(phage.source_library_order_id, item["library_order_id"])
        self.assertEqual(
            {key: getattr(phage, key) for key in ("project_code", "target_name", "target_type", "pm", "mouse_strain", "harvest_date") if getattr(phage, key)},
            {
                "project_code": "P1", "target_name": "PD1", "target_type": "分泌型",
                "pm": "张三", "mouse_strain": "RN", "harvest_date": "2026-09-21",
            },
        )
        self.assertEqual(self.db.query(DiscoveryPhage).count(), 0)
        self.assertIsNone(item["positive_cell_count"])
        self.assertIsNone(item["group_name"])
        self.assertIsNone(item["remark"])

    def test_only_display_orders_create_phage_and_receive_their_own_backfill(self):
        row = self._discovery()
        payload = {
            "discovery_workbench_id": row["id"],
            "items": [{"build_type": service.BUILD_PHAGE_NGS, "sample_source": service.SOURCE_PHAGE_PANNING}],
        }
        self.assertEqual(service.handoff(self.db, payload)["phage_created_count"], 0)
        self.assertEqual(self.db.query(DiscoveryPhageSource).count(), 0)
        payload["items"] = [{"build_type": service.BUILD_PHAGE_DISPLAY, "sample_source": service.SOURCE_DIRECT}]
        for _ in range(2):
            result = service.handoff(self.db, payload, created_by="工作台交接人")
            self.assertEqual(result["phage_created_count"], 1)
        first, second = self.db.query(DiscoveryPhageSource).order_by(DiscoveryPhageSource.id).all()
        order = self.db.get(MolecularLibraryOrder, result["items"][0]["id"])
        order.library_code = "S520"
        order.effective_library_size = "登记值"
        order.received_on = date(2026, 12, 1)
        self.db.commit()
        with self.assertRaisesRegex(ValueError, "下游还没开通"):
            ngs_service.handoff_from_library(self.db, order.id, preview=True)
        with self.assertRaisesRegex(ValueError, "下游还没开通"):
            ngs_service.handoff_from_library(self.db, order.id)
        self.assertEqual(second.created_by, "工作台交接人")
        self.assertEqual(self.db.query(DiscoveryPhageLibrary).count(), 0)
        self.assertEqual(self.db.query(DiscoveryPhageSource).count(), 2)
        self.assertEqual(self.db.query(DiscoveryPhage).count(), 0)
        self.assertNotEqual(order.status, service.STATUS_DONE)

    def test_single_cell_plate_handoff_sets_discovery_status(self):
        sources = (
            service.SOURCE_DAPU_PLATE,
            service.SOURCE_BEACON,
            service.SOURCE_BEACON_DAPU,
        )
        for source in sources:
            with self.subTest(source=source):
                row = self._discovery(project_code=f"P-{source}")
                result = service.handoff(
                    self.db,
                    {
                        "discovery_workbench_id": row["id"],
                        "items": [
                            {
                                "build_type": service.BUILD_PLATE,
                                "sample_source": source,
                            }
                        ],
                    },
                )
                self.assertEqual(result["discovery_status"], service.DISCOVERY_SINGLE_CELL)

    def test_mixed_or_other_handoff_does_not_set_single_cell(self):
        row = self._discovery()
        mixed = service.handoff(
            self.db,
            {
                "discovery_workbench_id": row["id"],
                "items": [
                    {
                        "build_type": service.BUILD_PLATE,
                        "sample_source": service.SOURCE_DAPU_PLATE,
                    },
                    {
                        "build_type": service.BUILD_POOLED_BCR,
                        "sample_source": service.SOURCE_DAPU_TUBE,
                    },
                ],
            },
        )
        self.assertEqual(mixed["discovery_status"], service.DISCOVERY_WAIT_LIBRARY)
        phage_row = self._discovery(project_code="P-phage")
        phage = service.handoff(
            self.db,
            {
                "discovery_workbench_id": phage_row["id"],
                "items": [
                    {
                        "build_type": service.BUILD_PLATE,
                        "sample_source": service.SOURCE_BEACON,
                    },
                    {
                        "build_type": service.BUILD_PHAGE_DISPLAY,
                        "sample_source": service.SOURCE_DIRECT,
                    },
                ],
            },
        )
        self.assertEqual(phage["discovery_status"], service.DISCOVERY_WAIT_PHAGE)

    def test_single_cell_handoff_keeps_existing_discovery_status(self):
        for status in (
            service.DISCOVERY_WAIT_LIBRARY,
            service.DISCOVERY_WAIT_PHAGE,
            service.DISCOVERY_WAIT_SEQ,
            service.DISCOVERY_SINGLE_CELL,
        ):
            with self.subTest(status=status):
                row = self._discovery(project_code=f"P-{status}", status=status)
                result = service.handoff(
                    self.db,
                    {
                        "discovery_workbench_id": row["id"],
                        "items": [
                            {
                                "build_type": service.BUILD_PLATE,
                                "sample_source": service.SOURCE_DAPU_PLATE,
                            }
                        ],
                    },
                )
                self.assertEqual(result["discovery_status"], status)

    def test_phage_display_keeps_whole_cell_count(self):
        saved = service.save(
            self.db,
            {"build_type": service.BUILD_PHAGE_DISPLAY, "positive_cell_count": "1E9"},
        )
        self.assertEqual(saved["positive_cell_count"], "1E9")

    def test_phage_handoff_uses_whole_cell_count_and_full_remark(self):
        row = self._discovery()
        self.db.add_all([
            DiscoveryCellBank(
                workbench_id=row["id"],
                discovery_id=row["discovery_id"],
                cell_kind="浆细胞",
                cell_count="4.2E8",
                remark="KLK5 / RL-1",
            ),
            DiscoveryCellBank(
                workbench_id=row["id"],
                discovery_id=row["discovery_id"],
                cell_kind="全细胞",
                cell_count="1E9",
                remark="KLK5 / RMB/C",
            ),
            DiscoveryCellBank(
                workbench_id=row["id"],
                discovery_id=row["discovery_id"],
                cell_kind="全细胞",
                mouse_nos="M09",
                cell_count="2E8",
            ),
        ])
        self.db.commit()
        preview = service.list_by_discovery(self.db, discovery_workbench_id=row["id"])
        self.assertEqual(
            [(item["label"], item["cell_count"]) for item in preview["whole_cell_groups"]],
            [("KLK5 / RMB/C", "1E9"), ("M09", "2E8")],
        )
        plasma = preview["plasma_cell_groups"][0]
        whole = preview["whole_cell_groups"]
        result = service.handoff(
            self.db,
            {
                "discovery_workbench_id": row["id"],
                "items": [
                    {
                        "build_type": service.BUILD_POOLED_BCR,
                        "sample_source": service.SOURCE_DAPU_TUBE,
                    },
                    {
                        "build_type": service.BUILD_PLASMA_NGS,
                        "sample_source": service.SOURCE_SPLEEN,
                        "sample_type": service.SAMPLE_NANO,
                        "plasma_cell_group_id": plasma["id"],
                    },
                    {
                        "build_type": service.BUILD_PHAGE_DISPLAY,
                        "sample_source": service.SOURCE_DIRECT,
                        "whole_cell_group_id": whole[0]["id"],
                    },
                    {
                        "build_type": service.BUILD_PHAGE_DISPLAY,
                        "sample_source": service.SOURCE_DIRECT,
                        "whole_cell_group_id": whole[1]["id"],
                    },
                    {
                        "build_type": service.BUILD_PHAGE_DISPLAY,
                        "sample_source": service.SOURCE_DIRECT,
                    },
                ],
            },
        )
        self.assertEqual(
            [
                (item["build_type"], item["positive_cell_count"], item["group_name"], item["remark"])
                for item in result["items"]
            ],
            [
                (service.BUILD_POOLED_BCR, "120", None, None),
                (service.BUILD_PLASMA_NGS, "4.2E8", "KLK5 / RL-1", "KLK5 / RL-1"),
                (service.BUILD_PHAGE_DISPLAY, "1E9", "KLK5 / RMB/C", "KLK5 / RMB/C"),
                (service.BUILD_PHAGE_DISPLAY, "2E8", None, None),
                (service.BUILD_PHAGE_DISPLAY, None, None, None),
            ],
        )
        self.assertCountEqual(
            [record.source_library_order_id for record in self.db.query(DiscoveryPhageSource)],
            [item["library_order_id"] for item in result["items"] if item["build_type"] == service.BUILD_PHAGE_DISPLAY],
        )
        stored = self.db.get(DiscoveryCellBank, whole[0]["id"])
        self.assertEqual(stored.remark, "KLK5 / RMB/C")
        with self.assertRaisesRegex(ValueError, "全细胞交接组别"):
            service.handoff(
                self.db,
                {
                    "discovery_workbench_id": row["id"],
                    "items": [{
                        "build_type": service.BUILD_PHAGE_DISPLAY,
                        "sample_source": service.SOURCE_DIRECT,
                        "whole_cell_group_id": plasma["id"],
                    }],
                },
            )

    def test_phage_handoff_without_group_uses_the_only_whole_cell(self):
        row = self._discovery()
        self.db.add_all([
            DiscoveryCellBank(
                workbench_id=row["id"],
                discovery_id=row["discovery_id"],
                cell_kind="浆细胞",
                cell_count="4.2E8",
                remark="浆细胞备注不带",
            ),
            DiscoveryCellBank(
                workbench_id=row["id"],
                discovery_id=row["discovery_id"],
                cell_kind="全细胞",
                cell_count="3.5E8",
                remark="KLK5 / RMB/C",
            ),
        ])
        self.db.commit()
        item = service.handoff(
            self.db,
            {
                "discovery_workbench_id": row["id"],
                "items": [{
                    "build_type": service.BUILD_PHAGE_DISPLAY,
                    "sample_source": service.SOURCE_DIRECT,
                }],
            },
        )["items"][0]
        self.assertEqual(item["positive_cell_count"], "3.5E8")
        self.assertIsNone(item["group_name"])
        self.assertIsNone(item["remark"])
        plasma_only = self._discovery(experiment_id="E2")
        self.db.add(
            DiscoveryCellBank(
                workbench_id=plasma_only["id"],
                discovery_id=plasma_only["discovery_id"],
                cell_kind="浆细胞",
                cell_count="4.2E8",
                remark="只有浆细胞",
            )
        )
        self.db.commit()
        skipped = service.handoff(
            self.db,
            {
                "discovery_workbench_id": plasma_only["id"],
                "items": [{
                    "build_type": service.BUILD_PHAGE_DISPLAY,
                    "sample_source": service.SOURCE_DIRECT,
                }],
            },
        )["items"][0]
        self.assertIsNone(skipped["positive_cell_count"])
        self.assertIsNone(skipped["group_name"])
        self.assertIsNone(skipped["remark"])

    def test_phage_handoff_keeps_count_already_on_the_item(self):
        row = self._discovery()
        group = DiscoveryCellBank(
            workbench_id=row["id"],
            discovery_id=row["discovery_id"],
            cell_kind="全细胞",
            cell_count="3.5E8",
            remark="KLK5 / RMB/C",
        )
        self.db.add(group)
        self.db.commit()
        kept, named = service.handoff(
            self.db,
            {
                "discovery_workbench_id": row["id"],
                "items": [
                    {
                        "build_type": service.BUILD_PHAGE_DISPLAY,
                        "sample_source": service.SOURCE_DIRECT,
                        "positive_cell_count": "已填的9E8",
                    },
                    {
                        "build_type": service.BUILD_PHAGE_DISPLAY,
                        "sample_source": service.SOURCE_DIRECT,
                        "whole_cell_group_id": group.id,
                        "positive_cell_count": "已填的9E8",
                    },
                ],
            },
        )["items"]
        self.assertEqual(kept["positive_cell_count"], "已填的9E8")
        self.assertIsNone(kept["group_name"])
        self.assertIsNone(kept["remark"])
        self.assertEqual(named["positive_cell_count"], "已填的9E8")
        self.assertEqual(named["group_name"], "KLK5 / RMB/C")
        self.assertEqual(named["remark"], "KLK5 / RMB/C")

    def test_plasma_direct_handoff_writes_full_remark_to_group_name(self):
        row = self._discovery()
        self.db.add_all(
            [
                DiscoveryCellBank(
                    workbench_id=row["id"],
                    discovery_id=row["discovery_id"],
                    cell_kind="浆细胞",
                    mouse_nos="M01",
                    tube_count=1,
                    cell_count="4.2E8",
                    remark="KLK5 / RL-2",
                ),
                DiscoveryCellBank(
                    workbench_id=row["id"],
                    discovery_id=row["discovery_id"],
                    cell_kind="浆细胞",
                    mouse_nos="M03",
                    tube_count=1,
                    cell_count="1E4",
                    remark=None,
                ),
            ]
        )
        self.db.commit()
        groups = service.list_by_discovery(
            self.db, discovery_workbench_id=row["id"]
        )["plasma_cell_groups"]
        result = service.handoff(
            self.db,
            {
                "discovery_workbench_id": row["id"],
                "items": [
                    {
                        "build_type": service.BUILD_POOLED_BARCODE,
                        "sample_source": service.SOURCE_PLASMA_DIRECT,
                        "plasma_cell_group_id": groups[0]["id"],
                    },
                    {
                        "build_type": service.BUILD_POOLED_BARCODE,
                        "sample_source": service.SOURCE_PLASMA_DIRECT,
                        "plasma_cell_group_id": groups[1]["id"],
                    },
                    {
                        "build_type": service.BUILD_POOLED_BCR,
                        "sample_source": service.SOURCE_DAPU_TUBE,
                    },
                    {
                        "build_type": service.BUILD_POOLED_BARCODE,
                        "sample_source": service.SOURCE_DAPU_TUBE,
                        "plasma_cell_group_id": groups[0]["id"],
                    },
                ],
            },
        )
        items = result["items"]
        self.assertEqual(items[0]["build_type"], service.BUILD_POOLED_BARCODE)
        self.assertEqual(items[0]["sample_source"], service.SOURCE_PLASMA_DIRECT)
        self.assertEqual(items[0]["group_name"], "KLK5 / RL-2")
        self.assertEqual(items[0]["remark"], "KLK5 / RL-2")
        self.assertNotEqual(items[0]["group_name"], "RL-2")
        self.assertEqual(items[0]["positive_cell_count"], "120")
        self.assertIsNone(items[1]["group_name"])
        self.assertEqual(items[1]["remark"], "M03")
        self.assertEqual(items[1]["positive_cell_count"], "120")
        self.assertIsNone(items[2]["group_name"])
        self.assertIsNone(items[2]["remark"])
        self.assertIsNone(items[3]["group_name"])
        self.assertIsNone(items[3]["remark"])
        self.assertEqual(items[3]["sample_source"], service.SOURCE_DAPU_TUBE)

    def test_plasma_direct_handoff_sets_sample_source_and_type(self):
        row = self._discovery()
        item = service.handoff(
            self.db,
            {
                "discovery_workbench_id": row["id"],
                "items": [
                    {
                        "build_type": service.BUILD_POOLED_BARCODE,
                        "sample_source": service.SOURCE_PLASMA_DIRECT,
                    }
                ],
            },
        )["items"][0]
        self.assertEqual(
            (item["sample_source"], item["sample_type"]),
            (service.SOURCE_PLASMA_DIRECT, service.SAMPLE_NANO),
        )

    def test_whole_cell_direct_handoff_writes_full_remark_to_group_name(self):
        row = self._discovery()
        self.db.add_all(
            [
                DiscoveryCellBank(
                    workbench_id=row["id"],
                    discovery_id=row["discovery_id"],
                    cell_kind="全细胞",
                    mouse_nos="M01",
                    tube_count=1,
                    cell_count="5E8",
                    remark="KLK5 / RN-1",
                ),
                DiscoveryCellBank(
                    workbench_id=row["id"],
                    discovery_id=row["discovery_id"],
                    cell_kind="全细胞",
                    mouse_nos="M03",
                    tube_count=1,
                    cell_count="3.5E8",
                    remark=None,
                ),
            ]
        )
        self.db.commit()
        groups = service.list_by_discovery(
            self.db, discovery_workbench_id=row["id"]
        )["whole_cell_groups"]
        result = service.handoff(
            self.db,
            {
                "discovery_workbench_id": row["id"],
                "items": [
                    {
                        "build_type": service.BUILD_POOLED_BARCODE,
                        "sample_source": service.SOURCE_WHOLE_CELL_DIRECT,
                        "whole_cell_group_id": groups[0]["id"],
                    },
                    {
                        "build_type": service.BUILD_POOLED_BARCODE,
                        "sample_source": service.SOURCE_WHOLE_CELL_DIRECT,
                        "whole_cell_group_id": groups[1]["id"],
                    },
                    {
                        "build_type": service.BUILD_POOLED_BARCODE,
                        "sample_source": service.SOURCE_DAPU_TUBE,
                        "whole_cell_group_id": groups[0]["id"],
                    },
                ],
            },
        )
        items = result["items"]
        self.assertEqual(items[0]["build_type"], service.BUILD_POOLED_BARCODE)
        self.assertEqual(items[0]["sample_source"], service.SOURCE_WHOLE_CELL_DIRECT)
        self.assertEqual(items[0]["sample_type"], service.SAMPLE_NANO)
        self.assertEqual(items[0]["group_name"], "KLK5 / RN-1")
        self.assertEqual(items[0]["remark"], "KLK5 / RN-1")
        self.assertNotEqual(items[0]["group_name"], "RN-1")
        self.assertEqual(items[0]["positive_cell_count"], "120")
        self.assertIsNone(items[1]["group_name"])
        self.assertEqual(items[1]["remark"], "M03")
        self.assertEqual(items[1]["positive_cell_count"], "120")
        self.assertIsNone(items[2]["group_name"])
        self.assertIsNone(items[2]["remark"])
        self.assertEqual(items[2]["sample_source"], service.SOURCE_DAPU_TUBE)

    def test_whole_cell_direct_handoff_without_groups_keeps_discovery_count(self):
        row = self._discovery()
        item = service.handoff(
            self.db,
            {
                "discovery_workbench_id": row["id"],
                "items": [
                    {
                        "build_type": service.BUILD_POOLED_BARCODE,
                        "sample_source": service.SOURCE_WHOLE_CELL_DIRECT,
                    }
                ],
            },
        )["items"][0]
        self.assertEqual(item["sample_source"], service.SOURCE_WHOLE_CELL_DIRECT)
        self.assertEqual(item["sample_type"], service.SAMPLE_NANO)
        self.assertEqual(item["positive_cell_count"], "120")
        self.assertIsNone(item["group_name"])

    def test_external_sample_handoff_skips_harvest_date_and_groups(self):
        row = self._discovery(harvest_date="", mouse_strain="RL")
        item = service.handoff(
            self.db,
            {
                "discovery_workbench_id": row["id"],
                "items": [
                    {
                        "build_type": service.BUILD_POOLED_BARCODE,
                        "sample_source": service.SOURCE_EXTERNAL_SAMPLE,
                    }
                ],
            },
        )["items"][0]
        self.assertEqual(item["build_type"], service.BUILD_POOLED_BARCODE)
        self.assertEqual(item["sample_source"], service.SOURCE_EXTERNAL_SAMPLE)
        self.assertEqual(item["sample_type"], service.SAMPLE_LITE)
        self.assertIsNone(item["instrument_on"])
        self.assertEqual(item["positive_cell_count"], "120")
        self.assertIsNone(item["group_name"])

    def test_barcode_handoff_still_requires_harvest_date_except_external_sample(self):
        row = self._discovery(harvest_date="")
        for source in (
            service.SOURCE_DAPU_TUBE,
            service.SOURCE_PLASMA_DIRECT,
            service.SOURCE_WHOLE_CELL_DIRECT,
        ):
            with self.assertRaisesRegex(ValueError, "将作为上机日期"):
                service.handoff(
                    self.db,
                    {
                        "discovery_workbench_id": row["id"],
                        "items": [
                            {
                                "build_type": service.BUILD_POOLED_BARCODE,
                                "sample_source": source,
                            }
                        ],
                    },
                )

    def test_pooled_barcode_accepts_new_sample_sources(self):
        saved = service.save(
            self.db,
            {
                "build_type": service.BUILD_POOLED_BARCODE,
                "sample_source": service.SOURCE_WHOLE_CELL_DIRECT,
            },
        )
        self.assertEqual(saved["sample_source"], service.SOURCE_WHOLE_CELL_DIRECT)
        updated = service.save(
            self.db,
            {"id": saved["id"], "sample_source": service.SOURCE_EXTERNAL_SAMPLE},
        )
        self.assertEqual(updated["sample_source"], service.SOURCE_EXTERNAL_SAMPLE)

    def test_handoff_preserves_positive_cell_count_text(self):
        row = self._discovery(positive_cell_count="约120")
        result = service.handoff(
            self.db,
            {
                "discovery_workbench_id": row["id"],
                "items": [
                    {
                        "build_type": service.BUILD_POOLED_BCR,
                        "sample_source": service.SOURCE_DAPU_TUBE,
                    }
                ],
            },
        )
        self.assertEqual(result["items"][0]["positive_cell_count"], "约120")

    def test_pooled_bcr_splits_fullwidth_colon_on_handoff_and_save(self):
        row = self._discovery(positive_cell_count="达普打管-1：8.6E3")
        handed = service.handoff(
            self.db,
            {
                "discovery_workbench_id": row["id"],
                "items": [
                    {
                        "build_type": service.BUILD_POOLED_BCR,
                        "sample_source": service.SOURCE_DAPU_TUBE,
                        "positive_cell_count": "达普打管-1：8.6E3",
                    },
                    {
                        "build_type": service.BUILD_POOLED_BCR,
                        "sample_source": service.SOURCE_DAPU_TUBE,
                        "positive_cell_count": "  达普打管高1  ：  1E4  ",
                    },
                    {
                        "build_type": service.BUILD_POOLED_BCR,
                        "sample_source": service.SOURCE_DAPU_TUBE,
                        "positive_cell_count": "17,导出17 达普打管：6.5E3",
                    },
                    {
                        "build_type": service.BUILD_POOLED_BCR,
                        "sample_source": service.SOURCE_DAPU_TUBE,
                        "positive_cell_count": "达普打管-1:8.6E3",
                    },
                    {
                        "build_type": service.BUILD_PLATE,
                        "sample_source": service.SOURCE_DAPU_PLATE,
                        "positive_cell_count": "达普打管-1：8.6E3",
                    },
                ],
            },
        )["items"]
        self.assertEqual(
            [(item["build_type"], item["group_name"], item["positive_cell_count"]) for item in handed],
            [
                (service.BUILD_POOLED_BCR, "达普打管-1", "8.6E3"),
                (service.BUILD_POOLED_BCR, "达普打管高1", "1E4"),
                (service.BUILD_POOLED_BCR, "17,导出17 达普打管", "6.5E3"),
                (service.BUILD_POOLED_BCR, None, "达普打管-1:8.6E3"),
                (service.BUILD_PLATE, None, "达普打管-1：8.6E3"),
            ],
        )
        copied = service.handoff(
            self.db,
            {
                "discovery_workbench_id": row["id"],
                "items": [
                    {
                        "build_type": service.BUILD_POOLED_BCR,
                        "sample_source": service.SOURCE_DAPU_TUBE,
                    }
                ],
            },
        )["items"][0]
        self.assertEqual(copied["group_name"], "达普打管-1")
        self.assertEqual(copied["positive_cell_count"], "8.6E3")
        self.assertEqual(self.db.get(DiscoveryWorkbench, row["id"]).positive_cell_count, "达普打管-1：8.6E3")

        created = service.save(
            self.db,
            {
                "build_type": service.BUILD_POOLED_BCR,
                "positive_cell_count": "达普打管-1：8.6E3",
            },
        )
        self.assertEqual(created["group_name"], "达普打管-1")
        self.assertEqual(created["positive_cell_count"], "8.6E3")
        named = service.save(
            self.db,
            {
                "build_type": service.BUILD_POOLED_BCR,
                "group_name": "已有分组",
                "positive_cell_count": "达普打管高1：1E4",
            },
        )
        self.assertEqual(named["group_name"], "已有分组")
        self.assertEqual(named["positive_cell_count"], "1E4")
        kept = service.save(
            self.db,
            {"id": created["id"], "positive_cell_count": "另一管：9E3"},
        )
        self.assertEqual(kept["group_name"], "达普打管-1")
        self.assertEqual(kept["positive_cell_count"], "9E3")
        blank_name = service.save(
            self.db,
            {
                "build_type": service.BUILD_POOLED_BCR,
                "positive_cell_count": "：8.6E3",
            },
        )
        self.assertIsNone(blank_name["group_name"])
        self.assertEqual(blank_name["positive_cell_count"], "8.6E3")
        first_only = service.save(
            self.db,
            {
                "build_type": service.BUILD_POOLED_BCR,
                "positive_cell_count": "管A：1E4：备注",
            },
        )
        self.assertEqual(first_only["group_name"], "管A")
        self.assertEqual(first_only["positive_cell_count"], "1E4：备注")
        other = service.save(
            self.db,
            {
                "build_type": service.BUILD_POOLED_BARCODE,
                "positive_cell_count": "达普打管-1：8.6E3",
            },
        )
        self.assertIsNone(other["group_name"])
        self.assertEqual(other["positive_cell_count"], "达普打管-1：8.6E3")
        legacy = service.save(
            self.db,
            {"build_type": service.BUILD_POOLED_BCR, "positive_cell_count": "8.6E3"},
        )
        stored = self.db.get(MolecularLibraryOrder, legacy["id"])
        stored.positive_cell_count = "旧打管：1E4"
        stored.group_name = None
        self.db.commit()
        untouched = service.save(self.db, {"id": legacy["id"], "owner": "杨静"})
        self.assertEqual(untouched["owner"], "杨静")
        self.assertEqual(untouched["positive_cell_count"], "旧打管：1E4")
        self.assertIsNone(untouched["group_name"])

    def test_pooled_bcr_splits_mixed_lines_on_handoff_and_create(self):
        text = "达普打管-1：8.6E3\n纯分组名\n达普打管-2:1E4\n\n  达普打管高1 ： 1E4  "
        row = self._discovery(positive_cell_count=text)
        handed = service.handoff(
            self.db,
            {
                "discovery_workbench_id": row["id"],
                "items": [
                    {
                        "build_type": service.BUILD_POOLED_BCR,
                        "sample_source": service.SOURCE_DAPU_TUBE,
                        "positive_cell_count": text,
                    }
                ],
            },
        )["items"][0]
        self.assertEqual(
            handed["group_name"],
            "达普打管-1\n纯分组名\n达普打管-2:1E4\n达普打管高1",
        )
        self.assertEqual(handed["positive_cell_count"], "8.6E3\n1E4")
        self.assertEqual(self.db.get(DiscoveryWorkbench, row["id"]).positive_cell_count, row["positive_cell_count"])

        created = service.save(
            self.db,
            {"build_type": service.BUILD_POOLED_BCR, "positive_cell_count": text},
        )
        self.assertEqual(created["group_name"], handed["group_name"])
        self.assertEqual(created["positive_cell_count"], "8.6E3\n1E4")
        kept = service.save(
            self.db,
            {"id": created["id"], "positive_cell_count": "另一行：2E3\n只进分组"},
        )
        self.assertEqual(kept["group_name"], created["group_name"])
        self.assertEqual(kept["positive_cell_count"], "2E3")

    def test_handoff_splits_positive_cell_count_by_item_group(self):
        row = self._discovery(positive_cell_count="1组: 500\n2组: 800\n3组: 1200")
        result = service.handoff(
            self.db,
            {
                "discovery_workbench_id": row["id"],
                "items": [
                    {
                        "build_type": service.BUILD_POOLED_BCR,
                        "sample_source": service.SOURCE_DAPU_TUBE,
                        "positive_cell_count": " 1组: 500 ",
                    },
                    {
                        "build_type": service.BUILD_POOLED_BCR,
                        "sample_source": service.SOURCE_DAPU_TUBE,
                        "positive_cell_count": "3组: 1200",
                    },
                    {
                        "build_type": service.BUILD_PLATE,
                        "sample_source": service.SOURCE_DAPU_PLATE,
                    },
                ],
            },
        )
        items = result["items"]
        self.assertEqual(len(items), 3)
        self.assertEqual(
            [(item["build_type"], item["positive_cell_count"]) for item in items],
            [
                (service.BUILD_POOLED_BCR, "1组: 500"),
                (service.BUILD_POOLED_BCR, "3组: 1200"),
                (service.BUILD_PLATE, "1组: 500\n2组: 800\n3组: 1200"),
            ],
        )
        with self.assertRaisesRegex(ValueError, "不能超过 1000"):
            service.handoff(
                self.db,
                {
                    "discovery_workbench_id": row["id"],
                    "items": [
                        {
                            "build_type": service.BUILD_POOLED_BCR,
                            "sample_source": service.SOURCE_DAPU_TUBE,
                            "positive_cell_count": "1" * 1001,
                        }
                    ],
                },
            )

    def test_handoff_does_not_change_wait_seq(self):
        row = self._discovery(status=service.DISCOVERY_WAIT_SEQ)
        result = service.handoff(
            self.db,
            {
                "discovery_workbench_id": row["id"],
                "items": [
                    {
                        "build_type": service.BUILD_POOLED_BCR,
                        "sample_source": service.SOURCE_DAPU_TUBE,
                    }
                ],
            },
        )
        self.assertEqual(result["discovery_status"], service.DISCOVERY_WAIT_SEQ)

    def test_repeat_handoff_same_type_allowed(self):
        row = self._discovery()
        payload = {
            "discovery_workbench_id": row["id"],
            "items": [
                {
                    "build_type": service.BUILD_POOLED_BCR,
                    "sample_source": service.SOURCE_DAPU_TUBE,
                }
            ],
        }
        first = service.handoff(self.db, payload)
        second = service.handoff(self.db, payload)
        self.assertNotEqual(first["items"][0]["id"], second["items"][0]["id"])

    def test_code_searches_stay_on_their_own_field(self):
        service.save(
            self.db,
            {
                "build_type": service.BUILD_PHAGE_NGS,
                "library_code": "C244",
                "source_project_code": "26D000001",
                "library_batch_no": "BATCH-1",
            },
        )
        service.save(
            self.db,
            {
                "build_type": service.BUILD_PHAGE_NGS,
                "library_code": "C245",
                "source_project_code": "26D000002",
                "library_batch_no": "BATCH-2",
            },
        )
        service.save(
            self.db,
            {
                "build_type": service.BUILD_PHAGE_NGS,
                "library_code": "C300",
                "source_project_code": "C244",
                "library_batch_no": "C245",
            },
        )
        service.save(
            self.db,
            {
                "build_type": service.BUILD_POOLED_BCR,
                "library_code": "C2440",
                "source_project_code": "26D000001-X",
            },
        )

        def codes(payload):
            result = service.get_list(self.db, payload)
            return {item["library_code"] for item in result["items"]}

        self.assertEqual(codes({"library_code": "C244, C245"}), {"C244", "C245"})
        self.assertEqual(codes({"library_code": "C244,"}), {"C244"})
        self.assertEqual(codes({"library_code": "c24"}), {"C244", "C245", "C2440"})
        self.assertEqual(
            codes({"source_project_code": "26D000001\n26D000002"}),
            {"C244", "C245"},
        )
        self.assertEqual(codes({"source_project_code": "C244"}), {"C300"})
        self.assertEqual(codes({"library_batch_no": "BATCH-1 BATCH-2"}), {"C244", "C245"})
        self.assertEqual(codes({"library_batch_no": "C245"}), {"C300"})
        with self.assertRaisesRegex(ValueError, "建库编号一次最多搜索"):
            service.get_list(self.db, {"library_code": ",".join(f"C{index}" for index in range(501))})

    def test_type_stats_match_filtered_list_including_cancelled(self):
        first = service.save(self.db, {"build_type": service.BUILD_POOLED_BCR})
        service.save(self.db, {"build_type": service.BUILD_POOLED_BCR})
        service.save(
            self.db,
            {"id": first["id"], "status": service.STATUS_CANCELLED},
        )
        result = service.get_list(
            self.db,
            {"build_type": service.BUILD_POOLED_BCR},
        )
        self.assertEqual(result["total"], 2)
        self.assertEqual(result["stats"][service.BUILD_POOLED_BCR], 2)
        self.assertNotIn("all", result["stats"])

    def test_header_filter_values_and_sort(self):
        for code, owner in (("C1", "张三"), ("C2", "李四"), ("C3", None)):
            service.save(self.db, {"build_type": service.BUILD_POOLED_BCR, "library_code": code, "owner": owner})

        values = service.get_column_values(self.db, {"field": "owner"})["items"]
        self.assertEqual(sorted((item["value"], item["count"]) for item in values), [("", 1), ("张三", 1), ("李四", 1)])

        excluded = service.get_list(self.db, {"field_filters": [{"field": "owner", "exclude": [""]}]})
        self.assertEqual({item["library_code"] for item in excluded["items"]}, {"C1", "C2"})

        by_owner = service.get_list(self.db, {"sort_field": "owner", "sort_dir": "desc"})
        self.assertEqual([item["library_code"] for item in by_owner["items"]][-1], "C3")
        build_types = service.get_column_values(self.db, {"field": "build_type"})["items"]
        self.assertEqual(build_types, [{"value": service.BUILD_POOLED_BCR, "count": 3, "label": "混管 H/K/L"}])
        with self.assertRaisesRegex(ValueError, "不支持"):
            service.get_column_values(self.db, {"field": "target_codes"})

    def test_discovery_delete_protection(self):
        row = self._discovery()
        created = service.handoff(
            self.db,
            {
                "discovery_workbench_id": row["id"],
                "items": [
                    {
                        "build_type": service.BUILD_POOLED_BCR,
                        "sample_source": service.SOURCE_DAPU_TUBE,
                    }
                ],
            },
        )
        with self.assertRaisesRegex(ValueError, "建库工单"):
            discovery_service.delete(self.db, row["id"])
        service.save(
            self.db,
            {
                "id": created["items"][0]["id"],
                "status": service.STATUS_CANCELLED,
            },
        )
        with self.assertRaisesRegex(ValueError, "建库工单"):
            discovery_service.delete(self.db, row["id"])
        service.delete_order(self.db, created["items"][0]["id"])
        discovery_service.delete(self.db, row["id"])
        self.assertIsNone(self.db.get(DiscoveryWorkbench, row["id"]))

    def test_delete_protection_after_ngs_handoff(self):
        library = service.save(
            self.db,
            {
                "build_type": service.BUILD_POOLED_BCR,
                "sample_source": service.SOURCE_DAPU_TUBE,
                "library_code": "NGS-DELETE",
                "instrument_on": "2026-11-20",
            },
        )
        placed = self.db.get(MolecularLibraryOrder, library["id"])
        placed.fridge_location = "3-4-4-G6"
        self.db.commit()
        handed_off = ngs_service.handoff_from_library(self.db, library["id"], created_by="张三")
        with self.assertRaisesRegex(ValueError, "已交接为 NGS 测序单"):
            service.delete_order(self.db, library["id"])
        self.assertIsNotNone(self.db.get(DiscoveryNgsRun, handed_off["id"]))

    def test_phage_ngs_sample_fields_clear_on_other_build_types(self):
        saved = service.save(
            self.db,
            {
                "build_type": service.BUILD_PHAGE_NGS,
                "sample_source": service.SOURCE_PHAGE_PANNING,
                "sample_batch": "B1",
                "sample_concentration": "12.5",
                "positive_rate": "80%",
                "sample_qc": "合格",
                "fragment_size_bp": "450",
                "library_location": "盒1",
                "library_concentration": "30",
            },
        )
        self.assertEqual(saved["sample_batch"], "B1")
        self.assertEqual(saved["sample_qc"], "合格")
        self.assertEqual(saved["library_location"], "盒1")
        other = service.save(
            self.db,
            {
                "build_type": service.BUILD_PHAGE_DISPLAY,
                "sample_source": service.SOURCE_DIRECT,
                "sample_batch": "B1",
                "positive_rate": "1%",
            },
        )
        self.assertIsNone(other["sample_batch"])
        self.assertIsNone(other["positive_rate"])

    def test_phage_ngs_sample_only_returns_six_fields_and_keeps_phage_display(self):
        scope = frozenset({service.BUILD_PHAGE_DISPLAY})
        saved = service.save(
            self.db,
            {
                "build_type": service.BUILD_PHAGE_NGS,
                "sample_source": service.SOURCE_PHAGE_PANNING,
                "received_on": "2026-12-10",
                "plasmid_handoff_person": "赵六",
                "source_project_code": "P9",
                "mouse_strain": "RN",
                "target_name": "PD-1",
                "study_type": "抗体发现",
                "pm": "王五",
                "priority": "正常",
                "sample_batch": "S1",
                "sample_concentration": "8",
                "positive_rate": "70%",
                "sample_qc": "待看",
                "library_code": "SECRET",
                "library_location": "隐藏位置",
                "group_name": "分组",
                "fragment_size_bp": "300",
            },
            scope=scope,
            sample_only=True,
        )
        self.assertEqual(
            set(saved),
            {"id", "build_type", "target_codes", *service.PHAGE_NGS_SAMPLE_FIELDS},
        )
        self.assertEqual(saved["build_type"], service.BUILD_PHAGE_NGS)
        self.assertEqual(saved["source_project_code"], "P9")
        self.assertEqual(saved["sample_batch"], "S1")
        row = self.db.get(MolecularLibraryOrder, saved["id"])
        self.assertIsNone(row.library_code)
        self.assertIsNone(row.library_location)
        self.assertIsNone(row.group_name)
        self.assertEqual(row.sample_source, service.SOURCE_PHAGE_PANNING)
        updated = service.save(
            self.db,
            {"id": saved["id"], "sample_qc": "通过外观", "library_code": "NOPE", "library_location": "还是隐藏"},
            scope=scope,
            sample_only=True,
        )
        self.assertEqual(updated["sample_qc"], "通过外观")
        self.assertNotIn("library_code", updated)
        row = self.db.get(MolecularLibraryOrder, saved["id"])
        self.assertIsNone(row.library_code)
        self.assertIsNone(row.library_location)
        display = service.save(
            self.db,
            {
                "build_type": service.BUILD_PHAGE_DISPLAY,
                "sample_source": service.SOURCE_DIRECT,
                "library_code": "S301",
                "group_name": "展示组",
            },
            scope=scope,
            sample_only=True,
        )
        self.assertEqual(display["library_code"], "S301")
        self.assertEqual(display["group_name"], "展示组")
        self.assertIn("fragment_size_bp", display)
        listed = service.get_list(self.db, {}, scope=scope, sample_only=True)
        phage_rows = [item for item in listed["items"] if item["build_type"] == service.BUILD_PHAGE_NGS]
        self.assertEqual(len(phage_rows), 1)
        self.assertNotIn("library_location", phage_rows[0])
        self.assertTrue(listed["phage_ngs_sample_only"])
        options = service.get_options(self.db, scope, sample_only=True)
        self.assertIn(service.BUILD_PHAGE_NGS, options["build_type_scope"])
        self.assertIn(service.BUILD_PHAGE_DISPLAY, options["build_type_scope"])
        self.assertEqual(
            {key for _, key in service.export_columns_for(service.BUILD_PHAGE_NGS, sample_only=True)},
            set(service.PHAGE_NGS_SAMPLE_FIELDS),
        )
        with self.assertRaises(ForbiddenError):
            service.save(
                self.db,
                {
                    "build_type": service.BUILD_PHAGE_NGS,
                    "sample_source": service.SOURCE_PHAGE_PANNING,
                },
                scope=scope,
            )
        opened = service.save(
            self.db,
            {
                "build_type": service.BUILD_PHAGE_NGS,
                "sample_source": service.SOURCE_PHAGE_PANNING,
                "library_code": "HIDDEN",
                "sample_batch": "S2",
            },
            sample_only=True,
        )
        self.assertEqual(set(opened), {"id", "build_type", "target_codes", *service.PHAGE_NGS_SAMPLE_FIELDS})
        self.assertEqual(opened["sample_batch"], "S2")
        narrowed = frozenset(set(LIBRARY_SCOPE_TYPES) - {service.BUILD_PHAGE_NGS})
        with self.assertRaises(NotFoundError):
            service._load_order(self.db, opened["id"], scope=narrowed)
        visible = service.get_list(self.db, {}, scope=narrowed, sample_only=True)
        match = [item for item in visible["items"] if item["id"] == opened["id"]]
        self.assertEqual(len(match), 1)
        self.assertNotIn("library_code", match[0])

    def test_phage_ngs_sample_only_detail_returns_six_fields(self):
        scope = frozenset({service.BUILD_PHAGE_DISPLAY})
        saved = service.save(
            self.db,
            {
                "build_type": service.BUILD_PHAGE_NGS,
                "sample_source": service.SOURCE_PHAGE_PANNING,
                "received_on": "2026-12-10",
                "plasmid_handoff_person": "赵六",
                "source_project_code": "P9",
                "mouse_strain": "RN",
                "target_name": "PD-1",
                "study_type": "抗体发现",
                "pm": "王五",
                "priority": "正常",
                "sample_batch": "S1",
                "sample_concentration": "8",
                "positive_rate": "70%",
                "sample_qc": "待看",
                "library_code": "SECRET",
            },
            scope=scope,
            sample_only=True,
        )
        detail = service.list_files(self.db, saved["id"], scope, sample_only=True)
        self.assertTrue(detail["phage_ngs_sample_only"])
        self.assertEqual(set(detail["order"]), {"id", "build_type", "target_codes", *service.PHAGE_NGS_SAMPLE_FIELDS})
        self.assertEqual(detail["order"]["sample_batch"], "S1")
        self.assertEqual(detail["items"], [])
        self.assertEqual(detail["packages"], [])
        display = service.save(
            self.db,
            {
                "build_type": service.BUILD_PHAGE_DISPLAY,
                "sample_source": service.SOURCE_DIRECT,
                "library_code": "S302",
            },
            scope=scope,
            sample_only=True,
        )
        shown = service.list_files(self.db, display["id"], scope, sample_only=True)
        self.assertEqual(shown["order"]["library_code"], "S302")
        self.assertIn("group_name", shown["order"])
        with self.assertRaises(NotFoundError):
            service.list_files(self.db, saved["id"], scope)

    def test_phage_ngs_sample_defaults_and_plasmid_handoff_person(self):
        scope = frozenset({service.BUILD_PHAGE_DISPLAY})
        saved = service.save(
            self.db,
            {
                "build_type": service.BUILD_PHAGE_NGS,
                "sample_source": service.SOURCE_PHAGE_PANNING,
                "received_on": "2026-12-10",
                "plasmid_handoff_person": "赵六",
                "source_project_code": "P-1",
                "mouse_strain": "RN",
                "target_name": "PD-1",
                "target_codes": ["T9"],
                "study_type": "抗体发现",
                "pm": "王五",
                "priority": "加急",
                "sample_batch": "B1",
                "sample_concentration": "1",
                "positive_rate": "10%",
                "sample_qc": "合格",
                "fragment_size_bp": "400",
                "library_location": "隐藏位置",
                "library_concentration": "9",
            },
            scope=scope,
            sample_only=True,
        )
        self.assertEqual(saved["target_name"], "PD-1")
        self.assertEqual(saved["target_codes"], ["T9"])
        self.assertEqual(saved["mouse_strain"], "RN")
        self.assertEqual(saved["pm"], "王五")
        self.assertEqual(saved["study_type"], "抗体发现")
        self.assertEqual(saved["priority"], "加急")
        self.assertEqual(saved["plasmid_handoff_person"], "赵六")
        for hidden in (
            "fragment_size_bp",
            "library_location",
            "library_concentration",
            "source_experiment_type",
            "sample_type",
            "library_code",
        ):
            self.assertNotIn(hidden, saved)
        row = self.db.get(MolecularLibraryOrder, saved["id"])
        self.assertEqual(row.source_experiment_type, "抗体发现")
        self.assertEqual(row.sample_type, service.SAMPLE_PHAGE_PLASMID)
        self.assertIsNone(row.fragment_size_bp)
        self.assertIsNone(row.library_location)
        self.assertIsNone(row.library_concentration)
        listed = service.get_list(
            self.db,
            {
                "pm": "王五",
                "target_name": "PD-1",
                "mouse_strain": "RN",
                "study_type": "抗体发现",
                "priority": "加急",
            },
            scope=scope,
            sample_only=True,
        )
        self.assertEqual([item["id"] for item in listed["items"]], [saved["id"]])
        hidden_list = service.get_list(
            self.db,
            {"library_code": "SECRET"},
            scope=scope,
            sample_only=True,
        )
        self.assertEqual(hidden_list["items"], [])
        detail = service.list_files(self.db, saved["id"], scope, sample_only=True)
        self.assertNotIn("library_location", detail["order"])
        self.assertNotIn("fragment_size_bp", detail["order"])
        typed = service.save(
            self.db,
            {
                "build_type": service.BUILD_PHAGE_NGS,
                "sample_source": service.SOURCE_PHAGE_PANNING,
                "source_experiment_type": "亲和力改造",
                "sample_type": service.SAMPLE_PHAGE,
            },
            scope=scope,
            sample_only=True,
        )
        typed_row = self.db.get(MolecularLibraryOrder, typed["id"])
        self.assertEqual(typed_row.source_experiment_type, "亲和力改造")
        self.assertEqual(typed_row.sample_type, service.SAMPLE_PHAGE)
        full = service.save(
            self.db,
            {"build_type": service.BUILD_PHAGE_NGS, "mouse_strain": "RN"},
        )
        self.assertIsNone(full["source_experiment_type"])
        self.assertIsNone(full["sample_type"])
        self.assertIn("plasmid_handoff_person", full)
        kept = service.save(
            self.db,
            {
                "build_type": service.BUILD_PHAGE_NGS,
                "plasmid_handoff_person": "李四",
                "sample_type": service.SAMPLE_PHAGE_PLASMID,
            },
        )
        self.assertEqual(kept["plasmid_handoff_person"], "李四")
        self.assertEqual(kept["sample_type"], service.SAMPLE_PHAGE_PLASMID)
        other = service.save(
            self.db,
            {
                "build_type": service.BUILD_PHAGE_DISPLAY,
                "sample_source": service.SOURCE_DIRECT,
                "plasmid_handoff_person": "张三",
            },
        )
        self.assertIsNone(other["plasmid_handoff_person"])
        switched = service.save(self.db, {"id": kept["id"], "build_type": service.BUILD_PLATE})
        self.assertIsNone(switched["plasmid_handoff_person"])
        sample_labels = {
            key: label
            for label, key in service.export_columns_for(service.BUILD_PHAGE_NGS, sample_only=True)
        }
        self.assertEqual(sample_labels["received_on"], "质粒交接日期")
        self.assertEqual(sample_labels["sample_qc"], "质控结论")
        self.assertNotIn("fragment_size_bp", sample_labels)
        self.assertNotIn("target_codes", sample_labels)
        full_labels = {
            key: label for label, key in service.export_columns_for(service.BUILD_PHAGE_NGS)
        }
        self.assertEqual(full_labels["received_on"], "交接日期")
        self.assertEqual(full_labels["sample_qc"], "质控")
        self.assertEqual(full_labels["plasmid_handoff_person"], "质粒交接人")
        plate_labels = {key: label for label, key in service.export_columns_for(service.BUILD_PLATE)}
        self.assertNotIn("plasmid_handoff_person", plate_labels)
        self.assertNotIn("sample_qc", plate_labels)
        self.assertEqual(plate_labels["received_on"], "交接日期")

    def test_phage_ngs_sample_saves_one_cell_and_rejects_a_blank_cell(self):
        scope = frozenset({service.BUILD_PHAGE_DISPLAY})
        shell = service.save(
            self.db,
            {
                "build_type": service.BUILD_PHAGE_NGS,
                "sample_source": service.SOURCE_PHAGE_PANNING,
            },
            scope=scope,
            sample_only=True,
        )
        one = service.save(
            self.db,
            {"id": shell["id"], "pm": "王五"},
            scope=scope,
            sample_only=True,
        )
        self.assertEqual(one["pm"], "王五")
        both = service.save(
            self.db,
            {"id": shell["id"], "pm": "王五", "target_name": "PD-1"},
            scope=scope,
            sample_only=True,
        )
        self.assertEqual(both["target_name"], "PD-1")
        row = self.db.get(MolecularLibraryOrder, shell["id"])
        self.assertEqual(row.pm, "王五")
        self.assertIsNone(row.received_on)
        self.assertEqual(row.priority, service.DEFAULT_PRIORITY)
        with self.assertRaises(ValueError) as blank:
            service.save(self.db, {"id": shell["id"], "pm": "  "}, scope=scope, sample_only=True)
        self.assertIn("请填写PM", str(blank.exception))
        self.db.expire_all()
        self.assertEqual(self.db.get(MolecularLibraryOrder, shell["id"]).pm, "王五")
        with self.assertRaises(ValueError) as cleared:
            service.save(self.db, {"id": shell["id"], "priority": " "}, scope=scope, sample_only=True)
        self.assertIn("请填写优先级", str(cleared.exception))
        self.assertEqual(self.db.get(MolecularLibraryOrder, shell["id"]).priority, service.DEFAULT_PRIORITY)
        with self.assertRaises(ValueError) as missing:
            service.save(
                self.db,
                {
                    "build_type": service.BUILD_PHAGE_NGS,
                    "sample_source": service.SOURCE_PHAGE_PANNING,
                    "pm": "王五",
                    "target_name": "PD-1",
                },
                scope=scope,
                sample_only=True,
            )
        message = str(missing.exception)
        self.assertIn("质粒交接日期", message)
        self.assertIn("样品批次", message)
        full = service.save(self.db, {"build_type": service.BUILD_PHAGE_NGS, "mouse_strain": "RN"})
        self.assertEqual(full["mouse_strain"], "RN")
        self.assertIsNone(full["source_experiment_type"])

    def test_library_batch_image_upload_is_not_limited_to_inbound_day(self):
        import io
        import tempfile

        from fastapi import UploadFile

        from core.config import get_settings

        waiting = self._wait_inbound("OLD1")
        service.save(self.db, {"id": waiting["id"], "library_batch_no": "BATCH-OLD"})
        other = self._wait_inbound("OLD2")
        service.save(self.db, {"id": other["id"], "library_batch_no": "BATCH-KEEP"})
        result = inbound.inbound_checked(self.db, [waiting["id"], other["id"]])
        for record in self.db.query(MolecularLibraryInbound).filter_by(batch_key=result["batch_key"]):
            record.inbound_on = date(2026, 12, 10)
        self.db.commit()
        listed = next(
            group for group in inbound.list_records(self.db)["groups"] if group.get("batch_key") == result["batch_key"]
        )
        self.assertTrue(listed["can_upload"])
        image_key = inbound.library_batch_image_key(result["batch_key"], "BATCH-OLD")
        with tempfile.TemporaryDirectory() as temp_dir:
            with patch.object(get_settings(), "repository_root", temp_dir), patch.object(
                inbound, "decrypt_upload_file_if_available", return_value=False
            ):
                inbound.upload_images(
                    self.db,
                    image_key,
                    [UploadFile(filename="old.png", file=io.BytesIO(b"png-old"))],
                )
                inbound.upload_images(
                    self.db,
                    result["batch_key"],
                    [UploadFile(filename="head.png", file=io.BytesIO(b"png-head"))],
                )
        self.db.expire_all()
        self.assertEqual(self.db.get(MolecularLibraryOrder, waiting["id"]).status, service.STATUS_AWAIT_HANDOFF)
        self.assertEqual(self.db.get(MolecularLibraryOrder, other["id"]).status, service.STATUS_WAIT_INBOUND)

    @mock_download_drm
    def test_cell_checkout_export_writes_selected_requests_with_a_blank_line(self):
        from io import BytesIO

        from openpyxl import load_workbook

        from modules.molecular_cell.library_orders import cell_checkout

        first = MolecularCellCheckoutRequest(
            request_no="CKO-A", status="待审核", applicant="甲", applied_on=date(2026, 12, 1), item_count=2,
        )
        second = MolecularCellCheckoutRequest(
            request_no="CKO-B", status="待审核", applicant="乙", applied_on=date(2026, 12, 2), item_count=1,
        )
        skipped = MolecularCellCheckoutRequest(
            request_no="CKO-C", status="待审核", applicant="丙", applied_on=date(2026, 12, 3), item_count=1,
        )
        self.db.add_all([first, second, skipped])
        self.db.flush()
        self.db.add_all([
            MolecularCellCheckoutItem(
                request_id=first.id, cell_bank_id=1, library_code="A1", target_name="PD1", box_location="盒1",
            ),
            MolecularCellCheckoutItem(
                request_id=first.id, cell_bank_id=2, library_code="A2", target_name="PD1",
            ),
            MolecularCellCheckoutItem(
                request_id=second.id, cell_bank_id=3, library_code="B1", target_name="CD3", box_location="盒2",
            ),
            MolecularCellCheckoutItem(
                request_id=skipped.id, cell_bank_id=4, library_code="C1", target_name="XX",
            ),
        ])
        self.db.commit()
        with self.assertRaises(ValueError) as empty:
            cell_checkout.export_requests(self.db, [])
        self.assertIn("请先勾选申请单", str(empty.exception))
        exported = cell_checkout.export_requests(self.db, [first.id, second.id], include_location=True)
        book = load_workbook(BytesIO(unpack_download(exported.body)))
        values = [tuple(row) for row in book.active.iter_rows(values_only=True)]
        self.assertEqual(len(book.sheetnames), 1)
        self.assertIn("冻存位置", values[0])
        self.assertEqual(values[1][0], "CKO-A")
        self.assertEqual(values[1][8], "A1")
        self.assertEqual(values[2][0], "CKO-A")
        self.assertEqual(values[2][8], "A2")
        self.assertTrue(all(cell is None for cell in values[3]))
        self.assertEqual(values[4][0], "CKO-B")
        self.assertNotIn("CKO-C", [row[0] for row in values])
        hidden = cell_checkout.export_requests(self.db, [second.id], include_location=False)
        hidden_header = [cell.value for cell in next(load_workbook(BytesIO(unpack_download(hidden.body))).active.iter_rows(max_row=1))]
        self.assertNotIn("冻存位置", hidden_header)

    def _attach_named(self, order_id: int, name: str) -> None:
        digest = hashlib.sha256(f"{order_id}:{name}".encode()).hexdigest()
        record = MolecularLibraryResultFile(
            storage_path=f"library_results/test/{digest}",
            byte_size=3,
            sha256=digest,
        )
        self.db.add(record)
        self.db.flush()
        self.db.add(MolecularLibraryResultLink(
            file_id=record.id,
            order_id=order_id,
            original_name=name,
        ))
        self.db.commit()

    def test_phage_display_status_files_and_handoff(self):
        self.assertEqual(library_codes_in_name("HC223-1_M13F.seq"), ["C223"])
        self.assertEqual(library_code_stem("HC223-1_M13F.seq"), "C223")
        for filename in ("S111.png", "HS111.png", "KS111.jpg", "s111.png", "S111RM.png", "S111R.png", "S111M.jpg"):
            self.assertEqual(library_codes_in_name(filename), ["S111"], filename)
            self.assertEqual(library_code_stem(filename), "S111", filename)
        self.assertEqual(library_codes_in_name("LS111.png"), [])
        self.assertEqual(library_codes_in_name("RMS111.png"), [])

        phage = service.save(self.db, {
            "build_type": service.BUILD_PHAGE_DISPLAY,
            "library_code": "S111",
        })
        pooled = service.save(self.db, {
            "build_type": service.BUILD_POOLED_BCR,
            "library_code": "C223",
        })
        preview = service.preflight_upload(self.db, [
            "HS111.png",
            "KS111.jpg",
            "S111RM.png",
            "HC223.png",
            "LS111.png",
        ])
        loose = next(item for item in preview["summary"] if item["kind"] == "loose")
        self.assertEqual(loose["matched_codes"], ["C223", "S111"])
        self.assertTrue(any("LS111" in issue["reason"] or "没有建库编号" in issue["reason"] for issue in loose["issues"]))

        self.assertEqual(phage["status"], service.STATUS_IN_PROGRESS)
        waiting = service.save(self.db, {"id": phage["id"], "rna_location": "R1", "cdna_location": "C1"})
        self.assertEqual(waiting["status"], service.STATUS_WAIT_QC)
        self._attach_named(phage["id"], "S111.png")
        self._attach_named(phage["id"], "read.seq")
        gel_only = service.save(self.db, {"id": phage["id"], "remark": "只有胶图"})
        self.assertEqual(gel_only["status"], service.STATUS_WAIT_QC)
        self.assertNotEqual(gel_only["status"], service.STATUS_WAIT_INBOUND)
        self._attach_named(phage["id"], "asm.clc")
        held = service.save(self.db, {"id": phage["id"], "remark": "胶图和clc"})
        self.assertEqual(held["status"], service.STATUS_QC_HOLD)

        clock = patch.object(service, "today_local", return_value=date(2026, 12, 11))
        clock.start()
        self.addCleanup(clock.stop)
        passed = service.save(self.db, {"id": phage["id"], "qc_result": "通过", "qc_owner": "杨静"})
        self.assertEqual(passed["status"], service.STATUS_AWAIT_HANDOFF)
        self.assertEqual(passed["qc_on"], "2026-12-11")
        self.assertIsNone(passed["finished_at"])
        dated = service.save(self.db, {"id": phage["id"], "qc_on": "2026-01-02"})
        self.assertEqual(dated["qc_on"], "2026-01-02")
        kept_date = service.save(self.db, {"id": phage["id"], "qc_result": ""})
        self.assertEqual(kept_date["qc_on"], "2026-01-02")
        self.assertEqual(kept_date["status"], service.STATUS_QC_HOLD)
        located = service.save(self.db, {"id": phage["id"], "library_location": "盒 A"})
        self.assertIsNone(located["finished_at"])
        self.assertNotEqual(located["status"], service.STATUS_WAIT_INBOUND)

        partial = service.save(self.db, {"build_type": service.BUILD_PHAGE_DISPLAY, "qc_result": "通过"})
        self.assertEqual(partial["status"], service.STATUS_QC_PASS)
        self.assertEqual(partial["qc_on"], "2026-12-11")
        failed = service.save(self.db, {"id": partial["id"], "qc_result": "不通过"})
        self.assertEqual(failed["status"], service.STATUS_QC_FAIL)
        explicit = service.save(self.db, {"id": phage["id"], "status": service.STATUS_IN_PROGRESS})
        self.assertEqual(explicit["status"], service.STATUS_IN_PROGRESS)
        done = service.save(self.db, {"id": phage["id"], "status": service.STATUS_DONE})
        self.assertEqual(done["status"], service.STATUS_DONE)
        still_done = service.save(self.db, {"id": phage["id"], "remark": "已完成不拉回", "qc_result": "不通过"})
        self.assertEqual(still_done["status"], service.STATUS_DONE)
        service.get_list(self.db, {"build_type": service.BUILD_PHAGE_DISPLAY})
        self.assertEqual(self.db.get(MolecularLibraryOrder, phage["id"]).status, service.STATUS_DONE)

        legacy = service.save(self.db, {"build_type": service.BUILD_PHAGE_DISPLAY})
        row = self.db.get(MolecularLibraryOrder, legacy["id"])
        row.library_code = "OLD-9"
        self.db.commit()
        kept_code = service.save(self.db, {"id": legacy["id"], "remark": "旧号不动"})
        self.assertEqual(kept_code["library_code"], "OLD-9")
        echoed = service.save(self.db, {"id": legacy["id"], "library_code": "OLD-9", "owner": "甲"})
        self.assertEqual(echoed["library_code"], "OLD-9")
        with self.assertRaisesRegex(ValueError, "S 加数字"):
            service.save(self.db, {"id": legacy["id"], "library_code": "C9"})
        renamed = service.save(self.db, {"id": legacy["id"], "library_code": "s222"})
        self.assertEqual(renamed["library_code"], "S222")
        self.assertEqual(pooled["library_code"], "C223")

        self.db.add_all([
            Target(external_id=701, snum="TM1", name="多穿靶", structural_properties="Multi-pass transmembrane protein", structure_feature="7"),
            Target(external_id=702, snum="SEC1", name="分泌靶", structural_properties="Secreted"),
            Target(external_id=703, snum="TI1", name="I型靶", structural_properties="Single-pass transmembrane protein Type I"),
            Target(external_id=704, snum="TII1", name="II型靶", structural_properties="Single-pass transmembrane protein Type II"),
            Target(external_id=705, snum="TIII", name="III型靶", structural_properties="Single-pass transmembrane protein Type III"),
            Target(external_id=706, snum="IN1", name="胞内靶", structural_properties="Intracellular protein"),
        ])
        self.db.commit()
        forms = {
            "TM1": "多穿",
            "SEC1": "分泌",
            "TI1": "I型",
            "TII1": "II型",
            "TIII": None,
            "IN1": None,
        }
        for code, expected in forms.items():
            discovery = self._discovery(experiment_id=code, target_codes=[code], positive_cell_count="全细胞 5E8")
            item = service.handoff(self.db, {
                "discovery_workbench_id": discovery["id"],
                "items": [{
                    "build_type": service.BUILD_PHAGE_DISPLAY,
                    "sample_source": service.SOURCE_DIRECT,
                    "positive_cell_count": "全细胞 5E8",
                }],
            })["items"][0]
            self.assertEqual(item["target_forms"], expected, code)
            self.assertEqual(item["cell_type"], "全细胞")
            self.assertEqual(item["positive_cell_count"], "5E8")
        kept_form = self._discovery(experiment_id="KEEP", target_codes=["TM1"])
        kept_item = service.handoff(self.db, {
            "discovery_workbench_id": kept_form["id"],
            "items": [{
                "build_type": service.BUILD_PHAGE_DISPLAY,
                "sample_source": service.SOURCE_DIRECT,
                "target_forms": "分泌",
                "positive_cell_count": "流穿液",
            }],
        })["items"][0]
        self.assertEqual(kept_item["target_forms"], "分泌")
        self.assertEqual(kept_item["cell_type"], "流穿液")
        self.assertIsNone(kept_item["positive_cell_count"])
        plasma_text = self._discovery(experiment_id="PLAS")
        plasma_item = service.handoff(self.db, {
            "discovery_workbench_id": plasma_text["id"],
            "items": [{
                "build_type": service.BUILD_PHAGE_DISPLAY,
                "sample_source": service.SOURCE_DIRECT,
                "positive_cell_count": "浆细胞 4.2E8",
            }],
        })["items"][0]
        self.assertEqual((plasma_item["cell_type"], plasma_item["positive_cell_count"]), ("浆细胞", "4.2E8"))
        plain = self._discovery(experiment_id="PLAIN")
        plain_item = service.handoff(self.db, {
            "discovery_workbench_id": plain["id"],
            "items": [{
                "build_type": service.BUILD_PHAGE_DISPLAY,
                "sample_source": service.SOURCE_DIRECT,
                "positive_cell_count": "5E8",
            }],
        })["items"][0]
        self.assertIsNone(plain_item["cell_type"])
        self.assertEqual(plain_item["positive_cell_count"], "5E8")
        other_text = self._discovery(experiment_id="OTHER")
        other_item = service.handoff(self.db, {
            "discovery_workbench_id": other_text["id"],
            "items": [{
                "build_type": service.BUILD_PHAGE_DISPLAY,
                "sample_source": service.SOURCE_DIRECT,
                "positive_cell_count": "别的 9E8",
            }],
        })["items"][0]
        self.assertIsNone(other_item["cell_type"])
        self.assertEqual(other_item["positive_cell_count"], "别的 9E8")

        grouped = self._discovery(experiment_id="GRP")
        self.db.add(DiscoveryCellBank(
            workbench_id=grouped["id"],
            discovery_id=grouped["discovery_id"],
            cell_kind="全细胞",
            cell_count="1E9",
        ))
        self.db.commit()
        group_item = service.handoff(self.db, {
            "discovery_workbench_id": grouped["id"],
            "items": [{
                "build_type": service.BUILD_PHAGE_DISPLAY,
                "sample_source": service.SOURCE_DIRECT,
            }],
        })["items"][0]
        self.assertEqual(group_item["cell_type"], "全细胞")
        self.assertEqual(group_item["positive_cell_count"], "1E9")

        with self.assertRaisesRegex(ValueError, "下游还没开通"):
            ngs_service.handoff_from_library(self.db, renamed["id"])
        ready = service.save(self.db, {
            "id": renamed["id"],
            "rna_location": "R2",
            "cdna_location": "C2",
            "library_location": "文库盒",
            "initial_library_size": "1.84E+05",
            "effective_library_size": "1.47E+05",
            "qc_result": "通过",
            "qc_owner": "杨静",
            "notebook_no": "NB-9",
        })
        self.assertIsNone(ready["finished_at"])
        with self.assertRaisesRegex(ValueError, "下游还没开通"):
            ngs_service.handoff_from_library(self.db, renamed["id"], created_by="张三")
        kept = self.db.get(MolecularLibraryOrder, renamed["id"])
        self.assertNotEqual(kept.status, service.STATUS_DONE)
        self.assertIsNone(kept.finished_at)
        self.assertIsNone(kept.fridge_location)
        self.assertEqual(self.db.query(DiscoveryNgsRun).filter_by(source_library_order_id=kept.library_order_id).count(), 0)
        bare = service.save(self.db, {"build_type": service.BUILD_POOLED_BCR, "library_code": "CE9001"})
        with self.assertRaisesRegex(ValueError, "还没有库位置"):
            ngs_service.handoff_from_library(self.db, bare["id"])

    def test_d_library_code_is_recognized_like_c_codes(self):
        self.assertEqual(library_codes_in_name("D111.png"), ["D111"])
        self.assertEqual(library_code_stem("D111.png"), "D111")
        self.assertEqual(library_codes_in_name("HD111.png"), ["D111"])
        self.assertEqual(library_code_stem("HD111.png"), "D111")
        self.assertEqual(parse_chain("HD111.png"), "H")
        self.assertEqual(library_codes_in_name("KD111.seq"), ["D111"])
        self.assertEqual(library_code_stem("KD111.seq"), "D111")
        self.assertEqual(parse_chain("KD111.seq"), "K")
        self.assertEqual(library_code_stem("LD111-1_M13F.seq"), "D111")
        self.assertEqual(parse_chain("LD111-1_M13F.seq"), "L")
        self.assertEqual(library_codes_in_name("CD111.png"), [])
        self.assertEqual(library_code_stem("CD111.png"), "")
        self.assertEqual(library_codes_in_name("C223.png"), ["C223"])
        self.assertEqual(library_codes_in_name("HC223-1_M13F.seq"), ["C223"])
        self.assertEqual(library_code_stem("HC223-1_M13F.seq"), "C223")
        self.assertEqual(parse_chain("HC223-1_M13F.seq"), "H")
        for filename in ("S111.png", "HS111.png"):
            self.assertEqual(library_codes_in_name(filename), ["S111"], filename)
            self.assertEqual(library_code_stem(filename), "S111", filename)
        self.assertEqual(library_codes_in_name("LS111.png"), [])

        with self.assertRaisesRegex(ValueError, "S 加数字"):
            service.save(self.db, {
                "build_type": service.BUILD_PHAGE_DISPLAY,
                "library_code": "D111",
            })
        pooled = service.save(self.db, {
            "build_type": service.BUILD_POOLED_BCR,
            "library_code": "d111",
            "target_name": "PD1",
        })
        self.assertEqual(pooled["library_code"], "D111")
        phage = service.save(self.db, {
            "build_type": service.BUILD_PHAGE_DISPLAY,
            "library_code": "S111",
        })
        self.assertEqual(phage["library_code"], "S111")
        c_order = service.save(self.db, {
            "build_type": service.BUILD_POOLED_BCR,
            "library_code": "C223",
        })
        self.assertEqual(c_order["library_code"], "C223")

        preview = service.preflight_upload(self.db, [
            "D111.png",
            "HD111.png",
            "KD111.seq",
            "LD111-1_M13F.seq",
            "CD111.png",
            "HC223.png",
            "HS111.png",
            "LS111.png",
        ])
        loose = next(item for item in preview["summary"] if item["kind"] == "loose")
        self.assertEqual(loose["matched_codes"], ["C223", "D111", "S111"])
        self.assertTrue(any("CD111" in issue["reason"] or "没有建库编号" in issue["reason"] for issue in loose["issues"]))
        self.assertTrue(any("LS111" in issue["reason"] or "没有建库编号" in issue["reason"] for issue in loose["issues"]))

        info = service.upload_library_info(self.db, [{
            "row": 1,
            "target_name": "PD1",
            "library_code": "D111",
            "rna_location": "RNA-D111",
        }])
        self.assertEqual(info["updated"], 1)
        self.assertEqual(self.db.get(MolecularLibraryOrder, pooled["id"]).rna_location, "RNA-D111")
        self.assertEqual(self.db.get(MolecularLibraryOrder, pooled["id"]).library_code, "D111")

    def test_closed_library_types_stay_with_four_people(self):
        plate = service.save(self.db, {"build_type": service.BUILD_PLATE, "library_code": "PLATE1"})
        phage = service.save(self.db, {"build_type": service.BUILD_PHAGE_DISPLAY, "library_code": "S9001"})
        bcr = service.save(self.db, {"build_type": service.BUILD_POOLED_BCR, "library_code": "HKL1"})
        barcode = service.save(self.db, {"build_type": service.BUILD_POOLED_BARCODE, "library_code": "BC1"})
        nano = service.save(self.db, {
            "build_type": service.BUILD_PLASMA_NGS,
            "sample_type": service.SAMPLE_NANO,
            "library_code": "NANO1",
        })
        lite = service.save(self.db, {
            "build_type": service.BUILD_PLASMA_NGS,
            "sample_type": service.SAMPLE_LITE,
            "library_code": "LITE1",
        })
        blank = service.save(self.db, {"build_type": service.BUILD_PLASMA_NGS, "library_code": "BLANK1"})
        closed = {bcr["library_code"], barcode["library_code"], nano["library_code"], lite["library_code"]}
        open_codes = {plate["library_code"], phage["library_code"]}
        page = "molecular.page.library"
        edit = "molecular.library.edit"

        def listed(access, scope=None):
            token = service.bind_closed_library(access)
            try:
                rows = service.get_list(self.db, {}, scope)["items"]
                return {item["library_code"] for item in rows}
            finally:
                service.reset_closed_library(token)

        stranger = closed_library_access([page, edit], False)
        self.assertIsNotNone(stranger)
        self.assertEqual(listed(stranger) & closed, set())
        self.assertTrue(open_codes <= listed(stranger))
        token = service.bind_closed_library(stranger)
        try:
            with self.assertRaises(NotFoundError):
                service._load_order(self.db, bcr["id"])
        finally:
            service.reset_closed_library(token)

        ji_perms = [page, edit, "molecular.library.manage", CLOSED_LIBRARY_VIEW_PERMISSION]
        ji = closed_library_access(ji_perms, False)
        self.assertEqual(closed, listed(ji) & closed)
        self.assertTrue(open_codes <= listed(ji))
        self.assertIsNone(library_type_scope(ji_perms, False))
        token = service.bind_closed_library(ji)
        try:
            changed = service.save(self.db, {"id": plate["id"], "owner": "纪鑫改"})
            self.assertEqual(changed["owner"], "纪鑫改")
            with self.assertRaises(ForbiddenError):
                service.save(self.db, {"id": bcr["id"], "owner": "纪鑫改"})
            self.db.rollback()
            with self.assertRaises(ForbiddenError):
                service.delete_order(self.db, bcr["id"], manage_scope=None)
            self.db.rollback()
            with self.assertRaises(ForbiddenError):
                ngs_service.handoff_from_library(self.db, bcr["id"])
            self.db.rollback()
            options = service.get_options(self.db, None, edit_scope=None, manage_scope=None)
            self.assertNotIn(blank["library_code"], listed(ji))
        finally:
            service.reset_closed_library(token)
        self.assertEqual(ji.view, frozenset(CLOSED_LIBRARY_SLICES))
        self.assertEqual(ji.edit, frozenset())
        self.assertIsNone(options["build_type_scope"])
        for build_type in (service.BUILD_POOLED_BCR, service.BUILD_POOLED_BARCODE, service.BUILD_PLASMA_NGS):
            self.assertNotIn(build_type, options["build_type_edit_scope"])
            self.assertNotIn(build_type, options["build_type_manage_scope"])
        self.assertIn(service.BUILD_PLATE, options["build_type_edit_scope"])
        self.assertIn(service.BUILD_PLATE, options["build_type_manage_scope"])

        yang = closed_library_access([page, edit, CLOSED_LIBRARY_EDIT_PERMISSION], False)
        shi = closed_library_access([page, edit, "molecular.library.manage", CLOSED_LIBRARY_VIEW_PERMISSION, CLOSED_LIBRARY_EDIT_PERMISSION], False)
        self.assertEqual(yang.edit, frozenset(CLOSED_LIBRARY_SLICES))
        self.assertEqual(shi.edit, yang.edit)
        token = service.bind_closed_library(yang)
        try:
            edited = service.save(self.db, {"id": bcr["id"], "owner": "杨静改"})
            self.assertEqual(edited["owner"], "杨静改")
            self.assertIn(bcr["library_code"], listed(yang))
            self.assertIn(blank["library_code"], listed(yang))
            boss_options = service.get_options(self.db, None, edit_scope=None, manage_scope=None)
        finally:
            service.reset_closed_library(token)
        self.assertIsNone(boss_options["build_type_edit_scope"])
        self.assertIsNone(boss_options["build_type_manage_scope"])

        nano_only = ClosedLibraryAccess(view=frozenset({"plasma_nano"}), edit=frozenset())
        lite_only = ClosedLibraryAccess(view=frozenset({"plasma_lite"}), edit=frozenset())
        nano_codes = listed(nano_only)
        lite_codes = listed(lite_only)
        self.assertIn(nano["library_code"], nano_codes)
        self.assertNotIn(lite["library_code"], nano_codes)
        self.assertIn(lite["library_code"], lite_codes)
        self.assertNotIn(nano["library_code"], lite_codes)
        self.assertTrue(nano_codes.isdisjoint({bcr["library_code"], barcode["library_code"], blank["library_code"]}))
        self.assertIn(plate["library_code"], nano_codes)

        keeper = closed_library_access(
            [page, edit, "molecular.library.manage"],
            False,
            "BJ9999",
        )
        self.assertEqual(keeper.view, frozenset())
        self.assertEqual(keeper.edit, frozenset())
        self.assertEqual(listed(keeper) & closed, set())
        self.assertNotIn(blank["library_code"], listed(keeper))
        self.assertTrue(open_codes <= listed(keeper))
        token = service.bind_closed_library(keeper)
        try:
            with self.assertRaises(NotFoundError):
                service.delete_order(self.db, bcr["id"], manage_scope=None)
            self.db.rollback()
            with self.assertRaises(NotFoundError):
                ngs_service.handoff_from_library(self.db, bcr["id"])
            self.db.rollback()
            with self.assertRaises(NotFoundError):
                service.save(self.db, {"id": bcr["id"], "owner": "外人改"})
            self.db.rollback()
            with self.assertRaises(ForbiddenError):
                service.save(self.db, {"build_type": service.BUILD_POOLED_BCR, "library_code": "NOPE1"})
            self.db.rollback()
        finally:
            service.reset_closed_library(token)

        plate_code = "molecular.library.type.plate_single_cell"
        plate_perms = [page, edit, plate_code]
        plate_user = closed_library_access(plate_perms, False, "NB123")
        plate_scope = library_type_scope(plate_perms, False)
        self.assertEqual(plate_scope, frozenset({service.BUILD_PLATE}))
        plate_codes = listed(plate_user, plate_scope)
        self.assertEqual(plate_codes, {plate["library_code"]})

        self.assertIsNone(closed_library_access(plate_perms, True, "BJ1113"))
        self.assertTrue(closed <= listed(None))

    def test_inbound_manager_sees_closed_types_on_inbound_records(self):
        import io
        import tempfile

        from fastapi import UploadFile

        from core.config import get_settings

        manage = "molecular.library_inbound.manage"
        view = "molecular.library_inbound.view"
        keeper_perms = [manage]
        self.assertEqual(closed_library_access(keeper_perms, False, "BJ2667").view, frozenset())
        self.assertEqual(closed_library_access(keeper_perms, False, "BJ2667").edit, frozenset())
        opened = inbound_record_closed_access(keeper_perms, False, "BJ2667")
        self.assertEqual(opened.view, frozenset(CLOSED_LIBRARY_SLICES))
        self.assertEqual(opened.edit, frozenset(CLOSED_LIBRARY_SLICES))
        self.assertIsNone(inbound_record_closed_access(keeper_perms, True, "BJ2667"))
        outsider = inbound_record_closed_access([view], False, "BJ9999")
        self.assertEqual(outsider.view, frozenset())
        self.assertEqual(outsider.edit, frozenset())
        ji_access = inbound_record_closed_access([view, CLOSED_LIBRARY_VIEW_PERMISSION], False)
        self.assertEqual(ji_access.view, frozenset(CLOSED_LIBRARY_SLICES))
        self.assertEqual(ji_access.edit, frozenset())

        def actor(job_no, permissions):
            return UserContext(
                id=1,
                username=job_no,
                display_name=job_no,
                roles=[],
                permissions=permissions,
                is_superuser=False,
                job_no=job_no,
            )

        keeper = actor("BJ2667", keeper_perms)
        stranger = actor("BJ9999", [view])
        ji = actor("BJ1113", [view, CLOSED_LIBRARY_VIEW_PERMISSION])

        def add_order(code, build_type, sample_type, status, batch_no, fridge, batch_key, inbound_on):
            saved = service.save(self.db, {
                "build_type": build_type,
                "sample_type": sample_type,
                "library_code": code,
            })
            row = self.db.get(MolecularLibraryOrder, saved["id"])
            row.status = status
            row.library_batch_no = batch_no
            row.fridge_location = fridge
            if batch_key:
                self.db.add(MolecularLibraryInbound(
                    order_id=row.id,
                    library_code=code,
                    fridge_location=fridge,
                    library_batch_no=batch_no,
                    inbound_on=inbound_on,
                    batch_key=batch_key,
                ))
            self.db.commit()
            return row

        day10 = date(2026, 12, 10)
        day14 = date(2026, 12, 14)
        for index, code in enumerate(("H10A", "H10B")):
            add_order(
                code, service.BUILD_POOLED_BCR, None, service.STATUS_WAIT_INBOUND,
                "LB-A", f"3-4-4-A{index + 1}", "IB-261210-FEF62D", day10,
            )
        for index in range(5):
            add_order(
                f"N14{index}", service.BUILD_PLASMA_NGS, service.SAMPLE_NANO, service.STATUS_WAIT_INBOUND,
                "LB-N", f"3-4-4-B{index + 1}", "IB-261214-BFD13F", day14,
            )
        fe_status = {
            0: service.STATUS_WAIT_INBOUND,
            1: service.STATUS_WAIT_INBOUND,
            2: service.STATUS_WAIT_INBOUND,
            3: service.STATUS_CANCELLED,
            4: service.STATUS_DONE,
        }
        fe_batch = {0: "BATCH-FE", 1: "BATCH-FE", 2: "BATCH-DAY", 3: "BATCH-FE", 4: "BATCH-FE"}
        fe_rows = []
        for index in range(12):
            fe_rows.append(add_order(
                f"H14{index:02d}",
                service.BUILD_POOLED_BCR,
                None,
                fe_status.get(index, service.STATUS_WAIT_INBOUND),
                fe_batch.get(index, "BATCH-REST"),
                f"3-4-4-C{index + 1}" if index < 9 else f"3-4-5-C{index - 8}",
                "IB-261214-FE1372",
                day14,
            ))
        add_order(
            "BC140", service.BUILD_POOLED_BARCODE, None, service.STATUS_WAIT_INBOUND,
            "LB-C", "3-4-4-D1", "IB-261214-BARC01", day14,
        )
        blank = add_order(
            "BL140", service.BUILD_PLASMA_NGS, None, service.STATUS_WAIT_INBOUND,
            "LB-B", "3-4-4-D2", "IB-261214-BLANK1", day14,
        )
        add_order(
            "PL140", service.BUILD_PLATE, None, service.STATUS_WAIT_INBOUND,
            "LB-P", "3-4-4-D3", "IB-261214-PLATE1", day14,
        )
        bare = add_order(
            "BARE1", service.BUILD_POOLED_BCR, None, service.STATUS_WAIT_INBOUND,
            None, None, None, None,
        )

        def batch_counts(context):
            groups = order_routes.inbound_records(self.db, context)["data"]["groups"]
            return {
                group["batch_key"]: len(group["items"])
                for group in groups
                if group.get("batch_key")
            }

        keeper_with_plate_scope = actor(
            "BJ2667",
            [*keeper_perms, "molecular.library.type.plate_single_cell"],
        )
        seen = batch_counts(keeper)
        self.assertEqual(seen, batch_counts(keeper_with_plate_scope))
        self.assertEqual(seen["IB-261210-FEF62D"], 2)
        self.assertEqual(seen["IB-261214-BFD13F"], 5)
        self.assertEqual(seen["IB-261214-FE1372"], 12)
        self.assertEqual(seen["IB-261214-BARC01"], 1)
        self.assertEqual(seen["IB-261214-BLANK1"], 1)
        self.assertEqual(seen["IB-261214-PLATE1"], 1)
        hidden = batch_counts(stranger)
        self.assertEqual(hidden, {"IB-261214-PLATE1": 1})
        ji_seen = batch_counts(ji)
        self.assertEqual(ji_seen["IB-261210-FEF62D"], 2)
        self.assertEqual(ji_seen["IB-261214-BFD13F"], 5)
        self.assertEqual(ji_seen["IB-261214-FE1372"], 12)
        self.assertNotIn("IB-261214-BLANK1", ji_seen)

        library = order_routes.list_orders(
            None,
            self.db,
            actor("BJ2667", ["molecular.page.library", "molecular.library.edit", manage]),
            None,
            False,
        )["data"]
        self.assertEqual({item["library_code"] for item in library["items"]}, {"PL140"})
        self.assertEqual(library["total"], 1)
        blocked = order_routes.inbound_orders(
            order_routes.OrderIdsRequest(ids=[bare.id]),
            self.db,
            actor("BJ2667", ["molecular.library.edit", manage]),
            None,
        )["data"]
        self.assertIn("没有权限", blocked["skipped"][0]["reason"])
        self.assertIsNone(self.db.get(MolecularLibraryOrder, bare.id).fridge_location)

        image_key = inbound.library_batch_image_key("IB-261214-FE1372", "BATCH-FE")
        upload = UploadFile(filename="gel.png", file=io.BytesIO(b"png-bytes"))
        day_upload = UploadFile(filename="day.png", file=io.BytesIO(b"day-bytes"))

        def status_of(row_id):
            self.db.expire_all()
            return self.db.get(MolecularLibraryOrder, row_id).status

        with tempfile.TemporaryDirectory() as temp_dir:
            with patch.object(get_settings(), "repository_root", temp_dir), patch.object(
                inbound, "decrypt_upload_file_if_available", return_value=False
            ):
                with self.assertRaises(NotFoundError):
                    inbound.upload_images(
                        self.db, image_key, [upload], scope=None, closed=order_routes._inbound_closed(stranger),
                    )
                saved = inbound.upload_images(
                    self.db,
                    image_key,
                    [UploadFile(filename="gel.png", file=io.BytesIO(b"png-bytes"))],
                    scope=order_routes._edit_scope(keeper),
                    closed=order_routes._inbound_closed(keeper),
                )
                self.assertEqual(status_of(fe_rows[0].id), service.STATUS_AWAIT_HANDOFF)
                self.assertEqual(status_of(fe_rows[1].id), service.STATUS_AWAIT_HANDOFF)
                self.assertEqual(status_of(fe_rows[2].id), service.STATUS_WAIT_INBOUND)
                self.assertEqual(status_of(fe_rows[3].id), service.STATUS_CANCELLED)
                self.assertEqual(status_of(fe_rows[4].id), service.STATUS_DONE)
                inbound.upload_images(
                    self.db,
                    "IB-261214-FE1372",
                    [day_upload],
                    scope=order_routes._edit_scope(keeper),
                    closed=order_routes._inbound_closed(keeper),
                )
                self.assertEqual(status_of(fe_rows[2].id), service.STATUS_WAIT_INBOUND)
                image = self.db.get(MolecularLibraryInboundImage, saved["images"][0]["id"])
                self.db.delete(image)
                self.db.commit()
                self.assertEqual(status_of(fe_rows[0].id), service.STATUS_AWAIT_HANDOFF)
                again = inbound.upload_images(
                    self.db,
                    image_key,
                    [UploadFile(filename="gel2.png", file=io.BytesIO(b"png-again"))],
                    scope=order_routes._edit_scope(keeper),
                    closed=order_routes._inbound_closed(keeper),
                )
                name, path = inbound.image_file(
                    self.db,
                    again["images"][0]["id"],
                    None,
                    closed=order_routes._inbound_closed(keeper),
                )
                self.assertEqual(name, "gel2.png")
                self.assertTrue(path.is_file())
                with self.assertRaises(NotFoundError):
                    inbound.image_file(
                        self.db,
                        again["images"][0]["id"],
                        None,
                        closed=order_routes._inbound_closed(stranger),
                    )
                with self.assertRaises(NotFoundError):
                    inbound.upload_images(
                        self.db, image_key, [upload], scope=None, closed=order_routes._inbound_closed(ji),
                    )

        listed = order_routes.inbound_records(self.db, keeper)["data"]["groups"]
        first_batch = next(group for group in listed if group["batch_key"] == "IB-261210-FEF62D")
        removed = order_routes.delete_inbound_records(
            order_routes.InboundDeleteRequest(id=first_batch["items"][0]["inbound_id"]),
            self.db,
            keeper_with_plate_scope,
        )["data"]
        self.assertEqual(len(removed["deleted"]), 1)
        self.db.expire_all()
        reopened = self.db.get(MolecularLibraryOrder, removed["deleted"][0]["order_id"])
        self.assertEqual(reopened.status, service.STATUS_WAIT_INBOUND)
        self.assertIsNone(reopened.fridge_location)
        self.assertEqual(batch_counts(keeper)["IB-261210-FEF62D"], 1)
        with self.assertRaises(NotFoundError):
            inbound.delete_records(
                self.db,
                inbound_id=first_batch["items"][1]["inbound_id"],
                scope=None,
                closed=order_routes._inbound_closed(stranger),
            )
        self.assertEqual(self.db.get(MolecularLibraryOrder, blank.id).status, service.STATUS_WAIT_INBOUND)

    def test_checkout_reviewer_sees_closed_types_on_checkout_review(self):
        from modules.discovery.workbench import cell_bank
        from modules.molecular_cell.library_orders import cell_checkout

        manage = "molecular.cell_checkout.manage"
        review = "molecular.library.cell_checkout.review"
        view = "molecular.cell_checkout.view"
        keeper_perms = [manage, review]
        self.assertEqual(closed_library_access(keeper_perms, False, "BJ2667").view, frozenset())
        self.assertEqual(closed_library_access(keeper_perms, False, "BJ2667").edit, frozenset())
        opened = checkout_review_closed_access(keeper_perms, False, "BJ2667")
        self.assertEqual(opened.view, frozenset(CLOSED_LIBRARY_SLICES))
        self.assertEqual(opened.edit, frozenset())
        self.assertIsNone(checkout_review_closed_access(keeper_perms, True, "BJ2667"))
        outsider = checkout_review_closed_access([view], False, "BJ9999")
        self.assertEqual(outsider.view, frozenset())
        self.assertEqual(outsider.edit, frozenset())
        ji_access = checkout_review_closed_access([view, CLOSED_LIBRARY_VIEW_PERMISSION], False)
        self.assertEqual(ji_access.view, frozenset(CLOSED_LIBRARY_SLICES))
        self.assertEqual(ji_access.edit, frozenset())

        def actor(job_no, permissions):
            return UserContext(
                id=1,
                username=job_no,
                display_name=job_no,
                roles=[],
                permissions=permissions,
                is_superuser=False,
                job_no=job_no,
            )

        arrangement = discovery_service.save(self.db, {"project_code": "P-CKO-NANO", "mouse_strain": "RN"})
        nano = service.save(self.db, {
            "build_type": service.BUILD_PLASMA_NGS,
            "sample_type": service.SAMPLE_NANO,
            "library_code": "NANO-CKO",
            "target_name": "PD1",
        })
        plate = service.save(self.db, {
            "build_type": service.BUILD_PLATE,
            "library_code": "PLATE-CKO",
            "target_name": "PD1",
        })
        for order in (nano, plate):
            self.db.get(MolecularLibraryOrder, order["id"]).source_discovery_id = arrangement["discovery_id"]
        self.db.commit()
        plasma_bank = cell_bank.save_record(self.db, {
            "workbench_id": arrangement["id"], "cell_kind": "浆细胞", "cell_count": "4.2E8",
        })
        plate_bank = cell_bank.save_record(self.db, {
            "workbench_id": arrangement["id"], "cell_kind": "脾细胞", "cell_count": "1e7",
        })
        nano_request = cell_checkout.submit(
            self.db, {"order_ids": [nano["id"]], "cell_bank_ids": [plasma_bank["id"]]}, "石兆斌",
        )
        plate_request = cell_checkout.submit(
            self.db, {"order_ids": [plate["id"]], "cell_bank_ids": [plate_bank["id"]]}, "石兆斌",
        )

        keeper = actor("BJ2667", [*keeper_perms, "molecular.library.type.plate_single_cell"])
        stranger = actor("BJ9999", [view, "molecular.library.type.plate_single_cell"])
        listed = {
            row["id"]
            for row in order_routes.cell_checkout_list(
                order_routes.CellCheckoutListRequest(),
                self.db,
                keeper,
            )["data"]["items"]
        }
        self.assertEqual(listed, {nano_request["id"], plate_request["id"]})
        hidden = {
            row["id"]
            for row in order_routes.cell_checkout_list(
                order_routes.CellCheckoutListRequest(),
                self.db,
                stranger,
            )["data"]["items"]
        }
        self.assertEqual(hidden, {plate_request["id"]})
        with self.assertRaises(NotFoundError):
            cell_checkout.review(
                self.db,
                nano_request["id"],
                False,
                "外人",
                closed=order_routes._checkout_closed(stranger),
            )
        reviewed = cell_checkout.review(
            self.db,
            nano_request["id"],
            False,
            "李春兰",
            closed=order_routes._checkout_closed(keeper),
        )
        self.assertEqual(reviewed["status"], "已驳回")

        library = order_routes.list_orders(
            None,
            self.db,
            actor("BJ2667", ["molecular.page.library", "molecular.library.edit", manage, review]),
            None,
            False,
        )["data"]
        self.assertEqual({item["library_code"] for item in library["items"]}, {"PLATE-CKO"})
        found = cell_checkout.candidates(
            self.db,
            {"order_ids": [nano["id"]]},
            closed=order_routes._closed(keeper),
        )
        self.assertEqual((found["order_count"], found["items"]), (0, []))

    def _info_order(self, **kwargs):
        row = MolecularLibraryOrder(
            library_order_id=kwargs.pop("library_order_id"),
            build_type=kwargs.pop("build_type"),
            status=kwargs.pop("status", "建库中"),
            priority="正常",
            started_at=kwargs.pop("started_at", date(2026, 12, 1)),
            finished_at=kwargs.pop("finished_at", date(2026, 12, 2)),
            remark=kwargs.pop("remark", "不要动备注"),
            **kwargs,
        )
        self.db.add(row)
        self.db.commit()
        return row

    def test_upload_info_writes_filled_cells_and_reports_misses(self):
        pooled = self._info_order(
            library_order_id="LIB-INFO-POOLED",
            build_type=service.BUILD_POOLED_BCR,
            target_name="PD1",
            library_code="CE1",
            rna_location="RNA-OLD",
            cdna_location="CD-OLD",
            h_primer_concentration="H-OLD",
            k_primer_concentration="K-OLD",
            library_batch_no="LB-OLD",
        )
        plate = self._info_order(
            library_order_id="LIB-INFO-PLATE",
            build_type=service.BUILD_PLATE,
            target_name="PD1",
            library_code="PL1",
            rna_location="RNA-KEEP",
            h_primer_concentration="H-OLD",
            library_concentration="LIB-OLD",
        )
        self._info_order(
            library_order_id="LIB-INFO-MULTI-A",
            build_type=service.BUILD_POOLED_BARCODE,
            target_name="T-MULTI",
            library_code="M1",
            library_concentration="A",
        )
        # 写入会去掉首尾空格，这里直接落一行带前导空格的编号，才能和 M1 对上两张。
        self.db.execute(
            MolecularLibraryOrder.__table__.insert().values(
                library_order_id="LIB-INFO-MULTI-B",
                build_type=service.BUILD_PLATE,
                status="建库中",
                priority="正常",
                target_name="T-MULTI",
                library_code=" M1",
                library_concentration="B",
                started_at=date(2026, 12, 1),
                finished_at=date(2026, 12, 2),
                remark="不要动备注",
            )
        )
        self.db.commit()
        before = self.db.query(MolecularLibraryOrder).count()
        result = service.upload_library_info(self.db, [
            {
                "row": 1,
                "target_name": " PD1 ",
                "library_code": " CE1 ",
                "rna_location": "  ",
                "cdna_location": "CD-NEW",
                "h_primer_concentration": "H-NEW",
                "build_remark": "建库备注新",
            },
            {
                "row": 3,
                "target_name": "没有的靶点",
                "library_code": "NOPE",
                "cdna_location": "不该出现",
            },
            {
                "row": 4,
                "target_name": "T-MULTI",
                "library_code": "M1",
                "library_concentration": "改不到",
            },
            {
                "row": 5,
                "target_name": "PD1",
                "library_code": "PL1",
                "rna_location": "",
                "h_primer_concentration": "H-NEW",
                "k_primer_concentration": "K-NEW",
                "library_concentration": "LIB-NEW",
            },
            {
                "row": 6,
                "target_name": "PD1",
                "library_code": "",
                "cdna_location": "缺编号不写",
            },
            {"row": 2, "target_name": "  ", "library_code": ""},
        ])
        self.db.refresh(pooled)
        self.db.refresh(plate)
        self.assertEqual(result["updated"], 2)
        self.assertEqual(pooled.rna_location, "RNA-OLD")
        self.assertEqual(pooled.cdna_location, "CD-NEW")
        self.assertEqual(pooled.h_primer_concentration, "H-NEW")
        self.assertEqual(pooled.k_primer_concentration, "K-OLD")
        self.assertEqual(pooled.library_batch_no, "LB-OLD")
        self.assertEqual(pooled.build_remark, "建库备注新")
        self.assertEqual(pooled.remark, "不要动备注")
        self.assertEqual(pooled.target_name, "PD1")
        self.assertEqual(pooled.library_code, "CE1")
        self.assertEqual(pooled.status, "建库中")
        self.assertEqual(pooled.started_at, date(2026, 12, 1))
        self.assertEqual(pooled.finished_at, date(2026, 12, 2))
        self.assertEqual(plate.rna_location, "RNA-KEEP")
        self.assertEqual(plate.h_primer_concentration, "H-OLD")
        self.assertEqual(plate.library_concentration, "LIB-NEW")
        self.assertEqual(plate.status, "建库中")
        self.assertEqual(plate.finished_at, date(2026, 12, 2))
        self.assertEqual(plate.remark, "不要动备注")
        multi = {
            row.library_code: row.library_concentration
            for row in self.db.query(MolecularLibraryOrder).filter(
                MolecularLibraryOrder.target_name == "T-MULTI"
            )
        }
        self.assertEqual(multi, {"M1": "A", " M1": "B"})
        reasons = {item["row"]: item for item in result["skipped"]}
        self.assertEqual(reasons[3]["reason"], "没对上")
        self.assertEqual(reasons[3]["target_name"], "没有的靶点")
        self.assertEqual(reasons[3]["library_code"], "NOPE")
        self.assertEqual(reasons[4]["reason"], "对上多张")
        self.assertEqual(reasons[4]["target_name"], "T-MULTI")
        self.assertEqual(reasons[4]["library_code"], "M1")
        self.assertEqual(reasons[6]["reason"], "缺靶点或建库编号")
        self.assertEqual(result["notices"], [{
            "row": 5,
            "target_name": "PD1",
            "library_code": "PL1",
            "reason": "H、K、L 浓度没写",
        }])
        self.assertEqual(self.db.query(MolecularLibraryOrder).count(), before)
        self.assertNotIn("缺编号不写", [pooled.cdna_location, plate.cdna_location])

        blocked = service.upload_library_info(
            self.db,
            [{"row": 8, "target_name": "PD1", "library_code": "CE1", "cdna_location": "越权"}],
            frozenset({service.BUILD_PLATE}),
        )
        self.db.refresh(pooled)
        self.assertEqual(blocked["updated"], 0)
        self.assertEqual(blocked["skipped"][0]["reason"], "没对上")
        self.assertEqual(pooled.cdna_location, "CD-NEW")

        view_only = service.upload_library_info(
            self.db,
            [{"row": 9, "target_name": "PD1", "library_code": "CE1", "cdna_location": "只看不改"}],
            closed=closed_library_access({CLOSED_LIBRARY_VIEW_PERMISSION}, False),
        )
        self.db.refresh(pooled)
        self.assertEqual(view_only["skipped"][0]["reason"], "不能改")
        self.assertEqual(pooled.cdna_location, "CD-NEW")
        self.assertEqual(pooled.status, "建库中")
        self.assertEqual(pooled.finished_at, date(2026, 12, 2))

    def test_upload_info_skips_hkl_and_sample_only_phage_fields(self):
        phage = service.save(self.db, {
            "build_type": service.BUILD_PHAGE_NGS,
            "sample_source": "phage_display",
            "library_code": "NGS1",
            "target_name": "PH1",
            "library_concentration": "keep-ngs",
        })
        row = self.db.get(MolecularLibraryOrder, phage["id"])
        row.status = "建库中"
        row.started_at = date(2026, 12, 1)
        row.finished_at = date(2026, 12, 2)
        self.db.commit()
        result = service.upload_library_info(
            self.db,
            [{
                "row": 1,
                "target_name": "PH1",
                "library_code": "NGS1",
                "library_concentration": "新浓度",
                "h_primer_concentration": "不写",
            }],
            sample_only=True,
        )
        self.db.refresh(row)
        self.assertEqual(result["updated"], 0)
        self.assertEqual(result["skipped"][0]["reason"], "不能改")
        self.assertEqual(row.library_concentration, "keep-ngs")
        self.assertIsNone(row.h_primer_concentration)
        self.assertEqual(row.status, "建库中")
        self.assertEqual(row.finished_at, date(2026, 12, 2))


def _route_context(method: str, path: str) -> AuditContext:
    context = audit_middleware._build_context(method, path, {}, {"headers": []})
    for full_path, route in api_routes():
        if method in route.methods and compile_path(full_path)[0].match(path):
            audit_middleware.apply_route_audit(context, route)
            break
    return context


def _user(permissions, superuser=False) -> UserContext:
    return UserContext(id=1, username="u", display_name="u", roles=[], permissions=permissions, is_superuser=superuser)


class LibraryOrderRouteTests(unittest.TestCase):
    def test_holder_actions_skip_superuser_and_allow_total_admin(self):
        from modules.auth.permissions import PermissionRequirement

        requirement = PermissionRequirement(("molecular.library_inbound.manage",), holder_only=True)
        with self.assertRaises(HTTPException):
            requirement(UserContext(
                id=1, username="root", display_name="超管", roles=[],
                permissions=["molecular.library_inbound.manage"], is_superuser=True,
            ))
        requirement(UserContext(
            id=1, username="yang", display_name="杨静", roles=[],
            permissions=["molecular.total_admin"], is_superuser=False,
        ))
        with self.assertRaises(HTTPException):
            requirement(UserContext(
                id=1, username="page", display_name="页面", roles=[],
                permissions=["molecular.page.library"], is_superuser=False,
            ))
        requirement(UserContext(
            id=1, username="holder", display_name="管理人", roles=[],
            permissions=["molecular.library_inbound.manage"], is_superuser=False,
        ))
        review = PermissionRequirement(
            ("molecular.library.cell_checkout.review",),
            holder_only=True,
            include_total_admin=False,
        )
        with self.assertRaises(HTTPException):
            review(UserContext(
                id=1, username="yang", display_name="杨静", roles=[],
                permissions=["molecular.total_admin"], is_superuser=False,
            ))
        review(UserContext(
            id=1, username="reviewer", display_name="审核", roles=[],
            permissions=["molecular.library.cell_checkout.review"], is_superuser=False,
        ))

    def test_type_permissions_map_to_build_types(self):
        self.assertEqual(set(LIBRARY_TYPE_PERMISSIONS.values()), set(service.BUILD_TYPE_ORDER))
        self.assertEqual(LIBRARY_SCOPE_TYPES, service.BUILD_TYPE_LABELS)

    def test_type_scope_comes_from_type_permissions(self):
        plate = "molecular.library.type.plate_single_cell"
        phage = "molecular.library.type.phage_display"
        self.assertIsNone(order_routes._type_scope(_user(["molecular.page.library", "molecular.library.edit"])))
        self.assertIsNone(order_routes._type_scope(_user([plate, phage], superuser=True)))
        scoped = _user(["molecular.page.library", plate, "molecular.library.edit"])
        self.assertEqual(order_routes._type_scope(scoped), frozenset({service.BUILD_PLATE}))
        both = _user(["molecular.page.library", plate, phage])
        self.assertEqual(order_routes._type_scope(both), frozenset({service.BUILD_PLATE, service.BUILD_PHAGE_DISPLAY}))
        every = _user(list(LIBRARY_TYPE_PERMISSIONS))
        self.assertEqual(order_routes._type_scope(every), frozenset(LIBRARY_SCOPE_TYPES))
        unrestricted_union = _user([LIBRARY_TYPE_ALL_PERMISSION, plate])
        self.assertIsNone(order_routes._type_scope(unrestricted_union))
        self.assertFalse(phage_ngs_sample_only([LIBRARY_TYPE_ALL_PERMISSION, PHAGE_NGS_SAMPLE_PERMISSION], False))
        sample_user = _user(["molecular.page.library", phage, PHAGE_NGS_SAMPLE_PERMISSION])
        self.assertEqual(order_routes._type_scope(sample_user), frozenset({service.BUILD_PHAGE_DISPLAY}))
        self.assertTrue(phage_ngs_sample_only(sample_user.permissions, False))
        self.assertFalse(
            phage_ngs_sample_only(
                [*sample_user.permissions, "molecular.library.type.phage_ngs"],
                False,
            )
        )
        plate = "molecular.library.type.plate_single_cell"
        phage = "molecular.library.type.phage_display"
        typed = "molecular.library.manage_type.phage_display"
        broad = "molecular.library.manage"
        both = _user(["molecular.page.library", "molecular.library.edit", plate, phage, typed])
        self.assertEqual(
            order_routes._type_scope(both),
            frozenset({service.BUILD_PLATE, service.BUILD_PHAGE_DISPLAY}),
        )
        self.assertEqual(
            library_edit_scope(both.permissions, False),
            frozenset({service.BUILD_PLATE, service.BUILD_PHAGE_DISPLAY}),
        )
        self.assertEqual(library_manage_scope(both), frozenset({service.BUILD_PHAGE_DISPLAY}))
        shi = _user(["molecular.page.library", broad])
        self.assertIsNone(library_edit_scope(shi.permissions, False))
        self.assertIsNone(library_manage_scope(shi))
        ma = _user(["molecular.page.library", broad, plate])
        self.assertEqual(library_manage_scope(ma), frozenset({service.BUILD_PLATE}))
        self.assertEqual(library_edit_scope(ma.permissions, False), frozenset({service.BUILD_PLATE}))
        boss = _user([broad, typed, plate, phage], superuser=True)
        self.assertIsNone(library_edit_scope(boss.permissions, True))
        self.assertEqual(library_manage_scope(boss), frozenset())
        yang = UserContext(
            id=42, username="yang", display_name="杨静", roles=[],
            permissions=[typed, plate, "molecular.total_admin"], is_superuser=False,
        )
        self.assertEqual(library_manage_scope(yang), frozenset({service.BUILD_PLATE}))
        self.assertEqual(library_edit_scope(yang.permissions, False, yang.job_no), frozenset({service.BUILD_PLATE}))
        self.assertEqual(order_routes._edit_scope(yang), frozenset({service.BUILD_PLATE}))
        self.assertFalse(phage_ngs_sample_only(sample_user.permissions, True))
        self.assertTrue(order_routes._sample_only(sample_user))
        bare = _user(["molecular.page.library", "molecular.library.edit", PHAGE_NGS_SAMPLE_PERMISSION])
        self.assertEqual(
            order_routes._type_scope(bare),
            frozenset(set(LIBRARY_SCOPE_TYPES) - {service.BUILD_PHAGE_NGS}),
        )

    def test_phage_manage_type_can_open_delete_and_ngs_handoff(self):
        code = "molecular.library.manage_type.phage_display"
        found: dict[str, tuple[str, ...]] = {}
        for route in order_routes.router.routes:
            if route.path not in {"/delete", "/handoff_ngs"}:
                continue
            for dep in route.dependant.dependencies:
                if isinstance(dep.call, PermissionRequirement):
                    found[route.path] = dep.call.codes
        self.assertIn(code, found["/delete"])
        self.assertIn(code, found["/handoff_ngs"])

    def test_every_library_route_applies_type_scope(self):
        def uses_scope(dependant) -> bool:
            return any(dep.call is order_routes._type_scope or uses_scope(dep) for dep in dependant.dependencies)

        # NGS 入库记录与出库审核独立于文库构建的建库类型范围（molecular.library.type.*），
        # 其余所有文库构建接口（含一键入库、出库申请候选与提交）均须继续注入 _type_scope。
        unscoped_paths = {
            "/cell_checkout/list",
            "/cell_checkout/export",
            "/cell_checkout/review",
            "/cell_checkout/items/{item_id}/qc",
            "/cell_checkout/items/{item_id}/qc_images",
            "/cell_checkout/items/{item_id}/qc_images/{file_name}",
            "/cell_checkout/requests/{request_id}/qc_images",
            "/cell_checkout/requests/{request_id}/qc_images/{file_name}",
            "/inbound_records",
            "/inbound_images",
            "/inbound_image_delete",
            "/inbound_delete",
            "/inbound_images/{image_id}",
        }
        routes = order_routes.router.routes
        self.assertTrue(routes)
        actual_unscoped = {route.path for route in routes if not uses_scope(route.dependant)}
        self.assertEqual(actual_unscoped, unscoped_paths)

    def test_qc_expected_payload_uses_file_manage_permission(self):
        self.assertTrue(
            order_routes._is_qc_conclusion_only(
                {"id": 1, "qc_result": "通过", "_expected": {"qc_result": "待判定"}}
            )
        )

    def test_library_qc_conclusion_save_is_logged_as_qc_action(self):
        """有权限时按实际操作记录；拒绝日志也使用同一操作。"""
        for superuser in (True, False):
            user = UserContext(
                id=1, username="u", display_name="u", roles=[], permissions=[], is_superuser=superuser
            )
            for qc_only, code in ((True, "molecular.library.file.manage"), (False, "molecular.library.edit")):
                context = _route_context("POST", "/api/molecular-cell/library-orders/save")
                token = set_audit_context(context)
                try:
                    if superuser:
                        order_routes._require_save(user, qc_only)
                    else:
                        with self.assertRaises(HTTPException) as denied:
                            order_routes._require_save(user, qc_only)
                        self.assertEqual(denied.exception.status_code, 403)
                finally:
                    reset_audit_context(token)
                with self.subTest(superuser=superuser, qc_only=qc_only):
                    self.assertEqual([action.code for action in context.actions], [code])


class LibraryOrdersHttpPermissionTests(unittest.TestCase):
    def setUp(self):
        from sqlalchemy import create_engine
        from sqlalchemy.orm import sessionmaker
        from sqlalchemy.pool import StaticPool

        from db.session import Base

        self.engine = create_engine(
            "sqlite://",
            connect_args={"check_same_thread": False},
            poolclass=StaticPool,
        )
        Base.metadata.create_all(self.engine)
        self.Session = sessionmaker(bind=self.engine)

    def tearDown(self):
        self.engine.dispose()

    def _make_client(self, permissions: set[str], *, superuser=False):
        from fastapi.testclient import TestClient

        from db.session import get_db
        from main import create_app
        from models.system import SysUser
        from modules.auth.dependencies import get_current_user
        from modules.auth.permissions import get_user_context

        app = create_app()

        def _override_db():
            db = self.Session()
            try:
                yield db
            finally:
                db.close()

        def _override_user():
            return SysUser(id=1, username="tester", display_name="测试员", is_superuser=superuser)

        def _override_ctx():
            return UserContext(
                id=1,
                username="tester",
                display_name="测试员",
                roles=[],
                permissions=permissions,
                is_superuser=superuser,
            )

        app.dependency_overrides[get_db] = _override_db
        app.dependency_overrides[get_current_user] = _override_user
        app.dependency_overrides[get_user_context] = _override_ctx
        return TestClient(app)

    def test_inbound_reads_do_not_grant_management_or_direct_checkout(self):
        prefix = "/api/molecular-cell/library-orders"
        for reader in (
            self._make_client({"molecular.library_inbound.view"}),
            self._make_client({"molecular.library_inbound.manage", "molecular.library.cell_checkout.review"}, superuser=True),
        ):
            self.assertEqual(reader.post(f"{prefix}/inbound_records", json={}).status_code, 200)
            self.assertEqual(reader.post(f"{prefix}/inbound_delete", json={"id": 1}).status_code, 403)
            self.assertEqual(reader.post(f"{prefix}/inbound_image_delete", json={"id": 1}).status_code, 403)
            self.assertEqual(reader.post("/api/discovery/workbench/cell_bank/checkout", json={"id": 1}).status_code, 403)
        cell = self._make_client({"molecular.cell_checkout.view"})
        self.assertEqual(cell.post(f"{prefix}/inbound_records", json={}).status_code, 403)
        self.assertEqual(cell.post("/api/molecular-cell/mrna-library/checkout/list", json={}).status_code, 403)

    def test_library_order_routes_enforce_403_and_allow_matching_permissions(self):
        no_perm = self._make_client(set())
        for method, path, body in (
            ("GET", "/api/molecular-cell/library-orders/options", None),
            ("GET", "/api/molecular-cell/library-orders/recorded_targets", None),
            ("POST", "/api/molecular-cell/library-orders/list", {}),
            ("GET", "/api/molecular-cell/library-orders/by-discovery", None),
            ("POST", "/api/molecular-cell/library-orders/save", {"target_name": "CD3"}),
            ("POST", "/api/molecular-cell/library-orders/handoff", {"items": [{"build_type": "phage_display"}]}),
            ("POST", "/api/molecular-cell/library-orders/delete", {"id": 1}),
            ("POST", "/api/molecular-cell/library-orders/cell_checkout/submit", {"order_ids": [1], "cell_bank_ids": [1]}),
            ("GET", "/api/molecular-cell/library-orders/cell_checkout/list", None),
            ("POST", "/api/molecular-cell/library-orders/cell_checkout/list", {}),
            ("POST", "/api/molecular-cell/library-orders/cell_checkout/review", {"id": 1, "approve": True}),
            ("POST", "/api/molecular-cell/library-orders/files/list", {"order_id": 1}),
            ("POST", "/api/molecular-cell/library-orders/files/delete", {"id": 1}),
            ("POST", "/api/molecular-cell/library-orders/files/update", {"id": 1}),
        ):
            self.assertEqual(no_perm.request(method, path, json=body).status_code, 403, f"{method} {path}")

        viewer = self._make_client({"molecular.page.library"})
        self.assertEqual(viewer.get("/api/molecular-cell/library-orders/options").status_code, 200)
        self.assertEqual(viewer.post("/api/molecular-cell/library-orders/list", json={}).status_code, 200)
        self.assertEqual(viewer.get("/api/molecular-cell/library-orders/cell_checkout/list").status_code, 403)
        self.assertEqual(viewer.post("/api/molecular-cell/library-orders/save", json={"target_name": "CD3"}).status_code, 403)
        self.assertEqual(viewer.post("/api/molecular-cell/library-orders/delete", json={"id": 1}).status_code, 403)
        self.assertEqual(
            viewer.post("/api/molecular-cell/library-orders/cell_checkout/review", json={"id": 1, "approve": True}).status_code,
            403,
        )
        self.assertEqual(viewer.post("/api/molecular-cell/library-orders/files/list", json={"order_id": 1}).status_code, 403)

        detail_viewer = self._make_client({"molecular.page.library_detail"})
        self.assertEqual(detail_viewer.get("/api/molecular-cell/library-orders/options").status_code, 200)
        self.assertEqual(detail_viewer.post("/api/molecular-cell/library-orders/list", json={}).status_code, 403)
        self.assertEqual(detail_viewer.post("/api/molecular-cell/library-orders/files/delete", json={"id": 1}).status_code, 403)

        editor = self._make_client({"molecular.library.edit"})
        self.assertNotEqual(editor.post("/api/molecular-cell/library-orders/save", json={"target_name": "CD3"}).status_code, 403)
        info_body = {"items": [{"row": 1, "target_name": "CD3", "library_code": "NO-SUCH"}]}
        self.assertEqual(viewer.post("/api/molecular-cell/library-orders/upload_info", json=info_body).status_code, 403)
        uploaded = editor.post("/api/molecular-cell/library-orders/upload_info", json=info_body)
        self.assertEqual(uploaded.status_code, 200)
        self.assertEqual(uploaded.json()["data"]["updated"], 0)
        self.assertEqual(uploaded.json()["data"]["skipped"][0]["reason"], "没对上")
        self.assertEqual(
            editor.post("/api/molecular-cell/library-orders/cell_checkout/review", json={"id": 1, "approve": True}).status_code,
            403,
        )
        self.assertEqual(editor.post("/api/molecular-cell/library-orders/files/delete", json={"id": 1}).status_code, 403)

        reviewer = self._make_client({"molecular.library.cell_checkout.review"})
        self.assertEqual(reviewer.get("/api/molecular-cell/library-orders/cell_checkout/list").status_code, 200)
        self.assertEqual(reviewer.post("/api/molecular-cell/library-orders/list", json={}).status_code, 403)
        self.assertEqual(reviewer.post("/api/molecular-cell/library-orders/save", json={"target_name": "CD3"}).status_code, 403)


