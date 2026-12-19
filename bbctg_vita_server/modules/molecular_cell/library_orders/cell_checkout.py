"""冻存细胞出库申请：文库工单按来源发现安排取在库的留存细胞，一次提交为一张申请单，审核通过才写出库。"""

from __future__ import annotations

import re
import secrets
from collections.abc import Sequence
from pathlib import Path
from typing import Any

from fastapi import UploadFile
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from modules.molecular_cell.menu_unread.service import forget_now, remember_new

from core.config import get_settings
from core.errors import NotFoundError
from integrations.drm_service import decrypt_upload_file_if_available
from models.discovery import DiscoveryCellBank, DiscoveryWorkbench
from models.molecular_cell import MolecularCellCheckoutItem, MolecularCellCheckoutRequest, MolecularLibraryOrder
from modules.molecular_cell.library_orders import service
from utils.clock import now_local, today_local
from utils.excel import build_list_workbook, xlsx_response
from utils.normalize import parse_date
from utils.pagination import paginate_select
from utils.uploads import contained_path, read_limited, upload_filename

STATUS_PENDING = "待审核"
STATUS_APPROVED = "已通过"
STATUS_REJECTED = "已驳回"
STATUS_OPTIONS = (STATUS_PENDING, STATUS_APPROVED, STATUS_REJECTED)
QC_RESULT_OPTIONS = ("合格", "不合格")
MAX_QC_IMAGES = 12
_QC_IMAGE_SUFFIXES = {".png", ".jpg", ".jpeg", ".gif", ".webp", ".bmp"}
_QC_STORED_NAME = re.compile(r"^[a-f0-9]{16}\.(?:png|jpg|jpeg|gif|webp|bmp)$")
MAX_ORDERS = 500
MAX_REQUESTS = 200
REQUEST_PREFIX = "CKO"
STALE_SELECTION = "部分冻存细胞已出库或在审核中，请刷新后重试"


def pending_cell_bank_ids(db: Session, cell_bank_ids: list[int] | None = None) -> dict[int, str]:
    """在待审核申请单里的留存细胞 → 申请单号。"""
    stmt = (
        select(MolecularCellCheckoutItem.cell_bank_id, MolecularCellCheckoutRequest.request_no)
        .join(MolecularCellCheckoutRequest, MolecularCellCheckoutRequest.id == MolecularCellCheckoutItem.request_id)
        .where(MolecularCellCheckoutRequest.status == STATUS_PENDING)
    )
    if cell_bank_ids is not None:
        stmt = stmt.where(MolecularCellCheckoutItem.cell_bank_id.in_(cell_bank_ids))
    return {int(bank_id): request_no for bank_id, request_no in db.execute(stmt).all()}


def _selected_orders(db: Session, data: dict[str, Any], scope: service.TypeScope) -> list[MolecularLibraryOrder]:
    order_ids = [int(value) for value in data.get("order_ids") or [] if int(value) > 0]
    if order_ids:
        rows = db.scalars(
            select(MolecularLibraryOrder).where(MolecularLibraryOrder.id.in_(order_ids), *service._scope_clauses(scope))
        ).all()
        position = {order_id: index for index, order_id in enumerate(order_ids)}
        return sorted(rows, key=lambda row: position[row.id])
    filters = dict(data.get("filters") or {})
    if not str(filters.get("library_code") or "").strip():
        raise ValueError("请先按建库编号筛选")
    stmt = service._apply_list_filters(select(MolecularLibraryOrder), filters, db=db, scope=scope)
    rows = db.scalars(stmt.order_by(*service._list_order(filters)).limit(MAX_ORDERS + 1)).all()
    if len(rows) > MAX_ORDERS:
        raise ValueError(f"一次最多出库 {MAX_ORDERS} 条工单，请缩小筛选范围")
    return list(rows)


