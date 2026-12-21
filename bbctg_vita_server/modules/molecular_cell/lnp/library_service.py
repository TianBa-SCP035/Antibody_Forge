"""mRNA 库：入库位置、库存预警、出库审核、流式图挂接。"""

from __future__ import annotations

import secrets
import shutil
import string
import tempfile
from datetime import datetime
from decimal import Decimal
from io import BytesIO
from pathlib import Path
from typing import Any

from fastapi import UploadFile
from openpyxl import load_workbook
from PIL import Image
from sqlalchemy import func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from core.config import get_settings
from modules.molecular_cell.menu_unread.service import forget_now, remember_new
from modules.molecular_cell.module_manage import reject_remark_change
from core.errors import ConflictError, NotFoundError
from integrations.drm_service import decrypt_upload_file_if_available
from models.molecular_cell import (
    MolecularLnpOrder,
    MolecularMrnaCheckout,
    MolecularMrnaQcImage,
    MolecularMrnaStock,
)
from modules.molecular_cell.lnp.amount import (
    display_one_decimal,
    display_outbound,
    format_quantity,
    inbound_total_from_conc_volume,
    parse_quantity,
    stock_alert,
    stock_remaining,
    tube_count_from_mrna,
    tube_count_from_total,
    tube_volume_from_mrna,
    whole_tube_count,
)
from modules.molecular_cell.lnp.caption import match_stock, parse_caption_lines
from modules.molecular_cell.lnp.location import extend_locations, parse_location_text, require_consecutive
from modules.molecular_cell.order_list_headers import list_order
from utils.batch_save import check_expected, lock_rows_by_id, parse_batch_items
from utils.clock import now_local
from utils.excel import build_list_workbook, xlsx_response
from utils.filter_values import like_contains
from utils.header_filters import HeaderColumn, header_column_values, header_filter_clauses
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
IMAGE_KINDS = ("mRNA胶图", "线性胶图", "mRNA转染流式结果")
GEL_IMAGE_KINDS = frozenset({"mRNA胶图", "线性胶图"})
DEFAULT_IMAGE_KIND = "mRNA转染流式结果"
IMAGE_SUFFIXES = {".png", ".jpg", ".jpeg", ".gif", ".webp", ".bmp", ".tif", ".tiff"}
STOCK_HEADERS = (
    "项目编号", "靶点名称", "种属", "mRNA分类", "区段", "批号",
    "入库浓度", "单管质量", "入库总量", "总体积", "下单量",
)
_STOCK_OPTIONAL = frozenset({"总体积", "mRNA分类", "单管质量"})
_STOCK_REQUIRED = tuple(name for name in STOCK_HEADERS if name not in _STOCK_OPTIONAL)
CHECKOUT_HEADERS = ("靶点名称", "批号", "出库量")
_IMPORT_LIMIT = 2000
EDITABLE = (
    "project_code", "library_no", "target_name", "species", "segment", "batch_no",
    "mrna_category", "order_qty", "conc", "tube_mass", "inbound_total", "total_volume",
)
MRNA_CATEGORIES = ("mRNA", "mRNA加尾", "mRNA-3340", "mRNA加尾-3340", "CircRNA", "saRNA")
MRNA_CATEGORY_ERROR = "mRNA分类只能是 mRNA、mRNA加尾、mRNA-3340、mRNA加尾-3340、CircRNA、saRNA"
FIELDS = model_fields(_S, readonly=tuple(
    column.name for column in _S.__table__.columns if column.name not in (*EDITABLE, "locations", "inbound_total", "outbound_total")
))
_REMARK = model_fields(
    _S,
    readonly=tuple(column.name for column in _S.__table__.columns if column.name != "remark"),
)["remark"]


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
    for key in ("conc", "tube_mass", "tube_volume", "inbound_total", "total_volume"):
        data[key] = display_one_decimal(data.get(key))
    data["outbound_total"] = display_outbound(data.get("outbound_total"))
    remaining = stock_remaining(row.inbound_total, row.outbound_total)
    data["stock_total"] = display_one_decimal(remaining) if remaining is not None else None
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


def clean_library_no(value: Any) -> str | None:
    """去掉首尾空格。空着存 NULL。有字时必须以大写 M 开头，中间不能有空格。"""
    if value is None:
        return None
    text = str(value).strip()
    if not text:
        return None
    if any(char.isspace() for char in text):
        raise ValueError("库编号中间不能有空格")
    if not text.startswith("M"):
        raise ValueError("库编号要以大写 M 开头")
    if len(text) > 64:
        raise ValueError("库编号不能超过 64 个字符")
    return text


def clean_mrna_category(value: Any) -> str | None:
    text = _text(value)
    if text is None:
        return None
    if text not in MRNA_CATEGORIES:
        raise ValueError(MRNA_CATEGORY_ERROR)
    return text


_LIBRARY_GROUP = ("project_code", "target_name", "species", "segment")


def _library_group(row: _S) -> tuple[str, str, str, str]:
    """四项去首尾空格。空和 NULL 都记成空字符串，空对空算相等。"""
    return tuple(_text(getattr(row, key)) or "" for key in _LIBRARY_GROUP)


def _reject_split_library_nos(db: Session, written: list[tuple[_S, dict[str, Any]]]) -> None:
    """同一库编号只允许四项整段相等。这次没改库编号或这四项时不查。冲突则回滚。"""
    numbers: set[str] = set()
    for row, payload in written:
        if not any(key in payload for key in ("library_no", *_LIBRARY_GROUP)):
            continue
        number = _text(row.library_no)
        if number:
            numbers.add(number)
    if not numbers:
        return
    seen: dict[str, tuple[str, str, str, str]] = {}
    rows = db.scalars(select(_S).where(_S.library_no.in_(numbers))).all()
    conflict = False
    for row in rows:
        number = _text(row.library_no)
        if number not in numbers:
            continue
        group = _library_group(row)
        previous = seen.get(number)
        if previous is None:
            seen[number] = group
        elif previous != group:
            conflict = True
            break
    if conflict:
        db.rollback()
        raise ValueError("库编号不能重复")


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
        if key == "library_no":
            row.library_no = clean_library_no(payload.get(key))
            continue
        if key == "mrna_category":
            row.mrna_category = clean_mrna_category(payload.get(key))
            continue
        if key in {"order_qty", "conc", "tube_mass", "inbound_total", "total_volume"}:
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


