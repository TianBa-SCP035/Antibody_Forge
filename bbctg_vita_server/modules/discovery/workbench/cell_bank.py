"""抗体发现留存细胞冻存：挂在发现安排上，记录入库管数和位置。"""

from __future__ import annotations

from datetime import date, datetime
from io import BytesIO
import re
from typing import Any

from openpyxl import load_workbook
from sqlalchemy import select
from sqlalchemy.orm import Session

from core.errors import NotFoundError
from models.discovery import DiscoveryCellBank, DiscoveryWorkbench
from models.molecular_cell import MolecularCellCheckoutItem, MolecularCellCheckoutRequest
from utils.clock import today_local
from utils.normalize import normalize_date

_TEXT_LIMITS = {
    "cell_kind": 32,
    "mouse_nos": 1000,
    "cell_count": 64,
    "volume": 64,
    "box_location": 128,
    "operator": 64,
    "checked_out_by": 64,
    "remark": 500,
}


def _text(value: Any, key: str, *, required: bool = False) -> str | None:
    text = "" if value is None else str(value).strip()
    if required and not text:
        raise ValueError("请填写细胞类型")
    limit = _TEXT_LIMITS[key]
    if len(text) > limit:
        raise ValueError(f"内容超过 {limit} 个字符")
    return text or None


def _tube_count(value: Any) -> int | None:
    if value in (None, ""):
        return None
    try:
        number = int(value)
    except (TypeError, ValueError):
        raise ValueError("管数必须是整数") from None
    if number < 0 or number > 9999:
        raise ValueError("管数需在 0 到 9999 之间")
    return number


def _workbench(db: Session, workbench_id: int) -> DiscoveryWorkbench:
    row = db.get(DiscoveryWorkbench, workbench_id)
    if not row:
        raise NotFoundError("发现安排不存在")
    return row


def _pending_requests(db: Session, record_ids: list[int]) -> dict[int, str]:
    """文库构建提交、还在待审核的出库申请：冻存记录 ID → 申请单号。"""
    if not record_ids:
        return {}
    rows = db.execute(
        select(MolecularCellCheckoutItem.cell_bank_id, MolecularCellCheckoutRequest.request_no)
        .join(MolecularCellCheckoutRequest, MolecularCellCheckoutRequest.id == MolecularCellCheckoutItem.request_id)
        .where(MolecularCellCheckoutRequest.status == "待审核", MolecularCellCheckoutItem.cell_bank_id.in_(record_ids))
    ).all()
    return {int(record_id): request_no for record_id, request_no in rows}


def _ensure_not_pending(db: Session, record_id: int) -> None:
    if _pending_requests(db, [record_id]):
        raise ValueError("这条冻存细胞在出库审核中，审核后再操作")


def list_records(db: Session, workbench_id: int) -> dict[str, Any]:
    _workbench(db, workbench_id)
    rows = db.scalars(
        select(DiscoveryCellBank)
        .where(DiscoveryCellBank.workbench_id == workbench_id)
        .order_by(DiscoveryCellBank.id.desc())
    ).all()
    pending = _pending_requests(db, [row.id for row in rows])
    return {"items": [{**row.to_dict(), "checkout_request_no": pending.get(row.id)} for row in rows]}


def save_record(db: Session, data: dict[str, Any], created_by: str | None = None) -> dict[str, Any]:
    workbench_id = int(data.get("workbench_id") or 0)
    workbench = _workbench(db, workbench_id)
    record_id = data.get("id")
    if record_id:
        row = db.get(DiscoveryCellBank, int(record_id))
        if not row or row.workbench_id != workbench.id:
            raise NotFoundError("冻存记录不存在")
        _ensure_not_pending(db, row.id)
    else:
        row = DiscoveryCellBank(workbench_id=workbench.id, cell_kind="脾细胞")
        row.created_by = (created_by or "").strip() or None
        db.add(row)
    row.discovery_id = workbench.discovery_id
    row.cell_kind = _text(data.get("cell_kind"), "cell_kind", required=True) or "脾细胞"
    row.mouse_nos = _text(data.get("mouse_nos"), "mouse_nos")
    row.tube_count = _tube_count(data.get("tube_count"))
    row.cell_count = _text(data.get("cell_count"), "cell_count")
    row.volume = _text(data.get("volume"), "volume")
    row.box_location = _text(data.get("box_location"), "box_location")
    row.frozen_on = normalize_date(data.get("frozen_on"))
    row.operator = _text(data.get("operator"), "operator")
    row.remark = _text(data.get("remark"), "remark")
    db.commit()
    db.refresh(row)
    return row.to_dict()


def checkout_record(db: Session, record_id: int, checked_out_by: Any) -> dict[str, Any]:
    row = db.get(DiscoveryCellBank, record_id)
    if not row:
        raise NotFoundError("冻存记录不存在")
    name = _text(checked_out_by, "checked_out_by")
    if not name:
        raise ValueError("请填写出库人")
    _ensure_not_pending(db, row.id)
    row.checked_out_by = name
    row.checked_out_on = today_local().isoformat()
    db.commit()
    db.refresh(row)
    return row.to_dict()


