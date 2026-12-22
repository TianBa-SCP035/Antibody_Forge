from fastapi import APIRouter, Depends, File, Form, UploadFile
from fastapi.responses import Response
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.orm import Session

from core.response import success
from db.session import get_db
from integrations.drm_service import encrypted_download
from models.system import SysUser
from modules.auth.dependencies import actor_name, get_current_user
from modules.auth.permissions import UserContext, get_user_context, require, require_holder
from modules.molecular_cell.group_a import service
from modules.molecular_cell.menu_unread.service import forget_now
from modules.molecular_cell.module_manage import can_manage, require_module_manage, touches_manage
from modules.molecular_cell.order_list_headers import ColumnValuesRequest
from modules.molecular_cell.permissions import TOTAL_ADMIN_PERMISSION
from modules.system.audit_routes import audit_quiet

router = APIRouter()
PAGE_PERMISSION = "molecular.page.group_a"
EDIT_PERMISSION = "molecular.group_a.edit"
PLACE_PERMISSION = "molecular.group_a.place_from_synthesis"
MANAGE_PERMISSION = "molecular.group_a.manage"
_MANAGE_KEYS = ("mark_started", "mark_finished")


class ListRequest(BaseModel):
    model_config = ConfigDict(extra="allow")


class SaveRequest(BaseModel):
    model_config = ConfigDict(extra="allow")
    id: int | None = Field(default=None, gt=0)


class BatchSaveItem(BaseModel):
    model_config = ConfigDict(extra="allow")
    id: int = Field(gt=0)


class BatchSaveRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    items: list[BatchSaveItem] = Field(min_length=1, max_length=service.MAX_BATCH_SAVE_ITEMS)


class OrderIdRequest(BaseModel):
    id: int = Field(gt=0)


class SynthesisHandoffRequest(BaseModel):
    synthesis_id: int = Field(gt=0)


class FileIdRequest(BaseModel):
    id: int = Field(gt=0)


@router.post("/list", dependencies=[require(PAGE_PERMISSION)])
def list_orders(data: ListRequest | None = None, db: Session = Depends(get_db)) -> dict:
    return success(service.get_list(db, data.model_dump() if data else {}))


@router.post("/column_values", dependencies=[require(PAGE_PERMISSION)])
def order_column_values(data: ColumnValuesRequest, db: Session = Depends(get_db)) -> dict:
    return success(service.get_column_values(db, data.model_dump()))


def _require_edit_or_manage(context: UserContext = Depends(get_user_context)) -> None:
    if not can_manage(context, "group_a"):
        context.require(EDIT_PERMISSION)


def _touches_group_a_dates(db: Session, payload: dict) -> bool:
    if not any(k in payload for k in ("start_date", "conclude_date")):
        return False
    row_id = service.parse_row_id(payload.get("id"))
    existing = db.get(service._O, row_id) if row_id is not None else None
    for key in ("start_date", "conclude_date"):
        if key not in payload:
            continue
        cleaned = service.clean_field(service.FIELDS[key], payload.get(key))
        current = getattr(existing, key, None) if existing is not None else None
        if cleaned != current:
            return True
    return False


@router.post("/save", dependencies=[
    require(PAGE_PERMISSION, MANAGE_PERMISSION, TOTAL_ADMIN_PERMISSION), Depends(_require_edit_or_manage), audit_quiet("保存A组抗体改造", "group_a"),
])
def save_order(
    data: SaveRequest,
    db: Session = Depends(get_db),
    current_user: SysUser = Depends(get_current_user),
    context: UserContext = Depends(get_user_context),
) -> dict:
    payload = data.model_dump(exclude_unset=True)
    managed = touches_manage(payload, *_MANAGE_KEYS) or _touches_group_a_dates(db, payload)
    if managed:
        require_module_manage(context, "group_a")
    if not context.allows(PAGE_PERMISSION):
        manage_only = (
            managed
            and payload.get("id") not in (None, "")
            and not (set(payload) - {"id", "_expected", *_MANAGE_KEYS, "start_date", "conclude_date"})
        )
        if not manage_only:
            context.require(PAGE_PERMISSION)
    result = service.save(db, payload, created_by=actor_name(current_user))
    if managed:
        forget_now(db, "group_a", [result.get("id")])
    return success(result)


