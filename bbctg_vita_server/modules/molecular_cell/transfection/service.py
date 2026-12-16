"""转染与表达工单：列表与编辑、文库单细胞孔板交接进来、结题，以及按类型交接。转染表（蛋白与重轻链）在 proteins.py。"""

import secrets
import string
from datetime import date
from pathlib import Path
from typing import Any

from sqlalchemy import func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from core.config import get_settings
from core.errors import ConflictError, NotFoundError
from modules.molecular_cell.module_manage import reject_remark_change
from modules.molecular_cell.menu_unread.service import remember_new
from models.discovery import DiscoverySynthesisOrder
from models.molecular_cell import (
    MolecularDetectionOrder,
    MolecularGroupAOrder,
    MolecularLibraryOrder,
    MolecularTransfectionFile,
    MolecularTransfectionItem,
    MolecularTransfectionOrder,
    MolecularTransfectionProtein,
)
from models.supernatant import SynthesisSupernatantWell
from models.target import Target
from modules.discovery.synthesis_progress import service as synthesis_service
from modules.discovery.synthesis_progress.constants import (
    ORDER_KIND_NORMAL,
    STATUS_ASSAYING,
    STATUS_COMPLETED,
    STATUS_WAIT_ASSAY,
    SUPPLY_MODE_INTERNAL,
    SUPPLY_MODE_OPTIONS,
    TARGET_TYPE_OPTIONS,
    TRANSFECTION_ORDER_PREFIX,
)
from modules.discovery.synthesis_progress.one_sync import assign_handoff_assay, sync_derived_statuses
from modules.discovery.workbench.constants import MOUSE_STRAIN_OPTIONS
from modules.molecular_cell.library_orders.service import BUILD_PLATE, require_closed_library_write
from modules.molecular_cell.library_orders.service import STATUS_CANCELLED as LIBRARY_CANCELLED
from utils.batch_save import check_expected, lock_rows_by_id, parse_batch_items
from utils.clock import now_local, today_local
from utils.codes import is_duplicate_key
from utils.filter_values import (
    DEFAULT_RECORDED_TARGET_LIMIT,
    catalog_names_for_pairs,
    code_search_clause,
    filter_terms,
    like_contains,
    match_any,
    recorded_target_clause,
    recorded_target_search,
)
from utils.header_filters import (
    HeaderColumn,
    csv_column,
    csv_token_clause,
    header_column_values,
    header_columns,
    header_filter_clauses,
    header_sort_clauses,
    json_array_column,
    target_column,
    without_header_fields,
)
from utils.model_fields import clean_field, clean_text, model_fields
from utils.normalize import (
    join_tokens,
    normalize_choice,
    normalize_plate_nos,
    normalize_priority,
    normalize_target_codes,
    parse_date,
    parse_row_id,
)
from utils.pagination import paginate_select
from utils.uploads import contained_path
from utils.target_structure import parse_target_structure
from utils.workbench_queue import DEFAULT_PRIORITY, PRIORITY_OPTIONS, lock_queue

_O = MolecularTransfectionOrder
_Item = MolecularTransfectionItem
_Protein = MolecularTransfectionProtein
_Sheet = MolecularTransfectionFile
_Synthesis = DiscoverySynthesisOrder

MISSING_ROW = "转染工单不存在"
MISSING_LIBRARY = "文库构建工单不存在"
MISSING_SHEET = "转染单文件不存在"

ORDER_ID_RANDOM_LEN = 6
ORDER_ID_MAX_ATTEMPTS = 20
ORDER_ID_ALPHABET = string.ascii_uppercase + string.digits

TYPE_PCR = "PCR转染"
TYPE_PLASMID = "质粒转染"
TYPE_OPTIONS = (TYPE_PCR, TYPE_PLASMID)

STATUS_PENDING = "待转染"
STATUS_RUNNING = "转染中"
STATUS_AWAIT_HANDOFF = "待交接"
STATUS_AWAIT_TEST = "待检测"
STATUS_TESTING = "检测中"
STATUS_TEST_DONE = "检测完成"
STATUS_SENT = "已送测"
STATUS_DONE = "已完成"
STATUS_AWAIT_CHECKOUT = "待出库"
STATUS_CHECKED_OUT = "已出库"
STATUS_CONCLUDED = "结题"
STATUS_CANCELLED = "已取消"
# 质粒在已完成和已取消之间多两项手选状态。PCR 不加这两项。结题两种都有，不进统计块。
PLASMID_STATUS_OPTIONS = (
    STATUS_PENDING,
    STATUS_RUNNING,
    STATUS_DONE,
    STATUS_AWAIT_CHECKOUT,
    STATUS_CHECKED_OUT,
    STATUS_CONCLUDED,
    STATUS_CANCELLED,
)
# 下拉可手选。已完成只由交接写入。旧的检测状态不再手选，表头筛选仍留在 STATUS_OPTIONS。
PCR_STATUS_OPTIONS = (
    STATUS_PENDING,
    STATUS_RUNNING,
    STATUS_AWAIT_HANDOFF,
    STATUS_CONCLUDED,
    STATUS_CANCELLED,
)
# 表头筛选和统计用这份完整顺序。统计块页面只展示待转染、转染中、已完成、已取消。
STATUS_OPTIONS = (
    STATUS_PENDING,
    STATUS_RUNNING,
    STATUS_AWAIT_HANDOFF,
    STATUS_AWAIT_TEST,
    STATUS_TESTING,
    STATUS_TEST_DONE,
    STATUS_SENT,
    STATUS_DONE,
    STATUS_AWAIT_CHECKOUT,
    STATUS_CHECKED_OUT,
    STATUS_CONCLUDED,
    STATUS_CANCELLED,
)
# 旧 PCR 单还可能是这四项。没改状态、也没改两个日期时保持原样，不批量改。
PCR_LEGACY_STATUSES = frozenset({
    STATUS_AWAIT_TEST, STATUS_TESTING, STATUS_TEST_DONE, STATUS_SENT,
})
# 只能手选，不跟日期走，也不补日期。改别的字段（含完成日期）保持原状态。
PLASMID_CHECKOUT_STATUSES = frozenset({STATUS_AWAIT_CHECKOUT, STATUS_CHECKED_OUT})

FIELDS = model_fields(
    _O,
    readonly=(
        "transfection_order_id",
        "source_library_order_id",
        "instrument_on",
        "source_discovery_id",
        "manual_plate_layout",
    ),
)
# 选项、多值、状态联动由 _apply_fields 单独处理；其余列按模型列类型清洗。
CUSTOM_FIELDS = frozenset({
    "transfection_type",
    "status",
    "priority",
    "supply_mode",
    "target_codes",
    "plate_nos",
    "pcr_rows",
    "mouse_strain",
})
PCR_ROW_LIMITS = {"plate_no": ("板号", 64), "heavy_chain": ("重链", 128), "light_chain": ("轻链", 128)}
MAX_PCR_ROWS = 500
BREAK_FIELDS = frozenset({"remark", "detection_remark"})
# 交接到合成与验证或检测与合成后，转染类型、状态和转染、完成日期不能再改。
# PCR 交接把合成、发货日期原样带过去；质粒交接改用转染日期、完成日期。
HANDOFF_LOCKED_FIELDS = ("transfection_type", "status", "transfected_on", "finished_on")
# 送测转码对上唯一一条合成单时，只补这几项里还空着的；不改供应方式。
AUTOFILL_FIELDS = ("target_codes", "target_type", "synthetic_count", "synthetic_date", "arrival_date")
# 转染表上跟着工单走的字段，见 sync_protein_targets。
PROTEIN_SYNC_FIELDS = ("target_name", "target_codes", "mouse_strain")
# 质粒转染按蛋白名对上唯一原合成单时写入这些列。第一次导入只补空着的；
# 再整份导入则覆盖，对不上唯一原单就清空。不抄合成个数和两个日期。
SOURCE_ORDER_FIELDS = (
    "source_order_no",
    "target_name",
    "mouse_strain",
    "synthesis_code",
    "batch_label",
    "order_sender",
    "pm",
    "target_codes",
)
MAX_BATCH_SAVE_ITEMS = 500

