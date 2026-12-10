"""分子与细胞侧栏未读：按登录人上次打开该列表的时间，数这之后新建的单。

没打开过的模块从 0 起，不把历史单算成未读。文库质控和转染表没有角标。
"""

from __future__ import annotations

from collections.abc import Callable
from datetime import datetime

from sqlalchemy import false, func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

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
from modules.molecular_cell.lnp.weekly_service import STATUS_DONE, sees_confirmed_only
from modules.molecular_cell.permissions import library_type_scope
from utils.clock import now_local

# 与前端路由一一对应。隐藏的文库质控、转染表不在这里。
MENU_KEYS = (
    "primer",
    "library",
    "library_inbound",
    "cell_checkout",
    "transfection",
    "detection_synthesis",
    "group_a",
    "group_b",
    "reference_drug",
    "lnp_order",
    "mrna_library",
    "lnp_weekly",
)

_PAGE = {
    "primer": ("molecular.page.primer",),
    "library": ("molecular.page.library",),
    "library_inbound": ("molecular.page.library",),
    "cell_checkout": (
        "molecular.page.cell_checkout",
        "molecular.library.cell_checkout.review",
        "molecular.mrna.checkout.review",
    ),
    "transfection": ("molecular.page.transfection",),
    "detection_synthesis": ("molecular.page.detection_synthesis",),
    "group_a": ("molecular.page.group_a",),
    "group_b": ("molecular.page.group_b",),
    "reference_drug": ("molecular.page.reference_drug",),
    "lnp_order": ("molecular.page.lnp_order",),
    "mrna_library": ("molecular.page.mrna_library",),
    "lnp_weekly": ("molecular.page.lnp_weekly",),
}

CountFn = Callable[[Session, datetime | None, UserContext, frozenset[str] | None], int]


def counts(db: Session, context: UserContext) -> dict[str, int]:
    viewed = _viewed_at(db, context.id)
    scope = library_type_scope(context.permissions, context.is_superuser)
    return {
        key: _COUNTERS[key](db, viewed.get(key), context, scope)
        for key in MENU_KEYS
        if context.allows(*_PAGE[key])
    }


def mark_viewed(db: Session, context: UserContext, module_key: str) -> dict[str, int]:
    key = (module_key or "").strip()
    if key not in _PAGE:
        raise NotFoundError("没有这个菜单")
    if context.id is None or not context.allows(*_PAGE[key]):
        raise ForbiddenError("没有权限打开这个列表")
    now = now_local()
    row = _find(db, context.id, key)
    if row is None:
        db.add(MolecularMenuView(user_id=context.id, module_key=key, viewed_at=now))
    else:
        row.viewed_at = now
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        row = _find(db, context.id, key)
        if row is None:
            raise
        row.viewed_at = now
        db.commit()
    return counts(db, context)


def _find(db: Session, user_id: int, key: str) -> MolecularMenuView | None:
    return db.scalar(
        select(MolecularMenuView).where(
            MolecularMenuView.user_id == user_id,
            MolecularMenuView.module_key == key,
        )
    )


def _viewed_at(db: Session, user_id: int | None) -> dict[str, datetime]:
    if user_id is None:
        return {}
    rows = db.scalars(select(MolecularMenuView).where(MolecularMenuView.user_id == user_id)).all()
    return {row.module_key: row.viewed_at for row in rows}


def _since(db: Session, model, viewed_at: datetime | None, *filters) -> int:
    if viewed_at is None:
        return 0
    value = db.scalar(
        select(func.count()).select_from(model).where(model.created_at > viewed_at, *filters)
    )
    return int(value or 0)


def _scope_filters(scope: frozenset[str] | None) -> list:
    if scope is None:
        return []
    if not scope:
        return [false()]
    return [MolecularLibraryOrder.build_type.in_(scope)]


def _count_library(db: Session, viewed_at: datetime | None, _context: UserContext, scope: frozenset[str] | None) -> int:
    return _since(db, MolecularLibraryOrder, viewed_at, *_scope_filters(scope))


def _count_inbound(db: Session, viewed_at: datetime | None, _context: UserContext, scope: frozenset[str] | None) -> int:
    if viewed_at is None:
        return 0
    value = db.scalar(
        select(func.count())
        .select_from(MolecularLibraryInbound)
        .join(MolecularLibraryOrder, MolecularLibraryOrder.id == MolecularLibraryInbound.order_id)
        .where(MolecularLibraryInbound.created_at > viewed_at, *_scope_filters(scope))
    )
    return int(value or 0)


def _count_checkout(db: Session, viewed_at: datetime | None, context: UserContext, _scope: frozenset[str] | None) -> int:
    total = 0
    if context.allows("molecular.page.cell_checkout", "molecular.library.cell_checkout.review"):
        total += _since(db, MolecularCellCheckoutRequest, viewed_at)
    if context.allows("molecular.mrna.checkout.review"):
        total += _since(db, MolecularMrnaCheckout, viewed_at)
    return total


def _count_weekly(db: Session, viewed_at: datetime | None, context: UserContext, _scope: frozenset[str] | None) -> int:
    extra = [MolecularLnpWeekly.status == STATUS_DONE] if sees_confirmed_only(context.display_name) else []
    return _since(db, MolecularLnpWeekly, viewed_at, *extra)


def _plain(model):
    def count(db: Session, viewed_at: datetime | None, _context: UserContext, _scope: frozenset[str] | None) -> int:
        return _since(db, model, viewed_at)

    return count


_COUNTERS: dict[str, CountFn] = {
    "primer": _plain(MolecularPrimerIndexCatalog),
    "library": _count_library,
    "library_inbound": _count_inbound,
    "cell_checkout": _count_checkout,
    "transfection": _plain(MolecularTransfectionOrder),
    "detection_synthesis": _plain(MolecularDetectionOrder),
    "group_a": _plain(MolecularGroupAOrder),
    "group_b": _plain(MolecularGroupBOrder),
    "reference_drug": _plain(MolecularReferenceDrug),
    "lnp_order": _plain(MolecularLnpOrder),
    "mrna_library": _plain(MolecularMrnaStock),
    "lnp_weekly": _count_weekly,
}
