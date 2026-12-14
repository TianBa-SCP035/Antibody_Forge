"""引物板：8×12 孔必须引用引物库；四种文库按孔只写引物名和字典 ID。"""

from core.errors import ForbiddenError, NotFoundError
from modules.molecular_cell.permissions import closed_library_access
from models.molecular_cell import (
    MolecularLibraryOrder,
    MolecularPrimerIndexCatalog,
    MolecularPrimerPlate,
    MolecularPrimerPlateWell,
)
from modules.molecular_cell.library_orders import service as orders
from modules.molecular_cell.primer_catalog import plates
from modules.molecular_cell.primer_catalog import service as catalog
from support import DbTestCase


class PrimerPlateTests(DbTestCase):
    tables = (
        MolecularPrimerIndexCatalog,
        MolecularPrimerPlate,
        MolecularPrimerPlateWell,
        MolecularLibraryOrder,
    )

    def _primer(self, name="UDP-1-F", sequence="AAAA"):
        return catalog.save(self.db, {
            "name": name,
            "family": "UDP",
            "direction": "F",
            "short_sequence": sequence,
        })

    def test_plate_is_fixed_96_and_only_catalog_names(self):
        self.assertEqual(len(plates.PLATE_ROWS), 8)
        self.assertEqual(plates.PLATE_COLS, tuple(range(1, 13)))
        primer = self._primer()
        plate = plates.save_plate(self.db, {"name": " 板1 "})
        self.assertEqual(plate["name"], "板1")
        with self.assertRaisesRegex(ValueError, "板名已存在"):
            plates.save_plate(self.db, {"name": "板1"})
        with self.assertRaisesRegex(ValueError, "A 到 H"):
            plates.set_wells(self.db, plate["id"], [{"row": "I", "col": 1, "primer_name": primer["name"]}])
        with self.assertRaisesRegex(ValueError, "1 到 12"):
            plates.set_wells(self.db, plate["id"], [{"row": "A", "col": 13, "primer_name": primer["name"]}])
        with self.assertRaisesRegex(ValueError, "引物库里没有"):
            plates.set_wells(self.db, plate["id"], [{"row": "A", "col": 1, "primer_name": "没有这根"}])

        detail = plates.set_wells(self.db, plate["id"], [
            {"row": "a", "col": 1, "primer_name": primer["name"]},
            {"row": "B", "col": 12, "primer_name": primer["name"]},
        ])
        self.assertEqual(len(detail["wells"]), 96)
        filled = [well for well in detail["wells"] if well["primer_name"]]
        self.assertEqual([(well["row"], well["col"]) for well in filled], [("A", 1), ("B", 12)])
        self.assertEqual(filled[0]["primer_id"], primer["id"])
        self.assertEqual(self.db.query(MolecularPrimerPlateWell).count(), 2)

        cleared = plates.set_wells(self.db, plate["id"], [{"row": "A", "col": 1, "primer_name": ""}])
        names = [well["primer_name"] for well in cleared["wells"] if well["primer_name"]]
        self.assertEqual(names, [primer["name"]])
        renamed = plates.save_plate(self.db, {"id": plate["id"], "name": "板2"})
        self.assertEqual(renamed["name"], "板2")
        self.assertEqual(plates.list_plates(self.db)["items"][0]["filled"], 1)
        plates.delete_plate(self.db, plate["id"])
        self.assertEqual(plates.list_plates(self.db)["items"], [])
        self.assertEqual(self.db.query(MolecularPrimerPlateWell).count(), 0)

    def test_primer_on_plate_cannot_be_deleted(self):
        used = self._primer("ON-PLATE")
        free = self._primer("FREE-F", "CCCC")
        plate = plates.save_plate(self.db, {"name": "板1"})
        plates.set_wells(self.db, plate["id"], [{"row": "C", "col": 3, "primer_name": used["name"]}])
        with self.assertRaisesRegex(ValueError, plates.PRIMER_ON_PLATE):
            catalog.delete_primer(self.db, used["id"])
        result = catalog.batch_delete(self.db, [used["id"], free["id"]])
        self.assertEqual(result["deleted"], 1)
        self.assertEqual(result["skipped"], ["ON-PLATE"])
        self.assertIsNotNone(self.db.get(MolecularPrimerIndexCatalog, used["id"]))


