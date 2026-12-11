"""生产启动时把指定合成单改成已完成。只改这一行，不重编别的单。"""

from sqlalchemy import text
from sqlalchemy.orm import Session

from models.system import SysOperationLog
from modules.discovery.synthesis_progress.constants import (
    FLOW_STATUS_COMPLETED,
    STATUS_COMPLETED,
    STATUS_WAIT_ASSAY,
)

_OPERATOR = "九头虫（机器人）"
_ORDER_ID = 3518
_SYNTHESIS_ORDER_ID = "SYN-261105-9YJJ1S"
_ORDER_NO = "CN2611050004579"
# 库里的非法流式值，正式是「流式已完成」。不是流式页五态。
_FROM_FLOW = "已完成"

_UPDATE = text(
    """
    UPDATE discovery_synthesis_order
    SET flow_status = :flow_status,
        status = :status,
        sort_order = NULL,
        updated_at = updated_at
    WHERE id = :id
      AND synthesis_order_id = :synthesis_order_id
      AND order_no = :order_no
      AND status = :from_status
      AND flow_status = :from_flow
    """
)


def apply_synthesis_order_complete(db: Session) -> int:
    """对上才改 status、flow_status、sort_order。已经改过或对不上就不动，也不写审计。"""
    result = db.execute(
        _UPDATE,
        {
            "flow_status": FLOW_STATUS_COMPLETED,
            "status": STATUS_COMPLETED,
            "id": _ORDER_ID,
            "synthesis_order_id": _SYNTHESIS_ORDER_ID,
            "order_no": _ORDER_NO,
            "from_status": STATUS_WAIT_ASSAY,
            "from_flow": _FROM_FLOW,
        },
    )
    changed = int(result.rowcount or 0)
    if changed == 0:
        return 0
    if changed != 1:
        raise RuntimeError(f"合成单改已完成影响了 {changed} 行")
    db.add(
        SysOperationLog(
            source="system",
            operator_name=_OPERATOR,
            action="update",
            operation_name="合成单改已完成",
            operation_type="update",
            target_type="discovery_synthesis_order",
            target_id=str(_ORDER_ID),
            target_label=_ORDER_NO,
            result="success",
            affected_count=1,
            detail={
                "synthesis_order_id": _SYNTHESIS_ORDER_ID,
                "order_no": _ORDER_NO,
                "status": STATUS_COMPLETED,
                "flow_status": FLOW_STATUS_COMPLETED,
                "sort_order": None,
            },
        )
    )
    return changed
