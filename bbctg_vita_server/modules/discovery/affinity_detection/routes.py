import json
from datetime import datetime
from typing import Literal

from fastapi import APIRouter, Depends, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import Response
from pydantic import BaseModel, ConfigDict, Field, NaiveDatetime, PositiveInt, ValidationError, field_validator
from sqlalchemy.orm import Session
from starlette.concurrency import run_in_threadpool
from starlette.exceptions import HTTPException as StarletteHTTPException

from core.errors import ForbiddenError
from core.response import success
from db.session import get_db
from integrations.drm_service import encrypted_download
from modules.auth.external import CALLBACK_TOKEN_HEADER, require_affinity_caller
from modules.auth.permissions import UserContext, get_user_context, require
from modules.discovery.affinity_detection import service
from modules.system.audit_context import AuditAction
from modules.system.audit_routes import audit

router = APIRouter(dependencies=[require("discovery.page.affinity_detection")])
receive_router = APIRouter(dependencies=[Depends(require_affinity_caller)])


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
    notebook_no: str | None = Field(default=None, max_length=128)
    instrument: str | None = Field(default=None, max_length=128)
    experiment_progress: Literal["未开始", "进行中", "已完成", "已暂停", "已终止"] | None
    experiment_project_category: Literal["T200", "8K", "Fortebio", "Carterra", "体外活性", "Gator"] | None
    repeat: bool
    remark: str | None = Field(max_length=10000)


def _receive_files(parts: list) -> list[dict]:
    """files 只接受一次 Text JSON：单个对象或对象数组，字段为 fileName、filePath。"""
    if not parts:
        return []
    if len(parts) > 1:
        raise ValueError("files 最多传一次")
    raw = parts[0]
    if not isinstance(raw, str):
        raise ValueError("files 请以 Text 传 JSON，不要上传文件内容")
    text = raw.strip()
    if not text:
        return []
    try:
        payload = json.loads(text)
    except json.JSONDecodeError as exc:
        raise ValueError("files 必须是 JSON 文本") from exc
    items = payload if isinstance(payload, list) else [payload]
    files = []
    for item in items:
        if not isinstance(item, dict) or set(item) != {"fileName", "filePath"}:
            raise ValueError("files 每项只能包含 fileName 和 filePath")
        name, path = item["fileName"], item["filePath"]
        if not isinstance(name, str) or not isinstance(path, str):
            raise ValueError("fileName 和 filePath 必须是字符串")
        files.append({"fileName": name, "filePath": path})
    return files


@router.post("/list")
def list_orders(data: ListRequest, db: Session = Depends(get_db)) -> dict:
    return success(service.list_rows(db, data.model_dump()))


@router.post("/create", dependencies=[require("discovery.affinity_detection.create", audit="新增亲和力检测")])
def create_order() -> dict:
    raise ForbiddenError("页面新增已关闭")


@receive_router.post(
    "/receive",
    summary="外部系统接收亲和力检测订单",
    dependencies=[audit(AuditAction("discovery.affinity_detection.receive", "接收亲和力检测订单", "create", "affinity_detection"))],
    openapi_extra={
        "parameters": [{"in": "header", "name": CALLBACK_TOKEN_HEADER, "required": True, "schema": {"type": "string"}}],
        "requestBody": {"required": True, "content": {"multipart/form-data": {"schema": {
            "type": "object", "minProperties": 1, "additionalProperties": False, "properties": {
                "data": {"type": "string", "contentMediaType": "application/json",
                         "contentSchema": ReceiveRequest.model_json_schema(), "description": "订单 JSON 字符串，各字段均可省略"},
                "files": {"type": "string", "contentMediaType": "application/json",
                          "description": "附件 JSON 文本，对象或数组，每项含 fileName、filePath"},
            },
        }}}},
    },
)
async def receive_order(request: Request, db: Session = Depends(get_db)) -> dict:
    """须携带专用令牌，无需登录。20 个业务字段均选填。files 以 Text 传 JSON。有实验项目编号且已存在则更新，否则新建。"""
    # 鉴权通过后才解析附件；限定字段名和个数，避免调用方传错名称却静默丢失附件。
    if request.headers.get("content-type", "").split(";", 1)[0].strip().lower() != "multipart/form-data":
        raise HTTPException(status_code=415, detail="请使用 multipart/form-data 提交订单")
    try:
        async with request.form(max_files=service.MAX_FILES, max_fields=2) as form:
            if set(form) - {"data", "files"}:
                raise ValueError("表单只允许 data 和 files，请将订单字段放入 data 的 JSON 中")
            data = form.get("data", "{}")
            if len(form.getlist("data")) > 1 or not isinstance(data, str):
                raise ValueError("data 必须是 JSON 文本，且最多传一次")
            files = _receive_files(form.getlist("files"))
            if "data" not in form and not files:
                raise ValueError("请提交 data 文本或 files 的 JSON 文本")
            try:
                order = ReceiveRequest.model_validate_json(data)
            except ValidationError as exc:
                error = exc.errors(include_input=False)[0]
                field = ".".join(map(str, error["loc"])) or "data"
                raise ValueError(f"{field}: {error['msg']}") from exc
            item = await run_in_threadpool(
                service.receive_external, db, order.model_dump(exclude={"created_by"}, exclude_unset=True), files,
                order.created_by, "created_by" in order.model_fields_set,
            )
    except StarletteHTTPException as exc:
        detail = str(exc.detail)
        if exc.status_code == 400:
            if detail.startswith("Too many fields"):
                detail = "表单文本项过多，请只保留一项 data 和一项 files"
            elif detail.startswith("Too many files"):
                detail = "files 请以 Text 传 JSON，不要上传文件内容"
            elif detail.startswith("Part exceeded maximum size"):
                detail = "表单文本过大，请检查 data 和 files 长度"
        raise HTTPException(status_code=exc.status_code, detail=detail) from exc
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
    db: Session = Depends(get_db),
    user: UserContext = Depends(get_user_context),
) -> dict:
    return success(service.save_results(db, id, version, remove_ids or [], files or [], user.display_name or user.username))


@router.get("/files/{file_id}")
def download_file(file_id: PositiveInt, db: Session = Depends(get_db)) -> Response:
    path, name = service.file_download(db, file_id)
    return encrypted_download(db, path, name)
