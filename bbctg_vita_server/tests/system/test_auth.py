"""登录与权限：有效权限计算、账号密码和云之家登录、个人资料、外部回调来源校验。"""

import io
import tempfile
import unittest
from types import SimpleNamespace
from unittest.mock import patch

from fastapi import HTTPException, UploadFile
from sqlalchemy import select

from core.errors import NotFoundError
from models.system import (
    SysFeatureFlag,
    SysOperationLog,
    SysOperationLogItem,
    SysPermissionBundle,
    SysPermissionBundleItem,
    SysRole,
    SysRolePermissionBundle,
    SysUser,
    SysUserPermissionOverride,
    SysUserRole,
)
from modules.auth import service as auth_service
from modules.auth.external import check_external_caller
from modules.auth.permissions import UserContext, build_user_context, get_role_permissions, require_holder
from modules.auth.security import hash_password, verify_password
from modules.discovery.permissions import VIEW_POSITIVE_RATE
from modules.registry import PERMISSIONS
from support import DbTestCase

USER_TABLES = (
    SysUser,
    SysRole,
    SysUserRole,
    SysPermissionBundle,
    SysPermissionBundleItem,
    SysRolePermissionBundle,
    SysUserPermissionOverride,
)


class PermissionResolutionTests(DbTestCase):
    tables = USER_TABLES

    def setUp(self):
        super().setUp()
        self.user = SysUser(id=2, username="operator")
        self.db.add_all([
            self.user,
            SysRole(id=1, code="operator", name="业务员"),
            SysUserRole(user_id=2, role_id=1),
            SysPermissionBundle(code="ops", name="业务", module="business"),
            SysRolePermissionBundle(role_id=1, bundle_code="ops"),
            SysPermissionBundleItem(bundle_code="ops", permission_code="serum.page.list"),
            SysPermissionBundleItem(bundle_code="ops", permission_code="serum.project.edit"),
            SysPermissionBundleItem(bundle_code="ops", permission_code="legacy.removed"),
            SysUserPermissionOverride(user_id=2, permission_code="serum.mouse.export", effect="allow"),
            SysUserPermissionOverride(user_id=2, permission_code="legacy.other", effect="allow"),
            SysUserPermissionOverride(user_id=2, permission_code="serum.project.edit", effect="deny"),
        ])
        self.db.commit()

    def test_role_bundles_and_overrides_ignore_unregistered_codes(self):
        self.assertEqual(get_role_permissions(self.db, 2), ["serum.page.list", "serum.project.edit"])
        context = build_user_context(self.db, self.user)
        self.assertEqual(context.permissions, ["serum.mouse.export", "serum.page.list"])
        self.assertTrue(context.allows("serum.project.edit_all", "serum.page.list"))
        self.assertFalse(context.allows("serum.project.edit"))

    def test_inactive_bundle_grants_nothing(self):
        self.db.scalar(select(SysPermissionBundle)).status = "inactive"
        self.db.commit()
        self.assertEqual(build_user_context(self.db, self.user).permissions, ["serum.mouse.export"])

    def test_superuser_has_every_registered_code_except_lingxi(self):
        admin = SysUser(id=3, username="admin", is_superuser=True)
        context = build_user_context(self.db, admin)
        self.assertEqual(context.permissions, sorted(set(PERMISSIONS) - {"system.page.lingxi"}))
        self.assertFalse(context.allows("system.page.lingxi"))
        self.assertTrue(context.allows(VIEW_POSITIVE_RATE))
        self.assertTrue(context.allows(VIEW_POSITIVE_RATE, "serum.page.list"))

    def test_lingxi_requires_explicit_grant_even_for_superuser(self):
        code = "system.page.lingxi"
        self.assertFalse(build_user_context(self.db, self.user).allows(code))
        self.user.is_superuser = True
        self.db.add(SysPermissionBundleItem(bundle_code="ops", permission_code=code))
        self.db.commit()
        self.assertTrue(build_user_context(self.db, self.user).allows(code))
        override = SysUserPermissionOverride(user_id=2, permission_code=code, effect="deny")
        self.db.add(override)
        self.db.commit()
        self.assertFalse(build_user_context(self.db, self.user).allows(code))
        self.db.scalar(select(SysPermissionBundle)).status = "inactive"
        override.effect = "allow"
        self.db.commit()
        self.assertTrue(build_user_context(self.db, self.user).allows(code))

    def test_holder_admin_is_limited_to_its_module_and_never_substitutes_for_review(self):
        manager = UserContext(42, "manager", "manager", [], ["molecular.total_admin"])
        code = "molecular.cell_checkout.manage"
        review = "molecular.library.cell_checkout.review"
        require_holder(code, review).dependency(manager)
        with self.assertRaises(HTTPException) as denied:
            require_holder(review, include_total_admin=False).dependency(manager)
        self.assertEqual(denied.exception.status_code, 403)
        self.assertFalse(manager.holds("serum.project.edit"))
        manager.permissions.append(review)
        require_holder(review, include_total_admin=False).dependency(manager)
        manager.is_superuser = True
        self.assertFalse(manager.holds(review, include_total_admin=False))

    def test_superuser_positive_rate_follows_only_that_override(self):
        admin = SysUser(id=3, username="admin", is_superuser=True)
        self.db.add(admin)
        self.db.add(SysUserPermissionOverride(user_id=3, permission_code=VIEW_POSITIVE_RATE, effect="allow"))
        self.db.add(SysUserPermissionOverride(user_id=3, permission_code="serum.page.list", effect="deny"))
        self.db.commit()
        allowed = build_user_context(self.db, admin).permissions
        self.assertIn(VIEW_POSITIVE_RATE, allowed)
        self.assertIn("serum.page.list", allowed)
        self.assertEqual(set(allowed), set(PERMISSIONS) - {"system.page.lingxi"})

        row = self.db.scalar(
            select(SysUserPermissionOverride).where(
                SysUserPermissionOverride.user_id == 3,
                SysUserPermissionOverride.permission_code == VIEW_POSITIVE_RATE,
            )
        )
        row.effect = "deny"
        self.db.commit()
        context = build_user_context(self.db, admin)
        self.assertFalse(context.allows(VIEW_POSITIVE_RATE))
        blocked = context.permissions
        self.assertNotIn(VIEW_POSITIVE_RATE, blocked)
        self.assertIn("serum.page.list", blocked)
        self.assertEqual(blocked, sorted(set(PERMISSIONS) - {VIEW_POSITIVE_RATE, "system.page.lingxi"}))


