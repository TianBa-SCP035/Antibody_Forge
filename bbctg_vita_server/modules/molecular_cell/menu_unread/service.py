"""分子与细胞侧栏未读。

只给该模块管理人和总管理（杨静，工号 BJ1404）显示。编辑和查看是 0。
打开列表不清零。该模块管理人或总管理做了开始、结束、删除、交接，
这一张工单才从这些人和杨静的未读里减 1，别的模块不动。
NGS入库记录按同一次点击的 batch_key 计，同一批算 1；空的仍按行计。
历史工单没有未读行，不计入。
"""

from __future__ import annotations

from sqlalchemy import func, inspect, or_, select
from sqlalchemy.orm import Session

from core.errors import ForbiddenError, NotFoundError
from models.molecular_cell import MolecularLibraryInbound, MolecularLnpWeekly, MolecularMenuPending
from modules.auth.permissions import UserContext
from modules.molecular_cell.module_manage import can_manage, library_manage_scope
from modules.molecular_cell.permissions import library_type_scope
from utils.clock import now_local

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

_KIND_ORDER = "order"
_KIND_CELL = "cell"
_KIND_MRNA = "mrna"


def counts(db: Session, context: UserContext) -> dict[str, int]:
    view_scope = library_type_scope(context.permissions, context.is_superuser)
    result: dict[str, int] = {}
    for key in MENU_KEYS:
        if not context.allows(*_PAGE[key]):
            continue
        if key == "library":
            scope = library_manage_scope(context)
            if scope is not None and not scope:
                continue
        elif not can_manage(context, key):
            continue
        else:
            scope = view_scope
        value = _count_key(db, context, key, scope)
        if value:
            result[key] = value
    return result


def mark_viewed(db: Session, context: UserContext, module_key: str) -> dict[str, int]:
    """打开列表不清未读，只把当前数字再算一遍。"""
    key = (module_key or "").strip()
    if key not in _PAGE:
        raise NotFoundError("没有这个菜单")
    if context.id is None or not context.allows(*_PAGE[key]):
        raise ForbiddenError("没有权限打开这个列表")
    return counts(db, context)


def remember_new(
    db: Session,
    module_key: str,
    entity_id: int | None,
    *,
    kind: str = _KIND_ORDER,
    scope_key: str | None = None,
) -> None:
    """新工单记一条未读。表还没建时跳过，避免把业务保存一起带崩。"""
    if not entity_id or not _table_ready(db):
        return
    exists = db.scalar(
        select(MolecularMenuPending.id).where(
            MolecularMenuPending.module_key == module_key,
            MolecularMenuPending.kind == kind,
            MolecularMenuPending.entity_id == int(entity_id),
        )
    )
    if exists:
        return
    db.add(MolecularMenuPending(
        module_key=module_key,
        kind=kind,
        entity_id=int(entity_id),
        scope_key=scope_key,
        created_at=now_local(),
    ))


def sync_scope(db: Session, module_key: str, entity_id: int | None, scope_key: str | None) -> None:
    if not entity_id or not _table_ready(db):
        return
    row = db.scalar(
        select(MolecularMenuPending).where(
            MolecularMenuPending.module_key == module_key,
            MolecularMenuPending.kind == _KIND_ORDER,
            MolecularMenuPending.entity_id == int(entity_id),
        )
    )
    if row is not None and row.scope_key != scope_key:
        row.scope_key = scope_key


def forget_now(db: Session, module_key: str, entity_ids, *, kind: str = _KIND_ORDER) -> None:
    """这一张工单的未读清掉。调用方已经把业务提交过了，这里单独提交。"""
    ids = [int(item) for item in entity_ids if item]
    if not ids or not _table_ready(db):
        return
    rows = db.scalars(
        select(MolecularMenuPending).where(
            MolecularMenuPending.module_key == module_key,
            MolecularMenuPending.kind == kind,
            MolecularMenuPending.entity_id.in_(ids),
            MolecularMenuPending.cleared_at.is_(None),
        )
    ).all()
    if not rows:
        return
    now = now_local()
    for row in rows:
        row.cleared_at = now
    db.commit()


