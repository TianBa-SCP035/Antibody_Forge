"""阻断实验：方案选了测阻断，并且选鼠确定后才进列表。板位写小鼠ID，结论挂在原工单上。"""

import re
from dataclasses import replace
from typing import Any

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from core.errors import NotFoundError
from models.immunology import (
    SerumBlockingAntigen,
    SerumBlockingConclusion,
    SerumBlockingPc,
    SerumBlockingSecondary,
    SerumImmMouse,
    SerumImmProject,
    SerumTiterOrder,
)
from utils.filter_values import catalog_names_for_pairs, recorded_target_search, target_select_options
from utils.header_filters import header_column_values, target_value_items

_LEGACY_SEX_PREFIX = re.compile(r"^[FM]：(.+)$")
_LEGACY_SPLIT = re.compile(r"[，\n]+")
_DILUTIONS = ("1:10倍", "1:50倍", "1:250倍")
_MAX_CONCLUSION_ROWS = 100
_MAX_BLOCKING_PLATES = 30
_MAX_PLATE_FILES = 50
_TEXT_LIMIT = 128
_SAMPLE_COUNT = 24


def blocking_plate(sample_ids: list[str] | None = None) -> dict[str, Any]:
    """8 行 12 列。前三组是样本位，按小鼠ID顺序填写，空位留空。最右三列是对照。"""
    names = [str(item).strip() for item in (sample_ids or []) if str(item or "").strip()]
    slots = [names[index] if index < len(names) else "" for index in range(_SAMPLE_COUNT)]
    columns = [{"dilution": dilution} for _group in range(4) for dilution in _DILUTIONS]
    rows = []
    for row_index in range(8):
        wells: list[dict[str, str]] = []
        for group in range(3):
            name = slots[group * 8 + row_index]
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
    ordered.sort(key=mouse_id_sort_key)
    return ordered


def mouse_id_sort_key(value: str) -> tuple:
    """小鼠ID从小到大：数字按数值比，A2 在 A10 前，空号排最后。"""
    text = str(value or "").strip().casefold()
    if not text:
        return ((2, 0),)
    parts: list[tuple[int, int | str]] = []
    for part in re.split(r"(\d+)", text):
        if not part:
            continue
        if part.isdigit():
            parts.append((0, int(part)))
        else:
            parts.append((1, part))
    return tuple(parts)


def delete_blocking_conclusions(db: Session, titer_order_id: str) -> None:
    titer_order_id = str(titer_order_id or "").strip()
    if not titer_order_id:
        return
    rows = db.scalars(
        select(SerumBlockingConclusion).where(SerumBlockingConclusion.titer_order_id == titer_order_id)
    ).all()
    for row in rows:
        db.delete(row)


def delete_blocking_records(db: Session, titer_order_id: str) -> None:
    titer_order_id = str(titer_order_id or "").strip()
    if not titer_order_id:
        return
    delete_blocking_conclusions(db, titer_order_id)
    for model in (SerumBlockingAntigen, SerumBlockingPc, SerumBlockingSecondary):
        owned = db.scalars(select(model).where(model.titer_order_id == titer_order_id)).all()
        for row in owned:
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


def _measures_blocking(project: SerumImmProject | None) -> bool:
    return str(getattr(project, "measure_blocking", "") or "").strip() == "是"


def _sample_ids(order: SerumTiterOrder) -> list[str] | None:
    raw = order.blocking_sample_ids
    if not isinstance(raw, list):
        return None
    return [str(item).strip() for item in raw if str(item or "").strip()]


def _in_blocking_list(order: SerumTiterOrder, project: SerumImmProject | None) -> bool:
    if project is None or str(project.project_status or "").strip() == "deleted":
        return False
    if not _measures_blocking(project):
        return False
    return isinstance(order.blocking_sample_ids, list)


def _require_in_list(db: Session, order: SerumTiterOrder) -> SerumImmProject:
    project = _project_for(db, order)
    if not _in_blocking_list(order, project) or project is None:
        raise NotFoundError("这张效价工单不在阻断实验里")
    return project


