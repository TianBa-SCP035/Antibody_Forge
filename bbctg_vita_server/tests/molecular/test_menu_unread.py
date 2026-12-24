"""分子与细胞菜单未读：只给该模块管理人和总管理，打开列表不清。"""

import unittest
from datetime import date, datetime
from unittest.mock import patch

from fastapi import HTTPException
from sqlalchemy import event, func, select, update

from core.errors import ForbiddenError
from models.molecular_cell import (
    MolecularCellCheckoutRequest,
    MolecularGroupAFile,
    MolecularGroupAOrder,
    MolecularGroupBOrder,
    MolecularLibraryInbound,
    MolecularLibraryInboundImage,
    MolecularLnpOrder,
    MolecularLnpWeekly,
    MolecularMenuPending,
    MolecularMenuView,
    MolecularMrnaCheckout,
    MolecularMrnaStock,
    MolecularReferenceDrug,
)
from modules.molecular_cell.library_orders.inbound import library_batch_image_key
from modules.auth.permissions import UserContext
from modules.molecular_cell.group_a import routes as group_a
from modules.molecular_cell.group_b import routes as group_b
from modules.molecular_cell.menu_unread import service
from modules.molecular_cell.module_manage import require_module_manage
from modules.molecular_cell.reference_drug import routes as reference_drug
from modules.system.audit_session import _is_excluded
from support import DbTestCase

