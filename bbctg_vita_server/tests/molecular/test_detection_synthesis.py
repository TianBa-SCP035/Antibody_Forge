"""检测与合成：收完才建单，直接结题，合成质粒交到合成与验证。"""

import io
import tempfile
import unittest
import zipfile
from datetime import date
from pathlib import Path
from unittest.mock import patch

from sqlalchemy import func, select

from core.config import get_settings
from models.discovery import DiscoverySynthesisOrder
from models.supernatant import SynthesisSupernatantWell
from models.molecular_cell import (
    MolecularDetectionFile,
    MolecularDetectionOrder,
    MolecularLibraryOrder,
    MolecularTransfectionItem,
    MolecularTransfectionOrder,
    MolecularTransfectionProtein,
)
from modules.discovery.synthesis_progress.constants import STATUS_SYNTHESIZING
from modules.molecular_cell.detection_synthesis import service as detection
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
        DiscoverySynthesisOrder,
        SynthesisSupernatantWell,
        MolecularLibraryOrder,
        MolecularTransfectionOrder,
        MolecularTransfectionProtein,
        MolecularTransfectionItem,
        MolecularDetectionOrder,
        MolecularDetectionFile,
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
        return service.save(self.db, payload, created_by="张三")

    def test_finished_pcr_creates_once_and_keeps_manual_fields(self):
        order = self._pcr()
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
        self.assertEqual(self.db.get(MolecularTransfectionOrder, order["id"]).status, service.STATUS_AWAIT_TEST)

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
        self.assertEqual(self._one().source_discovery_id, "DSC-261107-VHMD")

    def test_direct_conclude_does_not_create_downstream(self):
        self._pcr()
        row = self._one()
        before_tx = int(self.db.scalar(select(func.count()).select_from(MolecularTransfectionOrder)) or 0)
        before_syn = int(self.db.scalar(select(func.count()).select_from(DiscoverySynthesisOrder)) or 0)
        saved = detection.conclude(self.db, row.id)
        self.assertEqual(saved["status"], detection.STATUS_CONCLUDED)
        self.assertEqual(saved["conclusion"], detection.CONCLUSION_DIRECT)
        self.assertIsNone(saved["synthesis_order_id"])
        self.assertEqual(int(self.db.scalar(select(func.count()).select_from(MolecularTransfectionOrder)) or 0), before_tx)
        self.assertEqual(int(self.db.scalar(select(func.count()).select_from(DiscoverySynthesisOrder)) or 0), before_syn)
        with self.assertRaisesRegex(ValueError, "已经结题"):
            detection.handoff_plasmid(self.db, row.id)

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
        result = detection.handoff_plasmid(self.db, row.id, created_by="王五")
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
        self.assertEqual(synthesis.synthesis_code, "CODE-1")
        self.assertEqual(synthesis.batch_label, "批次A")
        self.assertEqual(synthesis.priority, "加急")
        self.assertEqual(synthesis.supply_mode, "合成到货")
        self.assertEqual(synthesis.synthetic_count, 3)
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
        self.assertEqual(concluded.status, detection.STATUS_CONCLUDED)
        self.assertEqual(concluded.conclusion, detection.CONCLUSION_PLASMID)
        self.assertEqual(concluded.synthesis_order_id, synthesis.synthesis_order_id)
        with self.assertRaisesRegex(ValueError, "已经结题"):
            detection.handoff_plasmid(self.db, row.id)
        self.assertEqual(int(self.db.scalar(select(func.count()).select_from(DiscoverySynthesisOrder)) or 0), 1)
        with self.assertRaisesRegex(ValueError, "已经结题"):
            detection.conclude(self.db, row.id)

    def test_synthetic_count_falls_back_to_one_and_blank_supply_is_internal(self):
        order = self._pcr(pcr_rows=[], synthetic_count=None, supply_mode="内部转染")
        source = self.db.get(MolecularTransfectionOrder, order["id"])
        source.supply_mode = ""
        source.synthetic_count = None
        self.db.commit()
        detection.handoff_plasmid(self.db, self._one().id)
        synthesis = self.db.scalar(select(DiscoverySynthesisOrder))
        self.assertEqual(synthesis.synthetic_count, 1)
        self.assertEqual(synthesis.supply_mode, "内部转染")
        self.assertIsNone(synthesis.synthetic_date)
        self.assertIsNone(synthesis.arrival_date)

    def test_given_synthetic_count_is_kept_without_proteins(self):
        self._pcr(synthetic_count=4)
        detection.handoff_plasmid(self.db, self._one().id)
        synthesis = self.db.scalar(select(DiscoverySynthesisOrder))
        self.assertEqual(synthesis.synthetic_count, 4)

    def test_upload_zip_lists_members_and_each_can_be_downloaded(self):
        self._pcr()
        row = self._one()
        content = _zip_bytes({
            "dir/read.ab1": b"ABI",
            "read.fastq": b"FAST",
            "sheet.xlsx": b"XLSX",
            "asm.clc": b"CLC",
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
                self.assertNotIn("._read.ab1", files)
                self.assertNotIn(".DS_Store", files)
                for name, expected in {
                    "read.ab1": b"ABI",
                    "read.fastq": b"FAST",
                    "sheet.xlsx": b"XLSX",
                    "asm.clc": b"CLC",
                }.items():
                    path, download_name = detection.file_download(self.db, files[name]["id"])
                    self.assertEqual(download_name, name)
                    self.assertEqual(Path(path).read_bytes(), expected)
                zip_path, zip_name = detection.file_download(self.db, files["reads.zip"]["id"])
                self.assertEqual(zip_name, "reads.zip")
                self.assertEqual(Path(zip_path).read_bytes(), content)
                with self.assertRaisesRegex(ValueError, "不是 ABI"):
                    detection.add_archive(self.db, row.id, "bad.zip", _zip_bytes({"notes.txt": b"NO"}))
                self.db.expire_all()
                still = detection.serialize_rows(self.db, [self.db.get(MolecularDetectionOrder, row.id)])[0]
                self.assertEqual({item["original_name"] for item in still["files"]}, set(files))
                replaced = detection.add_archive(
                    self.db, row.id, "next.zip", _zip_bytes({"only.csv": b"CSV"}), uploaded_by="张三",
                )
                self.assertEqual(
                    {item["original_name"] for item in replaced["files"]},
                    {"next.zip", "only.csv"},
                )
                member = next(item for item in replaced["files"] if item["file_kind"] == "table")
                kept = detection.delete_file(self.db, member["id"])
                self.assertEqual({item["original_name"] for item in kept["files"]}, {"next.zip"})
                archive = next(item for item in kept["files"] if item["file_kind"] == detection.ARCHIVE_KIND)
                cleared = detection.delete_file(self.db, archive["id"])
                self.assertEqual(cleared["files"], [])
                with self.assertRaisesRegex(ValueError, "zip"):
                    detection.add_archive(self.db, row.id, "read.ab1", b"ABI")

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
        saved = detection.save(self.db, {"id": made.id, "source_status": "已送测"})
        self.assertEqual(saved["source_status"], "已送测")
        saved = detection.save(self.db, {"id": made.id, "source_status": "可合成"})
        self.assertEqual(saved["source_status"], "可合成")
        self.assertEqual(saved["status"], detection.STATUS_OPEN)
        self.db.refresh(source)
        self.assertEqual(source.status, service.STATUS_SENT)
        self.assertEqual(source.updated_at, before_updated)
        with self.assertRaisesRegex(ValueError, "进度只允许"):
            detection.save(self.db, {"id": made.id, "source_status": "已完成"})
        with self.assertRaisesRegex(ValueError, "进度只允许"):
            detection.save(self.db, {"id": made.id, "source_status": ""})
        self.db.refresh(made)
        self.assertEqual(made.source_status, "可合成")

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


if __name__ == "__main__":
    unittest.main()
