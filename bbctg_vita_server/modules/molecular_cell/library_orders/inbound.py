"""文库一键入库、NGS 入库记录和同一批图片。库位置用 mRNA 冰箱的编解码，不插空孔。"""

from __future__ import annotations

import hashlib
import re
import secrets
from collections import defaultdict
from pathlib import Path
from typing import Any

from fastapi import UploadFile
from sqlalchemy import false, select, text
from sqlalchemy.orm import Session

from core.config import get_settings
from core.errors import NotFoundError
from integrations.drm_service import decrypt_upload_file_if_available
from models.molecular_cell import (
    MolecularLibraryInbound,
    MolecularLibraryInboundImage,
    MolecularLibraryOrder,
)
from modules.discovery.ngs import service as ngs_service
from modules.molecular_cell.library_orders import service
from modules.molecular_cell.lnp.location import code_to_index, index_to_code
from utils.clock import now_local, today_local
from utils.uploads import contained_path, read_limited, upload_filename

FLOOR_CODE = "3-4-4-G5"
_WELL = re.compile(r"(?<!\d)([1-4]-[1-5]-(?:20|1\d|[1-9])-[A-I][1-9])(?!\d)")
_BATCH_KEY = re.compile(r"^IB-\d{6}-[A-F0-9]{6}$")
_IMAGE_SUFFIXES = {".png", ".jpg", ".jpeg", ".gif", ".webp", ".bmp"}
MAX_IMAGE_BYTES = 20 * 1024 * 1024
MAX_IMAGES = 30
_LOCK_NAME = "molecular_library_fridge"


def extract_well_codes(value: Any) -> list[str]:
    """从一段文字里取出同样式的冰箱孔位，带样本号的前缀也认。"""
    found: list[str] = []
    for match in _WELL.finditer(str(value or "")):
        code = match.group(1)
        try:
            code_to_index(code)
        except ValueError:
            continue
        if code not in found:
            found.append(code)
    return found


def next_fridge_codes(occupied: set[str], count: int) -> list[str]:
    """3-4-4-G5 视为已占。从已占孔里最靠后的下一个开始，不回填前面的空孔。"""
    if count < 0:
        raise ValueError("入库条数不正确")
    if count == 0:
        return []
    indexes = [code_to_index(FLOOR_CODE)]
    for code in occupied:
        try:
            indexes.append(code_to_index(str(code).strip()))
        except ValueError:
            continue
    start = max(indexes) + 1
    return [index_to_code(index) for index in range(start, start + count)]


def _label(row: MolecularLibraryOrder) -> str:
    return str(row.library_code or "").strip() or row.library_order_id


def _lock_fridge(db: Session) -> bool:
    bind = db.get_bind()
    if bind is None or bind.dialect.name != "mysql":
        return False
    locked = db.execute(text("SELECT GET_LOCK(:name, 10)"), {"name": _LOCK_NAME}).scalar()
    if locked != 1:
        raise ValueError("库位置正在分配，请稍后再试")
    return True


def _unlock_fridge(db: Session, held: bool) -> None:
    if not held:
        return
    db.execute(text("SELECT RELEASE_LOCK(:name)"), {"name": _LOCK_NAME})


def occupied_well_codes(db: Session) -> set[str]:
    codes = {FLOOR_CODE}
    fridge_values = db.scalars(
        select(MolecularLibraryOrder.fridge_location).where(MolecularLibraryOrder.fridge_location.is_not(None))
    ).all()
    for value in fridge_values:
        codes.update(extract_well_codes(value))
    legacy_values = db.scalars(
        select(MolecularLibraryOrder.library_location).where(MolecularLibraryOrder.library_location.is_not(None))
    ).all()
    for value in legacy_values:
        codes.update(extract_well_codes(value))
    return codes


