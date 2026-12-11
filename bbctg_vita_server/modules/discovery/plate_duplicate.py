"""板号重复：只认板号字符串里的靶点名和板号，不看日期。撞上就拒绝这次保存。

和 2026-12-11 核对校正板号的最后一版规则一致。BC、D、BS 夹在靶点名和板号中间时不算另一块板。
B4、B3 整段是板号。空、斜杠、「板号从1开始」不参与。自己这一行原来的值要排除。
"""

from __future__ import annotations

import re
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from core.errors import BusinessError
from models.discovery import DiscoveryLegacyWorkbench, DiscoveryWorkbench

PLATE_DUPLICATE = "plate_duplicate"

_SKIP = frozenset({"", "/", "板号从1开始"})
_DATE_PREFIX = re.compile(r"^[0-9]+-")
_LETTER_SEGMENT = re.compile(r"-(?:BC|D|BS)-[A-Za-z]?[0-9]+$", re.IGNORECASE)
_PLATE_SUFFIX = re.compile(r"-[A-Za-z]?[0-9]+$", re.IGNORECASE)
_PLATE_DIGITS = re.compile(r"^[0-9]+$")
_PLATE_LETTER_NUM = re.compile(r"^[A-Za-z][0-9]+$")
_PLATE_HYPHEN_LETTER = re.compile(r"-[A-Za-z][0-9]+$", re.IGNORECASE)
_PLATE_HYPHEN_DIGITS = re.compile(r"-[0-9]+$")
_LETTER_NUM_PARTS = re.compile(r"^([A-Z]+)(\d+)$")

SOURCE_LABEL = {
    "legacy": "发现旧工作台校正板号",
    "workbench": "发现工作台板号",
}

PlateIndex = dict[tuple[str, str], set[tuple[str, int]]]


def plate_identity_keys(value: Any) -> list[tuple[str, str]]:
    """从一格板号里抽出 (靶点, 板号)。同一格里重复出现的只留一次。"""
    if value is None:
        return []
    original = str(value).replace("\r", "")
    if original.strip() in _SKIP:
        return []
    raw = (
        original.replace(" ", "")
        .replace("，", ",")
        .replace("、", ",")
        .replace(".", ",")
    )
    seen: set[tuple[str, str]] = set()
    keys: list[tuple[str, str]] = []
    for line in raw.split("\n"):
        line = line.strip()
        if not line or line in _SKIP:
            continue
        tokens = [token for token in line.split(",") if token]
        if not tokens:
            continue
        target = _target_of(tokens[0])
        if not target:
            continue
        for token in tokens:
            plate = _plate_of(token)
            if not plate:
                continue
            key = (target, plate)
            if key in seen:
                continue
            seen.add(key)
            keys.append(key)
    return keys


def build_plate_index(db: Session) -> PlateIndex:
    index: PlateIndex = {}
    workbench_rows = db.execute(
        select(DiscoveryWorkbench.id, DiscoveryWorkbench.plate_nos).where(
            DiscoveryWorkbench.plate_nos.is_not(None),
            DiscoveryWorkbench.plate_nos != "",
        )
    ).all()
    for row_id, text in workbench_rows:
        _add_keys(index, "workbench", int(row_id), text)
    legacy_rows = db.execute(
        select(DiscoveryLegacyWorkbench.id, DiscoveryLegacyWorkbench.corrected_plate_no).where(
            DiscoveryLegacyWorkbench.corrected_plate_no.is_not(None),
            DiscoveryLegacyWorkbench.corrected_plate_no != "",
        )
    ).all()
    for row_id, text in legacy_rows:
        _add_keys(index, "legacy", int(row_id), text)
    return index


def plate_duplicate_message(
    text: Any,
    index: PlateIndex,
    *,
    skip_workbench_id: int | None = None,
    skip_legacy_id: int | None = None,
) -> str:
    """撞上才返回提示文案。没有撞上返回空字符串。"""
    grouped: dict[tuple[str, tuple[str, ...]], list[str]] = {}
    for target, plate in plate_identity_keys(text):
        sources: set[str] = set()
        for source, row_id in index.get((target, plate), ()):
            if source == "workbench" and row_id == skip_workbench_id:
                continue
            if source == "legacy" and row_id == skip_legacy_id:
                continue
            sources.add(source)
        if not sources:
            continue
        labels = tuple(SOURCE_LABEL[name] for name in ("legacy", "workbench") if name in sources)
        grouped.setdefault((target, labels), []).append(plate)
    if not grouped:
        return ""
    lines = []
    for (target, labels), plates in sorted(grouped.items(), key=lambda item: (item[0][0], item[0][1])):
        shown = sorted(dict.fromkeys(plates), key=_plate_sort_key)
        lines.append(f"靶点 {target} 的板号 {'、'.join(shown)} 已在{'、'.join(labels)}里，请重新录入正确板号")
    return "；".join(lines)


def raise_if_plate_duplicates(db: Session, updates: list[dict[str, Any]]) -> None:
    """updates 每项含 source、row_id、old_text、new_text。撞上就拒绝，调用方不要写入。"""
    if not updates:
        return
    index = build_plate_index(db)
    for update in updates:
        row_id = update.get("row_id")
        if row_id is None:
            continue
        for key in plate_identity_keys(update.get("old_text")):
            holders = index.get(key)
            if holders:
                holders.discard((update["source"], int(row_id)))
    claimed = {key: set(holders) for key, holders in index.items()}
    messages: list[str] = []
    for serial, update in enumerate(updates, start=1):
        row_id = update.get("row_id")
        identity = int(row_id) if row_id is not None else -serial
        source = update["source"]
        message = plate_duplicate_message(
            update.get("new_text"),
            claimed,
            skip_workbench_id=identity if source == "workbench" else None,
            skip_legacy_id=identity if source == "legacy" else None,
        )
        if message:
            messages.append(message)
        for key in plate_identity_keys(update.get("new_text")):
            claimed.setdefault(key, set()).add((source, identity))
    if messages:
        raise BusinessError("；".join(dict.fromkeys(messages)), error_code=PLATE_DUPLICATE)


def _add_keys(index: PlateIndex, source: str, row_id: int, text: Any) -> None:
    for key in plate_identity_keys(text):
        index.setdefault(key, set()).add((source, row_id))


def _target_of(first_token: str) -> str:
    head = _DATE_PREFIX.sub("", first_token, count=1)
    if _LETTER_SEGMENT.search(head):
        head = _LETTER_SEGMENT.sub("", head, count=1)
    elif _PLATE_SUFFIX.search(head):
        head = _PLATE_SUFFIX.sub("", head, count=1)
    return head.upper()


def _plate_of(token: str) -> str | None:
    if _PLATE_DIGITS.fullmatch(token) or _PLATE_LETTER_NUM.fullmatch(token):
        return token.upper()
    lettered = _PLATE_HYPHEN_LETTER.search(token)
    if lettered:
        return lettered.group(0)[1:].upper()
    digits = _PLATE_HYPHEN_DIGITS.search(token)
    if digits:
        return digits.group(0)[1:]
    return None


def _plate_sort_key(plate: str) -> tuple:
    if plate.isdigit():
        return (0, "", int(plate))
    parts = _LETTER_NUM_PARTS.fullmatch(plate)
    if parts:
        return (1, parts.group(1), int(parts.group(2)))
    return (2, plate, 0)
