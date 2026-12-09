"""LNP 下单、mRNA 库位置和预警、每周需求。"""

import io
import tempfile
import unittest
from datetime import date
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from openpyxl import Workbook, load_workbook

from sqlalchemy import event, select, update

from fastapi.testclient import TestClient

from db.session import get_db
from main import create_app
from models.discovery import DiscoveryWorkbench
from models.immunology import SerumImmAntigen, SerumImmMouse, SerumImmProject, SerumImmStep
from models.molecular_cell import (
    MolecularLnpOrder,
    MolecularLnpWeekly,
    MolecularMrnaCheckout,
    MolecularMrnaQcImage,
    MolecularMrnaStock,
)
from models.system import SysFeatureFlag
from modules.auth.dependencies import get_current_user
from modules.auth.permissions import UserContext, get_user_context
from modules.molecular_cell.lnp import amount, caption, drafts, library_service, location, order_service, weekly_service
from modules.molecular_cell.lnp.location import allocate_locations
from modules.registry import FEATURE_INDEX
from support import DbTestCase

SCHEME_TABLES = (
    SerumImmProject,
    SerumImmMouse,
    SerumImmAntigen,
    SerumImmStep,
    DiscoveryWorkbench,
    MolecularLnpOrder,
    MolecularLnpWeekly,
    MolecularMrnaStock,
    MolecularMrnaCheckout,
    MolecularMrnaQcImage,
    SysFeatureFlag,
)


def _user(permissions) -> UserContext:
    return UserContext(
        id=2, username="tester", display_name="测试员", roles=[], permissions=list(permissions), is_superuser=False,
    )