TypeScope = frozenset[str] | None


def generate_order_id() -> str:
    suffix = "".join(secrets.choice(ORDER_ID_ALPHABET) for _ in range(ORDER_ID_RANDOM_LEN))
    return f"{TRANSFECTION_ORDER_PREFIX}{now_local().strftime('%y%m%d')}-{suffix}"


def _next_order_id(db: Session) -> str:
    for _ in range(ORDER_ID_MAX_ATTEMPTS):
        candidate = generate_order_id()
        if not db.scalar(select(_O.id).where(_O.transfection_order_id == candidate)):
            return candidate
    raise ValueError("无法分配转染工单号")


def _derived_plasmid_status(row: _O) -> str:
    if row.finished_on:
        return STATUS_DONE
    if row.transfected_on:
        return STATUS_RUNNING
    return STATUS_PENDING


def _derived_pcr_status(row: _O) -> str:
    """PCR 有完成日期停在待交接，不自动已完成。已完成只由交接写入。"""
    if row.finished_on:
        return STATUS_AWAIT_HANDOFF
    if row.transfected_on:
        return STATUS_RUNNING
    return STATUS_PENDING


def _check_status_dates(row: _O) -> None:
    if row.finished_on and not row.transfected_on:
        raise ValueError("请先填写转染日期")
    if row.finished_on and row.finished_on < row.transfected_on:
        raise ValueError("完成日期不能早于转染日期")


def _fill_finished_dates(row: _O) -> None:
    """和原来手选已完成一样：空的完成日期补今天，转染日期也空就先补今天。"""
    today = today_local()
    row.transfected_on = row.transfected_on or today
    row.finished_on = row.finished_on or today


def _apply_plasmid_status(row: _O, chosen: str | None) -> None:
    """质粒转染：状态跟着转染、完成日期走。已取消单独记。

    待出库、已出库只能手选，不补日期，也不要求先有完成日期。
    手选之后再改别的字段（含完成日期）保持这两项，不会被日期推回已完成。
    结题同样不补日期。再改别的字段保持结题，只有再手选别的状态才离开。
    """
    today = today_local()
    previous = row.status
    if chosen == STATUS_PENDING:
        row.transfected_on = None
        row.finished_on = None
    elif chosen == STATUS_RUNNING:
        row.transfected_on = row.transfected_on or today
        row.finished_on = None
    elif chosen == STATUS_DONE:
        _fill_finished_dates(row)
    _check_status_dates(row)
    if chosen == STATUS_CANCELLED or (chosen is None and previous == STATUS_CANCELLED):
        row.status = STATUS_CANCELLED
    elif chosen == STATUS_CONCLUDED or (chosen is None and previous == STATUS_CONCLUDED):
        row.status = STATUS_CONCLUDED
    elif chosen in PLASMID_CHECKOUT_STATUSES or (chosen is None and previous in PLASMID_CHECKOUT_STATUSES):
        row.status = chosen or previous
    else:
        row.status = _derived_plasmid_status(row)


def _apply_pcr_status(
    row: _O,
    chosen: str | None,
    *,
    finished_on_changed: bool,
    transfected_on_changed: bool,
    was_pcr: bool,
    previous_status: str | None,
) -> None:
    """PCR：完成日期推出待交接。已完成只由交接写入，没改完成日期时粘住。

    结题不补日期。再改别的字段（含完成日期）保持结题，结题可以手选已取消。
    已取消不跟日期走。旧的待检测、检测中、检测完成、已送测：没改状态也没改两个日期就保持。
    """
    today = today_local()
    if chosen == STATUS_PENDING:
        row.transfected_on = None
        row.finished_on = None
    elif chosen == STATUS_RUNNING:
        row.transfected_on = row.transfected_on or today
        row.finished_on = None
    elif chosen in {STATUS_AWAIT_HANDOFF, STATUS_DONE}:
        _fill_finished_dates(row)
    _check_status_dates(row)
    if chosen == STATUS_CANCELLED or (chosen is None and previous_status == STATUS_CANCELLED):
        row.status = STATUS_CANCELLED
        return
    if chosen == STATUS_CONCLUDED or (chosen is None and previous_status == STATUS_CONCLUDED):
        row.status = STATUS_CONCLUDED
        return
    if chosen == STATUS_DONE:
        row.status = STATUS_DONE
        return
    if chosen == STATUS_AWAIT_HANDOFF:
        row.status = STATUS_AWAIT_HANDOFF
        return
    if chosen in (STATUS_PENDING, STATUS_RUNNING):
        row.status = _derived_pcr_status(row)
        return
    dates_unchanged = not finished_on_changed and not transfected_on_changed
    if was_pcr and chosen is None and previous_status in PCR_LEGACY_STATUSES and dates_unchanged:
        row.status = previous_status
        return
    # 已经是已完成、这次没改完成日期的，继续留在已完成。改了完成日期就到待交接。
    if was_pcr and previous_status == STATUS_DONE and not finished_on_changed:
        row.status = STATUS_DONE
        return
    row.status = _derived_pcr_status(row)


def _apply_status(
    row: _O,
    chosen: str | None,
    *,
    finished_on_changed: bool,
    transfected_on_changed: bool = False,
    was_pcr: bool,
    previous_status: str | None,
) -> None:
    if row.transfection_type == TYPE_PCR:
        _apply_pcr_status(
            row,
            chosen,
            finished_on_changed=finished_on_changed,
            transfected_on_changed=transfected_on_changed,
            was_pcr=was_pcr,
            previous_status=previous_status,
        )
        return
    _apply_plasmid_status(row, chosen)


def _group_a_source(db: Session, row: _O) -> DiscoverySynthesisOrder | None:
    """这张转染来自 A 组、且那张 A 组有来源序列改造单时，返回那张原单。没有就返回 None。"""
    if not row.transfection_order_id:
        return None
    source_id = db.scalar(
        select(MolecularGroupAOrder.source_synthesis_order_id).where(
            MolecularGroupAOrder.transfection_order_id == row.transfection_order_id,
            MolecularGroupAOrder.source_synthesis_order_id.is_not(None),
        )
    )
    if not source_id:
        return None
    return db.get(_Synthesis, int(source_id))


# 来源改造单已经点过「交到合成与验证」才是这些状态。A组交接先写下的孔，来源还停在待转染，不算。
_SOURCE_HANDOFF_SEALED = frozenset({STATUS_WAIT_ASSAY, STATUS_ASSAYING, STATUS_COMPLETED})


def _layout_written(db: Session, order_no: str) -> bool:
    return (
        db.scalar(
            select(SynthesisSupernatantWell.id)
            .where(SynthesisSupernatantWell.order_no == order_no)
            .limit(1)
        )
        is not None
    )


def _follow_source_synthesis_status(db: Session, row: _O, previous_status: str | None) -> None:
    """转染变成待转染或转染中时，来源序列改造单跟同一个状态。其它状态不动原单。"""
    if row.transfection_type != TYPE_PLASMID:
        return
    if row.status not in {STATUS_PENDING, STATUS_RUNNING} or row.status == previous_status:
        return
    source = _group_a_source(db, row)
    if source is None or source.status == row.status:
        return
    if source.status in {"待检测", "检测中", "已完成", "已取消"}:
        return
    source.status = row.status


def _mark_done_for_handoff(row: _O) -> None:
    """点交接时改成已完成。完成日期空着补今天，转染日期也空就先补。PCR 下拉不能手选已完成。"""
    _apply_status(
        row,
        STATUS_DONE,
        finished_on_changed=False,
        transfected_on_changed=False,
        was_pcr=row.transfection_type == TYPE_PCR,
        previous_status=row.status,
    )


