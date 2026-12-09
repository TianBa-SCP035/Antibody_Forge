"""mRNA 库：入库位置、库存预警、出库审核、流式图挂接。"""

from __future__ import annotations

import secrets
import string
from pathlib import Path
from typing import Any

from fastapi import UploadFile
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from core.config import get_settings
from core.errors import NotFoundError
from models.molecular_cell import MolecularMrnaCheckout, MolecularMrnaQcImage, MolecularMrnaStock
from modules.molecular_cell.lnp.amount import (
    format_quantity,
    inbound_from_parts,
    parse_quantity,
    stock_alert,
    stock_remaining,
    whole_tube_count,
)
from modules.molecular_cell.lnp.caption import match_stock, parse_caption_lines
from modules.molecular_cell.lnp.location import extend_locations, parse_location_text, require_consecutive
from utils.clock import now_local
from utils.excel import build_list_workbook, xlsx_response
from utils.filter_values import like_contains
from utils.model_fields import clean_field, model_fields
from utils.normalize import parse_row_id
from utils.pagination import paginate_select
from utils.uploads import contained_path, read_limited, upload_filename
from utils.workbench_queue import lock_queue

_S = MolecularMrnaStock
_C = MolecularMrnaCheckout
_Q = MolecularMrnaQcImage
MISSING_STOCK = "mRNA 库存不存在"
MISSING_CHECKOUT = "出库申请不存在"
MISSING_IMAGE = "流式图不存在"
CHECKOUT_PREFIX = "MCK-"
ALPHABET = string.ascii_uppercase + string.digits
CHECKOUT_PENDING = "待审核"
CHECKOUT_APPROVED = "已通过"
CHECKOUT_REJECTED = "已驳回"
CHECKOUT_OPTIONS = (CHECKOUT_PENDING, CHECKOUT_APPROVED, CHECKOUT_REJECTED)
MATCH_PENDING = "待选择"
MATCH_DONE = "已匹配"
IMAGE_SUFFIXES = {".png", ".jpg", ".jpeg", ".gif", ".webp", ".bmp", ".tif", ".tiff"}
EDITABLE = ("target_name", "species", "batch_no", "order_qty", "conc", "tube_volume", "tube_count")
FIELDS = model_fields(_S, readonly=tuple(
    column.name for column in _S.__table__.columns if column.name not in (*EDITABLE, "locations", "inbound_total", "outbound_total")
))


def _next_request_no(db: Session) -> str:
    for _ in range(20):
        suffix = "".join(secrets.choice(ALPHABET) for _ in range(6))
        candidate = f"{CHECKOUT_PREFIX}{now_local().strftime('%y%m%d')}-{suffix}"
        if not db.scalar(select(_C.id).where(_C.request_no == candidate)):
            return candidate
    raise ValueError("无法分配出库单号")


def _uploads_root() -> Path:
    return Path(get_settings().repository_root) / "uploads"


def _full_path(storage_path: str) -> Path:
    return contained_path(_uploads_root(), storage_path)


def load_stock(db: Session, row_id: int, *, lock: bool = False) -> _S:
    stmt = select(_S).where(_S.id == row_id)
    row = db.scalar(stmt.with_for_update() if lock else stmt)
    if row is None:
        raise NotFoundError(MISSING_STOCK)
    return row


def serialize_stock(row: _S) -> dict[str, Any]:
    data = row.to_dict()
    locations = list(row.locations or [])
    data["locations"] = locations
    data["location_text"] = "、".join(locations)
    remaining = stock_remaining(row.inbound_total, row.outbound_total)
    data["stock_total"] = format_quantity(remaining) if remaining is not None else None
    data["stock_alert"] = stock_alert(row.inbound_total, row.outbound_total)
    return data


def _occupied(db: Session, except_id: int | None = None) -> set[str]:
    rows = db.scalars(select(_S)).all()
    taken: set[str] = set()
    for row in rows:
        if except_id is not None and row.id == except_id:
            continue
        taken.update(row.locations or [])
    return taken


def _same_batch_exists(db: Session, target: str | None, batch: str | None, except_id: int | None) -> bool:
    target_text = str(target or "").strip()
    batch_text = str(batch or "").strip()
    if not target_text or not batch_text:
        return False
    stmt = select(_S.id).where(_S.target_name == target_text, _S.batch_no == batch_text)
    if except_id is not None:
        stmt = stmt.where(_S.id != except_id)
    return db.scalar(stmt.limit(1)) is not None


