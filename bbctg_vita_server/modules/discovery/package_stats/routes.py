from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from core.errors import ForbiddenError
from core.response import success
from db.session import get_db
from modules.auth.permissions import UserContext, get_user_context, require
from modules.discovery.package_stats import one_runs, service
from modules.system.audit_routes import audit_quiet

router = APIRouter()
PAGE_PERMISSION = "discovery.page.package_stats"
EDIT_PERMISSION = "discovery.package_stats.edit"
FEEDBACK_PERMISSION = "discovery.package_stats.feedback"
FEEDBACK_FIELDS = frozenset({"expedite", "immune_reopen", "handler"})


class ListRequest(BaseModel):
    keyword: str = ""
    owner: str = ""
    mouse_type: str = ""
    project_status: str = ""
    view: str = "all"
    sort_field: str = service.DEFAULT_SORT_FIELD
    sort_dir: str = "desc"
    page: int = Field(default=1, ge=1)
    limit: int = Field(default=50, ge=1, le=200)


class SaveRequest(BaseModel):
    id: int = Field(gt=0)
    human_expected_package_count: int | None = Field(default=None, ge=0)
    human_monkey_expected_package_count: int | None = Field(default=None, ge=0)
    project_status: str | None = None
    owner: str | None = None
    expedite: int | str | bool | None = None
    immune_reopen: str | None = None
    handler: str | None = None


class RowRequest(BaseModel):
    id: int = Field(gt=0)


class RunRequest(BaseModel):
    ids: list[int] = Field(min_length=1, max_length=200)


@router.post("/one-runs", dependencies=[require(PAGE_PERMISSION), audit_quiet()])
def list_one_runs(data: RunRequest, db: Session = Depends(get_db)) -> dict:
    return success(one_runs.page_runs(db, data.ids))


@router.post("/list", dependencies=[require(PAGE_PERMISSION)])
def list_package_stats(data: ListRequest | None = None, db: Session = Depends(get_db)) -> dict:
    return success(service.list_rows(db, data.model_dump() if data else {}))


@router.post(
    "/save",
    dependencies=[
        require(PAGE_PERMISSION),
        require(EDIT_PERMISSION, FEEDBACK_PERMISSION, audit="保存分包统计"),
    ],
)
def save_package_stats(
    data: SaveRequest,
    db: Session = Depends(get_db),
    context: UserContext = Depends(get_user_context),
) -> dict:
    payload = data.model_dump(exclude_unset=True)
    if not context.allows(EDIT_PERMISSION):
        extra = set(payload) - {"id"} - FEEDBACK_FIELDS
        if extra:
            raise ForbiddenError("只能填写催加急、没有功能抗体需要开免疫和处理人")
    return success(service.save_business(db, payload))


@router.post(
    "/refresh",
    dependencies=[require(PAGE_PERMISSION), require(EDIT_PERMISSION, audit="刷新分包统计")],
)
def refresh_package_stats(data: RowRequest, db: Session = Depends(get_db)) -> dict:
    return success(service.refresh_row(db, data.id))
