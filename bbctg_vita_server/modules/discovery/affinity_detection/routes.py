from typing import Literal

from fastapi import APIRouter, Depends, File, Form, UploadFile
from fastapi.responses import Response
from pydantic import BaseModel, ConfigDict, Field, NaiveDatetime, PositiveInt, ValidationError, field_validator
from sqlalchemy.orm import Session

from core.response import success
from db.session import get_db
from integrations.drm_service import encrypted_download
from modules.auth.permissions import UserContext, get_user_context, require
from modules.discovery.affinity_detection import service

router = APIRouter(dependencies=[require("discovery.page.affinity_detection")])


class ListRequest(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)
    page: int = Field(default=1, ge=1)
    limit: int = Field(default=20, ge=1, le=200)
    target_name: str | None = Field(default=None, max_length=255)
    experiment_type: str | None = Field(default=None, max_length=128)
    experiment_progress: str | None = Field(default=None, max_length=32)
    project_level: str | None = Field(default=None, max_length=64)
    project_status: str | None = Field(default=None, max_length=64)
    experiment_owner: str | None = Field(default=None, max_length=64)
    experimenter: str | None = Field(default=None, max_length=255)
    pm: str | None = Field(default=None, max_length=128)
    created_by: str | None = Field(default=None, max_length=128)
    notebook_no: str | None = Field(default=None, max_length=128)
    ordered_at_start: NaiveDatetime | None = None
    ordered_at_end: NaiveDatetime | None = None

    @field_validator("ordered_at_start", "ordered_at_end", mode="before")
    @classmethod
    def _empty_to_none(cls, value: object) -> object:
        if isinstance(value, str) and not value.strip():
            return None
        return value


class CreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    target_name: str = Field(min_length=1, max_length=255)
    project_group_code: str | None = Field(None, max_length=128)
    experiment_project_code: str | None = Field(None, max_length=128)
    notebook_no: str | None = Field(None, max_length=128)
    is_customer_project: bool | None = None
    experiment_type: str | None = Field(None, max_length=128)
    experiment_category: str | None = Field(None, max_length=255)
    sample_count: int | None = Field(None, ge=0, le=2147483647)
    analysis_requirements: str | None = Field(None, max_length=10000)
    project_status: str | None = Field(None, max_length=64)
    ordered_at: NaiveDatetime | None = None
    instrument: str | None = Field(None, max_length=128)
    project_level: str | None = Field(None, max_length=64)
    pm: str | None = Field(None, max_length=128)
    group_task_code: str | None = Field(None, max_length=128)
    group_task_name: str | None = Field(None, max_length=255)
    sd: str | None = Field(None, max_length=128)
    experiment_description: str | None = Field(None, max_length=10000)


class ScheduleRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    id: PositiveInt
    version: PositiveInt
    started_at: NaiveDatetime | None
    ended_at: NaiveDatetime | None
    experiment_owner: Literal[
        "李紫燕", "徐佳乐", "都璐珩", "黄志诚", "王磊", "李天懿", "刘盼盼", "申钰", "谢名姣", "赵翊彤", "杨芯怡"
    ] | None
    experimenter: str | None = Field(max_length=255)
    experiment_progress: Literal["未开始", "进行中", "已完成", "已暂停", "已终止"] | None
    experiment_project_category: Literal["T200", "8K", "Fortebio", "Carterra", "体外活性", "Gator"] | None
    repeat: bool
    remark: str | None = Field(max_length=10000)


@router.post("/list")
def list_orders(data: ListRequest, db: Session = Depends(get_db)) -> dict:
    return success(service.list_rows(db, data.model_dump()))


@router.post("/create", dependencies=[require("discovery.affinity_detection.create", audit="新增亲和力检测")])
def create_order(
    data: str = Form(...),
    files: list[UploadFile] | None = File(None),
    db: Session = Depends(get_db),
    user: UserContext = Depends(get_user_context),
) -> dict:
    try:
        order = CreateRequest.model_validate_json(data)
    except ValidationError as exc:
        raise ValueError("请填写靶点名称，并检查订单字段的格式和长度") from exc
    return success(service.create_order(db, order.model_dump(), files or [], user.display_name or user.username))


@router.post("/schedule", dependencies=[require("discovery.affinity_detection.schedule", audit="保存亲和力检测排班")])
def save_schedule(data: ScheduleRequest, db: Session = Depends(get_db)) -> dict:
    return success(service.save_schedule(db, data.id, data.version, data.model_dump(exclude={"id", "version"})))


@router.post("/results", dependencies=[require("discovery.affinity_detection.result", audit="保存亲和力实验结果")])
def save_results(
    id: int = Form(gt=0),
    version: int = Form(gt=0),
    remove_ids: list[PositiveInt] | None = Form(None),
    files: list[UploadFile] | None = File(None),
    db: Session = Depends(get_db),
    user: UserContext = Depends(get_user_context),
) -> dict:
    return success(service.save_results(db, id, version, remove_ids or [], files or [], user.display_name or user.username))


@router.get("/files/{file_id}")
def download_file(file_id: PositiveInt, db: Session = Depends(get_db)) -> Response:
    path, name = service.file_download(db, file_id)
    return encrypted_download(db, path, name)