class QuantityTests(unittest.TestCase):
    def test_single_amount_sums_mouse_types_and_skips_protein(self):
        mice = [
            {"group_id": "G1", "mouse_count": "10", "cage_position": "笼A"},
            {"group_id": "G2", "mouse_count": "4", "cage_position": "笼B"},
            {"group_id": "G3", "mouse_count": "8", "cage_position": "笼蛋白"},
        ]
        antigens = [
            {"antigen_id": "A1", "antigen_name": "hMLCmRNA-LNP(SM102+AA)", "antigen_type": "LNP", "species": "人", "stock_conc": "9.9"},
            {"antigen_id": "A2", "antigen_name": "蛋白X", "antigen_type": "蛋白", "species": "鼠", "stock_conc": "1"},
        ]
        steps = [
            {"group_id": "G1", "antigen_id": "A1", "antigen_dose": "2.5ug", "date_actual": "2026-12-08"},
            {"group_id": "G2", "antigen_id": "A1", "antigen_dose": "3", "date_actual": "2026-12-08"},
            {"group_id": "G3", "antigen_id": "A2", "antigen_dose": "9", "date_actual": "2026-12-08"},
            {"group_id": "G1", "antigen_id": "A1", "antigen_dose": "2.5", "date_actual": "2026-12-15"},
            {"group_id": "G2", "antigen_id": "A1", "antigen_dose": "3", "date_actual": "2026-12-15"},
        ]
        summary = amount.summarize_lnp(mice, antigens, steps)
        self.assertEqual(summary["single_amount"], "37")
        self.assertEqual(summary["immune_times"], 2)
        self.assertEqual(summary["cage_position"], "笼A、笼B")
        self.assertNotIn("笼蛋白", summary["cage_position"])
        self.assertEqual(summary["species"], "人")
        self.assertIsNone(summary["gap_note"])
        self.assertEqual(amount.lipid_in_name(antigens[0]["antigen_name"]), "SM102+AA")

    def test_stock_alert_is_below_600(self):
        self.assertTrue(amount.stock_alert("599.9", None))
        self.assertTrue(amount.stock_alert("500", "0"))
        self.assertFalse(amount.stock_alert("600", None))
        self.assertFalse(amount.stock_alert("800", "200"))
        self.assertTrue(amount.stock_alert("800", "201"))
        self.assertFalse(amount.stock_alert(None, "10"))
        self.assertEqual(amount.inbound_from_parts("100", "5", "1"), "500")
        self.assertIsNone(amount.inbound_from_parts("100", None, "1"))

    def test_boost_uses_one_dose_and_leaves_mixed_doses_empty(self):
        mice = [{"group_id": "G1", "mouse_count": "10", "cage_position": "笼A"}]
        antigens = [{"antigen_id": "A1", "antigen_name": "hMLCmRNA-LNP(SM102+AA)", "species": "人"}]
        one = [{"group_id": "G1", "antigen_id": "A1", "antigen_dose": "2.5", "date_actual": "2026-12-08"}]
        amount_text, gap, _species, cage = amount.boost_amount(6, mice, antigens, one)
        self.assertEqual(amount_text, "15")
        self.assertIsNone(gap)
        self.assertEqual(cage, "笼A")
        mixed = one + [{"group_id": "G1", "antigen_id": "A1", "antigen_dose": "5", "date_actual": "2026-12-15"}]
        empty, note, _species, _cage = amount.boost_amount(6, mice, antigens, mixed)
        self.assertIsNone(empty)
        self.assertIn("不止一个", note)

    def test_drafts_do_not_carry_concentration_or_owner(self):
        projects = [{
            "project_code": "P1", "experiment_id": "P101", "target_name": "VISTA", "owner": "李婉绮",
        }]
        mice = [
            {"experiment_id": "P101", "group_id": "G1", "mouse_count": "10", "cage_position": "笼A"},
            {"experiment_id": "P101", "group_id": "G2", "mouse_count": "4", "cage_position": "笼B"},
        ]
        antigens = [{
            "experiment_id": "P101", "antigen_id": "A1", "antigen_name": "hMLCmRNA-LNP(SM102+AA)",
            "antigen_type": "LNP", "species": "人", "stock_conc": "9.9",
        }]
        steps = [
            {"experiment_id": "P101", "group_id": "G1", "antigen_id": "A1", "antigen_dose": "2.5", "date_actual": "2026-12-08"},
            {"experiment_id": "P101", "group_id": "G2", "antigen_id": "A1", "antigen_dose": "3", "date_actual": "2026-12-08"},
        ]
        regular = drafts.regular_drafts(projects, mice, antigens, steps)
        self.assertEqual(len(regular), 1)
        self.assertEqual(regular[0]["single_amount"], "37")
        self.assertNotIn("concentration", regular[0])
        self.assertNotIn("owner_name", regular[0])
        self.assertNotEqual(regular[0].get("single_amount"), "9.9")
        boost = drafts.boost_drafts(
            [{
                "discovery_id": "DSC-1", "project_code": "P1", "experiment_id": "P101",
                "target_name": "VISTA", "mouse_count": 6, "boost_antigen": "冲击LNP",
                "owner": "李婉绮", "immune_owner": "实验员",
            }],
            projects, mice, antigens, steps,
        )
        self.assertIsNone(boost[0]["single_amount"])
        self.assertIn("不止一个", boost[0]["gap_note"])
        self.assertNotIn("concentration", boost[0])
        self.assertNotIn("owner_name", boost[0])
        weekly = drafts.weekly_drafts(projects, mice, antigens, steps, date(2026, 12, 7))
        self.assertEqual(len(weekly), 1)
        self.assertEqual(weekly[0]["single_amount"], "37")
        self.assertEqual(weekly[0]["lipid"], "SM102+AA")
        self.assertNotIn("concentration", weekly[0])
        self.assertNotIn("owner_name", weekly[0])

    def test_antigen_ids_split_inside_one_experiment(self):
        mice = [
            {"experiment_id": "E1", "group_id": "G1", "mouse_count": "10", "cage_position": "笼1"},
            {"experiment_id": "E2", "group_id": "G1", "mouse_count": "100", "cage_position": "笼串"},
        ]
        antigens = [
            {"experiment_id": "E1", "antigen_id": "1", "antigen_name": "hMLC-LNP(SM102)", "antigen_type": "LNP", "species": "人"},
            {"experiment_id": "E1", "antigen_id": "2", "antigen_name": "蛋白", "antigen_type": "蛋白", "species": "鼠"},
            {"experiment_id": "E2", "antigen_id": "1", "antigen_name": "别的蛋白", "antigen_type": "蛋白", "species": "鼠"},
        ]
        steps = [
            {"experiment_id": "E1", "group_id": "G1", "antigen_id": "1，2", "antigen_dose": "2.5", "date_actual": "2026-12-08"},
            {"experiment_id": "E2", "group_id": "G1", "antigen_id": "1", "antigen_dose": "9", "date_actual": "2026-12-08"},
        ]
        summary = amount.summarize_lnp(mice, antigens, steps)
        self.assertEqual(summary["single_amount"], "25")
        self.assertEqual(summary["cage_position"], "笼1")
        both = [
            {"experiment_id": "E1", "antigen_id": "1", "antigen_name": "A-LNP(SM102)", "antigen_type": "LNP"},
            {"experiment_id": "E1", "antigen_id": "2", "antigen_name": "B-LNP(AA)", "antigen_type": "LNP"},
        ]
        weekly = drafts.weekly_drafts(
            [{"project_code": "P", "experiment_id": "E1", "target_name": "T"}],
            [{"experiment_id": "E1", "group_id": "G1", "mouse_count": "4", "cage_position": "笼A"}],
            both,
            [{"experiment_id": "E1", "group_id": "G1", "antigen_id": "1,2", "antigen_dose": "2", "date_actual": "2026-12-08"}],
            date(2026, 12, 7),
        )
        self.assertEqual(sorted(item["antigen_name"] for item in weekly), ["A-LNP(SM102)", "B-LNP(AA)"])
        self.assertEqual({item["single_amount"] for item in weekly}, {"8"})

    def test_same_group_adds_every_strain_and_skips_placeholder(self):
        mice = [
            {"group_id": "G1", "mouse_strain": "RN", "mouse_count": "5", "cage_position": "笼A"},
            {"group_id": "G1", "mouse_strain": "RL", "mouse_count": "5", "cage_position": "笼B"},
            {"group_id": "G1", "mouse_strain": "", "mouse_count": "/", "cage_position": "忽略"},
        ]
        antigens = [{"antigen_id": "A1", "antigen_name": "hMLC-LNP(SM102)", "antigen_type": "LNP"}]
        steps = [{"group_id": "G1", "antigen_id": "A1", "antigen_dose": "2", "date_actual": "2026-12-08"}]
        summary = amount.summarize_lnp(mice, antigens, steps)
        self.assertEqual(summary["single_amount"], "20")
        self.assertEqual(summary["cage_position"], "笼A、笼B")
        broken = mice + [{"group_id": "G1", "mouse_strain": "RNKO", "mouse_count": "不明", "cage_position": "笼C"}]
        gap = amount.summarize_lnp(broken, antigens, steps)
        self.assertIsNone(gap["single_amount"])
        self.assertIn("只数", gap["gap_note"])
        self.assertEqual(gap["cage_position"], "笼A、笼B、笼C")


