"""只使用内存开关表和进程内 ASGI 请求；不联系灵汐站点。"""

from types import SimpleNamespace
from unittest.mock import patch

from fastapi import Depends, FastAPI
from fastapi.testclient import TestClient
from sqlalchemy.exc import OperationalError

from db.session import get_db
from models.system import SysFeatureFlag
from modules.auth.permissions import UserContext, get_user_context
from modules.registry import BUSINESS_PAGE_CODES, MOUNTS, PERMISSIONS
from modules.system import audit_middleware, features, lingxi_routes
from support import DbTestCase


class LingxiTests(DbTestCase):
    tables = (SysFeatureFlag,)
    path = "/api/lingxi/launch"

    def setUp(self):
        super().setUp()
        self.settings = SimpleNamespace(app_env="prod", debug=False, lingxi_public_origin="https://lingxi.example")
        for module in (features, lingxi_routes):
            self.enterContext(patch.object(module, "get_settings", return_value=self.settings))
        self.context = UserContext(1, "tester", "测试", [], ["system.page.lingxi"])
        self.app = FastAPI(dependencies=[Depends(audit_middleware.bind_route_audit)])
        self.app.add_middleware(audit_middleware.AuditMiddleware)
        mount = next(item for item in MOUNTS if item.router == "modules.system.lingxi_routes:router")
        self.app.include_router(lingxi_routes.router, prefix="/api" + mount.prefix)
        self.app.dependency_overrides[get_db] = lambda: self.db
        self.app.dependency_overrides[get_user_context] = lambda: self.context
        self.client = self.enterContext(TestClient(self.app))
        self.audit = self.enterContext(patch.object(audit_middleware, "_write_attempt_log"))

    def menu(self):
        return next(flag for flag in features.list_feature_flags(self.db) if flag["code"] == "menu.lingxi")

    def assert_unavailable(self):
        menu = self.menu()
        self.assertFalse(menu["enabled"] and menu["visible"])
        response = self.client.post(self.path)
        self.assertEqual(response.status_code, 403)
        self.assertNotIn("origin", response.text)

    def test_independent_menu_and_audited_origin_only(self):
        permission = PERMISSIONS["system.page.lingxi"]
        self.assertEqual((permission.type, permission.route_path), ("page", "/lingxi"))
        self.assertNotIn(permission.code, BUSINESS_PAGE_CODES)
        features.save_feature_flag(self.db, {
            "code": "menu.lingxi", "enabled": True, "visible": True,
            "config": {"parent_code": "menu.system", "origin": "https://ignored.example"},
        })
        menu = self.menu()
        self.assertEqual(menu["config"]["path"], "/lingxi")
        self.assertNotIn("parent_code", menu["config"])
        self.assertNotIn("origin", menu["config"])
        self.assertTrue(menu["enabled"] and menu["visible"])
        self.assertEqual(self.client.get(self.path).status_code, 405)
        response = self.client.post(self.path + "?origin=https://ignored.example", json={"id": 123})
        self.assertEqual(response.json(), {"code": 0, "data": {"origin": "https://lingxi.example"}})
        self.audit.assert_called_once()
        context, result, *_ = self.audit.call_args.args
        self.assertTrue(context.explicitly_audited)
        self.assertEqual((context.actions[0].code, result), ("system.lingxi.launch", "success"))

    def test_authentication_and_permission_before_launch(self):
        self.context.permissions = ["system.page.feature", "system.feature.manage"]
        self.assertEqual(self.client.post(self.path).status_code, 403)
        self.assertEqual(self.audit.call_args.args[1], "failed")
        del self.app.dependency_overrides[get_user_context]
        self.assertEqual(self.client.post(self.path).status_code, 401)

    def test_valid_origins_are_canonical(self):
        for value, origin in (
            ("HTTPS://Lingxi.Example:443/", "https://lingxi.example"),
            ("https://lingxi.example:9443/", "https://lingxi.example:9443"),
            ("https://xn--bcher-kva.example", "https://xn--bcher-kva.example"),
            ("https://192.0.2.10", "https://192.0.2.10"),
            ("https://[2001:db8::1]/", "https://[2001:db8::1]"),
        ):
            with self.subTest(value=value):
                self.settings.lingxi_public_origin = value
                self.assertEqual(self.client.post(self.path).json(), {"code": 0, "data": {"origin": origin}})

    def test_local_preview_only_in_local_debug(self):
        self.settings.lingxi_public_origin = "http://127.0.0.1:4318/"
        for env, debug in (("prod", False), ("test", True), ("local", False)):
            self.settings.app_env, self.settings.debug = env, debug
            self.assert_unavailable()
        self.settings.debug = True
        self.assertEqual(self.client.post(self.path).json(), {"code": 0, "data": {"origin": "http://127.0.0.1:4318"}})

    def test_invalid_origins_are_hidden_even_with_saved_menu_enabled(self):
        features.save_feature_flag(self.db, {"code": "menu.lingxi", "enabled": True, "visible": True})
        self.settings.app_env, self.settings.debug = "local", True
        for value in (
            None, "", " ", "//example.org", "http://example.org", "http://127.0.0.1.example:4318",
            "http://0.0.0.0:4318", "http://127.0.0.1:5555", "javascript:alert(1)",
            "https://", "https://a:b@example.org", "https://@example.org", "https://example.org/path",
            "https://example.org//", "https://example.org/?", "https://example.org?key=1",
            "https://example.org#", "https://example.org/#part", "https://example.org\\@other",
            "https://exa\tmple.org", "https://example.org\n", "https://example.org%2fpath",
            "https://example.org:", "https://example.org:0", "https://example.org:65536",
            "https://example..org", "https://-example.org", "https://127.1", "https://[::bad::]",
            "https://xn--a.example",
        ):
            with self.subTest(value=value):
                self.settings.lingxi_public_origin = value
                self.assert_unavailable()

    def test_disabled_or_hidden_menu_refuses_direct_launch(self):
        for enabled, visible in ((False, True), (True, False)):
            features.save_feature_flag(self.db, {"code": "menu.lingxi", "enabled": enabled, "visible": visible})
            self.assert_unavailable()

    def test_unconfigured_menu_cannot_be_saved_as_disabled_by_sorting(self):
        from modules.system.routes import list_features

        def editable():
            return [row for row in list_features(self.db)["data"]["items"] if row["code"] == "menu.lingxi"]

        features.save_feature_flag(self.db, {"code": "menu.lingxi", "enabled": True, "visible": True})
        with patch.object(self.settings, "lingxi_public_origin", ""):
            self.assertEqual(editable(), [])
            self.assert_unavailable()
        self.assertTrue(editable()[0]["enabled"])
        self.assertEqual(self.client.post(self.path).status_code, 200)

    def test_database_failure_never_reopens_lingxi(self):
        failure = OperationalError("SELECT", {}, Exception("offline"))
        with (
            patch.object(self.db, "scalars", side_effect=failure),
            patch.object(self.db, "scalar", side_effect=failure),
            self.assertLogs(level="WARNING"),
        ):
            self.assert_unavailable()
            self.assertTrue(features.get_feature_flag(self.db, "menu.system")["enabled"])
