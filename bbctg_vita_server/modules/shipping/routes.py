import logging

from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy.orm import Session

from core.config import get_settings
from db.session import get_db
from modules.auth.external import check_external_caller
from modules.shipping.service import InvalidShipment, receive
from modules.supernatant_receive.routes import partner_reply
from modules.system.audit_context import AuditAction
from modules.system.audit_routes import audit

router = APIRouter()
logger = logging.getLogger(__name__)


async def payload(request: Request):
    settings = get_settings()
    token, ips = settings.shipping_receive_token, settings.shipping_receive_ips
    if not token.strip() and not ips.strip(" ,"):
        return 503, "发货接口未配置调用方", None
    try:
        check_external_caller(request, token, ips)
        return 200, "", await request.json()
    except HTTPException as exc:
        return exc.status_code, str(exc.detail), None
    except ValueError:
        return 400, "JSON 格式不正确", None


@router.post("/receive", dependencies=[
    audit(AuditAction("shipping.receive", "接收合成发货信息", "update", "synthesis_progress"))
])
def receive_shipping(parsed=Depends(payload), db: Session = Depends(get_db)):
    status, message, body = parsed
    if status != 200:
        return partner_reply(status, 0, message)
    try:
        receive(db, body)
    except InvalidShipment as exc:
        db.rollback()
        return partner_reply(400, 0, str(exc))
    except Exception:
        db.rollback()
        logger.exception("合成发货信息写入失败")
        return partner_reply(500, 0, "保存失败，请重试")
    return partner_reply(200, 1, "success")