def _normalize_pcr_rows(value: Any) -> list[dict[str, Any]]:
    """PCR 转染抽屉里的板号行：板号、重链、轻链、数量；整行空的去掉。"""
    if value in (None, ""):
        return []
    if not isinstance(value, list):
        raise ValueError("板号行格式不正确")
    if len(value) > MAX_PCR_ROWS:
        raise ValueError(f"板号行最多 {MAX_PCR_ROWS} 行")
    rows = []
    for index, item in enumerate(value, start=1):
        if not isinstance(item, dict):
            raise ValueError("板号行格式不正确")
        cleaned: dict[str, Any] = {}
        for key, (label, limit) in PCR_ROW_LIMITS.items():
            text = str(item.get(key) or "").strip()
            if len(text) > limit:
                raise ValueError(f"第 {index} 行{label}不能超过 {limit} 个字符")
            cleaned[key] = text
        raw = item.get("quantity")
        if raw in (None, "") or (isinstance(raw, str) and not raw.strip()):
            cleaned["quantity"] = None
        else:
            try:
                quantity = int(str(raw).strip())
            except ValueError:
                raise ValueError(f"第 {index} 行数量必须是非负整数") from None
            if quantity < 0:
                raise ValueError(f"第 {index} 行数量必须是非负整数")
            cleaned["quantity"] = quantity
        if any(cleaned[key] for key in PCR_ROW_LIMITS) or cleaned["quantity"] is not None:
            rows.append(cleaned)
    return rows


def infer_target_type(db: Session, target_codes: Any) -> str | None:
    codes = normalize_target_codes(target_codes)
    if not codes:
        return None
    row = db.execute(
        select(Target.structural_properties, Target.structure_feature).where(Target.snum == codes[0])
    ).first()
    return parse_target_structure(row[0], row[1])["label"] if row else None


def _code_text(value: Any) -> str:
    return str(value or "").strip()


def _iso_date(value: Any) -> str | None:
    if value is None or value == "":
        return None
    if isinstance(value, date):
        return value.isoformat()
    text = str(value).strip()
    return text or None


def synthesis_matches(db: Session, synthesis_code: Any) -> list[dict[str, Any]]:
    """按送测转码精确匹配合成单。去首尾空白，空串不查，不返回供应方式。"""
    code = _code_text(synthesis_code)
    if not code:
        return []
    rows = db.scalars(
        select(_Synthesis)
        .where(func.trim(_Synthesis.synthesis_code) == code)
        .order_by(_Synthesis.id)
    ).all()
    items = []
    for row in rows:
        codes = row.target_codes if isinstance(row.target_codes, list) else []
        items.append({
            "id": row.id,
            "synthesis_order_id": row.synthesis_order_id,
            "order_no": row.order_no,
            "target_name": row.target_name,
            "target_codes": codes,
            "target_type": row.target_type,
            "synthetic_count": row.synthetic_count,
            "synthetic_date": _iso_date(row.synthetic_date),
            "arrival_date": _iso_date(row.arrival_date),
        })
    return items


def _is_blank(value: Any) -> bool:
    if value is None:
        return True
    if isinstance(value, str):
        return not value.strip()
    if isinstance(value, list):
        return not normalize_target_codes(value)
    return False


def _unique_source_order(db: Session, names: list[str]) -> DiscoverySynthesisOrder | None:
    """蛋白名对上清 sample_name：去首尾空白后原文相等。对上的蛋白只指向一张原单才返回那张。

    质粒转染交接写在 TRF- 工单号上的版布局孔不参与，避免盖掉合成公司原单。
    """
    wanted = {name.strip() for name in names if name and name.strip()}
    if not wanted:
        return None
    lookup_names = wanted | {name.lower() for name in wanted} | {name.upper() for name in wanted}
    wells = db.execute(
        select(SynthesisSupernatantWell.sample_name, SynthesisSupernatantWell.order_no).where(
            SynthesisSupernatantWell.sample_name.in_(lookup_names)
        )
    ).all()
    order_nos: set[str] = set()
    for sample_name, order_no in wells:
        sample = str(sample_name or "").strip()
        number = str(order_no or "").strip()
        if number.upper().startswith(TRANSFECTION_ORDER_PREFIX):
            continue
        if sample in wanted and number:
            order_nos.add(number)
    if len(order_nos) != 1:
        return None
    number = next(iter(order_nos))
    rows = db.scalars(
        select(_Synthesis)
        .where(_Synthesis.order_no.in_({number, number.lower(), number.upper()}))
        .order_by(_Synthesis.id)
    ).all()
    exact = [row for row in rows if str(row.order_no or "").strip() == number]
    if len(exact) != 1:
        return None
    return exact[0]


def _source_field_values(source: DiscoverySynthesisOrder) -> dict[str, Any]:
    return {
        "source_order_no": source.order_no,
        "target_name": source.target_name,
        "mouse_strain": source.mouse_strain,
        "synthesis_code": source.synthesis_code,
        "batch_label": source.batch_label,
        "order_sender": source.order_sender,
        "pm": source.pm,
        "target_codes": source.target_codes,
    }


def _write_source_field(order: _O, key: str, raw: Any, *, only_blank: bool) -> None:
    if only_blank and not _is_blank(getattr(order, key)):
        return
    if key == "target_codes":
        codes = normalize_target_codes(raw)
        if only_blank:
            if codes:
                order.target_codes = codes
            return
        order.target_codes = codes
        return
    if key == "mouse_strain":
        text = clean_text(FIELDS["mouse_strain"], join_tokens(raw, MOUSE_STRAIN_OPTIONS))
    else:
        text = clean_text(FIELDS[key], raw)
    if only_blank:
        if text:
            setattr(order, key, text)
        return
    setattr(order, key, text)


def _clear_source_order_fields(order: _O) -> None:
    for key in SOURCE_ORDER_FIELDS:
        if key == "target_codes":
            order.target_codes = []
        else:
            setattr(order, key, None)


def _target_type_was_inferred(db: Session, target_type: Any, target_codes: Any) -> bool:
    """空着，或正好等于按这些靶点编号推出来的值，才当成导入带出的靶点类型。"""
    if _is_blank(target_type):
        return True
    inferred = infer_target_type(db, target_codes)
    return bool(inferred) and target_type == inferred


def clear_plasmid_brought_fields(db: Session, order: _O) -> None:
    """整批删除质粒蛋白后，清掉导入带出的原订单字段。合成个数由调用方置空。

    靶点类型只在它等于按当时靶点编号推出来的值时清空。供应方式列不能空，
    新建时已经是内部转染，导入也只在本来为空时才写成内部转染，这里不动。
    不改转染类型、状态、日期、备注、负责人。
    """
    if order.transfection_type != TYPE_PLASMID:
        return
    previous_codes = list(order.target_codes or [])
    previous_type = order.target_type
    _clear_source_order_fields(order)
    if not _is_blank(previous_type) and _target_type_was_inferred(db, previous_type, previous_codes):
        order.target_type = None


def fill_plasmid_source_order(db: Session, order: _O, *, replacing: bool = False) -> None:
    """质粒转染导入成功后，按蛋白名对齐原合成单。对不上不报错。

    第一次导入只补还空着的列，手填不覆盖。
    本单已经有蛋白、再整份导入时：对上唯一原单就写成新单的值，不因格子里还有旧值就跳过；
    对不上唯一原单就清空这些列，不留上一张表的靶点和原订单号。
    不改日期、备注、转染类型、状态、负责人、供应方式。
    """
    if order.transfection_type != TYPE_PLASMID:
        return
    previous_codes = list(order.target_codes or [])
    previous_type = order.target_type
    names = [
        str(name)
        for name in db.scalars(
            select(_Protein.protein_name)
            .join(_Item, _Item.protein_id == _Protein.id)
            .where(_Item.order_id == order.id)
        ).all()
    ]
    source = _unique_source_order(db, names)
    if source is None:
        if replacing:
            _clear_source_order_fields(order)
            if not _is_blank(previous_type) and _target_type_was_inferred(db, previous_type, previous_codes):
                order.target_type = None
        return
    for key in SOURCE_ORDER_FIELDS:
        _write_source_field(order, key, _source_field_values(source)[key], only_blank=not replacing)
    if replacing and _target_type_was_inferred(db, previous_type, previous_codes):
        order.target_type = infer_target_type(db, order.target_codes)


