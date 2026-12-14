"""引物板：固定 8 行 A-H、12 列 1-12。孔上的引物必须是引物库里已有的名称。

批量上传按整张表校验，孔名、板名或引物名有问题一律不写。
"""

from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from core.errors import NotFoundError
from models.molecular_cell import (
    MolecularPrimerIndexCatalog as Primer,
    MolecularPrimerPlate as Plate,
    MolecularPrimerPlateWell as Well,
)

PLATE_ROWS = tuple("ABCDEFGH")
PLATE_COLS = tuple(range(1, 13))
WELL_LABELS = tuple(f"{row}{col}" for row in PLATE_ROWS for col in PLATE_COLS)
PLATE_NAME_MAX = 64
MAX_IMPORT_PLATES = 100
MAX_IMPORT_ROWS = 1000
MAX_IMPORT_COLS = 500
MISSING_PLATE = "引物板不存在"
NAME_TAKEN = "板名已存在"
PRIMER_ON_PLATE = "这条引物已放在引物板上，可以停用，不能删除"


def plate_primer_ids(db: Session, ids: list[int]) -> set[int]:
    if not ids:
        return set()
    found = db.scalars(select(Well.primer_id).where(Well.primer_id.in_(ids))).all()
    return {int(value) for value in found if value}


def list_plates(db: Session) -> dict[str, Any]:
    plates = db.scalars(select(Plate).order_by(Plate.name, Plate.id)).all()
    counts = dict(
        db.execute(select(Well.plate_id, func.count()).group_by(Well.plate_id)).all()
    )
    return {
        "items": [
            {
                "id": int(plate.id),
                "name": plate.name,
                "filled": int(counts.get(plate.id, 0)),
            }
            for plate in plates
        ]
    }


def get_plate(db: Session, plate_id: int) -> dict[str, Any]:
    plate = db.get(Plate, int(plate_id))
    if plate is None:
        raise NotFoundError(MISSING_PLATE)
    linked = db.execute(
        select(Well.row_label, Well.col_no, Well.primer_id, Primer.name)
        .join(Primer, Primer.id == Well.primer_id)
        .where(Well.plate_id == plate.id)
    ).all()
    by_pos = {
        (row_label, int(col_no)): (int(primer_id), name)
        for row_label, col_no, primer_id, name in linked
    }
    wells = []
    for row in PLATE_ROWS:
        for col in PLATE_COLS:
            primer_id, name = by_pos.get((row, col), (None, None))
            wells.append({
                "row": row,
                "col": col,
                "primer_id": primer_id,
                "primer_name": name,
            })
    return {"id": int(plate.id), "name": plate.name, "wells": wells}


def save_plate(db: Session, data: dict[str, Any]) -> dict[str, Any]:
    name = _clean_name(data.get("name"))
    plate_id = data.get("id")
    if plate_id:
        plate = db.get(Plate, int(plate_id))
        if plate is None:
            raise NotFoundError(MISSING_PLATE)
        if _name_taken(db, name, plate.id):
            raise ValueError(NAME_TAKEN)
        plate.name = name
    else:
        if _name_taken(db, name):
            raise ValueError(NAME_TAKEN)
        plate = Plate(name=name)
        db.add(plate)
    db.commit()
    db.refresh(plate)
    return {"id": int(plate.id), "name": plate.name}


def delete_plate(db: Session, plate_id: int) -> dict[str, int]:
    plate = db.get(Plate, int(plate_id))
    if plate is None:
        raise NotFoundError(MISSING_PLATE)
    for well in db.scalars(select(Well).where(Well.plate_id == plate.id)).all():
        db.delete(well)
    db.delete(plate)
    db.commit()
    return {"id": int(plate_id)}


def set_wells(db: Session, plate_id: int, wells: list[dict[str, Any]]) -> dict[str, Any]:
    plate = db.get(Plate, int(plate_id))
    if plate is None:
        raise NotFoundError(MISSING_PLATE)
    if len(wells) > len(PLATE_ROWS) * len(PLATE_COLS):
        raise ValueError("一次最多改 96 个孔")
    parsed: list[tuple[str, int, int | None]] = []
    for item in wells:
        label, number = _position(item.get("row"), item.get("col"))
        name = str(item.get("primer_name") or "").strip()
        primer_id = None
        if name:
            primer = db.scalar(select(Primer).where(Primer.name == name))
            if primer is None:
                raise ValueError(f"引物库里没有「{name}」")
            primer_id = int(primer.id)
        parsed.append((label, number, primer_id))
    existing = {
        (row.row_label, int(row.col_no)): row
        for row in db.scalars(select(Well).where(Well.plate_id == plate.id)).all()
    }
    for label, number, primer_id in parsed:
        current = existing.get((label, number))
        if primer_id is None:
            if current is not None:
                db.delete(current)
                existing.pop((label, number), None)
            continue
        if current is None:
            current = Well(
                plate_id=plate.id,
                row_label=label,
                col_no=number,
                primer_id=primer_id,
            )
            db.add(current)
            existing[(label, number)] = current
        else:
            current.primer_id = primer_id
    db.commit()
    return get_plate(db, plate.id)


