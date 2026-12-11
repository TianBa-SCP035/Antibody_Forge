import logging
import sys
from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import text

from api import API_PREFIX, api_router, api_routes
from core.config import get_settings
from core.errors import setup_exception_handlers
from core.logging import setup_logging
from db.session import SessionLocal, engine
from jobs.lock import job_lock
from jobs.registry import start_scheduler
from modules.discovery.synthesis_progress.complete_one_order import apply_synthesis_order_complete
from modules.immunology.target_case import apply_serum_target_name_uppercase
from modules.system.audit import setup_audit_middleware
from modules.system.audit_config import load_database_field_labels
from modules.system.audit_coverage import warn_unclassified_write_routes
from modules.system.audit_middleware import bind_route_audit

logger = logging.getLogger(__name__)

_RNA_KIND_EXISTS = text(
    "SELECT COUNT(*) FROM information_schema.COLUMNS "
    "WHERE TABLE_SCHEMA = DATABASE() "
    "AND TABLE_NAME = 'serum_imm_step' "
    "AND COLUMN_NAME = 'rna_kind'"
)
_RNA_KIND_ADD_INSTANT = text(
    "ALTER TABLE serum_imm_step "
    "ADD COLUMN rna_kind VARCHAR(64) NULL COMMENT 'RNA种类' AFTER other_component, "
    "ALGORITHM=INSTANT"
)
_RNA_KIND_ADD_INPLACE = text(
    "ALTER TABLE serum_imm_step "
    "ADD COLUMN rna_kind VARCHAR(64) NULL COMMENT 'RNA种类' AFTER other_component, "
    "ALGORITHM=INPLACE, LOCK=NONE"
)
_GROUP_B_PLASMID_EXISTS = text(
    "SELECT COUNT(*) FROM information_schema.COLUMNS "
    "WHERE TABLE_SCHEMA = DATABASE() "
    "AND TABLE_NAME = 'molecular_group_b_order' "
    "AND COLUMN_NAME = 'inbound_plasmid_name'"
)
_GROUP_B_PLASMID_ADD_INSTANT = text(
    "ALTER TABLE molecular_group_b_order "
    "ADD COLUMN inbound_plasmid_name VARCHAR(255) NULL COMMENT '入库质粒名称' "
    "AFTER build_need_type, "
    "ALGORITHM=INSTANT"
)
_GROUP_B_PLASMID_ADD_INPLACE = text(
    "ALTER TABLE molecular_group_b_order "
    "ADD COLUMN inbound_plasmid_name VARCHAR(255) NULL COMMENT '入库质粒名称' "
    "AFTER build_need_type, "
    "ALGORITHM=INPLACE, LOCK=NONE"
)
_ANTIGEN_RNA_KIND_EXISTS = text(
    "SELECT COUNT(*) FROM information_schema.COLUMNS "
    "WHERE TABLE_SCHEMA = DATABASE() "
    "AND TABLE_NAME = 'serum_imm_antigen' "
    "AND COLUMN_NAME = 'rna_kind'"
)
_ANTIGEN_RNA_KIND_ADD_INSTANT = text(
    "ALTER TABLE serum_imm_antigen "
    "ADD COLUMN rna_kind VARCHAR(64) NULL COMMENT 'RNA种类' AFTER other_component, "
    "ALGORITHM=INSTANT"
)
_ANTIGEN_RNA_KIND_ADD_INPLACE = text(
    "ALTER TABLE serum_imm_antigen "
    "ADD COLUMN rna_kind VARCHAR(64) NULL COMMENT 'RNA种类' AFTER other_component, "
    "ALGORITHM=INPLACE, LOCK=NONE"
)


def _ensure_serum_step_rna_kind() -> None:
    """local/test/prod 同库。缺 rna_kind 时只加这一列，已有则跳过。"""
    if "pytest" in sys.modules:
        return
    settings = get_settings()
    if settings.app_env != "prod" or engine.dialect.name != "mysql":
        return
    try:
        with job_lock("serum_step_rna_kind") as acquired:
            if not acquired:
                logger.error("免疫步骤 RNA种类加列没拿到锁")
                return
            try:
                with engine.connect().execution_options(isolation_level="AUTOCOMMIT") as conn:
                    if int(conn.execute(_RNA_KIND_EXISTS).scalar() or 0):
                        return
                    conn.execute(_RNA_KIND_ADD_INSTANT)
            except Exception:
                logger.exception("免疫步骤 RNA种类 INSTANT 加列失败，改试 INPLACE")
                with engine.connect().execution_options(isolation_level="AUTOCOMMIT") as conn:
                    if int(conn.execute(_RNA_KIND_EXISTS).scalar() or 0):
                        return
                    conn.execute(_RNA_KIND_ADD_INPLACE)
    except Exception:
        logger.exception("免疫步骤 RNA种类加列失败")


