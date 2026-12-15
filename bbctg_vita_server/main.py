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
from db.session import engine
from jobs.lock import job_lock
from jobs.registry import start_scheduler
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


_CELL_LINE_EXISTS = text(
    "SELECT COLUMN_NAME FROM information_schema.COLUMNS "
    "WHERE TABLE_SCHEMA = DATABASE() "
    "AND TABLE_NAME = 'discovery_synthesis_order' "
    "AND COLUMN_NAME IN ('transient_cell_line', 'tumor_cell_line')"
)
_TRANSIENT_CELL_LINE_ADD_INSTANT = text(
    "ALTER TABLE discovery_synthesis_order "
    "ADD COLUMN transient_cell_line VARCHAR(200) NULL COMMENT '瞬转细胞系' AFTER remark, "
    "ALGORITHM=INSTANT"
)
_TRANSIENT_CELL_LINE_ADD_INPLACE = text(
    "ALTER TABLE discovery_synthesis_order "
    "ADD COLUMN transient_cell_line VARCHAR(200) NULL COMMENT '瞬转细胞系' AFTER remark, "
    "ALGORITHM=INPLACE, LOCK=NONE"
)
_TUMOR_CELL_LINE_ADD_INSTANT = text(
    "ALTER TABLE discovery_synthesis_order "
    "ADD COLUMN tumor_cell_line VARCHAR(200) NULL COMMENT '肿瘤细胞系' AFTER transient_cell_line, "
    "ALGORITHM=INSTANT"
)
_TUMOR_CELL_LINE_ADD_INPLACE = text(
    "ALTER TABLE discovery_synthesis_order "
    "ADD COLUMN tumor_cell_line VARCHAR(200) NULL COMMENT '肿瘤细胞系' AFTER transient_cell_line, "
    "ALGORITHM=INPLACE, LOCK=NONE"
)


def _add_synthesis_cell_line_columns(*, inplace: bool) -> None:
    transient_sql = _TRANSIENT_CELL_LINE_ADD_INPLACE if inplace else _TRANSIENT_CELL_LINE_ADD_INSTANT
    tumor_sql = _TUMOR_CELL_LINE_ADD_INPLACE if inplace else _TUMOR_CELL_LINE_ADD_INSTANT
    with engine.connect().execution_options(isolation_level="AUTOCOMMIT") as conn:
        found = {row[0] for row in conn.execute(_CELL_LINE_EXISTS)}
        if "transient_cell_line" not in found:
            conn.execute(transient_sql)
        if "tumor_cell_line" not in found:
            conn.execute(tumor_sql)


_FLOW_REDETECT_EXISTS = text(
    "SELECT COUNT(*) FROM information_schema.COLUMNS "
    "WHERE TABLE_SCHEMA = DATABASE() "
    "AND TABLE_NAME = 'discovery_synthesis_order' "
    "AND COLUMN_NAME = 'flow_redetect'"
)
_FLOW_REDETECT_ADD_INSTANT = text(
    "ALTER TABLE discovery_synthesis_order "
    "ADD COLUMN flow_redetect TINYINT(1) NULL COMMENT '点过太阳要求重新检测' "
    "AFTER flow_plan_date, "
    "ALGORITHM=INSTANT"
)
_FLOW_REDETECT_ADD_INPLACE = text(
    "ALTER TABLE discovery_synthesis_order "
    "ADD COLUMN flow_redetect TINYINT(1) NULL COMMENT '点过太阳要求重新检测' "
    "AFTER flow_plan_date, "
    "ALGORITHM=INPLACE, LOCK=NONE"
)


_STRATEGY_URL_EXISTS = text(
    "SELECT COUNT(*) FROM information_schema.COLUMNS "
    "WHERE TABLE_SCHEMA = DATABASE() "
    "AND TABLE_NAME = 'discovery_synthesis_order' "
    "AND COLUMN_NAME = 'strategy_url'"
)
_STRATEGY_URL_ADD_INSTANT = text(
    "ALTER TABLE discovery_synthesis_order "
    "ADD COLUMN strategy_url VARCHAR(1000) NULL COMMENT '策略地址' "
    "AFTER eng_result, "
    "ALGORITHM=INSTANT"
)
_STRATEGY_URL_ADD_INPLACE = text(
    "ALTER TABLE discovery_synthesis_order "
    "ADD COLUMN strategy_url VARCHAR(1000) NULL COMMENT '策略地址' "
    "AFTER eng_result, "
    "ALGORITHM=INPLACE, LOCK=NONE"
)


