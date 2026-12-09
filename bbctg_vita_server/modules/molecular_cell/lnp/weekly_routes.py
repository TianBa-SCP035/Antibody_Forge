from fastapi import APIRouter, Depends
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.orm import Session

from core.response import success
from db.session import get_db
from models.system import SysUser
from modules.auth.dependencies import actor_name, get_current_user
from modules.auth.permissions import require
from modules.molecular_cell.lnp import weekly_service as service
from modules.molecular_cell.lnp.amount import week_monday
from modules.system.audit_routes import audit_quiet
from utils.clock import now_local

router = APIRouter()
PAGE_PERMISSION = "molecular.page.lnp_weekly"
CONFIRM_PERMISSION = "molecular.lnp_weekly.confirm"


class ListRequest(BaseModel):
    model_config = ConfigDict(extra="allow")


class ConfirmRequest(BaseModel):
    id: int = Field(gt=0)


class RemarkRequest(BaseModel):
    model_config = ConfigDict(extra="ignore")
    id: int = Field(gt=0)
    remark: str | None = None


@router.post("/list", dependencies=[require(PAGE_PERMISSION)])
def list_rows(data: ListRequest | None = None, db: Session = Depends(get_db)) -> dict:
    return success(service.get_list(db, data.model_dump() if data else {}))


@router.post("/generate", dependencies=[require(PAGE_PERMISSION), audit_quiet("生成当周LNP需求", "lnp_weekly")])
def generate_rows(data: ListRequest | None = None, db: Session = Depends(get_db)) -> dict:
    payload = data.model_dump() if data else {}
    week = service.parse_week_start(payload.get("week_start")) if payload.get("week_start") else week_monday(now_local().date())
    return success(service.generate_week(db, week))


@router.post("/remark", dependencies=[require(PAGE_PERMISSION), audit_quiet("保存每周LNP备注", "lnp_weekly")])
def save_remark(data: RemarkRequest, db: Session = Depends(get_db)) -> dict:
    return success(service.save_remark(db, {"id": data.id, "remark": data.remark}))


@router.post("/confirm", dependencies=[require(CONFIRM_PERMISSION, audit="确认每周LNP需求")])
def confirm_row(
    data: ConfirmRequest,
    db: Session = Depends(get_db),
    current_user: SysUser = Depends(get_current_user),
) -> dict:
    return success(service.confirm(db, data.model_dump(), confirmed_by=actor_name(current_user)))
