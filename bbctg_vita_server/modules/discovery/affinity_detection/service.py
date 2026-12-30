"""亲和力检测：订单、排班、订单附件、实验结果与原始数据。"""

import re
import secrets
from datetime import datetime
from pathlib import Path
from urllib.parse import urlparse

import requests
from fastapi import UploadFile
from sqlalchemy import ColumnElement, extract, func, literal, select, true
from sqlalchemy.orm import Session

from core.config import get_settings
from core.errors import ConflictError, NotFoundError
from models.discovery import DiscoveryAffinityDetection as Order, DiscoveryAffinityFile as Attachment
from utils.pagination import paginate_select
from utils.uploads import contained_path, read_limited, upload_filename

RESULT_EXTENSIONS = {".zip", ".xls", ".xlsx", ".xlsm", ".xlsb", ".doc", ".docx", ".docm"}
DOCUMENT_EXTENSIONS = RESULT_EXTENSIONS | {".rar", ".7z", ".tar", ".gz", ".tgz", ".bz2", ".xz"}
EXTENSIONS = DOCUMENT_EXTENSIONS | {
    ".jpg", ".jpeg", ".png", ".gif", ".bmp", ".webp", ".tif", ".tiff", ".heic", ".avif",
}
EXTERNAL_ORDER_EXTENSIONS = DOCUMENT_EXTENSIONS | {".pdf"}
FILE_FIELDS = {"order": "order_attachments", "result": "experiment_result", "raw": "raw_data"}
RESULT_LABELS = {"result": "实验结果", "raw": "原始数据"}
MAX_FILES = 20
MAX_OSS_PATH = 2048
LOCAL_STORAGE = re.compile(r"^\d+/(?:order|result|raw)/[0-9a-f]{32}\.[A-Za-z0-9]+$")


def _serialize(db: Session, rows: list[Order]) -> list[dict]:
    """按页批量取附件；不返回服务器路径。预计时长只从起止时间计算。"""
    items = {}
    for row in rows:
        item = {col.name: getattr(row, col.name) for col in Order.__table__.columns}
        item["repeat"] = item.pop("is_repeat")
        for key, value in item.items():
            if isinstance(value, datetime):
                item[key] = value.strftime("%Y-%m-%d %H:%M:%S")
        item["estimated_duration"] = ""
        if row.started_at and row.ended_at:
            hours = (row.ended_at - row.started_at).total_seconds() / 3600
            item["estimated_duration"] = f"{hours:.2f}".rstrip("0").rstrip(".") + " h"
        item.update({key: [] for key in FILE_FIELDS.values()})
        items[row.id] = item
    if items:
        files = db.scalars(select(Attachment).where(
            Attachment.detection_id.in_(list(items)), Attachment.removed_at.is_(None)
        ).order_by(Attachment.id))
        for file in files:
            key = FILE_FIELDS.get(file.kind)
            if key is None:
                continue
            items[file.detection_id][key].append({
                "id": file.id, "name": file.original_name, "size": file.byte_size, "uploaded_by": file.uploaded_by,
            })
    return list(items.values())


def _order_conditions(query: dict) -> list[ColumnElement[bool]]:
    conditions = []
    for field in (
        "target_name", "experiment_type", "project_level",
        "experimenter", "pm", "created_by", "notebook_no",
    ):
        value = (query.get(field) or "").strip()
        if value:
            conditions.append(getattr(Order, field).contains(value))
    owner = (query.get("experiment_owner") or "").strip()
    if owner:
        owner_list = literal("、") + Order.experiment_owner + literal("、")
        conditions.append(owner_list.contains(f"、{owner}、", autoescape=True))
    start = query.get("ordered_at_start")
    end = query.get("ordered_at_end")
    if start and end and end < start:
        raise ValueError("下单结束时间不能早于开始时间")
    if start:
        conditions.append(Order.ordered_at >= start)
    if end:
        conditions.append(Order.ordered_at <= end)
    return conditions


def _project_status() -> ColumnElement[str]:
    return func.coalesce(func.trim(Order.project_status), "")


def _status_condition(query: dict) -> ColumnElement[bool]:
    exact_status = query.get("project_status_exact")
    if exact_status is not None:
        return _project_status() == exact_status
    if project_status := (query.get("project_status") or "").strip():
        return Order.project_status.contains(project_status)
    return true()


def list_rows(db: Session, query: dict) -> dict:
    conditions = _order_conditions(query)
    status = _project_status()
    status_counts = {
        value: count for value, count in db.execute(
            select(status, func.count(Order.id)).where(*conditions).group_by(status)
        )
    }
    conditions.append(_status_condition(query))
    stmt = select(Order).where(*conditions)
    count_stmt = select(func.count(Order.id)).where(*conditions)
    return paginate_select(
        db, stmt, count_stmt, query,
        order_by=[Order.id.desc()], serialize_rows=lambda rows: _serialize(db, rows), clamp_page=True,
        stats={"project_status_counts": status_counts},
    )


