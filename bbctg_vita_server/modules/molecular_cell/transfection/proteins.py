"""转染表：蛋白与重、轻链质粒的对应。工单里导入三列表格登记和改清单，查询页只读。

蛋白名称全库唯一（库里按不区分大小写比较）。一个蛋白只有在「本单首次登记、且没有别的工单在用」时，
本单重新导入才能改它的重轻链、或在清单里去掉时从转染表删除；历史录入和别的工单在用的蛋白都不能再改。
"""

from collections import defaultdict
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from core.errors import ConflictError
from integrations import protein_gene
from models.molecular_cell import (
    MolecularTransfectionItem,
    MolecularTransfectionOrder,
    MolecularTransfectionProtein,
)
from modules.discovery.synthesis_progress.constants import SUPPLY_MODE_INTERNAL
from modules.discovery.workbench.constants import MOUSE_STRAIN_OPTIONS
from modules.molecular_cell.transfection.service import (
    TYPE_PLASMID,
    clear_plasmid_brought_fields,
    fill_plasmid_source_order,
    handed_off_to,
    infer_target_type,
    load_order,
    release_proteins,
    serialize_rows,
)
from utils.codes import is_duplicate_key
from utils.filter_values import code_search_clause, like_contains
from utils.header_filters import (
    csv_column,
    header_column_values,
    header_columns,
    header_filter_clauses,
    header_sort_clauses,
    target_column,
)
from utils.model_fields import clean_text, model_fields
from utils.pagination import paginate_select

_O = MolecularTransfectionOrder
_Item = MolecularTransfectionItem
_Protein = MolecularTransfectionProtein

IMPORT_HEADERS = ("抗体名称", "重链名称", "轻链名称")
MAX_IMPORT_ROWS = 5000
MAX_PROBLEMS_SHOWN = 50
# 和页面 proteinSheet.js 同一套表头。比较时去掉空白和末尾的 *。
_HEADER_ALIASES = {
    "protein_name": ("抗体名称", "抗体名", "蛋白名称", "蛋白名"),
    "heavy_chain": ("重链名称", "重链名", "重链", "重链质粒名称", "重链质粒名", "重链质粒"),
    "light_chain": ("轻链名称", "轻链名", "轻链", "轻链质粒名称", "轻链质粒名", "轻链质粒"),
}
_HEADER_FIELDS = {
    name: field for field, names in _HEADER_ALIASES.items() for name in names
}
SOURCE_ORDER = "order"
SOURCE_HISTORY = "history"

FIELDS = model_fields(_Protein, readonly=("source_order_id",))
HEADER_COLUMNS = header_columns(
    FIELDS,
    target_name=target_column(_Protein.target_name, _Protein.target_codes),
    mouse_strain=csv_column(_Protein.mouse_strain, tuple(MOUSE_STRAIN_OPTIONS)),
)


def _key(name: str) -> str:
    return name.lower()


def _ci_in(db: Session, col, names: list[str]):
    target = col.collate("NOCASE") if db.bind is not None and db.bind.dialect.name == "sqlite" else col
    return target.in_(list(dict.fromkeys(names)))


def _problem_message(problems: list[str]) -> str:
    shown = problems[:MAX_PROBLEMS_SHOWN]
    more = len(problems) - len(shown)
    lines = [f"文件有 {len(problems)} 处问题，整个文件未导入："] + shown
    if more:
        lines.append(f"……另有 {more} 处未列出")
    return "\n".join(lines)


def _parse_items(items: list[dict[str, Any]]) -> tuple[list[tuple[int, str, str | None, str | None]], list[str]]:
    """逐行整理三列，返回（行号、蛋白名称、重链、轻链）和问题清单；行号是表格里的行号。

    重链、轻链都没填的行重链记 None，导入时再按名称查。
    """
    parsed: list[tuple[int, str, str | None, str | None]] = []
    problems: list[str] = []
    first_line: dict[str, int] = {}
    for index, item in enumerate(items, start=2):
        line = int(item.get("row") or index)
        try:
            name = clean_text(FIELDS["protein_name"], item.get("protein_name"))
            heavy = clean_text(FIELDS["heavy_chain"], item.get("heavy_chain"))
            light = clean_text(FIELDS["light_chain"], item.get("light_chain"))
        except ValueError as exc:
            problems.append(f"第 {line} 行：{exc}")
            continue
        if not name:
            problems.append(f"第 {line} 行：缺少蛋白名称")
            continue
        if not heavy and light:
            problems.append(f"第 {line} 行：缺少重链（只填蛋白名称时会自动查重轻链）")
            continue
        key = _key(name)
        if key in first_line:
            problems.append(f"第 {line} 行：蛋白名称 {name} 与第 {first_line[key]} 行重复")
            continue
        first_line[key] = line
        parsed.append((line, name, heavy or None, light))
    return parsed, problems