class LocationTests(unittest.TestCase):
    def test_new_batch_is_consecutive_from_the_first_well(self):
        codes = allocate_locations(set(), 10)
        self.assertEqual(codes[0], "1-1-1-A1")
        self.assertEqual(codes[8], "1-1-1-A9")
        self.assertEqual(codes[9], "1-1-1-B1")
        indexes = [location.code_to_index(code) for code in codes]
        self.assertEqual(indexes, list(range(10)))

    def test_gap_is_used_only_when_it_is_larger_than_the_batch(self):
        exact = {"1-1-1-A1", "1-1-1-A4"}
        self.assertEqual(allocate_locations(exact, 2), ["1-1-1-A5", "1-1-1-A6"])
        larger = {"1-1-1-A1", "1-1-1-A5"}
        self.assertEqual(allocate_locations(larger, 2), ["1-1-1-A2", "1-1-1-A3"])
        scattered = {"1-1-1-A1", "1-1-1-A3", "1-1-1-A5", "1-1-1-A7"}
        self.assertEqual(allocate_locations(scattered, 2), ["1-1-1-A8", "1-1-1-A9"])

    def test_caption_does_not_guess(self):
        stocks = [
            SimpleNamespace(id=1, target_name="VISTA", batch_no="B1"),
            SimpleNamespace(id=2, target_name="VISTA", batch_no="B2"),
            SimpleNamespace(id=3, target_name="PD1", batch_no="B1"),
        ]
        self.assertIsNone(caption.match_stock(stocks, "VISTA", None))
        self.assertEqual(caption.match_stock(stocks, "PD1", None).id, 3)
        self.assertEqual(caption.match_stock(stocks, "VISTA", "B1").id, 1)
        self.assertIsNone(caption.match_stock(stocks, "没有这个靶点", None))
        rows = caption.parse_caption_lines("VISTA B1\nPD1")
        self.assertEqual(rows[0]["batch_no"], "B1")
        self.assertIsNone(rows[1]["batch_no"])