class LoginTests(DbTestCase):
    tables = (*USER_TABLES, SysFeatureFlag, SysOperationLog, SysOperationLogItem)

    def setUp(self):
        super().setUp()
        self.db.add_all([
            SysUser(username="alice", display_name="张三", password_hash=hash_password("secret9"), openid="oid-1"),
            SysUser(username="bob", password_hash=hash_password("secret9"), status="disabled"),
        ])
        self.db.commit()

    def _login_logs(self):
        return [(log.action, log.result, log.error_message) for log in self.db.scalars(select(SysOperationLog))]

    def _yunzhijia(self, user_context):
        client = SimpleNamespace(acquire_user_context=lambda _ticket: {"data": user_context})
        return patch.object(auth_service, "YunzhijiaClient", return_value=client)

    def test_password_login_returns_token_and_marks_login(self):
        result = auth_service.login_with_password(self.db, " alice ", "secret9")
        self.assertTrue(result["accessToken"])
        user = self.db.scalar(select(SysUser).where(SysUser.username == "alice"))
        self.assertIsNotNone(user.last_login_at)
        self.assertEqual(self._login_logs(), [("auth.password_login", "success", None)])

    def test_wrong_password_and_disabled_account_are_rejected_and_logged(self):
        for username, message in (("alice", "用户名或密码错误"), ("nobody", "用户名或密码错误"), ("bob", "账号已被禁用")):
            with self.subTest(username=username):
                with self.assertRaises(HTTPException) as raised:
                    auth_service.login_with_password(self.db, username, "wrong" if username != "bob" else "secret9")
                self.assertEqual(raised.exception.status_code, 401)
                self.assertIn(message, raised.exception.detail)
                self.assertEqual(self._login_logs()[-1], ("auth.password_login", "failed", message))

    def test_yunzhijia_login_matches_bound_openid(self):
        with self._yunzhijia({"openid": "oid-1"}):
            self.assertTrue(auth_service.login_with_yunzhijia_ticket(self.db, "ticket")["accessToken"])
        with self._yunzhijia(None), self.assertRaises(HTTPException) as raised:
            auth_service.login_with_yunzhijia_ticket(self.db, "expired-ticket")
        self.assertEqual(raised.exception.status_code, 401)
        self.assertEqual(self._login_logs()[-1], ("auth.yunzhijia_login", "failed", "云之家未返回用户 openid"))

    def test_unbound_yunzhijia_account_needs_auto_provision_feature(self):
        with self._yunzhijia({"openid": "oid-new", "jobNo": "alice", "displayName": "李四"}):
            with self.assertRaises(HTTPException) as raised:
                auth_service.login_with_yunzhijia_ticket(self.db, "ticket")
            self.assertEqual(raised.exception.status_code, 403)

            self.db.add(SysFeatureFlag(code=auth_service.YUNZHIJIA_AUTO_PROVISION_FEATURE, enabled=True, visible=True, config={}))
            self.db.commit()
            auth_service.login_with_yunzhijia_ticket(self.db, "ticket")
        created = self.db.scalar(select(SysUser).where(SysUser.openid == "oid-new"))
        self.assertEqual(created.display_name, "李四")
        self.assertNotEqual(created.username, "alice")


