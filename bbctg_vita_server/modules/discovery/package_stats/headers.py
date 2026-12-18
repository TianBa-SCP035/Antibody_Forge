"""分包统计表头筛选：按页上看到的文字取值，分页前筛完整结果。"""

from __future__ import annotations

from collections import defaultdict
from typing import Any

from sqlalchemy import String, and_, case, cast, exists, false, func, or_, select
from sqlalchemy.orm import Session

from models.discovery import TargetProjectStatistics as Stats
from models.discovery import TargetProjectStatisticsFile as StatsFile
from models.target import Target
from utils.header_filters import HeaderColumn, header_column_values, header_filter_clauses
from utils.target_structure import parse_target_structure

CONFIRMED = frozenset({"SUCCESS", "NO_DATA"})
MOUSE_TYPES = ("RM", "RL", "RN")
AFFINITY_WAIT = "亲和力待检测"
DISPLAY_DASH = "—"
DISPLAY_PENDING = "待更新"
EXPEDITE_ON = "已勾"
EXPEDITE_OFF = "未勾"


def confirmed_clause():
    return or_(
        Stats.statistics_status.in_(tuple(CONFIRMED)),
        and_(Stats.statistics_time.isnot(None), Stats.statistics_status.in_(("FAILED", "RUNNING"))),
    )


def _display_count(column):
    return case((confirmed_clause(), cast(column, String)), else_=DISPLAY_DASH)


def _target_labels(db: Session) -> dict[str, str | None]:
    labels = {}
    for snum, prop, feature in db.query(Target.snum, Target.structural_properties, Target.structure_feature):
        code = (snum or "").strip().upper()
        if code:
            labels[code] = parse_target_structure(prop, feature)["label"]
    return labels


def _snum_key():
    return func.upper(func.trim(Stats.snum))


def _id_clause(ids: list[int]):
    return Stats.id.in_(ids) if ids else false()


def _status_tokens(detail: Any, key: str, *, affinity: bool = False, nested: bool = True) -> list[str]:
    payload = detail if isinstance(detail, dict) else {}
    info = payload.get(key) if nested else payload
    statuses = (info or {}).get("statuses") or []
    tokens = []
    for item in statuses:
        status = str((item or {}).get("status") or "").strip()
        if not status:
            continue
        if affinity:
            status = "待检测" if status == AFFINITY_WAIT else "检测中"
        tokens.append(status)
    return tokens


def _empty_progress_text(updated) -> str:
    return DISPLAY_DASH if updated else DISPLAY_PENDING


def _progress_column(key: str, *, one_run: bool = False, affinity: bool = False) -> HeaderColumn:
    detail_col = Stats.one_run_detail if one_run else Stats.progress_detail
    updated_col = Stats.one_run_updated_at if one_run else Stats.progress_updated_at

    def tokens_of(detail, updated) -> list[str]:
        found = _status_tokens(detail, key, affinity=affinity, nested=not one_run)
        return found or [_empty_progress_text(updated)]

    def match(db: Session | None, wanted: list[str]):
        if db is None:
            return false()
        chosen = {str(item).strip() for item in wanted if str(item).strip()}
        ids = [
            row_id
            for row_id, detail, updated in db.query(Stats.id, detail_col, updated_col)
            if chosen.intersection(tokens_of(detail, updated))
        ]
        return _id_clause(ids)

    def values(db: Session, scoped, keyword: str) -> list[dict[str, Any]]:
        counts: dict[str, int] = defaultdict(int)
        rows = db.execute(scoped(select(detail_col, updated_col, Stats.id))).all()
        for detail, updated, _row_id in rows:
            for token in set(tokens_of(detail, updated)):
                counts[token] += 1
        text = str(keyword or "").strip().lower()
        found = [token for token in counts if not text or text in token.lower()]
        found.sort()
        return [{"value": token, "count": counts[token]} for token in found]

    return HeaderColumn(cast(detail_col, String), "multi", match=match, values=values, blank=false())


