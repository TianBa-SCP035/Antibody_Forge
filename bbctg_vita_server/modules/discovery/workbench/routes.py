from typing import Literal

from fastapi import APIRouter, Depends, File, Form, Query, UploadFile
from fastapi.responses import Response
from pydantic import BaseModel, ConfigDict, Field, model_validator
from sqlalchemy.orm import Session

from core.response import success
from db.session import get_db
from integrations.drm_service import PreviewHeader, image_response
from models.system import SysUser
from modules.auth.dependencies import actor_name, get_current_user
from modules.auth.permissions import UserContext, get_user_context, require, require_holder
from modules.system.audit_routes import audit_quiet
from modules.discovery.workbench import cell_bank, prior_screening, service
from modules.molecular_cell.detection_synthesis.service import orders_for_plates
from modules.molecular_cell.permissions import CHECKOUT_REVIEW_PERMISSION
from utils.filter_values import DEFAULT_RECORDED_TARGET_LIMIT, MAX_RECORDED_TARGET_LIMIT
from utils.model_fields import fields_request_model

router = APIRouter()
WORKBENCH_VIEW_PERMISSION = "discovery.page.workbench"
WORKBENCH_EDIT_PERMISSION = "discovery.workbench.edit"
WORKBENCH_IMMUNE_EDIT_PERMISSION = "discovery.workbench.immune_edit"
WORKBENCH_WRITE_PERMISSIONS = (WORKBENCH_EDIT_PERMISSION, WORKBENCH_IMMUNE_EDIT_PERMISSION)


WorkbenchFields = fields_request_model("DiscoveryWorkbenchFields", service.FIELDS)


class WorkbenchSaveRequest(WorkbenchFields):
    id: int | None = Field(default=None, gt=0)


class WorkbenchListRequest(BaseModel):
    model_config = ConfigDict(extra="allow")

    view_group: Literal["harvest", "library", "sequencing", "cancelled"] | None = None
    boost_filter: Literal["boosting", "missing_date"] | None = None


class WorkbenchColumnValuesRequest(WorkbenchListRequest):
    field: str = Field(min_length=1, max_length=64)
    value_keyword: str = Field(default="", max_length=128)
    value_limit: int = Field(default=200, ge=1, le=1000)
    value_order: Literal["value", "value_desc", "recent"] = "value"


class WorkbenchBatchSaveRequest(BaseModel):
    items: list[WorkbenchFields] = Field(min_length=1)


class WorkbenchIdRequest(BaseModel):
    id: int = Field(gt=0)


class WorkbenchReorderRequest(BaseModel):
    moved_id: int = Field(gt=0)
    target_id: int = Field(gt=0)


class PlateDetectionRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    plate_no: str = Field(default="", max_length=200)
    plate_nos: list[str] = Field(default_factory=list, max_length=40)
    discovery_id: str = Field(default="", max_length=32)

    @model_validator(mode="after")
    def require_a_plate(self):
        if not plate_query_texts(self):
            raise ValueError("缺少板号")
        return self


def plate_query_texts(data: PlateDetectionRequest) -> list[str]:
    """一块板号，或这一格里拆开的多块。空的、超长的丢掉，同一块只留一次。"""
    found: list[str] = []
    seen: set[str] = set()
    for item in [data.plate_no, *data.plate_nos]:
        text = str(item or "").strip()
        if not text or text in seen or len(text) > 200:
            continue
        seen.add(text)
        found.append(text)
    return found


class PriorScreeningRemoveRequest(BaseModel):
    id: int = Field(gt=0)
    file: str = ""


class CellBankCheckoutRequest(BaseModel):
    id: int = Field(gt=0)
    checked_out_by: str = ""


class CellBankSaveRequest(BaseModel):
    model_config = ConfigDict(extra="ignore")

    id: int | None = Field(default=None, gt=0)
    workbench_id: int = Field(gt=0)
    cell_kind: str = ""
    mouse_nos: str | None = None
    tube_count: int | None = None
    cell_count: str | None = None
    volume: str | None = None
    box_location: str | None = None
    frozen_on: str | None = None
    operator: str | None = None
    remark: str | None = None


