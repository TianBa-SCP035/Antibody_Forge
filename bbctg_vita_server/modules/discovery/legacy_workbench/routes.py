from fastapi import APIRouter, Depends
from pydantic import BaseModel, ConfigDict
from sqlalchemy.orm import Session

from core.response import success
from db.session import get_db
from modules.auth.permissions import require
from modules.discovery.legacy_workbench import service

router = APIRouter()
PAGE_PERMISSION = "discovery.page.legacy_workbench"


class ListRequest(BaseModel):
    model_config = ConfigDict(extra="allow")


@router.post("/list", dependencies=[require(PAGE_PERMISSION)])
def list_rows(data: ListRequest | None = None, db: Session = Depends(get_db)) -> dict:
    return success(service.get_list(db, data.model_dump() if data else {}))