def _place(row: _S, payload: dict[str, Any], occupied: set[str]) -> None:
    if "locations" in payload and payload.get("locations") not in (None, "", []):
        codes = require_consecutive(parse_location_text(payload.get("locations")))
        clash = [code for code in codes if code in occupied]
        if clash:
            raise ValueError(f"这些位置已经有库存：{'、'.join(clash[:5])}")
        row.locations = codes
        return
    count = whole_tube_count(row.tube_count)
    if count is None:
        if row.locations is None:
            row.locations = []
        return
    row.locations = extend_locations(occupied | set(row.locations or []), list(row.locations or []), count)


def _apply_parts(row: _S, payload: dict[str, Any]) -> None:
    for key in EDITABLE:
        if key not in payload:
            continue
        if key in {"order_qty", "conc", "tube_volume", "tube_count"}:
            text = payload.get(key)
            if text is None or str(text).strip() == "":
                setattr(row, key, None)
            else:
                number = parse_quantity(text)
                if number is None or number < 0:
                    label = FIELDS[key].label
                    raise ValueError(f"{label}要写成不小于 0 的数字")
                setattr(row, key, format_quantity(number))
        else:
            setattr(row, key, clean_field(FIELDS[key], payload.get(key)))
    computed = inbound_from_parts(row.conc, row.tube_volume, row.tube_count)
    if computed is not None:
        row.inbound_total = computed
    elif any(key in payload for key in ("conc", "tube_volume", "tube_count")):
        row.inbound_total = None
    elif "inbound_total" in payload:
        text = payload.get("inbound_total")
        if text is None or str(text).strip() == "":
            row.inbound_total = None
        else:
            number = parse_quantity(text)
            if number is None or number < 0:
                raise ValueError("入库总量要写成不小于 0 的数字")
            row.inbound_total = format_quantity(number)


def _alert_ids(db: Session) -> list[int]:
    return [row.id for row in db.scalars(select(_S)).all() if stock_alert(row.inbound_total, row.outbound_total)]


def get_list(db: Session, data: dict[str, Any]) -> dict[str, Any]:
    payload = data or {}
    filters = []
    keyword = str(payload.get("keyword") or "").strip()
    if keyword:
        filters.append(or_(
            like_contains(_S.target_name, keyword),
            like_contains(_S.species, keyword),
            like_contains(_S.batch_no, keyword),
        ))
    alert_only = str(payload.get("alert") or "").strip() in {"1", "true", "预警"}
    if alert_only:
        ids = _alert_ids(db)
        filters.append(_S.id.in_(ids or [-1]))
    total_alert = len(_alert_ids(db))
    result = paginate_select(
        db,
        select(_S).where(*filters),
        select(func.count()).select_from(_S).where(*filters),
        payload,
        order_by=(_S.id.desc(),),
        serialize_rows=lambda rows: [serialize_stock(row) for row in rows],
        clamp_page=True,
        stats={"alert": total_alert},
    )
    return result


def save(db: Session, data: dict[str, Any], created_by: str | None = None) -> dict[str, Any]:
    payload = dict(data or {})
    row_id = parse_row_id(payload.get("id"))
    if payload.get("id") not in (None, "") and row_id is None:
        raise ValueError("库存 ID 不正确")
    lock_queue(db, _S)
    if row_id is None:
        target = clean_field(FIELDS["target_name"], payload.get("target_name")) if "target_name" in payload else None
        batch = clean_field(FIELDS["batch_no"], payload.get("batch_no")) if "batch_no" in payload else None
        if _same_batch_exists(db, target, batch, None):
            raise ValueError("同一批同一靶点要放在同一条库存上")
        row = _S(created_by=(created_by or "").strip() or None, locations=[])
        db.add(row)
    else:
        row = load_stock(db, row_id, lock=True)
        target = clean_field(FIELDS["target_name"], payload.get("target_name")) if "target_name" in payload else row.target_name
        batch = clean_field(FIELDS["batch_no"], payload.get("batch_no")) if "batch_no" in payload else row.batch_no
        if _same_batch_exists(db, target, batch, row.id):
            raise ValueError("同一批同一靶点要放在同一条库存上")
    _apply_parts(row, payload)
    if "locations" in payload or "tube_count" in payload:
        _place(row, payload, _occupied(db, row.id))
    db.commit()
    db.refresh(row)
    return serialize_stock(row)


