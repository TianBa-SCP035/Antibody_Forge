from typing import Any, Literal

from fastapi import APIRouter, Depends, Query
from fastapi.responses import Response
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.orm import Session

from core.response import success
from db.session import get_db
from integrations.drm_service import encrypted_download
from models.system import SysUser
from modules.auth.dependencies import actor_name, get_current_user
from modules.auth.permissions import UserContext, get_user_context, require
from modules.molecular_cell.menu_unread.service import forget_now
from modules.molecular_cell.module_manage import (
    can_manage,
    library_manage_scope,
    remark_only_payload,
    require_module_manage,
    touches_manage,
)
from modules.molecular_cell.library_orders.service import bound_closed_library
from modules.molecular_cell.permissions import library_type_scope
from modules.molecular_cell.transfection import proteins, service
from modules.molecular_cell.permissions import LIBRARY_MANAGE_TYPE_PERMISSIONS, TOTAL_ADMIN_PERMISSION, library_type_scope
from modules.system.audit_routes import audit_quiet
from utils.excel import xlsx_response
from utils.filter_values import DEFAULT_RECORDED_TARGET_LIMIT, MAX_RECORDED_TARGET_LIMIT
from utils.model_fields import fields_request_model

router = APIRouter()
PAGE_PERMISSION = "molecular.page.transfection"
EDIT_PERMISSION = "molecular.transfection.edit"
MANAGE_PERMISSION = "molecular.transfection.manage"
LIBRARY_MANAGE_PERMISSION = "molecular.library.manage"
# 文库构建页面上把单细胞孔板交接过来。能点的是文库模块管理人；编辑码只留在依赖里，处理前仍要管理人。
LIBRARY_HANDOFF_PERMISSIONS = (
    EDIT_PERMISSION,
    "molecular.library.edit",
    LIBRARY_MANAGE_PERMISSION,
    TOTAL_ADMIN_PERMISSION,
    *LIBRARY_MANAGE_TYPE_PERMISSIONS,
)
_SCHEDULE_KEYS = ("transfected_on", "finished_on")


def _library_scope(context: UserContext = Depends(get_user_context)) -> service.TypeScope:
    return library_type_scope(context.permissions, context.is_superuser)


OrderFields = fields_request_model("TransfectionOrderFields", service.FIELDS)


class OrderSaveRequest(OrderFields):
    id: int | None = Field(default=None, gt=0)


class OrderUpdateItem(OrderFields):
    id: int = Field(gt=0)


class OrderBatchSaveRequest(BaseModel):
    items: list[OrderUpdateItem] = Field(min_length=1, max_length=service.MAX_BATCH_SAVE_ITEMS)


class ListRequest(BaseModel):
    model_config = ConfigDict(extra="allow")


class ColumnValuesRequest(ListRequest):
    field: str = Field(min_length=1, max_length=64)
    value_keyword: str = Field(default="", max_length=128)
    value_limit: int = Field(default=200, ge=1, le=1000)
    value_order: Literal["value", "value_desc", "recent"] = "value"


class OrderIdRequest(BaseModel):
    id: int = Field(gt=0)


class HandoffSynthesisRequest(BaseModel):
    id: int = Field(gt=0)
    fill_reserved: bool = False


class SynthesisMatchRequest(BaseModel):
    synthesis_code: str = Field(default="", max_length=64)


class LibraryHandoffRequest(BaseModel):
    library_order_id: int = Field(gt=0)


class ManualLayoutItem(BaseModel):
    row: int | None = Field(default=None, ge=1)
    position: Any = None
    protein_name: Any = None
    heavy_chain: Any = None
    light_chain: Any = None


class ManualLayoutRequest(BaseModel):
    order_id: int = Field(gt=0)
    header: list[Any] = Field(default_factory=list)
    items: list[ManualLayoutItem] = Field(default_factory=list, max_length=5000)


class ProteinImportItem(BaseModel):
    row: int | None = Field(default=None, ge=1)
    protein_name: Any = None
    heavy_chain: Any = None
    light_chain: Any = None


class ProteinImportRequest(BaseModel):
    order_id: int = Field(gt=0)
    items: list[ProteinImportItem] = Field(min_length=1, max_length=proteins.MAX_IMPORT_ROWS)



@router.get("/options", dependencies=[require(PAGE_PERMISSION)])
def order_options(db: Session = Depends(get_db)) -> dict:
    return success(service.get_options(db))


@router.get("/recorded_targets", dependencies=[require(PAGE_PERMISSION)])
def recorded_targets(
    keyword: str = Query(default="", max_length=128),
    limit: int = Query(default=DEFAULT_RECORDED_TARGET_LIMIT, ge=1, le=MAX_RECORDED_TARGET_LIMIT),
    db: Session = Depends(get_db),
) -> dict:
    return success({"items": service.search_recorded_targets(db, keyword, limit)})


@router.post("/list", dependencies=[require(PAGE_PERMISSION)])
def list_orders(data: ListRequest | None = None, db: Session = Depends(get_db)) -> dict:
    return success(service.get_list(db, data.model_dump() if data else {}))


