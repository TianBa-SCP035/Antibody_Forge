from pathlib import Path
from uuid import UUID
from typing import Any, Literal

from fastapi import APIRouter, BackgroundTasks, Depends, File, Form, UploadFile
from fastapi.responses import FileResponse, Response
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.orm import Session

from core.response import success
from db.session import get_db
from integrations.drm_service import (
    IMAGE_PREVIEW_SUFFIXES,
    PREVIEW_HEADERS,
    PreviewHeader,
    encrypted_download,
    image_response,
    remove_temp_file,
)
from models.system import SysUser
from modules.auth.dependencies import actor_name, get_current_user
from modules.auth.permissions import UserContext, get_user_context, require
from modules.molecular_cell.detection_synthesis import product, service, upload_tasks
from modules.molecular_cell.menu_unread.service import forget_now
from modules.molecular_cell.module_manage import can_manage, require_module_manage, touches_manage
from modules.system.audit_routes import audit, audit_quiet, permission_action

router = APIRouter()
PAGE_PERMISSION = "molecular.page.detection_synthesis"
WORKBENCH_PAGE = "discovery.page.workbench"
EDIT_PERMISSION = "molecular.detection_synthesis.edit"
STATUS_PERMISSION = "molecular.detection_synthesis.status_edit"
HANDOFF_PERMISSION = "molecular.detection_synthesis.handoff"
MANAGE_PERMISSION = "molecular.detection_synthesis.manage"
TOTAL_ADMIN_PERMISSION = "molecular.total_admin"
_DATE_KEYS = ("test_sent_on", "synthesis_on")


class ListRequest(BaseModel):
    model_config = ConfigDict(extra="allow")


class ColumnValuesRequest(ListRequest):
    field: str = Field(min_length=1, max_length=64)
    value_keyword: str = Field(default="", max_length=128)
    value_limit: int = Field(default=200, ge=1, le=1000)
    value_order: Literal["value", "value_desc", "recent"] = "value"


class SaveRequest(BaseModel):
    id: int = Field(gt=0)
    expected: dict[str, Any] | None = Field(default=None, alias="_expected")
    species: str | None = None
    synthesis_subtype: str | None = None
    project_abbr: str | None = None
    test_sent_on: str | None = None
    synthesis_on: str | None = None
    remark: str | None = None
    sequence_analyst: str | None = None
    source_status: str | None = None
    sync_discovery: bool = False


class BatchSaveRequest(BaseModel):
    items: list[SaveRequest] = Field(min_length=1, max_length=service.MAX_BATCH_SAVE_ITEMS)


class OrderIdRequest(BaseModel):
    id: int = Field(gt=0)


class ConcludeRequest(BaseModel):
    model_config = ConfigDict(extra="ignore")
    id: int = Field(gt=0)
    from_workbench: bool = False


class StampRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: int = Field(gt=0)
    field: str


class HandoffRequest(BaseModel):
    model_config = ConfigDict(extra="ignore")
    id: int = Field(gt=0)
    synthesis_code: str | None = None
    synthetic_count: int | str | None = None
    batch_label: str | None = None
    from_workbench: bool = False


class FileIdRequest(BaseModel):
    id: int = Field(gt=0)


class ProductFileRequest(FileIdRequest):
    content_version: str | None = None


class ProductTarget(BaseModel):
    model_config = ConfigDict(extra="ignore")
    name: str | None = None
    target_type: str | None = None
    species: str | None = None
    batch_no: str | None = None
    passage: str | None = None
    cell_amount: str | None = None
    catalog_no: str | None = None
    source: str | None = None


class ProductControl(BaseModel):
    model_config = ConfigDict(extra="ignore")
    name: str | None = None
    catalog_batch: str | None = None
    source: str | None = None
    concentration: str | None = None


class ProductElisa(BaseModel):
    model_config = ConfigDict(extra="ignore")
    id: int | None = Field(default=None, gt=0)
    qr_code: str | None = None
    immune_stage: str | None = None
    dilutions: list[str] | None = None
    well_total: int | None = None
    detect_target: str | None = None


class WellOverrideRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: int = Field(gt=0)
    kind: Literal["product", "elisa", "facs", "order"]
    wells: dict[str, Any] = Field(default_factory=dict)
    content_version: str | None = None


class WellTotalRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: int = Field(gt=0)
    kind: Literal["product", "elisa"]
    well_total: int | None = None
    content_version: str | None = None


class DetectTargetRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: int = Field(gt=0)
    kind: Literal["product", "elisa"]
    detect_target: str | None = None
    content_version: str | None = None


class ProductSaveRequest(BaseModel):
    model_config = ConfigDict(extra="ignore")
    id: int = Field(gt=0)
    content_version: str | None = None
    targets: list[ProductTarget] = Field(default_factory=list, max_length=40)
    controls: list[ProductControl] = Field(default_factory=list, max_length=40)
    elisa: list[ProductElisa] = Field(default_factory=list, max_length=20)


@router.post("/list", dependencies=[require(PAGE_PERMISSION)])
def list_orders(data: ListRequest | None = None, db: Session = Depends(get_db)) -> dict:
    return success(service.get_list(db, data.model_dump() if data else {}))


@router.post("/column_values", dependencies=[require(PAGE_PERMISSION)])
def order_column_values(data: ColumnValuesRequest, db: Session = Depends(get_db)) -> dict:
    return success(service.get_column_values(db, data.model_dump()))


def _save_access(context: UserContext, items: list[dict]) -> tuple[bool, list[int]]:
    manages = can_manage(context, "detection_synthesis")
    managed_ids = [item["id"] for item in items if touches_manage(item, *_DATE_KEYS)]
    if managed_ids:
        require_module_manage(context, "detection_synthesis")
    if not context.allows(EDIT_PERMISSION):
        for item in items:
            if manages and (set(item) - {"id", "_expected"}) <= {*_DATE_KEYS, "remark"}:
                continue
            if not context.allows(STATUS_PERMISSION):
                context.require(EDIT_PERMISSION)
            service.require_status_only(item)
    if any("source_status" in item for item in items):
        service.require_progress_operator(context)
    return manages, managed_ids


@router.post("/save", dependencies=[require(EDIT_PERMISSION, STATUS_PERMISSION, MANAGE_PERMISSION, TOTAL_ADMIN_PERMISSION, audit="保存检测与合成")])
def save_order(
    data: SaveRequest,
    db: Session = Depends(get_db),
    context: UserContext = Depends(get_user_context),
) -> dict:
    payload = data.model_dump(exclude_unset=True, by_alias=True)
    manages, managed_ids = _save_access(context, [payload])
    result = service.save(db, payload, can_manage_remark=manages)
    if managed_ids:
        forget_now(db, "detection_synthesis", managed_ids)
    return success(result)


@router.post("/batch_save", dependencies=[require(EDIT_PERMISSION, STATUS_PERMISSION, MANAGE_PERMISSION, TOTAL_ADMIN_PERMISSION, audit="批量保存检测与合成")])
def batch_save_orders(
    data: BatchSaveRequest,
    db: Session = Depends(get_db),
    context: UserContext = Depends(get_user_context),
) -> dict:
    items = [item.model_dump(exclude_unset=True, by_alias=True) for item in data.items]
    manages, managed_ids = _save_access(context, items)
    result = service.batch_save(db, items, can_manage_remark=manages)
    if managed_ids:
        forget_now(db, "detection_synthesis", managed_ids)
    return success(result)


@router.post("/stamp", dependencies=[require(EDIT_PERMISSION, MANAGE_PERMISSION, TOTAL_ADMIN_PERMISSION, audit="填写检测送测或合成日期")])
def stamp_date(
    data: StampRequest,
    db: Session = Depends(get_db),
    context: UserContext = Depends(get_user_context),
) -> dict:
    require_module_manage(context, "detection_synthesis")
    result = service.stamp_date(db, data.id, data.field)
    forget_now(db, "detection_synthesis", [data.id])
    return success(result)


