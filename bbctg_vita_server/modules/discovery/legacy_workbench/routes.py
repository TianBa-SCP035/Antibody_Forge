from typing import Literal

from fastapi import APIRouter, Depends
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.orm import Session

from core.response import success
from db.session import get_db
from modules.auth.permissions import require
from modules.discovery.legacy_workbench import service
from utils.model_fields import fields_request_model

router = APIRouter()
PAGE_PERMISSION = "discovery.page.legacy_workbench"
EDIT_PERMISSION = "discovery.legacy_workbench.edit"

RowFields = fields_request_model("LegacyWorkbenchFields", service.WRITABLE)


class ListRequest(BaseModel):
    model_config = ConfigDict(extra="allow")


class ColumnValuesRequest(ListRequest):
    field: str = Field(min_length=1, max_length=64)
    value_keyword: str = Field(default="", max_length=128)
    value_limit: int = Field(default=200, ge=1, le=1000)
    value_order: Literal["value", "value_desc", "recent"] = "value"


class SaveRequest(RowFields):
    id: int = Field(gt=0)


class SaveItem(RowFields):
    id: int = Field(gt=0)


class BatchSaveRequest(BaseModel):
    items: list[SaveItem] = Field(min_length=1, max_length=service.MAX_BATCH_SAVE_ITEMS)


@router.post("/list", dependencies=[require(PAGE_PERMISSION)])
def list_rows(data: ListRequest | None = None, db: Session = Depends(get_db)) -> dict:
    return success(service.get_list(db, data.model_dump() if data else {}))


@router.post("/column_values", dependencies=[require(PAGE_PERMISSION)])
def row_column_values(data: ColumnValuesRequest, db: Session = Depends(get_db)) -> dict:
    return success(service.get_column_values(db, data.model_dump()))


@router.post("/save", dependencies=[require(EDIT_PERMISSION, audit="保存发现旧工作台")])
def save_row(data: SaveRequest, db: Session = Depends(get_db)) -> dict:
    # exclude_unset：没传的列保持原值，不能变成空。
    return success(service.save(db, data.model_dump(exclude_unset=True)))


@router.post("/batch_save", dependencies=[require(EDIT_PERMISSION, audit="批量保存发现旧工作台")])
def save_rows(data: BatchSaveRequest, db: Session = Depends(get_db)) -> dict:
    items = [item.model_dump(exclude_unset=True) for item in data.items]
    return success(service.save_batch(db, items))
