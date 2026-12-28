from pathlib import Path
from typing import Any, Literal

from fastapi import APIRouter, BackgroundTasks, Depends, File, Form, HTTPException, Query, UploadFile
from fastapi.responses import FileResponse, Response
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.orm import Session

from core.response import success
from db.session import get_db
from integrations.drm_service import IMAGE_PREVIEW_SUFFIXES, PREVIEW_HEADERS, PreviewHeader, encrypted_download, remove_temp_file
from models.system import SysUser
from modules.auth.dependencies import actor_name, get_current_user
from modules.auth.permissions import UserContext, get_user_context, permission_denied, require
from modules.discovery.permissions import VIEW_POSITIVE_RATE
from modules.discovery.synthesis_progress import affinity_files, order_files, positive_rate, service
from modules.shipping import service as shipping
from modules.system.audit_routes import audit_quiet
from utils.filter_values import DEFAULT_RECORDED_TARGET_LIMIT, MAX_RECORDED_TARGET_LIMIT
from utils.model_fields import fields_request_model

router = APIRouter()
SYNTHESIS_VIEW_PERMISSION = "discovery.page.synthesis_progress"
SYNTHESIS_EDIT_PERMISSION = "discovery.synthesis_progress.edit"
SYNTHESIS_PM_EDIT_PERMISSION = "discovery.synthesis_progress.pm_edit"
SYNTHESIS_ENG_EDIT_PERMISSION = "discovery.synthesis_progress.eng_edit"
SYNTHESIS_AFFINITY_EDIT_PERMISSION = "discovery.synthesis_progress.affinity_edit"
SYNTHESIS_FLOW_EDIT_PERMISSION = "discovery.synthesis_progress.flow_edit"
SYNTHESIS_CELL_LINE_EDIT_PERMISSION = "discovery.synthesis_progress.cell_line_edit"
PERMISSION_SCOPES = {
    SYNTHESIS_EDIT_PERMISSION: "full",
    SYNTHESIS_PM_EDIT_PERMISSION: "pm",
    SYNTHESIS_ENG_EDIT_PERMISSION: "eng",
    SYNTHESIS_AFFINITY_EDIT_PERMISSION: "affinity",
    SYNTHESIS_FLOW_EDIT_PERMISSION: "flow",
    SYNTHESIS_CELL_LINE_EDIT_PERMISSION: "cell_line",
}
ANY_EDIT_PERMISSIONS = tuple(PERMISSION_SCOPES)
CLAIM_PERMISSIONS = (SYNTHESIS_EDIT_PERMISSION, SYNTHESIS_PM_EDIT_PERMISSION)
ARRANGE_PERMISSIONS = (SYNTHESIS_EDIT_PERMISSION, SYNTHESIS_PM_EDIT_PERMISSION, SYNTHESIS_ENG_EDIT_PERMISSION)
AFFINITY_FILE_PERMISSIONS = (
    SYNTHESIS_EDIT_PERMISSION,
    SYNTHESIS_PM_EDIT_PERMISSION,
    SYNTHESIS_AFFINITY_EDIT_PERMISSION,
    SYNTHESIS_FLOW_EDIT_PERMISSION,
)
_RATE_KEYS = ("affinity_positive_rate", "flow_positive_rate")


SynthesisFields = fields_request_model("SynthesisOrderFields", service.FIELDS)


class SynthesisSaveRequest(SynthesisFields):
    id: int | None = Field(default=None, gt=0)


class SynthesisListRequest(BaseModel):
    model_config = ConfigDict(extra="allow")

    view_group: (
        Literal["wait_order", "synthesizing", "assay", "completed", "engineering", "cancelled"]
        | None
    ) = None
    quick_filter: Literal["unassigned", "has_drift"] | None = None
    # 流式待检测页只出流式相关状态，不含流式不适用。合成与验证不传，传 false 也不锁。
    flow_pending: bool = False