def _alert_ids(db: Session) -> list[int]:
    return [row.id for row in db.scalars(select(_S)).all() if stock_alert(row.inbound_total, row.outbound_total)]


HEADER_COLUMNS = {
    "project_code": HeaderColumn(_S.project_code),
    "library_no": HeaderColumn(_S.library_no),
    "mrna_category": HeaderColumn(_S.mrna_category),
    "target_name": HeaderColumn(_S.target_name),
    "batch_no": HeaderColumn(_S.batch_no),
}


def _stock_filters(db: Session, payload: dict[str, Any], *, header_except: str | None = None) -> list[Any]:
    filters = []
    keyword = str(payload.get("keyword") or "").strip()
    if keyword:
        filters.append(or_(
            like_contains(_S.project_code, keyword),
            like_contains(_S.library_no, keyword),
            like_contains(_S.mrna_category, keyword),
            like_contains(_S.target_name, keyword),
            like_contains(_S.species, keyword),
            like_contains(_S.segment, keyword),
            like_contains(_S.batch_no, keyword),
        ))
    alert_only = str(payload.get("alert") or "").strip() in {"1", "true", "预警"}
    if alert_only:
        ids = _alert_ids(db)
        filters.append(_S.id.in_(ids or [-1]))
    filters.extend(header_filter_clauses(db, HEADER_COLUMNS, payload.get("field_filters"), except_field=header_except))
    return filters


def get_column_values(db: Session, data: dict[str, Any]) -> dict[str, Any]:
    return header_column_values(
        db, HEADER_COLUMNS, data,
        lambda stmt, payload, field: stmt.where(*_stock_filters(db, payload, header_except=field)),
        id_column=_S.id,
    )


def get_list(db: Session, data: dict[str, Any]) -> dict[str, Any]:
    payload = data or {}
    filters = _stock_filters(db, payload)
    total_alert = len(_alert_ids(db))
    result = paginate_select(
        db,
        select(_S).where(*filters),
        select(func.count()).select_from(_S).where(*filters),
        payload,
        order_by=list_order(_S, HEADER_COLUMNS, payload),
        serialize_rows=lambda rows: [serialize_stock(row) for row in rows],
        clamp_page=True,
        stats={"alert": total_alert},
    )
    return result


def _expected_remark(expected: Any) -> Any:
    if not isinstance(expected, dict) or not isinstance(expected.get("remark"), str):
        return expected
    normalized = dict(expected)
    normalized["remark"] = normalized["remark"].replace("\r\n", "\n").replace("\r", "\n")
    return normalized


def _cleaned_remark(row: _S | None, payload: dict[str, Any], *, can_manage_remark: bool) -> str | None:
    """没带备注就不碰。带了才按换行清洗，没权且内容和库里不一样就整次拒绝。"""
    if "remark" not in payload:
        return None
    current = None if row is None else row.remark
    cleaned = clean_field(_REMARK, payload.get("remark"), keep_breaks=True)
    reject_remark_change(can_manage_remark, current, cleaned)
    return cleaned


def _write_stocks(
    db: Session,
    items: list[dict[str, Any]],
    created_by: str | None,
    *,
    can_manage_remark: bool = True,
) -> list[_S]:
    payloads, row_ids = parse_batch_items(
        items,
        invalid_id_message="库存 ID 不正确",
        duplicate_message="同一条库存不能重复提交",
        allow_empty=False,
        empty_message="没有要保存的库存",
    )
    # 位置分配仍先锁住整库。整批旧值核对完毕后才逐条写入，保留原有的位置占用检查。
    lock_queue(db, _S)
    locked = lock_rows_by_id(db, _S, row_ids, missing_message=MISSING_STOCK)
    prepared = []
    for payload in payloads:
        row_id = parse_row_id(payload.get("id"))
        row = locked[row_id] if row_id is not None else None
        expected = _expected_remark(payload.pop("_expected", None))
        if row is not None and expected:
            check_expected(
                serialize_stock(row), expected,
                fields=(*EDITABLE, "locations", "inbound_total", "remark"),
            )
        prepared.append((row, payload))
    written = [
        (_write_stock(db, row, payload, created_by, can_manage_remark=can_manage_remark), payload)
        for row, payload in prepared
    ]
    _reject_split_library_nos(db, written)
    return [row for row, _payload in written]


def _order_antigen(source_key: Any) -> str | None:
    """来源键 `regular:项目|抗原名` 才限定抗原。没有竖线就看这一单对应的全部步骤。"""
    key = _text(source_key) or ""
    for prefix in ("regular-exp:", "regular:"):
        if not key.startswith(prefix):
            continue
        rest = key[len(prefix):]
        if "|" not in rest:
            return None
        name = rest.split("|", 1)[1].strip()
        return name or None
    return None