@router.post("/conclude", dependencies=[require(PAGE_PERMISSION, WORKBENCH_PAGE, EDIT_PERMISSION, STATUS_PERMISSION, HANDOFF_PERMISSION, MANAGE_PERMISSION, TOTAL_ADMIN_PERMISSION, audit="检测与合成结题")])
def conclude_order(
    data: ConcludeRequest,
    db: Session = Depends(get_db),
    context: UserContext = Depends(get_user_context),
) -> dict:
    if data.from_workbench:
        service.require_screen_operator(context)
    else:
        service.require_list_handoff_operator(context)
    result = service.conclude(db, data.id, from_workbench=bool(data.from_workbench))
    forget_now(db, "detection_synthesis", [data.id])
    return success(result)


@router.post("/delete", dependencies=[require(PAGE_PERMISSION, MANAGE_PERMISSION, TOTAL_ADMIN_PERMISSION), audit(permission_action(MANAGE_PERMISSION, "删除检测与合成"))])
def delete_order(
    data: OrderIdRequest,
    db: Session = Depends(get_db),
    context: UserContext = Depends(get_user_context),
) -> dict:
    service.require_list_delete_operator(context)
    result = service.delete_order(db, data.id)
    forget_now(db, "detection_synthesis", [data.id])
    return success(result)


@router.post("/handoff_plasmid", dependencies=[require(PAGE_PERMISSION, WORKBENCH_PAGE, EDIT_PERMISSION, STATUS_PERMISSION, HANDOFF_PERMISSION, MANAGE_PERMISSION, TOTAL_ADMIN_PERMISSION, audit="检测与合成交接")])
def handoff_plasmid(
    data: HandoffRequest,
    db: Session = Depends(get_db),
    current_user: SysUser = Depends(get_current_user),
    context: UserContext = Depends(get_user_context),
) -> dict:
    if data.from_workbench:
        service.require_screen_operator(context)
    else:
        service.require_list_handoff_operator(context)
    result = service.handoff_plasmid(
        db,
        data.id,
        synthesis_code=data.synthesis_code,
        synthetic_count=data.synthetic_count,
        batch_label=data.batch_label,
        created_by=actor_name(current_user),
        from_workbench=bool(data.from_workbench),
    )
    forget_now(db, "detection_synthesis", [data.id])
    return success(result)


def _require_file_write(context: UserContext, *, product: bool) -> None:
    if product:
        service.require_screen_operator(context)
        return
    context.require(EDIT_PERMISSION)


@router.post("/files/upload", dependencies=[require(EDIT_PERMISSION, PAGE_PERMISSION, WORKBENCH_PAGE, audit="上传检测测序文件")])
def upload_file(
    background_tasks: BackgroundTasks,
    task_id: UUID | None = Form(default=None),
    archive_id: int | None = Form(default=None, gt=0),
    order_id: int = Form(gt=0),
    file: UploadFile = File(...),
    placement: str = Form(default=""),
    db: Session = Depends(get_db),
    current_user: SysUser = Depends(get_current_user),
    context: UserContext = Depends(get_user_context),
) -> dict:
    _require_file_write(context, product=(placement or "").strip() == "product")
    if archive_id and (not task_id or placement.strip()):
        raise ValueError("补传仅支持测序上传任务")
    if task_id is None or placement.strip() == "product":
        return success(service.upload_file(
            db, order_id, file, uploaded_by=actor_name(current_user), placement=placement,
        ))
    task = upload_tasks.start(current_user.id, task_id, order_id)
    try:
        if archive_id:
            saved = service.supplement_archive(db, order_id, archive_id, file.file, actor_name(current_user), task)
        else:
            saved = service.upload_file(db, order_id, file, uploaded_by=actor_name(current_user), task=task)
    except Exception:
        task.fail()
        raise
    finally:
        task.schedule(background_tasks)
    return success(saved)


@router.get("/files/tasks/{task_id}", dependencies=[require(EDIT_PERMISSION)])
def upload_status(task_id: UUID, current_user: SysUser = Depends(get_current_user)) -> dict:
    task = upload_tasks.lookup(current_user.id, task_id)
    return success(task.snapshot() if task else {"state": "unknown"})


