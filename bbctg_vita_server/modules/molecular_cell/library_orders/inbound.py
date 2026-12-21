"""文库一键入库、NGS 入库记录和同一批图片。库位置用 mRNA 冰箱的编解码，不插空孔。"""

from __future__ import annotations

import hashlib
import re
import secrets
from collections import defaultdict
from pathlib import Path
from typing import Any

from fastapi import UploadFile
from sqlalchemy import func, or_, select, text
from sqlalchemy.orm import Session

from modules.molecular_cell.menu_unread.service import forget_now, remember_new

from core.config import get_settings
from core.errors import NotFoundError
from integrations.drm_service import decrypt_upload_file_if_available
from models.discovery import DiscoveryNgsRun
from models.molecular_cell import (
    MolecularLibraryInbound,
    MolecularLibraryInboundImage,
    MolecularLibraryOrder,
    MolecularTransfectionOrder,
)
from modules.discovery.ngs import service as ngs_service
from modules.molecular_cell.library_orders import service
from modules.molecular_cell.lnp.location import code_to_index, index_to_code
from utils.clock import now_local, today_local
from utils.uploads import contained_path, read_limited, upload_filename

FLOOR_CODE = "3-4-4-G5"
_WELL = re.compile(r"(?<!\d)([1-4]-[1-5]-(?:20|1\d|[1-9])-[A-I][1-9])(?!\d)")
_BATCH_KEY = re.compile(r"^IB-\d{6}-[A-F0-9]{6}$")
_SAFE_DIR = re.compile(r"^[A-Za-z0-9_-]+$")
_LIBRARY_BATCH_HASH = re.compile(r"^LB#[A-F0-9]{40}$")
_IMAGE_SUFFIXES = {".png", ".jpg", ".jpeg", ".gif", ".webp", ".bmp"}
MAX_IMAGE_BYTES = 20 * 1024 * 1024
MAX_IMAGES = 30
_LOCK_NAME = "molecular_library_fridge"
_CHAIN_PRIMER_FIELDS = (
    ("H", ("h_forward_primer_id", "h_forward_primer_name", "h_reverse_primer_id", "h_reverse_primer_name")),
    ("K", ("k_forward_primer_id", "k_forward_primer_name", "k_reverse_primer_id", "k_reverse_primer_name")),
    ("L", ("l_forward_primer_id", "l_forward_primer_name", "l_reverse_primer_id", "l_reverse_primer_name")),
)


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


def filled_primer_chains(row: MolecularLibraryOrder) -> list[str]:
    """混管 H/K/L 里，这条链的正向或反向引物填了才算。浓度单独填不算。顺序固定 H、K、L。"""
    if row.build_type != service.BUILD_POOLED_BCR:
        return []
    chains: list[str] = []
    for chain, fields in _CHAIN_PRIMER_FIELDS:
        if any(service._text_filled(getattr(row, name, None)) for name in fields):
            chains.append(chain)
    return chains


def format_chain_locations(library_code: Any, chains: list[str], wells: list[str]) -> str:
    """链别加大写建库编号，冒号后面是这一链的孔。一行一条，没有引物的链不写。"""
    code = str(library_code or "").strip().upper()
    return "\n".join(f"{chain}{code}:{well}" for chain, well in zip(chains, wells))


_CHAIN_LINE = re.compile(r"^[HKL][^:\n]*:.+")


def shown_inbound_location(library_location: Any, fridge_location: Any) -> str:
    """入库记录的库位置。每一行都是 H/K/L 链孔（只有 H 的一行也算）时用文库位置，保留换行。

    否则用库位置。没有这种分行时不编出 K、L。原有位置不要拿来套这个规则。
    """
    raw = str(library_location or "").replace("\r\n", "\n").replace("\r", "\n").strip()
    lines = [line.strip() for line in raw.split("\n") if line.strip()]
    if lines and all(_CHAIN_LINE.fullmatch(line) for line in lines):
        return "\n".join(lines)
    return str(fridge_location or "")


def legacy_location_text(library_location: Any) -> str:
    """原有位置按文库位置原文显示，一行一条，HC/KC 这类前缀留着。

    不抽出孔位，也不用顿号或逗号拼。只给列表用，不写进库位置。
    """
    raw = str(library_location or "").replace("\r\n", "\n").replace("\r", "\n").strip()
    return "\n".join(line.strip() for line in raw.split("\n") if line.strip())


