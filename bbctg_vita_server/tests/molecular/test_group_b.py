"""B组抗原细胞系质粒构建：手工建单，直接结题只改本单。"""

import ast
import inspect
import re
import unittest
from types import SimpleNamespace

from fastapi.testclient import TestClient

from api import api_routes
from db.session import get_db
from main import create_app
from models.molecular_cell import MolecularGroupBOrder, MolecularTransfectionOrder
from models.system import SysFeatureFlag
from modules.auth.dependencies import get_current_user
from modules.auth.permissions import UserContext, get_user_context
from modules.molecular_cell.group_b import service
from support import DbTestCase
from utils.clock import today_local

BGB_RE = re.compile(r"^BGB-\d{6}-[A-Z0-9]{6}$")


class GroupBTests(DbTestCase):
    tables = (MolecularGroupBOrder, MolecularTransfectionOrder)

    def test_manual_create_ignores_order_id_and_status(self):
        created = service.save(self.db, {
            "project_code": " P9 ",
            "target_name": "VISTA",
            "ordered_by": "杨静",
            "order_date": "2026-12-09",
            "eng_type": "序列",
            "need_tag": "是",
            "eng_requirement": "加标签",
            "plasmid_destination": "自己留",
            "start_date": "2026-12-10",
            "group_b_order_id": "BGB-000000-HACK00",
            "status": "已结题",
        }, created_by="张三")
        self.assertRegex(created["group_b_order_id"], BGB_RE)
        self.assertNotEqual(created["group_b_order_id"], "BGB-000000-HACK00")
        self.assertEqual(created["status"], service.STATUS_OPEN)
        self.assertEqual(created["project_code"], "P9")
        self.assertEqual(created["target_name"], "VISTA")
        self.assertEqual(created["ordered_by"], "杨静")
        self.assertEqual(created["order_date"], "2026-12-09")
        self.assertEqual(created["need_tag"], "是")
        self.assertEqual(created["eng_requirement"], "加标签")
        self.assertEqual(created["plasmid_destination"], "自己留")
        self.assertEqual(created["start_date"], "2026-12-10")
        self.assertIsNone(created["conclude_date"])
        self.assertEqual(created["created_by"], "张三")
        with self.assertRaisesRegex(ValueError, "是或否"):
            service.save(self.db, {"id": created["id"], "need_tag": "要"})
        self.db.rollback()

    def test_save_overwrites_start_and_conclude_dates_without_changing_status(self):
        created = service.save(self.db, {
            "project_code": "P3",
            "start_date": "2026-01-01",
            "conclude_date": "2026-01-02",
        })
        today = today_local().isoformat()
        started = service.save(self.db, {"id": created["id"], "start_date": today})
        self.assertEqual(started["start_date"], today)
        self.assertEqual(started["conclude_date"], "2026-01-02")
        self.assertEqual(started["status"], service.STATUS_OPEN)
        concluded = service.save(self.db, {"id": created["id"], "conclude_date": today})
        self.assertEqual(concluded["start_date"], today)
        self.assertEqual(concluded["conclude_date"], today)
        self.assertEqual(concluded["status"], service.STATUS_OPEN)
        self.assertEqual(self.db.query(MolecularTransfectionOrder).count(), 0)

    def test_conclude_only_updates_this_order(self):
        blank = service.save(self.db, {"project_code": "P1", "target_name": "CD3"})
        done = service.conclude(self.db, blank["id"])
        self.assertEqual(done["status"], service.STATUS_CONCLUDED)
        self.assertEqual(done["conclude_date"], today_local().isoformat())
        self.assertEqual(done["project_code"], "P1")
        self.assertEqual(self.db.query(MolecularTransfectionOrder).count(), 0)
        self.assertEqual(self.db.query(MolecularGroupBOrder).count(), 1)
        with self.assertRaisesRegex(ValueError, "已经结题"):
            service.conclude(self.db, blank["id"])
        self.db.rollback()

        dated = service.save(self.db, {"conclude_date": "2026-01-02", "project_code": "P2"})
        kept = service.conclude(self.db, dated["id"])
        self.assertEqual(kept["status"], service.STATUS_CONCLUDED)
        self.assertEqual(kept["conclude_date"], "2026-01-02")
        self.assertEqual(self.db.query(MolecularTransfectionOrder).count(), 0)

    def test_service_has_no_downstream_or_external_call(self):
        tree = ast.parse(inspect.getsource(service))
        imported = []
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                imported.extend(alias.name for alias in node.names)
            elif isinstance(node, ast.ImportFrom) and node.module:
                imported.append(node.module)
        banned = ("requests", "httpx", "urllib", "socket", "transfection", "checkout")
        for name in imported:
            self.assertFalse(any(word in name for word in banned), name)
        self.assertFalse(hasattr(service, "handoff_to_transfection"))
        self.assertFalse(hasattr(service, "handoff_from_synthesis"))
        paths = {path for path, _route in api_routes() if "group-b" in path}
        self.assertEqual(paths, {
            "/api/molecular-cell/group-b/list",
            "/api/molecular-cell/group-b/save",
            "/api/molecular-cell/group-b/conclude",
        })


def _user(permissions) -> UserContext:
    return UserContext(id=2, username="tester", display_name="测试员", roles=[], permissions=permissions, is_superuser=False)


class GroupBHttpPermissionTests(DbTestCase):
    tables = (MolecularGroupBOrder, MolecularTransfectionOrder, SysFeatureFlag)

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

    def test_page_can_list_and_edit_can_create_and_conclude(self):
        denied = self._make_client(set())
        self.assertEqual(denied.post("/api/molecular-cell/group-b/list", json={}).status_code, 403)
        self.assertEqual(denied.post("/api/molecular-cell/group-b/save", json={}).status_code, 403)
        self.assertEqual(denied.post("/api/molecular-cell/group-b/conclude", json={"id": 1}).status_code, 403)

        page = self._make_client({"molecular.page.group_b"})
        self.assertEqual(page.post("/api/molecular-cell/group-b/list", json={}).status_code, 200)
        self.assertEqual(page.post("/api/molecular-cell/group-b/save", json={"project_code": "P1"}).status_code, 403)
        self.assertEqual(page.post("/api/molecular-cell/group-b/conclude", json={"id": 1}).status_code, 403)

        edit = self._make_client({"molecular.group_b.edit"})
        saved = edit.post("/api/molecular-cell/group-b/save", json={"project_code": "P1", "need_tag": "否"})
        self.assertEqual(saved.status_code, 200, saved.text)
        body = saved.json()["data"]
        self.assertRegex(body["group_b_order_id"], BGB_RE)
        self.assertEqual(body["need_tag"], "否")
        self.assertEqual(body["status"], "进行中")
        missing = edit.post("/api/molecular-cell/group-b/conclude", json={"id": 99999})
        self.assertNotEqual(missing.status_code, 403)
        concluded = edit.post("/api/molecular-cell/group-b/conclude", json={"id": body["id"]})
        self.assertEqual(concluded.status_code, 200, concluded.text)
        done = concluded.json()["data"]
        self.assertEqual(done["status"], "已结题")
        self.assertEqual(done["conclude_date"], today_local().isoformat())
        self.assertEqual(self.db.query(MolecularTransfectionOrder).count(), 0)
        again = edit.post("/api/molecular-cell/group-b/conclude", json={"id": body["id"]})
        self.assertEqual(again.status_code, 422)
        self.assertIn("已经结题", again.json()["message"])


if __name__ == "__main__":
    unittest.main()
