"""检测与合成：PCR 点交接才建单。结题只改本单，交接按弹窗新建合成单。"""

import hashlib
import io
import json
import tempfile
import unittest
import zipfile
from datetime import date, datetime
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient
from openpyxl import Workbook, load_workbook
from sqlalchemy import event, func, select

from core.config import get_settings
from core.errors import ConflictError, ForbiddenError, NotFoundError, setup_exception_handlers
from models.discovery import DiscoverySynthesisOrder, DiscoveryWorkbench
from models.supernatant import SynthesisSupernatantWell
from models.system import SysFeatureFlag
from models.target import Target
from models.molecular_cell import (
    MolecularDetectionControl,
    MolecularDetectionElisa,
    MolecularDetectionFacsFile,
    MolecularDetectionFile,
    MolecularDetectionOrder,
    MolecularDetectionTarget,
    MolecularGroupAOrder,
    MolecularLibraryOrder,
    MolecularTransfectionFile,
    MolecularTransfectionItem,
    MolecularTransfectionOrder,
    MolecularTransfectionProtein,
)
from modules.auth.permissions import PermissionRequirement, UserContext
from modules.system.audit_routes import route_audit
from modules.discovery.synthesis_progress.constants import STATUS_SYNTHESIZING
from modules.molecular_cell.detection_synthesis import absorbance, product, routes, service as detection
from modules.molecular_cell.library_orders import service as library_service
from modules.molecular_cell.transfection import service
from support import DbTestCase

TODAY = date(2026, 11, 17)


def _zip_bytes(members: dict[str, bytes]) -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        for name, payload in members.items():
            archive.writestr(name, payload)
    return buffer.getvalue()


