from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from core.response import success
from db.session import get_db
from models.system import SysUser
from modules.auth.dependencies import get_current_user
from modules.cell_line import service
from modules.system.audit_context import AuditAction
from modules.system.audit_routes import audit
from utils.model_fields import fields_request_model
from utils.pagination import DEFAULT_PAGE_LIMIT, MAX_PAGE_LIMIT

router = APIRouter()
OrderRequest = fields_request_model("CellLineOrderRequest", service.FIELDS)


@router.get("/orders", dependencies=[Depends(get_current_user)])
def list_orders(
    page: int = Query(1, ge=1),
    limit: int = Query(DEFAULT_PAGE_LIMIT, ge=1, le=MAX_PAGE_LIMIT),
    sort_field: str = "",
    sort_dir: str = "asc",
    db: Session = Depends(get_db),
) -> dict:
    return success(service.list_orders(db, page, limit, sort_field, sort_dir))


@router.post("/orders", dependencies=[audit(AuditAction("cell_line.order.create", "细胞下单", "create", "cell_line_order"))])
def create_order(
    data: OrderRequest,
    db: Session = Depends(get_db),
    user: SysUser = Depends(get_current_user),
) -> dict:
    return success(service.create_order(db, data.model_dump(exclude_unset=True), user))
