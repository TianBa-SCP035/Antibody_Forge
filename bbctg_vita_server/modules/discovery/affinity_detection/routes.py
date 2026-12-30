import json
from datetime import datetime
from typing import Literal

from fastapi import APIRouter, Depends, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import Response
from pydantic import BaseModel, ConfigDict, Field, NaiveDatetime, PositiveInt, ValidationError, field_validator
from sqlalchemy.orm import Session
from starlette.concurrency import run_in_threadpool

from core.errors import ForbiddenError
from core.response import success
from db.session import get_db
from integrations.drm_service import encrypted_download
from modules.auth.external import CALLBACK_TOKEN_HEADER, require_affinity_caller
from modules.auth.permissions import UserContext, get_user_context, require
from modules.discovery.affinity_detection import service
from modules.system.audit_context import AuditAction
from modules.system.audit_routes import audit, audit_quiet

router = APIRouter(dependencies=[require("discovery.page.affinity_detection")])
receive_router = APIRouter(dependencies=[Depends(require_affinity_caller)])
RECEIVE_MAX_BYTES = 2 * 1024 * 1024
EXPERIMENT_OWNERS = {
    "李紫燕", "徐佳乐", "都璐珩", "黄志诚", "王磊", "李天懿", "刘盼盼", "申钰", "谢名姣", "赵翊彤", "杨芯怡",
}


class OrderFilters(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)
    target_name: str | None = Field(default=None, max_length=255)
    experiment_type: str | None = Field(default=None, max_length=128)
    project_level: str | None = Field(default=None, max_length=64)
    project_status: str | None = Field(default=None, max_length=64)
    project_status_exact: str | None = Field(default=None, max_length=64)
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


class ListRequest(OrderFilters):
    page: int = Field(default=1, ge=1)
    limit: int = Field(default=20, ge=1, le=200)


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


class ReceiveRequest(CreateRequest):
    model_config = ConfigDict(strict=True)
    target_name: str | None = Field(None, max_length=255)
    created_by: str | None = Field(None, max_length=128)

    @field_validator("is_customer_project", "sample_count", mode="before")
    @classmethod
    def _empty_to_none(cls, value: object) -> object:
        return None if isinstance(value, str) and not value.strip() else value

    @field_validator("ordered_at", mode="before")
    @classmethod
    def _parse_ordered_at(cls, value: object) -> object:
        if not isinstance(value, str):
            return value
        if not value.strip():
            return None
        try:
            return datetime.strptime(value.strip().replace("T", " "), "%Y-%m-%d %H:%M:%S")
        except ValueError as exc:
            raise ValueError("下单时间格式应为 YYYY-MM-DD HH:mm:ss") from exc