class LnpServiceTests(DbTestCase):
    tables = SCHEME_TABLES

    def _scheme(self):
        self.db.add(SerumImmProject(
            experiment_id="P101", project_code="P1", target_name="VISTA", owner="李婉绮",
        ))
        self.db.add(SerumImmMouse(experiment_id="P101", group_id="G1", mouse_count="10", cage_position="笼A"))
        self.db.add(SerumImmMouse(experiment_id="P101", group_id="G2", mouse_count="4", cage_position="笼B"))
        self.db.add(SerumImmMouse(experiment_id="P101", group_id="G3", mouse_count="8", cage_position="笼蛋白"))
        self.db.add(SerumImmAntigen(
            experiment_id="P101", antigen_id="A1", antigen_name="hMLCmRNA-LNP(SM102+AA)",
            antigen_type="LNP", species="人", stock_conc="9.9",
        ))
        self.db.add(SerumImmAntigen(
            experiment_id="P101", antigen_id="A2", antigen_name="蛋白X", antigen_type="蛋白", species="鼠",
        ))
        self.db.add(SerumImmStep(
            experiment_id="P101", group_id="G1", antigen_id="A1", antigen_dose="2.5", date_actual="2026-12-08",
        ))
        self.db.add(SerumImmStep(
            experiment_id="P101", group_id="G2", antigen_id="A1", antigen_dose="3", date_actual="2026-12-08",
        ))
        self.db.add(SerumImmStep(
            experiment_id="P101", group_id="G3", antigen_id="A2", antigen_dose="9", date_actual="2026-12-08",
        ))
        self.db.add(DiscoveryWorkbench(
            discovery_id="DSC-1", project_code="P1", experiment_id="P101", target_name="VISTA",
            mouse_count=6, boost_antigen="冲击用LNP", status="待冲击", priority="正常",
            owner="李婉绮", immune_owner="实验员",
        ))
        self.db.add(DiscoveryWorkbench(
            discovery_id="DSC-2", project_code="P1", experiment_id="P101", target_name="VISTA",
            mouse_count=6, boost_antigen="蛋白冲击", status="待冲击", priority="正常",
        ))
        self.db.commit()

    def test_pull_sums_mouse_types_and_leaves_concentration_empty(self):
        self._scheme()
        result = order_service.pull_from_scheme(self.db, created_by="杨静")
        self.assertEqual(result["created"], 2)
        regular = self.db.scalar(select(MolecularLnpOrder).where(MolecularLnpOrder.order_kind == "常规"))
        self.assertEqual(regular.single_amount, "37")
        self.assertEqual(regular.immune_times, 1)
        self.assertEqual(regular.cage_position, "笼A、笼B")
        self.assertIsNone(regular.concentration)
        self.assertIsNone(regular.owner_name)
        self.assertNotEqual(regular.single_amount, "9.9")
        boost = self.db.scalar(select(MolecularLnpOrder).where(MolecularLnpOrder.order_kind == "冲击"))
        self.assertIsNone(boost.single_amount)
        self.assertIn("不止一个", boost.gap_note or "")
        self.assertIsNone(boost.concentration)
        self.assertIsNone(boost.owner_name)
        self.assertIsNone(boost.immune_times)
        saved = order_service.save(self.db, {
            "id": regular.id,
            "concentration": "99",
            "owner_name": "不该写上",
            "single_amount": "40",
        })
        self.assertIsNone(saved["concentration"])
        self.assertIsNone(saved["owner_name"])
        self.assertEqual(saved["single_amount"], "40")

    def test_remarks_keep_breaks_reject_overlong_and_survive_refresh(self):
        created = order_service.save(self.db, {"project_code": "P9", "remark": "甲\n乙"})
        self.assertEqual(created["remark"], "甲\n乙")
        row = self.db.get(MolecularLnpOrder, created["id"])
        row.concentration = "10ug/100ul"
        row.owner_name = "原负责人"
        self.db.commit()
        only = order_service.save(self.db, {
            "id": row.id,
            "remark": "只改\n备注",
            "concentration": "99",
            "owner_name": "改掉",
        })
        self.assertEqual(only["remark"], "只改\n备注")
        self.assertEqual(only["concentration"], "10ug/100ul")
        self.assertEqual(only["owner_name"], "原负责人")
        self.assertEqual(only["project_code"], "P9")
        blank = order_service.save(self.db, {"id": row.id, "remark": " \n "})
        self.assertIsNone(blank["remark"])
        self.assertEqual(blank["concentration"], "10ug/100ul")
        with self.assertRaisesRegex(ValueError, "1000"):
            order_service.save(self.db, {"id": row.id, "remark": "备" * 1001, "project_code": "被改"})
        self.db.rollback()
        fresh = self.db.get(MolecularLnpOrder, row.id)
        self.assertIsNone(fresh.remark)
        self.assertEqual(fresh.concentration, "10ug/100ul")
        self.assertEqual(fresh.project_code, "P9")

        self._scheme()
        weekly_service.generate_week(self.db, date(2026, 12, 7))
        weekly = self.db.scalar(select(MolecularLnpWeekly))
        weekly.concentration = "10ug/100ul"
        self.db.commit()
        saved = weekly_service.save_remark(self.db, {
            "id": weekly.id,
            "remark": "周\n备注",
            "status": "已确认",
            "concentration": "1",
            "confirmed_by": "旁人",
        })
        self.assertEqual(saved["remark"], "周\n备注")
        self.assertEqual(saved["status"], "待确认")
        self.assertIsNone(saved["confirmed_by"])
        self.assertEqual(saved["concentration"], "10ug/100ul")
        self.assertEqual(saved["single_amount"], "37")
        self.db.execute(update(SerumImmStep).where(SerumImmStep.group_id == "G1").values(antigen_dose="100"))
        self.db.commit()
        again = weekly_service.generate_week(self.db, date(2026, 12, 7))
        self.assertGreaterEqual(again["updated"], 1)
        self.db.refresh(weekly)
        self.assertEqual(weekly.remark, "周\n备注")
        self.assertNotEqual(weekly.single_amount, "37")
        cleared = weekly_service.save_remark(self.db, {"id": weekly.id, "remark": ""})
        self.assertIsNone(cleared["remark"])
        weekly_service.save_remark(self.db, {"id": weekly.id, "remark": "留着"})
        with self.assertRaisesRegex(ValueError, "1000"):
            weekly_service.save_remark(self.db, {"id": weekly.id, "remark": "备" * 1001})
        self.db.rollback()
        self.db.refresh(weekly)
        self.assertEqual(weekly.remark, "留着")
        weekly_service.confirm(self.db, {"id": weekly.id}, confirmed_by="实验员")
        after = weekly_service.save_remark(self.db, {"id": weekly.id, "remark": "确认后\n还能改"})
        self.assertEqual(after["status"], "已确认")
        self.assertEqual(after["confirmed_by"], "实验员")
        self.assertEqual(after["remark"], "确认后\n还能改")
        self.assertEqual(after["concentration"], weekly.concentration)

    def test_location_inserts_only_a_larger_gap_and_warns_under_600(self):
        first = library_service.save(self.db, {
            "target_name": "VISTA", "batch_no": "B1", "locations": ["1-1-1-A1"],
            "conc": "100", "tube_volume": "6", "tube_count": "1",
        })
        self.assertEqual(first["locations"], ["1-1-1-A1"])
        self.assertEqual(first["inbound_total"], "600")
        self.assertFalse(first["stock_alert"])
        library_service.save(self.db, {
            "target_name": "PD1", "batch_no": "B1", "locations": ["1-1-1-A5"],
        })
        placed = library_service.save(self.db, {
            "target_name": "KLK5", "batch_no": "B9", "tube_count": "2",
            "conc": "100", "tube_volume": "2.5",
        })
        self.assertEqual(placed["locations"], ["1-1-1-A2", "1-1-1-A3"])
        self.assertEqual(placed["stock_total"], "500")
        self.assertTrue(placed["stock_alert"])
        with self.assertRaisesRegex(ValueError, "同一条库存"):
            library_service.save(self.db, {"target_name": "VISTA", "batch_no": "B1", "tube_count": "1"})
        low = self.db.get(MolecularMrnaStock, placed["id"])
        request = library_service.submit_checkout(self.db, {"stock_id": low.id, "quantity": "1"})
        reviewed = library_service.review_checkout(self.db, {"id": request["id"], "decision": "已通过"})
        self.assertEqual(reviewed["status"], "已通过")
        refreshed = library_service.serialize_stock(self.db.get(MolecularMrnaStock, low.id))
        self.assertEqual(refreshed["stock_total"], "499")
        self.assertTrue(refreshed["stock_alert"])
        held = library_service.save(self.db, {
            "id": first["id"],
            "species": "人",
        })
        self.assertEqual(held["locations"], ["1-1-1-A1"])
        self.assertEqual(held["species"], "人")
        cleared = library_service.save(self.db, {"id": first["id"], "conc": ""})
        self.assertIsNone(cleared["inbound_total"])
        self.assertFalse(cleared["stock_alert"])
        self.assertEqual(cleared["locations"], ["1-1-1-A1"])

    def test_weekly_confirm_locks_and_keeps_blanks(self):
        self._scheme()
        library_service.save(self.db, {
            "target_name": "VISTA", "batch_no": "B1", "locations": ["1-1-1-A1", "1-1-1-A2"],
        })
        created = weekly_service.generate_week(self.db, date(2026, 12, 7))
        self.assertEqual(created["created"], 1)
        row = self.db.scalar(select(MolecularLnpWeekly))
        self.assertEqual(row.single_amount, "37")
        self.assertEqual(row.lipid, "SM102+AA")
        self.assertEqual(row.cage_position, "笼A、笼B")
        self.assertEqual(row.stock_location, "1-1-1-A1、1-1-1-A2")
        self.assertIsNone(row.concentration)
        self.assertIsNone(row.owner_name)
        self.assertIsNone(row.qc_encapsulation)
        self.assertIsNone(row.qc_concentration)
        self.assertIsNone(row.qc_particle_size)
        weekly_service.confirm(self.db, {"id": row.id}, confirmed_by="实验员")
        self.db.execute(update(SerumImmStep).where(SerumImmStep.group_id == "G1").values(antigen_dose="100"))
        self.db.commit()
        again = weekly_service.generate_week(self.db, date(2026, 12, 7))
        self.assertEqual(again["unchanged"], 1)
        self.db.refresh(row)
        self.assertEqual(row.single_amount, "37")
        self.assertEqual(row.status, "已确认")
        with self.assertRaisesRegex(ValueError, "不能再改"):
            weekly_service.confirm(self.db, {"id": row.id})

    def test_qc_text_matches_unique_target_and_leaves_the_rest(self):
        library_service.save(self.db, {"target_name": "VISTA", "batch_no": "B1", "tube_count": "1"})
        library_service.save(self.db, {"target_name": "VISTA", "batch_no": "B2", "tube_count": "1"})
        library_service.save(self.db, {"target_name": "PD1", "batch_no": "B1", "tube_count": "1"})
        with tempfile.TemporaryDirectory() as folder:
            upload = SimpleNamespace(filename="flow.png", file=io.BytesIO(b"png"), content_type="image/png")
            with patch("modules.molecular_cell.lnp.library_service._uploads_root", return_value=Path(folder)):
                saved = library_service.upload_qc(self.db, upload, "VISTA\nPD1\n没有的靶点")
        statuses = {item["parsed_target"]: item["match_status"] for item in saved["items"]}
        self.assertEqual(statuses["VISTA"], "待选择")
        self.assertEqual(statuses["PD1"], "已匹配")
        self.assertEqual(statuses["没有的靶点"], "待选择")
        pending = next(item for item in saved["items"] if item["parsed_target"] == "VISTA")
        vista = self.db.scalar(
            select(MolecularMrnaStock).where(
                MolecularMrnaStock.target_name == "VISTA",
                MolecularMrnaStock.batch_no == "B1",
            )
        )
        assigned = library_service.assign_qc(self.db, {"id": pending["id"], "stock_id": vista.id})
        self.assertEqual(assigned["match_status"], "已匹配")
        self.assertEqual(assigned["stock_id"], vista.id)

    def test_weekly_job_runs_monday_morning(self):
        config = FEATURE_INDEX["job.lnp_weekly_push"]["config"]
        self.assertEqual(config["schedule"], "weekly")
        self.assertEqual(config["weekday"], 0)
        self.assertEqual(config["hour"], 9)
        self.assertEqual(config["minute"], 0)

    def test_list_checkouts_prefetches_stocks_without_n_plus_one(self):
        stocks = [
            library_service.save(self.db, {"target_name": f"T{idx}", "batch_no": "B1", "tube_count": "1"})
            for idx in range(5)
        ]
        for stock in stocks:
            library_service.submit_checkout(self.db, {"stock_id": stock["id"], "quantity": "1"})
        self.db.expire_all()
        statements: list[str] = []

        def record_sql(_conn, _cursor, statement, _params, _ctx, _many):
            statements.append(statement)

        event.listen(self.engine, "before_cursor_execute", record_sql)
        self.addCleanup(event.remove, self.engine, "before_cursor_execute", record_sql)
        listed = library_service.list_checkouts(self.db, {"page": 1, "limit": 20})
        self.assertEqual(len(listed["items"]), 5)
        self.assertEqual({item["target_name"] for item in listed["items"]}, {f"T{idx}" for idx in range(5)})
        stock_queries = [sql for sql in statements if "molecular_mrna_stock" in sql.lower()]
        self.assertEqual(len(stock_queries), 1)

    def test_clamped_source_key_collision_does_not_raise_integrity_error(self):
        long_prefix = "REG|" + ("P" * 90)
        fake_order_drafts = [
            {"source_key": f"{long_prefix}|A", "order_kind": "常规", "project_code": "P1", "target_name": "VISTA"},
            {"source_key": f"{long_prefix}|B", "order_kind": "常规", "project_code": "P1", "target_name": "PD1"},
        ]
        with patch("modules.molecular_cell.lnp.order_service.regular_drafts", return_value=fake_order_drafts), \
                patch("modules.molecular_cell.lnp.order_service.boost_drafts", return_value=[]):
            pulled = order_service.pull_from_scheme(self.db, created_by="测试员")
        self.assertEqual((pulled["created"], pulled["updated"]), (1, 1))

        weekly_prefix = "2026-12-07|" + ("W" * 520)
        fake_weekly_drafts = [
            {"source_key": f"{weekly_prefix}|1", "project_code": "P1", "dose_date": date(2026, 12, 8), "target_name": "VISTA"},
            {"source_key": f"{weekly_prefix}|2", "project_code": "P1", "dose_date": date(2026, 12, 9), "target_name": "VISTA"},
        ]
        with patch("modules.molecular_cell.lnp.weekly_service.weekly_drafts", return_value=fake_weekly_drafts):
            generated = weekly_service.generate_week(self.db, date(2026, 12, 7))
        self.assertEqual((generated["created"], generated["updated"]), (1, 1))

    def test_order_status_keeps_the_seven_options(self):
        saved = order_service.save(self.db, {"status": "线性完成"})
        self.assertEqual(saved["status"], "线性完成")
        with self.assertRaisesRegex(ValueError, "状态不正确"):
            order_service.save(self.db, {"id": saved["id"], "status": "已完成"})

    def test_refresh_keeps_uploaded_qc(self):
        self._scheme()
        weekly_service.generate_week(self.db, date(2026, 12, 7))
        row = self.db.scalar(select(MolecularLnpWeekly))
        row.qc_encapsulation = "88%"
        self.db.commit()
        self.db.execute(update(SerumImmStep).where(SerumImmStep.group_id == "G1").values(antigen_dose="100"))
        self.db.commit()
        weekly_service.generate_week(self.db, date(2026, 12, 7))
        self.db.refresh(row)
        self.assertEqual(row.qc_encapsulation, "88%")
        self.assertNotEqual(row.single_amount, "37")
        self.assertEqual(row.status, "待确认")

    def test_weekly_qc_upload_rejects_the_whole_file(self):
        self._scheme()
        weekly_service.generate_week(self.db, date(2026, 12, 7))
        row = self.db.scalar(select(MolecularLnpWeekly))
        row.qc_encapsulation = "已有"
        row.remark = "备注留着"
        row.status = "已确认"
        row.confirmed_by = "实验员"
        other = MolecularLnpWeekly(
            source_key="other-week",
            week_start=date(2026, 12, 14),
            project_code=row.project_code,
            dose_date=row.dose_date,
            target_name=row.target_name,
            species=row.species,
            status="待确认",
            qc_encapsulation="别动",
        )
        self.db.add(other)
        self.db.add(MolecularLnpWeekly(
            source_key="twin-a",
            week_start=date(2026, 12, 7),
            project_code="P9",
            dose_date=date(2026, 12, 8),
            target_name="PD1",
            species="鼠",
            status="待确认",
        ))
        self.db.add(MolecularLnpWeekly(
            source_key="twin-b",
            week_start=date(2026, 12, 7),
            project_code="P9",
            dose_date=date(2026, 12, 8),
            target_name="PD1",
            species="鼠",
            status="待确认",
        ))
        self.db.commit()
        headers = ["要打的日期", "项目编号", "靶点", "种属", "包封率", "质控浓度", "粒径", "状态"]
        good = [date(2026, 12, 8), row.project_code, row.target_name, row.species, None, "12.5", "80", "已改"]
        mixed = _xlsx(headers, [good, [date(2026, 12, 8), "没有", row.target_name, row.species, "1", "2", "3", ""]])
        result = weekly_service.import_qc(self.db, mixed, "qc.xlsx", "2026-12-07")
        self.assertFalse(result["written"])
        self.assertEqual(result["updated"], 0)
        self.assertEqual(result["errors"][0]["reason"], "这一周没有对上")
        self.db.refresh(row)
        self.assertEqual(row.qc_encapsulation, "已有")
        self.assertIsNone(row.qc_concentration)
        missing = _xlsx(headers, [[date(2026, 12, 8), row.project_code, row.target_name, None, "9", None, None, ""]])
        missed = weekly_service.import_qc(self.db, missing, "qc.xlsx", "2026-12-07")
        self.assertFalse(missed["written"])
        self.assertIn("同时有值", missed["errors"][0]["reason"])
        wrong = _xlsx(headers, [[date(2026, 12, 8), row.project_code, row.target_name, "鼠", "1", None, None, ""]])
        unmatched = weekly_service.import_qc(self.db, wrong, "qc.xlsx", "2026-12-07")
        self.assertEqual(unmatched["errors"][0]["reason"], "这一周没有对上")
        many = weekly_service.import_qc(self.db, _xlsx(headers, [[
            date(2026, 12, 8), "P9", "PD1", "鼠", "5", None, None, "",
        ]]), "qc.xlsx", "2026-12-07")
        self.assertFalse(many["written"])
        self.assertEqual(many["errors"][0]["reason"], "同一周对上多行")
        with self.assertRaisesRegex(ValueError, "种属"):
            weekly_service.import_qc(self.db, _xlsx(
                ["项目编号", "要打的日期", "靶点", "包封率", "质控浓度", "粒径"],
                [[row.project_code, date(2026, 12, 8), row.target_name, "1", "2", "3"]],
            ), "old.xlsx", "2026-12-07")
        saved = weekly_service.import_qc(self.db, _xlsx(headers, [good]), "qc.xlsx", "2026-12-09")
        self.assertTrue(saved["written"])
        self.assertEqual(saved["updated"], 1)
        self.db.refresh(row)
        self.assertEqual(row.qc_encapsulation, "已有")
        self.assertEqual(row.qc_concentration, "12.5")
        self.assertEqual(row.qc_particle_size, "80")
        self.assertEqual(row.remark, "备注留着")
        self.assertEqual(row.status, "已确认")
        self.assertEqual(row.confirmed_by, "实验员")
        self.assertEqual(row.single_amount, "37")
        self.db.refresh(other)
        self.assertEqual(other.qc_encapsulation, "别动")
        self.assertIsNone(other.qc_concentration)
        listed = weekly_service.get_list(self.db, {"week_start": "2026-12-14"})
        self.assertEqual(listed["total"], 1)
        self.assertEqual(listed["week_start"], "2026-12-14")
        response = weekly_service.export_week(self.db, {"week_start": "2026-12-07"})
        book = load_workbook(io.BytesIO(response.body))
        exported = [cell.value for cell in next(book.active.iter_rows(max_row=1))]
        self.assertEqual(exported[0], "要打的日期")
        self.assertIn("种属", exported)
        self.assertIn("包封率", exported)
        self.assertIn("粒径", exported)

    def test_batch_stock_places_holes_and_checkout_does_not_deduct(self):
        content = _xlsx(
            ["靶点名称", "种属", "批号", "入库浓度", "单管体积", "管数", "库存位置"],
            [
                ["VISTA", "人", "B1", "10", "2", "2", "9-9-9-Z9"],
                ["PD1", "鼠", "B2", "10", "1", "1", ""],
                ["VISTA", "人", "B1", "1", "1", "1", ""],
            ],
        )
        result = library_service.import_stocks(self.db, content, "in.xlsx", created_by="杨静")
        self.assertEqual(result["created"], 2)
        self.assertEqual(len(result["failed"]), 1)
        vista = self.db.scalar(select(MolecularMrnaStock).where(MolecularMrnaStock.target_name == "VISTA"))
        self.assertEqual(list(vista.locations), ["1-1-1-A1", "1-1-1-A2"])
        pd1 = self.db.scalar(select(MolecularMrnaStock).where(MolecularMrnaStock.target_name == "PD1"))
        self.assertEqual(list(pd1.locations), ["1-1-1-A3"])
        self.assertIsNone(vista.outbound_total)
        requested = library_service.import_checkouts(self.db, _xlsx(
            ["靶点名称", "批号", "出库量"],
            [["VISTA", "B1", "3"], ["没有", "B9", "1"]],
        ), "out.xlsx", applicant="实验员")
        self.assertEqual(requested["created"], 1)
        self.assertEqual(requested["failed"][0]["reason"], "没有对上的库存")
        self.db.refresh(vista)
        self.assertIsNone(vista.outbound_total)
        checkout = self.db.scalar(select(MolecularMrnaCheckout))
        self.assertEqual(checkout.status, "待审核")
        self.assertEqual(checkout.quantity, "3")
        exported = library_service.export_checkouts(self.db, {})
        book = load_workbook(io.BytesIO(exported.body))
        header = [cell.value for cell in next(book.active.iter_rows(max_row=1))]
        self.assertEqual(header[-1], "库位置")
        values = next(book.active.iter_rows(min_row=2, max_row=2, values_only=True))
        self.assertEqual(values[-1], "1-1-1-A1、1-1-1-A2")

    def test_qc_image_kind_rejects_unknown_and_null_displays_as_flow(self):
        library_service.save(self.db, {
            "target_name": "PD1", "batch_no": "B1", "tube_count": "1", "library_no": "M001",
        })
        with tempfile.TemporaryDirectory() as folder:
            upload = SimpleNamespace(filename="M001.png", file=io.BytesIO(b"png"), content_type="image/png")
            with patch("modules.molecular_cell.lnp.library_service._uploads_root", return_value=Path(folder)):
                saved = library_service.upload_qc(self.db, upload, "没有这个靶点", image_kind="mRNA胶图")
                plain = SimpleNamespace(filename="M001.png", file=io.BytesIO(b"png"), content_type="image/png")
                defaulted = library_service.upload_qc(self.db, plain, "PD1 B1")
        self.assertEqual(saved["items"][0]["image_kind"], "mRNA胶图")
        self.assertEqual(saved["items"][0]["match_status"], "已匹配")
        self.assertEqual(saved["unmatched"], [])
        self.assertIsNone(saved["items"][0]["parsed_target"])
        self.assertEqual(defaulted["items"][0]["image_kind"], "mRNA转染流式结果")
        self.assertEqual(defaulted["items"][0]["match_status"], "已匹配")
        self.assertNotIn("unmatched", defaulted)
        rejected = SimpleNamespace(filename="bad.png", file=io.BytesIO(b"png"), content_type="image/png")
        with self.assertRaisesRegex(ValueError, "质检图类型"):
            library_service.upload_qc(self.db, rejected, "PD1", image_kind="电泳图")
        self.db.add(MolecularMrnaQcImage(
            original_name="old.png",
            storage_path="/mrna_qc/old.png",
            byte_size=3,
            match_status="待选择",
            image_kind=None,
        ))
        self.db.commit()
        listed = library_service.list_qc(self.db, {})
        old = next(item for item in listed["items"] if item["original_name"] == "old.png")
        self.assertIsNone(old["image_kind"])
        self.assertEqual(old["image_kind_label"], "mRNA转染流式结果")

    def test_library_no_is_manual_and_gel_keeps_partial_matches(self):
        first = library_service.save(self.db, {"target_name": "VISTA", "batch_no": "B1", "library_no": " M001 "})
        second = library_service.save(self.db, {"library_no": "M002", "target_name": "PD1", "batch_no": "B9"})
        blank = library_service.save(self.db, {"target_name": "空白", "batch_no": "B3"})
        self.assertEqual(first["library_no"], "M001")
        self.assertIsNone(blank["library_no"])
        self.assertIsNone(library_service.save(self.db, {"id": blank["id"], "library_no": "  "})["library_no"])
        with self.assertRaisesRegex(ValueError, "大写 M"):
            library_service.save(self.db, {"id": blank["id"], "library_no": "m001"})
        with self.assertRaisesRegex(ValueError, "空格"):
            library_service.save(self.db, {"id": blank["id"], "library_no": "M 001"})
        with self.assertRaisesRegex(ValueError, "不能重复"):
            library_service.save(self.db, {"library_no": "M001", "target_name": "别的", "batch_no": "B8"})
        listed = library_service.get_list(self.db, {"keyword": "M002"})
        self.assertEqual([item["id"] for item in listed["items"]], [second["id"]])
        book = load_workbook(io.BytesIO(library_service.stock_template()[0].getvalue()))
        headers = [cell.value for cell in next(book.active.iter_rows(max_row=1))]
        self.assertEqual(headers, ["靶点名称", "种属", "批号", "入库浓度", "单管体积", "管数"])
        self.assertNotIn("库编号", headers)
        with tempfile.TemporaryDirectory() as folder:
            upload = SimpleNamespace(filename="M001 - M002-NOPE-M001.png", file=io.BytesIO(b"png"), content_type="image/png")
            flow = SimpleNamespace(filename="M001.png", file=io.BytesIO(b"png"), content_type="image/png")
            with patch("modules.molecular_cell.lnp.library_service._uploads_root", return_value=Path(folder)):
                gel = library_service.upload_qc(self.db, upload, "PD1 B9", image_kind="线性胶图")
                missed = library_service.upload_qc(self.db, flow, "没有的靶点", image_kind="mRNA转染流式结果")
                self.assertEqual(len(list(Path(folder).rglob("*.png"))), 2)
        self.assertEqual(gel["unmatched"], ["NOPE"])
        matched = [item for item in gel["items"] if item["match_status"] == "已匹配"]
        pending = [item for item in gel["items"] if item["match_status"] == "待选择"]
        self.assertEqual(sorted(item["stock_id"] for item in matched), sorted([first["id"], second["id"]]))
        self.assertEqual(len(pending), 1)
        self.assertIsNone(pending[0]["stock_id"])
        self.assertEqual({item["storage_path"] for item in gel["items"]}, {matched[0]["storage_path"]})
        self.assertEqual(missed["items"][0]["match_status"], "待选择")
        self.assertIsNone(missed["items"][0]["stock_id"])
        rolled = library_service.save_batch(self.db, [
            {"id": first["id"], "species": "人"},
            {"id": second["id"], "library_no": "M009"},
        ])
        self.assertEqual(rolled["items"][1]["library_no"], "M009")
        with self.assertRaisesRegex(ValueError, "不能重复"):
            library_service.save_batch(self.db, [
                {"id": first["id"], "library_no": "M008"},
                {"id": second["id"], "library_no": "M008"},
            ])
        self.db.refresh(self.db.get(MolecularMrnaStock, first["id"]))
        self.assertEqual(self.db.get(MolecularMrnaStock, first["id"]).library_no, "M001")


