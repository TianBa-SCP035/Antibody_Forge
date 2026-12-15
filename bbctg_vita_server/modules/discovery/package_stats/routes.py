from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from core.response import success
from db.session import get_db
from modules.auth.permissions import require
from modules.discovery.package_stats import service

router = APIRouter()
PAGE_PERMISSION = "discovery.page.package_stats"
EDIT_PERMISSION = "discovery.package_stats.edit"


class ListRequest(BaseModel):
    keyword: str = ""
    owner: str = ""
    mouse_type: str = ""
    project_status: str = ""
    view: str = "all"
    page: int = Field(default=1, ge=1)
    limit: int = Field(default=50, ge=1, le=200)


class SaveRequest(BaseModel):
    id: int = Field(gt=0)
    human_expected_package_count: int | None = Field(default=None, ge=0)
    human_monkey_expected_package_count: int | None = Field(default=None, ge=0)
    project_status: str | None = None
    owner: str | None = None
    pm_feedback: str | None = None


class RowRequest(BaseModel):
    id: int = Field(gt=0)


@router.post("/list", dependencies=[require(PAGE_PERMISSION)])
def list_package_stats(data: ListRequest | None = None, db: Session = Depends(get_db)) -> dict:
    return success(service.list_rows(db, data.model_dump() if data else {}))


@router.post(
    "/save",
    dependencies=[require(PAGE_PERMISSION), require(EDIT_PERMISSION, audit="保存分包统计")],
)
def save_package_stats(data: SaveRequest, db: Session = Depends(get_db)) -> dict:
    payload = data.model_dump(exclude_unset=True)
    return success(service.save_business(db, payload))


@router.post(
    "/refresh",
    dependencies=[require(PAGE_PERMISSION), require(EDIT_PERMISSION, audit="刷新分包统计")],
)
def refresh_package_stats(data: RowRequest, db: Session = Depends(get_db)) -> dict:
    return success(service.refresh_row(db, data.id))