def _table_ready(db: Session) -> bool:
    """用当前事务里的连接查表。对引擎做反射会把正在保存的工单事务冲掉。"""
    bind = db.get_bind()
    if getattr(bind, "_vita_menu_pending", False):
        return True
    ready = inspect(db.connection()).has_table(MolecularMenuPending.__tablename__)
    if ready:
        bind._vita_menu_pending = True
    return ready


def _count_key(db: Session, context: UserContext, key: str, scope: frozenset[str] | None) -> int:
    if key == "cell_checkout":
        return _count_checkout(db, context)
    if key == "lnp_weekly":
        return _count_weekly(db, context)
    if key == "library_inbound":
        return _count_library_inbound(db, scope_keys=scope)
    if key == "library":
        return _open_count(db, key, scope_keys=scope)
    return _open_count(db, key)


def _open_count(
    db: Session,
    module_key: str,
    *,
    kind: str = _KIND_ORDER,
    scope_keys: frozenset[str] | None = None,
) -> int:
    if not _table_ready(db):
        return 0
    filters = [
        MolecularMenuPending.module_key == module_key,
        MolecularMenuPending.kind == kind,
        MolecularMenuPending.cleared_at.is_(None),
    ]
    if scope_keys is not None:
        if not scope_keys:
            return 0
        filters.append(MolecularMenuPending.scope_key.in_(tuple(scope_keys)))
    value = db.scalar(select(func.count()).select_from(MolecularMenuPending).where(*filters))
    return int(value or 0)


def _count_library_inbound(db: Session, *, scope_keys: frozenset[str] | None = None) -> int:
    """未清的入库未读按 batch_key 去重。空的各算各的。不改未读行。"""
    if not _table_ready(db):
        return 0
    filters = [
        MolecularMenuPending.module_key == "library_inbound",
        MolecularMenuPending.kind == _KIND_ORDER,
        MolecularMenuPending.cleared_at.is_(None),
    ]
    if scope_keys is not None:
        if not scope_keys:
            return 0
        filters.append(MolecularMenuPending.scope_key.in_(tuple(scope_keys)))
    batch = MolecularLibraryInbound.batch_key
    filled = func.nullif(func.trim(batch), "")
    linked = MolecularLibraryInbound.id == MolecularMenuPending.entity_id
    grouped = db.scalar(
        select(func.count(func.distinct(batch)))
        .select_from(MolecularMenuPending)
        .join(MolecularLibraryInbound, linked)
        .where(*filters, filled.is_not(None))
    )
    loose = db.scalar(
        select(func.count())
        .select_from(MolecularMenuPending)
        .outerjoin(MolecularLibraryInbound, linked)
        .where(*filters, or_(MolecularLibraryInbound.id.is_(None), filled.is_(None)))
    )
    return int(grouped or 0) + int(loose or 0)


def _count_checkout(db: Session, context: UserContext) -> int:
    total = 0
    if context.allows("molecular.page.cell_checkout", "molecular.library.cell_checkout.review"):
        total += _open_count(db, "cell_checkout", kind=_KIND_CELL)
    if context.allows("molecular.mrna.checkout.review"):
        total += _open_count(db, "cell_checkout", kind=_KIND_MRNA)
    return total


def _count_weekly(db: Session, _context: UserContext) -> int:
    from modules.molecular_cell.lnp.weekly_service import STATUS_DONE

    if not _table_ready(db):
        return 0
    filters = [
        MolecularMenuPending.module_key == "lnp_weekly",
        MolecularMenuPending.kind == _KIND_ORDER,
        MolecularMenuPending.cleared_at.is_(None),
        MolecularLnpWeekly.status == STATUS_DONE,
    ]
    stmt = (
        select(func.count())
        .select_from(MolecularMenuPending)
        .join(MolecularLnpWeekly, MolecularLnpWeekly.id == MolecularMenuPending.entity_id)
        .where(*filters)
    )
    value = db.scalar(stmt)
    return int(value or 0)
