from fastapi import APIRouter, Depends, File, Form, Path, UploadFile
from fastapi.responses import Response
from sqlalchemy.orm import Session

from core.response import success
from db.session import get_db
from integrations.drm_service import encrypted_download
from models.system import SysUser
from modules.auth.dependencies import actor_name, get_current_user
from modules.auth.permissions import require
from modules.discovery.phage import service

router = APIRouter(dependencies=[require("discovery.page.phage")])


@router.get("/list")
def list_records(db: Session = Depends(get_db)) -> dict:
    return success(service.list_records(db))


@router.get("/{record_id}/workbench", dependencies=[require("discovery.page.workbench")])
def workbench_detail(record_id: int = Path(gt=0), db: Session = Depends(get_db)) -> dict:
    return success(service.workbench_detail(db, record_id))


@router.post("/create", dependencies=[require("discovery.phage.create", audit="新增噬菌体记录")])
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


@router.post("/expand", dependencies=[require("discovery.phage.create", audit="展开并新增噬菌体记录")])
def expand_record(
    record_id: int = Form(gt=0),
    revision: str = Form(min_length=64, max_length=64),
    payload: str = Form(...),
    removed: str = Form("{}"),
    detection_qc: list[UploadFile] = File(default=[]),
    sequencing_qc: list[UploadFile] = File(default=[]),
    ngs_qc: list[UploadFile] = File(default=[]),
    db: Session = Depends(get_db),
    user: SysUser = Depends(get_current_user),
) -> dict:
    uploads = {"detection_qc": detection_qc, "sequencing_qc": sequencing_qc, "ngs_qc": ngs_qc}
    return success(service.expand_record(db, record_id, revision, payload, uploads, removed, actor_name(user)))


@router.post("/update", dependencies=[require("discovery.phage.edit", audit="编辑噬菌体记录")])
def update_record(
    record_id: int = Form(gt=0),
    revision: str = Form(min_length=64, max_length=64),
    payload: str = Form(...),
    removed: str = Form("{}"),
    detection_qc: list[UploadFile] = File(default=[]),
    sequencing_qc: list[UploadFile] = File(default=[]),
    ngs_qc: list[UploadFile] = File(default=[]),
    db: Session = Depends(get_db),
) -> dict:
    uploads = {"detection_qc": detection_qc, "sequencing_qc": sequencing_qc, "ngs_qc": ngs_qc}
    return success(service.update_record(db, record_id, revision, payload, uploads, removed))


@router.get("/files/{record_id}/{field}/{index}")
def download(record_id: int, field: str, index: int, db: Session = Depends(get_db)) -> Response:
    path, name = service.attachment(db, record_id, field, index)
    return encrypted_download(db, path, name)
