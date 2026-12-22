from collections.abc import Collection
from dataclasses import dataclass

from core.module_spec import ModuleAccess, action, data, job, menu, page

# 管理人菜单及动作按分子与细胞总管理人码或各模块管理人码判定；审核动作不使用总管理身份兜底。
TOTAL_ADMIN_PERMISSION = "molecular.total_admin"
INBOUND_VIEW_PERMISSION = "molecular.library_inbound.view"
CHECKOUT_VIEW_PERMISSION = "molecular.cell_checkout.view"
MRNA_CHECKOUT_VIEW_PERMISSION = "molecular.mrna.checkout.view"
INBOUND_MANAGE_PERMISSION = "molecular.library_inbound.manage"
CHECKOUT_MANAGE_PERMISSION = "molecular.cell_checkout.manage"
CHECKOUT_REVIEW_PERMISSION = "molecular.library.cell_checkout.review"
MRNA_CHECKOUT_REVIEW_PERMISSION = "molecular.mrna.checkout.review"
DETECTION_HANDOFF_PERMISSION = "molecular.detection_synthesis.handoff"
LNP_WEEKLY_REJECT_PERMISSION = "molecular.lnp_weekly.reject"
INBOUND_READ = (INBOUND_VIEW_PERMISSION, INBOUND_MANAGE_PERMISSION)
CELL_CHECKOUT_READ = (CHECKOUT_VIEW_PERMISSION, CHECKOUT_REVIEW_PERMISSION, CHECKOUT_MANAGE_PERMISSION)
MRNA_CHECKOUT_READ = (MRNA_CHECKOUT_VIEW_PERMISSION, MRNA_CHECKOUT_REVIEW_PERMISSION, CHECKOUT_MANAGE_PERMISSION)

# 开放建库类型：持有 molecular.library.type.all 时开放全部非保密类型；
# 持有具体 molecular.library.type.* 时按正向并集累加，多角色叠加不会因交集缩权或因配齐 7 种变空集。
LIBRARY_TYPE_ALL_PERMISSION = "molecular.library.type.all"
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
# 按建库类型的管理人码（不进角色包）。
# 有这个码的人：管理人动作与未读只落在对应类型；查看和普通内容编辑仍按上面的类型码。
LIBRARY_MANAGE_TYPE_PERMISSIONS = {
    "molecular.library.manage_type.plate_single_cell": "plate_single_cell",
    "molecular.library.manage_type.phage_display": "phage_display",
}
# 有这个码、又没有噬菌体 NGS 类型码（或全部类型码）的人可以新建噬菌体 NGS，但只返回样品项。
PHAGE_NGS_SAMPLE_PERMISSION = "molecular.library.phage_ngs.sample"
# 保密建库类型（混管 H/K/L、混管 Barcode、浆细胞 Nano、浆细胞 Lite）显式个人权限，禁止放入权限包。
# 入库管理人只在 NGS 入库记录页另走 inbound_record_closed_access；出库管理人或细胞审核人在出库审核页另走 checkout_review_closed_access。
CLOSED_LIBRARY_SLICES = ("pooled_bcr", "pooled_barcode", "plasma_nano", "plasma_lite")
CLOSED_LIBRARY_VIEW_PERMISSION = "molecular.library.closed_types.view"
CLOSED_LIBRARY_EDIT_PERMISSION = "molecular.library.closed_types.edit"


@dataclass(frozen=True)
class ClosedLibraryAccess:
    """按保密建库显式权限算出来的查看/编辑切片。超级管理员不走这个对象。"""

    view: frozenset[str]
    edit: frozenset[str]


def closed_library_access(
    permissions: Collection[str],
    is_superuser: bool,
    job_no: str | None = None,
) -> ClosedLibraryAccess | None:
    """None 表示不收窄（仅超级管理员）。非超级管理员仅凭显式保密建库权限放行。"""
    del job_no
    if is_superuser:
        return None
    held = set(permissions)
    keys = frozenset(CLOSED_LIBRARY_SLICES)
    can_edit = CLOSED_LIBRARY_EDIT_PERMISSION in held
    can_view = can_edit or CLOSED_LIBRARY_VIEW_PERMISSION in held
    return ClosedLibraryAccess(
        view=keys if can_view else frozenset(),
        edit=keys if can_edit else frozenset(),
    )