def _apply_synthesis_autofill(db: Session, row: _O, payload: dict[str, Any], previous_code: str) -> None:
    """送测转码变了且只对上一条合成单时，补空着的靶点编号、类型、个数和两个日期。手填的不覆盖。"""
    if "synthesis_code" not in payload:
        return
    code = _code_text(row.synthesis_code)
    if code == previous_code:
        return
    matches = synthesis_matches(db, code)
    if len(matches) != 1:
        return
    match = matches[0]
    skip = {key for key in AUTOFILL_FIELDS if key in payload}
    if "target_codes" in payload:
        skip.add("target_type")
    if "target_codes" not in skip and not normalize_target_codes(row.target_codes):
        row.target_codes = normalize_target_codes(match["target_codes"])
    if "synthetic_count" not in skip and row.synthetic_count is None and match["synthetic_count"] is not None:
        row.synthetic_count = int(match["synthetic_count"])
    if "synthetic_date" not in skip and row.synthetic_date is None:
        row.synthetic_date = parse_date(match["synthetic_date"])
    if "arrival_date" not in skip and row.arrival_date is None:
        row.arrival_date = parse_date(match["arrival_date"])
    if "target_type" not in skip and not str(row.target_type or "").strip():
        typed = str(match.get("target_type") or "").strip()
        row.target_type = typed or infer_target_type(db, row.target_codes)


def _lock_label(row: _O, *, synthesis_id: str | None, detection_id: str | None) -> str | None:
    """已交接的下游单还在时，转染类型、状态和两个日期不能再改。"""
    if synthesis_id:
        return "已交接到合成与验证"
    if row.transfection_type == TYPE_PCR and detection_id:
        return "已交接到检测与合成"
    return None


def _guard_remark(row: _O, data: dict[str, Any], *, can_manage_remark: bool) -> None:
    """工单备注只给模块管理人和总管理。检测备注不算。没改内容不算改。"""
    if "remark" not in data:
        return
    cleaned = clean_field(FIELDS["remark"], data.get("remark"), keep_breaks=True)
    reject_remark_change(can_manage_remark, row.remark, cleaned)


def _apply_fields(row: _O, data: dict[str, Any], *, lock_label: str | None) -> None:
    before = {field: getattr(row, field) for field in HANDOFF_LOCKED_FIELDS}
    if "transfection_type" in data:
        row.transfection_type = str(normalize_choice(data.get("transfection_type"), TYPE_OPTIONS, "转染类型"))
    if "priority" in data:
        row.priority = normalize_priority(data.get("priority"))
    if "supply_mode" in data:
        raw_mode = data.get("supply_mode")
        row.supply_mode = str(
            normalize_choice(raw_mode or SUPPLY_MODE_INTERNAL, SUPPLY_MODE_OPTIONS, "供应方式")
        )
    if "target_codes" in data:
        row.target_codes = normalize_target_codes(data.get("target_codes"))
    if "plate_nos" in data:
        row.plate_nos = normalize_plate_nos(data.get("plate_nos"))
    if "pcr_rows" in data:
        row.pcr_rows = _normalize_pcr_rows(data.get("pcr_rows"))
    if "mouse_strain" in data:
        row.mouse_strain = clean_text(FIELDS["mouse_strain"], join_tokens(data.get("mouse_strain"), MOUSE_STRAIN_OPTIONS))
    for field, spec in FIELDS.items():
        if field in data and field not in CUSTOM_FIELDS:
            setattr(row, field, clean_field(spec, data[field], keep_breaks=field in BREAK_FIELDS))
    status_options = PCR_STATUS_OPTIONS if row.transfection_type == TYPE_PCR else PLASMID_STATUS_OPTIONS
    chosen = None
    if "status" in data:
        raw_status = str(data.get("status") or "").strip()
        # 旧状态原样带回来不算手选，避免只改备注时被拒，或被完成日期推成待交接。
        unchanged_closed = (
            row.transfection_type == TYPE_PCR
            and raw_status == str(before["status"] or "")
            and raw_status not in PCR_STATUS_OPTIONS
        )
        if not unchanged_closed:
            chosen = normalize_choice(data.get("status"), status_options, "状态")
    _apply_status(
        row,
        chosen,
        finished_on_changed=row.finished_on != before["finished_on"],
        transfected_on_changed=row.transfected_on != before["transfected_on"],
        was_pcr=before["transfection_type"] == TYPE_PCR,
        previous_status=before["status"],
    )
    if lock_label:
        changed = [FIELDS[field].label for field in HANDOFF_LOCKED_FIELDS if getattr(row, field) != before[field]]
        if changed:
            raise ValueError(f"{lock_label}，不能再改{'、'.join(changed)}")


def _handoff_ids(db: Session, codes: list[str]) -> dict[str, str]:
    """转染工单号 → 交接出去的合成与验证单号；交接时合成单的订单号写的就是转染工单号。"""
    if not codes:
        return {}
    rows = db.execute(
        select(_Synthesis.order_no, _Synthesis.synthesis_order_id).where(_Synthesis.order_no.in_(codes))
    ).all()
    found = {code: synthesis_id for code, synthesis_id in rows if code}
    missing = [code for code in codes if code not in found]
    if not missing:
        return found
    # 序列改造下到 A 组的原单不改 order_no。点交到合成与验证之后，孔在转染工单号上，来源单已是待检测及以后，这时才算已交接。
    # A组交质粒转染时就会先写孔，来源单那时还是待转染或转染中，不能据此锁蛋白、也不能挡住后面的交接。
    written = [
        code
        for code in db.scalars(
            select(SynthesisSupernatantWell.order_no)
            .where(SynthesisSupernatantWell.order_no.in_(missing))
            .distinct()
        ).all()
        if code
    ]
    if not written:
        return found
    linked = db.execute(
        select(
            MolecularGroupAOrder.transfection_order_id,
            _Synthesis.synthesis_order_id,
            _Synthesis.status,
        )
        .join(_Synthesis, _Synthesis.id == MolecularGroupAOrder.source_synthesis_order_id)
        .where(MolecularGroupAOrder.transfection_order_id.in_(written))
    ).all()
    linked_codes: set[str] = set()
    for code, synthesis_id, status in linked:
        if not code:
            continue
        linked_codes.add(code)
        if synthesis_id and status in _SOURCE_HANDOFF_SEALED:
            found.setdefault(code, synthesis_id)
    # 原单被删掉时 JOIN 对不上，孔还在就仍然算已交接，不能把状态和蛋白重新放开。
    marked = {
        code
        for code in db.scalars(
            select(MolecularGroupAOrder.transfection_order_id).where(
                MolecularGroupAOrder.transfection_order_id.in_(written),
                MolecularGroupAOrder.source_synthesis_order_id.is_not(None),
            )
        ).all()
        if code
    }
    for code in marked:
        if code not in linked_codes:
            found.setdefault(code, code)
    return found