@router.post("/files/tasks/{task_id}/{action}", dependencies=[
    require(EDIT_PERMISSION, audit="管理测序上传任务")
])
def manage_upload(task_id: UUID, action: Literal["cancel", "retry-sync"], background_tasks: BackgroundTasks,
                  current_user: SysUser = Depends(get_current_user)) -> dict:
    task = upload_tasks.lookup(current_user.id, task_id)
    if not task:
        raise ValueError("上传任务不存在或已经过期")
    if action == "cancel":
        task.cancel()
    else:
        task.schedule(background_tasks)
    return success(task.snapshot())


@router.get("/files/{file_id}/paths", dependencies=[require(PAGE_PERMISSION, WORKBENCH_PAGE)])
def archive_paths(file_id: int, db: Session = Depends(get_db)) -> dict:
    return success(service.archive_paths(db, file_id))


@router.post("/files/delete", dependencies=[require(EDIT_PERMISSION, PAGE_PERMISSION, WORKBENCH_PAGE, audit="删除检测测序文件")])
def delete_file(
    data: FileIdRequest,
    db: Session = Depends(get_db),
    context: UserContext = Depends(get_user_context),
) -> dict:
    _require_file_write(context, product=service.file_is_product_upload(db, data.id))
    return success(service.delete_file(db, data.id))


_PREVIEWABLE_SUFFIXES = IMAGE_PREVIEW_SUFFIXES | {
    ".xls", ".xlsx", ".csv", ".ppt", ".pptx", ".docx", ".pdf",
    ".txt", ".seq", ".fa", ".fasta", ".md", ".log",
}


@router.get("/files/{file_id}", dependencies=[require(PAGE_PERMISSION, WORKBENCH_PAGE)])
def download_file(
    file_id: int,
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db),
    preview: PreviewHeader = False,
) -> Response:
    path, name = service.file_download(db, file_id)
    if not preview or Path(name).suffix.lower() not in _PREVIEWABLE_SUFFIXES:
        return encrypted_download(db, path, name)
    serve_path, serve_name, temp = service.open_client_file(db, file_id)
    if temp is not None:
        background_tasks.add_task(remove_temp_file, temp)
    return FileResponse(serve_path, filename=serve_name, headers=PREVIEW_HEADERS)


@router.post(
    "/order",
    dependencies=[require(PAGE_PERMISSION, WORKBENCH_PAGE), audit_quiet("查询检测单详情", "detection_synthesis")],
)
def get_order(data: OrderIdRequest, db: Session = Depends(get_db)) -> dict:
    """一张检测单的详情。发现工作台能看，不开放检测列表，也不放宽编辑。"""
    row = service.load_order(db, data.id)
    return success(service.serialize_rows(db, [row])[0])


@router.post("/product", dependencies=[require(PAGE_PERMISSION, WORKBENCH_PAGE), audit_quiet("查询检测产物详情", "detection_synthesis")])
def get_product(data: OrderIdRequest, db: Session = Depends(get_db)) -> dict:
    return success(product.get_product(db, data.id))


@router.post("/product/save", dependencies=[require(PAGE_PERMISSION, WORKBENCH_PAGE, EDIT_PERMISSION, STATUS_PERMISSION, audit="保存检测产物详情")])
def save_product(
    data: ProductSaveRequest,
    db: Session = Depends(get_db),
    context: UserContext = Depends(get_user_context),
) -> dict:
    service.require_screen_operator(context)
    payload = data.model_dump()
    for raw, item in zip(data.elisa, payload["elisa"]):
        if "well_total" not in raw.model_fields_set:
            item.pop("well_total", None)
        if "detect_target" not in raw.model_fields_set:
            item.pop("detect_target", None)
    return success(product.save_product(db, data.id, payload))


@router.post("/product/well-overrides", dependencies=[require(PAGE_PERMISSION, WORKBENCH_PAGE, EDIT_PERMISSION, STATUS_PERMISSION, audit="手改产物阳性孔")])
def save_well_overrides(
    data: WellOverrideRequest,
    db: Session = Depends(get_db),
    context: UserContext = Depends(get_user_context),
) -> dict:
    service.require_screen_operator(context)
    return success(product.save_well_overrides(
        db, data.id, data.kind, data.wells, data.content_version,
    ))