def inbound_record_closed_access(
    permissions: Collection[str],
    is_superuser: bool,
    job_no: str | None = None,
) -> ClosedLibraryAccess | None:
    """NGS 入库记录页：持入库管理人码的人能看、传图、删除这四类，含浆细胞其它样品。

    超级管理员仍不收窄。没有这个码的人与文库构建同一套工号名单。
    不改 CLOSED_LIBRARY_VIEW_JOBS / CLOSED_LIBRARY_EDIT_JOBS，文库构建不走这里。
    """
    access = closed_library_access(permissions, is_superuser, job_no)
    if access is None or INBOUND_MANAGE_PERMISSION not in set(permissions):
        return access
    keys = frozenset(CLOSED_LIBRARY_SLICES)
    return ClosedLibraryAccess(view=keys, edit=keys)


def checkout_review_closed_access(
    permissions: Collection[str],
    is_superuser: bool,
    job_no: str | None = None,
) -> ClosedLibraryAccess | None:
    """出库审核页：持出库管理人码或细胞审核码的人能看、能审这四类。

    超级管理员仍不收窄。只有查看码、没有这两个码的人与文库构建同一套工号名单。
    编辑集合保持原文库名单，浆细胞样品类型空着或不是 Nano/Lite 的仍只给两个负责人。
    不改 CLOSED_LIBRARY_VIEW_JOBS / CLOSED_LIBRARY_EDIT_JOBS，文库构建不走这里。
    """
    access = closed_library_access(permissions, is_superuser, job_no)
    if access is None:
        return access
    held = set(permissions)
    if CHECKOUT_MANAGE_PERMISSION not in held and CHECKOUT_REVIEW_PERMISSION not in held:
        return access
    return ClosedLibraryAccess(view=frozenset(CLOSED_LIBRARY_SLICES), edit=access.edit)


def closed_library_slice(build_type: str | None, sample_type: str | None) -> str | None:
    """工单落在哪一片。浆细胞以外的样品类型返回 plasma_other；不是这四类返回 None。"""
    if build_type == "pooled_bcr":
        return "pooled_bcr"
    if build_type == "pooled_barcode":
        return "pooled_barcode"
    if build_type != "plasma_ngs":
        return None
    text = str(sample_type or "").strip()
    if text == "nano":
        return "plasma_nano"
    if text == "lite":
        return "plasma_lite"
    return "plasma_other"


def _closed_slice_allowed(allowed: frozenset[str], build_type: str | None, sample_type: str | None) -> bool:
    key = closed_library_slice(build_type, sample_type)
    if key is None:
        return True
    if key == "plasma_other":
        return "plasma_nano" in allowed and "plasma_lite" in allowed
    return key in allowed


def closed_library_can_view(
    access: ClosedLibraryAccess | None,
    build_type: str | None,
    sample_type: str | None,
) -> bool:
    if access is None:
        return True
    key = closed_library_slice(build_type, sample_type)
    if key is None:
        return True
    # 样品类型空着或不是 Nano/Lite 的，只有两个负责人能看。
    if key == "plasma_other":
        return "plasma_nano" in access.edit and "plasma_lite" in access.edit
    return key in access.view


def closed_library_can_edit(
    access: ClosedLibraryAccess | None,
    build_type: str | None,
    sample_type: str | None,
) -> bool:
    if access is None:
        return True
    return _closed_slice_allowed(access.edit, build_type, sample_type)


def phage_ngs_sample_only(permissions: Collection[str], is_superuser: bool) -> bool:
    """可以新建噬菌体 NGS，并且只看样品项。超级管理员、全类型码和已有噬菌体 NGS 类型码的人看全部。"""
    if is_superuser or LIBRARY_TYPE_ALL_PERMISSION in permissions:
        return False
    return (
        PHAGE_NGS_SAMPLE_PERMISSION in permissions
        and "molecular.library.type.phage_ngs" not in permissions
    )


def library_manage_types(permissions: Collection[str], is_superuser: bool) -> frozenset[str] | None:
    """有按类型管理人码时返回这些类型。没有则 None，调用方按原来的 library.manage 处理。

    超级管理员的权限列表含全部码，但不靠这个码变成管理人，也不收窄编辑。
    """
    if is_superuser:
        return None
    types = frozenset(
        build_type for code, build_type in LIBRARY_MANAGE_TYPE_PERMISSIONS.items() if code in permissions
    )
    return types or None