def submit_checkout(db: Session, data: dict[str, Any], applicant: str | None = None) -> dict[str, Any]:
    stock_id = parse_row_id(data.get("stock_id"))
    if stock_id is None:
        raise ValueError("请选择要出库的库存")
    stock = load_stock(db, stock_id, lock=True)
    quantity = format_quantity_required(data.get("quantity"), "出库量")
    row = _C(
        request_no=_next_request_no(db),
        stock_id=stock.id,
        quantity=quantity,
        status=CHECKOUT_PENDING,
        applicant=(applicant or "").strip() or None,
    )
    db.add(row)
    db.commit()
    db.refresh(row)
    return _checkout_dict(db, row)


def format_quantity_required(value: Any, label: str) -> str:
    number = parse_quantity(value)
    if number is None or number <= 0:
        raise ValueError(f"{label}要写成大于 0 的数字")
    return format_quantity(number)


def _checkout_dict(db: Session, row: _C, stocks: dict[int, _S] | None = None) -> dict[str, Any]:
    data = row.to_dict()
    stock = stocks.get(row.stock_id) if stocks is not None else db.get(_S, row.stock_id)
    if stock is not None:
        data["target_name"] = stock.target_name
        data["batch_no"] = stock.batch_no
        data["species"] = stock.species
        data["location_text"] = "、".join(stock.locations or [])
    return data


def _serialize_checkouts(db: Session, rows: list[_C]) -> list[dict[str, Any]]:
    if not rows:
        return []
    stock_ids = {row.stock_id for row in rows if row.stock_id is not None}
    stocks = (
        {stock.id: stock for stock in db.scalars(select(_S).where(_S.id.in_(stock_ids))).all()}
        if stock_ids
        else {}
    )
    return [_checkout_dict(db, row, stocks) for row in rows]


def list_checkouts(db: Session, data: dict[str, Any]) -> dict[str, Any]:
    payload = data or {}
    filters = []
    status = str(payload.get("status") or "").strip()
    if status:
        if status not in CHECKOUT_OPTIONS:
            raise ValueError("审核状态不正确")
        filters.append(_C.status == status)
    return paginate_select(
        db,
        select(_C).where(*filters),
        select(func.count()).select_from(_C).where(*filters),
        payload,
        order_by=(_C.id.desc(),),
        serialize_rows=lambda rows: _serialize_checkouts(db, rows),
        clamp_page=True,
    )


def review_checkout(db: Session, data: dict[str, Any], reviewer: str | None = None) -> dict[str, Any]:
    row_id = parse_row_id(data.get("id"))
    if row_id is None:
        raise ValueError("出库申请 ID 不正确")
    row = db.scalar(select(_C).where(_C.id == row_id).with_for_update())
    if row is None:
        raise NotFoundError(MISSING_CHECKOUT)
    if row.status != CHECKOUT_PENDING:
        raise ValueError("这张出库申请已经审过")
    decision = str(data.get("decision") or "").strip()
    if decision not in {CHECKOUT_APPROVED, CHECKOUT_REJECTED}:
        raise ValueError("审核结果只能是已通过或已驳回")
    if decision == CHECKOUT_APPROVED:
        stock = load_stock(db, row.stock_id, lock=True)
        current = parse_quantity(stock.outbound_total) or 0
        added = parse_quantity(row.quantity) or 0
        stock.outbound_total = format_quantity(current + added)
    row.status = decision
    row.reviewer = (reviewer or "").strip()[:64] or None
    row.reviewed_at = now_local()
    note = str(data.get("review_note") or "").strip()[:255]
    row.review_note = note or None
    db.commit()
    db.refresh(row)
    return _checkout_dict(db, row)