def set_blocking_flag(db: Session, order: SerumTiterOrder, blocking: bool) -> dict:
    order.blocking = bool(blocking)
    db.commit()
    db.refresh(order)
    return {
        "id": order.id,
        "titer_order_id": order.titer_order_id,
        "blocking": bool(order.blocking),
    }


def _unique_project_ids(db: Session, experiment_ids: list[str]) -> dict[str, int]:
    """实验 ID 正好对上一条未删除免疫项目才返回它的 id。零条或多条不猜。"""
    ids = list(dict.fromkeys(str(value or "").strip() for value in experiment_ids if str(value or "").strip()))
    if not ids:
        return {}
    found: dict[str, list[int]] = {experiment_id: [] for experiment_id in ids}
    rows = db.execute(
        select(SerumImmProject.experiment_id, SerumImmProject.id).where(
            SerumImmProject.experiment_id.in_(ids),
            or_(SerumImmProject.project_status.is_(None), SerumImmProject.project_status != "deleted"),
        )
    ).all()
    for experiment_id, project_id in rows:
        key = str(experiment_id or "").strip()
        if key not in found or project_id is None or project_id in found[key]:
            continue
        found[key].append(project_id)
    return {key: matches[0] for key, matches in found.items() if len(matches) == 1}


def get_blocking_list(db: Session, data: dict[str, Any] | None) -> dict:
    from modules.immunology.titer.service import get_titer_order_list

    result = get_titer_order_list(db, data or {}, blocking_only=True)
    linked = _unique_project_ids(db, [item.get("experiment_id") for item in result["items"]])
    for item in result["items"]:
        item["immune_operator_remark"] = ""
        experiment_id = str(item.get("experiment_id") or "").strip()
        project_id = linked.get(experiment_id)
        if project_id is None:
            item.pop("project_id", None)
        else:
            item["project_id"] = project_id
    return result


def _blocking_options(stmt):
    """同列表 blocking_only 的范围，不接受客户端指定范围。"""
    return (
        stmt.select_from(SerumTiterOrder)
        .join(SerumImmProject, SerumImmProject.experiment_id == SerumTiterOrder.experiment_id)
        .where(
            or_(SerumImmProject.project_status.is_(None), SerumImmProject.project_status != "deleted"),
            SerumImmProject.measure_blocking == "是",
            SerumTiterOrder.blocking_sample_ids.is_not(None),
        )
    )


def get_blocking_meta(db: Session) -> dict:
    from modules.immunology.titer.service import HEADER_COLUMNS

    rows = db.execute(_blocking_options(select(
        SerumTiterOrder.titer_owners,
        HEADER_COLUMNS["assay_method"].column,
        SerumTiterOrder.serum_status,
        SerumImmProject.owner,
        SerumTiterOrder.priority,
    )))
    options = {key: set() for key in ("owners", "assay_methods", "serum_statuses", "immune_owners", "priorities")}
    for owners, method, status, owner, priority in rows:
        if isinstance(owners, list):
            options["owners"].update(str(name).strip() for name in owners if name and str(name).strip())
        for key, value in (("assay_methods", method), ("serum_statuses", status), ("immune_owners", owner), ("priorities", priority)):
            if value:
                options[key].add(value)
    return {key: sorted(values) for key, values in options.items()}


def search_blocking_targets(db: Session, keyword: str, limit: int) -> list[dict]:
    pairs = _blocking_options(select(SerumImmProject.target_name, SerumImmProject.target_codes))
    return recorded_target_search(db, pairs, keyword, limit)


def _blocking_target_values(db: Session, scoped, keyword: str) -> list[dict]:
    # 别名和编号也只用阻断范围里的配对，不能从其他项目补入。
    name = SerumImmProject.target_name
    pairs = db.execute(scoped(select(name, SerumImmProject.target_codes).distinct())).all()
    options = target_select_options(pairs, catalog_names_for_pairs(db, pairs))
    counts = db.execute(scoped(select(name, func.count()).group_by(name))).all()
    return target_value_items(options, counts, keyword)