def _file_column() -> HeaderColumn:
    def match(_db, tokens: list[str]):
        names = [str(item).strip() for item in tokens if str(item).strip()]
        if not names:
            return false()
        return exists(select(StatsFile.id).where(StatsFile.stats_id == Stats.id, StatsFile.original_name.in_(names)))

    def values(db: Session, scoped, keyword: str) -> list[dict[str, Any]]:
        ids = [row_id for row_id, in db.execute(scoped(select(Stats.id))).all()]
        if not ids:
            return []
        counts: dict[str, int] = defaultdict(int)
        rows = db.query(StatsFile.stats_id, StatsFile.original_name).filter(StatsFile.stats_id.in_(ids)).all()
        seen: dict[int, set[str]] = defaultdict(set)
        for stats_id, name in rows:
            text = str(name or "").strip()
            if text:
                seen[int(stats_id)].add(text)
        for names in seen.values():
            for name in names:
                counts[name] += 1
        text = str(keyword or "").strip().lower()
        found = [name for name in counts if not text or text in name.lower()]
        found.sort()
        return [{"value": name, "count": counts[name]} for name in found]

    file_names = (
        select(func.group_concat(StatsFile.original_name))
        .where(StatsFile.stats_id == Stats.id)
        .correlate(Stats)
        .scalar_subquery()
    )
    return HeaderColumn(
        file_names,
        "multi",
        match=match,
        values=values,
        blank=~exists(select(StatsFile.id).where(StatsFile.stats_id == Stats.id)),
    )


def _target_column() -> HeaderColumn:
    def match(_db, tokens: list[str]):
        names = [str(item).strip() for item in tokens if str(item).strip()]
        if not names:
            return false()
        uppers = [item.upper() for item in names]
        return or_(Stats.name.in_(names), Stats.snum.in_(names), _snum_key().in_(uppers))

    def values(db: Session, scoped, keyword: str) -> list[dict[str, Any]]:
        rows = db.execute(scoped(select(Stats.name, Stats.snum, func.count(Stats.id)).group_by(Stats.name, Stats.snum))).all()
        grouped: dict[str, dict[str, Any]] = {}
        for name, snum, count in rows:
            value = str(name or "").strip()
            if not value:
                continue
            item = grouped.setdefault(value, {"value": value, "label": value, "aliases": [], "codes": [], "count": 0})
            item["count"] += int(count)
            code = str(snum or "").strip()
            if code and code not in item["codes"]:
                item["codes"].append(code)
        text = str(keyword or "").strip().lower()
        items = []
        for item in grouped.values():
            words = [item["label"], item["value"], *item["codes"]]
            if text and not any(text in str(word).lower() for word in words):
                continue
            items.append(item)
        items.sort(key=lambda item: str(item["label"]))
        return items

    return HeaderColumn(
        Stats.name,
        "multi",
        match=match,
        values=values,
        blank=or_(Stats.name.is_(None), Stats.name == ""),
    )


def _target_type_column(db: Session) -> HeaderColumn:
    labels = _target_labels(db)
    labeled = [code for code, label in labels.items() if label]

    def match(_db, tokens: list[str]):
        wanted = {str(item).strip() for item in tokens if str(item).strip()}
        codes = [code for code, label in labels.items() if label in wanted]
        return _snum_key().in_(codes) if codes else false()

    def values(inner: Session, scoped, keyword: str) -> list[dict[str, Any]]:
        counts: dict[str, int] = defaultdict(int)
        for snum, count in inner.execute(scoped(select(Stats.snum, func.count(Stats.id)).group_by(Stats.snum))).all():
            label = labels.get((snum or "").strip().upper())
            if label:
                counts[label] += int(count)
        text = str(keyword or "").strip().lower()
        found = [label for label in counts if not text or text in label.lower()]
        found.sort()
        return [{"value": label, "count": counts[label]} for label in found]

    blank = ~_snum_key().in_(labeled) if labeled else Stats.id.isnot(None)
    return HeaderColumn(Stats.snum, "multi", match=match, values=values, blank=blank)