def _order_pairs(order: MolecularLnpOrder, projects: list[dict], antigens: list[dict], steps: list[dict]):
    from modules.molecular_cell.lnp.amount import lnp_pairs

    code = _text(order.project_code) or ""
    experiment = _text(order.experiment_id) or ""
    matched = []
    for project in projects:
        project_code = _text(project.get("project_code")) or ""
        experiment_id = _text(project.get("experiment_id")) or ""
        if code and project_code == code:
            matched.append(project)
        elif not code and experiment and experiment_id == experiment:
            matched.append(project)
    experiment_ids = {_text(project.get("experiment_id")) or "" for project in matched}
    experiment_ids.discard("")
    if not experiment_ids and experiment:
        experiment_ids = {experiment}
    if not experiment_ids:
        return []
    scheme_steps = [step for step in steps if (_text(step.get("experiment_id")) or "") in experiment_ids]
    scheme_antigens = [row for row in antigens if (_text(row.get("experiment_id")) or "") in experiment_ids]
    boost = (_text(order.order_kind) or "") == "冲击" or (_text(order.source_key) or "").startswith("boost:")
    if boost:
        scheme_steps = [step for step in scheme_steps if (_text(step.get("stage_name")) or "").startswith("冲击")]
    else:
        scheme_steps = [step for step in scheme_steps if not (_text(step.get("stage_name")) or "").startswith("冲击")]
    pairs = lnp_pairs(scheme_steps, scheme_antigens)
    antigen = _order_antigen(order.source_key)
    if not antigen:
        return pairs
    return [pair for pair in pairs if (_text(pair[1].get("antigen_name")) or "") == antigen]


def _scheme_segments(db: Session, orders: list[MolecularLnpOrder]) -> dict[int, str]:
    """下单自己没有区段。用对应免疫方案里各步一致的区段。

    各步都空、没有方案、或没有可用步骤，都记成空字符串，入库区段也空时算对上。
    各步写法不一致不算。
    """
    from modules.molecular_cell.lnp.amount import _agreed
    from modules.molecular_cell.lnp.order_service import _scheme_dicts

    found: dict[int, str] = {}
    codes = {_text(order.project_code) or "" for order in orders}
    codes.discard("")
    experiment_ids = {_text(order.experiment_id) or "" for order in orders}
    experiment_ids.discard("")
    if not codes and not experiment_ids:
        for order in orders:
            if order.id is not None:
                found[int(order.id)] = ""
        return found
    projects, _mice, antigens, steps = _scheme_dicts(
        db, codes=codes or None, experiment_ids=experiment_ids or None,
    )
    for order in orders:
        if order.id is None:
            continue
        pairs = _order_pairs(order, projects, antigens, steps)
        if not pairs:
            found[int(order.id)] = ""
            continue
        segment = _agreed(pairs, "segment_choice")
        if segment is not None:
            found[int(order.id)] = segment
    return found


def _matching_lnp_orders(db: Session, row: _S) -> list[MolecularLnpOrder]:
    """项目编号、靶点、种属、区段去空白后整段相等。没有方案或没有可用步骤时区段按空，两边空也算对上。"""
    project = _text(row.project_code) or ""
    target = _text(row.target_name) or ""
    species = _text(row.species) or ""
    segment = _text(row.segment) or ""
    if not project or not target or not species:
        return []
    orders = [
        order for order in db.scalars(select(MolecularLnpOrder).where(MolecularLnpOrder.project_code == project)).all()
        if (_text(order.project_code) or "") == project
        and (_text(order.target_name) or "") == target
        and (_text(order.species) or "") == species
    ]
    if not orders:
        return []
    segments = _scheme_segments(db, orders)
    return [order for order in orders if segments.get(int(order.id)) == segment]


_KEPT_STOCK_LIBRARY_NOS = frozenset(f"M{index}" for index in range(2, 7))


def _orders_for_inbound(db: Session, row: _S) -> list[MolecularLnpOrder]:
    """项目编号、种属、靶点名称去首尾空格后整段相等。不按区段。"""
    project = _text(row.project_code) or ""
    target = _text(row.target_name) or ""
    species = _text(row.species) or ""
    if not project or not target or not species:
        return []
    return [
        order
        for order in db.scalars(select(MolecularLnpOrder)).all()
        if (_text(order.project_code) or "") == project
        and (_text(order.target_name) or "") == target
        and (_text(order.species) or "") == species
    ]


def _copy_order_library(db: Session, row: _S) -> None:
    """只对上唯一一张才抄库编号。多张或不对上不写。不改下单，不改已有 M2 到 M6。分类另按空格再带。"""
    if _text(row.library_no) in _KEPT_STOCK_LIBRARY_NOS:
        return
    matched = _orders_for_inbound(db, row)
    if len(matched) != 1:
        return
    order = matched[0]
    try:
        number = clean_library_no(order.library_no)
    except ValueError:
        number = None
    if number:
        row.library_no = number


def _maybe_fill_category(db: Session, row: _S, payload: dict[str, Any], *, creating: bool) -> None:
    """分类空着、这次又没提交分类时，项目编号、靶点、种属对上唯一一张才带那张的六项类型。

    已经有分类不盖。这次提交了分类（含清空）按手填。对上多张或对不上留空。
    """
    if "mrna_category" in payload or _text(row.mrna_category):
        return
    triggers = ("project_code", "target_name", "species", "conc", "inbound_total")
    if not creating and not any(key in payload for key in triggers):
        return
    matched = _orders_for_inbound(db, row)
    if len(matched) != 1:
        return
    kind = _text(matched[0].mrna_type)
    if kind in MRNA_CATEGORIES:
        row.mrna_category = kind


def _maybe_fill_tube_mass(db: Session, row: _S, payload: dict[str, Any], *, creating: bool) -> None:
    """单管质量空着、这次又没提交时，四项对上唯一一张才带那张的单次 mRNA 量。

    已经有单管质量不盖。这次提交了单管质量（含清空、含 0）按手填。对上多张或对不上留空。
    """
    if "tube_mass" in payload or _text(row.tube_mass):
        return
    triggers = (*_LIBRARY_GROUP, "conc", "inbound_total")
    if not creating and not any(key in payload for key in triggers):
        return
    from modules.molecular_cell.lnp.order_service import reverse_single_mrna

    matched = _matching_lnp_orders(db, row)
    if len(matched) != 1:
        return
    single = reverse_single_mrna(matched[0].single_amount, matched[0].lipid)
    if single is None or single <= 0:
        return
    row.tube_mass = format_quantity(single)


