"""发现工作台整屏交接后，按 FACS 导出同一套规则生成检测结果 Excel。"""

from __future__ import annotations

import io
import logging
import math
import re
import secrets
from pathlib import Path
from typing import Any

from openpyxl import Workbook
from sqlalchemy import select
from sqlalchemy.orm import Session

from models.molecular_cell import MolecularDetectionControl, MolecularDetectionFile, MolecularDetectionOrder
from modules.molecular_cell.detection_synthesis.product import get_product
from modules.molecular_cell.detection_synthesis.service import (
    RESULT_XLSX_KIND,
    _full_path,
    is_product_upload,
    load_order,
)
from modules.molecular_cell.detection_synthesis.shared_mirror import try_sync_order_to_shared

logger = logging.getLogger(__name__)

POSITIVE_MARK = "√"
NEGATIVE_MARK = "×"
FACS_POSITIVE_THRESHOLD = 15
SUMMARY_SHEET = "汇总"
_ROWS = "ABCDEFGH"
_WELL = re.compile(r"^([A-H])([1-9]|1[0-2])$")
_FACS_SEGMENT = re.compile(r"(?:^|[^A-Za-z0-9])([hHfFmMdD])([A-Za-z0-9]+)")
_FACS_LETTER_KEYS = {"h": "human", "f": "cyno", "m": "mouse", "d": "dog"}
_IMAGE_SUFFIXES = {".png", ".jpg", ".jpeg", ".gif", ".webp"}


def _cell_text(value: Any) -> str:
    return str(value if value is not None else "").strip()


def _is_numeric_well(value: Any) -> bool:
    if isinstance(value, bool) or value is None or value == "":
        return False
    if isinstance(value, (int, float)):
        return math.isfinite(float(value))
    if isinstance(value, str) and value.strip():
        try:
            return math.isfinite(float(value))
        except ValueError:
            return False
    return False


def _above_threshold(value: Any, threshold: float) -> bool:
    if not math.isfinite(threshold) or not _is_numeric_well(value):
        return False
    return float(value) > threshold


def positive_mask(matrix: Any, threshold: float) -> list[list[bool]] | None:
    if not math.isfinite(threshold) or not isinstance(matrix, list):
        return None
    mask = []
    for row in range(8):
        line = matrix[row] if row < len(matrix) and isinstance(matrix[row], list) else []
        mask.append([
            _above_threshold(line[column] if column < len(line) else None, threshold)
            for column in range(12)
        ])
    return mask


def _read_overrides(value: Any) -> dict[str, bool]:
    out: dict[str, bool] = {}
    if not isinstance(value, dict):
        return out
    for key, flag in value.items():
        match = _WELL.fullmatch(str(key).strip().upper())
        if match is None or type(flag) is not bool:
            continue
        out[f"{match.group(1)}{int(match.group(2))}"] = flag
    return out


def resolved_mask(rule_mask: Any, overrides: Any) -> list[list[bool]] | None:
    mapped = _read_overrides(overrides)
    if not mapped:
        return rule_mask if isinstance(rule_mask, list) else None
    base = rule_mask if isinstance(rule_mask, list) else [[False] * 12 for _ in range(8)]
    resolved: list[list[bool]] = []
    for row_index in range(8):
        line = base[row_index] if row_index < len(base) and isinstance(base[row_index], list) else []
        resolved.append([
            mapped.get(f"{_ROWS[row_index]}{column + 1}", bool(line[column] if column < len(line) else False))
            for column in range(12)
        ])
    return resolved


def _facs_short_segments(name: Any) -> list[str]:
    segments: list[str] = []
    for match in _FACS_SEGMENT.finditer(str(name or "")):
        if not re.search(r"[A-Z0-9]", match.group(2)):
            continue
        segments.append(f"{match.group(1)}{match.group(2)}")
    return segments


def _folded_cell_name(name: Any) -> str:
    return re.sub(r"[\s\-]", "", _cell_text(name)).upper()


def facs_cell_header(name: Any) -> str:
    text = _cell_text(name)
    if not text:
        return ""
    folded = _folded_cell_name(text)
    if folded == "CHOS":
        return "CHO-S"
    if folded in {"293", "HEK293"}:
        return "293"
    return ""