class ProfileTests(DbTestCase):
    tables = (*USER_TABLES, SysFeatureFlag)

    def setUp(self):
        super().setUp()
        self.user = SysUser(
            username="u001",
            display_name="测试用户",
            department="研发部",
            group_name="一组",
            job_no="E001",
            openid="oid-1",
            profile_signature="hello",
            password_hash=hash_password("oldpass"),
        )
        self.db.add(self.user)
        self.db.commit()

    def test_user_info_exposes_profile_but_not_account_internals(self):
        info = auth_service.build_user_info(self.db, self.user)
        self.assertEqual((info["department"], info["groupName"], info["jobNo"]), ("研发部", "一组", "E001"))
        self.assertIn(info["avatar"], auth_service.BUILTIN_AVATARS)
        self.assertEqual(auth_service.build_user_info(self.db, self.user)["avatar"], info["avatar"])
        self.assertEqual(info["avatarSetting"], "")
        self.assertTrue(info["hasPassword"])
        self.assertNotIn("openid", info)
        self.assertNotIn("status", info)

    def test_avatar_setting_accepts_text_builtin_link_and_own_upload(self):
        self.assertEqual(auth_service.update_avatar(self.db, self.user, "text")["avatar"], "")
        builtin = auth_service.BUILTIN_AVATARS[2]
        self.assertEqual(auth_service.update_avatar(self.db, self.user, builtin)["avatar"], builtin)
        link = "https://example.com/a.gif"
        self.assertEqual(auth_service.update_avatar(self.db, self.user, f"  {link} ")["avatarSetting"], link)
        self.assertIn(auth_service.update_avatar(self.db, self.user, "")["avatar"], auth_service.BUILTIN_AVATARS)
        for bad in ("javascript:alert(1)", "/etc/passwd", f"{auth_service.AVATAR_UPLOAD_PREFIX}999_{'a' * 16}.gif"):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                auth_service.update_avatar(self.db, self.user, bad)

        with tempfile.TemporaryDirectory() as root, patch.object(
            auth_service, "get_settings", return_value=SimpleNamespace(repository_root=root, upload_max_bytes=1024)
        ):
            first = auth_service.upload_avatar(self.db, self.user, UploadFile(filename="me.gif", file=io.BytesIO(b"GIF89a")))
            first_name = first["avatar"].removeprefix(auth_service.AVATAR_UPLOAD_PREFIX)
            self.assertTrue(auth_service.avatar_file(first_name).is_file())
            with self.assertRaises(ValueError):
                auth_service.upload_avatar(self.db, self.user, UploadFile(filename="x.txt", file=io.BytesIO(b"x")))
            auth_service.update_avatar(self.db, self.user, "text")
            with self.assertRaises(NotFoundError):
                auth_service.avatar_file(first_name)

    def test_signature_is_trimmed_and_limited(self):
        result = auth_service.update_profile_signature(self.db, self.user, "  new sig  ")
        self.assertEqual(result["profileSignature"], "new sig")
        self.assertIsNone(auth_service.update_profile_signature(self.db, self.user, "  ")["profileSignature"])
        with self.assertRaisesRegex(ValueError, "255"):
            auth_service.update_profile_signature(self.db, self.user, "x" * 256)

    def test_change_password_needs_no_old_password_and_at_least_six_chars(self):
        auth_service.change_user_password(self.db, self.user, "  newpass9  ")
        self.assertTrue(verify_password("newpass9", self.db.get(SysUser, self.user.id).password_hash))
        with self.assertRaisesRegex(ValueError, "至少需要 6 位"):
            auth_service.change_user_password(self.db, self.user, "12345")