class PrimerPlateApplyTests(DbTestCase):
    tables = PrimerPlateTests.tables

    def _primer(self, name="UDP-9-F", sequence="TTTT"):
        return catalog.save(self.db, {
            "name": name,
            "family": "UDP",
            "direction": "F",
            "short_sequence": sequence,
        })

    def _order(self, **kwargs):
        row = MolecularLibraryOrder(
            library_order_id=kwargs.pop("library_order_id", "LIB-1"),
            build_type=kwargs.pop("build_type", "pooled_bcr"),
            status=kwargs.pop("status", "待处理"),
            priority="正常",
            **kwargs,
        )
        self.db.add(row)
        self.db.commit()
        self.db.refresh(row)
        return row

    def test_hkl_writes_name_and_id_only(self):
        primer = self._primer()
        row = self._order(
            h_primer_concentration="10",
            library_location="3-4-4-G6",
            finished_at=None,
            status="已完成",
        )
        result = orders.apply_primer_plate_names(self.db, [{
            "id": row.id,
            "field": "h_forward_primer_name",
            "primer_name": f" {primer['name']} ",
        }])
        self.db.refresh(row)
        self.assertEqual(result["items"][0]["catalog_id"], primer["id"])
        self.assertEqual(row.h_forward_primer_name, primer["name"])
        self.assertEqual(row.h_forward_primer_id, primer["id"])
        self.assertEqual(row.h_primer_concentration, "10")
        self.assertEqual(row.library_location, "3-4-4-G6")
        self.assertIsNone(row.finished_at)
        self.assertEqual(row.status, "已完成")
        self.assertIsNone(row.k_forward_primer_name)

    def test_barcode_does_not_touch_sequence_or_index_mode(self):
        primer = self._primer(sequence="GGGG")
        row = self._order(
            library_order_id="LIB-BC",
            build_type="pooled_barcode",
            index_mode="none",
            i5_sequence="ACGTACGT",
            i7_sequence="TTTTTTTT",
            i7_name="OLD-I7",
            library_location="1-1-1-A1",
            finished_at=None,
            started_at=None,
        )
        orders.apply_primer_plate_names(self.db, [{
            "id": row.id,
            "field": "i5_name",
            "primer_name": primer["name"],
        }])
        self.db.refresh(row)
        self.assertEqual(row.i5_name, primer["name"])
        self.assertEqual(row.i5_catalog_id, primer["id"])
        self.assertEqual(row.i5_sequence, "ACGTACGT")
        self.assertEqual(row.i7_name, "OLD-I7")
        self.assertEqual(row.i7_sequence, "TTTTTTTT")
        self.assertEqual(row.index_mode, "none")
        self.assertEqual(row.library_location, "1-1-1-A1")
        self.assertIsNone(row.finished_at)
        self.assertIsNone(row.started_at)

        for build_type in ("peripheral_blood_bcr", "phage_ngs"):
            other = self._order(
                library_order_id=f"LIB-{build_type}",
                build_type=build_type,
                i7_sequence="KEEP",
            )
            orders.apply_primer_plate_names(self.db, [{
                "id": other.id,
                "field": "i7_name",
                "primer_name": primer["name"],
            }])
            self.db.refresh(other)
            self.assertEqual(other.i7_name, primer["name"])
            self.assertEqual(other.i7_catalog_id, primer["id"])
            self.assertEqual(other.i7_sequence, "KEEP")

    def test_rejects_other_types_unknown_names_and_sample_scope(self):
        primer = self._primer("UDP-SCOPE")
        plate = self._order(library_order_id="LIB-PLATE", build_type="plate_single_cell")
        with self.assertRaisesRegex(ValueError, "没有这一格引物"):
            orders.apply_primer_plate_names(self.db, [{
                "id": plate.id,
                "field": "h_forward_primer_name",
                "primer_name": primer["name"],
            }])
        self.db.rollback()
        pooled = self._order(library_order_id="LIB-POOLED")
        with self.assertRaisesRegex(ValueError, "没有这一格引物"):
            orders.apply_primer_plate_names(self.db, [{
                "id": pooled.id,
                "field": "i5_name",
                "primer_name": primer["name"],
            }])
        self.db.rollback()
        with self.assertRaisesRegex(ValueError, "引物库里没有"):
            orders.apply_primer_plate_names(self.db, [{
                "id": pooled.id,
                "field": "h_forward_primer_name",
                "primer_name": "不存在",
            }])
        self.db.rollback()
        with self.assertRaisesRegex(ForbiddenError, "只能编辑"):
            orders.apply_primer_plate_names(
                self.db,
                [{"id": pooled.id, "field": "h_forward_primer_name", "primer_name": primer["name"]}],
                edit_scope=frozenset({"phage_display"}),
            )
        phage = self._order(library_order_id="LIB-PHAGE", build_type="phage_ngs")
        with self.assertRaisesRegex(ForbiddenError, "样品权限不能改"):
            orders.apply_primer_plate_names(
                self.db,
                [{"id": phage.id, "field": "i5_name", "primer_name": primer["name"]}],
                sample_only=True,
            )

    def test_closed_jobs_keep_pooled_types(self):
        primer = self._primer("UDP-CLOSED")
        pooled = self._order(library_order_id="LIB-CLOSED")
        item = {
            "id": pooled.id,
            "field": "h_forward_primer_name",
            "primer_name": primer["name"],
        }
        with self.assertRaises(NotFoundError):
            orders.apply_primer_plate_names(
                self.db, [item], closed=closed_library_access([], False, "BJ1127"),
            )
        self.db.rollback()
        for job_no in ("BJ1113", "BJ1275"):
            with self.assertRaisesRegex(ForbiddenError, "只能编辑"):
                orders.apply_primer_plate_names(
                    self.db, [item], closed=closed_library_access([], False, job_no),
                )
            self.db.rollback()
        self.db.refresh(pooled)
        self.assertIsNone(pooled.h_forward_primer_name)

        saved = orders.apply_primer_plate_names(
            self.db, [item], closed=closed_library_access([], False, "BJ1404"),
        )
        self.db.refresh(pooled)
        self.assertEqual(saved["items"][0]["catalog_id"], primer["id"])
        self.assertEqual(pooled.h_forward_primer_name, primer["name"])

        barcode = self._order(library_order_id="LIB-CLOSED-BC", build_type="pooled_barcode")
        orders.apply_primer_plate_names(
            self.db,
            [{"id": barcode.id, "field": "i5_name", "primer_name": primer["name"]}],
            closed=closed_library_access([], False, "BJ1405"),
        )
        self.db.refresh(barcode)
        self.assertEqual(barcode.i5_name, primer["name"])
        self.assertEqual(barcode.i5_catalog_id, primer["id"])