def facs_species_headers(
    controls: list[dict[str, Any]] | None,
    plates: list[dict[str, Any]] | None = None,
) -> list[str]:
    seen: set[str] = set()
    headers: list[str] = []
    names = [
        *(item.get("name") if isinstance(item, dict) else None for item in (controls or [])),
        *(item.get("detect_target") if isinstance(item, dict) else None for item in (plates or [])),
    ]
    for name in names:
        if facs_cell_header(name):
            continue
        for segment in _facs_short_segments(name):
            key = _FACS_LETTER_KEYS.get(segment[0].lower())
            if not key or key in seen:
                continue
            seen.add(key)
            headers.append(segment)
    for name in names:
        cell = facs_cell_header(name)
        if not cell or cell in seen:
            continue
        seen.add(cell)
        headers.append(cell)
    return headers


def _plate_list(value: Any) -> list[str]:
    if not isinstance(value, list):
        return []
    return [text for item in value if (text := _cell_text(item))]


def _summary_file_label(file_name: Any) -> str:
    name = _cell_text(file_name)
    if not name or name == "未导入":
        return "未导入"
    label = re.sub(r"\.(xlsx|xls|csv)$", "", name, flags=re.I).strip()
    return label or "未导入"


def _plate_stem(name: Any) -> str:
    stem = _summary_file_label(name)
    stem = re.sub(r"^(?:可视化图_|热图_)", "", stem).strip()
    return re.sub(r"_\d{6}$", "", stem)


def _bc_numbers(text: str) -> list[str]:
    return re.findall(r"BC-(\d+)", text or "", flags=re.I)


_SPECIES_BY_LETTER = {"H": "human", "F": "cyno", "M": "mouse", "D": "dog"}
_SPECIES_PLATE = re.compile(r"^(.*)-([HFMD])-(.+)$", re.I)
_SPECIES_REST = re.compile(r"^(?:(?:BC|D|BS)-)?\d+$", re.I)


def parse_species_plate(name: Any) -> dict[str, str] | None:
    stem = _plate_stem(name)
    match = _SPECIES_PLATE.fullmatch(stem)
    if match is None:
        return None
    rest = match.group(3)
    tail_match = re.search(r"(\d+)\s*$", rest)
    if tail_match is None or _SPECIES_REST.fullmatch(rest) is None:
        return None
    letter = match.group(2).upper()
    return {
        "prefix": match.group(1),
        "letter": letter,
        "species": _SPECIES_BY_LETTER[letter],
        "tail": tail_match.group(1),
        "stem": stem,
    }


def parse_plate_identity(label: Any) -> dict[str, str] | None:
    text = _plate_stem(label)
    match = re.fullmatch(r"(.*)-(\d+)\s*", text)
    if match is None:
        return None
    prefix = re.sub(r"-(?:BC|D|BS)$", "", match.group(1), flags=re.I)
    prefix = re.sub(r"-[HFMD]$", "", prefix, flags=re.I)
    if not prefix:
        return None
    return {"prefix": prefix, "tail": match.group(2)}


def strip_species_letter(name: Any) -> str:
    parsed = parse_species_plate(name)
    if parsed is None:
        return _summary_file_label(name)
    return re.sub(rf"-{parsed['letter']}-", "-", parsed["stem"], count=1, flags=re.I)


def match_merged_plate_label(prefix: Any, tail: Any, plate_nos: Any, stems: list[Any] | None) -> str:
    plates = _plate_list(plate_nos)
    hits = []
    for plate in plates:
        identity = parse_plate_identity(plate)
        if identity and identity["prefix"].lower() == _cell_text(prefix).lower() and identity["tail"] == _cell_text(tail):
            hits.append(plate)
    if len(hits) == 1:
        return hits[0]
    if len(hits) > 1:
        plain = [plate for plate in hits if parse_species_plate(plate) is None]
        if len(plain) == 1:
            return plain[0]
    names = [_cell_text(item) for item in (stems or []) if _cell_text(item)]
    for stem in names:
        stripped = strip_species_letter(stem)
        if stripped:
            return stripped
    return names[0] if names else "未导入"