def get_blocking_column_values(db: Session, data: dict[str, Any]) -> dict:
    from modules.immunology.titer import service

    fields = (
        "project_code", "target_name", "mouse_count", "assay_method", "facs_plate_count", "elisa_plate_count",
        "immune_owner", "titer_owners", "test_dates", "serum_status", "priority", "remark",
    )
    columns = {key: service.HEADER_COLUMNS[key] for key in fields}
    columns["target_name"] = replace(columns["target_name"], values=_blocking_target_values)
    field = str(data.get("field") or "").strip()
    blood_clause = service._blood_range_clause(db, data, header_except=field)

    def apply_filters(stmt, scope, key):
        stmt = _blocking_options(stmt)
        if blood_clause is not None:
            stmt = stmt.where(blood_clause)
        return service._apply_titer_order_list_filters(stmt, scope, db=db, header_except=key)

    return header_column_values(db, columns, data, apply_filters, id_column=SerumTiterOrder.id)


def _conclusion_rows(db: Session, titer_order_id: str) -> list[dict]:
    rows = list(db.scalars(
        select(SerumBlockingConclusion)
        .where(SerumBlockingConclusion.titer_order_id == titer_order_id)
        .order_by(SerumBlockingConclusion.sort_order, SerumBlockingConclusion.id)
    ).all())
    rows.sort(key=lambda row: (mouse_id_sort_key(row.mouse_id or ""), row.sort_order or 0, row.id or 0))
    return [row.to_dict() for row in rows]


def assign_blocking_samples(db: Session, order: SerumTiterOrder, mouse_ids: object) -> dict:
    """选鼠确定后按小鼠ID顺序写入样本位，并进入阻断列表。"""
    from modules.immunology.titer.service import TITER_SERUM_STATUS_POST_TEST

    project = _project_for(db, order)
    if not project or str(project.project_status or "").strip() == "deleted":
        raise NotFoundError("这张效价工单不在阻断实验里")
    if not _measures_blocking(project):
        raise ValueError("免疫方案没有选择测阻断实验")
    if str(order.serum_status or "").strip() not in TITER_SERUM_STATUS_POST_TEST:
        raise ValueError("效价还没测完，不能做阻断实验")
    if not isinstance(mouse_ids, list):
        raise ValueError("小鼠ID格式不正确")
    cleaned: list[str] = []
    seen: set[str] = set()
    for item in mouse_ids:
        text = str(item or "").strip()
        if not text or text in seen:
            continue
        if len(text) > _TEXT_LIMIT:
            raise ValueError(f"小鼠ID不能超过 {_TEXT_LIMIT} 字")
        seen.add(text)
        cleaned.append(text)
    if not cleaned:
        raise ValueError("请至少选择一只小鼠")
    if len(cleaned) > _SAMPLE_COUNT:
        raise ValueError(f"阻断样本最多 {_SAMPLE_COUNT} 只")
    cleaned.sort(key=mouse_id_sort_key)
    order.blocking_sample_ids = cleaned
    db.commit()
    db.refresh(order)
    return {
        "id": order.id,
        "titer_order_id": order.titer_order_id,
        "blocking_sample_ids": cleaned,
        "plate": blocking_plate(cleaned),
    }


def _empty_board() -> dict[str, Any]:
    return {"facs": False, "elisa": False, "facs_plates": [], "elisa_plates": []}


def _plate_file_ids(value: object) -> list[int]:
    if not isinstance(value, list):
        return []
    ids: list[int] = []
    for item in value:
        if isinstance(item, bool):
            continue
        try:
            number = int(item)
        except (TypeError, ValueError):
            continue
        if number > 0 and number not in ids:
            ids.append(number)
    return ids


