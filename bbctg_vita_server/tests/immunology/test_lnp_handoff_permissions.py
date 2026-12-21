"""只执行中转路由的权限依赖，不调用业务服务。"""

import unittest

from fastapi import HTTPException

from modules.auth.permissions import PermissionRequirement, UserContext
from modules.immunology.serum.lnp_handoff_routes import router
from modules.registry import PERMISSIONS

PAGE = "serum.page.detail"
EDIT = "serum.lnp_handoff.edit"


class HandoffPermissionTests(unittest.TestCase):
    def check_access(self, path, codes, *, superuser=False):
        user = UserContext(id=1, username="tester", display_name="测试员", roles=[],
                           permissions=list(codes), is_superuser=superuser)
        route = next(route for route in router.routes if route.path == path)
        for dep in route.dependencies:
            if isinstance(dep.dependency, PermissionRequirement):
                dep.dependency(user)

    def test_edit_action_belongs_to_detail(self):
        self.assertEqual(PERMISSIONS[EDIT].type, "action")
        self.assertEqual(PERMISSIONS[EDIT].parent_code, PAGE)

    def test_list_and_export_only_need_detail(self):
        for path in ("/list", "/export"):
            with self.subTest(path=path):
                self.check_access(path, [PAGE])
                with self.assertRaises(HTTPException) as error:
                    self.check_access(path, [EDIT])
                self.assertEqual(error.exception.status_code, 403)

    def test_manual_and_confirm_require_page_and_allowed_edit_code(self):
        for path in ("/manual", "/confirm", "/remark", "/delete", "/restore"):
            for allowed in (
                [PAGE, EDIT],
                [PAGE, "serum.project.edit"],
                [PAGE, "serum.project.edit_all"],
            ):
                with self.subTest(path=path, allowed=allowed):
                    self.check_access(path, allowed)
            self.check_access(path, [], superuser=True)
            for denied in (
                [PAGE],
                [EDIT],
                ["serum.project.edit"],
                ["serum.project.edit_all"],
                [PAGE, "serum.titer.edit"],
            ):
                with self.subTest(path=path, denied=denied):
                    with self.assertRaises(HTTPException) as error:
                        self.check_access(path, denied)
                    self.assertEqual(error.exception.status_code, 403)