def _fill_chains(
    db: Session,
    parsed: list[tuple[int, str, str | None, str | None]],
    problems: list[str],
) -> tuple[list[tuple[int, str, str, str | None]], int, int]:
    """只填了名称的行补上重轻链：先查转染表，没有再查基因名接口（查到的随本次导入登记进转染表）。

    返回补好的行、从转染表补的个数、从接口补的个数；补不上的行记进 problems。
    """
    missing = [name for _, name, heavy, _ in parsed if heavy is None]
    known = {
        _key(protein.protein_name): protein
        for protein in db.scalars(
            select(_Protein).where(_ci_in(db, _Protein.protein_name, missing))
        ).all()
    } if missing else {}
    remote: dict[str, tuple[str, str | None]] = {}
    remote_issues: dict[str, str] = {}
    remote_error = ""
    remote_names = [name for name in missing if _key(name) not in known]
    if remote_names:
        try:
            remote, remote_issues = protein_gene.lookup(remote_names)
        except protein_gene.ProteinGeneUnavailable as exc:
            remote_error = str(exc)
    filled: list[tuple[int, str, str, str | None]] = []
    from_table = from_api = 0
    for line, name, heavy, light in parsed:
        if heavy is not None:
            filled.append((line, name, heavy, light))
            continue
        protein = known.get(_key(name))
        if protein is not None:
            filled.append((line, name, protein.heavy_chain, protein.light_chain))
            from_table += 1
            continue
        chains = remote.get(name)
        if chains:
            try:
                found_heavy = clean_text(FIELDS["heavy_chain"], chains[0])
                found_light = clean_text(FIELDS["light_chain"], chains[1])
            except ValueError as exc:
                problems.append(f"第 {line} 行：基因名接口查到的 {name} {exc}")
                continue
            filled.append((line, name, found_heavy, found_light))
            from_api += 1
            continue
        if remote_error:
            reason = f"{remote_error}，没能查重轻链"
        elif name in remote_issues:
            reason = f"{remote_issues[name]}，请在文件里填上重轻链"
        else:
            reason = "基因名接口也查不到重轻链"
        problems.append(f"第 {line} 行：{name} 只填了名称，转染表里没有，{reason}")
    return filled, from_table, from_api


def _editable_order(db: Session, order_id: int, *, lock: bool = True) -> _O:
    order = load_order(db, order_id, lock=lock)
    synthesis_id = handed_off_to(db, order)
    if synthesis_id:
        raise ValueError(f"已交接到合成与验证 {synthesis_id}，蛋白清单不能再改")
    return order


def _header_token(value: Any) -> str:
    return "".join(str(value or "").split()).rstrip("*＊")


def _cell_text(value: Any) -> str:
    if value is None:
        return ""
    return str(value).strip()


def _column_text(columns: dict[str, int], values: tuple, field: str) -> str:
    index = columns.get(field)
    if index is None or index >= len(values):
        return ""
    return _cell_text(values[index])


def _sheet_items(rows: list[tuple[int, tuple]]) -> list[dict[str, Any]] | None:
    """第一行认得出抗体名称的就是表头。没有表头返回 None；有表头但没有蛋白行返回空列表。"""
    for offset, (_excel_row, cells) in enumerate(rows):
        columns: dict[str, int] = {}
        for index, cell in enumerate(cells or ()):
            field = _HEADER_FIELDS.get(_header_token(cell))
            if field and field not in columns:
                columns[field] = index
        if "protein_name" not in columns:
            continue
        items: list[dict[str, Any]] = []
        for excel_row, data in rows[offset + 1:]:
            values = tuple(data or ())
            protein_name = _column_text(columns, values, "protein_name")
            heavy_chain = _column_text(columns, values, "heavy_chain")
            light_chain = _column_text(columns, values, "light_chain")
            if not (protein_name or heavy_chain or light_chain):
                continue
            items.append({
                "row": excel_row,
                "protein_name": protein_name,
                "heavy_chain": heavy_chain,
                "light_chain": light_chain,
            })
        return items
    return None


