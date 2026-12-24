"""Wind 交易日级同步记录。只取每日汇总，变化的日期再读取明细。"""
import json
import re
from datetime import datetime, timedelta, timezone

from sqlalchemy import text
from sqlalchemy.exc import DBAPIError

SYNC_FILE = "market_sync.json"
VERSION = 1
CHINA = timezone(timedelta(hours=8))
TEXT_FIELDS = {"S_INFO_CODE", "INDEX_CODE", "TRADE_STATUS", "SW_L1"}


def timestamp():
    return datetime.now(CHINA).isoformat(timespec="seconds")


def load_state(directory):
    try:
        record = json.loads((directory / SYNC_FILE).read_text(encoding="utf-8"))
        if (isinstance(record, dict) and record.get("version") == VERSION
                and isinstance(record.get("sources"), dict) and isinstance(record.get("files"), dict)):
            return record
    except (FileNotFoundError, ValueError):
        pass
    return {"version": VERSION, "sources": {}, "files": {}}


def has_baseline(state, name):
    source = state["sources"].get(name)
    if not isinstance(source, dict) or not isinstance(source.get("days"), dict):
        return False
    days = source["days"]
    if not all(re.fullmatch(r"[0-9]{8}", day) and isinstance(row, list) and len(row) == 4
               and isinstance(row[0], int) and row[0] > 0 for day, row in days.items()):
        return False
    return (bool(source.get("last_full_at")) and source.get("latest_trade_date") == max(days, default="")
            and source.get("rows") == sum(row[0] for row in days.values()))


def _summary_sql(query, columns, with_opdate):
    # 嵌入原始 SQL，沿用复权价格、行业版本、指数代码的全部过滤条件。
    # 两个不同种子的行摘要均按日求和，与源表返回顺序无关。行数可发现物理删除。
    sql = query.text.strip()
    if with_opdate:
        sql = sql.replace("SELECT ", 'SELECT opdate AS "SYNC_UPDATED", ', 1)
    updated = 'MAX(q."SYNC_UPDATED")' if with_opdate else "NULL"
    parts = []
    for col in columns[1:]:
        value = f'q."{col}"'
        if col not in TEXT_FIELDS:
            value = f"TO_CHAR({value}, 'TM9')"
        parts.append(f"COALESCE({value}, CHR(1))")
    row = " || CHR(31) || ".join(parts)
    return text(f"""
        SELECT q."TRADE_DT", COUNT(*),
               SUM(ORA_HASH({row}, 4294967295, 0)),
               SUM(ORA_HASH({row}, 4294967295, 1)), {updated}
        FROM ({sql}) q
        GROUP BY q."TRADE_DT"
    """)


def snapshot(connection, query, columns, params, report):
    """与明细查询共用同一只读事务。仅在缺少 OPDATE 列时改用交易日内容核对。"""
    try:
        result = connection.execute(_summary_sql(query, columns, True), params)
        has_opdate = True
    except DBAPIError as exc:
        message = str(exc.orig).upper()
        if "OPDATE" not in message or not ("ORA-00904" in message or "NO SUCH COLUMN" in message):
            raise
        report("该表无 OPDATE，按交易日行数和内容摘要核对变化。")
        result = connection.execute(_summary_sql(query, columns, False), params)
        has_opdate = False
    days = {}
    with result:
        for raw_day, count, first, second, updated in result:
            day = str(raw_day).strip()
            if not (re.fullmatch(r"[0-9]{8}", day) and params["start_dt"] <= day <= params["end_dt"]):
                raise ValueError(f"行情汇总中出现无效日期 {day}")
            if day in days:
                raise ValueError(f"行情汇总日期重复 {day}")
            days[day] = [int(count), int(first), int(second), str(updated) if updated is not None else None]
    return {
        "days": days,
        "rows": sum(row[0] for row in days.values()),
        "latest_trade_date": max(days, default=""),
        "has_opdate": has_opdate,
        "max_opdate": max((row[3] for row in days.values() if row[3]), default=None),
    }


def changed_days(previous, current, report):
    old, new = previous["days"], current["days"]
    dirty = {day for day in old.keys() | new.keys() if old.get(day) != new.get(day)}
    added = [d for d in dirty if d > previous["latest_trade_date"]]
    report(f"新增 {len(added)} 个交易日，共 {sum(new[d][0] for d in added):,} 行，"
           f"历史变动 {len(dirty) - len(added)} 个交易日（含补录、修订和删除）。")
    return dirty


def detail_queries(query, params, days):
    """日期不连续时只取指定日期，拆分较长的 IN 列表。所有值均使用绑定参数。"""
    if days is None:
        yield query, params
        return
    days = sorted(days)
    for offset in range(0, len(days), 500):
        group = days[offset:offset + 500]
        values = {f"day_{i}": day for i, day in enumerate(group)}
        names = ", ".join(f":{key}" for key in values)
        sql = text(f'{query.text.rstrip()} AND trade_dt IN ({names})')
        yield sql, dict(params, **values, start_dt=group[0], end_dt=group[-1])