class SynthesisColumnValuesRequest(SynthesisListRequest):
    field: str = Field(min_length=1, max_length=64)
    value_keyword: str = Field(default="", max_length=128)
    value_limit: int = Field(default=200, ge=1, le=1000)
    value_order: Literal["value", "value_desc", "recent"] = "value"


class SynthesisBatchSaveRequest(BaseModel):
    items: list[SynthesisFields] = Field(min_length=1)
    confirm_complete: bool = False


class SynthesisIdRequest(BaseModel):
    id: int = Field(gt=0)


class SynthesisReorderRequest(BaseModel):
    moved_id: int = Field(gt=0)
    target_id: int = Field(gt=0)


class SynthesisAdoptRequest(BaseModel):
    id: int = Field(gt=0)
    fields: list[str] | None = None


class SynthesisCheckRemoteRequest(BaseModel):
    ids: list[int] = Field(default_factory=list)


def _user_scopes(context: UserContext) -> frozenset[str]:
    return frozenset(scope for permission, scope in PERMISSION_SCOPES.items() if context.allows(permission))


def _visible(data, scopes: frozenset[str]):
    if "full" in scopes:
        return data
    return service.mask_synthetic_corp(data, keep_engineering_rows="eng" in scopes)


def _strip_positive_rates(data: Any) -> Any:
    """没有查看码时去掉这两个键。空字符串也要去掉，避免和「有键但没文件」混在一起。"""
    if isinstance(data, list):
        return [_strip_positive_rates(item) for item in data]
    if not isinstance(data, dict):
        return data
    return {
        key: _strip_positive_rates(value) if key == "items" else value
        for key, value in data.items()
        if key not in _RATE_KEYS
    }


def _visible_to(data, scopes: frozenset[str], context: UserContext):
    shown = _visible(data, scopes)
    if VIEW_POSITIVE_RATE in context.permissions:
        return shown
    return _strip_positive_rates(shown)


def _save_confirming(db: Session, fn, scopes: frozenset[str], context: UserContext) -> dict:
    """保存会让整单完成时先回滚，返回 needs_confirm 让前端弹确认，用户确认后带 confirm_complete 重提。"""
    try:
        return success(_visible_to(fn(), scopes, context))
    except service.CompletionConfirmRequired as exc:
        db.rollback()
        return success({"needs_confirm": True, "message": str(exc)})


@router.post("/list", dependencies=[require(SYNTHESIS_VIEW_PERMISSION)])
def list_synthesis_orders(
    data: SynthesisListRequest | None = None,
    db: Session = Depends(get_db),
    context: UserContext = Depends(get_user_context),
) -> dict:
    scopes = _user_scopes(context)
    payload = data.model_dump() if data else {}
    result = service.get_list(db, payload if "full" in scopes else service.without_corp_query(payload))
    return success(_visible_to(result, scopes, context))


@router.post("/column_values", dependencies=[require(SYNTHESIS_VIEW_PERMISSION)])
def synthesis_column_values(
    data: SynthesisColumnValuesRequest,
    db: Session = Depends(get_db),
    context: UserContext = Depends(get_user_context),
) -> dict:
    scopes = _user_scopes(context)
    payload = data.model_dump()
    if "full" not in scopes:
        if payload["field"] == "synthetic_corp":
            raise HTTPException(status_code=403, detail="没有权限查看合成公司")
        payload = service.without_corp_query(payload)
    return success(service.get_column_values(db, payload))


@router.get("/options", dependencies=[require(SYNTHESIS_VIEW_PERMISSION)])
def synthesis_options(
    db: Session = Depends(get_db),
    context: UserContext = Depends(get_user_context),
) -> dict:
    options = service.get_options(db)
    if not _user_scopes(context).intersection({"full", "eng"}):
        options["synthetic_corps"] = []
    return success(options)


@router.get("/recorded_targets", dependencies=[require(SYNTHESIS_VIEW_PERMISSION)])
def synthesis_recorded_targets(
    keyword: str = Query(default="", max_length=128),
    limit: int = Query(default=DEFAULT_RECORDED_TARGET_LIMIT, ge=1, le=MAX_RECORDED_TARGET_LIMIT),
    db: Session = Depends(get_db),
) -> dict:
    return success({"items": service.search_recorded_targets(db, keyword, limit)})


