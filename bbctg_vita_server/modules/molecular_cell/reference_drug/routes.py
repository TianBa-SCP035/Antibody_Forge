from fastapi import APIRouter, Depends, File, UploadFile
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.orm import Session

from core.response import success
from db.session import get_db
from models.system import SysUser
from modules.auth.dependencies import actor_name, get_current_user
from modules.auth.permissions import UserContext, get_user_context, require
from modules.molecular_cell.reference_drug import service
from utils.excel import xlsx_response
from utils.uploads import read_limited, upload_filename

router = APIRouter()
PAGE_PERMISSION = "molecular.page.reference_drug"
EDIT_PERMISSION = "molecular.reference_drug.edit"


class ListRequest(BaseModel):
    model_config = ConfigDict(extra="allow")


class SaveRequest(BaseModel):
    model_config = ConfigDict(extra="allow")
    id: int | None = Field(default=None, gt=0)


class ConcludeRequest(BaseModel):
    id: int = Field(gt=0)


@router.post("/list", dependencies=[require(PAGE_PERMISSION)])
def list_rows(data: ListRequest | None = None, db: Session = Depends(get_db)) -> dict:
    return success(service.get_list(db, data.model_dump() if data else {}))


@router.post("/save", dependencies=[require(PAGE_PERMISSION, EDIT_PERMISSION, audit="保存对照药合成")])
def save_row(
    data: SaveRequest,
    db: Session = Depends(get_db),
    current_user: SysUser = Depends(get_current_user),
    context: UserContext = Depends(get_user_context),
) -> dict:
    return success(service.save(
        db,
        data.model_dump(exclude_unset=True),
        ordered_by=actor_name(current_user),
        can_edit=context.allows(EDIT_PERMISSION),
    ))


@router.post("/conclude", dependencies=[require(EDIT_PERMISSION, audit="对照药结题")])
def conclude_row(data: ConcludeRequest, db: Session = Depends(get_db)) -> dict:
    return success(service.conclude(db, data.id))


@router.post("/delete", dependencies=[require(EDIT_PERMISSION, audit="删除对照药合成")])
def delete_row(data: ConcludeRequest, db: Session = Depends(get_db)) -> dict:
    return success(service.delete_row(db, data.id))


@router.get("/template", dependencies=[require(PAGE_PERMISSION)])
def download_template() -> object:
    output, filename = service.template_workbook()
    return xlsx_response(output, filename)


@router.post("/export", dependencies=[require(PAGE_PERMISSION)])
def export_rows(data: ListRequest | None = None, db: Session = Depends(get_db)) -> object:
    output, filename = service.export_workbook(db, data.model_dump() if data else {})
    return xlsx_response(output, filename)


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
