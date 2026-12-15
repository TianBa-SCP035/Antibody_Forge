"""分包统计：建行、缺口、版本和 ONE 结果写回。"""

from datetime import datetime
from types import SimpleNamespace
import unittest

from fastapi.testclient import TestClient

from db.session import get_db
from integrations import affinity_bind
from models.discovery import TargetProjectStatistics
from models.immunology import SerumImmProject
from models.target import Target
from modules.auth.dependencies import get_current_user
from modules.auth.permissions import PERMISSIONS, UserContext, get_user_context
from modules.discovery.package_stats import service
from modules.discovery.permissions import ACCESS
from server import app
from support import DbTestCase


class PackageStatsTests(DbTestCase):
    tables = (Target, TargetProjectStatistics, SerumImmProject)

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
        listed = service.list_rows(self.db)
        info = {(row["snum"], row["mouse_type"]): row["immune_info"] for row in listed["items"]}
        self.assertEqual(listed["total"], 4)
        self.assertEqual(listed["summary"]["human_gap"], 6)
        self.assertEqual(info["20R241", "RN"], {
            "total": 3,
            "statuses": [{"status": "待采血", "count": 2}, {"status": "结题", "count": 1}],
        })
        single = {"total": 1, "statuses": [{"status": "待采血", "count": 1}]}
        self.assertEqual(info["20R241", "RL"], single)
        self.assertEqual(info["21R011", "RN"], single)
        self.assertEqual(info["20R241", "RM"], {"total": 0, "statuses": []})
        page = service.list_rows(self.db, {"mouse_type": "RN", "limit": 1, "page": 2})
        self.assertEqual(page["items"][0]["immune_info"], info["20R241", "RN"])

    def test_immune_info_uses_strain_if_category_empty_and_updates_on_save_and_refresh(self):
        row = self._row()
        project = SerumImmProject(experiment_id="E1", target_codes=[row.snum], mouse_strain="RLKO、RL")
        self.db.add(project)
        self.db.commit()
        saved = service.save_business(self.db, {"id": row.id, "project_status": "不可补挑"})
        self.assertEqual(saved["immune_info"], {"total": 1, "statuses": [{"status": "未填状态", "count": 1}]})
        project.project_status = "已检测"
        self.db.commit()
        refreshed = service.refresh_row(
            self.db, row.id, fetcher=lambda *_: dict.fromkeys(affinity_bind.COUNT_FIELDS, 0)
        )["item"]
        self.assertEqual(refreshed["immune_info"], {"total": 1, "statuses": [{"status": "已检测", "count": 1}]})
        self.assertEqual(refreshed["project_status"], "不可补挑")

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
        current = self.db.get(TargetProjectStatistics, row.id)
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
        perms["codes"] = frozenset({"discovery.page.package_stats"})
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


if __name__ == "__main__":
    unittest.main()
