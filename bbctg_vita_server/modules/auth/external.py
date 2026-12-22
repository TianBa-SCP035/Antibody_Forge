"""外部系统（设备、第三方平台）调用的来源校验。

令牌和 IP 白名单都在配置里，两项都配了就都要满足。亲和力外部下单必配令牌，其他接口留空不校验该项。
令牌只认请求头：放在 URL 里会进 Nginx 访问日志。
"""

import hmac

from fastapi import HTTPException, Request

from core.config import get_settings

CALLBACK_TOKEN_HEADER = "X-Callback-Token"


def _ip_list(raw: str) -> set[str]:
    return {item.strip() for item in str(raw or "").split(",") if item.strip()}


def check_external_caller(request: Request, token: str, ips: str) -> None:
    # 先查 IP：白名单外的来源无从得知令牌对不对。
    allowed = _ip_list(ips)
    if allowed:
        client_ip = request.client.host if request.client else ""
        if client_ip not in allowed:
            raise HTTPException(status_code=403, detail="调用方不在允许列表")
    expected = str(token or "").strip()
    if expected:
        supplied = request.headers.get(CALLBACK_TOKEN_HEADER) or ""
        if not hmac.compare_digest(supplied.strip().encode("utf-8"), expected.encode("utf-8")):
            raise HTTPException(status_code=401, detail="调用方校验失败")


def require_labillion_caller(request: Request) -> None:
    settings = get_settings()
    check_external_caller(request, settings.labillion_callback_token, settings.labillion_callback_ips)


def require_order_sync_caller(request: Request) -> None:
    settings = get_settings()
    check_external_caller(request, settings.order_sync_token, settings.order_sync_ips)


def require_affinity_caller(request: Request) -> None:
    """外部下单可指定创建人，未配置专用令牌时禁止接收。"""
    settings = get_settings()
    if not settings.affinity_receive_token.strip():
        raise HTTPException(status_code=503, detail="亲和力检测外部接收未启用")
    check_external_caller(request, settings.affinity_receive_token, settings.affinity_receive_ips)


def require_supernatant_caller(request: Request) -> None:
    settings = get_settings()
    check_external_caller(request, settings.supernatant_receive_token, settings.supernatant_receive_ips)
