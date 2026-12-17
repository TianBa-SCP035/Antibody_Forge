"""分子与细胞侧栏未读。

只给该模块管理人和总管理（杨静，工号 BJ1404）显示。编辑和查看是 0。
打开列表不清零。该模块管理人或总管理做了开始、结束、删除、交接，
这一张工单才从这些人和杨静的未读里减 1，别的模块不动。
每周需求只计已确认、且还没正式导出的行；正式导出写下首次日期时清掉，下载副本不清。
NGS入库记录按同一次点击的 batch_key 计，同一批算 1；空的仍按行计。
历史工单没有未读行，不计入。
"""

from __future__ import annotations

from sqlalchemy import and_, case, func, inspect, or_, select
from sqlalchemy.orm import Session

from core.errors import ForbiddenError, NotFoundError
from models.molecular_cell import MolecularLibraryInbound, MolecularLnpWeekly, MolecularMenuPending
from modules.auth.permissions import UserContext
from modules.molecular_cell.module_manage import can_manage, library_manage_scope
from modules.molecular_cell.permissions import (
    CELL_CHECKOUT_READ,
    INBOUND_READ,
    MRNA_CHECKOUT_READ,
    MRNA_CHECKOUT_REVIEW_PERMISSION,
    library_type_scope,
)
from utils.clock import now_local

_PAGE = {
    "primer": ("molecular.page.primer",),
    "library": ("molecular.page.library",),
    "library_inbound": INBOUND_READ,
    "cell_checkout": (*CELL_CHECKOUT_READ, *MRNA_CHECKOUT_READ),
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
        return context.can_view_managed(*_PAGE[key])
    return context.allows(*_PAGE[key])


def counts(db: Session, context: UserContext) -> dict[str, int]:
    # 普通菜单一次分组统计。建库按可管理类型、出库按单据种类限制，不能只按菜单名合计。
    visible = {key for key in MENU_KEYS if _can_open(context, key)}
    managed = {key for key in visible if key != "library" and can_manage(context, key)}
    library_scope = library_manage_scope(context) if "library" in visible else frozenset()
    include_library = library_scope is None or bool(library_scope)
    if not managed and not include_library:
        return {}
    if not _table_ready(db):
        return {}

    pending = MolecularMenuPending
    ordinary = managed - {"library_inbound", "lnp_weekly", "cell_checkout"}
    restrictions = []
    if ordinary:
        restrictions.append(_open_where(ordinary))
    if include_library:
        restrictions.append(_open_where(["library"], scope=library_scope))
    if "cell_checkout" in managed:
        kinds = [_KIND_CELL]
        if context.holds(MRNA_CHECKOUT_REVIEW_PERMISSION):
            kinds.append(_KIND_MRNA)
        restrictions.append(_open_where(["cell_checkout"], kinds))

    result: dict[str, int] = {}
    if restrictions:
        stmt = (
            select(pending.module_key, func.count())
            .where(or_(*restrictions))
            .group_by(pending.module_key)
        )
        result.update(db.execute(stmt).all())
    if "library_inbound" in managed:
        scope = library_type_scope(context.permissions, context.is_superuser)
        result["library_inbound"] = _count_library_inbound(db, scope)
    if "lnp_weekly" in managed:
        result["lnp_weekly"] = _count_weekly(db)
    return {key: value for key, value in result.items() if value}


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


def _open_where(keys, kinds=(_KIND_ORDER,), *, scope: frozenset[str] | None = None):
    condition = and_(
        MolecularMenuPending.module_key.in_(keys),
        MolecularMenuPending.kind.in_(kinds),
        MolecularMenuPending.cleared_at.is_(None),
    )
    if scope is not None:
        condition &= MolecularMenuPending.scope_key.in_(scope)
    return condition


def forget_now(db: Session, module_key: str, entity_ids, *, kind: str = _KIND_ORDER, commit: bool = True) -> None:
    """默认单独提交；批量保存传 commit=False，由调用方和工单一起提交。"""
    ids = {int(item) for item in entity_ids if item}
    if not ids or not _table_ready(db):
        return
    rows = db.scalars(
        select(MolecularMenuPending).where(
            _open_where([module_key], [kind]),
            MolecularMenuPending.entity_id.in_(ids),
        )
    ).all()
    if not rows:
        return
    now = now_local()
    for row in rows:
        row.cleared_at = now
    if commit:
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


def _count_library_inbound(db: Session, scope: frozenset[str] | None) -> int:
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
        .where(_open_where(["library_inbound"], scope=scope))
    )
    return int(value or 0)


def _count_weekly(db: Session) -> int:
    from modules.molecular_cell.lnp.weekly_service import STATUS_DONE

    stmt = (
        select(func.count())
        .select_from(MolecularMenuPending)
        .join(MolecularLnpWeekly, MolecularLnpWeekly.id == MolecularMenuPending.entity_id)
        .where(
            _open_where(["lnp_weekly"]),
            MolecularLnpWeekly.status == STATUS_DONE,
            MolecularLnpWeekly.exported_on.is_(None),
        )
    )
    value = db.scalar(stmt)
    return int(value or 0)