def inbound_checked(db: Session, ids: list[int], scope: service.TypeScope = None) -> dict[str, Any]:
    """勾中的待入库工单各分一个新库位置，状态改为已完成，并写同一批入库记录。"""
    if not ids:
        raise ValueError("先勾选要入库的工单")
    if len(ids) > service.MAX_BATCH_SAVE_ITEMS:
        raise ValueError(f"单次最多入库 {service.MAX_BATCH_SAVE_ITEMS} 条")
    held = False
    try:
        held = _lock_fridge(db)
        unique_ids = list(dict.fromkeys(int(row_id) for row_id in ids))
        query = (
            select(MolecularLibraryOrder)
            .where(MolecularLibraryOrder.id.in_(unique_ids))
            .order_by(MolecularLibraryOrder.id.asc())
        )
        bind = db.get_bind()
        if bind is not None and bind.dialect.name == "mysql":
            query = query.with_for_update()
        rows = db.scalars(query).all()
        by_id = {int(row.id): row for row in rows}
        skipped: list[dict[str, Any]] = []
        accepted: list[MolecularLibraryOrder] = []
        for row_id in unique_ids:
            row = by_id.get(row_id)
            if row is None or not service._in_scope(row.build_type if row else None, scope):
                skipped.append({"id": row_id, "library_code": "", "reason": f"工单 {row_id} 不存在或没有权限"})
                continue
            label = _label(row)
            if service._text_filled(row.fridge_location):
                skipped.append({
                    "id": row.id,
                    "library_code": row.library_code or "",
                    "reason": f"{label} 已有库位置 {row.fridge_location}，这次跳过",
                })
                continue
            if row.status != service.STATUS_WAIT_INBOUND:
                skipped.append({
                    "id": row.id,
                    "library_code": row.library_code or "",
                    "reason": f"{label} 现在是{row.status}，不是待入库，这次跳过",
                })
                continue
            accepted.append(row)
        codes = next_fridge_codes(occupied_well_codes(db), len(accepted))
        today = today_local()
        batch_key = f"IB-{now_local().strftime('%y%m%d')}-{secrets.token_hex(3).upper()}"
        inbound_rows: list[MolecularLibraryInbound] = []
        for row, code in zip(accepted, codes):
            row.fridge_location = code
            row.status = service.STATUS_DONE
            record = MolecularLibraryInbound(
                order_id=row.id,
                library_code=str(row.library_code or "").strip() or None,
                fridge_location=code,
                library_batch_no=str(row.library_batch_no or "").strip() or None,
                inbound_on=today,
                batch_key=batch_key,
            )
            db.add(record)
            inbound_rows.append(record)
        db.commit()
        for row in accepted:
            db.refresh(row)
        for record in inbound_rows:
            db.refresh(record)
        return {
            "batch_key": batch_key if inbound_rows else None,
            "inbound_on": today.isoformat() if inbound_rows else None,
            "inbound": [record.to_dict() for record in inbound_rows],
            "skipped": skipped,
        }
    except Exception:
        db.rollback()
        raise
    finally:
        _unlock_fridge(db, held)


def handoff_checked(
    db: Session,
    ids: list[int],
    created_by: str | None = None,
    scope: service.TypeScope = None,
) -> dict[str, Any]:
    """有库位置的走现有交接。没有库位置、单细胞孔板、已取消的跳过并说明。同一张仍可交多次。"""
    if not ids:
        raise ValueError("先勾选要交到 NGS 的工单")
    if len(ids) > service.MAX_BATCH_SAVE_ITEMS:
        raise ValueError(f"单次最多交接 {service.MAX_BATCH_SAVE_ITEMS} 条")
    handed: list[dict[str, Any]] = []
    skipped: list[dict[str, Any]] = []
    for row_id in dict.fromkeys(int(item) for item in ids):
        row = db.get(MolecularLibraryOrder, row_id)
        if row is None or not service._in_scope(row.build_type, scope):
            skipped.append({"id": row_id, "library_code": "", "reason": f"工单 {row_id} 不存在或没有权限"})
            continue
        label = _label(row)
        if not service._text_filled(row.fridge_location):
            skipped.append({
                "id": row.id,
                "library_code": row.library_code or "",
                "reason": f"{label} 还没有库位置，不能交到 NGS",
            })
            continue
        try:
            created = ngs_service.handoff_from_library(
                db, row.id, created_by=created_by, scope=scope
            )
        except ValueError as exc:
            skipped.append({
                "id": row.id,
                "library_code": row.library_code or "",
                "reason": f"{label} {exc}",
            })
            continue
        handed.append({
            "id": row.id,
            "library_code": row.library_code or "",
            "ngs_run_id": created.get("ngs_run_id"),
        })
    return {"handed": handed, "skipped": skipped}