def match_plate_label(file_name: Any, plate_nos: Any) -> str:
    stem = _summary_file_label(file_name)
    plates = _plate_list(plate_nos)
    file_keys = set(_bc_numbers(stem))
    matched = [plate for plate in plates if any(key in file_keys for key in _bc_numbers(plate))]
    if len(matched) == 1:
        return matched[0]
    if len(matched) > 1:
        contained = [plate for plate in matched if plate.lower() in stem.lower()]
        return (contained if len(contained) == 1 else matched)[0]
    contained = [plate for plate in plates if plate.lower() in stem.lower()]
    if len(contained) == 1:
        return contained[0]
    if len(contained) > 1:
        return sorted(contained, key=len, reverse=True)[0]
    parsed = parse_species_plate(file_name)
    identity = (
        {"prefix": parsed["prefix"], "tail": parsed["tail"]}
        if parsed
        else parse_plate_identity(_plate_stem(file_name))
    )
    if identity:
        hits = []
        for plate in plates:
            item = parse_plate_identity(plate)
            if item and item["prefix"].lower() == identity["prefix"].lower() and item["tail"] == identity["tail"]:
                hits.append(plate)
        if len(hits) == 1:
            return hits[0]
        if len(hits) > 1:
            plain = [plate for plate in hits if parse_species_plate(plate) is None]
            if len(plain) == 1:
                return plain[0]
    return stem or "未导入"


def _plate_tail_number(plate_no: Any) -> str:
    match = re.search(r"(\d+)\s*$", str(plate_no or ""))
    return match.group(1) if match else _cell_text(plate_no)


def _upload_day_key(value: Any) -> str:
    match = re.match(r"^(\d{4})-(\d{2})-(\d{2})", _cell_text(value))
    return f"{match.group(1)}{match.group(2)}{match.group(3)}" if match else ""


def _safe_file_part(value: Any) -> str:
    text = re.sub(r'[\\/:*?"<>|]', "_", _cell_text(value))
    return text or "靶点"


def detection_export_filename(day: str, target: Any, tails: list[str]) -> str:
    joined = "-".join(tails if tails else [""])
    return f"【{day or ''}】{_safe_file_part(target)}_({joined})_PCR检测.xlsx"


def excel_sheet_name(name: Any, used: set[str]) -> str:
    cleaned = re.sub(r"[:\\/?*\[\]]", " ", str(name or "板")).strip() or "板"
    base = cleaned[:31]
    candidate = base
    serial = 2
    while candidate in used:
        suffix = f"~{serial}"
        candidate = f"{base[: max(1, 31 - len(suffix))]}{suffix}"
        serial += 1
    used.add(candidate)
    return candidate


def _plate_rule_mask(plate: dict[str, Any] | None, fallback_threshold: float) -> list[list[bool]] | None:
    if not isinstance(plate, dict):
        return None
    if "positive" in plate:
        return plate["positive"] if isinstance(plate.get("positive"), list) else None
    threshold = plate["threshold"] if "threshold" in plate else fallback_threshold
    return positive_mask(plate.get("matrix"), threshold)


def _plate_side(plate: dict[str, Any] | None, fallback_threshold: float) -> dict[str, Any] | None:
    if not isinstance(plate, dict):
        return None
    return {
        "matrix": plate.get("matrix"),
        "positive": resolved_mask(_plate_rule_mask(plate, fallback_threshold), plate.get("positive_overrides")),
    }


def _well_value(matrix: Any, row_index: int, column: int) -> Any:
    line = matrix[row_index] if isinstance(matrix, list) and row_index < len(matrix) else None
    return line[column] if isinstance(line, list) and column < len(line) else None


def _well_marked(positive: Any, row_index: int, column: int) -> bool:
    return bool(
        isinstance(positive, list)
        and row_index < len(positive)
        and isinstance(positive[row_index], list)
        and column < len(positive[row_index])
        and positive[row_index][column]
    )


