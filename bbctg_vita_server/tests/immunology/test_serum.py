"""免疫血清项目统计、并发保存、改号级联与成员匹配规则。"""

import unittest
from datetime import timedelta
from types import SimpleNamespace

from fastapi import HTTPException
from fastapi.testclient import TestClient
from sqlalchemy import func, select

from core.errors import ConflictError
from db.session import get_db
from main import create_app
from models.immunology import (
    SerumImmMouse,
    SerumImmProject,
    SerumImmStep,
    SerumImmStepChoice,
    SerumImmWorkbench,
    SerumTiterOrder,
)
from models.system import SysUser
from models.target import Target
from modules.auth.dependencies import get_current_user
from modules.auth.permissions import UserContext, get_user_context
from modules.immunology.project_access import is_project_member, owner_aliases
from modules.immunology.serum import service as serum
from modules.immunology.serum.service import EXPERIMENT_RELATED_MODELS
from modules.immunology.titer import routes as titer_routes
from support import DbTestCase
from utils.clock import now_local


class InsertWithRetryTests(DbTestCase):
    tables = (SerumImmProject, SerumImmWorkbench, Target)

    def test_retry_skips_forward_without_rereading(self):
        for eid in ("P101", "P103"):
            self.db.add(SerumImmProject(project_code="P1", experiment_id=eid))
        self.db.commit()
        self.assertEqual(
            [serum.generate_next_id(self.db, "P1", skip=n) for n in range(3)],
            ["P102", "P104", "P105"],
        )


class SerumStatsTests(DbTestCase):
    tables = (SerumImmProject, SerumImmMouse, SerumImmWorkbench, SerumTiterOrder, Target)

    def setUp(self):
        super().setUp()
        rows = [
            ("E1", "甲", "PM1", "待二免"),
            ("E2", "甲", "PM1", "结题"),
            ("E3", "乙", "PM1", "加免中"),
            ("E4", "乙", "PM2", "已采血"),
            ("E5", "乙", "PM2", "deleted"),
        ]
        for eid, owner, pm, status in rows:
            self.db.add(
                SerumImmProject(
                    project_code=eid,
                    experiment_id=eid,
                    owner=owner,
                    pm=pm,
                    project_status=status,
                )
            )
        self.db.commit()

    def test_stats_follow_filters_but_not_own_dimensions(self):
        stats = serum.get_stats(
            self.db,
            {"pm": "PM1", "owner": "甲", "project_status": "completed"},
        )
        self.assertEqual(stats["total"], 3)
        self.assertEqual(stats["status_counts"]["ongoing"], 2)
        self.assertEqual(stats["status_counts"]["completed"], 1)
        self.assertEqual(
            {item["name"]: item["value"] for item in stats["owner_counts"]},
            {"甲": 2, "乙": 1},
        )

    def test_header_filters_apply_to_list_but_not_own_stat_dimensions(self):
        owners = serum.get_column_values(self.db, {"field": "owner"})["items"]
        self.assertEqual(owners, [{"value": "乙", "count": 2}, {"value": "甲", "count": 2}])
        only_pm1 = {
            "field_filters": [
                {"field": "pm", "values": ["PM1"]},
                {"field": "owner", "values": ["甲"]},
            ]
        }
        listed = serum.get_list(
            self.db,
            {**only_pm1, "sort_field": "project_status", "sort_dir": "desc"},
        )
        self.assertEqual([item["experiment_id"] for item in listed["items"]], ["E2", "E1"])
        self.assertEqual(serum.get_stats(self.db, only_pm1)["total"], 3)

    def test_ongoing_filter_matches_stats_rule(self):
        listed = serum.get_list(self.db, {"project_status": "ongoing"})
        self.assertEqual(
            sorted(item["experiment_id"] for item in listed["items"]),
            ["E1", "E3", "E4"],
        )
        for status in ("待采血", "已检测", "加免中"):
            self.assertTrue(serum.is_ongoing_status(status))
        for status in ("结题", "无效价处死", ""):
            self.assertFalse(serum.is_ongoing_status(status))

    def test_update_status_rejects_blank_and_deleted(self):
        project_id = self.db.scalar(
            select(SerumImmProject.id).where(SerumImmProject.experiment_id == "E1")
        )
        for bad in ("", "  ", "deleted", "x" * 65):
            with self.subTest(status=bad):
                with self.assertRaises(ValueError):
                    serum.update_status(self.db, project_id, bad)