def _scope_where(scope: service.TypeScope) -> list:
    if scope is None:
        return []
    if not scope:
        return [false()]
    return [MolecularLibraryOrder.build_type.in_(scope)]


def list_records(db: Session, scope: service.TypeScope = None) -> dict[str, Any]:
    """新入库记录按批次列出；旧文库位置里能拆出孔位的按完成日期标成原有位置，不写新记录。"""
    clauses = _scope_where(scope)
    paired = db.execute(
        select(MolecularLibraryInbound, MolecularLibraryOrder)
        .join(MolecularLibraryOrder, MolecularLibraryOrder.id == MolecularLibraryInbound.order_id)
        .where(*clauses)
        .order_by(MolecularLibraryInbound.id.asc())
    ).all()
    batches: dict[str, dict[str, Any]] = {}
    for record, _order in paired:
        group = batches.get(record.batch_key)
        if group is None:
            inbound_on = record.inbound_on.isoformat() if record.inbound_on else ""
            group = {
                "inbound_on": inbound_on,
                "batch_key": record.batch_key,
                "legacy": False,
                "images": [],
                "items": [],
            }
            batches[record.batch_key] = group
        group["items"].append({
            "order_id": record.order_id,
            "library_code": record.library_code or "",
            "fridge_location": record.fridge_location or "",
            "library_batch_no": record.library_batch_no or "",
            "inbound_on": record.inbound_on.isoformat() if record.inbound_on else "",
        })
    if batches:
        images = db.scalars(
            select(MolecularLibraryInboundImage)
            .where(MolecularLibraryInboundImage.batch_key.in_(list(batches)))
            .order_by(MolecularLibraryInboundImage.id.asc())
        ).all()
        for image in images:
            group = batches.get(image.batch_key)
            if group is None:
                continue
            group["images"].append({
                "id": image.id,
                "original_name": image.original_name,
            })
    legacy_by_day: dict[str, list[dict[str, Any]]] = defaultdict(list)
    legacy_orders = db.scalars(
        select(MolecularLibraryOrder).where(
            MolecularLibraryOrder.library_location.is_not(None),
            *_scope_where(scope),
        )
    ).all()
    for order in legacy_orders:
        codes = extract_well_codes(order.library_location)
        if not codes:
            continue
        day = order.finished_at.isoformat() if order.finished_at else ""
        legacy_by_day[day].append({
            "order_id": order.id,
            "library_code": order.library_code or "",
            "fridge_location": "、".join(codes),
            "library_batch_no": order.library_batch_no or "",
            "inbound_on": day,
        })
    today = today_local().isoformat()
    groups = list(batches.values())
    for day, items in legacy_by_day.items():
        items.sort(key=lambda item: (item["library_code"], item["order_id"]))
        groups.append({
            "inbound_on": day,
            "batch_key": None,
            "legacy": True,
            "images": [],
            "items": items,
        })
    for group in groups:
        group["can_upload"] = (not group["legacy"]) and group["inbound_on"] == today
    dated = [group for group in groups if group["inbound_on"]]
    undated = [group for group in groups if not group["inbound_on"]]
    dated.sort(key=lambda group: (1 if group["legacy"] else 0, group["batch_key"] or ""))
    dated.sort(key=lambda group: group["inbound_on"], reverse=True)
    undated.sort(key=lambda group: (1 if group["legacy"] else 0, group["batch_key"] or ""))
    return {"groups": [*dated, *undated]}


