"""免疫实验和工作台的靶点名整段存大写。不改靶点编号、靶点类型、靶点大小。"""

import re
from typing import Any

from sqlalchemy import select, text
from sqlalchemy.orm import Session
from sqlalchemy.orm.attributes import flag_modified

from models.immunology import SerumImmProject, SerumImmWorkbench
from models.system import SysOperationLog

_LOWER = re.compile(r"[a-z]")
_OPERATOR = "灞波儿奔（机器人）"
_HAS_LOWER = "target_name COLLATE utf8mb4_bin REGEXP '[a-z]'"
_COUNT_PROJECT = text(f"SELECT COUNT(*) FROM serum_imm_project WHERE {_HAS_LOWER}")
_COUNT_WORKBENCH = text(f"SELECT COUNT(*) FROM serum_imm_workbench WHERE {_HAS_LOWER}")
_UPDATE_PROJECT = text(f"UPDATE serum_imm_project SET target_name = UPPER(target_name) WHERE {_HAS_LOWER}")
_UPDATE_WORKBENCH = text(
    "UPDATE serum_imm_workbench "
    "SET target_name = UPPER(target_name), updated_at = updated_at "
    f"WHERE {_HAS_LOWER}"
)


def uppercase_target_name(value: Any) -> Any:
    """整段转大写。不是字符串、或没有小写字母就原样返回，连字符和其他字符保留。"""
    if not isinstance(value, str) or not _LOWER.search(value):
        return value
    return value.upper()


def apply_serum_target_name_uppercase(db: Session) -> dict[str, int]:
    """把两列里带小写字母的靶点名改成大写。没有需要改的就不写审计。"""
    bind = db.get_bind()
    if bind is not None and bind.dialect.name == "mysql":
        counts = _apply_mysql(db)
    else:
        counts = _apply_rows(db)
    changed = counts["serum_imm_project"] + counts["serum_imm_workbench"]
    if changed:
        db.add(
            SysOperationLog(
                source="system",
                operator_name=_OPERATOR,
                action="update",
                operation_name="免疫实验靶点名改大写",
                operation_type="update",
                target_type="serum_imm_project",
                target_label="serum_imm_workbench",
                result="success",
                affected_count=changed,
                detail=dict(counts),
            )
        )
    return counts


def _count(db: Session, statement) -> int:
    return int(db.execute(statement).scalar() or 0)


def _apply_mysql(db: Session) -> dict[str, int]:
    counts = {
        "serum_imm_project": _count(db, _COUNT_PROJECT),
        "serum_imm_workbench": _count(db, _COUNT_WORKBENCH),
    }
    if not any(counts.values()):
        return counts
    db.execute(_UPDATE_PROJECT)
    db.execute(_UPDATE_WORKBENCH)
    remaining = {
        "serum_imm_project": _count(db, _COUNT_PROJECT),
        "serum_imm_workbench": _count(db, _COUNT_WORKBENCH),
    }
    if any(remaining.values()):
        raise RuntimeError(
            "免疫实验靶点名改大写后仍有小写："
            f"project={remaining['serum_imm_project']} workbench={remaining['serum_imm_workbench']}"
        )
    return counts


def _apply_rows(db: Session) -> dict[str, int]:
    return {
        "serum_imm_project": _uppercase_model(db, SerumImmProject),
        "serum_imm_workbench": _uppercase_model(db, SerumImmWorkbench),
    }


def _uppercase_model(db: Session, model: type) -> int:
    changed = 0
    rows = db.scalars(select(model).where(model.target_name.is_not(None))).all()
    for row in rows:
        name = row.target_name
        if not isinstance(name, str) or not _LOWER.search(name):
            continue
        updated_at = getattr(row, "updated_at", None)
        row.target_name = name.upper()
        if hasattr(row, "updated_at"):
            row.updated_at = updated_at
            flag_modified(row, "updated_at")
        changed += 1
    return changed