class SerumSaveConflictTests(DbTestCase):
    tables = (
        SerumImmProject,
        SerumImmWorkbench,
        SerumImmStepChoice,
        *EXPERIMENT_RELATED_MODELS,
    )

    def _add_project(self) -> SerumImmProject:
        project = SerumImmProject(
            project_code="P1",
            experiment_id="P101",
            project_status="待二免",
            remark="初版",
        )
        self.db.add(project)
        self.db.commit()
        return project

    def test_detail_includes_workbench_immuno_method(self):
        project = self._add_project()
        self.db.add(SerumImmWorkbench(experiment_id="P101", immuno_method="蛋白, LNP, 蛋白"))
        self.db.commit()
        detail = serum.get_detail(self.db, project_id=project.id)
        self.assertEqual(detail["immuno_method"], ["蛋白", "LNP"])

    def test_stale_project_revision_raises_conflict(self):
        project = self._add_project()
        detail = serum.get_detail(self.db, project_id=project.id)
        project.remark = "并发修改"
        self.db.commit()

        with self.assertRaises(ConflictError):
            serum.save_serum(self.db, detail)

    def test_experiment_id_rename_cascades_to_children(self):
        project = self._add_project()
        mouse = SerumImmMouse(experiment_id="P101", group_id="G1")
        order = SerumTiterOrder(
            experiment_id="P101",
            titer_order_id="T1",
            priority="正常",
        )
        self.db.add_all([mouse, order])
        self.db.commit()
        detail = serum.get_detail(self.db, project_id=project.id)
        detail["experiment_id"] = "P199"

        saved = serum.save_serum(self.db, detail)

        self.assertEqual(saved["experiment_id"], "P199")
        self.assertEqual(self.db.get(SerumImmMouse, mouse.id).experiment_id, "P199")
        self.assertEqual(self.db.get(SerumTiterOrder, order.id).experiment_id, "P199")

    def test_save_measure_blocking_defaults_no_and_keeps_yes(self):
        project = self._add_project()
        detail = serum.get_detail(self.db, project_id=project.id)
        self.assertEqual(detail["measure_blocking"], "否")
        detail["measure_blocking"] = "是"
        serum.save_serum(self.db, detail)
        again = serum.get_detail(self.db, project_id=project.id)
        self.assertEqual(again["measure_blocking"], "是")
        again.pop("measure_blocking")
        serum.save_serum(self.db, again)
        kept = serum.get_detail(self.db, project_id=project.id)
        self.assertEqual(kept["measure_blocking"], "是")
        kept["measure_blocking"] = "其它"
        with self.assertRaises(ValueError):
            serum.save_serum(self.db, kept)

    def test_save_keeps_lnp_prep_volume_text(self):
        project = self._add_project()
        detail = serum.get_detail(self.db, project_id=project.id)
        detail["mouse_groups"] = [{"group_id": "G1", "mouse_count": "2"}]
        detail["antigens"] = [{"antigen_id": "1", "antigen_name": "h-LNP", "antigen_type": "LNP"}]
        detail["steps"] = [
            {
                "group_id": "G1",
                "stage_name": "一免",
                "antigen_id": "1",
                "antigen_dose": "10ug",
                "injection_volume": "100ul",
                "adjuvant_name": "ADDAVAX",
                "lnp_prep_volume": " 50 ul ",
            },
            {
                "group_id": "G1",
                "stage_name": "采血",
                "antigen_id": "1",
                "antigen_dose": "-",
                "injection_volume": "-",
                "adjuvant_name": "-",
            },
        ]
        serum.save_serum(self.db, detail)
        again = serum.get_detail(self.db, project_id=project.id)
        by_stage = {item["stage_name"]: item for item in again["steps"]}
        self.assertEqual(by_stage["一免"]["lnp_prep_volume"], "50 ul")
        self.assertEqual(by_stage["一免"]["injection_volume"], "100ul")
        self.assertEqual(by_stage["一免"]["adjuvant_name"], "ADDAVAX")
        self.assertIsNone(by_stage["采血"]["lnp_prep_volume"])
        by_stage["一免"].pop("lnp_prep_volume")
        serum.save_serum(self.db, again)
        kept = serum.get_detail(self.db, project_id=project.id)
        kept_step = next(item for item in kept["steps"] if item["stage_name"] == "一免")
        self.assertEqual(kept_step["lnp_prep_volume"], "50 ul")
        self.assertIsNone(self.db.scalar(select(SerumImmStep).where(SerumImmStep.stage_name == "采血")).lnp_prep_volume)

    def test_save_keeps_hand_filled_lipid_and_adds_choice(self):
        project = self._add_project()
        detail = serum.get_detail(self.db, project_id=project.id)
        detail["mouse_groups"] = [{"group_id": "G1", "mouse_count": "2"}]
        detail["antigens"] = [{"antigen_id": "1", "antigen_name": "h-LNP(SM102)", "antigen_type": "LNP"}]
        detail["steps"] = [
            {
                "group_id": "G1",
                "stage_name": "一免",
                "antigen_id": "1",
                "lipid_name": " 新脂质 ",
                "other_component": " 新组分 ",
            },
            {"group_id": "G1", "stage_name": "采血", "antigen_id": "1"},
        ]
        serum.save_serum(self.db, detail)
        again = serum.get_detail(self.db, project_id=project.id)
        by_stage = {item["stage_name"]: item for item in again["steps"]}
        self.assertEqual(by_stage["一免"]["lipid_name"], "新脂质")
        self.assertEqual(by_stage["一免"]["other_component"], "新组分")
        self.assertIsNone(by_stage["采血"]["lipid_name"])
        self.assertIsNone(by_stage["采血"]["other_component"])
        listed = serum.step_choice_lists(self.db)
        self.assertEqual(listed["lipid"][:2], ["SM102", "ALC"])
        self.assertIn("新脂质", listed["lipid"])
        self.assertEqual(listed["additive"][:2], ["AA氨基酸", "ATP"])
        self.assertIn("新组分", listed["additive"])
        by_stage["一免"]["lipid_name"] = ""
        by_stage["一免"]["other_component"] = ""
        serum.save_serum(self.db, again)
        kept = serum.step_choice_lists(self.db)
        self.assertIn("新脂质", kept["lipid"])
        self.assertIn("新组分", kept["additive"])
        self.assertEqual(self.db.scalar(select(func.count()).select_from(SerumImmStepChoice)), 12)

    def test_save_rna_kind_keeps_old_text_and_adds_hand_filled_choice(self):
        project = self._add_project()
        detail = serum.get_detail(self.db, project_id=project.id)
        detail["mouse_groups"] = [{"group_id": "G1", "mouse_count": "2"}]
        detail["antigens"] = [{"antigen_id": "1", "antigen_name": "h-LNP(saRNA自制)", "antigen_type": "LNP"}]
        detail["steps"] = [
            {
                "group_id": "G1",
                "stage_name": "一免",
                "antigen_id": "1",
                "rna_kind": " mRNA-加尾 ",
            },
            {"group_id": "G1", "stage_name": "采血", "antigen_id": "1", "rna_kind": ""},
        ]
        serum.save_serum(self.db, detail)
        again = serum.get_detail(self.db, project_id=project.id)
        by_stage = {item["stage_name"]: item for item in again["steps"]}
        self.assertEqual(by_stage["一免"]["rna_kind"], "mRNA-加尾")
        self.assertIsNone(by_stage["采血"]["rna_kind"])
        listed = serum.step_choice_lists(self.db)
        self.assertEqual(
            listed["rna"][:6],
            ["mRNA", "mRNA加尾", "mRNA-3340", "mRNA加尾-3340", "CircRNA", "saRNA"],
        )
        self.assertIn("mRNA-加尾", listed["rna"])
        self.assertNotIn("-", listed["rna"])
        by_stage["一免"].pop("rna_kind")
        serum.save_serum(self.db, again)
        kept = serum.get_detail(self.db, project_id=project.id)
        kept_step = next(item for item in kept["steps"] if item["stage_name"] == "一免")
        self.assertEqual(kept_step["rna_kind"], "mRNA-加尾")
        again = serum.get_detail(self.db, project_id=project.id)
        step = next(item for item in again["steps"] if item["stage_name"] == "一免")
        step["rna_kind"] = " 自制RNA "
        serum.save_serum(self.db, again)
        saved = serum.get_detail(self.db, project_id=project.id)
        self.assertEqual(
            next(item for item in saved["steps"] if item["stage_name"] == "一免")["rna_kind"],
            "自制RNA",
        )
        self.assertIn("自制RNA", serum.step_choice_lists(self.db)["rna"])
        again = serum.get_detail(self.db, project_id=project.id)
        step = next(item for item in again["steps"] if item["stage_name"] == "一免")
        step["rna_kind"] = "甲" * 70
        serum.save_serum(self.db, again)
        trimmed = serum.get_detail(self.db, project_id=project.id)
        stored = next(item for item in trimmed["steps"] if item["stage_name"] == "一免")["rna_kind"]
        self.assertEqual(stored, "甲" * 64)
        self.assertIn(stored, serum.step_choice_lists(self.db)["rna"])
        self.assertNotIn("甲" * 70, serum.step_choice_lists(self.db)["rna"])

    def test_save_antigen_lnp_fields_without_rewriting_steps(self):
        project = self._add_project()
        detail = serum.get_detail(self.db, project_id=project.id)
        detail["mouse_groups"] = [{"group_id": "G1", "mouse_count": "2"}]
        detail["antigens"] = [{
            "antigen_id": "1",
            "antigen_name": "h-LNP",
            "antigen_type": "LNP",
            "lnp_prep_volume": " 200ul ",
            "lipid_name": " 新脂质 ",
            "other_component": " 新组分 ",
        }, {
            "antigen_id": "2",
            "antigen_name": "空白",
            "lipid_name": "   ",
            "other_component": "-",
        }]
        detail["steps"] = [{
            "group_id": "G1",
            "stage_name": "一免",
            "antigen_id": "1",
            "lnp_prep_volume": "手填体积",
            "lipid_name": "-",
            "other_component": "手填组分",
        }]
        serum.save_serum(self.db, detail)
        again = serum.get_detail(self.db, project_id=project.id)
        by_antigen = {item["antigen_id"]: item for item in again["antigens"]}
        self.assertEqual(by_antigen["1"]["lnp_prep_volume"], "200ul")
        self.assertEqual(by_antigen["1"]["lipid_name"], "新脂质")
        self.assertEqual(by_antigen["1"]["other_component"], "新组分")
        self.assertEqual(by_antigen["2"]["lipid_name"], "")
        self.assertEqual(by_antigen["2"]["other_component"], "-")
        step = again["steps"][0]
        self.assertEqual(step["lnp_prep_volume"], "手填体积")
        self.assertEqual(step["lipid_name"], "-")
        self.assertEqual(step["other_component"], "手填组分")
        listed = serum.step_choice_lists(self.db)
        self.assertIn("新脂质", listed["lipid"])
        self.assertIn("新组分", listed["additive"])
        self.assertIn("手填组分", listed["additive"])
        self.assertNotIn("-", listed["lipid"])
        self.assertNotIn("-", listed["additive"])
        by_antigen["1"].pop("lnp_prep_volume")
        by_antigen["1"].pop("lipid_name")
        by_antigen["1"].pop("other_component")
        serum.save_serum(self.db, again)
        kept = serum.get_detail(self.db, project_id=project.id)
        kept_antigen = next(item for item in kept["antigens"] if item["antigen_id"] == "1")
        kept_step = kept["steps"][0]
        self.assertEqual(kept_antigen["lnp_prep_volume"], "200ul")
        self.assertEqual(kept_antigen["lipid_name"], "新脂质")
        self.assertEqual(kept_antigen["other_component"], "新组分")
        self.assertEqual(kept_step["lnp_prep_volume"], "手填体积")
        self.assertIn("新脂质", serum.step_choice_lists(self.db)["lipid"])

    def test_save_antigen_rna_kind_does_not_rewrite_filled_step(self):
        project = self._add_project()
        detail = serum.get_detail(self.db, project_id=project.id)
        detail["mouse_groups"] = [{"group_id": "G1", "mouse_count": "2"}]
        detail["antigens"] = [
            {
                "antigen_id": "1",
                "antigen_name": "h-LNP",
                "rna_kind": " mRNA加尾-3340 ",
            },
            {"antigen_id": "2", "antigen_name": "空白", "rna_kind": "   "},
            {"antigen_id": "3", "antigen_name": "横线", "rna_kind": "-"},
        ]
        detail["steps"] = [{
            "group_id": "G1",
            "stage_name": "一免",
            "antigen_id": "1",
            "rna_kind": "mRNA-加尾",
        }]
        serum.save_serum(self.db, detail)
        again = serum.get_detail(self.db, project_id=project.id)
        by_antigen = {item["antigen_id"]: item for item in again["antigens"]}
        self.assertEqual(by_antigen["1"]["rna_kind"], "mRNA加尾-3340")
        self.assertIsNone(by_antigen["2"]["rna_kind"])
        self.assertEqual(by_antigen["3"]["rna_kind"], "-")
        self.assertEqual(again["steps"][0]["rna_kind"], "mRNA-加尾")
        listed = serum.step_choice_lists(self.db)
        self.assertEqual(listed["rna"][:6], [
            "mRNA", "mRNA加尾", "mRNA-3340", "mRNA加尾-3340", "CircRNA", "saRNA",
        ])
        self.assertIn("mRNA-加尾", listed["rna"])
        self.assertNotIn("-", listed["rna"])
        by_antigen["1"].pop("rna_kind")
        serum.save_serum(self.db, again)
        kept = serum.get_detail(self.db, project_id=project.id)
        kept_antigen = next(item for item in kept["antigens"] if item["antigen_id"] == "1")
        self.assertEqual(kept_antigen["rna_kind"], "mRNA加尾-3340")
        self.assertEqual(kept["steps"][0]["rna_kind"], "mRNA-加尾")

    def test_save_segment_choice_keeps_text_and_does_not_guess(self):
        project = self._add_project()
        detail = serum.get_detail(self.db, project_id=project.id)
        detail["mouse_groups"] = [{"group_id": "G1", "mouse_count": "2"}]
        detail["antigens"] = [{
            "antigen_id": "1",
            "antigen_name": "h-LNP",
            "antigen_type": "LNP",
            "segment_choice": " （1-100） ",
        }, {
            "antigen_id": "2",
            "antigen_name": "空白",
            "segment_choice": "   ",
        }]
        detail["steps"] = [{
            "group_id": "G1",
            "stage_name": "一免",
            "antigen_id": "1",
            "segment_choice": "手填区段",
        }]
        serum.save_serum(self.db, detail)
        again = serum.get_detail(self.db, project_id=project.id)
        by_antigen = {item["antigen_id"]: item for item in again["antigens"]}
        self.assertEqual(by_antigen["1"]["segment_choice"], "（1-100）")
        self.assertIsNone(by_antigen["2"]["segment_choice"])
        self.assertEqual(again["steps"][0]["segment_choice"], "手填区段")
        by_antigen["1"].pop("segment_choice")
        serum.save_serum(self.db, again)
        kept = serum.get_detail(self.db, project_id=project.id)
        kept_antigen = next(item for item in kept["antigens"] if item["antigen_id"] == "1")
        self.assertEqual(kept_antigen["segment_choice"], "（1-100）")
        self.assertEqual(kept["steps"][0]["segment_choice"], "手填区段")
        long_row = next(item for item in kept["antigens"] if item["antigen_id"] == "1")
        long_row["segment_choice"] = "区" * 70
        serum.save_serum(self.db, kept)
        trimmed = serum.get_detail(self.db, project_id=project.id)
        stored = next(item for item in trimmed["antigens"] if item["antigen_id"] == "1")["segment_choice"]
        self.assertEqual(stored, "区" * 64)


