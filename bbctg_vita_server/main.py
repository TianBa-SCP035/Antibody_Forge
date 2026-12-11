import logging
import sys
from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI
from fastapi.middleware.cors import CORSMiddleware

from api import API_PREFIX, api_router, api_routes
from core.config import get_settings
from core.errors import setup_exception_handlers
from core.logging import setup_logging
from db.session import SessionLocal, engine
from jobs.lock import job_lock
from jobs.registry import start_scheduler
from modules.immunology.target_case import apply_serum_target_name_uppercase
from modules.system.audit import setup_audit_middleware
from modules.system.audit_config import load_database_field_labels
from modules.system.audit_coverage import warn_unclassified_write_routes
from modules.system.audit_middleware import bind_route_audit

logger = logging.getLogger(__name__)


def _uppercase_serum_target_names() -> None:
    """生产库启动时把已有小写靶点名改成大写。local/test/prod 同库，只在 prod 跑一次。"""
    if "pytest" in sys.modules:
        return
    settings = get_settings()
    if settings.app_env != "prod" or engine.dialect.name != "mysql":
        return
    try:
        with job_lock("serum_target_name_upper") as acquired:
            if not acquired:
                return
            db = SessionLocal()
            try:
                apply_serum_target_name_uppercase(db)
                db.commit()
            except Exception:
                db.rollback()
                logger.exception("免疫实验靶点名改大写失败")
            finally:
                db.close()
    except Exception:
        logger.exception("免疫实验靶点名改大写失败")


def create_app() -> FastAPI:
    settings = get_settings()
    problems = settings.runtime_problems()
    if problems:
        raise RuntimeError("生产配置不完整：" + "；".join(problems))

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        load_database_field_labels(engine)
        warn_unclassified_write_routes(api_routes())
        _uppercase_serum_target_names()
        if settings.should_start_scheduler:
            start_scheduler()
        yield

    app = FastAPI(
        title=settings.app_name,
        debug=settings.debug,
        lifespan=lifespan,
        dependencies=[Depends(bind_route_audit)],
    )

    if settings.cors_origin_list:
        app.add_middleware(
            CORSMiddleware,
            allow_origins=settings.cors_origin_list,
            allow_credentials=True,
            allow_methods=["*"],
            allow_headers=["*"],
        )

    setup_exception_handlers(app)
    setup_logging(app)
    setup_audit_middleware(app)
    app.include_router(api_router, prefix=API_PREFIX)

    return app