def _require_batch(db: Session, batch_key: str, scope: service.TypeScope) -> MolecularLibraryInbound:
    key = str(batch_key or "").strip()
    if not _BATCH_KEY.fullmatch(key):
        raise ValueError("入库批次不正确")
    rows = db.scalars(
        select(MolecularLibraryInbound).where(MolecularLibraryInbound.batch_key == key)
    ).all()
    if not rows:
        raise NotFoundError("这批入库记录不存在")
    visible = False
    for record in rows:
        order = db.get(MolecularLibraryOrder, record.order_id)
        if order is not None and service._in_scope(order.build_type, scope):
            visible = True
            break
    if not visible:
        raise NotFoundError("这批入库记录不存在")
    inbound_on = rows[0].inbound_on.isoformat() if rows[0].inbound_on else ""
    if inbound_on != today_local().isoformat():
        raise ValueError("只能在入库当天补传图片")
    return rows[0]


def _uploads_root() -> Path:
    return Path(get_settings().repository_root) / "uploads"


def upload_images(
    db: Session,
    batch_key: str,
    files: list[UploadFile],
    uploaded_by: str | None = None,
    scope: service.TypeScope = None,
) -> dict[str, Any]:
    record = _require_batch(db, batch_key, scope)
    if not files:
        raise ValueError("请选择图片")
    if len(files) > MAX_IMAGES:
        raise ValueError(f"一次最多上传 {MAX_IMAGES} 张图片")
    current = len(db.scalars(
        select(MolecularLibraryInboundImage.id).where(
            MolecularLibraryInboundImage.batch_key == record.batch_key
        )
    ).all())
    if current + len(files) > MAX_IMAGES:
        raise ValueError(f"一批最多 {MAX_IMAGES} 张图片")
    created_paths: list[Path] = []
    saved: list[MolecularLibraryInboundImage] = []
    try:
        for upload in files:
            filename = upload_filename(upload.filename)
            suffix = Path(filename).suffix.lower()
            if suffix not in _IMAGE_SUFFIXES:
                raise ValueError(f"{filename}：请上传图片（png/jpg/jpeg/webp/gif/bmp）")
            content = read_limited(upload, MAX_IMAGE_BYTES, f"{filename}：图片")
            if not content:
                raise ValueError(f"{filename}：图片是空的")
            stored_name = f"{secrets.token_hex(8)}{suffix}"
            relative = f"library_inbound/{record.batch_key}/{stored_name}"
            target = _uploads_root() / relative
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(content)
            created_paths.append(target)
            decrypt_upload_file_if_available(db, target)
            stored = target.read_bytes()
            if not stored:
                raise ValueError(f"{filename}：图片是空的")
            image = MolecularLibraryInboundImage(
                batch_key=record.batch_key,
                original_name=filename,
                storage_path=f"/{relative}",
                mime_type=(upload.content_type or "")[:128] or None,
                byte_size=len(stored),
                sha256=hashlib.sha256(stored).hexdigest(),
                uploaded_by=(uploaded_by or "").strip() or None,
            )
            db.add(image)
            saved.append(image)
        db.commit()
        for image in saved:
            db.refresh(image)
    except Exception:
        db.rollback()
        for path in created_paths:
            if path.is_file():
                path.unlink()
        raise
    return {
        "batch_key": record.batch_key,
        "images": [{"id": image.id, "original_name": image.original_name} for image in saved],
    }


def image_file(db: Session, image_id: int, scope: service.TypeScope = None) -> tuple[str, Path]:
    image = db.get(MolecularLibraryInboundImage, image_id)
    if image is None:
        raise NotFoundError("图片不存在")
    rows = db.scalars(
        select(MolecularLibraryInbound).where(MolecularLibraryInbound.batch_key == image.batch_key)
    ).all()
    visible = False
    for record in rows:
        order = db.get(MolecularLibraryOrder, record.order_id)
        if order is not None and service._in_scope(order.build_type, scope):
            visible = True
            break
    if not visible:
        raise NotFoundError("图片不存在")
    path = contained_path(_uploads_root(), image.storage_path)
    if not path.is_file():
        raise NotFoundError("图片不存在")
    return image.original_name, path