def sync_protein_targets(db: Session, protein_ids: set[int]) -> None:
    """转染表的靶点、靶点编号、小鼠品系取自使用它的工单：按工单先后取第一个填了的，工单都没填时保留原值。
    靶点编号都能在靶点库查到时，靶点名称用库里的正式名称。"""
    if not protein_ids:
        return
    rows = db.execute(
        select(_Item.protein_id, _O.target_name, _O.target_codes, _O.mouse_strain)
        .join(_O, _O.id == _Item.order_id)
        .where(_Item.protein_id.in_(protein_ids))
        .order_by(_O.id)
    ).all()
    targets: dict[int, tuple[str | None, list[str]]] = {}
    strains: dict[int, str] = {}
    for protein_id, name, codes, strain in rows:
        if protein_id not in targets and (name or codes):
            targets[protein_id] = (name, list(codes or []))
        if protein_id not in strains and strain:
            strains[protein_id] = strain
    official = catalog_names_for_pairs(db, list(targets.values()))
    for protein in db.scalars(select(_Protein).where(_Protein.id.in_(set(targets) | set(strains)))).all():
        if protein.id in targets:
            name, codes = targets[protein.id]
            names = [official.get(code) for code in codes]
            protein.target_name = "&".join(names) if codes and all(names) else name
            protein.target_codes = codes
        if protein.id in strains:
            protein.mouse_strain = strains[protein.id]


def release_proteins(db: Session, order_id: int, protein_ids: set[int]) -> int:
    """本单清单里的这些蛋白去掉之后（关联已 flush）：本单登记、已没有工单在用的从转染表删除，
    其余重新同步靶点和小鼠品系。返回删除个数。"""
    if not protein_ids:
        return 0
    own = db.scalars(
        select(_Protein).where(_Protein.id.in_(protein_ids), _Protein.source_order_id == order_id).with_for_update()
    ).all()
    still_used = set(db.scalars(select(_Item.protein_id).where(_Item.protein_id.in_(protein_ids))).all())
    removed = {protein.id for protein in own if protein.id not in still_used}
    for protein in own:
        if protein.id in removed:
            db.delete(protein)
    db.flush()
    sync_protein_targets(db, protein_ids - removed)
    return len(removed)


def order_protein_ids(db: Session, order_ids: list[int]) -> set[int]:
    if not order_ids:
        return set()
    return set(db.scalars(select(_Item.protein_id).where(_Item.order_id.in_(order_ids))).all())


def _protein_counts(db: Session, order_ids: list[int]) -> dict[int, int]:
    if not order_ids:
        return {}
    rows = db.execute(
        select(_Item.order_id, func.count()).where(_Item.order_id.in_(order_ids)).group_by(_Item.order_id)
    ).all()
    return {order_id: int(count or 0) for order_id, count in rows}


def _detection_ids(db: Session, order_ids: list[int]) -> dict[int, str]:
    """PCR 转染工单主键 → 已交到的检测与合成单号。"""
    if not order_ids:
        return {}
    rows = db.execute(
        select(
            MolecularDetectionOrder.source_transfection_id,
            MolecularDetectionOrder.detection_order_id,
        ).where(MolecularDetectionOrder.source_transfection_id.in_(order_ids))
    ).all()
    return {source_id: detection_id for source_id, detection_id in rows}


def _uploads_root() -> Path:
    return Path(get_settings().repository_root) / "uploads"


def _full_path(storage_path: str) -> Path:
    return contained_path(_uploads_root(), storage_path)


def _handoff_files(db: Session, order_ids: list[int]) -> dict[int, dict[str, Any]]:
    if not order_ids:
        return {}
    rows = db.scalars(select(_Sheet).where(_Sheet.order_id.in_(order_ids))).all()
    return {item.order_id: {"id": item.id, "original_name": item.original_name} for item in rows}


def file_download(db: Session, file_id: int) -> tuple[Path, str]:
    record = db.get(_Sheet, file_id)
    if record is None:
        raise NotFoundError(MISSING_SHEET)
    path = _full_path(record.storage_path)
    if not path.is_file():
        raise NotFoundError(MISSING_SHEET)
    return path, record.original_name


def serialize_rows(db: Session, rows: list[_O]) -> list[dict[str, Any]]:
    """列表行：工单列 + 蛋白数 + 交到合成与验证、检测与合成的单号（未交接为 None）。"""
    order_ids = [row.id for row in rows]
    counts = _protein_counts(db, order_ids)
    handoffs = _handoff_ids(db, [row.transfection_order_id for row in rows])
    detections = _detection_ids(db, order_ids)
    sheets = _handoff_files(db, order_ids)
    serialized = []
    for row in rows:
        item = {
            **row.to_dict(),
            "protein_count": counts.get(row.id, 0),
            "synthesis_order_id": handoffs.get(row.transfection_order_id),
            "detection_order_id": detections.get(row.id),
            "handoff_file": sheets.get(row.id),
        }
        # 孔位只给版布局接口，列表和抽屉保存不带这份 JSON。
        item.pop("manual_plate_layout", None)
        serialized.append(item)
    return serialized


def handed_off_to(db: Session, row: _O) -> str | None:
    return _handoff_ids(db, [row.transfection_order_id]).get(row.transfection_order_id)


def load_order(db: Session, row_id: int, *, lock: bool = False) -> _O:
    stmt = select(_O).where(_O.id == row_id)
    row = db.scalar(stmt.with_for_update() if lock else stmt)
    if row is None:
        raise NotFoundError(MISSING_ROW)
    return row


def _target_pairs():
    return select(_O.target_name, _O.target_codes)


def search_recorded_targets(db: Session, keyword: str = "", limit: int = DEFAULT_RECORDED_TARGET_LIMIT) -> list[dict]:
    return recorded_target_search(db, _target_pairs(), keyword, limit)


HEADER_COLUMNS = header_columns(
    FIELDS,
    transfection_order_id=HeaderColumn(_O.transfection_order_id),
    source_library_order_id=HeaderColumn(_O.source_library_order_id),
    transfection_type=HeaderColumn(_O.transfection_type, order=TYPE_OPTIONS),
    target_name=target_column(_O.target_name, _O.target_codes),
    target_type=HeaderColumn(_O.target_type, order=tuple(TARGET_TYPE_OPTIONS)),
    supply_mode=HeaderColumn(_O.supply_mode, order=tuple(SUPPLY_MODE_OPTIONS)),
    status=HeaderColumn(_O.status, order=STATUS_OPTIONS),
    priority=HeaderColumn(_O.priority, order=tuple(PRIORITY_OPTIONS)),
    mouse_strain=csv_column(_O.mouse_strain, tuple(MOUSE_STRAIN_OPTIONS)),
    plate_nos=json_array_column(_O.plate_nos),
)


def _list_order(data: dict[str, Any]):
    spec = HEADER_COLUMNS.get(str(data.get("sort_field") or "").strip())
    direction = str(data.get("sort_dir") or "").strip()
    if spec is not None and direction in {"asc", "desc"}:
        return header_sort_clauses(spec, direction, _O.id)
    return (_O.id.desc(),)


