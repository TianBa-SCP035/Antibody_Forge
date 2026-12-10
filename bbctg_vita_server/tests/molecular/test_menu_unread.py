"""分子与细胞菜单未读：只给该模块管理人和总管理，打开列表不清。"""

import unittest
from datetime import date, datetime

from fastapi import HTTPException

from core.errors import ForbiddenError

from models.molecular_cell import MolecularLnpWeekly, MolecularMenuPending, MolecularMenuView
from modules.auth.permissions import UserContext
from modules.molecular_cell.menu_unread import service
from modules.molecular_cell.module_manage import require_module_manage
from modules.system.audit_session import _is_excluded
from support import DbTestCase

PAGE = {
    "primer": "molecular.page.primer",
    "library": "molecular.page.library",
    "group_a": "molecular.page.group_a",
    "group_b": "molecular.page.group_b",
    "cell_checkout": "molecular.page.cell_checkout",
    "lnp_weekly": "molecular.page.lnp_weekly",
}
MANAGE = {
    "primer": "molecular.primer.manage",
    "library": "molecular.library.manage",
    "group_a": "molecular.group_a.manage",
    "group_b": "molecular.group_b.manage",
    "cell_checkout": "molecular.cell_checkout.manage",
    "lnp_weekly": "molecular.lnp.manage",
}


def user(uid, name, permissions, *, superuser=False, job_no=None):
    return UserContext(
        id=uid,
        username=f"u{uid}",
        display_name=name,
        roles=[],
        permissions=list(permissions),
        is_superuser=superuser,
        job_no=job_no,
    )


def manager(module, uid=1, name="石兆斌"):
    return user(uid, name, [PAGE[module], MANAGE[module]])