def _apply_calculated_inbound(row: _S, payload: dict[str, Any], previous: str | None) -> None:
    """浓度和总体积都是不小于 0 的数时，用乘积盖过手填。算不出来不把已经存着的总量清掉。"""
    if "conc" not in payload and "total_volume" not in payload:
        return
    calculated = inbound_total_from_conc_volume(row.conc, row.total_volume)
    if calculated is not None:
        row.inbound_total = calculated
        return
    if "inbound_total" not in payload:
        return
    text = payload.get("inbound_total")
    if text is None or str(text).strip() == "":
        row.inbound_total = previous


def _maybe_fill_order_qty(db: Session, row: _S, payload: dict[str, Any], *, creating: bool) -> None:
    """下单量没手填、又对上唯一一张 LNP 下单时，写入那张的 mRNA 需求总量。多张或对不上留空。

    没有方案、没有可用步骤，或方案各步区段都空，入库区段也空时算对上。各步写法不一致不算。
    新建、改了项目编号/靶点/种属/区段，或这次交了浓度、入库总量，才补。
    只改批号、库编号、分类、位置、管数不补。payload 里带了下单量（含空、含 0）按手填。
    """
    if "order_qty" in payload or _text(row.order_qty):
        return
    triggers = (*_LIBRARY_GROUP, "conc", "inbound_total")
    if not creating and not any(key in payload for key in triggers):
        return
    matched = _matching_lnp_orders(db, row)
    if len(matched) != 1:
        return
    number = parse_quantity(matched[0].mrna_total)
    if number is None or number < 0:
        return
    row.order_qty = format_quantity(number)


def _should_measure_tubes(row: _S, payload: dict[str, Any], *, creating: bool) -> bool:
    """这次交了浓度、入库总量或单管质量才重算。四项后补上、体积和管数都还空时也补算。改种属不改旧管数。"""
    if any(key in payload for key in ("conc", "inbound_total", "tube_mass")):
        return True
    if creating or not any(key in payload for key in _LIBRARY_GROUP):
        return False
    if _text(row.tube_volume) or _text(row.tube_count):
        return False
    return bool(_text(row.conc) or _text(row.inbound_total))


def _count_changed(previous: str | None, current: str | None) -> bool:
    return current != previous and whole_tube_count(current) is not None


def _fill_tube_measures(db: Session, row: _S, payload: dict[str, Any], *, creating: bool) -> bool:
    """填了总体积时管数 = 总体积 ÷ 单管体积。没填时仍用入库总量 ÷ 单次 mRNA。

    新算出来的管数四舍五入到一位小数再存。单管体积算不出，或这次只是把总体积清空，都不覆盖已有管数。
    单管体积用这一行的单管质量：ul = 单管质量 ug × 1000 ÷ 浓度 ng/ul。算得出才改体积。
    返回要不要按新管数占孔。占孔仍按进一。
    """
    has_total = bool(_text(row.total_volume))
    measuring = _should_measure_tubes(row, payload, creating=creating)
    if not measuring and not (has_total and "total_volume" in payload):
        return False
    previous = row.tube_count
    if measuring:
        from modules.molecular_cell.lnp.order_service import reverse_single_mrna

        matched = _matching_lnp_orders(db, row)
        single = reverse_single_mrna(matched[0].single_amount, matched[0].lipid) if len(matched) == 1 else None
        mass = parse_quantity(row.tube_mass)
        calculated = tube_volume_from_mrna(mass, row.conc)
        if calculated is not None:
            row.tube_volume = calculated
        if not has_total:
            row.tube_count = tube_count_from_mrna(single, row.inbound_total)
            return _count_changed(previous, row.tube_count)
    counted = tube_count_from_total(row.total_volume, row.tube_volume)
    if counted is None:
        return False
    row.tube_count = counted
    return _count_changed(previous, row.tube_count)


def _write_stock(
    db: Session,
    row: _S | None,
    payload: dict[str, Any],
    created_by: str | None,
    *,
    can_manage_remark: bool = True,
) -> _S:
    remark = _cleaned_remark(row, payload, can_manage_remark=can_manage_remark)
    creating = row is None
    previous_inbound = None if row is None else row.inbound_total
    if row is None:
        target = clean_field(FIELDS["target_name"], payload.get("target_name")) if "target_name" in payload else None
        batch = clean_field(FIELDS["batch_no"], payload.get("batch_no")) if "batch_no" in payload else None
        if _same_batch_exists(db, target, batch, None):
            raise ValueError("同一批同一靶点要放在同一条库存上")
        row = _S(created_by=(created_by or "").strip() or None, locations=[])
        db.add(row)
    else:
        target = clean_field(FIELDS["target_name"], payload.get("target_name")) if "target_name" in payload else row.target_name
        batch = clean_field(FIELDS["batch_no"], payload.get("batch_no")) if "batch_no" in payload else row.batch_no
        if _same_batch_exists(db, target, batch, row.id):
            raise ValueError("同一批同一靶点要放在同一条库存上")
    _apply_parts(row, payload)
    if "remark" in payload:
        row.remark = remark
    _apply_calculated_inbound(row, payload, previous_inbound)
    if creating:
        _copy_order_library(db, row)
        row.outbound_total = "0.0"
    _maybe_fill_category(db, row, payload, creating=creating)
    _maybe_fill_tube_mass(db, row, payload, creating=creating)
    _maybe_fill_order_qty(db, row, payload, creating=creating)
    reallocate = _fill_tube_measures(db, row, payload, creating=creating)
    if "locations" in payload or reallocate:
        _place(row, payload, _occupied(db, row.id))
    try:
        db.flush()
    except IntegrityError as exc:
        db.rollback()
        if "library_no" in str(getattr(exc, "orig", exc)):
            raise ValueError("库编号不能重复") from None
        raise
    if creating:
        remember_new(db, "mrna_library", row.id)
    return row


