from fastapi import APIRouter, Depends
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.orm import Session

from core.response import success
from db.session import get_db
from models.system import SysUser
from modules.auth.dependencies import actor_name, get_current_user
from modules.auth.permissions import UserContext, get_user_context, require
from modules.molecular_cell.lnp import order_service as service
from modules.molecular_cell.menu_unread.service import forget_now
from modules.molecular_cell.module_manage import can_manage, require_module_manage
from modules.molecular_cell.order_list_headers import ColumnValuesRequest
from modules.system.audit_routes import audit_quiet

router = APIRouter()
PAGE_PERMISSION = "molecular.page.lnp_order"
EDIT_PERMISSION = "molecular.lnp_order.edit"


def _require_edit_or_manage(context: UserContext = Depends(get_user_context)) -> None:
    if not can_manage(context, "lnp_order"):
        context.require(EDIT_PERMISSION)


def _require_manage(context: UserContext = Depends(get_user_context)) -> None:
    require_module_manage(context, "lnp_order")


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


@router.post("/list", dependencies=[require(PAGE_PERMISSION)])
def list_orders(data: ListRequest | None = None, db: Session = Depends(get_db)) -> dict:
    return success(service.get_list(db, data.model_dump() if data else {}))


@router.post("/column_values", dependencies=[require(PAGE_PERMISSION)])
def order_column_values(data: ColumnValuesRequest, db: Session = Depends(get_db)) -> dict:
    return success(service.get_column_values(db, data.model_dump()))


@router.post(
    "/save",
    dependencies=[require(PAGE_PERMISSION), Depends(_require_edit_or_manage), audit_quiet("保存抗原LNP下单", "lnp_order")],
)
def save_order(
    data: SaveRequest,
    db: Session = Depends(get_db),
    current_user: SysUser = Depends(get_current_user),
    context: UserContext = Depends(get_user_context),
) -> dict:
    return success(service.save(
        db,
        data.model_dump(exclude_unset=True),
        created_by=actor_name(current_user),
        can_manage_remark=can_manage(context, "lnp_order"),
    ))


@router.post(
    "/batch_save",
    dependencies=[require(PAGE_PERMISSION), Depends(_require_edit_or_manage), audit_quiet("批量保存抗原LNP下单", "lnp_order")],
)
def batch_save_orders(
    data: BatchSaveRequest,
    db: Session = Depends(get_db),
    context: UserContext = Depends(get_user_context),
) -> dict:
    items = [item.model_dump(exclude_unset=True) for item in data.items]
    service.validate_batch_keys(items)
    return success(service.batch_save(
        db,
        items,
        can_manage_remark=can_manage(context, "lnp_order"),
    ))


class IdRequest(BaseModel):
    id: int = Field(gt=0)


class StampRequest(BaseModel):
    id: int = Field(gt=0)
    action: str


@router.post(
    "/stamp",
    dependencies=[
        require(PAGE_PERMISSION), Depends(_require_manage), audit_quiet("记录抗原LNP构建或线性日期", "lnp_order"),
    ],
)
def stamp_order(data: StampRequest, db: Session = Depends(get_db)) -> dict:
    return success(service.stamp(db, data.model_dump()))


@router.post(
    "/pull",
    dependencies=[
        require(PAGE_PERMISSION), Depends(_require_manage), audit_quiet("从免疫方案带出LNP下单", "lnp_order"),
    ],
)
def pull_orders(
    db: Session = Depends(get_db),
    current_user: SysUser = Depends(get_current_user),
) -> dict:
    return success(service.pull_from_scheme(db, created_by=actor_name(current_user)))


@router.post("/delete", dependencies=[require(PAGE_PERMISSION), audit_quiet("删除抗原LNP下单", "lnp_order")])
def delete_order(
    data: IdRequest,
    db: Session = Depends(get_db),
    context: UserContext = Depends(get_user_context),
) -> dict:
    require_module_manage(context, "lnp_order")
    result = service.delete_order(db, data.id)
    forget_now(db, "lnp_order", [data.id])
    return success(result)