def _filters(data: dict[str, Any], *, db: Session | None, header_except: str | None = None) -> list:
    filters = []
    for key, column, upper, label in (
        ("transfection_order_id", _O.transfection_order_id, True, "系统工单号"),
        ("project_code", _O.project_code, False, "项目编号"),
        ("source_library_order_id", _O.source_library_order_id, True, "来源文库工单号"),
    ):
        clause = code_search_clause(column, data.get(key), upper=upper, label=label)
        if clause is not None:
            filters.append(clause)
    target = recorded_target_clause(db, _O.target_name, _O.target_codes, data.get("target_name"), _target_pairs())
    if target is not None:
        filters.append(target)
    for key, column in (("study_type", _O.study_type), ("pm", _O.pm), ("remark", _O.remark)):
        terms = filter_terms(data.get(key))
        if terms:
            filters.append(or_(*(like_contains(column, term) for term in terms)))
    for key, column in (
        ("transfection_type", _O.transfection_type),
        ("status", _O.status),
        ("owner", _O.owner),
    ):
        clause = match_any(column, data.get(key))
        if clause is not None:
            filters.append(clause)
    strains = filter_terms(data.get("mouse_strain"))
    if strains:
        filters.append(or_(*(csv_token_clause(_O.mouse_strain, term) for term in strains)))
    priority = match_any(_O.priority, [normalize_priority(term) for term in filter_terms(data.get("priority"))])
    if priority is not None:
        filters.append(priority)
    for column, start_key, end_key in (
        (_O.transfected_on, "transfected_on_start", "transfected_on_end"),
        (_O.finished_on, "finished_on_start", "finished_on_end"),
    ):
        start = parse_date(data.get(start_key)) if data.get(start_key) else None
        end = parse_date(data.get(end_key)) if data.get(end_key) else None
        if start:
            filters.append(column >= start)
        if end:
            filters.append(column <= end)
    protein = str(data.get("protein_name") or "").strip()
    if protein:
        filters.append(
            _O.id.in_(
                select(_Item.order_id)
                .join(_Protein, _Protein.id == _Item.protein_id)
                .where(like_contains(_Protein.protein_name, protein))
            )
        )
    filters.extend(header_filter_clauses(db, HEADER_COLUMNS, data.get("field_filters"), except_field=header_except))
    return filters


def _stats(db: Session, payload: dict[str, Any]) -> dict[str, int]:
    """状态统计块不随当前选中的状态（顶部和表头）收缩。"""
    filtered = without_header_fields({key: value for key, value in payload.items() if key != "status"}, {"status"})
    counts = dict(
        db.execute(
            select(_O.status, func.count()).where(*_filters(filtered, db=db)).group_by(_O.status)
        ).all()
    )
    return {status: int(counts.get(status) or 0) for status in STATUS_OPTIONS}


def get_options(db: Session) -> dict[str, list[str]]:
    people: set[str] = set()
    for column in (_O.owner, _O.pm, _O.order_sender):
        for value in db.scalars(select(column).where(column.is_not(None)).distinct()).all():
            text = str(value or "").strip()
            if text:
                people.add(text)
    return {
        "types": list(TYPE_OPTIONS),
        "statuses": list(STATUS_OPTIONS),
        "priorities": list(PRIORITY_OPTIONS),
        "mouse_strains": list(MOUSE_STRAIN_OPTIONS),
        "target_types": list(TARGET_TYPE_OPTIONS),
        "supply_modes": list(SUPPLY_MODE_OPTIONS),
        # 人员下拉未输入关键字时先列出转染工单里的人员，输入后再查询全部在职人员。
        "people": sorted(people),
    }


def get_list(db: Session, data: dict[str, Any]) -> dict[str, Any]:
    payload = data or {}
    filters = _filters(payload, db=db)
    return paginate_select(
        db,
        select(_O).where(*filters),
        select(func.count()).select_from(_O).where(*filters),
        payload,
        order_by=_list_order(payload),
        serialize_rows=lambda rows: serialize_rows(db, rows),
        clamp_page=True,
        stats=_stats(db, payload),
    )


def get_column_values(db: Session, data: dict[str, Any]) -> dict[str, Any]:
    return header_column_values(
        db,
        HEADER_COLUMNS,
        data,
        lambda stmt, payload, field: stmt.where(*_filters(payload, db=db, header_except=field)),
        id_column=_O.id,
    )


def save(
    db: Session,
    data: dict[str, Any],
    created_by: str | None = None,
    *,
    can_manage_remark: bool = True,
) -> dict[str, Any]:
    payload = dict(data or {})
    expected = payload.pop("_expected", None)
    row_id = parse_row_id(payload.get("id"))
    if payload.get("id") not in (None, "") and row_id is None:
        raise ValueError("工单 ID 不正确")
    if row_id is None:
        row = _O(
            transfection_order_id=_next_order_id(db),
            transfection_type=str(normalize_choice(payload.get("transfection_type"), TYPE_OPTIONS, "转染类型")),
            status=STATUS_PENDING,
            priority=DEFAULT_PRIORITY,
            supply_mode=SUPPLY_MODE_INTERNAL,
            target_codes=[],
            plate_nos=[],
            pcr_rows=[],
            created_by=(created_by or "").strip() or None,
        )
        db.add(row)
        lock_label = None
        previous_code = ""
        previous_status = row.status
    else:
        row = load_order(db, row_id, lock=True)
        check_expected(row.to_dict(), expected, fields=FIELDS)
        detection_id = _detection_ids(db, [row.id]).get(row.id) if row.transfection_type == TYPE_PCR else None
        lock_label = _lock_label(row, synthesis_id=handed_off_to(db, row), detection_id=detection_id)
        previous_code = _code_text(row.synthesis_code)
        previous_status = row.status
    _guard_remark(row, payload, can_manage_remark=can_manage_remark)
    _apply_fields(row, payload, lock_label=lock_label)
    _follow_source_synthesis_status(db, row, previous_status)
    if "target_codes" in payload and "target_type" not in payload:
        row.target_type = infer_target_type(db, row.target_codes)
    _apply_synthesis_autofill(db, row, payload, previous_code)
    if row_id is None:
        db.flush()
        remember_new(db, "transfection", row.id)
    elif any(field in payload for field in PROTEIN_SYNC_FIELDS):
        db.flush()
        sync_protein_targets(db, order_protein_ids(db, [row.id]))
    db.commit()
    db.refresh(row)
    return serialize_rows(db, [row])[0]


def batch_save(db: Session, items: list[dict[str, Any]], *, can_manage_remark: bool = True) -> dict[str, Any]:
    parsed_items, row_ids = parse_batch_items(
        items,
        invalid_id_message="工单 ID 不正确",
        duplicate_message="同一工单不能重复提交",
        require_id=True,
        allow_empty=False,
        empty_message="没有需要保存的工单",
        max_items=MAX_BATCH_SAVE_ITEMS,
        too_many_message=f"单次最多保存 {MAX_BATCH_SAVE_ITEMS} 条工单",
    )
    rows_by_id = lock_rows_by_id(db, _O, row_ids, missing_message=MISSING_ROW)
    payloads = []
    for item in parsed_items:
        payload = dict(item)
        expected = payload.pop("_expected", None)
        row = rows_by_id[int(parse_row_id(payload.get("id")))]
        check_expected(row.to_dict(), expected, fields=FIELDS)
        payloads.append((row, payload))
    handoffs = _handoff_ids(db, [row.transfection_order_id for row in rows_by_id.values()])
    pcr_ids = [row.id for row in rows_by_id.values() if row.transfection_type == TYPE_PCR]
    detections = _detection_ids(db, pcr_ids)
    previous_codes = {row.id: _code_text(row.synthesis_code) for row, _payload in payloads}
    previous_statuses = {row.id: row.status for row, _payload in payloads}
    for row, payload in payloads:
        _guard_remark(row, payload, can_manage_remark=can_manage_remark)
        try:
            _apply_fields(
                row,
                payload,
                lock_label=_lock_label(
                    row,
                    synthesis_id=handoffs.get(row.transfection_order_id),
                    detection_id=detections.get(row.id),
                ),
            )
            _follow_source_synthesis_status(db, row, previous_statuses[row.id])
            if "target_codes" in payload and "target_type" not in payload:
                row.target_type = infer_target_type(db, row.target_codes)
            _apply_synthesis_autofill(db, row, payload, previous_codes[row.id])
        except ValueError as exc:
            raise ValueError(f"{row.transfection_order_id}：{exc}") from exc
    synced = [row.id for row, payload in payloads if any(field in payload for field in PROTEIN_SYNC_FIELDS)]
    if synced:
        db.flush()
        sync_protein_targets(db, order_protein_ids(db, synced))
    db.commit()
    rows = [row for row, _payload in payloads]
    for row in rows:
        db.refresh(row)
    return {"items": serialize_rows(db, rows)}


