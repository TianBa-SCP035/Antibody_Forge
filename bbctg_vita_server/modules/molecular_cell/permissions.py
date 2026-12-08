from collections.abc import Collection

from core.module_spec import ModuleAccess, action, data, menu, page

# 可单独授权的建库类型：配了其中几种的人在文库构建里只能看、改这些类型的工单（改仍要编辑或质检权限）；
# 一个都没配的不限；七种都配上则一张工单都看不到（空集），页面仍可进，出库审核不按这个空范围收窄。
LIBRARY_SCOPE_TYPES = {
    "plate_single_cell": "单细胞孔板",
    "pooled_bcr": "混管 H/K/L",
    "pooled_barcode": "混管 Barcode",
    "peripheral_blood_bcr": "外周血 BCR",
    "plasma_ngs": "浆细胞 NGS",
    "phage_display": "噬菌体展示",
    "phage_ngs": "噬菌体 NGS",
}
LIBRARY_TYPE_PERMISSIONS = {f"molecular.library.type.{build_type}": build_type for build_type in LIBRARY_SCOPE_TYPES}


def library_type_scope(permissions: Collection[str], is_superuser: bool) -> frozenset[str] | None:
    """配了其中几种的人只能看、改这些类型。七种都配上返回空集，一张工单都看不到。

    超级管理员和一个都没配的人不限（None）。
    """
    if is_superuser:
        return None
    types = frozenset(build_type for code, build_type in LIBRARY_TYPE_PERMISSIONS.items() if code in permissions)
    if not types:
        return None
    if types == frozenset(LIBRARY_SCOPE_TYPES):
        return frozenset()
    return types


ACCESS = ModuleAccess(
    module="molecular",
    permissions=(
        page("molecular.page.library", "文库构建", resource="library", route_path="/molecular-cell/library-construction",
             sort_order=430, message="没有权限访问文库构建"),
        action("molecular.library.edit", "编辑文库构建工单", resource="library", action="edit",
               ui_key="molecular.library.edit_button", parent_code="molecular.page.library", sort_order=431,
               message="没有权限编辑文库构建工单"),
        *(
            data(code, f"限定{LIBRARY_SCOPE_TYPES[build_type]}", resource="library",
                 parent_code="molecular.page.library", sort_order=432, message="只能处理部分建库类型")
            for code, build_type in LIBRARY_TYPE_PERMISSIONS.items()
        ),
        page("molecular.page.library_detail", "文库构建详情", resource="library_detail",
             route_path="/molecular-cell/library-construction/result", parent_code="molecular.page.library",
             sort_order=433, message="没有权限查看文库构建详情"),
        action("molecular.library.file.manage", "管理质检文件和结论", resource="library_file", action="manage",
               ui_key="molecular.library.file.manage_button", parent_code="molecular.page.library_detail",
               sort_order=434, message="没有权限管理文库质检"),
        page("molecular.page.transfection", "转染与表达", resource="transfection",
             route_path="/molecular-cell/transfection", sort_order=435, message="没有权限访问转染与表达"),
        action("molecular.transfection.edit", "编辑转染工单", resource="transfection", action="edit",
               ui_key="molecular.transfection.edit_button", parent_code="molecular.page.transfection",
               sort_order=436, message="没有权限编辑转染工单"),
        page("molecular.page.detection_synthesis", "检测与合成", resource="detection_synthesis",
             route_path="/molecular-cell/detection-synthesis", sort_order=442,
             message="没有权限访问检测与合成"),
        action("molecular.detection_synthesis.edit", "编辑检测与合成", resource="detection_synthesis", action="edit",
               ui_key="molecular.detection_synthesis.edit_button", parent_code="molecular.page.detection_synthesis",
               sort_order=443, message="没有权限编辑检测与合成"),
        page("molecular.page.group_a", "A组构建", resource="group_a",
             route_path="/molecular-cell/group-a", sort_order=444, message="没有权限访问 A组构建"),
        action("molecular.group_a.handoff", "A组构建交接", resource="group_a", action="handoff",
               ui_key="molecular.group_a.handoff_button", parent_code="molecular.page.group_a",
               sort_order=445, message="没有权限交接 A组构建"),
        action("molecular.group_a.place_from_synthesis", "改造单下到A组", resource="group_a", action="place",
               ui_key="molecular.group_a.place_from_synthesis_button", parent_code="molecular.page.group_a",
               sort_order=446, message="没有权限把改造单下到A组"),
        page("molecular.page.cell_checkout", "出库审核页", resource="library_checkout",
             route_path="/molecular-cell/cell-checkout", sort_order=437, message="没有权限访问出库审核"),
        action("molecular.library.cell_checkout.review", "库管出库审核与质控", resource="library_checkout",
               action="review", ui_key="molecular.library.cell_checkout.review_button",
               parent_code="molecular.page.cell_checkout", sort_order=438, message="仅库管可审核出库与质控"),
        page("molecular.page.primer", "引物库", resource="primer", route_path="/molecular-cell/primer-library",
             sort_order=440, message="没有权限访问引物库"),
        action("molecular.primer.edit", "编辑引物库", resource="primer", action="edit",
               ui_key="molecular.primer.edit_button", parent_code="molecular.page.primer", sort_order=441,
               message="没有权限编辑引物库"),
    ),
    resources={
        "library": "文库工单",
        "library_detail": "文库工单",
        "library_file": "构建文件",
        "library_checkout": "冻存细胞出库",
        "transfection": "转染工单",
        "detection_synthesis": "检测与合成",
        "group_a": "A组构建",
        "primer": "引物库",
    },
    features=(
        menu("menu.molecular_cell", "分子与细胞", "控制分子与细胞模块菜单显示", sort_order=30, path="/molecular-cell",
             icon="lucide:dna"),
        menu("menu.molecular_cell.library", "文库构建", "控制文库构建页面显示", sort_order=10,
             path="/molecular-cell/library-construction", icon="lucide:library", parent_code="menu.molecular_cell"),
        menu("menu.molecular_cell.cell_checkout", "出库审核", "控制出库审核页面显示", sort_order=15,
             path="/molecular-cell/cell-checkout", icon="lucide:stamp", parent_code="menu.molecular_cell"),
        menu("menu.molecular_cell.transfection", "转染与表达", "控制转染与表达页面显示", sort_order=20,
             path="/molecular-cell/transfection", icon="lucide:test-tubes", parent_code="menu.molecular_cell"),
        menu("menu.molecular_cell.detection_synthesis", "检测与合成", "控制检测与合成页面显示", sort_order=21,
             path="/molecular-cell/detection-synthesis", icon="lucide:microscope", parent_code="menu.molecular_cell"),
        menu("menu.molecular_cell.group_a", "A组构建", "控制 A组构建页面显示", sort_order=22,
             path="/molecular-cell/group-a", icon="lucide:boxes", parent_code="menu.molecular_cell"),
        menu("menu.molecular_cell.primer", "引物库", "控制引物库页面显示", sort_order=5,
             path="/molecular-cell/primer-library", icon="lucide:flask-conical", parent_code="menu.molecular_cell"),
    ),
)
