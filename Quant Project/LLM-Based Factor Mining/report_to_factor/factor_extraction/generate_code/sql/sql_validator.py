"""Validate Wind field selections, compile queries and preflight them in Oracle."""

import re

from pydantic import BaseModel, ConfigDict
from sqlalchemy.exc import SQLAlchemyError

from ..wind_index.wind_dictionary import validate_field


ORACLE_IDENTIFIER_BYTES = 30
WIND_START_DATE = "2020-01-01"
CALENDAR_TABLE = "AShareCalendar"
CALENDAR_DAY = "trade_days"


class WindFieldsUnmapped(RuntimeError):
    """The selection identified required fields outside the Wind catalog."""


class WindTableFields(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    table: str
    columns: list[str]
    date_filter_column: str | None


class RawWindSelection(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    mapping: list[WindTableFields]
    unmapped: list[str]


def compile_raw_selects(mapping):
    """Project physical columns and apply the selected date filter, if any."""
    selection = RawWindSelection.model_validate({"mapping": mapping, "unmapped": []})
    if not selection.mapping:
        raise ValueError("Wind 取数方案至少需要一张表。")
    selects = {}
    for entry in selection.mapping:
        table, columns = entry.table, entry.columns
        if table in selects or not columns or len(set(columns)) != len(columns):
            raise ValueError(f"Wind 表和字段必须非空且不重复：{table}。")
        date_column = entry.date_filter_column
        fields = columns
        if date_column is not None and date_column not in columns:
            fields = [*columns, date_column]
        for identifier in (table, *fields):
            if (
                not re.fullmatch(r"[A-Za-z][A-Za-z0-9_]*", identifier)
                or len(identifier.encode("utf-8")) > ORACLE_IDENTIFIER_BYTES
            ):
                raise ValueError(f"无效的 Oracle 11g 物理标识符：{identifier!r}。")
        cutoff = None
        for column in fields:
            info = validate_field(table, column)
            if not info["valid"] or (info["table"], info["field"]) != (table, column):
                raise ValueError(f"请使用 Wind 字典中的准确表名和字段名：{table}.{column}。")
            if column == date_column:
                date_type = info["field_type"]
                if date_type == "datetime64":
                    cutoff = f"DATE '{WIND_START_DATE}'"
                elif date_type == "str":
                    cutoff = f"'{WIND_START_DATE.replace('-', '')}'"
                else:
                    raise ValueError(f"取数日期字段必须为日期或日期字符串：{table}.{column}。")
        projection = ",\n    ".join(f'w.{column} AS "{column}"' for column in columns)
        sql = f"SELECT\n    {projection}\nFROM {table} w"
        if cutoff is not None:
            sql += f"\nWHERE w.{date_column} >= {cutoff}"
        selects[table] = sql
    return selects


def sql_script(selects):
    """按映射顺序将各表的查询语句拼接为一份 SQL 脚本。"""
    return ";\n\n".join(selects.values())


def build_raw_plan(response, catalog, preflight=None, *, progress=None):
    """对照 Wind 目录校验模型选取的原始字段，生成查询方案并按需预检 SQL。"""
    selection = RawWindSelection.model_validate(response)
    if selection.unmapped:
        if selection.mapping or any(not detail.strip() for detail in selection.unmapped):
            raise ValueError("字段缺失时 mapping 必须为空，并逐条提供非空的缺口说明。")
        raise WindFieldsUnmapped("Wind 字典无法匹配：" + "；".join(selection.unmapped))
    for entry in selection.mapping:
        columns = catalog.get(entry.table, {}).get("columns", {})
        if entry.table == CALENDAR_TABLE or entry.table not in catalog:
            raise ValueError(f"无效的 Wind 业务表：{entry.table}")
        fields = list(entry.columns)
        if entry.date_filter_column is not None:
            fields.append(entry.date_filter_column)
        missing = sorted(set(fields) - columns.keys())
        if missing:
            raise ValueError(f"{entry.table} 未收录字段：{', '.join(missing)}")
    mapping = [entry.model_dump() for entry in selection.mapping]
    if not mapping:
        raise ValueError("Wind 取数方案至少需要一张业务表。")
    if progress:
        progress("字段映射", "SQL 静态校验")
    mapping = [*mapping, {
        "table": CALENDAR_TABLE,
        "columns": [CALENDAR_DAY],
        "date_filter_column": CALENDAR_DAY,
    }]
    selects = compile_raw_selects(mapping)
    if progress:
        progress("SQL 静态校验", "Oracle SQL 预检")
    if preflight is not None:
        for sql in selects.values():
            preflight(sql)
        if progress:
            progress("Oracle SQL 预检", None)
    return {"mapping": mapping, "sql": sql_script(selects), "unmapped": []}


def restore_legacy_date_filters(mapping, sql):
    """Read date columns from older plans for recompilation without modifying them."""
    queries = sql.split(";\n\n")
    if len(queries) != len(mapping):
        raise ValueError("Wind SQL 与原始字段映射不一致。")

    restored = []
    for entry, query in zip(mapping, queries):
        if isinstance(entry, dict) and "date_filter_column" not in entry:
            match = re.search(r"\nWHERE w\.([A-Za-z][A-Za-z0-9_]*) >= [^\n]+\Z", query)
            if match is None:
                raise ValueError("旧版 Wind SQL 缺少原取数日期字段。")
            entry = {**entry, "date_filter_column": match.group(1)}
        restored.append(entry)
    return restored


def raw_plan_mapping(plan):
    """校验取数方案结构，返回带 date_filter_column 的字段映射（兼容旧方案）。"""
    if (
        not isinstance(plan, dict)
        or set(plan) != {"mapping", "sql", "unmapped"}
        or plan["unmapped"] != []
        or not isinstance(plan["mapping"], list)
        or not isinstance(plan["sql"], str)
    ):
        raise ValueError("Wind 原始取数方案结构不合法。")
    mapping = plan["mapping"]
    if any(isinstance(entry, dict) and "date_filter_column" not in entry for entry in mapping):
        mapping = restore_legacy_date_filters(mapping, plan["sql"])
    return mapping


def validate_raw_plan(plan):
    """重新编译字段映射，确认包含交易日历且 SQL 与映射一致，返回各表查询语句。"""
    mapping = raw_plan_mapping(plan)
    selects = compile_raw_selects(mapping)
    if not any(
        entry["table"] == CALENDAR_TABLE
        and CALENDAR_DAY in entry["columns"]
        and entry["date_filter_column"] == CALENDAR_DAY
        for entry in mapping
    ):
        raise ValueError("Wind 取数方案缺少 A 股交易日历。")
    if plan["sql"] != sql_script(selects):
        raise ValueError("Wind SQL 与原始字段映射不一致。")
    return selects


def preflight_wind_query(sql, *, engine_factory):
    """Ask Oracle to resolve a locally validated SELECT without fetching rows."""
    try:
        engine = engine_factory()
        connection = engine.connect()
    except (ImportError, ValueError, SQLAlchemyError) as exc:
        raise RuntimeError(f"Oracle SQL 预检不可用：连接失败（{type(exc).__name__}）") from exc

    with connection:
        try:
            connection.exec_driver_sql("SET TRANSACTION READ ONLY")
        except SQLAlchemyError as exc:
            raise RuntimeError("Oracle SQL 预检不可用：无法开启只读事务") from exc
        with connection.connection.driver_connection.cursor() as cursor:
            try:
                cursor.parse(sql)
            except engine.dialect.dbapi.DatabaseError as exc:
                error = exc.args[0] if exc.args else exc
                code = getattr(error, "code", None)
                detail = str(error).partition("\n")[0]
                if engine.dialect.is_disconnect(exc, connection.connection.driver_connection, cursor):
                    raise RuntimeError("Oracle SQL 预检不可用：解析时数据库连接中断") from exc
                if not code or code in {1013, 1031, 1034, 1089, 1090}:
                    raise RuntimeError(f"Oracle SQL 预检未完成：{detail}") from exc
                raise ValueError(f"Oracle SQL 预检失败：{detail}") from exc
