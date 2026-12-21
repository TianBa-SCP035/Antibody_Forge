from fastapi import APIRouter, Depends
from pydantic import BaseModel, ConfigDict
from sqlalchemy.orm import Session

from core.response import success
from db.session import get_db
from models.system import SysUser
from modules.auth.dependencies import get_current_user
from modules.auth.permissions import require
from modules.molecular_cell.lnp import handoff
from modules.system.audit_routes import audit_quiet
from utils.excel import xlsx_response

router = APIRouter()
PAGE_PERMISSION = "serum.page.detail"
EDIT_PERMISSION = "serum.lnp_handoff.edit"
EDIT_PERMISSIONS = (EDIT_PERMISSION, "serum.project.edit", "serum.project.edit_all")


class ListRequest(BaseModel):
    model_config = ConfigDict(extra="ignore")
    week_start: str | None = None


class ConfirmRequest(BaseModel):
    model_config = ConfigDict(extra="ignore")
    source_key: str
    week_start: str | None = None


class RemarkRequest(BaseModel):
    model_config = ConfigDict(extra="ignore")
    source_key: str
    week_start: str | None = None
    remark: str | None = None


class ExportRequest(BaseModel):
    model_config = ConfigDict(extra="ignore")
    week_start: str | None = None
    source_keys: list[str] | None = None


class ManualRequest(BaseModel):
    model_config = ConfigDict(extra="ignore")
    week_start: str | None = None
    source_key: str | None = None
    order_kind: str | None = None
    project_code: str | None = None
    target_name: str | None = None
    species: str | None = None
    single_amount: str | None = None
    adjuvant_name: str | None = None
    lnp_prep_volume: str | None = None
    owner_name: str | None = None
    mouse_count: str | None = None
    cage_position: str | None = None
    lipid: str | None = None
    other_component: str | None = None
    rna_kind: str | None = None
    segment_choice: str | None = None
    dose_date: str | None = None
    remark: str | None = None


def _viewer_name(user: SysUser) -> str:
    return (user.display_name or "").strip()


@router.post("/list", dependencies=[require(PAGE_PERMISSION)])
def list_rows(
    data: ListRequest | None = None,
    db: Session = Depends(get_db),
    current_user: SysUser = Depends(get_current_user),
) -> dict:
    payload = data.model_dump() if data else {}
    return success(handoff.list_handoff(db, payload.get("week_start"), viewer=_viewer_name(current_user)))


@router.post("/manual", dependencies=[
    require(PAGE_PERMISSION), require(*EDIT_PERMISSIONS), audit_quiet("手填免疫LNP", "lnp_handoff"),
])
def add_manual(
    data: ManualRequest,
    db: Session = Depends(get_db),
    current_user: SysUser = Depends(get_current_user),
) -> dict:
    return success(handoff.add_manual(
        db, data.model_dump(exclude_unset=True), actor=_viewer_name(current_user),
    ))


@router.post("/remark", dependencies=[
    require(PAGE_PERMISSION), require(*EDIT_PERMISSIONS), audit_quiet("保存免疫LNP中转备注", "lnp_handoff"),
])
def save_remark(
    data: RemarkRequest,
    db: Session = Depends(get_db),
    current_user: SysUser = Depends(get_current_user),
) -> dict:
    return success(handoff.save_handoff_remark(
        db, data.source_key, data.week_start, data.remark, actor=_viewer_name(current_user),
    ))


@router.post("/confirm", dependencies=[
    require(PAGE_PERMISSION), require(*EDIT_PERMISSIONS), audit_quiet("确认免疫LNP下单", "lnp_handoff"),
])
def confirm_row(
    data: ConfirmRequest,
    db: Session = Depends(get_db),
    current_user: SysUser = Depends(get_current_user),
) -> dict:
    return success(handoff.confirm_handoff(
        db, data.source_key, data.week_start, actor=_viewer_name(current_user),
    ))


@router.post("/delete", dependencies=[
    require(PAGE_PERMISSION), require(*EDIT_PERMISSIONS), audit_quiet("删除免疫LNP中转", "lnp_handoff"),
])
def delete_row(
    data: ConfirmRequest,
    db: Session = Depends(get_db),
    current_user: SysUser = Depends(get_current_user),
) -> dict:
    return success(handoff.delete_handoff(
        db, data.source_key, data.week_start, actor=_viewer_name(current_user),
    ))


@router.post("/restore", dependencies=[
    require(PAGE_PERMISSION), require(*EDIT_PERMISSIONS), audit_quiet("恢复免疫LNP中转", "lnp_handoff"),
])
def restore_row(
    data: ConfirmRequest,
    db: Session = Depends(get_db),
    current_user: SysUser = Depends(get_current_user),
) -> dict:
    return success(handoff.restore_handoff(
        db, data.source_key, data.week_start, actor=_viewer_name(current_user),
    ))


@router.post("/export", dependencies=[require(PAGE_PERMISSION)])
def export_rows(
    data: ExportRequest | None = None,
    db: Session = Depends(get_db),
):
    payload = data.model_dump() if data else {}
    output, filename = handoff.export_handoff(db, payload.get("week_start"), payload.get("source_keys"), require_all=True)
    return xlsx_response(db, output, filename)