class ReceiveFile(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    fileName: str
    filePath: str


class ScheduleRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    id: PositiveInt
    version: PositiveInt
    started_at: NaiveDatetime | None
    ended_at: NaiveDatetime | None
    experiment_owner: str | None = Field(max_length=64)
    experimenter: str | None = Field(max_length=255)
    notebook_no: str | None = Field(default=None, max_length=128)
    instrument: str | None = Field(default=None, max_length=128)
    experiment_project_category: Literal["T200", "8K", "Fortebio", "Carterra", "体外活性", "Gator"] | None
    project_status: str | None = Field(default=None, max_length=64)
    repeat: bool
    remark: str | None = Field(max_length=10000)

    @field_validator("experiment_owner")
    @classmethod
    def _validate_experiment_owners(cls, value: str | None) -> str | None:
        """校验单人或以顿号分隔的多人名单。"""
        if value is None:
            return None
        names = [name.strip() for name in value.split("、")]
        if any(name not in EXPERIMENT_OWNERS for name in names):
            raise ValueError("实验负责人必须从名单中选择")
        return "、".join(dict.fromkeys(names))


@router.post("/list")
def list_orders(data: ListRequest, db: Session = Depends(get_db)) -> dict:
    return success(service.list_rows(db, data.model_dump()))


@router.post("/monthly-stats", dependencies=[audit_quiet("查询亲和力检测月度统计", "affinity_detection")])
def monthly_stats(data: OrderFilters, db: Session = Depends(get_db)) -> dict:
    """按下单年月统计所选状态，沿用列表的筛选和查看权限。"""
    return success(service.monthly_stats(db, data.model_dump()))


@router.post("/create", dependencies=[require("discovery.affinity_detection.create", audit="新增亲和力检测")])
def create_order() -> dict:
    raise ForbiddenError("页面新增已关闭")


@receive_router.post(
    "/receive",
    summary="外部系统接收亲和力检测订单",
    dependencies=[audit(AuditAction("discovery.affinity_detection.receive", "接收亲和力检测订单", "create", "affinity_detection"))],
    openapi_extra={
        "parameters": [{"in": "header", "name": CALLBACK_TOKEN_HEADER, "required": True, "schema": {"type": "string"}}],
        "requestBody": {"required": True, "content": {"application/json": {"schema": {
            "type": "object", "minProperties": 1, "additionalProperties": False, "properties": {
                "data": ReceiveRequest.model_json_schema(),
                "files": {"anyOf": [ReceiveFile.model_json_schema(), {
                    "type": "array", "maxItems": service.MAX_FILES, "items": ReceiveFile.model_json_schema(),
                }]},
            },
        }}}},
    },
)
async def receive_order(request: Request, db: Session = Depends(get_db)) -> dict:
    """鉴权后解析订单 JSON；有实验项目编号且已存在则更新，否则新建。"""
    if request.headers.get("content-type", "").split(";", 1)[0].strip().lower() != "application/json":
        raise HTTPException(status_code=415, detail="请使用 application/json 提交订单")
    raw = await request.body()
    if len(raw) > RECEIVE_MAX_BYTES:
        raise HTTPException(status_code=413, detail="订单请求体过大")
    try:
        body = json.loads(raw.decode("utf-8"))
    except (ValueError, RecursionError) as exc:
        raise ValueError("请求体必须是有效的 JSON") from exc
    if not isinstance(body, dict) or set(body) - {"data", "files"}:
        raise ValueError("请求体必须是 JSON 对象，只允许 data 和 files")
    attachments = body.get("files", [])
    if isinstance(attachments, dict):
        attachments = [attachments]
    if not isinstance(attachments, list):
        raise ValueError("files 必须是 JSON 对象或数组")
    if len(attachments) > service.MAX_FILES:
        raise ValueError(f"订单附件最多 {service.MAX_FILES} 个")
    if "data" not in body and not attachments:
        raise ValueError("请提交 data 对象或至少一份附件")
    try:
        order = ReceiveRequest.model_validate(body.get("data", {}))
        files = [ReceiveFile.model_validate(file).model_dump() for file in attachments]
    except ValidationError as exc:
        error = exc.errors(include_input=False)[0]
        field = ".".join(map(str, error["loc"]))
        raise ValueError(f"{field}: {error['msg']}" if field else "data 和附件项必须是 JSON 对象") from exc
    item = await run_in_threadpool(
        service.receive_external, db, order.model_dump(exclude={"created_by"}, exclude_unset=True), files,
        order.created_by, "created_by" in order.model_fields_set,
    )
    return success({
        "id": item["id"], "experiment_project_code": item["experiment_project_code"],
        "attachment_count": len(item["order_attachments"]),
    })


@router.post("/schedule", dependencies=[require("discovery.affinity_detection.schedule", audit="保存亲和力检测排班")])
def save_schedule(data: ScheduleRequest, db: Session = Depends(get_db)) -> dict:
    return success(service.save_schedule(
        db, data.id, data.version, data.model_dump(exclude={"id", "version"}, exclude_unset=True),
    ))


@router.post("/results", dependencies=[require("discovery.affinity_detection.result", audit="保存亲和力实验结果")])
def save_results(
    id: int = Form(gt=0),
    version: int = Form(gt=0),
    remove_ids: list[PositiveInt] | None = Form(None),
    files: list[UploadFile] | None = File(None),
    raw_files: list[UploadFile] | None = File(None),
    db: Session = Depends(get_db),
    user: UserContext = Depends(get_user_context),
) -> dict:
    return success(service.save_results(
        db, id, version, remove_ids or [], files or [], raw_files or [], user.display_name or user.username,
    ))


@router.get("/files/{file_id}")
def download_file(file_id: PositiveInt, db: Session = Depends(get_db)) -> Response:
    path, name = service.file_download(db, file_id)
    return encrypted_download(db, path, name)