@router.post("/batch_save", dependencies=[
    require(PAGE_PERMISSION, MANAGE_PERMISSION, TOTAL_ADMIN_PERMISSION), Depends(_require_edit_or_manage), audit_quiet("批量保存A组抗体改造", "group_a"),
])
def batch_save_orders(
    data: BatchSaveRequest,
    db: Session = Depends(get_db),
    context: UserContext = Depends(get_user_context),
) -> dict:
    items = [item.model_dump(exclude_unset=True) for item in data.items]
    service.validate_batch_keys(items)
    manages = can_manage(context, "group_a")
    has_page = context.allows(PAGE_PERMISSION)
    if not has_page:
        for item in items:
            if (set(item) - {"id", "_expected", "start_date", "conclude_date"}) or not (
                {"start_date", "conclude_date"} & set(item)
            ):
                context.require(PAGE_PERMISSION)
    managed_ids: list[int] = []
    result = service.batch_save(
        db,
        items,
        can_manage_dates=manages,
        allow_ordinary_fields=has_page,
        managed_ids=managed_ids,
        commit=False,
    )
    if managed_ids:
        forget_now(db, "group_a", managed_ids, commit=False)
    db.commit()
    return success(result)


@router.post("/handoff_synthesis", dependencies=[require(PLACE_PERMISSION, audit="改造单下到A组")])
def handoff_synthesis(
    data: SynthesisHandoffRequest,
    db: Session = Depends(get_db),
    current_user: SysUser = Depends(get_current_user),
) -> dict:
    return success(service.handoff_from_synthesis(db, data.synthesis_id, created_by=actor_name(current_user)))


@router.post("/conclude", dependencies=[require_holder(MANAGE_PERMISSION, audit="A组直接结题")])
def conclude_order(
    data: OrderIdRequest,
    db: Session = Depends(get_db),
    context: UserContext = Depends(get_user_context),
) -> dict:
    require_module_manage(context, "group_a")
    result = service.conclude(db, data.id)
    forget_now(db, "group_a", [data.id])
    return success(result)


@router.post("/delete", dependencies=[require_holder(MANAGE_PERMISSION, audit="删除A组抗体改造")])
def delete_order(
    data: OrderIdRequest,
    db: Session = Depends(get_db),
    context: UserContext = Depends(get_user_context),
) -> dict:
    require_module_manage(context, "group_a")
    result = service.delete_order(db, data.id)
    forget_now(db, "group_a", [data.id])
    return success(result)


@router.post("/handoff_transfection", dependencies=[require_holder(MANAGE_PERMISSION, audit="A组交到质粒转染")])
def handoff_transfection(
    data: OrderIdRequest,
    db: Session = Depends(get_db),
    current_user: SysUser = Depends(get_current_user),
    context: UserContext = Depends(get_user_context),
) -> dict:
    require_module_manage(context, "group_a")
    result = service.handoff_to_transfection(db, data.id, created_by=actor_name(current_user))
    forget_now(db, "group_a", [data.id])
    return success(result)


@router.post("/files/upload", dependencies=[
    require(PAGE_PERMISSION), Depends(_require_edit_or_manage), audit_quiet("上传A组策略表格", "group_a"),
])
def upload_file(
    order_id: int = Form(gt=0),
    file: UploadFile = File(...),
    file_kind: str = Form(default=""),
    db: Session = Depends(get_db),
    current_user: SysUser = Depends(get_current_user),
) -> dict:
    return success(service.upload_file(
        db,
        order_id,
        file,
        uploaded_by=actor_name(current_user),
        file_kind=file_kind,
    ))


@router.post("/files/delete", dependencies=[
    require(PAGE_PERMISSION), Depends(_require_edit_or_manage), audit_quiet("删除A组策略表格", "group_a"),
])
def delete_file(data: FileIdRequest, db: Session = Depends(get_db)) -> dict:
    return success(service.delete_file(db, data.id))


@router.get("/files/{file_id}", dependencies=[require(PAGE_PERMISSION)])
def download_file(file_id: int, db: Session = Depends(get_db)) -> Response:
    path, name = service.file_download(db, file_id)
    return encrypted_download(db, path, name)