def import_plate_sheet(db: Session, rows: list[list[Any]]) -> dict[str, Any]:
    """按模板整表新建或覆盖。校验失败时不新建、不改已有板。"""
    parsed = _parse_import_rows(rows)
    width = max((len(row) for row in parsed), default=0)
    if width > MAX_IMPORT_COLS:
        raise ValueError("表格列数太多。整张表没有写入。")
    while len(parsed) > 1 and _row_blank(parsed[-1]):
        parsed.pop()
    raw_labels = [_at(row, 0) for row in parsed[1:]]
    layout_error = _well_layout_error(raw_labels)
    if layout_error:
        raise ValueError(layout_error)

    specs: list[tuple[str, list[str]]] = []
    seen: set[str] = set()
    duplicated: list[str] = []
    for col in range(1, width):
        header = _at(parsed[0], col)
        values = [_at(row, col) for row in parsed[1:]]
        if not header and not any(values):
            continue
        if not header:
            raise ValueError(
                f"第 {col + 1} 列有引物名，但第 1 行没有板名。整张表没有写入。"
            )
        try:
            name = _clean_name(header)
        except ValueError as exc:
            raise ValueError(f"{exc}。整张表没有写入。") from exc
        if name in seen:
            if name not in duplicated:
                duplicated.append(name)
        else:
            seen.add(name)
        specs.append((name, values))
    if duplicated:
        raise ValueError(f"板名重复：{'、'.join(duplicated)}。整张表没有写入。")
    if not specs:
        raise ValueError("表里没有板名。第 1 行从第 2 列起填写板名。整张表没有写入。")
    if len(specs) > MAX_IMPORT_PLATES:
        raise ValueError(f"一次最多上传 {MAX_IMPORT_PLATES} 块板。整张表没有写入。")

    resolved = _resolve_import_primers(db, specs)
    names = [name for name, _ids in resolved]
    stored = {
        plate.name: plate
        for plate in db.scalars(select(Plate).where(Plate.name.in_(names))).all()
    }
    targets: list[tuple[str, Plate | None, list[int | None]]] = []
    taken: dict[int, str] = {}
    for name, primer_ids in resolved:
        plate = stored.get(name)
        if plate is None:
            plate = db.scalar(select(Plate).where(Plate.name == name))
        if plate is not None:
            previous = taken.get(int(plate.id))
            if previous is not None:
                raise ValueError(f"板名重复：{previous}、{name}。整张表没有写入。")
            taken[int(plate.id)] = name
        targets.append((name, plate, primer_ids))

    created = 0
    updated = 0
    items: list[dict[str, Any]] = []
    try:
        for name, plate, primer_ids in targets:
            if plate is None:
                plate = Plate(name=name)
                db.add(plate)
                db.flush()
                created += 1
            else:
                updated += 1
            _apply_imported_wells(db, plate, primer_ids)
            items.append({"id": int(plate.id), "name": plate.name})
        db.commit()
    except Exception:
        db.rollback()
        raise
    return {"created": created, "updated": updated, "items": items}


def _clean_name(value: Any) -> str:
    name = str(value or "").strip()
    if not name:
        raise ValueError("请填写板名")
    if len(name) > PLATE_NAME_MAX:
        raise ValueError("板名最多 64 个字符")
    return name


def _name_taken(db: Session, name: str, plate_id: int | None = None) -> bool:
    stmt = select(Plate.id).where(Plate.name == name)
    if plate_id is not None:
        stmt = stmt.where(Plate.id != plate_id)
    return db.scalar(stmt) is not None


def _position(row: Any, col: Any) -> tuple[str, int]:
    label = str(row or "").strip().upper()
    if label not in PLATE_ROWS:
        raise ValueError("引物板只有 A 到 H 行")
    try:
        number = int(col)
    except (TypeError, ValueError) as exc:
        raise ValueError("引物板只有 1 到 12 列") from exc
    if number not in PLATE_COLS:
        raise ValueError("引物板只有 1 到 12 列")
    return label, number


def _parse_import_rows(rows: list[list[Any]]) -> list[list[str]]:
    if not rows:
        raise ValueError("表里没有内容。整张表没有写入。")
    if len(rows) > MAX_IMPORT_ROWS:
        raise ValueError("孔名行数不对。模板从第 2 行起是 A1 到 H12，共 96 行。整张表没有写入。")
    parsed: list[list[str]] = []
    for row in rows:
        if not isinstance(row, (list, tuple)):
            raise ValueError("表格内容无法识别。整张表没有写入。")
        parsed.append([_cell_text(cell) for cell in row])
    return parsed