def monthly_stats(db: Session, query: dict) -> dict:
    """按下单时间汇总匹配列表筛选条件的记录，不受分页影响。"""
    year = extract("year", Order.ordered_at)
    month = extract("month", Order.ordered_at)
    counts = db.execute(
        select(year, month, func.count(Order.id))
        .where(*_order_conditions(query), _status_condition(query))
        .group_by(year, month)
        .order_by(year.desc(), month)
    )
    return {
        "months": [{"year": y, "month": m, "count": count} for y, m, count in counts],
    }


def _lock_order(db: Session, row_id: int, version: int) -> Order:
    row = db.scalar(select(Order).where(Order.id == row_id).with_for_update().execution_options(populate_existing=True))
    if row is None:
        raise NotFoundError("亲和力检测记录不存在")
    if row.version != version:
        raise ConflictError("该记录已被其他人修改，请刷新后重试")
    return row


def save_schedule(db: Session, row_id: int, version: int, values: dict) -> dict:
    """校验时间并仅更新排班字段，允许同时清空开始和结束。"""
    start, end = values["started_at"], values["ended_at"]
    if (start is None) != (end is None):
        raise ValueError("请完整选择实验开始和结束的日期、时间")
    if start and end:
        if start.year < 1000 or any(t.second or t.microsecond for t in (start, end)):
            raise ValueError("实验时间请精确到分钟")
        if end <= start:
            raise ValueError("结束时间须晚于开始时间")
    row = _lock_order(db, row_id, version)
    row.is_repeat = values.pop("repeat")
    for field, value in values.items():
        setattr(row, field, value)
    row.version += 1
    db.flush()
    item = _serialize(db, [row])[0]
    db.commit()
    return item


def _file_path(relative: str) -> Path:
    return contained_path(Path(get_settings().repository_root) / "uploads" / "affinity-detection", relative)


def _commit_files(
    db: Session, row: Order, groups: dict[str, list[UploadFile]], actor: str,
) -> dict:
    """同一次确认只提交一次，任一文件失败则回滚并清理本次新文件。"""
    written = []
    try:
        db.flush()
        for kind, files in groups.items():
            extensions = RESULT_EXTENSIONS if kind in RESULT_LABELS else EXTENSIONS
            for upload in files:
                name = upload_filename(upload.filename)
                suffix = Path(name).suffix.lower()
                if suffix not in extensions or any(ord(char) < 32 for char in name):
                    if kind in RESULT_LABELS:
                        raise ValueError(f"{RESULT_LABELS[kind]}仅支持 ZIP、Excel 和 Word 文件")
                    raise ValueError("仅支持压缩包、图片、Excel 和 Word 文件")
                content = read_limited(upload, min(get_settings().upload_max_bytes, 50 * 1024 * 1024), label=name)
                if not content:
                    raise ValueError(f"文件不能为空：{name}")
                relative = f"{row.id}/{kind}/{secrets.token_hex(16)}{suffix}"
                path = _file_path(relative)
                path.parent.mkdir(parents=True, exist_ok=True)
                with path.open("xb") as stream:
                    written.append(path)
                    stream.write(content)
                db.add(Attachment(
                    detection_id=row.id, kind=kind, original_name=name, storage_path=relative,
                    byte_size=len(content), uploaded_by=actor,
                ))
        db.flush()
        item = _serialize(db, [row])[0]
        db.commit()
        return item
    except Exception:
        db.rollback()
        for path in written:
            path.unlink(missing_ok=True)
        raise


def _oss_path(path: str) -> str:
    """校验外部订单附件的 OSS 路径。"""
    text = str(path or "").strip()
    if not text or len(text) > MAX_OSS_PATH or any(ord(char) < 32 for char in text):
        raise ValueError("OSS 路径不合法")
    parsed = urlparse(text)
    if parsed.scheme and parsed.scheme not in {"http", "https", "oss"}:
        raise ValueError("OSS 路径不合法")
    return text


def _oss_filename(name: str) -> str:
    """校验外部订单附件文件名。"""
    filename = upload_filename(name)
    suffix = Path(filename).suffix.lower()
    if suffix not in EXTERNAL_ORDER_EXTENSIONS or any(ord(char) < 32 for char in filename):
        raise ValueError("外部订单附件仅支持压缩包、Excel、Word 和 PDF 文件")
    return filename


def _oss_download_url(stored: str) -> str:
    text = stored.strip()
    if text.startswith(("http://", "https://")):
        return text
    base = str(get_settings().affinity_oss_base_url or "").strip().rstrip("/")
    if not base:
        raise NotFoundError("未配置 OSS 访问地址")
    if text.startswith("oss://"):
        text = text[6:]
    return f"{base}/{text.lstrip('/')}"


def fetch_oss(stored: str) -> bytes:
    """按保存的 OSS 路径取回附件原件。"""
    url = _oss_download_url(stored)
    limit = min(get_settings().upload_max_bytes, 50 * 1024 * 1024)
    try:
        with requests.get(url, timeout=60, stream=True, allow_redirects=True) as response:
            if response.status_code != 200:
                raise NotFoundError("OSS 附件不存在或无法读取")
            chunks: list[bytes] = []
            size = 0
            for chunk in response.iter_content(64 * 1024):
                if not chunk:
                    continue
                size += len(chunk)
                if size > limit:
                    raise ValueError("OSS 附件超过大小上限")
                chunks.append(chunk)
    except requests.RequestException as exc:
        raise NotFoundError("无法从 OSS 读取附件") from exc
    content = b"".join(chunks)
    if not content:
        raise NotFoundError("OSS 附件为空")
    return content


