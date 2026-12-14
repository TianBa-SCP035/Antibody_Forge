"""A组、B组、对照药普通列表的表头取值请求和排序。"""

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from utils.header_filters import HeaderColumn, header_sort_clauses


class ColumnValuesRequest(BaseModel):
    model_config = ConfigDict(extra="allow")
    field: str = Field(min_length=1, max_length=64)
    value_keyword: str = Field(default="", max_length=128)
    value_limit: int = Field(default=200, ge=1, le=1000)
    value_order: Literal["value", "value_desc", "recent"] = "value"


def list_order(model, columns: dict[str, HeaderColumn], data: dict[str, Any]):
    field = str(data.get("sort_field") or "").strip()
    direction = str(data.get("sort_dir") or "").strip()
    spec = columns.get(field)
    if spec is None or direction not in {"asc", "desc"}:
        return (model.id.desc(),)
    # 时间列按天筛选，但排序要保留同一天内的时分秒。
    if spec.kind == "date":
        spec = HeaderColumn(getattr(model, field), "date")
    return header_sort_clauses(spec, direction, model.id)