def _reopen_group_a(db: Session, row: _O) -> None:
    """质粒转染单删掉后，指着这张单号、还没结题的 A组退回待交接，并清空转染单号。

    来源改造单、A组入库单和转染单文件都不动。结题和旧的已结题留下。PCR 不走这里。
    """
    if row.transfection_type != TYPE_PLASMID:
        return
    code = row.transfection_order_id
    if not str(code or "").strip():
        return
    from modules.molecular_cell.group_a.service import (
        LEGACY_CONCLUDED,
        STATUS_CONCLUDED,
        STATUS_WAIT_HANDOFF,
    )

    group = db.scalar(
        select(MolecularGroupAOrder)
        .where(MolecularGroupAOrder.transfection_order_id == code)
        .limit(1)
        .with_for_update()
    )
    if group is None or group.status in {STATUS_CONCLUDED, LEGACY_CONCLUDED}:
        return
    group.status = STATUS_WAIT_HANDOFF
    group.transfection_order_id = None


def delete_order(db: Session, row_id: int) -> dict[str, int]:
    """删除工单和它的蛋白清单。本单登记的蛋白没有别的工单在用时一起删掉，仍在用的保留、不再归属本单。

    删的是质粒转染时，指着这张单号、还没结题的 A组退回待交接并清空转染单号。来源改造单和 A组文件不动。
    """
    row = load_order(db, row_id, lock=True)
    synthesis_id = handed_off_to(db, row)
    if synthesis_id:
        raise ValueError(f"已交接到合成与验证 {synthesis_id}，不能删除")
    if (
        db.scalar(
            select(MolecularDetectionOrder.id)
            .where(MolecularDetectionOrder.source_transfection_id == row.id)
            .limit(1)
            .with_for_update()
        )
        is not None
    ):
        raise ConflictError("已交接生成下游检测单，不能删除")
    sheet = db.scalar(select(_Sheet).where(_Sheet.order_id == row.id))
    sheet_path = sheet.storage_path if sheet is not None else None
    if sheet is not None:
        db.delete(sheet)
        db.flush()
    items = db.scalars(select(_Item).where(_Item.order_id == row.id)).all()
    for item in items:
        db.delete(item)
    db.flush()
    owned = set(db.scalars(select(_Protein.id).where(_Protein.source_order_id == row.id)).all())
    release_proteins(db, row.id, {item.protein_id for item in items} | owned)
    for protein in db.scalars(select(_Protein).where(_Protein.source_order_id == row.id)).all():
        protein.source_order_id = None
    if row.transfection_type == TYPE_PLASMID and str(row.transfection_order_id or "").strip():
        from models.supernatant import SynthesisSupernatantWell
        from modules.molecular_cell.transfection.plate_layout import _case_keys

        for well in db.scalars(
            select(SynthesisSupernatantWell).where(
                SynthesisSupernatantWell.order_no.in_(_case_keys(row.transfection_order_id))
            )
        ).all():
            db.delete(well)
    _reopen_group_a(db, row)
    deleted_id = int(row.id)
    db.delete(row)
    db.commit()
    if sheet_path:
        try:
            _full_path(sheet_path).unlink(missing_ok=True)
        except ValueError:
            pass
    return {"id": deleted_id}


def handoff_from_library(
    db: Session,
    library_row_id: int,
    created_by: str | None = None,
    scope: TypeScope = None,
) -> dict[str, Any]:
    """文库构建的单细胞孔板工单交接为一条 PCR 转染工单；一条文库工单只能交接一次。

    上机日期原样抄文库单 instrument_on，来源发现 ID 原样抄 source_discovery_id，空就空着。
    之后文库再改不回写，保存接口也不接受改这两列。质粒转染不写。
    """
    library = db.get(MolecularLibraryOrder, library_row_id)
    if library is None or (scope is not None and library.build_type not in scope):
        raise NotFoundError(MISSING_LIBRARY)
    require_closed_library_write(library, missing=MISSING_LIBRARY)
    if library.build_type != BUILD_PLATE:
        raise ValueError("只有单细胞孔板工单可以交接到转染与表达")
    if library.status == LIBRARY_CANCELLED:
        raise ValueError("已取消的文库工单不能交接")
    existing = db.scalar(
        select(_O.transfection_order_id).where(_O.source_library_order_id == library.library_order_id)
    )
    if existing:
        raise ValueError(f"已交接为转染工单 {existing}")
    row = _O(
        transfection_order_id=_next_order_id(db),
        transfection_type=TYPE_PCR,
        source_library_order_id=library.library_order_id,
        project_code=library.source_project_code,
        study_type=library.study_type,
        target_name=library.target_name,
        target_codes=list(library.target_codes or []),
        target_type=infer_target_type(db, library.target_codes),
        pm=library.pm,
        mouse_strain=library.mouse_strain,
        supply_mode=SUPPLY_MODE_INTERNAL,
        plate_nos=list(library.plate_nos or []),
        instrument_on=library.instrument_on,
        source_discovery_id=library.source_discovery_id,
        status=STATUS_PENDING,
        priority=library.priority or DEFAULT_PRIORITY,
        created_by=(created_by or "").strip() or None,
    )
    db.add(row)
    try:
        db.flush()
    except IntegrityError as exc:
        if is_duplicate_key(exc):
            raise ConflictError("这条文库工单刚被交接过，请刷新后查看") from exc
        raise
    remember_new(db, "transfection", row.id)
    db.commit()
    db.refresh(row)
    return serialize_rows(db, [row])[0]


def conclude(db: Session, row_id: int) -> dict[str, Any]:
    """结题：只把本单状态改成结题。不建下游单，不删已经交接出去的单，不补日期。"""
    row = load_order(db, row_id, lock=True)
    if row.status == STATUS_CONCLUDED:
        raise ValueError("这张转染工单已经结题")
    row.status = STATUS_CONCLUDED
    db.commit()
    db.refresh(row)
    return serialize_rows(db, [row])[0]


def handoff_to_detection(db: Session, row_id: int, created_by: str | None = None) -> dict[str, Any]:
    """PCR 转染点交接：状态改为已完成，并建一张检测与合成单。不建合成与验证单。

    已有检测单不覆盖。完成日期空着补今天，转染日期也空就先补，否则检测单建不出来。
    交接后不能再改转染类型、状态和两个日期。
    """
    from modules.molecular_cell.detection_synthesis.service import ensure_for_transfection

    row = load_order(db, row_id, lock=True)
    if row.transfection_type != TYPE_PCR:
        raise ValueError("只有 PCR转染可以交到检测与合成")
    if row.status == STATUS_CANCELLED:
        raise ValueError("已取消的转染工单不能交接")
    existing = _detection_ids(db, [row.id]).get(row.id)
    if existing:
        raise ValueError(f"已交接到检测与合成 {existing}")
    _mark_done_for_handoff(row)
    db.flush()
    created = ensure_for_transfection(db, row, created_by=created_by)
    if created is None:
        raise ValueError("检测单没有建成")
    db.commit()
    db.refresh(row)
    return {"detection_order_id": created.detection_order_id, "order": serialize_rows(db, [row])[0]}


_SOURCE_HANDOFF_COPY_FIELDS = (
    "priority",
    "project_code",
    "study_type",
    "pm",
    "target_name",
    "target_codes",
    "mouse_strain",
    "synthesis_code",
    "batch_label",
    "target_type",
    "order_sender",
)


def _fill_source_handoff_fields(source: _Synthesis, row: _O, protein_count: int) -> None:
    """来源改造单不新建。个数、日期、供应方式按新建质粒交接写上；其余字段转染单有值才覆盖。"""
    for name in _SOURCE_HANDOFF_COPY_FIELDS:
        value = getattr(row, name)
        if _is_blank(value):
            continue
        if name == "target_codes":
            value = list(normalize_target_codes(value))
        setattr(source, name, value)
    source.supply_mode = SUPPLY_MODE_INTERNAL
    source.synthetic_count = protein_count
    source.arrival_count = protein_count
    source.synthetic_date = _iso_date(row.transfected_on)
    source.arrival_date = _iso_date(row.finished_on)