def library_edit_scope(
    permissions: Collection[str],
    is_superuser: bool,
    job_no: str | None = None,
) -> frozenset[str] | None:
    """普通工单内容与质检编辑范围。按可查看的建库类型码走，不因按类型管理人码收窄（管理人动作另走 library_manage_scope）。"""
    del job_no
    if is_superuser:
        return None
    return library_type_scope(permissions, False)


def library_type_scope(permissions: Collection[str], is_superuser: bool) -> frozenset[str] | None:
    """正向并集计算建库类型范围：
    - 超级管理员或持有 molecular.library.type.all：不限开放类型（None），即使叠加单类型角色也不收窄；
    - 持有具体 molecular.library.type.*：返回对应类型的并集（配齐 7 种即返回全部 7 种，不再返回空集）；
    - 未持任何类型码：兼容无类型码调用方返回 None（仅持 phage_ngs.sample 时排除噬菌体 NGS 全量列）。
    """
    if is_superuser or LIBRARY_TYPE_ALL_PERMISSION in permissions:
        return None
    types = frozenset(build_type for code, build_type in LIBRARY_TYPE_PERMISSIONS.items() if code in permissions)
    if not types:
        if phage_ngs_sample_only(permissions, is_superuser):
            return frozenset(set(LIBRARY_SCOPE_TYPES) - {"phage_ngs"})
        return None
    return types


