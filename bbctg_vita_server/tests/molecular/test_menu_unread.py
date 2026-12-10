"""分子与细胞菜单未读：没打开过是 0，只数上次打开之后新建的单。"""

import unittest
from datetime import date, datetime
from unittest.mock import patch

from core.errors import ForbiddenError, NotFoundError
from models.molecular_cell import (
    MolecularCellCheckoutRequest,
    MolecularDetectionOrder,
    MolecularGroupAOrder,
    MolecularGroupBOrder,
    MolecularLibraryInbound,
    MolecularLibraryOrder,
    MolecularLnpOrder,
    MolecularLnpWeekly,
    MolecularMenuView,
    MolecularMrnaCheckout,
    MolecularMrnaStock,
    MolecularPrimerIndexCatalog,
    MolecularReferenceDrug,
    MolecularTransfectionOrder,
)
from modules.auth.permissions import UserContext
from modules.molecular_cell.menu_unread import service
from modules.system.audit_session import _is_excluded
from support import DbTestCase

SEEN = datetime(2026, 12, 9, 12, 0, 0)
OLD = datetime(2026, 12, 1, 8, 0, 0)
NEW = datetime(2026, 12, 10, 8, 0, 0)


def user(uid, name, permissions, superuser=False):
    return UserContext(
        id=uid,
        username=f"u{uid}",
        display_name=name,
        roles=[],
        permissions=list(permissions),
        is_superuser=superuser,
    )


