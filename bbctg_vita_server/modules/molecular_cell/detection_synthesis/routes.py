from fastapi import APIRouter, Depends, File, Form, UploadFile
from fastapi.responses import FileResponse
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.orm import Session

from core.response import success
from db.session import get_db
from models.system import SysUser
from modules.auth.dependencies import actor_name, get_current_user
from modules.auth.permissions import require
from modules.molecular_cell.detection_synthesis import service

router = APIRouter()
PAGE_PERMISSION = "molecular.page.detection_synthesis"
EDIT_PERMISSION = "molecular.detection_synthesis.edit"


class ListRequest(BaseModel):
    model_config = ConfigDict(extra="allow")


class SaveRequest(BaseModel):
    id: int = Field(gt=0)
    species: str | None = None
    synthesis_subtype: str | None = None
    project_abbr: str | None = None
    source_status: str | None = None


class OrderIdRequest(BaseModel):
    id: int = Field(gt=0)


class FileIdRequest(BaseModel):
    id: int = Field(gt=0)


@router.post("/list", dependencies=[require(PAGE_PERMISSION)])
def list_orders(data: ListRequest | None = None, db: Session = Depends(get_db)) -> dict:
    return success(service.get_list(db, data.model_dump() if data else {}))


@router.post("/save", dependencies=[require(EDIT_PERMISSION, audit="保存检测与合成")])
def save_order(data: SaveRequest, db: Session = Depends(get_db)) -> dict:
    return success(service.save(db, data.model_dump(exclude_unset=True)))


@router.post("/conclude", dependencies=[require(EDIT_PERMISSION, audit="检测与合成直接结题")])
def conclude_order(data: OrderIdRequest, db: Session = Depends(get_db)) -> dict:
    return success(service.conclude(db, data.id))


@router.post("/handoff_plasmid", dependencies=[require(EDIT_PERMISSION, audit="检测与合成交接到合成与验证")])
def handoff_plasmid(
    data: OrderIdRequest,
    db: Session = Depends(get_db),
    current_user: SysUser = Depends(get_current_user),
) -> dict:
    return success(service.handoff_plasmid(db, data.id, created_by=actor_name(current_user)))


@router.post("/files/upload", dependencies=[require(EDIT_PERMISSION, audit="上传检测测序文件")])
def upload_file(
    order_id: int = Form(gt=0),
    file_kind: str = Form(min_length=1, max_length=16),
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
    current_user: SysUser = Depends(get_current_user),
) -> dict:
    return success(service.upload_file(db, order_id, file_kind, file, uploaded_by=actor_name(current_user)))


@router.post("/files/delete", dependencies=[require(EDIT_PERMISSION, audit="删除检测测序文件")])
def delete_file(data: FileIdRequest, db: Session = Depends(get_db)) -> dict:
    return success(service.delete_file(db, data.id))


@router.get("/files/{file_id}", dependencies=[require(PAGE_PERMISSION)])
def download_file(file_id: int, db: Session = Depends(get_db)) -> FileResponse:
    path, name = service.file_download(db, file_id)
    return FileResponse(path, filename=name)
