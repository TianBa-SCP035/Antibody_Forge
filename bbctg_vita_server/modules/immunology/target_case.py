"""免疫实验和工作台的靶点名整段存大写。不改靶点编号、靶点类型、靶点大小。"""

import re
from typing import Any

_LOWER = re.compile(r"[a-z]")


def uppercase_target_name(value: Any) -> Any:
    """整段转大写。不是字符串、或没有小写字母就原样返回，连字符和其他字符保留。"""
    if not isinstance(value, str) or not _LOWER.search(value):
        return value
    return value.upper()
