from typing import Any

from fastapi import APIRouter, Depends, File, UploadFile
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.orm import Session

from core.response import success
from db.session import get_db
from models.system import SysUser
from modules.auth.dependencies import actor_name, get_current_user
from modules.auth.permissions import UserContext, get_user_context, require
from modules.molecular_cell.menu_unread.service import forget_now
from modules.molecular_cell.module_manage import can_manage, require_module_manage, touches_manage
from modules.molecular_cell.order_list_headers import ColumnValuesRequest
from modules.molecular_cell.permissions import TOTAL_ADMIN_PERMISSION
from modules.molecular_cell.reference_drug import service
from utils.excel import xlsx_response
from utils.uploads import read_limited, upload_filename

router = APIRouter()
PAGE_PERMISSION = "molecular.page.reference_drug"
EDIT_PERMISSION = "molecular.reference_drug.edit"
MANAGE_PERMISSION = "molecular.reference_drug.manage"
_MANAGE_KEYS = ("mark_started", "mark_finished", "synthesis_started_at", "synthesis_ended_at")
_BATCH_MANAGE_KEYS = ("synthesis_started_at", "synthesis_ended_at")


def _require_edit_or_manage(context: UserContext = Depends(get_user_context)) -> None:
    if not can_manage(context, "reference_drug"):
        context.require(EDIT_PERMISSION)


class ListRequest(BaseModel):
    model_config = ConfigDict(extra="allow")


class SaveRequest(BaseModel):
    model_config = ConfigDict(extra="allow")
    id: int | None = Field(default=None, gt=0)


class BatchSaveItem(BaseModel):
    model_config = ConfigDict(extra="allow")
    id: int = Field(gt=0)
    expected: dict[str, Any] | None = Field(default=None, alias="_expected")


class BatchSaveRequest(BaseModel):
    items: list[BatchSaveItem] = Field(min_length=1, max_length=service.MAX_BATCH_SAVE_ITEMS)


class ConcludeRequest(BaseModel):
    id: int = Field(gt=0)


@router.post("/list", dependencies=[require(PAGE_PERMISSION)])
def list_rows(data: ListRequest | None = None, db: Session = Depends(get_db)) -> dict:
    return success(service.get_list(db, data.model_dump() if data else {}))


@router.post("/column_values", dependencies=[require(PAGE_PERMISSION)])
def order_column_values(data: ColumnValuesRequest, db: Session = Depends(get_db)) -> dict:
    return success(service.get_column_values(db, data.model_dump()))


@router.post(
    "/save",
    dependencies=[
        # 页面码保留总管理原有入口，不能单独授权保存。
        require(EDIT_PERMISSION, MANAGE_PERMISSION, TOTAL_ADMIN_PERMISSION, PAGE_PERMISSION, audit="保存对照药合成"),
        Depends(_require_edit_or_manage),
    ],
)
def save_row(
    data: SaveRequest,
    db: Session = Depends(get_db),
    current_user: SysUser = Depends(get_current_user),
    context: UserContext = Depends(get_user_context),
) -> dict:
    payload = data.model_dump(exclude_unset=True)
    managed = touches_manage(payload, *_MANAGE_KEYS)
    manages = can_manage(context, "reference_drug")
    if managed:
        require_module_manage(context, "reference_drug")
    if data.id is None or set(payload) - {"id", "_expected", *_MANAGE_KEYS, "remark"}:
        context.require(EDIT_PERMISSION)
    can_edit = context.allows(EDIT_PERMISSION)
    result = service.save(
        db,
        payload,
        ordered_by=actor_name(current_user),
        can_edit=can_edit,
        can_manage_time=manages,
        can_manage_remark=manages,
        can_edit_order=can_edit and manages,
    )
    if managed:
        forget_now(db, "reference_drug", [result.get("id")])
    return success(result)


@router.post(
    "/batch_save",
    dependencies=[
        # 页面码保留总管理原有入口，不能单独授权保存。
        require(EDIT_PERMISSION, MANAGE_PERMISSION, PAGE_PERMISSION, audit="批量保存对照药合成"),
        Depends(_require_edit_or_manage),
    ],
)
def batch_save_rows(
    data: BatchSaveRequest,
    db: Session = Depends(get_db),
    current_user: SysUser = Depends(get_current_user),
    context: UserContext = Depends(get_user_context),
) -> dict:
    items = [item.model_dump(exclude_unset=True, by_alias=True) for item in data.items]
    service.validate_batch_keys(items)
    manages = can_manage(context, "reference_drug")
    managed_ids = [item["id"] for item in items if touches_manage(item, *_BATCH_MANAGE_KEYS)]
    if managed_ids:
        require_module_manage(context, "reference_drug")
    if any(set(item) - {"id", "_expected", *_BATCH_MANAGE_KEYS, "remark"} for item in items):
        context.require(EDIT_PERMISSION)
    can_edit = context.allows(EDIT_PERMISSION)
    result = service.batch_save(
        db,
        items,
        ordered_by=actor_name(current_user),
        can_edit=can_edit,
        can_manage_time=manages,
        can_manage_remark=manages,
        can_edit_order=can_edit and manages,
        commit=False,
    )
    if managed_ids:
        forget_now(db, "reference_drug", managed_ids, commit=False)
    db.commit()
    return success(result)


@router.post("/conclude", dependencies=[require(EDIT_PERMISSION, MANAGE_PERMISSION, TOTAL_ADMIN_PERMISSION, audit="对照药结题")])
def conclude_row(
    data: ConcludeRequest,
    db: Session = Depends(get_db),
    context: UserContext = Depends(get_user_context),
) -> dict:
    require_module_manage(context, "reference_drug")
    result = service.conclude(db, data.id)
    forget_now(db, "reference_drug", [data.id])
    return success(result)


@router.post("/delete", dependencies=[require(EDIT_PERMISSION, MANAGE_PERMISSION, TOTAL_ADMIN_PERMISSION, audit="删除对照药合成")])
def delete_row(
    data: ConcludeRequest,
    db: Session = Depends(get_db),
    context: UserContext = Depends(get_user_context),
) -> dict:
    require_module_manage(context, "reference_drug")
    result = service.delete_row(db, data.id)
    forget_now(db, "reference_drug", [data.id])
    return success(result)


@router.get("/template", dependencies=[require(PAGE_PERMISSION)])
def download_template(db: Session = Depends(get_db)) -> object:
    output, filename = service.template_workbook()
    return xlsx_response(db, output, filename)


@router.post("/export", dependencies=[require(PAGE_PERMISSION)])
def export_rows(data: ListRequest | None = None, db: Session = Depends(get_db)) -> object:
    output, filename = service.export_workbook(db, data.model_dump() if data else {})
    return xlsx_response(db, output, filename)


@router.post("/import", dependencies=[require(EDIT_PERMISSION, audit="导入对照药合成")])
def import_rows(
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
    current_user: SysUser = Depends(get_current_user),
) -> dict:
    content = read_limited(file)
    return success(service.import_workbook(
        db,
        content,
        upload_filename(file.filename),
        ordered_by=actor_name(current_user),
    ))
