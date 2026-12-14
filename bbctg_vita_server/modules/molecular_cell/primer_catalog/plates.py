"""引物板：固定 8 行 A-H、12 列 1-12。孔上的引物必须是引物库里已有的名称。"""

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
PLATE_NAME_MAX = 64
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