def _request(headers=None, query=None, host="10.0.0.5"):
    return SimpleNamespace(headers=headers or {}, query_params=query or {}, client=SimpleNamespace(host=host))


class ExternalCallerTests(unittest.TestCase):
    def test_unconfigured_allows_everyone(self):
        check_external_caller(_request(), "", "")

    def test_token_is_read_only_from_header(self):
        check_external_caller(_request(headers={"X-Callback-Token": "s3cret"}), "s3cret", "")
        for request in (_request(headers={"X-Callback-Token": "wrong"}), _request(query={"token": "s3cret"})):
            with self.subTest(request=request), self.assertRaises(HTTPException) as raised:
                check_external_caller(request, "s3cret", "")
            self.assertEqual(raised.exception.status_code, 401)

    def test_ip_allowlist(self):
        check_external_caller(_request(host="10.0.0.5"), "", "10.0.0.5, 10.0.0.6")
        with self.assertRaises(HTTPException) as raised:
            check_external_caller(_request(host="10.0.0.9"), "", "10.0.0.5,10.0.0.6")
        self.assertEqual(raised.exception.status_code, 403)

    def test_ip_is_checked_before_token(self):
        for token in ("s3cret", "wrong"):
            request = _request(headers={"X-Callback-Token": token}, host="10.0.0.9")
            with self.subTest(token=token), self.assertRaises(HTTPException) as raised:
                check_external_caller(request, "s3cret", "10.0.0.5")
            self.assertEqual(raised.exception.status_code, 403)


