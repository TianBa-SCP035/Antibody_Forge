"""分包统计：建行、缺口、版本和 ONE 结果写回。"""

from datetime import datetime, timedelta
from types import SimpleNamespace
import tempfile
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient
from sqlalchemy import event, select

from core.config import get_settings
from core.errors import BusinessError

from db.session import get_db
from integrations import affinity_bind
from models.discovery import (
    DiscoveryNgsRun, DiscoverySynthesisOrder, DiscoveryWorkbench, TargetProjectStatistics, TargetProjectStatisticsFile,
)
from models.immunology import SerumImmProject
from models.molecular_cell import (
    MolecularDetectionOrder,
    MolecularGroupAOrder,
    MolecularLibraryOrder,
    MolecularTransfectionOrder,
)
from models.target import Target
from modules.auth.dependencies import get_current_user
from modules.auth.permissions import PERMISSIONS, UserContext, get_user_context
from modules.discovery.package_stats import one_runs, service, snapshots
from modules.discovery.permissions import ACCESS
from server import app
from support import DbTestCase, mock_download_drm, unpack_download


class PackageStatsTests(DbTestCase):
    tables = (
        Target, TargetProjectStatistics, TargetProjectStatisticsFile, SerumImmProject, DiscoveryWorkbench, DiscoveryNgsRun,
        DiscoverySynthesisOrder, MolecularDetectionOrder, MolecularGroupAOrder, MolecularLibraryOrder,
        MolecularTransfectionOrder,
    )

    def setUp(self):
        super().setUp()
        stub = patch.object(one_runs, "collect", return_value={"unconfigured": True})
        self.runs = stub.start()
        self.addCleanup(stub.stop)

    def _snapshot(self):
        result = snapshots.refresh(self.db)
        self.assertEqual(result["vita"], result["total"])
        return result

    def _row(self, **fields):
        payload = {
            "snum": "20R241",
            "name": "GUCY2C",
            "mouse_type": "RL",
            "human_binding_clone_count": 84,
            "human_monkey_binding_clone_count": 36,
            "human_existing_package_count": 8,
            "human_expected_package_count": 10,
            "human_package_gap": 2,
            "human_monkey_existing_package_count": 3,
            "human_monkey_expected_package_count": 8,
            "human_monkey_package_gap": 5,
            "project_status": "可补挑的都补完",
            "statistics_status": "SUCCESS",
            "statistics_time": datetime(2026, 12, 14, 8, 0, 0),
        }
        payload.update(fields)
        row = TargetProjectStatistics(**payload)
        self.db.add(row)
        self.db.commit()
        return row

    def test_permissions_registered(self):
        self.assertIn("discovery.page.package_stats", PERMISSIONS)
        self.assertIn("discovery.package_stats.edit", PERMISSIONS)
        self.assertIn("discovery.package_stats.feedback", PERMISSIONS)
        self.assertEqual(PERMISSIONS["discovery.package_stats.feedback"].name, "填写分包统计PM反馈")
        self.assertIn("discovery.package_stats.material", PERMISSIONS)
        self.assertEqual(PERMISSIONS["discovery.package_stats.material"].name, "上传分包统计材料信息")
        self.assertIn("job.discovery_package_statistics", {flag["code"] for flag in ACCESS.features})

    def test_pending_gap_does_not_need_linkage(self):
        self._row(statistics_status="PENDING", statistics_time=None)
        self._row(snum="21R011", name="CD28", mouse_type="RN", project_status="可补未挑")
        listed = service.list_rows(self.db, {"limit": 50})
        by_name = {item["name"]: item for item in listed["items"]}
        self.assertFalse(by_name["GUCY2C"]["counts_confirmed"])
        self.assertFalse(by_name["GUCY2C"]["needs_linkage"])
        self.assertTrue(by_name["CD28"]["needs_linkage"] is False)
        self.assertTrue(by_name["CD28"]["counts_confirmed"])

    def test_confirmed_exhausted_gap_needs_linkage(self):
        self._row()
        item = service.list_rows(self.db)["items"][0]
        self.assertTrue(item["needs_linkage"])
        self.assertEqual(item["gap_hint"], "人猴数据包缺 5 个，人数据包缺 2 个")

    def test_view_filters_rows_without_shrinking_other_tiles(self):
        self._row(snum="A1", owner="甲组", human_monkey_package_gap=0)
        self._row(snum="A2", owner="甲组", human_package_gap=0)
        self._row(snum="A3", owner="甲组", statistics_status="PENDING", statistics_time=None)
        self._row(snum="A4", owner="乙组")
        self._row(snum="B1", owner="甲组")
        params = {"keyword": "A", "owner": " 甲 ", "limit": 1}
        for view, key in (("human", "A1"), ("dual", "A2"), ("pending", "A3")):
            with self.subTest(view=view):
                data = service.list_rows(self.db, {**params, "view": view})
                self.assertEqual(data["total"], 1)
                self.assertEqual(data["items"][0]["snum"], key)
                summary = data["summary"]
                self.assertEqual((summary["rows"], summary["targets"], summary["linkage"]), (3, 3, 2))
                self.assertEqual((summary["human_gap"], summary["dual_gap"]), (2, 5))
        self.assertEqual(service.list_rows(self.db, {**params, "view": "gap"})["total"], 2)
        self.assertEqual(service.list_rows(self.db, {"owner": "%"})["total"], 0)

    def test_target_type_uses_master_structure_for_all_mice_and_keeps_missing_targets(self):
        self.db.add_all([
            Target(external_id=1, snum="20R241", name="GUCY2C", structural_properties="Secreted"),
            Target(external_id=2, snum="20R391", name="CD5", structural_properties="Single-pass transmembrane protein Type I"),
            Target(external_id=3, snum="20R392", name="其他", structure_feature="7"),
        ])
        self.db.commit()
        row = self._row()
        self._row(mouse_type="RN")
        self._row(snum="20R391", name="CD5")
        self._row(snum="20R392")
        self._row(snum="20R393")
        data = service.list_rows(self.db)
        self.assertEqual(data["total"], 5)
        self.assertEqual({(i["snum"], i["mouse_type"]): i["target_type"] for i in data["items"]}, {
            ("20R241", "RL"): "分泌型", ("20R241", "RN"): "分泌型",
            ("20R391", "RL"): "I型跨膜", ("20R392", "RL"): "多次穿膜", ("20R393", "RL"): None,
        })
        saved = service.save_business(self.db, {"id": row.id, "owner": "甲"})
        self.assertEqual(saved["target_type"], "分泌型")
        result = service.refresh_row(self.db, row.id, fetcher=lambda *_: dict.fromkeys(service.COUNT_FIELDS, 0))
        self.assertEqual(result["item"]["target_type"], "分泌型")

    def test_default_sort_is_global_stable_and_keeps_unknown_counts_last(self):
        self._row(snum="A", name="AAA", human_existing_package_count=0)
        self._row(snum="B", name="BBB", human_existing_package_count=5, statistics_status="FAILED")
        self._row(snum="C", name="CCC", human_existing_package_count=9, mouse_type="RN")
        self._row(snum="D", name="CCC", human_existing_package_count=9, mouse_type="RL")
        self._row(snum="E", name="AAA", human_existing_package_count=99, statistics_status="PENDING", statistics_time=None)

        def order(**params):
            return [r["snum"] for r in service.list_rows(self.db, params)["items"]]

        self.assertEqual(order(), ["D", "C", "B", "A", "E"])
        self.assertEqual(order(page=2, limit=2), ["B", "A"])
        self.assertEqual(order(sort_dir="asc"), ["A", "B", "D", "C", "E"])
        self.assertEqual(order(sort_field="invalid", sort_dir="asc"), order())
        self.assertEqual(order(sort_dir="invalid"), order())

    def test_other_sort_fields_respect_filters_and_leave_summary_unchanged(self):
        self._row(snum="A", name="Z", owner="甲", human_monkey_package_gap=1, human_expected_package_count=2)
        self._row(snum="B", name="Y", owner="", human_monkey_package_gap=8, human_expected_package_count=7)
        self._row(snum="C", name="X", owner=None, human_monkey_package_gap=9, mouse_type="RN")
        baseline = service.list_rows(self.db, {"mouse_type": "RL"})
        for field, direction, first in (
            ("human_monkey_package_gap", "desc", "B"), ("human_monkey_package_gap", "asc", "A"),
            ("human_expected_package_count", "desc", "B"), ("name", "asc", "B"), ("snum", "asc", "A"),
            ("owner", "asc", "A"), ("owner", "desc", "A"),
        ):
            with self.subTest(field=field, direction=direction):
                page = service.list_rows(self.db, {
                    "mouse_type": "RL", "sort_field": field, "sort_dir": direction, "limit": 1,
                })
                self.assertEqual(page["items"][0]["snum"], first)
                self.assertEqual(page["summary"], baseline["summary"])
                self.assertEqual(page["total"], 2)

    def test_immune_info_counts_each_experiment_once_per_target_and_mouse(self):
        self._row(mouse_type="RN", statistics_status="PENDING", statistics_time=None)
        self._row(mouse_type="RM")
        self._row(mouse_type="RL")
        self._row(snum="21R011", name="CD28", mouse_type="RN")
        self.db.add_all([
            SerumImmProject(
                experiment_id="E1", target_codes=["20R241", "21R011", "20R241"],
                mouse_strain_category="RN、RN-KO、RN-VM、RL-KO", project_status="待采血",
            ),
            SerumImmProject(
                experiment_id="E2", target_codes=["20r241"], mouse_strain_category="RNVM",
                mouse_strain="RM", project_status="待采血",
            ),
            SerumImmProject(
                experiment_id="E3", target_codes=["20R241"], mouse_strain_category="RN-VR", project_status="结题",
            ),
            SerumImmProject(
                experiment_id="E4", target_codes=["20R241"], mouse_strain_category="RN", project_status="deleted",
            ),
            SerumImmProject(
                experiment_id="E5", target_codes=["20R2410"], target_name="GUCY2C",
                mouse_strain_category="RM", project_status="结题",
            ),
            SerumImmProject(experiment_id="E6", target_codes=None, mouse_strain_category="RM"),
        ])
        self.db.commit()
        self._snapshot()
        listed = service.list_rows(self.db)
        info = {(row["snum"], row["mouse_type"]): row["immune_info"] for row in listed["items"]}
        self.assertEqual(listed["total"], 4)
        self.assertEqual(listed["summary"]["human_gap"], 6)
        self.assertEqual(info["20R241", "RN"], {
            "total": 2,
            "statuses": [{"status": "待采血", "count": 2}],
        })
        single = {"total": 1, "statuses": [{"status": "待采血", "count": 1}]}
        self.assertEqual(info["20R241", "RL"], single)
        self.assertEqual(info["21R011", "RN"], single)
        self.assertEqual(info["20R241", "RM"], {"total": 0, "statuses": []})
        page = service.list_rows(self.db, {"mouse_type": "RN", "limit": 1, "page": 2})
        self.assertEqual(page["items"][0]["snum"], "20R241")
        self.assertEqual(page["items"][0]["immune_info"], info["20R241", "RN"])

    def test_immune_info_uses_strain_if_category_empty_and_updates_on_save_and_refresh(self):
        row = self._row()
        project = SerumImmProject(experiment_id="E1", target_codes=[row.snum], mouse_strain="RLKO、RL")
        self.db.add(project)
        self.db.commit()
        saved = service.save_business(self.db, {"id": row.id, "project_status": "不可补挑"})
        self.assertEqual(saved["immune_info"], {"total": 0, "statuses": []})
        project.project_status = "已检测"
        self.db.commit()
        refreshed = service.refresh_row(
            self.db, row.id, fetcher=lambda *_: dict.fromkeys(affinity_bind.COUNT_FIELDS, 0)
        )["item"]
        self.assertEqual(refreshed["immune_info"], {"total": 1, "statuses": [{"status": "已检测", "count": 1}]})
        self.assertEqual(refreshed["project_status"], "不可补挑")

    def test_only_ongoing_immune_projects(self):
        row = self._row()
        for i, status in enumerate(("规划中", "加免中", "待七免", "已采血", "无效价处死", "结题", "deleted", None)):
            self.db.add(SerumImmProject(
                experiment_id=f"E{i}", target_codes=[row.snum], mouse_strain="RL", project_status=status,
            ))
        self.db.commit()
        self._snapshot()
        info = service.list_rows(self.db)["items"][0]["immune_info"]
        self.assertEqual(info["total"], 3)
        self.assertEqual({item["status"] for item in info["statuses"]}, {"加免中", "待七免", "已采血"})

    def test_handoffs_do_not_count_open_source_twice(self):
        row = self._row()
        shared = {"target_codes": [row.snum, row.snum], "mouse_strain": "RL、RLKO"}
        self.db.add_all([
            DiscoveryWorkbench(discovery_id="D1", status="待建库", **shared),
            DiscoveryWorkbench(discovery_id="D2", status="待剖鼠", **shared),
            MolecularLibraryOrder(library_order_id="L1", source_discovery_id="D1", build_type="pooled_bcr", **shared),
            MolecularLibraryOrder(library_order_id="L2", build_type="pooled_bcr", status="建库中", **shared),
            MolecularLibraryOrder(library_order_id="L3", build_type="pooled_bcr", status="质检不通过", **shared),
            DiscoveryNgsRun(ngs_run_id="N1", status="待上机", sample_library="Lite", source_library_order_id="L1", **shared),
            DiscoveryNgsRun(ngs_run_id="N2", status="已送合成", sample_library="Lite", **shared),
            MolecularTransfectionOrder(id=1, transfection_order_id="T1", transfection_type="PCR转染", **shared),
            MolecularTransfectionOrder(id=2, transfection_order_id="T2", transfection_type="PCR转染", **shared),
            MolecularDetectionOrder(
                detection_order_id="DET1", source_transfection_id=1, source_transfection_order_id="T1", **shared,
            ),
            MolecularDetectionOrder(
                detection_order_id="DET2", source_transfection_id=3, source_transfection_order_id="T3",
                status="已合成", synthesis_order_id="S1", **shared,
            ),
            MolecularDetectionOrder(
                detection_order_id="DET3", source_transfection_id=4, source_transfection_order_id="T4",
                status="结题", **shared,
            ),
        ])
        self.db.commit()
        self._snapshot()
        item = service.list_rows(self.db)["items"][0]
        for key, expected in (("discovery_info", {"发现", "建库", "NGS"}), ("production_info", {"转染与表达", "检测与合成"})):
            self.assertEqual(item[key]["total"], len(expected))
            self.assertEqual({s["status"] for s in item[key]["statuses"]}, expected)

    def test_synthesis_and_pending_affinity_are_exclusive_and_require_unfinished_assay(self):
        row = self._row()
        self._row(mouse_type="RN")
        cases = [
            {"status": "待下单"}, {"status": "构建中"}, {"status": "合成中"},
            {"status": "待检测", "affinity_status": "亲和力待检测"},
            {"status": "检测中", "affinity_status": "亲和力检测中"},
            {"status": "检测中", "affinity_status": "亲和力待检测", "flow_status": "已完成"},
            {"status": "待检测", "target_type": "分泌型"},
            {"status": "已取消"}, {"status": "已完成", "affinity_status": "亲和力待检测"},
            {"status": "待检测", "affinity_status": "亲和力不适用"},
            {"status": "待检测", "assay_only": "流式"},
            {"status": "合成中", "target_type": "多次穿膜"},
            {"status": "待检测", "affinity_date": "2026-12-01"},
            {"status": "检测中", "affinity_result": "正常"},
            {"status": "检测中", "affinity_status": "亲和力已完成"},
            {"status": "合成中", "affinity_status": "亲和力已完成"},
        ]
        for i, fields in enumerate(cases):
            self.db.add(DiscoverySynthesisOrder(
                synthesis_order_id=f"S{i}", target_codes=[row.snum.lower()], mouse_strain="RLB/C", **fields,
            ))
        self.db.commit()
        self._snapshot()
        items = {item["mouse_type"]: item for item in service.list_rows(self.db)["items"]}
        self.assertEqual(items["RL"]["production_info"]["total"], 3)
        self.assertEqual(items["RL"]["affinity_info"], {
            "total": 4,
            "statuses": [{"status": "亲和力待检测", "count": 3}, {"status": "亲和力检测中", "count": 1}],
        })
        self.assertEqual(items["RN"]["affinity_info"]["total"], 0)
        self.assertEqual(items["RL"]["human_package_gap"], 2)

    def test_persisted_only_on_read_and_single_refresh_is_scoped(self):
        a, b = self._row(), self._row(mouse_type="RN")
        project = SerumImmProject(experiment_id="E1", target_codes=[a.snum], mouse_strain="RL、RN", project_status="待采血")
        self.db.add(project)
        self.db.commit()
        self.runs.return_value = {"items": {r.id: {
            "total": 1, "latest_gm": "2026-12-16", "latest_beacon": None,
            "statuses": [{"status": "可补未挑", "count": 1}], "tasks": [{"id": 10}],
        } for r in (a, b)}}
        self.assertEqual(self._snapshot(), {"total": 2, "vita": 2, "one": 2, "errors": []})
        self.assertEqual(a.immune_ongoing_count, 1)
        self.assertNotIn("tasks", a.one_run_detail)
        self.assertEqual(a.one_run_pending_count, 1)
        old = b.progress_updated_at, b.one_run_updated_at
        project.project_status = "结题"
        self.db.commit()
        self.runs.reset_mock()
        queries = []
        event.listen(self.engine, "before_cursor_execute", lambda c, cur, stmt, *args: queries.append(stmt))
        items = service.list_rows(self.db)["items"]
        self.assertTrue(all(item["immune_info"]["total"] == 1 and item["one_run_info"]["total"] == 1 for item in items))
        lookups = [sql for sql in queries if "target_project_statistics" not in sql]
        self.assertEqual(len(lookups), 1)
        self.assertIn("target.structural_properties", lookups[0])
        self.assertIn("target.snum IN", lookups[0])
        saved = service.save_business(self.db, {"id": a.id, "owner": "甲"})
        self.assertEqual(saved["immune_info"]["total"], 1)
        self.runs.assert_not_called()
        self.runs.return_value = {"items": {a.id: {"total": 0, "statuses": [], "tasks": []}}}
        other_id = b.id
        response = service.refresh_row(self.db, a.id, fetcher=lambda *_: dict.fromkeys(service.COUNT_FIELDS, 0))
        self.assertEqual(response["progress"], {"total": 1, "vita": 1, "one": 1, "errors": []})
        self.assertEqual(response["item"]["immune_info"]["total"], 0)
        self.assertEqual(response["item"]["one_run_pending_count"], 0)
        b = self.db.get(TargetProjectStatistics, other_id)
        self.assertEqual((b.progress_updated_at, b.one_run_updated_at), old)
        self.assertEqual((b.immune_ongoing_count, b.one_run_pending_count), (1, 1))
        self.assertEqual(response["item"]["owner"], "甲")

    def test_independent_failures_and_stale_batch_do_not_erase_data(self):
        row = self._row()
        self.runs.return_value = {"items": {row.id: {"total": 2, "statuses": []}}}
        self._snapshot()
        old_one = row.one_run_updated_at
        self.runs.side_effect = TimeoutError()
        self.db.add(SerumImmProject(experiment_id="X", target_codes=[row.snum], mouse_strain="RL", project_status="加免中"))
        self.db.commit()
        with self.assertLogs(snapshots.logger, "ERROR"):
            outcome = self._snapshot()
        self.assertEqual(len(outcome["errors"]), 1)
        self.assertEqual((row.one_run_updated_at, row.one_run_pending_count, row.immune_ongoing_count), (old_one, 2, 1))
        self.runs.side_effect = None
        self.runs.return_value = {"items": {row.id: {"total": 3, "statuses": []}}}
        with patch.object(snapshots.progress, "collect", side_effect=RuntimeError()), self.assertLogs(snapshots.logger, "ERROR"):
            outcome = snapshots.refresh(self.db)
        self.assertEqual((outcome["vita"], outcome["one"]), (0, 1))
        self.assertEqual((row.immune_ongoing_count, row.one_run_pending_count), (1, 3))
        rows = self.db.execute(select(TargetProjectStatistics.id, TargetProjectStatistics.snum, TargetProjectStatistics.mouse_type)).all()
        self.assertEqual(snapshots._write(self.db, rows, {row.id: {"total": 0}}, "one", old_one - timedelta(seconds=1)), 0)
        self.assertEqual(row.one_run_pending_count, 3)
        self.assertEqual((row.statistics_version, row.human_package_gap), (0, 2))

    def test_progress_refreshed_even_if_package_request_fails(self):
        row = self._row()
        self.runs.return_value = {"items": {row.id: {"total": 0, "statuses": []}}}

        def fail(*_):
            raise affinity_bind.AffinityBindError("分包请求失败")

        row_id = row.id
        with self.assertRaises(BusinessError):
            service.refresh_row(self.db, row_id, fetcher=fail)
        row = self.db.get(TargetProjectStatistics, row_id)
        self.assertEqual(row.statistics_status, "FAILED")
        self.assertEqual(row.human_existing_package_count, 8)
        self.assertIsNotNone(row.progress_updated_at)
        self.assertIsNotNone(row.one_run_updated_at)

    def test_expected_below_existing_gap_is_zero(self):
        row = self._row(human_existing_package_count=10, human_expected_package_count=0, human_package_gap=0)
        saved = service.save_business(self.db, {"id": row.id, "human_expected_package_count": 4})
        self.assertEqual(saved["human_package_gap"], 0)
        saved = service.save_business(self.db, {"id": row.id, "human_expected_package_count": 12})
        self.assertEqual(saved["human_package_gap"], 2)

    def test_sync_inserts_three_mouse_types_once(self):
        self.db.add(Target(external_id=1, snum="26R133", name="CD28"))
        self.db.commit()
        first = service.sync_base_rows(self.db)
        second = service.sync_base_rows(self.db)
        self.assertEqual(first["inserted"], 3)
        self.assertEqual(second["inserted"], 0)
        self.db.query(Target).filter_by(snum="26R133").one().name = "CD28新"
        self.db.commit()
        renamed = service.sync_base_rows(self.db)
        self.assertEqual(renamed["renamed"], 3)

    def test_refresh_writes_counts_and_rejects_stale_claim(self):
        row = self._row(statistics_version=0)

        def fetch(_snum, _mouse):
            self.assertFalse(self.db.in_transaction())
            return {
                "human_binding_clone_count": 4,
                "human_monkey_binding_clone_count": 2,
                "human_existing_package_count": 1,
                "human_monkey_existing_package_count": 2,
            }

        saved = service.refresh_row(self.db, row.id, fetcher=fetch)
        self.assertEqual(saved["item"]["human_existing_package_count"], 1)
        self.assertEqual(saved["item"]["human_monkey_existing_package_count"], 2)
        self.assertEqual(saved["item"]["human_package_gap"], 9)
        self.assertEqual(saved["item"]["statistics_status"], "SUCCESS")
        current = self.db.get(TargetProjectStatistics, saved["item"]["id"])
        self.assertFalse(service._claim(self.db, current, 0))

    def test_empty_candidate_list_does_not_clear(self):
        self.db.add(Target(external_id=2, snum="20R241", name="GUCY2C"))
        self.db.commit()
        self._row(human_existing_package_count=8)

        class Client:
            def configured(self):
                return True

            def available_targets(self):
                return []

            def package_statistics(self, *_args):
                raise AssertionError("清单为空不应逐行请求")

        result = service.run_batch(self.db, client=Client())
        self.assertTrue(result["skipped"])
        kept = self.db.query(TargetProjectStatistics).filter_by(snum="20R241", mouse_type="RL").one()
        self.assertEqual(kept.human_existing_package_count, 8)
        self.assertEqual(kept.statistics_status, "SUCCESS")

    def test_counts_allow_dual_packages_above_human_packages(self):
        counts = affinity_bind.validate_counts({
            "human_binding_clone_count": 3,
            "human_monkey_binding_clone_count": 2,
            "human_existing_package_count": 1,
            "human_monkey_existing_package_count": 2,
        })
        self.assertEqual(counts["human_monkey_existing_package_count"], 2)

    def test_http_requires_page_permission(self):
        self._row(project_status="不可补挑")
        perms = {"codes": frozenset()}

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
                permissions=list(perms["codes"]),
                is_superuser=False,
            )

        app.dependency_overrides[get_db] = _override_db
        app.dependency_overrides[get_current_user] = _override_user
        app.dependency_overrides[get_user_context] = _override_ctx
        self.addCleanup(app.dependency_overrides.clear)

        client = TestClient(app)
        self.addCleanup(client.close)

        self.assertEqual(client.post("/api/discovery/package-stats/list", json={}).status_code, 403)
        perms["codes"] = frozenset({"discovery.page.workbench"})
        self.assertEqual(client.post("/api/discovery/package-stats/list", json={}).status_code, 403)
        runs_url = "/api/discovery/package-stats/one-runs"
        self.assertEqual(client.post(runs_url, json={"ids": [1]}).status_code, 403)
        perms["codes"] = frozenset({"discovery.page.package_stats"})
        with patch("modules.discovery.package_stats.one_runs.page_runs", return_value={"items": {1: {"total": 0}}}):
            self.assertEqual(client.post(runs_url, json={"ids": [1]}).json()["data"]["items"]["1"]["total"], 0)
            self.assertEqual(client.post(runs_url, json={"ids": [1] * 201}).status_code, 422)
        res = client.post("/api/discovery/package-stats/list", json={})
        self.assertEqual(res.status_code, 200)
        item = res.json()["data"]["items"][0]
        self.assertTrue(item["needs_linkage"])
        self.assertEqual(client.post("/api/discovery/package-stats/save", json={"id": item["id"]}).status_code, 403)
        self.assertEqual(client.post("/api/discovery/package-stats/refresh", json={"id": item["id"]}).status_code, 403)

        perms["codes"] = frozenset({"discovery.package_stats.edit"})
        self.assertEqual(client.post("/api/discovery/package-stats/save", json={"id": item["id"]}).status_code, 403)
        self.assertEqual(client.post("/api/discovery/package-stats/refresh", json={"id": item["id"]}).status_code, 403)

        perms["codes"] = frozenset({"discovery.page.package_stats", "discovery.package_stats.edit"})
        saved = client.post(
            "/api/discovery/package-stats/save",
            json={"id": item["id"], "human_expected_package_count": 11},
        )
        self.assertEqual(saved.status_code, 200, saved.text)
        self.assertEqual(saved.json()["data"]["human_expected_package_count"], 11)

        perms["codes"] = frozenset({"discovery.package_stats.feedback"})
        self.assertEqual(
            client.post("/api/discovery/package-stats/save", json={"id": item["id"], "expedite": 1}).status_code,
            403,
        )
        perms["codes"] = frozenset({"discovery.page.package_stats", "discovery.package_stats.feedback"})
        filled = client.post(
            "/api/discovery/package-stats/save",
            json={"id": item["id"], "expedite": 1, "immune_reopen": "要开免疫", "handler": "张琳"},
        )
        self.assertEqual(filled.status_code, 200, filled.text)
        self.assertEqual(filled.json()["data"]["expedite"], 1)
        self.assertEqual(filled.json()["data"]["immune_reopen"], "要开免疫")
        self.assertEqual(filled.json()["data"]["handler"], "张琳")
        self.assertEqual(filled.json()["data"]["human_expected_package_count"], 11)
        for payload in (
            {"id": item["id"], "human_expected_package_count": 12},
            {"id": item["id"], "human_monkey_expected_package_count": 9},
            {"id": item["id"], "project_status": "不可补挑"},
            {"id": item["id"], "owner": "新人"},
            {"id": item["id"], "expedite": 0, "project_status": "不可补挑"},
        ):
            with self.subTest(payload=payload):
                denied = client.post("/api/discovery/package-stats/save", json=payload)
                self.assertEqual(denied.status_code, 403, denied.text)
        current = self.db.get(TargetProjectStatistics, item["id"])
        self.assertEqual(current.human_expected_package_count, 11)
        self.assertEqual(current.project_status, "不可补挑")
        self.assertEqual(current.handler, "张琳")
        self.assertEqual(client.post("/api/discovery/package-stats/refresh", json={"id": item["id"]}).status_code, 403)

        self._row(snum="B", human_existing_package_count=3)
        res = client.post("/api/discovery/package-stats/list", json={
            "sort_field": "human_existing_package_count", "sort_dir": "asc", "limit": 1,
        })
        self.assertEqual(res.json()["data"]["items"][0]["snum"], "B")

    def test_feedback_fields_reject_other_names_and_stats_leave_them(self):
        from modules.discovery.package_stats.routes import SaveRequest

        row = self._row(pm_feedback="旧反馈", owner="甲")
        row_id = row.id
        pair = (row.snum, row.mouse_type)
        parsed = SaveRequest.model_validate({
            "id": row.id,
            "pm_feedback": "不要搬",
            "expedite": 1,
            "immune_reopen": "  要开\n免疫  ",
            "handler": " 苏正凤 ",
        })
        dumped = parsed.model_dump(exclude_unset=True)
        self.assertNotIn("pm_feedback", dumped)
        saved = service.save_business(self.db, dumped)
        self.assertNotIn("pm_feedback", saved)
        self.assertEqual((saved["expedite"], saved["immune_reopen"], saved["handler"]), (1, "要开\n免疫", "苏正凤"))
        current = self.db.get(TargetProjectStatistics, row.id)
        self.assertEqual(current.pm_feedback, "旧反馈")

        cleared = SaveRequest.model_validate({
            "id": row.id, "expedite": "", "immune_reopen": "  ", "handler": None,
        }).model_dump(exclude_unset=True)
        saved = service.save_business(self.db, cleared)
        self.assertEqual(saved["expedite"], 0)
        self.assertIsNone(saved["immune_reopen"])
        self.assertIsNone(saved["handler"])

        self.assertEqual(service.HANDLERS, ("张琳", "汪梦俊", "苏正凤", "纪鑫"))
        accepted = service.save_business(self.db, {"id": row.id, "handler": " 张琳 "})
        self.assertEqual(accepted["handler"], "张琳")
        service.save_business(self.db, {"id": row.id, "expedite": True, "immune_reopen": "留着", "handler": "纪鑫"})
        for bad in ("汪梦", "纪鑫、苏正凤"):
            with self.subTest(handler=bad):
                with self.assertRaises(BusinessError):
                    service.save_business(self.db, {"id": row.id, "handler": bad, "owner": "新人", "expedite": "是"})
                self.db.rollback()
        current = self.db.get(TargetProjectStatistics, row.id)
        self.assertEqual(current.handler, "纪鑫")
        self.assertEqual(current.owner, "甲")
        self.assertTrue(current.expedite)
        self.assertEqual(current.immune_reopen, "留着")
        self.assertEqual(current.pm_feedback, "旧反馈")

        with self.assertRaises(BusinessError):
            service.save_business(self.db, {"id": row.id, "expedite": "催加急", "handler": "汪梦俊"})
        self.db.rollback()
        current = self.db.get(TargetProjectStatistics, row.id)
        self.assertEqual(current.handler, "纪鑫")
        self.assertTrue(current.expedite)

        refreshed = service.refresh_row(self.db, row.id, fetcher=lambda *_: dict.fromkeys(service.COUNT_FIELDS, 1))
        self.assertEqual(refreshed["item"]["expedite"], 1)
        self.assertEqual(refreshed["item"]["immune_reopen"], "留着")
        self.assertEqual(refreshed["item"]["handler"], "纪鑫")
        self.assertNotIn("pm_feedback", refreshed["item"])
        self._snapshot()

        class Client:
            def configured(self):
                return True

            def available_targets(self):
                return [pair]

            def package_statistics(self, *_args):
                return dict.fromkeys(service.COUNT_FIELDS, 2)

        service.run_batch(self.db, client=Client())
        current = self.db.get(TargetProjectStatistics, row_id)
        self.assertEqual(current.human_existing_package_count, 2)
        self.assertEqual(current.handler, "纪鑫")
        self.assertTrue(current.expedite)
        self.assertEqual(current.immune_reopen, "留着")
        self.assertEqual(current.pm_feedback, "旧反馈")

    @mock_download_drm
    def test_material_files_follow_page_and_write_permissions(self):
        row = self._row(expedite=True, immune_reopen="留着", handler="纪鑫", owner="甲")
        row_id = row.id
        before = {
            "expedite": row.expedite,
            "immune_reopen": row.immune_reopen,
            "handler": row.handler,
            "owner": row.owner,
            "human_expected_package_count": row.human_expected_package_count,
            "project_status": row.project_status,
            "human_existing_package_count": row.human_existing_package_count,
        }
        perms = {"codes": frozenset()}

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
                permissions=list(perms["codes"]),
                is_superuser=False,
            )

        app.dependency_overrides[get_db] = _override_db
        app.dependency_overrides[get_current_user] = _override_user
        app.dependency_overrides[get_user_context] = _override_ctx
        self.addCleanup(app.dependency_overrides.clear)
        client = TestClient(app)
        self.addCleanup(client.close)

        upload = "/api/discovery/package-stats/files/upload"
        delete = "/api/discovery/package-stats/files/delete"
        listed = "/api/discovery/package-stats/list"

        with tempfile.TemporaryDirectory() as temp_dir:
            with patch.object(get_settings(), "repository_root", temp_dir):
                perms["codes"] = frozenset({"discovery.page.package_stats"})
                self.assertEqual(
                    client.post(upload, data={"id": row_id}, files={"file": ("note.txt", b"hello")}).status_code,
                    403,
                )
                self.assertEqual(client.post(delete, json={"id": 1}).status_code, 403)
                self.assertEqual(client.post(listed, json={}).json()["data"]["items"][0]["files"], [])

                for codes in (
                    {"discovery.page.package_stats", "discovery.package_stats.edit"},
                    {"discovery.page.package_stats", "discovery.package_stats.feedback"},
                    {"discovery.page.package_stats", "discovery.package_stats.material"},
                ):
                    with self.subTest(codes=codes):
                        perms["codes"] = frozenset(codes)
                        first = client.post(upload, data={"id": row_id}, files={"file": ("a.txt", b"one")})
                        self.assertEqual(first.status_code, 200, first.text)
                        second = client.post(
                            upload, data={"id": row_id}, files={"file": ("b.bin", b"two", "application/octet-stream")},
                        )
                        self.assertEqual(second.status_code, 200, second.text)
                        names = [item["original_name"] for item in second.json()["data"]["files"]]
                        self.assertEqual(names[-2:], ["a.txt", "b.bin"])
                        file_id = second.json()["data"]["files"][-1]["id"]
                        perms["codes"] = frozenset({"discovery.page.package_stats"})
                        downloaded = client.get(f"/api/discovery/package-stats/files/{file_id}")
                        self.assertEqual(downloaded.status_code, 200, downloaded.text)
                        self.assertEqual(unpack_download(downloaded.content), b"two")
                        self.assertEqual(client.post(delete, json={"id": file_id}).status_code, 403)
                        perms["codes"] = frozenset(codes)
                        removed = client.post(delete, json={"id": file_id})
                        self.assertEqual(removed.status_code, 200, removed.text)
                        leftover = [item["original_name"] for item in removed.json()["data"]["files"]]
                        self.assertNotIn("b.bin", leftover)
                        first_id = next(item["id"] for item in removed.json()["data"]["files"] if item["original_name"] == "a.txt")
                        self.assertEqual(client.post(delete, json={"id": first_id}).status_code, 200)

                perms["codes"] = frozenset({"discovery.page.package_stats", "discovery.package_stats.material"})
                self.assertEqual(
                    client.post("/api/discovery/package-stats/save", json={"id": row_id, "expedite": 0}).status_code,
                    403,
                )
                self.assertEqual(
                    client.post(
                        "/api/discovery/package-stats/save",
                        json={"id": row_id, "human_expected_package_count": 99},
                    ).status_code,
                    403,
                )
                self.assertEqual(
                    client.post("/api/discovery/package-stats/refresh", json={"id": row_id}).status_code,
                    403,
                )
                self.assertEqual(
                    client.post(upload, data={"id": row_id}, files={"file": ("keep.dat", b"keep")}).status_code,
                    200,
                )

        current = self.db.get(TargetProjectStatistics, row_id)
        self.assertEqual(current.expedite, before["expedite"])
        self.assertEqual(current.immune_reopen, before["immune_reopen"])
        self.assertEqual(current.handler, before["handler"])
        self.assertEqual(current.owner, before["owner"])
        self.assertEqual(current.human_expected_package_count, before["human_expected_package_count"])
        self.assertEqual(current.project_status, before["project_status"])
        self.assertEqual(current.human_existing_package_count, before["human_existing_package_count"])
        listed_files = service.list_rows(self.db)["items"][0]["files"]
        self.assertEqual([item["original_name"] for item in listed_files], ["keep.dat"])

    def test_header_filters_apply_before_pagination_and_follow_summary(self):
        kept = self._row(snum="A1", name="KEEP", mouse_type="RM", expedite=True, handler="纪鑫", immune_reopen="要开")
        self._row(snum="A2", name="SKIP", mouse_type="RL", expedite=False, handler="张琳")
        self._row(
            snum="A3", name="PEND", mouse_type="RN", statistics_status="PENDING", statistics_time=None,
            human_existing_package_count=9, human_package_gap=4,
        )
        self.db.add_all([
            Target(external_id=11, snum="A1", name="KEEP", structural_properties="Secreted"),
            Target(external_id=12, snum="A2", name="SKIP", structural_properties="Single-pass transmembrane protein Type I"),
            TargetProjectStatisticsFile(
                stats_id=kept.id, original_name="note.pdf", storage_path="/package-stats/1/a.pdf", byte_size=3,
            ),
        ])
        kept.progress_detail = {
            "immune_info": {"total": 1, "statuses": [{"status": "待采血", "count": 1}]},
            "production_info": {"total": 1, "statuses": [{"status": "待转染", "count": 1}]},
            "affinity_info": {"total": 1, "statuses": [{"status": "亲和力待检测", "count": 1}]},
        }
        kept.progress_updated_at = datetime(2026, 12, 18, 8, 0, 0)
        kept.one_run_detail = {"total": 2, "statuses": [{"status": "可补未挑", "count": 2}]}
        kept.one_run_updated_at = datetime(2026, 12, 18, 8, 0, 0)
        self.db.commit()

        def names(**params):
            return [item["snum"] for item in service.list_rows(self.db, params)["items"]]

        page = service.list_rows(self.db, {
            "limit": 1,
            "field_filters": [{"field": "expedite", "values": ["已勾"]}],
        })
        self.assertEqual(page["total"], 1)
        self.assertEqual(page["items"][0]["snum"], "A1")
        self.assertEqual(page["summary"]["rows"], 1)
        self.assertEqual(names(field_filters=[{"field": "handler", "values": ["纪鑫"]}]), ["A1"])
        self.assertEqual(names(field_filters=[{"field": "handler", "values": [""]}]), ["A3"])
        self.assertEqual(names(field_filters=[{"field": "files", "values": ["note.pdf"]}]), ["A1"])
        self.assertEqual(set(names(field_filters=[{"field": "files", "values": [""]}])), {"A2", "A3"})
        self.assertEqual(names(field_filters=[{"field": "name", "values": ["KEEP"]}]), ["A1"])
        self.assertEqual(names(field_filters=[{"field": "name", "values": ["A2"]}]), ["A2"])
        self.assertEqual(names(mouse_type="RM", field_filters=[{"field": "mouse_type", "values": ["RM"]}]), ["A1"])
        self.assertEqual(set(names(mouse_type=["RM", "RL"])), {"A1", "A2"})
        ordered = service.list_rows(self.db, {"sort_field": "target_type", "sort_dir": "asc", "limit": 10})
        self.assertEqual([item["snum"] for item in ordered["items"]], ["A2", "A1", "A3"])
        desc = service.list_rows(self.db, {"sort_field": "target_type", "sort_dir": "desc", "limit": 10})
        self.assertEqual([item["snum"] for item in desc["items"]], ["A1", "A2", "A3"])
        files_asc = service.list_rows(self.db, {"sort_field": "files", "sort_dir": "asc", "limit": 10})
        self.assertEqual([item["snum"] for item in files_asc["items"]], ["A1", "A3", "A2"])
        self.assertEqual(names(field_filters=[{"field": "target_type", "values": ["分泌型"]}]), ["A1"])
        self.assertEqual(names(field_filters=[{"field": "human_existing_package_count", "values": ["—"]}]), ["A3"])
        self.assertEqual(names(field_filters=[{"field": "human_package_gap", "values": ["—"]}]), ["A3"])
        self.assertEqual(names(field_filters=[{"field": "immune_info", "values": ["待采血"]}]), ["A1"])
        self.assertEqual(names(field_filters=[{"field": "one_run_info", "values": ["可补未挑"]}]), ["A1"])
        self.assertEqual(names(field_filters=[{"field": "production_info", "values": ["待转染"]}]), ["A1"])
        self.assertEqual(names(field_filters=[{"field": "affinity_info", "values": ["待检测"]}]), ["A1"])
        self.assertEqual(names(field_filters=[{"field": "affinity_info", "values": ["亲和力待检测"]}]), [])
        values = service.get_column_values(self.db, {"field": "affinity_info"})
        self.assertEqual({item["value"] for item in values["items"]}, {"待检测", "待更新"})
        with self.assertRaises(ValueError):
            service.list_rows(self.db, {"field_filters": [{"field": "owner", "values": ["甲"]}]})
        with self.assertRaises(ValueError):
            service.list_rows(self.db, {"field_filters": "bad"})

    def test_header_filter_http_rejects_unknown_field(self):
        self._row()
        perms = {"codes": frozenset({"discovery.page.package_stats"})}

        def _override_db():
            yield self.db

        def _override_user():
            return SimpleNamespace(id=1, username="tester", display_name="测试员")

        def _override_ctx():
            return UserContext(
                id=1, username="tester", display_name="测试员", roles=[],
                permissions=list(perms["codes"]), is_superuser=False,
            )

        app.dependency_overrides[get_db] = _override_db
        app.dependency_overrides[get_current_user] = _override_user
        app.dependency_overrides[get_user_context] = _override_ctx
        self.addCleanup(app.dependency_overrides.clear)
        client = TestClient(app)
        self.addCleanup(client.close)
        denied = client.post("/api/discovery/package-stats/list", json={"field_filters": [{"field": "owner", "values": ["甲"]}]})
        self.assertEqual(denied.status_code, 422)
        listed = client.post("/api/discovery/package-stats/column_values", json={"field": "handler"})
        self.assertEqual(listed.status_code, 200, listed.text)
        self.assertIn("items", listed.json()["data"])
        rows_res = client.post("/api/discovery/package-stats/list", json={})
        self.assertEqual(rows_res.status_code, 200, rows_res.text)
        self.assertEqual(rows_res.json()["data"]["handlers"], list(service.DEFAULT_HANDLERS))

    def test_list_handlers_queries_rbac_holders_and_skips_overlong_names(self):
        from models.system import (
            SysPermissionBundle,
            SysPermissionBundleItem,
            SysRole,
            SysRolePermissionBundle,
            SysUser,
            SysUserPermissionOverride,
            SysUserRole,
        )

        for model in (
            SysUser,
            SysRole,
            SysUserRole,
            SysPermissionBundle,
            SysPermissionBundleItem,
            SysRolePermissionBundle,
            SysUserPermissionOverride,
        ):
            model.__table__.create(self.db.get_bind(), checkfirst=True)

        bundle = SysPermissionBundle(code="pkg_ps_edit", name="分包统计编辑", module="discovery", status="active")
        item = SysPermissionBundleItem(bundle_code="pkg_ps_edit", permission_code="discovery.package_stats.edit")
        role = SysRole(code="ps_editor", name="分包统计专员", status="active")
        self.db.add_all([bundle, item, role])
        self.db.flush()
        self.db.add(SysRolePermissionBundle(role_id=role.id, bundle_code="pkg_ps_edit"))

        u1 = SysUser(username="u1", password_hash="x", display_name="王新宇", status="active", employment_status="active")
        u2 = SysUser(username="u2", password_hash="x", display_name="苏正凤", status="active", employment_status="active")
        u_resigned = SysUser(username="u3", password_hash="x", display_name="离职人", status="active", employment_status="resigned")
        u_overlong = SysUser(username="u4", password_hash="x", display_name="甲" * 65, status="active", employment_status="active")
        self.db.add_all([u1, u2, u_resigned, u_overlong])
        self.db.flush()
        self.db.add_all([
            SysUserRole(user_id=u1.id, role_id=role.id),
            SysUserRole(user_id=u_resigned.id, role_id=role.id),
            SysUserPermissionOverride(user_id=u2.id, permission_code="discovery.package_stats.edit", effect="allow"),
            SysUserPermissionOverride(user_id=u_overlong.id, permission_code="discovery.package_stats.edit", effect="allow"),
        ])
        self.db.commit()

        self.assertEqual(service.list_handlers(self.db), ["苏正凤", "王新宇"])


if __name__ == "__main__":
    unittest.main()