def _ensure_synthesis_strategy_url() -> None:
    """缺 strategy_url 时只加这一列。旧行留空，不回填。"""
    if "pytest" in sys.modules:
        return
    settings = get_settings()
    if settings.app_env != "prod" or engine.dialect.name != "mysql":
        return
    try:
        with job_lock("synthesis_strategy_url") as acquired:
            if not acquired:
                logger.error("合成单策略地址加列没拿到锁")
                return
            try:
                with engine.connect().execution_options(isolation_level="AUTOCOMMIT") as conn:
                    if int(conn.execute(_STRATEGY_URL_EXISTS).scalar() or 0):
                        return
                    conn.execute(_STRATEGY_URL_ADD_INSTANT)
            except Exception:
                logger.exception("合成单策略地址 INSTANT 加列失败，改试 INPLACE")
                with engine.connect().execution_options(isolation_level="AUTOCOMMIT") as conn:
                    if int(conn.execute(_STRATEGY_URL_EXISTS).scalar() or 0):
                        return
                    conn.execute(_STRATEGY_URL_ADD_INPLACE)
    except Exception:
        logger.exception("合成单策略地址加列失败")


def _ensure_flow_redetect() -> None:
    """缺 flow_redetect 时只加这一列。旧行留空，不回填。"""
    if "pytest" in sys.modules:
        return
    settings = get_settings()
    if settings.app_env != "prod" or engine.dialect.name != "mysql":
        return
    try:
        with job_lock("synthesis_flow_redetect") as acquired:
            if not acquired:
                logger.error("合成单重新检测标记加列没拿到锁")
                return
            try:
                with engine.connect().execution_options(isolation_level="AUTOCOMMIT") as conn:
                    if int(conn.execute(_FLOW_REDETECT_EXISTS).scalar() or 0):
                        return
                    conn.execute(_FLOW_REDETECT_ADD_INSTANT)
            except Exception:
                logger.exception("合成单重新检测标记 INSTANT 加列失败，改试 INPLACE")
                with engine.connect().execution_options(isolation_level="AUTOCOMMIT") as conn:
                    if int(conn.execute(_FLOW_REDETECT_EXISTS).scalar() or 0):
                        return
                    conn.execute(_FLOW_REDETECT_ADD_INPLACE)
    except Exception:
        logger.exception("合成单重新检测标记加列失败")


def _ensure_synthesis_cell_lines() -> None:
    """local/test/prod 同库。缺列时只加瞬转、肿瘤细胞系，已有则跳过。"""
    if "pytest" in sys.modules:
        return
    settings = get_settings()
    if settings.app_env != "prod" or engine.dialect.name != "mysql":
        return
    try:
        with job_lock("synthesis_cell_lines") as acquired:
            if not acquired:
                logger.error("合成单细胞系加列没拿到锁")
                return
            try:
                _add_synthesis_cell_line_columns(inplace=False)
            except Exception:
                logger.exception("合成单细胞系 INSTANT 加列失败，改试 INPLACE")
                _add_synthesis_cell_line_columns(inplace=True)
    except Exception:
        logger.exception("合成单细胞系加列失败")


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


_SEGMENT_CHOICE_EXISTS = text(
    "SELECT TABLE_NAME FROM information_schema.COLUMNS "
    "WHERE TABLE_SCHEMA = DATABASE() "
    "AND TABLE_NAME IN ('serum_imm_antigen', 'serum_imm_step') "
    "AND COLUMN_NAME = 'segment_choice'"
)
_ANTIGEN_SEGMENT_ADD_INSTANT = text(
    "ALTER TABLE serum_imm_antigen "
    "ADD COLUMN segment_choice VARCHAR(64) NULL COMMENT '区段选择' AFTER rna_kind, "
    "ALGORITHM=INSTANT"
)
_ANTIGEN_SEGMENT_ADD_INPLACE = text(
    "ALTER TABLE serum_imm_antigen "
    "ADD COLUMN segment_choice VARCHAR(64) NULL COMMENT '区段选择' AFTER rna_kind, "
    "ALGORITHM=INPLACE, LOCK=NONE"
)
_STEP_SEGMENT_ADD_INSTANT = text(
    "ALTER TABLE serum_imm_step "
    "ADD COLUMN segment_choice VARCHAR(64) NULL COMMENT '区段选择' AFTER rna_kind, "
    "ALGORITHM=INSTANT"
)
_STEP_SEGMENT_ADD_INPLACE = text(
    "ALTER TABLE serum_imm_step "
    "ADD COLUMN segment_choice VARCHAR(64) NULL COMMENT '区段选择' AFTER rna_kind, "
    "ALGORITHM=INPLACE, LOCK=NONE"
)


