"""各模块管理人。码只登记，不放进角色包。

总管理是杨静（工号 BJ1404）。她不另拿模块管理人码，各模块的开始、结束、删除、交接她都能点。
超级管理员不会因为拥有全部权限码而变成模块管理人。
"""

from __future__ import annotations

from modules.auth.permissions import UserContext, permission_denied

# 杨静。在职账号 id 42，工号 BJ1404。不要改成显示名。
TOTAL_ADMIN_JOB_NO = "BJ1404"

# 菜单键 → 该模块的管理人码。LNP 三页共用一个码。
MANAGE_CODE = {
    "primer": "molecular.primer.manage",
    "library": "molecular.library.manage",
    "library_inbound": "molecular.library_inbound.manage",
    "cell_checkout": "molecular.cell_checkout.manage",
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


def can_manage(context: UserContext, module_key: str) -> bool:
    if is_total_admin(context):
        return True
    code = MANAGE_CODE.get(module_key)
    if not code or context.is_superuser:
        return False
    return code in context.permissions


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
    code = MANAGE_CODE.get(module_key) or "molecular.library.manage"
    raise permission_denied(code)
