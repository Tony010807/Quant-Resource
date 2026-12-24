"""按表共享的 Wind 原始数据缓存。

同一张表（及同一取数日期字段）在项目根目录 Final Result/wind_cache/ 下只保存一份 Parquet，
列为所有因子用过的字段并集，所有因子和所有运行批次共用：
- 缺少本次所需字段、首次使用或距上次全量刷新超过 FULL_REFRESH_DAYS 天时，全量拉取；
- 刷新日期早于 today 时，按 opdate 增量拉取并以 object_id 覆盖旧行；
- 已刷新到 today 或更晚时直接读取。
today 由调用方传入观察截止日：同一批次的计算按同一日期判断，跨午夜不再补拉，
更新已有批次时，--recalc 使用提交时的全局行情截止日。
计算进程按表加锁，在锁内检查并按需刷新缓存。
"""

import json
import os
import time
from contextlib import contextmanager
from datetime import date
from pathlib import Path

import pandas as pd

from report_to_factor.factor_extraction.generate_code.sql.sql_validator import compile_raw_selects
from report_to_factor.factor_extraction.generate_code.wind_index.wind_dictionary import validate_field

CACHE_DIR = Path(__file__).resolve().parents[2] / "Final Result" / "wind_cache"
FULL_REFRESH_DAYS = 7
ROW_KEY = "object_id"
UPDATED = "opdate"


@contextmanager
def file_lock(path):
    """阻塞式独占文件锁，跨进程串行访问同一张缓存表。"""
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a+b") as handle:
        if os.name == "nt":
            import msvcrt

            handle.seek(0)
            while True:
                try:
                    msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
                    break
                except OSError:
                    time.sleep(0.5)
            try:
                yield
            finally:
                handle.seek(0)
                msvcrt.locking(handle.fileno(), msvcrt.LK_UNLCK, 1)
        else:
            import fcntl

            fcntl.flock(handle, fcntl.LOCK_EX)
            try:
                yield
            finally:
                fcntl.flock(handle, fcntl.LOCK_UN)


def cache_key(table, date_column):
    """根据表名和可选日期字段生成原始数据缓存键。"""
    return f"{table}__{date_column}" if date_column else table


def _ordered(*groups):
    """按首次出现顺序合并字段列表，跳过空字段和重复项。"""
    seen = []
    for group in groups:
        for column in group:
            if column and column not in seen:
                seen.append(column)
    return seen


def _read_meta(path):
    """读取缓存元数据，文件不可读或 JSON 无效时返回 None。"""
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def _write_atomic(data, meta, data_path, meta_path):
    """先写临时文件，再分别替换缓存数据和元数据文件。"""
    temporary = data_path.with_name(f".{data_path.name}.tmp")
    data.to_parquet(temporary, index=False)
    os.replace(temporary, data_path)
    meta_temporary = meta_path.with_name(f".{meta_path.name}.tmp")
    meta_temporary.write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(meta_temporary, meta_path)


def _select_sql(table, columns, date_column, since=None):
    """构造单表原始字段查询，按需追加增量更新的时间条件。"""
    sql = compile_raw_selects([{"table": table, "columns": columns, "date_filter_column": date_column}])[table]
    if since is None:
        return sql
    if validate_field(table, UPDATED)["field_type"] == "datetime64":
        bound = f"TO_DATE('{since}', 'YYYY-MM-DD HH24:MI:SS')"
    else:
        bound = "'" + since.replace("'", "") + "'"
    return sql + ("\n  AND " if "\nWHERE " in sql else "\nWHERE ") + f"w.{UPDATED} >= {bound}"


def _max_updated(data):
    """返回数据中最新的有效更新时间字符串，无法确定时返回 None。"""
    if UPDATED not in data or data.empty:
        return None
    latest = pd.to_datetime(data[UPDATED], errors="coerce").max()
    return None if pd.isna(latest) else latest.strftime("%Y-%m-%d %H:%M:%S")


def _upsert(old, new):
    """按行标识用新记录替换旧记录，并按原有列顺序追加增量数据。"""
    if new.empty:
        return old
    kept = old[~old[ROW_KEY].isin(new[ROW_KEY])]
    return pd.concat([kept, new[old.columns]], ignore_index=True)


def load_table(entry, *, query, today=None, cache_dir=CACHE_DIR, log=print):
    """返回 entry（table/columns/date_filter_column）对应的原始数据，列与 columns 完全一致。

    query(sql) 执行一条 SELECT 并返回 DataFrame。
    """
    table, columns, date_column = entry["table"], list(entry["columns"]), entry.get("date_filter_column")
    today = today or date.today().isoformat()
    key = cache_key(table, date_column)
    data_path, meta_path = cache_dir / f"{key}.parquet", cache_dir / f"{key}.json"
    with file_lock(cache_dir / f".{key}.lock"):
        meta = _read_meta(meta_path) if data_path.is_file() else None
        wanted = _ordered(columns, [date_column], [ROW_KEY, UPDATED])
        stale = (
            meta is None
            or not set(wanted) <= set(meta["columns"])
            or (date.fromisoformat(today) - date.fromisoformat(meta["full_refresh"])).days >= FULL_REFRESH_DAYS
            or (meta["refreshed"] < today and not meta.get("max_updated"))
        )
        data = None
        if stale:
            cache_columns = _ordered(meta["columns"] if meta else [], wanted)
            data = query(_select_sql(table, cache_columns, date_column))
            full_refresh = today
            log(f"Wind 全量取数：{key}，{len(data)} 行")
        elif meta["refreshed"] < today:
            cache_columns = meta["columns"]
            new = query(_select_sql(table, cache_columns, date_column, since=meta["max_updated"]))
            data = _upsert(pd.read_parquet(data_path), new)
            full_refresh = meta["full_refresh"]
            log(f"Wind 增量取数：{key}，新增或更新 {len(new)} 行")
        if data is not None:
            _write_atomic(data, {
                "table": table,
                "date_filter_column": date_column,
                "columns": cache_columns,
                "refreshed": today,
                "full_refresh": full_refresh,
                "max_updated": _max_updated(data),
                "rows": len(data),
            }, data_path, meta_path)
        else:
            log(f"复用 Wind 缓存：{key}")
        return pd.read_parquet(data_path, columns=columns)


def load_tables(mapping, **options):
    """按取数映射逐表加载缓存，返回以 Wind 表名为键的数据字典。"""
    return {entry["table"]: load_table(entry, **options) for entry in mapping}