def _candidate_rows(
    db: Session, data: dict[str, Any], scope: service.TypeScope
) -> tuple[list[MolecularLibraryOrder], list[dict[str, Any]], int]:
    orders = _selected_orders(db, data, scope)
    discovery_ids = {row.source_discovery_id for row in orders if row.source_discovery_id}
    banks: dict[str, list[DiscoveryCellBank]] = {}
    if discovery_ids:
        stmt = (
            select(DiscoveryWorkbench.discovery_id, DiscoveryCellBank)
            .join(DiscoveryWorkbench, DiscoveryWorkbench.id == DiscoveryCellBank.workbench_id)
            .where(DiscoveryWorkbench.discovery_id.in_(discovery_ids), DiscoveryCellBank.checked_out_on.is_(None))
            .order_by(DiscoveryCellBank.id)
        )
        for discovery_id, bank in db.execute(stmt).all():
            banks.setdefault(discovery_id, []).append(bank)
    all_bank_ids = [bank.id for rows in banks.values() for bank in rows]
    pending = pending_cell_bank_ids(db, all_bank_ids) if all_bank_ids else {}
    items: list[dict[str, Any]] = []
    seen: set[int] = set()
    matched_pending: set[int] = set()
    for order in orders:
        for bank in banks.get(order.source_discovery_id or "", []):
            if not _order_accepts_bank(order, bank):
                continue
            if bank.id in pending:
                matched_pending.add(bank.id)
                continue
            if bank.id in seen:
                continue
            seen.add(bank.id)
            items.append({
                "cell_bank_id": bank.id,
                "library_order_id": order.id,
                "library_code": order.library_code,
                "discovery_id": order.source_discovery_id,
                "target_name": order.target_name,
                "instrument_on": order.instrument_on.isoformat() if order.instrument_on else None,
                "mouse_strain": order.mouse_strain,
                "sample_source": service.SAMPLE_SOURCE_LABELS.get(order.sample_source or "", order.sample_source),
                "cell_kind": bank.cell_kind,
                "cell_count": bank.cell_count,
                "tube_count": bank.tube_count,
                "box_location": bank.box_location,
                "remark": bank.remark,
            })
    return orders, items, len(matched_pending)


def _order_accepts_bank(order: MolecularLibraryOrder, bank: DiscoveryCellBank) -> bool:
    """浆细胞库只出浆细胞，噬菌体展示只出全细胞；其余类型仍出全部未出库细胞。"""
    if order.build_type == service.BUILD_PLASMA_NGS:
        return bank.cell_kind == "浆细胞"
    if order.build_type == service.BUILD_PHAGE_DISPLAY:
        return bank.cell_kind == "全细胞"
    return True


@service.using_closed
def candidates(
    db: Session,
    data: dict[str, Any],
    scope: service.TypeScope = None,
    *,
    include_location: bool = True,
) -> dict[str, Any]:
    orders, items, pending_count = _candidate_rows(db, data, scope)
    if not include_location:
        items = [{**item, "box_location": None} for item in items]
    return {
        "order_count": len(orders),
        "linked_count": sum(1 for row in orders if row.source_discovery_id),
        "pending_count": pending_count,
        "items": items,
    }


def _next_request_no(db: Session) -> str:
    stamp = now_local().strftime("%y%m%d")
    for _ in range(20):
        suffix = "".join(secrets.choice(service.LIBRARY_ID_ALPHABET) for _ in range(service.LIBRARY_ID_RANDOM_LEN))
        candidate = f"{REQUEST_PREFIX}-{stamp}-{suffix}"
        exists = db.scalar(
            select(MolecularCellCheckoutRequest.id).where(MolecularCellCheckoutRequest.request_no == candidate)
        )
        if not exists:
            return candidate
    raise ValueError("无法分配出库申请单号")


def _request_payload(
    request: MolecularCellCheckoutRequest,
    items: list[MolecularCellCheckoutItem],
    *,
    include_location: bool = True,
) -> dict[str, Any]:
    rows = []
    for item in items:
        row = item.to_dict()
        if not include_location:
            row["box_location"] = None
        rows.append(row)
    return {**request.to_dict(), "items": rows}