@router.post(
    "/plate_detections",
    dependencies=[require(WORKBENCH_VIEW_PERMISSION), audit_quiet("按板号查询检测单", "discovery_workbench")],
)
def plate_detections(data: PlateDetectionRequest, db: Session = Depends(get_db)) -> dict:
    """按这一格里的板号对检测单，也可按来源发现安排号精确对。不返回检测列表。"""
    return success({"items": orders_for_plates(db, plate_query_texts(data), data.discovery_id)})


@router.post("/list", dependencies=[require(WORKBENCH_VIEW_PERMISSION)])
def list_workbench(
    data: WorkbenchListRequest | None = None,
    db: Session = Depends(get_db),
) -> dict:
    return success(service.get_list(db, data.model_dump() if data else {}))


@router.post("/column_values", dependencies=[require(WORKBENCH_VIEW_PERMISSION)])
def workbench_column_values(
    data: WorkbenchColumnValuesRequest,
    db: Session = Depends(get_db),
) -> dict:
    return success(service.get_column_values(db, data.model_dump()))


@router.get("/options", dependencies=[require(WORKBENCH_VIEW_PERMISSION)])
def workbench_options(
    db: Session = Depends(get_db),
) -> dict:
    return success(service.get_options(db))


@router.get("/recorded_targets", dependencies=[require(WORKBENCH_VIEW_PERMISSION)])
def workbench_recorded_targets(
    keyword: str = Query(default="", max_length=128),
    limit: int = Query(default=DEFAULT_RECORDED_TARGET_LIMIT, ge=1, le=MAX_RECORDED_TARGET_LIMIT),
    db: Session = Depends(get_db),
) -> dict:
    return success({"items": service.search_recorded_targets(db, keyword, limit)})


@router.post("/save", dependencies=[require(*WORKBENCH_WRITE_PERMISSIONS, audit="保存抗体发现工作台")])
def save_workbench(
    data: WorkbenchSaveRequest,
    db: Session = Depends(get_db),
    current_user: SysUser = Depends(get_current_user),
    context: UserContext = Depends(get_user_context),
) -> dict:
    return success(service.save(
        db,
        data.model_dump(exclude_unset=True),
        created_by=actor_name(current_user),
        full_edit=context.allows(WORKBENCH_EDIT_PERMISSION),
    ))


@router.post("/export_list", dependencies=[require(WORKBENCH_VIEW_PERMISSION)])
def export_workbench_list(
    data: WorkbenchListRequest | None = None,
    db: Session = Depends(get_db),
) -> Response:
    from utils.excel import xlsx_response

    output, filename = service.export_list_workbook(db, data.model_dump() if data else {})
    return xlsx_response(db, output, filename)


@router.post("/save_batch", dependencies=[require(*WORKBENCH_WRITE_PERMISSIONS, audit="批量保存抗体发现工作台")])
def save_workbench_batch(
    data: WorkbenchBatchSaveRequest,
    db: Session = Depends(get_db),
    current_user: SysUser = Depends(get_current_user),
    context: UserContext = Depends(get_user_context),
) -> dict:
    items = [item.model_dump(exclude_unset=True) for item in data.items]
    return success(service.save_batch(
        db,
        {"items": items},
        created_by=actor_name(current_user),
        full_edit=context.allows(WORKBENCH_EDIT_PERMISSION),
    ))


@router.post("/delete", dependencies=[require(*WORKBENCH_WRITE_PERMISSIONS, audit="删除抗体发现工作台")])
def delete_workbench(
    data: WorkbenchIdRequest,
    db: Session = Depends(get_db),
) -> dict:
    service.delete(db, data.id)
    return success({"message": "删除成功"})


