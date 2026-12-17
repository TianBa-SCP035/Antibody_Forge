"""LNP 数量：单次量是各鼠型只数乘剂量再相加。浓度不在这里算。"""

from __future__ import annotations

import re
from datetime import date, timedelta
from decimal import ROUND_CEILING, ROUND_HALF_UP, Decimal
from typing import Any

WARN_UG = Decimal("600")
_ONE_DECIMAL = Decimal("0.1")
_UG_PER_NG = Decimal(1000)
_NUMBER = re.compile(r"^[+-]?\d+(?:\.\d+)?")
_LIPID = re.compile(r"\(([^)]+)\)")


def is_lnp_text(value: Any) -> bool:
    return "LNP" in str(value or "").upper()


def lipid_in_name(name: Any) -> str | None:
    """旧的抗原名括号解析。中转、下单和每周不再用它填脂质体。"""
    text = str(name or "").strip()
    if not is_lnp_text(text):
        return None
    match = _LIPID.search(text)
    lipid = match.group(1).strip() if match else ""
    return lipid or None


def parse_quantity(value: Any) -> Decimal | None:
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, Decimal):
        return value
    if isinstance(value, (int, float)):
        return Decimal(str(value))
    text = str(value).strip().replace(",", "").replace("，", "")
    if not text:
        return None
    match = _NUMBER.match(text)
    if not match:
        return None
    return Decimal(match.group(0))


def format_quantity(value: Decimal) -> str:
    text = format(value.normalize(), "f")
    if "." in text:
        text = text.rstrip("0").rstrip(".")
    return text or "0"


def format_one_decimal(value: Decimal) -> str:
    """四舍五入到一位小数，0 也写成 0.0。"""
    return format(value.quantize(_ONE_DECIMAL, rounding=ROUND_HALF_UP), "f")


def display_one_decimal(value: Any) -> Any:
    """能解析的数量按一位小数显示。空的和不是数字的原文留下。"""
    number = parse_quantity(value)
    if number is None:
        return value
    return format_one_decimal(number)


def display_outbound(value: Any) -> str:
    """空出库显示成 0.0。不是数字的原文留下。"""
    if value is None or str(value).strip() == "":
        return "0.0"
    shown = display_one_decimal(value)
    if shown is None or str(shown).strip() == "":
        return "0.0"
    return str(shown)


def inbound_total_from_conc_volume(conc: Any, volume: Any) -> str | None:
    """入库总量 ug = 浓度 ng/ul × 总体积 ul ÷ 1000。缺一个、不是数字或小于 0 就空。"""
    conc_number = parse_quantity(conc)
    volume_number = parse_quantity(volume)
    if (
        conc_number is None
        or volume_number is None
        or conc_number < 0
        or volume_number < 0
    ):
        return None
    return format_one_decimal(conc_number * volume_number / _UG_PER_NG)


def inbound_from_parts(conc: Any, volume: Any, tubes: Any) -> str | None:
    """旧的乘积。入库不再用它覆盖手填总量。"""
    parts = [parse_quantity(conc), parse_quantity(volume), parse_quantity(tubes)]
    if any(part is None for part in parts):
        return None
    shown_conc = parts[0].quantize(_ONE_DECIMAL, rounding=ROUND_HALF_UP)
    shown_volume = parts[1].quantize(_ONE_DECIMAL, rounding=ROUND_HALF_UP)
    return format_one_decimal(shown_conc * shown_volume * parts[2] / _UG_PER_NG)


def tube_volume_from_mrna(single: Decimal | None, conc: Any) -> str | None:
    """单管体积 ul = 单次 mRNA ug × 1000 ÷ 浓度 ng/ul。浓度空或不是正数就空。"""
    if single is None or single <= 0:
        return None
    number = parse_quantity(conc)
    if number is None or number <= 0:
        return None
    return format_quantity(single * _UG_PER_NG / number)


