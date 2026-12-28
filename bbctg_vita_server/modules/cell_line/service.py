"""细胞下单的登记、筛选和分页查询。"""

from typing import Any

from sqlalchemy import case, func, or_, select
from sqlalchemy.orm import Session

from core.errors import NotFoundError
from models.cell_line import CellLineOrder
from models.system import SysUser
from modules.auth.dependencies import actor_name
from utils.clock import today_local
from utils.filter_values import like_contains
from utils.header_filters import (
    HeaderColumn,
    header_column_values,
    header_columns,
    header_filter_clauses,
    header_sort_clauses,
)
from utils.model_fields import clean_field, model_fields
from utils.pagination import paginate_select

FIELDS = model_fields(CellLineOrder)
LEGACY_CHO_K1 = "SHO-K1"
CHO_K1 = "CHO-K1"
# 旧拼写按同一个选项显示、筛选和排序，不批量改动历史数据。
BASAL_CELL_COLUMN = case(
    (CellLineOrder.basal_cell == LEGACY_CHO_K1, CHO_K1),
    else_=CellLineOrder.basal_cell,
)
HEADER_COLUMNS = header_columns(FIELDS, basal_cell=HeaderColumn(BASAL_CELL_COLUMN))
SORT_COLUMNS = {key: column for key, column in HEADER_COLUMNS.items() if key != "remarks"}
KEYWORD_COLUMNS = (
    CellLineOrder.project_no,
    CellLineOrder.target,
    CellLineOrder.ordered_by,
    CellLineOrder.cell_name,
    CellLineOrder.plasmid_name,
    CellLineOrder.test_requirements,
    CellLineOrder.basal_cell,
    BASAL_CELL_COLUMN,
    CellLineOrder.experiment_status,
    CellLineOrder.remarks,
)
TEXT_FILTER_COLUMNS = {
    "project_no": CellLineOrder.project_no,
    "target": CellLineOrder.target,
    "ordered_by": CellLineOrder.ordered_by,
}
SELECT_OPTIONS = {
    "plasmid_status": ("质粒大提中", "质粒大提完成"),
    "basal_cell": ("CHO-S", CHO_K1, "KOP293"),
    "experiment_status": ("实验开始", "实验中止", "实验完成"),
}
CREATE_KEYS = (
    "target", "registration_date", "project_no", "ordered_by",
    "cell_name", "quantity", "plasmid_name", "test_requirements",
)
EDIT_KEYS = (
    "plasmid_status", "infection_date", "basal_cell", "experiment_status", "remarks",
)


def _serialize(order: CellLineOrder) -> dict:
    data = {"id": order.id, **{key: getattr(order, key) for key in FIELDS}}
    if data["basal_cell"] == LEGACY_CHO_K1:
        data["basal_cell"] = CHO_K1
    return data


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


def _clean_values(data: dict, keys: tuple[str, ...]) -> dict:
    values = {}
    for key in keys:
        field = FIELDS[key]
        raw = data.get(key)
        if raw is not None and not isinstance(raw, str):
            raise ValueError(f"{field.label}格式不正确")
        values[key] = clean_field(field, raw, keep_breaks=key in {"test_requirements", "remarks"})
    if values.get("basal_cell") == LEGACY_CHO_K1:
        values["basal_cell"] = CHO_K1
    for key, options in SELECT_OPTIONS.items():
        if key in values and values[key] and values[key] not in options:
            raise ValueError(f"{FIELDS[key].label}不在可选范围内")
    return values


def create_order(db: Session, data: dict, user: SysUser) -> dict:
    """下单只写检测需求及以前的列；下单人可代填，创建人只取当前登录账号。"""
    values = _clean_values(data, CREATE_KEYS)
    values["registration_date"] = values["registration_date"] or today_local()
    values["ordered_by"] = values["ordered_by"] or actor_name(user)
    for key in ("target", "ordered_by", "cell_name", "quantity", "plasmid_name"):
        if not values[key]:
            raise ValueError(f"{FIELDS[key].label}不能为空")
    order = CellLineOrder(**values, created_by=user.id)
    db.add(order)
    db.flush()
    result = _serialize(order)
    db.commit()
    return result


def update_order(db: Session, order_id: int, data: dict) -> dict:
    """编辑只补质粒状态及以后的列。"""
    order = db.get(CellLineOrder, order_id)
    if order is None:
        raise NotFoundError("订单不存在")
    values = _clean_values(data, tuple(key for key in EDIT_KEYS if key in data))
    for key, value in values.items():
        setattr(order, key, value)
    db.commit()
    return _serialize(order)


def delete_order(db: Session, order_id: int) -> dict:
    """删除一条细胞下单记录。"""
    order = db.get(CellLineOrder, order_id)
    if order is None:
        raise NotFoundError("订单不存在")
    db.delete(order)
    db.commit()
    return {"id": order_id}