class PermissionRegistryIntegrityTests(unittest.TestCase):
    def test_every_route_permission_code_is_registered(self):
        from pathlib import Path
        import re

        from modules.registry import PERMISSION_INDEX

        registered = set(PERMISSION_INDEX)
        prefixes = {code.split(".")[0] for code in registered}
        pat = re.compile(r'["\']([a-z][a-z0-9_]*(?:\.[a-z0-9_]+){1,4})["\']')
        modules_dir = Path(__file__).resolve().parents[2] / "modules"

        unregistered: list[tuple[str, str]] = []
        for path in modules_dir.rglob("routes.py"):
            text = path.read_text(encoding="utf-8")
            for match in pat.finditer(text):
                code = match.group(1)
                if code.split(".")[0] not in prefixes:
                    continue
                if code.endswith((".py", ".md", ".json", ".xlsx", ".png", ".csv", ".txt")):
                    continue
                if code not in registered and (
                    ".page." in code
                    or code.endswith((".edit", ".view", ".delete", ".manage", ".review", ".export", ".all", ".edit_all"))
                ):
                    unregistered.append((str(path.relative_to(modules_dir)), code))

        self.assertEqual(unregistered, [])

    def test_every_orm_table_is_defined_in_vita_database_sql(self):
        from pathlib import Path
        import re

        from db.session import Base

        models_dir = Path(__file__).resolve().parents[2] / "models"
        for py in models_dir.glob("*.py"):
            if py.stem != "__init__":
                __import__(f"models.{py.stem}")

        sql_path = Path(__file__).resolve().parents[3] / "docs" / "vita-database.sql"
        sql_text = sql_path.read_text(encoding="utf-8")
        sql_tables = set(
            re.findall(r"CREATE\s+TABLE\s+(?:IF\s+NOT\s+EXISTS\s+)?`?([a-zA-Z0-9_]+)`?", sql_text, re.I)
        )
        # 测试文件可以注册临时 ORM 表（例如审计测试表），这里只核对 models/ 下的生产模型。
        model_tables = {
            mapper.local_table.name
            for mapper in Base.registry.mappers
            if mapper.class_.__module__.startswith("models.")
        }
        missing_in_sql = sorted(model_tables - sql_tables)
        self.assertEqual(missing_in_sql, [])

    def test_bundle_rejects_forbidden_personal_only_codes(self):
        from modules.registry import BUNDLE_FORBIDDEN_CODES
        from modules.system import service as system_service

        self.assertEqual(
            BUNDLE_FORBIDDEN_CODES,
            frozenset({
                "molecular.total_admin",
                "molecular.library.closed_types.view",
                "molecular.library.closed_types.edit",
                "discovery.synthesis_progress.view_positive_rate",
            }),
        )
        for forbidden_code in sorted(BUNDLE_FORBIDDEN_CODES):
            with self.subTest(code=forbidden_code), self.assertRaises(ValueError):
                system_service.save_permission_bundle(
                    None,
                    {
                        "code": "pkg_test_forbidden",
                        "name": "测试包",
                        "module": "molecular",
                        "status": "active",
                        "permission_codes": ["molecular.page.library", forbidden_code],
                    },
                )

    def test_personal_override_requires_superuser_for_forbidden_codes_and_superuser_targets(self):
        from core.errors import ForbiddenError
        from models.system import SysUser, SysUserPermissionOverride
        from modules.system import service as system_service
        from tests.support import DbTestCase

        class _OverrideGuardCase(DbTestCase):
            tables = (SysUser, SysUserPermissionOverride)

        case = _OverrideGuardCase()
        case.setUp()
        try:
            super_actor = SysUser(username="root", password_hash="x", is_superuser=True, status="active")
            normal_actor = SysUser(username="sysadmin", password_hash="x", is_superuser=False, status="active")
            target = SysUser(username="target", password_hash="x", is_superuser=False, status="active")
            case.db.add_all([super_actor, normal_actor, target])
            case.db.commit()

            with self.assertRaises(ForbiddenError):
                system_service.save_user_permission_overrides(
                    case.db,
                    target.id,
                    {"allow_codes": ["molecular.total_admin"], "deny_codes": []},
                    actor=normal_actor,
                )
            with self.assertRaises(ForbiddenError):
                system_service.save_user_permission_overrides(
                    case.db,
                    super_actor.id,
                    {"allow_codes": ["serum.page.list"], "deny_codes": []},
                    actor=normal_actor,
                )
            system_service.save_user_permission_overrides(
                case.db,
                target.id,
                {"allow_codes": ["molecular.total_admin", "serum.page.list"], "deny_codes": [], "reason": "特批"},
                actor=super_actor,
            )
            # 普通权限管理员在不触碰高敏特批码原状态时仍可调整普通个人覆盖
            system_service.save_user_permission_overrides(
                case.db,
                target.id,
                {"allow_codes": ["molecular.total_admin"], "deny_codes": [], "reason": "微调普通码"},
                actor=normal_actor,
            )
            with self.assertRaises(ForbiddenError):
                system_service.save_user_permission_overrides(
                    case.db,
                    target.id,
                    {"allow_codes": [], "deny_codes": []},
                    actor=normal_actor,
                )
        finally:
            case.tearDown()