@service.using_closed
def submit(
    db: Session,
    data: dict[str, Any],
    applicant: str | None,
    scope: service.TypeScope = None,
    *,
    include_location: bool = True,
) -> dict[str, Any]:
    wanted = [int(value) for value in data.get("cell_bank_ids") or []]
    if not wanted:
        raise ValueError("请选择要出库的冻存细胞")
    _, items, _ = _candidate_rows(db, data, scope)
    available = {item["cell_bank_id"]: item for item in items}
    if any(bank_id not in available for bank_id in wanted):
        raise ValueError(STALE_SELECTION)
    request = MolecularCellCheckoutRequest(
        request_no=_next_request_no(db),
        status=STATUS_PENDING,
        applicant=(applicant or "").strip() or None,
        applied_on=today_local(),
        item_count=len(set(wanted)),
    )
    db.add(request)
    db.flush()
    rows = []
    for bank_id in dict.fromkeys(wanted):
        item = available[bank_id]
        rows.append(MolecularCellCheckoutItem(
            request_id=request.id,
            cell_bank_id=bank_id,
            library_order_id=item["library_order_id"],
            library_code=item["library_code"],
            discovery_id=item["discovery_id"],
            target_name=item["target_name"],
            instrument_on=parse_date(item["instrument_on"]),
            mouse_strain=item["mouse_strain"],
            sample_source=item["sample_source"],
            cell_kind=item["cell_kind"],
            cell_count=item["cell_count"],
            tube_count=item["tube_count"],
            box_location=item["box_location"],
            remark=item["remark"],
        ))
    db.add_all(rows)
    db.flush()
    remember_new(db, "cell_checkout", request.id, kind="cell")
    db.commit()
    return _request_payload(request, rows, include_location=include_location)


def _scope_filters(scope: service.TypeScope) -> list:
    """含范围外建库类型工单的申请单按不存在处理。空范围是工单一张不给看，审核仍看全部申请。

    混管 H/K/L、混管 Barcode、浆细胞 Nano/Lite 另算：来源工单属于这四类、这个人又不能看的，申请不列出来。
    出库审核页由路由传入 checkout_review_closed_access；申请候选和提交仍按文库工号名单。
    """
    filters = []
    if scope:
        outside = (
            select(MolecularCellCheckoutItem.request_id)
            .join(MolecularLibraryOrder, MolecularLibraryOrder.id == MolecularCellCheckoutItem.library_order_id)
            .where(MolecularLibraryOrder.build_type.not_in(scope))
        )
        filters.append(MolecularCellCheckoutRequest.id.not_in(outside))
    closed = service.closed_checkout_exclusion()
    if closed is not None:
        filters.append(closed)
    return filters


@service.using_closed
def list_requests(
    db: Session,
    data: dict[str, Any],
    scope: service.TypeScope = None,
    *,
    include_location: bool = True,
) -> dict[str, Any]:
    filters = _scope_filters(scope)
    status = str(data.get("status") or "").strip()
    if status:
        filters.append(MolecularCellCheckoutRequest.status == status)
    stmt = select(MolecularCellCheckoutRequest).where(*filters)
    order = MolecularCellCheckoutRequest.id.desc()
    if data.get("page") is None and data.get("limit") is None:
        # 旧调用不传分页参数，仍只返回最近 200 张申请单。
        rows = db.scalars(stmt.order_by(order).limit(MAX_REQUESTS)).all()
        return {"items": _list_payloads(db, rows, include_location)}
    return paginate_select(
        db, stmt, select(func.count()).select_from(MolecularCellCheckoutRequest).where(*filters), data,
        order_by=(order,), clamp_page=True, default_limit=50, max_limit=MAX_REQUESTS,
        serialize_rows=lambda rows: _list_payloads(db, rows, include_location),
    )


def _list_payloads(
    db: Session, requests: Sequence[MolecularCellCheckoutRequest], include_location: bool
) -> list[dict[str, Any]]:
    by_request: dict[int, list[MolecularCellCheckoutItem]] = {}
    if requests:
        items = db.scalars(
            select(MolecularCellCheckoutItem)
            .where(MolecularCellCheckoutItem.request_id.in_([row.id for row in requests]))
            .order_by(MolecularCellCheckoutItem.id)
        ).all()
        for item in items:
            by_request.setdefault(item.request_id, []).append(item)
    return [
        _request_payload(row, by_request.get(row.id, []), include_location=include_location)
        for row in requests
    ]


