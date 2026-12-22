from typing import Annotated, Literal

from fastapi import (
    APIRouter,
    Depends,
    File,
    Form,
    HTTPException,
    Query,
    UploadFile,
)
from fastapi.responses import FileResponse, Response, StreamingResponse
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.orm import Session

from core.response import success
from db.session import get_db
from integrations.drm_service import PREVIEW_HEADERS, PreviewHeader, encrypted_download, image_response
from models.system import SysUser
from modules.auth.dependencies import actor_name, get_current_user
from modules.auth.permissions import (
    UserContext,
    get_user_context,
    permission_denied,
    require,
    require_holder,
    require_managed_view,
)
from modules.molecular_cell.library_orders import cell_checkout, inbound, service
from modules.molecular_cell.library_orders.result_upload import (
    TRACE_EXTENSIONS,
    preview_extension,
)
from modules.molecular_cell.menu_unread.service import forget_now
from modules.molecular_cell.module_manage import library_manage_scope, remark_only_payload, require_module_manage
from modules.molecular_cell.permissions import (
    CELL_CHECKOUT_READ,
    CHECKOUT_REVIEW_PERMISSION,
    INBOUND_MANAGE_PERMISSION,
    INBOUND_READ,
    LIBRARY_MANAGE_TYPE_PERMISSIONS,
    TOTAL_ADMIN_PERMISSION,
    checkout_review_closed_access,
    closed_library_access,
    inbound_record_closed_access,
    library_edit_scope,
    library_type_scope,
)
from modules.molecular_cell.permissions import phage_ngs_sample_only as phage_ngs_sample_only_permission
from modules.system.audit_context import use_audit_action
from modules.system.audit_routes import audit, audit_quiet, permission_action
from utils.filter_values import DEFAULT_RECORDED_TARGET_LIMIT, MAX_RECORDED_TARGET_LIMIT
from utils.model_fields import fields_request_model

router = APIRouter()
PAGE_PERMISSION = "molecular.page.library"
EDIT_PERMISSION = "molecular.library.edit"
MANAGE_PERMISSION = "molecular.library.manage"
TYPE_MANAGE_PERMISSIONS = tuple(LIBRARY_MANAGE_TYPE_PERMISSIONS)
DETAIL_PERMISSION = "molecular.page.library_detail"
FILE_PERMISSION = "molecular.library.file.manage"
QC_CONCLUSION_FIELDS = {"qc_result", "qc_owner", "qc_on", "qc_note"}
HANDOFF_PERMISSIONS = (EDIT_PERMISSION, "discovery.workbench.edit")
NGS_HANDOFF_PERMISSIONS = (EDIT_PERMISSION, "discovery.ngs.edit", MANAGE_PERMISSION, TOTAL_ADMIN_PERMISSION, *TYPE_MANAGE_PERMISSIONS)


def _type_scope(context: UserContext = Depends(get_user_context)) -> service.TypeScope:
    return library_type_scope(context.permissions, context.is_superuser)


def _closed(context: UserContext | None = None):
    # 单测直接调路由函数时不会注入用户，保持未绑定、不额外收窄。
    if not isinstance(context, UserContext):
        return None
    return closed_library_access(context.permissions, context.is_superuser, context.job_no)


def _inbound_closed(context: UserContext | None = None):
    """只给入库记录的列表、看图、传图、删除。一键入库和文库构建仍用 _closed。"""
    if not isinstance(context, UserContext):
        return None
    return inbound_record_closed_access(context.permissions, context.is_superuser, context.job_no)


def _checkout_closed(context: UserContext | None = None):
    """只给出库审核的列表、导出、审核和质控。申请候选、提交和文库构建仍用 _closed。"""
    if not isinstance(context, UserContext):
        return None
    return checkout_review_closed_access(context.permissions, context.is_superuser, context.job_no)


def _edit_scope(context: UserContext) -> service.TypeScope:
    return library_edit_scope(context.permissions, context.is_superuser, context.job_no)


def _manages_library(context: UserContext) -> bool:
    scope = library_manage_scope(context)
    return scope is None or bool(scope)


def _require_library_manager(context: UserContext) -> service.TypeScope:
    """没有管理人范围时按原来的文库管理人码拒绝。有范围则交给具体工单再收窄。"""
    scope = library_manage_scope(context)
    if scope is not None and not scope:
        require_module_manage(context, "library")
    return scope


def _sample_only(context: UserContext = Depends(get_user_context)) -> bool:
    return phage_ngs_sample_only_permission(context.permissions, context.is_superuser)


