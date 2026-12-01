"""免疫细胞库存接口权限与靶点匹配规则测试。"""

from types import SimpleNamespace
from unittest.mock import patch

from fastapi.testclient import TestClient

from db.session import get_db
from main import create_app
from models.immunology import SerumImmProject
from modules.auth.dependencies import get_current_user
from modules.auth.permissions import UserContext, get_user_context
from modules.immunology.cell.service import _match_cell_target, get_cell_inventory_data
from support import DbTestCase


class _FakeCellSession:
    def __init__(self, rows):
        self._rows = rows
        self.closed = False

    def scalars(self, _stmt):
        return SimpleNamespace(all=lambda: list(self._rows))

    def close(self):
        self.closed = True


class CellInventoryTests(DbTestCase):
    tables = (SerumImmProject,)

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

    def test_requires_serum_cell_view_permission(self):
        client = self._make_client({"serum.page.cell"})
        self.assertEqual(client.get("/api/serum/cell_inventory/data").status_code, 403)

    def test_match_cell_target_avoids_numeric_prefix_collision(self):
        target_projects = {"CD3": [], "CD38": [], "PD-L1": []}
        cell_cd38 = SimpleNamespace(samplename="CHO-CD38-pool", target=None)
        cell_cd3 = SimpleNamespace(samplename="CHO-CD3-pool", target=None)
        cell_exact = SimpleNamespace(samplename="other", target="pd-l1")

        self.assertEqual(_match_cell_target(cell_cd38, target_projects), "CD38")
        self.assertEqual(_match_cell_target(cell_cd3, target_projects), "CD3")
        self.assertEqual(_match_cell_target(cell_exact, target_projects), "PD-L1")

    def test_inventory_merges_case_variants_and_excludes_secreted(self):
        self.db.add_all(
            [
                SerumImmProject(
                    project_code="P1",
                    experiment_id="E1",
                    target_name="cd3",
                    target_type="跨膜",
                ),
                SerumImmProject(
                    project_code="P2",
                    experiment_id="E2",
                    target_name="CD3",
                    target_type="跨膜",
                ),
                SerumImmProject(
                    project_code="P3",
                    experiment_id="E3",
                    target_name="IL6",
                    target_type="分泌",
                ),
            ]
        )
        self.db.commit()

        fake_cell = SimpleNamespace(
            id=10,
            sample_no="S-10",
            samplename="CHO-CD3-clone1",
            genus="human",
            batch_no="B1",
            sample_storage_vol=2.5,
            target=None,
            generations="P3",
        )
        fake_session = _FakeCellSession([fake_cell])

        with patch("modules.immunology.cell.service.get_cell_db", return_value=iter([fake_session])):
            data = get_cell_inventory_data(self.db)

        self.assertTrue(fake_session.closed)
        self.assertEqual(data["targets"], [{"name": "CD3", "project_count": 2}])
        self.assertEqual(len(data["projects"]["CD3"]), 2)
        self.assertEqual(len(data["cells"]["CD3"]), 1)
        self.assertEqual(data["cells"]["CD3"][0]["sample_no"], "S-10")