class SegmentColumnSqlTests(unittest.TestCase):
    def test_instant_add_does_not_set_lock(self):
        from main import (
            _ANTIGEN_SEGMENT_ADD_INPLACE,
            _ANTIGEN_SEGMENT_ADD_INSTANT,
            _STEP_SEGMENT_ADD_INPLACE,
            _STEP_SEGMENT_ADD_INSTANT,
        )

        pairs = (
            (_ANTIGEN_SEGMENT_ADD_INSTANT, _ANTIGEN_SEGMENT_ADD_INPLACE),
            (_STEP_SEGMENT_ADD_INSTANT, _STEP_SEGMENT_ADD_INPLACE),
        )
        for instant, inplace in pairs:
            self.assertIn("ALGORITHM=INSTANT", instant.text)
            self.assertNotIn("LOCK", instant.text)
            self.assertIn("ALGORITHM=INPLACE", inplace.text)
            self.assertIn("LOCK=NONE", inplace.text)
            self.assertNotIn("ALGORITHM=INSTANT", inplace.text)


class ProjectAccessTests(unittest.TestCase):
    def test_member_matching_accepts_username_and_display_name_aliases(self):
        user = SysUser(username="zhangsan", display_name="张三 Li")
        self.assertEqual(owner_aliases(user), {"zhangsan", "张三 Li", "张三"})
        for field, value in (
            ("owner", "zhangsan"),
            ("owner", "张三"),
            ("reviewer", "张三 Li"),
        ):
            with self.subTest(field=field, value=value):
                project = SerumImmProject(**{field: value})
                self.assertTrue(is_project_member(user, project))