def _xlsx(headers, rows) -> bytes:
    book = Workbook()
    sheet = book.active
    sheet.append(list(headers))
    for row in rows:
        sheet.append(list(row))
    buf = io.BytesIO()
    book.save(buf)
    return buf.getvalue()


class LnpPermissionTests(DbTestCase):
    tables = SCHEME_TABLES

    def _make_client(self, permissions: set[str]) -> TestClient:
        def _override_db():
            yield self.db

        def _override_user():
            return SimpleNamespace(id=2, username="tester", display_name="测试员", is_superuser=False)

        def _override_ctx():
            return _user(permissions)

        app = create_app()
        app.dependency_overrides[get_db] = _override_db
        app.dependency_overrides[get_current_user] = _override_user
        app.dependency_overrides[get_user_context] = _override_ctx
        return TestClient(app)

    def test_page_can_save_but_review_and_confirm_are_separate(self):
        denied = self._make_client(set())
        self.assertEqual(denied.post("/api/molecular-cell/lnp-order/list", json={}).status_code, 403)
        self.assertEqual(denied.post("/api/molecular-cell/mrna-library/list", json={}).status_code, 403)
        self.assertEqual(denied.post("/api/molecular-cell/mrna-library/checkout/list", json={}).status_code, 403)
        self.assertEqual(denied.post("/api/molecular-cell/mrna-library/export", json={}).status_code, 403)
        self.assertEqual(denied.post("/api/molecular-cell/lnp-weekly/list", json={}).status_code, 403)

        page = self._make_client({
            "molecular.page.lnp_order",
            "molecular.page.mrna_library",
            "molecular.page.lnp_weekly",
        })
        self.assertEqual(page.post("/api/molecular-cell/lnp-order/list", json={}).status_code, 200)
        saved = page.post("/api/molecular-cell/mrna-library/save", json={"target_name": "VISTA", "tube_count": "1"})
        self.assertEqual(saved.status_code, 200, saved.text)
        stock_id = saved.json()["data"]["id"]
        checkout = page.post("/api/molecular-cell/mrna-library/checkout/submit", json={
            "stock_id": stock_id, "quantity": "1",
        })
        self.assertEqual(checkout.status_code, 200, checkout.text)
        blocked = page.post("/api/molecular-cell/mrna-library/checkout/review", json={
            "id": checkout.json()["data"]["id"], "decision": "已通过",
        })
        self.assertEqual(blocked.status_code, 403)
        exported = page.post("/api/molecular-cell/mrna-library/export", json={})
        self.assertEqual(exported.status_code, 200, exported.text)
        self.assertIn("spreadsheet", exported.headers["content-type"])

        weekly = MolecularLnpWeekly(
            source_key="2026-12-07|P1|2026-12-08|LNP",
            week_start=date(2026, 12, 7),
            project_code="P1",
            dose_date=date(2026, 12, 8),
            status="待确认",
        )
        self.db.add(weekly)
        self.db.commit()
        self.db.refresh(weekly)
        cannot = page.post("/api/molecular-cell/lnp-weekly/confirm", json={"id": weekly.id})
        self.assertEqual(cannot.status_code, 403)
        remarked = page.post("/api/molecular-cell/lnp-weekly/remark", json={
            "id": weekly.id, "remark": "第一行\n第二行", "status": "已确认", "concentration": "9",
        })
        self.assertEqual(remarked.status_code, 200, remarked.text)
        self.assertEqual(remarked.json()["data"]["remark"], "第一行\n第二行")
        self.assertEqual(remarked.json()["data"]["status"], "待确认")
        self.assertIsNone(remarked.json()["data"]["concentration"])
        missing_remark = page.post("/api/molecular-cell/lnp-weekly/remark", json={"id": weekly.id})
        self.assertEqual(missing_remark.status_code, 422)
        self.db.refresh(weekly)
        self.assertEqual(weekly.remark, "第一行\n第二行")
        cleared_remark = page.post("/api/molecular-cell/lnp-weekly/remark", json={"id": weekly.id, "remark": None})
        self.assertEqual(cleared_remark.status_code, 200, cleared_remark.text)
        self.assertIsNone(cleared_remark.json()["data"]["remark"])
        confirm_only = self._make_client({"molecular.lnp_weekly.confirm"})
        blocked_remark = confirm_only.post("/api/molecular-cell/lnp-weekly/remark", json={
            "id": weekly.id, "remark": "不行",
        })
        self.assertEqual(blocked_remark.status_code, 403)

        reviewer = self._make_client({"molecular.mrna.checkout.review"})
        listed = reviewer.post("/api/molecular-cell/mrna-library/checkout/list", json={})
        self.assertEqual(listed.status_code, 200, listed.text)
        self.assertGreaterEqual(listed.json()["data"]["total"], 1)
        exported_by_reviewer = reviewer.post("/api/molecular-cell/mrna-library/export", json={})
        self.assertEqual(exported_by_reviewer.status_code, 200, exported_by_reviewer.text)
        self.assertEqual(reviewer.post("/api/molecular-cell/mrna-library/list", json={}).status_code, 403)
        self.assertEqual(
            reviewer.post(
                "/api/molecular-cell/mrna-library/checkout/submit",
                json={"stock_id": stock_id, "quantity": "1"},
            ).status_code,
            403,
        )
        approved = reviewer.post("/api/molecular-cell/mrna-library/checkout/review", json={
            "id": checkout.json()["data"]["id"], "decision": "已通过",
        })
        self.assertEqual(approved.status_code, 200, approved.text)
        confirmer = self._make_client({"molecular.lnp_weekly.confirm"})
        confirmed = confirmer.post("/api/molecular-cell/lnp-weekly/confirm", json={"id": weekly.id})
        self.assertEqual(confirmed.status_code, 200, confirmed.text)
        self.assertEqual(confirmed.json()["data"]["status"], "已确认")
        self.assertIsNone(confirmed.json()["data"]["concentration"])
        self.assertIsNone(confirmed.json()["data"]["owner_name"])