ACCESS = ModuleAccess(
    module="molecular",
    permissions=(
        page("molecular.page.library", "文库构建", resource="library", route_path="/molecular-cell/library-construction",
             sort_order=430, message="没有权限访问文库构建"),
        action("molecular.library.edit", "编辑文库构建工单", resource="library", action="edit",
               ui_key="molecular.library.edit_button", parent_code="molecular.page.library", sort_order=431,
               message="没有权限编辑文库构建工单"),
        action(PHAGE_NGS_SAMPLE_PERMISSION, "新建噬菌体 NGS 并只看样品六项", resource="library",
               action="phage_ngs_sample", ui_key="molecular.library.phage_ngs.sample_button",
               parent_code="molecular.page.library", sort_order=432,
               message="没有权限新建噬菌体 NGS"),
        data(LIBRARY_TYPE_ALL_PERMISSION, "全部开放建库类型", resource="library",
             parent_code="molecular.page.library", sort_order=432, message="只能处理已授权的建库类型"),
        *(
            data(code, f"开放{LIBRARY_SCOPE_TYPES[build_type]}", resource="library",
                 parent_code="molecular.page.library", sort_order=432, message="只能处理已授权的建库类型")
            for code, build_type in LIBRARY_TYPE_PERMISSIONS.items()
        ),
        data(CLOSED_LIBRARY_VIEW_PERMISSION, "查看保密建库类型（混管/浆细胞Nano·Lite）", resource="library",
             parent_code="molecular.page.library", sort_order=432, message="没有权限查看保密建库类型"),
        action(CLOSED_LIBRARY_EDIT_PERMISSION, "编辑保密建库类型（混管/浆细胞Nano·Lite）", resource="library",
               action="edit", ui_key="molecular.library.closed_types.edit_button",
               parent_code="molecular.page.library", sort_order=432, message="没有权限编辑保密建库类型"),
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
        action("molecular.detection_synthesis.status_edit", "编辑检测单进度与产物结果", resource="detection_synthesis",
               action="status_edit", ui_key="molecular.detection_synthesis.status_edit_button",
               parent_code="molecular.page.detection_synthesis", sort_order=456,
               message="没有权限操作检测单进度与产物结果"),
        action(DETECTION_HANDOFF_PERMISSION, "检测与合成结题与交接", resource="detection_synthesis",
               action="handoff", ui_key="molecular.detection_synthesis.handoff_button",
               parent_code="molecular.page.detection_synthesis", sort_order=456,
               message="没有权限结题或交接"),
        page("molecular.page.group_a", "A组抗体改造", resource="group_a",
             route_path="/molecular-cell/group-a", sort_order=444, message="没有权限访问 A组抗体改造"),
        action("molecular.group_a.edit", "编辑A组抗体改造", resource="group_a", action="edit",
               ui_key="molecular.group_a.edit_button", parent_code="molecular.page.group_a",
               sort_order=457, message="没有权限编辑 A组抗体改造"),
        action("molecular.group_a.place_from_synthesis", "改造单下到A组", resource="group_a", action="place",
               ui_key="molecular.group_a.place_from_synthesis_button", parent_code="molecular.page.group_a",
               sort_order=446, message="没有权限把改造单下到A组"),
        page("molecular.page.group_b", "B组抗原细胞系质粒构建", resource="group_b",
             route_path="/molecular-cell/group-b", sort_order=452, message="没有权限访问 B组抗原细胞系质粒构建"),
        action("molecular.group_b.edit", "编辑B组抗原细胞系质粒构建", resource="group_b", action="edit",
               ui_key="molecular.group_b.edit_button", parent_code="molecular.page.group_b",
               sort_order=453, message="没有权限编辑 B组抗原细胞系质粒构建"),
        page("molecular.page.reference_drug", "对照药合成", resource="reference_drug",
             route_path="/molecular-cell/reference-drug", sort_order=454, message="没有权限访问对照药合成"),
        action("molecular.reference_drug.edit", "编辑对照药合成", resource="reference_drug", action="edit",
               ui_key="molecular.reference_drug.edit_button", parent_code="molecular.page.reference_drug",
               sort_order=455, message="没有权限编辑对照药合成"),
        page("molecular.page.lnp_order", "抗原LNP-mRNA下单", resource="lnp_order",
             route_path="/molecular-cell/lnp-order", sort_order=447, message="没有权限访问抗原LNP-mRNA下单"),
        action("molecular.lnp_order.edit", "编辑抗原LNP-mRNA下单", resource="lnp_order", action="edit",
               ui_key="molecular.lnp_order.edit_button", parent_code="molecular.page.lnp_order",
               sort_order=458, message="没有权限编辑抗原LNP-mRNA下单"),
        page("molecular.page.mrna_library", "mRNA库", resource="mrna_library",
             route_path="/molecular-cell/mrna-library", sort_order=448, message="没有权限访问mRNA库"),
        action("molecular.mrna_library.edit", "编辑mRNA库", resource="mrna_library", action="edit",
               ui_key="molecular.mrna_library.edit_button", parent_code="molecular.page.mrna_library",
               sort_order=459, message="没有权限编辑mRNA库"),
        action(MRNA_CHECKOUT_REVIEW_PERMISSION, "mRNA库出库审核", resource="mrna_library", action="review",
               ui_key="molecular.mrna.checkout.review_button", parent_code="molecular.page.mrna_library",
               sort_order=449, message="没有权限审核mRNA出库"),
        page("molecular.page.lnp_weekly", "每周LNP需求", resource="lnp_weekly",
             route_path="/molecular-cell/lnp-weekly", sort_order=450, message="没有权限访问每周LNP需求"),
        action("molecular.lnp_weekly.edit", "编辑每周LNP需求", resource="lnp_weekly", action="edit",
               ui_key="molecular.lnp_weekly.edit_button", parent_code="molecular.page.lnp_weekly",
               sort_order=460, message="没有权限编辑每周LNP需求"),
        action("molecular.lnp_weekly.confirm", "确认每周LNP需求", resource="lnp_weekly", action="confirm",
               ui_key="molecular.lnp_weekly.confirm_button", parent_code="molecular.page.lnp_weekly",
               sort_order=451, message="没有权限确认每周LNP需求"),
        action(LNP_WEEKLY_REJECT_PERMISSION, "驳回每周LNP需求", resource="lnp_weekly", action="reject",
               ui_key="molecular.lnp_weekly.reject_button", parent_code="molecular.page.lnp_weekly",
               sort_order=461, message="没有权限驳回每周需求"),
        action(INBOUND_VIEW_PERMISSION, "查看NGS入库记录与图片", resource="library", action="view",
               parent_code="molecular.page.library", sort_order=437, message="没有权限查看NGS入库记录"),
        action(CHECKOUT_VIEW_PERMISSION, "查看与导出细胞出库记录", resource="library_checkout", action="view",
               parent_code="molecular.page.library", sort_order=437, message="没有权限查看细胞出库记录"),
        action(MRNA_CHECKOUT_VIEW_PERMISSION, "查看与导出mRNA出库记录", resource="mrna_library", action="view",
               parent_code="molecular.page.mrna_library", sort_order=437, message="没有权限查看mRNA出库记录"),
        action(CHECKOUT_REVIEW_PERMISSION, "库管出库审核与质控", resource="library_checkout",
               action="review", ui_key="molecular.library.cell_checkout.review_button",
               parent_code=CHECKOUT_VIEW_PERMISSION, sort_order=438, message="仅库管可审核出库与质控"),
        page("molecular.page.primer", "引物库", resource="primer", route_path="/molecular-cell/primer-library",
             sort_order=440, message="没有权限访问引物库"),
        action("molecular.primer.edit", "编辑引物库", resource="primer", action="edit",
               ui_key="molecular.primer.edit_button", parent_code="molecular.page.primer", sort_order=441,
               message="没有权限编辑引物库"),
        action(TOTAL_ADMIN_PERMISSION, "分子与细胞总管理人", resource="library", action="manage",
               ui_key="molecular.total_admin_button", parent_code=None,
               sort_order=469, message="没有分子与细胞总管理人权限"),
        action("molecular.primer.manage", "引物库模块管理人", resource="primer", action="manage",
               ui_key="molecular.primer.manage_button", parent_code="molecular.page.primer",
               sort_order=470, message="没有引物库模块管理人权限"),
        action("molecular.library.manage", "文库构建模块管理人", resource="library", action="manage",
               ui_key="molecular.library.manage_button", parent_code="molecular.page.library",
               sort_order=471, message="没有文库构建模块管理人权限"),
        *(
            action(code, f"管理{LIBRARY_SCOPE_TYPES[build_type]}", resource="library", action="manage_type",
                   ui_key=f"{code}_button", parent_code="molecular.page.library", sort_order=480,
                   message=f"没有{LIBRARY_SCOPE_TYPES[build_type]}的文库管理人权限")
            for code, build_type in LIBRARY_MANAGE_TYPE_PERMISSIONS.items()
        ),
        action(INBOUND_MANAGE_PERMISSION, "NGS入库记录模块管理人", resource="library", action="manage",
               ui_key="molecular.library_inbound.manage_button", parent_code="molecular.page.library",
               sort_order=472, message="没有NGS入库记录模块管理人权限"),
        action(CHECKOUT_MANAGE_PERMISSION, "出库审核模块管理人", resource="library_checkout", action="manage",
               ui_key="molecular.cell_checkout.manage_button", parent_code=CHECKOUT_VIEW_PERMISSION,
               sort_order=473, message="没有出库审核模块管理人权限"),
        action("molecular.transfection.manage", "转染与表达模块管理人", resource="transfection", action="manage",
               ui_key="molecular.transfection.manage_button", parent_code="molecular.page.transfection",
               sort_order=474, message="没有转染与表达模块管理人权限"),
        action("molecular.detection_synthesis.manage", "检测与合成模块管理人", resource="detection_synthesis",
               action="manage", ui_key="molecular.detection_synthesis.manage_button",
               parent_code="molecular.page.detection_synthesis", sort_order=475,
               message="没有检测与合成模块管理人权限"),
        action("molecular.group_a.manage", "A组抗体改造模块管理人", resource="group_a", action="manage",
               ui_key="molecular.group_a.manage_button", parent_code="molecular.page.group_a",
               sort_order=476, message="没有A组抗体改造模块管理人权限"),
        action("molecular.group_b.manage", "B组构建模块管理人", resource="group_b", action="manage",
               ui_key="molecular.group_b.manage_button", parent_code="molecular.page.group_b",
               sort_order=477, message="没有B组构建模块管理人权限"),
        action("molecular.lnp_weekly.manage", "每周需求推送管理人", resource="lnp_weekly", action="manage",
               ui_key="molecular.lnp_weekly.manage_button", parent_code="molecular.page.lnp_weekly",
               sort_order=481, message="没有每周需求推送管理人权限"),
        action("molecular.lnp_order.manage", "抗原LNP下单管理人", resource="lnp_order", action="manage",
               ui_key="molecular.lnp_order.manage_button", parent_code="molecular.page.lnp_order",
               sort_order=482, message="没有抗原LNP下单管理人权限"),
        action("molecular.mrna_library.manage", "mRNA库管理人", resource="mrna_library", action="manage",
               ui_key="molecular.mrna_library.manage_button", parent_code="molecular.page.mrna_library",
               sort_order=483, message="没有mRNA库管理人权限"),
        action("molecular.reference_drug.manage", "对照药合成模块管理人", resource="reference_drug", action="manage",
               ui_key="molecular.reference_drug.manage_button", parent_code="molecular.page.reference_drug",
               sort_order=479, message="没有对照药合成模块管理人权限"),
    ),
    resources={
        "library": "文库工单",
        "library_detail": "文库工单",
        "library_file": "构建文件",
        "library_checkout": "冻存细胞出库",
        "transfection": "转染工单",
        "detection_synthesis": "检测与合成",
        "group_a": "A组抗体改造",
        "group_b": "B组抗原细胞系质粒构建",
        "reference_drug": "对照药合成",
        "lnp_order": "抗原LNP下单",
        "mrna_library": "mRNA库",
        "lnp_weekly": "每周LNP需求",
        "primer": "引物库",
    },
    features=(
        menu("menu.molecular_cell", "分子与细胞", "控制分子与细胞模块菜单显示", sort_order=30, path="/molecular-cell",
             icon="lucide:dna"),
        menu("menu.molecular_cell.library", "文库构建", "控制文库构建页面显示", sort_order=10,
             path="/molecular-cell/library-construction", icon="lucide:library", parent_code="menu.molecular_cell"),
        menu("menu.molecular_cell.library_inbound", "NGS入库记录", "控制 NGS 入库记录页面显示", sort_order=11,
             path="/molecular-cell/library-inbound", icon="lucide:warehouse", parent_code="menu.molecular_cell"),
        menu("menu.molecular_cell.cell_checkout", "出库审核", "控制出库审核页面显示", sort_order=15,
             path="/molecular-cell/cell-checkout", icon="lucide:stamp", parent_code="menu.molecular_cell"),
        menu("menu.molecular_cell.transfection", "转染与表达", "控制转染与表达页面显示", sort_order=20,
             path="/molecular-cell/transfection", icon="lucide:test-tubes", parent_code="menu.molecular_cell"),
        menu("menu.molecular_cell.detection_synthesis", "检测与合成", "控制检测与合成页面显示", sort_order=21,
             path="/molecular-cell/detection-synthesis", icon="lucide:microscope", parent_code="menu.molecular_cell"),
        menu("menu.molecular_cell.group_a", "A组抗体改造", "控制 A组抗体改造页面显示", sort_order=22,
             path="/molecular-cell/group-a", icon="lucide:boxes", parent_code="menu.molecular_cell"),
        menu("menu.molecular_cell.group_b", "B组抗原细胞系质粒构建", "控制 B组抗原细胞系质粒构建页面显示", sort_order=22,
             path="/molecular-cell/group-b", icon="lucide:hexagon", parent_code="menu.molecular_cell"),
        menu("menu.molecular_cell.lnp", "LNP-mRNA抗原制备", "控制 LNP-mRNA抗原制备模块显示", sort_order=23,
             path="/molecular-cell/lnp", icon="lucide:droplets", parent_code="menu.molecular_cell"),
        menu("menu.molecular_cell.lnp_order", "抗原 LNP-mRNA 下单", "控制抗原 LNP-mRNA 下单页面显示", sort_order=24,
             path="/molecular-cell/lnp-order", icon="lucide:droplets", parent_code="menu.molecular_cell.lnp"),
        menu("menu.molecular_cell.mrna_library", "mRNA 库", "控制 mRNA 库页面显示", sort_order=25,
             path="/molecular-cell/mrna-library", icon="lucide:warehouse", parent_code="menu.molecular_cell.lnp"),
        menu("menu.molecular_cell.lnp_weekly", "每周需求推送", "控制每周需求推送页面显示", sort_order=26,
             path="/molecular-cell/lnp-weekly", icon="lucide:calendar-check", parent_code="menu.molecular_cell.lnp"),
        menu("menu.molecular_cell.reference_drug", "对照药合成", "控制对照药合成页面显示", sort_order=27,
             path="/molecular-cell/reference-drug", icon="lucide:pill", parent_code="menu.molecular_cell"),
        job("job.lnp_weekly_push", "每周LNP需求", "每周一 9:00 刷新已有未确认行，不新建。中转页确认后才进入每周需求",
            sort_order=230, hour=9, minute=0, schedule="weekly", weekday=0),
        menu("menu.molecular_cell.primer", "引物库", "控制引物库页面显示", sort_order=5,
             path="/molecular-cell/primer-library", icon="lucide:flask-conical", parent_code="menu.molecular_cell"),
    ),
)