def _read_plates(value: object) -> list[dict[str, list[int]]]:
    if not isinstance(value, list):
        return []
    plates: list[dict[str, list[int]]] = []
    for item in value:
        if not isinstance(item, dict):
            continue
        plates.append({"file_ids": _plate_file_ids(item.get("file_ids"))})
    return plates


def _stored_board(order: SerumTiterOrder) -> dict[str, Any]:
    raw = order.blocking_board if isinstance(order.blocking_board, dict) else None
    if raw is None:
        return _empty_board()
    return {
        "facs": _as_bool(raw.get("facs")),
        "elisa": _as_bool(raw.get("elisa")),
        "facs_plates": _read_plates(raw.get("facs_plates")),
        "elisa_plates": _read_plates(raw.get("elisa_plates")),
    }


def _experiment_files(db: Session, experiment_id: str) -> list[dict]:
    from modules.immunology.titer.service import get_file_list

    return get_file_list(db, experiment_id)


def _board_for_files(board: dict[str, Any], files: list[dict]) -> dict[str, Any]:
    allowed = {int(item["id"]) for item in files if item.get("id") is not None}
    shown = _empty_board()
    shown["facs"] = bool(board.get("facs"))
    shown["elisa"] = bool(board.get("elisa"))
    for key in ("facs_plates", "elisa_plates"):
        shown[key] = [
            {"file_ids": [file_id for file_id in plate["file_ids"] if file_id in allowed]}
            for plate in board.get(key) or []
        ]
    return shown


def _clean_plates(value: object, label: str) -> list[dict[str, list[int]]]:
    if not isinstance(value, list):
        raise ValueError("板选择格式不正确")
    if len(value) > _MAX_BLOCKING_PLATES:
        raise ValueError(f"{label}板最多 {_MAX_BLOCKING_PLATES} 块")
    plates: list[dict[str, list[int]]] = []
    for item in value:
        if not isinstance(item, dict):
            raise ValueError("板选择格式不正确")
        file_ids = _plate_file_ids(item.get("file_ids"))
        if len(file_ids) > _MAX_PLATE_FILES:
            raise ValueError(f"一块板的原始数据最多 {_MAX_PLATE_FILES} 个")
        plates.append({"file_ids": file_ids})
    return plates


def _require_known_files(plates: list[dict[str, list[int]]], allowed: set[int]) -> None:
    for plate in plates:
        unknown = [file_id for file_id in plate["file_ids"] if file_id not in allowed]
        if unknown:
            raise ValueError("原始数据文件不属于这一单")


def save_blocking_board(db: Session, order: SerumTiterOrder, payload: object) -> dict[str, Any]:
    """记下勾了 FACS 还是 ELISA，以及每块板挂了哪些已上传文件。不新建文件，不回填旧单。"""
    _require_in_list(db, order)
    if not isinstance(payload, dict):
        raise ValueError("板选择格式不正确")
    for key in ("facs", "elisa", "facs_plates", "elisa_plates"):
        if key not in payload:
            raise ValueError("板选择格式不正确")
    facs_plates = _clean_plates(payload.get("facs_plates"), "FACS")
    elisa_plates = _clean_plates(payload.get("elisa_plates"), "ELISA")
    files = _experiment_files(db, order.experiment_id)
    allowed = {int(item["id"]) for item in files if item.get("id") is not None}
    _require_known_files(facs_plates, allowed)
    _require_known_files(elisa_plates, allowed)
    order.blocking_board = {
        "facs": _as_bool(payload.get("facs")),
        "elisa": _as_bool(payload.get("elisa")),
        "facs_plates": facs_plates,
        "elisa_plates": elisa_plates,
    }
    db.commit()
    db.refresh(order)
    return _board_for_files(_stored_board(order), files)