@router.post("/product/well-total", dependencies=[require(PAGE_PERMISSION, WORKBENCH_PAGE, EDIT_PERMISSION, STATUS_PERMISSION, audit="保存检测板总孔数")])
def save_well_total(
    data: WellTotalRequest,
    db: Session = Depends(get_db),
    context: UserContext = Depends(get_user_context),
) -> dict:
    service.require_screen_operator(context)
    return success(product.save_well_total(
        db, data.id, data.kind, data.well_total, data.content_version,
    ))


@router.post("/product/detect-target", dependencies=[require(PAGE_PERMISSION, WORKBENCH_PAGE, EDIT_PERMISSION, STATUS_PERMISSION, audit="保存检测靶标手填")])
def save_detect_target(
    data: DetectTargetRequest,
    db: Session = Depends(get_db),
    context: UserContext = Depends(get_user_context),
) -> dict:
    service.require_screen_operator(context)
    return success(product.save_detect_target(
        db, data.id, data.kind, data.detect_target, data.content_version,
    ))


@router.post("/product/elisa/upload", dependencies=[require(PAGE_PERMISSION, WORKBENCH_PAGE, EDIT_PERMISSION, STATUS_PERMISSION, audit="上传检测ELISA结果")])
def upload_elisa(
    plate_id: int = Form(gt=0),
    file: UploadFile = File(...),
    content_version: str | None = Form(None),
    db: Session = Depends(get_db),
    current_user: SysUser = Depends(get_current_user),
    context: UserContext = Depends(get_user_context),
) -> dict:
    service.require_screen_operator(context)
    return success(product.upload_elisa_file(
        db, plate_id, file, uploaded_by=actor_name(current_user), content_version=content_version,
    ))


@router.post("/product/elisa/clear", dependencies=[require(PAGE_PERMISSION, WORKBENCH_PAGE, EDIT_PERMISSION, STATUS_PERMISSION, audit="去掉检测ELISA结果文件")])
def clear_elisa(
    data: ProductFileRequest,
    db: Session = Depends(get_db),
    context: UserContext = Depends(get_user_context),
) -> dict:
    service.require_screen_operator(context)
    return success(product.clear_elisa_file(db, data.id, data.content_version))


@router.get("/product/elisa/{plate_id}/file", dependencies=[require(PAGE_PERMISSION, WORKBENCH_PAGE)])
def download_elisa(plate_id: int, db: Session = Depends(get_db)) -> Response:
    path, name = product.elisa_download(db, plate_id)
    return encrypted_download(db, path, name)


@router.post("/product/facs/upload", dependencies=[require(PAGE_PERMISSION, WORKBENCH_PAGE, EDIT_PERMISSION, STATUS_PERMISSION, audit="上传检测FACS结果")])
def upload_facs(
    order_id: int = Form(gt=0),
    file: UploadFile = File(...),
    content_version: str | None = Form(None),
    db: Session = Depends(get_db),
    current_user: SysUser = Depends(get_current_user),
    context: UserContext = Depends(get_user_context),
) -> dict:
    service.require_screen_operator(context)
    return success(product.upload_facs_file(
        db, order_id, file, uploaded_by=actor_name(current_user), content_version=content_version,
    ))


@router.post("/product/facs/delete", dependencies=[require(PAGE_PERMISSION, WORKBENCH_PAGE, EDIT_PERMISSION, STATUS_PERMISSION, audit="删除检测FACS结果")])
def delete_facs(
    data: ProductFileRequest,
    db: Session = Depends(get_db),
    context: UserContext = Depends(get_user_context),
) -> dict:
    service.require_screen_operator(context)
    return success(product.delete_facs(db, data.id, data.content_version))


@router.get("/product/facs/{file_id}", dependencies=[require(PAGE_PERMISSION, WORKBENCH_PAGE)])
def download_facs(file_id: int, db: Session = Depends(get_db), preview: PreviewHeader = False) -> Response:
    path, name = product.facs_download(db, file_id)
    return image_response(db, path, name, preview)