@router.post(
    "/check_remote",
    dependencies=[require(SYNTHESIS_VIEW_PERMISSION), audit_quiet("核对外部合成订单", "synthesis_progress")],
)
def check_remote_orders(
    data: SynthesisCheckRemoteRequest,
    db: Session = Depends(get_db),
    context: UserContext = Depends(get_user_context),
) -> dict:
    result = service.check_remote_for_local_rows(db, data.ids)
    return success(_visible(result, _user_scopes(context)))


@router.post(
    "/save",
    dependencies=[require(*ANY_EDIT_PERMISSIONS, SYNTHESIS_VIEW_PERMISSION, audit="保存合成与验证单")],
)
def save_synthesis_order(
    data: SynthesisSaveRequest,
    db: Session = Depends(get_db),
    current_user: SysUser = Depends(get_current_user),
    context: UserContext = Depends(get_user_context),
) -> dict:
    scopes = _user_scopes(context)
    payload = data.model_dump(exclude_unset=True)
    confirm_complete = bool(payload.pop("confirm_complete", False))
    writable = {key for key in payload if key in service.FIELDS}
    if not scopes and (payload.get("id") in (None, "") or writable != {service.SYNTHESIS_REMARK_FIELD}):
        raise permission_denied(ANY_EDIT_PERMISSIONS[0])
    return _save_confirming(
        db,
        lambda: service.save(
            db,
            payload,
            created_by=actor_name(current_user),
            scopes=scopes,
            require_fields=True,
            confirm_complete=confirm_complete,
        ),
        scopes,
        context,
    )


@router.post("/save_batch", dependencies=[require(*ANY_EDIT_PERMISSIONS, audit="批量保存合成与验证单")])
def save_synthesis_order_batch(
    data: SynthesisBatchSaveRequest,
    db: Session = Depends(get_db),
    current_user: SysUser = Depends(get_current_user),
    context: UserContext = Depends(get_user_context),
) -> dict:
    scopes = _user_scopes(context)
    payload = {"items": [item.model_dump(exclude_unset=True) for item in data.items]}
    return _save_confirming(
        db,
        lambda: service.save_batch(
            db,
            payload,
            created_by=actor_name(current_user),
            scopes=scopes,
            require_fields=True,
            confirm_complete=data.confirm_complete,
        ),
        scopes,
        context,
    )


@router.post("/claim", dependencies=[require(*CLAIM_PERMISSIONS, audit="认领合成与验证结果")])
def claim_synthesis_order(
    data: SynthesisIdRequest,
    db: Session = Depends(get_db),
    current_user: SysUser = Depends(get_current_user),
    context: UserContext = Depends(get_user_context),
) -> dict:
    scopes = _user_scopes(context)
    return success(_visible(service.claim_order(db, data.id, actor_name(current_user), scopes=scopes), scopes))


@router.post("/reorder", dependencies=[require(*ARRANGE_PERMISSIONS, audit="调整合成与验证排序")])
def reorder_synthesis_orders(
    data: SynthesisReorderRequest,
    db: Session = Depends(get_db),
    current_user: SysUser = Depends(get_current_user),
    context: UserContext = Depends(get_user_context),
) -> dict:
    scopes = _user_scopes(context)
    result = service.reorder(db, data.moved_id, data.target_id, scopes=scopes, actor_name=actor_name(current_user))
    return success(_visible_to(result, scopes, context))


@router.post("/delete", dependencies=[require(*ARRANGE_PERMISSIONS, audit="删除合成与验证单")])
def delete_synthesis_order(
    data: SynthesisIdRequest,
    db: Session = Depends(get_db),
    current_user: SysUser = Depends(get_current_user),
    context: UserContext = Depends(get_user_context),
) -> dict:
    service.delete(db, data.id, scopes=_user_scopes(context), actor_name=actor_name(current_user))
    return success({"message": "删除成功"})