class MenuUnreadTests(DbTestCase):
    tables = (
        MolecularMenuView,
        MolecularPrimerIndexCatalog,
        MolecularLibraryOrder,
        MolecularLibraryInbound,
        MolecularCellCheckoutRequest,
        MolecularMrnaStock,
        MolecularMrnaCheckout,
        MolecularTransfectionOrder,
        MolecularDetectionOrder,
        MolecularGroupAOrder,
        MolecularGroupBOrder,
        MolecularReferenceDrug,
        MolecularLnpOrder,
        MolecularLnpWeekly,
    )

    def test_menu_view_is_not_audited(self):
        self.assertTrue(_is_excluded(MolecularMenuView(user_id=1, module_key="library", viewed_at=SEEN)))
        self.assertEqual(service.MENU_KEYS, tuple(service._COUNTERS))

    def test_first_open_ignores_history(self):
        self._seed(OLD)
        self._seed(NEW)
        counts = service.counts(self.db, user(1, "周科钢", [], superuser=True))
        self.assertEqual(set(counts), set(service.MENU_KEYS))
        self.assertTrue(all(value == 0 for value in counts.values()))

    def test_counts_only_rows_created_after_last_view(self):
        self._seed(OLD)
        self._remember(1, SEEN)
        self._seed(NEW)
        counts = service.counts(self.db, user(1, "周科钢", [], superuser=True))
        self.assertEqual(counts["cell_checkout"], 2, counts)
        rest = {key: value for key, value in counts.items() if key != "cell_checkout"}
        self.assertTrue(all(value == 1 for value in rest.values()), counts)

    def test_other_user_without_a_view_stays_at_zero(self):
        self._remember(1, SEEN)
        self._seed(NEW)
        mine = service.counts(self.db, user(1, "周科钢", [], superuser=True))
        theirs = service.counts(self.db, user(2, "李婉绮", [], superuser=True))
        self.assertEqual(mine["library"], 1)
        self.assertEqual(theirs["library"], 0)

    def test_library_scope_and_inbound_follow_build_type(self):
        old_order = self._library("LIB-OLD", "pooled_bcr", OLD)
        new_hkl = self._library("LIB-HKL", "pooled_bcr", NEW)
        new_plate = self._library("LIB-PLATE", "plate_single_cell", NEW)
        self.db.add(MolecularLibraryInbound(order_id=new_hkl.id, batch_key="b1", created_at=NEW))
        self.db.add(MolecularLibraryInbound(order_id=new_plate.id, batch_key="b2", created_at=NEW))
        self.db.add(MolecularLibraryInbound(order_id=old_order.id, batch_key="b0", created_at=OLD))
        self._remember(3, SEEN)
        self.db.commit()
        scoped = user(3, "于柏娴", ["molecular.page.library", "molecular.library.type.pooled_bcr"])
        counts = service.counts(self.db, scoped)
        self.assertEqual(counts["library"], 1)
        self.assertEqual(counts["library_inbound"], 1)
        empty = user(3, "于柏娴", ["molecular.page.library", *{
            f"molecular.library.type.{build_type}"
            for build_type in (
                "plate_single_cell", "pooled_bcr", "pooled_barcode", "peripheral_blood_bcr",
                "plasma_ngs", "phage_display", "phage_ngs",
            )
        }])
        blocked = service.counts(self.db, empty)
        self.assertEqual(blocked["library"], 0)
        self.assertEqual(blocked["library_inbound"], 0)

    def test_checkout_splits_cell_and_mrna(self):
        self._remember(4, SEEN)
        self.db.add(MolecularCellCheckoutRequest(request_no="CKO-1", created_at=NEW))
        stock = MolecularMrnaStock(library_no="M-1", created_at=OLD)
        self.db.add(stock)
        self.db.flush()
        self.db.add(MolecularMrnaCheckout(
            request_no="MCO-1", stock_id=stock.id, quantity="1", created_at=NEW,
        ))
        self.db.commit()
        cell = service.counts(self.db, user(4, "库管", ["molecular.page.cell_checkout"]))
        mrna = service.counts(self.db, user(4, "杨静", ["molecular.mrna.checkout.review"]))
        self.assertEqual(set(cell), {"cell_checkout"})
        self.assertEqual(cell["cell_checkout"], 1)
        self.assertEqual(mrna["cell_checkout"], 1)
        both = service.counts(self.db, user(4, "杨静", [
            "molecular.page.cell_checkout", "molecular.mrna.checkout.review",
        ]))
        self.assertEqual(both["cell_checkout"], 2)

    def test_weekly_confirmed_only_names_skip_unconfirmed(self):
        self._remember(5, SEEN)
        self.db.add_all([
            MolecularLnpWeekly(source_key="a", week_start=date(2026, 12, 8), status="已确认", created_at=NEW),
            MolecularLnpWeekly(source_key="b", week_start=date(2026, 12, 8), status="待确认", created_at=NEW),
        ])
        self.db.commit()
        yang = service.counts(self.db, user(5, "杨静", ["molecular.page.lnp_weekly"]))
        other = service.counts(self.db, user(5, "李婉绮", ["molecular.page.lnp_weekly"]))
        self.assertEqual(yang["lnp_weekly"], 1)
        self.assertEqual(other["lnp_weekly"], 2)
        self.assertEqual(set(yang), {"lnp_weekly"})

    def test_mark_viewed_starts_at_zero_then_counts_newer_rows(self):
        self._library("LIB-OLD", "pooled_bcr", OLD)
        viewer = user(6, "苏正凤", ["molecular.page.library"])
        with patch("modules.molecular_cell.menu_unread.service.now_local", return_value=SEEN):
            opened = service.mark_viewed(self.db, viewer, "library")
        self.assertEqual(opened["library"], 0)
        self._library("LIB-NEW", "pooled_bcr", NEW)
        self.assertEqual(service.counts(self.db, viewer)["library"], 1)
        with patch("modules.molecular_cell.menu_unread.service.now_local", return_value=datetime(2026, 12, 11, 9, 0, 0)):
            again = service.mark_viewed(self.db, viewer, " library ")
        self.assertEqual(again["library"], 0)

    def test_mark_viewed_rejects_hidden_or_forbidden_menu(self):
        viewer = user(7, "访客", ["molecular.page.primer"])
        with self.assertRaises(NotFoundError):
            service.mark_viewed(self.db, viewer, "transfection_proteins")
        with self.assertRaises(ForbiddenError):
            service.mark_viewed(self.db, viewer, "library")

    def _remember(self, user_id, viewed_at):
        self.db.add_all([
            MolecularMenuView(user_id=user_id, module_key=key, viewed_at=viewed_at)
            for key in service.MENU_KEYS
        ])
        self.db.commit()

    def _library(self, order_id, build_type, created_at):
        row = MolecularLibraryOrder(
            library_order_id=order_id,
            build_type=build_type,
            status="待处理",
            priority="正常",
            created_at=created_at,
        )
        self.db.add(row)
        self.db.flush()
        return row

    def _seed(self, created_at):
        order = self._library(f"LIB-{created_at:%m%d%H}", "pooled_bcr", created_at)
        stock = MolecularMrnaStock(library_no=f"M-{created_at:%m%d%H}", created_at=created_at)
        self.db.add(stock)
        self.db.flush()
        self.db.add_all([
            MolecularPrimerIndexCatalog(
                name=f"P-{created_at:%m%d%H}", family="自建", short_sequence="ACGT", created_at=created_at,
            ),
            MolecularLibraryInbound(order_id=order.id, batch_key=f"in-{created_at:%m%d%H}", created_at=created_at),
            MolecularCellCheckoutRequest(request_no=f"CKO-{created_at:%m%d%H}", created_at=created_at),
            MolecularMrnaCheckout(
                request_no=f"MCO-{created_at:%m%d%H}", stock_id=stock.id, quantity="1", created_at=created_at,
            ),
            MolecularTransfectionOrder(
                transfection_order_id=f"TRF-{created_at:%m%d%H}",
                transfection_type="PCR转染",
                created_at=created_at,
            ),
            MolecularDetectionOrder(
                detection_order_id=f"DET-{created_at:%m%d%H}",
                source_transfection_id=order.id,
                source_transfection_order_id=f"TRF-{created_at:%m%d%H}",
                created_at=created_at,
            ),
            MolecularGroupAOrder(group_a_order_id=f"GA-{created_at:%m%d%H}", created_at=created_at),
            MolecularGroupBOrder(group_b_order_id=f"BGB-{created_at:%m%d%H}", created_at=created_at),
            MolecularReferenceDrug(ref_no=f"REF-{created_at:%m%d%H}", created_at=created_at),
            MolecularLnpOrder(lnp_order_id=f"LNP-{created_at:%m%d%H}", created_at=created_at),
            MolecularLnpWeekly(
                source_key=f"wk-{created_at:%m%d%H}",
                week_start=date(2026, 12, 8),
                status="已确认",
                created_at=created_at,
            ),
        ])
        self.db.commit()


if __name__ == "__main__":
    unittest.main()