class MenuUnreadTests(DbTestCase):
    tables = (MolecularMenuView, MolecularMenuPending, MolecularLnpWeekly)

    def test_pending_rows_are_not_audited(self):
        seen = datetime(2026, 12, 9, 12, 0, 0)
        self.assertTrue(_is_excluded(MolecularMenuView(user_id=1, module_key="library", viewed_at=seen)))
        self.assertTrue(_is_excluded(MolecularMenuPending(
            module_key="library", kind="order", entity_id=1, created_at=seen,
        )))

    def test_editor_sees_nothing_and_history_without_a_row_is_zero(self):
        editor = user(3, "编辑", ["molecular.page.primer", "molecular.primer.edit"])
        self.assertEqual(service.counts(self.db, editor), {})
        self.assertEqual(service.counts(self.db, manager("primer")), {})

    def test_only_module_manager_and_yang_see_new_orders(self):
        service.remember_new(self.db, "primer", 11)
        service.remember_new(self.db, "group_b", 12)
        self.db.commit()
        primer = manager("primer")
        self.assertEqual(service.counts(self.db, primer), {"primer": 1})
        yang = user(42, "不是这个显示名", [PAGE["primer"], PAGE["group_b"]], job_no="BJ1404")
        self.assertEqual(service.counts(self.db, yang), {"primer": 1, "group_b": 1})
        boss = user(1, "周科钢", [PAGE["primer"]], superuser=True)
        self.assertNotIn("primer", service.counts(self.db, boss))

    def test_opening_the_list_does_not_clear(self):
        service.remember_new(self.db, "primer", 11)
        self.db.commit()
        viewer = manager("primer")
        self.assertEqual(service.mark_viewed(self.db, viewer, "primer"), {"primer": 1})
        self.assertEqual(service.counts(self.db, viewer), {"primer": 1})
        stranger = user(9, "外人", [])
        with self.assertRaises(ForbiddenError):
            service.mark_viewed(self.db, stranger, "primer")

    def test_one_action_clears_only_that_module_for_every_manager(self):
        service.remember_new(self.db, "group_a", 7)
        service.remember_new(self.db, "group_b", 8)
        self.db.commit()
        first = manager("group_a", 1, "王雅洁")
        second = manager("group_a", 2, "另一位")
        other = manager("group_b", 3, "王雅洁")
        self.assertEqual(service.counts(self.db, first)["group_a"], 1)
        self.assertEqual(service.counts(self.db, second)["group_a"], 1)
        service.forget_now(self.db, "group_a", [7])
        self.assertNotIn("group_a", service.counts(self.db, first))
        self.assertNotIn("group_a", service.counts(self.db, second))
        self.assertEqual(service.counts(self.db, other), {"group_b": 1})

    def test_library_scope_and_checkout_kind_and_weekly_confirmed_only(self):
        service.remember_new(self.db, "library", 1, scope_key="plate_single_cell")
        service.remember_new(self.db, "library", 2, scope_key="pooled_bcr")
        service.remember_new(self.db, "cell_checkout", 5, kind="cell")
        service.remember_new(self.db, "cell_checkout", 5, kind="mrna")
        pending = MolecularLnpWeekly(source_key="w1", week_start=date(2026, 12, 7), status="待确认")
        done = MolecularLnpWeekly(source_key="w2", week_start=date(2026, 12, 7), status="已确认")
        self.db.add_all([pending, done])
        self.db.flush()
        service.remember_new(self.db, "lnp_weekly", pending.id)
        service.remember_new(self.db, "lnp_weekly", done.id)
        self.db.commit()

        plate = user(1, "石兆斌", [PAGE["library"], MANAGE["library"], "molecular.library.type.plate_single_cell"])
        self.assertEqual(service.counts(self.db, plate), {"library": 1})

        checkout = manager("cell_checkout")
        self.assertEqual(service.counts(self.db, checkout), {"cell_checkout": 1})
        both = user(4, "李春兰", [
            PAGE["cell_checkout"],
            MANAGE["cell_checkout"],
            "molecular.mrna.checkout.review",
        ])
        self.assertEqual(service.counts(self.db, both)["cell_checkout"], 2)

        weekly = manager("lnp_weekly", name="石兆斌")
        self.assertEqual(service.counts(self.db, weekly)["lnp_weekly"], 2)
        liang = manager("lnp_weekly", uid=8, name="梁晓东")
        self.assertEqual(service.counts(self.db, liang)["lnp_weekly"], 1)

    def test_phage_manage_type_unread_ignores_other_visible_types(self):
        service.remember_new(self.db, "library", 1, scope_key="plate_single_cell")
        service.remember_new(self.db, "library", 2, scope_key="phage_display")
        self.db.commit()
        sun = user(7, "孙静怡", [
            PAGE["library"],
            "molecular.library.edit",
            "molecular.library.type.plate_single_cell",
            "molecular.library.type.phage_display",
            "molecular.library.manage_type.phage_display",
        ])
        self.assertEqual(service.counts(self.db, sun), {"library": 1})
        shi = user(1, "石兆斌", [PAGE["library"], MANAGE["library"]])
        self.assertEqual(service.counts(self.db, shi)["library"], 2)
        editor = user(3, "编辑", [
            PAGE["library"],
            "molecular.library.edit",
            "molecular.library.type.plate_single_cell",
            "molecular.library.type.phage_display",
        ])
        self.assertNotIn("library", service.counts(self.db, editor))

    def test_require_manage_rejects_editor_and_superuser(self):
        editor = user(3, "编辑", ["molecular.primer.edit"])
        boss = user(1, "周科钢", ["molecular.primer.manage"], superuser=True)
        keeper = manager("primer")
        yang = user(42, "杨静", [], job_no="BJ1404")
        for actor in (editor, boss):
            with self.assertRaises(HTTPException) as caught:
                require_module_manage(actor, "primer")
            self.assertEqual(caught.exception.status_code, 403)
        require_module_manage(keeper, "primer")
        require_module_manage(yang, "group_b")


if __name__ == "__main__":
    unittest.main()