@router.post("/adopt_source", dependencies=[require(SYNTHESIS_EDIT_PERMISSION, audit="采用合成与验证外部来源变更")])
def adopt_synthesis_source(
    data: SynthesisAdoptRequest,
    db: Session = Depends(get_db),
) -> dict:
    return success(service.adopt_source(db, data.id, data.fields))


@router.post("/sync_now", dependencies=[require(SYNTHESIS_EDIT_PERMISSION, audit="同步外部合成订单")])
def sync_synthesis_orders_now(
    db: Session = Depends(get_db),
) -> dict:
    return success(service.sync_from_one(db))


@router.post("/export_list", dependencies=[require(SYNTHESIS_VIEW_PERMISSION)])
def export_synthesis_order_list(
    data: SynthesisListRequest | None = None,
    db: Session = Depends(get_db),
    context: UserContext = Depends(get_user_context),
) -> Response:
    from utils.excel import xlsx_response

    scopes = _user_scopes(context)
    hide_corp = "full" not in scopes
    payload = data.model_dump() if data else {}
    output, filename = service.export_list_workbook(
        db,
        service.without_corp_query(payload) if hide_corp else payload,
        hide_corp=hide_corp,
        keep_engineering_rows="eng" in scopes,
    )
    return xlsx_response(db, output, filename)


@router.get("/transfection_pairs", dependencies=[require(SYNTHESIS_VIEW_PERMISSION)])
def synthesis_transfection_pairs(
    id: int = Query(gt=0),
    db: Session = Depends(get_db),
) -> dict:
    return success(order_files.transfection_pairs(db, id))


@router.get("/shipping", dependencies=[require(SYNTHESIS_VIEW_PERMISSION)])
def shipping_records(id: int = Query(gt=0), db: Session = Depends(get_db)) -> dict:
    return success(shipping.details(db, order_files._order(db, id)))


@router.post("/shipping/query", dependencies=[
    require(SYNTHESIS_VIEW_PERMISSION), audit_quiet("向合成公司查询发货信息", "synthesis_progress")
])
def query_shipping(id: int = Query(gt=0), db: Session = Depends(get_db),
                   context: UserContext = Depends(get_user_context)) -> dict:
    row = order_files._order(db, id)
    if row.supply_mode != shipping.SUPPLY_MODE_ARRIVAL:
        raise ValueError("仅合成到货订单支持查询")
    message = shipping.pull(db, *shipping.identity(row))
    db.refresh(row)
    return success(_visible({"records": shipping.details(db, row), "message": message,
                             "row": service.serialize_order(row)}, _user_scopes(context)))


@router.get("/plate_layout", dependencies=[require(SYNTHESIS_VIEW_PERMISSION)])
def synthesis_plate_layout(
    id: int = Query(gt=0),
    db: Session = Depends(get_db),
) -> Response:
    from utils.excel import xlsx_response

    output, filename = order_files.export_plate_layout(db, id)
    return xlsx_response(db, output, filename)


@router.get("/plate_layout/preview", dependencies=[require(SYNTHESIS_VIEW_PERMISSION)])
def synthesis_plate_layout_preview(
    id: int = Query(gt=0),
    db: Session = Depends(get_db),
) -> dict:
    return success(order_files.plate_layout_preview(db, id))


@router.post(
    "/plate_layout/query",
    dependencies=[require(SYNTHESIS_VIEW_PERMISSION), audit_quiet("向合成公司查询上清板布局", "synthesis_progress")],
)
def synthesis_plate_layout_query(
    id: int = Query(gt=0),
    db: Session = Depends(get_db),
    context: UserContext = Depends(get_user_context),
) -> dict:
    return success(_visible(order_files.query_plate_layout(db, id), _user_scopes(context)))