def _commit_stock(db: Session) -> None:
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        if "library_no" in str(getattr(exc, "orig", exc)):
            raise ValueError("库编号不能重复") from None
        raise


def _sync_lnp_prep(db: Session) -> None:
    from modules.molecular_cell.lnp.order_service import _sync_prep_statuses

    _sync_prep_statuses(db)


def save(
    db: Session,
    data: dict[str, Any],
    created_by: str | None = None,
    *,
    can_manage_remark: bool = True,
) -> dict[str, Any]:
    row = _write_stocks(db, [data or {}], created_by, can_manage_remark=can_manage_remark)[0]
    _commit_stock(db)
    _sync_lnp_prep(db)
    db.refresh(row)
    return serialize_stock(row)


def save_batch(
    db: Session,
    items: list[dict[str, Any]],
    created_by: str | None = None,
    *,
    can_manage_remark: bool = True,
) -> dict[str, Any]:
    """Excel 一次改多行。任一格不合法就整批不写。"""
    try:
        saved = _write_stocks(db, items, created_by, can_manage_remark=can_manage_remark)
        _commit_stock(db)
        _sync_lnp_prep(db)
    except Exception:
        db.rollback()
        raise
    for row in saved:
        db.refresh(row)
    return {"items": [serialize_stock(row) for row in saved]}


def submit_checkout(
    db: Session,
    data: dict[str, Any],
    applicant: str | None = None,
    *,
    commit: bool = True,
) -> dict[str, Any]:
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
    db.flush()
    remember_new(db, "cell_checkout", row.id, kind="mrna")
    if commit:
        db.commit()
        db.refresh(row)
    else:
        db.flush()
    return _checkout_dict(db, row, {stock.id: stock})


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


def _serialize_checkouts(db: Session, rows: list[_C], *, include_location: bool) -> list[dict[str, Any]]:
    if not rows:
        return []
    stock_ids = {row.stock_id for row in rows if row.stock_id is not None}
    stocks = (
        {stock.id: stock for stock in db.scalars(select(_S).where(_S.id.in_(stock_ids))).all()}
        if stock_ids
        else {}
    )
    items = [_checkout_dict(db, row, stocks) for row in rows]
    if not include_location:
        for item in items:
            item.pop("location_text", None)
    return items


def list_checkouts(db: Session, data: dict[str, Any], *, include_location: bool = True) -> dict[str, Any]:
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
        serialize_rows=lambda rows: _serialize_checkouts(db, rows, include_location=include_location),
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
        current = parse_quantity(stock.outbound_total) or Decimal(0)
        added = parse_quantity(row.quantity) or Decimal(0)
        left = stock_remaining(stock.inbound_total, stock.outbound_total)
        if left is not None and added > left:
            raise ValueError("当前库存余量不足，无法通过出库")
        stock.outbound_total = format_quantity(current + added)
    row.status = decision
    row.reviewer = (reviewer or "").strip()[:64] or None
    row.reviewed_at = now_local()
    note = str(data.get("review_note") or "").strip()[:255]
    row.review_note = note or None
    if decision == CHECKOUT_APPROVED:
        forget_now(db, "cell_checkout", [row.id], kind="mrna", commit=False)
    db.commit()
    db.refresh(row)
    return _checkout_dict(db, row)


def _selected_checkout_ids(raw: Any) -> list[int]:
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
    if len(ids) > 200:
        raise ValueError("一次最多导出 200 张申请单")
    return ids


STOCK_EXPORT_HEADERS = (
    "库编号", "靶点名称", "种属", "区段", "批号", "库存位置", "入库浓度", "管数", "总体积", "下单量", "靶点", "种属", "建库编号",
)


def _selected_stock_ids(raw: Any) -> list[int]:
    if not isinstance(raw, list) or not raw:
        raise ValueError("请先勾选库存")
    ids: list[int] = []
    seen: set[int] = set()
    for value in raw:
        if isinstance(value, bool):
            raise ValueError("请先勾选库存")
        try:
            number = int(value)
        except (TypeError, ValueError) as exc:
            raise ValueError("请先勾选库存") from exc
        if number <= 0:
            raise ValueError("请先勾选库存")
        if number not in seen:
            seen.add(number)
            ids.append(number)
    if len(ids) > 200:
        raise ValueError("一次最多导出 200 条库存")
    return ids


def export_stocks(db: Session, data: dict[str, Any]):
    """勾选的库存按库位置拆行。一个位置一行，管数仍是没进位的原数。没有位置的不写出。"""
    wanted = _selected_stock_ids((data or {}).get("ids"))
    found = db.scalars(select(_S).where(_S.id.in_(wanted))).all()
    by_id = {int(row.id): row for row in found}
    if any(item not in by_id for item in wanted):
        raise ValueError("勾选的库存不存在")
    rows: list[list[Any]] = []
    for item in wanted:
        stock = serialize_stock(by_id[item])
        for code in stock["locations"]:
            rows.append([
                stock.get("library_no"),
                stock.get("target_name"),
                stock.get("species"),
                stock.get("segment"),
                stock.get("batch_no"),
                code,
                stock.get("conc"),
                stock.get("tube_count"),
                stock.get("total_volume"),
                stock.get("order_qty"),
                stock.get("target_name"),
                stock.get("species"),
                stock.get("library_no"),
            ])
    if not rows:
        raise ValueError("勾选的库存还没有库位置")
    output, filename = build_list_workbook(
        sheet_title="mRNA库位置",
        filename_prefix="mRNA库位置",
        headers=list(STOCK_EXPORT_HEADERS),
        rows=rows,
    )
    return xlsx_response(db, output, filename)