def tube_count_from_mrna(single: Decimal | None, inbound: Any) -> str | None:
    """管数 = 入库总量 ug ÷ 单次 mRNA ug。四舍五入到一位小数再存。总量空或单次量非正数就空。"""
    if single is None or single <= 0:
        return None
    number = parse_quantity(inbound)
    if number is None or number < 0:
        return None
    return format_one_decimal(number / single)


def tube_count_from_total(total: Any, volume: Any) -> str | None:
    """管数 = 手填总体积 ul ÷ 单管体积 ul。四舍五入到一位小数再存。缺一个、不是数字，或单管体积不是正数就空。"""
    total_number = parse_quantity(total)
    volume_number = parse_quantity(volume)
    if total_number is None or total_number < 0 or volume_number is None or volume_number <= 0:
        return None
    return format_one_decimal(total_number / volume_number)


def stock_remaining(inbound: Any, outbound: Any) -> Decimal | None:
    total = parse_quantity(inbound)
    if total is None:
        return None
    return total - (parse_quantity(outbound) or Decimal(0))


def stock_alert(inbound: Any, outbound: Any) -> bool:
    left = stock_remaining(inbound, outbound)
    return left is not None and left < WARN_UG


def whole_tube_count(value: Any) -> int | None:
    """占库位置的孔数。有小数就进一，4.6 占 5 个。0 和空不占。"""
    number = parse_quantity(value)
    if number is None or number <= 0:
        return None
    return int(number.to_integral_value(rounding=ROUND_CEILING))


def join_unique(values: list[Any], sep: str) -> str | None:
    seen: list[str] = []
    for value in values:
        text = str(value or "").strip()
        if text and text not in seen:
            seen.append(text)
    return sep.join(seen) or None


def date_text(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, date):
        return value.isoformat()
    text = str(value).strip().replace("/", "-")
    if len(text) >= 10 and text[4] == "-" and text[7] == "-":
        return text[:10]
    return ""


def week_monday(day: date) -> date:
    return day - timedelta(days=day.weekday())


def _scope_key(row: dict[str, Any], field: str) -> tuple[str, str]:
    return (str(row.get("experiment_id") or "").strip(), str(row.get(field) or "").strip())


def _split_ids(value: Any) -> list[str]:
    return [part.strip() for part in re.split(r"[,，]", str(value or "")) if part.strip()]


def _antigen_map(antigens: list[dict[str, Any]]) -> dict[tuple[str, str], dict[str, Any]]:
    mapped = {}
    for antigen in antigens:
        key = _scope_key(antigen, "antigen_id")
        if key[1]:
            mapped[key] = antigen
    return mapped


def _is_lnp_antigen(antigen: dict[str, Any]) -> bool:
    return is_lnp_text(antigen.get("antigen_name")) or is_lnp_text(antigen.get("antigen_type"))


def lnp_pairs(steps: list[dict[str, Any]], antigens: list[dict[str, Any]]) -> list[tuple[dict[str, Any], dict[str, Any]]]:
    mapped = _antigen_map(antigens)
    pairs = []
    for step in steps:
        experiment_id = str(step.get("experiment_id") or "").strip()
        for antigen_id in _split_ids(step.get("antigen_id")):
            antigen = mapped.get((experiment_id, antigen_id))
            if antigen and _is_lnp_antigen(antigen):
                pairs.append((step, antigen))
    return pairs


def _bucket_key(step: dict[str, Any]) -> str:
    day = date_text(step.get("date_actual"))
    if day:
        return day
    stage = str(step.get("stage_name") or "").strip()
    if stage:
        return f"stage:{stage}"
    return "undated"


def _mice_by_group(mice: list[dict[str, Any]]) -> dict[tuple[str, str], list[dict[str, Any]]]:
    grouped: dict[tuple[str, str], list[dict[str, Any]]] = {}
    for mouse in mice:
        key = _scope_key(mouse, "group_id")
        if key[1]:
            grouped.setdefault(key, []).append(mouse)
    return grouped