def items_from_workbook(content: bytes) -> list[dict[str, Any]]:
    """从转染表 Excel 读出蛋白行。表头和页面导入同一套，取第一张带表头的表。"""
    from io import BytesIO

    from openpyxl import load_workbook

    if not content:
        raise ValueError("转染单文件是空的")
    try:
        book = load_workbook(BytesIO(content), data_only=True)
    except Exception as exc:
        raise ValueError("转染单不是能解析的 Excel") from exc
    try:
        for sheet in book.worksheets:
            rows = [
                (index, tuple(row))
                for index, row in enumerate(sheet.iter_rows(values_only=True), start=1)
            ]
            items = _sheet_items(rows)
            if items is None:
                continue
            if not items:
                raise ValueError("文件里没有蛋白")
            if len(items) > MAX_IMPORT_ROWS:
                raise ValueError(f"单次最多导入 {MAX_IMPORT_ROWS} 个蛋白")
            return items
    finally:
        book.close()
    raise ValueError("找不到表头：至少需要抗体名称一列（重链名称、轻链名称可选）")


def resolve_import_rows(
    db: Session, items: list[dict[str, Any]]
) -> tuple[list[tuple[int, str, str, str | None]], list[str], int, int]:
    """整理导入行并补只填了名称的重轻链。查完就结束这次读事务。有问题也先返回，由调用方决定要不要写入。"""
    if not items:
        raise ValueError("文件里没有蛋白")
    if len(items) > MAX_IMPORT_ROWS:
        raise ValueError(f"单次最多导入 {MAX_IMPORT_ROWS} 个蛋白")
    parsed, problems = _parse_items(items)
    # 查外部接口可能要几十秒，放在锁工单之前；查完结束这次读事务，后面的读取不沿用查询前的快照。
    filled, from_table, from_api = _fill_chains(db, parsed, problems)
    db.rollback()
    return filled, problems, from_table, from_api


def apply_import(
    db: Session,
    order_id: int,
    parsed: list[tuple[int, str, str, str | None]],
    problems: list[str],
    from_table: int,
    from_api: int,
    created_by: str | None = None,
    *,
    commit: bool = True,
) -> dict[str, Any]:
    """把已经整理好的行写入工单。commit 为假时只 flush，调用方和版布局一起提交；失败由调用方回滚。"""
    order = _editable_order(db, order_id)

    names = [name for _, name, _, _ in parsed]
    existing = {
        _key(protein.protein_name): protein
        for protein in db.scalars(
            select(_Protein)
            .where(_ci_in(db, _Protein.protein_name, names))
            .order_by(_Protein.id)
            .with_for_update()
        ).all()
    } if names else {}
    used_elsewhere = set(
        db.scalars(
            select(_Item.protein_id).where(
                _Item.protein_id.in_([protein.id for protein in existing.values()]),
                _Item.order_id != order.id,
            )
        ).all()
    ) if existing else set()

    def editable(protein: _Protein) -> bool:
        return protein.source_order_id == order.id and protein.id not in used_elsewhere

    for line, name, heavy, light in parsed:
        protein = existing.get(_key(name))
        if protein is None or (protein.heavy_chain, protein.light_chain) == (heavy, light) or editable(protein):
            continue
        problems.append(
            f"第 {line} 行：{protein.protein_name} 已登记为 重链 {protein.heavy_chain}、"
            f"轻链 {protein.light_chain or '无'}，与文件不一致"
        )
    if problems:
        raise ValueError(_problem_message(problems))

    old_items = db.scalars(select(_Item).where(_Item.order_id == order.id)).all()
    replacing = bool(old_items)
    previous_ids = {item.protein_id for item in old_items}
    for item in old_items:
        db.delete(item)
    actor = (created_by or "").strip() or None
    created = updated = 0
    proteins: list[_Protein] = []
    for _line, name, heavy, light in parsed:
        protein = existing.get(_key(name))
        if protein is None:
            protein = _Protein(
                protein_name=name, heavy_chain=heavy, light_chain=light, source_order_id=order.id, created_by=actor
            )
            db.add(protein)
            created += 1
        elif (protein.heavy_chain, protein.light_chain) != (heavy, light):
            protein.heavy_chain = heavy
            protein.light_chain = light
            updated += 1
        proteins.append(protein)
    try:
        db.flush()
    except IntegrityError as exc:
        if is_duplicate_key(exc):
            raise ConflictError("有蛋白刚被其他工单登记，请重新导入") from exc
        raise
    for protein in proteins:
        db.add(_Item(order_id=order.id, protein_id=protein.id))
    db.flush()
    # 清单已经落上再按蛋白名对齐原单。第一次只补空格；再导入则覆盖或清空。对不上不拦导入。
    fill_plasmid_source_order(db, order, replacing=replacing)
    db.flush()

    removed = release_proteins(db, order.id, previous_ids | {protein.id for protein in proteins})
    order.synthetic_count = len(proteins)
    if order.manual_plate_layout:
        order.manual_plate_layout = None
    if not order.target_type and order.target_codes:
        order.target_type = infer_target_type(db, order.target_codes)
    if not order.supply_mode:
        order.supply_mode = SUPPLY_MODE_INTERNAL
    if commit:
        db.commit()
    else:
        db.flush()
    db.refresh(order)
    return {
        "total": len(proteins),
        "created": created,
        "updated": updated,
        "removed": removed,
        "from_table": from_table,
        "from_api": from_api,
        "order": serialize_rows(db, [order])[0],
    }


