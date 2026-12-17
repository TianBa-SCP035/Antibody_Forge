"""各模块管理人。码只登记，不放进角色包。

总管理是杨静（工号 BJ1404）。她不另拿模块管理人码，各模块的开始、结束、删除、交接她都能点。
超级管理员不会因为拥有全部权限码而变成模块管理人。
"""

from __future__ import annotations

from core.errors import ForbiddenError
from modules.auth.permissions import UserContext, permission_denied
from modules.molecular_cell.permissions import (
    CHECKOUT_MANAGE_PERMISSION,
    INBOUND_MANAGE_PERMISSION,
    TOTAL_ADMIN_JOB_NO,
    library_manage_types,
    library_type_scope,
)

REMARK_DENIED = "没有权限修改备注"

# 菜单键 → 该模块的管理人码。未读和备注只认这张表。
# LNP 三页未读仍共用 molecular.lnp.manage。
# 下单的带出、四个日期和删除另认 molecular.lnp_order.manage。
# mRNA 库删除另认 molecular.mrna_library.manage。
# 每周删除另认 molecular.lnp_weekly.manage，不写进这张表。
MANAGE_CODE = {
    "primer": "molecular.primer.manage",
    "library": "molecular.library.manage",
    "library_inbound": INBOUND_MANAGE_PERMISSION,
    "cell_checkout": CHECKOUT_MANAGE_PERMISSION,
    "transfection": "molecular.transfection.manage",
    "detection_synthesis": "molecular.detection_synthesis.manage",
    "group_a": "molecular.group_a.manage",
    "group_b": "molecular.group_b.manage",
    "lnp_order": "molecular.lnp.manage",
    "mrna_library": "molecular.lnp.manage",
    "lnp_weekly": "molecular.lnp.manage",
    "reference_drug": "molecular.reference_drug.manage",
}


def is_total_admin(context: UserContext) -> bool:
    return (context.job_no or "").strip() == TOTAL_ADMIN_JOB_NO


def library_manage_scope(context: UserContext) -> frozenset[str] | None:
    """文库管理人动作和未读落在哪些建库类型。None 是不限，空集是不能管。

    有按类型管理人码、又不是总管理：只这些类型，并且还要能查看。
    没有这个码：总管理或 library.manage 跟原来的类型码走。超级管理员不是管理人。
    """
    if context.is_superuser:
        return frozenset()
    typed = library_manage_types(context.permissions, False)
    view = library_type_scope(context.permissions, False)
    if typed is not None and not is_total_admin(context):
        if view is None:
            return typed
        return typed & view
    if is_total_admin(context) or MANAGE_CODE["library"] in context.permissions:
        return view
    return frozenset()


ORDER_MANAGE_CODE = "molecular.lnp_order.manage"
MRNA_MANAGE_CODE = "molecular.mrna_library.manage"


def can_manage(context: UserContext, module_key: str) -> bool:
    code = MANAGE_CODE.get(module_key)
    return bool(code) and context.holds(code)


def can_manage_order(context: UserContext) -> bool:
    """下单的带出、四个日期和删除。超级管理员不算。备注和未读不走这里。"""
    return context.holds(ORDER_MANAGE_CODE, MANAGE_CODE["lnp_order"])


def can_manage_mrna(context: UserContext) -> bool:
    """mRNA 库删除。超级管理员不算。入库、保存、出库、质控、备注和未读不走这里。"""
    return context.holds(MRNA_MANAGE_CODE, MANAGE_CODE["mrna_library"])


def require_order_manager(context: UserContext) -> None:
    if can_manage_order(context):
        return
    raise permission_denied(ORDER_MANAGE_CODE)


def require_mrna_manager(context: UserContext) -> None:
    if can_manage_mrna(context):
        return
    raise permission_denied(MRNA_MANAGE_CODE)


def touches_manage(payload: dict | None, *keys: str) -> bool:
    """开始、结束标志要是真值才算；日期字段出现在本次提交里就算。"""
    data = payload or {}
    for key in keys:
        if key not in data:
            continue
        if key.startswith("mark_"):
            value = data[key]
            if value is True or value == 1 or str(value).strip().lower() in {"1", "true", "yes"}:
                return True
            continue
        return True
    return False


def require_module_manage(context: UserContext, module_key: str) -> None:
    if can_manage(context, module_key):
        return
    raise permission_denied(MANAGE_CODE.get(module_key, ""))


def reject_remark_change(allowed: bool, current, cleaned, *, message: str = REMARK_DENIED) -> None:
    """清洗后和库里一样不算改。真改了才要该模块管理人和总管理。"""
    if cleaned == current:
        return
    if not allowed:
        raise ForbiddenError(message)


def remark_only_payload(payload: dict | None) -> bool:
    """已有行、这次除了 id 只带备注。管理人没有编辑码时只能走这一条。"""
    data = payload or {}
    if data.get("id") in (None, ""):
        return False
    return set(data) <= {"id", "remark"}