def detection_well_rows(
    plate_no: str,
    matrix: Any,
    threshold: float,
    headers: list[str],
    overrides: Any = None,
    rule_mask: Any = ...,
    column_sources: list[Any] | None = None,
) -> list[list[str]]:
    names = list(headers or [])
    rows: list[list[str]] = [["编号", *names]]
    if isinstance(column_sources, list):
        sides = [_plate_side(source if isinstance(source, dict) else None, threshold) for source in column_sources]
        for row_index in range(8):
            for column in range(12):
                if not any(side and _is_numeric_well(_well_value(side.get("matrix"), row_index, column)) for side in sides):
                    continue
                marks = []
                for index, _name in enumerate(names):
                    side = sides[index] if index < len(sides) else None
                    if not side or not _is_numeric_well(_well_value(side.get("matrix"), row_index, column)):
                        marks.append("")
                    else:
                        marks.append(POSITIVE_MARK if _well_marked(side.get("positive"), row_index, column) else NEGATIVE_MARK)
                rows.append([f"{plate_no}{_ROWS[row_index]}{column + 1}", *marks])
        return rows
    if rule_mask is ...:
        rule = positive_mask(matrix, threshold)
    elif isinstance(rule_mask, list):
        rule = rule_mask
    else:
        rule = None
    positive = resolved_mask(rule, overrides)
    for row_index in range(8):
        for column in range(12):
            if not _is_numeric_well(_well_value(matrix, row_index, column)):
                continue
            mark = POSITIVE_MARK if _well_marked(positive, row_index, column) else NEGATIVE_MARK
            rows.append([f"{plate_no}{_ROWS[row_index]}{column + 1}", *[mark] * len(names)])
    return rows


def _plate_tail_of(plate: dict[str, Any], plate_nos: Any) -> str:
    parsed = parse_species_plate(plate.get("original_name"))
    if parsed:
        return parsed["tail"]
    label = match_plate_label(plate.get("original_name"), plate_nos)
    identity = parse_plate_identity(label) or parse_plate_identity(_plate_stem(plate.get("original_name")))
    return identity["tail"] if identity else _plate_tail_number(label)


def _plate_is_cell_line(plate: dict[str, Any], want: str) -> bool:
    folded = _folded_cell_name(plate.get("detect_target"))
    if want == "CHOS":
        return folded == "CHOS"
    if want == "293":
        return folded in {"293", "HEK293"}
    return False


def _cell_line_plate(
    header: str,
    group: dict[str, Any],
    plates: list[dict[str, Any]] | None,
    plate_nos: Any,
) -> dict[str, Any] | None:
    want = "CHOS" if header == "CHO-S" else "293" if header == "293" else ""
    if not want:
        return None
    pool: list[dict[str, Any]] = []
    seen: set[int] = set()
    for plate in [*(group.get("plates") or []), *(plates or [])]:
        if not isinstance(plate, dict) or id(plate) in seen or not _plate_is_cell_line(plate, want):
            continue
        seen.add(id(plate))
        pool.append(plate)
    if not pool:
        return None
    parsed = group.get("parsed") or {}
    tail = _cell_text(parsed.get("tail") or _plate_tail_number(group.get("label")))
    same_tail = [plate for plate in pool if _plate_tail_of(plate, plate_nos) == tail]
    if same_tail:
        return same_tail[0]
    return pool[0] if len(pool) == 1 else None


def _column_sources(
    headers: list[str],
    group: dict[str, Any],
    plates: list[dict[str, Any]] | None = None,
    plate_nos: Any = None,
) -> list[Any]:
    if not headers:
        return list(group.get("plates") or [])
    if not group.get("parsed"):
        group_plates = group.get("plates") or [None]
        return [group_plates[0] for _ in headers]
    sources = []
    by_species = group.get("by_species") or {}
    for name in headers:
        letter = str(name or "")[:1].lower()
        species = _FACS_LETTER_KEYS.get(letter)
        if species:
            sources.append(by_species.get(species))
        else:
            sources.append(_cell_line_plate(name, group, plates, plate_nos))
    return sources


