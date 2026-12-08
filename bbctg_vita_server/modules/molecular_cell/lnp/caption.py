"""流式图右侧文字。没有识图库时只拆调用方给出的文字，对不上就留待手选。"""

from __future__ import annotations

import re
from typing import Any

_LABEL = re.compile(r"(靶点|靶点名称|批号)\s*[:：]\s*(\S+)")


def split_caption_line(line: str) -> tuple[str, str | None]:
    text = str(line or "").strip()
    if not text:
        return "", None
    labeled = {key: value for key, value in _LABEL.findall(text)}
    target = labeled.get("靶点名称") or labeled.get("靶点") or ""
    batch = labeled.get("批号") or None
    if target or batch:
        return target, batch
    parts = text.split()
    if len(parts) >= 2 and re.search(r"\d", parts[-1]):
        return " ".join(parts[:-1]).strip(), parts[-1].strip()
    return text, None


def parse_caption_lines(text: str | None) -> list[dict[str, str | None]]:
    rows = []
    for line in str(text or "").splitlines():
        target, batch = split_caption_line(line)
        if target or batch:
            rows.append({"target_name": target or None, "batch_no": batch})
    return rows


def match_stock(stocks: list[Any], target: str | None, batch: str | None) -> Any | None:
    """有批号就靶点加批号都要相等。没有批号只按靶点，而且必须只有一条，否则不挂。"""
    target_text = str(target or "").strip()
    batch_text = str(batch or "").strip()
    if not target_text:
        return None
    hits = []
    for stock in stocks:
        if str(getattr(stock, "target_name", None) or "").strip() != target_text:
            continue
        if batch_text and str(getattr(stock, "batch_no", None) or "").strip() != batch_text:
            continue
        hits.append(stock)
    if len(hits) == 1:
        return hits[0]
    return None
