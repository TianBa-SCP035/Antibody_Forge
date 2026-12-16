"""细胞下单的登记、筛选和分页查询。"""

from typing import Any

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from models.cell_line import CellLineOrder
from models.system import SysUser
from modules.auth.dependencies import actor_name
from utils.clock import today_local
from utils.filter_values import like_contains
from utils.header_filters import (
    header_column_values,
    header_columns,
    header_filter_clauses,
    header_sort_clauses,
)
from utils.model_fields import clean_field, model_fields
from utils.pagination import paginate_select

FIELDS = model_fields(CellLineOrder)
SORT_COLUMNS = header_columns({key: field for key, field in FIELDS.items() if key != "remarks"})
HEADER_COLUMNS = header_columns(FIELDS)
KEYWORD_COLUMNS = (
    CellLineOrder.project_no,
    CellLineOrder.target,
    CellLineOrder.ordered_by,
    CellLineOrder.category,
    CellLineOrder.cell_name,
    CellLineOrder.plasmid_name,
    CellLineOrder.test_requirements,
    CellLineOrder.remarks,
)
TEXT_FILTER_COLUMNS = {
    "project_no": CellLineOrder.project_no,
    "target": CellLineOrder.target,
    "ordered_by": CellLineOrder.ordered_by,
    "category": CellLineOrder.category,
}


def _serialize(order: CellLineOrder) -> dict:
    return {"id": order.id, **{key: getattr(order, key) for key in FIELDS}}


def _filter_clauses(
    db: Session,
    payload: dict[str, Any],
    *,
    except_field: str | None = None,
) -> list[Any]:
    clauses: list[Any] = []
    keyword = str(payload.get("keyword") or "").strip()
    if keyword:
        clauses.append(or_(*[like_contains(col, keyword) for col in KEYWORD_COLUMNS]))
    for key, column in TEXT_FILTER_COLUMNS.items():
        text = str(payload.get(key) or "").strip()
        if text:
            clauses.append(like_contains(column, text))
    clauses.extend(
        header_filter_clauses(
            db,
            HEADER_COLUMNS,
            payload.get("field_filters"),
            except_field=except_field,
        )
    )
    return clauses


def _order_by(sort_field: str = "", sort_dir: str = "asc"):
    if not sort_field:
        return (CellLineOrder.id.desc(),)
    column = SORT_COLUMNS.get(sort_field)
    if column is None:
        raise ValueError("该列不支持排序")
    if sort_dir not in ("asc", "desc"):
        raise ValueError("排序方向不正确")
    return header_sort_clauses(column, sort_dir, CellLineOrder.id)


def list_orders(
    db: Session,
    page: int,
    limit: int,
    sort_field: str = "",
    sort_dir: str = "asc",
    filters: dict[str, Any] | None = None,
    *,
    clamp_page: bool = False,
) -> dict:
    """先按筛选与指定列排序再分页；未指定排序时最新下单的记录在前。"""
    payload = dict(filters or {})
    order_by = _order_by(sort_field, sort_dir)
    clauses = _filter_clauses(db, payload)
    return paginate_select(
        db,
        select(CellLineOrder).where(*clauses),
        select(func.count()).select_from(CellLineOrder).where(*clauses),
        {"page": page, "limit": limit},
        order_by=order_by,
        serialize_rows=lambda rows: [_serialize(row) for row in rows],
        clamp_page=clamp_page,
    )


def query_orders(db: Session, data: dict[str, Any] | None) -> dict:
    payload = dict(data or {})
    page = payload.get("page", 1)
    limit = payload.get("limit", 20)
    sort_field = str(payload.get("sort_field") or "").strip()
    sort_dir = str(payload.get("sort_dir") or "asc").strip() or "asc"
    return list_orders(
        db,
        page,
        limit,
        sort_field,
        sort_dir,
        payload,
        clamp_page=True,
    )


def get_column_values(db: Session, data: dict[str, Any] | None) -> dict:
    return header_column_values(
        db,
        HEADER_COLUMNS,
        data,
        lambda stmt, payload, field: stmt.where(*_filter_clauses(db, payload, except_field=field)),
        id_column=CellLineOrder.id,
    )


def create_order(db: Session, data: dict, user: SysUser) -> dict:
    """下单人可代填，创建人只取当前登录账号。"""
    values = {}
    for key, field in FIELDS.items():
        raw = data.get(key)
        if raw is not None and not isinstance(raw, str):
            raise ValueError(f"{field.label}格式不正确")
        values[key] = clean_field(field, raw, keep_breaks=key in {"test_requirements", "remarks"})
    for key in ("project_no", "required_date", "test_requirements"):
        if not values[key]:
            raise ValueError(f"{FIELDS[key].label}不能为空")
    values["registration_date"] = values["registration_date"] or today_local()
    values["ordered_by"] = values["ordered_by"] or actor_name(user)
    order = CellLineOrder(**values, created_by=user.id)
    db.add(order)
    db.flush()
    result = _serialize(order)
    db.commit()
    return result
