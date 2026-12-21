"""分包页的在途记录。各阶段独立计数，不折算成包，也不参与缺口计算。"""

import json
from collections import Counter

from sqlalchemy import String, and_, cast, exists, func, literal, or_, select, union_all
from sqlalchemy.orm import Session

from models.discovery import DiscoveryNgsRun, DiscoverySynthesisOrder, DiscoveryWorkbench, TargetProjectStatistics
from models.immunology import SerumImmProject
from models.molecular_cell import (
    MolecularDetectionOrder,
    MolecularGroupAOrder,
    MolecularLibraryOrder,
    MolecularTransfectionOrder,
)
from models.types import date_blank
from modules.discovery.synthesis_progress import constants as synthesis
from modules.discovery.synthesis_progress.one_sync import assay_shape, effective_assay_only
from modules.discovery.workbench import constants as discovery
from modules.immunology.serum.service import is_ongoing_status
from utils.filter_values import coerce_target_codes
from utils.header_filters import csv_token_clause
from utils.normalize import split_tokens


def _open_discovery_status(status_column):
    """在途发现：沾上非规划、非终态的状态，且没有已完成或已取消。"""
    active = set(discovery.PLAN_STATUS_OPTIONS) - discovery.TERMINAL_STATUSES - {discovery.PLAN_STATUS_PLANNING}
    matched = or_(*(csv_token_clause(status_column, token) for token in active))
    terminal = or_(*(csv_token_clause(status_column, token) for token in discovery.TERMINAL_STATUSES))
    return and_(matched, ~terminal)


def _matches_page(model, codes):
    if codes is None:
        return model.target_codes.is_not(None)
    return func.json_overlaps(func.upper(func.nullif(cast(model.target_codes, String), "null")), codes)


def _upstream(codes):
    """有明确下游单号时，避免上游遗留状态继续报在途。"""
    immune = SerumImmProject
    work = DiscoveryWorkbench
    library = MolecularLibraryOrder
    ngs = DiscoveryNgsRun
    transfection = MolecularTransfectionOrder
    detection = MolecularDetectionOrder
    group_a = MolecularGroupAOrder

    def stage(model, name, status, *conditions):
        return select(
            model.target_codes,
            model.mouse_strain,
            getattr(model, "mouse_strain_category", None),
            literal(name),
            status,
        ).where(_matches_page(model, codes), *conditions)

    return union_all(
        stage(immune, "immune_info", immune.project_status),
        stage(
            work,
            "discovery_info",
            literal("发现"),
            _open_discovery_status(work.status),
            ~exists().where(library.source_discovery_id == work.discovery_id),
        ),
        stage(
            library,
            "discovery_info",
            literal("建库"),
            library.status.in_(("待处理", "建库中", "待质检", "质检待确认", "质检通过", "待入库", "待交接")),
            ~exists().where(ngs.source_library_order_id == library.library_order_id),
            ~exists().where(transfection.source_library_order_id == library.library_order_id),
        ),
        stage(
            ngs,
            "discovery_info",
            literal("NGS"),
            ngs.status.in_(("待上机", "已上机")),
            ngs.synthesis_order_id.is_(None),
        ),
        stage(
            transfection,
            "production_info",
            literal("转染与表达"),
            transfection.status.in_(("待转染", "转染中", "待交接")),
            ~exists().where(detection.source_transfection_id == transfection.id),
            # 有来源改造单的质粒转染跟随原合成单统计。
            ~exists().where(
                group_a.transfection_order_id == transfection.transfection_order_id,
                group_a.source_synthesis_order_id.is_not(None),
            ),
        ),
        stage(
            detection,
            "production_info",
            literal("检测与合成"),
            detection.status == "进行中",
            detection.synthesis_order_id.is_(None),
        ),
        stage(
            group_a,
            "production_info",
            literal("A组抗体改造"),
            group_a.status.in_(("待构建", "构建中", "待交接", "进行中")),
            group_a.source_synthesis_order_id.is_(None),
            group_a.transfection_order_id.is_(None),
        ),
    )


def _synthesis(codes):
    order = DiscoverySynthesisOrder
    return select(
        order.target_codes,
        order.mouse_strain,
        order.status,
        order.target_type,
        order.assay_only,
        order.affinity_status,
        order.affinity_owner,
    ).where(
        _matches_page(order, codes),
        order.status.in_(synthesis.ACTIVE_STATUSES | synthesis.A_GROUP_HELD_STATUSES),
        date_blank(order.affinity_date),
        func.coalesce(func.trim(order.affinity_result), "") == "",
        func.coalesce(order.affinity_status, "").in_(
            ("", synthesis.AFFINITY_STATUS_WAIT, synthesis.AFFINITY_STATUS_ASSAYING)
        ),
    )


def _records(db, codes):
    for targets, strain, category, name, status in db.execute(_upstream(codes)):
        if name == "immune_info" and not is_ongoing_status(status):
            continue
        yield targets, split_tokens(category) or split_tokens(strain), name, status.strip()

    for row in db.execute(_synthesis(codes)):
        if assay_shape(row.target_type) == "multipass" or effective_assay_only(row) == "流式":
            continue
        # 合成前的空子状态不等于已进入亲和力待检测。一单只进入其中一列。
        if row.status in (synthesis.STATUS_WAIT_ASSAY, synthesis.STATUS_ASSAYING):
            status = row.affinity_status or (
                synthesis.AFFINITY_STATUS_ASSAYING
                if (row.affinity_owner or "").strip()
                else synthesis.AFFINITY_STATUS_WAIT
            )
            yield row.target_codes, split_tokens(row.mouse_strain), "affinity_info", status
        else:
            yield row.target_codes, split_tokens(row.mouse_strain), "production_info", row.status


def _summary(counts):
    return {
        "total": sum(counts.values()),
        "statuses": [
            {"status": status, "count": count}
            for status, count in sorted(counts.items(), key=lambda pair: (-pair[1], pair[0]))
        ],
    }


def collect(db: Session, rows: list[TargetProjectStatistics], *, full: bool) -> dict:
    pairs = {(row.snum.strip().upper(), row.mouse_type.strip().upper()): row.id for row in rows}
    if not pairs:
        return {}
    fields = ("immune_info", "discovery_info", "production_info", "affinity_info")
    counts = {row.id: {field: Counter() for field in fields} for row in rows}
    codes = None if full else json.dumps(sorted({code for code, _ in pairs if code}))
    for targets, strains, field, status in _records(db, codes):
        # 复合鼠型和重复靶点在同一组合下只计一次。
        mice = {part[:2].upper() for part in strains}
        for code in {code.upper() for code in coerce_target_codes(targets)}:
            for mouse in mice:
                row_id = pairs.get((code, mouse))
                if row_id is not None:
                    counts[row_id][field][status] += 1
    return {
        row_id: {field: _summary(counter) for field, counter in stages.items()} for row_id, stages in counts.items()
    }
