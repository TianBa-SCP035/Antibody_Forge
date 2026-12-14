from fastapi import APIRouter, Depends
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.orm import Session

from core.response import success
from db.session import get_db
from models.system import SysUser
from modules.auth.dependencies import actor_name, get_current_user
from modules.auth.permissions import UserContext, get_user_context, require
from modules.molecular_cell.group_b import service
from modules.molecular_cell.menu_unread.service import forget_now
from modules.molecular_cell.module_manage import can_manage, require_module_manage, touches_manage
from modules.molecular_cell.order_list_headers import ColumnValuesRequest

router = APIRouter()
PAGE_PERMISSION = "molecular.page.group_b"
EDIT_PERMISSION = "molecular.group_b.edit"
MANAGE_PERMISSION = "molecular.group_b.manage"
_MANAGE_KEYS = ("mark_started", "mark_finished", "start_date", "conclude_date")
_EDIT_ONLY_KEYS = ("eng_requirement", "plasmid_destination")


def _manage_or_remark_only(payload: dict) -> bool:
    if payload.get("id") in (None, ""):
        return False
    return not (set(payload) - {"id", "_expected", *_MANAGE_KEYS, "remark", "inbound_plasmid_name"})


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


@router.post("/column_values", dependencies=[require(PAGE_PERMISSION)])
def order_column_values(data: ColumnValuesRequest, db: Session = Depends(get_db)) -> dict:
    return success(service.get_column_values(db, data.model_dump()))


@router.post(
    "/save",
    dependencies=[require(PAGE_PERMISSION, EDIT_PERMISSION, MANAGE_PERMISSION, audit="保存B组抗原细胞系质粒构建")],
)
def save_order(
    data: SaveRequest,
    db: Session = Depends(get_db),
    current_user: SysUser = Depends(get_current_user),
    context: UserContext = Depends(get_user_context),
) -> dict:
    payload = data.model_dump(exclude_unset=True)
    managed = touches_manage(payload, *_MANAGE_KEYS)
    manages = can_manage(context, "group_b")
    if managed:
        require_module_manage(context, "group_b")
    if payload.get("id") in (None, "") or any(k in payload for k in _EDIT_ONLY_KEYS):
        context.require(EDIT_PERMISSION)
    if not context.allows(PAGE_PERMISSION, EDIT_PERMISSION):
        if not (_manage_or_remark_only(payload) and manages):
            context.require(PAGE_PERMISSION)
    result = service.save(
        db,
        payload,
        created_by=actor_name(current_user),
        can_manage_remark=manages,
    )
    if managed:
        forget_now(db, "group_b", [result.get("id")])
    return success(result)


@router.post("/conclude", dependencies=[require(EDIT_PERMISSION, MANAGE_PERMISSION, audit="B组直接结题")])
def conclude_order(
    data: OrderIdRequest,
    db: Session = Depends(get_db),
    context: UserContext = Depends(get_user_context),
) -> dict:
    require_module_manage(context, "group_b")
    result = service.conclude(db, data.id)
    forget_now(db, "group_b", [data.id])
    return success(result)


@router.post("/close", dependencies=[require(EDIT_PERMISSION, MANAGE_PERMISSION, audit="B组结题")])
def close_order(
    data: OrderIdRequest,
    db: Session = Depends(get_db),
    context: UserContext = Depends(get_user_context),
) -> dict:
    require_module_manage(context, "group_b")
    result = service.close_status(db, data.id)
    forget_now(db, "group_b", [data.id])
    return success(result)


@router.post("/delete", dependencies=[require(EDIT_PERMISSION, MANAGE_PERMISSION, audit="删除B组抗原细胞系质粒构建")])
def delete_order(
    data: OrderIdRequest,
    db: Session = Depends(get_db),
    context: UserContext = Depends(get_user_context),
) -> dict:
    require_module_manage(context, "group_b")
    result = service.delete_order(db, data.id)
    forget_now(db, "group_b", [data.id])
    return success(result)