@router.post("/column_values", dependencies=[require(PAGE_PERMISSION)])
def order_column_values(data: ColumnValuesRequest, db: Session = Depends(get_db)) -> dict:
    return success(service.get_column_values(db, data.model_dump()))


@router.post("/export_list", dependencies=[require(PAGE_PERMISSION)])
def export_orders(data: ListRequest | None = None, db: Session = Depends(get_db)) -> Response:
    output, filename = service.export_list_workbook(db, data.model_dump() if data else {})
    return xlsx_response(db, output, filename)


@router.post("/synthesis_matches", dependencies=[require(PAGE_PERMISSION), audit_quiet("按送测转码查询合成单", "transfection")])
def synthesis_match_list(data: SynthesisMatchRequest, db: Session = Depends(get_db)) -> dict:
    return success({"items": service.synthesis_matches(db, data.synthesis_code)})


def _manage_fields_only(payload: dict) -> bool:
    if payload.get("id") in (None, ""):
        return False
    return (set(payload) - {"id", "_expected"}) <= {*_SCHEDULE_KEYS, "remark"}


@router.post("/save", dependencies=[require(EDIT_PERMISSION, MANAGE_PERMISSION, TOTAL_ADMIN_PERMISSION, audit="保存转染工单")])
def save_order(
    data: OrderSaveRequest,
    db: Session = Depends(get_db),
    current_user: SysUser = Depends(get_current_user),
    context: UserContext = Depends(get_user_context),
) -> dict:
    payload = data.model_dump(exclude_unset=True)
    managed = touches_manage(payload, *_SCHEDULE_KEYS)
    manages = can_manage(context, "transfection")
    if managed:
        require_module_manage(context, "transfection")
    if not context.allows(EDIT_PERMISSION):
        if not ((_manage_fields_only(payload) or remark_only_payload(payload)) and manages):
            context.require(EDIT_PERMISSION)
    result = service.save(
        db,
        payload,
        created_by=actor_name(current_user),
        can_manage_remark=manages,
    )
    if managed:
        forget_now(db, "transfection", [result.get("id")])
    return success(result)


@router.post("/batch_save", dependencies=[require(EDIT_PERMISSION, MANAGE_PERMISSION, TOTAL_ADMIN_PERMISSION, audit="批量保存转染工单")])
def batch_save_orders(
    data: OrderBatchSaveRequest,
    db: Session = Depends(get_db),
    context: UserContext = Depends(get_user_context),
) -> dict:
    items = [item.model_dump(exclude_unset=True) for item in data.items]
    managed = [item for item in items if touches_manage(item, *_SCHEDULE_KEYS)]
    manages = can_manage(context, "transfection")
    if managed:
        require_module_manage(context, "transfection")
    if not context.allows(EDIT_PERMISSION):
        only_manage_fields = bool(items) and all(_manage_fields_only(item) for item in items)
        if not (only_manage_fields and manages):
            context.require(EDIT_PERMISSION)
    result = service.batch_save(db, items, can_manage_remark=manages)
    if managed:
        forget_now(db, "transfection", [item.get("id") for item in managed])
    return success(result)


@router.post("/delete", dependencies=[require(EDIT_PERMISSION, MANAGE_PERMISSION, TOTAL_ADMIN_PERMISSION, audit="删除转染工单")])
def delete_order(
    data: OrderIdRequest,
    db: Session = Depends(get_db),
    context: UserContext = Depends(get_user_context),
) -> dict:
    require_module_manage(context, "transfection")
    result = service.delete_order(db, data.id)
    forget_now(db, "transfection", [data.id])
    return success(result)


@router.post(
    "/handoff_library",
    dependencies=[require(*LIBRARY_HANDOFF_PERMISSIONS, audit="交接文库工单至转染与表达")],
)
def handoff_library(
    data: LibraryHandoffRequest,
    db: Session = Depends(get_db),
    current_user: SysUser = Depends(get_current_user),
    context: UserContext = Depends(get_user_context),
    scope: service.TypeScope = Depends(_library_scope),
) -> dict:
    del scope
    manage_scope = library_manage_scope(context)
    if manage_scope is not None and not manage_scope:
        require_module_manage(context, "library")
    with bound_closed_library(context.permissions, context.is_superuser, context.job_no):
        result = service.handoff_from_library(
            db, data.library_order_id, created_by=actor_name(current_user), scope=manage_scope
        )
    forget_now(db, "library", [data.library_order_id])
    return success(result)


@router.post("/conclude", dependencies=[require(EDIT_PERMISSION, MANAGE_PERMISSION, TOTAL_ADMIN_PERMISSION, audit="转染工单结题")])
def conclude_order(
    data: OrderIdRequest,
    db: Session = Depends(get_db),
    context: UserContext = Depends(get_user_context),
) -> dict:
    require_module_manage(context, "transfection")
    result = service.conclude(db, data.id)
    forget_now(db, "transfection", [data.id])
    return success(result)


