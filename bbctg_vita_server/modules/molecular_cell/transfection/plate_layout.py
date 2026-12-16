"""质粒转染版布局。

完全一致：上传蛋白名和原单已合成孔的样品名，都先去掉首尾空白，再去掉末尾
一处 _h1$0，集合相等才沿用上清孔位。孔上仍写转染表里的蛋白全名。
原订单号没填、原订单号是转染工单号，或集合对不上，都不用「蛋白只指向一张原单」来代替。
已经交接冻结的版不重排。

其余整表按导入顺序竖排（A1→H1→A2…），每板空出 G12、H12。
内部老质粒开关默认关；打开才把这两孔也排进去。混表不自动打开。

手搓版布局记在工单的 manual_plate_layout 上。有这份时预览、导出、交接都按表里的孔，
不再竖排，也不空出 G12、H12。重轻链只存在这份布局里，不改转染表主档。
没上传或关掉窗口，仍走上面的完全一致 / 竖排。蛋白清单整份导入会清掉手搓布局。

交接时把这份布局写到转染工单号上，合成与验证按订单号下载的就是同一份。
不走上清接收，不改发货日期和发货个数。
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from io import BytesIO
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from models.molecular_cell import (
    MolecularTransfectionItem,
    MolecularTransfectionOrder,
    MolecularTransfectionProtein,
)
from models.supernatant import SynthesisSupernatantWell
from modules.discovery.synthesis_progress.constants import INTERNAL_CORP, TRANSFECTION_ORDER_PREFIX

ROWS = "ABCDEFGH"
COLUMNS = range(1, 13)
RESERVED = {("G", 12), ("H", 12)}
MODE_EXACT = "exact"
MODE_SKIP = "skip"
MODE_FROZEN = "frozen"
MODE_MANUAL = "manual"
HINT_EXACT = "蛋白名和原单已合成孔完全一致，沿用上清版布局"
HINT_SKIP = "按上传顺序竖排，每板空出 G12、H12"
HINT_OLD = "内部老质粒：G12、H12 也按顺序排满"
HINT_FROZEN = "已交接，版布局和合成与验证下载的一致"
HINT_MANUAL = "手搓版布局，按上传的孔位，不竖排、不空出 G12、H12"
LAYOUT_NAME_SUFFIX = "_h1$0"
MANUAL_HEADER = ("位置", "抗体名称", "重链名称", "轻链名称")
MAX_MANUAL_ROWS = 5000
_MANUAL_TEXT_LIMIT = 128
_POSITION = re.compile(r"^H(\d+)-([A-H])(\d{1,2})$")


@dataclass
class LayoutWell:
    plate_no: str
    well_no: str
    sample_name: str
    potency: None = None
    specs: None = None
    volume: None = None
    sample_enter_vol: None = None
    received_at: None = None
    not_synthesized: bool = False
    heavy_chain: str | None = None
    light_chain: str | None = None


def _name(value: Any) -> str:
    return str(value or "").strip()


def _compare_name(value: Any) -> str:
    """版布局比对用。孔上显示、导出和交接写入仍用去掉空白后的全名。"""
    text = _name(value)
    if text.endswith(LAYOUT_NAME_SUFFIX):
        return text[: -len(LAYOUT_NAME_SUFFIX)]
    return text


def _position(well_no: Any) -> tuple[str, int] | None:
    text = str(well_no or "").strip().upper()
    if len(text) < 2 or text[0] not in ROWS or not text[1:].isdigit():
        return None
    column = int(text[1:])
    if column not in COLUMNS:
        return None
    return text[0], column


def _well_no(letter: str, column: int) -> str:
    return f"{letter}{column:02d}"


def _proteins(db: Session, order_id: int) -> list[MolecularTransfectionProtein]:
    return list(
        db.scalars(
            select(MolecularTransfectionProtein)
            .join(MolecularTransfectionItem, MolecularTransfectionItem.protein_id == MolecularTransfectionProtein.id)
            .where(MolecularTransfectionItem.order_id == order_id)
            .order_by(MolecularTransfectionItem.id)
        ).all()
    )


def _chains(proteins: list[MolecularTransfectionProtein]) -> dict[str, tuple[str, str]]:
    found: dict[str, tuple[str, str]] = {}
    for protein in proteins:
        key = _name(protein.protein_name)
        if key and key not in found:
            found[key] = (protein.heavy_chain or "", protein.light_chain or "")
    return found


def _master_chains(chains: dict[str, tuple[str, str]], name: str) -> tuple[str, str] | None:
    found = chains.get(name)
    if found is not None:
        return found
    lowered = name.lower()
    for key, value in chains.items():
        if key.lower() == lowered:
            return value
    return None


def manual_wells(order: MolecularTransfectionOrder) -> list[LayoutWell] | None:
    """手搓表存下的孔。没有、或内容对不上孔位，就返回 None，调用方继续自动排。"""
    raw = getattr(order, "manual_plate_layout", None)
    if not isinstance(raw, list) or not raw:
        return None
    wells: list[LayoutWell] = []
    for item in raw:
        if not isinstance(item, dict):
            continue
        name = _name(item.get("protein_name"))
        plate_no = str(item.get("plate_no") or "")
        well_no = str(item.get("well_no") or "").strip().upper()
        if not name or not plate_no or _position(well_no) is None:
            continue
        wells.append(LayoutWell(
            plate_no=plate_no,
            well_no=well_no,
            sample_name=name,
            heavy_chain="" if item.get("heavy_chain") is None else str(item.get("heavy_chain")),
            light_chain="" if item.get("light_chain") is None else str(item.get("light_chain")),
        ))
    return wells or None


def _with_manual_chains(stored: list[Any], manual: list[LayoutWell] | None) -> list[Any]:
    """交接后孔位以已写下的为准，悬停重轻链仍用手搓表。对不上的孔继续用转染表主档。"""
    if not manual:
        return stored
    index = {
        (well.plate_no, _position(well.well_no)): well
        for well in manual
        if _position(well.well_no) is not None
    }
    wrapped: list[LayoutWell] = []
    for row in stored:
        pos = _position(row.well_no)
        found = index.get((str(row.plate_no or ""), pos))
        wrapped.append(LayoutWell(
            plate_no=str(row.plate_no or ""),
            well_no=str(row.well_no or "").strip().upper(),
            sample_name=_name(row.sample_name),
            heavy_chain=None if found is None else found.heavy_chain,
            light_chain=None if found is None else found.light_chain,
        ))
    return wrapped


def skip_wells(proteins: list[Any], *, fill_reserved: bool) -> list[LayoutWell]:
    """按导入顺序竖排。fill_reserved 为假时每板跳过 G12、H12。"""
    slots = [
        (letter, column)
        for column in COLUMNS
        for letter in ROWS
        if fill_reserved or (letter, column) not in RESERVED
    ]
    wells: list[LayoutWell] = []
    placed = 0
    for protein in proteins:
        name = _name(getattr(protein, "protein_name", ""))
        if not name:
            continue
        letter, column = slots[placed % len(slots)]
        wells.append(LayoutWell(
            plate_no=str(placed // len(slots) + 1),
            well_no=_well_no(letter, column),
            sample_name=name,
        ))
        placed += 1
    return wells


def _case_keys(value: str) -> set[str]:
    text = value.strip()
    return {text, text.lower(), text.upper()} if text else set()


def _plate_sort_key(plate_no: Any) -> tuple[int, int, str]:
    text = str(plate_no or "").strip()
    return (0, int(text), text) if text.isdigit() else (1, 0, text)


def _source_wells(db: Session, source_no: str) -> list[SynthesisSupernatantWell]:
    keys = _case_keys(source_no)
    if not keys:
        return []
    rows = db.scalars(
        select(SynthesisSupernatantWell).where(SynthesisSupernatantWell.order_no.in_(keys))
    ).all()
    found = []
    for row in rows:
        if str(row.order_no or "").strip() != source_no or row.not_synthesized:
            continue
        if not _name(row.sample_name) or _position(row.well_no) is None:
            continue
        found.append(row)
    return found


def _names_by_compare_key(names: list[Any]) -> dict[str, str] | None:
    """去掉末尾 _h1$0 后，每个名字只能对应一个原文。撞车或去掉后变空就不是完全一致。"""
    found: dict[str, str] = {}
    for raw in names:
        full = _name(raw)
        if not full:
            continue
        key = _compare_name(full)
        if not key:
            return None
        previous = found.get(key)
        if previous is not None and previous != full:
            return None
        found[key] = full
    return found


def exact_wells(
    db: Session, order: MolecularTransfectionOrder, proteins: list[MolecularTransfectionProtein]
) -> list[LayoutWell] | None:
    """去掉末尾 _h1$0 后集合相等才沿用原孔。孔上写转染表全名。

    对不上、没填原订单号、原订单号是转染工单号，或两个全名去掉后缀变成同一个，都返回 None。
    """
    source_no = _name(order.source_order_no)
    if not source_no or source_no.upper().startswith(TRANSFECTION_ORDER_PREFIX):
        return None
    uploaded = _names_by_compare_key([protein.protein_name for protein in proteins])
    if not uploaded:
        return None
    source = _source_wells(db, source_no)
    synthesized = _names_by_compare_key([row.sample_name for row in source])
    if not synthesized or set(uploaded) != set(synthesized):
        return None
    seen: set[tuple[str, str]] = set()
    wells: list[LayoutWell] = []
    for row in source:
        plate_no = str(row.plate_no or "")
        well_no = str(row.well_no or "").strip().upper()
        key = (plate_no, well_no)
        if key in seen:
            continue
        seen.add(key)
        wells.append(LayoutWell(
            plate_no=plate_no,
            well_no=well_no,
            sample_name=uploaded[_compare_name(row.sample_name)],
        ))
    return wells


def compute(
    db: Session, order: MolecularTransfectionOrder, *, fill_reserved: bool
) -> tuple[str, bool, str, list[LayoutWell]]:
    proteins = _proteins(db, order.id)
    copied = exact_wells(db, order, proteins)
    if copied is not None:
        return MODE_EXACT, False, HINT_EXACT, copied
    reserved = bool(fill_reserved)
    hint = HINT_OLD if reserved else HINT_SKIP
    return MODE_SKIP, True, hint, skip_wells(proteins, fill_reserved=reserved)


def _stored_wells(db: Session, order: MolecularTransfectionOrder) -> list[SynthesisSupernatantWell] | None:
    from modules.molecular_cell.transfection.service import handed_off_to

    if not handed_off_to(db, order):
        return None
    keys = _case_keys(order.transfection_order_id)
    rows = [
        row for row in db.scalars(
            select(SynthesisSupernatantWell).where(SynthesisSupernatantWell.order_no.in_(keys))
        ).all()
        if not row.not_synthesized and _name(row.sample_name) and _position(row.well_no)
    ]
    return rows or None


def resolve(db: Session, order: MolecularTransfectionOrder, *, fill_reserved: bool) -> dict[str, Any]:
    proteins = _proteins(db, order.id)
    manual = manual_wells(order)
    stored = _stored_wells(db, order)
    if stored is not None:
        wells: list[Any] = _with_manual_chains(stored, manual)
        mode, enabled, shown, hint = MODE_FROZEN, False, False, HINT_FROZEN
    elif manual is not None:
        wells = manual
        mode, enabled, shown, hint = MODE_MANUAL, False, False, HINT_MANUAL
    else:
        mode, enabled, hint, computed = compute(db, order, fill_reserved=fill_reserved)
        wells = computed
        shown = False if mode == MODE_EXACT else bool(fill_reserved)
    return {
        "mode": mode,
        "switch_enabled": enabled,
        "fill_reserved": shown,
        "hint": hint,
        "wells": wells,
        "chains": _chains(proteins),
    }


def _sort_wells(wells: list[Any]) -> list[Any]:
    """和导出版布局相同：板号、列、行。"""
    from modules.discovery.synthesis_progress.order_files import _well_position

    return sorted(wells, key=lambda item: (_plate_sort_key(item.plate_no), _well_position(item)[1], _well_position(item)[0]))


def protein_rows_in_layout_order(db: Session, order: MolecularTransfectionOrder) -> list[list[Any]]:
    """本单蛋白清单导出行：当前版布局的孔序，只留有蛋白名的孔。

    完全一致时同一个蛋白名可能占多个孔。按孔序只留第一次，大小写视为同一个，
    这样导出的仍是能导回的导入表。
    手搓后按上传表从上到下，不按孔位重排。重轻链仍用转染表主档；表上多出来、主档没有的名字才用表里的链。
    """
    payload = resolve(db, order, fill_reserved=False)
    chains = payload["chains"]
    manual = manual_wells(order)
    ordered = manual if manual is not None else _sort_wells(payload["wells"])
    rows: list[list[Any]] = []
    seen: set[str] = set()
    for well in ordered:
        name = _name(getattr(well, "sample_name", ""))
        if not name:
            continue
        key = name.lower()
        if key in seen:
            continue
        seen.add(key)
        if manual is not None:
            master = _master_chains(chains, name)
            heavy, light = master if master is not None else (
                getattr(well, "heavy_chain", "") or "",
                getattr(well, "light_chain", "") or "",
            )
        else:
            heavy, light = chains.get(name, ("", ""))
        rows.append([name, heavy or None, light or None])
    return rows


def _plates(wells: list[Any], chains: dict[str, tuple[str, str]]) -> list[dict[str, Any]]:
    ordered = _sort_wells(wells)
    grouped: dict[str, dict[tuple[str, int], Any]] = {}
    for well in ordered:
        position = _position(well.well_no)
        if position is None:
            continue
        plate = grouped.setdefault(str(well.plate_no or ""), {})
        current = plate.get(position)
        if current is None or (not _name(current.sample_name) and _name(well.sample_name)):
            plate[position] = well
    plates = []
    for index, plate_no in enumerate(sorted(grouped, key=_plate_sort_key), start=1):
        rows = []
        for letter in ROWS:
            row_wells = []
            for column in COLUMNS:
                well = grouped[plate_no].get((letter, column))
                name = _name(well.sample_name) if well is not None else ""
                if well is not None and getattr(well, "heavy_chain", None) is not None:
                    heavy, light = well.heavy_chain or "", well.light_chain or ""
                else:
                    heavy, light = chains.get(name, ("", "")) if name else ("", "")
                title = " · ".join(part for part in (name, heavy, light) if part)
                row_wells.append({"label": f"{letter}{column}", "name": name, "title": title})
            rows.append({"letter": letter, "wells": row_wells})
        plates.append({"no": index, "plate_no": plate_no, "rows": rows})
    return plates


def preview(db: Session, order_id: int, *, fill_reserved: bool = False) -> dict[str, Any]:
    from modules.molecular_cell.transfection.service import TYPE_PLASMID, load_order

    order = load_order(db, order_id)
    if order.transfection_type != TYPE_PLASMID:
        raise ValueError("只有质粒转染按这套规则排版")
    payload = resolve(db, order, fill_reserved=fill_reserved)
    return {
        "mode": payload["mode"],
        "switch_enabled": payload["switch_enabled"],
        "fill_reserved": payload["fill_reserved"],
        "hint": payload["hint"],
        "plates": _plates(payload["wells"], payload["chains"]),
    }


def _workbook(order_no: str, target: str, wells: list[Any]):
    from types import SimpleNamespace

    from openpyxl import Workbook

    from modules.discovery.synthesis_progress.order_files import (
        _layout_file_name,
        _write_plate_grid,
        _write_well_detail,
    )

    ordered = _sort_wells(wells)
    plates: dict[str, list] = {}
    for well in ordered:
        plates.setdefault(str(well.plate_no or ""), []).append(well)
    book = Workbook()
    grid = book.active
    grid.title = f"{order_no}布局表"[:31]
    _write_plate_grid(grid, order_no, target, plates, [])
    _write_well_detail(book.create_sheet("孔位明细"), plates, [])
    output = BytesIO()
    book.save(output)
    output.seek(0)
    filename = _layout_file_name(SimpleNamespace(target_name=target), order_no)
    return output, filename


def export_workbook(db: Session, order_id: int, *, fill_reserved: bool = False):
    from modules.molecular_cell.transfection.service import TYPE_PLASMID, load_order

    order = load_order(db, order_id)
    if order.transfection_type != TYPE_PLASMID:
        raise ValueError("只有质粒转染可以导出版布局")
    payload = resolve(db, order, fill_reserved=fill_reserved)
    if not payload["wells"]:
        raise ValueError("还没有蛋白，排不出版布局")
    return _workbook(order.transfection_order_id, _name(order.target_name), payload["wells"])


def write_handoff_layout(db: Session, order: MolecularTransfectionOrder, *, fill_reserved: bool = False) -> None:
    """把这次算出的布局写到转染工单号上，替换该单号上已有的孔。不走上清接收，不改发货日期和发货个数。"""
    from modules.molecular_cell.transfection.service import TYPE_PLASMID

    if order.transfection_type != TYPE_PLASMID:
        return
    manual = manual_wells(order)
    if manual is not None:
        wells = manual
    else:
        _mode, _enabled, _hint, wells = compute(db, order, fill_reserved=fill_reserved)
    order_no = order.transfection_order_id
    existing = db.scalars(
        select(SynthesisSupernatantWell).where(SynthesisSupernatantWell.order_no.in_(_case_keys(order_no)))
    ).all()
    for row in existing:
        db.delete(row)
    db.flush()
    seen: set[tuple[str, str]] = set()
    for well in wells:
        plate_no = str(well.plate_no or "")
        well_no = str(well.well_no or "").strip().upper()
        name = _name(well.sample_name)
        key = (plate_no, well_no)
        if not name or not well_no or key in seen:
            continue
        seen.add(key)
        db.add(SynthesisSupernatantWell(
            order_no=order_no,
            corp_name=INTERNAL_CORP,
            plate_no=plate_no,
            well_no=well_no,
            sample_name=name,
            not_synthesized=False,
        ))
    db.flush()


def _manual_cell(value: Any) -> str:
    return str(value if value is not None else "").strip().lstrip("\ufeff")


def _manual_problem(problems: list[str]) -> str:
    from modules.molecular_cell.transfection.proteins import _problem_message

    return _problem_message(problems)


def parse_manual_rows(header: list[Any], items: list[dict[str, Any]]) -> list[dict[str, str]]:
    """第一行必须是位置、抗体名称、重链名称、轻链名称。有抗体名称的行按表序留下。"""
    head = [_manual_cell(part) for part in list(header or [])[:4]]
    if tuple(head) != MANUAL_HEADER:
        raise ValueError("表头必须是第一行：A1 位置、B1 抗体名称、C1 重链名称、D1 轻链名称")
    if len(items) > MAX_MANUAL_ROWS:
        raise ValueError(f"单次最多 {MAX_MANUAL_ROWS} 行")
    parsed: list[dict[str, str]] = []
    problems: list[str] = []
    seen: dict[tuple[str, str], int] = {}
    for index, item in enumerate(items, start=2):
        line = int(item.get("row") or index)
        position = _manual_cell(item.get("position"))
        name = _manual_cell(item.get("protein_name"))
        heavy = _manual_cell(item.get("heavy_chain"))
        light = _manual_cell(item.get("light_chain"))
        if not position and not name and not heavy and not light:
            continue
        if not name:
            problems.append(f"第 {line} 行：缺少抗体名称")
            continue
        if len(name) > _MANUAL_TEXT_LIMIT:
            problems.append(f"第 {line} 行：抗体名称不能超过 {_MANUAL_TEXT_LIMIT} 个字符")
            continue
        if len(heavy) > _MANUAL_TEXT_LIMIT:
            problems.append(f"第 {line} 行：重链名称不能超过 {_MANUAL_TEXT_LIMIT} 个字符")
            continue
        if len(light) > _MANUAL_TEXT_LIMIT:
            problems.append(f"第 {line} 行：轻链名称不能超过 {_MANUAL_TEXT_LIMIT} 个字符")
            continue
        matched = _POSITION.match("".join(position.split()).upper())
        plate = int(matched.group(1)) if matched else 0
        column = int(matched.group(3)) if matched else 0
        if matched is None or plate < 1 or plate > 999 or column not in COLUMNS:
            problems.append(f"第 {line} 行：位置要写成 H1-A1，H 加板号再减号，后面是孔号")
            continue
        plate_no = str(plate)
        well_no = _well_no(matched.group(2), column)
        key = (plate_no, well_no)
        if key in seen:
            problems.append(f"第 {line} 行：{position} 与第 {seen[key]} 行孔位重复")
            continue
        seen[key] = line
        parsed.append({
            "plate_no": plate_no,
            "well_no": well_no,
            "protein_name": name,
            "heavy_chain": heavy,
            "light_chain": light,
        })
    if problems:
        raise ValueError(_manual_problem(problems))
    if not parsed:
        raise ValueError("文件里没有抗体")
    return parsed


def save_manual_layout(
    db: Session, order_id: int, header: list[Any], items: list[dict[str, Any]]
) -> dict[str, Any]:
    """保存手搓孔位和表上的重轻链。不改转染表主档，不改发货日期，不写下清孔。"""
    from modules.molecular_cell.transfection.service import TYPE_PLASMID, handed_off_to, load_order

    order = load_order(db, order_id, lock=True)
    if order.transfection_type != TYPE_PLASMID:
        raise ValueError("只有质粒转染可以手搓版布局")
    if handed_off_to(db, order):
        raise ValueError("已交接，不能手搓版布局")
    order.manual_plate_layout = parse_manual_rows(header, items)
    db.commit()
    return preview(db, order.id)
