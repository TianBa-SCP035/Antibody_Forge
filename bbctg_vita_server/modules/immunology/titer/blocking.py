"""阻断实验：勾选效价工单后进入列表，板位只展示名称，结论挂在原工单上。"""

import re
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from core.errors import NotFoundError
from models.immunology import SerumBlockingConclusion, SerumImmMouse, SerumImmProject, SerumTiterOrder

_LEGACY_SEX_PREFIX = re.compile(r"^[FM]：(.+)$")
_LEGACY_SPLIT = re.compile(r"[，\n]+")
_DILUTIONS = ("1:10倍", "1:50倍", "1:250倍")
_MAX_CONCLUSION_ROWS = 100
_TEXT_LIMIT = 128


def blocking_plate() -> dict[str, Any]:
    """8 行 12 列。前三组是样本 1–24，最右三列是对照，不补样本 25。"""
    columns = [{"dilution": dilution} for _group in range(4) for dilution in _DILUTIONS]
    rows = []
    for row_index in range(8):
        wells: list[dict[str, str]] = []
        for group in range(3):
            name = f"样本{group * 8 + row_index + 1}"
            wells.extend({"name": name, "dilution": dilution} for dilution in _DILUTIONS)
        if row_index < 5:
            wells.extend({"name": "", "dilution": dilution} for dilution in _DILUTIONS)
        elif row_index == 5:
            wells.extend({"name": "无关血清", "dilution": dilution} for dilution in _DILUTIONS)
        elif row_index == 6:
            wells.extend({"name": "PC", "dilution": dilution} for dilution in _DILUTIONS)
        else:
            for name, dilution in zip(("NC单加配体", "NC单加二抗", "NC什么都不加"), _DILUTIONS):
                wells.append({"name": name, "dilution": dilution})
        rows.append({"label": str(row_index + 1), "wells": wells})
    return {"columns": columns, "rows": rows}


def _mouse_numbers(group: SerumImmMouse) -> list[str]:
    registry = group.mouse_registry if isinstance(group.mouse_registry, dict) else {}
    mice = registry.get("mice")
    if isinstance(mice, list) and mice:
        numbers = []
        for mouse in mice:
            if not isinstance(mouse, dict):
                continue
            number = str(mouse.get("no") or "").strip()
            if number:
                numbers.append(number)
        return numbers
    text = str(group.mouse_no_list or "").strip()
    numbers: list[str] = []
    for part in _LEGACY_SPLIT.split(text):
        part = part.strip()
        if not part:
            continue
        matched = _LEGACY_SEX_PREFIX.match(part)
        body = matched.group(1) if matched else part
        numbers.extend(token.strip() for token in body.split("、") if token.strip())
    return numbers


def project_mouse_ids(db: Session, experiment_id: str) -> list[str]:
    """只取免疫项目里已经记下的鼠号。区间号保持原样，不拆成多只。"""
    experiment_id = str(experiment_id or "").strip()
    if not experiment_id:
        return []
    seen: set[str] = set()
    ordered: list[str] = []
    groups = db.scalars(
        select(SerumImmMouse)
        .where(SerumImmMouse.experiment_id == experiment_id)
        .order_by(SerumImmMouse.id)
    ).all()
    for group in groups:
        for number in _mouse_numbers(group):
            if number in seen:
                continue
            seen.add(number)
            ordered.append(number)
    return ordered


def delete_blocking_conclusions(db: Session, titer_order_id: str) -> None:
    titer_order_id = str(titer_order_id or "").strip()
    if not titer_order_id:
        return
    rows = db.scalars(
        select(SerumBlockingConclusion).where(SerumBlockingConclusion.titer_order_id == titer_order_id)
    ).all()
    for row in rows:
        db.delete(row)


def _load_order(db: Session, order_id: object) -> SerumTiterOrder:
    if order_id is None or str(order_id).strip() == "":
        raise ValueError("缺少工单 ID")
    order = db.get(SerumTiterOrder, int(order_id))
    if not order:
        raise NotFoundError("效价工单不存在")
    return order


def _project_for(db: Session, order: SerumTiterOrder) -> SerumImmProject | None:
    return db.scalar(select(SerumImmProject).where(SerumImmProject.experiment_id == order.experiment_id))


def set_blocking_flag(db: Session, order: SerumTiterOrder, blocking: bool) -> dict:
    order.blocking = bool(blocking)
    db.commit()
    db.refresh(order)
    return {
        "id": order.id,
        "titer_order_id": order.titer_order_id,
        "blocking": bool(order.blocking),
    }


def get_blocking_list(db: Session, data: dict[str, Any] | None) -> dict:
    from modules.immunology.titer.service import get_titer_order_list

    result = get_titer_order_list(db, data or {}, blocking_only=True)
    for item in result["items"]:
        item["immune_operator_remark"] = ""
    return result


def _conclusion_rows(db: Session, titer_order_id: str) -> list[dict]:
    rows = db.scalars(
        select(SerumBlockingConclusion)
        .where(SerumBlockingConclusion.titer_order_id == titer_order_id)
        .order_by(SerumBlockingConclusion.sort_order, SerumBlockingConclusion.id)
    ).all()
    return [row.to_dict() for row in rows]


def get_blocking_detail(db: Session, order_id: object) -> dict:
    from modules.immunology.titer.service import _enrich_order_rows

    order = _load_order(db, order_id)
    if not order.blocking:
        raise NotFoundError("这张效价工单不在阻断实验里")
    project = _project_for(db, order)
    if not project or project.project_status == "deleted":
        raise NotFoundError("这张效价工单不在阻断实验里")
    item = _enrich_order_rows(db, [(order, project)])[0]
    item["immune_operator_remark"] = ""
    return {
        "order": item,
        "plate": blocking_plate(),
        "mouse_ids": project_mouse_ids(db, order.experiment_id),
        "conclusions": _conclusion_rows(db, order.titer_order_id),
    }


def _clean_text(value: object, label: str) -> str | None:
    text = str(value or "").strip()
    if len(text) > _TEXT_LIMIT:
        raise ValueError(f"{label}不能超过 {_TEXT_LIMIT} 字")
    return text or None


def _as_bool(value: object) -> bool:
    if isinstance(value, str):
        return value.strip().lower() in {"1", "true", "yes"}
    return bool(value)


def save_blocking_conclusions(db: Session, order: SerumTiterOrder, rows: object) -> list[dict]:
    if not order.blocking:
        raise NotFoundError("这张效价工单不在阻断实验里")
    if not isinstance(rows, list):
        raise ValueError("结论格式不正确")
    if len(rows) > _MAX_CONCLUSION_ROWS:
        raise ValueError(f"结论最多 {_MAX_CONCLUSION_ROWS} 行")
    cleaned: list[tuple[str | None, str | None, bool]] = []
    for row in rows:
        if not isinstance(row, dict):
            raise ValueError("结论格式不正确")
        cleaned.append((
            _clean_text(row.get("mouse_id"), "小鼠ID"),
            _clean_text(row.get("concentration"), "阻断浓度"),
            _as_bool(row.get("judged")),
        ))
    delete_blocking_conclusions(db, order.titer_order_id)
    db.flush()
    saved: list[SerumBlockingConclusion] = []
    for index, (mouse_id, concentration, judged) in enumerate(cleaned):
        item = SerumBlockingConclusion(
            titer_order_id=order.titer_order_id,
            sort_order=index,
            mouse_id=mouse_id,
            concentration=concentration,
            judged=judged,
        )
        db.add(item)
        saved.append(item)
    db.commit()
    for item in saved:
        db.refresh(item)
    return [item.to_dict() for item in saved]