OrderFields = fields_request_model("LibraryOrderFields", service.FIELDS)


class OrderSaveRequest(OrderFields):
    id: int | None = Field(default=None, gt=0)


class OrderUpdateItem(OrderFields):
    id: int = Field(gt=0)


class OrderBatchSaveRequest(BaseModel):
    items: list[OrderUpdateItem] = Field(min_length=1, max_length=service.MAX_BATCH_SAVE_ITEMS)


class PrimerPlateAssignItem(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: int = Field(gt=0)
    field: str = Field(min_length=1, max_length=64)
    primer_name: str = Field(min_length=1, max_length=128)


class PrimerPlateAssignRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    items: list[PrimerPlateAssignItem] = Field(min_length=1, max_length=96)


class LibraryInfoUploadItem(BaseModel):
    model_config = ConfigDict(extra="forbid")

    row: int = Field(ge=1, le=100000)
    target_name: str = Field(default="", max_length=4000)
    library_code: str = Field(default="", max_length=4000)
    rna_location: str = Field(default="", max_length=4000)
    cdna_location: str = Field(default="", max_length=4000)
    cdna_concentration: str = Field(default="", max_length=4000)
    fragment_size_bp: str = Field(default="", max_length=4000)
    h_primer_concentration: str = Field(default="", max_length=4000)
    k_primer_concentration: str = Field(default="", max_length=4000)
    l_primer_concentration: str = Field(default="", max_length=4000)
    library_concentration: str = Field(default="", max_length=4000)
    library_batch_no: str = Field(default="", max_length=4000)
    build_remark: str = Field(default="", max_length=4000)


class LibraryInfoUploadRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    items: list[LibraryInfoUploadItem] = Field(min_length=1, max_length=service.INFO_UPLOAD_LIMIT)


class OrderIdsRequest(BaseModel):
    ids: list[int] = Field(min_length=1, max_length=service.MAX_BATCH_SAVE_ITEMS)


class OrderListRequest(BaseModel):
    model_config = ConfigDict(extra="allow")


class OrderColumnValuesRequest(OrderListRequest):
    field: str = Field(min_length=1, max_length=64)
    value_keyword: str = Field(default="", max_length=128)
    value_limit: int = Field(default=200, ge=1, le=1000)
    value_order: Literal["value", "value_desc", "recent"] = "value"


class OrderIdRequest(BaseModel):
    id: int = Field(gt=0)


class InboundDeleteRequest(BaseModel):
    batch_key: str | None = None
    id: int | None = Field(default=None, gt=0)


class InboundImageDeleteRequest(BaseModel):
    id: int = Field(gt=0)


class HandoffItem(BaseModel):
    model_config = ConfigDict(extra="allow")

    build_type: str | None = None
    sample_source: str | None = None
    sample_type: str | None = None
    positive_cell_count: str | None = None


class HandoffRequest(BaseModel):
    discovery_workbench_id: int | None = Field(default=None, gt=0)
    discovery_id: str | None = None
    items: list[HandoffItem] = Field(min_length=1)


class CellCheckoutSelection(BaseModel):
    order_ids: list[int] = Field(default_factory=list, max_length=cell_checkout.MAX_ORDERS)
    filters: dict | None = None


class CellCheckoutSubmitRequest(CellCheckoutSelection):
    cell_bank_ids: list[int] = Field(min_length=1, max_length=5000)


class CellCheckoutListRequest(BaseModel):
    status: str | None = Field(default=None, max_length=16)
    page: int | None = Field(default=None, ge=1)
    limit: int | None = Field(default=None, ge=1, le=cell_checkout.MAX_REQUESTS)


class CellCheckoutReviewRequest(BaseModel):
    id: int = Field(gt=0)
    approve: bool
    note: str | None = Field(default=None, max_length=500)


class CellCheckoutItemQcRequest(BaseModel):
    qc_result: str | None = Field(default=None, max_length=16)
    qc_note: str | None = Field(default=None, max_length=500)


class FileListRequest(BaseModel):
    order_id: int = Field(gt=0)


class FilePreflightRequest(BaseModel):
    paths: list[str] = Field(min_length=1, max_length=service.MAX_UPLOAD_FILES)


class FileDeleteRequest(BaseModel):
    link_id: int | None = Field(default=None, gt=0)
    file_id: int | None = Field(default=None, gt=0)
    order_id: int | None = Field(default=None, gt=0)
    package_id: int | None = Field(default=None, gt=0)


class FileUpdateRequest(BaseModel):
    link_id: int = Field(gt=0)
    order_id: int = Field(gt=0)
    original_name: str | None = Field(default=None, max_length=255)
    is_final_qc: bool | None = None
    qc_regions: list[dict[str, float | str]] | None = None


def _is_qc_conclusion_only(payload: dict) -> bool:
    changed = set(payload) - {"id", "_expected"}
    return bool(changed) and changed <= QC_CONCLUSION_FIELDS


def _require_save(context: UserContext, qc_conclusion_only: bool, *, remark_only: bool = False) -> None:
    """只改已有工单的质检结论时，文库编辑或质检管理任一即可，日志记为质检操作；其余改动要文库编辑权限。只改备注时，模块管理人和总管理不必再有编辑码。"""
    if remark_only and _manages_library(context):
        use_audit_action(EDIT_PERMISSION)
        return
    if qc_conclusion_only:
        use_audit_action(FILE_PERMISSION)
        if not context.allows(EDIT_PERMISSION, FILE_PERMISSION):
            raise permission_denied(EDIT_PERMISSION)
    else:
        use_audit_action(EDIT_PERMISSION)
        context.require(EDIT_PERMISSION)


@router.get("/options", dependencies=[require(PAGE_PERMISSION, DETAIL_PERMISSION)])
def order_options(
    db: Session = Depends(get_db),
    context: UserContext = Depends(get_user_context),
    scope: service.TypeScope = Depends(_type_scope),
    sample_only: bool = Depends(_sample_only),
) -> dict:
    return success(service.get_options(
        db,
        scope,
        sample_only=sample_only,
        edit_scope=_edit_scope(context),
        manage_scope=library_manage_scope(context),
        closed=_closed(context),
    ))


@router.get("/recorded_targets", dependencies=[require(PAGE_PERMISSION)])
def recorded_targets(
    keyword: str = Query(default="", max_length=128),
    limit: int = Query(default=DEFAULT_RECORDED_TARGET_LIMIT, ge=1, le=MAX_RECORDED_TARGET_LIMIT),
    db: Session = Depends(get_db),
    context: UserContext = Depends(get_user_context),
    scope: service.TypeScope = Depends(_type_scope),
) -> dict:
    return success({"items": service.search_recorded_targets(db, keyword, limit, scope, closed=_closed(context))})


@router.post("/list", dependencies=[require(PAGE_PERMISSION)])
def list_orders(
    data: OrderListRequest | None = None,
    db: Session = Depends(get_db),
    context: UserContext = Depends(get_user_context),
    scope: service.TypeScope = Depends(_type_scope),
    sample_only: bool = Depends(_sample_only),
) -> dict:
    return success(service.get_list(
        db, data.model_dump() if data else {}, scope, sample_only=sample_only, closed=_closed(context),
    ))


@router.post("/column_values", dependencies=[require(PAGE_PERMISSION)])
def order_column_values(
    data: OrderColumnValuesRequest,
    db: Session = Depends(get_db),
    context: UserContext = Depends(get_user_context),
    scope: service.TypeScope = Depends(_type_scope),
    sample_only: bool = Depends(_sample_only),
) -> dict:
    return success(service.get_column_values(
        db, data.model_dump(), scope, sample_only=sample_only, closed=_closed(context),
    ))


@router.get("/by-discovery", dependencies=[require(*HANDOFF_PERMISSIONS)])
def by_discovery(
    discovery_workbench_id: int | None = Query(default=None),
    discovery_id: str | None = Query(default=None),
    db: Session = Depends(get_db),
    context: UserContext = Depends(get_user_context),
    scope: service.TypeScope = Depends(_type_scope),
    sample_only: bool = Depends(_sample_only),
) -> dict:
    return success(
        service.list_by_discovery(
            db,
            discovery_id=discovery_id,
            discovery_workbench_id=discovery_workbench_id,
            scope=scope,
            sample_only=sample_only,
            edit_scope=_edit_scope(context),
        )
    )


@router.post(
    "/save",
    dependencies=[
        audit(
            permission_action(EDIT_PERMISSION, "保存文库构建工单"),
            permission_action(FILE_PERMISSION, "保存文库质检结论"),
        ),
    ],
)
def save_order(
    data: OrderSaveRequest,
    db: Session = Depends(get_db),
    current_user: SysUser = Depends(get_current_user),
    context: UserContext = Depends(get_user_context),
    scope: service.TypeScope = Depends(_type_scope),
    sample_only: bool = Depends(_sample_only),
) -> dict:
    payload = data.model_dump(exclude_unset=True)
    _require_save(
        context,
        data.id is not None and _is_qc_conclusion_only(payload),
        remark_only=remark_only_payload(payload),
    )
    return success(service.save(
        db,
        payload,
        created_by=actor_name(current_user),
        scope=scope,
        sample_only=sample_only,
        can_manage_remark=_manages_library(context),
        edit_scope=_edit_scope(context),
        manage_scope=library_manage_scope(context),
        closed=_closed(context),
    ))


@router.post(
    "/apply_primer_plate",
    dependencies=[require(EDIT_PERMISSION, audit="按孔写入引物")],
)
def apply_primer_plate(
    data: PrimerPlateAssignRequest,
    db: Session = Depends(get_db),
    context: UserContext = Depends(get_user_context),
    scope: service.TypeScope = Depends(_type_scope),
    sample_only: bool = Depends(_sample_only),
) -> dict:
    context.require(EDIT_PERMISSION)
    return success(service.apply_primer_plate_names(
        db,
        [item.model_dump() for item in data.items],
        scope,
        sample_only,
        edit_scope=_edit_scope(context),
        closed=_closed(context),
    ))


@router.post(
    "/upload_info",
    dependencies=[require(EDIT_PERMISSION, audit="批量上传文库信息")],
)
def upload_library_info(
    data: LibraryInfoUploadRequest,
    db: Session = Depends(get_db),
    context: UserContext = Depends(get_user_context),
    scope: service.TypeScope = Depends(_type_scope),
    sample_only: bool = Depends(_sample_only),
) -> dict:
    context.require(EDIT_PERMISSION)
    return success(service.upload_library_info(
        db,
        [item.model_dump() for item in data.items],
        scope,
        sample_only,
        edit_scope=_edit_scope(context),
        closed=_closed(context),
    ))


@router.post(
    "/batch_save",
    dependencies=[
        audit(
            permission_action(EDIT_PERMISSION, "批量保存文库构建工单"),
            permission_action(FILE_PERMISSION, "批量保存文库质检结论"),
        ),
    ],
)
def batch_save_orders(
    data: OrderBatchSaveRequest,
    db: Session = Depends(get_db),
    context: UserContext = Depends(get_user_context),
    scope: service.TypeScope = Depends(_type_scope),
    sample_only: bool = Depends(_sample_only),
) -> dict:
    payloads = [item.model_dump(exclude_unset=True) for item in data.items]
    _require_save(
        context,
        all(_is_qc_conclusion_only(payload) for payload in payloads),
        remark_only=bool(payloads) and all(remark_only_payload(payload) for payload in payloads),
    )
    return success(service.batch_save(
        db,
        payloads,
        scope,
        sample_only=sample_only,
        can_manage_remark=_manages_library(context),
        edit_scope=_edit_scope(context),
        manage_scope=library_manage_scope(context),
        closed=_closed(context),
    ))


@router.post("/export_list", dependencies=[require(PAGE_PERMISSION)])
def export_orders(
    data: OrderListRequest | None = None,
    db: Session = Depends(get_db),
    context: UserContext = Depends(get_user_context),
    scope: service.TypeScope = Depends(_type_scope),
    sample_only: bool = Depends(_sample_only),
) -> Response:
    from utils.excel import xlsx_response

    output, filename = service.export_list_workbook(
        db, data.model_dump() if data else {}, scope, sample_only=sample_only, closed=_closed(context),
    )
    return xlsx_response(db, output, filename)


@router.post("/handoff", dependencies=[require(*HANDOFF_PERMISSIONS, audit="交接发现安排至文库构建")])
def handoff(
    data: HandoffRequest,
    db: Session = Depends(get_db),
    current_user: SysUser = Depends(get_current_user),
    context: UserContext = Depends(get_user_context),
    scope: service.TypeScope = Depends(_type_scope),
    sample_only: bool = Depends(_sample_only),
) -> dict:
    return success(
        service.handoff(
            db,
            data.model_dump(),
            created_by=actor_name(current_user),
            scope=scope,
            sample_only=sample_only,
            edit_scope=_edit_scope(context),
        )
    )


@router.post("/handoff_phage", dependencies=[
    require(MANAGE_PERMISSION, TOTAL_ADMIN_PERMISSION, *TYPE_MANAGE_PERMISSIONS, audit="噬菌体展示交接至噬菌体文库构建数据"),
])
def handoff_phage(
    data: OrderIdRequest,
    db: Session = Depends(get_db),
    current_user: SysUser = Depends(get_current_user),
    context: UserContext = Depends(get_user_context),
    scope: service.TypeScope = Depends(_type_scope),
) -> dict:
    return success(service.handoff_to_phage(
        db, data.id, scope=scope, manage_scope=_require_library_manager(context),
        actor=actor_name(current_user), closed=_closed(context),
    ))


@router.post("/delete", dependencies=[require(EDIT_PERMISSION, MANAGE_PERMISSION, TOTAL_ADMIN_PERMISSION, *TYPE_MANAGE_PERMISSIONS, audit="删除文库构建工单")])
def delete_order(
    data: OrderIdRequest,
    db: Session = Depends(get_db),
    context: UserContext = Depends(get_user_context),
    scope: service.TypeScope = Depends(_type_scope),
) -> dict:
    manage_scope = _require_library_manager(context)
    result = service.delete_order(db, data.id, scope, manage_scope=manage_scope, closed=_closed(context))
    forget_now(db, "library", [data.id])
    return success(result)


@router.post(
    "/cell_checkout/candidates",
    dependencies=[require(EDIT_PERMISSION), audit_quiet("查询可出库冻存细胞", "library_checkout")],
)
def cell_checkout_candidates(
    data: CellCheckoutSelection,
    db: Session = Depends(get_db),
    context: UserContext = Depends(get_user_context),
    scope: service.TypeScope = Depends(_type_scope),
) -> dict:
    return success(
        cell_checkout.candidates(
            db,
            data.model_dump(),
            scope,
            include_location=context.is_superuser or CHECKOUT_REVIEW_PERMISSION in context.permissions,
            closed=_closed(context),
        )
    )


@router.post("/cell_checkout/submit", dependencies=[require(EDIT_PERMISSION, audit="提交冻存细胞出库申请")])
def cell_checkout_submit(
    data: CellCheckoutSubmitRequest,
    db: Session = Depends(get_db),
    current_user: SysUser = Depends(get_current_user),
    context: UserContext = Depends(get_user_context),
    scope: service.TypeScope = Depends(_type_scope),
) -> dict:
    return success(
        cell_checkout.submit(
            db,
            data.model_dump(),
            actor_name(current_user),
            scope,
            include_location=context.is_superuser or CHECKOUT_REVIEW_PERMISSION in context.permissions,
            closed=_closed(context),
        )
    )


@router.get("/cell_checkout/list", dependencies=[require_managed_view(*CELL_CHECKOUT_READ)])
def cell_checkout_list_get(
    status: Annotated[str | None, Query(max_length=16)] = None,
    db: Session = Depends(get_db),
    context: UserContext = Depends(get_user_context),
    scope: service.TypeScope = Depends(_type_scope),
    page: Annotated[int | None, Query(ge=1)] = None,
    limit: Annotated[int | None, Query(ge=1, le=cell_checkout.MAX_REQUESTS)] = None,
) -> dict:
    return success(
        cell_checkout.list_requests(
            db,
            {"status": status, "page": page, "limit": limit},
            scope,
            include_location=context.allows(CHECKOUT_REVIEW_PERMISSION),
            closed=_checkout_closed(context),
        )
    )


@router.post("/cell_checkout/list", dependencies=[require_managed_view(*CELL_CHECKOUT_READ)])
def cell_checkout_list(
    data: CellCheckoutListRequest | None = None,
    db: Session = Depends(get_db),
    context: UserContext = Depends(get_user_context),
    scope: service.TypeScope = Depends(_type_scope),
) -> dict:
    return success(
        cell_checkout.list_requests(
            db,
            data.model_dump() if data else {},
            scope,
            include_location=context.allows(CHECKOUT_REVIEW_PERMISSION),
            closed=_checkout_closed(context),
        )
    )


class CellCheckoutExportRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    ids: list[int] = Field(default_factory=list, max_length=cell_checkout.MAX_REQUESTS)


@router.post("/cell_checkout/export", dependencies=[require_managed_view(*CELL_CHECKOUT_READ)])
def cell_checkout_export(
    data: CellCheckoutExportRequest,
    db: Session = Depends(get_db),
    context: UserContext = Depends(get_user_context),
    scope: service.TypeScope = Depends(_type_scope),
):
    return cell_checkout.export_requests(
        db,
        data.ids,
        scope,
        include_location=context.allows(CHECKOUT_REVIEW_PERMISSION),
        closed=_checkout_closed(context),
    )


@router.post("/cell_checkout/review", dependencies=[require_holder(CHECKOUT_REVIEW_PERMISSION, include_total_admin=False, audit="审核冻存细胞出库")])
def cell_checkout_review(
    data: CellCheckoutReviewRequest,
    db: Session = Depends(get_db),
    current_user: SysUser = Depends(get_current_user),
    context: UserContext = Depends(get_user_context),
    scope: service.TypeScope = Depends(_type_scope),
) -> dict:
    return success(cell_checkout.review(
        db, data.id, data.approve, actor_name(current_user), data.note, scope, closed=_checkout_closed(context),
    ))


@router.post(
    "/cell_checkout/items/{item_id}/qc",
    dependencies=[require_holder(CHECKOUT_REVIEW_PERMISSION, include_total_admin=False, audit="保存出库细胞质控")],
)
def cell_checkout_item_qc(
    item_id: int,
    data: CellCheckoutItemQcRequest,
    db: Session = Depends(get_db),
    context: UserContext = Depends(get_user_context),
    scope: service.TypeScope = Depends(_type_scope),
) -> dict:
    return success(cell_checkout.save_item_qc(
        db, item_id, data.qc_result, data.qc_note, scope, closed=_checkout_closed(context),
    ))


@router.post(
    "/cell_checkout/items/{item_id}/qc_images",
    dependencies=[require_holder(CHECKOUT_REVIEW_PERMISSION, include_total_admin=False, audit="上传出库细胞质控图片")],
)
def cell_checkout_item_qc_image_upload(
    item_id: int,
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
    context: UserContext = Depends(get_user_context),
    scope: service.TypeScope = Depends(_type_scope),
) -> dict:
    return success(cell_checkout.add_item_qc_image(db, item_id, file, scope, closed=_checkout_closed(context)))


@router.delete(
    "/cell_checkout/items/{item_id}/qc_images/{file_name}",
    dependencies=[require_holder(CHECKOUT_REVIEW_PERMISSION, include_total_admin=False, audit="删除出库细胞质控图片")],
)
def cell_checkout_item_qc_image_delete(
    item_id: int,
    file_name: str,
    db: Session = Depends(get_db),
    context: UserContext = Depends(get_user_context),
    scope: service.TypeScope = Depends(_type_scope),
) -> dict:
    return success(cell_checkout.remove_item_qc_image(db, item_id, file_name, scope, closed=_checkout_closed(context)))


@router.get(
    "/cell_checkout/items/{item_id}/qc_images/{file_name}",
    dependencies=[require_managed_view(*CELL_CHECKOUT_READ)],
)
def cell_checkout_item_qc_image_get(
    item_id: int,
    file_name: str,
    db: Session = Depends(get_db),
    context: UserContext = Depends(get_user_context),
    scope: service.TypeScope = Depends(_type_scope),
    preview: PreviewHeader = False,
) -> Response:
    path, name = cell_checkout.get_item_qc_image(db, item_id, file_name, scope, closed=_checkout_closed(context))
    return image_response(db, path, name, preview)


@router.post(
    "/cell_checkout/requests/{request_id}/qc_images",
    dependencies=[require_holder(CHECKOUT_REVIEW_PERMISSION, include_total_admin=False, audit="上传出库整批质控图片")],
)
def cell_checkout_request_qc_image_upload(
    request_id: int,
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
    context: UserContext = Depends(get_user_context),
    scope: service.TypeScope = Depends(_type_scope),
) -> dict:
    return success(cell_checkout.add_request_qc_image(db, request_id, file, scope, closed=_checkout_closed(context)))


@router.delete(
    "/cell_checkout/requests/{request_id}/qc_images/{file_name}",
    dependencies=[require_holder(CHECKOUT_REVIEW_PERMISSION, include_total_admin=False, audit="删除出库整批质控图片")],
)
def cell_checkout_request_qc_image_delete(
    request_id: int,
    file_name: str,
    db: Session = Depends(get_db),
    context: UserContext = Depends(get_user_context),
    scope: service.TypeScope = Depends(_type_scope),
) -> dict:
    return success(cell_checkout.remove_request_qc_image(db, request_id, file_name, scope, closed=_checkout_closed(context)))


@router.get(
    "/cell_checkout/requests/{request_id}/qc_images/{file_name}",
    dependencies=[require_managed_view(*CELL_CHECKOUT_READ)],
)
def cell_checkout_request_qc_image_get(
    request_id: int,
    file_name: str,
    db: Session = Depends(get_db),
    context: UserContext = Depends(get_user_context),
    scope: service.TypeScope = Depends(_type_scope),
    preview: PreviewHeader = False,
) -> Response:
    path, name = cell_checkout.get_request_qc_image(db, request_id, file_name, scope, closed=_checkout_closed(context))
    return image_response(db, path, name, preview)


@router.post("/files/list", dependencies=[require(DETAIL_PERMISSION), audit_quiet("刷新质检核对", "library_file")])
def file_list(
    data: FileListRequest,
    db: Session = Depends(get_db),
    context: UserContext = Depends(get_user_context),
    scope: service.TypeScope = Depends(_type_scope),
    sample_only: bool = Depends(_sample_only),
) -> dict:
    return success(service.list_files(
        db, data.order_id, scope, sample_only=sample_only, closed=_closed(context),
    ))


@router.post("/files/upload_batch", dependencies=[require(FILE_PERMISSION, audit="批量上传文库构建结果")])
def file_upload_batch(
    files: list[UploadFile] = File(...),
    paths: list[str] = Form(default=[]),
    order_id: int | None = Form(default=None),
    db: Session = Depends(get_db),
    current_user: SysUser = Depends(get_current_user),
    context: UserContext = Depends(get_user_context),
    scope: service.TypeScope = Depends(_type_scope),
) -> dict:
    del scope
    return success(
        service.upload_batch(
            db,
            files,
            paths,
            actor_name(current_user),
            order_id,
            _edit_scope(context),
            closed=_closed(context),
        )
    )


@router.post(
    "/files/preflight",
    dependencies=[require(FILE_PERMISSION), audit_quiet("预检文库构建结果路径", "library_file")],
)
def file_preflight(
    data: FilePreflightRequest,
    db: Session = Depends(get_db),
    context: UserContext = Depends(get_user_context),
    scope: service.TypeScope = Depends(_type_scope),
) -> dict:
    del scope
    return success(service.preflight_upload(db, data.paths, _edit_scope(context), closed=_closed(context)))


@router.post("/files/delete", dependencies=[require(FILE_PERMISSION, audit="删除文库构建结果文件")])
def file_delete(
    data: FileDeleteRequest,
    db: Session = Depends(get_db),
    context: UserContext = Depends(get_user_context),
    scope: service.TypeScope = Depends(_type_scope),
) -> dict:
    del scope
    write_scope = _edit_scope(context)
    if (data.package_id or data.file_id) and not data.order_id:
        raise HTTPException(status_code=422, detail="请指定工单")
    if data.package_id:
        return success(
            service.delete_package(db, data.order_id, data.package_id, write_scope, closed=_closed(context))
        )
    if data.file_id:
        return success(
            service.delete_stored_file(db, data.order_id, data.file_id, write_scope, closed=_closed(context))
        )
    if not data.link_id:
        raise HTTPException(status_code=422, detail="请选择要删除的文件")
    return success(service.delete_file(db, data.link_id, data.order_id, write_scope, closed=_closed(context)))


@router.post("/files/update", dependencies=[require(FILE_PERMISSION, audit="更新文库构建结果文件标记")])
def file_update(
    data: FileUpdateRequest,
    db: Session = Depends(get_db),
    context: UserContext = Depends(get_user_context),
    scope: service.TypeScope = Depends(_type_scope),
) -> dict:
    del scope
    payload = data.model_dump(exclude_unset=True)
    return success(
        service.update_file_link(
            db,
            data.link_id,
            data.order_id,
            payload,
            _edit_scope(context),
            closed=_closed(context),
        )
    )


@router.get("/files/download", dependencies=[require(DETAIL_PERMISSION)])
def file_download(
    id: int | None = Query(default=None),
    file_id: int | None = Query(default=None),
    preview: bool = False,
    thumb: bool = False,
    w: int = Query(default=400, ge=32, le=1600),
    h: int = Query(default=400, ge=32, le=1600),
    db: Session = Depends(get_db),
    context: UserContext = Depends(get_user_context),
    scope: service.TypeScope = Depends(_type_scope),
    inline: PreviewHeader = False,
):
    if file_id:
        original_name, file_path = service.get_stored_file(db, file_id, scope, closed=_closed(context))
    elif id:
        record, file_path = service.get_download_record(db, id, scope, closed=_closed(context))
        original_name = record.original_name
    else:
        raise ValueError("缺少文件")
    if inline and thumb:
        thumbnail = service.create_thumbnail(file_path, w, h)
        if thumbnail:
            output, media_type = thumbnail
            return StreamingResponse(output, media_type=media_type, headers=PREVIEW_HEADERS)
    recognized = TRACE_EXTENSIONS | service.INLINE_PREVIEW_EXTENSIONS
    suffix = preview_extension(file_path.name, original_name, recognized)
    if preview and suffix in TRACE_EXTENSIONS:
        return service.read_trace_preview(file_path)
    if inline and preview and suffix in service.INLINE_PREVIEW_EXTENSIONS:
        return FileResponse(file_path, filename=original_name, headers=PREVIEW_HEADERS)
    return encrypted_download(db, file_path, original_name)


@router.post("/inbound", dependencies=[require(EDIT_PERMISSION, audit="文库一键入库")])
def inbound_orders(
    data: OrderIdsRequest,
    db: Session = Depends(get_db),
    context: UserContext = Depends(get_user_context),
    scope: service.TypeScope = Depends(_type_scope),
) -> dict:
    del scope
    return success(inbound.inbound_checked(db, data.ids, _edit_scope(context), closed=_closed(context)))


@router.post("/handoff_ngs", dependencies=[require(*NGS_HANDOFF_PERMISSIONS, audit="文库一键交NGS")])
def handoff_ngs_orders(
    data: OrderIdsRequest,
    db: Session = Depends(get_db),
    current_user: SysUser = Depends(get_current_user),
    context: UserContext = Depends(get_user_context),
    scope: service.TypeScope = Depends(_type_scope),
) -> dict:
    del scope
    manage_scope = _require_library_manager(context)
    result = inbound.handoff_checked(
        db, data.ids, created_by=actor_name(current_user), scope=manage_scope, closed=_closed(context),
    )
    forget_now(db, "library", [item.get("id") for item in result.get("handed") or []])
    return success(result)


@router.post(
    "/inbound_records",
    dependencies=[
        require_managed_view(*INBOUND_READ),
        audit_quiet("查看NGS入库记录", "molecular_library_order"),
    ],
)
def inbound_records(
    db: Session = Depends(get_db),
    context: UserContext = Depends(get_user_context),
    scope: service.TypeScope = Depends(_type_scope),
) -> dict:
    return success(inbound.list_records(db, scope, closed=_inbound_closed(context)))


@router.post("/inbound_images", dependencies=[require_holder(INBOUND_MANAGE_PERMISSION, audit="上传NGS入库图片")])
def upload_inbound_images(
    batch_key: str = Form(),
    files: list[UploadFile] = File(),
    db: Session = Depends(get_db),
    current_user: SysUser = Depends(get_current_user),
    context: UserContext = Depends(get_user_context),
    scope: service.TypeScope = Depends(_type_scope),
) -> dict:
    del scope
    return success(
        inbound.upload_images(
            db,
            batch_key,
            files,
            uploaded_by=actor_name(current_user),
            scope=_edit_scope(context),
            closed=_inbound_closed(context),
        )
    )


@router.post("/inbound_image_delete", dependencies=[require_holder(INBOUND_MANAGE_PERMISSION, audit="删除NGS入库图片")])
def delete_inbound_image(
    data: InboundImageDeleteRequest,
    db: Session = Depends(get_db),
    context: UserContext = Depends(get_user_context),
    scope: service.TypeScope = Depends(_type_scope),
) -> dict:
    del scope
    return success(
        inbound.delete_image(
            db,
            data.id,
            scope=_edit_scope(context),
            closed=_inbound_closed(context),
        )
    )


@router.post("/inbound_delete", dependencies=[require_holder(INBOUND_MANAGE_PERMISSION, audit="删除NGS入库记录")])
def delete_inbound_records(
    data: InboundDeleteRequest,
    db: Session = Depends(get_db),
    context: UserContext = Depends(get_user_context),
    scope: service.TypeScope = Depends(_type_scope),
) -> dict:
    del scope
    return success(
        inbound.delete_records(
            db,
            batch_key=data.batch_key,
            inbound_id=data.id,
            scope=_edit_scope(context),
            closed=_inbound_closed(context),
        )
    )


@router.get("/inbound_images/{image_id}", dependencies=[require_managed_view(*INBOUND_READ)])
def download_inbound_image(
    image_id: int,
    db: Session = Depends(get_db),
    context: UserContext = Depends(get_user_context),
    scope: service.TypeScope = Depends(_type_scope),
    preview: PreviewHeader = False,
):
    original_name, file_path = inbound.image_file(db, image_id, scope, closed=_inbound_closed(context))
    return image_response(db, file_path, original_name, preview)