def _export_ids(raw: Any) -> list[int]:
    if not isinstance(raw, list) or not raw:
        raise ValueError("请先勾选申请单")
    ids: list[int] = []
    seen: set[int] = set()
    for value in raw:
        if isinstance(value, bool):
            raise ValueError("请先勾选申请单")
        try:
            number = int(value)
        except (TypeError, ValueError) as exc:
            raise ValueError("请先勾选申请单") from exc
        if number <= 0:
            raise ValueError("请先勾选申请单")
        if number not in seen:
            seen.add(number)
            ids.append(number)
    if len(ids) > MAX_REQUESTS:
        raise ValueError(f"一次最多导出 {MAX_REQUESTS} 张申请单")
    return ids


_EXPORT_REQUEST_FIELDS = (
    ("request_no", "申请单号"),
    ("status", "状态"),
    ("applicant", "申请人"),
    ("applied_on", "申请日期"),
    ("item_count", "明细条数"),
    ("reviewer", "审核人"),
    ("reviewed_at", "审核时间"),
    ("review_note", "审核备注"),
)
_EXPORT_ITEM_FIELDS = (
    ("library_code", "建库编号"),
    ("target_name", "靶点"),
    ("instrument_on", "上机日期"),
    ("mouse_strain", "鼠型"),
    ("sample_source", "样品来源"),
    ("cell_kind", "细胞类型"),
    ("cell_count", "细胞数"),
    ("tube_count", "管数"),
)
_EXPORT_LOCATION = ("box_location", "冻存位置")
_EXPORT_ITEM_TAIL = (
    ("remark", "备注"),
    ("qc_result", "库管质控"),
    ("qc_note", "质控说明"),
)


@service.using_closed
def export_requests(
    db: Session,
    ids: Any,
    scope: service.TypeScope = None,
    *,
    include_location: bool = False,
) -> Any:
    """只导出勾中的申请单。一张申请单的明细都写出，单和单之间空一行。"""
    wanted = _export_ids(ids)
    rows = db.scalars(
        select(MolecularCellCheckoutRequest).where(
            MolecularCellCheckoutRequest.id.in_(wanted),
            *_scope_filters(scope),
        )
    ).all()
    by_id = {int(row.id): row for row in rows}
    if any(item not in by_id for item in wanted):
        raise ValueError("勾选的出库申请不存在")
    item_fields = list(_EXPORT_ITEM_FIELDS)
    if include_location:
        item_fields.append(_EXPORT_LOCATION)
    item_fields.extend(_EXPORT_ITEM_TAIL)
    headers = [label for _key, label in (*_EXPORT_REQUEST_FIELDS, *item_fields)]
    sheet_rows: list[list[Any]] = []
    for index, request_id in enumerate(wanted):
        if index:
            sheet_rows.append([])
        request = by_id[request_id]
        items = db.scalars(
            select(MolecularCellCheckoutItem)
            .where(MolecularCellCheckoutItem.request_id == request.id)
            .order_by(MolecularCellCheckoutItem.id)
        ).all()
        payload = _request_payload(request, items, include_location=include_location)
        details = payload["items"] or [{}]
        for detail in details:
            sheet_rows.append(
                [payload.get(key) for key, _label in _EXPORT_REQUEST_FIELDS]
                + [detail.get(key) for key, _label in item_fields]
            )
    output, filename = build_list_workbook(
        sheet_title="细胞出库审核",
        filename_prefix="细胞出库审核",
        headers=headers,
        rows=sheet_rows,
    )
    return xlsx_response(db, output, filename)