def delete_record(db: Session, record_id: int) -> None:
    row = db.get(DiscoveryCellBank, record_id)
    if not row:
        raise NotFoundError("冻存记录不存在")
    _ensure_not_pending(db, row.id)
    db.delete(row)
    db.commit()


_HEADER_ALIASES = {
    "细胞类型": "cell_kind",
    "类型": "cell_kind",
    "冻存日期": "frozen_on",
    "日期": "frozen_on",
    "管数": "tube_count",
    "细胞量": "cell_count",
    "体积": "volume",
    "冻存位置": "box_location",
    "位置": "box_location",
    "盒位": "box_location",
    "鼠号": "mouse_nos",
    "操作人": "operator",
    "备注": "remark",
}
_CELL_KIND_COUNT_RE = re.compile(r"^([^\d]+?)\s*([0-9]+(?:\.[0-9]+)?\s*[eE][+-]?\d+.*|[0-9]+.*)$")


def _cell_date(value: Any) -> str | None:
    if isinstance(value, datetime):
        return value.date().isoformat()
    if isinstance(value, date):
        return value.isoformat()
    return normalize_date(value)


def _split_kind_and_count(raw: Any) -> tuple[str, str | None]:
    text = "" if raw is None else str(raw).strip()
    if not text:
        return "脾细胞", None
    match = _CELL_KIND_COUNT_RE.match(text)
    if match:
        kind = match.group(1).strip() or "脾细胞"
        count = match.group(2).strip() or None
        return kind[: _TEXT_LIMITS["cell_kind"]], (count[: _TEXT_LIMITS["cell_count"]] if count else None)
    return text[: _TEXT_LIMITS["cell_kind"]], None


def import_excel(
    db: Session,
    workbench_id: int,
    content: bytes,
    filename: str = "",
    created_by: str | None = None,
) -> dict[str, Any]:
    workbench = _workbench(db, workbench_id)
    if not content:
        raise ValueError("请上传非空的 Excel 文件")
    if filename and not filename.lower().endswith(".xlsx"):
        raise ValueError("仅支持 .xlsx 格式的 Excel 文件")
    try:
        wb = load_workbook(BytesIO(content), data_only=True, read_only=True)
    except Exception as exc:
        raise ValueError(f"Excel 读取失败：{exc}") from None

    try:
        ws = wb.active
        raw_rows = [list(row) for row in ws.iter_rows(values_only=True)]
    finally:
        wb.close()

    non_empty = [r for r in raw_rows if any(v is not None and str(v).strip() != "" for v in r)]
    if not non_empty:
        raise ValueError("Excel 中没有可导入的数据行")

    first = [str(v).strip() if v is not None else "" for v in non_empty[0]]
    header_map = {idx: _HEADER_ALIASES[col] for idx, col in enumerate(first) if col in _HEADER_ALIASES}
    actor = (created_by or "").strip() or None
    created: list[DiscoveryCellBank] = []

    if header_map:
        for values in non_empty[1:]:
            record: dict[str, Any] = {}
            for idx, field in header_map.items():
                if idx < len(values):
                    record[field] = values[idx]
            kind = _text(record.get("cell_kind"), "cell_kind") or "脾细胞"
            row = DiscoveryCellBank(
                workbench_id=workbench.id,
                discovery_id=workbench.discovery_id,
                cell_kind=kind,
                mouse_nos=_text(record.get("mouse_nos"), "mouse_nos") or workbench.mouse_nos,
                tube_count=_tube_count(record.get("tube_count")),
                cell_count=_text(record.get("cell_count"), "cell_count"),
                volume=_text(record.get("volume"), "volume"),
                box_location=_text(record.get("box_location"), "box_location"),
                frozen_on=_cell_date(record.get("frozen_on")),
                operator=_text(record.get("operator"), "operator") or actor,
                remark=_text(record.get("remark"), "remark"),
                created_by=actor,
            )
            db.add(row)
            created.append(row)
    else:
        for values in non_empty:
            col0 = str(values[0]).strip() if len(values) > 0 and values[0] is not None else ""
            col1 = str(values[1]).strip() if len(values) > 1 and values[1] is not None else ""
            col2 = values[2] if len(values) > 2 else None
            col3 = values[3] if len(values) > 3 else None
            kind, count = _split_kind_and_count(col3)
            remark_parts = [p for p in (col0, col1) if p]
            remark = " / ".join(remark_parts) if remark_parts else None
            row = DiscoveryCellBank(
                workbench_id=workbench.id,
                discovery_id=workbench.discovery_id,
                cell_kind=kind,
                mouse_nos=workbench.mouse_nos,
                tube_count=1,
                cell_count=count,
                frozen_on=_cell_date(col2),
                operator=actor,
                remark=_text(remark, "remark"),
                created_by=actor,
            )
            db.add(row)
            created.append(row)

    if not created:
        raise ValueError("Excel 中没有可导入的数据行")
    db.commit()
    for row in created:
        db.refresh(row)
    return {"imported": len(created), "items": [row.to_dict() for row in created]}