def _ensure_group_b_inbound_plasmid_name() -> None:
    """local/test/prod 同库。缺 inbound_plasmid_name 时只加这一列，已有则跳过。"""
    if "pytest" in sys.modules:
        return
    settings = get_settings()
    if settings.app_env != "prod" or engine.dialect.name != "mysql":
        return
    try:
        with job_lock("group_b_inbound_plasmid_name") as acquired:
            if not acquired:
                logger.error("B组入库质粒名称加列没拿到锁")
                return
            try:
                with engine.connect().execution_options(isolation_level="AUTOCOMMIT") as conn:
                    if int(conn.execute(_GROUP_B_PLASMID_EXISTS).scalar() or 0):
                        return
                    conn.execute(_GROUP_B_PLASMID_ADD_INSTANT)
            except Exception:
                logger.exception("B组入库质粒名称 INSTANT 加列失败，改试 INPLACE")
                with engine.connect().execution_options(isolation_level="AUTOCOMMIT") as conn:
                    if int(conn.execute(_GROUP_B_PLASMID_EXISTS).scalar() or 0):
                        return
                    conn.execute(_GROUP_B_PLASMID_ADD_INPLACE)
    except Exception:
        logger.exception("B组入库质粒名称加列失败")


def _ensure_serum_antigen_rna_kind() -> None:
    """local/test/prod 同库。缺抗原 rna_kind 时只加这一列，已有则跳过。"""
    if "pytest" in sys.modules:
        return
    settings = get_settings()
    if settings.app_env != "prod" or engine.dialect.name != "mysql":
        return
    try:
        with job_lock("serum_antigen_rna_kind") as acquired:
            if not acquired:
                logger.error("免疫抗原 RNA种类加列没拿到锁")
                return
            try:
                with engine.connect().execution_options(isolation_level="AUTOCOMMIT") as conn:
                    if int(conn.execute(_ANTIGEN_RNA_KIND_EXISTS).scalar() or 0):
                        return
                    conn.execute(_ANTIGEN_RNA_KIND_ADD_INSTANT)
            except Exception:
                logger.exception("免疫抗原 RNA种类 INSTANT 加列失败，改试 INPLACE")
                with engine.connect().execution_options(isolation_level="AUTOCOMMIT") as conn:
                    if int(conn.execute(_ANTIGEN_RNA_KIND_EXISTS).scalar() or 0):
                        return
                    conn.execute(_ANTIGEN_RNA_KIND_ADD_INPLACE)
    except Exception:
        logger.exception("免疫抗原 RNA种类加列失败")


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


def _complete_synthesis_order() -> None:
    """生产库启动时把 CN2611050004579 改成已完成。local/test/prod 同库，只在 prod 跑一次。"""
    if "pytest" in sys.modules:
        return
    settings = get_settings()
    if settings.app_env != "prod" or engine.dialect.name != "mysql":
        return
    try:
        with job_lock("synthesis_order_complete_3518") as acquired:
            if not acquired:
                logger.warning("合成单 CN2611050004579 改已完成跳过：锁被占用")
                return
            db = SessionLocal()
            try:
                apply_synthesis_order_complete(db)
                db.commit()
            except Exception:
                db.rollback()
                logger.exception("合成单 CN2611050004579 改已完成失败")
            finally:
                db.close()
    except Exception:
        logger.exception("合成单 CN2611050004579 改已完成失败")


def create_app() -> FastAPI:
    settings = get_settings()
    problems = settings.runtime_problems()
    if problems:
        raise RuntimeError("生产配置不完整：" + "；".join(problems))

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        _ensure_serum_step_rna_kind()
        _ensure_group_b_inbound_plasmid_name()
        _ensure_serum_antigen_rna_kind()
        load_database_field_labels(engine)
        warn_unclassified_write_routes(api_routes())
        _uppercase_serum_target_names()
        _complete_synthesis_order()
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
