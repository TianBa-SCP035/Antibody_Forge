from fastapi import APIRouter, Depends, File, Form, UploadFile
from pydantic import BaseModel, ConfigDict, Field, StrictInt
from sqlalchemy.orm import Session

from core.response import success
from db.session import get_db
from models.system import SysUser
from modules.auth.dependencies import actor_name, get_current_user
from modules.auth.permissions import UserContext, get_user_context, require, require_holder
from modules.molecular_cell.lnp import weekly_service as service
from modules.molecular_cell.menu_unread.service import forget_now
from modules.molecular_cell.module_manage import can_manage
from modules.molecular_cell.order_list_headers import ColumnValuesRequest
from modules.system.audit_routes import audit_quiet
from utils.uploads import read_limited, upload_filename

router = APIRouter()
PAGE_PERMISSION = "molecular.page.lnp_weekly"
EDIT_PERMISSION = "molecular.lnp_weekly.edit"
CONFIRM_PERMISSION = "molecular.lnp_weekly.confirm"
REJECT_PERMISSION = "molecular.lnp_weekly.reject"
WEEKLY_MANAGE = "molecular.lnp_weekly.manage"


def _can_write(context: UserContext) -> bool:
    return context.allows(EDIT_PERMISSION) or can_manage(context, "lnp_weekly")


def _require_edit_or_manage(context: UserContext = Depends(get_user_context)) -> None:
    if not _can_write(context):
        context.require(EDIT_PERMISSION)


def _can_header_ops(context: UserContext) -> bool:
    """页头得率、回库、批量上传。编辑或每周管理人可操作。"""
    return _can_write(context)


def _require_header_ops(context: UserContext = Depends(get_user_context)) -> None:
    if not _can_header_ops(context):
        context.require(EDIT_PERMISSION)


class ListRequest(BaseModel):
    model_config = ConfigDict(extra="allow")


class ConfirmRequest(BaseModel):
    id: int = Field(gt=0)


class IdRequest(BaseModel):
    id: int = Field(gt=0)


class ConfirmBatchRequest(BaseModel):
    model_config = ConfigDict(extra="ignore")
    week_start: str | None = None


class ConfirmPreviewRequest(BaseModel):
    week_start: str


class ScopedConfirmRequest(ConfirmPreviewRequest):
    ids: list[StrictInt] = Field(min_length=1)
    preview_token: str = Field(pattern=r"^[0-9a-f]{64}$")


class RemarkRequest(BaseModel):
    model_config = ConfigDict(extra="ignore")
    id: int = Field(gt=0)
    remark: str | None


class FormulaItem(BaseModel):
    model_config = ConfigDict(extra="ignore")
    lipid: str | None = None
    formula: str | None = None


class YieldRequest(BaseModel):
    model_config = ConfigDict(extra="ignore")
    week_start: str | None = None
    formulas: list[FormulaItem] | None = None


class CheckoutSelectedRequest(BaseModel):
    model_config = ConfigDict(extra="ignore")
    week_start: str | None = None
    ids: list[StrictInt] = Field(min_length=1)


def _viewer_name(user: SysUser) -> str:
    return (user.display_name or "").strip()


@router.post("/column_values", dependencies=[require(PAGE_PERMISSION)])
def weekly_column_values(data: ColumnValuesRequest, db: Session = Depends(get_db)) -> dict:
    return success(service.get_column_values(db, data.model_dump()))


@router.post("/list", dependencies=[require(PAGE_PERMISSION)])
def list_rows(
    data: ListRequest | None = None,
    db: Session = Depends(get_db),
    current_user: SysUser = Depends(get_current_user),
    context: UserContext = Depends(get_user_context),
) -> dict:
    return success(service.get_list(
        db,
        data.model_dump() if data else {},
        viewer=_viewer_name(current_user),
        refresh=_can_write(context),
        manager_view=can_manage(context, "lnp_weekly"),
    ))


@router.post(
    "/generate",
    dependencies=[require(PAGE_PERMISSION), Depends(_require_edit_or_manage), audit_quiet("生成当周LNP需求", "lnp_weekly")],
)
def generate_rows(data: ListRequest | None = None, db: Session = Depends(get_db)) -> dict:
    payload = data.model_dump() if data else {}
    week = service.parse_week_start(payload.get("week_start"))
    return success(service.generate_week(db, week))


@router.post("/remark", dependencies=[require(PAGE_PERMISSION), audit_quiet("保存每周LNP备注", "lnp_weekly")])
def save_remark(
    data: RemarkRequest,
    db: Session = Depends(get_db),
    context: UserContext = Depends(get_user_context),
) -> dict:
    return success(service.save_remark(
        db,
        {"id": data.id, "remark": data.remark},
        can_manage_remark=can_manage(context, "lnp_weekly"),
    ))


@router.post("/export", dependencies=[require(PAGE_PERMISSION)])
def export_rows(
    data: ListRequest | None = None,
    db: Session = Depends(get_db),
    context: UserContext = Depends(get_user_context),
):
    payload = data.model_dump() if data else {}
    return service.export_week(db, payload, record_export=_can_write(context) and not payload.get("copy_only"))


@router.post(
    "/qc/import",
    dependencies=[
        require(PAGE_PERMISSION), Depends(_require_header_ops), audit_quiet("批量上传每周LNP质控", "lnp_weekly"),
    ],
)
def import_qc(
    file: UploadFile = File(...),
    week_start: str = Form(default=""),
    db: Session = Depends(get_db),
) -> dict:
    content = read_limited(file, label=upload_filename(file.filename))
    return success(service.import_qc(db, content, upload_filename(file.filename), week_start))


