"""千鼠万抗靶点库接口权限、搜索相关性排序与状态统计测试。"""

from types import SimpleNamespace

from fastapi.testclient import TestClient

from db.session import get_db
from main import create_app
from models.system import SysJobRunLog
from models.target import Target
from modules.auth.dependencies import get_current_user
from modules.auth.permissions import UserContext, get_user_context
from support import DbTestCase


class AtlasTargetListTests(DbTestCase):
    tables = (Target, SysJobRunLog)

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

    def _seed_targets(self) -> None:
        self.db.add_all(
            [
                Target(
                    external_id=1,
                    snum="S001",
                    name="PD-1",
                    official_full_name="Programmed cell death 1",
                    status=1,
                    is_active=True,
                ),
                Target(
                    external_id=2,
                    snum="S002",
                    name="PD-L1",
                    official_full_name="CD274 molecule",
                    status=2,
                    is_active=True,
                ),
                Target(
                    external_id=3,
                    snum="S003",
                    name="CTLA4",
                    status=None,
                    is_active=True,
                ),
                Target(
                    external_id=4,
                    snum="S004",
                    name="INACTIVE-PD-1",
                    status=1,
                    is_active=False,
                ),
            ]
        )
        self.db.commit()

    def test_requires_target_library_permission(self):
        self._seed_targets()
        client = self._make_client(set())
        self.assertEqual(client.post("/api/atlas/targets/list", json={}).status_code, 403)

    def test_list_filters_and_stats(self):
        self._seed_targets()
        client = self._make_client({"atlas.page.target_library"})

        resp = client.post("/api/atlas/targets/list", json={"keyword": "PD-1"})
        self.assertEqual(resp.status_code, 200)
        data = resp.json()["data"]
        self.assertEqual([item["snum"] for item in data["items"]], ["S001"])
        self.assertEqual(data["stats"]["total"], 1)
        self.assertEqual(data["stats"]["developed"], 1)

        resp_all = client.post("/api/atlas/targets/list", json={"status": "unknown"})
        self.assertEqual(resp_all.status_code, 200)
        data_all = resp_all.json()["data"]
        self.assertEqual([item["snum"] for item in data_all["items"]], ["S003"])
        self.assertEqual(data_all["stats"]["total"], 3)
        self.assertEqual(data_all["stats"]["unmarked"], 1)

        resp_inactive = client.post(
            "/api/atlas/targets/list",
            json={"keyword": "PD-1", "include_inactive": True},
        )
        self.assertEqual(resp_inactive.status_code, 200)
        self.assertEqual(
            [item["snum"] for item in resp_inactive.json()["data"]["items"]],
            ["S001", "S004"],
        )