class SerumRoutePermissionTests(DbTestCase):
    tables = (
        SerumImmProject,
        SerumImmWorkbench,
        SerumImmStepChoice,
        *EXPERIMENT_RELATED_MODELS,
    )

    def _add_project_and_mouse(self, owner: str = "other_owner") -> tuple[SerumImmProject, SerumImmMouse]:
        project = SerumImmProject(
            project_code="P1",
            experiment_id="P101",
            owner=owner,
            project_status="待二免",
        )
        mouse = SerumImmMouse(experiment_id="P101", group_id="G1")
        self.db.add_all([project, mouse])
        self.db.commit()
        return project, mouse

    def _make_client(self, permissions: set[str]) -> TestClient:
        def _override_db():
            yield self.db

        def _override_user():
            return SimpleNamespace(id=1, username="tester", display_name="测试员")

        def _override_ctx():
            return UserContext(
                id=1,
                username="tester",
                display_name="测试员",
                roles=[],
                permissions=list(permissions),
                is_superuser=False,
            )

        app = create_app()
        app.dependency_overrides[get_db] = _override_db
        app.dependency_overrides[get_current_user] = _override_user
        app.dependency_overrides[get_user_context] = _override_ctx
        self.addCleanup(app.dependency_overrides.clear)
        client = TestClient(app)
        self.addCleanup(client.close)
        return client

    def test_mouse_registry_save_requires_membership_without_edit_all(self):
        _, mouse = self._add_project_and_mouse(owner="other_owner")
        payload = {"experiment_id": "P101", "id": mouse.id, "mouse_no_list": "1,2"}

        client = self._make_client({"serum.project.edit"})
        self.assertEqual(client.post("/api/serum/mouse-registry/save", json=payload).status_code, 403)

        client = self._make_client({"serum.project.edit_all"})
        resp = client.post("/api/serum/mouse-registry/save", json=payload)
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.json()["data"]["mouse_no_list"], "1,2")

    def test_mouse_registry_save_allows_project_member_with_edit(self):
        _, mouse = self._add_project_and_mouse(owner="tester")
        payload = {"experiment_id": "P101", "id": mouse.id, "mouse_no_list": "3,4"}

        client = self._make_client({"serum.project.edit"})
        resp = client.post("/api/serum/mouse-registry/save", json=payload)
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.json()["data"]["mouse_no_list"], "3,4")

    def test_titer_edit_all_allows_non_member_to_edit_titer_data(self):
        project, _ = self._add_project_and_mouse(owner="other_owner")
        user = SimpleNamespace(id=1, username="tester", display_name="测试员")
        ordinary_context = UserContext(
            id=1,
            username="tester",
            display_name="测试员",
            roles=[],
            permissions=[],
            is_superuser=False,
        )
        with self.assertRaises(HTTPException) as raised:
            titer_routes._require_project_owner_or_edit_all(
                self.db,
                user,
                ordinary_context,
                experiment_id=project.experiment_id,
            )
        self.assertEqual(raised.exception.status_code, 403)

        edit_all_context = UserContext(
            id=1,
            username="tester",
            display_name="测试员",
            roles=[],
            permissions=["serum.titer.edit_all"],
            is_superuser=False,
        )
        titer_routes._require_project_owner_or_edit_all(
            self.db,
            user,
            edit_all_context,
            experiment_id=project.experiment_id,
        )

    def test_project_save_allows_edit_all_even_when_user_is_member(self):
        project, _ = self._add_project_and_mouse(owner="tester")
        detail = serum.get_detail(self.db, project_id=project.id)
        detail["remark"] = "edit_all更新"

        client = self._make_client({"serum.project.edit_all"})
        resp = client.post("/api/serum/save", json=detail)
        self.assertEqual(resp.status_code, 200)
        self.db.expire_all()
        self.assertEqual(self.db.get(SerumImmProject, project.id).remark, "edit_all更新")


