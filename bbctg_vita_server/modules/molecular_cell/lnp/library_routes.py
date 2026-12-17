from fastapi import APIRouter, Depends, File, Form, UploadFile
from fastapi.responses import Response
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.orm import Session

from core.response import success
from db.session import get_db
from integrations.drm_service import PREVIEW_HEADERS, PreviewHeader, image_response
from utils.excel import xlsx_response
from utils.uploads import read_limited, upload_filename
from models.system import SysUser
from modules.auth.dependencies import actor_name, get_current_user
from modules.auth.permissions import UserContext, get_user_context, require, require_holder, require_managed_view
from modules.molecular_cell.lnp import library_service as service
from modules.molecular_cell.menu_unread.service import forget_now
from modules.molecular_cell.order_list_headers import ColumnValuesRequest
from modules.molecular_cell.module_manage import can_manage, require_module_manage
from modules.molecular_cell.permissions import CHECKOUT_MANAGE_PERMISSION, MRNA_CHECKOUT_READ
from modules.molecular_cell.permissions import MRNA_CHECKOUT_REVIEW_PERMISSION as REVIEW_PERMISSION
from modules.system.audit_routes import audit_quiet

router = APIRouter()
PAGE_PERMISSION = "molecular.page.mrna_library"
EDIT_PERMISSION = "molecular.mrna_library.edit"


def _require_edit_or_manage(context: UserContext = Depends(get_user_context)) -> None:
    if not can_manage(context, "mrna_library"):
        context.require(EDIT_PERMISSION)


class ListRequest(BaseModel):
    model_config = ConfigDict(extra="allow")


class SaveRequest(BaseModel):
    model_config = ConfigDict(extra="allow")
    id: int | None = Field(default=None, gt=0)


class BatchSaveRequest(BaseModel):
    model_config = ConfigDict(extra="allow")
    items: list[SaveRequest] = Field(default_factory=list)


class CheckoutRequest(BaseModel):
    stock_id: int = Field(gt=0)
    quantity: str


class ReviewRequest(BaseModel):
    model_config = ConfigDict(extra="allow")
    id: int = Field(gt=0)
    decision: str
    review_note: str | None = None


class AssignRequest(BaseModel):
    id: int = Field(gt=0)
    stock_id: int = Field(gt=0)


class IdRequest(BaseModel):
    id: int = Field(gt=0)


@router.post("/list", dependencies=[require(PAGE_PERMISSION)])
def list_stocks(data: ListRequest | None = None, db: Session = Depends(get_db)) -> dict:
    return success(service.get_list(db, data.model_dump() if data else {}))


@router.post("/column_values", dependencies=[require(PAGE_PERMISSION)])
def stock_column_values(data: ColumnValuesRequest, db: Session = Depends(get_db)) -> dict:
    return success(service.get_column_values(db, data.model_dump()))


@router.get("/import/template", dependencies=[require(PAGE_PERMISSION)])
def download_stock_template(db: Session = Depends(get_db)):
    output, filename = service.stock_template()
    return xlsx_response(db, output, filename)


@router.post(
    "/import",
    dependencies=[require(PAGE_PERMISSION), Depends(_require_edit_or_manage), audit_quiet("批量入库mRNA", "mrna_library")],
)
def import_stocks(
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
    current_user: SysUser = Depends(get_current_user),
) -> dict:
    content = read_limited(file, label=upload_filename(file.filename))
    return success(service.import_stocks(
        db, content, upload_filename(file.filename), created_by=actor_name(current_user),
    ))


@router.post(
    "/save",
    dependencies=[require(PAGE_PERMISSION), Depends(_require_edit_or_manage), audit_quiet("保存mRNA库", "mrna_library")],
)
def save_stock(
    data: SaveRequest,
    db: Session = Depends(get_db),
    current_user: SysUser = Depends(get_current_user),
    context: UserContext = Depends(get_user_context),
) -> dict:
    return success(service.save(
        db,
        data.model_dump(exclude_unset=True),
        created_by=actor_name(current_user),
        can_manage_remark=can_manage(context, "mrna_library"),
    ))


@router.post("/delete", dependencies=[require(PAGE_PERMISSION), audit_quiet("删除mRNA库库存", "mrna_library")])
def delete_stock(
    data: IdRequest,
    db: Session = Depends(get_db),
    context: UserContext = Depends(get_user_context),
) -> dict:
    require_module_manage(context, "mrna_library")
    result = service.delete_stock(db, data.id)
    forget_now(db, "mrna_library", [data.id])
    return success(result)