def _group_mice(rows: list[dict[str, Any]]) -> tuple[Decimal | None, list[str], str | None]:
    """同一组多行鼠型的只数相加。品系空着且只数不是数字的占位行跳过。"""
    total = Decimal(0)
    counted = False
    cages: list[str] = []
    note = None
    for mouse in rows:
        strain = str(mouse.get("mouse_strain") or "").strip()
        count = parse_quantity(mouse.get("mouse_count"))
        cage = str(mouse.get("cage_position") or "").strip()
        if count is None:
            if not strain:
                continue
            note = "给药只数对不上"
        else:
            total += count
            counted = True
        if cage:
            cages.append(cage)
    if note:
        return None, cages, note
    if not counted:
        return None, cages, "给药只数对不上"
    return total, cages, None


def _dose_groups(
    pairs: list[tuple[dict[str, Any], dict[str, Any]]],
) -> dict[tuple[str, str], set[Decimal | None]]:
    doses_by_group: dict[tuple[str, str], set[Decimal | None]] = {}
    for step, _antigen in pairs:
        doses_by_group.setdefault(_scope_key(step, "group_id"), set()).add(parse_quantity(step.get("antigen_dose")))
    return doses_by_group


def administration_amount(
    mice: list[dict[str, Any]],
    pairs: list[tuple[dict[str, Any], dict[str, Any]]],
) -> tuple[Decimal | None, str | None]:
    """一次给药：每个鼠型只数乘这一次的剂量，再相加。同一组剂量对不上就留空。"""
    if not pairs:
        return None, "没有 LNP 给药"
    doses_by_group = _dose_groups(pairs)
    mice_map = _mice_by_group(mice)
    total = Decimal(0)
    for group_id, doses in doses_by_group.items():
        if None in doses or len(doses) != 1:
            return None, "同一组的 LNP 给药剂量对不上"
        rows = mice_map.get(group_id)
        if not rows:
            return None, "小鼠信息里没有这一组"
        count, _cages, note = _group_mice(rows)
        if note or count is None:
            return None, note or "给药只数对不上"
        total += count * next(iter(doses))
    return total, None


def administration_headcount(
    mice: list[dict[str, Any]],
    pairs: list[tuple[dict[str, Any], dict[str, Any]]],
) -> Decimal | None:
    """这一次给药已经数进单次量的鼠只数。只数或剂量对不上就留空。"""
    if not pairs:
        return None
    mice_map = _mice_by_group(mice)
    total = Decimal(0)
    for group_id, doses in _dose_groups(pairs).items():
        if None in doses or len(doses) != 1:
            return None
        rows = mice_map.get(group_id)
        if not rows:
            return None
        count, _cages, note = _group_mice(rows)
        if note or count is None:
            return None
        total += count
    return total


_DASHES = set("-—－–―﹣")


def _stripped(value: Any) -> str:
    return str(value or "").strip()


def _dash_only(text: str) -> bool:
    return bool(text) and all(char in _DASHES for char in text)


def _agreed(pairs: list[tuple[dict[str, Any], dict[str, Any]]], key: str) -> str | None:
    """同一次这一格去掉首尾空格后只有一种写法才返回。没有步骤、或不一致，返回 None。全空返回空字符串。"""
    if not pairs:
        return None
    seen: list[str] = []
    for step, _antigen in pairs:
        text = _stripped(step.get(key))
        if text not in seen:
            seen.append(text)
    if len(seen) != 1:
        return None
    return seen[0]


def filled_label(pairs: list[tuple[dict[str, Any], dict[str, Any]]], key: str) -> str | None:
    """这一格原文。空着或不一致就留空，不换算、不补单位。"""
    text = _agreed(pairs, key)
    return text or None


def prep_volume_label(pairs: list[tuple[dict[str, Any], dict[str, Any]]]) -> str | None:
    """LNP定容体积原文。空着或不一致就留空，不换算、不补单位。"""
    return filled_label(pairs, "lnp_prep_volume")