def export_checkouts(db: Session, data: dict[str, Any], *, include_location: bool = True):
    wanted = _selected_checkout_ids((data or {}).get("ids"))
    rows_found = db.scalars(select(_C).where(_C.id.in_(wanted))).all()
    by_id = {int(row.id): row for row in rows_found}
    if any(item not in by_id for item in wanted):
        raise ValueError("勾选的出库申请不存在")
    items = _serialize_checkouts(db, [by_id[item] for item in wanted], include_location=include_location)
    headers = ["出库单号", "靶点名称", "批号", "出库量", "状态", "申请人", "审核人", "审核意见"]
    if include_location:
        headers.append("库位置")
    rows: list[list[Any]] = []
    for index, item in enumerate(items):
        if index:
            rows.append([])
        rows.append([
            item.get("request_no"),
            item.get("target_name"),
            item.get("batch_no"),
            item.get("quantity"),
            item.get("status"),
            item.get("applicant"),
            item.get("reviewer"),
            item.get("review_note"),
        ])
        if include_location:
            rows[-1].append(item.get("location_text"))
    output, filename = build_list_workbook(sheet_title="mRNA出库审核", filename_prefix="mRNA出库审核", headers=headers, rows=rows)
    return xlsx_response(db, output, filename)


def _clean_image_kind(value: str | None) -> str:
    text = str(value or "").strip()
    if not text:
        return DEFAULT_IMAGE_KIND
    if text not in IMAGE_KINDS:
        raise ValueError("质检图类型只能是 mRNA胶图、线性胶图或 mRNA转染流式结果")
    return text


def serialize_qc(row: _Q) -> dict[str, Any]:
    data = row.to_dict()
    data["image_kind_label"] = row.image_kind or DEFAULT_IMAGE_KIND
    return data


def list_qc(db: Session, data: dict[str, Any]) -> dict[str, Any]:
    payload = data or {}
    filters = []
    status = str(payload.get("match_status") or "").strip()
    if status:
        if status not in {MATCH_PENDING, MATCH_DONE}:
            raise ValueError("匹配状态不正确")
        filters.append(_Q.match_status == status)
    if payload.get("stock_id") not in (None, ""):
        stock_id = parse_row_id(payload.get("stock_id"))
        if stock_id is None:
            raise ValueError("库存不正确")
        filters.append(_Q.stock_id == stock_id)
    return paginate_select(
        db,
        select(_Q).where(*filters),
        select(func.count()).select_from(_Q).where(*filters),
        payload,
        order_by=(_Q.id.desc(),),
        serialize_rows=lambda rows: [serialize_qc(row) for row in rows],
        clamp_page=True,
    )


def _library_segments(filename: str) -> list[str]:
    """去掉扩展名，按 - 拆开，每段去首尾空格。同一段出现多次只留一次。"""
    seen: set[str] = set()
    segments: list[str] = []
    for raw in Path(filename).stem.split("-"):
        text = raw.strip()
        if not text or text in seen:
            continue
        seen.add(text)
        segments.append(text)
    return segments


def _stock_order_key(stock: _S) -> tuple[datetime, int]:
    """下单顺序：创建时间在前，相同则 id 较大的更晚。"""
    created = stock.created_at
    if isinstance(created, str):
        try:
            created = datetime.fromisoformat(created.replace("T", " "))
        except ValueError:
            created = None
    if not isinstance(created, datetime):
        created = datetime.min
    return (created, int(stock.id or 0))


def _latest_batch(rows: list[_S]) -> list[_S]:
    newest = max(rows, key=_stock_order_key)
    batch = str(newest.batch_no or "").strip()
    return [row for row in rows if str(row.batch_no or "").strip() == batch]


def _library_index(stocks: list[_S]) -> dict[str, list[_S]]:
    """同一库编号多行时只留最新一批。批号相同的行算同一批。"""
    grouped: dict[str, list[_S]] = {}
    for stock in stocks:
        number = str(stock.library_no or "").strip()
        if not number:
            continue
        grouped.setdefault(number, []).append(stock)
    return {number: _latest_batch(rows) for number, rows in grouped.items()}


def _add_qc(
    db: Session,
    *,
    stock_id: int | None,
    name: str,
    kind: str,
    storage_path: str,
    mime_type: str | None,
    byte_size: int,
    row_text: str | None,
    parsed_target: str | None,
    parsed_batch: str | None,
    match_status: str,
    uploaded_by: str | None,
) -> _Q:
    record = _Q(
        stock_id=stock_id,
        original_name=name,
        image_kind=kind,
        storage_path=storage_path,
        mime_type=mime_type,
        byte_size=byte_size,
        row_text=row_text,
        parsed_target=parsed_target,
        parsed_batch=parsed_batch,
        match_status=match_status,
        uploaded_by=uploaded_by,
    )
    db.add(record)
    return record


