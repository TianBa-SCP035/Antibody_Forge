"""分子与细胞侧栏未读。

只给该模块管理人和总管理（杨静，工号 BJ1404）显示。编辑和查看是 0。
打开列表不清零。该模块管理人或总管理做了开始、结束、删除、交接，
这一张工单才从这些人和杨静的未读里减 1，别的模块不动。
NGS入库记录按同一次点击的 batch_key 计，同一批算 1；空的仍按行计。
历史工单没有未读行，不计入。
"""

from __future__ import annotations

from sqlalchemy import case, func, inspect, select
from sqlalchemy.orm import Session

from core.errors import ForbiddenError, NotFoundError
from models.molecular_cell import MolecularLibraryInbound, MolecularLnpWeekly, MolecularMenuPending
from modules.auth.permissions import UserContext
from modules.molecular_cell.module_manage import MANAGE_CODE, can_manage, library_manage_scope
from modules.molecular_cell.permissions import (
    CHECKOUT_HOLDER_PERMISSIONS,
    MRNA_CHECKOUT_REVIEW_PERMISSION,
    library_type_scope,
)
from utils.clock import now_local

_PAGE = {
    "primer": ("molecular.page.primer",),
    "library": ("molecular.page.library",),
    "library_inbound": (MANAGE_CODE["library_inbound"],),
    "cell_checkout": CHECKOUT_HOLDER_PERMISSIONS,
    "transfection": ("molecular.page.transfection",),
    "detection_synthesis": ("molecular.page.detection_synthesis",),
    "group_a": ("molecular.page.group_a",),
    "group_b": ("molecular.page.group_b",),
    "reference_drug": ("molecular.page.reference_drug",),
    "lnp_order": ("molecular.page.lnp_order",),
    "mrna_library": ("molecular.page.mrna_library",),
    "lnp_weekly": ("molecular.page.lnp_weekly",),
}
MENU_KEYS = tuple(_PAGE)

_KIND_ORDER = "order"
_KIND_CELL = "cell"
_KIND_MRNA = "mrna"


def _can_open(context: UserContext, key: str) -> bool:
    if key in {"library_inbound", "cell_checkout"}:
        return context.holds(*_PAGE[key])
    return context.allows(*_PAGE[key])


def counts(db: Session, context: UserContext) -> dict[str, int]:
    view_scope = library_type_scope(context.permissions, context.is_superuser)
    result: dict[str, int] = {}
    for key in MENU_KEYS:
        if not _can_open(context, key):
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
    if context.id is None or not _can_open(context, key):
        raise ForbiddenError("没有权限打开这个列表")
    return counts(db, context)


def _pending_row(db: Session, module_key: str, kind: str, entity_id: int) -> MolecularMenuPending | None:
    # 会话关闭了 autoflush，同一事务刚登记的行还查不到。已清行也占用同一唯一键。
    for row in db.new:
        if isinstance(row, MolecularMenuPending) and (
            row.module_key == module_key and row.kind == kind and row.entity_id == entity_id
        ):
            return row
    return db.scalar(select(MolecularMenuPending).filter_by(
        module_key=module_key, kind=kind, entity_id=entity_id,
    ))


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
    entity_id = int(entity_id)
    if _pending_row(db, module_key, kind, entity_id) is not None:
        return
    db.add(MolecularMenuPending(
        module_key=module_key,
        kind=kind,
        entity_id=entity_id,
        scope_key=scope_key,
        created_at=now_local(),
    ))


def sync_scope(db: Session, module_key: str, entity_id: int | None, scope_key: str | None) -> None:
    if not entity_id or not _table_ready(db):
        return
    row = _pending_row(db, module_key, _KIND_ORDER, int(entity_id))
    if row is not None and row.scope_key != scope_key:
        row.scope_key = scope_key


def _open_filters(module_key: str, kind: str = _KIND_ORDER):
    return [
        MolecularMenuPending.module_key == module_key,
        MolecularMenuPending.kind == kind,
        MolecularMenuPending.cleared_at.is_(None),
    ]


def forget_now(db: Session, module_key: str, entity_ids, *, kind: str = _KIND_ORDER) -> None:
    """这一张工单的未读清掉。调用方已经把业务提交过了，这里单独提交。"""
    ids = {int(item) for item in entity_ids if item}
    if not ids or not _table_ready(db):
        return
    rows = db.scalars(
        select(MolecularMenuPending).where(
            *_open_filters(module_key, kind),
            MolecularMenuPending.entity_id.in_(ids),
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
    if key in ("library", "library_inbound"):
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
    filters = _open_filters(module_key, kind)
    if scope_keys is not None:
        if not scope_keys:
            return 0
        filters.append(MolecularMenuPending.scope_key.in_(tuple(scope_keys)))
    if module_key == "library_inbound":
        return _count_library_inbound(db, filters)
    value = db.scalar(select(func.count()).select_from(MolecularMenuPending).where(*filters))
    return int(value or 0)


def _count_library_inbound(db: Session, filters) -> int:
    """未清的入库未读按 batch_key 去重。空的各算各的。不改未读行。"""
    batch = MolecularLibraryInbound.batch_key
    filled = func.nullif(func.trim(batch), "")
    linked = MolecularLibraryInbound.id == MolecularMenuPending.entity_id
    # 同一个快照内统计：有批次按原键去重，空批次及未关联到记录的行逐条计。
    grouped = func.count(func.distinct(case((filled.is_not(None), batch))))
    loose = func.count(case((filled.is_(None), 1)))
    value = db.scalar(
        select(grouped + loose)
        .select_from(MolecularMenuPending)
        .outerjoin(MolecularLibraryInbound, linked)
        .where(*filters)
    )
    return int(value or 0)


def _count_checkout(db: Session, context: UserContext) -> int:
    # counts 已验证管理人身份，废弃的出库页面码不再决定是否统计。
    total = _open_count(db, "cell_checkout", kind=_KIND_CELL)
    if context.holds(MRNA_CHECKOUT_REVIEW_PERMISSION):
        total += _open_count(db, "cell_checkout", kind=_KIND_MRNA)
    return total


def _count_weekly(db: Session, _context: UserContext) -> int:
    from modules.molecular_cell.lnp.weekly_service import STATUS_DONE

    if not _table_ready(db):
        return 0
    stmt = (
        select(func.count())
        .select_from(MolecularMenuPending)
        .join(MolecularLnpWeekly, MolecularLnpWeekly.id == MolecularMenuPending.entity_id)
        .where(*_open_filters("lnp_weekly"), MolecularLnpWeekly.status == STATUS_DONE)
    )
    value = db.scalar(stmt)
    return int(value or 0)