@service.using_closed
def review(
    db: Session,
    request_id: int,
    approve: bool,
    reviewer: str | None,
    note: Any = None,
    scope: service.TypeScope = None,
) -> dict[str, Any]:
    request = db.scalar(
        select(MolecularCellCheckoutRequest)
        .where(MolecularCellCheckoutRequest.id == request_id, *_scope_filters(scope))
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    if not request:
        raise NotFoundError("出库申请单不存在")
    if request.status != STATUS_PENDING:
        raise ValueError("申请单已审核")
    note_text = str(note or "").strip()
    if len(note_text) > 500:
        raise ValueError("审核意见不能超过 500 个字")
    items = db.scalars(
        select(MolecularCellCheckoutItem)
        .where(MolecularCellCheckoutItem.request_id == request.id)
        .order_by(MolecularCellCheckoutItem.id)
    ).all()
    if approve:
        banks = {
            bank.id: bank
            for bank in db.scalars(
                select(DiscoveryCellBank).where(DiscoveryCellBank.id.in_([item.cell_bank_id for item in items]))
            ).all()
        }
        invalid = [
            str(item.cell_bank_id)
            for item in items
            if (bank := banks.get(item.cell_bank_id)) is None or bank.checked_out_on
        ]
        if invalid:
            raise ValueError(f"出库申请包含已不存在或已出库的冻存记录：{', '.join(invalid)}")
        today = today_local().isoformat()
        for item in items:
            bank = banks[item.cell_bank_id]
            bank.checked_out_by = request.applicant or reviewer
            bank.checked_out_on = today
    request.status = STATUS_APPROVED if approve else STATUS_REJECTED
    request.reviewer = (reviewer or "").strip() or None
    request.reviewed_at = now_local()
    request.review_note = note_text or None
    if approve and _qc_image_items(request.qc_images):
        forget_now(db, "cell_checkout", [request.id], kind="cell", commit=False)
    db.commit()
    return _request_payload(request, list(items))


def _qc_image_items(value: Any) -> list[dict[str, str]]:
    if not isinstance(value, list):
        return []
    items = []
    for item in value:
        if not isinstance(item, dict):
            continue
        stored = str(item.get("file") or "")
        if not _QC_STORED_NAME.fullmatch(stored):
            continue
        name = str(item.get("name") or stored).strip() or stored
        items.append({"file": stored, "name": name[:255]})
    return items


def _qc_folder(item_id: int) -> Path:
    return Path(get_settings().repository_root) / "uploads" / "cell_checkout_qc" / str(item_id)


def _request_qc_folder(request_id: int) -> Path:
    return Path(get_settings().repository_root) / "uploads" / "cell_checkout_qc" / "batch" / str(request_id)


def _get_request(db: Session, request_id: int, scope: service.TypeScope = None) -> MolecularCellCheckoutRequest:
    request = db.scalar(
        select(MolecularCellCheckoutRequest).where(
            MolecularCellCheckoutRequest.id == request_id,
            *_scope_filters(scope),
        )
    )
    if not request:
        raise NotFoundError("出库申请单不存在")
    return request


def _store_qc_image(db: Session, folder: Path, upload: UploadFile) -> tuple[str, str]:
    filename = upload_filename(upload.filename)
    suffix = Path(filename).suffix.lower()
    if suffix not in _QC_IMAGE_SUFFIXES:
        raise ValueError("请上传图片文件（png/jpg/jpeg/webp/gif/bmp）")
    content = read_limited(upload, label="图片")
    if not content:
        raise ValueError("图片是空的")
    stored = f"{secrets.token_hex(8)}{suffix}"
    folder.mkdir(parents=True, exist_ok=True)
    target = folder / stored
    target.write_bytes(content)
    decrypt_upload_file_if_available(db, target)
    return stored, filename


def _unlink_qc_image(folder: Path, stored: str) -> None:
    if not _QC_STORED_NAME.fullmatch(stored):
        return
    path = contained_path(folder, stored)
    if path.is_file():
        path.unlink()


def _get_item(db: Session, item_id: int, scope: service.TypeScope = None) -> MolecularCellCheckoutItem:
    item = db.scalar(
        select(MolecularCellCheckoutItem)
        .join(MolecularCellCheckoutRequest, MolecularCellCheckoutRequest.id == MolecularCellCheckoutItem.request_id)
        .where(MolecularCellCheckoutItem.id == item_id, *_scope_filters(scope))
    )
    if not item:
        raise NotFoundError("出库明细不存在")
    return item


@service.using_closed
def save_item_qc(
    db: Session,
    item_id: int,
    qc_result: Any = None,
    qc_note: Any = None,
    scope: service.TypeScope = None,
) -> dict[str, Any]:
    item = _get_item(db, item_id, scope)
    result = str(qc_result or "").strip() or None
    if result is not None and result not in QC_RESULT_OPTIONS:
        raise ValueError("质控结论只能选「合格」或「不合格」")
    note_text = str(qc_note or "").strip()
    if len(note_text) > 500:
        raise ValueError("质控说明不能超过 500 个字")
    item.qc_result = result
    item.qc_note = note_text or None
    db.commit()
    return item.to_dict()


@service.using_closed
def add_item_qc_image(
    db: Session,
    item_id: int,
    upload: UploadFile,
    scope: service.TypeScope = None,
) -> dict[str, Any]:
    item = _get_item(db, item_id, scope)
    images = _qc_image_items(item.qc_images)
    if len(images) >= MAX_QC_IMAGES:
        raise ValueError(f"每条明细最多上传 {MAX_QC_IMAGES} 张质控图片")
    stored, filename = _store_qc_image(db, _qc_folder(item.id), upload)
    item.qc_images = [*images, {"file": stored, "name": filename}]
    db.commit()
    return {"item_id": item.id, "qc_images": _qc_image_items(item.qc_images)}


@service.using_closed
def remove_item_qc_image(
    db: Session,
    item_id: int,
    stored_name: str,
    scope: service.TypeScope = None,
) -> dict[str, Any]:
    item = _get_item(db, item_id, scope)
    stored = str(stored_name or "")
    images = _qc_image_items(item.qc_images)
    if not _QC_STORED_NAME.fullmatch(stored) or not any(one["file"] == stored for one in images):
        raise NotFoundError("图片不存在")
    _unlink_qc_image(_qc_folder(item.id), stored)
    item.qc_images = [one for one in images if one["file"] != stored]
    db.commit()
    return {"item_id": item.id, "qc_images": _qc_image_items(item.qc_images)}


@service.using_closed
def get_item_qc_image(
    db: Session,
    item_id: int,
    stored_name: str,
    scope: service.TypeScope = None,
) -> tuple[Path, str]:
    item = _get_item(db, item_id, scope)
    stored = str(stored_name or "")
    if not _QC_STORED_NAME.fullmatch(stored):
        raise NotFoundError("图片不存在")
    matched = next((one for one in _qc_image_items(item.qc_images) if one["file"] == stored), None)
    if matched is None:
        raise NotFoundError("图片不存在")
    path = contained_path(_qc_folder(item.id), stored)
    if not path.is_file():
        raise NotFoundError("图片不存在")
    return path, matched["name"]


@service.using_closed
def add_request_qc_image(
    db: Session,
    request_id: int,
    upload: UploadFile,
    scope: service.TypeScope = None,
) -> dict[str, Any]:
    """整批质控图只留 1 张，再上传就换掉原来的。"""
    request = _get_request(db, request_id, scope)
    folder = _request_qc_folder(request.id)
    stored, filename = _store_qc_image(db, folder, upload)
    previous = [one["file"] for one in _qc_image_items(request.qc_images) if one["file"] != stored]
    request.qc_images = [{"file": stored, "name": filename}]
    if request.status == STATUS_APPROVED:
        forget_now(db, "cell_checkout", [request.id], kind="cell", commit=False)
    db.commit()
    for old in previous:
        _unlink_qc_image(folder, old)
    return {"request_id": request.id, "qc_images": _qc_image_items(request.qc_images)}


@service.using_closed
def remove_request_qc_image(
    db: Session,
    request_id: int,
    stored_name: str,
    scope: service.TypeScope = None,
) -> dict[str, Any]:
    request = _get_request(db, request_id, scope)
    stored = str(stored_name or "")
    images = _qc_image_items(request.qc_images)
    if not _QC_STORED_NAME.fullmatch(stored) or not any(one["file"] == stored for one in images):
        raise NotFoundError("图片不存在")
    _unlink_qc_image(_request_qc_folder(request.id), stored)
    request.qc_images = [one for one in images if one["file"] != stored]
    db.commit()
    return {"request_id": request.id, "qc_images": _qc_image_items(request.qc_images)}


@service.using_closed
def get_request_qc_image(
    db: Session,
    request_id: int,
    stored_name: str,
    scope: service.TypeScope = None,
) -> tuple[Path, str]:
    request = _get_request(db, request_id, scope)
    stored = str(stored_name or "")
    if not _QC_STORED_NAME.fullmatch(stored):
        raise NotFoundError("图片不存在")
    matched = next((one for one in _qc_image_items(request.qc_images) if one["file"] == stored), None)
    if matched is None:
        raise NotFoundError("图片不存在")
    path = contained_path(_request_qc_folder(request.id), stored)
    if not path.is_file():
        raise NotFoundError("图片不存在")
    return path, matched["name"]
