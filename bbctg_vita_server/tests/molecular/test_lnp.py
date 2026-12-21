"""LNP 下单、mRNA 库位置和预警、每周需求。"""

import io
import sys
import tempfile
import unittest
from datetime import date, datetime
from fractions import Fraction
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
from urllib.parse import unquote

from fastapi import HTTPException
from openpyxl import Workbook, load_workbook
from PIL import Image

from sqlalchemy import event, select, update

from core.errors import ConflictError, ForbiddenError
from db.session import get_db
from main import create_app
from models.discovery import DiscoveryWorkbench
from models.immunology import SerumImmAntigen, SerumImmMouse, SerumImmProject, SerumImmStep
from models.molecular_cell import (
    MolecularLnpOrder,
    MolecularLnpWeekly,
    MolecularLnpYieldFormula,
    MolecularMrnaCheckout,
    MolecularMenuPending,
    MolecularMrnaQcImage,
    MolecularMrnaStock,
)
from models.system import SysFeatureFlag
from modules.auth.dependencies import get_current_user
from modules.auth.permissions import PermissionRequirement, UserContext, get_user_context
from modules.molecular_cell.lnp import amount, caption, drafts, handoff, library_routes, library_service, location, order_routes, order_service, weekly_routes, weekly_service
from modules.molecular_cell.menu_unread import service as unread_service
from modules.molecular_cell.module_manage import can_manage, can_manage_mrna, can_manage_order
from modules.molecular_cell.lnp.yield_formula import FormulaError, reverse_mrna
from modules.molecular_cell.lnp.location import allocate_locations
from modules.registry import FEATURE_INDEX, PERMISSIONS
from support import DbTestCase, mock_download_drm, unpack_download
from utils.clock import today_local
from utils.excel import excel_value

def _seed_stock_order(db, *, code, target, species, segment, lipid, single_amount, order_no):
    """给库存对上唯一一张下单。区段空时方案步骤也空，两边空算对上。"""
    experiment = f"E-{order_no}"
    db.add(SerumImmProject(experiment_id=experiment, project_code=code, target_name=target))
    db.add(SerumImmAntigen(
        experiment_id=experiment, antigen_id="A1", antigen_name=f"{target}-LNP",
        antigen_type="LNP", species=species,
    ))
    db.add(SerumImmStep(
        experiment_id=experiment, group_id="G1", antigen_id="A1", antigen_dose="1",
        stage_name="初免", segment_choice=segment if str(segment or "").strip() else " ",
    ))
    db.add(MolecularLnpOrder(
        lnp_order_id=order_no, order_kind="常规", status="未开始",
        project_code=code, target_name=target, species=species,
        source_key=f"regular:{code}|{target}-LNP",
        lipid=lipid, single_amount=single_amount,
    ))
    db.commit()


SCHEME_TABLES = (
    SerumImmProject,
    SerumImmMouse,
    SerumImmAntigen,
    SerumImmStep,
    DiscoveryWorkbench,
    MolecularLnpOrder,
    MolecularLnpWeekly,
    MolecularLnpYieldFormula,
    MolecularMrnaStock,
    MolecularMrnaCheckout,
    MolecularMrnaQcImage,
    MolecularMenuPending,
    SysFeatureFlag,
)


def _user(permissions, *, job_no=None, is_superuser=False) -> UserContext:
    return UserContext(
        id=2,
        username="tester",
        display_name="测试员",
        roles=[],
        permissions=list(permissions),
        is_superuser=is_superuser,
        job_no=job_no,
    )


P1_WEEK_KEY = "2026-12-07|P1|2026-12-08|hMLCmRNA-LNP(SM102+AA)"


def _seed_open_weekly(db, **overrides):
    payload = dict(
        source_key=P1_WEEK_KEY,
        week_start=date(2026, 12, 7),
        project_code="P1",
        dose_date=date(2026, 12, 8),
        target_name="VISTA",
        species="人",
        single_amount="37",
        immune_times=1,
        lipid="SM102+AA",
        cage_position="笼A、笼B",
        owner_name="李婉绮",
        antigen_name="hMLCmRNA-LNP(SM102+AA)",
        status="待确认",
    )
    payload.update(overrides)
    row = MolecularLnpWeekly(**payload)
    db.add(row)
    db.commit()
    db.refresh(row)
    return row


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
        self.assertEqual(amount.inbound_from_parts("100", "5", "1"), "0.5")
        self.assertEqual(amount.inbound_from_parts("100", "50", "4.6"), "23.0")
        self.assertEqual(amount.inbound_from_parts("1.26", "80", "100"), "10.4")
        self.assertEqual(amount.whole_tube_count("4.6"), 5)
        self.assertEqual(amount.whole_tube_count("4"), 4)
        self.assertEqual(amount.whole_tube_count("0.1"), 1)
        self.assertIsNone(amount.whole_tube_count("0"))
        self.assertIsNone(amount.inbound_from_parts("100", None, "1"))
        single = order_service.reverse_single_mrna("0", "SM102")
        self.assertEqual(amount.tube_volume_from_mrna(single, "100"), "1410")
        self.assertEqual(amount.inbound_total_from_conc_volume("2006.8", "1800"), "3612.2")
        self.assertEqual(amount.inbound_total_from_conc_volume("0", "1800"), "0.0")
        self.assertIsNone(amount.inbound_total_from_conc_volume("2006.8", None))
        self.assertIsNone(amount.inbound_total_from_conc_volume("x", "1800"))
        self.assertIsNone(amount.inbound_total_from_conc_volume("-1", "1"))
        self.assertEqual(amount.tube_count_from_mrna(single, "648.6"), "4.6")
        self.assertEqual(amount.tube_count_from_mrna(single, "0"), "0.0")
        self.assertEqual(amount.tube_count_from_total("4.66", "1"), "4.7")
        self.assertEqual(amount.tube_count_from_total("4.64", "1"), "4.6")
        self.assertEqual(amount.tube_count_from_total("5.4686", "1"), "5.5")
        self.assertEqual(amount.whole_tube_count("5.5"), 6)
        self.assertIsNone(amount.tube_volume_from_mrna(single, None))
        self.assertIsNone(amount.tube_volume_from_mrna(single, "0"))
        self.assertIsNone(amount.tube_count_from_mrna(single, None))
        self.assertIsNone(amount.tube_volume_from_mrna(None, "100"))
        alc = order_service.reverse_single_mrna("10", " ALC ")
        self.assertEqual(amount.tube_volume_from_mrna(alc, "200"), "780")
        other = order_service.reverse_single_mrna("10", "ALC-0315")
        self.assertEqual(amount.tube_count_from_mrna(other, "166"), "1.0")
        self.assertEqual(amount.tube_count_from_total("6486", "1410"), "4.6")
        self.assertEqual(amount.tube_count_from_total("27.6", "6"), "4.6")
        self.assertEqual(amount.tube_count_from_total("3.75", "1.25"), "3.0")
        self.assertEqual(amount.tube_count_from_total("0", "10"), "0.0")
        self.assertIsNone(amount.tube_count_from_total(None, "4.6"))
        self.assertIsNone(amount.tube_count_from_total("6", None))
        self.assertIsNone(amount.tube_count_from_total("", "1"))
        self.assertIsNone(amount.tube_count_from_total("x", "1"))
        self.assertIsNone(amount.tube_count_from_total("10", "0"))
        self.assertIsNone(amount.tube_count_from_total("-1", "2"))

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
        self.assertIsNone(weekly[0]["lipid"])
        for step in steps:
            if step["antigen_id"] == "A1" and step["date_actual"] == "2026-12-08":
                step["lipid_name"] = "ALC"
                step["other_component"] = "ATP"
        handed = drafts.weekly_drafts(
            projects, mice, antigens, steps, date(2026, 12, 7), with_handoff=True,
        )
        self.assertEqual(handed[0]["lipid"], "ALC")
        self.assertEqual(handed[0]["other_component"], "ATP")
        self.assertNotIn("concentration", weekly[0])
        self.assertEqual(weekly[0]["owner_name"], "李婉绮")
        blank_owner = drafts.weekly_drafts(
            [{"project_code": "P1", "experiment_id": "P101", "target_name": "VISTA", "owner": "  "}],
            mice, antigens, steps, date(2026, 12, 7),
        )
        self.assertIsNone(blank_owner[0]["owner_name"])
        mixed = drafts.weekly_drafts(
            [
                {"project_code": "P1", "experiment_id": "P101", "target_name": "VISTA", "owner": "李婉绮"},
                {"project_code": "P1", "experiment_id": "P102", "target_name": "VISTA", "owner": "杨静"},
            ],
            mice, antigens, steps, date(2026, 12, 7),
        )
        self.assertEqual(mixed[0]["owner_name"], "李婉绮")
        self.assertNotIn("experiment_id", mixed[0])

    def test_regular_drafts_skip_boost_stage(self):
        projects = [{"project_code": "P", "experiment_id": "E", "target_name": "T"}]
        mice = [{"experiment_id": "E", "group_id": "G1", "mouse_count": "4", "cage_position": "笼"}]
        antigens = [
            {"experiment_id": "E", "antigen_id": "A1", "antigen_name": "a-LNP", "antigen_type": "LNP", "species": "人"},
            {"experiment_id": "E", "antigen_id": "A2", "antigen_name": "b-LNP", "antigen_type": "LNP", "species": "猴"},
        ]
        steps = [
            {
                "experiment_id": "E", "group_id": "G1", "antigen_id": "A1",
                "antigen_dose": "1", "date_actual": "2026-12-08", "stage_name": "一免",
            },
            {
                "experiment_id": "E", "group_id": "G1", "antigen_id": "A2",
                "antigen_dose": "1", "date_actual": "2026-12-09", "stage_name": "冲击",
            },
        ]
        regular = drafts.regular_drafts(projects, mice, antigens, steps)
        self.assertEqual(len(regular), 1)
        self.assertEqual(regular[0]["order_kind"], "常规")
        self.assertEqual(regular[0]["species"], "人")
        only_boost = drafts.regular_drafts(
            projects, mice, antigens,
            [{
                "experiment_id": "E", "group_id": "G1", "antigen_id": "A2",
                "antigen_dose": "1", "date_actual": "2026-12-09", "stage_name": "冲击免疫",
            }],
        )
        self.assertEqual(only_boost, [])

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
        self.assertEqual({item["owner_name"] for item in weekly}, {None})

    def test_same_immunization_two_antigens_split_into_two_rows(self):
        projects = [{
            "id": 7, "project_code": "P", "experiment_id": "E", "target_name": "T", "owner": "李婉绮",
        }]
        mice = [
            {"experiment_id": "E", "group_id": "G1", "mouse_count": "10", "cage_position": "笼1"},
            {"experiment_id": "E", "group_id": "G2", "mouse_count": "4", "cage_position": "笼2"},
        ]
        antigens = [
            {"experiment_id": "E", "antigen_id": "1", "antigen_name": "A-LNP", "antigen_type": "LNP", "species": "人"},
            {"experiment_id": "E", "antigen_id": "2", "antigen_name": "B-LNP", "antigen_type": "LNP", "species": "猴"},
        ]
        together = [{
            "experiment_id": "E", "group_id": "G1", "antigen_id": "1,2",
            "antigen_dose": "2", "date_actual": "2026-12-08", "stage_name": "一免",
            "lipid_name": "ALC", "segment_choice": "S1",
        }]
        regular = drafts.regular_drafts(projects, mice, antigens, together)
        self.assertEqual(sorted(item["antigen_name"] for item in regular), ["A-LNP", "B-LNP"])
        self.assertEqual(
            sorted(item["source_key"] for item in regular),
            ["regular:P|A-LNP", "regular:P|B-LNP"],
        )
        self.assertEqual({item["single_amount"] for item in regular}, {"20"})
        self.assertEqual({item["species"] for item in regular}, {"人", "猴"})
        self.assertTrue(all("segment_choice" not in item for item in regular))
        weekly = drafts.weekly_drafts(projects, mice, antigens, together, date(2026, 12, 7))
        handed = drafts.weekly_drafts(
            projects, mice, antigens, together, date(2026, 12, 7), skip_boost=True, with_handoff=True,
        )
        self.assertEqual(len(weekly), 2)
        self.assertEqual(len(handed), 2)
        self.assertEqual({item["mouse_count"] for item in handed}, {"10"})
        self.assertEqual({item["single_amount"] for item in weekly}, {"20"})
        self.assertEqual({item["segment_choice"] for item in handed}, {"S1"})
        split_steps = [
            {
                "experiment_id": "E", "group_id": "G1", "antigen_id": "1",
                "antigen_dose": "2", "date_actual": "2026-12-08", "lipid_name": "ALC",
                "lnp_prep_volume": "1ul",
            },
            {
                "experiment_id": "E", "group_id": "G2", "antigen_id": "2",
                "antigen_dose": "3", "date_actual": "2026-12-08", "lipid_name": "SM102",
                "lnp_prep_volume": "2ul",
            },
        ]
        split = {item["antigen_name"]: item for item in drafts.regular_drafts(projects, mice, antigens, split_steps)}
        self.assertEqual(split["A-LNP"]["single_amount"], "20")
        self.assertEqual(split["B-LNP"]["single_amount"], "12")
        self.assertEqual(split["A-LNP"]["cage_position"], "笼1")
        self.assertEqual(split["B-LNP"]["cage_position"], "笼2")
        self.assertEqual(split["A-LNP"]["lipid"], "ALC")
        self.assertEqual(split["B-LNP"]["lipid"], "SM102")
        labels = drafts.project_step_labels(projects, antigens, split_steps)
        self.assertIsNone(labels[("code", "P")]["lnp_prep_volume"])
        self.assertEqual(labels[("code-antigen", "P", "A-LNP")]["lnp_prep_volume"], "1ul")
        self.assertEqual(labels[("code-antigen", "P", "B-LNP")]["lnp_prep_volume"], "2ul")
        same = drafts.regular_drafts(
            projects, mice[:1], antigens[:1],
            [
                {
                    "experiment_id": "E", "group_id": "G1", "antigen_id": "1",
                    "antigen_dose": "2", "date_actual": "2026-12-08", "lipid_name": "ALC",
                },
                {
                    "experiment_id": "E", "group_id": "G1", "antigen_id": "1",
                    "antigen_dose": "2", "date_actual": "2026-12-15", "lipid_name": "SM102",
                },
            ],
        )
        self.assertEqual(len(same), 1)
        self.assertEqual(same[0]["source_key"], "regular:P")
        self.assertEqual(same[0]["antigen_name"], "A-LNP")
        self.assertIsNone(same[0]["lipid"])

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

    def test_handoff_concentration_skips_boost_and_one_sided_text(self):
        projects = [{"project_code": "P1", "experiment_id": "E1", "target_name": "VISTA", "owner": "王五"}]
        mice = [
            {"experiment_id": "E1", "group_id": "G1", "mouse_count": "10", "cage_position": "笼1"},
            {"experiment_id": "E1", "group_id": "G2", "mouse_count": "4", "cage_position": "笼2"},
        ]
        antigens = [{
            "experiment_id": "E1", "antigen_id": "A1", "antigen_name": "h-LNP(SM102)",
            "antigen_type": "LNP", "species": "人",
        }]
        steps = [
            {
                "experiment_id": "E1", "group_id": "G1", "antigen_id": "A1",
                "antigen_dose": "10ug", "injection_volume": "100ul",
                "date_actual": "2026-12-08", "stage_name": "一免",
            },
            {
                "experiment_id": "E1", "group_id": "G1", "antigen_id": "A1",
                "antigen_dose": "9ug", "injection_volume": "100ul",
                "date_actual": "2026-12-09", "stage_name": "冲击免疫",
            },
            {
                "experiment_id": "E1", "group_id": "G1", "antigen_id": "A1",
                "antigen_dose": "1", "injection_volume": "1ul",
                "date_actual": "", "stage_name": "二免",
            },
        ]
        shown = drafts.weekly_drafts(
            projects, mice, antigens, steps, date(2026, 12, 7), skip_boost=True, with_handoff=True,
        )
        self.assertEqual(len(shown), 1)
        self.assertEqual(shown[0]["prepared_concentration"], "10ug/100ul")
        self.assertEqual(shown[0]["mouse_count"], "10")
        self.assertEqual(shown[0]["single_amount"], "100")
        self.assertNotIn("concentration", shown[0])
        plain = drafts.weekly_drafts(projects, mice, antigens, steps, date(2026, 12, 7))
        self.assertEqual(len(plain), 2)
        self.assertNotIn("prepared_concentration", plain[0])
        mixed = drafts.weekly_drafts(
            projects, mice, antigens,
            [
                {
                    "experiment_id": "E1", "group_id": "G1", "antigen_id": "A1",
                    "antigen_dose": "10ug", "injection_volume": "100ul", "date_actual": "2026-12-08",
                },
                {
                    "experiment_id": "E1", "group_id": "G2", "antigen_id": "A1",
                    "antigen_dose": "10ug", "injection_volume": "50ul", "date_actual": "2026-12-08",
                },
            ],
            date(2026, 12, 7), skip_boost=True, with_handoff=True,
        )
        self.assertIsNone(mixed[0]["prepared_concentration"])
        self.assertEqual(mixed[0]["mouse_count"], "14")
        dose_only = drafts.weekly_drafts(
            projects, mice[:1], antigens,
            [{
                "experiment_id": "E1", "group_id": "G1", "antigen_id": "A1",
                "antigen_dose": " 10ug ", "injection_volume": " ", "date_actual": "2026-12-08",
            }],
            date(2026, 12, 7), with_handoff=True,
        )
        self.assertEqual(dose_only[0]["prepared_concentration"], "10ug")
        volume_only = drafts.weekly_drafts(
            projects, mice[:1], antigens,
            [{
                "experiment_id": "E1", "group_id": "G1", "antigen_id": "A1",
                "antigen_dose": "", "injection_volume": "100ul", "date_actual": "2026-12-08",
            }],
            date(2026, 12, 7), with_handoff=True,
        )
        self.assertEqual(volume_only[0]["prepared_concentration"], "100ul")

    def test_handoff_project_id_follows_dosing_experiment(self):
        mice = [{"experiment_id": "E1", "group_id": "G1", "mouse_count": "4", "cage_position": "笼"}]
        antigens = [{
            "experiment_id": "E1", "antigen_id": "A1", "antigen_name": "h-LNP",
            "antigen_type": "LNP", "species": "人",
        }]
        steps = [{
            "experiment_id": "E1", "group_id": "G1", "antigen_id": "A1",
            "antigen_dose": "10ug", "injection_volume": "100ul", "date_actual": "2026-12-08",
        }]
        shown = drafts.weekly_drafts(
            [{"id": 9, "project_code": "P1", "experiment_id": "E1", "target_name": "T", "owner": "王五"}],
            mice, antigens, steps, date(2026, 12, 7), skip_boost=True, with_handoff=True,
        )
        self.assertEqual(shown[0]["project_id"], 9)
        plain = drafts.weekly_drafts(
            [{"id": 9, "project_code": "P1", "experiment_id": "E1", "target_name": "T"}],
            mice, antigens, steps, date(2026, 12, 7),
        )
        self.assertNotIn("project_id", plain[0])
        missing = drafts.weekly_drafts(
            [{"project_code": "P1", "experiment_id": "E1", "target_name": "T"}],
            mice, antigens, steps, date(2026, 12, 7), with_handoff=True,
        )
        self.assertEqual(len(missing), 1)
        self.assertNotIn("project_id", missing[0])
        duplicated = drafts.weekly_drafts(
            [
                {"id": 1, "project_code": "P1", "experiment_id": "E1", "target_name": "T"},
                {"id": 2, "project_code": "P1", "experiment_id": "E1", "target_name": "T"},
            ],
            mice, antigens, steps, date(2026, 12, 7), with_handoff=True,
        )
        self.assertEqual(len(duplicated), 1)
        self.assertNotIn("project_id", duplicated[0])
        projects = [
            {"id": 1, "project_code": "P1", "experiment_id": "E1", "target_name": "T"},
            {"id": 2, "project_code": "P1", "experiment_id": "E2", "target_name": "T"},
        ]
        mixed_mice = mice + [{"experiment_id": "E2", "group_id": "G1", "mouse_count": "4", "cage_position": "笼"}]
        e2_antigen = {
            "experiment_id": "E2", "antigen_id": "A1", "antigen_name": "h-LNP",
            "antigen_type": "LNP", "species": "人",
        }
        sibling = drafts.weekly_drafts(
            projects,
            mixed_mice,
            antigens + [e2_antigen],
            steps + [{
                "experiment_id": "E2", "group_id": "G1", "antigen_id": "A1",
                "antigen_dose": "10ug", "injection_volume": "100ul", "date_actual": "2026-12-20",
            }],
            date(2026, 12, 7), with_handoff=True,
        )
        self.assertEqual(len(sibling), 1)
        self.assertEqual(sibling[0]["project_id"], 1)
        mixed_steps = steps + [{
            "experiment_id": "E2", "group_id": "G1", "antigen_id": "A1",
            "antigen_dose": "10ug", "injection_volume": "100ul", "date_actual": "2026-12-08",
        }]
        same_name = drafts.weekly_drafts(
            projects, mixed_mice, antigens + [e2_antigen], mixed_steps,
            date(2026, 12, 7), with_handoff=True,
        )
        weekly = drafts.weekly_drafts(
            projects, mixed_mice, antigens + [e2_antigen], mixed_steps,
            date(2026, 12, 7),
        )
        self.assertEqual(len(weekly), 1)
        self.assertNotIn("project_id", weekly[0])
        self.assertEqual(len(same_name), 2)
        self.assertEqual(sorted(item["project_id"] for item in same_name), [1, 2])
        self.assertEqual({item["source_key"] for item in same_name}, {weekly[0]["source_key"]})
        self.assertEqual({item["single_amount"] for item in same_name}, {weekly[0]["single_amount"]})
        split = drafts.weekly_drafts(
            projects,
            mixed_mice,
            antigens + [{
                "experiment_id": "E2", "antigen_id": "A1", "antigen_name": "other-LNP",
                "antigen_type": "LNP", "species": "人",
            }],
            mixed_steps,
            date(2026, 12, 7), with_handoff=True,
        )
        self.assertEqual(sorted(item["project_id"] for item in split), [1, 2])

    def test_event_owner_follows_this_dosing_experiment(self):
        mice = [
            {"experiment_id": "E1", "group_id": "G1", "mouse_count": "4", "cage_position": "笼"},
            {"experiment_id": "E2", "group_id": "G1", "mouse_count": "4", "cage_position": "笼"},
        ]
        antigens = [
            {"experiment_id": "E1", "antigen_id": "A1", "antigen_name": "h-LNP", "antigen_type": "LNP", "species": "人"},
            {"experiment_id": "E2", "antigen_id": "A1", "antigen_name": "h-LNP", "antigen_type": "LNP", "species": "人"},
        ]
        step = {
            "experiment_id": "E1", "group_id": "G1", "antigen_id": "A1",
            "antigen_dose": "10ug", "injection_volume": "100ul", "date_actual": "2026-12-08",
        }
        projects = [
            {"id": 1, "project_code": "PAR2", "experiment_id": "E1", "target_name": "PAR2", "owner": "李婉绮"},
            {"id": 2, "project_code": "PAR2", "experiment_id": "E2", "target_name": "PAR2", "owner": "田鑫"},
        ]
        shown = drafts.weekly_drafts(
            projects, mice, antigens, [step], date(2026, 12, 7), with_handoff=True,
        )
        self.assertEqual(shown[0]["owner_name"], "李婉绮")
        self.assertEqual(shown[0]["project_id"], 1)
        self.assertNotIn("experiment_id", shown[0])
        both_days = drafts.weekly_drafts(
            projects, mice, antigens,
            [step, {**step, "experiment_id": "E2", "date_actual": "2026-12-09"}],
            date(2026, 12, 7), with_handoff=True,
        )
        by_id = {item["project_id"]: item["owner_name"] for item in both_days}
        self.assertEqual(by_id, {1: "李婉绮", 2: "田鑫"})
        same_day = drafts.weekly_drafts(
            projects, mice, antigens,
            [step, {**step, "experiment_id": "E2"}],
            date(2026, 12, 7), with_handoff=True,
        )
        self.assertEqual({item["owner_name"] for item in same_day}, {None})
        self.assertTrue(all("experiment_id" not in item for item in same_day))
        duplicated = drafts.weekly_drafts(
            [
                {"id": 1, "project_code": "P1", "experiment_id": "E1", "owner": "李婉绮"},
                {"id": 3, "project_code": "P1", "experiment_id": "E1", "owner": "王月"},
            ],
            mice[:1], antigens[:1], [step], date(2026, 12, 7), with_handoff=True,
        )
        self.assertIsNone(duplicated[0]["owner_name"])
        agreed = drafts.weekly_drafts(
            [
                {"id": 1, "project_code": "P1", "experiment_id": "E1", "owner": "李婉绮"},
                {"id": 3, "project_code": "P1", "experiment_id": "E1", "owner": " 李婉绮 "},
            ],
            mice[:1], antigens[:1], [step], date(2026, 12, 7),
        )
        self.assertEqual(agreed[0]["owner_name"], "李婉绮")

    def test_prep_volume_stays_out_of_concentration(self):
        step = {"antigen_dose": "10ug", "injection_volume": "100ul", "lnp_prep_volume": "999ul", "adjuvant_name": "—"}
        pairs = [(step, {"antigen_name": "h-LNP"})]
        self.assertEqual(amount.dosing_concentration(pairs), "10ug/100ul")
        self.assertEqual(amount.prep_volume_label(pairs), "999ul")
        self.assertEqual(amount.adjuvant_label(pairs), "无")
        self.assertEqual(step["adjuvant_name"], "—")
        mixed = [
            ({"lnp_prep_volume": "1ul", "adjuvant_name": "ADDAVAX"}, {}),
            ({"lnp_prep_volume": "2ul", "adjuvant_name": "CFA"}, {}),
        ]
        self.assertIsNone(amount.prep_volume_label(mixed))
        self.assertIsNone(amount.adjuvant_label(mixed))
        self.assertIsNone(amount.adjuvant_label([]))
        self.assertEqual(amount.adjuvant_label([({"adjuvant_name": " ADDAVAX "}, {})]), "ADDAVAX")
        named = [({"rna_kind": " mRNA-加尾 ", "antigen_dose": "10ug"}, {"antigen_name": "h-LNP(saRNA)"})]
        self.assertEqual(amount.filled_label(named, "rna_kind"), "mRNA-加尾")
        self.assertIsNone(amount.filled_label([({"rna_kind": ""}, {"antigen_name": "saRNA"})], "rna_kind"))
        mixed_rna = [({"rna_kind": "mRNA"}, {}), ({"rna_kind": "saRNA"}, {})]
        self.assertIsNone(amount.filled_label(mixed_rna, "rna_kind"))

    def test_default_week_rolls_to_next_monday_on_weekend(self):
        cases = (
            (date(2026, 12, 12), date(2026, 12, 14)),
            (date(2026, 12, 13), date(2026, 12, 14)),
            (date(2026, 12, 14), date(2026, 12, 14)),
            (date(2026, 12, 18), date(2026, 12, 14)),
            (date(2026, 12, 19), date(2026, 12, 21)),
        )
        for today, monday in cases:
            clock = datetime(today.year, today.month, today.day, 10, 0)
            with self.subTest(today=today.isoformat()):
                with patch("modules.molecular_cell.lnp.weekly_service.now_local", return_value=clock):
                    self.assertEqual(weekly_service._current_monday(), monday)
                    self.assertEqual(weekly_service.parse_week_start(None), monday)
                    self.assertEqual(weekly_service.parse_week_start(""), monday)
                    self.assertEqual(weekly_service.parse_week_start("   "), monday)
        self.assertEqual(amount.week_monday(date(2026, 12, 12)), date(2026, 12, 7))
        self.assertEqual(weekly_service.parse_week_start("2026-12-12"), date(2026, 12, 7))
        self.assertEqual(weekly_service.parse_week_start("2026-12-19"), date(2026, 12, 14))
        self.assertEqual(weekly_service.display_prep_volume("20/50"), "20ug/50ul")
        self.assertEqual(weekly_service.display_prep_volume(" 20 / 50 "), "20ug/50ul")
        self.assertEqual(weekly_service.display_prep_volume("20ug/50ul"), "20ug/50ul")
        self.assertEqual(weekly_service.display_prep_volume("20/50ul"), "20/50ul")
        self.assertEqual(weekly_service.display_prep_volume("200ul"), "200ul")
        self.assertIsNone(weekly_service.display_prep_volume("  "))
        self.assertIsNone(weekly_service.display_prep_volume(None))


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
            experiment_id="P101", group_id="G1", antigen_id="A1", antigen_dose="2.5",
            date_actual="2026-12-08", lipid_name="SM102+AA",
        ))
        self.db.add(SerumImmStep(
            experiment_id="P101", group_id="G2", antigen_id="A1", antigen_dose="3",
            date_actual="2026-12-08", lipid_name="SM102+AA",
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
        self.db.add(MolecularLnpOrder(
            lnp_order_id="LNP-OLD-BOOST", source_key="boost:DSC-1", order_kind="冲击",
            project_code="P1", species="人", status="未开始",
        ))
        self.db.add(MolecularLnpOrder(
            lnp_order_id="LNP-OLD-BLANK", source_key="boost:DSC-BLANK", order_kind="冲击",
            project_code="P9", species=None, status="未开始",
        ))
        self.db.add(DiscoveryWorkbench(
            discovery_id="DSC-NEW", project_code="P1", experiment_id="P101", target_name="VISTA",
            mouse_count=4, boost_antigen="再来一个LNP", status="待冲击", priority="正常",
        ))
        self.db.add(SerumImmAntigen(
            experiment_id="P101", antigen_id="A3", antigen_name="monkey-LNP",
            antigen_type="LNP", species="猴",
        ))
        self.db.add(SerumImmStep(
            experiment_id="P101", group_id="G1", antigen_id="A3", antigen_dose="1",
            date_actual="2026-12-09", stage_name="冲击免疫",
        ))
        self.db.commit()
        result = order_service.pull_from_scheme(self.db, created_by="杨静")
        self.assertEqual(result["created"], 1)
        regular = self.db.scalar(select(MolecularLnpOrder).where(MolecularLnpOrder.order_kind == "常规"))
        self.assertEqual(regular.single_amount, "37")
        self.assertEqual(regular.immune_times, 1)
        self.assertEqual(regular.species, "人")
        self.assertEqual(regular.cage_position, "笼A、笼B")
        self.assertIsNone(regular.concentration)
        self.assertIsNone(regular.owner_name)
        self.assertNotEqual(regular.single_amount, "9.9")
        boosts = self.db.scalars(select(MolecularLnpOrder).where(MolecularLnpOrder.order_kind == "冲击")).all()
        self.assertEqual({row.lnp_order_id for row in boosts}, {"LNP-OLD-BOOST", "LNP-OLD-BLANK"})
        kept = next(row for row in boosts if row.lnp_order_id == "LNP-OLD-BOOST")
        blank = next(row for row in boosts if row.lnp_order_id == "LNP-OLD-BLANK")
        self.assertEqual(kept.species, "人")
        self.assertIsNone(blank.species)
        self.assertIsNone(self.db.scalar(
            select(MolecularLnpOrder).where(MolecularLnpOrder.source_key == "boost:DSC-NEW")
        ))
        saved = order_service.save(self.db, {
            "id": regular.id,
            "concentration": "99",
            "owner_name": "不该写上",
            "single_amount": "40",
        })
        self.assertIsNone(saved["concentration"])
        self.assertIsNone(saved["owner_name"])
        self.assertEqual(saved["single_amount"], "40")

    def test_pull_splits_two_antigens_and_leaves_stored_source_keys(self):
        self.db.add(SerumImmProject(
            experiment_id="E-TWO", project_code="P-TWO", target_name="CD3", owner="李婉绮",
        ))
        self.db.add(SerumImmMouse(experiment_id="E-TWO", group_id="G1", mouse_count="10", cage_position="笼1"))
        self.db.add(SerumImmAntigen(
            experiment_id="E-TWO", antigen_id="1", antigen_name="A-LNP", antigen_type="LNP", species="人",
        ))
        self.db.add(SerumImmAntigen(
            experiment_id="E-TWO", antigen_id="2", antigen_name="B-LNP", antigen_type="LNP", species="人",
        ))
        self.db.add(SerumImmStep(
            experiment_id="E-TWO", group_id="G1", antigen_id="1,2", antigen_dose="2",
            date_actual="2026-12-08", stage_name="一免", lipid_name="ALC",
        ))
        old = MolecularLnpOrder(
            lnp_order_id="LNP-OLD-MERGED", source_key="regular:P-TWO", order_kind="常规",
            project_code="P-TWO", target_name="CD3", antigen_name="A-LNP、B-LNP",
            single_amount="旧", species="人、猴", status="未开始",
        )
        kept = MolecularLnpWeekly(
            source_key="2026-12-07|P-TWO|2026-12-08|A-LNP",
            week_start=date(2026, 12, 7),
            project_code="P-TWO",
            target_name="CD3",
            species="人",
            antigen_name="A-LNP",
            single_amount="旧量",
            lipid="旧脂",
            status="已确认",
            qc_encapsulation="包",
            remark="注",
        )
        other = MolecularLnpWeekly(
            source_key="2026-12-07|P-TWO|2026-12-08|B-LNP",
            week_start=date(2026, 12, 7),
            project_code="P-TWO",
            target_name="CD3",
            species="人",
            antigen_name="B-LNP",
            single_amount="另一旧量",
            lipid="另一旧脂",
            status="已确认",
        )
        self.db.add_all([old, kept, other])
        self.db.commit()
        result = order_service.pull_from_scheme(self.db, created_by="测试")
        self.assertEqual((result["created"], result["updated"]), (2, 0))
        self.db.refresh(old)
        self.assertEqual(old.source_key, "regular:P-TWO")
        self.assertEqual(old.antigen_name, "A-LNP、B-LNP")
        self.assertEqual(old.single_amount, "旧")
        created = self.db.scalars(
            select(MolecularLnpOrder).where(
                MolecularLnpOrder.project_code == "P-TWO",
                MolecularLnpOrder.id != old.id,
            )
        ).all()
        by_name = {row.antigen_name: row for row in created}
        self.assertEqual(sorted(by_name), ["A-LNP", "B-LNP"])
        self.assertEqual(by_name["A-LNP"].source_key, "regular:P-TWO|A-LNP")
        self.assertEqual(by_name["B-LNP"].source_key, "regular:P-TWO|B-LNP")
        self.assertEqual({row.single_amount for row in created}, {"20"})
        by_name["A-LNP"].lipid = "ALC"
        by_name["A-LNP"].other_component = "ATP"
        by_name["B-LNP"].lipid = "SM102"
        by_name["B-LNP"].other_component = "AA氨基酸"
        self.db.commit()
        weekly_service.generate_week(self.db, date(2026, 12, 7))
        self.db.refresh(kept)
        self.db.refresh(other)
        self.assertEqual(kept.source_key, "2026-12-07|P-TWO|2026-12-08|A-LNP")
        self.assertEqual(kept.single_amount, "旧量")
        self.assertEqual(kept.lipid, "旧脂")
        self.assertEqual(kept.status, "已确认")
        self.assertEqual(kept.qc_encapsulation, "包")
        self.assertEqual(kept.remark, "注")
        self.assertEqual(other.single_amount, "另一旧量")
        self.assertEqual(other.lipid, "另一旧脂")
        listed = handoff.list_handoff(self.db, "2026-12-07", viewer="李婉绮")
        rows = [item for item in listed["items"] if item["project_code"] == "P-TWO"]
        self.assertEqual(sorted(item["source_key"] for item in rows), [
            "2026-12-07|P-TWO|2026-12-08|A-LNP",
            "2026-12-07|P-TWO|2026-12-08|B-LNP",
        ])
        self.assertEqual({item["single_amount"] for item in rows}, {"20"})
        weekly = weekly_service.get_list(self.db, {"week_start": "2026-12-07", "limit": 20}, viewer="别人")
        shown = {item["antigen_name"]: item for item in weekly["items"] if item["project_code"] == "P-TWO"}
        self.assertEqual(shown["A-LNP"]["lipid"], "ALC")
        self.assertEqual(shown["A-LNP"]["other_component"], "ATP")
        self.assertEqual(shown["B-LNP"]["lipid"], "SM102")
        self.assertEqual(shown["B-LNP"]["other_component"], "AA氨基酸")
        self.assertEqual(shown["A-LNP"]["single_amount"], "旧量")

    def test_remarks_keep_breaks_reject_overlong_and_survive_refresh(self):
        created = order_service.save(self.db, {"project_code": "P9", "remark": "甲\n乙"})
        self.assertEqual(created["remark"], "甲\n乙")
        with self.assertRaisesRegex(ForbiddenError, "没有权限修改备注"):
            order_service.save(
                self.db,
                {"id": created["id"], "remark": "不行", "project_code": "被改"},
                can_manage_remark=False,
            )
        self.db.rollback()
        denied = self.db.get(MolecularLnpOrder, created["id"])
        self.assertEqual(denied.remark, "甲\n乙")
        self.assertEqual(denied.project_code, "P9")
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
        weekly = _seed_open_weekly(self.db)
        weekly.concentration = "10ug/100ul"
        self.db.commit()
        with self.assertRaisesRegex(ForbiddenError, "没有权限修改备注"):
            weekly_service.save_remark(self.db, {"id": weekly.id, "remark": "不行"}, can_manage_remark=False)
        self.db.rollback()
        self.db.refresh(weekly)
        self.assertIsNone(weekly.remark)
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
        weekly_service.confirm(self.db, {"id": weekly.id}, confirmed_by="李婉绮")
        after = weekly_service.save_remark(self.db, {"id": weekly.id, "remark": "确认后\n还能改"})
        self.assertEqual(after["status"], "已确认")
        self.assertEqual(after["confirmed_by"], "李婉绮")
        self.assertEqual(after["remark"], "确认后\n还能改")
        self.assertEqual(after["concentration"], weekly.concentration)
        with self.assertRaisesRegex(ForbiddenError, "没有权限修改备注"):
            weekly_routes.save_remark(
                weekly_routes.RemarkRequest(id=weekly.id, remark="路由不行"),
                self.db,
                _user(["molecular.page.lnp_weekly"]),
            )
        self.db.rollback()
        self.db.refresh(weekly)
        self.assertEqual(weekly.remark, "确认后\n还能改")
        routed = weekly_routes.save_remark(
            weekly_routes.RemarkRequest(id=weekly.id, remark="路由可以"),
            self.db,
            _user(["molecular.lnp.manage"]),
        )
        self.assertEqual(routed["data"]["remark"], "路由可以")
        self.assertEqual(routed["data"]["status"], "已确认")

    def test_stock_remark_keeps_breaks_and_only_managers_write(self):
        created = library_service.save(self.db, {
            "target_name": "VISTA", "batch_no": "B-RM", "species": "人", "remark": "甲\n乙",
        })
        self.assertEqual(created["remark"], "甲\n乙")
        self.assertIsNone(created["tube_count"])
        with self.assertRaisesRegex(ForbiddenError, "没有权限修改备注"):
            library_service.save(
                self.db,
                {"id": created["id"], "remark": "不行", "species": "鼠"},
                can_manage_remark=False,
            )
        self.db.rollback()
        denied = self.db.get(MolecularMrnaStock, created["id"])
        self.assertEqual(denied.remark, "甲\n乙")
        self.assertEqual(denied.species, "人")
        same = library_service.save(
            self.db,
            {"id": created["id"], "remark": "甲\n乙", "species": "猴"},
            can_manage_remark=False,
        )
        self.assertEqual(same["remark"], "甲\n乙")
        self.assertEqual(same["species"], "猴")
        only = library_service.save(self.db, {"id": created["id"], "remark": "只改\n备注"})
        self.assertEqual(only["remark"], "只改\n备注")
        self.assertEqual(only["species"], "猴")
        self.assertIsNone(only["tube_count"])
        blank = library_service.save(self.db, {"id": created["id"], "remark": " \n "})
        self.assertIsNone(blank["remark"])
        with self.assertRaisesRegex(ValueError, "1000"):
            library_service.save(self.db, {"id": created["id"], "remark": "备" * 1001, "species": "狗"})
        self.db.rollback()
        fresh = self.db.get(MolecularMrnaStock, created["id"])
        self.assertIsNone(fresh.remark)
        self.assertEqual(fresh.species, "猴")
        empty = library_service.save(self.db, {"target_name": "PD1", "batch_no": "B-RM2"})
        self.assertIsNone(empty["remark"])
        self.assertNotIn("备注", library_service.STOCK_HEADERS)
        self.assertNotIn("备注", library_service.STOCK_EXPORT_HEADERS)
        self.assertNotIn("remark", [key for key, _label in weekly_service.EXPORT_COLUMNS])

        actor = SimpleNamespace(display_name="测试员")
        blocked_users = (
            _user(["molecular.page.mrna_library", "molecular.mrna_library.edit"]),
            _user(["molecular.lnp.manage"], is_superuser=True),
            _user(["molecular.lnp_weekly.manage"]),
        )
        for blocked in blocked_users:
            with self.assertRaisesRegex(ForbiddenError, "没有权限修改备注"):
                library_routes.save_stock(
                    library_routes.SaveRequest.model_validate({
                        "id": created["id"], "remark": "路由不行", "species": "猫",
                    }),
                    self.db,
                    actor,
                    blocked,
                )
            self.db.rollback()
        self.db.refresh(fresh)
        self.assertIsNone(fresh.remark)
        self.assertEqual(fresh.species, "猴")
        for allowed in (
            _user(["molecular.page.mrna_library"], job_no="BJ1404"),
            _user(["molecular.lnp.manage"]),
        ):
            routed = library_routes.save_stock(
                library_routes.SaveRequest.model_validate({"id": created["id"], "remark": "可\n改"}),
                self.db,
                actor,
                allowed,
            )
            self.assertEqual(routed["data"]["remark"], "可\n改")
            self.assertEqual(routed["data"]["species"], "猴")

    def test_location_inserts_only_a_larger_gap_and_warns_under_600(self):
        first = library_service.save(self.db, {
            "target_name": "VISTA", "batch_no": "B1", "locations": ["1-1-1-A1"],
            "conc": "100000", "inbound_total": "600",
            "tube_volume": "6", "tube_count": "1",
        })
        self.assertEqual(first["locations"], ["1-1-1-A1"])
        self.assertEqual(first["inbound_total"], "600.0")
        self.assertEqual(first["conc"], "100000.0")
        self.assertIsNone(first["tube_volume"])
        self.assertIsNone(first["tube_count"])
        self.assertFalse(first["stock_alert"])
        library_service.save(self.db, {
            "target_name": "PD1", "batch_no": "B1", "locations": ["1-1-1-A5"],
        })
        _seed_stock_order(
            self.db, code="P-GAP", target="KLK5", species="人", segment="",
            lipid="SM102", single_amount="43.6", order_no="LNP-GAP",
        )
        placed = library_service.save(self.db, {
            "project_code": "P-GAP", "target_name": "KLK5", "species": "人",
            "batch_no": "B9", "conc": "100", "inbound_total": "500", "tube_count": "9",
        })
        self.assertEqual(placed["locations"], ["1-1-1-A2", "1-1-1-A3"])
        self.assertEqual(placed["tube_count"], "2.0")
        self.assertEqual(placed["tube_volume"], "2500.0")
        self.assertEqual(placed["stock_total"], "500.0")
        self.assertTrue(placed["stock_alert"])
        with self.assertRaisesRegex(ValueError, "同一条库存"):
            library_service.save(self.db, {"target_name": "VISTA", "batch_no": "B1", "tube_count": "1"})
        low = self.db.get(MolecularMrnaStock, placed["id"])
        request = library_service.submit_checkout(self.db, {"stock_id": low.id, "quantity": "1"})
        reviewed = library_service.review_checkout(self.db, {"id": request["id"], "decision": "已通过"})
        self.assertEqual(reviewed["status"], "已通过")
        refreshed = library_service.serialize_stock(self.db.get(MolecularMrnaStock, low.id))
        self.assertEqual(refreshed["stock_total"], "499.0")
        self.assertTrue(refreshed["stock_alert"])
        held = library_service.save(self.db, {
            "id": first["id"],
            "species": "人",
        })
        self.assertEqual(held["locations"], ["1-1-1-A1"])
        self.assertEqual(held["inbound_total"], "600.0")
        self.assertEqual(held["species"], "人")
        cleared = library_service.save(self.db, {"id": first["id"], "conc": ""})
        self.assertEqual(cleared["inbound_total"], "600.0")
        self.assertIsNone(cleared["conc"])
        self.assertFalse(cleared["stock_alert"])
        self.assertEqual(cleared["locations"], ["1-1-1-A1"])

    @mock_download_drm
    def test_fractional_tubes_take_extra_slots_without_rounding_the_total(self):
        _seed_stock_order(
            self.db, code="P46", target="VISTA", species="人", segment="1-100",
            lipid="SM102", single_amount="0", order_no="LNP-P46",
        )
        saved = library_service.save(self.db, {
            "library_no": "M46",
            "project_code": "P46",
            "target_name": "VISTA",
            "species": "人",
            "segment": "1-100",
            "batch_no": "B46",
            "order_qty": "12",
            "conc": "100",
            "inbound_total": "648.6",
            "tube_volume": "50",
            "tube_count": "9",
        })
        self.assertEqual(saved["locations"], ["1-1-1-A1", "1-1-1-A2", "1-1-1-A3", "1-1-1-A4", "1-1-1-A5"])
        self.assertEqual(saved["tube_count"], "4.6")
        self.assertEqual(saved["inbound_total"], "648.6")
        self.assertEqual(saved["stock_total"], "648.6")
        self.assertEqual(saved["conc"], "100.0")
        self.assertEqual(saved["tube_volume"], "1410.0")
        self.assertIsNone(saved["total_volume"])
        self.assertIn("total_volume", MolecularMrnaStock.__table__.columns)
        legacy = MolecularMrnaStock(
            target_name="OLD",
            batch_no="B1",
            locations=["1-1-1-C1", "1-1-1-C2"],
            conc="100",
            tube_volume="6",
            tube_count="4.6",
            inbound_total="2760",
        )
        self.db.add(legacy)
        self.db.commit()
        library_service.get_list(self.db, {})
        self.db.refresh(legacy)
        self.assertEqual(legacy.tube_volume, "6")
        self.assertEqual(legacy.tube_count, "4.6")
        self.assertEqual(legacy.inbound_total, "2760")
        self.assertIsNone(legacy.total_volume)
        held = library_service.save(self.db, {"id": legacy.id, "species": "鼠"})
        self.assertEqual(held["locations"], ["1-1-1-C1", "1-1-1-C2"])
        self.assertEqual(held["inbound_total"], "2760.0")
        self.db.refresh(legacy)
        self.assertEqual(list(legacy.locations), ["1-1-1-C1", "1-1-1-C2"])
        self.assertEqual(legacy.inbound_total, "2760")
        self.assertEqual(legacy.tube_volume, "6")
        self.assertEqual(legacy.tube_count, "4.6")
        self.assertIsNone(legacy.total_volume)
        exported = library_service.export_stocks(self.db, {"ids": [saved["id"], legacy.id]})
        book = load_workbook(io.BytesIO(unpack_download(exported.body)))
        header = [cell.value for cell in next(book.active.iter_rows(max_row=1))]
        self.assertEqual(header, [
            "库编号", "靶点名称", "种属", "区段", "批号", "库存位置", "入库浓度", "管数", "总体积", "下单量", "靶点", "种属", "建库编号",
        ])
        body = list(book.active.iter_rows(min_row=2, values_only=True))
        self.assertEqual(len(body), 7)
        self.assertEqual([row[5] for row in body[:5]], saved["locations"])
        self.assertTrue(all(
            row[7] == "4.6" and row[6] == "100.0" and row[8] is None and row[9] == "12"
            for row in body[:5]
        ))
        self.assertTrue(all(row[10] == "VISTA" and row[11] == "人" and row[12] == "M46" for row in body[:5]))
        self.assertEqual([row[5] for row in body[5:]], ["1-1-1-C1", "1-1-1-C2"])
        self.assertEqual(body[5][6], "100.0")
        self.assertEqual(body[5][7], "4.6")
        self.assertIsNone(body[5][8])
        with self.assertRaisesRegex(ValueError, "还没有库位置"):
            library_service.export_stocks(self.db, {"ids": [library_service.save(self.db, {
                "target_name": "EMPTY", "batch_no": "B0",
            })["id"]]})
        partial = library_service.save(self.db, {
            "project_code": "P46", "target_name": "VISTA", "species": "人",
            "segment": "1-100", "batch_no": "B-CONC", "conc": "100",
        })
        self.assertEqual(partial["tube_volume"], "1410.0")
        self.assertIsNone(partial["tube_count"])
        self.assertIsNone(partial["total_volume"])
        self.assertEqual(partial["locations"], [])
        counted = library_service.save(self.db, {"id": partial["id"], "inbound_total": "141"})
        self.assertEqual(counted["tube_count"], "1.0")
        self.assertEqual(counted["inbound_total"], "141.0")
        self.assertEqual(len(counted["locations"]), 1)
        self.db.add(MolecularLnpOrder(
            lnp_order_id="LNP-P46-B", order_kind="常规", status="未开始",
            project_code="P46", target_name="VISTA", species="人",
            source_key="regular:P46",
            lipid="ALC", single_amount="10",
        ))
        self.db.commit()
        ambiguous = library_service.save(self.db, {
            "project_code": "P46", "target_name": "VISTA", "species": "人",
            "segment": "1-100", "batch_no": "B-MANY",
            "conc": "100", "inbound_total": "141",
        })
        self.assertEqual(ambiguous["inbound_total"], "141.0")
        self.assertIsNone(ambiguous["tube_volume"])
        self.assertIsNone(ambiguous["tube_count"])
        self.assertIsNone(ambiguous["total_volume"])
        self.assertEqual(ambiguous["locations"], [])

    def test_hand_filled_total_volume_divides_tube_count_and_keeps_inbound(self):
        _seed_stock_order(
            self.db, code="PVOL", target="VISTA", species="人", segment="1-100",
            lipid="SM102", single_amount="0", order_no="LNP-PVOL",
        )
        saved = library_service.save(self.db, {
            "project_code": "PVOL", "target_name": "VISTA", "species": "人",
            "segment": "1-100", "batch_no": "BV",
            "conc": "100", "inbound_total": "648.6", "total_volume": "2820",
        })
        self.assertEqual(saved["tube_volume"], "1410.0")
        self.assertEqual(saved["tube_count"], "2.0")
        self.assertEqual(saved["total_volume"], "2820.0")
        self.assertEqual(saved["inbound_total"], "282.0")
        self.assertEqual(saved["outbound_total"], "0.0")
        self.assertEqual(len(saved["locations"]), 2)
        row = self.db.get(MolecularMrnaStock, saved["id"])
        self.assertEqual(row.total_volume, "2820")
        self.assertEqual(row.inbound_total, "282.0")
        library_service.get_list(self.db, {})
        self.db.refresh(row)
        self.assertEqual(row.total_volume, "2820")
        self.assertEqual(row.tube_count, "2.0")
        self.assertEqual(row.inbound_total, "282.0")

        denser = library_service.save(self.db, {"id": saved["id"], "conc": "200"})
        self.assertEqual(denser["tube_volume"], "705.0")
        self.assertEqual(denser["tube_count"], "4.0")
        self.assertEqual(denser["total_volume"], "2820.0")
        self.assertEqual(denser["inbound_total"], "564.0")
        self.assertEqual(len(denser["locations"]), 4)

        lost_volume = library_service.save(self.db, {"id": saved["id"], "conc": ""})
        self.assertEqual(lost_volume["tube_volume"], "705.0")
        self.assertEqual(lost_volume["tube_count"], "4.0")
        self.assertEqual(lost_volume["total_volume"], "2820.0")
        self.assertEqual(lost_volume["inbound_total"], "564.0")
        self.assertEqual(len(lost_volume["locations"]), 4)

        cleared = library_service.save(self.db, {"id": saved["id"], "total_volume": ""})
        self.assertIsNone(cleared["total_volume"])
        self.assertEqual(cleared["tube_count"], "4.0")
        self.assertEqual(cleared["inbound_total"], "564.0")
        self.assertEqual(len(cleared["locations"]), 4)
        recounted = library_service.save(self.db, {
            "id": saved["id"], "conc": "100", "inbound_total": "141",
        })
        self.assertIsNone(recounted["total_volume"])
        self.assertEqual(recounted["tube_volume"], "1410.0")
        self.assertEqual(recounted["tube_count"], "1.0")
        self.assertEqual(recounted["inbound_total"], "141.0")

        orphan = MolecularMrnaStock(
            target_name="CD19", batch_no="B0", tube_volume="40", tube_count="1",
            locations=["1-1-1-B1"], inbound_total="80",
        )
        self.db.add(orphan)
        self.db.commit()
        divided = library_service.save(self.db, {"id": orphan.id, "total_volume": "100"})
        self.assertEqual(divided["tube_count"], "2.5")
        self.assertEqual(divided["tube_volume"], "40.0")
        self.assertEqual(divided["total_volume"], "100.0")
        self.assertEqual(divided["inbound_total"], "80.0")
        self.assertEqual(len(divided["locations"]), 3)
        zero = library_service.save(self.db, {"id": orphan.id, "total_volume": "0"})
        self.assertEqual(zero["tube_count"], "0.0")
        self.assertEqual(zero["total_volume"], "0.0")
        self.assertEqual(len(zero["locations"]), 3)
        held = library_service.save(self.db, {"id": orphan.id, "species": "鼠"})
        self.assertEqual(held["tube_count"], "0.0")
        self.assertEqual(held["total_volume"], "0.0")
        self.assertEqual(held["species"], "鼠")
        with self.assertRaisesRegex(ValueError, "总体积"):
            library_service.save(self.db, {"id": orphan.id, "total_volume": "-1"})
        self.db.refresh(orphan)
        self.assertEqual(orphan.total_volume, "0")
        self.assertEqual(orphan.tube_count, "0.0")

        imported = library_service.import_stocks(self.db, _xlsx(
            ["项目编号", "靶点名称", "种属", "区段", "批号", "入库浓度", "入库总量", "总体积", "下单量"],
            [["PVOL", "VISTA", "人", "1-100", "BI", "100", "648.6", "4230", ""]],
        ), "in.xlsx", created_by="杨静")
        self.assertEqual(imported["created"], 1)
        self.assertEqual(imported["failed"], [])
        brought = self.db.scalar(select(MolecularMrnaStock).where(MolecularMrnaStock.batch_no == "BI"))
        self.assertEqual(brought.total_volume, "4230")
        self.assertEqual(brought.tube_count, "3.0")
        self.assertEqual(brought.inbound_total, "423.0")
        old = library_service.import_stocks(self.db, _xlsx(
            ["项目编号", "靶点名称", "种属", "区段", "批号", "入库浓度", "入库总量", "下单量"],
            [["PVOL", "VISTA", "人", "1-100", "BOLD", "100", "282", ""]],
        ), "old.xlsx", created_by="杨静")
        self.assertEqual(old["created"], 1)
        self.assertEqual(old["failed"], [])
        legacy = self.db.scalar(select(MolecularMrnaStock).where(MolecularMrnaStock.batch_no == "BOLD"))
        self.assertIsNone(legacy.total_volume)
        self.assertEqual(legacy.tube_count, "2.0")
        self.assertEqual(legacy.inbound_total, "282")
        bad = library_service.import_stocks(self.db, _xlsx(
            ["项目编号", "靶点名称", "种属", "区段", "批号", "入库浓度", "入库总量", "总体积", "下单量"],
            [["PVOL", "VISTA", "人", "1-100", "BBAD", "100", "282", "很多", ""]],
        ), "bad.xlsx", created_by="杨静")
        self.assertEqual(bad["created"], 0)
        self.assertIn("总体积", bad["failed"][0]["reason"])

    def test_weekly_confirm_locks_and_keeps_blanks(self):
        self._scheme()
        for step in self.db.scalars(select(SerumImmStep).where(SerumImmStep.experiment_id == "P101")).all():
            if step.antigen_id == "A1":
                step.rna_kind = "mRNA"
                step.segment_choice = "S1"
        self.db.commit()
        library_service.save(self.db, {
            "project_code": "P1", "target_name": "VISTA", "species": "人", "segment": "S1",
            "mrna_category": "mRNA", "batch_no": "B1", "conc": "10", "inbound_total": "400",
            "locations": ["1-1-1-A1", "1-1-1-A2"],
        })
        created = weekly_service.generate_week(self.db, date(2026, 12, 7))
        self.assertEqual(created["created"], 0)
        self.assertIsNone(self.db.scalar(select(MolecularLnpWeekly)))
        saved = handoff.confirm_handoff(self.db, P1_WEEK_KEY, "2026-12-07", actor="李婉绮")
        row = self.db.scalar(select(MolecularLnpWeekly))
        self.assertEqual(saved["status"], "已确认")
        self.assertEqual(row.single_amount, "37")
        self.assertEqual(row.lipid, "SM102+AA")
        self.assertEqual(row.cage_position, "笼A、笼B")
        self.assertEqual(row.stock_location, "1-1-1-A1、1-1-1-A2")
        self.assertIsNone(row.concentration)
        self.assertEqual(row.owner_name, "李婉绮")
        self.assertIsNone(row.qc_encapsulation)
        self.assertIsNone(row.qc_concentration)
        self.assertIsNone(row.qc_particle_size)
        row.qc_encapsulation = "1"
        row.qc_concentration = "2"
        row.qc_particle_size = "3"
        row.remark = "备注"
        self.db.commit()
        self.db.execute(update(SerumImmStep).where(SerumImmStep.group_id == "G1").values(antigen_dose="100"))
        self.db.commit()
        again = weekly_service.generate_week(self.db, date(2026, 12, 7))
        self.assertEqual(again["unchanged"], 1)
        held = handoff.confirm_handoff(self.db, P1_WEEK_KEY, "2026-12-07", actor="李婉绮")
        self.db.refresh(row)
        self.assertEqual(row.single_amount, "37")
        self.assertEqual(row.lipid, "SM102+AA")
        self.assertEqual(held["qc_encapsulation"], "1")
        self.assertEqual(row.qc_concentration, "2")
        self.assertEqual(row.qc_particle_size, "3")
        self.assertEqual(row.remark, "备注")
        self.assertIsNone(row.concentration)
        self.assertEqual(row.status, "已确认")
        with self.assertRaisesRegex(ValueError, "不能再改"):
            weekly_service.confirm(self.db, {"id": row.id})

    def test_reject_reopens_the_same_row_for_handoff(self):
        self._scheme()
        saved = handoff.confirm_handoff(self.db, P1_WEEK_KEY, "2026-12-07", actor="李婉绮")
        row = self.db.get(MolecularLnpWeekly, saved["id"])
        row.qc_encapsulation = "1"
        row.qc_concentration = "2"
        row.qc_particle_size = "3"
        row.remark = "备注"
        row.concentration = "留着"
        row.exported_on = date(2026, 12, 13)
        neighbor = MolecularLnpWeekly(
            source_key="2026-12-07|P9|keep",
            week_start=date(2026, 12, 7),
            project_code="P9",
            dose_date=date(2026, 12, 9),
            status="已确认",
            confirmed_by="别人",
            confirmed_at=datetime(2026, 12, 13, 8, 0, 0),
            concentration="邻",
        )
        pending = MolecularLnpWeekly(
            source_key="2026-12-07|P8|open",
            week_start=date(2026, 12, 7),
            project_code="P8",
            status="待确认",
            concentration="待",
        )
        self.db.add_all([neighbor, pending])
        self.db.commit()
        row_id = row.id
        with self.assertRaises(ForbiddenError):
            weekly_service.reject_row(self.db, row_id, job_no="BJ0289")
        self.db.refresh(row)
        self.assertEqual(row.status, "已确认")
        rejected = weekly_service.reject_row(self.db, row_id, job_no="BJ1308")
        self.assertEqual(rejected["id"], row_id)
        self.assertEqual(rejected["status"], "待确认")
        self.assertIsNone(rejected["confirmed_by"])
        self.assertIsNone(rejected["confirmed_at"])
        self.assertEqual(rejected["concentration"], "留着")
        self.assertEqual(rejected["qc_concentration"], "2")
        self.db.refresh(row)
        self.assertEqual(row.qc_encapsulation, "1")
        self.assertEqual(row.qc_particle_size, "3")
        self.assertEqual(row.remark, "备注")
        self.assertEqual(row.exported_on, date(2026, 12, 13))
        self.assertEqual(row.single_amount, "37")
        same = list(self.db.scalars(select(MolecularLnpWeekly).where(MolecularLnpWeekly.source_key == P1_WEEK_KEY)))
        self.assertEqual([item.id for item in same], [row_id])
        listed = handoff.list_handoff(self.db, "2026-12-07", viewer="李婉绮")
        item = next(entry for entry in listed["items"] if entry["source_key"] == P1_WEEK_KEY)
        self.assertFalse(item["confirmed"])
        self.assertTrue(item["can_confirm"])
        hidden = weekly_service.get_list(self.db, {"week_start": "2026-12-07", "limit": 50}, viewer="别人")
        self.assertEqual([entry["project_code"] for entry in hidden["items"]], ["P9"])
        self.db.refresh(neighbor)
        self.assertEqual(neighbor.status, "已确认")
        self.assertEqual(neighbor.confirmed_by, "别人")
        self.assertEqual(neighbor.concentration, "邻")
        with self.assertRaisesRegex(ValueError, "不用驳回"):
            weekly_service.reject_row(self.db, pending.id, job_no="BJ1404")
        self.db.refresh(pending)
        self.assertEqual(pending.status, "待确认")
        self.assertEqual(pending.concentration, "待")
        self.db.add(MolecularLnpOrder(
            lnp_order_id="LNP-P1-RELIPID", source_key="regular:P1", order_kind="常规",
            project_code="P1", target_name="VISTA", antigen_name="hMLCmRNA-LNP(SM102+AA)",
            single_amount="37", species="人", status="未开始", lipid="驳回后新脂",
        ))
        self.db.commit()
        again = handoff.confirm_handoff(self.db, P1_WEEK_KEY, "2026-12-07", actor="李婉绮")
        self.assertEqual(again["id"], row_id)
        self.assertEqual(again["status"], "已确认")
        self.assertEqual(again["confirmed_by"], "李婉绮")
        self.assertIsNotNone(again["confirmed_at"])
        self.db.refresh(row)
        self.assertEqual(row.lipid, "SM102+AA")
        reopened = list(self.db.scalars(select(MolecularLnpWeekly).where(MolecularLnpWeekly.source_key == P1_WEEK_KEY)))
        self.assertEqual([item.id for item in reopened], [row_id])
        self.db.refresh(row)
        self.assertEqual(row.qc_encapsulation, "1")
        self.assertEqual(row.remark, "备注")
        self.assertEqual(row.exported_on, date(2026, 12, 13))
        added = handoff.add_manual(self.db, {
            "week_start": "2026-12-07",
            "order_kind": "常规",
            "project_code": "P-MAN",
            "single_amount": "3",
        }, actor="李婉绮")
        manual = handoff.confirm_handoff(self.db, added["source_key"], "2026-12-07", actor="李婉绮")
        weekly_service.reject_row(self.db, manual["id"], job_no="BJ2300")
        manual_again = handoff.confirm_handoff(self.db, added["source_key"], "2026-12-07", actor="李婉绮")
        self.assertEqual(manual_again["id"], manual["id"])
        self.assertEqual(manual_again["status"], "已确认")
        self.assertEqual(manual_again["project_code"], "P-MAN")
        manuals = list(self.db.scalars(
            select(MolecularLnpWeekly).where(MolecularLnpWeekly.source_key == added["source_key"])
        ))
        self.assertEqual(len(manuals), 1)

    def test_handoff_delete_and_restore_keeps_row_off_weekly(self):
        self._scheme()
        self.db.add(SerumImmProject(experiment_id="E-OTHER", project_code="P-OTHER", target_name="PD1", owner="王五"))
        self.db.add(SerumImmMouse(experiment_id="E-OTHER", group_id="G1", mouse_count="4", cage_position="笼乙"))
        self.db.add(SerumImmAntigen(
            experiment_id="E-OTHER", antigen_id="A1", antigen_name="x-LNP", antigen_type="LNP", species="鼠",
        ))
        self.db.add(SerumImmStep(
            experiment_id="E-OTHER", group_id="G1", antigen_id="A1", stage_name="一免",
            antigen_dose="2ug", injection_volume="50ul", date_actual="2026-12-10",
        ))
        self.db.add(MolecularLnpOrder(
            lnp_order_id="LNP-P1-DEL", source_key="regular:P1", order_kind="常规",
            project_code="P1", target_name="VISTA", antigen_name="hMLCmRNA-LNP(SM102+AA)",
            single_amount="37", species="人", status="未开始", lipid="下单脂质",
        ))
        self.db.commit()
        listed = handoff.list_handoff(self.db, "2026-12-07", viewer="李婉绮")
        by_code = {item["project_code"]: item for item in listed["items"]}
        scheme = by_code["P1"]
        other = by_code["P-OTHER"]
        self.assertTrue(scheme["can_delete"])
        self.assertFalse(scheme["deleted"])
        self.assertIsNone(self.db.scalar(select(MolecularLnpWeekly).where(MolecularLnpWeekly.source_key == scheme["source_key"])))

        with self.assertRaises(ForbiddenError):
            handoff.delete_handoff(self.db, other["source_key"], "2026-12-07", actor="李婉绮的同事")
        as_owner = handoff.list_handoff(self.db, "2026-12-07", viewer="王五")
        owner_other = next(item for item in as_owner["items"] if item["project_code"] == "P-OTHER")
        self.assertTrue(owner_other["can_delete"])
        self.assertFalse(next(item for item in as_owner["items"] if item["project_code"] == "P1")["can_delete"])

        handoff.save_handoff_remark(self.db, scheme["source_key"], "2026-12-07", "中转改过", actor="李婉绮")
        deleted = handoff.delete_handoff(self.db, scheme["source_key"], "2026-12-07", actor="李婉绮")
        self.assertTrue(deleted["deleted"])
        self.assertFalse(deleted["confirmed"])
        self.assertFalse(deleted["can_confirm"])
        self.assertTrue(deleted["can_restore"])
        row = self.db.scalar(select(MolecularLnpWeekly).where(MolecularLnpWeekly.source_key == scheme["source_key"]))
        self.assertEqual(row.status, "已删除")
        self.assertEqual(row.project_code, "P1")
        self.assertEqual(row.remark, "中转改过")
        self.assertFalse(str(row.source_key).startswith("handoff-remark|"))
        kept = handoff.list_handoff(self.db, "2026-12-07", viewer="李婉绮")
        kept_scheme = next(item for item in kept["items"] if item["project_code"] == "P1")
        self.assertTrue(kept_scheme["deleted"])
        self.assertEqual(kept_scheme["remark"], "中转改过")
        self.assertEqual(len(kept["items"]), 2)
        weekly = weekly_service.get_list(self.db, {"week_start": "2026-12-07", "limit": 50}, viewer="别人")
        self.assertNotIn("P1", [item["project_code"] for item in weekly["items"]])
        progress = weekly_service.week_progress(self.db, date(2026, 12, 7))
        owners = {item["owner_name"]: item for item in progress["owners"]}
        self.assertNotIn("李婉绮", owners)
        self.assertEqual(owners["王五"]["pending"], 1)

        with self.assertRaisesRegex(ValueError, "先恢复再确认"):
            handoff.confirm_handoff(self.db, scheme["source_key"], "2026-12-07", actor="李婉绮")
        with self.assertRaisesRegex(ValueError, "先恢复再确认"):
            weekly_service.confirm(self.db, {"id": row.id}, confirmed_by="李婉绮")
        with self.assertRaisesRegex(ValueError, "已删除不能改备注"):
            handoff.save_handoff_remark(self.db, scheme["source_key"], "2026-12-07", "灰行", actor="李婉绮")
        with self.assertRaisesRegex(ValueError, "没有可导出的行"):
            handoff.export_handoff(self.db, "2026-12-07", [scheme["source_key"]], require_all=True)
        output, _filename = handoff.export_handoff(
            self.db, "2026-12-07", [scheme["source_key"], other["source_key"]],
        )
        exported = [cell.value for cell in load_workbook(output).active["B"][1:]]
        self.assertEqual(exported, ["P-OTHER"])

        before_amount = row.single_amount
        self.db.execute(update(SerumImmStep).where(SerumImmStep.group_id == "G1").values(antigen_dose="100"))
        self.db.commit()
        generated = weekly_service.generate_week(self.db, date(2026, 12, 7))
        self.assertGreaterEqual(generated["unchanged"], 1)
        self.db.refresh(row)
        self.assertEqual(row.status, "已删除")
        self.assertEqual(row.single_amount, before_amount)
        row.owner_name = None
        self.db.commit()
        weekly_service.get_list(self.db, {"week_start": "2026-12-07", "limit": 50}, viewer="别人")
        self.db.refresh(row)
        self.assertIsNone(row.owner_name)
        self.assertEqual(row.status, "已删除")

        weekly_service.calculate_week(self.db, "2026-12-07")
        self.db.refresh(row)
        self.assertIsNone(row.mrna_amount)
        formulas = weekly_service.list_formulas(self.db, "2026-12-07")
        self.assertFalse(any(item.get("in_week") for item in formulas["items"]))
        checkout = weekly_service.checkout_week(self.db, "2026-12-07", applicant="杨静")
        self.assertFalse(any(note.get("project_code") == "P1" for note in checkout.get("notes") or []))
        twin = MolecularLnpWeekly(
            source_key="qc-twin",
            week_start=date(2026, 12, 7),
            project_code=row.project_code,
            dose_date=row.dose_date,
            target_name=row.target_name,
            species=row.species,
            status="已确认",
        )
        self.db.add(twin)
        self.db.commit()
        headers = ["要打的日期", "项目编号", "靶点", "种属", "包封率", "质控浓度", "粒径"]
        saved = weekly_service.import_qc(self.db, _xlsx(headers, [[
            row.dose_date, row.project_code, row.target_name, row.species, "9", None, None,
        ]]), "qc.xlsx", "2026-12-07")
        self.assertTrue(saved["written"])
        self.db.refresh(twin)
        self.assertEqual(twin.qc_encapsulation, "9")
        self.db.refresh(row)
        self.assertIsNone(row.qc_encapsulation)

        with self.assertRaises(ForbiddenError):
            handoff.restore_handoff(self.db, scheme["source_key"], "2026-12-07", actor="王五")
        restored = handoff.restore_handoff(self.db, scheme["source_key"], "2026-12-07", actor="李婉绮")
        self.assertFalse(restored["deleted"])
        self.assertTrue(restored["can_confirm"])
        self.assertEqual(restored["remark"], "中转改过")
        self.db.refresh(row)
        self.assertEqual(row.status, "待确认")
        remarked = weekly_service.save_remark(self.db, {"id": row.id, "remark": "恢复后备注"}, can_manage_remark=True)
        self.assertIsNone(remarked.get("confirmed_by"))
        weekly_service.generate_week(self.db, date(2026, 12, 7))
        self.db.refresh(row)
        self.assertEqual(row.status, "待确认")
        confirmed = weekly_service.confirm(self.db, {"id": row.id}, confirmed_by="李婉绮")
        self.assertEqual(confirmed["status"], "已确认")
        self.db.refresh(row)
        self.assertEqual(row.lipid, "下单脂质")
        self.assertEqual(row.confirmed_by, "李婉绮")
        pending = self.db.scalar(select(MolecularMenuPending).filter_by(
            module_key="lnp_weekly", kind="order", entity_id=row.id,
        ))
        self.assertIsNotNone(pending)
        with self.assertRaisesRegex(ValueError, "确认后不能删除"):
            handoff.delete_handoff(self.db, scheme["source_key"], "2026-12-07", actor="李婉绮")
        weekly_service.reject_row(self.db, confirmed["id"], job_no="BJ1308")
        again = handoff.list_handoff(self.db, "2026-12-07", viewer="李婉绮")
        reopened = next(item for item in again["items"] if item["project_code"] == "P1")
        self.assertTrue(reopened["can_delete"])
        handoff.delete_handoff(self.db, scheme["source_key"], "2026-12-07", actor="李婉绮")
        self.db.refresh(row)
        self.assertEqual(row.status, "已删除")

        added = handoff.add_manual(self.db, {
            "week_start": "2026-12-07",
            "order_kind": "常规",
            "project_code": "P-MAN",
            "owner_name": "王五",
            "single_amount": "3",
            "remark": "手填备注",
        }, actor="王五")
        with self.assertRaises(ForbiddenError):
            handoff.delete_handoff(self.db, added["source_key"], "2026-12-07", actor="赵六")
        manual_deleted = handoff.delete_handoff(self.db, added["source_key"], "2026-12-07", actor="王五")
        self.assertTrue(manual_deleted["deleted"])
        self.assertEqual(manual_deleted["remark"], "手填备注")
        with self.assertRaisesRegex(ValueError, "已删除不能改"):
            handoff.add_manual(self.db, {
                "source_key": added["source_key"],
                "week_start": "2026-12-07",
                "order_kind": "常规",
                "project_code": "P-MAN2",
            }, actor="王五")
        listed_manual = handoff.list_handoff(self.db, "2026-12-07", viewer="李婉绮")
        gray = next(item for item in listed_manual["items"] if item["source_key"] == added["source_key"])
        self.assertTrue(gray["deleted"])
        self.assertTrue(gray["can_restore"])
        restored_manual = handoff.restore_handoff(self.db, added["source_key"], "2026-12-07", actor="李婉绮")
        self.assertFalse(restored_manual["deleted"])
        self.assertEqual(restored_manual["project_code"], "P-MAN")
        manuals = list(self.db.scalars(
            select(MolecularLnpWeekly).where(MolecularLnpWeekly.source_key == added["source_key"])
        ))
        self.assertEqual(len(manuals), 1)
        self.assertEqual(manuals[0].status, "待确认")

    def test_weekly_list_shows_everyone_and_confirm_only_own_rows(self):
        self._scheme()
        own = _seed_open_weekly(self.db)
        self.assertEqual(own.owner_name, "李婉绮")
        self.assertIsNone(own.concentration)
        other = MolecularLnpWeekly(
            source_key="2026-12-07|P9|2026-12-08|别的",
            week_start=date(2026, 12, 7),
            project_code="P9",
            dose_date=date(2026, 12, 8),
            owner_name="杨静",
            status="待确认",
        )
        blank = MolecularLnpWeekly(
            source_key="2026-12-07|P8|2026-12-09|空",
            week_start=date(2026, 12, 7),
            project_code="P8",
            dose_date=date(2026, 12, 9),
            status="待确认",
        )
        later = MolecularLnpWeekly(
            source_key="2026-12-14|P1|2026-12-15|下周",
            week_start=date(2026, 12, 14),
            project_code="P1",
            dose_date=date(2026, 12, 15),
            owner_name="李婉绮",
            status="待确认",
        )
        self.db.add_all([other, blank, later])
        self.db.commit()
        listed = weekly_service.get_list(self.db, {"week_start": "2026-12-07", "limit": 50})
        self.assertEqual(listed["total"], 0)
        with self.assertRaisesRegex(ValueError, "只能确认自己负责的"):
            weekly_service.confirm(self.db, {"id": other.id}, confirmed_by="李婉绮")
        with self.assertRaisesRegex(ValueError, "只能确认自己负责的"):
            weekly_service.confirm(self.db, {"id": own.id}, confirmed_by="梁晓东")
        with self.assertRaisesRegex(ValueError, "只能确认自己负责的"):
            weekly_service.confirm(self.db, {"id": blank.id}, confirmed_by="李婉绮")
        self.db.refresh(other)
        self.assertEqual(other.status, "待确认")
        scope = dict(week_start="2026-12-07", actor="李婉绮", actor_id=2)
        preview = weekly_service.preview_confirm_batch(self.db, **scope)
        self.assertEqual([item["id"] for item in preview["items"]], [own.id])
        result = weekly_service.confirm_batch(self.db, **scope, ids=[own.id], preview_token=preview["preview_token"])
        self.assertEqual(result["confirmed"], 1)
        self.db.refresh(own)
        self.db.refresh(other)
        self.db.refresh(blank)
        self.db.refresh(later)
        self.assertEqual(own.status, "已确认")
        self.assertEqual(own.confirmed_by, "李婉绮")
        self.assertEqual(other.status, "待确认")
        self.assertEqual(blank.status, "待确认")
        self.assertEqual(later.status, "待确认")
        yang = weekly_service.get_list(self.db, {"week_start": "2026-12-07", "limit": 50}, viewer="杨静")
        self.assertEqual([item["id"] for item in yang["items"]], [own.id])
        self.assertEqual(yang["items"][0]["status"], "已确认")
        self.assertTrue(yang["progress"]["all_confirmed"])
        self.assertEqual(yang["progress"]["pending_owners"], [])
        self.assertEqual(yang["progress"]["blank_owner"], 0)
        self.assertEqual(
            [(item["owner_name"], item["confirmed"], item["pending"]) for item in yang["progress"]["owners"]],
            [("李婉绮", 1, 0)],
        )
        liang = weekly_service.get_list(self.db, {"week_start": "2026-12-07", "limit": 50}, viewer="梁晓东")
        self.assertEqual([item["id"] for item in liang["items"]], [own.id])
        self.assertEqual(liang["progress"]["blank_owner"], 0)
        self.assertEqual(liang["progress"]["owners"], yang["progress"]["owners"])
        everyone = weekly_service.get_list(self.db, {"week_start": "2026-12-07", "limit": 50}, viewer="李婉绮")
        self.assertEqual(everyone["total"], 1)
        self.assertEqual(everyone["items"][0]["status"], "已确认")
        self.assertNotIn("progress", everyone)
        self.db.execute(update(SerumImmProject).where(SerumImmProject.project_code == "P1").values(owner="别人"))
        self.db.commit()
        weekly_service.generate_week(self.db, date(2026, 12, 7))
        self.db.refresh(own)
        self.assertEqual(own.owner_name, "李婉绮")
        self.assertEqual(own.single_amount, "37")
        self.assertEqual(weekly_service.preview_confirm_batch(self.db, "2026-12-07", actor="", actor_id=2)["items"], [])

    def test_weekly_confirmation_requires_exact_preview_and_does_not_expand(self):
        first = _seed_open_weekly(self.db)
        second = _seed_open_weekly(self.db, source_key="second", project_code="P2")
        _seed_open_weekly(self.db, source_key="manual|skip")
        _seed_open_weekly(self.db, source_key="done", status="已确认")
        scope = dict(week_start="2026-12-07", actor="李婉绮", actor_id=2)
        with patch.object(self.db, "commit", wraps=self.db.commit) as commit:
            preview = weekly_service.preview_confirm_batch(self.db, **scope)
            commit.assert_not_called()
            self.assertFalse(self.db.dirty)
        self.assertEqual([item["id"] for item in preview["items"]], [first.id, second.id])
        self.assertEqual(set(preview["items"][0]), {"id", "dose_date", "project_code", "target_name", "species"})
        late = _seed_open_weekly(self.db, source_key="late")
        request = dict(**scope, ids=[first.id, second.id], preview_token=preview["preview_token"])
        for changes in (
            {"ids": []}, {"ids": [first.id, first.id]}, {"ids": [True, second.id]}, {"ids": [2**63]},
            {"ids": [first.id]}, {"ids": [first.id, late.id]}, {"ids": [first.id, second.id, late.id]},
            {"week_start": ""}, {"week_start": "2026-12-14"}, {"actor": ""}, {"actor_id": 3},
            {"preview_token": ""}, {"preview_token": "0" * 64},
        ):
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                weekly_service.confirm_batch(self.db, **(request | changes))
        self.assertEqual(first.status, "待确认")
        self.assertEqual(second.status, "待确认")
        result = weekly_service.confirm_batch(self.db, **request)
        self.assertEqual(result["confirmed"], 2)
        self.assertEqual(late.status, "待确认")
        with self.assertRaises(ConflictError):
            weekly_service.confirm_batch(self.db, **request)

    def test_weekly_confirmation_rereads_locked_targets_before_any_write(self):
        first = _seed_open_weekly(self.db)
        scope = dict(week_start="2026-12-07", actor="李婉绮", actor_id=2)
        for index, changes in enumerate((
            {"owner_name": "别人"}, {"week_start": date(2026, 12, 14)}, {"status": "已确认"},
            {"source_key": "manual|changed"}, {"project_code": "已修改"}, None,
        )):
            with self.subTest(changes=changes):
                second = _seed_open_weekly(self.db, source_key=f"second-{index}")
                preview = weekly_service.preview_confirm_batch(self.db, **scope)
                ids = [item["id"] for item in preview["items"]]
                self.assertEqual(ids, [first.id, second.id])
                with self.Session() as writer:
                    stale = writer.get(MolecularLnpWeekly, second.id)
                    if changes is None:
                        writer.delete(stale)
                    else:
                        for key, value in changes.items():
                            setattr(stale, key, value)
                    writer.commit()
                with self.assertRaisesRegex(ConflictError, "重新预览"):
                    weekly_service.confirm_batch(self.db, **scope, ids=ids, preview_token=preview["preview_token"])
                self.db.refresh(first)
                self.assertEqual(first.status, "待确认")
                self.assertIsNone(first.confirmed_at)
                if changes is not None:
                    self.db.delete(second)
                    self.db.commit()

    def test_weekly_search_filters_before_paging_and_preserves_week_grouping(self):
        def add(key, **fields):
            return _seed_open_weekly(self.db, **({"source_key": key, "status": "已确认", "owner_name": "王_五"} | fields))

        normal = add("normal")
        boost = add("manual|2026-12-07|冲击|A")
        exported = add("exported", exported_on=date(2026, 12, 8))
        add("other", owner_name="王小五")
        add("pending", status="待确认")
        add("next", week_start=date(2026, 12, 14))
        query = dict(week_start="2026-12-07", keyword="王_", export_status="未导出", limit=1, page=2)
        for viewer, last in (("杨静", normal), ("别人", boost)):
            page = weekly_service.get_list(self.db, query, viewer=viewer, refresh=False)
            self.assertEqual(page["total"], 2)
            self.assertEqual(page["stats"]["已确认"], 2)
            self.assertEqual([r["id"] for r in page["items"]], [last.id])
            if viewer == "杨静":
                self.assertEqual(page["progress"]["pending_owners"], [])
                self.assertTrue(page["progress"]["all_confirmed"])
            else:
                self.assertNotIn("progress", page)
        page = weekly_service.get_list(self.db, query | {"export_status": "已导出"}, refresh=False)
        self.assertEqual([r["id"] for r in page["items"]], [exported.id])

    def test_weekly_column_scope_and_sort_across_pages(self):
        for key, code, extras in [
            ("first", "B", {}), ("second", "A", {}), ("other", "C", {"owner_name": "乙"}),
            ("past", "D", {"week_start": date(2026, 11, 30)}), ("pending", "E", {"status": "待确认"}),
        ]:
            _seed_open_weekly(self.db, **({
                "source_key": key, "project_code": code, "status": "已确认", "owner_name": "甲",
            } | extras))
        query = {
            "week_start": "2026-12-07", "page": 2, "limit": 1,
            "sort_field": "project_code", "sort_dir": "asc",
            "field_filters": [{"field": "owner_name", "values": ["甲"]}],
        }
        for viewer in ("杨静", "普通查看者"):
            page = weekly_service.get_list(self.db, query, viewer=viewer, refresh=False)
            self.assertEqual(page["total"], 2)
            self.assertEqual([r["project_code"] for r in page["items"]], ["B"])
        query["field_filters"].append({"field": "project_code", "values": ["B"]})
        options = weekly_service.get_column_values(self.db, query | {"field": "project_code"})
        self.assertEqual({item["value"] for item in options["items"]}, {"A", "B"})

    def test_week_progress_counts_handoff_topics_including_ones_not_on_the_weekly_table(self):
        monday = date(2026, 12, 7)
        nxt = date(2026, 12, 14)

        def add_topic(experiment_id, code, owner, day, antigen, stage="一免"):
            self.db.add(SerumImmProject(
                experiment_id=experiment_id, project_code=code, target_name=code, owner=owner,
            ))
            self.db.add(SerumImmMouse(
                experiment_id=experiment_id, group_id="G1", mouse_count="1", cage_position="笼",
            ))
            self.db.add(SerumImmAntigen(
                experiment_id=experiment_id, antigen_id="A1", antigen_name=antigen,
                antigen_type="LNP", species="人",
            ))
            self.db.add(SerumImmStep(
                experiment_id=experiment_id, group_id="G1", antigen_id="A1", stage_name=stage,
                antigen_dose="1ug", injection_volume="10ul", date_actual=day,
            ))

        add_topic("E-A", "P-A", "于卓", "2026-12-08", "A-LNP")
        add_topic("E-B", "P-B", "于卓", "2026-12-09", "B-LNP")
        add_topic("E-C", "P-C", "于卓", "2026-12-10", "C-LNP")
        add_topic("E-D", "P-D", " 张三 ", "2026-12-08", "D-LNP")
        add_topic("E-E", "P-E", None, "2026-12-08", "E-LNP")
        add_topic("E-F", "P-F", "于卓", "2026-12-08", "F-LNP", stage="冲击")
        add_topic("E-G", "P-G", "于卓", "2026-12-15", "G-LNP")
        self.db.add(MolecularLnpWeekly(
            source_key="2026-12-07|P-A|2026-12-08|A-LNP",
            week_start=monday, project_code="P-A", dose_date=date(2026, 12, 8),
            owner_name="于卓", status="已确认",
        ))
        self.db.add(MolecularLnpWeekly(
            source_key="2026-12-07|P-C|2026-12-10|C-LNP",
            week_start=monday, project_code="P-C", dose_date=date(2026, 12, 10),
            owner_name="于卓", status="待确认",
        ))
        self.db.add(MolecularLnpWeekly(
            source_key="2026-12-07|P-D|2026-12-08|D-LNP",
            week_start=monday, project_code="P-D", dose_date=date(2026, 12, 8),
            owner_name="张三", status="已确认",
        ))
        self.db.add(MolecularLnpWeekly(
            source_key="manual|2026-12-07|常规|skip",
            week_start=monday, project_code="P-MAN", owner_name="于卓", status="待确认",
        ))
        self.db.add(MolecularLnpWeekly(
            source_key="2026-12-07|P-ORPHAN|2026-12-08|孤儿",
            week_start=monday, project_code="P-ORPHAN", owner_name="王五", status="待确认",
        ))
        self.db.commit()

        progress = weekly_service.week_progress(self.db, monday)
        self.assertEqual(
            [(item["owner_name"], item["confirmed"], item["pending"]) for item in progress["owners"]],
            [("于卓", 1, 2), ("张三", 1, 0)],
        )
        self.assertEqual(progress["blank_owner"], 1)
        self.assertFalse(progress["all_confirmed"])
        self.assertEqual(
            [item["owner_name"] for item in progress["pending_owners"]],
            ["于卓"],
        )
        later = weekly_service.week_progress(self.db, nxt)
        self.assertEqual(later["owners"], [{"owner_name": "于卓", "confirmed": 0, "pending": 1}])
        self.assertEqual(later["blank_owner"], 0)
        shown = weekly_service.get_list(self.db, {"week_start": "2026-12-07", "limit": 50}, viewer="杨静")
        self.assertEqual(shown["progress"]["owners"], progress["owners"])
        self.assertEqual(shown["progress"]["blank_owner"], 1)
        liang = weekly_service.get_list(self.db, {"week_start": "2026-12-07", "limit": 50}, viewer="梁晓东")
        self.assertEqual(liang["progress"]["owners"], progress["owners"])
        hidden = weekly_service.get_list(self.db, {"week_start": "2026-12-07", "limit": 50}, viewer="李婉绮")
        self.assertNotIn("progress", hidden)

    def test_serum_handoff_lists_week_and_confirm_pushes_weekly(self):
        self.db.add(SerumImmProject(experiment_id="E-W", project_code="P-W", target_name="VISTA", owner="王五"))
        self.db.add(SerumImmMouse(experiment_id="E-W", group_id="G1", mouse_count="10", cage_position="笼1"))
        self.db.add(SerumImmAntigen(
            experiment_id="E-W", antigen_id="A1", antigen_name="h-LNP(SM102)",
            antigen_type="LNP", species="人",
        ))
        self.db.add(SerumImmStep(
            experiment_id="E-W", group_id="G1", antigen_id="A1", stage_name="一免",
            antigen_dose="10ug", injection_volume="100ul", date_actual="2026-12-08",
            lipid_name="ALC", other_component="ATP",
        ))
        self.db.add(SerumImmStep(
            experiment_id="E-W", group_id="G1", antigen_id="A1", stage_name="冲击免疫",
            antigen_dose="9ug", injection_volume="100ul", date_actual="2026-12-09",
        ))
        self.db.add(SerumImmStep(
            experiment_id="E-W", group_id="G1", antigen_id="A1", stage_name="二免",
            antigen_dose="1", injection_volume="1ul", date_actual=None,
        ))
        self.db.add(SerumImmProject(experiment_id="E-L", project_code="P-L", target_name="PD1", owner="李婉绮"))
        self.db.add(SerumImmMouse(experiment_id="E-L", group_id="G1", mouse_count="4", cage_position="笼2"))
        self.db.add(SerumImmAntigen(
            experiment_id="E-L", antigen_id="A1", antigen_name="x-LNP(AA)", antigen_type="LNP", species="鼠",
        ))
        self.db.add(SerumImmStep(
            experiment_id="E-L", group_id="G1", antigen_id="A1", stage_name="一免",
            antigen_dose="2ug", injection_volume="50ul", date_actual="2026-12-10",
        ))
        self.db.add(SerumImmProject(experiment_id="E-B", project_code="P-B", target_name="BOOST", owner="王五"))
        self.db.add(SerumImmMouse(experiment_id="E-B", group_id="G1", mouse_count="3", cage_position="笼3"))
        self.db.add(SerumImmAntigen(
            experiment_id="E-B", antigen_id="A1", antigen_name="b-LNP(XX)", antigen_type="LNP", species="人",
        ))
        self.db.add(SerumImmStep(
            experiment_id="E-B", group_id="G1", antigen_id="A1", stage_name="冲击",
            antigen_dose="3ug", injection_volume="10ul", date_actual="2026-12-08",
        ))
        self.db.add(MolecularLnpOrder(
            lnp_order_id="LNP-TEMP-1", project_code="P-TEMP", order_kind="常规",
            target_name="临时", antigen_name="临时LNP", status="未开始", remark="提前一天",
        ))
        kept_open = MolecularLnpWeekly(
            source_key="old-open", week_start=date(2026, 12, 7), project_code="P-OLD",
            single_amount="留", status="待确认",
        )
        kept_done = MolecularLnpWeekly(
            source_key="old-done", week_start=date(2026, 12, 7), project_code="P-DONE",
            single_amount="旧量", lipid="旧脂", qc_encapsulation="包", qc_concentration="浓",
            qc_particle_size="径", remark="注", status="已确认", concentration="保持",
        )
        self.db.add_all([kept_open, kept_done])
        self.db.commit()

        listed = handoff.list_handoff(self.db, "2026-12-07", viewer="王五")
        self.assertEqual(listed["week_label"], "12.7-12.13")
        self.assertEqual(len(listed["items"]), 2)
        by_code = {item["project_code"]: item for item in listed["items"]}
        self.assertEqual(set(by_code), {"P-W", "P-L"})
        self.assertNotIn("P-TEMP", by_code)
        self.assertEqual(by_code["P-W"]["prepared_concentration"], "10ug/100ul")
        self.assertEqual(by_code["P-W"]["mouse_count"], "10")
        self.assertEqual(by_code["P-W"]["single_amount"], "100")
        self.assertEqual(by_code["P-W"]["species"], "人")
        self.assertEqual(by_code["P-W"]["lipid"], "ALC")
        self.assertEqual(by_code["P-W"]["other_component"], "ATP")
        self.assertIsNone(by_code["P-L"]["lipid"])
        self.assertIsNone(by_code["P-L"]["other_component"])
        self.assertEqual(by_code["P-W"]["cage_position"], "笼1")
        self.assertEqual(by_code["P-W"]["owner_name"], "王五")
        self.assertTrue(by_code["P-W"]["can_confirm"])
        self.assertFalse(by_code["P-L"]["can_confirm"])
        as_li = handoff.list_handoff(self.db, "2026-12-07", viewer="李婉绮")
        self.assertTrue(all(item["can_confirm"] for item in as_li["items"]))

        generated = weekly_service.generate_week(self.db, date(2026, 12, 7))
        self.assertEqual(generated["created"], 0)
        self.assertIsNone(self.db.scalar(select(MolecularLnpWeekly).where(MolecularLnpWeekly.project_code == "P-W")))
        self.assertIsNone(self.db.scalar(select(MolecularLnpWeekly).where(MolecularLnpWeekly.project_code == "P-B")))
        for viewer in ("杨静", "李婉绮", "别人"):
            hidden = weekly_service.get_list(self.db, {"week_start": "2026-12-07", "limit": 50}, viewer=viewer)
            self.assertNotIn("P-W", [item["project_code"] for item in hidden["items"]])
        self.db.refresh(kept_open)
        self.db.refresh(kept_done)
        self.assertEqual(kept_open.status, "待确认")
        self.assertEqual(kept_open.single_amount, "留")
        self.assertEqual(kept_done.single_amount, "旧量")
        self.assertEqual(kept_done.lipid, "旧脂")
        self.assertEqual(kept_done.qc_encapsulation, "包")
        self.assertEqual(kept_done.remark, "注")
        self.assertEqual(kept_done.concentration, "保持")

        with self.assertRaisesRegex(ValueError, "只能确认自己负责的"):
            handoff.confirm_handoff(self.db, by_code["P-L"]["source_key"], "2026-12-07", actor="王五")
        self.assertIsNone(self.db.scalar(select(MolecularLnpWeekly).where(MolecularLnpWeekly.project_code == "P-L")))
        saved = handoff.confirm_handoff(self.db, by_code["P-W"]["source_key"], "2026-12-07", actor="李婉绮")
        self.assertEqual(saved["status"], "已确认")
        self.assertIsNone(saved["concentration"])
        self.assertEqual(saved["confirmed_by"], "李婉绮")
        self.assertEqual(saved["single_amount"], "100")
        for viewer in ("杨静", "别人"):
            visible = weekly_service.get_list(self.db, {"week_start": "2026-12-07", "limit": 50}, viewer=viewer)
            codes = [item["project_code"] for item in visible["items"]]
            self.assertIn("P-W", codes)
            self.assertNotIn("P-L", codes)
            self.assertNotIn("P-OLD", codes)
        pushed = handoff.confirm_handoff(self.db, by_code["P-L"]["source_key"], "2026-12-07", actor="李婉绮")
        self.assertEqual(pushed["status"], "已确认")
        self.assertIsNone(pushed["concentration"])
        both = weekly_service.get_list(self.db, {"week_start": "2026-12-07", "limit": 50}, viewer="别人")
        self.assertEqual({item["project_code"] for item in both["items"]}, {"P-W", "P-L", "P-DONE"})
        self.assertNotIn("project_id", saved)
        self.assertTrue(all("project_id" not in item for item in both["items"]))

    def test_manual_handoff_keeps_typed_species_until_confirm(self):
        self.db.add(SerumImmProject(experiment_id="E-S", project_code="P-SCHEME", target_name="VISTA&PD1", owner="王五"))
        self.db.add(SerumImmMouse(experiment_id="E-S", group_id="G1", mouse_count="10", cage_position="方案笼"))
        self.db.add(SerumImmAntigen(
            experiment_id="E-S", antigen_id="A1", antigen_name="h-LNP", antigen_type="LNP", species="人",
        ))
        self.db.add(SerumImmAntigen(
            experiment_id="E-S", antigen_id="A2", antigen_name="m-LNP", antigen_type="LNP", species="猴",
        ))
        self.db.add(SerumImmStep(
            experiment_id="E-S", group_id="G1", antigen_id="A1", stage_name="一免",
            antigen_dose="10ug", injection_volume="100ul", date_actual="2026-12-08",
            adjuvant_name="ADDAVAX", lnp_prep_volume="200ul", lipid_name="ALC", rna_kind="mRNA",
            segment_choice="（1-100）",
        ))
        self.db.add(SerumImmStep(
            experiment_id="E-S", group_id="G1", antigen_id="A2", stage_name="冲击",
            antigen_dose="9ug", injection_volume="50ul", date_actual="2026-12-09",
        ))
        kept = MolecularLnpWeekly(
            source_key="old-done-hand", week_start=date(2026, 12, 7), project_code="P-DONE",
            single_amount="旧量", lipid="旧脂", qc_encapsulation="包", qc_concentration="浓",
            qc_particle_size="径", remark="注", status="已确认",
        )
        self.db.add(kept)
        self.db.commit()
        orders_before = self.db.scalar(select(MolecularLnpOrder.id))

        with self.assertRaisesRegex(ValueError, "免疫总量要写成数字"):
            handoff.add_manual(self.db, {
                "week_start": "2026-12-07", "order_kind": "冲击", "project_code": "P-HAND",
                "single_amount": "10ug",
            }, actor="李婉绮")
        added = handoff.add_manual(self.db, {
            "week_start": "2026-12-09",
            "order_kind": "冲击",
            "project_code": "P-HAND",
            "target_name": "手填靶点",
            "species": "狗",
            "single_amount": "12.50",
            "cage_position": "笼手",
        }, actor="李婉绮")
        plain = handoff.add_manual(self.db, {
            "week_start": "2026-12-07",
            "order_kind": "常规",
            "project_code": "P-PLAIN",
            "species": "鼠",
            "single_amount": "3",
        }, actor="王五")
        self.assertEqual(added["order_kind"], "冲击")
        self.assertEqual(added["species"], "狗")
        self.assertEqual(added["single_amount"], "12.5")
        self.assertIsNone(added["prepared_concentration"])
        self.assertIsNone(added["adjuvant_name"])
        self.assertIsNone(added["lnp_prep_volume"])
        self.assertIsNone(added["rna_kind"])
        self.assertIsNone(added["segment_choice"])
        self.assertNotIn("project_id", added)
        self.assertTrue(added["can_confirm"])
        self.assertFalse(added["confirmed"])
        self.assertIsNone(self.db.scalar(select(MolecularLnpOrder).where(MolecularLnpOrder.project_code == "P-HAND")))
        self.assertEqual(orders_before, self.db.scalar(select(MolecularLnpOrder.id)))

        listed = handoff.list_handoff(self.db, "2026-12-07", viewer="王五")
        by_key = {item["source_key"]: item for item in listed["items"]}
        scheme = next(item for item in listed["items"] if item["project_code"] == "P-SCHEME")
        manual = by_key[added["source_key"]]
        self.assertEqual(scheme["order_kind"], "常规")
        self.assertEqual(scheme["species"], "人")
        self.assertEqual(scheme["prepared_concentration"], "10ug/100ul")
        self.assertEqual(scheme["adjuvant_name"], "ADDAVAX")
        self.assertEqual(scheme["rna_kind"], "mRNA")
        self.assertEqual(scheme["segment_choice"], "（1-100）")
        self.assertIn("project_id", scheme)
        self.assertEqual(manual["species"], "狗")
        self.assertEqual(manual["cage_position"], "笼手")
        self.assertIsNone(manual["prepared_concentration"])
        self.assertIsNone(manual["lipid"])
        self.assertIsNone(manual["segment_choice"])
        self.assertNotIn("project_id", manual)
        self.assertFalse(manual["can_confirm"])
        self.assertTrue(by_key[plain["source_key"]]["can_confirm"])

        hidden = weekly_service.get_list(self.db, {"week_start": "2026-12-07", "limit": 50}, viewer="杨静")
        self.assertNotIn("P-HAND", [item["project_code"] for item in hidden["items"]])
        self.assertFalse(hidden["progress"]["all_confirmed"])
        self.assertEqual(hidden["progress"]["pending_owners"], [{"owner_name": "王五", "count": 1}])
        self.assertEqual(hidden["progress"]["owners"], [{"owner_name": "王五", "confirmed": 0, "pending": 1}])
        preview = weekly_service.preview_confirm_batch(self.db, "2026-12-07", actor="李婉绮", actor_id=2)
        self.assertEqual(preview["items"], [])
        self.assertIsNone(preview["preview_token"])
        pending = self.db.scalar(select(MolecularLnpWeekly).where(MolecularLnpWeekly.source_key == added["source_key"]))
        self.assertEqual(pending.status, "待确认")
        with self.assertRaisesRegex(ValueError, "手填的行要在免疫LNP下单中转确认"):
            weekly_service.confirm(self.db, {"id": pending.id}, confirmed_by="李婉绮")
        with self.assertRaisesRegex(ValueError, "只能确认自己负责的"):
            handoff.confirm_handoff(self.db, added["source_key"], "2026-12-07", actor="王五")

        saved = handoff.confirm_handoff(self.db, added["source_key"], "2026-12-07", actor="李婉绮")
        self.assertEqual(saved["status"], "已确认")
        self.assertEqual(saved["species"], "狗")
        self.assertEqual(saved["single_amount"], "12.5")
        self.assertEqual(saved["target_name"], "手填靶点")
        self.assertEqual(saved["cage_position"], "笼手")
        self.assertIsNone(saved["concentration"])
        self.assertIsNone(saved["lipid"])
        self.assertEqual(saved["confirmed_by"], "李婉绮")
        handoff.confirm_handoff(self.db, plain["source_key"], "2026-12-07", actor="王五")
        yang = weekly_service.get_list(self.db, {"week_start": "2026-12-07", "limit": 50}, viewer="杨静")
        self.assertEqual(
            [item["project_code"] for item in yang["items"] if item["project_code"] in {"P-HAND", "P-PLAIN"}],
            ["P-HAND", "P-PLAIN"],
        )
        boost_row = next(item for item in yang["items"] if item["project_code"] == "P-HAND")
        plain_row = next(item for item in yang["items"] if item["project_code"] == "P-PLAIN")
        self.assertEqual(boost_row["boost_label"], "冲击")
        self.assertEqual(boost_row["order_kind"], "冲击")
        self.assertEqual(boost_row["species"], "狗")
        self.assertNotIn("boost_label", plain_row)
        self.assertEqual(plain_row["order_kind"], "常规")
        plain_view = weekly_service.get_list(self.db, {"week_start": "2026-12-07", "limit": 50}, viewer="别人")
        self.assertTrue(all("boost_label" not in item for item in plain_view["items"]))
        plain_by_code = {item["project_code"]: item for item in plain_view["items"]}
        self.assertEqual(plain_by_code["P-HAND"]["order_kind"], "冲击")
        self.assertEqual(plain_by_code["P-PLAIN"]["order_kind"], "常规")

        row = self.db.scalar(select(MolecularLnpWeekly).where(MolecularLnpWeekly.project_code == "P-HAND"))
        row.single_amount = "改"
        row.lipid = "脂"
        row.qc_encapsulation = "包"
        row.qc_concentration = "浓"
        row.qc_particle_size = "径"
        row.remark = "注"
        self.db.commit()
        again = handoff.confirm_handoff(self.db, added["source_key"], "2026-12-07", actor="李婉绮")
        self.assertEqual(again["species"], "狗")
        self.assertEqual(again["single_amount"], "改")
        self.assertEqual(again["lipid"], "脂")
        self.assertEqual(again["qc_encapsulation"], "包")
        self.assertEqual(again["qc_concentration"], "浓")
        self.assertEqual(again["qc_particle_size"], "径")
        self.assertEqual(again["remark"], "注")
        self.db.refresh(kept)
        self.assertEqual(kept.single_amount, "旧量")
        self.assertEqual(kept.lipid, "旧脂")
        self.assertEqual(kept.remark, "注")
        weekly_service.generate_week(self.db, date(2026, 12, 7))
        self.db.refresh(row)
        self.db.refresh(kept)
        self.assertEqual(row.species, "狗")
        self.assertEqual(row.single_amount, "改")
        self.assertEqual(row.lipid, "脂")
        self.assertEqual(kept.single_amount, "旧量")

    def test_manual_form_saves_header_fields_and_scheme_rows_cannot_be_edited(self):
        self.db.add(SerumImmProject(experiment_id="E-S", project_code="P-SCHEME", target_name="VISTA", owner="王五"))
        self.db.add(SerumImmMouse(experiment_id="E-S", group_id="G1", mouse_count="10", cage_position="方案笼"))
        self.db.add(SerumImmAntigen(
            experiment_id="E-S", antigen_id="A1", antigen_name="h-LNP", antigen_type="LNP", species="人",
        ))
        self.db.add(SerumImmStep(
            experiment_id="E-S", group_id="G1", antigen_id="A1", stage_name="一免",
            antigen_dose="10ug", injection_volume="100ul", date_actual="2026-12-08",
            adjuvant_name="ADDAVAX", lnp_prep_volume="200ul", lipid_name="ALC",
            other_component="ATP", rna_kind="mRNA", segment_choice="（1-100）",
        ))
        self.db.commit()

        listed = handoff.list_handoff(self.db, "2026-12-07", viewer="王五")
        scheme = next(item for item in listed["items"] if item["project_code"] == "P-SCHEME")
        with self.assertRaisesRegex(ValueError, "系统带出的行不能改"):
            handoff.add_manual(self.db, {
                "source_key": scheme["source_key"],
                "week_start": "2026-12-07",
                "order_kind": "常规",
                "project_code": "P-SCHEME",
                "segment_choice": "不该写上",
            }, actor="李婉绮")

        added = handoff.add_manual(self.db, {
            "week_start": "2026-12-07",
            "order_kind": "常规",
            "project_code": "P-HAND",
            "target_name": " 手填靶点 ",
            "species": "狗",
            "single_amount": "8",
            "adjuvant_name": " ADDAVAX ",
            "lnp_prep_volume": " 200ul ",
            "owner_name": "",
            "mouse_count": " 6 ",
            "cage_position": "笼手",
            "lipid": " SM102 ",
            "other_component": " ATP ",
            "rna_kind": " mRNA ",
            "segment_choice": " （1-100） ",
        }, actor="王五")
        omitted = handoff.add_manual(self.db, {
            "week_start": "2026-12-07",
            "order_kind": "常规",
            "project_code": "P-OLD",
        }, actor="王五")
        self.assertEqual(omitted["owner_name"], "王五")
        self.assertEqual(added["order_kind"], "常规")
        self.assertEqual(added["target_name"], "手填靶点")
        self.assertEqual(added["species"], "狗")
        self.assertEqual(added["single_amount"], "8")
        self.assertEqual(added["adjuvant_name"], "ADDAVAX")
        self.assertEqual(added["lnp_prep_volume"], "200ul")
        self.assertIsNone(added["owner_name"])
        self.assertEqual(added["mouse_count"], "6")
        self.assertEqual(added["cage_position"], "笼手")
        self.assertEqual(added["lipid"], "SM102")
        self.assertEqual(added["other_component"], "ATP")
        self.assertEqual(added["rna_kind"], "mRNA")
        self.assertEqual(added["segment_choice"], "（1-100）")
        self.assertIsNone(added["prepared_concentration"])
        self.assertFalse(added["can_confirm"])
        self.assertTrue(added["manual"])
        self.assertNotIn("project_id", added)

        again = handoff.list_handoff(self.db, "2026-12-07", viewer="李婉绮")
        by_key = {item["source_key"]: item for item in again["items"]}
        manual = by_key[added["source_key"]]
        scheme_again = by_key[scheme["source_key"]]
        self.assertEqual(manual["segment_choice"], "（1-100）")
        self.assertEqual(manual["mouse_count"], "6")
        self.assertTrue(manual["can_confirm"])
        self.assertEqual(scheme_again["segment_choice"], "（1-100）")
        self.assertEqual(scheme_again["adjuvant_name"], "ADDAVAX")
        self.assertEqual(scheme_again["lnp_prep_volume"], "200ul")
        self.assertNotIn("manual", scheme_again)

        row = self.db.scalar(select(MolecularLnpWeekly).where(MolecularLnpWeekly.source_key == added["source_key"]))
        row.concentration = "保持"
        row.remark = "注"
        row.qc_encapsulation = "包"
        self.db.commit()
        edited = handoff.add_manual(self.db, {
            "source_key": added["source_key"],
            "week_start": "2026-12-07",
            "order_kind": "冲击",
            "project_code": "P-HAND2",
            "target_name": "改靶点",
            "species": "鼠",
            "single_amount": "",
            "adjuvant_name": "",
            "lnp_prep_volume": "1ul",
            "owner_name": "韩馨雨",
            "mouse_count": "",
            "cage_position": "笼改",
            "lipid": "ALC",
            "other_component": "",
            "rna_kind": "CircRNA",
            "segment_choice": "   ",
        }, actor="李婉绮")
        self.assertEqual(edited["order_kind"], "冲击")
        self.assertEqual(edited["project_code"], "P-HAND2")
        self.assertEqual(edited["target_name"], "改靶点")
        self.assertEqual(edited["species"], "鼠")
        self.assertIsNone(edited["single_amount"])
        self.assertIsNone(edited["adjuvant_name"])
        self.assertEqual(edited["lnp_prep_volume"], "1ul")
        self.assertEqual(edited["owner_name"], "韩馨雨")
        self.assertIsNone(edited["mouse_count"])
        self.assertEqual(edited["cage_position"], "笼改")
        self.assertEqual(edited["lipid"], "ALC")
        self.assertIsNone(edited["other_component"])
        self.assertEqual(edited["rna_kind"], "CircRNA")
        self.assertIsNone(edited["segment_choice"])
        self.assertFalse(edited["confirmed"])
        self.db.refresh(row)
        self.assertEqual(row.status, "待确认")
        self.assertEqual(row.concentration, "保持")
        self.assertEqual(row.remark, "注")
        self.assertEqual(row.qc_encapsulation, "包")
        self.assertTrue(row.source_key.startswith("manual|2026-12-07|冲击|"))

        saved = handoff.confirm_handoff(self.db, edited["source_key"], "2026-12-07", actor="李婉绮")
        self.assertEqual(saved["status"], "已确认")
        self.assertEqual(saved["lnp_prep_volume"], "1ul")
        self.assertEqual(saved["lipid"], "ALC")
        self.assertEqual(saved["rna_kind"], "CircRNA")
        self.assertIsNone(saved["segment_choice"])
        self.assertEqual(saved["confirmed_by"], "李婉绮")
        weekly = weekly_service.get_list(self.db, {"week_start": "2026-12-07", "limit": 50}, viewer="别人")
        shown = next(item for item in weekly["items"] if item["project_code"] == "P-HAND2")
        self.assertEqual(shown["lnp_prep_volume"], "1ul")
        self.assertIsNone(shown["segment_choice"])
        self.assertEqual(shown["lipid"], "ALC")
        self.db.refresh(row)
        self.assertEqual(row.lnp_prep_volume, "1ul")
        kept = handoff.add_manual(self.db, {
            "source_key": edited["source_key"],
            "week_start": "2026-12-07",
            "order_kind": "冲击",
            "project_code": "P-HAND2",
            "owner_name": "韩馨雨",
            "lnp_prep_volume": "1ul",
            "lipid": "ALC",
            "rna_kind": "CircRNA",
        }, actor="王五")
        self.assertTrue(kept["confirmed"])
        self.assertEqual(kept["lnp_prep_volume"], "1ul")
        self.db.refresh(row)
        self.assertEqual(row.status, "已确认")
        self.assertEqual(row.confirmed_by, "李婉绮")
        self.assertEqual(row.concentration, "保持")
        self.assertEqual(row.remark, "注")

    def test_weekly_manual_prep_volume_reads_stored_value(self):
        self.db.add(SerumImmProject(experiment_id="E-S", project_code="P-SCHEME", target_name="OX40L", owner="王五"))
        self.db.add(SerumImmMouse(experiment_id="E-S", group_id="G1", mouse_count="10", cage_position="方案笼"))
        self.db.add(SerumImmAntigen(
            experiment_id="E-S", antigen_id="A1", antigen_name="OX40L-LNP", antigen_type="LNP", species="人",
        ))
        self.db.add(SerumImmStep(
            experiment_id="E-S", group_id="G1", antigen_id="A1", stage_name="一免",
            antigen_dose="10ug", injection_volume="100ul", date_actual="2026-12-08",
            lnp_prep_volume="20/50", lipid_name="ALC", other_component="ATP", segment_choice="（1-100）",
        ))
        self.db.commit()

        listed = handoff.list_handoff(self.db, "2026-12-07", viewer="王五")
        scheme = next(item for item in listed["items"] if item["project_code"] == "P-SCHEME")
        handoff.confirm_handoff(self.db, scheme["source_key"], "2026-12-07", actor="王五")

        added = handoff.add_manual(self.db, {
            "week_start": "2026-12-07",
            "order_kind": "冲击",
            "project_code": "P-HAND",
            "target_name": "CD70",
            "species": "人",
            "single_amount": "120",
            "lnp_prep_volume": "20/50",
            "other_component": "ATP",
            "segment_choice": "（1-100）",
            "lipid": "ALC",
        }, actor="李婉绮")
        handoff.confirm_handoff(self.db, added["source_key"], "2026-12-07", actor="李婉绮")

        weekly = weekly_service.get_list(self.db, {"week_start": "2026-12-07", "limit": 50}, viewer="别人")
        by_code = {item["project_code"]: item for item in weekly["items"]}
        self.assertEqual(by_code["P-HAND"]["lnp_prep_volume"], "20ug/50ul")
        self.assertIsNone(by_code["P-HAND"]["segment_choice"])
        self.assertIsNone(by_code["P-HAND"]["other_component"])
        self.assertEqual(by_code["P-SCHEME"]["lnp_prep_volume"], "20ug/50ul")
        self.assertEqual(by_code["P-SCHEME"]["segment_choice"], "（1-100）")
        self.assertEqual(by_code["P-SCHEME"]["other_component"], "ATP")

        stored = self.db.scalar(select(MolecularLnpWeekly).where(MolecularLnpWeekly.source_key == added["source_key"]))
        self.assertEqual(stored.lnp_prep_volume, "20/50")
        self.assertEqual(stored.segment_choice, "（1-100）")
        self.assertEqual(stored.other_component, "ATP")
        scheme_row = self.db.scalar(select(MolecularLnpWeekly).where(MolecularLnpWeekly.source_key == scheme["source_key"]))
        self.assertIsNone(scheme_row.lnp_prep_volume)

    def test_manual_handoff_remark_writes_weekly_and_scheme_does_not(self):
        project = SerumImmProject(
            experiment_id="E-RM", project_code="P-SCHEME", target_name="VISTA", owner="王五",
            remark="方案项目备注",
        )
        step = SerumImmStep(
            experiment_id="E-RM", group_id="G1", antigen_id="A1", stage_name="一免",
            antigen_dose="10ug", injection_volume="100ul", date_actual="2026-12-08",
            remark="方案步骤备注",
        )
        self.db.add(project)
        self.db.add(SerumImmMouse(
            experiment_id="E-RM", group_id="G1", mouse_count="10", cage_position="方案笼", remark="方案小鼠备注",
        ))
        self.db.add(SerumImmAntigen(
            experiment_id="E-RM", antigen_id="A1", antigen_name="h-LNP", antigen_type="LNP", species="人",
        ))
        self.db.add(step)
        kept = MolecularLnpWeekly(
            source_key="old-remark-hand", week_start=date(2026, 12, 7), project_code="P-OLD",
            remark=None, status="已确认",
        )
        confirmed_old = MolecularLnpWeekly(
            source_key="2026-12-07|P-OLD2|2026-12-08|old-LNP", week_start=date(2026, 12, 7),
            project_code="P-OLD2", remark=None, status="已确认",
        )
        self.db.add_all([kept, confirmed_old])
        self.db.commit()

        added = handoff.add_manual(self.db, {
            "week_start": "2026-12-07",
            "order_kind": "常规",
            "project_code": "P-HAND",
            "single_amount": "8",
            "remark": " 手填\n备注 ",
        }, actor="王五")
        self.assertEqual(added["remark"], "手填\n备注")
        self.assertTrue(added["manual"])
        listed = handoff.list_handoff(self.db, "2026-12-07", viewer="李婉绮")
        by_key = {item["source_key"]: item for item in listed["items"]}
        scheme = next(item for item in listed["items"] if item["project_code"] == "P-SCHEME")
        self.assertEqual(by_key[added["source_key"]]["remark"], "手填\n备注")
        self.assertEqual(scheme["remark"], "方案步骤备注")
        self.assertNotEqual(scheme["remark"], "方案项目备注")
        hidden = weekly_service.get_list(self.db, {"week_start": "2026-12-07", "limit": 50}, viewer="别人")
        self.assertNotIn("P-HAND", [item["project_code"] for item in hidden["items"]])
        self.assertNotIn("P-SCHEME", [item["project_code"] for item in hidden["items"]])

        with self.assertRaisesRegex(ValueError, "1000"):
            handoff.add_manual(self.db, {
                "week_start": "2026-12-07",
                "order_kind": "常规",
                "project_code": "P-LONG",
                "remark": "备" * 1001,
            }, actor="王五")
        self.assertIsNone(self.db.scalar(
            select(MolecularLnpWeekly).where(MolecularLnpWeekly.project_code == "P-LONG")
        ))
        with self.assertRaisesRegex(ValueError, "1000"):
            handoff.save_handoff_remark(
                self.db, scheme["source_key"], "2026-12-07", "备" * 1001, actor="王五",
            )

        saved_scheme = handoff.save_handoff_remark(
            self.db, scheme["source_key"], "2026-12-07", " 中转\n改过 ", actor="王五",
        )
        self.assertEqual(saved_scheme["remark"], "中转\n改过")
        self.db.refresh(step)
        self.db.refresh(project)
        self.assertEqual(step.remark, "方案步骤备注")
        self.assertEqual(project.remark, "方案项目备注")
        listed_again = handoff.list_handoff(self.db, "2026-12-07", viewer="李婉绮")
        scheme_again = next(item for item in listed_again["items"] if item["project_code"] == "P-SCHEME")
        self.assertEqual(scheme_again["remark"], "中转\n改过")
        self.assertIsNone(self.db.scalar(
            select(MolecularLnpWeekly).where(MolecularLnpWeekly.source_key == scheme["source_key"])
        ))
        stub = self.db.scalar(select(MolecularLnpWeekly).where(
            MolecularLnpWeekly.source_key == f"handoff-remark|{scheme['source_key']}"
        ))
        self.assertEqual(stub.status, "待确认")
        self.assertEqual(stub.remark, "中转\n改过")
        self.assertIsNone(stub.owner_name)
        generated = weekly_service.generate_week(self.db, date(2026, 12, 7))
        self.assertEqual(generated["created"], 0)
        self.assertIsNone(self.db.scalar(
            select(MolecularLnpWeekly).where(MolecularLnpWeekly.source_key == scheme["source_key"])
        ))
        hidden_pending = weekly_service.get_list(self.db, {"week_start": "2026-12-07", "limit": 50}, viewer="别人")
        self.assertNotIn("P-SCHEME", [item["project_code"] for item in hidden_pending["items"]])

        cleared_scheme = handoff.save_handoff_remark(
            self.db, scheme["source_key"], "2026-12-07", " \n ", actor="王五",
        )
        self.assertIsNone(cleared_scheme["remark"])
        listed_cleared = handoff.list_handoff(self.db, "2026-12-07", viewer="李婉绮")
        self.assertIsNone(next(item for item in listed_cleared["items"] if item["project_code"] == "P-SCHEME")["remark"])
        restored = handoff.save_handoff_remark(
            self.db, scheme["source_key"], "2026-12-07", "确认前备注", actor="王五",
        )
        self.assertEqual(restored["remark"], "确认前备注")

        confirmed = handoff.confirm_handoff(self.db, added["source_key"], "2026-12-07", actor="李婉绮")
        self.assertEqual(confirmed["status"], "已确认")
        self.assertEqual(confirmed["remark"], "手填\n备注")
        weekly = weekly_service.get_list(self.db, {"week_start": "2026-12-07", "limit": 50}, viewer="别人")
        shown = next(item for item in weekly["items"] if item["project_code"] == "P-HAND")
        self.assertEqual(shown["remark"], "手填\n备注")

        scheme_saved = handoff.confirm_handoff(self.db, scheme["source_key"], "2026-12-07", actor="李婉绮")
        self.assertEqual(scheme_saved["remark"], "确认前备注")
        scheme_row = self.db.scalar(select(MolecularLnpWeekly).where(MolecularLnpWeekly.source_key == scheme["source_key"]))
        self.assertEqual(scheme_row.remark, "确认前备注")
        self.assertIsNone(self.db.scalar(select(MolecularLnpWeekly).where(
            MolecularLnpWeekly.source_key == f"handoff-remark|{scheme['source_key']}"
        )))
        weekly_scheme = weekly_service.get_list(self.db, {"week_start": "2026-12-07", "limit": 50}, viewer="别人")
        self.assertEqual(
            next(item for item in weekly_scheme["items"] if item["project_code"] == "P-SCHEME")["remark"],
            "确认前备注",
        )
        scheme_row.remark = "每周后写"
        self.db.commit()
        again_scheme = handoff.confirm_handoff(self.db, scheme["source_key"], "2026-12-07", actor="李婉绮")
        self.assertEqual(again_scheme["remark"], "每周后写")
        self.db.refresh(scheme_row)
        self.assertEqual(scheme_row.remark, "每周后写")
        listed_confirmed = handoff.list_handoff(self.db, "2026-12-07", viewer="李婉绮")
        self.assertEqual(
            next(item for item in listed_confirmed["items"] if item["project_code"] == "P-SCHEME")["remark"],
            "每周后写",
        )
        with self.assertRaisesRegex(ValueError, "确认后不能再改备注"):
            handoff.save_handoff_remark(
                self.db, scheme["source_key"], "2026-12-07", "确认后再改", actor="王五",
            )
        self.db.refresh(scheme_row)
        self.assertEqual(scheme_row.remark, "每周后写")

        with self.assertRaisesRegex(ValueError, "确认后不能再改备注"):
            handoff.add_manual(self.db, {
                "source_key": added["source_key"],
                "week_start": "2026-12-07",
                "order_kind": "常规",
                "project_code": "P-HAND",
                "single_amount": "8",
                "remark": "改过\n备注",
            }, actor="王五")
        with self.assertRaisesRegex(ValueError, "确认后不能再改备注"):
            handoff.save_handoff_remark(
                self.db, added["source_key"], "2026-12-07", "改过\n备注", actor="王五",
            )
        row = self.db.get(MolecularLnpWeekly, confirmed["id"])
        self.assertEqual(row.status, "已确认")
        self.assertEqual(row.remark, "手填\n备注")

        omitted = handoff.add_manual(self.db, {
            "source_key": added["source_key"],
            "week_start": "2026-12-07",
            "order_kind": "常规",
            "project_code": "P-HAND",
            "single_amount": "9",
        }, actor="王五")
        self.assertEqual(omitted["remark"], "手填\n备注")
        self.assertEqual(omitted["single_amount"], "9")
        self.db.refresh(kept)
        self.db.refresh(confirmed_old)
        self.assertIsNone(kept.remark)
        self.assertIsNone(confirmed_old.remark)

        output, _filename = handoff.export_handoff(self.db, "2026-12-07", [added["source_key"]])
        headers = [cell.value for cell in load_workbook(output).active[1]]
        self.assertNotIn("备注", headers)

    def test_manual_handoff_dose_date_writes_weekly_and_skips_old_empty_rows(self):
        self.db.add(SerumImmProject(experiment_id="E-DD", project_code="P-SCHEME", target_name="VISTA", owner="王五"))
        self.db.add(SerumImmMouse(experiment_id="E-DD", group_id="G1", mouse_count="10", cage_position="方案笼"))
        self.db.add(SerumImmAntigen(
            experiment_id="E-DD", antigen_id="A1", antigen_name="h-LNP", antigen_type="LNP", species="人",
        ))
        self.db.add(SerumImmStep(
            experiment_id="E-DD", group_id="G1", antigen_id="A1", stage_name="一免",
            antigen_dose="10ug", injection_volume="100ul", date_actual="2026-12-08",
        ))
        old_empty = MolecularLnpWeekly(
            source_key="manual|2026-12-07|冲击|oldempty",
            week_start=date(2026, 12, 7),
            project_code="26D025101",
            target_name="CD70",
            remark="12.25冲击免疫",
            owner_name="李婉绮",
            status="待确认",
            dose_date=None,
        )
        old_other = MolecularLnpWeekly(
            source_key="manual|2026-12-07|冲击|oldtm",
            week_start=date(2026, 12, 7),
            project_code="26D033101",
            target_name="TM4SF5",
            remark="12.24冲击",
            owner_name="李婉绮",
            status="待确认",
            dose_date=None,
        )
        self.db.add_all([old_empty, old_other])
        self.db.commit()

        listed = handoff.list_handoff(self.db, "2026-12-07", viewer="李婉绮")
        scheme = next(item for item in listed["items"] if item["project_code"] == "P-SCHEME")
        self.assertNotIn("dose_date", scheme)
        old_item = next(item for item in listed["items"] if item["source_key"] == old_empty.source_key)
        self.assertIsNone(old_item["dose_date"])
        self.db.refresh(old_empty)
        self.db.refresh(old_other)
        self.assertIsNone(old_empty.dose_date)
        self.assertIsNone(old_other.dose_date)

        with self.assertRaisesRegex(ValueError, "给药日期格式不正确"):
            handoff.add_manual(self.db, {
                "week_start": "2026-12-07", "order_kind": "冲击", "project_code": "P-BAD",
                "dose_date": "12.25", "remark": "12.25冲击免疫",
            }, actor="李婉绮")
        with self.assertRaisesRegex(ValueError, "给药日期格式不正确"):
            handoff.add_manual(self.db, {
                "week_start": "2026-12-07", "order_kind": "冲击", "project_code": "P-BAD2",
                "dose_date": "2026-13-01",
            }, actor="李婉绮")
        with self.assertRaisesRegex(ValueError, "给药日期格式不正确"):
            handoff.add_manual(self.db, {
                "week_start": "2026-12-07", "order_kind": "冲击", "project_code": "P-BAD3",
                "dose_date": "2026-12-25T00:00:00",
            }, actor="李婉绮")
        self.assertIsNone(self.db.scalar(select(MolecularLnpWeekly).where(MolecularLnpWeekly.project_code == "P-BAD")))

        guessed = handoff.add_manual(self.db, {
            "week_start": "2026-12-07",
            "order_kind": "冲击",
            "project_code": "P-GUESS",
            "remark": "12.25冲击免疫",
        }, actor="李婉绮")
        self.assertIsNone(guessed["dose_date"])
        guessed_row = self.db.scalar(select(MolecularLnpWeekly).where(MolecularLnpWeekly.source_key == guessed["source_key"]))
        self.assertIsNone(guessed_row.dose_date)

        added = handoff.add_manual(self.db, {
            "week_start": "2026-12-07",
            "order_kind": "冲击",
            "project_code": "P-DATE",
            "target_name": "CD70",
            "owner_name": "李婉绮",
            "dose_date": "2026-12-25",
            "remark": "12.25冲击免疫",
        }, actor="李婉绮")
        self.assertEqual(added["dose_date"], "2026-12-25")
        hidden = weekly_service.get_list(self.db, {"week_start": "2026-12-07", "limit": 50}, viewer="别人")
        self.assertNotIn("P-DATE", [item["project_code"] for item in hidden["items"]])

        blank = handoff.add_manual(self.db, {
            "week_start": "2026-12-07",
            "order_kind": "常规",
            "project_code": "P-EMPTY",
            "owner_name": "李婉绮",
            "dose_date": "",
        }, actor="李婉绮")
        self.assertIsNone(blank["dose_date"])

        edited = handoff.add_manual(self.db, {
            "source_key": added["source_key"],
            "week_start": "2026-12-07",
            "order_kind": "冲击",
            "project_code": "P-DATE",
            "target_name": "CD70",
            "owner_name": "李婉绮",
            "dose_date": "2026-12-24",
            "remark": "12.25冲击免疫",
        }, actor="李婉绮")
        self.assertEqual(edited["dose_date"], "2026-12-24")
        listed_again = handoff.list_handoff(self.db, "2026-12-07", viewer="李婉绮")
        self.assertEqual(
            next(item for item in listed_again["items"] if item["source_key"] == added["source_key"])["dose_date"],
            "2026-12-24",
        )

        with self.assertRaisesRegex(ValueError, "系统带出的行不能改"):
            handoff.add_manual(self.db, {
                "source_key": scheme["source_key"],
                "week_start": "2026-12-07",
                "order_kind": "常规",
                "project_code": "P-SCHEME",
                "dose_date": "2026-12-11",
            }, actor="李婉绮")

        confirmed = handoff.confirm_handoff(self.db, added["source_key"], "2026-12-07", actor="李婉绮")
        self.assertEqual(confirmed["status"], "已确认")
        self.assertEqual(confirmed["dose_date"], "2026-12-24")
        weekly = weekly_service.get_list(self.db, {"week_start": "2026-12-07", "limit": 50}, viewer="别人")
        shown = next(item for item in weekly["items"] if item["project_code"] == "P-DATE")
        self.assertEqual(shown["dose_date"], "2026-12-24")

        empty_confirmed = handoff.confirm_handoff(self.db, blank["source_key"], "2026-12-07", actor="李婉绮")
        self.assertIsNone(empty_confirmed["dose_date"])
        weekly_empty = weekly_service.get_list(self.db, {"week_start": "2026-12-07", "limit": 50}, viewer="别人")
        self.assertIsNone(next(item for item in weekly_empty["items"] if item["project_code"] == "P-EMPTY")["dose_date"])

        kept = handoff.add_manual(self.db, {
            "source_key": added["source_key"],
            "week_start": "2026-12-07",
            "order_kind": "冲击",
            "project_code": "P-DATE",
            "owner_name": "李婉绮",
            "dose_date": "2026-12-26",
        }, actor="李婉绮")
        self.assertTrue(kept["confirmed"])
        self.assertEqual(kept["dose_date"], "2026-12-26")
        weekly_kept = weekly_service.get_list(self.db, {"week_start": "2026-12-07", "limit": 50}, viewer="别人")
        self.assertEqual(next(item for item in weekly_kept["items"] if item["project_code"] == "P-DATE")["dose_date"], "2026-12-26")

        scheme_saved = handoff.confirm_handoff(self.db, scheme["source_key"], "2026-12-07", actor="李婉绮")
        self.assertEqual(scheme_saved["dose_date"], "2026-12-08")
        scheme_row = self.db.scalar(select(MolecularLnpWeekly).where(MolecularLnpWeekly.source_key == scheme["source_key"]))
        self.assertEqual(scheme_row.dose_date, date(2026, 12, 8))

        handoff.list_handoff(self.db, "2026-12-07", viewer="李婉绮")
        weekly_service.generate_week(self.db, date(2026, 12, 7))
        weekly_service.get_list(self.db, {"week_start": "2026-12-07", "limit": 50}, viewer="别人")
        self.db.refresh(old_empty)
        self.db.refresh(old_other)
        self.db.refresh(guessed_row)
        self.db.refresh(scheme_row)
        self.assertIsNone(old_empty.dose_date)
        self.assertIsNone(old_other.dose_date)
        self.assertIsNone(guessed_row.dose_date)
        self.assertEqual(scheme_row.dose_date, date(2026, 12, 8))
        listed_old = handoff.list_handoff(self.db, "2026-12-07", viewer="李婉绮")
        self.assertIsNone(next(item for item in listed_old["items"] if item["source_key"] == old_empty.source_key)["dose_date"])

        output, _filename = handoff.export_handoff(self.db, "2026-12-07", [added["source_key"]])
        headers = [cell.value for cell in load_workbook(output).active[1]]
        self.assertNotIn("给药日期", headers)
        self.assertNotIn("要打的日期", headers)

    def test_scheme_handoff_remark_uses_step_and_skips_confirmed_old_rows(self):
        self.db.add(SerumImmProject(
            experiment_id="E-RM2", project_code="P-STEP", target_name="VISTA", owner="王五",
            remark="项目备注不带",
        ))
        self.db.add(SerumImmMouse(experiment_id="E-RM2", group_id="G1", mouse_count="4", cage_position="笼"))
        self.db.add(SerumImmMouse(experiment_id="E-RM2", group_id="G2", mouse_count="6", cage_position="笼2"))
        self.db.add(SerumImmAntigen(
            experiment_id="E-RM2", antigen_id="A1", antigen_name="h-LNP", antigen_type="LNP", species="人",
        ))
        self.db.add(SerumImmStep(
            experiment_id="E-RM2", group_id="G1", antigen_id="A1", stage_name="一免",
            antigen_dose="10ug", injection_volume="100ul", date_actual="2026-12-08",
            remark=" 步骤甲 ",
        ))
        self.db.add(SerumImmStep(
            experiment_id="E-RM2", group_id="G2", antigen_id="A1", stage_name="一免",
            antigen_dose="10ug", injection_volume="100ul", date_actual="2026-12-08",
            remark="步骤乙",
        ))
        self.db.add(SerumImmProject(
            experiment_id="E-RM3", project_code="P-SAME", target_name="PD1", owner="王五",
            remark="另一项目备注",
        ))
        self.db.add(SerumImmMouse(experiment_id="E-RM3", group_id="G1", mouse_count="3", cage_position="笼3"))
        self.db.add(SerumImmAntigen(
            experiment_id="E-RM3", antigen_id="A1", antigen_name="p-LNP", antigen_type="LNP", species="鼠",
        ))
        self.db.add(SerumImmStep(
            experiment_id="E-RM3", group_id="G1", antigen_id="A1", stage_name="一免",
            antigen_dose="2ug", injection_volume="50ul", date_actual="2026-12-09",
            remark="同一步骤备注",
        ))
        self.db.add(SerumImmProject(
            experiment_id="E-RM4", project_code="P-OK", target_name="CD3", owner="王五",
            remark="项目备注仍不带",
        ))
        self.db.add(SerumImmMouse(experiment_id="E-RM4", group_id="G1", mouse_count="2", cage_position="笼4"))
        self.db.add(SerumImmMouse(experiment_id="E-RM4", group_id="G2", mouse_count="2", cage_position="笼5"))
        self.db.add(SerumImmAntigen(
            experiment_id="E-RM4", antigen_id="A1", antigen_name="c-LNP", antigen_type="LNP", species="人",
        ))
        self.db.add(SerumImmStep(
            experiment_id="E-RM4", group_id="G1", antigen_id="A1", stage_name="一免",
            antigen_dose="1ug", injection_volume="10ul", date_actual="2026-12-10",
            remark=" 一致备注 ",
        ))
        self.db.add(SerumImmStep(
            experiment_id="E-RM4", group_id="G2", antigen_id="A1", stage_name="一免",
            antigen_dose="1ug", injection_volume="10ul", date_actual="2026-12-10",
            remark="一致备注",
        ))
        old = MolecularLnpWeekly(
            source_key="2026-12-07|P-SAME|2026-12-09|p-LNP",
            week_start=date(2026, 12, 7),
            project_code="P-SAME",
            remark=None,
            status="已确认",
        )
        self.db.add(old)
        self.db.commit()

        listed = handoff.list_handoff(self.db, "2026-12-07", viewer="李婉绮")
        by_code = {item["project_code"]: item for item in listed["items"]}
        self.assertIsNone(by_code["P-STEP"]["remark"])
        self.assertIsNone(by_code["P-SAME"]["remark"])
        self.assertEqual(by_code["P-OK"]["remark"], "一致备注")
        confirmed = handoff.confirm_handoff(self.db, by_code["P-STEP"]["source_key"], "2026-12-07", actor="李婉绮")
        self.assertIsNone(confirmed["remark"])
        agreed = handoff.confirm_handoff(self.db, by_code["P-OK"]["source_key"], "2026-12-07", actor="李婉绮")
        self.assertEqual(agreed["remark"], "一致备注")
        self.db.refresh(old)
        self.assertIsNone(old.remark)
        self.assertEqual(old.status, "已确认")
        listed_after = handoff.list_handoff(self.db, "2026-12-07", viewer="李婉绮")
        same = next(item for item in listed_after["items"] if item["project_code"] == "P-SAME")
        self.assertTrue(same["confirmed"])
        self.assertIsNone(same["remark"])

    def test_handoff_remark_stub_skipped_by_yield_and_dropped_when_scheme_leaves(self):
        self._scheme()
        listed = handoff.list_handoff(self.db, "2026-12-07", viewer="李婉绮")
        scheme = next(item for item in listed["items"] if item["project_code"] == "P1")
        handoff.save_handoff_remark(
            self.db, scheme["source_key"], "2026-12-07", "先改备注", actor="李婉绮",
        )
        stub_key = f"handoff-remark|{scheme['source_key']}"
        stub = self.db.scalar(select(MolecularLnpWeekly).where(MolecularLnpWeekly.source_key == stub_key))
        self.assertIsNotNone(stub)
        kept = MolecularLnpWeekly(
            source_key="week-keep",
            week_start=date(2026, 12, 7),
            project_code="P-KEEP",
            dose_date=date(2026, 12, 8),
            target_name="VISTA",
            species="人",
            single_amount="10",
            lipid="SM102",
            antigen_name="h-LNP",
            segment_choice="S1",
            status="已确认",
        )
        self.db.add(kept)
        self.db.commit()

        calculated = weekly_service.calculate_week(self.db, "2026-12-07")
        self.assertEqual(calculated["calculated"], 1)
        self.assertEqual(calculated["failed"], [])
        self.db.refresh(kept)
        self.db.refresh(stub)
        self.assertEqual(kept.mrna_amount, "166")
        self.assertIsNone(stub.mrna_amount)

        checkout = weekly_service.checkout_week(self.db, "2026-12-07", applicant="杨静")
        self.assertTrue(all(note.get("project_code") for note in checkout["notes"]))
        self.assertNotIn(None, [note.get("project_code") for note in checkout["notes"]])
        self.db.refresh(stub)
        self.assertIsNone(stub.checkout_request_nos)

        for step in self.db.scalars(select(SerumImmStep).where(SerumImmStep.experiment_id == "P101")).all():
            if str(step.date_actual or "") == "2026-12-08":
                step.date_actual = "2026-12-15"
        self.db.commit()
        left = handoff.list_handoff(self.db, "2026-12-07", viewer="李婉绮")
        self.assertNotIn("P1", [item["project_code"] for item in left["items"]])
        self.assertIsNone(self.db.scalar(
            select(MolecularLnpWeekly).where(MolecularLnpWeekly.source_key == stub_key)
        ))
        self.db.refresh(kept)
        self.assertEqual(kept.remark, None)
        self.assertEqual(kept.status, "已确认")

    def test_export_handoff_writes_filtered_rows_in_given_order(self):
        self.db.add(SerumImmProject(experiment_id="E-EX1", project_code="P-EX1", target_name="PD1", owner="王五"))
        self.db.add(SerumImmMouse(experiment_id="E-EX1", group_id="G1", mouse_count="2", cage_position="笼甲"))
        self.db.add(SerumImmAntigen(
            experiment_id="E-EX1", antigen_id="A1", antigen_name="a-LNP", antigen_type="LNP", species="人",
        ))
        self.db.add(SerumImmStep(
            experiment_id="E-EX1", group_id="G1", antigen_id="A1", stage_name="一免",
            antigen_dose="10ug", injection_volume="100ul", date_actual="2026-12-08",
            adjuvant_name="ADDAVAX", lnp_prep_volume="200ul", lipid_name="ALC",
            other_component="ATP", rna_kind="mRNA",
        ))
        self.db.add(SerumImmProject(experiment_id="E-EX2", project_code="P-EX2", target_name="CD19", owner="李婉绮"))
        self.db.add(SerumImmMouse(experiment_id="E-EX2", group_id="G1", mouse_count="4", cage_position="笼乙"))
        self.db.add(SerumImmAntigen(
            experiment_id="E-EX2", antigen_id="A1", antigen_name="b-LNP", antigen_type="LNP", species="鼠",
        ))
        self.db.add(SerumImmStep(
            experiment_id="E-EX2", group_id="G1", antigen_id="A1", stage_name="一免",
            antigen_dose="2ug", injection_volume="50ul", date_actual="2026-12-10",
            lipid_name="SM102", rna_kind="CircRNA",
        ))
        self.db.commit()

        listed = handoff.list_handoff(self.db, "2026-12-07", viewer="王五")
        by_code = {item["project_code"]: item for item in listed["items"]}
        self.assertEqual(set(by_code), {"P-EX1", "P-EX2"})
        second = by_code["P-EX2"]
        first = by_code["P-EX1"]
        output, filename = handoff.export_handoff(self.db, "2026-12-07", [
            second["source_key"], "not-this-week", second["source_key"], first["source_key"],
        ])
        self.assertTrue(filename.startswith("免疫LNP下单中转_"))
        self.assertTrue(filename.endswith(".xlsx"))
        sheet = load_workbook(output).active
        headers = [cell.value for cell in sheet[1]]
        self.assertEqual(headers, [
            "类型", "项目号", "靶点", "免疫种属", "免疫总量", "佐剂", "LNP定容体积",
            "免疫负责人", "免疫只数", "笼位", "脂质体", "其它添加组分", "RNA种类", "区段选择",
        ])
        self.assertNotIn("操作", headers)
        self.assertEqual(sheet.max_row, 3)
        fields = [
            "order_kind", "project_code", "target_name", "species", "single_amount", "adjuvant_name",
            "lnp_prep_volume", "owner_name", "mouse_count", "cage_position", "lipid", "other_component", "rna_kind",
            "segment_choice",
        ]
        for row_index, item in enumerate((second, first), start=2):
            for col_index, field in enumerate(fields, start=1):
                got = sheet.cell(row=row_index, column=col_index).value
                self.assertEqual("" if got is None else got, excel_value(item.get(field)))
        flat = [cell.value for row in sheet.iter_rows() for cell in row]
        self.assertNotIn("E-EX1", flat)
        self.assertNotIn("E-EX2", flat)
        self.assertNotIn(first.get("project_id"), flat)
        with self.assertRaisesRegex(ValueError, "没有可导出的行"):
            handoff.export_handoff(self.db, "2026-12-07", [])
        with self.assertRaisesRegex(ValueError, "没有可导出的行"):
            handoff.export_handoff(self.db, "2026-12-07", ["not-this-week"])

    def test_handoff_list_project_id_follows_dosing_experiment(self):
        def add(experiment_id, project_code, antigen_name, day):
            self.db.add(SerumImmProject(
                experiment_id=experiment_id, project_code=project_code, target_name="T", owner="王五",
            ))
            self.db.add(SerumImmMouse(
                experiment_id=experiment_id, group_id="G1", mouse_count="4", cage_position="笼",
            ))
            self.db.add(SerumImmAntigen(
                experiment_id=experiment_id, antigen_id="A1", antigen_name=antigen_name,
                antigen_type="LNP", species="人",
            ))
            self.db.add(SerumImmStep(
                experiment_id=experiment_id, group_id="G1", antigen_id="A1", stage_name="一免",
                antigen_dose="10ug", injection_volume="100ul", date_actual=day,
            ))

        add("E-ONE", "P-ONE", "one-LNP", "2026-12-08")
        add("E-A", "P-MIX", "mix-LNP", "2026-12-08")
        add("E-B", "P-MIX", "mix-LNP", "2026-12-08")
        add("E-S1", "P-SPLIT", "s1-LNP", "2026-12-08")
        add("E-S2", "P-SPLIT", "s2-LNP", "2026-12-08")
        self.db.commit()
        only = self.db.scalar(select(SerumImmProject).where(SerumImmProject.experiment_id == "E-ONE"))
        mix_a = self.db.scalar(select(SerumImmProject).where(SerumImmProject.experiment_id == "E-A"))
        mix_b = self.db.scalar(select(SerumImmProject).where(SerumImmProject.experiment_id == "E-B"))
        left = self.db.scalar(select(SerumImmProject).where(SerumImmProject.experiment_id == "E-S1"))
        right = self.db.scalar(select(SerumImmProject).where(SerumImmProject.experiment_id == "E-S2"))
        listed = handoff.list_handoff(self.db, "2026-12-07", viewer="王五")
        grouped: dict[str, list] = {}
        for item in listed["items"]:
            grouped.setdefault(item["project_code"], []).append(item)
        self.assertEqual(grouped["P-ONE"][0]["project_id"], only.id)
        self.assertEqual(
            sorted(item["project_id"] for item in grouped["P-MIX"]),
            sorted([mix_a.id, mix_b.id]),
        )
        self.assertEqual({item["source_key"] for item in grouped["P-MIX"]}, {grouped["P-MIX"][0]["source_key"]})
        self.assertEqual(
            {item["single_amount"] for item in grouped["P-MIX"]},
            {grouped["P-MIX"][0]["single_amount"]},
        )
        saved = handoff.confirm_handoff(
            self.db, grouped["P-MIX"][0]["source_key"], "2026-12-07", actor="李婉绮",
        )
        self.assertNotIn("project_id", saved)
        self.assertEqual(saved["single_amount"], grouped["P-MIX"][0]["single_amount"])
        self.assertIsNone(saved["concentration"])
        mix_rows = self.db.scalars(
            select(MolecularLnpWeekly).where(MolecularLnpWeekly.project_code == "P-MIX")
        ).all()
        self.assertEqual(len(mix_rows), 1)
        self.assertEqual(
            sorted(item["project_id"] for item in grouped["P-SPLIT"]),
            sorted([left.id, right.id]),
        )

    def test_prep_volume_and_adjuvant_display_without_rewriting_confirmed_rows(self):
        self.db.add(SerumImmProject(experiment_id="E-V", project_code="P-V", target_name="VISTA", owner="王五"))
        self.db.add(SerumImmMouse(experiment_id="E-V", group_id="G1", mouse_count="10", cage_position="笼1"))
        self.db.add(SerumImmAntigen(
            experiment_id="E-V", antigen_id="A1", antigen_name="h-LNP(SM102)",
            antigen_type="LNP", species="人",
        ))
        step = SerumImmStep(
            experiment_id="E-V", group_id="G1", antigen_id="A1", stage_name="一免",
            antigen_dose="10ug", injection_volume="100ul", lnp_prep_volume=" 200ul ",
            adjuvant_name="ADDAVAX", lipid_name="ALC", other_component="ATP",
            rna_kind="mRNA-加尾", segment_choice=" （1-100） ",
            date_actual="2026-12-08",
        )
        self.db.add(step)
        self.db.add(SerumImmProject(experiment_id="E-N", project_code="P-N", target_name="空", owner="王五"))
        self.db.add(SerumImmMouse(experiment_id="E-N", group_id="G1", mouse_count="2", cage_position="笼空"))
        self.db.add(SerumImmAntigen(
            experiment_id="E-N", antigen_id="A1", antigen_name="n-LNP(AA)", antigen_type="LNP", species="鼠",
        ))
        blank = SerumImmStep(
            experiment_id="E-N", group_id="G1", antigen_id="A1", stage_name="一免",
            antigen_dose="1ug", injection_volume="10ul", adjuvant_name="-", date_actual="2026-12-08",
        )
        self.db.add(blank)
        self.db.add(SerumImmProject(experiment_id="E-M", project_code="P-M", target_name="混", owner="王五"))
        self.db.add(SerumImmMouse(experiment_id="E-M", group_id="G1", mouse_count="2"))
        self.db.add(SerumImmMouse(experiment_id="E-M", group_id="G2", mouse_count="2"))
        self.db.add(SerumImmAntigen(
            experiment_id="E-M", antigen_id="A1", antigen_name="m-LNP(BB)", antigen_type="LNP", species="人",
        ))
        self.db.add(SerumImmStep(
            experiment_id="E-M", group_id="G1", antigen_id="A1", stage_name="一免",
            antigen_dose="10ug", injection_volume="100ul", lnp_prep_volume="1ul",
            adjuvant_name="CFA", lipid_name="SM102", other_component="AA氨基酸",
            rna_kind="mRNA",
            date_actual="2026-12-08",
        ))
        self.db.add(SerumImmStep(
            experiment_id="E-M", group_id="G2", antigen_id="A1", stage_name="一免",
            antigen_dose="10ug", injection_volume="100ul", lnp_prep_volume="2ul",
            adjuvant_name="IFA", lipid_name="ALC", other_component="ATP",
            rna_kind="saRNA",
            date_actual="2026-12-08",
        ))
        self.db.add(SerumImmProject(experiment_id="E-B", project_code="P-B", target_name="冲击", owner="王五"))
        self.db.add(SerumImmMouse(experiment_id="E-B", group_id="G1", mouse_count="3"))
        self.db.add(SerumImmAntigen(
            experiment_id="E-B", antigen_id="A1", antigen_name="b-LNP(XX)", antigen_type="LNP", species="人",
        ))
        self.db.add(SerumImmStep(
            experiment_id="E-B", group_id="G1", antigen_id="A1", stage_name="冲击",
            antigen_dose="9ug", injection_volume="50ul", lnp_prep_volume="不进中转",
            adjuvant_name="冲击佐剂", lipid_name="不猜", other_component="ATP",
            date_actual="2026-12-09",
        ))
        self.db.add(MolecularLnpOrder(
            lnp_order_id="LNP-TEMP-V", project_code="P-TEMP", order_kind="常规", status="未开始",
        ))
        self.db.commit()

        listed = handoff.list_handoff(self.db, "2026-12-07", viewer="李婉绮")
        by_code = {item["project_code"]: item for item in listed["items"]}
        self.assertEqual(set(by_code), {"P-V", "P-N", "P-M"})
        self.assertNotIn("P-B", by_code)
        self.assertEqual(by_code["P-V"]["prepared_concentration"], "10ug/100ul")
        self.assertEqual(by_code["P-V"]["lnp_prep_volume"], "200ul")
        self.assertEqual(by_code["P-V"]["adjuvant_name"], "ADDAVAX")
        self.assertEqual(by_code["P-V"]["lipid"], "ALC")
        self.assertEqual(by_code["P-V"]["other_component"], "ATP")
        self.assertEqual(by_code["P-V"]["rna_kind"], "mRNA-加尾")
        self.assertEqual(by_code["P-V"]["segment_choice"], "（1-100）")
        self.assertEqual(by_code["P-N"]["adjuvant_name"], "无")
        self.assertIsNone(by_code["P-N"]["lnp_prep_volume"])
        self.assertIsNone(by_code["P-N"]["lipid"])
        self.assertIsNone(by_code["P-N"]["other_component"])
        self.assertIsNone(by_code["P-N"]["rna_kind"])
        self.assertIsNone(by_code["P-N"]["segment_choice"])
        self.assertEqual(by_code["P-M"]["prepared_concentration"], "10ug/100ul")
        self.assertIsNone(by_code["P-M"]["lnp_prep_volume"])
        self.assertIsNone(by_code["P-M"]["adjuvant_name"])
        self.assertIsNone(by_code["P-M"]["lipid"])
        self.assertIsNone(by_code["P-M"]["other_component"])
        self.assertIsNone(by_code["P-M"]["rna_kind"])
        self.db.refresh(blank)
        self.assertEqual(blank.adjuvant_name, "-")

        saved = handoff.confirm_handoff(self.db, by_code["P-V"]["source_key"], "2026-12-07", actor="李婉绮")
        self.assertIsNone(saved["concentration"])
        self.assertIsNone(saved.get("lnp_prep_volume"))
        self.assertEqual(saved.get("rna_kind"), "mRNA-加尾")
        self.assertEqual(saved.get("segment_choice"), "（1-100）")
        self.assertIsNone(saved.get("adjuvant_name"))
        self.assertIsNone(saved.get("mouse_count"))
        self.assertIsNone(saved.get("other_component"))
        row = self.db.scalar(select(MolecularLnpWeekly).where(MolecularLnpWeekly.project_code == "P-V"))
        row.qc_encapsulation = "包"
        row.qc_concentration = "浓"
        row.qc_particle_size = "径"
        row.remark = "注"
        self.db.add(MolecularLnpOrder(
            lnp_order_id="LNP-OLD-B", source_key="boost:DSC-OLD", order_kind="冲击",
            project_code="P-B", species="人", status="未开始",
        ))
        self.db.commit()
        order_service.pull_from_scheme(self.db, created_by="测试")
        orders = order_service.get_list(self.db, {"limit": 50})
        order_by_code = {item["project_code"]: item for item in orders["items"]}
        self.assertEqual(order_by_code["P-V"]["adjuvant_name"], "ADDAVAX")
        self.assertEqual(order_by_code["P-V"]["lnp_prep_volume"], "200ul")
        self.assertEqual(order_by_code["P-V"]["lipid"], "ALC")
        self.assertEqual(order_by_code["P-V"]["other_component"], "ATP")
        self.assertEqual(order_by_code["P-V"]["rna_kind"], "mRNA-加尾")
        self.assertNotIn("segment_choice", order_by_code["P-V"])
        self.assertIsNone(order_by_code["P-V"]["concentration"])
        self.assertEqual(order_by_code["P-N"]["adjuvant_name"], "无")
        self.assertIsNone(order_by_code["P-N"]["lipid"])
        self.assertEqual(order_by_code["P-B"]["lnp_prep_volume"], "不进中转")
        self.assertEqual(order_by_code["P-B"]["adjuvant_name"], "冲击佐剂")
        self.assertIsNone(order_by_code["P-B"]["lipid"])
        self.assertIsNone(order_by_code["P-B"]["other_component"])
        self.assertEqual(order_by_code["P-B"]["species"], "人")
        self.assertEqual(order_by_code["P-B"]["order_kind"], "冲击")
        boost_rows = self.db.scalars(
            select(MolecularLnpOrder).where(MolecularLnpOrder.project_code == "P-B")
        ).all()
        self.assertEqual(len(boost_rows), 1)
        self.assertEqual(boost_rows[0].species, "人")
        self.assertIsNone(order_by_code["P-TEMP"]["adjuvant_name"])
        self.assertIsNone(order_by_code["P-TEMP"]["lnp_prep_volume"])
        self.assertIsNone(order_by_code["P-TEMP"]["lipid"])
        self.assertIsNone(order_by_code["P-TEMP"]["other_component"])
        self.assertIsNone(order_by_code["P-TEMP"]["rna_kind"])
        stored = self.db.scalar(select(MolecularLnpOrder).where(MolecularLnpOrder.project_code == "P-V"))
        self.assertIsNone(stored.concentration)
        self.assertIsNone(stored.project_level)
        self.assertIsNone(stored.mrna_type)
        self.assertNotIn("lnp_prep_volume", stored.to_dict())
        self.assertNotIn("adjuvant_name", stored.to_dict())
        self.assertEqual(stored.lipid, "ALC")
        self.assertEqual(stored.other_component, "ATP")
        self.assertNotIn("rna_kind", stored.to_dict())

        step.lnp_prep_volume = "300ul"
        step.lipid_name = "改了"
        step.segment_choice = "（200-300）"
        self.db.add(MolecularMrnaStock(
            project_code="P-V", target_name="VISTA", species="人", batch_no="old",
            segment="（1-100）", mrna_category="mRNA-加尾", conc="3", inbound_total="100", outbound_total="0",
        ))
        self.db.add(MolecularMrnaStock(
            project_code="P-V", target_name="VISTA", species="人", batch_no="new",
            segment="（200-300）", mrna_category="mRNA-加尾", conc="7", inbound_total="100", outbound_total="0",
        ))
        self.db.commit()
        weekly = weekly_service.get_list(self.db, {"week_start": "2026-12-07", "limit": 50}, viewer="别人")
        shown = next(item for item in weekly["items"] if item["project_code"] == "P-V")
        self.assertEqual(shown["lnp_prep_volume"], "300ul")
        self.assertEqual(shown["segment_choice"], "（200-300）")
        self.assertEqual(shown["mrna_conc"], "7")
        self.assertEqual(shown["single_amount"], "100")
        self.db.refresh(row)
        self.assertEqual(row.lipid, "ALC")
        self.assertIsNone(row.lnp_prep_volume)
        self.assertEqual(row.segment_choice, "（1-100）")
        self.assertEqual(row.mrna_conc, "7")
        self.assertIsNone(row.adjuvant_name)
        self.assertEqual(row.qc_encapsulation, "包")
        self.assertEqual(row.qc_concentration, "浓")
        self.assertEqual(row.qc_particle_size, "径")
        self.assertEqual(row.remark, "注")
        self.assertIsNone(row.concentration)
        weekly_service.generate_week(self.db, date(2026, 12, 7))
        self.db.refresh(row)
        self.assertEqual(row.single_amount, "100")
        self.assertEqual(row.owner_name, "王五")
        self.assertEqual(row.qc_encapsulation, "包")
        self.assertEqual(row.remark, "注")

    def test_open_fills_blank_owner_and_leaves_confirmed_blank(self):
        self._scheme()
        self.db.add(SerumImmProject(experiment_id="EXP-NO-CODE", project_code=None, target_name="CD3", owner="王五"))
        self.db.add(SerumImmMouse(experiment_id="EXP-NO-CODE", group_id="G1", mouse_count="4", cage_position="笼C"))
        self.db.add(SerumImmAntigen(experiment_id="EXP-NO-CODE", antigen_id="A1", antigen_name="CD3-LNP", antigen_type="LNP", species="人"))
        self.db.add(SerumImmStep(experiment_id="EXP-NO-CODE", group_id="G1", antigen_id="A1", antigen_dose="5", date_actual="2026-12-09"))
        self.db.add(SerumImmProject(experiment_id="EXP-UNRELATED", project_code="P-UNRELATED", target_name="X", owner="路人"))
        self.db.commit()
        row = _seed_open_weekly(self.db, owner_name=None)
        exp_row = _seed_open_weekly(
            self.db,
            source_key="2026-12-07|exp:EXP-NO-CODE|2026-12-09|CD3-LNP",
            project_code=None,
            dose_date=date(2026, 12, 9),
            target_name="CD3",
            antigen_name="CD3-LNP",
            owner_name=None,
        )
        listed = weekly_service.get_list(self.db, {"week_start": "2026-12-07"}, viewer="李婉绮")
        self.assertEqual(listed["total"], 0)
        self.assertNotIn("progress", listed)
        self.db.refresh(row)
        self.db.refresh(exp_row)
        self.assertEqual(row.owner_name, "李婉绮")
        self.assertEqual(exp_row.owner_name, "王五")
        weekly_service.confirm(self.db, {"id": row.id}, confirmed_by="李婉绮")
        row.owner_name = None
        self.db.commit()
        yang = weekly_service.get_list(self.db, {"week_start": "2026-12-07"}, viewer="杨静")
        self.assertEqual(yang["total"], 1)
        self.assertFalse(yang["progress"]["all_confirmed"])
        self.db.refresh(row)
        self.assertIsNone(row.owner_name)
        self.assertEqual(row.status, "已确认")

    def test_confirmed_viewer_sorts_boost_then_lipid_target_species(self):
        specs = [
            ("P-ALC", "E-ALC", "MMM", "LNP(ALC)", "ALC", "鼠", "一免"),
            ("P-SM-H", "E-SM-H", "AAA", "LNP(SM102)", "SM102", "人", "一免"),
            ("P-SM-B", "E-SM-B", "AAA", "LNP(SM102)", "SM102", "", "一免"),
            ("P-SM-M", "E-SM-M", "ZZZ", "LNP(SM102)", "SM102", "猴", "一免"),
            ("P-NO", "E-NO", "AAA", "mRNA-LNP", None, "人", "一免"),
            ("P-BOOST", "E-BOOST", "QQQ", "LNP(SM102)", "SM102", "人", "冲击免疫"),
        ]
        for code, experiment_id, target, antigen_name, _lipid, species, stage in specs:
            self.db.add(SerumImmProject(
                experiment_id=experiment_id, project_code=code, target_name=target, owner="李婉绮",
            ))
            self.db.add(SerumImmAntigen(
                experiment_id=experiment_id, antigen_id="A1", antigen_name=antigen_name,
                antigen_type="LNP", species=species or None,
            ))
            self.db.add(SerumImmStep(
                experiment_id=experiment_id, group_id="G1", antigen_id="A1",
                stage_name=stage, date_actual="2026-12-08", antigen_dose="1",
            ))
            self.db.add(MolecularLnpWeekly(
                source_key=f"2026-12-07|{code}|2026-12-08|{antigen_name}",
                week_start=date(2026, 12, 7),
                project_code=code,
                dose_date=date(2026, 12, 8),
                target_name=target,
                species=species or None,
                lipid=_lipid,
                antigen_name=antigen_name,
                status="已确认",
                owner_name="李婉绮",
            ))
        self.db.commit()
        plain = weekly_service.get_list(self.db, {"week_start": "2026-12-07", "limit": 50}, viewer="李婉绮")
        self.assertEqual(
            [item["project_code"] for item in plain["items"]],
            ["P-ALC", "P-SM-H", "P-SM-B", "P-SM-M", "P-NO", "P-BOOST"],
        )
        self.assertTrue(all("boost_label" not in item for item in plain["items"]))
        yang = weekly_service.get_list(self.db, {"week_start": "2026-12-07", "limit": 50}, viewer="杨静")
        self.assertEqual(
            [item["project_code"] for item in yang["items"]],
            ["P-BOOST", "P-ALC", "P-SM-H", "P-SM-B", "P-SM-M", "P-NO"],
        )
        self.assertEqual(yang["items"][0]["boost_label"], "冲击")
        self.assertEqual(yang["items"][0]["order_kind"], "冲击")
        self.assertTrue(all("boost_label" not in item for item in yang["items"][1:]))
        liang = weekly_service.get_list(self.db, {"week_start": "2026-12-07", "limit": 50}, viewer="梁晓东")
        self.assertEqual(
            [item["project_code"] for item in liang["items"]],
            [item["project_code"] for item in yang["items"]],
        )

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

    def test_list_and_generate_open_next_week_on_saturday_handoff_stays(self):
        clock = datetime(2026, 12, 12, 15, 37)
        with (
            patch("modules.molecular_cell.lnp.weekly_service.now_local", return_value=clock),
            patch("modules.molecular_cell.lnp.handoff.now_local", return_value=clock),
        ):
            listed = weekly_service.get_list(self.db, {})
            pinned = weekly_service.get_list(self.db, {"week_start": "2026-12-07"})
            transferred = handoff.list_handoff(self.db, None, viewer="王五")
            with patch("modules.molecular_cell.lnp.weekly_service.weekly_drafts", return_value=[]) as drafted:
                made = weekly_routes.generate_rows(None, self.db)
                explicit = weekly_routes.generate_rows(
                    weekly_routes.ListRequest.model_validate({"week_start": "2026-12-12"}),
                    self.db,
                )
        self.assertEqual(listed["week_start"], "2026-12-14")
        self.assertEqual(pinned["week_start"], "2026-12-07")
        self.assertEqual([call.args[4] for call in drafted.call_args_list], [date(2026, 12, 14), date(2026, 12, 7)])
        self.assertEqual(made["code"], 0)
        self.assertEqual(explicit["code"], 0)
        self.assertEqual(transferred["week_start"], "2026-12-07")
        self.assertEqual(transferred["week_label"], "12.7-12.13")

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
        with patch("modules.molecular_cell.lnp.order_service.regular_drafts", return_value=fake_order_drafts):
            pulled = order_service.pull_from_scheme(self.db, created_by="测试员")
        self.assertEqual((pulled["created"], pulled["updated"]), (1, 1))

        weekly_prefix = "2026-12-07|" + ("W" * 520)
        fake_weekly_drafts = [
            {"source_key": f"{weekly_prefix}|1", "project_code": "P1", "dose_date": date(2026, 12, 8), "target_name": "VISTA"},
            {"source_key": f"{weekly_prefix}|2", "project_code": "P1", "dose_date": date(2026, 12, 9), "target_name": "VISTA"},
        ]
        with patch("modules.molecular_cell.lnp.weekly_service.weekly_drafts", return_value=fake_weekly_drafts):
            generated = weekly_service.generate_week(self.db, date(2026, 12, 7))
        self.assertEqual((generated["created"], generated["updated"]), (0, 0))

    def test_order_status_keeps_the_seven_options(self):
        saved = order_service.save(self.db, {"status": "线性完成"})
        self.assertEqual(saved["status"], "线性完成")
        with self.assertRaisesRegex(ValueError, "状态不正确"):
            order_service.save(self.db, {"id": saved["id"], "status": "已完成"})

    def test_refresh_keeps_uploaded_qc(self):
        self._scheme()
        row = _seed_open_weekly(self.db)
        row.qc_encapsulation = "88%"
        self.db.commit()
        self.db.execute(update(SerumImmStep).where(SerumImmStep.group_id == "G1").values(antigen_dose="100"))
        self.db.commit()
        weekly_service.generate_week(self.db, date(2026, 12, 7))
        self.db.refresh(row)
        self.assertEqual(row.qc_encapsulation, "88%")
        self.assertNotEqual(row.single_amount, "37")
        self.assertEqual(row.status, "待确认")

    @mock_download_drm
    def test_weekly_qc_upload_rejects_the_whole_file(self):
        self._scheme()
        row = _seed_open_weekly(self.db)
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
            status="已确认",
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
        response = weekly_service.export_week(self.db, {"ids": [row.id]})
        book = load_workbook(io.BytesIO(unpack_download(response.body)))
        stamp = f"{today_local().strftime('%Y%m%d')}LNP-mRNA交接单"
        self.assertEqual(book.active["A1"].value, stamp)
        exported = [cell.value for cell in next(book.active.iter_rows(min_row=2, max_row=2))]
        self.assertEqual(exported[0], "类型")
        self.assertEqual(exported[1], "要打的日期")
        self.assertIn("种属", exported)
        self.assertIn("包封率", exported)
        self.assertIn("粒径", exported)

    @mock_download_drm
    def test_batch_stock_places_holes_and_checkout_does_not_deduct(self):
        _seed_stock_order(
            self.db, code="P1", target="VISTA", species="人", segment="",
            lipid="SM102", single_amount="0", order_no="LNP-P1",
        )
        _seed_stock_order(
            self.db, code="P2", target="PD1", species="鼠", segment="",
            lipid="SM102", single_amount="0", order_no="LNP-P2",
        )
        content = _xlsx(
            [*library_service.STOCK_HEADERS, "库存位置", "库编号"],
            [
                ["P1", "VISTA", "人", "mRNA", "", "B1", "100", "", "282", "", "", "9-9-9-Z9", "M001"],
                ["P2", "PD1", "鼠", "", "", "B2", "100", "", "141", "", ""],
                ["P9", "VISTA", "人", "", "", "B1", "100", "", "141", "", ""],
            ],
        )
        result = library_service.import_stocks(self.db, content, "in.xlsx", created_by="杨静")
        self.assertEqual(result["created"], 2)
        self.assertEqual(len(result["failed"]), 1)
        vista = self.db.scalar(select(MolecularMrnaStock).where(MolecularMrnaStock.target_name == "VISTA"))
        self.assertEqual(vista.project_code, "P1")
        self.assertIsNone(vista.library_no)
        self.assertEqual(vista.mrna_category, "mRNA")
        self.assertEqual(list(vista.locations), ["1-1-1-A1", "1-1-1-A2"])
        pd1 = self.db.scalar(select(MolecularMrnaStock).where(MolecularMrnaStock.target_name == "PD1"))
        self.assertEqual(pd1.project_code, "P2")
        self.assertEqual(list(pd1.locations), ["1-1-1-A3"])
        self.assertEqual(vista.outbound_total, "0.0")
        requested = library_service.import_checkouts(self.db, _xlsx(
            ["靶点名称", "批号", "出库量"],
            [["VISTA", "B1", "3"], ["没有", "B9", "1"]],
        ), "out.xlsx", applicant="实验员")
        self.assertEqual(requested["created"], 1)
        self.assertEqual(requested["failed"][0]["reason"], "没有对上的库存")
        self.db.refresh(vista)
        self.assertEqual(vista.outbound_total, "0.0")
        checkout = self.db.scalar(select(MolecularMrnaCheckout))
        self.assertEqual(checkout.status, "待审核")
        self.assertEqual(checkout.quantity, "3")
        exported = library_service.export_checkouts(self.db, {"ids": [checkout.id]})
        book = load_workbook(io.BytesIO(unpack_download(exported.body)))
        header = [cell.value for cell in next(book.active.iter_rows(max_row=1))]
        self.assertEqual(header[-1], "库位置")
        values = next(book.active.iter_rows(min_row=2, max_row=2, values_only=True))
        self.assertEqual(values[-1], "1-1-1-A1、1-1-1-A2")

    def test_blank_order_qty_copies_only_one_matching_lnp_total(self):
        self.db.add(SerumImmProject(experiment_id="E-Q", project_code="PQ", target_name="VISTA"))
        self.db.add(SerumImmAntigen(
            experiment_id="E-Q", antigen_id="A1", antigen_name="vista-LNP", antigen_type="LNP", species="人",
        ))
        self.db.add(SerumImmAntigen(
            experiment_id="E-Q", antigen_id="A2", antigen_name="pd1-LNP", antigen_type="LNP", species="人",
        ))
        self.db.add(SerumImmStep(
            experiment_id="E-Q", group_id="G1", antigen_id="A1", antigen_dose="1",
            stage_name="初免", segment_choice=" （1-100） ",
        ))
        self.db.add(SerumImmStep(
            experiment_id="E-Q", group_id="G1", antigen_id="A2", antigen_dose="1",
            stage_name="加强", segment_choice="S2",
        ))
        self.db.add(SerumImmStep(
            experiment_id="E-Q", group_id="G1", antigen_id="A1", antigen_dose="1",
            stage_name="冲击", segment_choice="冲击段",
        ))
        self.db.add(MolecularLnpOrder(
            lnp_order_id="LNP-261215-ONE", order_kind="常规", status="未开始",
            project_code="PQ", target_name="VISTA", species="人",
            source_key="regular:PQ|vista-LNP", mrna_total="48",
        ))
        self.db.add(MolecularLnpOrder(
            lnp_order_id="LNP-261215-OTHER", order_kind="常规", status="未开始",
            project_code="PQ", target_name="VISTA", species="人",
            source_key="regular:PQ|pd1-LNP", mrna_total="99",
        ))
        self.db.add(MolecularLnpOrder(
            lnp_order_id="LNP-261215-BOOST", order_kind="冲击", status="未开始",
            project_code="PQ", target_name="VISTA", species="人",
            source_key="boost:DSC-Q", mrna_total="7",
        ))
        self.db.commit()
        saved = library_service.save(self.db, {
            "project_code": " PQ ", "target_name": "VISTA", "species": "人",
            "segment": "（1-100）", "batch_no": "B1", "tube_count": "1",
        })
        self.assertEqual(saved["order_qty"], "48")
        other = library_service.save(self.db, {
            "project_code": "PQ", "target_name": "VISTA", "species": "人",
            "segment": "S2", "batch_no": "B2", "tube_count": "1",
        })
        self.assertEqual(other["order_qty"], "99")
        boost = library_service.save(self.db, {
            "project_code": "PQ", "target_name": "VISTA", "species": "人",
            "segment": "冲击段", "batch_no": "B3", "tube_count": "1",
        })
        self.assertEqual(boost["order_qty"], "7")
        hand = library_service.save(self.db, {
            "project_code": "PQ", "target_name": "VISTA", "species": "人",
            "segment": "（1-100）", "batch_no": "B4", "order_qty": "3", "tube_count": "1",
        })
        self.assertEqual(hand["order_qty"], "3")
        missed = library_service.save(self.db, {
            "project_code": "PQ", "target_name": "VISTA", "species": "人",
            "segment": "没有", "batch_no": "B5", "tube_count": "1",
        })
        self.assertIsNone(missed["order_qty"])
        self.db.add(MolecularLnpOrder(
            lnp_order_id="LNP-261215-DUP", order_kind="常规", status="未开始",
            project_code="PQ", target_name="VISTA", species="人",
            source_key="regular:PQ|vista-LNP-again", antigen_name="vista-LNP", mrna_total="12",
        ))
        self.db.commit()
        # 来源键里的抗原名对不上方案，这张区段按空。入库区段是（1-100），对不上，不算第二张。
        still = library_service.save(self.db, {
            "project_code": "PQ", "target_name": "VISTA", "species": "人",
            "segment": "（1-100）", "batch_no": "B6", "tube_count": "1",
        })
        self.assertEqual(still["order_qty"], "48")
        self.db.add(MolecularLnpOrder(
            lnp_order_id="LNP-261215-SAME", order_kind="常规", status="未开始",
            project_code="PQ", target_name="VISTA", species="人",
            source_key="regular:PQ", mrna_total="60",
        ))
        self.db.commit()
        # 没有抗原后缀的常规单会看到两个区段，区段不一致，不算第二张。
        kept_unique = library_service.save(self.db, {
            "project_code": "PQ", "target_name": "VISTA", "species": "人",
            "segment": "（1-100）", "batch_no": "B7", "tube_count": "1",
        })
        self.assertEqual(kept_unique["order_qty"], "48")
        created = library_service.save(self.db, {})
        self.assertIsNone(created["order_qty"])
        library_service.save(self.db, {"id": created["id"], "project_code": "PQ", "batch_no": "STEP"})
        library_service.save(self.db, {"id": created["id"], "target_name": "VISTA"})
        # 区段还空，只对上抗原名对不上的那张（区段按空）。已经写入的下单量，后面改区段也不覆盖。
        named = library_service.save(self.db, {"id": created["id"], "species": "人"})
        self.assertEqual(named["order_qty"], "12")
        stepped = library_service.save(self.db, {"id": created["id"], "segment": "（1-100）"})
        self.assertEqual(stepped["order_qty"], "12")
        cleared = library_service.save(self.db, {"id": created["id"], "order_qty": ""})
        self.assertIsNone(cleared["order_qty"])
        imported = library_service.import_stocks(self.db, _xlsx(
            ["项目编号", "靶点名称", "种属", "区段", "批号", "入库浓度", "入库总量", "下单量"],
            [
                ["PQ", "VISTA", "人", "（1-100）", "IM1", "1", "1", ""],
                ["PQ", "VISTA", "人", "（1-100）", "IM2", "1", "1", "6"],
                ["PQ", "VISTA", "人", "没有", "IM3", "1", "1", ""],
            ],
        ), "in.xlsx", created_by="杨静")
        self.assertEqual(imported["created"], 3)
        self.assertEqual(imported["failed"], [])
        first = self.db.scalar(select(MolecularMrnaStock).where(MolecularMrnaStock.batch_no == "IM1"))
        second = self.db.scalar(select(MolecularMrnaStock).where(MolecularMrnaStock.batch_no == "IM2"))
        third = self.db.scalar(select(MolecularMrnaStock).where(MolecularMrnaStock.batch_no == "IM3"))
        self.assertEqual(first.order_qty, "48")
        self.assertEqual(first.segment, "（1-100）")
        self.assertEqual(second.order_qty, "6")
        self.assertIsNone(third.order_qty)
        self.db.add(MolecularLnpOrder(
            lnp_order_id="LNP-261215-TWO", order_kind="常规", status="未开始",
            project_code="PQ", target_name="VISTA", species="人",
            source_key="regular-exp:E-Q|vista-LNP", mrna_total="15",
        ))
        self.db.commit()
        many = library_service.save(self.db, {
            "project_code": "PQ", "target_name": "VISTA", "species": "人",
            "segment": "（1-100）", "batch_no": "B9", "tube_count": "1",
        })
        self.assertIsNone(many["order_qty"])
        self.db.refresh(self.db.get(MolecularMrnaStock, saved["id"]))
        self.assertEqual(self.db.get(MolecularMrnaStock, saved["id"]).order_qty, "48")
        old = MolecularMrnaStock(
            project_code="PQ", target_name="VISTA", species="人", segment="（1-100）",
            batch_no="OLD", order_qty="5",
        )
        empty = MolecularMrnaStock(
            project_code="PQ", target_name="VISTA", species="人", segment="（1-100）",
            batch_no="EMPTY",
        )
        self.db.add(old)
        self.db.add(empty)
        self.db.commit()
        library_service.get_list(self.db, {})
        self.db.refresh(old)
        self.db.refresh(empty)
        self.assertEqual(old.order_qty, "5")
        self.assertIsNone(empty.order_qty)
        untouched = library_service.save(self.db, {"id": empty.id, "tube_count": "2"})
        self.assertIsNone(untouched["order_qty"])
        kept = library_service.save(self.db, {"id": old.id, "species": "人"})
        self.assertEqual(kept["order_qty"], "5")

    def test_blank_scheme_and_stock_segments_match_only_one_order(self):
        self.db.add(SerumImmProject(experiment_id="E-E", project_code="PE", target_name="VISTA"))
        self.db.add(SerumImmAntigen(
            experiment_id="E-E", antigen_id="A1", antigen_name="blank-LNP", antigen_type="LNP", species="人",
        ))
        self.db.add(SerumImmAntigen(
            experiment_id="E-E", antigen_id="A2", antigen_name="filled-LNP", antigen_type="LNP", species="人",
        ))
        self.db.add(SerumImmAntigen(
            experiment_id="E-E", antigen_id="A3", antigen_name="mixed-LNP", antigen_type="LNP", species="人",
        ))
        self.db.add(SerumImmStep(
            experiment_id="E-E", group_id="G1", antigen_id="A1", antigen_dose="1",
            stage_name="初免", segment_choice="   ",
        ))
        self.db.add(SerumImmStep(
            experiment_id="E-E", group_id="G1", antigen_id="A1", antigen_dose="1",
            stage_name="加强", segment_choice=None,
        ))
        self.db.add(SerumImmStep(
            experiment_id="E-E", group_id="G1", antigen_id="A1", antigen_dose="1",
            stage_name="冲击", segment_choice="冲击段",
        ))
        self.db.add(SerumImmStep(
            experiment_id="E-E", group_id="G1", antigen_id="A2", antigen_dose="1",
            stage_name="初免", segment_choice="S9",
        ))
        self.db.add(SerumImmStep(
            experiment_id="E-E", group_id="G1", antigen_id="A3", antigen_dose="1",
            stage_name="初免", segment_choice="",
        ))
        self.db.add(SerumImmStep(
            experiment_id="E-E", group_id="G1", antigen_id="A3", antigen_dose="1",
            stage_name="加强", segment_choice="S1",
        ))
        self.db.add(MolecularLnpOrder(
            lnp_order_id="LNP-261215-BLANK", order_kind="常规", status="未开始",
            project_code="PE", target_name="VISTA", species="人",
            source_key="regular:PE|blank-LNP", mrna_total="21",
        ))
        self.db.add(MolecularLnpOrder(
            lnp_order_id="LNP-261215-FILLED", order_kind="常规", status="未开始",
            project_code="PE", target_name="VISTA", species="人",
            source_key="regular:PE|filled-LNP", mrna_total="80",
        ))
        self.db.add(MolecularLnpOrder(
            lnp_order_id="LNP-261215-MIXED", order_kind="常规", status="未开始",
            project_code="PE", target_name="VISTA", species="人",
            source_key="regular:PE|mixed-LNP", mrna_total="33",
        ))
        self.db.commit()
        blank = library_service.save(self.db, {
            "project_code": " PE ", "target_name": "VISTA", "species": "人",
            "segment": "  ", "batch_no": "BE1", "tube_count": "1",
        })
        self.assertEqual(blank["order_qty"], "21")
        self.assertIsNone(blank["segment"])
        omitted = library_service.save(self.db, {
            "project_code": "PE", "target_name": "VISTA", "species": "人",
            "batch_no": "BE2", "tube_count": "1",
        })
        self.assertEqual(omitted["order_qty"], "21")
        filled = library_service.save(self.db, {
            "project_code": "PE", "target_name": "VISTA", "species": "人",
            "segment": "S9", "batch_no": "BE3", "tube_count": "1",
        })
        self.assertEqual(filled["order_qty"], "80")
        missed = library_service.save(self.db, {
            "project_code": "PE", "target_name": "VISTA", "species": "人",
            "segment": "没有", "batch_no": "BE4", "tube_count": "1",
        })
        self.assertIsNone(missed["order_qty"])
        mixed = library_service.save(self.db, {
            "project_code": "PE", "target_name": "VISTA", "species": "人",
            "segment": "S1", "batch_no": "BE5", "tube_count": "1",
        })
        self.assertIsNone(mixed["order_qty"])
        other_species = library_service.save(self.db, {
            "project_code": "PE", "target_name": "VISTA", "species": "鼠",
            "batch_no": "BE6", "tube_count": "1",
        })
        self.assertIsNone(other_species["order_qty"])
        hand = library_service.save(self.db, {
            "project_code": "PE", "target_name": "VISTA", "species": "人",
            "batch_no": "BE7", "order_qty": "3", "tube_count": "1",
        })
        self.assertEqual(hand["order_qty"], "3")
        created = library_service.save(self.db, {})
        self.assertIsNone(created["order_qty"])
        library_service.save(self.db, {"id": created["id"], "project_code": "PE", "batch_no": "STEP"})
        library_service.save(self.db, {"id": created["id"], "target_name": "VISTA"})
        stepped = library_service.save(self.db, {"id": created["id"], "species": "人"})
        self.assertEqual(stepped["order_qty"], "21")
        imported = library_service.import_stocks(self.db, _xlsx(
            ["项目编号", "靶点名称", "种属", "区段", "批号", "入库浓度", "入库总量", "下单量"],
            [
                ["PE", "VISTA", "人", "", "IM1", "1", "1", ""],
                ["PE", "VISTA", "人", "", "IM2", "1", "1", "6"],
                ["PE", "VISTA", "人", "S9", "IM3", "1", "1", ""],
            ],
        ), "in.xlsx", created_by="杨静")
        self.assertEqual(imported["created"], 3)
        self.assertEqual(imported["failed"], [])
        first = self.db.scalar(select(MolecularMrnaStock).where(MolecularMrnaStock.batch_no == "IM1"))
        second = self.db.scalar(select(MolecularMrnaStock).where(MolecularMrnaStock.batch_no == "IM2"))
        third = self.db.scalar(select(MolecularMrnaStock).where(MolecularMrnaStock.batch_no == "IM3"))
        self.assertEqual(first.order_qty, "21")
        self.assertIsNone(first.segment)
        self.assertEqual(second.order_qty, "6")
        self.assertEqual(third.order_qty, "80")
        self.db.add(SerumImmAntigen(
            experiment_id="E-E", antigen_id="A4", antigen_name="blank2-LNP", antigen_type="LNP", species="人",
        ))
        self.db.add(SerumImmStep(
            experiment_id="E-E", group_id="G1", antigen_id="A4", antigen_dose="1",
            stage_name="初免", segment_choice="",
        ))
        self.db.add(MolecularLnpOrder(
            lnp_order_id="LNP-261215-BLANK2", order_kind="常规", status="未开始",
            project_code="PE", target_name="VISTA", species="人",
            source_key="regular:PE|blank2-LNP", mrna_total="30",
        ))
        self.db.commit()
        many = library_service.save(self.db, {
            "project_code": "PE", "target_name": "VISTA", "species": "人",
            "batch_no": "BE8", "tube_count": "1",
        })
        self.assertIsNone(many["order_qty"])
        self.db.refresh(self.db.get(MolecularMrnaStock, blank["id"]))
        self.assertEqual(self.db.get(MolecularMrnaStock, blank["id"]).order_qty, "21")

    def test_order_without_scheme_matches_blank_segment_for_qty_and_tubes(self):
        self.db.add(MolecularLnpOrder(
            lnp_order_id="LNP-HAND-1", order_kind="常规", status="未开始",
            project_code="PH", target_name="VISTA", species="人",
            source_key=None, experiment_id=None,
            lipid="SM102", single_amount="10", mrna_total="30",
        ))
        self.db.add(SerumImmProject(experiment_id="E-N", project_code="PN", target_name="VISTA"))
        self.db.add(SerumImmAntigen(
            experiment_id="E-N", antigen_id="A1", antigen_name="boost-LNP", antigen_type="LNP", species="人",
        ))
        self.db.add(SerumImmStep(
            experiment_id="E-N", group_id="G1", antigen_id="A1", antigen_dose="1",
            stage_name="冲击", segment_choice="冲击段",
        ))
        self.db.add(MolecularLnpOrder(
            lnp_order_id="LNP-NOSTEP", order_kind="常规", status="未开始",
            project_code="PN", target_name="VISTA", species="人",
            source_key=None, experiment_id=None,
            lipid="ALC", single_amount="10", mrna_total="40",
        ))
        self.db.add(SerumImmProject(experiment_id="E-I", project_code="PI", target_name="VISTA"))
        self.db.add(SerumImmAntigen(
            experiment_id="E-I", antigen_id="A1", antigen_name="a-LNP", antigen_type="LNP", species="人",
        ))
        self.db.add(SerumImmAntigen(
            experiment_id="E-I", antigen_id="A2", antigen_name="b-LNP", antigen_type="LNP", species="人",
        ))
        self.db.add(SerumImmStep(
            experiment_id="E-I", group_id="G1", antigen_id="A1", antigen_dose="1",
            stage_name="初免", segment_choice="S1",
        ))
        self.db.add(SerumImmStep(
            experiment_id="E-I", group_id="G1", antigen_id="A2", antigen_dose="1",
            stage_name="加强", segment_choice="S2",
        ))
        self.db.add(MolecularLnpOrder(
            lnp_order_id="LNP-MIXED", order_kind="常规", status="未开始",
            project_code="PI", target_name="VISTA", species="人",
            source_key="regular:PI", lipid="SM102", single_amount="10", mrna_total="50",
        ))
        self.db.commit()
        saved = library_service.save(self.db, {
            "project_code": " PH ", "target_name": "VISTA", "species": "人",
            "segment": "  ", "batch_no": "H1", "conc": "100", "inbound_total": "166",
        })
        self.assertEqual(saved["order_qty"], "30")
        self.assertIsNone(saved["segment"])
        self.assertEqual(saved["tube_volume"], "1660.0")
        self.assertEqual(saved["tube_count"], "1.0")
        missed = library_service.save(self.db, {
            "project_code": "PH", "target_name": "VISTA", "species": "人",
            "segment": "S1", "batch_no": "H2", "conc": "100", "inbound_total": "166",
        })
        self.assertIsNone(missed["order_qty"])
        self.assertIsNone(missed["tube_volume"])
        self.assertIsNone(missed["tube_count"])
        hand = library_service.save(self.db, {
            "project_code": "PH", "target_name": "VISTA", "species": "人",
            "batch_no": "H3", "order_qty": "0", "conc": "100", "inbound_total": "166",
        })
        self.assertEqual(hand["order_qty"], "0")
        self.assertEqual(hand["tube_volume"], "1660.0")
        self.assertEqual(hand["tube_count"], "1.0")
        cleared = library_service.save(self.db, {"id": saved["id"], "order_qty": ""})
        self.assertIsNone(cleared["order_qty"])
        self.assertEqual(cleared["tube_volume"], "1660.0")
        self.assertEqual(cleared["tube_count"], "1.0")
        old = MolecularMrnaStock(
            project_code="PH", target_name="VISTA", species="人", batch_no="HOLD",
            conc="100", inbound_total="166",
        )
        self.db.add(old)
        self.db.commit()
        library_service.get_list(self.db, {})
        self.db.refresh(old)
        self.assertIsNone(old.order_qty)
        self.assertIsNone(old.tube_volume)
        self.assertIsNone(old.tube_count)
        imported = library_service.import_stocks(self.db, _xlsx(
            ["项目编号", "靶点名称", "种属", "区段", "批号", "入库浓度", "入库总量", "下单量"],
            [["PH", "VISTA", "人", "", "H4", "100", "166", ""]],
        ), "in.xlsx", created_by="杨静")
        self.assertEqual(imported["created"], 1)
        self.assertEqual(imported["failed"], [])
        brought = self.db.scalar(select(MolecularMrnaStock).where(MolecularMrnaStock.batch_no == "H4"))
        self.assertEqual(brought.order_qty, "30")
        self.assertEqual(brought.tube_volume, "1660")
        self.assertEqual(brought.tube_count, "1.0")
        nostep = library_service.save(self.db, {
            "project_code": "PN", "target_name": "VISTA", "species": "人",
            "batch_no": "N1", "conc": "200", "inbound_total": "312",
        })
        self.assertEqual(nostep["order_qty"], "40")
        self.assertEqual(nostep["tube_volume"], "780.0")
        self.assertEqual(nostep["tube_count"], "2.0")
        mixed = library_service.save(self.db, {
            "project_code": "PI", "target_name": "VISTA", "species": "人",
            "batch_no": "I1", "conc": "100", "inbound_total": "166",
        })
        self.assertIsNone(mixed["order_qty"])
        self.assertIsNone(mixed["tube_volume"])
        self.assertIsNone(mixed["tube_count"])
        mixed_named = library_service.save(self.db, {
            "project_code": "PI", "target_name": "VISTA", "species": "人",
            "segment": "S1", "batch_no": "I2", "conc": "100", "inbound_total": "166",
        })
        self.assertIsNone(mixed_named["order_qty"])
        self.assertIsNone(mixed_named["tube_volume"])
        self.db.add(MolecularLnpOrder(
            lnp_order_id="LNP-HAND-2", order_kind="常规", status="未开始",
            project_code="PH", target_name="VISTA", species="人",
            source_key="hand:PH-2", experiment_id=None,
            lipid="ALC", single_amount="8", mrna_total="99",
        ))
        self.db.commit()
        many = library_service.save(self.db, {
            "project_code": "PH", "target_name": "VISTA", "species": "人",
            "batch_no": "H5", "conc": "100", "inbound_total": "166",
        })
        self.assertIsNone(many["order_qty"])
        self.assertIsNone(many["tube_volume"])
        self.assertIsNone(many["tube_count"])
        self.db.refresh(self.db.get(MolecularMrnaStock, hand["id"]))
        self.assertEqual(self.db.get(MolecularMrnaStock, hand["id"]).order_qty, "0")
        self.db.refresh(brought)
        self.assertEqual(brought.order_qty, "30")
        self.db.refresh(old)
        self.assertIsNone(old.order_qty)

    def test_saving_conc_or_inbound_total_fills_blank_order_qty(self):
        self.db.add(MolecularLnpOrder(
            lnp_order_id="LNP-FILL-QTY", order_kind="常规", status="未开始",
            project_code="PF", target_name="PD1", species="人",
            source_key=None, experiment_id=None,
            lipid="ALC", single_amount="200", mrna_total="4288",
        ))
        by_total = MolecularMrnaStock(
            project_code="PF", target_name="PD1", species="人", batch_no="TQ",
        )
        by_conc = MolecularMrnaStock(
            project_code="PF", target_name="PD1", species="人", batch_no="CQ",
        )
        self.db.add(by_total)
        self.db.add(by_conc)
        self.db.commit()
        filled_total = library_service.save(self.db, {"id": by_total.id, "inbound_total": "2333"})
        self.assertEqual(filled_total["order_qty"], "4288")
        filled_conc = library_service.save(self.db, {"id": by_conc.id, "conc": "2513"})
        self.assertEqual(filled_conc["order_qty"], "4288")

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

    def test_list_qc_by_stock_returns_only_that_rows_images(self):
        first = library_service.save(self.db, {
            "target_name": "VISTA", "batch_no": "B1", "tube_count": "1", "library_no": "M101",
        })
        second = library_service.save(self.db, {
            "target_name": "PD1", "batch_no": "B2", "tube_count": "1", "library_no": "M102",
        })
        with tempfile.TemporaryDirectory() as folder:
            gel = SimpleNamespace(filename="M101.png", file=io.BytesIO(b"png"), content_type="image/png")
            linear = SimpleNamespace(filename="M101-extra.png", file=io.BytesIO(b"png"), content_type="image/png")
            flow = SimpleNamespace(filename="vista-flow.png", file=io.BytesIO(b"png"), content_type="image/png")
            other = SimpleNamespace(filename="M102.png", file=io.BytesIO(b"png"), content_type="image/png")
            missed = SimpleNamespace(filename="none.png", file=io.BytesIO(b"png"), content_type="image/png")
            with patch("modules.molecular_cell.lnp.library_service._uploads_root", return_value=Path(folder)):
                library_service.upload_qc(self.db, gel, "", image_kind="mRNA胶图")
                library_service.upload_qc(self.db, linear, "", image_kind="线性胶图")
                library_service.upload_qc(self.db, flow, "VISTA B1", image_kind="mRNA转染流式结果")
                library_service.upload_qc(self.db, other, "", image_kind="mRNA胶图")
                library_service.upload_qc(self.db, missed, "没有的靶点", image_kind="mRNA转染流式结果")
        listed = library_service.list_qc(self.db, {"stock_id": first["id"], "limit": 50})
        self.assertEqual(listed["total"], 3)
        self.assertEqual(
            {item["image_kind"] for item in listed["items"]},
            {"mRNA胶图", "线性胶图", "mRNA转染流式结果"},
        )
        self.assertTrue(all(item["stock_id"] == first["id"] for item in listed["items"]))
        other_listed = library_service.list_qc(self.db, {"stock_id": second["id"]})
        self.assertEqual(other_listed["total"], 1)
        self.assertEqual(other_listed["items"][0]["image_kind"], "mRNA胶图")
        pending = library_service.list_qc(self.db, {"match_status": "待选择"})
        self.assertTrue(pending["items"])
        self.assertTrue(all(item["stock_id"] is None for item in pending["items"]))
        with self.assertRaisesRegex(ValueError, "库存不正确"):
            library_service.list_qc(self.db, {"stock_id": "nope"})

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
        self.assertEqual(
            headers,
            ["项目编号", "靶点名称", "种属", "mRNA分类", "区段", "批号", "入库浓度", "单管质量", "入库总量", "总体积", "下单量"],
        )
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

    def test_same_four_fields_can_share_library_no(self):
        shared = {
            "project_code": "P-LIB", "target_name": "VISTA", "species": "人", "segment": "ECD", "library_no": "M500",
        }
        first = library_service.save(self.db, {**shared, "batch_no": "B1"})
        second = library_service.save(self.db, {**shared, "batch_no": "B2"})
        self.assertEqual(first["library_no"], "M500")
        self.assertEqual(second["library_no"], "M500")
        with self.assertRaisesRegex(ValueError, "不能重复"):
            library_service.save(self.db, {**shared, "batch_no": "B3", "species": "鼠"})
        self.db.rollback()
        self.db.refresh(self.db.get(MolecularMrnaStock, second["id"]))
        self.assertEqual(self.db.get(MolecularMrnaStock, second["id"]).species, "人")
        with self.assertRaisesRegex(ValueError, "不能重复"):
            library_service.save(self.db, {"id": second["id"], "segment": "别的区段"})
        self.db.rollback()
        moved = library_service.save_batch(self.db, [
            {"id": first["id"], "species": "鼠"},
            {"id": second["id"], "species": "鼠"},
        ])
        self.assertEqual([item["species"] for item in moved["items"]], ["鼠", "鼠"])
        self.assertEqual({item["library_no"] for item in moved["items"]}, {"M500"})
        blank = library_service.save(self.db, {"target_name": "空编号", "batch_no": "B9"})
        another = library_service.save(self.db, {"target_name": "另一条空编号", "batch_no": "B10", "species": "狗"})
        self.assertIsNone(blank["library_no"])
        self.assertIsNone(another["library_no"])

    def test_gel_follows_latest_batch_for_repeated_library_no(self):
        shared = {"project_code": "P-GEL", "species": "人", "segment": "S", "library_no": "M900"}
        old = library_service.save(self.db, {**shared, "batch_no": "B1"})
        latest_a = library_service.save(self.db, {**shared, "batch_no": "B2"})
        latest_b = library_service.save(self.db, {**shared, "batch_no": "B2"})
        decoy = library_service.save(self.db, {**shared, "batch_no": "B3"})
        stamps = {
            old["id"]: datetime(2026, 1, 1, 8, 0, 0),
            latest_a["id"]: datetime(2026, 6, 1, 8, 0, 0),
            latest_b["id"]: datetime(2026, 6, 2, 8, 0, 0),
            decoy["id"]: datetime(2026, 3, 1, 8, 0, 0),
        }
        for row_id, created_at in stamps.items():
            self.db.get(MolecularMrnaStock, row_id).created_at = created_at
        self.db.commit()
        with tempfile.TemporaryDirectory() as folder:
            upload = SimpleNamespace(filename="M900.png", file=io.BytesIO(b"png"), content_type="image/png")
            with patch("modules.molecular_cell.lnp.library_service._uploads_root", return_value=Path(folder)):
                gel = library_service.upload_qc(self.db, upload, "", image_kind="mRNA胶图")
        matched = [item for item in gel["items"] if item["match_status"] == "已匹配"]
        self.assertEqual(gel["unmatched"], [])
        self.assertEqual(sorted(item["stock_id"] for item in matched), sorted([latest_a["id"], latest_b["id"]]))
        self.assertFalse(any(item["match_status"] == "待选择" for item in gel["items"]))

    def test_mrna_category_is_six_options_and_old_rows_stay_empty(self):
        saved = library_service.save(self.db, {
            "target_name": "VISTA", "batch_no": "B1", "conc": "10", "inbound_total": "10",
            "tube_volume": "10", "tube_count": "1",
            "mrna_category": " mRNA加尾 ",
        })
        self.assertEqual(saved["mrna_category"], "mRNA加尾")
        self.assertEqual(saved["inbound_total"], "10.0")
        self.assertIsNone(saved["tube_volume"])
        self.assertIsNone(saved["tube_count"])
        total = saved["inbound_total"]
        again = library_service.save(self.db, {"id": saved["id"], "mrna_category": "CircRNA"})
        self.assertEqual(again["mrna_category"], "CircRNA")
        self.assertEqual(again["inbound_total"], total)
        cleared = library_service.save(self.db, {"id": saved["id"], "mrna_category": "  "})
        self.assertIsNone(cleared["mrna_category"])
        plain = library_service.save(self.db, {"target_name": "PD1", "batch_no": "B2"})
        self.assertIsNone(plain["mrna_category"])
        with self.assertRaisesRegex(ValueError, "mRNA分类"):
            library_service.save(self.db, {"id": plain["id"], "mrna_category": "其他"})
        self.db.refresh(self.db.get(MolecularMrnaStock, plain["id"]))
        self.assertIsNone(self.db.get(MolecularMrnaStock, plain["id"]).mrna_category)

    def test_hand_category_and_tube_mass_are_kept_and_empty_cells_fill_from_one_order(self):
        self.assertIn("tube_mass", MolecularMrnaStock.__table__.columns)
        self.assertIn("mRNA分类", library_service.STOCK_HEADERS)
        self.assertIn("单管质量", library_service.STOCK_HEADERS)
        _seed_stock_order(
            self.db, code="PMASS", target="VISTA", species="人", segment="1-100",
            lipid="SM102", single_amount="0", order_no="LNP-PMASS",
        )
        order = self.db.scalar(select(MolecularLnpOrder).where(MolecularLnpOrder.lnp_order_id == "LNP-PMASS"))
        order.mrna_type = "mRNA加尾"
        self.db.commit()
        filled = library_service.save(self.db, {
            "project_code": "PMASS", "target_name": "VISTA", "species": "人",
            "segment": "1-100", "batch_no": "M1", "conc": "100", "inbound_total": "141",
        })
        self.assertEqual(filled["mrna_category"], "mRNA加尾")
        self.assertEqual(filled["tube_mass"], "141.0")
        self.assertEqual(filled["tube_volume"], "1410.0")
        self.assertEqual(filled["tube_count"], "1.0")
        held = library_service.save(self.db, {
            "project_code": "PMASS", "target_name": "VISTA", "species": "人",
            "segment": "1-100", "batch_no": "M2", "conc": "100", "inbound_total": "141",
            "mrna_category": "CircRNA", "tube_mass": "50",
        })
        self.assertEqual(held["mrna_category"], "CircRNA")
        self.assertEqual(held["tube_mass"], "50.0")
        self.assertEqual(held["tube_volume"], "500.0")
        self.assertEqual(held["tube_count"], "1.0")
        cleared = library_service.save(self.db, {"id": held["id"], "mrna_category": "", "tube_mass": ""})
        self.assertIsNone(cleared["mrna_category"])
        self.assertIsNone(cleared["tube_mass"])
        later = library_service.save(self.db, {"id": filled["id"], "species": "人"})
        self.assertEqual(later["mrna_category"], "mRNA加尾")
        self.assertEqual(later["tube_mass"], "141.0")
        empty = library_service.save(self.db, {"target_name": "PD1", "batch_no": "M3"})
        brought = library_service.save(self.db, {
            "id": empty["id"], "project_code": "PMASS", "target_name": "VISTA",
            "species": "人", "segment": "1-100", "conc": "100", "inbound_total": "141",
        })
        self.assertEqual(brought["mrna_category"], "mRNA加尾")
        self.assertEqual(brought["tube_mass"], "141.0")
        self.assertEqual(brought["tube_volume"], "1410.0")
        imported = library_service.import_stocks(self.db, _xlsx(
            ["项目编号", "靶点名称", "种属", "mRNA分类", "区段", "批号", "入库浓度", "单管质量", "入库总量", "下单量"],
            [["PMASS", "VISTA", "人", "saRNA", "1-100", "M5", "100", "20", "141", ""]],
        ), "in.xlsx", created_by="杨静")
        self.assertEqual(imported["created"], 1)
        imported_row = self.db.scalar(select(MolecularMrnaStock).where(MolecularMrnaStock.batch_no == "M5"))
        self.assertEqual(imported_row.mrna_category, "saRNA")
        self.assertEqual(imported_row.tube_mass, "20")
        self.assertEqual(imported_row.tube_volume, "200")
        bad = library_service.import_stocks(self.db, _xlsx(
            ["项目编号", "靶点名称", "种属", "mRNA分类", "区段", "批号", "入库浓度", "单管质量", "入库总量", "下单量"],
            [["PMASS", "VISTA", "人", "其他", "1-100", "MBAD", "100", "20", "141", ""]],
        ), "bad.xlsx", created_by="杨静")
        self.assertEqual(bad["created"], 0)
        self.assertIn("mRNA分类", bad["failed"][0]["reason"])
        self.db.add(SerumImmProject(experiment_id="E-PMASS-2", project_code="PMASS", target_name="VISTA"))
        self.db.add(SerumImmAntigen(
            experiment_id="E-PMASS-2", antigen_id="A1", antigen_name="VISTA-LNP",
            antigen_type="LNP", species="人",
        ))
        self.db.add(SerumImmStep(
            experiment_id="E-PMASS-2", group_id="G1", antigen_id="A1", antigen_dose="1",
            stage_name="初免", segment_choice="1-100",
        ))
        self.db.add(MolecularLnpOrder(
            lnp_order_id="LNP-PMASS-2", order_kind="常规", status="未开始",
            project_code="PMASS", target_name="VISTA", species="人",
            source_key="regular:PMASS-2|VISTA-LNP", experiment_id="E-PMASS-2",
            lipid="ALC", single_amount="8", mrna_type="saRNA",
        ))
        self.db.commit()
        many = library_service.save(self.db, {
            "project_code": "PMASS", "target_name": "VISTA", "species": "人",
            "segment": "1-100", "batch_no": "M4", "conc": "100", "inbound_total": "141",
        })
        self.assertIsNone(many["mrna_category"])
        self.assertIsNone(many["tube_mass"])
        self.assertIsNone(many["tube_volume"])
        old = library_service.import_stocks(self.db, _xlsx(
            ["项目编号", "靶点名称", "种属", "区段", "批号", "入库浓度", "入库总量", "下单量"],
            [["OTHER", "CD19", "鼠", "", "M6", "100", "141", ""]],
        ), "old.xlsx", created_by="杨静")
        self.assertEqual(old["created"], 1)
        legacy = MolecularMrnaStock(
            project_code="PMASS", target_name="VISTA", species="人", segment="1-100",
            batch_no="OLD", conc="100", inbound_total="141", tube_volume="6",
        )
        self.db.add(legacy)
        self.db.commit()
        library_service.get_list(self.db, {})
        self.db.refresh(legacy)
        self.assertIsNone(legacy.tube_mass)
        self.assertIsNone(legacy.mrna_category)
        self.assertEqual(legacy.tube_volume, "6")
        with self.assertRaisesRegex(ValueError, "单管质量"):
            library_service.save(self.db, {"id": filled["id"], "tube_mass": "-1"})

    def test_same_four_fields_share_library_no_and_gel_uses_latest(self):
        first = library_service.save(self.db, {
            "project_code": " P1 ",
            "target_name": "PD1",
            "species": "人",
            "segment": " ECD ",
            "batch_no": "B1",
            "library_no": "M500",
        })
        second = library_service.save(self.db, {
            "project_code": "P1",
            "target_name": "PD1",
            "species": "人",
            "segment": "ECD",
            "batch_no": "B2",
            "library_no": "M500",
        })
        self.assertEqual((first["project_code"], first["segment"], first["library_no"]), ("P1", "ECD", "M500"))
        self.assertGreater(second["id"], first["id"])
        self.assertEqual(second["library_no"], "M500")
        blank_a = library_service.save(self.db, {"batch_no": "BA", "library_no": "M501"})
        blank_b = library_service.save(self.db, {"batch_no": "BB", "library_no": "M501"})
        self.assertEqual(blank_a["library_no"], blank_b["library_no"])
        self.assertGreater(blank_b["id"], blank_a["id"])
        for payload in (
            {"project_code": "P2", "target_name": "PD1", "species": "人", "segment": "ECD", "batch_no": "B3", "library_no": "M500"},
            {"project_code": "P1", "target_name": "PD1", "species": "鼠", "segment": "ECD", "batch_no": "B4", "library_no": "M500"},
            {"project_code": "P1", "target_name": "PD1", "species": "人", "segment": "TM", "batch_no": "B5", "library_no": "M500"},
        ):
            with self.assertRaisesRegex(ValueError, "不能重复"):
                library_service.save(self.db, payload)
        with self.assertRaisesRegex(ValueError, "不能重复"):
            library_service.save(self.db, {"id": second["id"], "species": "猴"})
        self.db.refresh(self.db.get(MolecularMrnaStock, second["id"]))
        self.assertEqual(self.db.get(MolecularMrnaStock, second["id"]).species, "人")
        updated = library_service.save_batch(self.db, [
            {"id": first["id"], "species": "狗"},
            {"id": second["id"], "species": "狗"},
        ])
        self.assertEqual({item["species"] for item in updated["items"]}, {"狗"})
        with self.assertRaisesRegex(ValueError, "不能重复"):
            library_service.save_batch(self.db, [
                {"id": first["id"], "segment": "TM"},
                {"id": second["id"], "species": "鼠"},
            ])
        self.db.refresh(self.db.get(MolecularMrnaStock, first["id"]))
        self.db.refresh(self.db.get(MolecularMrnaStock, second["id"]))
        self.assertEqual(self.db.get(MolecularMrnaStock, first["id"]).segment, "ECD")
        self.assertEqual(self.db.get(MolecularMrnaStock, second["id"]).species, "狗")
        with tempfile.TemporaryDirectory() as folder:
            gel = SimpleNamespace(filename="M500-M999.png", file=io.BytesIO(b"png"), content_type="image/png")
            with patch("modules.molecular_cell.lnp.library_service._uploads_root", return_value=Path(folder)):
                uploaded = library_service.upload_qc(self.db, gel, "", image_kind="mRNA胶图")
        self.assertEqual(uploaded["unmatched"], ["M999"])
        matched = [item for item in uploaded["items"] if item["match_status"] == "已匹配"]
        self.assertEqual([item["stock_id"] for item in matched], [second["id"]])
        self.assertEqual(library_service.list_qc(self.db, {"stock_id": first["id"]})["total"], 0)
        self.assertEqual(library_service.list_qc(self.db, {"stock_id": second["id"]})["total"], 1)
        self.assertEqual(library_service.list_qc(self.db, {"stock_id": blank_a["id"]})["total"], 0)

    def test_regenerate_keeps_yield_until_amount_or_lipid_changes(self):
        self._scheme()
        row = _seed_open_weekly(self.db)
        row.mrna_amount = "5"
        row.mrna_conc = "1"
        self.db.commit()
        weekly_service.generate_week(self.db, date(2026, 12, 7))
        self.db.refresh(row)
        self.assertEqual(row.single_amount, "37")
        self.assertEqual(row.mrna_amount, "5")
        self.assertEqual(row.mrna_conc, "1")
        row.lipid = "OTHER"
        self.db.commit()
        weekly_service.generate_week(self.db, date(2026, 12, 7))
        self.db.refresh(row)
        self.assertEqual(row.lipid, "SM102+AA")
        self.assertIsNone(row.mrna_amount)
        self.assertIsNone(row.mrna_conc)
        row.mrna_amount = "8"
        row.mrna_conc = "2"
        self.db.commit()
        weekly_service.confirm(self.db, {"id": row.id}, confirmed_by="李婉绮")
        self.db.execute(update(SerumImmStep).where(SerumImmStep.group_id == "G1").values(antigen_dose="9"))
        self.db.commit()
        weekly_service.generate_week(self.db, date(2026, 12, 7))
        self.db.refresh(row)
        self.assertEqual(row.mrna_amount, "8")
        self.assertEqual(row.mrna_conc, "2")
        self.assertEqual(row.single_amount, "37")

    def test_level_type_lipid_and_reverse_total(self):
        saved = order_service.save(self.db, {
            "project_level": "加急",
            "mrna_type": "mRNA-3340",
            "lipid": " SM102 ",
            "other_component": "ATP",
            "single_amount": "100",
            "immune_times": 2,
            "project_code": "P-NEW",
            "target_name": "VISTA",
            "species": "人",
        })
        self.assertEqual(saved["project_level"], "加急")
        self.assertEqual(saved["mrna_type"], "mRNA-3340")
        tailed = order_service.save(self.db, {"id": saved["id"], "mrna_type": "mRNA加尾-3340"})
        self.assertEqual(tailed["mrna_type"], "mRNA加尾-3340")
        self.assertEqual(saved["lipid"], "SM102")
        self.assertEqual(saved["other_component"], "ATP")
        self.assertIsNone(saved["owner_name"])
        self.assertIsNone(saved["concentration"])
        single = order_service.reverse_single_mrna("100", "SM102")
        alc = order_service.reverse_single_mrna("100", "ALC")
        self.assertEqual(amount.format_quantity(single), "391")
        self.assertEqual(amount.format_quantity(alc), "336")
        self.assertEqual(amount.format_quantity(order_service.reverse_single_mrna("10", "ALC")), "156")
        self.assertEqual(amount.format_quantity(order_service.reverse_single_mrna("10", "Z9")), "166")
        self.assertEqual(amount.format_quantity(order_service.reverse_single_mrna("100", " ALC ")), "336")
        self.assertEqual(amount.format_quantity(order_service.reverse_single_mrna("100", "ALC-0315")), "391")
        self.assertIsNone(order_service.reverse_single_mrna("abc", "ALC"))
        self.assertIsNone(order_service.reverse_single_mrna("100", "  "))
        self.assertEqual(saved["mrna_total"], "782")
        self.assertEqual(saved["mrna_total"], order_service.mrna_total_text("100", 2, "SM102"))
        custom = order_service.save(self.db, {"id": saved["id"], "lipid": "Z9"})
        self.assertEqual(custom["lipid"], "Z9")
        self.assertEqual(custom["mrna_total"], "782")
        blank = order_service.save(self.db, {"id": saved["id"], "lipid": "", "immune_times": None})
        self.assertIsNone(blank["mrna_total"])
        with self.assertRaisesRegex(ValueError, "项目等级"):
            order_service.save(self.db, {"id": saved["id"], "project_level": "特急"})
        for kind in order_service.MRNA_TYPES:
            self.assertEqual(order_service.save(self.db, {"id": saved["id"], "mrna_type": kind})["mrna_type"], kind)
        hand = order_service.save(self.db, {"id": saved["id"], "mrna_type": " KL02 "})
        self.assertEqual(hand["mrna_type"], "KL02")
        self.assertNotIn("KL02", order_service.MRNA_TYPES)
        self.assertIsNone(order_service.save(self.db, {"id": saved["id"], "mrna_type": "  "})["mrna_type"])
        kept = order_service.save(self.db, {"id": saved["id"], "mrna_type": "mRNA-加尾"})
        self.assertEqual(kept["mrna_type"], "mRNA-加尾")
        self.assertNotIn(kept["mrna_type"], order_service.MRNA_TYPES)
        with self.assertRaisesRegex(ValueError, "不能超过 32"):
            order_service.save(self.db, {"id": saved["id"], "mrna_type": "甲" * 33})

    def test_stamp_dates_and_plasmid_without_project(self):
        done = order_service.save(self.db, {
            "mrna_type": "CircRNA", "target_name": "PD-1", "species": "鼠",
            "project_code": "OLD", "status": "策略构建完成",
        })
        fresh = order_service.save(self.db, {
            "mrna_type": "CircRNA", "target_name": "PD-1", "species": "鼠", "project_code": "NEW",
        })
        self.assertEqual(fresh["status"], "有质粒")
        self.assertNotEqual(fresh["project_code"], done["project_code"])
        missed = order_service.save(self.db, {
            "mrna_type": "saRNA", "target_name": "PD-1", "species": "鼠",
        })
        self.assertEqual(missed["status"], "未开始")
        started = order_service.stamp(self.db, {"id": missed["id"], "action": "linear_start"})
        for response in (missed, started):
            self.assertIs(response["type_mismatch"], False)
            for key in ("adjuvant_name", "lnp_prep_volume", "rna_kind"):
                self.assertIsNone(response[key])
        self.assertEqual(started["status"], "线性中")
        self.assertEqual(started["linear_started_on"], today_local().isoformat())
        with self.assertRaisesRegex(ValueError, "不能再改"):
            order_service.stamp(self.db, {"id": missed["id"], "action": "linear_start"})
        built = order_service.save(self.db, {"project_code": "B1"})
        order_service.stamp(self.db, {"id": built["id"], "action": "build_start"})
        with self.assertRaisesRegex(ValueError, "构建还没结束"):
            order_service.stamp(self.db, {"id": built["id"], "action": "linear_start"})
        with self.assertRaisesRegex(ValueError, "要先点构建开始"):
            order_service.stamp(self.db, {"id": missed["id"], "action": "build_finish"})
        finished = order_service.stamp(self.db, {"id": built["id"], "action": "build_finish"})
        self.assertEqual(finished["status"], "构建完成")
        linear = order_service.stamp(self.db, {"id": built["id"], "action": "linear_start"})
        self.assertEqual(linear["status"], "线性中")
        order_service.save(self.db, {
            "mrna_type": "KL02", "target_name": "CD19", "species": "人", "status": "构建完成",
        })
        typed = order_service.save(self.db, {
            "mrna_type": "KL02", "target_name": "CD19", "species": "人", "project_code": "P-KL",
        })
        self.assertEqual(typed["status"], "有质粒")
        near = order_service.save(self.db, {
            "mrna_type": "mRNA", "target_name": "CD19", "species": "人", "project_code": "P-MR",
        })
        self.assertEqual(near["status"], "未开始")

    def test_new_order_follows_current_build_status(self):
        def save(**overrides):
            payload = {"mrna_type": "mRNA加尾", "target_name": "IL11", "species": "人"}
            payload.update(overrides)
            return order_service.save(self.db, payload)

        for index, status in enumerate((
            "构建完成", "策略构建完成", "线性中", "线性完成",
            "有质粒", "mRNA部分制备完成", "mRNA制备完成",
        )):
            target = f"质粒{index}"
            save(target_name=target, project_code=f"OLD-{index}", status=status)
            fresh = save(target_name=target, project_code=f"NEW-{index}")
            self.assertEqual(fresh["status"], "有质粒", status)
            self.assertNotEqual(fresh["project_code"], f"OLD-{index}")
            for field in ("build_started_on", "build_finished_on", "linear_started_on", "linear_finished_on"):
                self.assertIsNone(fresh[field])

        save(target_name="构建键", project_code="B-OLD", status="构建中")
        building = save(target_name="构建键", project_code="B-NEW")
        self.assertEqual(building["status"], "构建中")
        self.assertIsNone(building["build_started_on"])
        save(target_name="策略键", project_code="S-OLD", status="策略构建中")
        strategy = save(target_name="策略键", project_code="S-NEW")
        self.assertEqual(strategy["status"], "构建中")
        self.assertIsNone(strategy["build_finished_on"])

        save(target_name="优先", project_code="P-BUILD", status="构建中")
        save(target_name="优先", project_code="P-LINEAR", status="线性完成")
        both = save(target_name="优先", project_code="P-NEW")
        self.assertEqual(both["status"], "有质粒")

        save(target_name="手填", species="鼠", mrna_type="自制甲", project_code="H-OLD", status="线性完成")
        same = save(target_name="手填", species="鼠", mrna_type="自制甲", project_code="H-NEW")
        self.assertEqual(same["status"], "有质粒")
        other = save(target_name="手填", species="鼠", mrna_type="mRNA", project_code="H-MRNA")
        self.assertEqual(other["status"], "未开始")
        dashed = save(target_name="横线", species="人", mrna_type="mRNA-加尾", project_code="D-OLD", status="线性完成")
        plain = save(target_name="横线", species="人", mrna_type="mRNA加尾", project_code="D-NEW")
        self.assertEqual(dashed["status"], "线性完成")
        self.assertEqual(plain["status"], "未开始")

        save(target_name="空键", project_code="E-OLD", status="线性完成")
        for payload in (
            {"mrna_type": "  ", "target_name": "空键", "species": "人", "project_code": "E-TYPE"},
            {"mrna_type": "mRNA加尾", "target_name": "  ", "species": "人", "project_code": "E-TARGET"},
            {"mrna_type": "mRNA加尾", "target_name": "空键", "species": "  ", "project_code": "E-SPECIES"},
        ):
            self.assertEqual(save(**payload)["status"], "未开始")
        save(target_name="缺种", species="", project_code="E-BLANK", status="线性完成", mrna_type="mRNA")
        filled = save(target_name="缺种", species="人", project_code="E-FILL", mrna_type="mRNA")
        self.assertEqual(filled["status"], "未开始")

    def test_list_recalculates_blank_not_started_to_plasmid(self):
        done = MolecularLnpOrder(
            lnp_order_id="LNP-261211-BWNX7V", order_kind="常规", status="线性完成",
            mrna_type=" mRNA加尾 ", target_name=" IL11 ", species=" 人 ", project_code="P-OLD",
            build_finished_on=date(2026, 12, 11),
        )
        waiting = MolecularLnpOrder(
            lnp_order_id="LNP-261212-9071UJ", order_kind="常规", status="未开始",
            mrna_type="mRNA加尾", target_name="IL11", species="人", project_code="P-NEW",
        )
        dated = MolecularLnpOrder(
            lnp_order_id="LNP-DATED-KEEP", order_kind="常规", status="未开始",
            mrna_type="mRNA加尾", target_name="IL11", species="人", project_code="P-DATED",
            build_started_on=date(2026, 12, 1),
        )
        building = MolecularLnpOrder(
            lnp_order_id="LNP-BUILD-KEEP", order_kind="常规", status="构建中",
            mrna_type="mRNA加尾", target_name="IL11", species="人", project_code="P-BUILD",
        )
        self.db.add_all([done, waiting, dated, building])
        self.db.commit()
        listed = order_service.get_list(self.db, {"limit": 20})
        by_no = {item["lnp_order_id"]: item for item in listed["items"]}
        self.assertEqual(by_no["LNP-261212-9071UJ"]["status"], "有质粒")
        self.assertEqual(by_no["LNP-261212-9071UJ"]["project_code"], "P-NEW")
        for field in ("build_started_on", "build_finished_on", "linear_started_on", "linear_finished_on"):
            self.assertIsNone(by_no["LNP-261212-9071UJ"][field])
        self.assertEqual(by_no["LNP-261211-BWNX7V"]["status"], "线性完成")
        self.assertEqual(by_no["LNP-DATED-KEEP"]["status"], "未开始")
        self.assertEqual(by_no["LNP-DATED-KEEP"]["build_started_on"], "2026-12-01")
        self.assertEqual(by_no["LNP-BUILD-KEEP"]["status"], "构建中")
        self.db.refresh(waiting)
        self.assertEqual(waiting.status, "有质粒")

    def test_build_finish_promotes_only_blank_building_followers(self):
        def add(**overrides):
            payload = dict(
                order_kind="常规", mrna_type="mRNA", target_name="回写", species="人",
            )
            payload.update(overrides)
            row = MolecularLnpOrder(**payload)
            self.db.add(row)
            return row

        source = add(
            lnp_order_id="LNP-SRC-BUILD", status="构建中", project_code="SRC",
            build_started_on=date(2026, 12, 1),
        )
        linear = add(
            lnp_order_id="LNP-SRC-LINEAR", status="线性完成", project_code="LIN",
            linear_finished_on=date(2026, 12, 2),
        )
        empty_building = add(lnp_order_id="LNP-FOLLOW-BUILD", status="构建中", project_code="EMP")
        empty_strategy = add(lnp_order_id="LNP-FOLLOW-STRATEGY", status="策略构建中", project_code="STR")
        dated_building = add(
            lnp_order_id="LNP-FOLLOW-DATED", status="构建中", project_code="DAT",
            build_started_on=date(2026, 12, 3),
        )
        still_new = add(lnp_order_id="LNP-FOLLOW-NEW", status="未开始", project_code="NEW")
        skipped = add(
            lnp_order_id="LNP-SKIP-SRC", status="有质粒", project_code="SKIP",
            target_name="不回写", build_started_on=date(2026, 12, 4),
        )
        skipped_peer = add(
            lnp_order_id="LNP-SKIP-PEER", status="构建中", project_code="SKIP-P",
            target_name="不回写",
        )
        strategy_source = add(
            lnp_order_id="LNP-STR-SRC", status="策略构建中", project_code="STR-SRC",
            target_name="策略结束", build_started_on=date(2026, 12, 5),
        )
        strategy_peer = add(
            lnp_order_id="LNP-STR-PEER", status="构建中", project_code="STR-P",
            target_name="策略结束",
        )
        self.db.commit()

        finished = order_service.stamp(self.db, {"id": source.id, "action": "build_finish"})
        self.assertEqual(finished["status"], "构建完成")
        self.assertEqual(finished["build_finished_on"], today_local().isoformat())
        self.db.refresh(empty_building)
        self.db.refresh(empty_strategy)
        self.db.refresh(dated_building)
        self.db.refresh(still_new)
        self.db.refresh(linear)
        self.assertEqual(empty_building.status, "构建完成")
        self.assertEqual(empty_strategy.status, "构建完成")
        for row in (empty_building, empty_strategy):
            self.assertIsNone(row.build_started_on)
            self.assertIsNone(row.build_finished_on)
            self.assertIsNone(row.linear_started_on)
            self.assertIsNone(row.linear_finished_on)
        self.assertEqual(dated_building.status, "构建中")
        self.assertEqual(dated_building.build_started_on, date(2026, 12, 3))
        self.assertIsNone(dated_building.build_finished_on)
        self.assertEqual(still_new.status, "未开始")
        self.assertEqual(linear.status, "线性完成")

        order_service.stamp(self.db, {"id": skipped.id, "action": "build_finish"})
        self.db.refresh(skipped_peer)
        self.assertEqual(skipped_peer.status, "构建中")
        self.assertIsNone(skipped_peer.build_started_on)

        order_service.stamp(self.db, {"id": strategy_source.id, "action": "build_finish"})
        self.db.refresh(strategy_peer)
        self.assertEqual(strategy_peer.status, "构建完成")
        self.assertIsNone(strategy_peer.build_finished_on)

        listed = order_service.get_list(self.db, {"limit": 20})
        by_no = {item["lnp_order_id"]: item for item in listed["items"]}
        self.assertEqual(by_no["LNP-FOLLOW-NEW"]["status"], "有质粒")
        self.assertEqual(by_no["LNP-FOLLOW-BUILD"]["status"], "构建完成")
        self.assertEqual(by_no["LNP-FOLLOW-DATED"]["status"], "构建中")

    def test_stock_link_waits_for_linear_end_and_then_covers_status(self):
        saved = order_service.save(self.db, {
            "project_code": "P-ST",
            "target_name": "VISTA",
            "species": "人",
            "lipid": "SM102",
            "single_amount": "100",
            "immune_times": 1,
            "mrna_type": "mRNA",
        })
        demand = saved["mrna_total"]
        self.assertTrue(demand)
        stock = MolecularMrnaStock(
            project_code=" P-ST ", target_name="VISTA", species="人",
            batch_no="B1", inbound_total="1",
        )
        self.db.add(stock)
        self.db.commit()
        building = order_service.stamp(self.db, {"id": saved["id"], "action": "build_start"})
        self.assertEqual(building["status"], "构建中")
        listed = order_service.get_list(self.db, {"limit": 20})
        self.assertEqual(listed["items"][0]["status"], "构建中")
        order_service.stamp(self.db, {"id": saved["id"], "action": "build_finish"})
        order_service.stamp(self.db, {"id": saved["id"], "action": "linear_start"})
        done = order_service.stamp(self.db, {"id": saved["id"], "action": "linear_finish"})
        self.assertEqual(done["linear_finished_on"], today_local().isoformat())
        self.assertEqual(done["status"], "mRNA部分制备完成")
        library_service.save(self.db, {"id": stock.id, "inbound_total": demand})
        row = self.db.get(MolecularLnpOrder, saved["id"])
        self.assertEqual(row.status, "mRNA制备完成")
        library_service.save(self.db, {"id": stock.id, "inbound_total": "1"})
        self.db.refresh(row)
        self.assertEqual(row.status, "mRNA制备完成")
        mixed = order_service.save(self.db, {
            "project_code": "P-MIX", "target_name": "KLK5", "species": "人",
            "lipid": "SM102", "single_amount": "100", "immune_times": 1,
        })
        self.db.add(MolecularMrnaStock(
            project_code="P-MIX", target_name="KLK5", species="人",
            batch_no="M1", inbound_total="1",
        ))
        self.db.add(MolecularMrnaStock(
            project_code="P-MIX", target_name="KLK5", species="人",
            batch_no="M2", inbound_total="不是数字",
        ))
        self.db.commit()
        order_service.stamp(self.db, {"id": mixed["id"], "action": "linear_start"})
        held = order_service.stamp(self.db, {"id": mixed["id"], "action": "linear_finish"})
        self.assertEqual(held["status"], "线性完成")
        blanked = order_service.save(self.db, {
            "project_code": "P-BLANK", "target_name": "CD19", "species": "人",
            "lipid": "SM102", "single_amount": "100", "immune_times": 1,
        })
        self.db.add(MolecularMrnaStock(
            project_code="P-BLANK", target_name="CD19", species="人",
            batch_no="E1", inbound_total="",
        ))
        self.db.add(MolecularMrnaStock(
            project_code="P-BLANK", target_name="CD19", species="人",
            batch_no="E2", inbound_total="1",
        ))
        self.db.commit()
        order_service.stamp(self.db, {"id": blanked["id"], "action": "linear_start"})
        partial = order_service.stamp(self.db, {"id": blanked["id"], "action": "linear_finish"})
        self.assertEqual(partial["status"], "mRNA部分制备完成")
        library_service.save(self.db, {"id": self.db.scalar(
            select(MolecularMrnaStock).where(MolecularMrnaStock.batch_no == "E2")
        ).id, "inbound_total": blanked["mrna_total"]})
        finished = self.db.get(MolecularLnpOrder, blanked["id"])
        self.assertEqual(finished.status, "mRNA制备完成")
        later = order_service.stamp(self.db, {"id": blanked["id"], "action": "build_start"})
        self.assertEqual(later["status"], "mRNA制备完成")
        self.assertEqual(later["build_started_on"], today_local().isoformat())
        bare = order_service.save(self.db, {
            "project_code": "P-NO", "target_name": "VISTA", "species": "人",
            "lipid": "ALC", "single_amount": "100", "immune_times": 1, "status": "线性完成",
        })
        self.assertEqual(bare["status"], "线性完成")

    def test_stock_status_sums_inbound_by_segment(self):
        bare = order_service.save(self.db, {
            "project_code": "P-BARE", "target_name": "VISTA", "species": "人",
            "lipid": "SM102", "single_amount": "100", "immune_times": 1,
        })
        self.assertTrue(bare["mrna_total"])
        self.db.add(MolecularMrnaStock(
            project_code=" P-BARE ", target_name="VISTA", species="人",
            segment=None, batch_no="E0", inbound_total="1",
        ))
        self.db.add(MolecularMrnaStock(
            project_code="P-BARE", target_name="VISTA", species="人",
            segment="  ", batch_no="E1", inbound_total="2",
        ))
        self.db.add(MolecularMrnaStock(
            project_code="P-BARE", target_name="VISTA", species="人",
            segment="M4", batch_no="E2", inbound_total="999999",
        ))
        self.db.commit()
        order_service.stamp(self.db, {"id": bare["id"], "action": "linear_start"})
        finished = order_service.stamp(self.db, {"id": bare["id"], "action": "linear_finish"})
        self.assertEqual(finished["status"], "mRNA部分制备完成")

        self.db.add(SerumImmProject(experiment_id="E-SAME", project_code="P-SAME", target_name="VISTA"))
        self.db.add(SerumImmAntigen(
            experiment_id="E-SAME", antigen_id="A1", antigen_name="a-LNP",
            antigen_type="LNP", species="人",
        ))
        self.db.add(SerumImmAntigen(
            experiment_id="E-SAME", antigen_id="A2", antigen_name="b-LNP",
            antigen_type="LNP", species="人",
        ))
        self.db.add(SerumImmAntigen(
            experiment_id="E-SAME", antigen_id="A3", antigen_name="mix-LNP",
            antigen_type="LNP", species="人",
        ))
        self.db.add(SerumImmStep(
            experiment_id="E-SAME", group_id="G1", antigen_id="A1", antigen_dose="1",
            stage_name="初免", segment_choice=" S1 ",
        ))
        self.db.add(SerumImmStep(
            experiment_id="E-SAME", group_id="G1", antigen_id="A2", antigen_dose="1",
            stage_name="初免", segment_choice="S2",
        ))
        self.db.add(SerumImmStep(
            experiment_id="E-SAME", group_id="G1", antigen_id="A3", antigen_dose="1",
            stage_name="初免", segment_choice="S1",
        ))
        self.db.add(SerumImmStep(
            experiment_id="E-SAME", group_id="G1", antigen_id="A3", antigen_dose="1",
            stage_name="加强", segment_choice="S2",
        ))

        def add_order(order_no, source_key):
            row = MolecularLnpOrder(
                lnp_order_id=order_no, order_kind="常规", status="线性中",
                project_code="P-SAME", target_name="VISTA", species="人",
                source_key=source_key, lipid="SM102", single_amount="100", immune_times=1,
                linear_started_on=date(2026, 12, 1),
            )
            self.db.add(row)
            return row

        first = add_order("LNP-SEG-S1", "regular:P-SAME|a-LNP")
        second = add_order("LNP-SEG-S2", "regular:P-SAME|b-LNP")
        mixed = add_order("LNP-SEG-MIX", "regular:P-SAME|mix-LNP")
        self.db.add(MolecularMrnaStock(
            project_code="P-SAME", target_name="VISTA", species="人",
            segment="S1", batch_no="S1A", inbound_total="1",
        ))
        self.db.add(MolecularMrnaStock(
            project_code="P-SAME", target_name="VISTA", species="人",
            segment="S2", batch_no="S2A", inbound_total="999999",
        ))
        self.db.add(MolecularMrnaStock(
            project_code="P-SAME", target_name="VISTA", species="人",
            segment=None, batch_no="S0", inbound_total="999999",
        ))
        self.db.commit()
        s1 = order_service.stamp(self.db, {"id": first.id, "action": "linear_finish"})
        s2 = order_service.stamp(self.db, {"id": second.id, "action": "linear_finish"})
        mixed_done = order_service.stamp(self.db, {"id": mixed.id, "action": "linear_finish"})
        self.assertEqual(s1["status"], "mRNA部分制备完成")
        self.assertEqual(s2["status"], "mRNA制备完成")
        self.assertEqual(mixed_done["status"], "线性完成")
        listed = order_service.get_list(self.db, {"limit": 20})
        by_no = {item["lnp_order_id"]: item["status"] for item in listed["items"]}
        self.assertEqual(by_no[bare["lnp_order_id"]], "mRNA部分制备完成")
        self.assertEqual(by_no["LNP-SEG-S1"], "mRNA部分制备完成")
        self.assertEqual(by_no["LNP-SEG-MIX"], "线性完成")

    def test_weekly_new_row_copies_order_lipid_and_shows_component(self):
        self._scheme()
        order_service.save(self.db, {
            "project_code": "P1", "target_name": "VISTA", "species": "人",
            "lipid": "Z1", "other_component": "ATP",
        })
        listed = handoff.list_handoff(self.db, "2026-12-07", viewer="李婉绮")
        handoff.save_handoff_remark(
            self.db, listed["items"][0]["source_key"], "2026-12-07", "先改备注", actor="李婉绮",
        )
        saved = handoff.confirm_handoff(self.db, listed["items"][0]["source_key"], "2026-12-07", actor="李婉绮")
        row = self.db.get(MolecularLnpWeekly, saved["id"])
        self.assertEqual(row.lipid, "Z1")
        self.assertEqual(row.remark, "先改备注")
        row.qc_encapsulation = "包"
        row.qc_particle_size = "径"
        row.remark = "注"
        self.db.commit()
        order = self.db.scalar(select(MolecularLnpOrder).where(MolecularLnpOrder.project_code == "P1"))
        order.lipid = "Z2"
        order.other_component = "AA氨基酸"
        self.db.commit()
        weekly = weekly_service.get_list(self.db, {"week_start": "2026-12-07", "limit": 20}, viewer="别人")
        shown = weekly["items"][0]
        self.assertEqual(shown["lipid"], "Z2")
        self.assertEqual(shown["other_component"], "AA氨基酸")
        self.db.refresh(row)
        self.assertEqual(row.lipid, "Z1")
        self.assertEqual(row.single_amount, "37")
        self.assertEqual(row.qc_encapsulation, "包")
        self.assertEqual(row.qc_particle_size, "径")
        self.assertEqual(row.remark, "注")

    def test_delete_removes_one_row_and_keeps_neighbors(self):
        project = SerumImmProject(experiment_id="E-ONE", project_code="P-ONE", target_name="VISTA")
        order = MolecularLnpOrder(lnp_order_id="LNP-261211-ONE001", order_kind="常规", status="未开始", project_code="P-ONE")
        kept_order = MolecularLnpOrder(lnp_order_id="LNP-261211-ONE002", order_kind="常规", status="线性完成", project_code="P-ONE")
        pending = MolecularLnpWeekly(
            source_key="2026-12-14|P-ONE|pending",
            week_start=date(2026, 12, 14),
            project_code="P-ONE",
            status="待确认",
        )
        confirmed = MolecularLnpWeekly(
            source_key="2026-12-14|P-ONE|done",
            week_start=date(2026, 12, 14),
            project_code="P-ONE",
            status="已确认",
        )
        self.db.add_all([project, order, kept_order, pending, confirmed])
        self.db.commit()
        order_service.delete_order(self.db, order.id)
        self.assertIsNone(self.db.get(MolecularLnpOrder, order.id))
        self.assertEqual(self.db.get(MolecularLnpOrder, kept_order.id).status, "线性完成")
        self.assertEqual(self.db.get(MolecularLnpWeekly, pending.id).status, "待确认")
        self.assertEqual(self.db.get(SerumImmProject, project.id).project_code, "P-ONE")
        weekly_service.delete_row(self.db, pending.id)
        weekly_service.delete_row(self.db, confirmed.id)
        self.assertIsNone(self.db.get(MolecularLnpWeekly, pending.id))
        self.assertIsNone(self.db.get(MolecularLnpWeekly, confirmed.id))
        self.assertIsNotNone(self.db.get(MolecularLnpOrder, kept_order.id))

        first = library_service.save(self.db, {
            "target_name": "VISTA", "batch_no": "B1", "tube_count": "1", "library_no": "M201",
        })
        second = library_service.save(self.db, {
            "target_name": "PD1", "batch_no": "B2", "tube_count": "1", "library_no": "M202",
        })
        blocked = library_service.save(self.db, {
            "target_name": "CD19", "batch_no": "B3", "tube_count": "1", "library_no": "M203",
        })
        self.db.add(MolecularMrnaCheckout(
            request_no="MCK-261211-ONE01", stock_id=blocked["id"], quantity="2", status="已通过",
        ))
        self.db.commit()
        with self.assertRaisesRegex(ConflictError, "出库记录"):
            library_service.delete_stock(self.db, blocked["id"])
        self.assertIsNotNone(self.db.get(MolecularMrnaStock, blocked["id"]))
        self.assertIsNotNone(self.db.scalar(
            select(MolecularMrnaCheckout.id).where(MolecularMrnaCheckout.stock_id == blocked["id"])
        ))
        with tempfile.TemporaryDirectory() as folder:
            gel = SimpleNamespace(filename="M201-M202.png", file=io.BytesIO(b"png"), content_type="image/png")
            flow = SimpleNamespace(filename="vista.png", file=io.BytesIO(b"png"), content_type="image/png")
            with patch("modules.molecular_cell.lnp.library_service._uploads_root", return_value=Path(folder)):
                shared = library_service.upload_qc(self.db, gel, "", image_kind="线性胶图")
                own = library_service.upload_qc(self.db, flow, "VISTA B1", image_kind="mRNA转染流式结果")
                shared_path = shared["items"][0]["storage_path"]
                own_path = next(item["storage_path"] for item in own["items"] if item["stock_id"] == first["id"])
                library_service.delete_stock(self.db, first["id"])
                self.assertFalse((Path(folder) / own_path.lstrip("/")).is_file())
                self.assertTrue((Path(folder) / shared_path.lstrip("/")).is_file())
        self.assertIsNone(self.db.get(MolecularMrnaStock, first["id"]))
        self.assertEqual(
            list(self.db.scalars(select(MolecularMrnaQcImage).where(MolecularMrnaQcImage.stock_id == first["id"]))),
            [],
        )
        kept = list(self.db.scalars(select(MolecularMrnaQcImage).where(MolecularMrnaQcImage.stock_id == second["id"])))
        self.assertEqual(len(kept), 1)
        self.assertIsNotNone(self.db.get(MolecularMrnaStock, second["id"]))
        self.assertIsNotNone(self.db.get(MolecularMrnaStock, blocked["id"]))
        self.assertIsNotNone(self.db.get(MolecularLnpOrder, kept_order.id))

    def test_order_library_numbers_and_inbound_copies_type_without_rewriting_orders(self):
        earlier = MolecularLnpOrder(
            lnp_order_id="LNP-261216-AUZBQZ", order_kind="常规", status="未开始",
            project_code="21D123456", target_name="PD2", species="人", mrna_type="mRNA加尾",
            created_at=datetime(2026, 12, 16, 17, 4, 3),
            updated_at=datetime(2026, 12, 16, 17, 4, 3),
        )
        first = MolecularLnpOrder(
            lnp_order_id="LNP-261215-6O0SHT", order_kind="常规", status="未开始",
            project_code="21D213455", target_name="PD1", species="人", mrna_type="mRNA加尾",
            created_at=datetime(2026, 12, 15, 20, 8, 30),
            updated_at=datetime(2026, 12, 15, 20, 8, 30),
        )
        third = MolecularLnpOrder(
            lnp_order_id="LNP-261216-EBUGA9", order_kind="常规", status="未开始",
            project_code="21D123457", target_name="PD3", species="人", mrna_type="其它写法",
            created_at=datetime(2026, 12, 16, 17, 5, 4),
            updated_at=datetime(2026, 12, 16, 17, 5, 4),
        )
        self.db.add_all([earlier, first, third])
        self.db.commit()
        order_service.get_list(self.db, {"limit": 20})
        self.db.refresh(first)
        self.db.refresh(earlier)
        self.db.refresh(third)
        self.assertEqual((first.library_no, earlier.library_no, third.library_no), ("M1", "M2", "M3"))
        self.assertEqual(first.mrna_type, "mRNA加尾")
        self.assertEqual(first.project_code, "21D213455")
        self.assertEqual(first.updated_at, datetime(2026, 12, 15, 20, 8, 30))
        self.assertEqual(earlier.updated_at, datetime(2026, 12, 16, 17, 4, 3))
        kept = MolecularLnpOrder(
            lnp_order_id="LNP-KEPT", order_kind="常规", status="未开始",
            project_code="KEEP", target_name="PD9", species="人", library_no="M1",
            created_at=datetime(2026, 12, 10, 8, 0, 0),
            updated_at=datetime(2026, 12, 10, 8, 0, 0),
        )
        gap = MolecularLnpOrder(
            lnp_order_id="LNP-GAP", order_kind="常规", status="未开始",
            project_code="GAP", target_name="PD8", species="人",
            created_at=datetime(2026, 12, 17, 9, 0, 0),
            updated_at=datetime(2026, 12, 17, 9, 0, 0),
        )
        self.db.add_all([kept, gap])
        self.db.commit()
        order_service.assign_blank_library_nos(self.db)
        self.db.commit()
        self.db.refresh(kept)
        self.db.refresh(gap)
        self.db.refresh(first)
        self.assertEqual(kept.library_no, "M1")
        self.assertEqual(kept.updated_at, datetime(2026, 12, 10, 8, 0, 0))
        self.assertEqual(gap.library_no, "M4")
        self.assertEqual(first.library_no, "M1")
        created = order_service.save(self.db, {
            "project_code": "NEW", "target_name": "NX", "species": "鼠", "mrna_type": "mRNA加尾",
        })
        self.assertEqual(created["library_no"], "M5")
        self.assertEqual(self.db.get(MolecularLnpOrder, kept.id).library_no, "M1")

        low = MolecularLnpOrder(
            lnp_order_id="LNP-LOW", order_kind="常规", status="未开始",
            project_code=" P-IN ", target_name=" PD1 ", species=" 人 ",
            library_no="M7", mrna_type="mRNA",
        )
        high = MolecularLnpOrder(
            lnp_order_id="LNP-HIGH", order_kind="常规", status="未开始",
            project_code="P-IN", target_name="PD1", species="人",
            library_no="M8", mrna_type="mRNA加尾",
        )
        self.db.add_all([low, high])
        self.db.commit()
        blocked = MolecularMrnaStock(
            project_code="别的项目", target_name="别的", species="鼠", segment="S",
            batch_no="HOLD", library_no="M8",
        )
        legacy = MolecularMrnaStock(
            project_code="P-IN", target_name="PD1", species="人", segment="旧区段",
            batch_no="OLD", library_no="M2", mrna_category="mRNA", inbound_total="10",
            tube_count="4.64", outbound_total=None,
        )
        self.db.add_all([blocked, legacy])
        self.db.commit()
        shown = library_service.serialize_stock(legacy)
        self.assertEqual(shown["outbound_total"], "0.0")
        self.db.refresh(legacy)
        self.assertIsNone(legacy.outbound_total)
        self.assertEqual(legacy.library_no, "M2")
        self.assertEqual(legacy.tube_count, "4.64")
        ambiguous = library_service.save(self.db, {
            "project_code": "P-IN", "target_name": "PD1", "species": "人",
            "segment": "新区段", "batch_no": "NEWB",
            "conc": "2006.8", "total_volume": "1800", "inbound_total": "1",
        })
        self.assertEqual(ambiguous["inbound_total"], "3612.2")
        self.assertIsNone(ambiguous["library_no"])
        self.assertIsNone(ambiguous["mrna_category"])
        self.assertEqual(ambiguous["outbound_total"], "0.0")
        self.db.refresh(blocked)
        self.db.refresh(high)
        self.db.refresh(low)
        self.assertEqual(blocked.library_no, "M8")
        self.assertEqual(blocked.project_code, "别的项目")
        self.assertEqual(high.mrna_type, "mRNA加尾")
        self.assertEqual(high.library_no, "M8")
        self.assertEqual(low.library_no, "M7")
        low.project_code = "P-OTHER"
        self.db.commit()
        with self.assertRaisesRegex(ValueError, "库编号不能重复"):
            library_service.save(self.db, {
                "project_code": "P-IN", "target_name": "PD1", "species": "人",
                "segment": "新区段", "batch_no": "NEWB2",
                "conc": "2006.8", "total_volume": "1800",
            })
        self.db.rollback()
        self.db.refresh(blocked)
        self.db.refresh(high)
        self.assertEqual(blocked.library_no, "M8")
        self.assertEqual(high.mrna_type, "mRNA加尾")
        self.assertEqual(high.library_no, "M8")
        blocked.library_no = "MHOLD"
        self.db.commit()
        saved = library_service.save(self.db, {
            "project_code": "P-IN", "target_name": "PD1", "species": "人",
            "segment": "S", "batch_no": "OK",
            "conc": "2006.8", "total_volume": "1800", "inbound_total": "9",
        })
        self.assertEqual(saved["inbound_total"], "3612.2")
        self.assertEqual(saved["library_no"], "M8")
        self.assertEqual(saved["mrna_category"], "mRNA加尾")
        self.assertEqual(saved["outbound_total"], "0.0")
        self.db.refresh(high)
        self.assertEqual(high.mrna_type, "mRNA加尾")
        odd = library_service.save(self.db, {
            "project_code": "21D123457", "target_name": "PD3", "species": "人",
            "segment": "Z", "batch_no": "ODD", "conc": "10", "inbound_total": "20",
        })
        self.assertEqual(odd["library_no"], "M3")
        self.assertIsNone(odd["mrna_category"])
        self.db.refresh(third)
        self.assertEqual(third.mrna_type, "其它写法")
        _seed_stock_order(
            self.db, code="PTUBE", target="VISTA", species="人", segment="",
            lipid="SM102", single_amount="0", order_no="LNP-TUBE",
        )
        measured = library_service.save(self.db, {
            "project_code": "PTUBE", "target_name": "VISTA", "species": "人",
            "batch_no": "TUBE", "conc": "141", "total_volume": "5468.6",
        })
        self.assertEqual(measured["tube_count"], "5.5")
        self.assertEqual(len(measured["locations"]), 6)
        self.db.refresh(legacy)
        self.assertEqual(legacy.library_no, "M2")
        self.assertEqual(legacy.mrna_category, "mRNA")
        self.assertEqual(legacy.tube_count, "4.64")
        self.assertIsNone(legacy.outbound_total)


class LnpManageGateTests(unittest.TestCase):
    def test_delete_gate_is_manager_or_total_admin(self):
        page = _user({
            "molecular.page.lnp_order",
            "molecular.page.mrna_library",
            "molecular.page.lnp_weekly",
        })
        superuser = _user(set(), is_superuser=True)
        manager = _user({"molecular.lnp.manage"})
        yang = _user(set(), job_no="BJ1404")
        for key in ("lnp_order", "mrna_library", "lnp_weekly"):
            self.assertFalse(can_manage(page, key))
            self.assertFalse(can_manage(superuser, key))
            self.assertTrue(can_manage(manager, key))
            self.assertTrue(can_manage(yang, key))

    def test_stamp_and_pull_gates_are_manager_not_edit(self):
        from modules.molecular_cell.lnp.order_routes import _require_edit_or_manage, _require_manage

        for path in ("/stamp", "/pull"):
            route = next(item for item in order_routes.router.routes if item.path == path)
            deps = [dep.dependency for dep in route.dependencies]
            self.assertIn(_require_manage, deps)
            self.assertNotIn(_require_edit_or_manage, deps)
        save = next(item for item in order_routes.router.routes if item.path == "/save")
        save_deps = [dep.dependency for dep in save.dependencies]
        self.assertIn(_require_edit_or_manage, save_deps)
        self.assertNotIn(_require_manage, save_deps)

        _require_manage(_user({"molecular.lnp.manage"}))
        _require_manage(_user({"molecular.lnp_order.manage"}))
        _require_manage(_user(set(), job_no="BJ1404"))
        for blocked in (
            _user({"molecular.page.lnp_order", "molecular.lnp_order.edit"}),
            _user({"molecular.lnp.manage"}, is_superuser=True),
            _user(set(), is_superuser=True),
            _user({"molecular.lnp_weekly.manage"}),
            _user({"molecular.mrna_library.manage"}),
            _user(set(), job_no="BJ1308"),
        ):
            with self.assertRaises(HTTPException) as caught:
                _require_manage(blocked)
            self.assertEqual(caught.exception.status_code, 403)

    def test_reject_gate_is_three_job_numbers(self):
        self.assertTrue(weekly_service.can_reject_weekly("BJ1404"))
        self.assertTrue(weekly_service.can_reject_weekly(" BJ2300 "))
        self.assertTrue(weekly_service.can_reject_weekly("BJ1308"))
        self.assertFalse(weekly_service.can_reject_weekly(None))
        self.assertFalse(weekly_service.can_reject_weekly(""))
        self.assertFalse(weekly_service.can_reject_weekly("BJ0289"))
        self.assertFalse(can_manage(_user(set(), job_no="BJ1308"), "lnp_weekly"))

    def test_split_codes_do_not_open_unread_or_the_other_pages(self):
        order_code = PERMISSIONS["molecular.lnp_order.manage"]
        mrna_code = PERMISSIONS["molecular.mrna_library.manage"]
        self.assertEqual(order_code.name, "抗原LNP下单管理人")
        self.assertEqual(order_code.parent_code, "molecular.page.lnp_order")
        self.assertEqual(mrna_code.name, "mRNA库管理人")
        self.assertEqual(mrna_code.parent_code, "molecular.page.mrna_library")
        order_only = _user({"molecular.lnp_order.manage"})
        mrna_only = _user({"molecular.mrna_library.manage"})
        superuser = _user({"molecular.lnp_order.manage", "molecular.mrna_library.manage"}, is_superuser=True)
        for key in ("lnp_order", "mrna_library", "lnp_weekly"):
            self.assertFalse(can_manage(order_only, key))
            self.assertFalse(can_manage(mrna_only, key))
            self.assertFalse(can_manage(superuser, key))
        self.assertTrue(can_manage_order(order_only))
        self.assertTrue(can_manage_order(_user({"molecular.lnp.manage"})))
        self.assertTrue(can_manage_order(_user(set(), job_no="BJ1404")))
        self.assertFalse(can_manage_order(mrna_only))
        self.assertFalse(can_manage_order(_user({"molecular.lnp_order.edit"})))
        self.assertFalse(can_manage_order(superuser))
        self.assertTrue(can_manage_mrna(mrna_only))
        self.assertTrue(can_manage_mrna(_user({"molecular.lnp.manage"})))
        self.assertTrue(can_manage_mrna(_user(set(), job_no="BJ1404")))
        self.assertFalse(can_manage_mrna(order_only))
        self.assertFalse(can_manage_mrna(superuser))


def _xlsx(headers, rows) -> bytes:
    book = Workbook()
    sheet = book.active
    sheet.append(list(headers))
    for row in rows:
        sheet.append(list(row))
    buf = io.BytesIO()
    book.save(buf)
    return buf.getvalue()


class FormulaTests(unittest.TestCase):
    def test_examples_reverse_to_a_finite_decimal(self):
        self.assertEqual(reverse_mrna("mRNA*0.05", Fraction(10)), "200")
        self.assertEqual(reverse_mrna("(mRNA-1)*2", Fraction(10)), "6")
        self.assertEqual(reverse_mrna(" mRNA * 0.05 ", Fraction("1")), "20")

    def test_rejects_other_characters_zero_divide_and_non_linear(self):
        for formula in ("mRNA*0.05ug", "mrna*1", "2mRNA", "mRNA*mRNA", "5", "mRNA/0", "(mRNA+1)/(2-2)"):
            with self.assertRaises(FormulaError):
                reverse_mrna(formula, Fraction(10))

    def test_repeating_decimal_cannot_be_reversed(self):
        with self.assertRaisesRegex(FormulaError, "除不尽"):
            reverse_mrna("mRNA*3", Fraction(1))


class YieldCheckoutTests(DbTestCase):
    tables = SCHEME_TABLES

    def _week(self, **kwargs):
        payload = {
            "source_key": kwargs.pop("source_key", "week-1"),
            "week_start": date(2026, 12, 7),
            "project_code": "P1",
            "dose_date": date(2026, 12, 8),
            "target_name": "VISTA",
            "species": "人",
            "single_amount": "10",
            "lipid": "SM102",
            "antigen_name": "hMLCmRNA-LNP(OTHER)",
            "segment_choice": "S1",
            "rna_kind": "mRNA",
            "status": "待确认",
            "mrna_amount": "20",
        }
        payload.update(kwargs)
        row = MolecularLnpWeekly(**payload)
        self.db.add(row)
        self.db.commit()
        self.db.refresh(row)
        return row

    def _stock(self, **kwargs):
        payload = {
            "project_code": "P1",
            "target_name": "VISTA",
            "species": "人",
            "batch_no": "B1",
            "segment": "S1",
            "mrna_category": "mRNA",
            "tube_mass": "1",
            "conc": "12.5",
            "inbound_total": "100",
            "outbound_total": "0",
        }
        payload.update(kwargs)
        row = MolecularMrnaStock(**payload)
        self.db.add(row)
        self.db.commit()
        self.db.refresh(row)
        return row

    def test_project_code_is_editable_and_not_part_of_the_batch_key(self):
        saved = library_service.save(self.db, {
            "project_code": "P1", "target_name": "VISTA", "batch_no": "B1", "tube_count": "1",
        })
        self.assertEqual(saved["project_code"], "P1")
        with self.assertRaisesRegex(ValueError, "同一批"):
            library_service.save(self.db, {"project_code": "P2", "target_name": "VISTA", "batch_no": "B1"})
        listed = library_service.get_list(self.db, {"keyword": "P1"})
        self.assertEqual(listed["total"], 1)
        template, _name = library_service.stock_template()
        book = load_workbook(template)
        headers = [cell.value for cell in next(book.active.iter_rows(max_row=1))]
        self.assertEqual(headers[0], "项目编号")

    def test_calculate_uses_the_row_lipid_and_leaves_other_rows(self):
        good = self._week(single_amount="100", mrna_amount=None)
        bad = self._week(
            source_key="week-2",
            project_code="P2",
            target_name="PD1",
            dose_date=date(2026, 12, 9),
            lipid="没有公式",
            single_amount="不是数",
            mrna_amount="旧值",
            mrna_conc="旧浓度",
        )
        other_week = self._week(
            source_key="other-week",
            week_start=date(2026, 12, 14),
            mrna_amount="留着",
            mrna_conc="留着",
        )
        result = weekly_service.calculate_week(self.db, "2026-12-07", formulas=[
            {"lipid": " OTHER ", "formula": "mRNA*1"},
            {"lipid": "SM102", "formula": "mRNA*0.05"},
            {"lipid": "没有公式", "formula": "mRNA*mRNA"},
        ])
        self.assertEqual(result["calculated"], 1)
        self.assertEqual(len(result["failed"]), 1)
        self.assertEqual(result["failed"][0]["project_code"], "P2")
        self.assertEqual(result["failed"][0]["target_name"], "PD1")
        self.assertEqual(result["failed"][0]["dose_date"], "2026-12-09")
        self.assertIn("反推不了", result["failed"][0]["reason"])
        stored = {
            row.lipid: row.formula
            for row in self.db.scalars(select(MolecularLnpYieldFormula)).all()
        }
        self.assertEqual(stored.get("SM102"), "mRNA*0.05")
        self.assertEqual(stored.get("OTHER"), "mRNA*1")
        self.assertNotIn("没有公式", stored)
        self.db.refresh(good)
        self.db.refresh(bad)
        self.db.refresh(other_week)
        self.assertEqual(good.mrna_amount, "391")
        self.assertNotEqual(good.mrna_amount, "2000")
        self.assertIsNone(bad.mrna_amount)
        self.assertEqual(bad.mrna_conc, "旧浓度")
        self.assertEqual(other_week.mrna_amount, "留着")
        self.assertEqual(other_week.mrna_conc, "留着")
        listed = weekly_service.list_formulas(self.db, "2026-12-07")
        lipids = [item["lipid"] for item in listed["items"]]
        self.assertEqual(lipids[:2], ["SM102", "没有公式"])
        self.assertIn("OTHER", lipids)

    def test_checkout_splits_by_text_order_and_does_not_deduct(self):
        row = self._week(species="人", mrna_amount="12", status="已确认")
        first = self._stock(batch_no="10", conc="from-10", inbound_total="5", project_code=" P1 ")
        second = self._stock(batch_no="2", conc="from-2", inbound_total="5")
        empty = self._stock(batch_no="", conc="empty", inbound_total="100")
        self._stock(batch_no="人猴", species="人、猴", conc="mixed", inbound_total="100")
        self._stock(project_code="P9", batch_no="别的项目", conc="nope", inbound_total="100")
        result = weekly_service.checkout_week(self.db, "2026-12-07", applicant="杨静")
        self.assertEqual(result["created"], 3)
        self.assertEqual(result["notes"], [])
        self.db.refresh(row)
        self.assertEqual(row.mrna_amount, "12")
        self.assertEqual(row.mrna_conc, "from-10+from-2+empty")
        self.assertIsNone(row.mrna_volume)
        self.db.refresh(first)
        self.db.refresh(second)
        self.db.refresh(empty)
        self.assertEqual(first.outbound_total, "0")
        self.assertEqual(second.outbound_total, "0")
        self.assertEqual(empty.outbound_total, "0")
        checkouts = self.db.scalars(select(MolecularMrnaCheckout).order_by(MolecularMrnaCheckout.id.asc())).all()
        self.assertEqual([item.stock_id for item in checkouts], [first.id, second.id, empty.id])
        self.assertEqual([item.quantity for item in checkouts], ["5", "5", "2"])
        self.assertTrue(all(item.status == "待审核" and item.applicant == "杨静" for item in checkouts))
        self.assertEqual(row.checkout_request_nos, ",".join(item.request_no for item in checkouts))
        again = weekly_service.checkout_week(self.db, "2026-12-07", applicant="杨静")
        self.assertEqual(again["created"], 0)
        self.assertIn("已经有待审核", again["notes"][0]["reason"])
        still_pending = self.db.scalars(
            select(MolecularMrnaCheckout).where(MolecularMrnaCheckout.status == "待审核")
        ).all()
        self.assertEqual(len(still_pending), 3)

    def test_one_batch_writes_conc_and_species_is_not_split(self):
        row = self._week(species="人、猴", mrna_amount="3", status="已确认")
        human = self._stock(species="人", batch_no="2", conc="human", inbound_total="100")
        mixed = self._stock(species="人、猴", batch_no="10", conc="mixed", inbound_total="100")
        result = weekly_service.checkout_week(self.db, "2026-12-07", applicant="实验员")
        self.assertEqual(result["created"], 1)
        self.assertEqual(result["notes"], [])
        self.db.refresh(row)
        self.assertEqual(row.mrna_conc, "mixed")
        self.assertEqual(row.mrna_amount, "3")
        checkout = self.db.scalar(select(MolecularMrnaCheckout))
        self.assertEqual(checkout.stock_id, mixed.id)
        self.assertEqual(checkout.quantity, "3")
        self.assertNotEqual(checkout.stock_id, human.id)
        self.db.refresh(mixed)
        self.assertEqual(mixed.outbound_total, "0")

    def test_short_batch_reports_the_gap_and_skips_unusable_stock(self):
        row = self._week(mrna_amount="20", status="已确认")
        self._stock(batch_no="10", conc="early", inbound_total=None, outbound_total=None)
        usable = self._stock(batch_no="2", conc="later", inbound_total="8", outbound_total="0")
        self._stock(batch_no="9", conc="gone", inbound_total="4", outbound_total="4")
        result = weekly_service.checkout_week(self.db, "2026-12-07", applicant="实验员")
        self.assertEqual(result["created"], 1)
        self.assertIn("还差 12", result["notes"][0]["reason"])
        self.db.refresh(row)
        self.assertEqual(row.mrna_conc, "later")
        self.assertEqual(row.mrna_amount, "20")
        checkout = self.db.scalar(select(MolecularMrnaCheckout))
        self.assertEqual(checkout.stock_id, usable.id)
        self.assertEqual(checkout.quantity, "8")
        self.db.refresh(usable)
        self.assertEqual(usable.outbound_total, "0")

    def test_empty_project_or_species_or_missing_stock_does_not_checkout(self):
        blank_project = self._week(source_key="blank-project", project_code="  ", mrna_conc="旧", status="已确认")
        blank_species = self._week(source_key="blank-species", project_code="P2", species="", mrna_conc="旧", status="已确认")
        missing = self._week(source_key="missing", project_code="P3", species="鼠", mrna_conc="旧", status="已确认")
        wrong_species = self._week(source_key="wrong-species", project_code="P4", species="狗", mrna_conc="旧", status="已确认")
        self._stock(project_code="P4", species="鼠", batch_no="B1", inbound_total="50")
        result = weekly_service.checkout_week(self.db, "2026-12-07", applicant="实验员")
        reasons = {item["project_code"]: item["reason"] for item in result["notes"]}
        self.assertEqual(result["created"], 0)
        self.assertEqual(reasons[blank_project.project_code], "项目编号空着")
        self.assertIn("种属空着", reasons["P2"])
        self.assertIn("库存没有这个项目编号", reasons["P3"])
        self.assertIn("种属对不上", reasons["P4"])
        self.assertIsNone(self.db.scalar(select(MolecularMrnaCheckout.id)))
        for row in (blank_project, blank_species, missing, wrong_species):
            self.db.refresh(row)
            self.assertEqual(row.mrna_conc, "旧")

    def test_rejected_request_can_be_submitted_again_and_approval_deducts(self):
        row = self._week(mrna_amount="4", status="已确认")
        stock = self._stock(inbound_total="10", conc="12.5")
        first = weekly_service.checkout_week(self.db, "2026-12-07", applicant="实验员")
        self.assertEqual(first["created"], 1)
        checkout = self.db.scalar(select(MolecularMrnaCheckout))
        library_service.review_checkout(self.db, {"id": checkout.id, "decision": "已驳回"}, reviewer="杨静")
        self.db.refresh(stock)
        self.assertEqual(stock.outbound_total, "0")
        second = weekly_service.checkout_week(self.db, "2026-12-07", applicant="实验员")
        self.assertEqual(second["created"], 1)
        latest = self.db.scalars(select(MolecularMrnaCheckout).order_by(MolecularMrnaCheckout.id.desc())).first()
        reviewed = library_service.review_checkout(self.db, {"id": latest.id, "decision": "已通过"}, reviewer="杨静")
        self.assertEqual(reviewed["status"], "已通过")
        self.db.refresh(stock)
        self.assertEqual(stock.outbound_total, "4")
        self.db.refresh(row)
        self.assertEqual(row.mrna_conc, "12.5")
        self.assertNotIn(checkout.request_no, row.checkout_request_nos)

    def test_partial_approved_checkout_supplements_only_shortfall_and_preserves_approved_nos(self):
        row = self._week(mrna_amount="60", status="已确认")
        self._stock(batch_no="B1", inbound_total="30", conc="1.2")
        r1 = weekly_service.checkout_week(self.db, "2026-12-07", applicant="实验员")
        self.assertEqual(r1["created"], 1)
        self.assertIn("还差 30", r1["notes"][0]["reason"])
        ck1 = self.db.scalar(select(MolecularMrnaCheckout))
        self.assertEqual(ck1.quantity, "30")
        library_service.review_checkout(self.db, {"id": ck1.id, "decision": "已通过"}, reviewer="杨静")
        self._stock(batch_no="B2", inbound_total="50", conc="1.5")
        r2 = weekly_service.checkout_week(self.db, "2026-12-07", applicant="实验员")
        self.assertEqual(r2["created"], 1)
        self.db.refresh(row)
        cks = self.db.scalars(select(MolecularMrnaCheckout).order_by(MolecularMrnaCheckout.id.asc())).all()
        self.assertEqual([c.quantity for c in cks], ["30", "30"])
        self.assertEqual(row.checkout_request_nos, f"{cks[0].request_no},{cks[1].request_no}")
        self.assertEqual(row.mrna_conc, "1.2+1.5")
        self.assertEqual(row.mrna_volume, "25+20=45")
        library_service.review_checkout(self.db, {"id": cks[1].id, "decision": "已通过"}, reviewer="杨静")
        r3 = weekly_service.checkout_week(self.db, "2026-12-07", applicant="实验员")
        self.assertEqual(r3["created"], 0)
        self.assertIn("已经有已通过出库", r3["notes"][0]["reason"])

    def test_two_weekly_rows_do_not_double_allocate_same_stock_and_review_blocks_overdraw(self):
        first_row = self._week(source_key="w-1", mrna_amount="5", status="已确认")
        second_row = self._week(source_key="w-2", dose_date=date(2026, 12, 9), mrna_amount="5", status="已确认")
        stock = self._stock(inbound_total="8", conc="10")
        result = weekly_service.checkout_week(self.db, "2026-12-07", applicant="实验员")
        self.assertEqual(result["created"], 2)
        self.assertEqual(len(result["notes"]), 1)
        self.assertIn("还差 2", result["notes"][0]["reason"])
        checkouts = self.db.scalars(select(MolecularMrnaCheckout).order_by(MolecularMrnaCheckout.id.asc())).all()
        self.assertEqual([c.quantity for c in checkouts], ["5", "3"])
        self.db.refresh(first_row)
        self.db.refresh(second_row)
        self.assertTrue(first_row.checkout_request_nos)
        self.assertTrue(second_row.checkout_request_nos)

        extra = library_service.submit_checkout(self.db, {"stock_id": stock.id, "quantity": "6"}, applicant="实验员")
        library_service.review_checkout(self.db, {"id": checkouts[0].id, "decision": "已通过"}, reviewer="杨静")
        with self.assertRaisesRegex(ValueError, "库存余量不足"):
            library_service.review_checkout(self.db, {"id": extra["id"], "decision": "已通过"}, reviewer="杨静")
        self.db.refresh(stock)
        self.assertEqual(stock.outbound_total, "5")

    def test_open_page_writes_conc_and_volume_without_checkout(self):
        row = self._week(status="已确认", mrna_amount="15", segment_choice="（1-100）", rna_kind="mRNA")
        self._stock(segment="（1-100）", conc="5", inbound_total="100", batch_no="1", locations=["1-1-1-A1"])
        self._stock(segment="", conc="9", inbound_total="100", batch_no="0")
        self._stock(segment="（1-100）", target_name="别的靶点", conc="8", inbound_total="100", batch_no="2")
        listed = weekly_service.get_list(self.db, {"week_start": "2026-12-07", "limit": 50}, viewer="别人")
        item = next(entry for entry in listed["items"] if entry["id"] == row.id)
        self.assertEqual(item["mrna_conc"], "5")
        self.assertEqual(item["mrna_volume"], "3")
        self.assertIsNone(self.db.scalar(select(MolecularMrnaCheckout.id)))
        self.db.refresh(row)
        self.assertEqual(row.mrna_conc, "5")
        self.assertEqual(row.mrna_volume, "3")
        self.assertEqual(row.stock_location, "1-1-1-A1")

    def test_multi_batch_volume_drops_a_blank_term(self):
        row = self._week(status="已确认", mrna_amount="15", segment_choice="S1")
        self._stock(batch_no="1", conc="5", inbound_total="10")
        self._stock(batch_no="2", conc="不是数字", inbound_total="20")
        self._stock(batch_no="3", segment="S2", conc="5", inbound_total="100")
        weekly_service.get_list(self.db, {"week_start": "2026-12-07", "limit": 50}, viewer="别人")
        self.db.refresh(row)
        self.assertEqual(row.mrna_conc, "5+不是数字")
        self.assertEqual(row.mrna_volume, "2")
        self.assertIsNone(self.db.scalar(select(MolecularMrnaCheckout.id)))
        mixed = self._week(source_key="week-mixed", status="已确认", mrna_amount="30", segment_choice="S9")
        self._stock(project_code="P1", segment="S9", batch_no="1", conc="5", inbound_total="10")
        self._stock(project_code="P1", segment="S9", batch_no="2", conc="", inbound_total="10")
        self._stock(project_code="P1", segment="S9", batch_no="3", conc="4", inbound_total="100")
        weekly_service.get_list(self.db, {"week_start": "2026-12-07", "limit": 50}, viewer="别人")
        self.db.refresh(mixed)
        self.assertEqual(mixed.mrna_conc, "5++4")
        self.assertEqual(mixed.mrna_volume, "2+2.5=4.5")

    def test_both_empty_segments_match_and_one_sided_empty_does_not(self):
        both_empty = self._week(
            source_key="both-empty", status="已确认", mrna_amount="10",
            segment_choice="  ", rna_kind="mRNA",
        )
        weekly_filled = self._week(
            source_key="weekly-filled", status="已确认", mrna_amount="10",
            segment_choice="S1", project_code="P2",
        )
        stock_filled = self._week(
            source_key="stock-filled", status="已确认", mrna_amount="10",
            segment_choice="", project_code="P3",
        )
        slash = self._week(
            source_key="slash", status="已确认", mrna_amount="10",
            segment_choice="/", project_code="P4",
        )
        blank_kind = self._week(
            source_key="blank-kind-empty-seg", status="已确认", mrna_amount="10",
            segment_choice="", rna_kind="", project_code="P5",
        )
        matched = self._stock(
            segment="", conc="8", inbound_total="100", locations=["3-1-1-A1"], batch_no="1",
        )
        self._stock(
            project_code="P2", segment="", conc="7", inbound_total="100", locations=["3-1-1-B1"],
        )
        self._stock(
            project_code="P3", segment="S1", conc="6", inbound_total="100", locations=["3-1-1-C1"],
        )
        self._stock(
            project_code="P4", segment="", conc="5", inbound_total="100", locations=["3-1-1-D1"],
        )
        self._stock(
            project_code="P5", segment="", conc="4", inbound_total="100", locations=["3-1-1-E1"],
        )
        listed = weekly_service.get_list(self.db, {"week_start": "2026-12-07", "limit": 50}, viewer="别人")
        shown = {entry["id"]: entry for entry in listed["items"]}
        self.assertEqual(shown[both_empty.id]["mrna_conc"], "8")
        self.assertEqual(shown[both_empty.id]["stock_location"], "3-1-1-A1")
        self.assertIsNone(shown[weekly_filled.id]["mrna_conc"])
        self.assertIsNone(shown[weekly_filled.id]["stock_location"])
        self.assertIsNone(shown[stock_filled.id]["mrna_conc"])
        self.assertIsNone(shown[stock_filled.id]["stock_location"])
        self.assertIsNone(shown[slash.id]["mrna_conc"])
        self.assertIsNone(shown[slash.id]["stock_location"])
        self.assertIsNone(shown[blank_kind.id]["stock_location"])
        self.db.refresh(both_empty)
        self.assertEqual(both_empty.mrna_conc, "8")
        self.assertEqual(both_empty.mrna_volume, "1.25")
        self.assertEqual(both_empty.stock_location, "3-1-1-A1")
        self.assertIsNone(self.db.scalar(select(MolecularMrnaCheckout.id)))

        checked = weekly_service.checkout_week(self.db, "2026-12-07", applicant="杨静", ids=[both_empty.id])
        self.assertEqual(checked["created"], 1)
        self.assertEqual(checked["notes"], [])
        checkout = self.db.scalar(select(MolecularMrnaCheckout))
        self.assertEqual(checkout.stock_id, matched.id)
        self.assertEqual(checkout.quantity, "10")
        skipped = weekly_service.checkout_week(
            self.db, "2026-12-07", applicant="杨静",
            ids=[weekly_filled.id, stock_filled.id, slash.id, blank_kind.id],
        )
        self.assertEqual(skipped["created"], 0)
        reasons = {item["project_code"]: item["reason"] for item in skipped["notes"]}
        self.assertEqual(reasons["P2"], "区段对不上")
        self.assertEqual(reasons["P3"], "区段对不上")
        self.assertEqual(reasons["P4"], "区段对不上")
        self.assertEqual(reasons["P5"], "mRNA类型空着")

        self._approve_pending()
        listed_returns = weekly_service.list_returns(self.db, "2026-12-07")
        self.assertEqual(len(listed_returns["items"]), 0)
        both_empty.mrna_amount = "6"
        self.db.commit()
        listed_returns = weekly_service.list_returns(self.db, "2026-12-07")
        self.assertEqual(len(listed_returns["items"]), 1)
        self.assertEqual(listed_returns["items"][0]["return_amount"], "4")
        done = weekly_service.confirm_return(self.db, both_empty.id, actor="杨静")
        self.assertTrue(done["ok"], done)
        self.db.refresh(matched)
        self.assertEqual(matched.outbound_total, "6")

    def test_match_needs_mrna_kind_and_ignores_order_type(self):
        row = self._week(status="已确认", mrna_amount="10", rna_kind=" mRNA加尾 ")
        self._stock(batch_no="1", mrna_category="mRNA", inbound_total="100", locations=["1-1-1-A1"])
        matched = self._stock(
            batch_no="2", mrna_category="mRNA加尾", inbound_total="100", locations=["1-1-1-B1"], conc="5",
        )
        self.db.add(MolecularLnpOrder(
            lnp_order_id="LNP-TYPE", project_code="P1", order_kind="常规", status="未开始",
            target_name="VISTA", species="人", mrna_type="CircRNA",
        ))
        self.db.commit()
        listed = weekly_service.get_list(self.db, {"week_start": "2026-12-07", "limit": 50}, viewer="别人")
        item = next(entry for entry in listed["items"] if entry["id"] == row.id)
        self.assertEqual(item["mrna_conc"], "5")
        self.assertEqual(item["stock_location"], "1-1-1-B1")
        blank = self._week(source_key="blank-kind", status="已确认", mrna_amount="10", rna_kind="")
        weekly_service.get_list(self.db, {"week_start": "2026-12-07", "limit": 50}, viewer="别人")
        self.db.refresh(blank)
        self.assertIsNone(blank.stock_location)
        self.assertEqual(matched.mrna_category, "mRNA加尾")

    def test_empty_amount_uses_reverse_and_location_only_used_batches(self):
        row = self._week(status="已确认", mrna_amount=None, single_amount="10", lipid="SM102")
        first = self._stock(batch_no="1", inbound_total="200", conc="10", locations=["1-1-1-A1"])
        self._stock(batch_no="2", inbound_total="200", conc="10", locations=["1-1-1-B1"])
        weekly_service.get_list(self.db, {"week_start": "2026-12-07", "limit": 50}, viewer="别人")
        self.db.refresh(row)
        need = order_service.reverse_single_mrna("10", "SM102")
        self.assertEqual(row.mrna_amount, None)
        self.assertEqual(row.mrna_conc, "10")
        self.assertEqual(row.mrna_volume, amount.format_quantity(need / amount.parse_quantity("10")))
        self.assertEqual(row.stock_location, "1-1-1-A1")
        self.assertEqual(first.batch_no, "1")

    def test_whole_tube_checkout_and_selected_rows_only(self):
        first = self._week(source_key="pick-1", status="已确认", mrna_amount="12")
        second = self._week(source_key="pick-2", status="已确认", mrna_amount="12", dose_date=date(2026, 12, 9))
        early = self._stock(batch_no="1", tube_mass="5", inbound_total="5", conc="5", locations=["2-1-1-A1"])
        later = self._stock(batch_no="2", tube_mass="10", inbound_total="20", conc="10", locations=["2-1-1-B1"])
        picked = weekly_service.checkout_week(self.db, "2026-12-07", applicant="杨静", ids=[first.id])
        self.assertEqual(picked["created"], 2)
        self.db.refresh(first)
        self.db.refresh(second)
        self.assertEqual(first.mrna_conc, "5+10")
        self.assertEqual(first.mrna_volume, "1+1=2")
        self.assertEqual(first.stock_location, "2-1-1-A1、2-1-1-B1")
        self.assertIsNone(second.checkout_request_nos)
        checkouts = self.db.scalars(select(MolecularMrnaCheckout).order_by(MolecularMrnaCheckout.id.asc())).all()
        self.assertEqual([item.quantity for item in checkouts], ["5", "10"])
        self.assertEqual([item.stock_id for item in checkouts], [early.id, later.id])
        self.assertTrue(all(item.status == "待审核" for item in checkouts))
        self.db.refresh(early)
        self.db.refresh(later)
        self.assertEqual(early.outbound_total, "0")
        self.assertEqual(later.outbound_total, "0")
        weekly_service.get_list(self.db, {"week_start": "2026-12-07", "limit": 50}, viewer="别人")
        self.db.refresh(first)
        self.assertEqual(first.mrna_conc, "5+10")
        self.assertEqual(first.mrna_volume, "1+1=2")
        self.assertEqual(first.stock_location, "2-1-1-A1、2-1-1-B1")

    def test_multi_batch_return_takes_extra_from_later_batch(self):
        row = self._week(status="已确认", mrna_amount="6")
        early = self._stock(
            batch_no="1", tube_mass="5", inbound_total="5", outbound_total="0",
            locations=["1-1-1-A1"], library_no="M1",
        )
        later = self._stock(
            batch_no="2", tube_mass="10", inbound_total="10", outbound_total="0",
            locations=["1-1-1-B1"], library_no="M2",
        )
        checked = weekly_service.checkout_week(self.db, "2026-12-07", applicant="杨静")
        self.assertEqual(checked["created"], 2)
        self._approve_pending()
        listed = weekly_service.list_returns(self.db, "2026-12-07")
        self.assertEqual(len(listed["items"]), 1)
        self.assertEqual(listed["items"][0]["return_amount"], "9")
        self.assertEqual(listed["items"][0]["batch_no"], "2")
        done = weekly_service.confirm_return(self.db, row.id, actor="杨静")
        self.assertTrue(done["ok"], done)
        self.db.refresh(early)
        self.db.refresh(later)
        self.db.refresh(row)
        self.assertEqual(early.outbound_total, "5")
        self.assertEqual(later.outbound_total, "1")
        self.assertEqual(row.return_amount, "9")

    def test_type_mismatch_only_when_an_order_lines_up(self):
        row = self._week(
            status="已确认", rna_kind="mRNA", antigen_name="抗原",
        )
        self.db.add(MolecularLnpOrder(
            lnp_order_id="LNP-MATCH", project_code="P1", order_kind="常规", status="未开始",
            target_name="VISTA", species="人", antigen_name="抗原", mrna_type="CircRNA",
        ))
        self.db.add(MolecularLnpOrder(
            lnp_order_id="LNP-OTHER", project_code="P9", order_kind="常规", status="未开始",
            target_name="VISTA", species="人", antigen_name="抗原", mrna_type="mRNA",
        ))
        self.db.commit()
        listed = weekly_service.get_list(self.db, {"week_start": "2026-12-07", "limit": 50}, viewer="别人")
        shown = next(entry for entry in listed["items"] if entry["id"] == row.id)
        self.assertTrue(shown["type_mismatch"])
        self.assertEqual(shown["rna_kind"], "mRNA")
        orders = order_service.get_list(self.db, {"limit": 50})
        by_no = {item["lnp_order_id"]: item for item in orders["items"]}
        self.assertTrue(by_no["LNP-MATCH"]["type_mismatch"])
        self.assertFalse(by_no["LNP-OTHER"]["type_mismatch"])
        same = order_service.save(self.db, {"id": by_no["LNP-MATCH"]["id"], "mrna_type": "mRNA"})
        self.assertFalse(same["type_mismatch"])

    def test_stock_segment_is_saved_as_typed(self):
        saved = library_service.save(self.db, {
            "target_name": "VISTA", "batch_no": "B9", "segment": " （1-100） ",
        })
        self.assertEqual(saved["segment"], "（1-100）")
        cleared = library_service.save(self.db, {"id": saved["id"], "segment": "   "})
        self.assertIsNone(cleared["segment"])

    def test_encryption_failure_does_not_record_export(self):
        row = self._week(status="已确认")
        with patch("integrations.drm_service._get_drm_runtime", return_value=None):
            with self.assertRaisesRegex(ValueError, "文件加密未完成"):
                weekly_service.export_week(self.db, {"ids": [row.id]})
        self.db.refresh(row)
        self.assertIsNone(row.exported_on)

    @mock_download_drm
    def test_weekly_read_and_export_copy_do_not_update_records(self):
        row = self._week(status="已确认")
        viewer = _user([weekly_routes.PAGE_PERMISSION])
        editor = _user([weekly_routes.PAGE_PERMISSION, weekly_routes.EDIT_PERMISSION])
        data = weekly_routes.ListRequest(week_start="2026-12-07", ids=[row.id], copy_only=False)
        with (
            patch.object(weekly_service, "fill_blank_owners") as owners,
            patch.object(weekly_service, "refresh_week_yield") as refresh,
            patch.object(self.db, "commit", wraps=self.db.commit) as commit,
        ):
            weekly_routes.list_rows(data, self.db, viewer, viewer)
            response = weekly_routes.export_rows(data, self.db, viewer)
            self.assertIn("副本.xlsx", unquote(response.headers["content-disposition"]))
            weekly_routes.export_rows(data.model_copy(update={"copy_only": True}), self.db, editor)
            owners.assert_not_called()
            refresh.assert_not_called()
            commit.assert_not_called()
            self.assertFalse(self.db.dirty)
            self.assertIsNone(row.exported_on)

        weekly_routes.export_rows(data, self.db, editor)
        self.db.refresh(row)
        self.assertEqual(row.exported_on, today_local())

    @mock_download_drm
    def test_formal_export_clears_weekly_unread_and_copy_does_not(self):
        from modules.molecular_cell.menu_unread.service import counts, remember_new

        fresh = self._week(status="已确认", source_key="unread-fresh")
        already = self._week(status="已确认", source_key="unread-old", exported_on=date(2026, 12, 1))
        waiting = self._week(status="待确认", source_key="unread-pending", project_code="P9")
        remember_new(self.db, "lnp_weekly", fresh.id)
        remember_new(self.db, "lnp_weekly", already.id)
        remember_new(self.db, "lnp_weekly", waiting.id)
        self.db.commit()
        manager = _user(["molecular.page.lnp_weekly", "molecular.lnp.manage"])
        self.assertEqual(counts(self.db, manager).get("lnp_weekly"), 1)

        weekly_service.export_week(self.db, {"ids": [fresh.id]}, record_export=False)
        self.db.refresh(fresh)
        self.assertIsNone(fresh.exported_on)
        self.assertEqual(counts(self.db, manager).get("lnp_weekly"), 1)
        old_mark = self.db.scalar(
            select(MolecularMenuPending).filter_by(module_key="lnp_weekly", entity_id=already.id)
        )
        self.assertIsNone(old_mark.cleared_at)

        weekly_service.export_week(self.db, {"ids": [fresh.id, already.id, waiting.id]})
        self.db.refresh(fresh)
        self.db.refresh(already)
        self.db.refresh(waiting)
        self.assertEqual(fresh.exported_on, today_local())
        self.assertEqual(already.exported_on, date(2026, 12, 1))
        self.assertIsNone(waiting.exported_on)
        self.assertNotIn("lnp_weekly", counts(self.db, manager))
        self.db.refresh(old_mark)
        self.assertIsNone(old_mark.cleared_at)
        fresh_mark = self.db.scalar(
            select(MolecularMenuPending).filter_by(module_key="lnp_weekly", entity_id=fresh.id)
        )
        waiting_mark = self.db.scalar(
            select(MolecularMenuPending).filter_by(module_key="lnp_weekly", entity_id=waiting.id)
        )
        self.assertIsNotNone(fresh_mark.cleared_at)
        self.assertIsNone(waiting_mark.cleared_at)

    def test_weekly_keeps_step_other_component_when_order_blank(self):
        self.db.add(SerumImmProject(experiment_id="E-OC", project_code="P-OC", target_name="PTGIR", owner="李婉绮"))
        self.db.add(SerumImmMouse(experiment_id="E-OC", group_id="G1", mouse_count="4", cage_position="笼1"))
        self.db.add(SerumImmAntigen(
            experiment_id="E-OC", antigen_id="A1", antigen_name="PTGIR-LNP", antigen_type="LNP", species="人",
        ))
        self.db.add(SerumImmStep(
            experiment_id="E-OC", group_id="G1", antigen_id="A1", stage_name="一免",
            antigen_dose="25ug", injection_volume="50ul", lnp_prep_volume="20/50",
            other_component="AA氨基酸", lipid_name="ALC", date_actual="2026-12-16",
        ))
        self.db.add(MolecularLnpWeekly(
            source_key="2026-12-14|P-OC|2026-12-16|PTGIR-LNP",
            week_start=date(2026, 12, 14),
            project_code="P-OC",
            dose_date=date(2026, 12, 16),
            target_name="PTGIR",
            species="人",
            single_amount="100",
            lipid="ALC",
            antigen_name="PTGIR-LNP",
            owner_name="李婉绮",
            status="已确认",
        ))
        self.db.add(MolecularLnpOrder(
            lnp_order_id="LNP-261215-OLDTOT",
            order_kind="常规",
            status="未开始",
            project_code="P-OC",
            target_name="PTGIR",
            species="人",
            single_amount="100",
            immune_times=3,
            lipid="ALC",
            other_component="",
        ))
        self.db.commit()

        listed = weekly_service.get_list(self.db, {"week_start": "2026-12-14", "limit": 20}, viewer="杨静")
        self.assertEqual(len(listed["items"]), 1)
        item = listed["items"][0]
        self.assertEqual(item["other_component"], "AA氨基酸")
        self.assertEqual(item["lnp_prep_volume"], "20ug/50ul")
        self.assertEqual(item["order_kind"], "常规")

    @mock_download_drm
    def test_weekly_repeated_download_is_current_copy_and_keeps_first_date(self):
        first = date(2026, 1, 5)
        old = self._week(status="已确认", exported_on=first, project_code="最新项目", mrna_volume="9")
        fresh = self._week(source_key="fresh", status="已确认")
        viewer = _user([weekly_routes.PAGE_PERMISSION])
        editor = _user([weekly_routes.PAGE_PERMISSION, weekly_routes.EDIT_PERMISSION])
        with (
            patch.object(weekly_service, "_assign_plan_fields") as assign,
            patch.object(self.db, "commit", wraps=self.db.commit) as commit,
        ):
            for user in (viewer, editor):
                data = weekly_routes.ListRequest(week_start="2026-12-07", ids=[old.id], copy_only=True)
                response = weekly_routes.export_rows(data, self.db, user)
                self.assertIn("当前数据副本.xlsx", unquote(response.headers["content-disposition"]))
                sheet = load_workbook(io.BytesIO(unpack_download(response.body))).active
                self.assertIn("当前数据副本", sheet["A1"].value)
                self.assertEqual(sheet["C3"].value, "最新项目")
                self.assertEqual(sheet.cell(3, sheet.max_column).value, first.isoformat())
            with self.assertRaisesRegex(ValueError, "没有可导出"):
                weekly_service.export_week(self.db, {"week_start": "2026-12-14", "ids": [old.id]}, record_export=False)
            assign.assert_not_called()
            commit.assert_not_called()
        again = weekly_routes.export_rows(weekly_routes.ListRequest(ids=[old.id]), self.db, editor)
        filename = unquote(again.headers["content-disposition"])
        self.assertIn("LNP-mRNA交接单.xlsx", filename)
        self.assertNotIn("副本", filename)
        official = load_workbook(io.BytesIO(unpack_download(again.body))).active
        self.assertNotIn("副本", official["A1"].value)
        self.assertEqual(official.cell(3, official.max_column).value, today_local().isoformat())
        self.db.refresh(old)
        self.assertEqual(old.exported_on, first)
        self.assertEqual(old.mrna_volume, "9")
        mixed = weekly_routes.export_rows(
            weekly_routes.ListRequest(ids=[fresh.id, old.id]), self.db, editor,
        )
        self.assertNotIn("副本", unquote(mixed.headers["content-disposition"]))
        self.db.refresh(old)
        self.db.refresh(fresh)
        self.assertEqual(old.exported_on, first)
        self.assertEqual(old.mrna_volume, "9")
        self.assertEqual(fresh.exported_on, today_local())
        weekly_routes.export_rows(weekly_routes.ListRequest(ids=[old.id, fresh.id]), self.db, editor)
        self.db.refresh(old)
        self.db.refresh(fresh)
        self.assertEqual(old.exported_on, first)
        self.assertEqual(fresh.exported_on, today_local())

    @mock_download_drm
    def test_export_appends_mrna_columns(self):
        confirmed = self._week(status="已确认", mrna_amount="200", mrna_conc="12.5", owner_name="李婉绮")
        pending = self._week(source_key="pending", project_code="P2", status="待确认", owner_name="李婉绮")
        with patch("modules.molecular_cell.lnp.weekly_service._handover_book", side_effect=RuntimeError("写坏了")):
            with self.assertRaises(RuntimeError):
                weekly_service.export_week(self.db, {"ids": [confirmed.id, pending.id]})
        self.db.refresh(confirmed)
        self.db.refresh(pending)
        self.assertIsNone(confirmed.exported_on)
        self.assertIsNone(pending.exported_on)
        with self.assertRaisesRegex(ValueError, "没有可导出的已确认行"):
            weekly_service.export_week(self.db, {"ids": [pending.id]})
        response = weekly_service.export_week(self.db, {"ids": [confirmed.id, pending.id]})
        stamp = f"{today_local().strftime('%Y%m%d')}LNP-mRNA交接单"
        filename = unquote(response.headers["content-disposition"].split("''", 1)[1])
        self.assertEqual(filename, f"{stamp}.xlsx")
        self.assertNotIn("/", filename)
        book = load_workbook(io.BytesIO(unpack_download(response.body)))
        self.assertEqual(book.active.title, stamp)
        self.assertEqual(book.active["A1"].value, stamp)
        header = [cell.value for cell in next(book.active.iter_rows(min_row=2, max_row=2))]
        self.assertEqual(header[-5:], ["mRNA浓度", "mRNA量", "mRNA体积", "mRNA类型", "交接日期"])
        self.assertNotIn("浓度", header)
        self.assertIn("质控浓度", header)
        values = next(book.active.iter_rows(min_row=3, max_row=3, values_only=True))
        handover_at = header.index("交接日期")
        dose_at = header.index("要打的日期")
        self.assertEqual(values[header.index("mRNA浓度")], "12.5")
        self.assertEqual(values[header.index("mRNA量")], "200")
        self.assertEqual(values[handover_at], today_local().isoformat())
        self.assertNotEqual(values[handover_at], values[dose_at])
        self.assertEqual(book.active.max_row, 3)
        self.db.refresh(confirmed)
        self.db.refresh(pending)
        self.assertEqual(confirmed.exported_on, today_local())
        self.assertEqual(pending.status, "待确认")
        self.assertIsNone(pending.exported_on)

    def _return_order(self, **kwargs):
        payload = {
            "lnp_order_id": "LNP-RET-1",
            "source_key": "return-order-1",
            "order_kind": "常规",
            "status": "未开始",
            "project_code": "P1",
            "target_name": "VISTA",
            "species": "人",
            "antigen_name": "hMLCmRNA-LNP(OTHER)",
            "single_amount": "100",
            "lipid": "SM102",
            "mrna_total": "1",
            "immune_times": 9,
        }
        payload.update(kwargs)
        row = MolecularLnpOrder(**payload)
        self.db.add(row)
        self.db.commit()
        self.db.refresh(row)
        return row

    def _approve_pending(self):
        pending = self.db.scalars(
            select(MolecularMrnaCheckout).where(MolecularMrnaCheckout.status == "待审核")
        ).all()
        for checkout in pending:
            library_service.review_checkout(self.db, {"id": checkout.id, "decision": "已通过"}, reviewer="杨静")

    def test_return_uses_the_order_single_mrna_and_the_batch_checked_out_first(self):
        row = self._week(status="已确认", mrna_amount="10", single_amount="1", lipid="ALC")
        later = self._stock(
            batch_no="2", tube_mass="20", inbound_total="20", outbound_total="0",
            locations=["1-1-1-A1"], library_no="M2",
            project_code=" P1 ", target_name=" VISTA ", species=" 人 ", segment=" S1 ",
        )
        first = self._stock(
            batch_no="10", tube_mass="6", inbound_total="12", outbound_total="0",
            locations=["1-1-1-B1", "1-1-1-B2"], library_no="M10",
            project_code=" P1 ", target_name=" VISTA ", species=" 人 ", segment=" S1 ",
        )
        empty = self._stock(
            batch_no="", tube_mass="20", inbound_total="20", outbound_total="0",
            locations=["1-1-1-C1"], library_no="M0",
        )
        checked = weekly_service.checkout_week(self.db, "2026-12-07", applicant="杨静")
        self.assertEqual(checked["created"], 1)
        self._approve_pending()
        listed = weekly_service.list_returns(self.db, "2026-12-07")
        self.assertEqual(listed["notes"], [])
        self.assertEqual(len(listed["items"]), 1)
        item = listed["items"][0]
        self.assertEqual(item["return_amount"], "2")
        self.assertEqual(item["batch_no"], "10")
        self.assertEqual(item["library_no"], "M10")
        self.assertEqual(item["location_text"], "1-1-1-B1、1-1-1-B2")
        self.assertNotIn("locations", item)
        self.assertFalse(item["returned"])
        self.db.refresh(row)
        self.db.refresh(first)
        self.assertIsNone(row.return_at)
        self.assertEqual(first.outbound_total, "12")
        done = weekly_service.confirm_return(self.db, row.id, actor="杨静")
        self.assertTrue(done["ok"])
        self.assertFalse(done.get("already"))
        self.db.refresh(first)
        self.db.refresh(later)
        self.db.refresh(empty)
        self.db.refresh(row)
        self.assertEqual(first.outbound_total, "10")
        self.assertEqual(first.locations, ["1-1-1-B1", "1-1-1-B2"])
        self.assertEqual(later.outbound_total, "0")
        self.assertEqual(later.locations, ["1-1-1-A1"])
        self.assertEqual(empty.outbound_total, "0")
        self.assertEqual(empty.locations, ["1-1-1-C1"])
        self.assertEqual(row.return_amount, "2")
        self.assertEqual(row.return_by, "杨静")
        self.assertIsNotNone(row.return_at)
        self.assertEqual(row.status, "已确认")
        again = weekly_service.confirm_return(self.db, row.id, actor="别人")
        self.assertTrue(again["already"])
        self.db.refresh(first)
        self.db.refresh(row)
        self.assertEqual(first.outbound_total, "10")
        self.assertEqual(row.return_by, "杨静")

    def test_return_keeps_the_row_when_stock_misses_or_outbound_cannot_cover(self):
        missing = self._week(source_key="miss", project_code="P-MISS", status="已确认", mrna_amount="10")
        short = self._week(source_key="short", project_code="P-SHORT", status="已确认", mrna_amount="10")
        text_row = self._week(source_key="text", project_code="P-TEXT", status="已确认", mrna_amount="10")
        stock = self._stock(
            project_code="P-SHORT", batch_no="1", tube_mass="6", inbound_total="12", outbound_total="0",
            locations=["2-2-2-A1"], library_no="MS",
        )
        text_stock = self._stock(
            project_code="P-TEXT", batch_no="1", tube_mass="6", inbound_total="12", outbound_total="0",
            locations=["3-3-3-A1"], library_no="MT",
        )
        weekly_service.checkout_week(self.db, "2026-12-07", applicant="杨静")
        self._approve_pending()
        stock.outbound_total = "1"
        text_stock.outbound_total = "不是数"
        self.db.commit()
        listed = weekly_service.list_returns(self.db, "2026-12-07")
        by_code = {item["project_code"]: item for item in listed["items"]}
        self.assertNotIn("P-MISS", by_code)
        denied = weekly_service.confirm_return(self.db, missing.id, actor="杨静")
        self.assertFalse(denied["ok"])
        self.assertIn("退回量不大于 0", denied["note"]["reason"])
        self.db.refresh(missing)
        self.assertIsNone(missing.return_at)
        blocked = weekly_service.confirm_return(self.db, short.id, actor="杨静")
        self.assertFalse(blocked["ok"])
        self.assertIn("出库总量不够减", blocked["note"]["reason"])
        self.db.refresh(stock)
        self.db.refresh(short)
        self.assertEqual(stock.outbound_total, "1")
        self.assertEqual(stock.locations, ["2-2-2-A1"])
        self.assertIsNone(short.return_at)
        bad = weekly_service.confirm_return(self.db, text_row.id, actor="杨静")
        self.assertFalse(bad["ok"])
        self.assertIn("不是数字", bad["note"]["reason"])
        self.db.refresh(text_stock)
        self.db.refresh(text_row)
        self.assertEqual(text_stock.outbound_total, "不是数")
        self.assertEqual(text_stock.locations, ["3-3-3-A1"])
        self.assertIsNone(text_row.return_at)

    def test_return_batch_only_subtracts_rows_that_can_move(self):
        ok = self._week(source_key="ok", project_code="P-OK", status="已确认", mrna_amount="10")
        self._week(source_key="miss", project_code="P-MISS", status="已确认", mrna_amount="10")
        short = self._week(source_key="short", project_code="P-SHORT", status="已确认", mrna_amount="10")
        done = self._week(
            source_key="done", project_code="P-DONE", status="已确认", mrna_amount="10",
            return_amount="5", return_by="杨静", return_at=datetime(2026, 12, 14, 10, 0, 0),
        )
        zero = self._week(source_key="zero", project_code="P-ZERO", status="已确认", mrna_amount="12")
        pending = self._week(source_key="pend", project_code="P-PEND", status="待确认", mrna_amount="10")
        blank = self._week(
            source_key="blank", project_code="P-BLANK", status="已确认", mrna_amount=None, lipid=None,
        )
        other = self._week(
            source_key="other", project_code="P-OTHER", status="已确认", mrna_amount="10",
            week_start=date(2026, 12, 14),
        )
        ok_stock = self._stock(
            project_code="P-OK", batch_no="1", tube_mass="6", inbound_total="12", outbound_total="0",
            locations=["4-1-1-A1"],
        )
        short_stock = self._stock(
            project_code="P-SHORT", batch_no="1", tube_mass="6", inbound_total="12", outbound_total="0",
            locations=["4-1-1-B1"],
        )
        done_stock = self._stock(
            project_code="P-DONE", batch_no="1", outbound_total="20", inbound_total="100",
            locations=["4-1-1-C1"],
        )
        zero_stock = self._stock(
            project_code="P-ZERO", batch_no="1", tube_mass="6", inbound_total="12", outbound_total="0",
            locations=["4-1-1-D1"],
        )
        pend_stock = self._stock(
            project_code="P-PEND", batch_no="1", outbound_total="40", inbound_total="100",
            locations=["4-1-1-E1"],
        )
        other_stock = self._stock(
            project_code="P-OTHER", batch_no="1", outbound_total="50", inbound_total="100",
            locations=["4-1-1-F1"],
        )
        weekly_service.checkout_week(
            self.db, "2026-12-07", applicant="杨静", ids=[ok.id, short.id, zero.id],
        )
        self._approve_pending()
        short_stock.outbound_total = "1"
        self.db.commit()
        preview = weekly_service.list_returns(self.db, "2026-12-07")
        codes = {item["project_code"] for item in preview["items"]}
        self.assertEqual(codes, {"P-OK", "P-SHORT", "P-DONE"})
        self.assertTrue(any(
            note["project_code"] == "P-BLANK" and "需求量算不出" in note["reason"] for note in preview["notes"]
        ))
        self.db.refresh(ok_stock)
        self.assertEqual(ok_stock.outbound_total, "12")
        self.assertEqual(ok_stock.locations, ["4-1-1-A1"])
        result = weekly_service.confirm_return_batch(self.db, "2026-12-07", actor="杨静")
        self.assertEqual(result["confirmed"], 1)
        reasons = {note["project_code"]: note["reason"] for note in result["notes"]}
        self.assertIn("出库总量不够减", reasons["P-SHORT"])
        self.assertNotIn("P-BLANK", reasons)
        self.assertNotIn("P-ZERO", reasons)
        self.assertNotIn("P-DONE", reasons)
        self.db.refresh(ok)
        self.db.refresh(ok_stock)
        self.db.refresh(short)
        self.db.refresh(short_stock)
        self.db.refresh(done)
        self.db.refresh(done_stock)
        self.db.refresh(zero_stock)
        self.db.refresh(pend_stock)
        self.db.refresh(other_stock)
        self.db.refresh(pending)
        self.db.refresh(blank)
        self.db.refresh(other)
        self.assertEqual(ok.return_by, "杨静")
        self.assertEqual(ok.return_amount, "2")
        self.assertIsNotNone(ok.return_at)
        self.assertEqual(ok_stock.outbound_total, "10")
        self.assertEqual(ok_stock.locations, ["4-1-1-A1"])
        self.assertIsNone(short.return_at)
        self.assertEqual(short_stock.outbound_total, "1")
        self.assertEqual(short_stock.locations, ["4-1-1-B1"])
        self.assertEqual(done.return_by, "杨静")
        self.assertEqual(done.return_amount, "5")
        self.assertEqual(done_stock.outbound_total, "20")
        self.assertEqual(done_stock.locations, ["4-1-1-C1"])
        self.assertEqual(zero_stock.outbound_total, "12")
        self.assertEqual(zero_stock.locations, ["4-1-1-D1"])
        self.assertEqual(pend_stock.outbound_total, "40")
        self.assertEqual(pending.status, "待确认")
        self.assertIsNone(pending.return_at)
        self.assertIsNone(blank.return_at)
        self.assertIsNone(other.return_at)
        self.assertEqual(other_stock.outbound_total, "50")
        self.assertEqual(other_stock.locations, ["4-1-1-F1"])

    def test_return_tells_which_row_cannot_be_calculated(self):
        self._week(source_key="empty-usage", project_code="P-EMPTY", status="已确认", mrna_amount=None, lipid=None)
        self._week(source_key="bad-usage", project_code="P-BAD", status="已确认", mrna_amount="abc")
        self._week(source_key="no-order", project_code="P-NONE", status="已确认", mrna_amount="10")
        hidden = self._week(source_key="pending-hidden", project_code="P-HIDE", status="待确认", mrna_amount=None)
        listed = weekly_service.list_returns(self.db, "2026-12-07")
        self.assertEqual(listed["items"], [])
        reasons = {note["project_code"]: note["reason"] for note in listed["notes"]}
        self.assertIn("需求量算不出", reasons["P-EMPTY"])
        self.assertIn("需求量不是数字", reasons["P-BAD"])
        self.assertNotIn("P-NONE", reasons)
        self.assertNotIn("P-HIDE", reasons)
        self.db.refresh(hidden)
        self.assertIsNone(hidden.return_at)

    def test_return_subtracts_the_locked_outbound_not_the_stale_copy(self):
        row = self._week(source_key="stale", status="已确认", mrna_amount="10", single_amount="1", lipid="ALC")
        stock = self._stock(
            batch_no="1", tube_mass="6", outbound_total="0", inbound_total="12",
            locations=["8-1-1-A1"],
        )
        weekly_service.checkout_week(self.db, "2026-12-07", applicant="杨静")
        self._approve_pending()
        self.db.refresh(stock)
        self.assertEqual(stock.outbound_total, "12")
        self.db.execute(
            update(MolecularMrnaStock)
            .where(MolecularMrnaStock.id == stock.id)
            .values(outbound_total="22")
            .execution_options(synchronize_session=False)
        )
        self.db.flush()
        self.assertEqual(stock.outbound_total, "12")
        done = weekly_service.confirm_return(self.db, row.id, actor="杨静")
        self.assertTrue(done["ok"], done)
        self.db.refresh(stock)
        self.assertEqual(stock.outbound_total, "20")
        self.assertEqual(stock.locations, ["8-1-1-A1"])

    def test_stock_status_isolates_segments_and_blank_batch_gel_attaches_to_whole_batch(self):
        self.db.add(SerumImmProject(experiment_id="E-SEG-A", project_code="P-SEG", target_name="VISTA"))
        self.db.add(SerumImmAntigen(
            experiment_id="E-SEG-A", antigen_id="A1", antigen_name="ECD-LNP", antigen_type="LNP", species="人",
        ))
        self.db.add(SerumImmStep(
            experiment_id="E-SEG-A", group_id="G1", antigen_id="A1", stage_name="一免",
            segment_choice="（1-100）",
        ))
        self.db.add(SerumImmProject(experiment_id="E-SEG-B", project_code="P-SEG", target_name="VISTA"))
        self.db.add(SerumImmAntigen(
            experiment_id="E-SEG-B", antigen_id="A2", antigen_name="FL-LNP", antigen_type="LNP", species="人",
        ))
        self.db.add(SerumImmStep(
            experiment_id="E-SEG-B", group_id="G1", antigen_id="A2", stage_name="一免",
            segment_choice="（200-300）",
        ))
        self.db.commit()

        order_a = MolecularLnpOrder(
            lnp_order_id="LNP-SEG-A", order_kind="常规", status="未开始",
            project_code="P-SEG", experiment_id="E-SEG-A",
            source_key="regular-exp:E-SEG-A|ECD-LNP",
            target_name="VISTA", species="人", lipid="ALC",
            single_amount="10", immune_times=1, mrna_total="156",
        )
        order_b = MolecularLnpOrder(
            lnp_order_id="LNP-SEG-B", order_kind="常规", status="未开始",
            project_code="P-SEG", experiment_id="E-SEG-B",
            source_key="regular-exp:E-SEG-B|FL-LNP",
            target_name="VISTA", species="人", lipid="ALC",
            single_amount="10", immune_times=1, mrna_total="156",
        )
        self.db.add_all([order_a, order_b])
        self.db.commit()
        for oid in (order_a.id, order_b.id):
            order_service.stamp(self.db, {"id": oid, "action": "linear_start"})
            order_service.stamp(self.db, {"id": oid, "action": "linear_finish"})

        library_service.save(self.db, {
            "project_code": "P-SEG", "target_name": "VISTA", "species": "人",
            "segment": "（1-100）", "batch_no": "SEG-1", "inbound_total": "500",
        })
        self.assertEqual(self.db.get(MolecularLnpOrder, order_a.id).status, "mRNA制备完成")
        self.assertEqual(self.db.get(MolecularLnpOrder, order_b.id).status, "线性完成")

        self.assertEqual(order_service.reverse_single_mrna("0", "ALC"), amount.parse_quantity("136"))
        self.assertIsNone(order_service.reverse_single_mrna("-10", "ALC"))
        self.assertIsNone(amount.tube_volume_from_mrna(amount.parse_quantity("0"), "100"))
        self.assertIsNone(amount.tube_count_from_mrna(amount.parse_quantity("-5"), "100"))

        first_blank = library_service.save(self.db, {
            "project_code": "P-NB", "target_name": "CD47", "species": "人",
            "library_no": "M888", "inbound_total": "100",
        })
        second_blank = library_service.save(self.db, {
            "project_code": "P-NB", "target_name": "CD47", "species": "人",
            "library_no": "M888", "inbound_total": "120",
        })
        with tempfile.TemporaryDirectory() as folder:
            gel = SimpleNamespace(filename="M888.png", file=io.BytesIO(b"png"), content_type="image/png")
            with patch("modules.molecular_cell.lnp.library_service._uploads_root", return_value=Path(folder)):
                res = library_service.upload_qc(self.db, gel, "", image_kind="mRNA胶图")
        self.assertCountEqual([item["stock_id"] for item in res["items"]], [first_blank["id"], second_blank["id"]])


class LnpPermissionTests(DbTestCase):
    tables = SCHEME_TABLES

    def _make_client(
        self,
        permissions: set[str],
        display_name: str = "测试员",
        *,
        job_no: str | None = None,
        is_superuser: bool = False,
    ):
        guard = str(getattr(sys.modules.get("sitecustomize"), "__file__", "") or "")
        if "pyguard" in guard.replace("\\", "/"):
            self.skipTest("当前沙箱不能加载 TestClient")
        from fastapi.testclient import TestClient

        def _override_db():
            yield self.db

        def _override_user():
            return SimpleNamespace(
                id=2, username="tester", display_name=display_name, is_superuser=is_superuser, job_no=job_no,
            )

        def _override_ctx():
            return _user(permissions, job_no=job_no, is_superuser=is_superuser)

        app = create_app()
        app.dependency_overrides[get_db] = _override_db
        app.dependency_overrides[get_current_user] = _override_user
        app.dependency_overrides[get_user_context] = _override_ctx
        return TestClient(app)

    @mock_download_drm
    def test_qc_tiff_previews_first_page_without_changing_encrypted_download(self):
        client = self._make_client({"molecular.page.mrna_library"})
        self.addCleanup(client.close)
        url = "/api/molecular-cell/mrna-library/qc/1"
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "original.tif"
            Image.new("RGB", (3, 2), "red").save(path, save_all=True, append_images=[Image.new("RGB", (2, 2))])
            original = path.read_bytes()
            for name in ("image.tif", "image.TIFF"):
                with self.subTest(name=name), patch.object(library_service, "qc_download", return_value=(path, name)):
                    preview = client.get(url, headers={"X-Vita-Preview": "1"})
                    self.assertEqual(preview.status_code, 200)
                    self.assertEqual(preview.headers["content-type"], "image/png")
                    self.assertEqual(preview.headers["content-disposition"], "inline")
                    with Image.open(io.BytesIO(preview.content)) as image:
                        self.assertEqual(image.size, (3, 2))
                        self.assertEqual(image.getpixel((0, 0)), (255, 0, 0))
                    self.assertEqual(unpack_download(client.get(url).content), original)
                    self.assertEqual(path.read_bytes(), original)

    def test_normal_writes_need_their_page_and_edit_or_manage(self):
        routes = {
            "lnp_order": (order_service, (
                ("save", "save", {"json": {}}),
                ("stamp", "stamp", {"json": {"id": 1, "action": "build_start"}}),
                ("pull", "pull_from_scheme", {}),
            )),
            "mrna_library": (library_service, (
                ("import", "import_stocks", {"files": {"file": ("stocks.xlsx", b"test")}}),
                ("save", "save", {"json": {}}),
                ("save-batch", "save_batch", {"json": {"items": [{}]}}),
                ("checkout/import", "import_checkouts", {"files": {"file": ("checkout.xlsx", b"test")}}),
                ("checkout/submit", "submit_checkout", {"json": {"stock_id": 1, "quantity": "1"}}),
                ("qc/upload", "upload_qc", {"files": {"file": ("qc.png", b"test")}}),
                ("qc/assign", "assign_qc", {"json": {"id": 1, "stock_id": 1}}),
            )),
            "lnp_weekly": (weekly_service, (
                ("generate", "generate_week", {"json": {"week_start": "2026-12-07"}}),
                ("qc/import", "import_qc", {"files": {"file": ("qc.xlsx", b"test")}}),
                ("yield/calculate", "calculate_week", {"json": {}}),
                ("yield/checkout", "checkout_week", {"json": {}}),
                ("checkout", "checkout_week", {"json": {"ids": [1]}}),
                ("return/confirm", "confirm_return", {"json": {"id": 1}}),
                ("return/confirm-batch", "confirm_return_batch", {"json": {}}),
            )),
        }
        pages = {f"molecular.page.{module}" for module in routes}
        edits = {f"molecular.{module}.edit" for module in routes}
        manager = {"molecular.lnp.manage"}
        header_ops = {
            "qc/import", "yield/calculate", "yield/checkout", "checkout", "return/confirm", "return/confirm-batch",
        }
        # 记日期和从免疫方案带出只给管理人、总管理。编辑权和超管都不行。
        manager_only = {("lnp_order", "stamp"), ("lnp_order", "pull")}
        actors = [
            ("page-only", self._make_client(pages), set()),
            ("edit-only", self._make_client(edits), set()),
            ("manage-only", self._make_client(manager), set()),
            ("page-and-manage", self._make_client(pages | manager), set(routes)),
            ("total-admin", self._make_client(pages, job_no="BJ1404"), set(routes)),
            ("superuser", self._make_client(set(), is_superuser=True), set(routes)),
            ("weekly-delete-only", self._make_client(pages | {"molecular.lnp_weekly.manage"}), set()),
            ("order-manage", self._make_client(pages | {"molecular.lnp_order.manage"}), set()),
            ("mrna-manage", self._make_client(pages | {"molecular.mrna_library.manage"}), set()),
        ]
        actors.extend(
            (f"edit-{module}", self._make_client(pages | {f"molecular.{module}.edit"}), {module})
            for module in routes
        )
        for module, (service, cases) in routes.items():
            for suffix, handler, kwargs in cases:
                path = f"/api/molecular-cell/{module.replace('_', '-')}/{suffix}"
                for name, client, writable in actors:
                    with self.subTest(path=path, actor=name), patch.object(service, handler, return_value={}) as write:
                        resp = client.post(path, **kwargs)
                        allowed = module in writable or (
                            name == "weekly-delete-only"
                            and module == "lnp_weekly"
                            and suffix in header_ops
                        )
                        if (module, suffix) in manager_only:
                            allowed = name in {"page-and-manage", "total-admin", "order-manage"}
                        if allowed:
                            self.assertEqual(resp.status_code, 200, resp.text)
                            write.assert_called_once()
                        else:
                            self.assertEqual(resp.status_code, 403, resp.text)
                            write.assert_not_called()

    @mock_download_drm
    def test_page_can_read_but_edit_review_and_confirm_are_separate(self):
        denied = self._make_client(set())
        self.assertEqual(denied.post("/api/molecular-cell/lnp-order/list", json={}).status_code, 403)
        self.assertEqual(denied.post("/api/molecular-cell/mrna-library/list", json={}).status_code, 403)
        self.assertEqual(denied.post("/api/molecular-cell/mrna-library/checkout/list", json={}).status_code, 403)
        self.assertEqual(denied.post("/api/molecular-cell/mrna-library/export", json={}).status_code, 403)
        self.assertEqual(denied.post("/api/molecular-cell/mrna-library/stock/export", json={}).status_code, 403)
        self.assertEqual(denied.post("/api/molecular-cell/lnp-weekly/list", json={}).status_code, 403)

        pages = {
            "molecular.page.lnp_order",
            "molecular.page.mrna_library",
            "molecular.page.lnp_weekly",
        }
        page = self._make_client(pages)
        editor = self._make_client(pages | {"molecular.mrna_library.edit", "molecular.lnp_weekly.edit"})
        self.assertEqual(page.post("/api/molecular-cell/lnp-order/list", json={}).status_code, 200)
        self.assertEqual(page.post("/api/molecular-cell/mrna-library/list", json={}).status_code, 200)
        saved = editor.post("/api/molecular-cell/mrna-library/save", json={
            "target_name": "VISTA", "locations": ["1-1-1-A1"],
        })
        self.assertEqual(saved.status_code, 200, saved.text)
        stock_id = saved.json()["data"]["id"]
        checkout = editor.post("/api/molecular-cell/mrna-library/checkout/submit", json={
            "stock_id": stock_id, "quantity": "1",
        })
        self.assertEqual(checkout.status_code, 200, checkout.text)
        for client in (page, editor):
            blocked = client.post("/api/molecular-cell/mrna-library/checkout/review", json={
                "id": checkout.json()["data"]["id"], "decision": "已通过",
            })
            self.assertEqual(blocked.status_code, 403)
        exported = page.post("/api/molecular-cell/mrna-library/export", json={"ids": [checkout.json()["data"]["id"]]})
        self.assertEqual(exported.status_code, 403, exported.text)
        exported_stock = page.post("/api/molecular-cell/mrna-library/stock/export", json={"ids": [stock_id]})
        self.assertEqual(exported_stock.status_code, 200, exported_stock.text)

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
        self.assertEqual(
            denied.post("/api/molecular-cell/lnp-weekly/return/list", json={"week_start": "2026-12-07"}).status_code,
            403,
        )
        opened = page.post("/api/molecular-cell/lnp-weekly/return/list", json={"week_start": "2026-12-07"})
        self.assertEqual(opened.status_code, 200, opened.text)
        sent = editor.post("/api/molecular-cell/lnp-weekly/return/confirm", json={"id": weekly.id})
        self.assertEqual(sent.status_code, 200, sent.text)
        self.assertFalse(sent.json()["data"]["ok"])
        self.db.refresh(weekly)
        self.assertIsNone(weekly.return_at)
        for client in (page, editor):
            cannot = client.post("/api/molecular-cell/lnp-weekly/confirm", json={"id": weekly.id})
            self.assertEqual(cannot.status_code, 403)
            denied_remark = client.post("/api/molecular-cell/lnp-weekly/remark", json={
                "id": weekly.id, "remark": "第一行\n第二行", "status": "已确认", "concentration": "9",
            })
            self.assertEqual(denied_remark.status_code, 403, denied_remark.text)
            self.assertIn("没有权限修改备注", denied_remark.json()["message"])
        self.db.rollback()
        self.db.refresh(weekly)
        self.assertIsNone(weekly.remark)
        missing_remark = page.post("/api/molecular-cell/lnp-weekly/remark", json={"id": weekly.id})
        self.assertEqual(missing_remark.status_code, 422)
        self.db.refresh(weekly)
        self.assertIsNone(weekly.remark)
        manager = self._make_client({"molecular.page.lnp_weekly", "molecular.lnp.manage"})
        remarked = manager.post("/api/molecular-cell/lnp-weekly/remark", json={
            "id": weekly.id, "remark": "第一行\n第二行", "status": "已确认", "concentration": "9",
        })
        self.assertEqual(remarked.status_code, 200, remarked.text)
        self.assertEqual(remarked.json()["data"]["remark"], "第一行\n第二行")
        self.assertEqual(remarked.json()["data"]["status"], "待确认")
        self.assertIsNone(remarked.json()["data"]["concentration"])
        cleared_remark = manager.post("/api/molecular-cell/lnp-weekly/remark", json={"id": weekly.id, "remark": None})
        self.assertEqual(cleared_remark.status_code, 200, cleared_remark.text)
        self.assertIsNone(cleared_remark.json()["data"]["remark"])
        confirm_only = self._make_client({"molecular.lnp_weekly.confirm"})
        blocked_remark = confirm_only.post("/api/molecular-cell/lnp-weekly/remark", json={
            "id": weekly.id, "remark": "不行",
        })
        self.assertEqual(blocked_remark.status_code, 403)

        for reader, sees_location in (
            (self._make_client({"molecular.mrna.checkout.view"}), False),
            (self._make_client({"molecular.mrna.checkout.review"}, is_superuser=True), True),
        ):
            prefix = "/api/molecular-cell/mrna-library"
            request_id = checkout.json()["data"]["id"]
            rows = reader.post(f"{prefix}/checkout/list", json={"include_location": True}).json()["data"]["items"]
            self.assertEqual("location_text" in rows[0], sees_location)
            export = reader.post(f"{prefix}/export", json={"ids": [request_id]})
            self.assertEqual(export.status_code, 200)
            headers = [cell.value for cell in load_workbook(io.BytesIO(unpack_download(export.content))).active[1]]
            self.assertEqual("库位置" in headers, sees_location)
            self.assertEqual(reader.post(f"{prefix}/checkout/review", json={
                "id": request_id, "decision": "已通过",
            }).status_code, 403)

        reviewer = self._make_client({"molecular.mrna.checkout.review"})
        listed = reviewer.post("/api/molecular-cell/mrna-library/checkout/list", json={})
        self.assertEqual(listed.status_code, 200, listed.text)
        self.assertGreaterEqual(listed.json()["data"]["total"], 1)
        exported_by_reviewer = reviewer.post(
            "/api/molecular-cell/mrna-library/export",
            json={"ids": [checkout.json()["data"]["id"]]},
        )
        self.assertEqual(exported_by_reviewer.status_code, 200, exported_by_reviewer.text)
        self.assertEqual(reviewer.post("/api/molecular-cell/mrna-library/list", json={}).status_code, 403)
        self.assertEqual(
            reviewer.post("/api/molecular-cell/mrna-library/stock/export", json={"ids": [stock_id]}).status_code,
            403,
        )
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
        blocked_blank = confirmer.post("/api/molecular-cell/lnp-weekly/confirm", json={"id": weekly.id})
        self.assertEqual(blocked_blank.status_code, 403, blocked_blank.text)
        self.assertIn("只能确认自己负责的", blocked_blank.json()["message"])
        weekly.owner_name = "测试员"
        other = MolecularLnpWeekly(
            source_key="2026-12-07|P9|2026-12-08|别人",
            week_start=date(2026, 12, 7),
            project_code="P9",
            dose_date=date(2026, 12, 8),
            owner_name="李婉绮",
            status="待确认",
        )
        self.db.add(other)
        self.db.commit()
        self.db.refresh(weekly)
        visible = page.post("/api/molecular-cell/lnp-weekly/list", json={"week_start": "2026-12-07", "limit": 50})
        self.assertEqual(visible.status_code, 200, visible.text)
        self.assertEqual(visible.json()["data"]["total"], 0)
        self.assertNotIn("progress", visible.json()["data"])
        denied_batch = page.post("/api/molecular-cell/lnp-weekly/confirm-batch", json={"week_start": "2026-12-07"})
        self.assertEqual(denied_batch.status_code, 403)
        blocked_other = confirmer.post("/api/molecular-cell/lnp-weekly/confirm", json={"id": other.id})
        self.assertEqual(blocked_other.status_code, 403, blocked_other.text)
        self.db.refresh(other)
        self.assertEqual(other.status, "待确认")
        preview_path = "/api/molecular-cell/lnp-weekly/confirm-preview"
        batch_path = "/api/molecular-cell/lnp-weekly/confirm-batch"
        week = {"week_start": "2026-12-07"}
        self.assertEqual(page.post(preview_path, json=week).status_code, 403)
        self.assertEqual(editor.post(preview_path, json=week).status_code, 403)
        self.assertEqual(confirmer.post(batch_path, json=week).status_code, 422)
        self.assertEqual(confirmer.post(batch_path, json={**week, "ids": [weekly.id]}).status_code, 422)
        preview = confirmer.post(preview_path, json={**week, "owner_name": other.owner_name}).json()["data"]
        self.assertEqual([r["id"] for r in preview["items"]], [weekly.id])
        scope = {**week, "preview_token": preview["preview_token"], "ids": [weekly.id]}
        self.assertEqual(confirmer.post(batch_path, json={**scope, "ids": [weekly.id, other.id]}).status_code, 409)
        self.db.refresh(weekly)
        self.assertEqual(weekly.status, "待确认")
        batched = confirmer.post(batch_path, json=scope)
        self.assertEqual(batched.status_code, 200, batched.text)
        self.assertEqual(batched.json()["data"]["confirmed"], 1)
        self.db.refresh(weekly)
        self.db.refresh(other)
        self.assertEqual(weekly.status, "已确认")
        self.assertEqual(weekly.confirmed_by, "测试员")
        self.assertIsNone(weekly.concentration)
        self.assertEqual(other.status, "待确认")
        self.assertEqual(other.owner_name, "李婉绮")
        yang = self._make_client({"molecular.page.lnp_weekly"}, display_name="杨静")
        hidden = yang.post("/api/molecular-cell/lnp-weekly/list", json={"week_start": "2026-12-07", "limit": 50})
        self.assertEqual(hidden.status_code, 200, hidden.text)
        hidden_body = hidden.json()["data"]
        self.assertEqual([item["project_code"] for item in hidden_body["items"]], ["P1"])
        self.assertEqual(hidden_body["items"][0]["status"], "已确认")
        self.assertTrue(hidden_body["progress"]["all_confirmed"])
        self.assertEqual(hidden_body["progress"]["pending_owners"], [])
        li = self._make_client({"molecular.page.lnp_weekly"}, display_name="李婉绮")
        full = li.post("/api/molecular-cell/lnp-weekly/list", json={"week_start": "2026-12-07", "limit": 50})
        self.assertEqual(full.status_code, 200, full.text)
        self.assertEqual(full.json()["data"]["total"], 1)
        self.assertEqual(full.json()["data"]["items"][0]["project_code"], "P1")
        self.assertEqual(full.json()["data"]["items"][0]["status"], "已确认")
        self.assertNotIn("progress", full.json()["data"])

    def test_reject_is_three_people_and_keeps_the_row(self):
        pages = {"molecular.page.lnp_weekly"}
        kept = MolecularLnpWeekly(
            source_key="2026-12-07|P-KEEP|done",
            week_start=date(2026, 12, 7),
            project_code="P-KEEP",
            status="已确认",
            confirmed_by="别人",
            confirmed_at=datetime(2026, 12, 13, 8, 0, 0),
            concentration="邻",
        )
        targets = []
        for code in ("P-Y", "P-L", "P-W"):
            row = MolecularLnpWeekly(
                source_key=f"2026-12-07|{code}|done",
                week_start=date(2026, 12, 7),
                project_code=code,
                status="已确认",
                confirmed_by="实验员",
                confirmed_at=datetime(2026, 12, 13, 9, 0, 0),
                concentration="10",
                qc_concentration="8",
                single_amount="12",
            )
            targets.append(row)
        pending = MolecularLnpWeekly(
            source_key="2026-12-07|P-OPEN|open",
            week_start=date(2026, 12, 7),
            project_code="P-OPEN",
            status="待确认",
            concentration="待",
        )
        self.db.add_all([kept, pending, *targets])
        self.db.commit()
        for row in (kept, pending, *targets):
            self.db.refresh(row)

        page = self._make_client(pages)
        denied = page.post("/api/molecular-cell/lnp-weekly/reject", json={"id": targets[0].id})
        self.assertEqual(denied.status_code, 403, denied.text)
        self.assertIn("没有权限驳回", denied.json()["message"])
        manager = self._make_client(pages | {"molecular.lnp.manage"}, job_no="BJ0289")
        denied_manager = manager.post("/api/molecular-cell/lnp-weekly/reject", json={"id": targets[0].id})
        self.assertEqual(denied_manager.status_code, 403, denied_manager.text)
        weekly_manager = self._make_client(pages | {"molecular.lnp_weekly.manage"}, job_no="BJ9999")
        denied_weekly = weekly_manager.post("/api/molecular-cell/lnp-weekly/reject", json={"id": targets[0].id})
        self.assertEqual(denied_weekly.status_code, 403, denied_weekly.text)
        superuser = self._make_client(pages, is_superuser=True, job_no="BJ0001")
        denied_super = superuser.post("/api/molecular-cell/lnp-weekly/reject", json={"id": targets[0].id})
        self.assertEqual(denied_super.status_code, 403, denied_super.text)
        no_page = self._make_client(set(), job_no="BJ1308")
        self.assertEqual(no_page.post("/api/molecular-cell/lnp-weekly/reject", json={"id": targets[2].id}).status_code, 403)
        self.db.expire_all()
        self.assertEqual(self.db.get(MolecularLnpWeekly, targets[0].id).status, "已确认")
        self.assertEqual(self.db.get(MolecularLnpWeekly, targets[0].id).concentration, "10")

        for job_no, row in (("BJ1404", targets[0]), ("BJ2300", targets[1]), ("BJ1308", targets[2])):
            client = self._make_client(pages, job_no=job_no)
            rejected = client.post("/api/molecular-cell/lnp-weekly/reject", json={"id": row.id})
            self.assertEqual(rejected.status_code, 200, rejected.text)
            body = rejected.json()["data"]
            self.assertEqual(body["id"], row.id)
            self.assertEqual(body["status"], "待确认")
            self.assertIsNone(body["confirmed_by"])
            self.assertIsNone(body["confirmed_at"])
            self.assertEqual(body["concentration"], "10")
            self.assertEqual(body["qc_concentration"], "8")
            self.assertEqual(body["single_amount"], "12")
        li = self._make_client(pages, job_no="BJ1308")
        still_there = li.post("/api/molecular-cell/lnp-weekly/delete", json={"id": targets[2].id})
        self.assertEqual(still_there.status_code, 403, still_there.text)
        early = li.post("/api/molecular-cell/lnp-weekly/reject", json={"id": pending.id})
        self.assertEqual(early.status_code, 422, early.text)
        self.db.expire_all()
        self.assertEqual(self.db.get(MolecularLnpWeekly, targets[2].id).status, "待确认")
        self.assertEqual(self.db.get(MolecularLnpWeekly, pending.id).status, "待确认")
        self.assertEqual(self.db.get(MolecularLnpWeekly, pending.id).concentration, "待")
        self.assertEqual(self.db.get(MolecularLnpWeekly, kept.id).status, "已确认")
        self.assertEqual(self.db.get(MolecularLnpWeekly, kept.id).confirmed_by, "别人")
        self.assertEqual(self.db.get(MolecularLnpWeekly, kept.id).concentration, "邻")
        self.assertEqual(
            list(self.db.scalars(select(MolecularLnpWeekly.id).where(MolecularLnpWeekly.project_code == "P-W"))),
            [targets[2].id],
        )

    def test_manager_deletes_one_order_or_weekly_row_and_leaves_the_rest(self):
        pages = {
            "molecular.page.lnp_order",
            "molecular.page.mrna_library",
            "molecular.page.lnp_weekly",
        }
        project = SerumImmProject(experiment_id="E-DEL", project_code="P-DEL", target_name="VISTA", owner="李婉绮")
        order = MolecularLnpOrder(lnp_order_id="LNP-261211-DEL001", order_kind="常规", status="未开始", project_code="P-DEL")
        kept_order = MolecularLnpOrder(lnp_order_id="LNP-261211-KEEP01", order_kind="常规", status="未开始", project_code="P-DEL")
        pending = MolecularLnpWeekly(
            source_key="2026-12-07|P-DEL|2026-12-08|待确认",
            week_start=date(2026, 12, 7),
            project_code="P-DEL",
            dose_date=date(2026, 12, 8),
            status="待确认",
        )
        confirmed = MolecularLnpWeekly(
            source_key="2026-12-07|P-DEL|2026-12-09|已确认",
            week_start=date(2026, 12, 7),
            project_code="P-DEL",
            dose_date=date(2026, 12, 9),
            status="已确认",
        )
        stock = MolecularMrnaStock(project_code="P-DEL", target_name="VISTA", library_no="MDEL", batch_no="B-DEL")
        self.db.add_all([project, order, kept_order, pending, confirmed, stock])
        self.db.commit()
        for row in (project, order, kept_order, pending, confirmed, stock):
            self.db.refresh(row)

        page = self._make_client(pages)
        for path, row_id in (
            ("/api/molecular-cell/lnp-order/delete", order.id),
            ("/api/molecular-cell/lnp-weekly/delete", pending.id),
            ("/api/molecular-cell/mrna-library/delete", stock.id),
        ):
            denied = page.post(path, json={"id": row_id})
            self.assertEqual(denied.status_code, 403, denied.text)
            self.assertIn("管理人", denied.json()["message"])
        self.db.expire_all()
        self.assertIsNotNone(self.db.get(MolecularLnpOrder, order.id))
        self.assertIsNotNone(self.db.get(MolecularLnpWeekly, pending.id))
        self.assertIsNotNone(self.db.get(MolecularMrnaStock, stock.id))

        superuser = self._make_client(pages, is_superuser=True)
        blocked = superuser.post("/api/molecular-cell/lnp-order/delete", json={"id": order.id})
        self.assertEqual(blocked.status_code, 403, blocked.text)
        self.assertIsNotNone(self.db.get(MolecularLnpOrder, order.id))

        manager = self._make_client(pages | {"molecular.lnp.manage"})
        removed = manager.post("/api/molecular-cell/lnp-order/delete", json={"id": order.id})
        self.assertEqual(removed.status_code, 200, removed.text)
        self.assertEqual(removed.json()["data"]["id"], order.id)
        self.db.expire_all()
        self.assertIsNone(self.db.get(MolecularLnpOrder, order.id))
        self.assertIsNotNone(self.db.get(MolecularLnpOrder, kept_order.id))
        self.assertIsNotNone(self.db.get(MolecularLnpWeekly, pending.id))
        self.assertIsNotNone(self.db.get(MolecularLnpWeekly, confirmed.id))
        self.assertIsNotNone(self.db.get(MolecularMrnaStock, stock.id))
        self.assertEqual(self.db.get(SerumImmProject, project.id).project_code, "P-DEL")

        dropped_pending = manager.post("/api/molecular-cell/lnp-weekly/delete", json={"id": pending.id})
        self.assertEqual(dropped_pending.status_code, 200, dropped_pending.text)
        self.db.expire_all()
        self.assertIsNone(self.db.get(MolecularLnpWeekly, pending.id))
        self.assertIsNotNone(self.db.get(MolecularLnpOrder, kept_order.id))
        self.assertEqual(self.db.get(MolecularLnpWeekly, confirmed.id).status, "已确认")

        yang = self._make_client(pages, job_no="BJ1404")
        dropped_confirmed = yang.post("/api/molecular-cell/lnp-weekly/delete", json={"id": confirmed.id})
        self.assertEqual(dropped_confirmed.status_code, 200, dropped_confirmed.text)
        self.db.expire_all()
        self.assertIsNone(self.db.get(MolecularLnpWeekly, confirmed.id))
        self.assertIsNotNone(self.db.get(MolecularLnpOrder, kept_order.id))
        self.assertIsNotNone(self.db.get(MolecularMrnaStock, stock.id))

    def test_weekly_manage_code_only_opens_weekly_delete(self):
        registered = PERMISSIONS["molecular.lnp_weekly.manage"]
        self.assertEqual(registered.name, "每周需求推送管理人")
        self.assertEqual(registered.parent_code, "molecular.page.lnp_weekly")
        delete_route = next(route for route in weekly_routes.router.routes if route.path == "/delete")
        holders = [
            dep.dependency for dep in delete_route.dependencies
            if isinstance(dep.dependency, PermissionRequirement) and dep.dependency.holder_only
        ]
        self.assertEqual(len(holders), 1)
        self.assertEqual(holders[0].codes, ("molecular.lnp.manage", "molecular.lnp_weekly.manage"))
        self.assertTrue(holders[0].include_total_admin)

        holder = holders[0]
        holder(_user({"molecular.lnp_weekly.manage"}))
        holder(_user({"molecular.lnp.manage"}))
        holder(_user(set(), job_no="BJ1404"))
        for blocked in (
            _user({"molecular.page.lnp_weekly"}),
            _user({"molecular.lnp_weekly.manage"}, is_superuser=True),
            _user({"molecular.lnp.manage"}, is_superuser=True),
        ):
            with self.assertRaises(HTTPException) as caught:
                holder(blocked)
            self.assertEqual(caught.exception.status_code, 403)

        weekly_only = _user({"molecular.lnp_weekly.manage"})
        self.assertFalse(can_manage(weekly_only, "lnp_weekly"))
        self.assertFalse(can_manage(weekly_only, "lnp_order"))
        self.assertFalse(can_manage(weekly_only, "mrna_library"))
        shared = _user({"molecular.lnp.manage"})
        self.assertTrue(can_manage(shared, "lnp_weekly"))
        self.assertTrue(can_manage(shared, "lnp_order"))
        self.assertTrue(can_manage(shared, "mrna_library"))

    def test_weekly_manage_code_deletes_only_the_weekly_row(self):
        pages = {
            "molecular.page.lnp_order",
            "molecular.page.mrna_library",
            "molecular.page.lnp_weekly",
        }
        order = MolecularLnpOrder(lnp_order_id="LNP-261213-WK001", order_kind="常规", status="未开始", project_code="P-WK")
        pending = MolecularLnpWeekly(
            source_key="2026-12-14|P-WK|2026-12-15|待确认",
            week_start=date(2026, 12, 14),
            project_code="P-WK",
            dose_date=date(2026, 12, 15),
            status="待确认",
            remark="原备注",
        )
        kept = MolecularLnpWeekly(
            source_key="2026-12-14|P-WK|2026-12-16|已确认",
            week_start=date(2026, 12, 14),
            project_code="P-WK",
            dose_date=date(2026, 12, 16),
            status="已确认",
        )
        stock = MolecularMrnaStock(project_code="P-WK", target_name="VISTA", library_no="MWK", batch_no="B-WK")
        self.db.add_all([order, pending, kept, stock])
        self.db.commit()
        for row in (order, pending, kept, stock):
            self.db.refresh(row)

        weekly_only = self._make_client(pages | {"molecular.lnp_weekly.manage"})
        for path, row_id in (
            ("/api/molecular-cell/lnp-order/delete", order.id),
            ("/api/molecular-cell/mrna-library/delete", stock.id),
        ):
            denied = weekly_only.post(path, json={"id": row_id})
            self.assertEqual(denied.status_code, 403, denied.text)
            self.assertIn("管理人", denied.json()["message"])
        remarked = weekly_only.post("/api/molecular-cell/lnp-weekly/remark", json={
            "id": pending.id, "remark": "改备注",
        })
        self.assertEqual(remarked.status_code, 403, remarked.text)
        self.db.expire_all()
        self.assertEqual(self.db.get(MolecularLnpWeekly, pending.id).remark, "原备注")
        self.assertIsNotNone(self.db.get(MolecularLnpOrder, order.id))
        self.assertIsNotNone(self.db.get(MolecularMrnaStock, stock.id))

        dropped = weekly_only.post("/api/molecular-cell/lnp-weekly/delete", json={"id": pending.id})
        self.assertEqual(dropped.status_code, 200, dropped.text)
        self.assertEqual(dropped.json()["data"]["id"], pending.id)
        self.db.expire_all()
        self.assertIsNone(self.db.get(MolecularLnpWeekly, pending.id))
        self.assertEqual(self.db.get(MolecularLnpWeekly, kept.id).status, "已确认")
        self.assertIsNotNone(self.db.get(MolecularLnpOrder, order.id))
        self.assertIsNotNone(self.db.get(MolecularMrnaStock, stock.id))

        superuser = self._make_client(pages | {"molecular.lnp_weekly.manage"}, is_superuser=True)
        blocked = superuser.post("/api/molecular-cell/lnp-weekly/delete", json={"id": kept.id})
        self.assertEqual(blocked.status_code, 403, blocked.text)
        self.assertIsNotNone(self.db.get(MolecularLnpWeekly, kept.id))

    def test_stock_delete_rejects_checkout_and_removes_own_qc(self):
        pages = {"molecular.page.mrna_library"}
        first = library_service.save(self.db, {
            "target_name": "VISTA", "batch_no": "B1", "tube_count": "1", "library_no": "M101",
        })
        second = library_service.save(self.db, {
            "target_name": "PD1", "batch_no": "B2", "tube_count": "1", "library_no": "M102",
        })
        blocked = library_service.save(self.db, {
            "target_name": "CD19", "batch_no": "B3", "tube_count": "1", "library_no": "M103",
        })
        self.db.add(MolecularMrnaCheckout(
            request_no="MCK-261211-KEEP01",
            stock_id=blocked["id"],
            quantity="1",
            status="待审核",
        ))
        self.db.commit()
        page = self._make_client(pages)
        denied = page.post("/api/molecular-cell/mrna-library/delete", json={"id": first["id"]})
        self.assertEqual(denied.status_code, 403, denied.text)
        self.assertIsNotNone(self.db.get(MolecularMrnaStock, first["id"]))

        manager = self._make_client(pages | {"molecular.lnp.manage"})
        refused = manager.post("/api/molecular-cell/mrna-library/delete", json={"id": blocked["id"]})
        self.assertEqual(refused.status_code, 409, refused.text)
        self.assertIn("出库记录", refused.json()["message"])
        self.db.expire_all()
        self.assertIsNotNone(self.db.get(MolecularMrnaStock, blocked["id"]))
        self.assertIsNotNone(self.db.scalar(
            select(MolecularMrnaCheckout.id).where(MolecularMrnaCheckout.stock_id == blocked["id"])
        ))

        with tempfile.TemporaryDirectory() as folder:
            gel = SimpleNamespace(filename="M101-M102.png", file=io.BytesIO(b"png"), content_type="image/png")
            flow = SimpleNamespace(filename="vista-flow.png", file=io.BytesIO(b"png"), content_type="image/png")
            with patch("modules.molecular_cell.lnp.library_service._uploads_root", return_value=Path(folder)):
                shared = library_service.upload_qc(self.db, gel, "", image_kind="线性胶图")
                own = library_service.upload_qc(self.db, flow, "VISTA B1", image_kind="mRNA转染流式结果")
                shared_path = shared["items"][0]["storage_path"]
                own_path = next(item["storage_path"] for item in own["items"] if item["stock_id"] == first["id"])
                self.assertTrue((Path(folder) / shared_path.lstrip("/")).is_file())
                self.assertTrue((Path(folder) / own_path.lstrip("/")).is_file())
                removed = manager.post("/api/molecular-cell/mrna-library/delete", json={"id": first["id"]})
                self.assertEqual(removed.status_code, 200, removed.text)
                self.assertFalse((Path(folder) / own_path.lstrip("/")).is_file())
                self.assertTrue((Path(folder) / shared_path.lstrip("/")).is_file())
        self.db.expire_all()
        self.assertIsNone(self.db.get(MolecularMrnaStock, first["id"]))
        self.assertEqual(
            list(self.db.scalars(select(MolecularMrnaQcImage).where(MolecularMrnaQcImage.stock_id == first["id"]))),
            [],
        )
        kept_images = list(self.db.scalars(
            select(MolecularMrnaQcImage).where(MolecularMrnaQcImage.stock_id == second["id"])
        ))
        self.assertEqual(len(kept_images), 1)
        self.assertEqual(kept_images[0].storage_path, shared_path)
        self.assertIsNotNone(self.db.get(MolecularMrnaStock, second["id"]))
        self.assertIsNotNone(self.db.get(MolecularMrnaStock, blocked["id"]))

    def test_order_pull_and_stamps_follow_the_split_manager(self):
        pages = {
            "molecular.page.lnp_order",
            "molecular.page.mrna_library",
            "molecular.page.lnp_weekly",
        }
        actions = ("build_start", "build_finish", "linear_start", "linear_finish")
        fields = ("build_started_on", "build_finished_on", "linear_started_on", "linear_finished_on")
        denied_order = MolecularLnpOrder(
            lnp_order_id="LNP-261217-DENY", order_kind="常规", status="未开始",
            project_code="P-DENY", remark="原备注",
        )
        allowed_orders = [
            MolecularLnpOrder(
                lnp_order_id=f"LNP-261217-OK{index}", order_kind="常规", status="未开始", project_code="P-OK",
            )
            for index in range(3)
        ]
        weekly = MolecularLnpWeekly(
            source_key="2026-12-14|P-MRNA|2026-12-15|待确认",
            week_start=date(2026, 12, 14),
            project_code="P-MRNA",
            dose_date=date(2026, 12, 15),
            status="待确认",
        )
        stock = MolecularMrnaStock(project_code="P-MRNA", target_name="VISTA", library_no="MSPLIT", batch_no="B-SPLIT")
        kept_stock = MolecularMrnaStock(project_code="P-KEEP", target_name="PD1", library_no="MKEEP", batch_no="B-KEEP")
        self.db.add_all([denied_order, *allowed_orders, weekly, stock, kept_stock])
        self.db.commit()
        for row in (denied_order, *allowed_orders, weekly, stock, kept_stock):
            self.db.refresh(row)

        editor = self._make_client(pages | {"molecular.lnp_order.edit"})
        order_only = self._make_client(pages | {"molecular.lnp_order.manage"})
        shared = self._make_client(pages | {"molecular.lnp.manage"})
        yang = self._make_client(pages, job_no="BJ1404")
        superuser = self._make_client(
            pages | {"molecular.lnp_order.manage", "molecular.mrna_library.manage"},
            is_superuser=True,
        )
        no_page = self._make_client({"molecular.lnp_order.manage"})
        for client in (editor, superuser, no_page):
            pulled = client.post("/api/molecular-cell/lnp-order/pull")
            self.assertEqual(pulled.status_code, 403, pulled.text)
            for action in actions:
                stamped = client.post(
                    "/api/molecular-cell/lnp-order/stamp",
                    json={"id": denied_order.id, "action": action},
                )
                self.assertEqual(stamped.status_code, 403, stamped.text)
        self.db.expire_all()
        denied_row = self.db.get(MolecularLnpOrder, denied_order.id)
        self.assertIsNone(denied_row.build_started_on)
        self.assertIsNone(denied_row.linear_finished_on)
        self.assertEqual(denied_row.remark, "原备注")

        remarked = editor.post("/api/molecular-cell/lnp-order/save", json={
            "id": denied_order.id, "remark": "编辑改备注", "project_code": "被改",
        })
        self.assertEqual(remarked.status_code, 403, remarked.text)
        self.assertIn("没有权限修改备注", remarked.json()["message"])
        self.db.expire_all()
        self.assertEqual(self.db.get(MolecularLnpOrder, denied_order.id).remark, "原备注")
        self.assertEqual(self.db.get(MolecularLnpOrder, denied_order.id).project_code, "P-DENY")
        blocked_save = order_only.post("/api/molecular-cell/lnp-order/save", json={
            "id": denied_order.id, "project_code": "新下单码", "remark": "新码备注",
        })
        self.assertEqual(blocked_save.status_code, 403, blocked_save.text)
        self.db.expire_all()
        self.assertEqual(self.db.get(MolecularLnpOrder, denied_order.id).project_code, "P-DENY")
        self.assertEqual(self.db.get(MolecularLnpOrder, denied_order.id).remark, "原备注")

        for client, row in ((order_only, allowed_orders[0]), (shared, allowed_orders[1]), (yang, allowed_orders[2])):
            pulled = client.post("/api/molecular-cell/lnp-order/pull")
            self.assertEqual(pulled.status_code, 200, pulled.text)
            for action, field in zip(actions, fields):
                stamped = client.post("/api/molecular-cell/lnp-order/stamp", json={"id": row.id, "action": action})
                self.assertEqual(stamped.status_code, 200, stamped.text)
                self.assertTrue(stamped.json()["data"][field])
            self.db.expire_all()
            saved = self.db.get(MolecularLnpOrder, row.id)
            self.assertIsNotNone(saved.build_started_on)
            self.assertIsNotNone(saved.build_finished_on)
            self.assertIsNotNone(saved.linear_started_on)
            self.assertIsNotNone(saved.linear_finished_on)

        kept_remark = shared.post("/api/molecular-cell/lnp-order/save", json={
            "id": denied_order.id, "remark": "管理人可改",
        })
        self.assertEqual(kept_remark.status_code, 200, kept_remark.text)
        self.assertEqual(kept_remark.json()["data"]["remark"], "管理人可改")

        mrna_only = self._make_client(pages | {"molecular.mrna_library.manage"})
        for path, row_id in (
            ("/api/molecular-cell/lnp-order/delete", denied_order.id),
            ("/api/molecular-cell/lnp-weekly/delete", weekly.id),
            ("/api/molecular-cell/lnp-order/pull", None),
        ):
            if path.endswith("/pull"):
                denied = mrna_only.post(path)
            else:
                denied = mrna_only.post(path, json={"id": row_id})
            self.assertEqual(denied.status_code, 403, denied.text)
        for action in actions:
            denied = mrna_only.post(
                "/api/molecular-cell/lnp-order/stamp",
                json={"id": denied_order.id, "action": action},
            )
            self.assertEqual(denied.status_code, 403, denied.text)
        removed = mrna_only.post("/api/molecular-cell/mrna-library/delete", json={"id": stock.id})
        self.assertEqual(removed.status_code, 200, removed.text)
        self.db.expire_all()
        self.assertIsNone(self.db.get(MolecularMrnaStock, stock.id))
        self.assertIsNotNone(self.db.get(MolecularLnpOrder, denied_order.id))
        self.assertIsNotNone(self.db.get(MolecularLnpWeekly, weekly.id))
        self.assertIsNotNone(self.db.get(MolecularMrnaStock, kept_stock.id))
        blocked_super = superuser.post("/api/molecular-cell/mrna-library/delete", json={"id": kept_stock.id})
        self.assertEqual(blocked_super.status_code, 403, blocked_super.text)
        self.assertIsNotNone(self.db.get(MolecularMrnaStock, kept_stock.id))

        unread_service.remember_new(self.db, "lnp_order", denied_order.id)
        unread_service.remember_new(self.db, "mrna_library", kept_stock.id)
        self.db.commit()
        self.assertEqual(unread_service.counts(self.db, _user(pages | {"molecular.lnp_order.manage"})), {})
        self.assertEqual(unread_service.counts(self.db, _user(pages | {"molecular.mrna_library.manage"})), {})
        shared_counts = unread_service.counts(self.db, _user(pages | {"molecular.lnp.manage"}))
        self.assertEqual(shared_counts.get("lnp_order"), 1)
        self.assertNotIn("mrna_library", shared_counts)