def _add_segment_choice_columns(*, inplace: bool) -> None:
    antigen_sql = _ANTIGEN_SEGMENT_ADD_INPLACE if inplace else _ANTIGEN_SEGMENT_ADD_INSTANT
    step_sql = _STEP_SEGMENT_ADD_INPLACE if inplace else _STEP_SEGMENT_ADD_INSTANT
    with engine.connect().execution_options(isolation_level="AUTOCOMMIT") as conn:
        found = {row[0] for row in conn.execute(_SEGMENT_CHOICE_EXISTS)}
        if "serum_imm_antigen" not in found:
            conn.execute(antigen_sql)
        if "serum_imm_step" not in found:
            conn.execute(step_sql)


def _ensure_serum_segment_choice() -> None:
    """local/test/prod 同库。抗原和步骤缺区段选择时各加一列，已有则跳过。"""
    if "pytest" in sys.modules:
        return
    settings = get_settings()
    if settings.app_env != "prod" or engine.dialect.name != "mysql":
        return
    try:
        with job_lock("serum_segment_choice") as acquired:
            if not acquired:
                logger.error("免疫区段选择加列没拿到锁")
                return
            try:
                _add_segment_choice_columns(inplace=False)
            except Exception:
                logger.exception("免疫区段选择 INSTANT 加列失败，改试 INPLACE")
                _add_segment_choice_columns(inplace=True)
    except Exception:
        logger.exception("免疫区段选择加列失败")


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


_BLOCKING_COLUMNS_EXIST = text(
    "SELECT TABLE_NAME, COLUMN_NAME FROM information_schema.COLUMNS "
    "WHERE TABLE_SCHEMA = DATABASE() "
    "AND ("
    "(TABLE_NAME = 'serum_imm_project' AND COLUMN_NAME = 'measure_blocking') "
    "OR (TABLE_NAME = 'serum_imm_workbench' AND COLUMN_NAME = 'measure_blocking') "
    "OR (TABLE_NAME = 'serum_titer_order' AND COLUMN_NAME = 'blocking_sample_ids')"
    ")"
)
_PROJECT_BLOCKING_ADD_INSTANT = text(
    "ALTER TABLE serum_imm_project "
    "ADD COLUMN measure_blocking VARCHAR(8) NOT NULL DEFAULT '否' COMMENT '是否测阻断实验' "
    "AFTER remark, ALGORITHM=INSTANT"
)
_PROJECT_BLOCKING_ADD_INPLACE = text(
    "ALTER TABLE serum_imm_project "
    "ADD COLUMN measure_blocking VARCHAR(8) NOT NULL DEFAULT '否' COMMENT '是否测阻断实验' "
    "AFTER remark, ALGORITHM=INPLACE, LOCK=NONE"
)
_WORKBENCH_BLOCKING_ADD_INSTANT = text(
    "ALTER TABLE serum_imm_workbench "
    "ADD COLUMN measure_blocking VARCHAR(8) NOT NULL DEFAULT '否' COMMENT '是否测阻断实验' "
    "AFTER remark, ALGORITHM=INSTANT"
)
_WORKBENCH_BLOCKING_ADD_INPLACE = text(
    "ALTER TABLE serum_imm_workbench "
    "ADD COLUMN measure_blocking VARCHAR(8) NOT NULL DEFAULT '否' COMMENT '是否测阻断实验' "
    "AFTER remark, ALGORITHM=INPLACE, LOCK=NONE"
)
_TITER_BLOCKING_SAMPLES_ADD_INSTANT = text(
    "ALTER TABLE serum_titer_order "
    "ADD COLUMN blocking_sample_ids JSON NULL COMMENT '阻断板样本位小鼠ID，按小鼠ID顺序' "
    "AFTER blocking, ALGORITHM=INSTANT"
)
_TITER_BLOCKING_SAMPLES_ADD_INPLACE = text(
    "ALTER TABLE serum_titer_order "
    "ADD COLUMN blocking_sample_ids JSON NULL COMMENT '阻断板样本位小鼠ID，按小鼠ID顺序' "
    "AFTER blocking, ALGORITHM=INPLACE, LOCK=NONE"
)