def _require_channel_edit(context: UserContext, kind: str | None) -> None:
    if affinity_files.is_shared_result(kind):
        if not context.allows(*AFFINITY_FILE_PERMISSIONS):
            raise permission_denied(SYNTHESIS_EDIT_PERMISSION)
        return
    if affinity_files.is_flow_result(kind):
        if not context.allows(SYNTHESIS_EDIT_PERMISSION, SYNTHESIS_FLOW_EDIT_PERMISSION):
            raise permission_denied(SYNTHESIS_FLOW_EDIT_PERMISSION)
        return
    if not context.allows(SYNTHESIS_EDIT_PERMISSION, SYNTHESIS_AFFINITY_EDIT_PERMISSION):
        raise permission_denied(SYNTHESIS_AFFINITY_EDIT_PERMISSION)


def _files_payload(db: Session, order_id: int, files: list, context: UserContext) -> dict:
    payload = {
        "files": files,
        **affinity_files.order_result_dates(db, order_id),
    }
    if VIEW_POSITIVE_RATE in context.permissions:
        payload.update(positive_rate.for_order(db, order_id))
    return payload


@router.post("/files/list", dependencies=[require(SYNTHESIS_VIEW_PERMISSION)])
def list_affinity_files(
    data: SynthesisIdRequest,
    db: Session = Depends(get_db),
    context: UserContext = Depends(get_user_context),
) -> dict:
    return success(_files_payload(db, data.id, affinity_files.list_files(db, data.id), context))


@router.post(
    "/files/upload",
    dependencies=[require(*AFFINITY_FILE_PERMISSIONS, audit="上传合成验证文件")],
)
def upload_affinity_file(
    order_id: int = Form(gt=0),
    file: UploadFile = File(...),
    file_kind: str = Form(""),
    batch: str = Form(""),
    folder_name: str = Form(""),
    db: Session = Depends(get_db),
    current_user: SysUser = Depends(get_current_user),
    context: UserContext = Depends(get_user_context),
) -> dict:
    channel = affinity_files.normalize_channel(file_kind)
    _require_channel_edit(context, channel)
    saved = affinity_files.upload_file(
        db,
        order_id,
        file,
        uploaded_by=actor_name(current_user),
        channel=channel,
        batch=batch,
        folder_name=folder_name,
    )
    payload = _files_payload(db, order_id, saved, context)
    return success(affinity_files.with_raw_data_notice(payload, db, order_id, channel))


@router.post(
    "/files/delete",
    dependencies=[require(*AFFINITY_FILE_PERMISSIONS, audit="删除合成验证文件")],
)
def delete_affinity_file(
    data: SynthesisIdRequest,
    db: Session = Depends(get_db),
    context: UserContext = Depends(get_user_context),
) -> dict:
    record = affinity_files.load_file(db, data.id)
    _require_channel_edit(context, record.file_kind)
    order_id = record.order_id
    removed = affinity_files.delete_file(db, data.id)
    return success(_files_payload(db, order_id, removed, context))


@router.get("/files/raw-folder/{file_id}", dependencies=[require(SYNTHESIS_VIEW_PERMISSION)])
def download_raw_folder(file_id: int, db: Session = Depends(get_db)) -> Response:
    content, name = affinity_files.raw_folder_zip(db, file_id)
    return encrypted_download(db, content, name)


@router.get("/files/{file_id}", dependencies=[require(SYNTHESIS_VIEW_PERMISSION)])
def download_affinity_file(
    file_id: int,
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db),
    preview: PreviewHeader = False,
) -> Response:
    path, name = affinity_files.file_download(db, file_id)
    if not preview or Path(name).suffix.lower() not in IMAGE_PREVIEW_SUFFIXES | {
        ".xls", ".xlsx", ".csv", ".ppt", ".pptx", ".docx", ".pdf", ".txt", ".seq", ".fa", ".fasta",
        ".md", ".log", ".mp4", ".webm", ".ogg", ".ogv", ".mov",
    }:
        return encrypted_download(db, path, name)
    path, name, temp = affinity_files.open_client_file(db, file_id)
    if temp is not None:
        background_tasks.add_task(remove_temp_file, temp)
    return FileResponse(path, filename=name, headers=PREVIEW_HEADERS)
