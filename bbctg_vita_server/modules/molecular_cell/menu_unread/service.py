"""分子与细胞侧栏未读。

只给该模块管理人和分子总管理（molecular.total_admin）显示。编辑和查看是 0。
打开列表不清零。引物库、文库构建、转染与表达、检测与合成、mRNA 库不显示未读。
入库记录按同一次点击的 batch_key 计，同一批算 1；该库批次已有图片的行不计入，
这一批还有没图的未清行时数字不减完。删图不把未读加回来。
出库审核：mRNA 已通过不计入；细胞须已通过且申请单上有整批质控图才不计入。
LNP 下单点了构建开始不计入；状态是有质粒的，点了线性开始才不计入。
每周需求只计已确认、且还没正式导出的行；正式导出写下首次日期时清掉，下载副本不清。
历史工单没有未读行，不计入。已经满足条件的旧行靠计数排除，不在启动时回填。
"""

from __future__ import annotations

from sqlalchemy import and_, func, inspect, or_, select
from sqlalchemy.orm import Session

from core.errors import ForbiddenError, NotFoundError
from models.molecular_cell import (
    MolecularCellCheckoutRequest,
    MolecularLibraryInbound,
    MolecularLibraryInboundImage,
    MolecularLnpOrder,
    MolecularLnpWeekly,
    MolecularMenuPending,
    MolecularMrnaCheckout,
)
from modules.auth.permissions import UserContext
from modules.molecular_cell.module_manage import can_manage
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
# 这五页侧栏不再显示未读。谁能看见的规则不动，只是数字不返回。
_HIDDEN = frozenset({"primer", "library", "transfection", "detection_synthesis", "mrna_library"})

_KIND_ORDER = "order"
_KIND_CELL = "cell"
_KIND_MRNA = "mrna"
_CELL_APPROVED = "已通过"
_MRNA_APPROVED = "已通过"
_LNP_PLASMID = "有质粒"
_LNP_PLASMID_SCOPE = "plasmid"


def _can_open(context: UserContext, key: str) -> bool:
    if key in {"library_inbound", "cell_checkout"}:
        return context.can_view_managed(*_PAGE[key])
    return context.allows(*_PAGE[key])


def counts(db: Session, context: UserContext) -> dict[str, int]:
    # 普通菜单一次分组统计。入库、出库、下单、每周按各自完成条件排除，不能只按菜单名合计。
    visible = {key for key in MENU_KEYS if _can_open(context, key)}
    managed = {key for key in visible if key != "library" and can_manage(context, key)}
    managed -= _HIDDEN
    if not managed:
        return {}
    if not _table_ready(db):
        return {}

    pending = MolecularMenuPending
    ordinary = managed - {"library_inbound", "lnp_weekly", "cell_checkout", "lnp_order"}
    restrictions = []
    if ordinary:
        restrictions.append(_open_where(ordinary))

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
    if "cell_checkout" in managed:
        kinds = [_KIND_CELL]
        if context.holds(MRNA_CHECKOUT_REVIEW_PERMISSION):
            kinds.append(_KIND_MRNA)
        result["cell_checkout"] = _count_cell_checkout(db, kinds)
    if "lnp_order" in managed:
        result["lnp_order"] = _count_lnp_order(db)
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


def pending_scope(db: Session, module_key: str, entity_id: int | None, *, kind: str = _KIND_ORDER) -> str | None:
    if not entity_id or not _table_ready(db):
        return None
    row = _pending_row(db, module_key, kind, int(entity_id))
    return None if row is None else row.scope_key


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
    """未清的入库未读按 batch_key 去重。库批次已有图片的行不计入。空的各算各的。不改未读行。"""
    from modules.molecular_cell.library_orders.inbound import library_batch_image_key

    rows = db.execute(
        select(
            MolecularMenuPending.entity_id,
            MolecularLibraryInbound.id,
            MolecularLibraryInbound.batch_key,
            MolecularLibraryInbound.library_batch_no,
        )
        .select_from(MolecularMenuPending)
        .outerjoin(MolecularLibraryInbound, MolecularLibraryInbound.id == MolecularMenuPending.entity_id)
        .where(_open_where(["library_inbound"], scope=scope))
    ).all()
    imaged = _library_batch_image_keys(db)
    grouped: set[str] = set()
    loose = 0
    for _entity_id, inbound_id, batch_key, library_batch_no in rows:
        if inbound_id is not None and library_batch_image_key(batch_key, library_batch_no) in imaged:
            continue
        filled = str(batch_key or "").strip()
        if inbound_id is not None and filled:
            grouped.add(filled)
        else:
            loose += 1
    return len(grouped) + loose


