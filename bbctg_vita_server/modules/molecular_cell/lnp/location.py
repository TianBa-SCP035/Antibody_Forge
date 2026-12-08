"""mRNA 库位置：4 层 × 5 架 × 20 格 × 9×9 孔。编号 1-1-1-A1。"""

from __future__ import annotations

import re

LAYERS = 4
RACKS = 5
SLOTS = 20
ROWS = 9
COLS = 9
WELLS = ROWS * COLS
PER_RACK = SLOTS * WELLS
PER_LAYER = RACKS * PER_RACK
TOTAL = LAYERS * PER_LAYER
_CODE = re.compile(r"^([1-4])-([1-5])-(20|1\d|[1-9])-([A-I])([1-9])$")


def index_to_code(index: int) -> str:
    if index < 0 or index >= TOTAL:
        raise ValueError("冰箱位置不够")
    layer, rem = divmod(index, PER_LAYER)
    rack, rem = divmod(rem, PER_RACK)
    slot, well = divmod(rem, WELLS)
    row, col = divmod(well, COLS)
    return f"{layer + 1}-{rack + 1}-{slot + 1}-{chr(ord('A') + row)}{col + 1}"


def code_to_index(code: str) -> int:
    match = _CODE.match(str(code or "").strip())
    if not match:
        raise ValueError(f"库存位置不正确：{code}")
    layer, rack, slot, row, col = match.groups()
    well = (ord(row) - ord("A")) * COLS + (int(col) - 1)
    return (int(layer) - 1) * PER_LAYER + (int(rack) - 1) * PER_RACK + (int(slot) - 1) * WELLS + well


def _runs(indexes: list[int]) -> list[list[int]]:
    if not indexes:
        return []
    runs = [[indexes[0]]]
    for index in indexes[1:]:
        if index == runs[-1][-1] + 1:
            runs[-1].append(index)
        else:
            runs.append([index])
    return runs


def allocate_locations(occupied: set[str], count: int) -> list[str]:
    """接着最后位置往后放。只有一段连续空孔个数大于待入库个数时，才插进那段空孔。"""
    if count < 0:
        raise ValueError("入库个数不正确")
    if count == 0:
        return []
    occupied_idx = {code_to_index(code) for code in occupied}
    if not occupied_idx:
        return [index_to_code(index) for index in range(count)]
    last = max(occupied_idx)
    empties = [index for index in range(last + 1) if index not in occupied_idx]
    if len(empties) > count:
        for run in _runs(empties):
            if len(run) > count:
                return [index_to_code(index) for index in run[:count]]
    start = last + 1
    return [index_to_code(index) for index in range(start, start + count)]


def parse_location_text(value) -> list[str]:
    if value is None:
        return []
    if isinstance(value, str):
        parts = re.split(r"[、,，\s]+", value.strip())
        return [part for part in parts if part]
    if isinstance(value, (list, tuple)):
        return [str(item).strip() for item in value if str(item).strip()]
    raise ValueError("库存位置不正确")


def require_consecutive(codes: list[str]) -> list[str]:
    if not codes:
        return []
    indexes = [code_to_index(code) for code in codes]
    if len(set(indexes)) != len(indexes):
        raise ValueError("库存位置重复了")
    ordered = sorted(indexes)
    if ordered != list(range(ordered[0], ordered[-1] + 1)):
        raise ValueError("同一批的库存位置必须连着")
    return [index_to_code(index) for index in ordered]


def extend_locations(occupied: set[str], existing: list[str], new_count: int) -> list[str]:
    """同一条库存改管数：已有位置保持连续，只在紧后面的空位上加，或从末尾收回。"""
    if new_count < 0:
        raise ValueError("入库个数不正确")
    existing_codes = require_consecutive(list(existing or []))
    existing_idx = {code_to_index(code) for code in existing_codes}
    others = {code for code in occupied if code not in set(existing_codes)}
    if not existing_codes:
        return allocate_locations(others, new_count)
    ordered = sorted(existing_idx)
    if new_count == len(ordered):
        return [index_to_code(index) for index in ordered]
    if new_count < len(ordered):
        return [index_to_code(index) for index in ordered[:new_count]]
    extra = new_count - len(ordered)
    tail = ordered[-1] + 1
    other_idx = {code_to_index(code) for code in others}
    extra_indexes = list(range(tail, tail + extra))
    if any(index in other_idx or index >= TOTAL for index in extra_indexes):
        raise ValueError("后面的孔被占了，同一批同一靶点没法连着放")
    return [index_to_code(index) for index in ordered + extra_indexes]