@router.post("/handoff_detection", dependencies=[require(EDIT_PERMISSION, MANAGE_PERMISSION, TOTAL_ADMIN_PERMISSION, audit="交接转染工单至检测与合成")])
def handoff_detection(
    data: OrderIdRequest,
    db: Session = Depends(get_db),
    current_user: SysUser = Depends(get_current_user),
    context: UserContext = Depends(get_user_context),
) -> dict:
    require_module_manage(context, "transfection")
    result = service.handoff_to_detection(db, data.id, created_by=actor_name(current_user))
    forget_now(db, "transfection", [data.id])
    return success(result)


@router.post("/handoff_synthesis", dependencies=[require(EDIT_PERMISSION, MANAGE_PERMISSION, TOTAL_ADMIN_PERMISSION, audit="交接转染工单至合成与验证")])
def handoff_synthesis(
    data: HandoffSynthesisRequest,
    db: Session = Depends(get_db),
    current_user: SysUser = Depends(get_current_user),
    context: UserContext = Depends(get_user_context),
) -> dict:
    require_module_manage(context, "transfection")
    result = service.handoff_to_synthesis(
        db, data.id, created_by=actor_name(current_user), fill_reserved=data.fill_reserved
    )
    forget_now(db, "transfection", [data.id])
    return success(result)


@router.get("/files/{file_id}", dependencies=[require(PAGE_PERMISSION)])
def download_handoff_file(file_id: int, db: Session = Depends(get_db)) -> Response:
    path, name = service.file_download(db, file_id)
    return encrypted_download(db, path, name)


@router.get("/plate_layout", dependencies=[require(PAGE_PERMISSION)])
def plasmid_plate_layout(
    order_id: int = Query(gt=0),
    fill_reserved: bool = Query(default=False),
    db: Session = Depends(get_db),
) -> dict:
    from modules.molecular_cell.transfection.plate_layout import preview

    return success(preview(db, order_id, fill_reserved=fill_reserved))


@router.get("/plate_layout/export", dependencies=[require(PAGE_PERMISSION)])
def export_plasmid_plate_layout(
    order_id: int = Query(gt=0),
    fill_reserved: bool = Query(default=False),
    db: Session = Depends(get_db),
) -> Response:
    from modules.molecular_cell.transfection.plate_layout import export_workbook

    output, filename = export_workbook(db, order_id, fill_reserved=fill_reserved)
    return xlsx_response(db, output, filename)


@router.post("/plate_layout/manual", dependencies=[require(EDIT_PERMISSION, audit="手搓质粒转染版布局")])
def save_manual_plate_layout(
    data: ManualLayoutRequest,
    db: Session = Depends(get_db),
) -> dict:
    from modules.molecular_cell.transfection.plate_layout import save_manual_layout

    return success(save_manual_layout(
        db, data.order_id, data.header, [item.model_dump() for item in data.items]
    ))


@router.get("/order_proteins", dependencies=[require(PAGE_PERMISSION)])
def order_proteins(order_id: int = Query(gt=0), db: Session = Depends(get_db)) -> dict:
    return success(proteins.order_proteins(db, order_id))


@router.post("/proteins/import", dependencies=[require(EDIT_PERMISSION, audit="导入转染蛋白")])
def import_proteins(
    data: ProteinImportRequest,
    db: Session = Depends(get_db),
    current_user: SysUser = Depends(get_current_user),
) -> dict:
    items = [item.model_dump() for item in data.items]
    return success(proteins.import_proteins(db, data.order_id, items, created_by=actor_name(current_user)))


@router.post("/proteins/clear", dependencies=[require(EDIT_PERMISSION, audit="整批删除转染蛋白")])
def clear_proteins(data: OrderIdRequest, db: Session = Depends(get_db)) -> dict:
    return success(proteins.clear_proteins(db, data.id))


@router.post("/proteins/list", dependencies=[require(PAGE_PERMISSION)])
def list_proteins(data: ListRequest | None = None, db: Session = Depends(get_db)) -> dict:
    return success(proteins.list_proteins(db, data.model_dump() if data else {}))


@router.post("/proteins/column_values", dependencies=[require(PAGE_PERMISSION)])
def protein_column_values(data: ColumnValuesRequest, db: Session = Depends(get_db)) -> dict:
    return success(proteins.get_column_values(db, data.model_dump()))


@router.post("/proteins/export", dependencies=[require(PAGE_PERMISSION)])
def export_proteins(data: ListRequest | None = None, db: Session = Depends(get_db)) -> Response:
    output, filename = proteins.export_workbook(db, data.model_dump() if data else {})
    return xlsx_response(db, output, filename)


@router.get("/order_proteins/export", dependencies=[require(PAGE_PERMISSION)])
def export_order_proteins(order_id: int = Query(gt=0), db: Session = Depends(get_db)) -> Response:
    output, filename = proteins.export_order_proteins(db, order_id)
    return xlsx_response(db, output, filename)
