from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from core.response import success
from db.session import get_db
from modules.auth.permissions import UserContext, get_user_context
from modules.molecular_cell.menu_unread import service
from modules.system.audit_routes import audit_quiet

router = APIRouter()


class ViewRequest(BaseModel):
    module: str = Field(min_length=1, max_length=32)


@router.post("/list")
def list_unread(
    db: Session = Depends(get_db),
    context: UserContext = Depends(get_user_context),
) -> dict:
    return success(service.counts(db, context))


@router.post("/view", dependencies=[audit_quiet("打开分子与细胞列表", "菜单已读")])
def mark_viewed(
    data: ViewRequest,
    db: Session = Depends(get_db),
    context: UserContext = Depends(get_user_context),
) -> dict:
    return success(service.mark_viewed(db, context, data.module))
