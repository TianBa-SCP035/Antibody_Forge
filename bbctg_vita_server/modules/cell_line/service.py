"""细胞下单的登记和分页查询。"""

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from models.cell_line import CellLineOrder
from models.system import SysUser
from modules.auth.dependencies import actor_name
from utils.clock import today_local
from utils.header_filters import header_columns, header_sort_clauses
from utils.model_fields import clean_field, model_fields
from utils.pagination import paginate_select

FIELDS = model_fields(CellLineOrder)
SORT_COLUMNS = header_columns({key: field for key, field in FIELDS.items() if key != "remarks"})


def _serialize(order: CellLineOrder) -> dict:
    return {"id": order.id, **{key: getattr(order, key) for key in FIELDS}}


def list_orders(db: Session, page: int, limit: int, sort_field: str = "", sort_dir: str = "asc") -> dict:
    """先按指定列排序再分页；未指定排序时最新下单的记录在前。"""
    order_by = (CellLineOrder.id.desc(),)
    if sort_field:
        column = SORT_COLUMNS.get(sort_field)
        if column is None:
            raise ValueError("该列不支持排序")
        if sort_dir not in ("asc", "desc"):
            raise ValueError("排序方向不正确")
        order_by = header_sort_clauses(column, sort_dir, CellLineOrder.id)
    return paginate_select(
        db,
        select(CellLineOrder),
        select(func.count()).select_from(CellLineOrder),
        {"page": page, "limit": limit},
        order_by=order_by,
        serialize_rows=lambda rows: [_serialize(row) for row in rows],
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