@router.post(
    "/save-batch",
    dependencies=[require(PAGE_PERMISSION), Depends(_require_edit_or_manage), audit_quiet("批量保存mRNA库", "mrna_library")],
)
def save_stocks(
    data: BatchSaveRequest,
    db: Session = Depends(get_db),
    current_user: SysUser = Depends(get_current_user),
    context: UserContext = Depends(get_user_context),
) -> dict:
    payloads = [item.model_dump(exclude_unset=True) for item in data.items]
    return success(service.save_batch(
        db,
        payloads,
        created_by=actor_name(current_user),
        can_manage_remark=can_manage(context, "mrna_library"),
    ))


@router.post(
    "/checkout/list",
    dependencies=[require_managed_view(PAGE_PERMISSION, *MRNA_CHECKOUT_READ)],
)
def list_checkouts(
    data: ListRequest | None = None, db: Session = Depends(get_db),
    context: UserContext = Depends(get_user_context),
) -> dict:
    return success(service.list_checkouts(
        db, data.model_dump() if data else {},
        include_location=context.can_view_managed(PAGE_PERMISSION, REVIEW_PERMISSION, CHECKOUT_MANAGE_PERMISSION),
    ))


@router.get("/checkout/template", dependencies=[require(PAGE_PERMISSION)])
def download_checkout_template(db: Session = Depends(get_db)):
    output, filename = service.checkout_template()
    return xlsx_response(db, output, filename)


@router.post(
    "/checkout/import",
    dependencies=[
        require(PAGE_PERMISSION), Depends(_require_edit_or_manage), audit_quiet("批量申请mRNA出库", "mrna_library"),
    ],
)
def import_checkouts(
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
    current_user: SysUser = Depends(get_current_user),
) -> dict:
    content = read_limited(file, label=upload_filename(file.filename))
    return success(service.import_checkouts(
        db, content, upload_filename(file.filename), applicant=actor_name(current_user),
    ))


@router.post(
    "/checkout/submit",
    dependencies=[require(PAGE_PERMISSION), Depends(_require_edit_or_manage), audit_quiet("申请mRNA出库", "mrna_library")],
)
def submit_checkout(
    data: CheckoutRequest,
    db: Session = Depends(get_db),
    current_user: SysUser = Depends(get_current_user),
) -> dict:
    return success(service.submit_checkout(db, data.model_dump(), applicant=actor_name(current_user)))


@router.post(
    "/checkout/review",
    dependencies=[require_holder(REVIEW_PERMISSION, include_total_admin=False, audit="mRNA库出库审核")],
)
def review_checkout(
    data: ReviewRequest,
    db: Session = Depends(get_db),
    current_user: SysUser = Depends(get_current_user),
) -> dict:
    return success(service.review_checkout(db, data.model_dump(), reviewer=actor_name(current_user)))


@router.post("/stock/export", dependencies=[require(PAGE_PERMISSION)])
def export_stocks(data: ListRequest | None = None, db: Session = Depends(get_db)):
    return service.export_stocks(db, data.model_dump() if data else {})


@router.post("/export", dependencies=[require_managed_view(*MRNA_CHECKOUT_READ)])
def export_checkouts(
    data: ListRequest | None = None, db: Session = Depends(get_db),
    context: UserContext = Depends(get_user_context),
):
    return service.export_checkouts(
        db, data.model_dump() if data else {},
        include_location=context.can_view_managed(PAGE_PERMISSION, REVIEW_PERMISSION, CHECKOUT_MANAGE_PERMISSION),
    )


@router.post("/qc/list", dependencies=[require(PAGE_PERMISSION)])
def list_qc(data: ListRequest | None = None, db: Session = Depends(get_db)) -> dict:
    return success(service.list_qc(db, data.model_dump() if data else {}))


@router.post(
    "/qc/upload",
    dependencies=[require(PAGE_PERMISSION), Depends(_require_edit_or_manage), audit_quiet("上传mRNA流式图", "mrna_library")],
)
def upload_qc(
    file: UploadFile = File(...),
    row_text: str = Form(default=""),
    image_kind: str = Form(default=""),
    db: Session = Depends(get_db),
    current_user: SysUser = Depends(get_current_user),
) -> dict:
    return success(service.upload_qc(
        db, file, row_text, uploaded_by=actor_name(current_user), image_kind=image_kind,
    ))


@router.post(
    "/qc/assign",
    dependencies=[require(PAGE_PERMISSION), Depends(_require_edit_or_manage), audit_quiet("手选mRNA流式图", "mrna_library")],
)
def assign_qc(data: AssignRequest, db: Session = Depends(get_db)) -> dict:
    return success(service.assign_qc(db, data.model_dump()))


@router.get("/qc/{file_id}", dependencies=[require(PAGE_PERMISSION)])
def download_qc(file_id: int, db: Session = Depends(get_db), preview: PreviewHeader = False) -> Response:
    path, name = service.qc_download(db, file_id)
    if preview and name.lower().endswith((".tif", ".tiff")):
        return Response(service.qc_tiff_preview(path), media_type="image/png", headers=PREVIEW_HEADERS)
    return image_response(db, path, name, preview)