def _add_blocking_columns(*, inplace: bool) -> None:
    project_sql = _PROJECT_BLOCKING_ADD_INPLACE if inplace else _PROJECT_BLOCKING_ADD_INSTANT
    workbench_sql = _WORKBENCH_BLOCKING_ADD_INPLACE if inplace else _WORKBENCH_BLOCKING_ADD_INSTANT
    samples_sql = _TITER_BLOCKING_SAMPLES_ADD_INPLACE if inplace else _TITER_BLOCKING_SAMPLES_ADD_INSTANT
    with engine.connect().execution_options(isolation_level="AUTOCOMMIT") as conn:
        found = {(row[0], row[1]) for row in conn.execute(_BLOCKING_COLUMNS_EXIST)}
        if ("serum_imm_project", "measure_blocking") not in found:
            conn.execute(project_sql)
        if ("serum_imm_workbench", "measure_blocking") not in found:
            conn.execute(workbench_sql)
        if ("serum_titer_order", "blocking_sample_ids") not in found:
            conn.execute(samples_sql)


_BLOCKING_BOARD_EXISTS = text(
    "SELECT COUNT(*) FROM information_schema.COLUMNS "
    "WHERE TABLE_SCHEMA = DATABASE() "
    "AND TABLE_NAME = 'serum_titer_order' "
    "AND COLUMN_NAME = 'blocking_board'"
)
_BLOCKING_BOARD_ADD_INSTANT = text(
    "ALTER TABLE serum_titer_order "
    "ADD COLUMN blocking_board JSON NULL COMMENT '阻断实验勾选的FACS/ELISA及每块板原始数据文件' "
    "AFTER blocking_sample_ids, ALGORITHM=INSTANT"
)
_BLOCKING_BOARD_ADD_INPLACE = text(
    "ALTER TABLE serum_titer_order "
    "ADD COLUMN blocking_board JSON NULL COMMENT '阻断实验勾选的FACS/ELISA及每块板原始数据文件' "
    "AFTER blocking_sample_ids, ALGORITHM=INPLACE, LOCK=NONE"
)


def _add_blocking_board_column(*, inplace: bool) -> None:
    sql = _BLOCKING_BOARD_ADD_INPLACE if inplace else _BLOCKING_BOARD_ADD_INSTANT
    with engine.connect().execution_options(isolation_level="AUTOCOMMIT") as conn:
        if int(conn.execute(_BLOCKING_BOARD_EXISTS).scalar() or 0):
            return
        conn.execute(sql)


def _ensure_blocking_board_column() -> None:
    """local/test/prod 同库。缺 blocking_board 才加，已有则跳过。旧单不回填。"""
    if "pytest" in sys.modules:
        return
    settings = get_settings()
    if settings.app_env != "prod" or engine.dialect.name != "mysql":
        return
    try:
        with job_lock("blocking_board_column") as acquired:
            if not acquired:
                logger.error("阻断实验板选择加列没拿到锁")
                return
            try:
                _add_blocking_board_column(inplace=False)
            except Exception:
                logger.exception("阻断实验板选择 INSTANT 加列失败，改试 INPLACE")
                _add_blocking_board_column(inplace=True)
    except Exception:
        logger.exception("阻断实验板选择加列失败")


def _ensure_blocking_columns() -> None:
    """local/test/prod 同库。缺列时补是否测阻断和样本位，已有则跳过。"""
    if "pytest" in sys.modules:
        return
    settings = get_settings()
    if settings.app_env != "prod" or engine.dialect.name != "mysql":
        return
    try:
        with job_lock("blocking_measure_columns") as acquired:
            if not acquired:
                logger.error("阻断实验加列没拿到锁")
                return
            try:
                _add_blocking_columns(inplace=False)
            except Exception:
                logger.exception("阻断实验 INSTANT 加列失败，改试 INPLACE")
                _add_blocking_columns(inplace=True)
    except Exception:
        logger.exception("阻断实验加列失败")


_WEEKLY_MANUAL_COLUMNS = (
    ("adjuvant_name", "VARCHAR(64) NULL COMMENT '佐剂'", "cage_position"),
    ("lnp_prep_volume", "VARCHAR(64) NULL COMMENT 'LNP定容体积'", "adjuvant_name"),
    ("mouse_count", "VARCHAR(64) NULL COMMENT '免疫只数'", "lnp_prep_volume"),
    ("other_component", "VARCHAR(64) NULL COMMENT '其它添加组分'", "mouse_count"),
    ("rna_kind", "VARCHAR(64) NULL COMMENT 'RNA种类'", "other_component"),
    ("segment_choice", "VARCHAR(64) NULL COMMENT '区段选择'", "rna_kind"),
)
_WEEKLY_MANUAL_EXISTS = text(
    "SELECT COLUMN_NAME FROM information_schema.COLUMNS "
    "WHERE TABLE_SCHEMA = DATABASE() "
    "AND TABLE_NAME = 'molecular_lnp_weekly' "
    "AND COLUMN_NAME IN ("
    "'adjuvant_name', 'lnp_prep_volume', 'mouse_count', "
    "'other_component', 'rna_kind', 'segment_choice'"
    ")"
)