def library_batch_image_key(inbound_batch_key: Any, library_batch_no: Any) -> str:
    """同一次入库里的同一个库批次号共用一个键。不跟别的日期、别的点击混在一起。"""
    click = str(inbound_batch_key or "").strip()
    text = str(library_batch_no or "").strip()
    raw = f"{click}\n{text}".encode()
    return "LB#" + hashlib.sha256(raw).hexdigest()[:40].upper()


def _image_storage_dir(batch_key: str) -> str:
    if _SAFE_DIR.fullmatch(batch_key):
        return batch_key
    return hashlib.sha256(batch_key.encode()).hexdigest()[:32]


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


@service.using_closed
def inbound_checked(db: Session, ids: list[int], scope: service.TypeScope = None) -> dict[str, Any]:
    """勾中的待入库工单分配库位置，状态保持待入库，并写同一批入库记录。

    别的建库类型仍是一个孔。混管 H/K/L 按已填引物的链连续分孔，顺序 H、K、L，
    写成「链别+大写建库编号:孔位」换行放进文库位置；64 字以内同样写入库位置。
    待交接要等这一次入库里对应库批次号上传图片成功后再写。没传图就一直待入库。
    """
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
            if not service.order_matches_scope(row, scope, write=True):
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
        plans: list[tuple[MolecularLibraryOrder, list[str], int]] = []
        total = 0
        for row in accepted:
            chains = filled_primer_chains(row)
            count = len(chains) if chains else 1
            plans.append((row, chains, count))
            total += count
        codes = next_fridge_codes(occupied_well_codes(db), total)
        today = today_local()
        batch_key = f"IB-{now_local().strftime('%y%m%d')}-{secrets.token_hex(3).upper()}"
        inbound_rows: list[MolecularLibraryInbound] = []
        cursor = 0
        for row, chains, count in plans:
            assigned = codes[cursor:cursor + count]
            cursor += count
            if chains:
                text_location = format_chain_locations(row.library_code, chains, assigned)
                if len(text_location) > 255:
                    raise ValueError(f"{_label(row)} 的库位置超过 255 字，这次没有入库")
                row.library_location = text_location
                joined_wells = "\n".join(assigned)
                if len(text_location) <= 64:
                    row.fridge_location = text_location
                elif len(joined_wells) <= 64:
                    row.fridge_location = joined_wells
                else:
                    row.fridge_location = assigned[0]
            else:
                row.fridge_location = assigned[0]
            record = MolecularLibraryInbound(
                order_id=row.id,
                library_code=str(row.library_code or "").strip() or None,
                fridge_location=row.fridge_location,
                library_batch_no=str(row.library_batch_no or "").strip() or None,
                inbound_on=today,
                batch_key=batch_key,
            )
            db.add(record)
            db.flush()
            remember_new(db, "library_inbound", record.id, scope_key=row.build_type)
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


