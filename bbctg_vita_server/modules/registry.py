"""业务模块登记表：新模块在这里加一行权限登记（ACCESS）和它的路由挂载（MOUNTS）。

权限文案、超级管理员兜底权限码、功能开关默认值、操作日志资源名都从这里汇总，不再各处分别维护。
"""

from __future__ import annotations

from typing import Any

from core.module_spec import ModuleAccess, Mount, Permission
from modules.atlas import permissions as atlas
from modules.cell_line import permissions as cell_line
from modules.discovery import permissions as discovery
from modules.immunology import permissions as immunology
from modules.mega_automation import permissions as mega_automation
from modules.molecular_cell import permissions as molecular_cell
from modules.order_sync import permissions as order_sync
from modules.supernatant_receive import permissions as supernatant_receive
from modules.system import permissions as system

ACCESS: tuple[ModuleAccess, ...] = (
    atlas.ACCESS,
    immunology.ACCESS,
    discovery.ACCESS,
    molecular_cell.ACCESS,
    mega_automation.ACCESS,
    cell_line.ACCESS,
    order_sync.ACCESS,
    supernatant_receive.ACCESS,
    system.ACCESS,
)

MOUNTS: tuple[Mount, ...] = (
    Mount("modules.auth.routes:router", "/auth", "认证"),
    Mount("modules.atlas.routes:router", "/atlas", "千鼠万抗"),
    Mount("modules.discovery.workbench.routes:router", "/discovery/workbench", "抗体发现-发现工作台"),
    Mount("modules.discovery.legacy_workbench.routes:router", "/discovery/legacy-workbench", "抗体发现-发现旧工作台"),
    Mount("modules.discovery.phage.routes:router", "/discovery/phage", "抗体发现-噬菌体"),
    Mount("modules.discovery.ngs.routes:router", "/discovery/ngs", "抗体发现-NGS测序"),
    Mount("modules.discovery.synthesis_progress.routes:router", "/discovery/synthesis-progress", "抗体检测-合成与验证"),
    Mount("modules.discovery.package_stats.routes:router", "/discovery/package-stats", "抗体检测-分包统计"),
    Mount("modules.discovery.affinity_detection.routes:router", "/discovery/affinity-detection", "抗体检测-亲和力检测"),
    Mount("modules.discovery.affinity_detection.routes:receive_router", "/discovery/affinity-detection", "亲和力检测-外部下单"),
    Mount("modules.immunology.serum.lnp_handoff_routes:router", "/serum/lnp-handoff", "免疫部-血清"),
    Mount("modules.immunology.serum.routes:router", "/serum", "免疫部-血清"),
    Mount("modules.immunology.workbench.routes:router", "/serum/workbench", "免疫部-免疫工作台"),
    Mount("modules.immunology.titer.routes:router", "/serum/titer", "免疫部-效价"),
    Mount("modules.immunology.cell.routes:router", "/serum/cell_inventory", "免疫部-细胞"),
    Mount("modules.mega_automation.routes:router", "/mega-automation", "镁伽自动化"),
    Mount("modules.cell_line.routes:router", "/cell-line-construction", "细胞系构建"),
    Mount("modules.molecular_cell.library_orders.routes:router", "/molecular-cell/library-orders", "分子与细胞-文库构建"),
    Mount("modules.molecular_cell.primer_catalog.routes:router", "/molecular-cell/library-orders/catalog",
          "分子与细胞-引物库"),
    Mount("modules.molecular_cell.transfection.routes:router", "/molecular-cell/transfection",
          "分子与细胞-转染与表达"),
    Mount("modules.molecular_cell.detection_synthesis.routes:router", "/molecular-cell/detection-synthesis",
          "分子与细胞-检测与合成"),
    Mount("modules.molecular_cell.group_a.routes:router", "/molecular-cell/group-a",
          "分子与细胞-A组抗体改造"),
    Mount("modules.molecular_cell.group_b.routes:router", "/molecular-cell/group-b",
          "分子与细胞-B组抗原细胞系质粒构建"),
    Mount("modules.molecular_cell.reference_drug.routes:router", "/molecular-cell/reference-drug",
          "分子与细胞-对照药合成"),
    Mount("modules.molecular_cell.lnp.order_routes:router", "/molecular-cell/lnp-order",
          "分子与细胞-抗原LNP下单"),
    Mount("modules.molecular_cell.lnp.library_routes:router", "/molecular-cell/mrna-library",
          "分子与细胞-mRNA库"),
    Mount("modules.molecular_cell.lnp.weekly_routes:router", "/molecular-cell/lnp-weekly",
          "分子与细胞-每周LNP需求"),
    Mount("modules.molecular_cell.menu_unread.routes:router", "/molecular-cell/menu-unread",
          "分子与细胞-菜单未读"),
    Mount("modules.order_sync.routes:router", "/order-experiment", "工单数据回传"),
    Mount("modules.order_sync.record_routes:router", "/mega-automation/order-sync", "镁伽自动化-回传记录"),
    Mount("modules.shipping.routes:router", "/synthesis-shipping", "合成发货接收"),
    Mount("modules.supernatant_receive.routes:router", "/protein-supernatant", "上清板布局接收"),
    Mount("modules.options.routes:router", "/options", "公共选项"),
    Mount("modules.home.routes:router", "/home", "首页"),
    Mount("modules.system.lingxi_routes:router", "/lingxi", "灵汐"),
    Mount("modules.system.routes:router", "/system", "系统管理"),
)