def import_proteins(
    db: Session,
    order_id: int,
    items: list[dict[str, Any]],
    created_by: str | None = None,
) -> dict[str, Any]:
    """用导入的表格替换本单的蛋白清单；任何一行有问题整个文件不导入，并列出全部问题行。"""
    _editable_order(db, order_id, lock=False)
    parsed, problems, from_table, from_api = resolve_import_rows(db, items)
    return apply_import(
        db, order_id, parsed, problems, from_table, from_api, created_by, commit=True
    )


def clear_proteins(db: Session, order_id: int) -> dict[str, Any]:
    """整批删除本单蛋白清单；其中本单登记、别的工单没在用的一并从转染表删除。

    质粒转染同时清掉导入带出的原订单、靶点等字段。
    """
    order = _editable_order(db, order_id)
    items = db.scalars(select(_Item).where(_Item.order_id == order.id)).all()
    if not items:
        raise ValueError("本单还没有蛋白")
    for item in items:
        db.delete(item)
    db.flush()
    removed = release_proteins(db, order.id, {item.protein_id for item in items})
    order.synthetic_count = None
    if order.manual_plate_layout:
        order.manual_plate_layout = None
    clear_plasmid_brought_fields(db, order)
    db.commit()
    db.refresh(order)
    return {"total": len(items), "removed": removed, "order": serialize_rows(db, [order])[0]}


def _proteins_of(db: Session, order_id: int) -> list[_Protein]:
    return list(
        db.scalars(
            select(_Protein)
            .join(_Item, _Item.protein_id == _Protein.id)
            .where(_Item.order_id == order_id)
            .order_by(_Item.id)
        ).all()
    )


def order_proteins(db: Session, order_id: int) -> dict[str, Any]:
    """工单的蛋白清单，按导入时的行序；registered_here 表示由本单首次登记。"""
    order = load_order(db, order_id)
    rows = _proteins_of(db, order.id)
    return {
        "items": [
            {
                "id": protein.id,
                "protein_name": protein.protein_name,
                "heavy_chain": protein.heavy_chain,
                "light_chain": protein.light_chain,
                "registered_here": protein.source_order_id == order.id,
            }
            for protein in rows
        ],
    }


def _list_order(data: dict[str, Any]):
    spec = HEADER_COLUMNS.get(str(data.get("sort_field") or "").strip())
    direction = str(data.get("sort_dir") or "").strip()
    if spec is not None and direction in {"asc", "desc"}:
        return header_sort_clauses(spec, direction, _Protein.id)
    return (_Protein.id.desc(),)


def _filters(
    data: dict[str, Any], *, db: Session, include_source: bool = True, header_except: str | None = None
) -> list:
    filters = []
    for key in ("protein_name", "heavy_chain", "light_chain"):
        text = str(data.get(key) or "").strip()
        if text:
            filters.append(like_contains(getattr(_Protein, key), text))
    matched = code_search_clause(_O.transfection_order_id, data.get("order_code"), upper=True, label="使用工单")
    if matched is not None:
        filters.append(
            _Protein.id.in_(select(_Item.protein_id).join(_O, _O.id == _Item.order_id).where(matched))
        )
    source = str(data.get("source") or "").strip()
    if include_source and source == SOURCE_ORDER:
        filters.append(_Protein.source_order_id.is_not(None))
    elif include_source and source == SOURCE_HISTORY:
        filters.append(_Protein.source_order_id.is_(None))
    filters.extend(header_filter_clauses(db, HEADER_COLUMNS, data.get("field_filters"), except_field=header_except))
    return filters


