from fastapi import APIRouter, Depends, File, Form, UploadFile
from fastapi.responses import Response
from sqlalchemy.orm import Session

from core.response import success
from db.session import get_db
from integrations.drm_service import encrypted_download
from models.system import SysUser
from modules.auth.dependencies import actor_name, get_current_user
from modules.auth.permissions import require
from modules.discovery.phage import service
from modules.system.audit_context import AuditAction
from modules.system.audit_routes import audit

router = APIRouter(dependencies=[require("discovery.page.workbench")])


@router.get("/list")
def list_records(db: Session = Depends(get_db)) -> dict:
    return success(service.list_records(db))


@router.post("/create", dependencies=[
    require("discovery.workbench.edit", "discovery.workbench.immune_edit"),
    audit(AuditAction("discovery.phage.create", "新增噬菌体记录", "create", "discovery_phage")),
])
def create_record(
    payload: str = Form(...),
    detection_qc: list[UploadFile] = File(default=[]),
    sequencing_qc: list[UploadFile] = File(default=[]),
    ngs_qc: list[UploadFile] = File(default=[]),
    db: Session = Depends(get_db),
    user: SysUser = Depends(get_current_user),
) -> dict:
    uploads = {"detection_qc": detection_qc, "sequencing_qc": sequencing_qc, "ngs_qc": ngs_qc}
    return success(service.create_record(db, payload, uploads, actor_name(user)))


@router.get("/files/{record_id}/{field}/{index}")
def download(record_id: int, field: str, index: int, db: Session = Depends(get_db)) -> Response:
    path, name = service.attachment(db, record_id, field, index)
    return encrypted_download(db, path, name)