def _add_weekly_manual_columns(*, inplace: bool) -> None:
    algo = "ALGORITHM=INPLACE, LOCK=NONE" if inplace else "ALGORITHM=INSTANT"
    with engine.connect().execution_options(isolation_level="AUTOCOMMIT") as conn:
        found = {row[0] for row in conn.execute(_WEEKLY_MANUAL_EXISTS)}
        for name, spec, after in _WEEKLY_MANUAL_COLUMNS:
            if name in found:
                continue
            conn.execute(text(
                f"ALTER TABLE molecular_lnp_weekly ADD COLUMN {name} {spec} AFTER {after}, {algo}"
            ))
            found.add(name)


_MRNA_SEGMENT_EXISTS = text(
    "SELECT COUNT(*) FROM information_schema.COLUMNS "
    "WHERE TABLE_SCHEMA = DATABASE() "
    "AND TABLE_NAME = 'molecular_mrna_stock' "
    "AND COLUMN_NAME = 'segment'"
)
_MRNA_SEGMENT_ADD_INSTANT = text(
    "ALTER TABLE molecular_mrna_stock "
    "ADD COLUMN segment VARCHAR(64) NULL COMMENT '区段' AFTER species, "
    "ALGORITHM=INSTANT"
)
_MRNA_SEGMENT_ADD_INPLACE = text(
    "ALTER TABLE molecular_mrna_stock "
    "ADD COLUMN segment VARCHAR(64) NULL COMMENT '区段' AFTER species, "
    "ALGORITHM=INPLACE, LOCK=NONE"
)
_WEEKLY_VOLUME_EXISTS = text(
    "SELECT COUNT(*) FROM information_schema.COLUMNS "
    "WHERE TABLE_SCHEMA = DATABASE() "
    "AND TABLE_NAME = 'molecular_lnp_weekly' "
    "AND COLUMN_NAME = 'mrna_volume'"
)
_WEEKLY_VOLUME_ADD_INSTANT = text(
    "ALTER TABLE molecular_lnp_weekly "
    "ADD COLUMN mrna_volume VARCHAR(255) NULL COMMENT 'mRNA体积，按批出库量除以浓度' "
    "AFTER mrna_conc, "
    "ALGORITHM=INSTANT"
)
_WEEKLY_VOLUME_ADD_INPLACE = text(
    "ALTER TABLE molecular_lnp_weekly "
    "ADD COLUMN mrna_volume VARCHAR(255) NULL COMMENT 'mRNA体积，按批出库量除以浓度' "
    "AFTER mrna_conc, "
    "ALGORITHM=INPLACE, LOCK=NONE"
)


def _add_missing_column(exists_sql, add_sql) -> None:
    with engine.connect().execution_options(isolation_level="AUTOCOMMIT") as conn:
        if int(conn.execute(exists_sql).scalar() or 0):
            return
        conn.execute(add_sql)


def _ensure_one_column(exists_sql, instant_sql, inplace_sql, label: str) -> None:
    try:
        _add_missing_column(exists_sql, instant_sql)
    except Exception:
        logger.exception("%s INSTANT 加列失败，改试 INPLACE", label)
        try:
            _add_missing_column(exists_sql, inplace_sql)
        except Exception:
            logger.exception("%s 加列失败", label)