def _stats(db: Session, data: dict[str, Any]) -> dict[str, int]:
    """来源统计不随当前选中的来源收缩。"""
    total, from_orders = db.execute(
        select(func.count(), func.count(_Protein.source_order_id))
        .select_from(_Protein)
        .where(*_filters(data, db=db, include_source=False))
    ).one()
    total = int(total or 0)
    from_orders = int(from_orders or 0)
    return {"total": total, SOURCE_ORDER: from_orders, SOURCE_HISTORY: total - from_orders}


def _serialize_proteins(db: Session, rows: list[_Protein]) -> list[dict[str, Any]]:
    ids = [protein.id for protein in rows]
    used: dict[int, list[str]] = defaultdict(list)
    if ids:
        for protein_id, code in db.execute(
            select(_Item.protein_id, _O.transfection_order_id)
            .join(_O, _O.id == _Item.order_id)
            .where(_Item.protein_id.in_(ids))
            .order_by(_O.id)
        ).all():
            used[protein_id].append(code)
    source_ids = {protein.source_order_id for protein in rows if protein.source_order_id}
    sources = dict(
        db.execute(select(_O.id, _O.transfection_order_id).where(_O.id.in_(source_ids))).all()
    ) if source_ids else {}
    return [
        {
            **protein.to_dict(),
            "source_order": sources.get(protein.source_order_id),
            "orders": used.get(protein.id, []),
        }
        for protein in rows
    ]


def list_proteins(db: Session, data: dict[str, Any] | None = None) -> dict[str, Any]:
    payload = data or {}
    filters = _filters(payload, db=db)
    return paginate_select(
        db,
        select(_Protein).where(*filters),
        select(func.count()).select_from(_Protein).where(*filters),
        payload,
        order_by=_list_order(payload),
        serialize_rows=lambda rows: _serialize_proteins(db, rows),
        clamp_page=True,
        stats=_stats(db, payload),
    )


def get_column_values(db: Session, data: dict[str, Any]) -> dict[str, Any]:
    return header_column_values(
        db,
        HEADER_COLUMNS,
        data,
        lambda stmt, payload, field: stmt.where(*_filters(payload, db=db, header_except=field)),
        id_column=_Protein.id,
    )


EXPORT_HEADERS = ("蛋白名称", "重链", "轻链", "靶点", "靶点编号", "小鼠品系", "登记工单", "使用工单", "登记时间")


def export_workbook(db: Session, data: dict[str, Any] | None = None):
    from utils.excel import build_list_workbook, cell_text

    payload = data or {}
    rows = db.scalars(select(_Protein).where(*_filters(payload, db=db)).order_by(*_list_order(payload))).all()
    return build_list_workbook(
        sheet_title="转染表",
        filename_prefix="转染表",
        headers=list(EXPORT_HEADERS),
        rows=[
            [
                item["protein_name"],
                item["heavy_chain"],
                item["light_chain"],
                item["target_name"],
                cell_text(item["target_codes"]),
                item["mouse_strain"],
                item["source_order"],
                cell_text(item["orders"]),
                item["created_at"],
            ]
            for item in _serialize_proteins(db, list(rows))
        ],
    )


def export_order_proteins(db: Session, order_id: int):
    """本单蛋白清单按导入格式导出，改完可直接导回；清单为空时就是导入模板。

    质粒转染的行序跟当前版布局一样（板号、列、行，只出有蛋白名的孔）。
    PCR 没有这套版布局，仍按导入顺序。
    """
    from modules.molecular_cell.transfection.plate_layout import protein_rows_in_layout_order
    from utils.excel import build_list_workbook

    order = load_order(db, order_id)
    if order.transfection_type == TYPE_PLASMID:
        rows = protein_rows_in_layout_order(db, order)
    else:
        rows = [[p.protein_name, p.heavy_chain, p.light_chain] for p in _proteins_of(db, order.id)]
    return build_list_workbook(
        sheet_title="转染蛋白",
        filename_prefix=f"转染蛋白_{order.transfection_order_id}",
        headers=list(IMPORT_HEADERS),
        rows=rows,
    )