@router.post("/yield/formulas", dependencies=[require(PAGE_PERMISSION), audit_quiet("查看每周LNP得率公式", "lnp_weekly")])
def list_yield_formulas(data: YieldRequest | None = None, db: Session = Depends(get_db)) -> dict:
    payload = data.model_dump() if data else {}
    return success(service.list_formulas(db, payload.get("week_start")))


@router.post(
    "/yield/calculate",
    dependencies=[
        require(PAGE_PERMISSION), Depends(_require_header_ops), audit_quiet("计算每周LNP得率", "lnp_weekly"),
    ],
)
def calculate_yield(data: YieldRequest | None = None, db: Session = Depends(get_db)) -> dict:
    payload = data.model_dump() if data else {}
    return success(service.calculate_week(db, payload.get("week_start"), formulas=payload.get("formulas")))


@router.post(
    "/yield/checkout",
    dependencies=[
        require(PAGE_PERMISSION), Depends(_require_header_ops), audit_quiet("每周LNP按得率出库", "lnp_weekly"),
    ],
)
def checkout_yield(
    data: YieldRequest | None = None,
    db: Session = Depends(get_db),
    current_user: SysUser = Depends(get_current_user),
) -> dict:
    payload = data.model_dump() if data else {}
    return success(service.checkout_week(db, payload.get("week_start"), applicant=actor_name(current_user)))


@router.post(
    "/checkout",
    dependencies=[
        require(PAGE_PERMISSION), Depends(_require_header_ops), audit_quiet("每周LNP勾选出库", "lnp_weekly"),
    ],
)
def checkout_selected(
    data: CheckoutSelectedRequest,
    db: Session = Depends(get_db),
    current_user: SysUser = Depends(get_current_user),
) -> dict:
    return success(service.checkout_week(
        db, data.week_start, applicant=actor_name(current_user), ids=list(data.ids),
    ))


@router.post(
    "/delete",
    dependencies=[
        require(PAGE_PERMISSION),
        require_holder(WEEKLY_MANAGE),
        audit_quiet("删除每周LNP需求", "lnp_weekly"),
    ],
)
def delete_row(data: IdRequest, db: Session = Depends(get_db)) -> dict:
    result = service.delete_row(db, data.id)
    forget_now(db, "lnp_weekly", [data.id])
    return success(result)


@router.post("/reject", dependencies=[require(PAGE_PERMISSION), audit_quiet("驳回每周LNP需求", "lnp_weekly")])
def reject_row(
    data: IdRequest,
    db: Session = Depends(get_db),
    context: UserContext = Depends(get_user_context),
) -> dict:
    return success(service.reject_row(
        db,
        data.id,
        can_reject=service.can_reject_weekly(context),
    ))


@router.post("/confirm", dependencies=[require(CONFIRM_PERMISSION, audit="确认每周LNP需求")])
def confirm_row(
    data: ConfirmRequest,
    db: Session = Depends(get_db),
    current_user: SysUser = Depends(get_current_user),
) -> dict:
    return success(service.confirm(db, data.model_dump(), confirmed_by=_viewer_name(current_user)))


@router.post(
    "/confirm-preview",
    dependencies=[require(CONFIRM_PERMISSION), audit_quiet("预览每周LNP待确认行", "lnp_weekly")],
)
def preview_confirm_rows(
    data: ConfirmPreviewRequest,
    db: Session = Depends(get_db),
    current_user: SysUser = Depends(get_current_user),
) -> dict:
    return success(service.preview_confirm_batch(
        db, data.week_start, actor=_viewer_name(current_user), actor_id=current_user.id,
    ))


@router.post("/confirm-batch", dependencies=[require(CONFIRM_PERMISSION, audit="批量确认每周LNP需求")])
def confirm_rows(
    data: ScopedConfirmRequest,
    db: Session = Depends(get_db),
    current_user: SysUser = Depends(get_current_user),
) -> dict:
    return success(service.confirm_batch(
        db, data.week_start, actor=_viewer_name(current_user), actor_id=current_user.id,
        ids=data.ids, preview_token=data.preview_token,
    ))


@router.post("/return/list", dependencies=[require(PAGE_PERMISSION)])
def list_returns(data: ConfirmBatchRequest | None = None, db: Session = Depends(get_db)) -> dict:
    payload = data.model_dump() if data else {}
    return success(service.list_returns(db, payload.get("week_start")))


@router.post(
    "/return/confirm",
    dependencies=[require(PAGE_PERMISSION), Depends(_require_header_ops), audit_quiet("每周LNP回库", "lnp_weekly")],
)
def confirm_return_row(
    data: IdRequest,
    db: Session = Depends(get_db),
    current_user: SysUser = Depends(get_current_user),
) -> dict:
    return success(service.confirm_return(db, data.id, actor=actor_name(current_user)))


@router.post(
    "/return/confirm-batch",
    dependencies=[require(PAGE_PERMISSION), Depends(_require_header_ops), audit_quiet("每周LNP批量回库", "lnp_weekly")],
)
def confirm_return_rows(
    data: ConfirmBatchRequest | None = None,
    db: Session = Depends(get_db),
    current_user: SysUser = Depends(get_current_user),
) -> dict:
    payload = data.model_dump() if data else {}
    return success(service.confirm_return_batch(db, payload.get("week_start"), actor=actor_name(current_user)))