@router.post("/reorder", dependencies=[require(WORKBENCH_EDIT_PERMISSION, audit="调整抗体发现工作台排序")])
def reorder_workbench(
    data: WorkbenchReorderRequest,
    db: Session = Depends(get_db),
) -> dict:
    return success(service.reorder(db, data.moved_id, data.target_id))


@router.post("/prior_screening/upload", dependencies=[require(*WORKBENCH_WRITE_PERMISSIONS, audit="上传发现既往筛选图片")])
def upload_prior_screening(
    workbench_id: int = Form(gt=0),
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
) -> dict:
    return success({"items": prior_screening.add_image(db, workbench_id, file)})


@router.post("/prior_screening/remove", dependencies=[require(*WORKBENCH_WRITE_PERMISSIONS, audit="删除发现既往筛选图片")])
def remove_prior_screening(
    data: PriorScreeningRemoveRequest,
    db: Session = Depends(get_db),
) -> dict:
    return success({"items": prior_screening.remove_image(db, data.id, data.file)})


@router.get("/prior_screening/file", dependencies=[require(WORKBENCH_VIEW_PERMISSION)])
def prior_screening_file(
    id: int = Query(gt=0),
    file: str = Query(min_length=1, max_length=64),
    db: Session = Depends(get_db),
    preview: PreviewHeader = False,
) -> Response:
    path, name = prior_screening.image_file(db, id, file)
    return image_response(db, path, name, preview)


@router.get("/cell_bank", dependencies=[require(WORKBENCH_VIEW_PERMISSION)])
def list_cell_bank(
    workbench_id: int = Query(gt=0),
    db: Session = Depends(get_db),
) -> dict:
    return success(cell_bank.list_records(db, workbench_id))


@router.post("/cell_bank/save", dependencies=[require(*WORKBENCH_WRITE_PERMISSIONS, audit="保存发现留存细胞冻存")])
def save_cell_bank(
    data: CellBankSaveRequest,
    db: Session = Depends(get_db),
    current_user: SysUser = Depends(get_current_user),
) -> dict:
    return success(cell_bank.save_record(db, data.model_dump(), created_by=actor_name(current_user)))


@router.post("/cell_bank/checkout", dependencies=[
    require_holder(CHECKOUT_REVIEW_PERMISSION, include_total_admin=False, audit="发现留存细胞出库"),
])
def checkout_cell_bank(
    data: CellBankCheckoutRequest,
    db: Session = Depends(get_db),
) -> dict:
    return success(cell_bank.checkout_record(db, data.id, data.checked_out_by))


@router.post("/cell_bank/delete", dependencies=[require(*WORKBENCH_WRITE_PERMISSIONS, audit="删除发现留存细胞冻存")])
def delete_cell_bank(
    data: WorkbenchIdRequest,
    db: Session = Depends(get_db),
) -> dict:
    cell_bank.delete_record(db, data.id)
    return success({"message": "删除成功"})


@router.post("/cell_bank/import/preview", dependencies=[require(*WORKBENCH_WRITE_PERMISSIONS, audit="预览批量导入发现留存细胞冻存")])
async def preview_cell_bank(
    workbench_id: int = Form(..., gt=0),
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
) -> dict:
    content = cell_bank.read_decrypted_upload(db, await file.read())
    return success(cell_bank.preview_excel(db, workbench_id, content, filename=file.filename or ""))


@router.post("/cell_bank/import", dependencies=[require(*WORKBENCH_WRITE_PERMISSIONS, audit="批量导入发现留存细胞冻存")])
async def import_cell_bank(
    workbench_id: int = Form(..., gt=0),
    file: UploadFile = File(...),
    row_indexes: str = Form(""),
    db: Session = Depends(get_db),
    current_user: SysUser = Depends(get_current_user),
) -> dict:
    content = cell_bank.read_decrypted_upload(db, await file.read())
    return success(
        cell_bank.import_excel(
            db,
            workbench_id,
            content,
            filename=file.filename or "",
            created_by=actor_name(current_user),
            row_indexes=cell_bank.parse_row_indexes(row_indexes),
        )
    )
