import ast
import re
import sys
import unittest
from collections import Counter
from contextlib import nullcontext
from importlib import import_module
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from sqlalchemy import UniqueConstraint
from sqlalchemy.dialects import mysql
from sqlalchemy.orm import DeclarativeBase


SERVER = Path(__file__).resolve().parents[2]
MYSQL = mysql.dialect()


def _models():
    # 单独执行时不能导入 db.session：模块顶层会加载配置并创建引擎。
    class OfflineBase(DeclarativeBase):
        pass

    session = sys.modules.get("db.session")
    context = nullcontext()
    if session is None:
        session = SimpleNamespace(Base=OfflineBase)
        context = patch.dict(sys.modules, {"db.session": session})
    with context:
        for path in (SERVER / "models").glob("*.py"):
            if path.stem != "__init__":
                import_module(f"models.{path.stem}")
        return {
            mapper.local_table.name: mapper.class_
            for mapper in session.Base.registry.mappers
            if mapper.class_.__module__.startswith("models.")
        }


def _tables():
    sql = (SERVER.parent / "docs" / "vita-database.sql").read_text(encoding="utf-8")
    sql = re.sub(r"(?m)^\s*--.*$", "", sql).replace("`", "")
    tables = {}
    for name, body in re.findall(
        r"^\s*CREATE\s+TABLE\s+(?:IF\s+NOT\s+EXISTS\s+)?(\w+)\s*\((.*?)^\s*\)", sql, re.I | re.M | re.S
    ):
        if name in tables:
            raise AssertionError(f"重复建表: {name}")
        # 当前 DDL 每项独占一行，外键可跨行；不切开 DECIMAL 或表达式中的逗号。
        body = re.sub(r"\s+COMMENT\s+'(?:''|[^'])*'", "", body, flags=re.I)
        tables[name] = [" ".join(item.split()) for item in re.split(r",\s*\n", body.strip())]
    return tables


def _type(value):
    value = re.sub(r"\s+", "", value.upper()).replace("NUMERIC(", "DECIMAL(")
    return {
        "INTEGER": "INT",
        "INTEGERUNSIGNED": "INTUNSIGNED",
        "BOOL": "BOOLEAN",
        "TINYINT(1)": "BOOLEAN",
    }.get(value, value)


def _key(value):
    return re.sub(r"\s+", "", value.replace("`", "")).lower()


def _default(value):
    if value is None:
        return None
    value = str(value)
    if value.startswith("'") and value.endswith("'"):
        return value[1:-1].replace("''", "'")
    return {"TRUE": "1", "FALSE": "0", "CURRENT_TIMESTAMP()": "CURRENT_TIMESTAMP"}.get(value.upper(), value)


class SchemaTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.sql = _tables()
        cls.models = _models()

    def _pairs(self):
        for name in sorted(self.sql.keys() & self.models.keys()):
            yield name, self.sql[name], self.models[name].__table__

    def test_main_tables(self):
        self.assertTrue(self.sql)
        self.assertSetEqual(set(self.sql), set(self.models))

    def test_columns_and_primary_keys(self):
        for name, items, table in self._pairs():
            with self.subTest(table=name):
                columns = {}
                primary = []
                for item in items:
                    if match := re.fullmatch(r"PRIMARY KEY\s*\((.+)\)", item, re.I):
                        primary.extend(c.strip() for c in match[1].split(","))
                    elif not re.match(r"(?:UNIQUE|KEY|INDEX|CONSTRAINT|FOREIGN)\b", item, re.I):
                        match = re.fullmatch(r"(\w+)\s+(\w+(?:\([^)]*\))?(?: UNSIGNED)?)(.*)", item, re.I)
                        self.assertIsNotNone(match, item)
                        column, kind, options = match.groups()
                        self.assertNotIn(column, columns)
                        default = re.search(r"\bDEFAULT ('(?:''|[^'])*'|\S+)", options, re.I)
                        update = re.search(r"\bON UPDATE (\S+)", options, re.I)
                        options = re.sub(r"'(?:''|[^'])*'", "", options).upper()
                        if "PRIMARY KEY" in options:
                            primary.append(column)
                        columns[column] = (
                            _type(kind), "NOT NULL" not in options, "AUTO_INCREMENT" in options,
                            _default(default[1] if default else None), _default(update[1] if update else None),
                        )
                for column in primary:
                    kind, _, *rest = columns[column]
                    columns[column] = (kind, False, *rest)
                self.assertEqual(primary, list(table.primary_key.columns.keys()))
                self.assertSetEqual(set(columns), set(table.columns.keys()))
                for col in table.columns:
                    with self.subTest(column=col.name):
                        # 项目同时使用 Python 默认值和服务端默认值；核对实际取值。
                        default = col.server_default if col.server_default is not None else col.default
                        update = col.server_onupdate if col.server_onupdate is not None else col.onupdate
                        self.assertEqual(
                            columns[col.name],
                            (
                                _type(col.type.compile(dialect=MYSQL)), col.nullable, col is table.autoincrement_column,
                                _default(default.arg if default is not None else None),
                                _default(update.arg if update is not None else None),
                            ),
                        )
                        if col.default is not None and col.server_default is not None:
                            self.assertEqual(columns[col.name][3], _default(col.default.arg))

    def test_indexes_and_uniqueness(self):
        for name, items, table in self._pairs():
            with self.subTest(table=name):
                sql = Counter()
                for item in items:
                    if re.match(r"(?:UNIQUE|KEY|INDEX)\b", item, re.I):
                        match = re.fullmatch(r"(UNIQUE )?(?:KEY|INDEX) (\w+)\s*\((.+)\)", item, re.I)
                        self.assertIsNotNone(match, item)
                        sql[match[2], bool(match[1]), _key(match[3])] += 1
                orm = Counter(
                    (key.name, True, _key(",".join(key.columns.keys())))
                    for key in table.constraints if isinstance(key, UniqueConstraint)
                )
                for index in table.indexes:
                    # MySQL 函数索引的表达式不一定有对应的 Column。
                    expressions = ",".join(
                        str(expr.compile(dialect=MYSQL, compile_kwargs={"include_table": False}))
                        for expr in index.expressions
                    )
                    orm[index.name, bool(index.unique), _key(expressions)] += 1
                self.assertEqual(sql, orm)

    def test_foreign_keys(self):
        for name, items, table in self._pairs():
            with self.subTest(table=name):
                sql = Counter()
                for item in items:
                    if re.search(r"\bFOREIGN KEY\b", item, re.I):
                        match = re.fullmatch(
                            r"(?:CONSTRAINT (\w+) )?FOREIGN KEY\s*\(([^)]+)\) REFERENCES (\w+)\s*\(([^)]+)\)(.*)",
                            item, re.I,
                        )
                        self.assertIsNotNone(match, item)
                        actions = re.findall(r"ON (DELETE|UPDATE) (CASCADE|SET NULL|SET DEFAULT|NO ACTION|RESTRICT)", match[5].upper())
                        sql[match[1], _key(match[2]), match[3], _key(match[4]), tuple(sorted(actions))] += 1
                orm = Counter()
                for fk in table.foreign_key_constraints:
                    local = _key(",".join(fk.columns.keys()))
                    remote = _key(",".join(e.column.name for e in fk.elements))
                    actions = tuple((k, v.upper()) for k, v in (("DELETE", fk.ondelete), ("UPDATE", fk.onupdate)) if v)
                    orm[fk.name, local, fk.referred_table.name, remote, actions] += 1
                self.assertEqual(sql, orm)

    def test_models_referenced_in_modules(self):
        # 静态引用只作为闲置线索；单独 import、注释和测试代码都不算使用。
        referenced = set()
        for path in (SERVER / "modules").rglob("*.py"):
            tree = ast.parse(path.read_text(encoding="utf-8-sig"), filename=str(path))
            loaded = {n.id for n in ast.walk(tree) if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Load)}
            for node in ast.walk(tree):
                if isinstance(node, ast.ImportFrom) and (node.module or "").split(".")[0] == "models":
                    referenced.update(a.name for a in node.names if (a.asname or a.name) in loaded)
        unused = {name for name, model in self.models.items() if model.__name__ not in referenced}
        retired = {name for name, _, table in self._pairs() if table.info.get("retired")}
        # 新表必须接入生产模块；已退役的表也不能被业务代码悄悄重新启用。
        self.assertSetEqual(unused, retired)