_MRNA_CATEGORY_EXISTS = text(
    "SELECT COUNT(*) FROM information_schema.COLUMNS "
    "WHERE TABLE_SCHEMA = DATABASE() "
    "AND TABLE_NAME = 'molecular_mrna_stock' "
    "AND COLUMN_NAME = 'mrna_category'"
)
_MRNA_CATEGORY_ADD_INSTANT = text(
    "ALTER TABLE molecular_mrna_stock "
    "ADD COLUMN mrna_category VARCHAR(32) NULL COMMENT 'mRNA分类' AFTER id, "
    "ALGORITHM=INSTANT"
)
_MRNA_CATEGORY_ADD_INPLACE = text(
    "ALTER TABLE molecular_mrna_stock "
    "ADD COLUMN mrna_category VARCHAR(32) NULL COMMENT 'mRNA分类' AFTER id, "
    "ALGORITHM=INPLACE, LOCK=NONE"
)
# 不含 library_no。加列前后比对，用来发现 updated_at 或其他字段被改写。
_MRNA_STOCK_FINGERPRINT = text(
    "SELECT COUNT(*), BIT_XOR(CRC32(CONCAT_WS(CHAR(30), "
    "id, IFNULL(project_code, ''), IFNULL(target_name, ''), IFNULL(species, ''), "
    "IFNULL(segment, ''), IFNULL(batch_no, ''), IFNULL(CAST(locations AS CHAR), ''), "
    "IFNULL(order_qty, ''), IFNULL(conc, ''), IFNULL(tube_volume, ''), IFNULL(tube_count, ''), "
    "IFNULL(inbound_total, ''), IFNULL(outbound_total, ''), IFNULL(created_by, ''), "
    "IFNULL(DATE_FORMAT(created_at, '%Y-%m-%d %H:%i:%s'), ''), "
    "IFNULL(DATE_FORMAT(updated_at, '%Y-%m-%d %H:%i:%s'), '')))) "
    "FROM molecular_mrna_stock"
)
_MRNA_LIBRARY_UNIQUE_EXISTS = text(
    "SELECT COUNT(*) FROM information_schema.STATISTICS "
    "WHERE TABLE_SCHEMA = DATABASE() "
    "AND TABLE_NAME = 'molecular_mrna_stock' "
    "AND INDEX_NAME = 'uk_molecular_mrna_stock_library_no'"
)
_MRNA_LIBRARY_UNIQUE_DROP = text(
    "ALTER TABLE molecular_mrna_stock DROP INDEX uk_molecular_mrna_stock_library_no, "
    "ALGORITHM=INPLACE, LOCK=NONE"
)
_MRNA_LIBRARY_INDEX_EXISTS = text(
    "SELECT COUNT(*) FROM information_schema.STATISTICS "
    "WHERE TABLE_SCHEMA = DATABASE() "
    "AND TABLE_NAME = 'molecular_mrna_stock' "
    "AND INDEX_NAME = 'idx_molecular_mrna_stock_library_no'"
)
_MRNA_LIBRARY_INDEX_ADD = text(
    "ALTER TABLE molecular_mrna_stock "
    "ADD INDEX idx_molecular_mrna_stock_library_no (library_no), "
    "ALGORITHM=INPLACE, LOCK=NONE"
)


def _mrna_stock_fingerprint(conn) -> tuple[int, str] | None:
    try:
        count, digest = conn.execute(_MRNA_STOCK_FINGERPRINT).one()
        return (int(count or 0), str(digest))
    except Exception:
        logger.exception("mRNA库行指纹没取到")
        return None


def _add_mrna_category_column() -> None:
    with engine.connect().execution_options(isolation_level="AUTOCOMMIT") as conn:
        if int(conn.execute(_MRNA_CATEGORY_EXISTS).scalar() or 0):
            return
        before = _mrna_stock_fingerprint(conn)
        try:
            conn.execute(_MRNA_CATEGORY_ADD_INSTANT)
        except Exception:
            logger.exception("mRNA库分类 INSTANT 加列失败，改试 INPLACE")
            if int(conn.execute(_MRNA_CATEGORY_EXISTS).scalar() or 0):
                return
            conn.execute(_MRNA_CATEGORY_ADD_INPLACE)
        after = _mrna_stock_fingerprint(conn)
        if before is not None and after is not None and before != after:
            logger.error("mRNA库分类加列后行指纹变了，updated_at 或其他字段可能被改动")


def _drop_mrna_library_unique() -> None:
    with engine.connect().execution_options(isolation_level="AUTOCOMMIT") as conn:
        if not int(conn.execute(_MRNA_LIBRARY_UNIQUE_EXISTS).scalar() or 0):
            return
        conn.execute(_MRNA_LIBRARY_UNIQUE_DROP)


def _add_mrna_library_index() -> None:
    with engine.connect().execution_options(isolation_level="AUTOCOMMIT") as conn:
        if int(conn.execute(_MRNA_LIBRARY_INDEX_EXISTS).scalar() or 0):
            return
        conn.execute(_MRNA_LIBRARY_INDEX_ADD)