def handoff_to_synthesis(
    db: Session, row_id: int, created_by: str | None = None, *, fill_reserved: bool = False
) -> dict[str, Any]:
    """质粒转染交接为合成与验证单。点交接时把状态改成已完成，不再要求点之前已经是已完成。

    来自 A 组且那张 A 组有来源序列改造单时，不再新建合成单，订单类型和订单号不动，备注不改。
    原单 status 改成待检测（已取消的不改），并写上合成个数、到货个数、合成日期、发货日期和供应方式内部转染。
    优先级、项目、课题类型、PM、靶点、靶点编号、小鼠、送测转码、批次、靶点类型、下单人有值才覆盖，空着不清掉原单。
    没有这条来源的，仍新建一条常规合成。订单号一律写转染工单号，不抄原订单编号。
    合成日期取转染日期，发货日期取完成日期，合成个数取蛋白数，供应方式固定内部转染。
    完成日期空着按手选已完成补今天，再拿补上的日期。写完发货日期后按到货日期推导；只检测亲和力仍是待检测。
    版布局仍写到转染工单号上。有手搓版布局时按那份孔写，不再竖排、不空 G12、H12；否则 fill_reserved 只在不成完全一致时排满 G12、H12。
    A组交接时可能已经写过一份，来源单还不是待检测及以后就不算交过，这里按当时的蛋白再写一次。
    PCR 转染不走这里。已经交接过的拒绝。
    """
    # 先锁合成队列再锁本单：锁队列前若本事务还没写过会先提交，反过来会放掉本单的行锁。
    lock_queue(db, _Synthesis)
    row = load_order(db, row_id, lock=True)
    if row.transfection_type != TYPE_PLASMID:
        raise ValueError("PCR转染请交到检测与合成")
    if row.status == STATUS_CANCELLED:
        raise ValueError("已取消的转染工单不能交接")
    existing = handed_off_to(db, row)
    if existing:
        raise ValueError(f"已交接到合成与验证 {existing}")
    protein_count = _protein_counts(db, [row.id]).get(row.id, 0)
    if not protein_count:
        raise ValueError("请先导入转染蛋白")
    source_id = db.scalar(
        select(MolecularGroupAOrder.source_synthesis_order_id).where(
            MolecularGroupAOrder.transfection_order_id == row.transfection_order_id,
            MolecularGroupAOrder.source_synthesis_order_id.is_not(None),
        )
    )
    if source_id:
        source = db.get(_Synthesis, int(source_id))
        if source is None:
            raise NotFoundError("来源改造单不存在")
        if source.status in _SOURCE_HANDOFF_SEALED and _layout_written(db, row.transfection_order_id):
            raise ValueError(f"已交接到合成与验证 {source.synthesis_order_id}")
        _mark_done_for_handoff(row)
        if source.status != "已取消":
            source.status = STATUS_WAIT_ASSAY
        _fill_source_handoff_fields(source, row, protein_count)
        assign_handoff_assay(source, row.detection_remark)
        sync_derived_statuses(source, changed_fields={"arrival_date"})
        from modules.molecular_cell.transfection.plate_layout import write_handoff_layout

        write_handoff_layout(db, row, fill_reserved=bool(fill_reserved))
        db.commit()
        db.refresh(row)
        return {"synthesis_order_id": source.synthesis_order_id, "order": serialize_rows(db, [row])[0]}
    _mark_done_for_handoff(row)
    plasmid = row.transfection_type == TYPE_PLASMID
    if plasmid:
        count = protein_count
        supply_mode = SUPPLY_MODE_INTERNAL
        synthetic_date = row.transfected_on
        arrival_date = row.finished_on
    else:
        count = row.synthetic_count if row.synthetic_count is not None else protein_count
        supply_mode = row.supply_mode or SUPPLY_MODE_INTERNAL
        synthetic_date = row.synthetic_date
        arrival_date = row.arrival_date
    synthesis_payload: dict[str, Any] = {
        "order_kind": ORDER_KIND_NORMAL,
        "supply_mode": supply_mode,
        "project_code": row.project_code,
        "study_type": row.study_type,
        "pm": row.pm,
        "target_name": row.target_name,
        "target_codes": list(row.target_codes or []),
        "mouse_strain": row.mouse_strain,
        "synthesis_code": row.synthesis_code,
        "batch_label": row.batch_label,
        "priority": row.priority,
        "synthetic_count": count,
        "arrival_count": count,
        "synthetic_date": synthetic_date.isoformat() if synthetic_date else None,
        "arrival_date": arrival_date.isoformat() if arrival_date else None,
    }
    target_type = row.target_type or infer_target_type(db, row.target_codes)
    if target_type:
        synthesis_payload["target_type"] = target_type
    saved = synthesis_service.save(
        db,
        synthesis_payload,
        created_by,
        commit=False,
        lock_queue=False,
        require_fields=True,
    )
    # 合成与验证保存时不接受手填转染工单号作订单号、也不接受直接写下单人，只能在这里直接写入。
    # 原订单编号 source_order_no 不写进合成单的订单号。
    synthesis = db.get(_Synthesis, saved["id"])
    synthesis.order_no = row.transfection_order_id
    if row.order_sender:
        synthesis.order_sender = row.order_sender
    assign_handoff_assay(synthesis, row.detection_remark)
    sync_derived_statuses(synthesis, changed_fields={"arrival_date"})
    if plasmid:
        from modules.molecular_cell.transfection.plate_layout import write_handoff_layout

        write_handoff_layout(db, row, fill_reserved=bool(fill_reserved))
    db.commit()
    return {"synthesis_order_id": synthesis.synthesis_order_id, "order": serialize_rows(db, [row])[0]}


EXPORT_COLUMNS = (
    ("系统工单号", "transfection_order_id"),
    ("来源文库工单号", "source_library_order_id"),
    ("项目编号", "project_code"),
    ("靶点", "target_name"),
    ("靶点编号", "target_codes"),
    ("靶点类型", "target_type"),
    ("课题类型", "study_type"),
    ("PM", "pm"),
    ("小鼠品系", "mouse_strain"),
    ("送测转码", "synthesis_code"),
    ("原订单编号", "source_order_no"),
    ("工单批次", "batch_label"),
    ("下单人", "order_sender"),
    ("转染类型", "transfection_type"),
    ("供应方式", "supply_mode"),
    ("板号", "plate_nos"),
    ("蛋白数", "protein_count"),
    ("合成个数", "synthetic_count"),
    ("合成日期", "synthetic_date"),
    ("发货日期", "arrival_date"),
    ("负责人", "owner"),
    ("状态", "status"),
    ("上机日期", "instrument_on"),
    ("转染日期", "transfected_on"),
    ("完成日期", "finished_on"),
    ("优先级", "priority"),
    ("合成与验证单号", "synthesis_order_id"),
    ("备注", "remark"),
)


def export_list_workbook(db: Session, data: dict[str, Any]):
    from utils.excel import build_list_workbook, cell_text

    payload = data or {}
    rows = db.scalars(select(_O).where(*_filters(payload, db=db)).order_by(*_list_order(payload))).all()
    table_rows = []
    for item in serialize_rows(db, list(rows)):
        item["plate_nos"] = cell_text(item["plate_nos"], "\n")
        table_rows.append([cell_text(item.get(key)) for _, key in EXPORT_COLUMNS])
    return build_list_workbook(
        sheet_title="转染与表达",
        filename_prefix="转染与表达",
        headers=[label for label, _ in EXPORT_COLUMNS],
        rows=table_rows,
    )