def get_blocking_detail(db: Session, order_id: object) -> dict:
    from modules.immunology.titer.service import _enrich_order_rows

    order = _load_order(db, order_id)
    project = _require_in_list(db, order)
    item = _enrich_order_rows(db, [(order, project)])[0]
    item["immune_operator_remark"] = ""
    sample_ids = sorted(_sample_ids(order) or [], key=mouse_id_sort_key)
    files = _experiment_files(db, order.experiment_id)
    return {
        "order": item,
        "plate": blocking_plate(sample_ids),
        "mouse_ids": sample_ids,
        "conclusions": _conclusion_rows(db, order.titer_order_id),
        "materials": blocking_materials(db, order.titer_order_id),
        "board": _board_for_files(_stored_board(order), files),
        "files": files,
    }


def _clean_text(value: object, label: str, limit: int = _TEXT_LIMIT) -> str | None:
    text = str(value or "").strip()
    if len(text) > limit:
        raise ValueError(f"{label}不能超过 {limit} 字")
    return text or None


def _as_bool(value: object) -> bool:
    if isinstance(value, str):
        return value.strip().lower() in {"1", "true", "yes"}
    return bool(value)


def save_blocking_conclusions(db: Session, order: SerumTiterOrder, rows: object) -> list[dict]:
    _require_in_list(db, order)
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
    cleaned.sort(key=lambda item: mouse_id_sort_key(item[0] or ""))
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


_MATERIAL_TABLES = (
    (
        "antigens",
        SerumBlockingAntigen,
        (
            ("material_name", "抗原/细胞", 255),
            ("batch_no", "批次", 128),
            ("passage", "代次", 64),
            ("catalog_no", "货号", 128),
            ("lot_no", "批号", 128),
            ("amount", "使用量", 128),
            ("vendor", "厂家", 128),
        ),
    ),
    (
        "pcs",
        SerumBlockingPc,
        (
            ("pc_info", "PC信息", 255),
            ("batch_no", "批次", 128),
            ("source", "来源", 128),
        ),
    ),
    (
        "secondaries",
        SerumBlockingSecondary,
        (
            ("antibody_name", "二抗", 255),
            ("catalog_no", "货号", 128),
            ("dilution", "稀释倍比", 128),
        ),
    ),
)


def _material_rows(db: Session, model: type, titer_order_id: str) -> list[dict]:
    rows = db.scalars(
        select(model)
        .where(model.titer_order_id == titer_order_id)
        .order_by(model.sort_order, model.id)
    ).all()
    return [row.to_dict() for row in rows]


def blocking_materials(db: Session, titer_order_id: str) -> dict[str, list[dict]]:
    return {
        key: _material_rows(db, model, titer_order_id)
        for key, model, _fields in _MATERIAL_TABLES
    }


def save_blocking_materials(db: Session, order: SerumTiterOrder, payload: object) -> dict[str, list[dict]]:
    _require_in_list(db, order)
    if not isinstance(payload, dict):
        raise ValueError("实验材料格式不正确")
    saved: dict[str, list] = {}
    for key, model, fields in _MATERIAL_TABLES:
        rows = payload.get(key)
        if not isinstance(rows, list):
            raise ValueError("实验材料格式不正确")
        if len(rows) > _MAX_CONCLUSION_ROWS:
            raise ValueError(f"实验材料最多 {_MAX_CONCLUSION_ROWS} 行")
        cleaned_rows = []
        for row in rows:
            if not isinstance(row, dict):
                raise ValueError("实验材料格式不正确")
            cleaned_rows.append({
                name: _clean_text(row.get(name), label, limit)
                for name, label, limit in fields
            })
        owned = db.scalars(select(model).where(model.titer_order_id == order.titer_order_id)).all()
        for item in owned:
            db.delete(item)
        db.flush()
        created = []
        for index, values in enumerate(cleaned_rows):
            item = model(titer_order_id=order.titer_order_id, sort_order=index, **values)
            db.add(item)
            created.append(item)
        saved[key] = created
    db.commit()
    for items in saved.values():
        for item in items:
            db.refresh(item)
    return {key: [item.to_dict() for item in items] for key, items in saved.items()}