def _ensure_mrna_category_and_library_no() -> None:
    """local/test/prod 同库。分类列缺了才加在 id 后；库编号唯一索引还在就删，再补普通索引。旧行不回填、不改号。"""
    if "pytest" in sys.modules:
        return
    settings = get_settings()
    if settings.app_env != "prod" or engine.dialect.name != "mysql":
        return
    try:
        with job_lock("mrna_category_library_no") as acquired:
            if not acquired:
                logger.error("mRNA库分类列和库编号索引没拿到锁")
                return
            try:
                _add_mrna_category_column()
            except Exception:
                logger.exception("mRNA库分类加列失败")
            try:
                _drop_mrna_library_unique()
            except Exception:
                logger.exception("mRNA库库编号唯一索引删除失败")
            try:
                _add_mrna_library_index()
            except Exception:
                logger.exception("mRNA库库编号普通索引添加失败")
    except Exception:
        logger.exception("mRNA库分类或库编号索引调整失败")


def _ensure_mrna_segment_and_weekly_volume() -> None:
    """local/test/prod 同库。库存区段和每周体积缺了才加，已有则跳过。旧行不回填。"""
    if "pytest" in sys.modules:
        return
    settings = get_settings()
    if settings.app_env != "prod" or engine.dialect.name != "mysql":
        return
    try:
        with job_lock("mrna_segment_weekly_volume") as acquired:
            if not acquired:
                logger.error("mRNA区段和每周体积加列没拿到锁")
                return
            _ensure_one_column(
                _MRNA_SEGMENT_EXISTS, _MRNA_SEGMENT_ADD_INSTANT, _MRNA_SEGMENT_ADD_INPLACE, "mRNA库区段",
            )
            _ensure_one_column(
                _WEEKLY_VOLUME_EXISTS, _WEEKLY_VOLUME_ADD_INSTANT, _WEEKLY_VOLUME_ADD_INPLACE, "每周mRNA体积",
            )
    except Exception:
        logger.exception("mRNA区段或每周体积加列失败")


_WEEKLY_RETURN_COLUMNS = (
    ("return_amount", "VARCHAR(64) NULL COMMENT '退回量'", "checkout_request_nos"),
    ("return_by", "VARCHAR(64) NULL COMMENT '回库确认人'", "return_amount"),
    ("return_at", "DATETIME NULL COMMENT '回库确认时间'", "return_by"),
)
_WEEKLY_RETURN_EXISTS = text(
    "SELECT COLUMN_NAME FROM information_schema.COLUMNS "
    "WHERE TABLE_SCHEMA = DATABASE() "
    "AND TABLE_NAME = 'molecular_lnp_weekly' "
    "AND COLUMN_NAME IN ('return_amount', 'return_by', 'return_at')"
)


def _weekly_return_sql(name: str, spec: str, after: str, *, inplace: bool) -> str:
    algo = "ALGORITHM=INPLACE, LOCK=NONE" if inplace else "ALGORITHM=INSTANT"
    return f"ALTER TABLE molecular_lnp_weekly ADD COLUMN {name} {spec} AFTER {after}, {algo}"


def _add_weekly_return_columns(*, inplace: bool) -> None:
    with engine.connect().execution_options(isolation_level="AUTOCOMMIT") as conn:
        found = {row[0] for row in conn.execute(_WEEKLY_RETURN_EXISTS)}
        for name, spec, after in _WEEKLY_RETURN_COLUMNS:
            if name in found:
                continue
            conn.execute(text(_weekly_return_sql(name, spec, after, inplace=inplace)))
            found.add(name)


def _ensure_weekly_return_columns() -> None:
    """local/test/prod 同库。回库三列缺了才加，已有则跳过。旧行不回填。"""
    if "pytest" in sys.modules:
        return
    settings = get_settings()
    if settings.app_env != "prod" or engine.dialect.name != "mysql":
        return
    try:
        with job_lock("lnp_weekly_return_columns") as acquired:
            if not acquired:
                logger.error("每周回库加列没拿到锁")
                return
            try:
                _add_weekly_return_columns(inplace=False)
            except Exception:
                logger.exception("每周回库 INSTANT 加列失败，改试 INPLACE")
                _add_weekly_return_columns(inplace=True)
    except Exception:
        logger.exception("每周回库加列失败")


def _ensure_weekly_manual_columns() -> None:
    """local/test/prod 同库。手填中转要存的列缺了才加，已有则跳过。旧行不回填。"""
    if "pytest" in sys.modules:
        return
    settings = get_settings()
    if settings.app_env != "prod" or engine.dialect.name != "mysql":
        return
    try:
        with job_lock("lnp_weekly_manual_columns") as acquired:
            if not acquired:
                logger.error("每周需求手填列加列没拿到锁")
                return
            try:
                _add_weekly_manual_columns(inplace=False)
            except Exception:
                logger.exception("每周需求手填列 INSTANT 加列失败，改试 INPLACE")
                _add_weekly_manual_columns(inplace=True)
    except Exception:
        logger.exception("每周需求手填列加列失败")