def _iso_offset(days: int) -> str:
    return (now_local().date() + timedelta(days=days)).isoformat()


class SerumSaveTiterOrderTests(DbTestCase):
    tables = (
        SerumImmProject,
        SerumImmWorkbench,
        SerumImmStepChoice,
        *EXPERIMENT_RELATED_MODELS,
    )

    def _add_project(self, code: str = "P1", experiment_id: str = "P101") -> SerumImmProject:
        project = SerumImmProject(
            project_code=code,
            experiment_id=experiment_id,
            project_status="待二免",
        )
        self.db.add(project)
        self.db.commit()
        return project

    def _detail_with_blood(self, project: SerumImmProject, blood_date: str | None, status: str | None = None) -> dict:
        detail = serum.get_detail(self.db, project_id=project.id)
        if status is not None:
            detail["project_status"] = status
        detail["mouse_groups"] = [{"group_id": "G1", "mouse_count": "2"}]
        detail["antigens"] = [{"antigen_id": "1", "antigen_name": "Ag"}]
        detail["steps"] = [
            {
                "group_id": "G1",
                "stage_name": "一免",
                "antigen_id": "1",
                "date_actual": _iso_offset(-7),
            },
            {
                "group_id": "G1",
                "stage_name": "采血",
                "antigen_id": "1",
                "date_actual": blood_date,
            },
        ]
        return detail

    def _orders(self, experiment_id: str) -> list[SerumTiterOrder]:
        return list(
            self.db.scalars(
                select(SerumTiterOrder).where(SerumTiterOrder.experiment_id == experiment_id)
            ).all()
        )

    def test_save_creates_one_order_when_next_step_is_dated_blood_collection(self):
        project = self._add_project()
        other = self._add_project(code="P2", experiment_id="P201")
        self.db.add_all([
            SerumImmStep(
                experiment_id=other.experiment_id,
                group_id="G1",
                stage_name="一免",
                date_actual=_iso_offset(-7),
            ),
            SerumImmStep(
                experiment_id=other.experiment_id,
                group_id="G1",
                stage_name="采血",
                date_actual=_iso_offset(7),
            ),
        ])
        self.db.commit()

        serum.save_serum(self.db, self._detail_with_blood(project, _iso_offset(7)))

        orders = self._orders(project.experiment_id)
        self.assertEqual(len(orders), 1)
        self.assertEqual(orders[0].blood_collection_seq, 1)
        self.assertEqual(orders[0].serum_status, "待采血")
        self.assertIsNone(orders[0].blood_collection_date)
        self.assertTrue(orders[0].titer_order_id)
        self.assertEqual(self._orders(other.experiment_id), [])

    def test_save_skips_when_blood_collection_has_no_actual_date(self):
        project = self._add_project()
        serum.save_serum(self.db, self._detail_with_blood(project, None))
        self.assertEqual(self._orders(project.experiment_id), [])

    def test_resave_and_nightly_job_do_not_duplicate(self):
        project = self._add_project()
        serum.save_serum(self.db, self._detail_with_blood(project, _iso_offset(7)))
        first = self._orders(project.experiment_id)
        self.assertEqual(len(first), 1)

        serum.save_serum(self.db, serum.get_detail(self.db, project_id=project.id))
        self.assertEqual([item.id for item in self._orders(project.experiment_id)], [first[0].id])

        serum.auto_update_status(self.db)
        self.assertEqual([item.id for item in self._orders(project.experiment_id)], [first[0].id])

    def test_terminal_status_does_not_create_order(self):
        for status in ("结题", "无效价处死"):
            with self.subTest(status=status):
                project = self._add_project(code=status, experiment_id=f"P-{status}")
                serum.save_serum(self.db, self._detail_with_blood(project, _iso_offset(7), status=status))
                self.assertEqual(self._orders(project.experiment_id), [])