PAGE = {
    "primer": "molecular.page.primer",
    "library": "molecular.page.library",
    "group_a": "molecular.page.group_a",
    "group_b": "molecular.page.group_b",
    "cell_checkout": "molecular.cell_checkout.view",
    "lnp_order": "molecular.page.lnp_order",
    "lnp_weekly": "molecular.page.lnp_weekly",
}
MANAGE = {
    "primer": "molecular.primer.manage",
    "library": "molecular.library.manage",
    "group_a": "molecular.group_a.manage",
    "group_b": "molecular.group_b.manage",
    "cell_checkout": "molecular.cell_checkout.manage",
    "lnp_order": "molecular.lnp_order.manage",
    "lnp_weekly": "molecular.lnp_weekly.manage",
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


class BatchUnreadTests(DbTestCase):
    tables = (MolecularMenuPending, MolecularGroupAOrder, MolecularGroupAFile, MolecularGroupBOrder, MolecularReferenceDrug)

    def test_batch_save_rolls_back_on_unread_failure_and_retries_in_one_commit(self):
        def fail_unread_flush(db, _context, _instances):
            if any(isinstance(row, MolecularMenuPending) for row in db.dirty):
                raise RuntimeError("清未读失败")

        for module, routes, save, model, field in (
            ("group_a", group_a, group_a.batch_save_orders, MolecularGroupAOrder, "start_date"),
            ("group_b", group_b, group_b.batch_save_orders, MolecularGroupBOrder, "start_date"),
            ("reference_drug", reference_drug, reference_drug.batch_save_rows, MolecularReferenceDrug, "synthesis_started_at"),
        ):
            with self.subTest(module=module):
                row_id = routes.service.save(self.db, {})["id"]
                context = user(1, "测试", [routes.MANAGE_PERMISSION])
                extra = {"current_user": context} if module == "reference_drug" else {}
                data = routes.BatchSaveRequest(items=[{
                    "id": row_id, field: "2026-12-01", "_expected": {field: None},
                }])
                pending = select(MolecularMenuPending).filter_by(module_key=module, entity_id=row_id)
                event.listen(self.db, "before_flush", fail_unread_flush)
                try:
                    with self.assertRaisesRegex(RuntimeError, "清未读失败"):
                        save(data, db=self.db, context=context, **extra)
                finally:
                    event.remove(self.db, "before_flush", fail_unread_flush)
                    self.db.rollback()
                self.assertIsNone(getattr(self.db.get(model, row_id), field))
                self.assertIsNone(self.db.scalar(pending).cleared_at)

                with patch.object(self.db, "commit", wraps=self.db.commit) as commit:
                    save(data, db=self.db, context=context, **extra)
                commit.assert_called_once()
                self.db.expire_all()
                self.assertIsNotNone(getattr(self.db.get(model, row_id), field))
                self.assertIsNotNone(self.db.scalar(pending).cleared_at)


class MenuUnreadTests(DbTestCase):
    tables = (
        MolecularMenuView,
        MolecularMenuPending,
        MolecularLnpWeekly,
        MolecularLnpOrder,
        MolecularLibraryInbound,
        MolecularLibraryInboundImage,
        MolecularCellCheckoutRequest,
        MolecularMrnaStock,
        MolecularMrnaCheckout,
    )

    def test_pending_rows_are_not_audited(self):
        seen = datetime(2026, 12, 9, 12, 0, 0)
        self.assertTrue(_is_excluded(MolecularMenuView(user_id=1, module_key="library", viewed_at=seen)))
        self.assertTrue(_is_excluded(MolecularMenuPending(
            module_key="library", kind="order", entity_id=1, created_at=seen,
        )))

    def test_editor_sees_nothing_and_history_without_a_row_is_zero(self):
        editor = user(3, "编辑", ["molecular.page.group_a", "molecular.group_a.edit"])
        self.assertEqual(service.counts(self.db, editor), {})
        self.assertEqual(service.counts(self.db, manager("group_a")), {})

    def test_cancelled_pages_do_not_show_unread(self):
        for key in ("primer", "library", "transfection", "detection_synthesis", "mrna_library"):
            service.remember_new(self.db, key, 11)
        service.remember_new(self.db, "group_b", 12)
        self.db.commit()
        yang = user(42, "不是这个显示名", [
            PAGE["primer"], PAGE["library"], PAGE["group_b"],
            "molecular.page.transfection", "molecular.page.detection_synthesis",
            "molecular.page.mrna_library", "molecular.total_admin",
        ])
        self.assertEqual(service.counts(self.db, yang), {"group_b": 1})
        self.assertEqual(service.mark_viewed(self.db, manager("primer"), "primer"), {})

    def test_only_module_manager_and_yang_see_new_orders(self):
        service.remember_new(self.db, "group_a", 11)
        service.remember_new(self.db, "group_b", 12)
        self.db.commit()
        group_a = manager("group_a")
        self.assertEqual(service.counts(self.db, group_a), {"group_a": 1})
        yang = user(42, "不是这个显示名", [PAGE["group_a"], PAGE["group_b"], "molecular.total_admin"])
        self.assertEqual(service.counts(self.db, yang), {"group_a": 1, "group_b": 1})
        boss = user(1, "周科钢", [PAGE["group_a"]], superuser=True)
        self.assertNotIn("group_a", service.counts(self.db, boss))

    def test_opening_the_list_does_not_clear(self):
        service.remember_new(self.db, "group_a", 11)
        self.db.commit()
        viewer = manager("group_a")
        self.assertEqual(service.mark_viewed(self.db, viewer, "group_a"), {"group_a": 1})
        self.assertEqual(service.counts(self.db, viewer), {"group_a": 1})
        stranger = user(9, "外人", [])
        with self.assertRaises(ForbiddenError):
            service.mark_viewed(self.db, stranger, "group_a")

    def test_grouped_badges_keep_menu_kind_and_scope_in_one_query(self):
        for key in ("primer", "group_a", "group_b"):
            service.remember_new(self.db, key, 1)
        service.remember_new(self.db, "group_a", 2, kind="cell")
        service.remember_new(self.db, "library", 1, scope_key="plate_single_cell")
        service.remember_new(self.db, "library", 2, scope_key="pooled_bcr")
        service.remember_new(self.db, "cell_checkout", 1, kind="cell")
        service.remember_new(self.db, "cell_checkout", 1, kind="mrna")
        self.db.commit()
        viewer = user(2, "管理人", [
            PAGE["primer"], MANAGE["primer"], PAGE["group_a"], MANAGE["group_a"],
            PAGE["group_b"], PAGE["library"], MANAGE["library"],
            "molecular.library.type.plate_single_cell", MANAGE["cell_checkout"],
        ])
        statements = []

        def record(execution):
            if execution.is_select:
                statements.append(execution.statement)

        event.listen(self.db, "do_orm_execute", record)
        try:
            self.assertEqual(service.counts(self.db, viewer), {
                "group_a": 1, "cell_checkout": 1,
            })
        finally:
            event.remove(self.db, "do_orm_execute", record)
        self.assertGreaterEqual(len(statements), 1)

    def test_holder_menus_do_not_depend_on_legacy_page_codes(self):
        service.remember_new(self.db, "cell_checkout", 9, kind="cell")
        service.remember_new(self.db, "cell_checkout", 9, kind="mrna")
        service.remember_new(self.db, "library_inbound", 9)
        self.db.commit()
        inbound = user(1, "入库", ["molecular.library_inbound.manage"])
        checkout = user(2, "出库", [MANAGE["cell_checkout"]])
        reviewer = user(3, "审核", ["molecular.mrna.checkout.review"])
        legacy = user(4, "旧页面", [PAGE["library"], "molecular.page.cell_checkout"])
        total = user(5, "总管理", ["molecular.total_admin"])
        self.assertEqual(service.mark_viewed(self.db, inbound, "library_inbound"), {"library_inbound": 1})
        self.assertEqual(service.mark_viewed(self.db, checkout, "cell_checkout"), {"cell_checkout": 1})
        self.assertEqual(service.mark_viewed(self.db, reviewer, "cell_checkout"), {})
        self.assertEqual(service.counts(self.db, total), {"library_inbound": 1, "cell_checkout": 2})
        reader = user(6, "查看", ["molecular.library_inbound.view", "molecular.mrna.checkout.view"])
        admin = user(7, "超管", list(MANAGE.values()), superuser=True)
        for key in ("library_inbound", "cell_checkout"):
            self.assertEqual(service.mark_viewed(self.db, reader, key), {})
            self.assertEqual(service.mark_viewed(self.db, admin, key), {})
            with self.assertRaises(ForbiddenError):
                service.mark_viewed(self.db, legacy, key)

    def test_one_action_clears_only_that_module_for_every_manager(self):
        service.remember_new(self.db, "group_a", 7)
        service.remember_new(self.db, "group_b", 7)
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

    def test_repeated_marker_and_scope_sync_before_flush(self):
        service.remember_new(self.db, "library", 7, scope_key="pooled_bcr")
        service.remember_new(self.db, "library", 7, scope_key="pooled_bcr")
        service.sync_scope(self.db, "library", 7, "plate_single_cell")
        self.db.commit()
        keeper = manager("group_a")
        service.remember_new(self.db, "group_a", 7)
        self.db.commit()
        self.assertEqual(service.counts(self.db, keeper), {"group_a": 1})
        service.forget_now(self.db, "group_a", [7, 7])
        service.remember_new(self.db, "group_a", 7)
        self.db.commit()
        self.assertEqual(service.counts(self.db, keeper), {})

    def test_library_scope_and_checkout_kind_and_weekly_confirmed_only(self):
        service.remember_new(self.db, "library", 1, scope_key="plate_single_cell")
        service.remember_new(self.db, "library", 2, scope_key="pooled_bcr")
        service.remember_new(self.db, "cell_checkout", 5, kind="cell")
        service.remember_new(self.db, "cell_checkout", 5, kind="mrna")
        pending = MolecularLnpWeekly(source_key="w1", week_start=date(2026, 12, 7), status="待确认")
        done = MolecularLnpWeekly(source_key="w2", week_start=date(2026, 12, 7), status="已确认")
        exported = MolecularLnpWeekly(
            source_key="w3", week_start=date(2026, 12, 7), status="已确认", exported_on=date(2026, 12, 8),
        )
        self.db.add_all([pending, done, exported])
        self.db.flush()
        service.remember_new(self.db, "lnp_weekly", pending.id)
        service.remember_new(self.db, "lnp_weekly", done.id)
        service.remember_new(self.db, "lnp_weekly", exported.id)
        self.db.commit()

        plate = user(1, "石兆斌", [PAGE["library"], MANAGE["library"], "molecular.library.type.plate_single_cell"])
        self.assertEqual(service.counts(self.db, plate), {})

        checkout = manager("cell_checkout")
        self.assertEqual(service.counts(self.db, checkout), {"cell_checkout": 1})
        both = user(4, "李春兰", [
            PAGE["cell_checkout"],
            MANAGE["cell_checkout"],
            "molecular.mrna.checkout.review",
        ])
        self.assertEqual(service.counts(self.db, both)["cell_checkout"], 2)
        service.forget_now(self.db, "cell_checkout", [5], kind="cell")
        self.assertEqual(service.counts(self.db, checkout), {})
        self.assertEqual(service.counts(self.db, both), {"cell_checkout": 1})

        weekly = manager("lnp_weekly", name="石兆斌")
        self.assertEqual(service.counts(self.db, weekly)["lnp_weekly"], 1)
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
        self.assertEqual(service.counts(self.db, sun), {})
        shi = user(1, "石兆斌", [PAGE["library"], MANAGE["library"]])
        self.assertNotIn("library", service.counts(self.db, shi))
        editor = user(3, "编辑", [
            PAGE["library"],
            "molecular.library.edit",
            "molecular.library.type.plate_single_cell",
            "molecular.library.type.phage_display",
        ])
        self.assertNotIn("library", service.counts(self.db, editor))

    def test_library_inbound_unread_counts_one_per_batch(self):
        keeper = user(1, "石兆斌", [
            PAGE["library"],
            MANAGE["library"],
            "molecular.library_inbound.manage",
        ])

        def inbound(order_id, batch_key, code):
            row = MolecularLibraryInbound(
                order_id=order_id,
                library_code=code,
                batch_key=batch_key,
                inbound_on=date(2026, 12, 10),
            )
            self.db.add(row)
            self.db.flush()
            return row

        same_a = inbound(1, "IB-261210-FEF62D", "C1277")
        same_b = inbound(2, "IB-261210-FEF62D", "C1275")
        service.remember_new(self.db, "library_inbound", same_a.id, scope_key="pooled_bcr")
        service.remember_new(self.db, "library_inbound", same_b.id, scope_key="pooled_barcode")
        service.remember_new(self.db, "library", 1, scope_key="plate_single_cell")
        service.remember_new(self.db, "library", 2, scope_key="pooled_bcr")
        self.db.commit()

        counts = service.counts(self.db, keeper)
        self.assertEqual(counts["library_inbound"], 1)
        self.assertNotIn("library", counts)
        self.assertEqual(self._open_inbound_rows(), 2)

        other = inbound(3, "IB-261211-AAAAAA", "C1278")
        service.remember_new(self.db, "library_inbound", other.id, scope_key="pooled_bcr")
        self.db.commit()
        counts = service.counts(self.db, keeper)
        self.assertEqual(counts["library_inbound"], 2)
        self.assertNotIn("library", counts)

        blank_a = inbound(4, "", "C1279")
        blank_b = inbound(5, "", "C1280")
        service.remember_new(self.db, "library_inbound", blank_a.id)
        service.remember_new(self.db, "library_inbound", blank_b.id)
        self.db.commit()
        self.assertEqual(service.counts(self.db, keeper)["library_inbound"], 4)

        # ORM 写入会去掉首尾空格，直接模拟历史库里的两个纯空格批次。
        self.db.execute(update(MolecularLibraryInbound).where(
            MolecularLibraryInbound.id.in_([blank_a.id, blank_b.id]),
        ).values(batch_key="   "))
        self.db.commit()
        self.assertEqual(service.counts(self.db, keeper)["library_inbound"], 4)

        service.forget_now(self.db, "library_inbound", [same_a.id])
        self.assertEqual(service.counts(self.db, keeper)["library_inbound"], 4)
        self.assertNotIn("library", service.counts(self.db, keeper))
        service.forget_now(self.db, "library_inbound", [same_b.id])
        self.assertEqual(service.counts(self.db, keeper)["library_inbound"], 3)
        self.assertEqual(self._open_inbound_rows(), 3)
        self.assertEqual(
            self.db.scalar(select(func.count()).select_from(MolecularMenuPending).where(
                MolecularMenuPending.module_key == "library_inbound",
            )),
            5,
        )

    def test_inbound_unread_ignores_library_type_scope_and_missing_rows_count_separately(self):
        keeper = user(1, "管理人", [
            PAGE["library"], "molecular.library_inbound.manage", "molecular.library.type.plate_single_cell",
        ])
        for row_id, scope in ((1, "plate_single_cell"), (2, "pooled_bcr")):
            self.db.add(MolecularLibraryInbound(id=row_id, order_id=row_id, batch_key="shared"))
            service.remember_new(self.db, "library_inbound", row_id, scope_key=scope)
        for row_id in (3, 4):
            service.remember_new(self.db, "library_inbound", row_id, scope_key="plate_single_cell")
        service.remember_new(self.db, "library_inbound", 5, scope_key="pooled_bcr")
        self.db.commit()
        self.assertEqual(service.counts(self.db, keeper), {"library_inbound": 4})
        service.forget_now(self.db, "library_inbound", [1])
        self.assertEqual(service.counts(self.db, keeper), {"library_inbound": 4})
        service.forget_now(self.db, "library_inbound", [2])
        self.assertEqual(service.counts(self.db, keeper), {"library_inbound": 3})

    def test_inbound_library_batch_images_hide_unread_until_the_batch_is_done(self):
        keeper = user(1, "石兆斌", [
            PAGE["library"], MANAGE["library"], "molecular.library_inbound.manage",
        ])

        def inbound(order_id, batch_key, library_batch_no):
            row = MolecularLibraryInbound(
                order_id=order_id,
                library_code=f"C{order_id}",
                batch_key=batch_key,
                library_batch_no=library_batch_no,
                inbound_on=date(2026, 12, 14),
            )
            self.db.add(row)
            self.db.flush()
            return row

        imaged_a = inbound(1, "IB-261214-FE1372", "20261214")
        imaged_b = inbound(2, "IB-261214-FE1372", "20261214")
        waiting = inbound(3, "IB-261214-FE1372", "261299")
        other = inbound(4, "IB-261210-FEF62D", "261211")
        for row in (imaged_a, imaged_b, waiting, other):
            service.remember_new(self.db, "library_inbound", row.id, scope_key="pooled_bcr")
        self.db.add(MolecularLibraryInboundImage(
            batch_key=library_batch_image_key("IB-261214-FE1372", "20261214"),
            original_name="lb.png",
            storage_path="/library_inbound/lb.png",
            byte_size=12,
            sha256="a" * 64,
        ))
        self.db.commit()
        self.assertEqual(service.counts(self.db, keeper)["library_inbound"], 2)
        self.assertEqual(self._open_inbound_rows(), 4)

        service.forget_now(self.db, "library_inbound", [waiting.id])
        self.assertEqual(service.counts(self.db, keeper)["library_inbound"], 1)

        service.forget_now(self.db, "library_inbound", [imaged_a.id, imaged_b.id])
        image = self.db.scalar(select(MolecularLibraryInboundImage))
        self.db.delete(image)
        self.db.commit()
        self.assertEqual(service.counts(self.db, keeper)["library_inbound"], 1)
        self.assertIsNotNone(self.db.scalar(
            select(MolecularMenuPending.cleared_at).filter_by(
                module_key="library_inbound", entity_id=imaged_a.id,
            )
        ))

    def test_checkout_unread_needs_cell_approval_and_batch_qc_mrna_only_approval(self):
        checkout = manager("cell_checkout")
        both = user(4, "李春兰", [
            PAGE["cell_checkout"], MANAGE["cell_checkout"], "molecular.mrna.checkout.review",
        ])
        pending = MolecularCellCheckoutRequest(request_no="CKO-1", status="待审核", item_count=1)
        approved = MolecularCellCheckoutRequest(request_no="CKO-2", status="已通过", item_count=1)
        done = MolecularCellCheckoutRequest(
            request_no="CKO-3", status="已通过", item_count=1,
            qc_images=[{"file": "299298f96c903d33.jpg", "name": "qc.jpg"}],
        )
        imaged = MolecularCellCheckoutRequest(
            request_no="CKO-4", status="待审核", item_count=1,
            qc_images=[{"file": "aaaaaaaaaaaaaaaa.jpg", "name": "qc.jpg"}],
        )
        self.db.add_all([pending, approved, done, imaged])
        stock = MolecularMrnaStock(target_name="T", batch_no="B1")
        self.db.add(stock)
        self.db.flush()
        mrna_pending = MolecularMrnaCheckout(
            request_no="MCK-1", stock_id=stock.id, quantity="1", status="待审核",
        )
        mrna_done = MolecularMrnaCheckout(
            request_no="MCK-2", stock_id=stock.id, quantity="1", status="已通过",
        )
        self.db.add_all([mrna_pending, mrna_done])
        self.db.flush()
        for row in (pending, approved, done, imaged):
            service.remember_new(self.db, "cell_checkout", row.id, kind="cell")
        service.remember_new(self.db, "cell_checkout", mrna_pending.id, kind="mrna")
        service.remember_new(self.db, "cell_checkout", mrna_done.id, kind="mrna")
        self.db.commit()
        self.assertEqual(service.counts(self.db, checkout), {"cell_checkout": 3})
        self.assertEqual(service.counts(self.db, both)["cell_checkout"], 4)

    def test_lnp_order_unread_clears_on_build_or_plasmid_linear_start(self):
        keeper = manager("lnp_order")
        fresh = MolecularLnpOrder(lnp_order_id="LNP-1", status="未开始")
        built = MolecularLnpOrder(
            lnp_order_id="LNP-2", status="构建中", build_started_on=date(2026, 12, 19),
        )
        plasmid = MolecularLnpOrder(lnp_order_id="LNP-3", status="有质粒")
        plasmid_started = MolecularLnpOrder(
            lnp_order_id="LNP-4", status="线性中", linear_started_on=date(2026, 12, 19),
        )
        skipped_build = MolecularLnpOrder(
            lnp_order_id="LNP-5", status="线性中", linear_started_on=date(2026, 12, 19),
        )
        self.db.add_all([fresh, built, plasmid, plasmid_started, skipped_build])
        self.db.flush()
        service.remember_new(self.db, "lnp_order", fresh.id)
        service.remember_new(self.db, "lnp_order", built.id)
        service.remember_new(self.db, "lnp_order", plasmid.id, scope_key="plasmid")
        service.remember_new(self.db, "lnp_order", plasmid_started.id, scope_key="plasmid")
        service.remember_new(self.db, "lnp_order", skipped_build.id)
        service.remember_new(self.db, "mrna_library", 9)
        self.db.commit()
        self.assertEqual(service.counts(self.db, keeper), {"lnp_order": 3})

        from modules.molecular_cell.lnp import order_service

        order_service.stamp(self.db, {"id": skipped_build.id, "action": "build_start"})
        self.assertEqual(service.counts(self.db, keeper).get("lnp_order"), 2)
        order_service.stamp(self.db, {"id": fresh.id, "action": "build_start"})
        self.assertEqual(service.counts(self.db, keeper).get("lnp_order"), 1)
        order_service.stamp(self.db, {"id": plasmid.id, "action": "build_start"})
        self.assertEqual(service.counts(self.db, keeper).get("lnp_order"), 1)
        order_service.stamp(self.db, {"id": plasmid.id, "action": "build_finish"})
        order_service.stamp(self.db, {"id": plasmid.id, "action": "linear_start"})
        self.assertNotIn("lnp_order", service.counts(self.db, keeper))

    def _open_inbound_rows(self):
        return self.db.scalar(
            select(func.count()).select_from(MolecularMenuPending).where(
                MolecularMenuPending.module_key == "library_inbound",
                MolecularMenuPending.cleared_at.is_(None),
            )
        )

    def test_require_manage_rejects_editor_and_superuser(self):
        editor = user(3, "编辑", ["molecular.primer.edit"])
        boss = user(1, "周科钢", ["molecular.primer.manage"], superuser=True)
        keeper = manager("primer")
        yang = user(42, "杨静", ["molecular.total_admin"])
        for actor in (editor, boss):
            with self.assertRaises(HTTPException) as caught:
                require_module_manage(actor, "primer")
            self.assertEqual(caught.exception.status_code, 403)
        require_module_manage(keeper, "primer")
        require_module_manage(yang, "group_b")


if __name__ == "__main__":
    unittest.main()