_PRIMER_PLATE_TABLES = text(
    "SELECT TABLE_NAME FROM information_schema.TABLES "
    "WHERE TABLE_SCHEMA = DATABASE() "
    "AND TABLE_NAME IN ('molecular_primer_plate', 'molecular_primer_plate_well')"
)
_PRIMER_PLATE_CREATE = text(
    "CREATE TABLE IF NOT EXISTS molecular_primer_plate ("
    "id BIGINT NOT NULL AUTO_INCREMENT COMMENT '主键ID', "
    "name VARCHAR(64) NOT NULL COMMENT '板名', "
    "created_at DATETIME NULL DEFAULT CURRENT_TIMESTAMP COMMENT '创建时间', "
    "updated_at DATETIME NULL DEFAULT CURRENT_TIMESTAMP "
    "ON UPDATE CURRENT_TIMESTAMP COMMENT '更新时间', "
    "PRIMARY KEY (id), "
    "UNIQUE KEY uk_molecular_primer_plate_name (name)"
    ") COMMENT='引物板'"
)
_PRIMER_PLATE_WELL_CREATE = text(
    "CREATE TABLE IF NOT EXISTS molecular_primer_plate_well ("
    "id BIGINT NOT NULL AUTO_INCREMENT COMMENT '主键ID', "
    "plate_id BIGINT NOT NULL COMMENT '引物板ID', "
    "row_label VARCHAR(1) NOT NULL COMMENT '行A-H', "
    "col_no INT NOT NULL COMMENT '列1-12', "
    "primer_id BIGINT NOT NULL COMMENT '引物字典ID', "
    "created_at DATETIME NULL DEFAULT CURRENT_TIMESTAMP COMMENT '创建时间', "
    "updated_at DATETIME NULL DEFAULT CURRENT_TIMESTAMP "
    "ON UPDATE CURRENT_TIMESTAMP COMMENT '更新时间', "
    "PRIMARY KEY (id), "
    "UNIQUE KEY uk_molecular_primer_plate_well_pos (plate_id, row_label, col_no), "
    "KEY idx_molecular_primer_plate_well_primer (primer_id), "
    "CONSTRAINT fk_molecular_primer_plate_well_plate "
    "FOREIGN KEY (plate_id) REFERENCES molecular_primer_plate (id), "
    "CONSTRAINT fk_molecular_primer_plate_well_primer "
    "FOREIGN KEY (primer_id) REFERENCES molecular_primer_index_catalog (id)"
    ") COMMENT='引物板孔位'"
)


def _ensure_primer_plate_tables() -> None:
    """local/test/prod 同库。缺引物板或孔位表时各建一次，已有则跳过。失败不能把启动打掉。"""
    if "pytest" in sys.modules:
        return
    settings = get_settings()
    if settings.app_env != "prod" or engine.dialect.name != "mysql":
        return
    try:
        with job_lock("primer_plate_tables") as acquired:
            if not acquired:
                logger.error("引物板建表没拿到锁")
                return
            with engine.connect().execution_options(isolation_level="AUTOCOMMIT") as conn:
                found = {row[0] for row in conn.execute(_PRIMER_PLATE_TABLES)}
                if "molecular_primer_plate" not in found:
                    conn.execute(_PRIMER_PLATE_CREATE)
                if "molecular_primer_plate_well" not in found:
                    conn.execute(_PRIMER_PLATE_WELL_CREATE)
    except Exception:
        logger.exception("引物板建表失败")


def create_app() -> FastAPI:
    settings = get_settings()
    problems = settings.runtime_problems()
    if problems:
        raise RuntimeError("生产配置不完整：" + "；".join(problems))

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        _ensure_primer_plate_tables()
        _ensure_blocking_columns()
        _ensure_blocking_board_column()
        _ensure_serum_step_rna_kind()
        _ensure_synthesis_cell_lines()
        _ensure_synthesis_strategy_url()
        _ensure_flow_redetect()
        _ensure_group_b_inbound_plasmid_name()
        _ensure_serum_antigen_rna_kind()
        _ensure_serum_segment_choice()
        _ensure_weekly_manual_columns()
        _ensure_weekly_return_columns()
        _ensure_mrna_segment_and_weekly_volume()
        _ensure_mrna_category_and_library_no()
        load_database_field_labels(engine)
        warn_unclassified_write_routes(api_routes())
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
