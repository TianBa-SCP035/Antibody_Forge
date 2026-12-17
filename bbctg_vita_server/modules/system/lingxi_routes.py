from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from core.config import get_settings
from core.response import success
from db.session import get_db
from modules.auth.permissions import require
from modules.system import features
from modules.system.audit_context import AuditAction
from modules.system.audit_routes import audit

router = APIRouter()


@router.post("/launch", dependencies=[
    require("system.page.lingxi"),
    audit(AuditAction("system.lingxi.launch", "获取灵汐入口", "launch", "lingxi")),
])
def launch_lingxi(db: Session = Depends(get_db)) -> dict:
    origin = features.lingxi_origin(get_settings())
    menu = features.get_feature_flag(db, "menu.lingxi") if origin else None
    if not menu or menu.get("enabled") is not True or menu.get("visible") is not True:
        raise HTTPException(status_code=403, detail="灵汐入口暂不可用")
    return success({"origin": origin})