def _cell_text(value: Any) -> str:
    if value is None or value is False:
        return ""
    if value is True:
        return "TRUE"
    if isinstance(value, float):
        if value.is_integer():
            return str(int(value))
        return str(value).strip()
    if isinstance(value, int):
        return str(value)
    return str(value).strip()


def _row_blank(row: list[str]) -> bool:
    return not any(row)


def _at(row: list[str], index: int) -> str:
    if index < 0 or index >= len(row):
        return ""
    return row[index]


def _well_layout_error(raw_labels: list[str]) -> str | None:
    labels = [item.upper() for item in raw_labels]
    if labels == list(WELL_LABELS):
        return None
    details = [
        "孔名必须从第 2 行起按 A1、A2…A12、B1…H12 共 96 行往下排，整张表没有写入。",
        f"现在是 {len(labels)} 行。",
    ]
    found = set(labels)
    missing = [well for well in WELL_LABELS if well not in found]
    if missing:
        if len(missing) > 6:
            sample = "、".join(missing[:4])
            details.append(f"缺了 {len(missing)} 个孔，例如 {sample}。")
        else:
            details.append(f"缺了 {'、'.join(missing)}。")
    counts: dict[str, int] = {}
    extras: list[str] = []
    for item in labels:
        counts[item] = counts.get(item, 0) + 1
        if item not in WELL_LABELS:
            shown = item or "空"
            if shown not in extras:
                extras.append(shown)
    repeated = [well for well in WELL_LABELS if counts.get(well, 0) > 1]
    if repeated:
        details.append(f"重复的孔名：{'、'.join(repeated[:6])}。")
    if extras:
        details.append(f"多了 {'、'.join(extras[:6])}。")
    if len(labels) > len(WELL_LABELS):
        details.append(f"多出 {len(labels) - len(WELL_LABELS)} 行。")
    mismatches: list[str] = []
    for index, label in enumerate(labels[: len(WELL_LABELS)]):
        if label == WELL_LABELS[index]:
            continue
        shown = raw_labels[index] or "空"
        mismatches.append(f"第 {index + 2} 行应为 {WELL_LABELS[index]}，实际是「{shown}」")
        if len(mismatches) == 3:
            break
    if mismatches:
        details.append(f"{'；'.join(mismatches)}。")
    return "".join(details)


def _resolve_import_primers(
    db: Session,
    specs: list[tuple[str, list[str]]],
) -> list[tuple[str, list[int | None]]]:
    needed = sorted({value for _name, values in specs for value in values if value})
    found: dict[str, int] = {}
    if needed:
        rows = db.execute(select(Primer.id, Primer.name).where(Primer.name.in_(needed))).all()
        found = {name: int(primer_id) for primer_id, name in rows}
    missing: list[str] = []
    resolved: list[tuple[str, list[int | None]]] = []
    for name, values in specs:
        primer_ids: list[int | None] = []
        for label, value in zip(WELL_LABELS, values, strict=True):
            if not value:
                primer_ids.append(None)
                continue
            primer_id = found.get(value)
            if primer_id is None:
                primer_id = db.scalar(select(Primer.id).where(Primer.name == value))
                if primer_id is not None:
                    primer_id = int(primer_id)
                    found[value] = primer_id
            if primer_id is None:
                shown = value if len(value) <= 40 else f"{value[:40]}…"
                missing.append(f"{name} 的 {label}「{shown}」")
                primer_ids.append(None)
                continue
            primer_ids.append(primer_id)
        resolved.append((name, primer_ids))
    if missing:
        sample = "、".join(missing[:12])
        tail = f"等共 {len(missing)} 处" if len(missing) > 12 else ""
        raise ValueError(f"引物库里没有这些名字，整张表没有写入：{sample}{tail}。")
    return resolved


def _apply_imported_wells(db: Session, plate: Plate, primer_ids: list[int | None]) -> None:
    existing = {
        (row.row_label, int(row.col_no)): row
        for row in db.scalars(select(Well).where(Well.plate_id == plate.id)).all()
    }
    index = 0
    for row_label in PLATE_ROWS:
        for col in PLATE_COLS:
            primer_id = primer_ids[index]
            index += 1
            current = existing.get((row_label, col))
            if primer_id is None:
                if current is not None:
                    db.delete(current)
                continue
            if current is None:
                db.add(Well(
                    plate_id=plate.id,
                    row_label=row_label,
                    col_no=col,
                    primer_id=primer_id,
                ))
                continue
            if int(current.primer_id) != int(primer_id):
                current.primer_id = primer_id