def _index_permissions() -> dict[str, tuple[ModuleAccess, Permission]]:
    index: dict[str, tuple[ModuleAccess, Permission]] = {}
    for access in ACCESS:
        for permission in access.permissions:
            if permission.code in index:
                raise RuntimeError(f"权限码重复登记：{permission.code}")
            index[permission.code] = (access, permission)
    return index


def _index_features() -> dict[str, dict[str, Any]]:
    index: dict[str, dict[str, Any]] = {}
    for access in ACCESS:
        for flag in access.features:
            if flag["code"] in index:
                raise RuntimeError(f"功能开关重复登记：{flag['code']}")
            index[flag["code"]] = flag
    return index


def _merge_resources() -> dict[str, str]:
    labels: dict[str, str] = {}
    for access in ACCESS:
        for code, label in access.resources.items():
            if labels.get(code, label) != label:
                raise RuntimeError(f"资源码中文名冲突：{code}")
            labels[code] = label
    return labels


PERMISSION_INDEX = _index_permissions()
PERMISSIONS: dict[str, Permission] = {code: permission for code, (_access, permission) in PERMISSION_INDEX.items()}
# 独立站入口必须显式授权，超管也不例外。
EXPLICIT_PERMISSION_CODES = frozenset({"system.page.lingxi"})
# 这些权限遵守显式的个人禁止，不走超管直接放行。
SUPERUSER_DENIABLE_CODES = frozenset({discovery.VIEW_POSITIVE_RATE}) | EXPLICIT_PERMISSION_CODES
# 模块总管理人权限仅适用于登记它的模块，鉴权层无需反向导入业务服务。
HOLDER_ADMIN_PERMISSIONS = {molecular_cell.ACCESS.module: molecular_cell.TOTAL_ADMIN_PERMISSION}
# 禁止写入共享权限包的敏感/总管个人权限码。
BUNDLE_FORBIDDEN_CODES = frozenset({
    molecular_cell.TOTAL_ADMIN_PERMISSION,
    molecular_cell.CLOSED_LIBRARY_VIEW_PERMISSION,
    molecular_cell.CLOSED_LIBRARY_EDIT_PERMISSION,
    discovery.VIEW_POSITIVE_RATE,
})
# 业务模块（系统管理以外）的页面权限码；公共选项接口按“能打开任一业务页面”放行。
BUSINESS_PAGE_CODES: tuple[str, ...] = tuple(
    code for code, (access, permission) in PERMISSION_INDEX.items()
    if access.module != system.ACCESS.module and permission.type == "page"
)
FEATURE_INDEX = _index_features()
RESOURCE_LABELS = _merge_resources()