def _group_species_plates(plates: list[dict[str, Any]] | None, plate_nos: Any) -> list[dict[str, Any]]:
    listed = [plate if isinstance(plate, dict) else {} for plate in (plates or [])]
    sheet_plates = [plate for plate in listed if not facs_cell_header(plate.get("detect_target"))]
    source = sheet_plates or listed
    groups: list[dict[str, Any]] = []
    index_by_key: dict[str, dict[str, Any]] = {}
    for index, item in enumerate(source):
        parsed = parse_species_plate(item.get("original_name"))
        key = f"{parsed['prefix'].lower()}::{parsed['tail']}" if parsed else f"solo:{index}"
        group = index_by_key.get(key)
        if group is None:
            group = {"key": key, "index": index, "parsed": parsed, "plates": [], "by_species": {}}
            index_by_key[key] = group
            groups.append(group)
        group["plates"].append(item)
        if parsed and parsed["species"] not in group["by_species"]:
            group["by_species"][parsed["species"]] = item
    known = _plate_list(plate_nos)
    for group in groups:
        parsed = group.get("parsed")
        if parsed:
            group["label"] = match_merged_plate_label(
                parsed["prefix"],
                parsed["tail"],
                known,
                [plate.get("original_name") for plate in group["plates"]],
            )
        else:
            first = group["plates"][0] if group["plates"] else {}
            group["label"] = match_plate_label(first.get("original_name"), known)
    groups.sort(key=lambda group: (
        known.index(group["label"]) if group["label"] in known else len(known),
        group["index"],
    ))
    return groups


def detection_result_book(
    *,
    plates: list[dict[str, Any]] | None,
    plate_nos: Any,
    controls: list[dict[str, Any]] | None,
    threshold: float,
    target: Any,
) -> dict[str, Any]:
    headers = facs_species_headers(controls, plates)
    used: set[str] = set()
    groups = _group_species_plates(plates, plate_nos)
    sheets = []
    for group in groups:
        sheets.append({
            "name": excel_sheet_name(group["label"], used),
            "rows": detection_well_rows(
                group["label"],
                None,
                threshold,
                headers,
                None,
                ...,
                _column_sources(headers, group, plates, plate_nos),
            ),
        })
    days = sorted(
        day
        for group in groups
        for plate in group["plates"]
        if (day := _upload_day_key(plate.get("created_at")))
    )
    return {
        "filename": detection_export_filename(
            days[0] if days else "",
            target,
            [_plate_tail_number(group["label"]) for group in groups],
        ),
        "sheets": sheets,
        "summary_name": excel_sheet_name(SUMMARY_SHEET, used),
    }


def _is_cho_s_header(name: Any) -> bool:
    text = _cell_text(name)
    if not text:
        return False
    folded = re.sub(r"[\s_\-]", "", text).upper()
    return folded == "CHOS" or "CHO-S" in text.upper()


def collect_positive_rows(sheets: list[dict[str, Any]]) -> list[list[str]]:
    """各板里任一种属是勾才收。有 CHO-S 列时这一列必须是叉。"""
    if not sheets:
        return [["编号"]]
    headers = list(sheets[0].get("rows", [["编号"]])[0] or ["编号"])
    cho_idx = [index for index, name in enumerate(headers) if index > 0 and _is_cho_s_header(name)]
    cell_idx = [
        index
        for index, name in enumerate(headers)
        if index > 0 and (_is_cho_s_header(name) or facs_cell_header(name) == "293")
    ]
    species_idx = [index for index in range(1, len(headers)) if index not in cell_idx]
    collected = [headers]
    for sheet in sheets:
        rows = sheet.get("rows") or []
        for row in rows[1:]:
            if not isinstance(row, list):
                continue
            if not any(index < len(row) and row[index] == POSITIVE_MARK for index in species_idx):
                continue
            if cho_idx and not all(index < len(row) and row[index] == NEGATIVE_MARK for index in cho_idx):
                continue
            collected.append(list(row))
    return collected


def workbook_bytes(book: dict[str, Any]) -> bytes:
    workbook = Workbook()
    first = True
    sheets = [*(book.get("sheets") or []), {
        "name": book.get("summary_name") or SUMMARY_SHEET,
        "rows": collect_positive_rows(book.get("sheets") or []),
    }]
    for sheet in sheets:
        worksheet = workbook.active if first else workbook.create_sheet()
        first = False
        worksheet.title = str(sheet.get("name") or "板")[:31]
        for row in sheet.get("rows") or []:
            worksheet.append(list(row))
    buffer = io.BytesIO()
    workbook.save(buffer)
    return buffer.getvalue()