def upload_qc(
    db: Session,
    upload: UploadFile,
    row_text: str | None,
    uploaded_by: str | None = None,
    image_kind: str | None = None,
) -> dict[str, Any]:
    kind = _clean_image_kind(image_kind)
    name = upload_filename(upload.filename)
    suffix = Path(name).suffix.lower()
    if suffix not in IMAGE_SUFFIXES:
        raise ValueError("质检图只接受 png、jpg、gif、webp、bmp、tif")
    content = read_limited(upload, label=name)
    if not content:
        raise ValueError(f"{name}：文件内容为空")
    relative = f"mrna_qc/{secrets.token_hex(8)}{suffix}"
    storage_path = f"/{relative}"
    path = _full_path(storage_path)
    mime_type = (upload.content_type or "").strip() or None
    actor = (uploaded_by or "").strip()[:64] or None
    caption = str(row_text or "").strip()[:1000] or None
    stocks = list(db.scalars(select(_S)).all())
    records: list[_Q] = []
    unmatched: list[str] = []
    if kind in GEL_IMAGE_KINDS:
        matched: list[tuple[str, _S]] = []
        by_no = _library_index(stocks)
        for segment in _library_segments(name):
            rows = by_no.get(segment) or []
            if not rows:
                unmatched.append(segment)
            else:
                matched.extend((segment, stock) for stock in rows)
        for _segment, stock in matched:
            records.append(_add_qc(
                db,
                stock_id=stock.id,
                name=name,
                kind=kind,
                storage_path=storage_path,
                mime_type=mime_type,
                byte_size=len(content),
                row_text=None,
                parsed_target=None,
                parsed_batch=None,
                match_status=MATCH_DONE,
                uploaded_by=actor,
            ))
        if unmatched or not records:
            records.append(_add_qc(
                db,
                stock_id=None,
                name=name,
                kind=kind,
                storage_path=storage_path,
                mime_type=mime_type,
                byte_size=len(content),
                row_text=None,
                parsed_target=None,
                parsed_batch=None,
                match_status=MATCH_PENDING,
                uploaded_by=actor,
            ))
    else:
        lines = parse_caption_lines(row_text)
        if not lines:
            lines = [{"target_name": None, "batch_no": None}]
        for line in lines:
            stock = match_stock(stocks, line.get("target_name"), line.get("batch_no"))
            records.append(_add_qc(
                db,
                stock_id=stock.id if stock is not None else None,
                name=name,
                kind=kind,
                storage_path=storage_path,
                mime_type=mime_type,
                byte_size=len(content),
                row_text=caption,
                parsed_target=(str(line.get("target_name") or "").strip()[:128] or None),
                parsed_batch=(str(line.get("batch_no") or "").strip()[:64] or None),
                match_status=MATCH_DONE if stock is not None else MATCH_PENDING,
                uploaded_by=actor,
            ))
    db.flush()
    path.parent.mkdir(parents=True, exist_ok=True)
    try:
        path.write_bytes(content)
        db.commit()
    except Exception:
        path.unlink(missing_ok=True)
        raise
    result: dict[str, Any] = {"items": [serialize_qc(record) for record in records]}
    if kind in GEL_IMAGE_KINDS:
        result["unmatched"] = unmatched
    return result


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
    return serialize_qc(image)


def qc_download(db: Session, file_id: int) -> tuple[Path, str]:
    record = db.get(_Q, file_id)
    if record is None:
        raise NotFoundError(MISSING_IMAGE)
    path = _full_path(record.storage_path)
    if not path.is_file():
        raise NotFoundError(MISSING_IMAGE)
    return path, record.original_name


def qc_tiff_preview(path: Path) -> bytes:
    """浏览器预览只取 TIFF 首页，下载仍用原件。"""
    output = BytesIO()
    try:
        with Image.open(path, formats=["TIFF"]) as image:
            if image.mode in {"1", "L", "I;16", "RGB", "RGBA"}:
                image.save(output, format="PNG")
            else:
                image.convert("RGBA").save(output, format="PNG")
    except (OSError, ValueError, Image.DecompressionBombError) as exc:
        raise ValueError("无法预览这张 TIFF 图片，请检查文件格式和大小") from exc
    return output.getvalue()


def _exclusive_qc_paths(db: Session, images: list[_Q]) -> list[str]:
    """只收没有别的质检图还在用的文件。共用文件留给别的库存和未匹配记录。"""
    own_ids = [image.id for image in images]
    paths: list[str] = []
    seen: set[str] = set()
    for image in images:
        storage = (image.storage_path or "").strip()
        if not storage or storage in seen:
            continue
        seen.add(storage)
        shared = db.scalar(
            select(_Q.id).where(_Q.storage_path == storage, _Q.id.not_in(own_ids)).limit(1)
        )
        if shared is None:
            paths.append(storage)
    return paths


def delete_stock(db: Session, row_id: int) -> dict[str, int]:
    """只删这一条库存和它自己的质检图。有出库记录就整次拒绝，不级联删出库。"""
    row = load_stock(db, row_id, lock=True)
    linked = db.scalar(select(_C.id).where(_C.stock_id == row.id).limit(1))
    if linked is not None:
        raise ConflictError("这条库存还有出库记录，不能删除")
    images = list(db.scalars(select(_Q).where(_Q.stock_id == row.id)))
    paths = _exclusive_qc_paths(db, images)
    for image in images:
        db.delete(image)
    if images:
        db.flush()
    deleted_id = int(row.id)
    db.delete(row)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise ConflictError("这条库存还有出库记录，不能删除") from None
    for storage in paths:
        try:
            _full_path(storage).unlink(missing_ok=True)
        except ValueError:
            continue
    return {"id": deleted_id}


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


def _cell_filled(value: Any) -> bool:
    return value is not None and str(value).strip() != ""


def _plain_xlsx(db: Session, content: bytes, filename: str) -> bytes:
    if filename and not str(filename).lower().endswith(".xlsx"):
        raise ValueError("仅支持 .xlsx 格式的 Excel 文件")
    if not content:
        raise ValueError("请上传非空的 Excel 文件")
    temp_dir = Path(tempfile.mkdtemp(prefix="mrna-library-"))
    path = temp_dir / "upload.xlsx"
    try:
        path.write_bytes(content)
        decrypt_upload_file_if_available(db, path)
        return path.read_bytes()
    finally:
        shutil.rmtree(temp_dir, ignore_errors=True)


