from typing import Any

from fastapi import APIRouter, Depends, Path, Query
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.orm import Session

from core.response import success
from db.session import get_db
from models.system import SysUser
from modules.auth.dependencies import get_current_user
from modules.auth.permissions import require
from modules.cell_line import service
from utils.header_filters import DEFAULT_VALUE_LIMIT, MAX_VALUE_LIMIT
from utils.model_fields import fields_request_model
from utils.pagination import DEFAULT_PAGE_LIMIT, MAX_PAGE_LIMIT

router = APIRouter()
ORDER_PAGE = "cell_line.page.order"
OrderRequest = fields_request_model("CellLineOrderRequest", service.FIELDS)


class OrderListRequest(BaseModel):
    model_config = ConfigDict(extra="allow")
    page: int = Field(default=1, ge=1)
    limit: int = Field(default=DEFAULT_PAGE_LIMIT, ge=1, le=MAX_PAGE_LIMIT)
    sort_field: str = ""
    sort_dir: str = "asc"
    keyword: str = ""
    project_no: str = ""
    target: str = ""
    ordered_by: str = ""
    category: str = ""
    field_filters: list[dict[str, Any]] | None = None


class OrderColumnValuesRequest(BaseModel):
    model_config = ConfigDict(extra="allow")
    field: str = Field(..., min_length=1, max_length=64)
    value_keyword: str = ""
    value_limit: int = Field(default=DEFAULT_VALUE_LIMIT, ge=1, le=MAX_VALUE_LIMIT)
    value_order: str = "value"


@router.get("/orders", dependencies=[require(ORDER_PAGE)])
def list_orders(
    page: int = Query(1, ge=1),
    limit: int = Query(DEFAULT_PAGE_LIMIT, ge=1, le=MAX_PAGE_LIMIT),
    sort_field: str = "",
    sort_dir: str = "asc",
    keyword: str = "",
    project_no: str = "",
    target: str = "",
    ordered_by: str = "",
    category: str = "",
    db: Session = Depends(get_db),
) -> dict:
    return success(
        service.list_orders(
            db,
            page,
            limit,
            sort_field,
            sort_dir,
            {
                "keyword": keyword,
                "project_no": project_no,
                "target": target,
                "ordered_by": ordered_by,
                "category": category,
            },
        )
    )


@router.post("/orders/list", dependencies=[require(ORDER_PAGE)])
def query_orders(
    data: OrderListRequest | None = None,
    db: Session = Depends(get_db),
) -> dict:
    return success(service.query_orders(db, data.model_dump() if data else {}))


@router.post("/orders/column_values", dependencies=[require(ORDER_PAGE)])
def order_column_values(
    data: OrderColumnValuesRequest,
    db: Session = Depends(get_db),
) -> dict:
    return success(service.get_column_values(db, data.model_dump()))


@router.post("/orders", dependencies=[require(ORDER_PAGE), require("cell_line.order.create", audit="细胞下单")])
def create_order(
    data: OrderRequest,
    db: Session = Depends(get_db),
    user: SysUser = Depends(get_current_user),
) -> dict:
    return success(service.create_order(db, data.model_dump(exclude_unset=True), user))


@router.post("/orders/{order_id}/update", dependencies=[require(ORDER_PAGE), require("cell_line.order.edit", audit="编辑细胞订单")])
def update_order(
    data: OrderRequest,
    order_id: int = Path(gt=0),
    db: Session = Depends(get_db),
) -> dict:
    return success(service.update_order(db, order_id, data.model_dump(exclude_unset=True)))


@router.post("/orders/{order_id}/delete", dependencies=[require(ORDER_PAGE), require("cell_line.order.delete", audit="删除细胞订单")])
def delete_order(
    order_id: int = Path(gt=0),
    db: Session = Depends(get_db),
) -> dict:
    return success(service.delete_order(db, order_id))