def adjuvant_label(pairs: list[tuple[dict[str, Any], dict[str, Any]]]) -> str | None:
    """对上这一步才显示。没填或只有横线显示「无」。不一致留空。不写回 adjuvant_name。"""
    if not pairs:
        return None
    seen: list[str] = []
    for step, _antigen in pairs:
        raw = _stripped(step.get("adjuvant_name"))
        text = "" if (not raw or _dash_only(raw)) else raw
        if text not in seen:
            seen.append(text)
    if len(seen) != 1:
        return None
    return seen[0] or "无"


def dosing_concentration(pairs: list[tuple[dict[str, Any], dict[str, Any]]]) -> str | None:
    """定容浓度：剂量和注射体积原文去空白后用斜杠拼接。同一次不一致就留空。缺一边只留有字的那边。"""
    seen: list[tuple[str, str]] = []
    for step, _antigen in pairs:
        item = (str(step.get("antigen_dose") or "").strip(), str(step.get("injection_volume") or "").strip())
        if item not in seen:
            seen.append(item)
    if len(seen) != 1:
        return None
    dose, volume = seen[0]
    if dose and volume:
        return f"{dose}/{volume}"
    return dose or volume or None


def lnp_cage(mice: list[dict[str, Any]], pairs: list[tuple[dict[str, Any], dict[str, Any]]]) -> str | None:
    mice_map = _mice_by_group(mice)
    cages: list[str] = []
    for step, _antigen in pairs:
        rows = mice_map.get(_scope_key(step, "group_id")) or []
        _count, group_cages, _note = _group_mice(rows)
        cages.extend(group_cages)
    return join_unique(cages, "、")


def _lnp_species(pairs: list[tuple[dict[str, Any], dict[str, Any]]]) -> str | None:
    return join_unique([antigen.get("species") for _step, antigen in pairs], "、")


def _lnp_names(pairs: list[tuple[dict[str, Any], dict[str, Any]]]) -> str | None:
    return join_unique([antigen.get("antigen_name") for _step, antigen in pairs], "、")


def summarize_lnp(mice: list[dict[str, Any]], antigens: list[dict[str, Any]], steps: list[dict[str, Any]]) -> dict[str, Any] | None:
    pairs = lnp_pairs(steps, antigens)
    if not pairs:
        return None
    buckets: dict[str, list[tuple[dict[str, Any], dict[str, Any]]]] = {}
    for step, antigen in pairs:
        buckets.setdefault(_bucket_key(step), []).append((step, antigen))
    amounts: list[Decimal | None] = []
    gap = None
    for key in sorted(buckets):
        amount, note = administration_amount(mice, buckets[key])
        amounts.append(amount)
        if note and gap is None:
            gap = note
    present = {amount for amount in amounts if amount is not None}
    single = None
    if gap or not amounts or None in amounts or len(present) != 1:
        if len(present) > 1:
            gap = "各次单次量不一致"
        elif not gap:
            gap = "单次量算不齐"
    else:
        single = next(iter(present))
        gap = None
    return {
        "single_amount": format_quantity(single) if single is not None else None,
        "immune_times": len(buckets),
        "species": _lnp_species(pairs),
        "cage_position": lnp_cage(mice, pairs),
        "antigen_name": _lnp_names(pairs),
        "gap_note": gap,
    }


def boost_amount(
    mouse_count: Any,
    mice: list[dict[str, Any]],
    antigens: list[dict[str, Any]],
    steps: list[dict[str, Any]],
) -> tuple[str | None, str | None, str | None, str | None]:
    """冲击量 = 发现工作台只数 × 免疫方案里唯一的 LNP 给药剂量。剂量不唯一就留空。"""
    pairs = lnp_pairs(steps, antigens)
    species = _lnp_species(pairs)
    cage = lnp_cage(mice, pairs)
    count = parse_quantity(mouse_count)
    if count is None:
        return None, "发现工作台只数为空", species, cage
    if not pairs:
        return None, "免疫方案里没有对上 LNP 给药剂量", species, cage
    doses = {parse_quantity(step.get("antigen_dose")) for step, _antigen in pairs}
    if None in doses or len(doses) != 1:
        return None, "免疫方案里 LNP 给药剂量不止一个", species, cage
    return format_quantity(count * next(iter(doses))), None, species, cage