class DetectionSynthesisTests(DbTestCase):
    tables = (
        Target,
        DiscoverySynthesisOrder,
        DiscoveryWorkbench,
        SynthesisSupernatantWell,
        MolecularGroupAOrder,
        MolecularLibraryOrder,
        MolecularTransfectionOrder,
        MolecularTransfectionProtein,
        MolecularTransfectionItem,
        MolecularTransfectionFile,
        MolecularDetectionOrder,
        MolecularDetectionFile,
        MolecularDetectionTarget,
        MolecularDetectionControl,
        MolecularDetectionElisa,
        MolecularDetectionFacsFile,
    )

    def setUp(self):
        super().setUp()
        clock = patch("modules.molecular_cell.transfection.service.today_local", return_value=TODAY)
        clock.start()
        self.addCleanup(clock.stop)

    def _count(self):
        return int(self.db.scalar(select(func.count()).select_from(MolecularDetectionOrder)) or 0)

    def _one(self):
        return self.db.scalar(select(MolecularDetectionOrder))

    def _pcr(self, **fields):
        payload = {
            "transfection_type": service.TYPE_PCR,
            "project_code": "P9",
            "study_type": "抗体发现",
            "pm": "李四",
            "target_name": "PD1",
            "target_codes": ["t1"],
            "target_type": "单抗",
            "mouse_strain": "RL",
            "synthesis_code": "CODE-1",
            "batch_label": "批次A",
            "priority": "加急",
            "supply_mode": "合成到货",
            "transfected_on": "2026-11-10",
            "finished_on": "2026-11-14",
            "pcr_rows": [
                {"plate_no": "B01", "heavy_chain": "H1", "light_chain": "L1"},
                {"plate_no": "B02", "heavy_chain": "H2", "light_chain": "L2"},
                {"plate_no": " B02 ", "heavy_chain": "H3", "light_chain": "L3"},
            ],
            **fields,
        }
        order = service.save(self.db, payload, created_by="张三")
        source = self.db.get(MolecularTransfectionOrder, order["id"])
        detection.ensure_for_transfection(self.db, source, created_by="张三")
        self.db.commit()
        return order

    def _handoff(self, row_id, **kwargs):
        payload = {
            "synthesis_code": "CODE-1",
            "synthetic_count": 3,
            "batch_label": "批次A",
        }
        payload.update(kwargs)
        created_by = payload.pop("created_by", None)
        return detection.handoff_plasmid(self.db, row_id, created_by=created_by, **payload)

    def test_finished_pcr_creates_once_and_keeps_manual_fields(self):
        order = service.save(self.db, {
            "transfection_type": service.TYPE_PCR,
            "project_code": "P9",
            "pm": "李四",
            "target_name": "PD1",
            "mouse_strain": "RL",
            "transfected_on": "2026-11-10",
            "finished_on": "2026-11-14",
            "pcr_rows": [
                {"plate_no": "B01", "heavy_chain": "H1", "light_chain": "L1"},
                {"plate_no": "B02", "heavy_chain": "H2", "light_chain": "L2"},
            ],
        }, created_by="张三")
        self.assertEqual(self._count(), 0)
        self.assertEqual(order["status"], service.STATUS_AWAIT_HANDOFF)
        service.batch_save(self.db, [{"id": order["id"], "remark": "批量保存不建检测单"}])
        self.assertEqual(self._count(), 0)
        handed = service.handoff_to_detection(self.db, order["id"], created_by="张三")
        self.assertEqual(handed["order"]["status"], service.STATUS_DONE)
        self.assertEqual(self._count(), 1)
        row = self._one()
        self.assertTrue(row.detection_order_id.startswith("DET-"))
        self.assertEqual(row.source_transfection_order_id, order["transfection_order_id"])
        self.assertEqual(row.source_status, detection.PROGRESS_AWAIT)
        self.assertEqual(row.project_code, "P9")
        self.assertEqual(row.target_name, "PD1")
        self.assertEqual(row.plate_nos, ["B01", "B02"])
        self.assertEqual(row.transfection_type, service.TYPE_PCR)
        self.assertEqual(row.status, detection.STATUS_OPEN)
        detection.save(self.db, {"id": row.id, "species": "人"})
        service.save(self.db, {"id": order["id"], "remark": "再存一次"})
        self.assertEqual(self._count(), 1)
        self.assertEqual(self._one().species, "人")
        self.assertEqual(self._one().source_status, detection.PROGRESS_AWAIT)
        self.assertEqual(self.db.get(MolecularTransfectionOrder, order["id"]).status, service.STATUS_DONE)
        with self.assertRaisesRegex(ValueError, "已交接到检测与合成"):
            service.handoff_to_detection(self.db, order["id"])

    def test_without_finished_date_or_plasmid_or_cancelled_does_not_create(self):
        service.save(self.db, {"transfection_type": service.TYPE_PCR, "transfected_on": "2026-11-10"})
        service.save(self.db, {
            "transfection_type": service.TYPE_PLASMID,
            "transfected_on": "2026-11-10",
            "finished_on": "2026-11-14",
        })
        cancelled = service.save(self.db, {"transfection_type": service.TYPE_PCR})
        service.save(self.db, {
            "id": cancelled["id"],
            "status": service.STATUS_CANCELLED,
            "transfected_on": "2026-11-10",
            "finished_on": "2026-11-14",
        })
        self.assertEqual(self._count(), 0)

    def test_source_discovery_id_comes_from_library(self):
        library = library_service.save(self.db, {
            "build_type": library_service.BUILD_PLATE,
            "source_project_code": "P1",
            "target_name": "PD1",
            "pm": "李四",
        })
        stored = self.db.get(MolecularLibraryOrder, library["id"])
        stored.source_discovery_id = "DSC-261107-VHMD"
        self.db.commit()
        created = service.handoff_from_library(self.db, library["id"], created_by="张三")
        service.save(self.db, {
            "id": created["id"],
            "transfected_on": "2026-11-10",
            "finished_on": "2026-11-14",
        })
        self.assertEqual(self._count(), 0)
        service.handoff_to_detection(self.db, created["id"], created_by="张三")
        self.assertEqual(self._one().source_discovery_id, "DSC-261107-VHMD")

    def _discovery_status(self, discovery_id):
        return self.db.scalar(
            select(DiscoveryWorkbench.status).where(DiscoveryWorkbench.discovery_id == discovery_id)
        )

    def test_screen_progress_syncs_only_the_three_and_keeps_other_statuses(self):
        kept = "自定义,规划中,待冲击,待检测,检测中,待测序,已完成,单细胞"
        self.db.add(DiscoveryWorkbench(discovery_id="DSC-SYNC", status=kept))
        self.db.add(DiscoveryWorkbench(discovery_id="DSC-OTHER", status="待建库"))
        self.db.commit()
        self._pcr()
        row = self._one()
        row.source_discovery_id = "DSC-SYNC"
        self.db.commit()

        plain = routes.SaveRequest.model_validate({"id": row.id, "source_status": "检测中"}).model_dump(
            exclude_unset=True, by_alias=True,
        )
        self.assertNotIn("sync_discovery", plain)
        flagged = routes.SaveRequest.model_validate({
            "id": row.id, "source_status": "检测完成", "sync_discovery": True,
        }).model_dump(exclude_unset=True, by_alias=True)
        self.assertIs(flagged["sync_discovery"], True)

        listed = detection.batch_save(self.db, [{"id": row.id, "source_status": "检测中"}])
        self.assertEqual(listed["items"][0]["source_status"], "检测中")
        self.assertEqual(listed["items"][0]["status"], detection.STATUS_OPEN)
        synced_now = "规划中,待冲击,待测序,检测中,已完成,单细胞"
        self.assertEqual(self._discovery_status("DSC-SYNC"), synced_now)

        for progress in ("已送测", "可合成", "已完成"):
            with self.assertRaisesRegex(ValueError, "进度只允许"):
                detection.save(self.db, {"id": row.id, "source_status": progress})
            self.db.refresh(row)
            self.assertEqual(row.source_status, "检测中")
            self.assertEqual(self._discovery_status("DSC-SYNC"), synced_now)
        finished = detection.save(self.db, {"id": row.id, "source_status": "检测完成"})
        self.assertEqual(finished["source_status"], "检测完成")
        self.assertEqual(finished["display_status"], "检测完成")
        self.assertEqual(finished["screen_status"], "检测完成")
        self.assertEqual(self._discovery_status("DSC-SYNC"), synced_now)
        detection.save(self.db, {"id": row.id, "source_status": "检测中"})
        self.assertEqual(self._discovery_status("DSC-OTHER"), "待建库")

        again = detection.save(self.db, {
            "id": row.id,
            "source_status": "待检测",
            "sync_discovery": True,
        })
        self.assertEqual(again["status"], detection.STATUS_OPEN)
        self.assertEqual(
            self._discovery_status("DSC-SYNC"),
            "规划中,待冲击,待测序,待检测,已完成,单细胞",
        )

        row.source_discovery_id = None
        self.db.commit()
        empty = detection.save(self.db, {"id": row.id, "source_status": "检测中", "sync_discovery": True})
        self.assertEqual(empty["source_status"], "检测中")
        self.assertEqual(
            self._discovery_status("DSC-SYNC"),
            "规划中,待冲击,待测序,待检测,已完成,单细胞",
        )

        row.source_discovery_id = "   "
        self.db.commit()
        blank = detection.save(self.db, {"id": row.id, "source_status": "检测中", "sync_discovery": True})
        self.assertEqual(blank["source_status"], "检测中")
        self.assertEqual(
            self._discovery_status("DSC-SYNC"),
            "规划中,待冲击,待测序,待检测,已完成,单细胞",
        )

        row.source_discovery_id = "DSC-MISSING"
        self.db.commit()
        missing = detection.save(self.db, {"id": row.id, "source_status": "检测中", "sync_discovery": True})
        self.assertEqual(missing["source_status"], "检测中")
        self.assertEqual(missing["status"], detection.STATUS_OPEN)
        self.assertEqual(self._discovery_status("DSC-OTHER"), "待建库")
        self.assertIsNone(self._discovery_status("DSC-MISSING"))

    def test_same_screen_progress_still_syncs_discovery_and_keeps_conclusion(self):
        self.db.add(DiscoveryWorkbench(discovery_id="DSC-261027-D99AV5", status="待建库"))
        self.db.add(DiscoveryWorkbench(discovery_id="DSC-OTHER", status="待测序"))
        self.db.commit()
        self._pcr()
        row = self._one()
        row.source_discovery_id = "DSC-261027-D99AV5"
        row.source_status = "检测中"
        self.db.commit()
        self.assertEqual(row.status, detection.STATUS_OPEN)

        same = {
            "id": row.id,
            "source_status": "检测中",
            "sync_discovery": True,
        }
        detection.require_status_only(same)

        listed = detection.save(self.db, {"id": row.id, "source_status": "检测中"})
        self.assertEqual(listed["source_status"], "检测中")
        self.assertEqual(listed["status"], detection.STATUS_OPEN)
        self.assertEqual(self._discovery_status("DSC-261027-D99AV5"), "待建库,检测中")

        saved = detection.save(self.db, same, status_only=True)
        self.assertEqual(saved["source_status"], "检测中")
        self.assertEqual(saved["status"], detection.STATUS_OPEN)
        self.assertEqual(self._discovery_status("DSC-261027-D99AV5"), "待建库,检测中")
        self.assertEqual(self._discovery_status("DSC-OTHER"), "待测序")

        untouched = detection.save(self.db, {"id": row.id, "species": "人"})
        self.assertEqual(untouched["species"], "人")
        self.assertEqual(self._discovery_status("DSC-261027-D99AV5"), "待建库,检测中")

    def test_list_save_syncs_detecting_and_repeat_keeps_other_status(self):
        self.db.add(DiscoveryWorkbench(discovery_id="DSC-LIST", status="待建库"))
        self.db.commit()
        self._pcr()
        row = self._one()
        row.source_discovery_id = "DSC-LIST"
        self.db.commit()

        first = detection.batch_save(self.db, [{"id": row.id, "source_status": "检测中"}])
        self.assertEqual(first["items"][0]["source_status"], "检测中")
        self.assertEqual(self._discovery_status("DSC-LIST"), "待建库,检测中")

        again = detection.batch_save(self.db, [{"id": row.id, "source_status": "检测中"}])
        self.assertEqual(again["items"][0]["source_status"], "检测中")
        self.assertEqual(self._discovery_status("DSC-LIST"), "待建库,检测中")

        with self.assertRaisesRegex(ValueError, "进度只允许"):
            detection.batch_save(self.db, [{"id": row.id, "source_status": "已送测"}])
        self.db.refresh(row)
        self.assertEqual(row.source_status, "检测中")
        self.assertEqual(self._discovery_status("DSC-LIST"), "待建库,检测中")

        row.source_discovery_id = None
        self.db.commit()
        empty = detection.batch_save(self.db, [{"id": row.id, "source_status": "检测中"}])
        self.assertEqual(empty["items"][0]["source_status"], "检测中")
        self.assertEqual(self._discovery_status("DSC-LIST"), "待建库,检测中")

    def test_new_detection_syncs_await_and_existing_order_does_not_rewrite(self):
        self.db.add(DiscoveryWorkbench(
            discovery_id="DSC-261107-VHMD",
            status="待测序,检测完成,已取消",
        ))
        self.db.commit()
        library = library_service.save(self.db, {
            "build_type": library_service.BUILD_PLATE,
            "source_project_code": "P1",
            "target_name": "PD1",
            "pm": "李四",
        })
        stored = self.db.get(MolecularLibraryOrder, library["id"])
        stored.source_discovery_id = "DSC-261107-VHMD"
        self.db.commit()
        created = service.handoff_from_library(self.db, library["id"], created_by="张三")
        service.save(self.db, {
            "id": created["id"],
            "transfected_on": "2026-11-10",
            "finished_on": "2026-11-14",
        })
        self.assertEqual(self._count(), 0)
        service.handoff_to_detection(self.db, created["id"], created_by="张三")
        made = self._one()
        self.assertEqual(made.source_status, detection.PROGRESS_AWAIT)
        self.assertEqual(made.status, detection.STATUS_OPEN)
        self.assertEqual(self._discovery_status("DSC-261107-VHMD"), "待测序,待检测,已取消")

        work = self.db.scalar(
            select(DiscoveryWorkbench).where(DiscoveryWorkbench.discovery_id == "DSC-261107-VHMD")
        )
        work.status = "待建库,单细胞"
        self.db.commit()
        source = self.db.get(MolecularTransfectionOrder, created["id"])
        again = detection.ensure_for_transfection(self.db, source)
        self.db.commit()
        self.assertEqual(again.id, made.id)
        self.assertEqual(again.source_status, detection.PROGRESS_AWAIT)
        self.assertEqual(self._discovery_status("DSC-261107-VHMD"), "待建库,单细胞")

    def test_direct_conclude_does_not_create_downstream(self):
        self._pcr()
        row = self._one()
        before_tx = int(self.db.scalar(select(func.count()).select_from(MolecularTransfectionOrder)) or 0)
        before_syn = int(self.db.scalar(select(func.count()).select_from(DiscoverySynthesisOrder)) or 0)
        with self.assertRaisesRegex(ValueError, "只有检测完成时才能结题"):
            detection.conclude(self.db, row.id, from_workbench=True)
        saved = detection.conclude(self.db, row.id)
        self.assertEqual(saved["status"], detection.STATUS_CLOSED)
        self.assertEqual(saved["screen_status"], detection.DISPLAY_FINISHED)
        self.assertIsNone(saved["conclusion"])
        self.assertIsNone(saved["synthesis_order_id"])
        self.assertEqual(int(self.db.scalar(select(func.count()).select_from(MolecularTransfectionOrder)) or 0), before_tx)
        self.assertEqual(int(self.db.scalar(select(func.count()).select_from(DiscoverySynthesisOrder)) or 0), before_syn)
        with self.assertRaisesRegex(ValueError, "已经结题"):
            detection.conclude(self.db, row.id)
        with self.assertRaisesRegex(ValueError, "已经结题"):
            self._handoff(row.id)

    def test_plasmid_handoff_uses_detection_number_and_leaves_transfection(self):
        order = self._pcr(synthetic_count=None)
        source = self.db.get(MolecularTransfectionOrder, order["id"])
        before_status = source.status
        before_updated = source.updated_at
        before_plasmid = int(self.db.scalar(
            select(func.count()).select_from(MolecularTransfectionOrder).where(
                MolecularTransfectionOrder.transfection_type == service.TYPE_PLASMID
            )
        ) or 0)
        row = self._one()
        self.assertEqual(detection.serialize_rows(self.db, [row])[0]["source_synthesis_code"], "CODE-1")
        result = self._handoff(
            row.id,
            synthesis_code="POP-9",
            synthetic_count=7,
            batch_label="弹窗批次",
            created_by="王五",
        )
        synthesis = self.db.scalar(select(DiscoverySynthesisOrder))
        self.assertEqual(synthesis.order_no, row.detection_order_id)
        self.assertTrue(synthesis.order_no.startswith("DET-"))
        self.assertFalse(synthesis.order_no.startswith("TRF-"))
        self.assertEqual(synthesis.synthesis_order_id, result["synthesis_order_id"])
        self.assertEqual(synthesis.project_code, "P9")
        self.assertEqual(synthesis.study_type, "抗体发现")
        self.assertEqual(synthesis.pm, "李四")
        self.assertEqual(synthesis.target_name, "PD1")
        self.assertEqual([code.upper() for code in synthesis.target_codes], ["T1"])
        self.assertEqual(synthesis.target_type, "单抗")
        self.assertEqual(synthesis.mouse_strain, "RL")
        self.assertEqual(synthesis.synthesis_code, "POP-9")
        self.assertEqual(synthesis.batch_label, "弹窗批次")
        self.assertEqual(synthesis.priority, "加急")
        self.assertEqual(synthesis.supply_mode, "合成到货")
        self.assertEqual(synthesis.synthetic_count, 7)
        self.assertIsNone(synthesis.synthetic_date)
        self.assertIsNone(synthesis.arrival_date)
        self.assertEqual(synthesis.status, STATUS_SYNTHESIZING)
        self.db.refresh(source)
        self.assertEqual(source.status, before_status)
        self.assertEqual(source.updated_at, before_updated)
        self.assertEqual(int(self.db.scalar(
            select(func.count()).select_from(MolecularTransfectionOrder).where(
                MolecularTransfectionOrder.transfection_type == service.TYPE_PLASMID
            )
        ) or 0), before_plasmid)
        concluded = self._one()
        self.assertEqual(concluded.status, detection.STATUS_HANDED)
        self.assertEqual(concluded.conclusion, detection.CONCLUSION_PLASMID)
        self.assertEqual(concluded.synthesis_order_id, synthesis.synthesis_order_id)
        handed_view = detection.serialize_rows(self.db, [concluded])[0]
        self.assertEqual(handed_view["display_status"], detection.DISPLAY_DONE)
        self.assertEqual(handed_view["screen_status"], detection.DISPLAY_FINISHED)
        with self.assertRaisesRegex(ValueError, "已经交接"):
            self._handoff(row.id, synthesis_code="POP-2", synthetic_count=1, batch_label="另一批")
        self.assertEqual(int(self.db.scalar(select(func.count()).select_from(DiscoverySynthesisOrder)) or 0), 1)
        with self.assertRaisesRegex(ValueError, "已经交接"):
            detection.conclude(self.db, row.id)
        self.db.refresh(concluded)
        self.assertEqual(concluded.status, detection.STATUS_HANDED)

    def test_workbench_handoff_and_conclude_sync_discovery_list_does_not(self):
        self.db.add(DiscoveryWorkbench(discovery_id="DSC-HAND", status="待噬菌体,待检测,检测中"))
        self.db.add(DiscoveryWorkbench(discovery_id="DSC-CLOSE", status="待噬菌体,待检测,检测中,检测完成"))
        self.db.add(DiscoveryWorkbench(discovery_id="DSC-LIST", status="待噬菌体,待检测"))
        self.db.commit()

        self._pcr(project_code="P-LIST")
        listed = self.db.scalar(select(MolecularDetectionOrder).where(MolecularDetectionOrder.project_code == "P-LIST"))
        listed.source_discovery_id = "DSC-LIST"
        self.db.commit()
        self._handoff(listed.id)
        self.assertEqual(listed.status, detection.STATUS_HANDED)
        self.assertEqual(self._discovery_status("DSC-LIST"), "待噬菌体,待检测")

        self._pcr(project_code="P-LIST-CLOSE")
        list_closed = self.db.scalar(
            select(MolecularDetectionOrder).where(MolecularDetectionOrder.project_code == "P-LIST-CLOSE")
        )
        list_closed.source_discovery_id = "DSC-LIST"
        self.db.commit()
        detection.conclude(self.db, list_closed.id)
        self.assertEqual(list_closed.status, detection.STATUS_CLOSED)
        self.assertEqual(self._discovery_status("DSC-LIST"), "待噬菌体,待检测")

        self._pcr(project_code="P-HAND")
        handed = self.db.scalar(select(MolecularDetectionOrder).where(MolecularDetectionOrder.project_code == "P-HAND"))
        handed.source_discovery_id = "DSC-HAND"
        handed.source_status = detection.DISPLAY_FINISHED
        self.db.commit()
        result = self._handoff(handed.id, from_workbench=True)
        self.assertEqual(result["order"]["status"], detection.STATUS_OPEN)
        self.assertEqual(result["order"]["display_status"], detection.DISPLAY_FINISHED)
        self.assertEqual(result["order"]["screen_status"], detection.DISPLAY_FINISHED)
        self.assertEqual(result["order"]["conclusion"], detection.CONCLUSION_SCREEN)
        self.assertIsNone(result["synthesis_order_id"])
        self.assertEqual(self._discovery_status("DSC-HAND"), "待噬菌体,检测完成")
        self.assertIsNone(self.db.scalar(select(DiscoverySynthesisOrder).where(
            DiscoverySynthesisOrder.order_no == handed.detection_order_id
        )))

        self._pcr(project_code="P-CLOSE")
        closed = self.db.scalar(select(MolecularDetectionOrder).where(MolecularDetectionOrder.project_code == "P-CLOSE"))
        closed.source_discovery_id = "DSC-CLOSE"
        closed.source_status = detection.DISPLAY_FINISHED
        self.db.commit()
        saved = detection.conclude(self.db, closed.id, from_workbench=True)
        self.assertEqual(saved["status"], detection.STATUS_CLOSED)
        self.assertEqual(saved["display_status"], detection.DISPLAY_CLOSED)
        self.assertEqual(saved["screen_status"], detection.DISPLAY_FINISHED)
        self.assertEqual(self._discovery_status("DSC-CLOSE"), "待噬菌体,结题")

        listed_after = self._handoff(handed.id)
        self.assertEqual(listed_after["order"]["status"], detection.STATUS_HANDED)
        self.assertEqual(listed_after["order"]["display_status"], detection.DISPLAY_DONE)
        self.assertEqual(listed_after["order"]["screen_status"], detection.DISPLAY_FINISHED)
        self.assertEqual(self._discovery_status("DSC-HAND"), "待噬菌体,检测完成")

        self._pcr(project_code="P-EMPTY")
        empty = self.db.scalar(select(MolecularDetectionOrder).where(MolecularDetectionOrder.project_code == "P-EMPTY"))
        empty.source_discovery_id = None
        empty.source_status = detection.DISPLAY_FINISHED
        self.db.commit()
        empty_handed = self._handoff(empty.id, from_workbench=True)
        self.assertEqual(empty_handed["order"]["status"], detection.STATUS_OPEN)
        self.assertEqual(self._discovery_status("DSC-HAND"), "待噬菌体,检测完成")

        self._pcr(project_code="P-MISS")
        missing = self.db.scalar(select(MolecularDetectionOrder).where(MolecularDetectionOrder.project_code == "P-MISS"))
        missing.source_discovery_id = "DSC-MISSING"
        missing.source_status = detection.DISPLAY_FINISHED
        self.db.commit()
        missing_closed = detection.conclude(self.db, missing.id, from_workbench=True)
        self.assertEqual(missing_closed["status"], detection.STATUS_CLOSED)
        self.assertIsNone(self._discovery_status("DSC-MISSING"))
        self.assertEqual(self._discovery_status("DSC-CLOSE"), "待噬菌体,结题")

    def test_popup_count_is_required_and_blank_supply_is_internal(self):
        order = self._pcr(pcr_rows=[], synthetic_count=None, supply_mode="内部转染")
        source = self.db.get(MolecularTransfectionOrder, order["id"])
        source.supply_mode = ""
        source.synthetic_count = None
        self.db.commit()
        row = self._one()
        with self.assertRaisesRegex(ValueError, "合成个数"):
            detection.handoff_plasmid(
                self.db, row.id, synthesis_code="C", synthetic_count=None, batch_label="B",
            )
        with self.assertRaisesRegex(ValueError, "送测转码"):
            detection.handoff_plasmid(
                self.db, row.id, synthesis_code="  ", synthetic_count=2, batch_label="B",
            )
        self.assertEqual(int(self.db.scalar(select(func.count()).select_from(DiscoverySynthesisOrder)) or 0), 0)
        self._handoff(row.id, synthesis_code="C", synthetic_count=6, batch_label="B")
        synthesis = self.db.scalar(select(DiscoverySynthesisOrder))
        self.assertEqual(synthesis.synthetic_count, 6)
        self.assertEqual(synthesis.synthesis_code, "C")
        self.assertEqual(synthesis.batch_label, "B")
        self.assertEqual(synthesis.supply_mode, "内部转染")
        self.assertIsNone(synthesis.synthetic_date)
        self.assertIsNone(synthesis.arrival_date)
        self.assertEqual(synthesis.status, STATUS_SYNTHESIZING)

    def test_popup_count_overrides_transfection_count(self):
        self._pcr(synthetic_count=4)
        self._handoff(self._one().id, synthetic_count=9)
        synthesis = self.db.scalar(select(DiscoverySynthesisOrder))
        self.assertEqual(synthesis.synthetic_count, 9)

    def _facs_csv(self, a1="10", a2="20"):
        header = "," + ",".join(str(column) for column in range(1, 13))
        return (
            "统计项,%Parent\n"
            f"{header}\n"
            f"A,{a1},{a2},0,0,0,0,0,0,0,0,0,0\n"
        ).encode()

    def test_workbench_handoff_attaches_result_xlsx_and_list_handoff_does_not(self):
        from modules.molecular_cell.detection_synthesis import result_xlsx

        self.assertEqual(
            result_xlsx.collect_positive_rows([{
                "rows": [
                    ["编号", "hTFR1", "CHO-S"],
                    ["P-A1", "√", "×"],
                    ["P-A2", "×", "×"],
                    ["P-A3", "√", "√"],
                ],
            }]),
            [["编号", "hTFR1", "CHO-S"], ["P-A1", "√", "×"]],
        )
        self.assertEqual(
            result_xlsx.collect_positive_rows([{
                "rows": [["编号", "hTFR1"], ["P-A1", "√"], ["P-A2", "×"]],
            }]),
            [["编号", "hTFR1"], ["P-A1", "√"]],
        )
        self.assertEqual(result_xlsx.facs_species_headers([{"name": "CHO-S-hTFR1(T)-V5(P)"}]), ["hTFR1"])
        self.assertEqual(result_xlsx.facs_species_headers([{"name": "CHO-hGPR158-Flag"}]), ["hGPR158"])
        self.assertEqual(result_xlsx.facs_species_headers([{"name": "CHO-S-dPD1(T)"}]), ["dPD1"])
        self.assertEqual(result_xlsx.facs_species_headers([{"name": "CHO-S"}, {"name": "HEK293"}]), ["CHO-S", "293"])
        self.assertEqual(
            result_xlsx.facs_species_headers([{"name": "CHO-S-hTFR1-"}], [{"detect_target": "293"}]),
            ["hTFR1", "293"],
        )
        self.assertEqual(result_xlsx.facs_cell_header("CHO-S-hTFR1"), "")
        self.assertEqual(result_xlsx.match_plate_label("NBTR2-H-1.xlsx", ["NBTR2-BC-1", "NBTR2-BC-2"]), "NBTR2-BC-1")
        human = [[None] * 12 for _ in range(8)]
        cyno = [[None] * 12 for _ in range(8)]
        human[0][0] = 20
        cyno[0][0] = 10
        merged = result_xlsx.detection_result_book(
            plates=[
                {
                    "original_name": "热图_TFR1-H-BC-60_261210.csv",
                    "matrix": human,
                    "created_at": "2026-12-16 15:20:03",
                    "positive": result_xlsx.positive_mask(human, 15),
                    "detect_target": "CHO-S-hTFR1-",
                },
                {
                    "original_name": "热图_TFR1-F-BC-60_261210.csv",
                    "matrix": cyno,
                    "created_at": "2026-12-16 15:20:04",
                    "positive": result_xlsx.positive_mask(cyno, 15),
                    "detect_target": "CHO-S-fTFR1-",
                },
            ],
            plate_nos=["TFR1-BC-60"],
            controls=[{"name": "CHO-S-hTFR1-"}, {"name": "CHO-S-fTFR1-"}],
            threshold=15,
            target="CD71",
        )
        self.assertEqual(len(merged["sheets"]), 1)
        self.assertEqual(merged["sheets"][0]["name"], "TFR1-BC-60")
        self.assertEqual(merged["sheets"][0]["rows"][0], ["编号", "hTFR1", "fTFR1"])
        self.assertEqual(merged["sheets"][0]["rows"][1], ["TFR1-BC-60A1", "√", "×"])
        page_human_mask = [[False] * 12 for _ in range(8)]
        page_cyno_mask = [[False] * 12 for _ in range(8)]
        page_cyno_mask[0][0] = True
        page_ticks = result_xlsx.detection_result_book(
            plates=[
                {
                    "original_name": "热图_TFR1-H-BC-60_261210.csv",
                    "matrix": human,
                    "created_at": "2026-12-16 15:20:03",
                    "positive": page_human_mask,
                    "detect_target": "CHO-S-hTFR1-",
                },
                {
                    "original_name": "热图_TFR1-F-BC-60_261210.csv",
                    "matrix": cyno,
                    "created_at": "2026-12-16 15:20:04",
                    "positive": page_cyno_mask,
                    "detect_target": "CHO-S-fTFR1-",
                },
            ],
            plate_nos=["TFR1-BC-60"],
            controls=[{"name": "CHO-S-hTFR1-"}, {"name": "CHO-S-fTFR1-"}],
            threshold=0.01,
            target="CD71",
        )
        self.assertEqual(page_ticks["sheets"][0]["rows"][1], ["TFR1-BC-60A1", "×", "√"])
        only_human = result_xlsx.detection_result_book(
            plates=[{
                "original_name": "热图_TFR1-H-BC-60_261210.csv",
                "matrix": human,
                "created_at": "2026-12-16 15:20:03",
                "positive": result_xlsx.positive_mask(human, 15),
                "detect_target": "CHO-S-hTFR1(T)-V5(P)",
            }],
            plate_nos=["TFR1-BC-60"],
            controls=[{"name": "CHO-S-hTFR1(T)-V5(P)"}],
            threshold=15,
            target="CD71",
        )
        self.assertEqual(only_human["sheets"][0]["rows"][0], ["编号", "hTFR1"])
        cho_only = result_xlsx.detection_result_book(
            plates=[{
                "original_name": "热图_TFR1-H-BC-60_261210.csv",
                "matrix": human,
                "created_at": "2026-12-16 15:20:03",
                "positive": result_xlsx.positive_mask(human, 15),
                "detect_target": "CHO-S-hTFR1-",
            }],
            plate_nos=["TFR1-BC-60"],
            controls=[{"name": "CHO-S-hTFR1-"}, {"name": "CHO-S"}, {"name": "HEK293"}],
            threshold=15,
            target="CD71",
        )
        self.assertEqual(cho_only["sheets"][0]["rows"][0], ["编号", "hTFR1", "CHO-S", "293"])
        self.assertEqual(cho_only["sheets"][0]["rows"][1], ["TFR1-BC-60A1", "√", "", ""])
        cho_matrix = [[None] * 12 for _ in range(8)]
        hek_matrix = [[None] * 12 for _ in range(8)]
        cho_matrix[0][0] = 8
        hek_matrix[0][0] = 9
        cho_filled = result_xlsx.detection_result_book(
            plates=[
                {
                    "original_name": "热图_TFR1-H-BC-60_261210.csv",
                    "matrix": human,
                    "created_at": "2026-12-16 15:20:03",
                    "positive": result_xlsx.positive_mask(human, 15),
                    "detect_target": "CHO-S-hTFR1-",
                },
                {
                    "original_name": "热图_CHO-S-60_261210.csv",
                    "matrix": cho_matrix,
                    "created_at": "2026-12-16 15:20:05",
                    "positive": result_xlsx.positive_mask(cho_matrix, 15),
                    "detect_target": "CHO-S",
                },
                {
                    "original_name": "热图_HEK293-60_261210.csv",
                    "matrix": hek_matrix,
                    "created_at": "2026-12-16 15:20:06",
                    "positive": result_xlsx.positive_mask(hek_matrix, 15),
                    "detect_target": "HEK293",
                },
            ],
            plate_nos=["TFR1-BC-60"],
            controls=[{"name": "CHO-S-hTFR1-"}, {"name": "CHO-S"}, {"name": "HEK293"}],
            threshold=15,
            target="CD71",
        )
        self.assertEqual([sheet["name"] for sheet in cho_filled["sheets"]], ["TFR1-BC-60"])
        cho_sheet = cho_filled["sheets"][0]
        self.assertEqual(cho_sheet["rows"][0], ["编号", "hTFR1", "CHO-S", "293"])
        self.assertEqual(
            next(row for row in cho_sheet["rows"] if row[0] == "TFR1-BC-60A1"),
            ["TFR1-BC-60A1", "√", "×", "×"],
        )
        self.assertEqual(
            result_xlsx.collect_positive_rows([cho_sheet]),
            [["编号", "hTFR1", "CHO-S", "293"], ["TFR1-BC-60A1", "√", "×", "×"]],
        )
        self.assertEqual(
            result_xlsx.collect_positive_rows([{
                "rows": [
                    ["编号", "hTFR1", "CHO-S", "293"],
                    ["P-A1", "×", "×", "√"],
                    ["P-A2", "√", "×", "√"],
                ],
            }]),
            [["编号", "hTFR1", "CHO-S", "293"], ["P-A2", "√", "×", "√"]],
        )

        self._pcr()
        listed = self._one()
        self._handoff(listed.id)
        self.assertFalse(any(
            item.file_kind == detection.RESULT_XLSX_KIND
            for item in self.db.scalars(select(MolecularDetectionFile).where(MolecularDetectionFile.order_id == listed.id))
        ))

        self._pcr(project_code="P8")
        bare = self.db.scalar(select(MolecularDetectionOrder).where(MolecularDetectionOrder.project_code == "P8"))
        bare.source_status = detection.DISPLAY_FINISHED
        self.db.commit()
        handed_bare = self._handoff(bare.id, from_workbench=True)
        self.assertEqual(handed_bare["order"]["status"], detection.STATUS_OPEN)
        self.assertEqual(handed_bare["order"]["display_status"], detection.DISPLAY_FINISHED)
        self.assertEqual(handed_bare["order"]["result_excel"], "")
        self.assertFalse(any(
            item.file_kind == detection.RESULT_XLSX_KIND
            for item in self.db.scalars(select(MolecularDetectionFile).where(MolecularDetectionFile.order_id == bare.id))
        ))

        self._pcr(project_code="P7", target_name="CD71", pcr_rows=[{"plate_no": "TFR1-BC-60"}])
        order = self.db.scalar(select(MolecularDetectionOrder).where(MolecularDetectionOrder.project_code == "P7"))
        order.plate_nos = ["TFR1-BC-60"]
        order.source_status = detection.DISPLAY_FINISHED
        self.db.add(MolecularDetectionControl(order_id=order.id, sort_no=0, name="CHO-S-hTFR1-"))
        self.db.commit()
        with tempfile.TemporaryDirectory() as temp_dir:
            with patch.object(get_settings(), "repository_root", temp_dir):
                detection.add_archive(
                    self.db, order.id, "热图_TFR1-H-对照板.csv", self._facs_csv("1", "1"), placement="product",
                )
                saved = detection.add_archive(
                    self.db, order.id, "热图_TFR1-H-BC-60_261210.csv", self._facs_csv("10", "20"), placement="product",
                )
                heat_id = next(
                    item["id"] for item in saved["files"] if item["original_name"] == "热图_TFR1-H-BC-60_261210.csv"
                )
                opened = product.get_product(self.db, order.id)
                product.save_well_overrides(
                    self.db, heat_id, "product", {"A1": True}, opened["content_version"],
                )
                handed = self._handoff(order.id, from_workbench=True)
                result = next(
                    item for item in handed["order"]["files"] if item["file_kind"] == detection.RESULT_XLSX_KIND
                )
                self.assertEqual(handed["order"]["result_excel"], result["original_name"])
                self.assertTrue(result["product_upload"])
                self.assertNotIn(result["original_name"], [
                    item["original_name"] for item in product.get_product(self.db, order.id)["facs_reads"]
                ])
                path, name = detection.file_download(self.db, result["id"])
                self.assertEqual(name, result["original_name"])
                workbook = load_workbook(path)
                self.assertEqual(workbook.sheetnames[0], "TFR1-BC-60")
                self.assertEqual(workbook.sheetnames[-1], "汇总")
                plate_rows = list(workbook[workbook.sheetnames[0]].iter_rows(values_only=True))
                self.assertEqual(plate_rows[0], ("编号", "hTFR1"))
                marks = {row[0]: row[1] for row in plate_rows[1:]}
                self.assertEqual(marks["TFR1-BC-60A1"], "√")
                self.assertEqual(marks["TFR1-BC-60A2"], "√")
                summary_rows = list(workbook["汇总"].iter_rows(values_only=True))
                self.assertEqual(summary_rows[0], ("编号", "hTFR1"))
                self.assertEqual({row[0] for row in summary_rows[1:]}, {"TFR1-BC-60A1", "TFR1-BC-60A2"})
                self.assertNotIn("热图_TFR1-H-对照板.csv", workbook.sheetnames)

        self._pcr(project_code="P6", pcr_rows=[{"plate_no": "TFR1-BC-61"}])
        broken = self.db.scalar(select(MolecularDetectionOrder).where(MolecularDetectionOrder.project_code == "P6"))
        with tempfile.TemporaryDirectory() as temp_dir:
            with patch.object(get_settings(), "repository_root", temp_dir):
                detection.add_archive(
                    self.db, broken.id, "热图_TFR1-H-BC-61_261210.csv", self._facs_csv("10", "20"), placement="product",
                )
                with patch(
                    "modules.molecular_cell.detection_synthesis.result_xlsx.attach_handoff_result",
                    side_effect=RuntimeError("boom"),
                ):
                    broken.source_status = detection.DISPLAY_FINISHED
                    self.db.commit()
                    failed = self._handoff(broken.id, from_workbench=True)
                self.assertEqual(failed["order"]["status"], detection.STATUS_OPEN)
                self.assertEqual(failed["order"]["result_excel"], "")
                self.assertIsNone(self.db.scalar(select(DiscoverySynthesisOrder).where(
                    DiscoverySynthesisOrder.order_no == broken.detection_order_id
                )))

    def test_upload_zip_lists_members_and_each_can_be_downloaded(self):
        self._pcr()
        row = self._one()
        content = _zip_bytes({
            "dir/read.ab1": b"ABI",
            "read.fastq": b"FAST",
            "sheet.xlsx": b"XLSX",
            "asm.clc": b"CLC",
            "report.pdf": b"%PDF",
            "__MACOSX/._read.ab1": b"JUNK",
            ".DS_Store": b"STORE",
        })
        with tempfile.TemporaryDirectory() as temp_dir:
            with patch.object(get_settings(), "repository_root", temp_dir):
                saved = detection.add_archive(self.db, row.id, "reads.zip", content, uploaded_by="张三")
                files = {item["original_name"]: item for item in saved["files"]}
                self.assertEqual(files["reads.zip"]["file_kind"], detection.ARCHIVE_KIND)
                self.assertEqual(files["read.ab1"]["file_kind"], "abi")
                self.assertEqual(files["read.fastq"]["file_kind"], "fast")
                self.assertEqual(files["sheet.xlsx"]["file_kind"], "table")
                self.assertEqual(files["asm.clc"]["file_kind"], "clc")
                self.assertEqual(files["report.pdf"]["file_kind"], "other")
                self.assertNotIn("._read.ab1", files)
                self.assertNotIn(".DS_Store", files)
                for name, expected in {
                    "read.ab1": b"ABI",
                    "read.fastq": b"FAST",
                    "sheet.xlsx": b"XLSX",
                    "asm.clc": b"CLC",
                    "report.pdf": b"%PDF",
                }.items():
                    path, download_name = detection.file_download(self.db, files[name]["id"])
                    self.assertEqual(download_name, name)
                    self.assertEqual(Path(path).read_bytes(), expected)
                zip_path, zip_name = detection.file_download(self.db, files["reads.zip"]["id"])
                self.assertEqual(zip_name, "reads.zip")
                self.assertEqual(Path(zip_path).read_bytes(), content)
                self.db.expire_all()
                still = detection.serialize_rows(self.db, [self.db.get(MolecularDetectionOrder, row.id)])[0]
                self.assertEqual({item["original_name"] for item in still["files"]}, set(files))
                second_content = _zip_bytes({"only.csv": b"CSV"})
                both = detection.add_archive(
                    self.db, row.id, "next.zip", second_content, uploaded_by="张三",
                )
                self.assertEqual(
                    {item["original_name"] for item in both["files"]},
                    {"reads.zip", "read.ab1", "read.fastq", "sheet.xlsx", "asm.clc", "report.pdf", "next.zip", "only.csv"},
                )
                by_name = {item["original_name"]: item for item in both["files"]}
                csv_path, csv_name = detection.file_download(self.db, by_name["only.csv"]["id"])
                self.assertEqual(csv_name, "only.csv")
                self.assertEqual(Path(csv_path).read_bytes(), b"CSV")
                first_member, first_member_name = detection.file_download(self.db, by_name["read.ab1"]["id"])
                self.assertEqual(first_member_name, "read.ab1")
                self.assertEqual(Path(first_member).read_bytes(), b"ABI")
                kept_zip, kept_zip_name = detection.file_download(self.db, by_name["reads.zip"]["id"])
                self.assertEqual(kept_zip_name, "reads.zip")
                self.assertEqual(Path(kept_zip).read_bytes(), content)
                next_path, next_name = detection.file_download(self.db, by_name["next.zip"]["id"])
                self.assertEqual(next_name, "next.zip")
                self.assertEqual(Path(next_path).read_bytes(), second_content)
                kept = detection.delete_file(self.db, by_name["only.csv"]["id"])
                self.assertEqual(
                    {item["original_name"] for item in kept["files"]},
                    {"reads.zip", "read.ab1", "read.fastq", "sheet.xlsx", "asm.clc", "report.pdf", "next.zip"},
                )
                next_zip = next(item for item in kept["files"] if item["original_name"] == "next.zip")
                after_next = detection.delete_file(self.db, next_zip["id"])
                self.assertEqual(
                    {item["original_name"] for item in after_next["files"]},
                    {"reads.zip", "read.ab1", "read.fastq", "sheet.xlsx", "asm.clc", "report.pdf"},
                )
                first_archive = next(
                    item for item in after_next["files"] if item["file_kind"] == detection.ARCHIVE_KIND
                )
                cleared = detection.delete_file(self.db, first_archive["id"])
                self.assertEqual(cleared["files"], [])
                loose = detection.add_archive(self.db, row.id, "notes.txt", b"PLAIN", uploaded_by="张三")
                loose_files = {item["original_name"]: item for item in loose["files"]}
                self.assertEqual(loose_files["notes.txt"]["file_kind"], "other")
                txt_path, txt_name = detection.file_download(self.db, loose_files["notes.txt"]["id"])
                self.assertEqual(txt_name, "notes.txt")
                self.assertEqual(Path(txt_path).read_bytes(), b"PLAIN")
                pdf = detection.add_archive(self.db, row.id, "alone.pdf", b"%PDF-direct")
                pdf_files = {item["original_name"]: item for item in pdf["files"]}
                self.assertEqual(pdf_files["alone.pdf"]["file_kind"], "other")
                pdf_path, pdf_name = detection.file_download(self.db, pdf_files["alone.pdf"]["id"])
                self.assertEqual(pdf_name, "alone.pdf")
                self.assertEqual(Path(pdf_path).read_bytes(), b"%PDF-direct")
                abi = detection.add_archive(self.db, row.id, "alone.ab1", b"ABI2")
                abi_files = {item["original_name"]: item for item in abi["files"]}
                self.assertEqual(abi_files["alone.ab1"]["file_kind"], "abi")
                abi_path, abi_name = detection.file_download(self.db, abi_files["alone.ab1"]["id"])
                self.assertEqual(abi_name, "alone.ab1")
                self.assertEqual(Path(abi_path).read_bytes(), b"ABI2")
                with self.assertRaisesRegex(ValueError, "文件内容为空"):
                    detection.add_archive(self.db, row.id, "empty.pdf", b"")
                self.db.expire_all()
                kept_loose = detection.serialize_rows(self.db, [self.db.get(MolecularDetectionOrder, row.id)])[0]
                self.assertEqual(
                    {item["original_name"] for item in kept_loose["files"]},
                    {"notes.txt", "alone.pdf", "alone.ab1"},
                )

    def test_archive_rejects_odd_compression_and_oversized_member(self):
        self._pcr()
        row = self._one()
        odd = io.BytesIO()
        with zipfile.ZipFile(odd, "w", compression=zipfile.ZIP_BZIP2) as archive:
            archive.writestr("read.ab1", b"ABI")
        with tempfile.TemporaryDirectory() as temp_dir:
            with patch.object(get_settings(), "repository_root", temp_dir):
                with self.assertRaisesRegex(ValueError, "普通 zip"):
                    detection.add_archive(self.db, row.id, "odd.zip", odd.getvalue())
                with patch.object(detection, "_member_byte_limit", return_value=8):
                    with self.assertRaisesRegex(ValueError, "大小限制"):
                        detection.add_archive(
                            self.db, row.id, "big.zip", _zip_bytes({"read.ab1": b"0123456789abcdef"}),
                        )
                self.assertEqual(
                    int(self.db.scalar(select(func.count()).select_from(MolecularDetectionFile)) or 0),
                    0,
                )

    def _upload(self, name, payload, content_type="application/octet-stream"):
        return SimpleNamespace(filename=name, file=io.BytesIO(payload), content_type=content_type)

    def _file_count(self):
        return int(self.db.scalar(select(func.count()).select_from(MolecularDetectionFile)) or 0)

    def test_sequencing_upload_accepts_over_50mb_and_rejects_over_500mb(self):
        self.assertEqual(get_settings().upload_max_mb, 50)
        self._pcr()
        row = self._one()
        payload = b"A" * (get_settings().upload_max_bytes + 1)
        with tempfile.TemporaryDirectory() as temp_dir:
            with patch.object(get_settings(), "repository_root", temp_dir):
                saved = detection.upload_file(
                    self.db, row.id, self._upload("reads.ab1", payload), uploaded_by="张三",
                )
                stored = next(item for item in saved["files"] if item["original_name"] == "reads.ab1")
                self.assertEqual(stored["byte_size"], len(payload))
                self.assertFalse(stored["product_upload"])
                path, name = detection.file_download(self.db, stored["id"])
                self.assertEqual(name, "reads.ab1")
                self.assertEqual(Path(path).stat().st_size, len(payload))
                kept = self._file_count()
                with self.assertRaisesRegex(ValueError, "不能超过 50MB"):
                    detection.upload_file(
                        self.db, row.id, self._upload("plate.xlsx", payload), placement="product",
                    )
                with self.assertRaisesRegex(ValueError, "不能超过 50MB"):
                    product.upload_elisa_file(self.db, 1, self._upload("plate.xlsx", payload))
                with self.assertRaisesRegex(ValueError, "不能超过 50MB"):
                    product.upload_facs_file(self.db, row.id, self._upload("plot.fcs", payload))
                self.assertEqual(self._file_count(), kept)

                class _Claimed:
                    def __init__(self, size):
                        self.size = size

                    def __len__(self):
                        return self.size

                class _Once:
                    def read(self, n=-1):
                        return _Claimed(n if isinstance(n, int) and n >= 0 else 0)

                huge = SimpleNamespace(filename="huge.fastq", file=_Once(), content_type="application/octet-stream")
                with self.assertRaisesRegex(ValueError, "不能超过 500MB"):
                    detection.upload_file(self.db, row.id, huge, uploaded_by="张三")
                self.assertEqual(self._file_count(), kept)

    def test_sequencing_archive_member_cap_is_500mb(self):
        self.assertEqual(detection._member_byte_limit(None), detection.SEQUENCING_UPLOAD_MAX_BYTES)
        self.assertEqual(detection._member_byte_limit("product"), get_settings().upload_max_bytes * 4)
        self._pcr()
        row = self._one()
        content = _zip_bytes({"read.ab1": b"ABI"})
        real_infolist = zipfile.ZipFile.infolist

        def declared(size):
            def infolist(archive):
                infos = real_infolist(archive)
                infos[0].file_size = size
                return infos
            return infolist

        with tempfile.TemporaryDirectory() as temp_dir:
            with patch.object(get_settings(), "repository_root", temp_dir):
                with patch.object(zipfile.ZipFile, "infolist", declared(get_settings().upload_max_bytes * 4 + 1)):
                    saved = detection.add_archive(self.db, row.id, "reads.zip", content, uploaded_by="张三")
                names = {item["original_name"] for item in saved["files"]}
                self.assertIn("read.ab1", names)
                self.assertIn("reads.zip", names)
                with patch.object(
                    zipfile.ZipFile, "infolist", declared(detection.SEQUENCING_UPLOAD_MAX_BYTES + 1),
                ):
                    with self.assertRaisesRegex(ValueError, "超过大小限制"):
                        detection.add_archive(self.db, row.id, "over.zip", content, uploaded_by="张三")
                with patch.object(
                    zipfile.ZipFile, "infolist", declared(get_settings().upload_max_bytes * 4 + 1),
                ):
                    with self.assertRaisesRegex(ValueError, "超过大小限制"):
                        detection.add_archive(
                            self.db, row.id, "product.zip", content, uploaded_by="张三", placement="product",
                        )

    def test_progress_starts_at_await_and_save_does_not_touch_pcr(self):
        order = self._pcr()
        source = self.db.get(MolecularTransfectionOrder, order["id"])
        source.status = service.STATUS_SENT
        self.db.flush()
        created = self._one()
        self.db.delete(created)
        self.db.flush()
        self.db.refresh(source)
        before_updated = source.updated_at
        made = detection.ensure_for_transfection(self.db, source)
        self.assertEqual(made.source_status, detection.PROGRESS_AWAIT)
        self.db.refresh(source)
        self.assertEqual(source.status, service.STATUS_SENT)
        self.assertEqual(source.updated_at, before_updated)
        saved = detection.save(self.db, {"id": made.id, "source_status": "检测中"})
        self.assertEqual(saved["source_status"], "检测中")
        self.assertEqual(saved["status"], detection.STATUS_OPEN)
        for progress in ("已送测", "可合成", "已完成", ""):
            with self.assertRaisesRegex(ValueError, "进度只允许"):
                detection.save(self.db, {"id": made.id, "source_status": progress})
        finished = detection.save(self.db, {"id": made.id, "source_status": "检测完成"})
        self.assertEqual(finished["source_status"], "检测完成")
        self.assertEqual(finished["screen_status"], "检测完成")
        self.db.refresh(source)
        self.assertEqual(source.status, service.STATUS_SENT)
        self.assertEqual(source.updated_at, before_updated)
        self.db.refresh(made)
        self.assertEqual(made.source_status, "检测完成")

    def test_list_attaches_live_pcr_rows_and_does_not_write_them_back(self):
        order = self._pcr()
        source = self.db.get(MolecularTransfectionOrder, order["id"])
        before_rows = [dict(item) for item in source.pcr_rows]
        before_updated = source.updated_at
        row = self._one()
        self.assertNotIn("pcr_rows", MolecularDetectionOrder.__table__.columns)
        saved = detection.save(self.db, {"id": row.id, "pcr_rows": [], "species": "人"})
        self.assertEqual(saved["species"], "人")
        self.assertEqual(saved["pcr_rows"], before_rows)
        self.db.refresh(source)
        self.assertEqual(source.pcr_rows, before_rows)
        self.assertEqual(source.updated_at, before_updated)
        self.assertEqual(self.db.get(MolecularDetectionOrder, row.id).plate_nos, ["B01", "B02"])
        service.save(self.db, {"id": source.id, "pcr_rows": [
            {"plate_no": "Z9", "heavy_chain": "HZ", "light_chain": "LZ"},
        ]})
        listed = detection.get_list(self.db, {})
        item = next(entry for entry in listed["items"] if entry["id"] == row.id)
        self.assertEqual(item["pcr_rows"], [
            {"plate_no": "Z9", "heavy_chain": "HZ", "light_chain": "LZ", "quantity": None},
        ])
        stored = self.db.get(MolecularDetectionOrder, row.id)
        self.assertEqual(stored.plate_nos, ["B01", "B02"])
        self.assertEqual(stored.source_status, detection.PROGRESS_AWAIT)

    def test_ready_tile_filters_progress_and_keeps_open_status(self):
        self._pcr(project_code="P-OPEN")
        self._pcr(project_code="P-READY")
        self._pcr(project_code="P-CLOSED")
        open_row = self.db.scalar(select(MolecularDetectionOrder).where(MolecularDetectionOrder.project_code == "P-OPEN"))
        ready_row = self.db.scalar(select(MolecularDetectionOrder).where(MolecularDetectionOrder.project_code == "P-READY"))
        closed_row = self.db.scalar(select(MolecularDetectionOrder).where(MolecularDetectionOrder.project_code == "P-CLOSED"))
        ready_row.source_status = "可合成"
        closed_row.source_status = "可合成"
        self.db.commit()
        detection.conclude(self.db, closed_row.id)

        ready = detection.get_list(self.db, {"source_status": "可合成"})
        self.assertEqual({item["id"] for item in ready["items"]}, {ready_row.id, closed_row.id})
        self.assertNotIn(open_row.id, {item["id"] for item in ready["items"]})
        self.assertEqual(ready["stats"]["可合成"], 2)
        self.assertEqual(ready["stats"]["进行中"], 2)
        self.assertEqual(ready["stats"]["结题"], 1)
        self.assertEqual(ready["stats"]["已合成"], 0)
        self.assertEqual(ready["stats"]["已结题"], 0)

        opened = detection.get_list(self.db, {"status": "进行中"})
        self.assertEqual({item["id"] for item in opened["items"]}, {open_row.id, ready_row.id})
        self.assertNotIn(closed_row.id, {item["id"] for item in opened["items"]})
        self.assertEqual(opened["stats"]["进行中"], 2)
        self.assertEqual(opened["stats"]["可合成"], 2)
        self.assertEqual(opened["stats"]["结题"], 1)

        with self.assertRaisesRegex(ValueError, "进度不正确"):
            detection.get_list(self.db, {"source_status": "检测中"})

    def test_display_status_overrides_later_rules_and_filters_by_shown_word(self):
        def add(num, **kwargs):
            row = MolecularDetectionOrder(
                detection_order_id=f"DET-SHOW-{num}",
                source_transfection_id=100 + num,
                source_transfection_order_id=f"T-SHOW-{num}",
                project_code=f"P{num}",
                source_status=kwargs.get("source_status", detection.PROGRESS_AWAIT),
                status=kwargs.get("status", detection.STATUS_OPEN),
                test_sent_on=kwargs.get("test_sent_on"),
                synthesis_on=kwargs.get("synthesis_on"),
                synthesis_order_id=kwargs.get("synthesis_order_id"),
            )
            self.db.add(row)
            self.db.flush()
            return row

        def attach(order, name, path, when):
            self.db.add(MolecularDetectionFile(
                order_id=order.id,
                file_kind="abi" if name.endswith(".ab1") else "other",
                original_name=name,
                storage_path=path,
                byte_size=3,
                created_at=when,
            ))

        waiting = add(1)
        testing = add(2, source_status="检测中")
        closed = add(3, source_status="检测中", status="结题")
        legacy_closed = add(4, status="已结题")
        handed = add(5, status="已合成", synthesis_order_id="SYN-1")
        linked = add(6, synthesis_order_id="SYN-2")
        sending = add(7, source_status="检测完成", test_sent_on=date(2026, 12, 16))
        early_file = add(8, test_sent_on=date(2026, 12, 16))
        ready = add(9, source_status="检测中", status="结题", test_sent_on=date(2026, 12, 16))
        product_only = add(10, test_sent_on=date(2026, 12, 16))
        stamped = add(11, source_status="检测中", synthesis_on=date(2026, 12, 17))
        dated_ready = add(
            12, status="已合成", synthesis_order_id="SYN-3",
            test_sent_on=date(2026, 12, 16), synthesis_on=date(2026, 12, 18),
        )
        attach(
            early_file, "old.ab1",
            f"/detection_synthesis/{early_file.detection_order_id}/old.ab1",
            datetime(2026, 12, 15, 9, 0, 0),
        )
        attach(
            ready, "new.ab1",
            f"/detection_synthesis/{ready.detection_order_id}/new.ab1",
            datetime(2026, 12, 16, 15, 0, 0),
        )
        attach(
            product_only, "heat.png",
            f"/detection_synthesis/{product_only.detection_order_id}/product/heat.png",
            datetime(2026, 12, 16, 15, 0, 0),
        )
        attach(
            dated_ready, "late.ab1",
            f"/detection_synthesis/{dated_ready.detection_order_id}/late.ab1",
            datetime(2026, 12, 16, 18, 0, 0),
        )
        self.db.commit()

        listed = {item["id"]: item for item in detection.get_list(self.db, {"limit": 50})["items"]}
        self.assertEqual(listed[waiting.id]["display_status"], "待检测")
        self.assertEqual(listed[testing.id]["display_status"], "检测中")
        self.assertEqual(listed[closed.id]["display_status"], "结题")
        self.assertEqual(listed[closed.id]["status"], "结题")
        self.assertEqual(listed[legacy_closed.id]["display_status"], "结题")
        self.assertEqual(listed[handed.id]["display_status"], "已完成")
        self.assertEqual(listed[handed.id]["screen_status"], "检测完成")
        self.assertEqual(listed[handed.id]["status"], "已合成")
        self.assertIsNone(listed[handed.id]["synthesis_on"])
        self.assertEqual(listed[stamped.id]["display_status"], "已合成")
        self.assertEqual(listed[stamped.id]["status"], "进行中")
        self.assertEqual(listed[stamped.id]["source_status"], "检测中")
        self.assertEqual(listed[dated_ready.id]["display_status"], "已完成")
        self.assertEqual(listed[dated_ready.id]["status"], "已合成")
        self.assertEqual(listed[linked.id]["display_status"], "已完成")
        self.assertEqual(listed[sending.id]["screen_status"], "检测完成")
        self.assertEqual(listed[sending.id]["display_status"], "送测中")
        self.assertEqual(listed[sending.id]["source_status"], "检测完成")
        self.assertEqual(listed[early_file.id]["display_status"], "送测中")
        self.assertEqual(listed[ready.id]["display_status"], "可合成")
        self.assertEqual(listed[ready.id]["status"], "结题")
        self.assertEqual(listed[product_only.id]["display_status"], "送测中")

        ready_rows = detection.get_list(self.db, {
            "field_filters": [{"field": "source_status", "values": ["可合成"]}],
        })
        self.assertEqual({item["id"] for item in ready_rows["items"]}, {ready.id})
        sending_rows = detection.get_list(self.db, {
            "field_filters": [{"field": "source_status", "values": ["送测中"]}],
        })
        self.assertEqual(
            {item["id"] for item in sending_rows["items"]},
            {sending.id, early_file.id, product_only.id},
        )
        closed_rows = detection.get_list(self.db, {
            "field_filters": [{"field": "source_status", "values": ["结题"]}],
        })
        self.assertEqual({item["id"] for item in closed_rows["items"]}, {closed.id, legacy_closed.id})
        synthesized_rows = detection.get_list(self.db, {
            "field_filters": [{"field": "source_status", "values": ["已合成"]}],
        })
        self.assertEqual({item["id"] for item in synthesized_rows["items"]}, {stamped.id})
        done_rows = detection.get_list(self.db, {
            "field_filters": [{"field": "source_status", "values": ["已完成"]}],
        })
        self.assertEqual({item["id"] for item in done_rows["items"]}, {handed.id, linked.id, dated_ready.id})
        counts = {
            item["value"]: item["count"]
            for item in detection.get_column_values(self.db, {"field": "source_status"})["items"]
        }
        self.assertEqual(counts, {
            "待检测": 1, "检测中": 1, "结题": 2, "送测中": 3, "可合成": 1, "已合成": 1, "已完成": 3,
        })

    def test_legacy_progress_display_matches_header_filter_and_screen(self):
        sent = MolecularDetectionOrder(
            detection_order_id="DET-LEGACY-SENT",
            source_transfection_id=201,
            source_transfection_order_id="T-LEGACY-SENT",
            project_code="P-SENT",
            source_status="已送测",
            status=detection.STATUS_OPEN,
        )
        ready = MolecularDetectionOrder(
            detection_order_id="DET-LEGACY-READY",
            source_transfection_id=202,
            source_transfection_order_id="T-LEGACY-READY",
            project_code="P-READY",
            source_status="可合成",
            status=detection.STATUS_OPEN,
        )
        waiting = MolecularDetectionOrder(
            detection_order_id="DET-LEGACY-WAIT",
            source_transfection_id=203,
            source_transfection_order_id="T-LEGACY-WAIT",
            project_code="P-WAIT",
            source_status=detection.PROGRESS_AWAIT,
            status=detection.STATUS_OPEN,
            test_sent_on=date(2026, 12, 16),
        )
        self.db.add_all([sent, ready, waiting])
        self.db.commit()

        listed = {item["id"]: item for item in detection.get_list(self.db, {"limit": 50})["items"]}
        self.assertEqual(listed[sent.id]["display_status"], "送测中")
        self.assertEqual(listed[sent.id]["screen_status"], "检测完成")
        self.assertEqual(listed[ready.id]["display_status"], "可合成")
        self.assertEqual(listed[ready.id]["screen_status"], "检测完成")
        self.assertEqual(listed[waiting.id]["display_status"], "送测中")
        self.assertEqual(listed[waiting.id]["screen_status"], "待检测")
        self.assertEqual(listed[waiting.id]["source_status"], detection.PROGRESS_AWAIT)

        sending_rows = detection.get_list(self.db, {
            "field_filters": [{"field": "source_status", "values": ["送测中"]}],
        })
        self.assertEqual({item["id"] for item in sending_rows["items"]}, {sent.id, waiting.id})
        ready_rows = detection.get_list(self.db, {
            "field_filters": [{"field": "source_status", "values": ["可合成"]}],
        })
        self.assertEqual({item["id"] for item in ready_rows["items"]}, {ready.id})
        counts = {
            item["value"]: item["count"]
            for item in detection.get_column_values(self.db, {"field": "source_status"})["items"]
        }
        self.assertEqual(counts["送测中"], 2)
        self.assertEqual(counts["可合成"], 1)
        self.assertNotIn("待检测", counts)

    def test_header_query_scopes_values_and_keeps_status_tiles_independent(self):
        for num, (project, analyst, progress, status) in enumerate([
            ("A2", "甲", "可合成", "进行中"), ("A1", "甲", "可合成", "进行中"),
            ("A3", "甲", "检测中", "结题"), ("A4", "乙", "可合成", "进行中"), ("B1", "甲", "可合成", "进行中"),
        ], 1):
            self.db.add(MolecularDetectionOrder(
                detection_order_id=f"DET-{num}", source_transfection_id=num, source_transfection_order_id=f"T-{num}",
                project_code=project, sequence_analyst=analyst, source_status=progress, status=status,
                test_sent_on=date(2026, 12, num), plate_nos=["K", project],
            ))
        self.db.commit()
        query = {
            "keyword": "A", "limit": 1, "sort_field": "project_code", "sort_dir": "asc",
            "field_filters": [
                {"field": "sequence_analyst", "values": ["甲"]},
                {"field": "source_status", "values": ["送测中"]},
                {"field": "status", "values": ["进行中"]},
            ],
        }
        result = detection.get_list(self.db, query)
        self.assertEqual(result["total"], 2)
        self.assertEqual(result["items"][0]["project_code"], "A1")
        self.assertEqual(result["stats"]["可合成"], 2)
        self.assertEqual(result["stats"]["结题"], 1)
        request = routes.ColumnValuesRequest(**query, field="sequence_analyst")
        values = detection.get_column_values(self.db, request.model_dump())
        self.assertEqual({item["value"]: item["count"] for item in values["items"]}, {"甲": 2, "乙": 1})
        by_date = detection.get_list(self.db, {
            "source_status": "可合成",
            "field_filters": [
                {"field": "test_sent_on", "condition": {"op": "between", "value": "2026-12-02", "value2": "2026-12-04"}},
                {"field": "plate_nos", "values": ["A1", "A3"]},
            ],
        })
        self.assertEqual([item["project_code"] for item in by_date["items"]], ["A1"])
        with self.assertRaisesRegex(ValueError, "不支持"):
            detection.get_column_values(self.db, {"field": "pcr_rows"})

    def test_column_values_requires_detection_list_access(self):
        check = _requirement("/column_values")
        check(_user({routes.PAGE_PERMISSION}))
        with self.assertRaises(HTTPException):
            check(_user({routes.WORKBENCH_PAGE}))

    def _watch_sql(self):
        seen = []

        def grab(_conn, _cursor, statement, _parameters, _context, _executemany):
            seen.append(statement)

        event.listen(self.engine, "before_cursor_execute", grab)
        self.addCleanup(event.remove, self.engine, "before_cursor_execute", grab)
        return seen

    def _elisa_xlsx(self):
        book = Workbook()
        sheet = book.active
        sheet.title = "吸光度 1"
        sheet["A1"] = "波长：450 nm"
        for column in range(1, 13):
            sheet.cell(3, column + 1, str(column))
        sheet["A4"] = "A"
        sheet.cell(4, 2, 0.25)
        sheet["A5"] = "B"
        sheet.cell(5, 2, 1.5)
        buffer = io.BytesIO()
        book.save(buffer)
        return buffer.getvalue()

    def test_product_is_stored_on_detection_order_and_does_not_touch_titer(self):
        self._pcr()
        order = self._one()
        seen = self._watch_sql()
        saved = product.save_product(self.db, order.id, {
            "targets": [{
                "name": "PD1蛋白",
                "target_type": "蛋白",
                "species": "人",
                "batch_no": "B1",
                "passage": "P3",
                "cell_amount": "1e6",
                "catalog_no": "C9",
                "source": "自产",
            }, {"name": ""}],
            "controls": [{
                "name": "PC1",
                "catalog_batch": "货号1",
                "source": "购入",
                "concentration": "1ug/ml",
            }],
            "elisa": [{"qr_code": "QR-1", "immune_stage": "三免", "dilutions": ["100", "500"]}],
        })
        self.assertEqual(saved["order_id"], order.id)
        self.assertEqual(saved["targets"][0]["name"], "PD1蛋白")
        self.assertEqual(saved["targets"][0]["cell_amount"], "1e6")
        self.assertEqual(len(saved["targets"]), 1)
        self.assertEqual(saved["controls"][0]["catalog_batch"], "货号1")
        self.assertEqual(saved["elisa"][0]["qr_code"], "QR-1")
        self.assertEqual(saved["elisa"][0]["immune_stage"], "三免")
        self.assertEqual(saved["elisa"][0]["dilutions"][:2], ["100", "500"])
        plate_id = saved["elisa"][0]["id"]
        self.assertEqual(self.db.get(MolecularDetectionTarget, saved["targets"][0]["id"]).order_id, order.id)
        self.assertEqual(self.db.get(MolecularDetectionControl, saved["controls"][0]["id"]).order_id, order.id)
        self.assertEqual(self.db.get(MolecularDetectionElisa, plate_id).order_id, order.id)
        self.assertEqual(self.db.get(MolecularDetectionOrder, order.id).target_name, "PD1")

        replaced = product.save_product(self.db, order.id, {
            "targets": [{"name": "换一个", "target_type": "细胞"}],
            "controls": [],
            "elisa": [{"id": plate_id, "qr_code": "QR-2", "immune_stage": "四免"}],
        })
        self.assertEqual(replaced["elisa"][0]["id"], plate_id)
        self.assertEqual(replaced["elisa"][0]["qr_code"], "QR-2")
        self.assertEqual(replaced["targets"][0]["name"], "换一个")
        self.assertEqual(replaced["controls"], [])

        with tempfile.TemporaryDirectory() as temp_dir:
            with patch.object(get_settings(), "repository_root", temp_dir):
                uploaded = product.upload_elisa(self.db, plate_id, "吸光度.xlsx", self._elisa_xlsx(), uploaded_by="张三")
                self.assertIsNone(uploaded["parse_error"])
                self.assertEqual(uploaded["plate"]["absorbance"]["wavelength"], 450)
                self.assertEqual(uploaded["plate"]["absorbance"]["matrix"][0][0], 0.25)
                self.assertEqual(uploaded["plate"]["absorbance"]["matrix"][1][0], 1.5)
                self.assertIsNone(uploaded["plate"]["absorbance"]["matrix"][0][1])
                path, name = product.elisa_download(self.db, plate_id)
                self.assertEqual(name, "吸光度.xlsx")
                self.assertTrue(Path(path).is_file())
                facs = product.upload_facs(self.db, order.id, "plot.png", b"\x89PNG", uploaded_by="张三", mime_type="image/png")
                self.assertEqual(facs["file"]["original_name"], "plot.png")
                self.assertEqual(self.db.get(MolecularDetectionFacsFile, facs["file"]["id"]).order_id, order.id)
                facs_path, facs_name = product.facs_download(self.db, facs["file"]["id"])
                self.assertEqual(facs_name, "plot.png")
                self.assertEqual(Path(facs_path).read_bytes(), b"\x89PNG")
                cleared = product.save_product(self.db, order.id, {"targets": [], "controls": [], "elisa": []})
                self.assertEqual(cleared["elisa"], [])
                self.assertFalse(Path(path).exists())
                self.assertEqual(int(self.db.scalar(select(func.count()).select_from(MolecularDetectionFacsFile)) or 0), 1)

        self.assertFalse(any("serum_" in statement.lower() for statement in seen))

    def test_stale_product_version_does_not_replace_rows_or_files(self):
        self._pcr()
        order = self._one()
        opened = product.get_product(self.db, order.id)
        body = {key: opened[key] for key in ("targets", "controls", "elisa", "facs_files", "facs_positive_overrides")}
        body["read_overrides"] = [
            {
                "file_id": item.get("file_id"),
                "wells": item.get("positive_overrides"),
                **({"well_total": item.get("well_total")} if "well_total" in item else {}),
            **({"detect_target": item.get("detect_target")} if "detect_target" in item else {}),
            }
            for item in [*(opened.get("elisa_reads") or []), *(opened.get("facs_reads") or [])]
        ]
        raw = json.dumps(body, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
        self.assertNotIn("storage_path", raw)
        self.assertEqual(opened["content_version"], hashlib.sha256(raw.encode()).hexdigest())
        self.assertEqual(product.get_product(self.db, order.id)["content_version"], opened["content_version"])
        saved = product.save_product(self.db, order.id, {
            "content_version": opened["content_version"],
            "targets": [{"name": "甲"}],
            "elisa": [{"qr_code": "QR"}],
        })
        self.assertNotEqual(saved["content_version"], opened["content_version"])
        kept = routes.ProductSaveRequest(id=order.id, content_version=saved["content_version"]).model_dump()
        self.assertEqual(kept["content_version"], saved["content_version"])
        with tempfile.TemporaryDirectory() as temp_dir:
            with patch.object(get_settings(), "repository_root", temp_dir):
                plate_id = saved["elisa"][0]["id"]
                uploaded = product.upload_elisa(self.db, plate_id, "a.xlsx", self._elisa_xlsx())
                self.assertNotEqual(uploaded["content_version"], saved["content_version"])
                self.assertEqual(uploaded["plate"]["original_name"], "a.xlsx")
                with self.assertRaises(ConflictError) as caught:
                    product.save_product(self.db, order.id, {
                        "content_version": opened["content_version"],
                        "targets": [],
                        "controls": [],
                        "elisa": [],
                    })
                self.assertEqual(caught.exception.status_code, 409)
                detail = product.get_product(self.db, order.id)
                self.assertEqual(detail["content_version"], uploaded["content_version"])
                self.assertEqual(detail["targets"][0]["name"], "甲")
                self.assertTrue(detail["elisa"][0]["has_file"])
                path, _ = product.elisa_download(self.db, plate_id)
                self.assertTrue(Path(path).is_file())
                stale = saved["content_version"]
                with self.assertRaises(ConflictError):
                    product.clear_elisa_file(self.db, plate_id, stale)
                with self.assertRaises(ConflictError):
                    product.upload_elisa(self.db, plate_id, "b.xlsx", b"test", content_version=stale)
                with self.assertRaises(ConflictError):
                    product.upload_facs(self.db, order.id, "plot.png", b"test", content_version=stale)
                self.assertTrue(Path(path).is_file())
                self.assertEqual(product.get_product(self.db, order.id), detail)
                replaced_file = product.upload_elisa(
                    self.db, plate_id, "a.xlsx", Path(path).read_bytes(), content_version=uploaded["content_version"],
                )
                self.assertNotEqual(replaced_file["content_version"], uploaded["content_version"])
                cleared = product.clear_elisa_file(self.db, plate_id, replaced_file["content_version"])
                self.assertNotEqual(cleared["content_version"], uploaded["content_version"])
                self.assertFalse(cleared["plate"]["has_file"])
                facs = product.upload_facs(self.db, order.id, "plot.png", b"\x89PNG")
                self.assertNotEqual(facs["content_version"], cleared["content_version"])
                with self.assertRaises(ConflictError):
                    product.delete_facs(self.db, facs["file"]["id"], cleared["content_version"])
                request = routes.ProductFileRequest(id=facs["file"]["id"], content_version=facs["content_version"])
                removed = product.delete_facs(self.db, request.id, request.content_version)
                self.assertEqual(removed["id"], facs["file"]["id"])
                self.assertNotEqual(removed["content_version"], facs["content_version"])
                replaced = product.save_product(self.db, order.id, {"targets": [{"name": "乙"}], "elisa": [{"id": plate_id}]})
                self.assertEqual(replaced["targets"][0]["name"], "乙")

    def test_missing_disk_files_raise_not_found_instead_of_runtime_error(self):
        self._pcr()
        order = self._one()
        with tempfile.TemporaryDirectory() as temp_dir:
            with patch.object(get_settings(), "repository_root", temp_dir):
                saved = detection.add_archive(self.db, order.id, "reads.zip", _zip_bytes({"read.ab1": b"ABI"}))
                seq_file_id = saved["files"][0]["id"]
                seq_path, _ = detection.file_download(self.db, seq_file_id)
                Path(seq_path).unlink()
                with self.assertRaisesRegex(NotFoundError, detection.MISSING_FILE):
                    detection.file_download(self.db, seq_file_id)

                created_product = product.save_product(self.db, order.id, {"elisa": [{"qr_code": "QR-X"}]})
                plate_id = created_product["elisa"][0]["id"]
                product.upload_elisa(self.db, plate_id, "吸光度.xlsx", self._elisa_xlsx())
                elisa_path, _ = product.elisa_download(self.db, plate_id)
                Path(elisa_path).unlink()
                with self.assertRaisesRegex(NotFoundError, product.MISSING_FILE):
                    product.elisa_download(self.db, plate_id)

                facs = product.upload_facs(self.db, order.id, "plot.png", b"\x89PNG")
                facs_id = facs["file"]["id"]
                facs_path, _ = product.facs_download(self.db, facs_id)
                Path(facs_path).unlink()
                with self.assertRaisesRegex(NotFoundError, product.MISSING_FACS):
                    product.facs_download(self.db, facs_id)

    def test_elisa_parser_filters_non_finite_and_handles_corrupt_inputs(self):
        self.assertIsNone(absorbance._parse_od(float("inf")))
        self.assertIsNone(absorbance._parse_od(float("-inf")))
        self.assertIsNone(absorbance._parse_od(float("nan")))
        self.assertIsNone(absorbance._parse_od("Inf"))
        self.assertIsNone(absorbance._parse_od("-Infinity"))
        self.assertEqual(absorbance._parse_od("1.234"), 1.234)
        csv_text = (
            "波长：450 nm\n"
            ",1,2,3,4,5,6,7,8,9,10,11,12\n"
            "A,0.5,Inf,-Inf,NaN,,,,,,,,\n"
        ).encode("utf-8")
        parsed_csv = absorbance.parse_elisa_bytes(csv_text, "plate.csv")
        self.assertIsNotNone(parsed_csv)
        self.assertEqual(parsed_csv["matrix"][0][0], 0.5)
        self.assertIsNone(parsed_csv["matrix"][0][1])
        self.assertIsNone(parsed_csv["matrix"][0][2])
        self.assertIsNone(parsed_csv["matrix"][0][3])
        self.assertIsNone(absorbance.parse_elisa_bytes(b"a,b\x00c\n1,2", "fake.csv"))
        self.assertIsNone(absorbance.parse_elisa_bytes(b"not-a-valid-zip", "broken.xlsx"))

        over_rows_book = Workbook()
        over_rows_sheet = over_rows_book.active
        over_rows_sheet.append(["", *range(1, 13)])
        over_rows_sheet.append(["A", 0.5, *([None] * 11)])
        over_rows_sheet.cell(row=501, column=1, value="overflow")
        over_rows_buf = io.BytesIO()
        over_rows_book.save(over_rows_buf)
        self.assertIsNone(absorbance.parse_elisa_bytes(over_rows_buf.getvalue(), "over_rows.xlsx"))

        over_cols_book = Workbook()
        over_cols_sheet = over_cols_book.active
        over_cols_sheet.append(["", *range(1, 13)])
        over_cols_sheet.append(["A", 0.5, *([None] * 11)])
        over_cols_sheet.cell(row=2, column=41, value="overflow")
        over_cols_buf = io.BytesIO()
        over_cols_book.save(over_cols_buf)
        self.assertIsNone(absorbance.parse_elisa_bytes(over_cols_buf.getvalue(), "over_cols.xlsx"))

    def _nc_control_xlsx(self):
        book = Workbook()
        sheet = book.active
        sheet.title = "结果"
        sheet["A6"] = "波长：450 nm"
        sheet.merge_cells("C9:D9")
        sheet["C9"] = "NC"
        sheet.merge_cells("F9:G9")
        sheet["F9"] = "ISO"
        sheet.merge_cells("I9:J9")
        sheet["I9"] = "PC1"
        sheet.merge_cells("L9:M9")
        sheet["L9"] = "PC2"
        sheet["A10"] = "吸光值"
        for column in range(1, 13):
            sheet.cell(10, column + 1, column)
        sheet["A11"] = "A"
        sheet.cell(11, 2, 0.05)  # A1，不超过阈值
        sheet.cell(11, 3, 0.05)  # A2 NC
        sheet.cell(11, 4, 0.05)  # A3 NC
        sheet.cell(11, 5, 0.11)  # A4，大于平均的两倍，不再卡 0.12
        sheet.cell(11, 9, 2.5)   # A8 PC1，同样用这个阈值
        sheet["A12"] = "B"
        sheet.cell(12, 3, 5.0)   # B2 在 NC 列下面，不参与平均
        sheet["A20"] = "样品"
        buffer = io.BytesIO()
        book.save(buffer)
        return buffer.getvalue()

    def _nc_sample_xlsx(self):
        book = Workbook()
        sheet = book.active
        sheet["C1"] = "NC"
        sheet["A2"] = "吸光值"
        for column in range(1, 13):
            sheet.cell(2, column + 1, column)
        sheet["A3"] = "A"
        sheet.cell(3, 2, 0.11)
        sheet.cell(3, 3, 9.0)  # 这张自己的 NC 很大，不能拿来当阈值
        buffer = io.BytesIO()
        book.save(buffer)
        return buffer.getvalue()

    def test_control_plate_nc_average_marks_three_product_files(self):
        self.assertTrue(detection.is_product_upload(
            "DET-261210-AT3AUY", "/detection_synthesis/DET-261210-AT3AUY/a.xlsx", "IFNA-H-对照板.xlsx",
        ))
        self.assertTrue(detection.is_product_upload(
            "DET-261210-AT3AUY", "/detection_synthesis/DET-261210-AT3AUY/b.xlsx", "IFNA-H-BC-6.xlsx",
        ))
        self.assertFalse(detection.is_product_upload(
            "DET-OTHER", "/detection_synthesis/DET-OTHER/a.xlsx", "IFNA-H-对照板.xlsx",
        ))
        self.assertTrue(detection.is_product_upload(
            "DET-1", "/detection_synthesis/DET-1/product/a.xlsx", "notes.txt",
        ))
        self.assertFalse(detection.is_product_upload(
            "DET-261210-AT3AUY", "/detection_synthesis/DET-261210-AT3AUY/a.ab1", "reads.ab1",
        ))

        parsed = absorbance.parse_elisa_bytes(self._nc_control_xlsx(), "IFNA-H-对照板.xlsx")
        self.assertEqual(parsed["headers"][1:3], ["NC", "NC"])
        self.assertEqual(parsed["headers"][4], "ISO")
        self.assertEqual(parsed["headers"][7], "PC1")
        self.assertAlmostEqual(absorbance.nc_threshold(parsed), 0.10)
        self.assertEqual(absorbance.nc_threshold({"headers": ["NC", "NC"], "matrix": [[0.0, 0.0]]}), 0.0)
        self.assertAlmostEqual(absorbance.nc_threshold({"headers": ["NC", "NC"], "matrix": [[-0.02, -0.01]]}), -0.03)
        self.assertIsNone(absorbance.nc_threshold({"headers": ["NC", "NC"], "matrix": [[None, float("nan")]]}))
        self.assertEqual(parsed["matrix"][1][1], 5.0)
        self.assertEqual(parsed["wavelength"], 450)
        tied = absorbance.matrix_mask([[2] + [None] * 11], 2)
        self.assertFalse(tied[0][0])

        self._pcr()
        order = self._one()
        order.detection_order_id = "DET-261210-AT3AUY"
        self.db.commit()
        with tempfile.TemporaryDirectory() as temp_dir:
            with patch.object(get_settings(), "repository_root", temp_dir):
                detection.add_archive(self.db, order.id, "IFNA-H-对照板.xlsx", self._nc_control_xlsx())
                detection.add_archive(self.db, order.id, "IFNA-H-BC-6.xlsx", self._nc_sample_xlsx())
                detection.add_archive(self.db, order.id, "IFNA-H-BC-7.xlsx", b"not-a-workbook")
                saved = detection.add_archive(self.db, order.id, "reads.ab1", b"ABI")
                flags = {item["original_name"]: item["product_upload"] for item in saved["files"]}
                self.assertTrue(flags["IFNA-H-对照板.xlsx"])
                self.assertTrue(flags["IFNA-H-BC-6.xlsx"])
                self.assertTrue(flags["IFNA-H-BC-7.xlsx"])
                self.assertFalse(flags["reads.ab1"])
                detail = product.get_product(self.db, order.id)
                self.assertEqual(
                    [item["original_name"] for item in detail["elisa_reads"]],
                    ["IFNA-H-对照板.xlsx", "IFNA-H-BC-6.xlsx", "IFNA-H-BC-7.xlsx"],
                )
                control, sample, broken = detail["elisa_reads"]
                self.assertAlmostEqual(control["threshold"], 0.10)
                self.assertFalse(control["positive"][0][0])
                self.assertTrue(control["positive"][0][3])
                self.assertTrue(control["positive"][0][7])
                self.assertAlmostEqual(sample["threshold"], 0.10)
                self.assertTrue(sample["positive"][0][0])
                self.assertRegex(sample["created_at"], r"^\d{4}-\d{2}-\d{2} ")
                self.assertIsNone(broken["absorbance"])
                self.assertIsNone(broken["positive"])
                placed = detection.add_archive(
                    self.db, order.id, "later.xlsx", self._nc_sample_xlsx(), placement="product",
                )
                stored = next(item for item in placed["files"] if item["original_name"] == "later.xlsx")
                self.assertIn("/product/", stored["storage_path"])
                self.assertTrue(stored["product_upload"])

    def test_encrypted_elisa_parses_a_copy_and_leaves_the_file(self):
        self._pcr()
        order = self._one()
        cipher = b"cipher-not-a-workbook"
        plain = self._nc_control_xlsx()

        def swap(_db, path, decrypt_user_id=None):
            Path(path).write_bytes(plain)
            return True

        with tempfile.TemporaryDirectory() as temp_dir:
            with patch.object(get_settings(), "repository_root", temp_dir):
                saved = product.save_product(self.db, order.id, {"elisa": [{"qr_code": "C"}]})
                plate_id = saved["elisa"][0]["id"]
                with (
                    patch.object(product, "_feature_table_ready", return_value=True),
                    patch.object(product, "decrypt_upload_file_if_available", side_effect=swap),
                ):
                    uploaded = product.upload_elisa(self.db, plate_id, "IFNA-H-对照板.xlsx", cipher)
                stored = product._full_path(self.db.get(MolecularDetectionElisa, plate_id).storage_path)
                self.assertEqual(stored.read_bytes(), cipher)
                self.assertAlmostEqual(uploaded["plate"]["threshold"], 0.10)
                self.assertFalse(uploaded["plate"]["positive"][0][0])
                self.assertTrue(uploaded["plate"]["positive"][0][3])
                row = self.db.get(MolecularDetectionElisa, plate_id)
                row.absorbance = None
                self.db.commit()
                with (
                    patch.object(product, "_feature_table_ready", return_value=True),
                    patch.object(product, "decrypt_upload_file_if_available", side_effect=swap),
                ):
                    detail = product.get_product(self.db, order.id)
                self.assertEqual(stored.read_bytes(), cipher)
                self.assertIsNone(self.db.get(MolecularDetectionElisa, plate_id).absorbance)
                self.assertAlmostEqual(detail["elisa"][0]["threshold"], 0.10)
                self.assertTrue(detail["elisa"][0]["positive"][0][7])

    def test_encrypted_product_tables_reuse_plain_copy_until_file_changes(self):
        self._pcr()
        order = self._one()
        cipher = b"cipher-not-a-workbook"
        plain = self._nc_control_xlsx()
        calls = {"n": 0}

        def swap(_db, path, decrypt_user_id=None):
            calls["n"] += 1
            Path(path).write_bytes(plain)
            return True

        with tempfile.TemporaryDirectory() as temp_dir:
            with patch.object(get_settings(), "repository_root", temp_dir):
                detection.add_archive(
                    self.db, order.id, "IFNA-H-对照板.xlsx", cipher, placement="product",
                )
                row = self.db.scalar(select(MolecularDetectionFile).where(MolecularDetectionFile.order_id == order.id))
                stored = product._full_path(row.storage_path)
                with (
                    patch.object(product, "_feature_table_ready", return_value=True),
                    patch.object(product, "decrypt_upload_file_if_available", side_effect=swap),
                ):
                    first = product.get_product(self.db, order.id)
                    self.assertEqual(calls["n"], 1)
                    second = product.get_product(self.db, order.id)
                    self.assertEqual(calls["n"], 1)
                    detection.add_archive(
                        self.db, order.id, "IFNA-H-BC-6.xlsx", cipher, placement="product",
                    )
                    third = product.get_product(self.db, order.id)
                    self.assertEqual(calls["n"], 2)
                self.assertEqual(stored.read_bytes(), cipher)
                self.assertAlmostEqual(first["elisa_reads"][0]["threshold"], 0.10)
                self.assertEqual(first["elisa_reads"][0]["positive"], second["elisa_reads"][0]["positive"])
                self.assertEqual(
                    [item["original_name"] for item in third["elisa_reads"]],
                    ["IFNA-H-对照板.xlsx", "IFNA-H-BC-6.xlsx"],
                )
                self.assertTrue(third["elisa_reads"][0]["positive"][0][7])

    def test_plain_product_xlsx_skips_decrypt(self):
        self._pcr()
        order = self._one()
        with tempfile.TemporaryDirectory() as temp_dir:
            with patch.object(get_settings(), "repository_root", temp_dir):
                detection.add_archive(
                    self.db, order.id, "IFNA-H-对照板.xlsx", self._nc_control_xlsx(), placement="product",
                )
                with (
                    patch.object(product, "_feature_table_ready", return_value=True),
                    patch.object(product, "decrypt_upload_file_if_available") as decrypt,
                ):
                    detail = product.get_product(self.db, order.id)
                decrypt.assert_not_called()
                self.assertAlmostEqual(detail["elisa_reads"][0]["threshold"], 0.10)
                self.assertTrue(detail["elisa_reads"][0]["positive"][0][7])

    def test_encrypted_csv_is_not_cached_when_decrypt_fails(self):
        cipher = b"\x00cipher-csv-not-plain"
        self.assertFalse(product._cacheable_plain(cipher, "吸光度.csv"))
        self.assertTrue(product._cacheable_plain("孔,1,2\nA,0.1,0.2\n".encode(), "吸光度.csv"))

    def test_sequencing_3000_files_nested_names_and_limits(self):
        from modules.molecular_cell.detection_synthesis import shared_mirror, upload_tasks

        self._pcr()
        row = self._one()
        batch = {f"batch/{i // 100}/{i % 100}.seq": str(i).encode() for i in range(3000)}
        data = _zip_bytes(batch)
        with tempfile.TemporaryDirectory() as repo, tempfile.TemporaryDirectory() as shared, (
            patch.object(get_settings(), "repository_root", Path(repo))
        ), patch.object(get_settings(), "detection_shared_dir", shared):
            task = upload_tasks.UploadTask(row.id)
            saved = detection.upload_file(self.db, row.id, self._upload("batch.zip", data), task=task)
            self.assertEqual(task.snapshot(), {"state": "saved", "done": 3000, "total": 3000})
            self.assertEqual(len(saved["files"]), 3001)
            parent = next(f for f in saved["files"] if f["file_kind"] == "zip")
            self.assertEqual(detection.archive_paths(self.db, parent["id"])[2999], "batch/29/99.seq")
            shared_dir = shared_mirror.sync_order_to_shared(self.db, row.id)
            self.assertEqual((shared_dir / "batch/29/99.seq").read_bytes(), b"2999")
            self.assertEqual((shared_dir / "batch/0/99.seq").read_bytes(), b"99")
            with self.assertRaisesRegex(ValueError, "3000"):
                detection.add_archive(self.db, row.id, "over.zip", _zip_bytes({**batch, "extra.seq": b"1"}))
            with self.assertRaisesRegex(ValueError, "500 个"):
                detection.add_archive(self.db, row.id, "product.zip", _zip_bytes(
                    {f"{i}.seq": b"1" for i in range(501)}), placement="product")
            self.assertEqual(self._file_count(), 3001)

    def test_cancelled_upload_cleans_partial_files(self):
        from modules.molecular_cell.detection_synthesis.upload_tasks import UploadTask

        self._pcr()
        row = self._one()
        task = UploadTask(row.id)
        report = task.progress

        def cancel_after_one(state, done, total):
            report(state, done, total)
            if done == 1:
                task.cancel()

        task.progress = cancel_after_one
        with tempfile.TemporaryDirectory() as repo, patch.object(get_settings(), "repository_root", Path(repo)):
            with self.assertRaisesRegex(ValueError, "已取消"):
                detection.add_archive(self.db, row.id, "seq.zip", _zip_bytes(
                    {"one.seq": b"1", "two.seq": b"2"}), task=task)
            self.assertEqual(self._file_count(), 0)
            self.assertFalse(any(p.is_file() for p in Path(repo).rglob("*")))

    def test_archive_rejects_too_many_entries_and_symlinks(self):
        self._pcr()
        row = self._one()
        too_many = io.BytesIO()
        with zipfile.ZipFile(too_many, "w") as archive:
            for idx in range(detection.MAX_ARCHIVE_ENTRIES + 1):
                archive.writestr(f".junk_{idx}", b"x")
        with self.assertRaisesRegex(ValueError, "条目过多"):
            detection.add_archive(self.db, row.id, "too-many.zip", too_many.getvalue())

        symlink_buf = io.BytesIO()
        with zipfile.ZipFile(symlink_buf, "w") as archive:
            info = zipfile.ZipInfo("link.ab1")
            info.external_attr = 0o120777 << 16
            archive.writestr(info, b"/etc/passwd")
        with tempfile.TemporaryDirectory() as temp_dir:
            with patch.object(get_settings(), "repository_root", temp_dir):
                with self.assertRaisesRegex(ValueError, "符号链接"):
                    detection.add_archive(self.db, row.id, "sym.zip", symlink_buf.getvalue())

    def test_sent_synthesis_and_remark_save_without_touching_status(self):
        self._pcr()
        row = self._one()
        self.assertIsNone(row.test_sent_on)
        self.assertIsNone(row.synthesis_on)
        self.assertIsNone(row.remark)
        saved = detection.save(self.db, {
            "id": row.id,
            "test_sent_on": "2026-12-09",
            "synthesis_on": "2026-12-10",
            "remark": "第一行\n第二行",
        })
        self.assertEqual(saved["test_sent_on"], "2026-12-09")
        self.assertEqual(saved["synthesis_on"], "2026-12-10")
        self.assertEqual(saved["remark"], "第一行\n第二行")
        self.assertEqual(saved["status"], detection.STATUS_OPEN)
        self.assertEqual(saved["source_status"], detection.PROGRESS_AWAIT)
        self.assertIsNone(saved["conclusion"])
        cleared = detection.save(self.db, {
            "id": row.id,
            "test_sent_on": "",
            "synthesis_on": "   ",
        })
        self.assertIsNone(cleared["test_sent_on"])
        self.assertIsNone(cleared["synthesis_on"])
        self.assertEqual(cleared["remark"], "第一行\n第二行")
        self.assertEqual(cleared["status"], detection.STATUS_OPEN)
        self.assertEqual(cleared["source_status"], detection.PROGRESS_AWAIT)
        detection.save(self.db, {"id": row.id, "source_status": "检测中"})
        noted = detection.save(self.db, {"id": row.id, "remark": "只改备注"})
        self.assertEqual(noted["remark"], "只改备注")
        self.assertEqual(noted["status"], detection.STATUS_OPEN)
        self.assertEqual(noted["source_status"], "检测中")
        self.assertIsNone(noted["conclusion"])
        self.assertIsNone(noted["test_sent_on"])
        with self.assertRaisesRegex(ValueError, "不能超过 1000"):
            detection.save(self.db, {"id": row.id, "remark": "测" * 1001})
        self.db.refresh(row)
        self.assertEqual(row.remark, "只改备注")
        self.assertEqual(row.status, detection.STATUS_OPEN)
        self.assertEqual(row.source_status, "检测中")
        with self.assertRaisesRegex(ValueError, "应为 YYYY-MM-DD"):
            detection.save(self.db, {"id": row.id, "test_sent_on": "2026/12/09"})
        self.db.refresh(row)
        self.assertIsNone(row.test_sent_on)
        concluded = detection.conclude(self.db, row.id)
        self.assertEqual(concluded["status"], detection.STATUS_CLOSED)
        self.assertIsNone(concluded["conclusion"])
        self.assertEqual(concluded["remark"], "只改备注")
        self.assertIsNone(concluded["test_sent_on"])
        self.assertIsNone(concluded["synthesis_on"])
        self.assertEqual(concluded["source_status"], "检测中")

    def test_legacy_concluded_is_not_rewritten(self):
        self._pcr()
        row = self._one()
        row.status = detection.STATUS_CONCLUDED
        row.conclusion = detection.CONCLUSION_DIRECT
        self.db.commit()
        updated = row.updated_at
        with self.assertRaisesRegex(ValueError, "已经结题"):
            detection.conclude(self.db, row.id)
        self.db.refresh(row)
        self.assertEqual(row.status, detection.STATUS_CONCLUDED)
        self.assertEqual(row.conclusion, detection.CONCLUSION_DIRECT)
        self.assertEqual(row.updated_at, updated)
        with self.assertRaisesRegex(ValueError, "已经结题"):
            self._handoff(row.id)
        self.assertEqual(int(self.db.scalar(select(func.count()).select_from(DiscoverySynthesisOrder)) or 0), 0)

    def test_status_only_save_rejects_other_fields_and_full_edit_still_saves(self):
        self._pcr()
        row = self._one()
        saved = detection.save(self.db, {"id": row.id, "source_status": "检测中"}, status_only=True)
        self.assertEqual(saved["source_status"], "检测中")
        self.assertEqual(saved["status"], detection.STATUS_OPEN)
        self.assertIsNone(saved["species"])
        self.assertIsNone(saved["remark"])
        with self.assertRaisesRegex(ForbiddenError, "只能改状态"):
            detection.save(self.db, {"id": row.id, "source_status": "已送测", "remark": "不行"}, status_only=True)
        self.db.refresh(row)
        self.assertEqual(row.source_status, "检测中")
        self.assertIsNone(row.remark)
        with self.assertRaisesRegex(ForbiddenError, "只能改状态"):
            detection.save(self.db, {"id": row.id, "species": "人"}, status_only=True)
        self.db.refresh(row)
        self.assertIsNone(row.species)
        self.assertEqual(row.source_status, "检测中")
        full = detection.save(self.db, {"id": row.id, "species": "人", "source_status": "待检测"})
        self.assertEqual(full["species"], "人")
        self.assertEqual(full["source_status"], "待检测")
        self.assertEqual(full["status"], detection.STATUS_OPEN)

    def test_stamp_date_rewrites_today_and_leaves_status(self):
        self._pcr()
        row = self._one()
        with patch("modules.molecular_cell.detection_synthesis.service.today_local", return_value=date(2026, 12, 9)):
            saved = detection.stamp_date(self.db, row.id, "test_sent_on")
        self.assertEqual(saved["test_sent_on"], "2026-12-09")
        self.assertIsNone(saved["synthesis_on"])
        self.assertEqual(saved["status"], detection.STATUS_OPEN)
        self.assertEqual(saved["source_status"], detection.PROGRESS_AWAIT)
        with patch("modules.molecular_cell.detection_synthesis.service.today_local", return_value=date(2026, 12, 11)):
            again = detection.stamp_date(self.db, row.id, "test_sent_on")
            other = detection.stamp_date(self.db, row.id, "synthesis_on")
        self.assertEqual(again["test_sent_on"], "2026-12-11")
        self.assertEqual(other["synthesis_on"], "2026-12-11")
        self.assertEqual(other["test_sent_on"], "2026-12-11")
        self.assertEqual(other["status"], detection.STATUS_OPEN)
        self.assertEqual(other["source_status"], detection.PROGRESS_AWAIT)
        with self.assertRaisesRegex(ValueError, "送测日期或合成日期"):
            detection.stamp_date(self.db, row.id, "source_status")
        self.db.refresh(row)
        self.assertEqual(row.source_status, detection.PROGRESS_AWAIT)
        self.assertEqual(row.status, detection.STATUS_OPEN)

    def test_status_code_reaches_save_only_and_edit_keeps_the_rest(self):
        self._pcr()
        made = self._one()
        page = _user({"molecular.page.detection_synthesis"})
        status = _user({"molecular.detection_synthesis.status_edit"})
        total_admin_no_status = _user({"molecular.total_admin", "molecular.detection_synthesis.edit"})
        edit = _user({"molecular.detection_synthesis.edit"})
        save_req = _requirement("/save")
        with self.assertRaises(HTTPException):
            save_req(page)
        save_req(status)
        save_req(edit)
        stamp_req = _requirement("/stamp")
        with self.assertRaises(HTTPException):
            stamp_req(status)
        stamp_req(edit)
        for path in ("/files/upload", "/files/delete"):
            requirement = _requirement(path)
            with self.assertRaises(HTTPException):
                requirement(status)
            requirement(edit)
            requirement(page)
        for path in ("/conclude", "/handoff_plasmid"):
            requirement = _requirement(path)
            requirement(status)
            requirement(page)
        with self.assertRaises(ForbiddenError):
            routes.conclude_order(routes.ConcludeRequest(id=made.id), self.db, status)
        with self.assertRaises(ForbiddenError):
            routes.handoff_plasmid(
                routes.HandoffRequest(id=made.id),
                self.db,
                SimpleNamespace(display_name="测试员", username="tester"),
                status,
            )
        handoff_user = _user({"molecular.page.detection_synthesis", "molecular.detection_synthesis.handoff"})
        with self.assertRaises(ForbiddenError):
            routes.save_order(
                routes.SaveRequest.model_validate({"id": made.id, "source_status": "检测中"}),
                self.db,
                total_admin_no_status,
            )
        with self.assertRaises(ForbiddenError):
            routes.save_order(
                routes.SaveRequest.model_validate({"id": made.id, "source_status": "检测中"}),
                self.db,
                edit,
            )
        saved = routes.save_order(
            routes.SaveRequest.model_validate({"id": made.id, "source_status": "检测中"}),
            self.db,
            status,
        )
        self.assertEqual(saved["data"]["source_status"], "检测中")
        self.assertEqual(saved["data"]["status"], detection.STATUS_OPEN)
        with self.assertRaisesRegex(ForbiddenError, "只能改状态"):
            routes.save_order(
                routes.SaveRequest.model_validate({
                    "id": made.id, "source_status": "已送测", "remark": "不行",
                }),
                self.db,
                status,
            )
        self.db.refresh(made)
        self.assertEqual(made.source_status, "检测中")
        self.assertIsNone(made.remark)
        with self.assertRaisesRegex(ForbiddenError, "没有权限修改备注"):
            routes.save_order(
                routes.SaveRequest.model_validate({"id": made.id, "remark": "不行", "species": "人"}),
                self.db,
                edit,
            )
        self.db.rollback()
        self.db.refresh(made)
        self.assertIsNone(made.remark)
        self.assertIsNone(made.species)
        yang = _user({"molecular.detection_synthesis.edit", "molecular.total_admin"})
        remarked = routes.save_order(
            routes.SaveRequest.model_validate({"id": made.id, "remark": "只改备注", "species": "人"}),
            self.db,
            yang,
        )
        self.assertEqual(remarked["data"]["remark"], "只改备注")
        self.assertEqual(remarked["data"]["species"], "人")
        self.assertEqual(remarked["data"]["source_status"], "检测中")
        self.assertEqual(remarked["data"]["status"], detection.STATUS_OPEN)
        species_only = routes.save_order(
            routes.SaveRequest.model_validate({"id": made.id, "species": "猴"}),
            self.db,
            edit,
        )
        self.assertEqual(species_only["data"]["species"], "猴")
        self.assertEqual(species_only["data"]["remark"], "只改备注")
        detection.save(self.db, {"id": made.id, "source_status": "检测完成"})
        concluded = routes.conclude_order(
            routes.ConcludeRequest(id=made.id, from_workbench=True),
            self.db,
            status,
        )
        self.assertEqual(concluded["data"]["status"], detection.STATUS_CLOSED)
        self.assertEqual(concluded["data"]["screen_status"], "检测完成")
        with self.assertRaisesRegex(ValueError, "不能再改进度"):
            detection.save(self.db, {"id": made.id, "source_status": "检测中"})
        extra = self._pcr(project_code="P-HANDOFF")
        made2 = self.db.scalar(select(MolecularDetectionOrder).where(
            MolecularDetectionOrder.source_transfection_id == extra["id"]
        ))
        detection.save(self.db, {"id": made2.id, "source_status": "检测完成"})
        concluded_list = routes.conclude_order(
            routes.ConcludeRequest(id=made2.id, from_workbench=False),
            self.db,
            handoff_user,
        )
        self.assertEqual(concluded_list["data"]["status"], detection.STATUS_CLOSED)

    def test_product_writes_follow_screen_jobs_not_edit_code(self):
        self._pcr()
        made = self._one()
        page = _user({"molecular.page.detection_synthesis"})
        edit = _user({"molecular.detection_synthesis.edit", "molecular.total_admin"})
        named = _user({"molecular.page.detection_synthesis", "molecular.detection_synthesis.status_edit"})
        other_named = _user({"molecular.detection_synthesis.edit", "molecular.detection_synthesis.status_edit"})
        payload = routes.ProductSaveRequest(id=made.id, targets=[], controls=[], elisa=[])
        with self.assertRaises(ForbiddenError):
            routes.save_product(payload, self.db, page)
        with self.assertRaises(ForbiddenError):
            routes.save_product(payload, self.db, edit)
        saved = routes.save_product(payload, self.db, named)
        self.assertEqual(saved["data"]["order_id"], made.id)
        self.assertIn("content_version", saved["data"])
        routes.save_well_overrides(
            routes.WellOverrideRequest(id=made.id, kind="order", wells={}),
            self.db,
            other_named,
        )
        with self.assertRaises(ForbiddenError):
            routes.save_well_total(
                routes.WellTotalRequest(id=made.id, kind="elisa", well_total=48),
                self.db,
                edit,
            )
        with self.assertRaises(ForbiddenError):
            routes.save_detect_target(
                routes.DetectTargetRequest(id=made.id, kind="elisa", detect_target="HER3"),
                self.db,
                edit,
            )
        with self.assertRaises(ForbiddenError):
            routes._require_file_write(edit, product=True)
        routes._require_file_write(named, product=True)
        with self.assertRaises(HTTPException):
            routes._require_file_write(named, product=False)
        routes._require_file_write(edit, product=False)
        with tempfile.TemporaryDirectory() as temp_dir:
            with patch.object(get_settings(), "repository_root", temp_dir):
                sequencing = detection.add_archive(self.db, made.id, "seq.csv", b"a,b\n1,2\n")
                seq_id = next(item["id"] for item in sequencing["files"] if item["original_name"] == "seq.csv")
                product_file = detection.add_archive(
                    self.db, made.id, "plate.xlsx", self._nc_sample_xlsx(), placement="product",
                )
                product_id = next(
                    item["id"] for item in product_file["files"] if item["original_name"] == "plate.xlsx"
                )
                with self.assertRaises(ForbiddenError):
                    routes.delete_file(routes.FileIdRequest(id=product_id), self.db, edit)
                self.assertIsNotNone(self.db.get(MolecularDetectionFile, product_id))
                with self.assertRaises(HTTPException):
                    routes.delete_file(routes.FileIdRequest(id=seq_id), self.db, named)
                self.assertIsNotNone(self.db.get(MolecularDetectionFile, seq_id))
                routes.delete_file(routes.FileIdRequest(id=product_id), self.db, named)
                self.assertIsNone(self.db.get(MolecularDetectionFile, product_id))
                routes.delete_file(routes.FileIdRequest(id=seq_id), self.db, edit)
                self.assertIsNone(self.db.get(MolecularDetectionFile, seq_id))
                result_row = MolecularDetectionFile(
                    order_id=made.id,
                    file_kind=detection.RESULT_XLSX_KIND,
                    original_name="结果.xlsx",
                    storage_path=f"/detection_synthesis/{made.detection_order_id}/product/result.xlsx",
                    byte_size=4,
                )
                self.db.add(result_row)
                self.db.commit()
                result_id = result_row.id
                self.assertFalse(detection.file_is_product_upload(self.db, result_id))
                with self.assertRaises(HTTPException):
                    routes.delete_file(routes.FileIdRequest(id=result_id), self.db, named)
                self.assertIsNotNone(self.db.get(MolecularDetectionFile, result_id))
                routes.delete_file(routes.FileIdRequest(id=result_id), self.db, edit)
                self.assertIsNone(self.db.get(MolecularDetectionFile, result_id))
        species = routes.save_order(
            routes.SaveRequest.model_validate({"id": made.id, "species": "人"}),
            self.db,
            edit,
        )
        self.assertEqual(species["data"]["species"], "人")

    def test_sequence_analyst_saves_one_cell_and_rejects_overlong(self):
        self._pcr()
        row = self._one()
        self.assertIsNone(row.sequence_analyst)
        listed = detection.get_list(self.db, {})
        item = next(entry for entry in listed["items"] if entry["id"] == row.id)
        self.assertIsNone(item["sequence_analyst"])
        detection.save(self.db, {"id": row.id, "remark": "原来的备注", "species": "人", "source_status": "检测中"})
        saved = detection.save(self.db, {"id": row.id, "sequence_analyst": "  张三  "})
        self.assertEqual(saved["sequence_analyst"], "张三")
        self.assertEqual(saved["remark"], "原来的备注")
        self.assertEqual(saved["species"], "人")
        self.assertEqual(saved["source_status"], "检测中")
        self.assertEqual(saved["status"], detection.STATUS_OPEN)
        cleared = detection.save(self.db, {"id": row.id, "sequence_analyst": "   "})
        self.assertIsNone(cleared["sequence_analyst"])
        self.assertEqual(cleared["remark"], "原来的备注")
        self.assertEqual(cleared["species"], "人")
        self.assertEqual(cleared["source_status"], "检测中")
        self.db.refresh(row)
        self.assertIsNone(row.sequence_analyst)
        noted = detection.save(self.db, {"id": row.id, "sequence_analyst": "王五"})
        self.assertEqual(noted["sequence_analyst"], "王五")
        self.assertEqual(noted["remark"], "原来的备注")
        with self.assertRaisesRegex(ValueError, "不能超过 64"):
            detection.save(self.db, {"id": row.id, "sequence_analyst": "人" * 65})
        self.db.refresh(row)
        self.assertEqual(row.sequence_analyst, "王五")
        self.assertEqual(row.remark, "原来的备注")
        self.assertEqual(row.species, "人")
        self.assertEqual(row.source_status, "检测中")
        self.assertEqual(row.status, detection.STATUS_OPEN)
        with self.assertRaisesRegex(ForbiddenError, "只能改状态"):
            detection.save(self.db, {"id": row.id, "sequence_analyst": "赵六"}, status_only=True)
        self.db.refresh(row)
        self.assertEqual(row.sequence_analyst, "王五")
        editor = _user({"molecular.detection_synthesis.edit"})
        status = _user({"molecular.detection_synthesis.status_edit"})
        with self.assertRaisesRegex(ForbiddenError, "只能改状态"):
            routes.save_order(
                routes.SaveRequest.model_validate({"id": row.id, "sequence_analyst": "不行"}),
                self.db,
                status,
            )
        self.db.refresh(row)
        self.assertEqual(row.sequence_analyst, "王五")
        self.assertEqual(row.remark, "原来的备注")
        emptied = routes.save_order(
            routes.SaveRequest.model_validate({"id": row.id, "sequence_analyst": ""}),
            self.db,
            editor,
        )
        self.assertIsNone(emptied["data"]["sequence_analyst"])
        self.assertEqual(emptied["data"]["remark"], "原来的备注")
        self.assertEqual(emptied["data"]["species"], "人")
        self.assertEqual(emptied["data"]["source_status"], "检测中")
        self.assertEqual(emptied["data"]["status"], detection.STATUS_OPEN)
        concluded = detection.conclude(self.db, row.id)
        self.assertIsNone(concluded["sequence_analyst"])
        self.assertEqual(concluded["remark"], "原来的备注")
        self.assertEqual(concluded["status"], detection.STATUS_CLOSED)

    def test_yangjing_or_editor_can_delete_one_order_and_leave_transfection(self):
        first = self._pcr()
        second = self._pcr(project_code="P8")
        row = self.db.scalar(select(MolecularDetectionOrder).where(
            MolecularDetectionOrder.source_transfection_id == first["id"]
        ))
        other = self.db.scalar(select(MolecularDetectionOrder).where(
            MolecularDetectionOrder.source_transfection_id == second["id"]
        ))
        self.assertIsNotNone(row)
        self.assertIsNotNone(other)
        source = self.db.get(MolecularTransfectionOrder, first["id"])
        other_source = self.db.get(MolecularTransfectionOrder, second["id"])
        self.db.refresh(source)
        self.db.refresh(other_source)
        before_status = source.status
        before_updated = source.updated_at
        other_status = other_source.status
        other_updated = other_source.updated_at
        with tempfile.TemporaryDirectory() as temp_dir:
            with patch.object(get_settings(), "repository_root", temp_dir):
                detection.add_archive(self.db, row.id, "notes.txt", b"PLAIN", uploaded_by="张三")
                facs_storage = f"/detection_synthesis/{row.detection_order_id}/facs.bin"
                elisa_storage = f"/detection_synthesis/{row.detection_order_id}/plate.xlsx"
                facs_path = detection._full_path(facs_storage)
                elisa_path = detection._full_path(elisa_storage)
                facs_path.parent.mkdir(parents=True, exist_ok=True)
                facs_path.write_bytes(b"FACS")
                elisa_path.write_bytes(b"ELISA")
                self.db.add(MolecularDetectionFacsFile(
                    order_id=row.id, original_name="facs.bin", storage_path=facs_storage, byte_size=4,
                ))
                self.db.add(MolecularDetectionElisa(
                    order_id=row.id, sort_no=0, qr_code="Q1", original_name="plate.xlsx",
                    storage_path=elisa_storage, byte_size=5,
                ))
                self.db.add(MolecularDetectionTarget(order_id=row.id, sort_no=0, name="靶"))
                self.db.add(MolecularDetectionControl(order_id=row.id, sort_no=0, name="对照"))
                self.db.commit()
                folder = Path(temp_dir) / "uploads" / "detection_synthesis" / row.detection_order_id
                self.assertTrue(any(path.is_file() for path in folder.rglob("*")))
                stranger = _user({
                    "molecular.page.detection_synthesis",
                    "molecular.detection_synthesis.status_edit",
                }, name="王五")
                with self.assertRaises(ForbiddenError):
                    routes.delete_order(routes.OrderIdRequest(id=row.id), self.db, stranger)
                lookalike = _user(set(), name="杨静静")
                with self.assertRaises(ForbiddenError):
                    routes.delete_order(routes.OrderIdRequest(id=row.id), self.db, lookalike)
                self.db.refresh(source)
                self.assertEqual(source.status, before_status)
                self.assertEqual(source.updated_at, before_updated)
                self.assertIsNotNone(self.db.get(MolecularDetectionOrder, row.id))
                self.assertEqual(self._child_count(MolecularDetectionFile, row.id), 1)
                named_only = _user({"molecular.page.detection_synthesis"}, name=" 杨静 ")
                with self.assertRaises(ForbiddenError):
                    routes.delete_order(routes.OrderIdRequest(id=row.id), self.db, named_only)
                yang = _user({"molecular.page.detection_synthesis", "molecular.total_admin"}, name=" 杨静 ")
                deleted = routes.delete_order(routes.OrderIdRequest(id=row.id), self.db, yang)
                self.assertEqual(deleted["data"]["id"], row.id)
                self.assertIsNone(self.db.get(MolecularDetectionOrder, row.id))
                for model in (
                    MolecularDetectionFile,
                    MolecularDetectionFacsFile,
                    MolecularDetectionElisa,
                    MolecularDetectionTarget,
                    MolecularDetectionControl,
                ):
                    self.assertEqual(self._child_count(model, row.id), 0)
                self.db.refresh(source)
                self.assertEqual(source.status, before_status)
                self.assertEqual(source.updated_at, before_updated)
                self.assertEqual([path for path in folder.rglob("*") if path.is_file()], [])
                self.assertIsNotNone(self.db.get(MolecularDetectionOrder, other.id))
                editor = _user({"molecular.detection_synthesis.edit"}, name="苏正凤")
                with self.assertRaises(ForbiddenError):
                    routes.delete_order(routes.OrderIdRequest(id=other.id), self.db, editor)
                manager = _user({"molecular.detection_synthesis.manage"}, name="马强强", job_no="BJ0289")
                removed = routes.delete_order(routes.OrderIdRequest(id=other.id), self.db, manager)
                self.assertEqual(removed["data"]["id"], other.id)
                self.assertIsNone(self.db.get(MolecularDetectionOrder, other.id))
                self.db.refresh(other_source)
                self.assertEqual(other_source.status, other_status)
                self.assertEqual(other_source.updated_at, other_updated)
                self.assertEqual(int(self.db.scalar(select(func.count()).select_from(DiscoverySynthesisOrder)) or 0), 0)
        delete_route = next(route for route in routes.router.routes if route.path == "/delete")
        spec = route_audit(delete_route)
        self.assertIsNotNone(spec)
        self.assertEqual(spec.actions[0].name, "删除检测与合成")
        self.assertEqual(spec.actions[0].code, "molecular.detection_synthesis.manage")

    def test_orders_for_plate_matches_one_block_and_hides_the_list(self):
        self.db.add_all([
            MolecularDetectionOrder(
                detection_order_id="DET-PLATE-1",
                source_transfection_id=901,
                source_transfection_order_id="TRF-PLATE-1",
                target_name="IL36R",
                project_code="P1",
                plate_nos=["IL36R-BC-20", "IL36R-BC-21"],
                source_discovery_id="DSC-PLATE-1",
                transfection_type="PCR转染",
                status="进行中",
            ),
            MolecularDetectionOrder(
                detection_order_id="DET-PLATE-2",
                source_transfection_id=902,
                source_transfection_order_id="TRF-PLATE-2",
                target_name="C1q",
                project_code="P2",
                plate_nos=["C1Q-BC-6"],
                transfection_type="PCR转染",
                status="进行中",
            ),
            MolecularDetectionOrder(
                detection_order_id="DET-PLATE-3",
                source_transfection_id=903,
                source_transfection_order_id="TRF-PLATE-3",
                target_name="IL36R",
                project_code="P3",
                plate_nos=["IL36R-BC-20"],
                transfection_type="PCR转染",
                status="进行中",
            ),
        ])
        self.db.commit()
        dated = detection.orders_for_plate(self.db, "20261122-IL36R-BC-20")
        self.assertEqual([item["detection_order_id"] for item in dated], ["DET-PLATE-1", "DET-PLATE-3"])
        self.assertEqual(
            set(dated[0]),
            {"id", "detection_order_id", "target_name", "project_code", "plate_nos", "source_discovery_id"},
        )
        self.assertEqual(dated[0]["plate_nos"], ["IL36R-BC-20", "IL36R-BC-21"])
        self.assertEqual(dated[0]["source_discovery_id"], "DSC-PLATE-1")
        self.assertEqual(detection.orders_for_plate(self.db, "C1q-BC-6")[0]["target_name"], "C1q")
        self.assertEqual(detection.orders_for_plate(self.db, "IL36R-BC-2"), [])
        self.assertEqual(detection.orders_for_plate(self.db, "20261122-IL36R-BC-20,21"), [])
        self.assertEqual(detection.orders_for_plate(self.db, "/"), [])
        self.assertEqual(detection.orders_for_plate(self.db, "板号从1开始"), [])
        both = detection.orders_for_plates(self.db, ["20261122-IL36R-BC-20", "C1q-BC-6"])
        self.assertEqual(
            [item["detection_order_id"] for item in both],
            ["DET-PLATE-1", "DET-PLATE-2", "DET-PLATE-3"],
        )
        self.assertEqual(detection.orders_for_plates(self.db, []), [])
        from pydantic import ValidationError

        from modules.discovery.workbench.routes import PlateDetectionRequest, plate_detections

        with self.assertRaises(ValidationError):
            PlateDetectionRequest()
        payload = plate_detections(
            PlateDetectionRequest(plate_nos=["20261122-IL36R-BC-20", "C1q-BC-6"]),
            self.db,
        )
        self.assertEqual(
            [item["detection_order_id"] for item in payload["data"]["items"]],
            ["DET-PLATE-1", "DET-PLATE-2", "DET-PLATE-3"],
        )
        loaded = routes.get_order(routes.OrderIdRequest(id=dated[0]["id"]), self.db)
        self.assertEqual(loaded["data"]["detection_order_id"], "DET-PLATE-1")
        self.assertEqual(loaded["data"]["source_discovery_id"], "DSC-PLATE-1")
        self.assertEqual(loaded["data"]["files"], [])

    def test_dated_comma_plate_opens_by_discovery_id_without_changing_progress(self):
        discovery_id = "DSC-261122-OPEN"
        comma_plate = "20261122-IL36R-BC-20,21"
        self.db.add_all([
            MolecularDetectionOrder(
                detection_order_id="DET-DISC-HIT",
                source_transfection_id=911,
                source_transfection_order_id="TRF-DISC-HIT",
                target_name="IL36R",
                project_code="P-HIT",
                plate_nos=["IL36R-BC-20", "IL36R-BC-21"],
                source_discovery_id=discovery_id,
                source_status="检测中",
                transfection_type="PCR转染",
                status="进行中",
            ),
            MolecularDetectionOrder(
                detection_order_id="DET-DISC-EMPTY",
                source_transfection_id=912,
                source_transfection_order_id="TRF-DISC-EMPTY",
                target_name="IL36R",
                project_code="P-EMPTY",
                plate_nos=["EMPTY-BC-1"],
                source_discovery_id=None,
                source_status="可合成",
                transfection_type="PCR转染",
                status="进行中",
            ),
            MolecularDetectionOrder(
                detection_order_id="DET-DISC-OTHER",
                source_transfection_id=913,
                source_transfection_order_id="TRF-DISC-OTHER",
                target_name="IL36R",
                project_code="P-OTHER",
                plate_nos=["OTHER-BC-1"],
                source_discovery_id="DSC-261122-OTHER",
                source_status="可合成",
                transfection_type="PCR转染",
                status="进行中",
            ),
        ])
        self.db.commit()
        self.assertEqual(detection.orders_for_plate(self.db, comma_plate), [])
        self.assertEqual(detection.orders_for_plates(self.db, [comma_plate]), [])
        self.assertEqual(detection.orders_for_plates(self.db, [comma_plate], ""), [])
        self.assertEqual(detection.orders_for_plates(self.db, [comma_plate], "   "), [])
        self.assertEqual(detection.orders_for_plates(self.db, [comma_plate], "DSC-261122-NONE"), [])
        other_only = detection.orders_for_plates(self.db, [comma_plate], "DSC-261122-OTHER")
        self.assertEqual([item["detection_order_id"] for item in other_only], ["DET-DISC-OTHER"])

        found = detection.orders_for_plates(self.db, [comma_plate], f"  {discovery_id}  ")
        self.assertEqual([item["detection_order_id"] for item in found], ["DET-DISC-HIT"])
        once = detection.orders_for_plates(
            self.db, ["IL36R-BC-20", comma_plate], discovery_id,
        )
        self.assertEqual([item["detection_order_id"] for item in once], ["DET-DISC-HIT"])

        from pydantic import ValidationError

        from modules.discovery.workbench.routes import PlateDetectionRequest, plate_detections

        with self.assertRaises(ValidationError):
            PlateDetectionRequest(discovery_id=discovery_id)
        with self.assertRaises(ValidationError):
            PlateDetectionRequest(plate_nos=[comma_plate], discovery_id="D" * 33)
        missed = plate_detections(PlateDetectionRequest(plate_nos=[comma_plate]), self.db)
        self.assertEqual(missed["data"]["items"], [])
        opened = plate_detections(
            PlateDetectionRequest(plate_nos=[comma_plate], discovery_id=discovery_id),
            self.db,
        )
        self.assertEqual(
            [item["detection_order_id"] for item in opened["data"]["items"]],
            ["DET-DISC-HIT"],
        )
        self.db.expire_all()
        hit = self.db.scalar(
            select(MolecularDetectionOrder).where(MolecularDetectionOrder.detection_order_id == "DET-DISC-HIT")
        )
        empty = self.db.scalar(
            select(MolecularDetectionOrder).where(MolecularDetectionOrder.detection_order_id == "DET-DISC-EMPTY")
        )
        other = self.db.scalar(
            select(MolecularDetectionOrder).where(MolecularDetectionOrder.detection_order_id == "DET-DISC-OTHER")
        )
        self.assertEqual(hit.source_status, "检测中")
        self.assertEqual(empty.source_status, "可合成")
        self.assertEqual(other.source_status, "可合成")
        hit.source_status = "可合成"
        self.db.commit()
        again = detection.orders_for_plates(self.db, [comma_plate], discovery_id)
        self.assertEqual([item["detection_order_id"] for item in again], ["DET-DISC-HIT"])
        self.db.expire_all()
        self.assertEqual(
            self.db.get(MolecularDetectionOrder, hit.id).source_status,
            "可合成",
        )

    def test_plate_lookup_stays_on_workbench_page(self):
        from modules.discovery.workbench import routes as workbench_routes

        plate_route = next(route for route in workbench_routes.router.routes if route.path == "/plate_detections")
        requirement = next(
            dep.dependency for dep in plate_route.dependencies if isinstance(dep.dependency, PermissionRequirement)
        )
        self.assertEqual(requirement.codes, ("discovery.page.workbench",))
        self.assertEqual(
            _requirement("/product").codes,
            ("molecular.page.detection_synthesis", "discovery.page.workbench"),
        )
        self.assertEqual(_requirement("/list").codes, ("molecular.page.detection_synthesis",))
        self.assertEqual(
            _requirement("/order").codes,
            ("molecular.page.detection_synthesis", "discovery.page.workbench"),
        )
        order_spec = route_audit(next(route for route in routes.router.routes if route.path == "/order"))
        self.assertIsNotNone(order_spec)
        self.assertTrue(order_spec.quiet)
        self.assertEqual(
            _requirement("/files/{file_id}").codes,
            ("molecular.page.detection_synthesis", "discovery.page.workbench"),
        )
        self.assertNotIn("discovery.page.workbench", _requirement("/save").codes)
        for path in (
            "/files/upload", "/files/delete", "/product/save",
            "/product/well-overrides", "/product/well-total", "/product/detect-target",
            "/product/elisa/upload", "/product/elisa/clear",
            "/product/facs/upload", "/product/facs/delete",
        ):
            self.assertIn("discovery.page.workbench", _requirement(path).codes)
        self.assertEqual(
            _requirement("/product/save").codes,
            (
                "molecular.page.detection_synthesis",
                "discovery.page.workbench",
                "molecular.detection_synthesis.edit",
                "molecular.detection_synthesis.status_edit",
            ),
        )
        _requirement("/product/save")(_user({"molecular.detection_synthesis.status_edit"}))
        _requirement("/product/save")(_user({"molecular.page.detection_synthesis"}))
        for path in ("/product/elisa/{plate_id}/file", "/product/facs/{file_id}"):
            self.assertIn("discovery.page.workbench", _requirement(path).codes)

    def test_well_override_keeps_rule_and_reupload_clears_it(self):
        from modules.molecular_cell.detection_synthesis.facs_plate import parse_facs_plate

        self._pcr()
        order = self._one()
        order.detection_order_id = "DET-261210-AT3AUY"
        self.db.commit()
        with tempfile.TemporaryDirectory() as temp_dir:
            with patch.object(get_settings(), "repository_root", temp_dir):
                detection.add_archive(self.db, order.id, "IFNA-H-对照板.xlsx", self._nc_control_xlsx())
                saved = detection.add_archive(self.db, order.id, "IFNA-H-BC-6.xlsx", self._nc_sample_xlsx())
                sample_id = next(item["id"] for item in saved["files"] if item["original_name"] == "IFNA-H-BC-6.xlsx")
                opened = product.get_product(self.db, order.id)
                sample = next(item for item in opened["elisa_reads"] if item["file_id"] == sample_id)
                self.assertTrue(sample["positive"][0][0])
                self.assertIsNone(sample["positive_overrides"])
                marked = product.save_well_overrides(
                    self.db, sample_id, "product", {"A1": False, "B1": True, "A2": True}, opened["content_version"],
                )
                sample = next(item for item in marked["elisa_reads"] if item["file_id"] == sample_id)
                self.assertTrue(sample["positive"][0][0])
                self.assertEqual(sample["positive_overrides"], {"A1": False, "B1": True})
                self.assertIsNone(product.get_product(self.db, order.id)["facs_positive_overrides"])
                board = product.save_well_overrides(
                    self.db, order.id, "order", {"C3": True}, marked["content_version"],
                )
                self.assertEqual(board["facs_positive_overrides"], {"C3": True})
                with self.assertRaisesRegex(ValueError, "手改孔格式不对"):
                    product.save_well_overrides(self.db, order.id, "order", {"Z9": True}, board["content_version"])
                plate = product.save_product(self.db, order.id, {
                    "content_version": board["content_version"],
                    "elisa": [{"qr_code": "手填"}],
                })
                plate_id = plate["elisa"][0]["id"]
                uploaded = product.upload_elisa(self.db, plate_id, "吸光度.xlsx", self._nc_sample_xlsx())
                self.assertIsNone(uploaded["plate"]["positive_overrides"])
                touched = product.save_well_overrides(
                    self.db, plate_id, "elisa", {"A1": False}, uploaded["content_version"],
                )
                self.assertEqual(
                    next(item for item in touched["elisa"] if item["id"] == plate_id)["positive_overrides"],
                    {"A1": False},
                )
                replaced = product.upload_elisa(self.db, plate_id, "再传.xlsx", self._nc_sample_xlsx())
                self.assertIsNone(replaced["plate"]["positive_overrides"])
                self.assertTrue(replaced["plate"]["positive"][0][0])
                facs_csv = "统计项,%Parent\n,1,2,3,4,5,6,7,8,9,10,11,12\nA,10,20,0,0,0,0,0,0,0,0,0,0\n"
                parsed = parse_facs_plate(facs_csv.encode(), "facs.csv")
                self.assertFalse(parsed["positive"][0][0])
                self.assertTrue(parsed["positive"][0][1])
                facs = product.upload_facs(self.db, order.id, "facs.csv", facs_csv.encode(), content_version=replaced["content_version"])
                self.assertIsNone(facs["content_version"] and product.get_product(self.db, order.id)["facs_positive_overrides"])
                self.assertTrue(facs["file"]["positive"][0][1])
                self.assertIsNone(facs["file"]["positive_overrides"])
                kept = product.save_well_overrides(
                    self.db, facs["file"]["id"], "facs", {"A1": True, "A2": True}, facs["content_version"],
                )
                stored = next(item for item in kept["facs_files"] if item["id"] == facs["file"]["id"])
                self.assertEqual(stored["positive_overrides"], {"A1": True})
                self.assertTrue(stored["positive"][0][1])
                again = product.upload_facs(self.db, order.id, "facs.csv", facs_csv.encode(), content_version=kept["content_version"])
                fresh = next(item for item in again["file"] and [again["file"]])
                self.assertIsNone(fresh["positive_overrides"])

    def _positive_wells(self, mask):
        wells = []
        for row_index, row in enumerate(mask or []):
            for column, flag in enumerate(row):
                if flag:
                    wells.append(f"{'ABCDEFGH'[row_index]}{column + 1}")
        return wells

    def test_facs_parent_above_15_ignores_mean(self):
        from modules.molecular_cell.detection_synthesis.facs_plate import is_facs_table, parse_facs_plate

        header = "," + ",".join(str(column) for column in range(1, 13))
        scaled = parse_facs_plate((
            "统计项,Tube1·G2·RL1-H·Mean\n"
            f"{header}\n"
            "A,651,934,800,0,0,0,0,0,0,0,0,0\n"
            "统计项,%Parent\n"
            f"{header}\n"
            "A,0.15,0.16,0,0,0,0,0,0,0,0,0,0\n"
        ).encode(), "heat.csv")
        self.assertEqual(scaled["matrix"][0][0], 15)
        self.assertEqual(scaled["matrix"][0][1], 16)
        self.assertNotIn(651, [value for row in scaled["matrix"] for value in row])
        self.assertFalse(scaled["positive"][0][0])
        self.assertTrue(scaled["positive"][0][1])

        tied = parse_facs_plate((
            "统计项,%Parent\n"
            f"{header}\n"
            "A,15,15.1,14.9,0,0,0,0,0,0,0,0,0\n"
        ).encode(), "tied.csv")
        self.assertEqual(tied["matrix"][0][0], 15)
        self.assertFalse(tied["positive"][0][0])
        self.assertTrue(tied["positive"][0][1])
        self.assertFalse(tied["positive"][0][2])

        imported = parse_facs_plate((
            "Experiment : plate\n"
            f"{header}\n"
            "A,0.2,20,15,0,0,0,0,0,0,0,0,0\n"
        ).encode(), "sarto.csv")
        self.assertEqual(imported["matrix"][0][0], 0.2)
        self.assertFalse(imported["positive"][0][0])
        self.assertTrue(imported["positive"][0][1])
        self.assertFalse(imported["positive"][0][2])

        elisa = ("波长：450 nm\n" + header + "\nA,0.2,0.3,0,0,0,0,0,0,0,0,0,0\n").encode()
        self.assertFalse(is_facs_table(elisa, "od.csv"))

        control = (
            "样本名称,TFR1-H-PC\n"
            "\n"
            "试管名称\n"
            f"{header}\n"
            "A,,试管 1,试管 2,,试管 3,试管 4,,试管 5,试管 6,,试管 7,试管 8\n"
            "统计项,Tube1·G2·RL1-H·Mean\n"
            f"{header}\n"
            "A,,651,934,,678,718,,26055,20698,,649,683\n"
            "B,,,,,,,,41512,42672,,,\n"
            "统计项,(Tube1·G4·%Parent)*100\n"
            f"{header}\n"
            "A,,1%,7%,,1%,2%,,63%,59%,,2%,3%\n"
            "B,,,,,,,,59%,71%,,,\n"
        ).encode()
        parsed = parse_facs_plate(control, "热图_TFR1-H-对照板.csv")
        self.assertEqual(parsed["matrix"][0][1], 1)
        self.assertEqual(self._positive_wells(parsed["positive"]), ["A8", "A9", "B8", "B9"])
        gbk = control.decode("utf-8").encode("gb18030")
        self.assertTrue(is_facs_table(gbk, "热图_TFR1-H-对照板.csv"))
        gbk_parsed = parse_facs_plate(gbk, "热图_TFR1-H-对照板.csv")
        self.assertEqual(gbk_parsed["matrix"][0][7], 63)
        self.assertEqual(gbk_parsed["matrix"][0][8], 59)
        self.assertEqual(gbk_parsed["matrix"][1][7], 59)
        self.assertEqual(gbk_parsed["matrix"][1][8], 71)
        self.assertEqual(self._positive_wells(gbk_parsed["positive"]), ["A8", "A9", "B8", "B9"])
        bc = (
            "统计项,%Parent\n"
            f"{header}\n"
            "A,48,77,2,0,0,0,0,0,0,0,0,0\n"
        ).encode()

        self._pcr()
        order = self._one()
        with tempfile.TemporaryDirectory() as temp_dir:
            with patch.object(get_settings(), "repository_root", temp_dir):
                detection.add_archive(
                    self.db, order.id, "热图_TFR1-H-对照板.csv", gbk, placement="product",
                )
                detection.add_archive(
                    self.db, order.id, "热图_TFR1-H-BC-61_261210.csv", bc, placement="product",
                )
                detection.add_archive(self.db, order.id, "吸光度.csv", elisa, placement="product")
                detail = product.get_product(self.db, order.id)
                self.assertEqual([item["original_name"] for item in detail["elisa_reads"]], ["吸光度.csv"])
                self.assertIsNone(detail["elisa_reads"][0]["positive"])
                self.assertEqual(detail["elisa_reads"][0]["absorbance"]["matrix"][0][0], 0.2)
                self.assertEqual(
                    [item["original_name"] for item in detail["facs_reads"]],
                    ["热图_TFR1-H-对照板.csv", "热图_TFR1-H-BC-61_261210.csv"],
                )
                heat = detail["facs_reads"][0]
                self.assertEqual(heat["original_name"], "热图_TFR1-H-对照板.csv")
                self.assertEqual(heat["matrix"][0][1], 1)
                self.assertEqual(self._positive_wells(heat["positive"]), ["A8", "A9", "B8", "B9"])
                marked = product.save_well_overrides(
                    self.db,
                    heat["file_id"],
                    "product",
                    {"A8": False, "A2": True, "A9": True},
                    detail["content_version"],
                )
                stored = next(item for item in marked["facs_reads"] if item["file_id"] == heat["file_id"])
                self.assertEqual(stored["positive_overrides"], {"A8": False, "A2": True})
                self.assertEqual(self._positive_wells(stored["positive"]), ["A8", "A9", "B8", "B9"])
                self.assertEqual([item["original_name"] for item in marked["elisa_reads"]], ["吸光度.csv"])

    def test_detection_well_total_persists_until_excel_is_replaced(self):
        self._pcr()
        order = self._one()
        order.detection_order_id = "DET-261210-AT3AUY"
        self.db.commit()
        with tempfile.TemporaryDirectory() as temp_dir:
            with patch.object(get_settings(), "repository_root", temp_dir):
                detection.add_archive(self.db, order.id, "IFNA-H-对照板.xlsx", self._nc_control_xlsx())
                saved = detection.add_archive(self.db, order.id, "IFNA-H-BC-6.xlsx", self._nc_sample_xlsx())
                sample_id = next(item["id"] for item in saved["files"] if item["original_name"] == "IFNA-H-BC-6.xlsx")
                control_id = next(item["id"] for item in saved["files"] if item["original_name"] == "IFNA-H-对照板.xlsx")
                opened = product.get_product(self.db, order.id)
                sample = next(item for item in opened["elisa_reads"] if item["file_id"] == sample_id)
                control = next(item for item in opened["elisa_reads"] if item["file_id"] == control_id)
                self.assertIsNone(sample["well_total"])
                self.assertIsNone(control["well_total"])
                marked = product.save_well_total(self.db, sample_id, "product", 48, opened["content_version"])
                sample = next(item for item in marked["elisa_reads"] if item["file_id"] == sample_id)
                self.assertEqual(sample["well_total"], 48)
                self.assertEqual(self.db.get(MolecularDetectionFile, sample_id).well_total, 48)
                self.assertIsNone(self.db.get(MolecularDetectionFile, control_id).well_total)
                kept = product.save_well_overrides(
                    self.db, sample_id, "product", {"A1": False}, marked["content_version"],
                )
                sample = next(item for item in kept["elisa_reads"] if item["file_id"] == sample_id)
                self.assertEqual(sample["well_total"], 48)
                self.assertEqual(sample["positive_overrides"], {"A1": False})
                explicit = product.save_well_total(self.db, sample_id, "product", 96, kept["content_version"])
                self.assertEqual(
                    next(item for item in explicit["elisa_reads"] if item["file_id"] == sample_id)["well_total"],
                    96,
                )
                cleared = product.save_well_total(self.db, sample_id, "product", 0, explicit["content_version"])
                self.assertIsNone(next(item for item in cleared["elisa_reads"] if item["file_id"] == sample_id)["well_total"])
                with self.assertRaisesRegex(ValueError, "对照板总孔数不改"):
                    product.save_well_total(self.db, control_id, "product", 40, cleared["content_version"])
                self.assertIsNone(self.db.get(MolecularDetectionFile, control_id).well_total)
                with self.assertRaisesRegex(ValueError, "总孔数格式不对"):
                    product.save_well_total(self.db, sample_id, "facs", 12, cleared["content_version"])
                plate = product.save_product(self.db, order.id, {
                    "content_version": cleared["content_version"],
                    "elisa": [{"qr_code": "手填", "well_total": 80}],
                })
                plate_id = plate["elisa"][0]["id"]
                self.assertEqual(plate["elisa"][0]["well_total"], 80)
                untouched = routes.save_product(
                    routes.ProductSaveRequest(
                        id=order.id,
                        content_version=plate["content_version"],
                        elisa=[{"id": plate_id, "qr_code": "仍在"}],
                    ),
                    self.db,
                    _user({"molecular.page.detection_synthesis", "molecular.detection_synthesis.status_edit"}),
                )
                self.assertEqual(untouched["data"]["elisa"][0]["well_total"], 80)
                self.assertEqual(untouched["data"]["elisa"][0]["qr_code"], "仍在")
                uploaded = product.upload_elisa(self.db, plate_id, "吸光度.xlsx", self._nc_sample_xlsx())
                self.assertIsNone(uploaded["plate"]["well_total"])
                self.assertIsNone(uploaded["plate"]["positive_overrides"])
                again = product.save_well_total(self.db, plate_id, "elisa", "64", uploaded["content_version"])
                self.assertEqual(next(item for item in again["elisa"] if item["id"] == plate_id)["well_total"], 64)
                wiped = product.clear_elisa_file(self.db, plate_id, again["content_version"])
                self.assertIsNone(wiped["plate"]["well_total"])
                self.assertIsNone(self.db.get(MolecularDetectionElisa, plate_id).well_total)

    def test_facs_heatmap_well_total_saves_on_the_product_file(self):
        header = "," + ",".join(str(column) for column in range(1, 13))
        heat_csv = (
            "统计项,%Parent\n"
            f"{header}\n"
            "A,16,0,0,0,0,0,0,0,0,0,0,0\n"
        ).encode()
        control_csv = (
            "统计项,%Parent\n"
            f"{header}\n"
            "A,1,0,0,0,0,0,0,0,0,0,0,0\n"
        ).encode()
        elisa_csv = ("波长：450 nm\n" + header + "\nA,0.2,0.3,0,0,0,0,0,0,0,0,0,0\n").encode()
        self._pcr()
        order = self._one()
        with tempfile.TemporaryDirectory() as temp_dir:
            with patch.object(get_settings(), "repository_root", temp_dir):
                detection.add_archive(self.db, order.id, "热图_对照板.csv", control_csv, placement="product")
                detection.add_archive(self.db, order.id, "热图_BC.csv", heat_csv, placement="product")
                detection.add_archive(self.db, order.id, "吸光度.csv", elisa_csv, placement="product")
                opened = product.get_product(self.db, order.id)
                heat = next(item for item in opened["facs_reads"] if item["original_name"] == "热图_BC.csv")
                control = next(item for item in opened["facs_reads"] if "对照板" in item["original_name"])
                sample = next(item for item in opened["elisa_reads"] if item["original_name"] == "吸光度.csv")
                self.assertIsNone(heat["well_total"])
                self.assertIsNone(control["well_total"])
                self.assertIsNone(sample["well_total"])
                self.assertNotIn("热图_BC.csv", [item["original_name"] for item in opened["elisa_reads"]])

                marked = product.save_well_total(self.db, heat["file_id"], "product", 48, opened["content_version"])
                stored = next(item for item in marked["facs_reads"] if item["file_id"] == heat["file_id"])
                self.assertEqual(stored["well_total"], 48)
                self.assertEqual(self.db.get(MolecularDetectionFile, heat["file_id"]).well_total, 48)
                self.assertIsNone(next(item for item in marked["facs_reads"] if item["file_id"] == control["file_id"])["well_total"])
                self.assertIsNone(next(item for item in marked["elisa_reads"] if item["file_id"] == sample["file_id"])["well_total"])

                kept = product.save_well_overrides(
                    self.db, heat["file_id"], "product", {"A1": False}, marked["content_version"],
                )
                stored = next(item for item in kept["facs_reads"] if item["file_id"] == heat["file_id"])
                self.assertEqual(stored["well_total"], 48)
                self.assertEqual(stored["positive_overrides"], {"A1": False})

                explicit = product.save_well_total(self.db, heat["file_id"], "product", 96, kept["content_version"])
                self.assertEqual(
                    next(item for item in explicit["facs_reads"] if item["file_id"] == heat["file_id"])["well_total"],
                    96,
                )
                cleared = product.save_well_total(self.db, heat["file_id"], "product", 0, explicit["content_version"])
                self.assertIsNone(next(item for item in cleared["facs_reads"] if item["file_id"] == heat["file_id"])["well_total"])
                self.assertIsNone(self.db.get(MolecularDetectionFile, heat["file_id"]).well_total)
                filled = product.save_well_total(self.db, heat["file_id"], "product", "48", cleared["content_version"])
                blank = product.save_well_total(self.db, heat["file_id"], "product", "", filled["content_version"])
                self.assertIsNone(next(item for item in blank["facs_reads"] if item["file_id"] == heat["file_id"])["well_total"])

                with self.assertRaisesRegex(ValueError, "对照板总孔数不改"):
                    product.save_well_total(self.db, control["file_id"], "product", 40, blank["content_version"])
                self.assertIsNone(self.db.get(MolecularDetectionFile, control["file_id"]).well_total)
                with self.assertRaisesRegex(ValueError, "总孔数格式不对"):
                    product.save_well_total(self.db, heat["file_id"], "facs", 12, blank["content_version"])

                elisa_saved = product.save_well_total(self.db, sample["file_id"], "product", 64, blank["content_version"])
                self.assertEqual(
                    next(item for item in elisa_saved["elisa_reads"] if item["file_id"] == sample["file_id"])["well_total"],
                    64,
                )
                self.assertEqual(self.db.get(MolecularDetectionFile, sample["file_id"]).well_total, 64)
                self.assertIsNone(self.db.get(MolecularDetectionFile, heat["file_id"]).well_total)

                restored = product.save_well_total(
                    self.db, heat["file_id"], "product", 48, elisa_saved["content_version"],
                )
                again = detection.add_archive(self.db, order.id, "热图_BC.csv", heat_csv, placement="product")
                new_id = max(item["id"] for item in again["files"] if item["original_name"] == "热图_BC.csv")
                self.assertNotEqual(new_id, heat["file_id"])
                self.assertIsNone(self.db.get(MolecularDetectionFile, new_id).well_total)
                self.assertEqual(self.db.get(MolecularDetectionFile, heat["file_id"]).well_total, 48)
                self.assertEqual(self.db.get(MolecularDetectionFile, sample["file_id"]).well_total, 64)
                detection.delete_file(self.db, new_id)
                self.assertIsNone(self.db.get(MolecularDetectionFile, new_id))
                self.assertEqual(self.db.get(MolecularDetectionFile, heat["file_id"]).well_total, 48)
                self.assertEqual(
                    next(item for item in restored["facs_reads"] if item["file_id"] == heat["file_id"])["well_total"],
                    48,
                )

    def test_detection_detect_target_saves_per_plate(self):
        header = "," + ",".join(str(column) for column in range(1, 13))
        heat_csv = (
            "统计项,%Parent\n"
            f"{header}\n"
            "A,16,0,0,0,0,0,0,0,0,0,0,0\n"
        ).encode()
        control_csv = (
            "统计项,%Parent\n"
            f"{header}\n"
            "A,1,0,0,0,0,0,0,0,0,0,0,0\n"
        ).encode()
        elisa_csv = ("波长：450 nm\n" + header + "\nA,0.2,0.3,0,0,0,0,0,0,0,0,0,0\n").encode()
        self._pcr()
        order = self._one()
        with tempfile.TemporaryDirectory() as temp_dir:
            with patch.object(get_settings(), "repository_root", temp_dir):
                detection.add_archive(self.db, order.id, "IFNA-H-对照板.csv", elisa_csv, placement="product")
                detection.add_archive(self.db, order.id, "吸光度.csv", elisa_csv, placement="product")
                detection.add_archive(self.db, order.id, "热图_对照板.csv", control_csv, placement="product")
                detection.add_archive(self.db, order.id, "热图_BC.csv", heat_csv, placement="product")
                opened = product.get_product(self.db, order.id)
                sample = next(item for item in opened["elisa_reads"] if item["original_name"] == "吸光度.csv")
                control = next(item for item in opened["elisa_reads"] if "对照板" in item["original_name"])
                heat = next(item for item in opened["facs_reads"] if item["original_name"] == "热图_BC.csv")
                facs_control = next(item for item in opened["facs_reads"] if "对照板" in item["original_name"])
                self.assertEqual(sample["detect_target"], "")
                self.assertEqual(control["detect_target"], "")
                self.assertEqual(heat["detect_target"], "")
                saved = product.save_detect_target(
                    self.db, sample["file_id"], "product", "  HER3  ", opened["content_version"],
                )
                self.assertEqual(
                    next(item for item in saved["elisa_reads"] if item["file_id"] == sample["file_id"])["detect_target"],
                    "HER3",
                )
                self.assertEqual(self.db.get(MolecularDetectionFile, sample["file_id"]).detect_target, "HER3")
                self.assertIsNone(self.db.get(MolecularDetectionFile, control["file_id"]).detect_target)
                heat_saved = product.save_detect_target(
                    self.db, heat["file_id"], "product", "TFR1", saved["content_version"],
                )
                self.assertEqual(
                    next(item for item in heat_saved["facs_reads"] if item["file_id"] == heat["file_id"])["detect_target"],
                    "TFR1",
                )
                self.assertEqual(
                    next(item for item in heat_saved["elisa_reads"] if item["file_id"] == sample["file_id"])["detect_target"],
                    "HER3",
                )
                self.assertEqual(self.db.get(MolecularDetectionFile, heat["file_id"]).detect_target, "TFR1")
                with self.assertRaisesRegex(ValueError, "对照板检测靶标不改"):
                    product.save_detect_target(
                        self.db, control["file_id"], "product", "不该写", heat_saved["content_version"],
                    )
                with self.assertRaisesRegex(ValueError, "对照板检测靶标不改"):
                    product.save_detect_target(
                        self.db, facs_control["file_id"], "product", "不该写", heat_saved["content_version"],
                    )
                with self.assertRaisesRegex(ValueError, "检测靶标格式不对"):
                    product.save_detect_target(
                        self.db, heat["file_id"], "facs", "不该写", heat_saved["content_version"],
                    )
                cleared = product.save_detect_target(
                    self.db, sample["file_id"], "product", "   ", heat_saved["content_version"],
                )
                self.assertEqual(
                    next(item for item in cleared["elisa_reads"] if item["file_id"] == sample["file_id"])["detect_target"],
                    "",
                )
                self.assertIsNone(self.db.get(MolecularDetectionFile, sample["file_id"]).detect_target)
                plate = product.save_product(self.db, order.id, {
                    "content_version": cleared["content_version"],
                    "elisa": [{"qr_code": "手填", "detect_target": "CD71"}],
                })
                plate_id = plate["elisa"][0]["id"]
                self.assertEqual(plate["elisa"][0]["detect_target"], "CD71")
                untouched = routes.save_product(
                    routes.ProductSaveRequest(
                        id=order.id,
                        content_version=plate["content_version"],
                        elisa=[{"id": plate_id, "qr_code": "仍在"}],
                    ),
                    self.db,
                    _user({"molecular.page.detection_synthesis", "molecular.detection_synthesis.status_edit"}),
                )
                self.assertEqual(untouched["data"]["elisa"][0]["detect_target"], "CD71")
                again = product.save_detect_target(
                    self.db, plate_id, "elisa", "BCMA", untouched["data"]["content_version"],
                )
                self.assertEqual(next(item for item in again["elisa"] if item["id"] == plate_id)["detect_target"], "BCMA")
                uploaded = product.upload_elisa(self.db, plate_id, "吸光度.xlsx", self._nc_sample_xlsx())
                self.assertEqual(uploaded["plate"]["detect_target"], "BCMA")
                self.assertEqual(self.db.get(MolecularDetectionElisa, plate_id).detect_target, "BCMA")
                with self.assertRaisesRegex(ValueError, "检测靶标不能超过500个字"):
                    product.save_detect_target(
                        self.db, plate_id, "elisa", "甲" * 501, uploaded["content_version"],
                    )

    def _species_control_xlsx(self):
        book = Workbook()
        sheet = book.active
        sheet["A6"] = "波长：450 nm"
        sheet["A10"] = "吸光值"
        for column in range(1, 13):
            sheet.cell(10, column + 1, column)
        sheet["A11"] = "A"
        sheet.cell(11, 3, 0.05)
        sheet.cell(11, 4, 0.05)
        sheet["A13"] = "C"
        sheet.cell(13, 3, 0.20)
        sheet.cell(13, 4, 0.20)
        sheet["A15"] = "E"
        sheet.cell(15, 3, 0.30)
        sheet.cell(15, 4, 0.30)
        sheet["A17"] = "G"
        sheet.cell(17, 3, 0.40)
        sheet.cell(17, 4, 0.40)
        buffer = io.BytesIO()
        book.save(buffer)
        return buffer.getvalue()

    def _species_sample_xlsx(self):
        book = Workbook()
        sheet = book.active
        sheet["A2"] = "吸光值"
        for column in range(1, 13):
            sheet.cell(2, column + 1, column)
        sheet["A3"] = "A"
        sheet.cell(3, 2, 0.15)
        buffer = io.BytesIO()
        book.save(buffer)
        return buffer.getvalue()

    def test_embedded_elisa_picks_nc_wells_by_detect_target(self):
        matrix = [[None] * 12 for _ in range(8)]
        matrix[0][1] = 0.05
        matrix[0][2] = 0.05
        matrix[2][1] = 0.20
        matrix[2][2] = 0.20
        matrix[4][1] = 0.30
        matrix[4][2] = 0.30
        matrix[6][1] = 0.40
        matrix[6][2] = 0.40
        self.assertAlmostEqual(product._control_nc_threshold(matrix, "HumanNBTR2-his"), 0.10)
        self.assertAlmostEqual(product._control_nc_threshold(matrix, "CynoNBTR2-his"), 0.40)
        self.assertAlmostEqual(product._control_nc_threshold(matrix, "mouseNBTR2-his"), 0.60)
        self.assertAlmostEqual(product._control_nc_threshold(matrix, "DOG-his"), 0.80)
        self.assertAlmostEqual(product._control_nc_threshold(matrix, "cat-his"), 0.10)
        self.assertAlmostEqual(product._control_nc_threshold(matrix, "猫-his"), 0.10)
        self.assertAlmostEqual(product._control_nc_threshold(matrix, ""), 0.10)
        self.assertAlmostEqual(product._control_nc_threshold(matrix, "CynoNBTR2-his", "RABBIT"), 0.10)
        matrix[2][2] = None
        self.assertAlmostEqual(product._control_nc_threshold(matrix, "CynoNBTR2-his"), 0.40)
        matrix[2][1] = None
        self.assertIsNone(product._control_nc_threshold(matrix, "CynoNBTR2-his"))

        self._pcr()
        order = self._one()
        order.mouse_strain = "Trianni Tac"
        self.db.commit()
        with tempfile.TemporaryDirectory() as temp_dir:
            with patch.object(get_settings(), "repository_root", temp_dir):
                detection.add_archive(
                    self.db, order.id, "NBTR2-H-F-对照板.xlsx", self._species_control_xlsx(), placement="product",
                )
                saved = detection.add_archive(
                    self.db, order.id, "NBTR2-H-1.xlsx", self._species_sample_xlsx(), placement="product",
                )
                saved = detection.add_archive(
                    self.db, order.id, "NBTR2-F-1.xlsx", self._species_sample_xlsx(), placement="product",
                )
                human_id = next(item["id"] for item in saved["files"] if item["original_name"] == "NBTR2-H-1.xlsx")
                cyno_id = next(item["id"] for item in saved["files"] if item["original_name"] == "NBTR2-F-1.xlsx")
                opened = product.get_product(self.db, order.id)
                human_saved = product.save_detect_target(
                    self.db, human_id, "product", "HumanNBTR2-his", opened["content_version"],
                )
                cyno_saved = product.save_detect_target(
                    self.db, cyno_id, "product", "CynoNBTR2-his", human_saved["content_version"],
                )
                marked = product.save_well_overrides(
                    self.db, cyno_id, "product", {"A1": True}, cyno_saved["content_version"],
                )
                cyno = next(item for item in marked["elisa_reads"] if item["file_id"] == cyno_id)
                self.assertEqual(cyno["positive_overrides"], {"A1": True})
                human_rule = product.save_well_overrides(
                    self.db, human_id, "product", {"A1": True}, marked["content_version"],
                )
                human = next(item for item in human_rule["elisa_reads"] if item["file_id"] == human_id)
                self.assertIsNone(human["positive_overrides"])
                order.mouse_strain = "RABBIT"
                self.db.commit()
                rabbit = product.save_well_overrides(
                    self.db, cyno_id, "product", {"A1": True}, human_rule["content_version"],
                )
                cyno = next(item for item in rabbit["elisa_reads"] if item["file_id"] == cyno_id)
                self.assertIsNone(cyno["positive_overrides"])

    def _child_count(self, model, order_id):
        return int(self.db.scalar(
            select(func.count()).select_from(model).where(model.order_id == order_id)
        ) or 0)


class DetectionSaveTests(DbTestCase):
    tables = (MolecularDetectionOrder, MolecularDetectionFile, MolecularTransfectionOrder)

    def setUp(self):
        super().setUp()
        for key in (1, 2):
            self.db.add(MolecularDetectionOrder(
                id=key, detection_order_id=f"DET-{key}", source_transfection_id=key,
                source_transfection_order_id=f"T-{key}", source_status=detection.PROGRESS_AWAIT,
            ))
        self.db.commit()
        self.context = _user({routes.EDIT_PERMISSION, routes.STATUS_PERMISSION})
        app = FastAPI()
        setup_exception_handlers(app)
        app.include_router(routes.router)
        app.dependency_overrides[routes.get_db] = lambda: self.db
        app.dependency_overrides[routes.get_user_context] = lambda: self.context
        self.client = TestClient(app)
        self.addCleanup(self.client.close)

    def test_task_tracks_owner_and_retries_only_shared_copy(self):
        from uuid import uuid4
        from modules.molecular_cell.detection_synthesis import upload_tasks

        actor = SimpleNamespace(id=1, display_name="operator")
        self.client.app.dependency_overrides[routes.get_current_user] = lambda: actor
        key = uuid4().hex
        url = f"/files/tasks/{key}"
        with tempfile.TemporaryDirectory() as repo, patch.object(
            get_settings(), "repository_root", Path(repo)
        ), patch.object(upload_tasks, "SessionLocal", self.Session), patch.object(
            upload_tasks, "sync_order_to_shared", side_effect=[OSError("offline"), None]
        ):
            body = {"order_id": "1", "task_id": key}
            files = {"file": ("demo.zip", _zip_bytes({"d/file.seq": b"ok"}))}
            response = self.client.post("/files/upload", data=body, files=files)
            self.assertEqual(response.status_code, 200, response.text)
            self.assertEqual(self.client.get(url).json()["data"]["state"], "sync_failed")
            actor.id = 2
            self.assertEqual(self.client.get(url).json()["data"]["state"], "unknown")
            actor.id = 1
            self.assertEqual(self.client.post(url + "/retry-sync").status_code, 200)
            self.assertEqual(self.client.get(url).json()["data"]["state"], "done")
            self.assertNotEqual(self.client.post("/files/upload", data=body, files=files).status_code, 200)
            self.assertEqual(len(self.db.scalars(select(MolecularDetectionFile)).all()), 2)

    def test_single_save_keeps_legacy_response_and_checks_only_submitted_fields(self):
        legacy = self.client.post("/save", json={"id": 1, "project_abbr": "A"})
        self.assertEqual(legacy.status_code, 200, legacy.text)
        self.assertEqual(legacy.json()["data"]["project_abbr"], "A")
        stale = self.client.post("/save", json={
            "id": 1, "project_abbr": "B", "_expected": {"project_abbr": None},
        })
        self.assertEqual(stale.status_code, 409, stale.text)
        saved = self.client.post("/save", json={
            "id": 1, "sequence_analyst": "  甲  ",
            "_expected": {"sequence_analyst": "", "project_abbr": None, "test_sent_on": "2026-12-01"},
        })
        self.assertEqual(saved.status_code, 200, saved.text)
        self.assertEqual(saved.json()["data"]["project_abbr"], "A")
        self.assertEqual(saved.json()["data"]["sequence_analyst"], "甲")

    def test_batch_locks_once_commits_once_and_returns_request_order(self):
        items = [
            {"id": 2, "project_abbr": "B", "_expected": {"project_abbr": None, "remark": "无关"}},
            {"id": 1, "project_abbr": "A"},
        ]
        with patch.object(detection, "lock_rows_by_id", wraps=detection.lock_rows_by_id) as lock, \
                patch.object(self.db, "commit", wraps=self.db.commit) as commit:
            saved = self.client.post("/batch_save", json={"items": items})
        self.assertEqual(saved.status_code, 200, saved.text)
        lock.assert_called_once()
        commit.assert_called_once()
        rows = saved.json()["data"]["items"]
        self.assertEqual([(row["id"], row["project_abbr"]) for row in rows], [(2, "B"), (1, "A")])
        self.assertIn("files", rows[0])
        self.assertIn("pcr_rows", rows[0])
        self.db.expire_all()
        self.assertEqual(self.db.get(MolecularDetectionOrder, 1).project_abbr, "A")
        self.assertEqual(self.db.get(MolecularDetectionOrder, 2).project_abbr, "B")
        route = next(route for route in routes.router.routes if route.path == "/batch_save")
        self.assertEqual(route_audit(route).actions[0].name, "批量保存检测与合成")

    def test_batch_rejects_invalid_or_stale_later_rows_without_writing_the_first(self):
        first = {"id": 1, "project_abbr": "A"}
        for items, expected_status in (
            ([first, {"id": 2, "project_abbr": "B", "_expected": {"project_abbr": "旧值"}}], 409),
            ([first, {"id": 2, "sequence_analyst": "长" * 65}], 422),
            ([first, {"id": 2, "source_status": "无效"}], 422),
            ([first, {"id": 3, "project_abbr": "C"}], 404),
            ([first, first], 422),
            ([], 422),
        ):
            with self.subTest(items=items):
                result = self.client.post("/batch_save", json={"items": items})
                self.assertEqual(result.status_code, expected_status, result.text)
                self.assertFalse(self.db.dirty)
                self.db.rollback()
                self.assertIsNone(self.db.get(MolecularDetectionOrder, 1).project_abbr)
                self.assertIsNone(self.db.get(MolecularDetectionOrder, 2).project_abbr)

    def test_batch_rejects_unauthorized_fields_on_any_row(self):
        progress = {"id": 1, "source_status": "检测中"}
        for permission, first, second in (
            (routes.PAGE_PERMISSION, progress, {"project_abbr": "B"}),
            (routes.STATUS_PERMISSION, progress, {"source_status": "检测中", "project_abbr": "B"}),
            (routes.EDIT_PERMISSION, progress, {"remark": "越权"}),
            (routes.EDIT_PERMISSION, progress, {"test_sent_on": None}),
            (routes.MANAGE_PERMISSION, {"id": 1, "remark": "备注"}, {"project_abbr": "B"}),
        ):
            with self.subTest(permission=permission, second=second):
                self.context = _user({permission})
                result = self.client.post("/batch_save", json={"items": [first, {"id": 2, **second}]})
                self.assertEqual(result.status_code, 403, result.text)
                self.assertFalse(self.db.dirty)
                self.db.rollback()
                row = self.db.get(MolecularDetectionOrder, 1)
                self.assertEqual(row.source_status, detection.PROGRESS_AWAIT)
                self.assertIsNone(row.remark)

    def test_status_and_manager_saves_keep_their_scope_with_expected(self):
        self.context = _user({routes.STATUS_PERMISSION})
        progress = self.client.post("/batch_save", json={"items": [
            {"id": 1, "source_status": "检测中", "_expected": {"source_status": detection.PROGRESS_AWAIT}},
        ]})
        self.assertEqual(progress.status_code, 200, progress.text)
        self.assertEqual(progress.json()["data"]["items"][0]["source_status"], "检测中")
        self.context = _user({routes.MANAGE_PERMISSION})
        note = self.client.post("/save", json={"id": 1, "remark": "原备注", "_expected": {"remark": None}})
        self.assertEqual(note.status_code, 200, note.text)
        with patch.object(routes, "forget_now") as forget:
            items = [
                {"id": 1, "test_sent_on": "2026-12-01", "_expected": {"test_sent_on": None}},
                {"id": 2, "remark": "新备注", "_expected": {"remark": "已过期"}},
            ]
            self.assertEqual(self.client.post("/batch_save", json={"items": items}).status_code, 409)
            forget.assert_not_called()
            self.assertIsNone(self.db.get(MolecularDetectionOrder, 1).test_sent_on)
            items[1]["_expected"]["remark"] = None
            saved = self.client.post("/batch_save", json={"items": items})
            self.assertEqual(saved.status_code, 200, saved.text)
            forget.assert_called_once_with(self.db, "detection_synthesis", [1])
        rows = saved.json()["data"]["items"]
        self.assertEqual(rows[0]["test_sent_on"], "2026-12-01")
        self.assertEqual(rows[0]["remark"], "原备注")
        self.assertEqual(rows[1]["remark"], "新备注")


def _gbk_zip_bytes(entries: dict[str, bytes]) -> bytes:
    """构造未置 UTF-8 标志位的 GBK 文件名 zip（模拟 Windows 压缩包）。"""
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for name, data in entries.items():
            info = zipfile.ZipInfo()
            info.filename = name.encode("gb18030").decode("cp437")
            info.flag_bits = 0
            info.compress_type = zipfile.ZIP_DEFLATED
            zf.writestr(info, data)
    return buf.getvalue()


def _stored_rar(name: bytes, payload: bytes) -> bytes:
    """最小的未压缩 RAR4 测试包，无外部工具依赖。"""
    import struct
    import zlib

    def header(kind, flags, content):
        raw = struct.pack("<BHH", kind, flags, len(content) + 7) + content
        return struct.pack("<H", zlib.crc32(raw) & 65535) + raw

    info = struct.pack("<IIBIIBBHI", len(payload), len(payload), 3, zlib.crc32(payload),
                       0, 20, 0x30, len(name), 0o100644)
    return (b"Rar!\x1a\x07\x00" + header(0x73, 0, bytes(6))
            + header(0x74, 0x8000, info + name) + payload + header(0x7b, 0x4000, b""))


class DetectionSharedMirrorTests(DbTestCase):
    tables = (
        MolecularDetectionOrder,
        MolecularDetectionFile,
        MolecularDetectionFacsFile,
        MolecularDetectionElisa,
        MolecularDetectionTarget,
        MolecularDetectionControl,
        MolecularTransfectionOrder,
        SysFeatureFlag,
    )

    def test_shared_expansion_limits_and_collision(self):
        from modules.molecular_cell.detection_synthesis import shared_archives as archives

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            package = root / "test.zip"
            (root / "test").mkdir()
            original = root / "test/keep"
            original.write_bytes(b"keep")

            def publish(data):
                package.write_bytes(data)
                return archives.expand_tracked(root, {"new": package.name}, {}, lambda path: None)

            inner = _zip_bytes({"keep": b"demo"})
            nested = _zip_bytes({"inner.zip": inner})
            with self.assertRaises(ValueError):
                publish(_zip_bytes({"../escape": b"x"}))
            with patch.object(archives, "MAX_DEPTH", 1), self.assertRaises(ValueError):
                publish(nested)
            with patch.object(archives, "MAX_BYTES", len(inner) + 3), self.assertRaises(ValueError):
                publish(nested)
            self.assertFalse((root / "test_2").exists())
            self.assertIn("test_2/keep", publish(inner).values())
            self.assertEqual(original.read_bytes(), b"keep")

    def test_supplement_sequence_package_and_current_download(self):
        import io
        import zipfile
        from modules.molecular_cell.detection_synthesis import shared_mirror

        order = MolecularDetectionOrder(detection_order_id="DET-261230-TEST02",
                                        source_status=detection.PROGRESS_AWAIT, status=detection.STATUS_OPEN)
        self.db.add(order)
        self.db.commit()
        with tempfile.TemporaryDirectory() as repo, tempfile.TemporaryDirectory() as shared, (
            patch.object(get_settings(), "repository_root", Path(repo))
        ), patch.object(get_settings(), "detection_shared_dir", shared):
            saved = detection.add_archive(self.db, order.id, "root.zip", _zip_bytes({"root/a/b/x.seq": b"old"}))
            zid = next(f["id"] for f in saved["files"] if f["file_kind"] == "zip")
            old = next(f["id"] for f in saved["files"] if f["file_kind"] != "zip")

            def add(path):
                return detection.supplement_archive(self.db, order.id, zid, io.BytesIO(_zip_bytes({path: b"new"})))

            with patch.object(detection, "_store_stream", side_effect=OSError("disk full")), self.assertRaises(OSError):
                add("root/a/b/y.seq")
            self.assertTrue(detection.file_download(self.db, zid)[0].is_file())
            add("root/a/b/y.seq")
            with self.assertRaises(ValueError):
                add("root/a/b/X.seq")
            with self.assertRaises(ValueError):
                add("root/a")
            self.assertEqual(detection.file_download(self.db, old)[0].read_bytes(), b"old")
            directory = shared_mirror.sync_order_to_shared(self.db, order.id)
            self.assertEqual((directory / "root/a/b/y.seq").read_bytes(), b"new")
            detection.delete_file(self.db, old)
            self.assertFalse((directory / "root/a/b/x.seq").exists())
            with zipfile.ZipFile(detection.file_download(self.db, zid)[0]) as current:
                self.assertEqual(current.namelist(), ["root/a/b/y.seq"])
            add("root/a/b/x.seq")
            self.assertEqual((directory / "root/a/b/x.seq").read_bytes(), b"new")

    def test_nested_shared_archives(self):
        from modules.molecular_cell.detection_synthesis import shared_mirror

        order = MolecularDetectionOrder(detection_order_id="DET-261230-TEST01",
                                        source_status=detection.PROGRESS_AWAIT, status=detection.STATUS_OPEN)
        self.db.add(order)
        self.db.commit()
        inner = _zip_bytes({"子目录/report.txt": b"demo"})
        with tempfile.TemporaryDirectory() as repo, tempfile.TemporaryDirectory() as shared, (
            patch.object(get_settings(), "repository_root", Path(repo))
        ), patch.object(get_settings(), "detection_shared_dir", shared):
            for filename, data, rel in [
                ("beacon.rar", _stored_rar(b"sub/nested.zip", inner), "beacon/sub/nested"),
                ("batch.zip", _zip_bytes({"sub/nested.zip": inner}), "batch/sub/nested"),
            ]:
                with self.subTest(filename=filename):
                    saved = detection.add_archive(self.db, order.id, filename, data)
                    directory = shared_mirror.sync_order_to_shared(self.db, order.id)
                    leaf = directory / rel / "子目录/report.txt"
                    self.assertTrue(leaf.is_file(), [f.relative_to(directory) for f in directory.rglob("*")])
                    self.assertEqual(leaf.read_bytes(), b"demo")
                    self.assertEqual((directory / (rel + ".zip")).read_bytes(), inner)
                    self.assertEqual(len(list(directory.rglob("report.txt"))), 1)
                    record = next(f for f in saved["files"] if f["original_name"] == filename)
                    self.assertEqual(detection.file_download(self.db, record["id"])[0].read_bytes(), data)
                    detection.delete_file(self.db, record["id"])
                    self.assertFalse(leaf.exists())

    def test_gbk_zip_decodes_names_mirrors_nested_plaintext_and_renames_on_save(self):
        from modules.molecular_cell.detection_synthesis import shared_mirror

        order = MolecularDetectionOrder(
            detection_order_id="DET-261210-YUVXO8",
            project_code="26D053701",
            target_name="IL17RB",
            mouse_strain="RNVM",
            plate_nos=["IL17RB-BC-22", "IL17RB-BC-23"],
            source_status=detection.PROGRESS_AWAIT,
            status=detection.STATUS_OPEN,
        )
        self.db.add(order)
        self.db.commit()

        zip_data = _gbk_zip_bytes({
            "测序报告-CN01.xlsx": b"DRM:PK_PLAIN_XLSX",
            "完成/1110I-BC-22H-A10.ab1": b"DRM:ABIF_PLAIN",
            "完成/1110I-BC-22H-A10.fastq": b"@READ1\nATCG\n+\nIIII\n",
        })
        wrapped_zip = _gbk_zip_bytes({
            "单板结果/子目录/样本1.seq": b"DRM:>SEQ1\nATCG\n",
        })

        def _fake_decrypt(_db, file_path: Path, decrypt_user_id=None):
            raw = Path(file_path).read_bytes()
            if raw.startswith(b"DRM:"):
                Path(file_path).write_bytes(raw[4:])
                return True
            return False

        with tempfile.TemporaryDirectory() as repo_dir, tempfile.TemporaryDirectory() as share_dir:
            with (
                patch.object(get_settings(), "repository_root", Path(repo_dir)),
                patch.object(get_settings(), "detection_shared_dir", share_dir),
                patch.object(shared_mirror, "decrypt_upload_file_if_available", side_effect=_fake_decrypt),
            ):
                # 仅有产物文件时不在共享盘建空目录
                detection.add_archive(
                    self.db, order.id, "IFNA-H-对照板.xlsx", b"PROD", placement="product",
                )
                self.assertEqual(list(Path(share_dir).iterdir()), [])

                # 上传 GBK 压缩包：系统库保留原密文，共享盘还原目录层级与中文名并写出解密明文
                saved = detection.add_archive(
                    self.db, order.id, "20261110-IL17RB（人结合测序）.zip", zip_data, uploaded_by="张三",
                )
                names = {item["original_name"] for item in saved["files"] if not item["product_upload"]}
                self.assertIn("测序报告-CN01.xlsx", names)
                self.assertIn("1110I-BC-22H-A10.ab1", names)

                initial_dir = Path(share_dir) / "26D053701_IL17RB_DET-261210-YUVXO8"
                self.assertTrue(initial_dir.is_dir())
                pkg_dir = initial_dir / "20261110-IL17RB（人结合测序）"
                self.assertEqual((pkg_dir / "测序报告-CN01.xlsx").read_bytes(), b"PK_PLAIN_XLSX")
                self.assertEqual((pkg_dir / "完成" / "1110I-BC-22H-A10.ab1").read_bytes(), b"ABIF_PLAIN")
                self.assertEqual(
                    (pkg_dir / "完成" / "1110I-BC-22H-A10.fastq").read_bytes(),
                    b"@READ1\nATCG\n+\nIIII\n",
                )
                # 验证系统原存储未被动改为明文
                ab1_rec = next(item for item in saved["files"] if item["original_name"] == "1110I-BC-22H-A10.ab1")
                sys_path, _ = detection.file_download(self.db, ab1_rec["id"])
                self.assertEqual(Path(sys_path).read_bytes(), b"DRM:ABIF_PLAIN")

                # 包内已有同名外层目录时自动去重，不套双层
                detection.add_archive(self.db, order.id, "单板结果.zip", wrapped_zip, uploaded_by="张三")
                self.assertEqual(
                    (initial_dir / "单板结果" / "子目录" / "样本1.seq").read_bytes(),
                    b">SEQ1\nATCG\n",
                )

                # 补填手填字段后，共享盘工单目录自动重命名并刷新 order_info.json
                detection.save(self.db, {
                    "id": order.id,
                    "species": "人",
                    "synthesis_subtype": "h1$0",
                    "project_abbr": "IL17RB_RNVM_(22-23)",
                })
                renamed_dir = Path(share_dir) / "26D053701_IL17RB_RNVM_(22-23)_人_h1$0_DET-261210-YUVXO8"
                self.assertFalse(initial_dir.exists())
                self.assertTrue(renamed_dir.is_dir())
                info = json.loads((renamed_dir / "order_info.json").read_text(encoding="utf-8"))
                self.assertEqual(info["species"], "人")
                self.assertEqual(info["synthesis_subtype"], "h1$0")
                self.assertEqual(info["project_abbr"], "IL17RB_RNVM_(22-23)")
                self.assertEqual(info["plate_nos"], ["IL17RB-BC-22", "IL17RB-BC-23"])

                # 删除单个包内文件只删对应文件并收起空目录
                current = detection.serialize_rows(self.db, [self.db.get(MolecularDetectionOrder, order.id)])[0]
                seq_one = next(item for item in current["files"] if item["original_name"] == "样本1.seq")
                detection.delete_file(self.db, seq_one["id"])
                self.assertFalse((renamed_dir / "单板结果").exists())
                self.assertTrue((renamed_dir / "20261110-IL17RB（人结合测序）" / "测序报告-CN01.xlsx").is_file())

                # 删除整张检测单后，共享盘工单目录一并清理
                detection.delete_order(self.db, order.id)
                self.assertFalse(renamed_dir.exists())

    def test_sync_all_backfills_historical_mojibake_phage_zip_and_result_xlsx(self):
        from modules.molecular_cell.detection_synthesis import shared_mirror

        order = MolecularDetectionOrder(
            detection_order_id="DET-261210-VKAAH8",
            project_code="26D022401",
            target_name="IL1B",
            species="人",
            synthesis_subtype="h1$0",
            project_abbr="IL1B_RNVM_(18)",
            plate_nos=["IL1B-BC-18"],
            source_phage_id=99,
            source_status=detection.PROGRESS_AWAIT,
            status=detection.STATUS_OPEN,
        )
        self.db.add(order)
        self.db.commit()

        mojibake_loose = "需提取新旧合成.xlsx".encode("gb18030").decode("cp437")
        phage_zip = _gbk_zip_bytes({
            "20261112-IL1B/成功/孔A1.ab1": b"ABIF_RAW",
        })

        with tempfile.TemporaryDirectory() as repo_dir, tempfile.TemporaryDirectory() as share_dir:
            uploads = Path(repo_dir) / "uploads" / "detection_synthesis" / order.detection_order_id
            (uploads / "product").mkdir(parents=True, exist_ok=True)
            (uploads / "loose.xlsx").write_bytes(b"LOOSE_XLSX")
            (uploads / "phage.zip").write_bytes(phage_zip)
            (uploads / "product" / "res.xlsx").write_bytes(b"RESULT_XLSX")

            self.db.add_all([
                MolecularDetectionFile(
                    order_id=order.id,
                    file_kind="table",
                    original_name=mojibake_loose,
                    storage_path=f"/detection_synthesis/{order.detection_order_id}/loose.xlsx",
                    byte_size=10,
                ),
                MolecularDetectionFile(
                    order_id=order.id,
                    file_kind=detection.ARCHIVE_KIND,
                    original_name="20261112-IL1B.zip",
                    storage_path=f"/detection_synthesis/{order.detection_order_id}/phage.zip",
                    byte_size=len(phage_zip),
                ),
                MolecularDetectionFile(
                    order_id=order.id,
                    file_kind=detection.RESULT_XLSX_KIND,
                    original_name="【20261218】IL1B_(18)_PCR检测.xlsx",
                    storage_path=f"/detection_synthesis/{order.detection_order_id}/product/res.xlsx",
                    byte_size=11,
                ),
            ])
            self.db.commit()

            with (
                patch.object(get_settings(), "repository_root", Path(repo_dir)),
                patch.object(get_settings(), "detection_shared_dir", share_dir),
                patch.object(shared_mirror, "decrypt_upload_file_if_available", return_value=False),
            ):
                # 预置一个已删除旧单遗留的孤立目录，验证全量同步会清理
                orphan = Path(share_dir) / "OLD_DET-260101-AAAAAA"
                orphan.mkdir(parents=True)
                summary = shared_mirror.sync_all_orders_to_shared(self.db)
                self.assertEqual(summary, {"orders_checked": 1, "orders_synced": 1})
                self.assertFalse(orphan.exists())

                target_dir = Path(share_dir) / "26D022401_IL1B_RNVM_(18)_人_h1$0_DET-261210-VKAAH8"
                self.assertEqual((target_dir / "需提取新旧合成.xlsx").read_bytes(), b"LOOSE_XLSX")
                self.assertEqual((target_dir / "20261112-IL1B" / "成功" / "孔A1.ab1").read_bytes(), b"ABIF_RAW")
                self.assertEqual((target_dir / "【20261218】IL1B_(18)_PCR检测.xlsx").read_bytes(), b"RESULT_XLSX")


def _user(permissions, *, name="测试员", job_no=None) -> UserContext:
    return UserContext(
        id=2,
        username="tester",
        display_name=name,
        roles=[],
        permissions=list(permissions),
        is_superuser=False,
        job_no=job_no,
    )


def _requirement(path: str) -> PermissionRequirement:
    for route in routes.router.routes:
        if route.path == path:
            for dependency in route.dependencies:
                if isinstance(dependency.dependency, PermissionRequirement):
                    return dependency.dependency
    raise AssertionError(path)


if __name__ == "__main__":
    unittest.main()