def _numbered_rows(db: Session, content: bytes, filename: str) -> list[tuple[int, list[Any]]]:
    plain = _plain_xlsx(db, content, filename)
    try:
        book = load_workbook(BytesIO(plain), data_only=True, read_only=True)
    except Exception as exc:
        raise ValueError(f"Excel 读取失败：{exc}。若是加密文件，解密未成功") from None
    try:
        sheet = book.active
        if sheet is None:
            raise ValueError("上传文件缺少工作表")
        numbered: list[tuple[int, list[Any]]] = []
        overflow = False
        for index, row in enumerate(sheet.iter_rows(max_row=_IMPORT_LIMIT + 3, max_col=20, values_only=True), start=1):
            values = list(row)
            if not any(_cell_filled(value) for value in values):
                continue
            if len(numbered) > _IMPORT_LIMIT:
                overflow = True
                break
            numbered.append((index, values))
    finally:
        book.close()
    if overflow:
        raise ValueError("单次最多导入 2000 行数据，请分批上传")
    return numbered


def _optional_header_index(header: list[Any], name: str) -> int | None:
    for index, value in enumerate(header):
        label = str(value).strip() if value is not None else ""
        if label == name:
            return index
    return None


def _header_indexes(header: list[Any], required: tuple[str, ...]) -> dict[str, int]:
    mapping: dict[str, int] = {}
    for index, value in enumerate(header):
        label = str(value).strip() if value is not None else ""
        if label and label not in mapping:
            mapping[label] = index
    resolved: dict[str, int] = {}
    for name in required:
        if name in mapping:
            resolved[name] = mapping[name]
        elif name == "靶点名称" and "靶点" in mapping:
            resolved[name] = mapping["靶点"]
    missing = [name for name in required if name not in resolved]
    if missing:
        raise ValueError("表头要有：" + "、".join(required))
    return resolved


def _at(row: list[Any], index: int) -> Any:
    if index >= len(row):
        return None
    return row[index]


def _text(value: Any) -> str | None:
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, float) and value.is_integer():
        text = str(int(value))
    elif isinstance(value, int):
        text = str(value)
    else:
        text = str(value).strip()
    return text or None


def _template(headers: tuple[str, ...], prefix: str):
    output, filename = build_list_workbook(
        sheet_title=prefix,
        filename_prefix=prefix,
        headers=list(headers),
        rows=[],
    )
    return output, filename


def stock_template():
    return _template(STOCK_HEADERS, "mRNA批量入库")


def checkout_template():
    return _template(CHECKOUT_HEADERS, "mRNA批量出库")


def import_stocks(db: Session, content: bytes, filename: str, created_by: str | None = None) -> dict[str, Any]:
    """按表新建库存。位置按现有空孔规则分配，不读表里的位置。同一批同一靶点仍只能一条，项目编号不参与。"""
    numbered = _numbered_rows(db, content, filename)
    if len(numbered) < 2:
        raise ValueError("Excel 中没有可导入的数据行")
    indexes = _header_indexes(numbered[0][1], _STOCK_REQUIRED)
    total_at = _optional_header_index(numbered[0][1], "总体积")
    category_at = _optional_header_index(numbered[0][1], "mRNA分类")
    mass_at = _optional_header_index(numbered[0][1], "单管质量")
    created = 0
    failed: list[dict[str, Any]] = []
    for sheet_row, values in numbered[1:]:
        payload = {
            "project_code": _text(_at(values, indexes["项目编号"])),
            "target_name": _text(_at(values, indexes["靶点名称"])),
            "species": _text(_at(values, indexes["种属"])),
            "segment": _text(_at(values, indexes["区段"])),
            "batch_no": _text(_at(values, indexes["批号"])),
            "conc": _text(_at(values, indexes["入库浓度"])),
            "inbound_total": _text(_at(values, indexes["入库总量"])),
            "order_qty": _text(_at(values, indexes["下单量"])),
        }
        if total_at is not None:
            payload["total_volume"] = _text(_at(values, total_at))
        if category_at is not None:
            payload["mrna_category"] = _text(_at(values, category_at))
        if mass_at is not None:
            payload["tube_mass"] = _text(_at(values, mass_at))
        payload = {key: value for key, value in payload.items() if value}
        if not payload:
            continue
        try:
            save(db, payload, created_by=created_by)
            created += 1
        except ValueError as exc:
            db.rollback()
            failed.append({"row": sheet_row, "reason": str(exc)})
    return {"created": created, "failed": failed}


def import_checkouts(db: Session, content: bytes, filename: str, applicant: str | None = None) -> dict[str, Any]:
    """按靶点和批号提交出库申请。不直接扣库存，仍要审核通过。"""
    numbered = _numbered_rows(db, content, filename)
    if len(numbered) < 2:
        raise ValueError("Excel 中没有可导入的数据行")
    indexes = _header_indexes(numbered[0][1], CHECKOUT_HEADERS)
    created = 0
    failed: list[dict[str, Any]] = []
    for sheet_row, values in numbered[1:]:
        target = _text(_at(values, indexes["靶点名称"]))
        batch = _text(_at(values, indexes["批号"]))
        quantity = _text(_at(values, indexes["出库量"]))
        if not target and not batch and not quantity:
            continue
        if not target or not batch:
            failed.append({"row": sheet_row, "reason": "靶点名称和批号要一起填"})
            continue
        if not quantity:
            failed.append({"row": sheet_row, "reason": "出库量要写成大于 0 的数字"})
            continue
        matches = db.scalars(select(_S).where(_S.target_name == target, _S.batch_no == batch)).all()
        if len(matches) != 1:
            reason = "没有对上的库存" if not matches else "同一批同一靶点有多条库存"
            failed.append({"row": sheet_row, "reason": reason})
            continue
        try:
            submit_checkout(db, {"stock_id": matches[0].id, "quantity": quantity}, applicant=applicant)
            created += 1
        except ValueError as exc:
            db.rollback()
            failed.append({"row": sheet_row, "reason": str(exc)})
    return {"created": created, "failed": failed}