def _commit_oss_paths(db: Session, row: Order, files: list[dict], actor: str) -> dict:
    """外部订单只保存文件名和 OSS 路径，不落本地磁盘。"""
    try:
        db.flush()
        for item in files:
            name = _oss_filename(item["fileName"])
            path = _oss_path(item["filePath"])
            db.add(Attachment(
                detection_id=row.id, kind="order", original_name=name, storage_path=path,
                byte_size=0, uploaded_by=actor,
            ))
        db.flush()
        item = _serialize(db, [row])[0]
        db.commit()
        return item
    except Exception:
        db.rollback()
        raise


def create_order(
    db: Session, values: dict, files: list, actor: str, *, external_order: bool = False,
) -> dict:
    if len(files) > MAX_FILES:
        raise ValueError("订单附件最多 20 个")
    if values.get("ordered_at") and values["ordered_at"].year < 1000:
        raise ValueError("下单时间不合法")
    if external_order:
        # 外部订单允许缺少靶点；沿用现有非空列，不虚构业务名称。
        values["target_name"] = values.get("target_name") or ""
    values["ordered_at"] = values.get("ordered_at") or datetime.now()
    row = Order(**values, created_by=actor)
    db.add(row)
    if external_order:
        return _commit_oss_paths(db, row, files, actor)
    return _commit_files(db, row, {"order": files}, actor)


def receive_external(
    db: Session, values: dict, files: list, created_by: str | None, created_by_set: bool,
) -> dict:
    """有实验项目编号且库中已存在时更新该单，否则新建。更新时未传的字段保持原值。"""
    if len(files) > MAX_FILES:
        raise ValueError("订单附件最多 20 个")
    if values.get("ordered_at") and values["ordered_at"].year < 1000:
        raise ValueError("下单时间不合法")
    code = values.get("experiment_project_code")
    if isinstance(code, str):
        code = code.strip() or None
        values["experiment_project_code"] = code
    row = None
    if code:
        row = db.scalar(
            select(Order).where(Order.experiment_project_code == code)
            .order_by(Order.id.desc()).with_for_update().execution_options(populate_existing=True)
        )
    if row is None:
        return create_order(db, dict(values), files, created_by or "", external_order=True)
    if "target_name" in values:
        row.target_name = values["target_name"] or ""
    for field, value in values.items():
        if field != "target_name":
            setattr(row, field, value)
    if created_by_set:
        row.created_by = created_by or ""
    row.version += 1
    if not files:
        try:
            db.flush()
            item = _serialize(db, [row])[0]
            db.commit()
            return item
        except Exception:
            db.rollback()
            raise
    now = datetime.now()
    for file in db.scalars(select(Attachment).where(
        Attachment.detection_id == row.id, Attachment.kind == "order", Attachment.removed_at.is_(None)
    )):
        file.removed_at = now
    return _commit_oss_paths(db, row, files, created_by or row.created_by)


def save_results(
    db: Session, row_id: int, version: int, remove_ids: list[int], files: list[UploadFile],
    raw_files: list[UploadFile], actor: str,
) -> dict:
    """一次保存两类文件，只允许移除当前记录的实验结果或原始数据。"""
    row = _lock_order(db, row_id, version)
    if not files and not raw_files and not remove_ids:
        raise ValueError("请先选择或移除文件")
    existing = {file.id: file for file in db.scalars(select(Attachment).where(
        Attachment.detection_id == row.id, Attachment.kind.in_(tuple(RESULT_LABELS)), Attachment.removed_at.is_(None)
    ).with_for_update())}
    removed = set(remove_ids)
    if len(removed) != len(remove_ids) or not removed.issubset(existing):
        raise ConflictError("文件不属于当前记录的实验结果或原始数据，或已移除")
    groups = {"result": files, "raw": raw_files}
    for kind, uploads in groups.items():
        kept = sum(file.kind == kind and file_id not in removed for file_id, file in existing.items())
        if kept + len(uploads) > MAX_FILES:
            raise ValueError(f"每条记录最多保留 {MAX_FILES} 个{RESULT_LABELS[kind]}文件")
    for file_id in remove_ids:
        existing[file_id].removed_at = datetime.now()
    row.version += 1
    return _commit_files(db, row, groups, actor)


def file_download(db: Session, file_id: int) -> tuple[Path | bytes, str]:
    file = db.get(Attachment, file_id)
    if file is None or file.removed_at is not None:
        raise NotFoundError("附件不存在或已移除")
    if LOCAL_STORAGE.fullmatch(file.storage_path or ""):
        path = _file_path(file.storage_path)
        if not path.is_file():
            raise NotFoundError("附件文件不存在")
        return path, file.original_name
    return fetch_oss(file.storage_path), file.original_name
