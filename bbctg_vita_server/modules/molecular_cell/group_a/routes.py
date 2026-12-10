from fastapi import APIRouter, Depends, File, Form, UploadFile
from fastapi.responses import FileResponse
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.orm import Session

from core.response import success
from db.session import get_db
from models.system import SysUser
from modules.auth.dependencies import actor_name, get_current_user
from modules.auth.permissions import require
from modules.molecular_cell.group_a import service
from modules.system.audit_routes import audit_quiet

router = APIRouter()
PAGE_PERMISSION = "molecular.page.group_a"
HANDOFF_PERMISSION = "molecular.group_a.handoff"
PLACE_PERMISSION = "molecular.group_a.place_from_synthesis"


class ListRequest(BaseModel):
    model_config = ConfigDict(extra="allow")


class SaveRequest(BaseModel):
    model_config = ConfigDict(extra="allow")
    id: int | None = Field(default=None, gt=0)


class OrderIdRequest(BaseModel):
    id: int = Field(gt=0)


class SynthesisHandoffRequest(BaseModel):
    synthesis_id: int = Field(gt=0)


class FileIdRequest(BaseModel):
    id: int = Field(gt=0)


@router.post("/list", dependencies=[require(PAGE_PERMISSION)])
def list_orders(data: ListRequest | None = None, db: Session = Depends(get_db)) -> dict:
    return success(service.get_list(db, data.model_dump() if data else {}))


@router.post("/save", dependencies=[require(PAGE_PERMISSION), audit_quiet("保存A组构建", "group_a")])
def save_order(
    data: SaveRequest,
    db: Session = Depends(get_db),
    current_user: SysUser = Depends(get_current_user),
) -> dict:
    return success(service.save(db, data.model_dump(exclude_unset=True), created_by=actor_name(current_user)))


@router.post("/handoff_synthesis", dependencies=[require(PLACE_PERMISSION, audit="改造单下到A组")])
def handoff_synthesis(
    data: SynthesisHandoffRequest,
    db: Session = Depends(get_db),
    current_user: SysUser = Depends(get_current_user),
) -> dict:
    return success(service.handoff_from_synthesis(db, data.synthesis_id, created_by=actor_name(current_user)))


@router.post("/conclude", dependencies=[require(HANDOFF_PERMISSION, audit="A组直接结题")])
def conclude_order(data: OrderIdRequest, db: Session = Depends(get_db)) -> dict:
    return success(service.conclude(db, data.id))


@router.post("/delete", dependencies=[require(HANDOFF_PERMISSION, audit="删除A组构建")])
def delete_order(data: OrderIdRequest, db: Session = Depends(get_db)) -> dict:
    return success(service.delete_order(db, data.id))


@router.post("/handoff_transfection", dependencies=[require(HANDOFF_PERMISSION, audit="A组交到质粒转染")])
def handoff_transfection(
    data: OrderIdRequest,
    db: Session = Depends(get_db),
    current_user: SysUser = Depends(get_current_user),
) -> dict:
    return success(service.handoff_to_transfection(db, data.id, created_by=actor_name(current_user)))


@router.post("/files/upload", dependencies=[require(PAGE_PERMISSION), audit_quiet("上传A组策略表格", "group_a")])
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


@router.post("/files/delete", dependencies=[require(PAGE_PERMISSION), audit_quiet("删除A组策略表格", "group_a")])
def delete_file(data: FileIdRequest, db: Session = Depends(get_db)) -> dict:
    return success(service.delete_file(db, data.id))


@router.get("/files/{file_id}", dependencies=[require(PAGE_PERMISSION)])
def download_file(file_id: int, db: Session = Depends(get_db)) -> FileResponse:
    path, name = service.file_download(db, file_id)
    return FileResponse(path, filename=name)