def plate_pair_key(name: Any) -> str:
    stripped = re.sub(r"^(?:可视化图_|热图_)", "", _cell_text(name))
    dot = stripped.rfind(".")
    return (stripped[:dot] if dot > 0 else stripped).strip()


def _is_image_name(name: Any) -> bool:
    return Path(_cell_text(name)).suffix.lower() in _IMAGE_SUFFIXES


def _is_facs_control(heat: dict[str, Any], images: list[dict[str, Any]]) -> bool:
    if "对照板" in _cell_text(heat.get("original_name")):
        return True
    key = plate_pair_key(heat.get("original_name"))
    if not key:
        return False
    for image in images:
        if plate_pair_key(image.get("original_name")) == key and "对照板" in _cell_text(image.get("original_name")):
            return True
    return False


def _product_images(db: Session, order: MolecularDetectionOrder) -> list[dict[str, Any]]:
    rows = db.scalars(
        select(MolecularDetectionFile).where(MolecularDetectionFile.order_id == order.id).order_by(MolecularDetectionFile.id)
    ).all()
    images = []
    for row in rows:
        if row.file_kind == RESULT_XLSX_KIND:
            continue
        if not is_product_upload(order.detection_order_id, row.storage_path, row.original_name):
            continue
        if _is_image_name(row.original_name):
            images.append({"original_name": row.original_name})
    return images


def build_handoff_book(db: Session, order: MolecularDetectionOrder) -> dict[str, Any] | None:
    detail = get_product(db, order.id)
    images = _product_images(db, order)
    heats = [item for item in (detail.get("facs_reads") or []) if isinstance(item, dict)]
    control = next((item for item in heats if _is_facs_control(item, images)), None)
    plates = [item for item in heats if item is not control]
    if not plates:
        return None
    controls = [
        {"name": row.name}
        for row in db.scalars(
            select(MolecularDetectionControl)
            .where(MolecularDetectionControl.order_id == order.id)
            .order_by(MolecularDetectionControl.sort_no, MolecularDetectionControl.id)
        )
    ]
    return detection_result_book(
        plates=[{
            "original_name": plate.get("original_name"),
            "matrix": plate.get("matrix"),
            "created_at": plate.get("created_at"),
            "positive_overrides": plate.get("positive_overrides"),
            "positive": plate.get("positive") if isinstance(plate.get("positive"), list) else None,
            "detect_target": plate.get("detect_target"),
        } for plate in plates],
        plate_nos=order.plate_nos if isinstance(order.plate_nos, list) else [],
        controls=controls,
        threshold=FACS_POSITIVE_THRESHOLD,
        target=order.target_name,
    )


def attach_handoff_result(db: Session, order_id: int, uploaded_by: str | None = None) -> dict[str, Any] | None:
    """交接已经成功后再挂表。没有 FACS 检测板就不写文件。"""
    order = load_order(db, order_id, lock=True)
    book = build_handoff_book(db, order)
    if book is None:
        db.rollback()
        return None
    content = workbook_bytes(book)
    token = secrets.token_hex(8)
    relative = f"detection_synthesis/{order.detection_order_id}/product/{token}.xlsx"
    storage_path = f"/{relative}"
    path = _full_path(storage_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(content)
    try:
        db.add(MolecularDetectionFile(
            order_id=order.id,
            file_kind=RESULT_XLSX_KIND,
            original_name=book["filename"],
            storage_path=storage_path,
            mime_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            byte_size=len(content),
            uploaded_by=(uploaded_by or "").strip() or None,
        ))
        db.commit()
    except Exception:
        db.rollback()
        path.unlink(missing_ok=True)
        raise
    try_sync_order_to_shared(db, order.id)
    return {"filename": book["filename"], "storage_path": storage_path}


def try_attach_handoff_result(db: Session, order_id: int, uploaded_by: str | None = None) -> None:
    try:
        attach_handoff_result(db, order_id, uploaded_by)
    except Exception:
        logger.exception("检测结果excel生成失败 order_id=%s", order_id)
        db.rollback()