def export_checkouts(db: Session, data: dict[str, Any]):
    items = []
    page = 1
    while page <= 40:
        payload = dict(data or {})
        payload["page"] = page
        payload["limit"] = 500
        listed = list_checkouts(db, payload)
        batch = listed["items"]
        items.extend(batch)
        if len(items) >= int(listed.get("total") or 0) or not batch:
            break
        page += 1
    headers = ["出库单号", "靶点名称", "批号", "出库量", "状态", "申请人", "审核人", "审核意见"]
    rows = [
        [
            item.get("request_no"),
            item.get("target_name"),
            item.get("batch_no"),
            item.get("quantity"),
            item.get("status"),
            item.get("applicant"),
            item.get("reviewer"),
            item.get("review_note"),
        ]
        for item in items
    ]
    output, filename = build_list_workbook(sheet_title="mRNA出库审核", filename_prefix="mRNA出库审核", headers=headers, rows=rows)
    return xlsx_response(output, filename)


def list_qc(db: Session, data: dict[str, Any]) -> dict[str, Any]:
    payload = data or {}
    filters = []
    status = str(payload.get("match_status") or "").strip()
    if status:
        if status not in {MATCH_PENDING, MATCH_DONE}:
            raise ValueError("匹配状态不正确")
        filters.append(_Q.match_status == status)
    return paginate_select(
        db,
        select(_Q).where(*filters),
        select(func.count()).select_from(_Q).where(*filters),
        payload,
        order_by=(_Q.id.desc(),),
        serialize_rows=lambda rows: [row.to_dict() for row in rows],
        clamp_page=True,
    )


def upload_qc(db: Session, upload: UploadFile, row_text: str | None, uploaded_by: str | None = None) -> dict[str, Any]:
    name = upload_filename(upload.filename)
    suffix = Path(name).suffix.lower()
    if suffix not in IMAGE_SUFFIXES:
        raise ValueError("流式图只接受 png、jpg、gif、webp、bmp、tif")
    content = read_limited(upload, label=name)
    if not content:
        raise ValueError(f"{name}：文件内容为空")
    relative = f"mrna_qc/{secrets.token_hex(8)}{suffix}"
    storage_path = f"/{relative}"
    path = _full_path(storage_path)
    lines = parse_caption_lines(row_text)
    if not lines:
        lines = [{"target_name": None, "batch_no": None}]
    stocks = list(db.scalars(select(_S)).all())
    records = []
    for line in lines:
        stock = match_stock(stocks, line.get("target_name"), line.get("batch_no"))
        record = _Q(
            stock_id=stock.id if stock is not None else None,
            original_name=name,
            storage_path=storage_path,
            mime_type=(upload.content_type or "").strip() or None,
            byte_size=len(content),
            row_text=(str(row_text or "").strip()[:1000] or None),
            parsed_target=(str(line.get("target_name") or "").strip()[:128] or None),
            parsed_batch=(str(line.get("batch_no") or "").strip()[:64] or None),
            match_status=MATCH_DONE if stock is not None else MATCH_PENDING,
            uploaded_by=(uploaded_by or "").strip()[:64] or None,
        )
        db.add(record)
        records.append(record)
    db.flush()
    path.parent.mkdir(parents=True, exist_ok=True)
    try:
        path.write_bytes(content)
        db.commit()
    except Exception:
        path.unlink(missing_ok=True)
        raise
    return {"items": [record.to_dict() for record in records]}


def assign_qc(db: Session, data: dict[str, Any]) -> dict[str, Any]:
    image_id = parse_row_id(data.get("id"))
    stock_id = parse_row_id(data.get("stock_id"))
    if image_id is None or stock_id is None:
        raise ValueError("请选择流式图和对应的 mRNA")
    image = db.get(_Q, image_id)
    if image is None:
        raise NotFoundError(MISSING_IMAGE)
    stock = load_stock(db, stock_id)
    image.stock_id = stock.id
    image.match_status = MATCH_DONE
    db.commit()
    db.refresh(image)
    return image.to_dict()


def qc_download(db: Session, file_id: int) -> tuple[Path, str]:
    record = db.get(_Q, file_id)
    if record is None:
        raise NotFoundError(MISSING_IMAGE)
    path = _full_path(record.storage_path)
    if not path.is_file():
        raise NotFoundError(MISSING_IMAGE)
    return path, record.original_name


def locations_for_target(db: Session, target: str | None) -> str | None:
    text = str(target or "").strip()
    if not text:
        return None
    codes: list[str] = []
    for row in db.scalars(select(_S).where(_S.target_name == text).order_by(_S.id)).all():
        for code in row.locations or []:
            if code not in codes:
                codes.append(code)
    return "、".join(codes) or None
