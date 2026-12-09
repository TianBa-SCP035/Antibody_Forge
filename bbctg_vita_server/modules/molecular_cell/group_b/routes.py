from fastapi import APIRouter, Depends
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.orm import Session

from core.response import success
from db.session import get_db
from models.system import SysUser
from modules.auth.dependencies import actor_name, get_current_user
from modules.auth.permissions import UserContext, get_user_context, require
from modules.molecular_cell.group_b import service

router = APIRouter()
PAGE_PERMISSION = "molecular.page.group_b"
EDIT_PERMISSION = "molecular.group_b.edit"


class ListRequest(BaseModel):
    model_config = ConfigDict(extra="allow")


class SaveRequest(BaseModel):
    model_config = ConfigDict(extra="allow")
    id: int | None = Field(default=None, gt=0)


class OrderIdRequest(BaseModel):
    id: int = Field(gt=0)


@router.post("/list", dependencies=[require(PAGE_PERMISSION)])
def list_orders(data: ListRequest | None = None, db: Session = Depends(get_db)) -> dict:
    return success(service.get_list(db, data.model_dump() if data else {}))


@router.post(
    "/save",
    dependencies=[require(PAGE_PERMISSION, EDIT_PERMISSION, audit="保存B组抗原细胞系质粒构建")],
)
def save_order(
    data: SaveRequest,
    db: Session = Depends(get_db),
    current_user: SysUser = Depends(get_current_user),
    context: UserContext = Depends(get_user_context),
) -> dict:
    payload = data.model_dump(exclude_unset=True)
    if service.needs_edit_permission(payload):
        context.require(EDIT_PERMISSION)
    return success(service.save(db, payload, created_by=actor_name(current_user)))


@router.post("/conclude", dependencies=[require(EDIT_PERMISSION, audit="B组直接结题")])
def conclude_order(data: OrderIdRequest, db: Session = Depends(get_db)) -> dict:
    return success(service.conclude(db, data.id))


@router.post("/close", dependencies=[require(EDIT_PERMISSION, audit="B组结题")])
def close_order(data: OrderIdRequest, db: Session = Depends(get_db)) -> dict:
    return success(service.close_status(db, data.id))


@router.post("/delete", dependencies=[require(EDIT_PERMISSION, audit="删除B组抗原细胞系质粒构建")])
def delete_order(data: OrderIdRequest, db: Session = Depends(get_db)) -> dict:
    return success(service.delete_order(db, data.id))