@service.using_closed
def handoff_checked(
    db: Session,
    ids: list[int],
    created_by: str | None = None,
    scope: service.TypeScope = None,
) -> dict[str, Any]:
    """有库位置的走现有交接。噬菌体展示、没有库位置、单细胞孔板、已取消的跳过并说明。同一张仍可交多次。"""
    if not ids:
        raise ValueError("先勾选要交到 NGS 的工单")
    if len(ids) > service.MAX_BATCH_SAVE_ITEMS:
        raise ValueError(f"单次最多交接 {service.MAX_BATCH_SAVE_ITEMS} 条")
    handed: list[dict[str, Any]] = []
    skipped: list[dict[str, Any]] = []
    for row_id in dict.fromkeys(int(item) for item in ids):
        row = db.get(MolecularLibraryOrder, row_id)
        if not service.order_matches_scope(row, scope, write=True):
            skipped.append({"id": row_id, "library_code": "", "reason": f"工单 {row_id} 不存在或没有权限"})
            continue
        label = _label(row)
        if row.build_type == service.BUILD_PHAGE_DISPLAY:
            skipped.append({
                "id": row.id,
                "library_code": row.library_code or "",
                "reason": f"{label} 下游还没开通",
            })
            continue
        if not service._text_filled(row.fridge_location):
            skipped.append({
                "id": row.id,
                "library_code": row.library_code or "",
                "reason": f"{label} 还没有库位置，不能交到 NGS",
            })
            continue
        try:
            created = ngs_service.handoff_from_library(
                db, row.id, created_by=created_by, scope=scope, batch=True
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


def _batch_upload_rows(inbound_batch_key: str, items: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """这一次入库里，每个库批次号一行。图片只挂在这一次的这一行。"""
    rows: list[dict[str, Any]] = []
    seen: set[str] = set()
    for item in items:
        key = library_batch_image_key(inbound_batch_key, item.get("library_batch_no"))
        if key in seen:
            continue
        seen.add(key)
        rows.append({
            "library_batch_no": str(item.get("library_batch_no") or "").strip(),
            "batch_key": key,
            "images": [],
        })
    return rows


def _batch_no_clause(batch_no: str):
    if batch_no:
        return MolecularLibraryInbound.library_batch_no == batch_no
    return or_(
        MolecularLibraryInbound.library_batch_no.is_(None),
        MolecularLibraryInbound.library_batch_no == "",
    )


def _matching_library_batch(db: Session, image_key: str) -> list[tuple[MolecularLibraryInbound, MolecularLibraryOrder]]:
    rows = db.execute(
        select(MolecularLibraryInbound, MolecularLibraryOrder).join(
            MolecularLibraryOrder, MolecularLibraryOrder.id == MolecularLibraryInbound.order_id
        )
    ).all()
    return [
        (record, order)
        for record, order in rows
        if library_batch_image_key(record.batch_key, record.library_batch_no) == image_key
    ]


def discard_unused_library_batch_images(db: Session, pairs: set[tuple[str, str]]) -> list[str]:
    """同一次入库里的这个库批次号已经没有记录时，删掉挂在这一行上的图片。"""
    paths: list[str] = []
    for inbound_key, batch_no in pairs:
        remaining = db.scalar(
            select(func.count())
            .select_from(MolecularLibraryInbound)
            .where(
                MolecularLibraryInbound.batch_key == inbound_key,
                _batch_no_clause(batch_no),
            )
        )
        if remaining:
            continue
        images = db.scalars(
            select(MolecularLibraryInboundImage).where(
                MolecularLibraryInboundImage.batch_key == library_batch_image_key(inbound_key, batch_no)
            )
        ).all()
        for image in images:
            paths.append(image.storage_path)
            db.delete(image)
    return paths


def _scope_where(scope: service.TypeScope) -> list:
    return service._scope_clauses(scope)


@service.using_closed
def list_records(db: Session, scope: service.TypeScope = None) -> dict[str, Any]:
    """新入库记录按批次列出；旧文库位置里能拆出孔位的按完成日期标成原有位置，不写新记录。

    原有位置的库位置按文库位置原文换行显示。不改这些旧行的库位置、文库位置和库批次号。
    """
    clauses = _scope_where(scope)
    paired = db.execute(
        select(MolecularLibraryInbound, MolecularLibraryOrder)
        .join(MolecularLibraryOrder, MolecularLibraryOrder.id == MolecularLibraryInbound.order_id)
        .where(*clauses)
        .order_by(MolecularLibraryInbound.id.asc())
    ).all()
    inbound_order_ids = {int(record.order_id) for record, _order in paired}
    batches: dict[str, dict[str, Any]] = {}
    for record, order in paired:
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
        library_location = order.library_location or ""
        fridge_location = record.fridge_location or ""
        group["items"].append({
            "inbound_id": record.id,
            "order_id": record.order_id,
            "library_code": record.library_code or "",
            "fridge_location": fridge_location,
            "library_location": library_location,
            "location_text": shown_inbound_location(library_location, fridge_location),
            "library_batch_no": record.library_batch_no or "",
            "inbound_on": record.inbound_on.isoformat() if record.inbound_on else "",
        })
    for group in batches.values():
        group["batch_uploads"] = _batch_upload_rows(group["batch_key"], group["items"])
    if batches:
        images = db.scalars(
            select(MolecularLibraryInboundImage)
            .where(MolecularLibraryInboundImage.batch_key.in_(list(batches)))
            .order_by(MolecularLibraryInboundImage.id.asc())
        ).all()
        upload_keys = {
            row["batch_key"]
            for group in batches.values()
            for row in group["batch_uploads"]
        }
        keyed_images: dict[str, list[dict[str, Any]]] = defaultdict(list)
        if upload_keys:
            batch_images = db.scalars(
                select(MolecularLibraryInboundImage)
                .where(MolecularLibraryInboundImage.batch_key.in_(list(upload_keys)))
                .order_by(MolecularLibraryInboundImage.id.asc())
            ).all()
            for image in batch_images:
                keyed_images[image.batch_key].append({
                    "id": image.id,
                    "original_name": image.original_name,
                })
        for group in batches.values():
            for row in group["batch_uploads"]:
                row["images"] = keyed_images.get(row["batch_key"], [])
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
        if int(order.id) in inbound_order_ids:
            continue
        codes = extract_well_codes(order.library_location)
        if not codes:
            continue
        day = order.finished_at.isoformat() if order.finished_at else ""
        location_text = legacy_location_text(order.library_location)
        legacy_by_day[day].append({
            "order_id": order.id,
            "library_code": order.library_code or "",
            "fridge_location": location_text,
            "library_location": "",
            "location_text": location_text,
            "library_batch_no": order.library_batch_no or "",
            "inbound_on": day,
        })
    groups = list(batches.values())
    for day, items in legacy_by_day.items():
        items.sort(key=lambda item: (item["library_code"], item["order_id"]))
        groups.append({
            "inbound_on": day,
            "batch_key": None,
            "legacy": True,
            "images": [],
            "batch_uploads": [],
            "items": items,
        })
    for group in groups:
        group["can_upload"] = not group["legacy"]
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
        if service.order_matches_scope(order, scope, write=True):
            visible = True
            break
    if not visible:
        raise NotFoundError("这批入库记录不存在")
    return rows[0]


def _uploads_root() -> Path:
    return Path(get_settings().repository_root) / "uploads"


def _require_image_key(db: Session, batch_key: str, scope: service.TypeScope) -> str:
    """按天的入库批次，或库批次号那一行。不限入库日期。"""
    key = str(batch_key or "").strip()
    if _BATCH_KEY.fullmatch(key):
        return _require_batch(db, key, scope).batch_key
    if not _LIBRARY_BATCH_HASH.fullmatch(key):
        raise ValueError("入库批次不正确")
    visible = [
        (record, order)
        for record, order in _matching_library_batch(db, key)
        if service.order_matches_scope(order, scope, write=True)
    ]
    if not visible:
        raise NotFoundError("这批入库记录不存在")
    return key


def _complete_inbound_on_library_batch_image(
    db: Session,
    image_key: str,
    scope: service.TypeScope = None,
) -> None:
    """库批次号那一行（LB#）上传成功后，同一次点击、同一个库批次号里仍是待入库的工单改为待交接。

    表头 IB- 补传不进这里。已取消、已完成以及其它状态不动。已经交到转染或 NGS 的不改。
    删图片不调用这里，待交接不退回。不写成已完成。
    """
    key = str(image_key or "").strip()
    if not _LIBRARY_BATCH_HASH.fullmatch(key):
        return
    seen: set[int] = set()
    for _record, order in _matching_library_batch(db, key):
        if not service.order_matches_scope(order, scope, write=True):
            continue
        order_id = int(order.id)
        if order_id in seen or order.status != service.STATUS_WAIT_INBOUND:
            continue
        if _handoff_reason(db, order):
            continue
        seen.add(order_id)
        order.status = service.STATUS_AWAIT_HANDOFF


@service.using_closed
def upload_images(
    db: Session,
    batch_key: str,
    files: list[UploadFile],
    uploaded_by: str | None = None,
    scope: service.TypeScope = None,
) -> dict[str, Any]:
    storage_key = _require_image_key(db, batch_key, scope)
    if not files:
        raise ValueError("请选择图片")
    if len(files) > MAX_IMAGES:
        raise ValueError(f"一次最多上传 {MAX_IMAGES} 张图片")
    current = len(db.scalars(
        select(MolecularLibraryInboundImage.id).where(
            MolecularLibraryInboundImage.batch_key == storage_key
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
            relative = f"library_inbound/{_image_storage_dir(storage_key)}/{stored_name}"
            target = _uploads_root() / relative
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(content)
            created_paths.append(target)
            decrypt_upload_file_if_available(db, target)
            stored = target.read_bytes()
            if not stored:
                raise ValueError(f"{filename}：图片是空的")
            image = MolecularLibraryInboundImage(
                batch_key=storage_key,
                original_name=filename,
                storage_path=f"/{relative}",
                mime_type=(upload.content_type or "")[:128] or None,
                byte_size=len(stored),
                sha256=hashlib.sha256(stored).hexdigest(),
                uploaded_by=(uploaded_by or "").strip() or None,
            )
            db.add(image)
            saved.append(image)
        _complete_inbound_on_library_batch_image(db, storage_key, scope=scope)
        if _LIBRARY_BATCH_HASH.fullmatch(storage_key):
            forget_now(
                db,
                "library_inbound",
                [record.id for record, _order in _matching_library_batch(db, storage_key)],
                commit=False,
            )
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
        "batch_key": storage_key,
        "images": [{"id": image.id, "original_name": image.original_name} for image in saved],
    }


def _image_visible(
    db: Session,
    image: MolecularLibraryInboundImage,
    scope: service.TypeScope,
    *,
    write: bool = False,
) -> bool:
    if _BATCH_KEY.fullmatch(image.batch_key):
        rows = db.scalars(
            select(MolecularLibraryInbound).where(MolecularLibraryInbound.batch_key == image.batch_key)
        ).all()
        for record in rows:
            order = db.get(MolecularLibraryOrder, record.order_id)
            if service.order_matches_scope(order, scope, write=write):
                return True
        return False
    if _LIBRARY_BATCH_HASH.fullmatch(image.batch_key):
        return any(
            service.order_matches_scope(order, scope, write=write)
            for _record, order in _matching_library_batch(db, image.batch_key)
        )
    return False


@service.using_closed
def image_file(db: Session, image_id: int, scope: service.TypeScope = None) -> tuple[str, Path]:
    image = db.get(MolecularLibraryInboundImage, image_id)
    if image is None or not _image_visible(db, image, scope):
        raise NotFoundError("图片不存在")
    path = contained_path(_uploads_root(), image.storage_path)
    if not path.is_file():
        raise NotFoundError("图片不存在")
    return image.original_name, path


@service.using_closed
def delete_image(db: Session, image_id: int, scope: service.TypeScope = None) -> dict[str, Any]:
    """只删这一张入库图片和它自己的文件。

    不删入库批次、不删入库行，不清库位置，不改工单状态。
    删掉某库批次最后一张图也不把待交接退回待入库。
    """
    image = db.get(MolecularLibraryInboundImage, int(image_id))
    if image is None or not _image_visible(db, image, scope, write=True):
        raise NotFoundError("图片不存在")
    storage_path = image.storage_path
    original_name = image.original_name
    deleted_id = int(image.id)
    db.delete(image)
    try:
        db.commit()
    except Exception:
        db.rollback()
        raise
    _unlink_stored([storage_path])
    return {"id": deleted_id, "original_name": original_name}


_RESETTABLE = {service.STATUS_WAIT_INBOUND, service.STATUS_DONE, service.STATUS_AWAIT_HANDOFF}


def _unlink_stored(paths: list[str]) -> None:
    root = _uploads_root()
    for storage_path in paths:
        try:
            path = contained_path(root, storage_path)
        except ValueError:
            continue
        try:
            if path.is_file():
                path.unlink(missing_ok=True)
        except OSError:
            continue


def _drop_image_rows(db: Session, batch_keys: set[str]) -> list[str]:
    if not batch_keys:
        return []
    images = db.scalars(
        select(MolecularLibraryInboundImage).where(
            MolecularLibraryInboundImage.batch_key.in_(list(batch_keys))
        )
    ).all()
    paths: list[str] = []
    for image in images:
        paths.append(image.storage_path)
        db.delete(image)
    return paths


def _handoff_reason(db: Session, order: MolecularLibraryOrder) -> str | None:
    label = _label(order)
    transfection_id = db.scalar(
        select(MolecularTransfectionOrder.transfection_order_id).where(
            MolecularTransfectionOrder.source_library_order_id == order.library_order_id
        )
    )
    if transfection_id:
        return f"{label} 已交接为转染工单 {transfection_id}，这次不删"
    ngs_run_id = db.scalar(
        select(DiscoveryNgsRun.ngs_run_id).where(
            DiscoveryNgsRun.source_library_order_id == order.library_order_id
        )
    )
    if ngs_run_id:
        return f"{label} 已交接为 NGS 测序单 {ngs_run_id}，这次不删"
    return None


def _skip_reason(db: Session, order: MolecularLibraryOrder) -> str | None:
    if order.status not in _RESETTABLE:
        return f"{_label(order)} 现在是{order.status}，不是待入库、已完成或待交接，这次不删"
    return _handoff_reason(db, order)


def _records_to_delete(
    db: Session,
    *,
    batch_key: str | None,
    inbound_id: int | None,
    scope: service.TypeScope,
) -> list[MolecularLibraryInbound]:
    chosen_id = int(inbound_id) if inbound_id else None
    chosen_key = str(batch_key or "").strip()
    if bool(chosen_id) == bool(chosen_key):
        raise ValueError("请选择要删除的一批或一行")
    if chosen_id:
        record = db.get(MolecularLibraryInbound, chosen_id)
        if record is None:
            raise NotFoundError("这条入库记录不存在")
        order = db.get(MolecularLibraryOrder, record.order_id)
        if not service.order_matches_scope(order, scope, write=True):
            raise NotFoundError("这条入库记录不存在")
        return [record]
    if not _BATCH_KEY.fullmatch(chosen_key):
        raise ValueError("入库批次不正确")
    rows = db.scalars(
        select(MolecularLibraryInbound)
        .where(MolecularLibraryInbound.batch_key == chosen_key)
        .order_by(MolecularLibraryInbound.id.asc())
    ).all()
    if not rows:
        raise NotFoundError("这批入库记录不存在")
    visible: list[MolecularLibraryInbound] = []
    for record in rows:
        order = db.get(MolecularLibraryOrder, record.order_id)
        if service.order_matches_scope(order, scope, write=True):
            visible.append(record)
    if not visible:
        raise NotFoundError("这批入库记录不存在")
    return visible


@service.using_closed
def delete_records(
    db: Session,
    *,
    batch_key: str | None = None,
    inbound_id: int | None = None,
    scope: service.TypeScope = None,
) -> dict[str, Any]:
    """删一整批（同一个 IB- batch_key）或其中一行入库记录。

    待入库、已完成、待交接且还没交接的工单回到待入库，并清空库位置。库批次号和文库位置不动。
    其它状态，或已经交到转染 / NGS 的，这一行留下并说明原因。
    这一行是该库批次号在这次入库里的最后一行时收掉库批次图片；整批都没了再收补传图。
    """
    candidates = _records_to_delete(db, batch_key=batch_key, inbound_id=inbound_id, scope=scope)
    deleting: list[tuple[MolecularLibraryInbound, MolecularLibraryOrder]] = []
    skipped: list[dict[str, Any]] = []
    for record in candidates:
        order = db.get(MolecularLibraryOrder, record.order_id)
        if order is None:
            skipped.append({
                "id": record.id,
                "order_id": record.order_id,
                "library_code": record.library_code or "",
                "reason": f"入库记录 {record.id} 对应的工单不存在，这次不删",
            })
            continue
        reason = _skip_reason(db, order)
        if reason:
            skipped.append({
                "id": record.id,
                "order_id": order.id,
                "library_code": order.library_code or "",
                "reason": reason,
            })
            continue
        deleting.append((record, order))
    if not deleting:
        return {"deleted": [], "skipped": skipped}
    pairs: set[tuple[str, str]] = set()
    touched_batches: set[str] = set()
    deleted_ids: list[int] = []
    deleted: list[dict[str, Any]] = []
    reset_orders: dict[int, MolecularLibraryOrder] = {}
    clear_auto_library_loc_ids: set[int] = set()
    for record, order in deleting:
        pairs.add((record.batch_key, str(record.library_batch_no or "").strip()))
        touched_batches.add(record.batch_key)
        deleted_ids.append(int(record.id))
        deleted.append({
            "id": record.id,
            "order_id": order.id,
            "library_code": order.library_code or "",
        })
        rec_wells = set(extract_well_codes(record.fridge_location))
        ord_wells = set(extract_well_codes(order.library_location))
        if (
            order.build_type == service.BUILD_POOLED_BCR
            and rec_wells
            and shown_inbound_location(order.library_location, "") != ""
            and rec_wells.issubset(ord_wells)
        ):
            clear_auto_library_loc_ids.add(int(order.id))
        reset_orders[int(order.id)] = order
        db.delete(record)
    for order in reset_orders.values():
        order.status = service.STATUS_WAIT_INBOUND
        order.fridge_location = None
        if int(order.id) in clear_auto_library_loc_ids:
            order.library_location = None
    try:
        db.flush()
        paths = discard_unused_library_batch_images(db, pairs)
        empty_batches = {
            key
            for key in touched_batches
            if not db.scalar(
                select(func.count())
                .select_from(MolecularLibraryInbound)
                .where(MolecularLibraryInbound.batch_key == key)
            )
        }
        paths.extend(_drop_image_rows(db, empty_batches))
        db.commit()
    except Exception:
        db.rollback()
        raise
    _unlink_stored(paths)
    forget_now(db, "library_inbound", deleted_ids)
    return {"deleted": deleted, "skipped": skipped}