def _library_batch_image_keys(db: Session) -> set[str]:
    if not inspect(db.connection()).has_table(MolecularLibraryInboundImage.__tablename__):
        return set()
    return {
        str(key)
        for key in db.scalars(select(MolecularLibraryInboundImage.batch_key)).all()
        if str(key or "").startswith("LB#")
    }


def _has_batch_qc(value) -> bool:
    if not isinstance(value, list):
        return False
    return any(isinstance(item, dict) and str(item.get("file") or "").strip() for item in value)


def _open_kind_count(db: Session, module_key: str, kind: str) -> int:
    value = db.scalar(
        select(func.count()).select_from(MolecularMenuPending).where(_open_where([module_key], [kind]))
    )
    return int(value or 0)


def _count_cell_checkout(db: Session, kinds: list[str]) -> int:
    """细胞要已通过且申请单上有整批质控图才排除；mRNA 已通过即排除。对不上申请单的仍计。"""
    total = 0
    if _KIND_CELL in kinds:
        if not inspect(db.connection()).has_table(MolecularCellCheckoutRequest.__tablename__):
            total += _open_kind_count(db, "cell_checkout", _KIND_CELL)
        else:
            rows = db.execute(
                select(MolecularCellCheckoutRequest.status, MolecularCellCheckoutRequest.qc_images)
                .select_from(MolecularMenuPending)
                .outerjoin(
                    MolecularCellCheckoutRequest,
                    MolecularCellCheckoutRequest.id == MolecularMenuPending.entity_id,
                )
                .where(_open_where(["cell_checkout"], [_KIND_CELL]))
            ).all()
            for status, qc_images in rows:
                if status == _CELL_APPROVED and _has_batch_qc(qc_images):
                    continue
                total += 1
    if _KIND_MRNA in kinds:
        if not inspect(db.connection()).has_table(MolecularMrnaCheckout.__tablename__):
            total += _open_kind_count(db, "cell_checkout", _KIND_MRNA)
        else:
            rows = db.execute(
                select(MolecularMrnaCheckout.status)
                .select_from(MolecularMenuPending)
                .outerjoin(MolecularMrnaCheckout, MolecularMrnaCheckout.id == MolecularMenuPending.entity_id)
                .where(_open_where(["cell_checkout"], [_KIND_MRNA]))
            ).all()
            for (status,) in rows:
                if status == _MRNA_APPROVED:
                    continue
                total += 1
    return total


def _lnp_order_done(status, build_started_on, linear_started_on, scope_key=None) -> bool:
    # 有质粒或点日期前已记下不用走构建：只认线性开始。其余只认构建开始。
    if str(status or "") == _LNP_PLASMID or str(scope_key or "") == _LNP_PLASMID_SCOPE:
        return linear_started_on is not None
    return build_started_on is not None


def _count_lnp_order(db: Session) -> int:
    if not inspect(db.connection()).has_table(MolecularLnpOrder.__tablename__):
        value = db.scalar(
            select(func.count()).select_from(MolecularMenuPending).where(_open_where(["lnp_order"]))
        )
        return int(value or 0)
    rows = db.execute(
        select(
            MolecularMenuPending.scope_key,
            MolecularLnpOrder.status,
            MolecularLnpOrder.build_started_on,
            MolecularLnpOrder.linear_started_on,
        )
        .select_from(MolecularMenuPending)
        .outerjoin(MolecularLnpOrder, MolecularLnpOrder.id == MolecularMenuPending.entity_id)
        .where(_open_where(["lnp_order"]))
    ).all()
    total = 0
    for scope_key, status, build_started_on, linear_started_on in rows:
        if status is None:
            total += 1
            continue
        if _lnp_order_done(status, build_started_on, linear_started_on, scope_key):
            continue
        total += 1
    return total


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
