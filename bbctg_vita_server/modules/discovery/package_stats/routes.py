from fastapi import APIRouter, Depends, File, Form, UploadFile
from fastapi.responses import Response
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.orm import Session

from core.errors import ForbiddenError
from core.response import success
from db.session import get_db
from integrations.drm_service import encrypted_download
from models.system import SysUser
from modules.auth.dependencies import actor_name, get_current_user
from modules.auth.permissions import UserContext, get_user_context, require
from modules.discovery.package_stats import files, one_runs, service
from modules.system.audit_routes import audit_quiet

router = APIRouter()
PAGE_PERMISSION = "discovery.page.package_stats"
EDIT_PERMISSION = "discovery.package_stats.edit"
FEEDBACK_PERMISSION = "discovery.package_stats.feedback"
MATERIAL_PERMISSION = "discovery.package_stats.material"
FEEDBACK_FIELDS = frozenset({"expedite", "immune_reopen", "handler"})
MATERIAL_WRITE = (EDIT_PERMISSION, FEEDBACK_PERMISSION, MATERIAL_PERMISSION)


class ListRequest(BaseModel):
    keyword: str = ""
    owner: str = ""
    mouse_type: str | list[str] = ""
    project_status: str = ""
    view: str = "all"
    sort_field: str = service.DEFAULT_SORT_FIELD
    sort_dir: str = "desc"
    page: int = Field(default=1, ge=1)
    limit: int = Field(default=50, ge=1, le=200)
    field_filters: list[dict] | None = None


class ColumnValuesRequest(ListRequest):
    model_config = ConfigDict(extra="allow")
    field: str = Field(min_length=1, max_length=64)
    value_keyword: str = Field(default="", max_length=128)
    value_limit: int = Field(default=200, ge=1, le=1000)
    value_order: str = "value"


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
    result = service.list_rows(db, data.model_dump() if data else {})
    result["handlers"] = service.list_handlers(db)
    return success(result)


@router.post("/column_values", dependencies=[require(PAGE_PERMISSION)])
def package_stats_column_values(data: ColumnValuesRequest, db: Session = Depends(get_db)) -> dict:
    return success(service.get_column_values(db, data.model_dump()))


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


@router.post(
    "/files/upload",
    dependencies=[
        require(PAGE_PERMISSION),
        require(*MATERIAL_WRITE, audit="上传分包统计材料信息"),
    ],
)
def upload_material_file(
    id: int = Form(gt=0),
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
    current_user: SysUser = Depends(get_current_user),
) -> dict:
    return success({"id": id, "files": files.upload_file(db, id, file, uploaded_by=actor_name(current_user))})


@router.post(
    "/files/delete",
    dependencies=[
        require(PAGE_PERMISSION),
        require(*MATERIAL_WRITE, audit="删除分包统计材料信息"),
    ],
)
def delete_material_file(data: RowRequest, db: Session = Depends(get_db)) -> dict:
    return success({"files": files.delete_file(db, data.id)})


@router.get("/files/{file_id}", dependencies=[require(PAGE_PERMISSION)])
def download_material_file(file_id: int, db: Session = Depends(get_db)) -> Response:
    path, name = files.file_download(db, file_id)
    return encrypted_download(db, path, name)