def header_columns(db: Session) -> dict[str, HeaderColumn]:
    expedite = case((Stats.expedite.is_(True), EXPEDITE_ON), else_=EXPEDITE_OFF)
    return {
        "expedite": HeaderColumn(expedite, "enum", order=(EXPEDITE_ON, EXPEDITE_OFF)),
        "immune_reopen": HeaderColumn(Stats.immune_reopen),
        "files": _file_column(),
        "handler": HeaderColumn(Stats.handler),
        "name": _target_column(),
        "mouse_type": HeaderColumn(Stats.mouse_type, "enum", order=MOUSE_TYPES),
        "target_type": _target_type_column(db),
        "human_binding_clone_count": HeaderColumn(_display_count(Stats.human_binding_clone_count), "text"),
        "human_monkey_binding_clone_count": HeaderColumn(_display_count(Stats.human_monkey_binding_clone_count), "text"),
        "human_existing_package_count": HeaderColumn(_display_count(Stats.human_existing_package_count), "text"),
        "human_expected_package_count": HeaderColumn(Stats.human_expected_package_count, "number"),
        "human_package_gap": HeaderColumn(_display_count(Stats.human_package_gap), "text"),
        "human_monkey_existing_package_count": HeaderColumn(_display_count(Stats.human_monkey_existing_package_count), "text"),
        "human_monkey_expected_package_count": HeaderColumn(Stats.human_monkey_expected_package_count, "number"),
        "human_monkey_package_gap": HeaderColumn(_display_count(Stats.human_monkey_package_gap), "text"),
        "immune_info": _progress_column("immune_info"),
        "one_run_info": _progress_column("one_run_info", one_run=True),
        "production_info": _progress_column("production_info"),
        "affinity_info": _progress_column("affinity_info", affinity=True),
    }


DISPLAY_SORT_FIELDS = frozenset({
    "files", "target_type", "immune_info", "one_run_info", "production_info", "affinity_info",
})


def _progress_sort_text(row: Stats, field: str) -> str:
    if field == "one_run_info":
        tokens = _status_tokens(row.one_run_detail, field, nested=False)
        updated = row.one_run_updated_at
    else:
        tokens = _status_tokens(row.progress_detail, field, affinity=field == "affinity_info")
        updated = row.progress_updated_at
    return "、".join(tokens) if tokens else _empty_progress_text(updated)


def sort_display_rows(db: Session, rows: list[Stats], field: str, direction: str) -> list[Stats]:
    labels = _target_labels(db) if field == "target_type" else {}
    attached = {}
    if field == "files":
        from modules.discovery.package_stats.files import grouped
        attached = grouped(db, [int(row.id) for row in rows])

    def key(row: Stats):
        if field == "files":
            names = [str(item.get("original_name") or "").strip() for item in attached.get(int(row.id), [])]
            text = "、".join(name for name in names if name)
        elif field == "target_type":
            text = labels.get((row.snum or "").strip().upper()) or ""
        else:
            text = _progress_sort_text(row, field)
        blank = text in {"", DISPLAY_DASH, DISPLAY_PENDING}
        return (blank, text, row.name or "", row.mouse_type or "", int(row.id))

    filled = [row for row in rows if not key(row)[0]]
    blank = [row for row in rows if key(row)[0]]
    filled.sort(key=lambda row: (key(row)[2], key(row)[3], key(row)[4]))
    filled.sort(key=lambda row: key(row)[1], reverse=direction == "desc")
    blank.sort(key=lambda row: (key(row)[2], key(row)[3], key(row)[4]))
    return filled + blank


def apply_header_filters(db: Session, query, field_filters: Any, *, header_except: str | None = None):
    if not field_filters:
        return query
    clauses = header_filter_clauses(db, header_columns(db), field_filters, except_field=header_except)
    return query.filter(*clauses) if clauses else query


def apply_header_filters_stmt(db: Session, stmt, field_filters: Any, *, header_except: str | None = None):
    if not field_filters:
        return stmt
    clauses = header_filter_clauses(db, header_columns(db), field_filters, except_field=header_except)
    return stmt.where(*clauses) if clauses else stmt


def get_column_values(db: Session, data: dict[str, Any], apply_filters) -> dict[str, Any]:
    return header_column_values(
        db,
        header_columns(db),
        data,
        apply_filters,
        id_column=Stats.id,
    )
