"""按交易日检查并更新 Wind 个股基础行情和沪深 300 行情，首次全量建立同步记录。"""

# 在项目根目录（agent_factor_main.py 所在目录）运行。行情和日志写入 Final Result/market_data/，目录不存在时自动创建。
# Windows（PowerShell）
# .\windows_runtime\python\python.exe -X utf8 -B .\market_data\refresh_market_data.py

# macOS（aiagent_env）
# /opt/anaconda3/envs/aiagent_env/bin/python -B market_data/refresh_market_data.py

# 默认查询至北京时间当天。可通过 --as-of YYYY-MM-DD 指定本次行情查询截止日。
# 默认自动更新。需要重新全量读取时加 --force-full。
# 仅刷新行情，不计算因子值，也不启动回测。两份 Parquet 均通过校验后再发布，保留已覆盖更晚日期的文件。

# 表 1  basic_data.parquet（A 股个股行情，每个交易日每只股票一行）
# | 字段                 | 含义                                |
# |----------------------|-------------------------------------|
# | TRADE_DT             | 交易日期                            |
# | S_INFO_CODE          | 股票代码                            |
# | ADJ_CLOSE            | 复权收盘价                          |
# | FLOAT_MV             | 流通市值                            |
# | TOTAL_MV             | 总市值                              |
# | SW_L1                | 申万一级行业代码                    |
# | TRADE_STATUS         | Wind 交易状态                       |
# | UP_DOWN_LIMIT_STATUS | 收盘涨跌停状态                      |
#
# TRADE_STATUS（交易状态，文本）
#   '停牌' 表示当日停牌，'交易' 表示正常交易。
#   'XD' 为除息日，'XR' 为除权日，'DR' 为除权除息日，'N' 为新股上市首日。
#
# UP_DOWN_LIMIT_STATUS（涨跌停状态，按收盘时判断）
#    1 表示收盘价等于涨停价。
#   -1 表示收盘价等于跌停价。
#    0 表示收盘时既未涨停也未跌停，包括盘中触及涨跌停、收盘前已打开的情况。
#   空值表示状态缺失，不能当作 0。是否停牌单独看 TRADE_STATUS。
#
# 表 2  csi300.parquet（沪深 300 指数行情，每个交易日一行）
# | 字段       | 含义                   |
# |------------|------------------------|
# | TRADE_DT   | 交易日期               |
# | INDEX_CODE | 指数代码（000300.SH）  |
# | CLOSE      | 指数收盘点位           |

import sys

sys.dont_write_bytecode = True

import argparse
import json
from collections import Counter
from datetime import date, datetime, timedelta, timezone
from itertools import zip_longest
from pathlib import Path
from tempfile import TemporaryDirectory
from time import perf_counter

import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq
from filelock import FileLock
from sqlalchemy import text

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from market_data import sync_state as sync
from market_data.publication import publish_files, recover_publication

MARKET_DATA = ROOT / "Final Result" / "market_data"
OUTPUT_FILE = MARKET_DATA / "basic_data.parquet"
INDEX_OUTPUT_FILE = OUTPUT_FILE.with_name("csi300.parquet")
INDEX_CODE = "000300.SH"
STOCK_COLUMNS = (
    "TRADE_DT", "S_INFO_CODE", "ADJ_CLOSE", "FLOAT_MV", "TOTAL_MV",
    "SW_L1", "TRADE_STATUS", "UP_DOWN_LIMIT_STATUS",
)
INDEX_COLUMNS = ("TRADE_DT", "INDEX_CODE", "CLOSE")


# 申万一级指数每日成分。2021 版启用前包含采掘，之后改用新版行业。
SW_COMMON = (
    "010", "030", "040", "050", "080", "880", "110", "120", "130",
    "140", "150", "160", "170", "180", "200", "210", "780", "790",
    "230", "710", "720", "730", "890", "740", "750", "760", "770",
)
SW_CODES = ", ".join(f"'801{suffix}.SI'" for suffix in SW_COMMON)
STOCK_KEYS = ["TRADE_DT", "S_INFO_CODE"]
CHUNK_SIZE = 100_000

PRICE_QUERY = text("""
    SELECT trade_dt AS "TRADE_DT",
           s_info_windcode AS "S_INFO_CODE",
           s_dq_adjclose AS "ADJ_CLOSE",
           s_dq_tradestatus AS "TRADE_STATUS"
    FROM AShareEODPrices
    WHERE trade_dt BETWEEN :start_dt AND :end_dt
      AND s_dq_adjclose > 0
""")

INDICATOR_QUERY = text("""
    SELECT trade_dt AS "TRADE_DT",
           s_info_windcode AS "S_INFO_CODE",
           s_dq_mv AS "FLOAT_MV",
           s_val_mv AS "TOTAL_MV",
           up_down_limit_status AS "UP_DOWN_LIMIT_STATUS"
    FROM AShareEODDerivativeIndicator
    WHERE trade_dt BETWEEN :start_dt AND :end_dt
""")

INDUSTRY_QUERY = text(f"""
    SELECT trade_dt AS "TRADE_DT",
           s_con_windcode AS "S_INFO_CODE",
           s_info_windcode AS "SW_L1"
    FROM ASWSIndexCloseWeight
    WHERE trade_dt BETWEEN :start_dt AND :end_dt
      AND (s_info_windcode IN ({SW_CODES})
           OR (trade_dt < '20211213' AND s_info_windcode = '801020.SI')
           OR (trade_dt >= '20211213' AND s_info_windcode IN
               ('801950.SI','801960.SI','801970.SI','801980.SI')))
""")

STOCK_SOURCES = (
    ("prices", PRICE_QUERY, (*STOCK_KEYS, "ADJ_CLOSE", "TRADE_STATUS")),
    ("indicators", INDICATOR_QUERY, (*STOCK_KEYS, "FLOAT_MV", "TOTAL_MV", "UP_DOWN_LIMIT_STATUS")),
    ("industry", INDUSTRY_QUERY, (*STOCK_KEYS, "SW_L1")),
)


CSI300_CLOSE_QUERY = text("""
    SELECT trade_dt AS "TRADE_DT",
           s_info_windcode AS "INDEX_CODE",
           s_dq_close AS "CLOSE"
    FROM AIndexEODPrices
    WHERE s_info_windcode = :index_code
      AND trade_dt BETWEEN :start_dt AND :end_dt
      AND s_dq_close > 0
""")

INDEX_SOURCES = (("csi300", CSI300_CLOSE_QUERY, INDEX_COLUMNS),)


def _date_range(as_of=None):
    """固定所有 Wind 查询的起止日期，包含截止日。"""
    cutoff = as_of or datetime.now(timezone(timedelta(hours=8))).date()
    return {"start_dt": "20200101", "end_dt": cutoff.strftime("%Y%m%d")}


def _normalize_quotes(quotes, columns):
    """统一行情列名、日期和代码，按字段规则处理缺失值并校验价格。"""
    # 列名去除首尾空格并统一大写，兼容 Oracle 返回的小写别名。重名或缺少必需列时报错。
    quotes = quotes.rename(columns=lambda column: str(column).strip().upper())
    if not quotes.columns.is_unique or not set(columns).issubset(quotes.columns):
        raise ValueError(f"Wind 行情列不匹配。需要 {', '.join(columns)}，实际返回 {list(quotes.columns)}。")

    date_col, code_col, *fields = columns
    # 按当前数据源约定的列名和顺序取列，忽略多余字段。
    quotes = quotes.loc[:, list(columns)].copy()
    # TRADE_DT 去除首尾空格后转为日期，解析失败先记为 NaT，随后统一报错。
    dates = pd.to_datetime(quotes[date_col].astype("string").str.strip(), format="ISO8601", errors="coerce")
    # 股票代码或指数代码去除首尾空格并转大写，缺失或空白代码会触发报错。
    codes = quotes[code_col].astype("string").str.strip().str.upper()
    if dates.isna().any() or codes.fillna("").eq("").any():
        raise ValueError("Wind 行情存在无效交易日或空证券代码")
    quotes[date_col] = dates
    quotes[code_col] = codes
    for field in fields:
        if field in ("SW_L1", "TRADE_STATUS"):
            # 行业代码和交易状态去除首尾空格，空字符串转为缺失。保留停牌记录。
            labels = quotes[field].astype("string").str.strip()
            if field == "SW_L1":
                # 仅将申万行业代码转为大写，交易状态保留原文。
                labels = labels.str.upper()
            quotes[field] = labels.mask(labels.eq(""))
            continue
        if field == "UP_DOWN_LIMIT_STATUS":
            # 涨跌停状态转为可空整数 Int8。0 表示未涨跌停，不能用来填补缺失状态。
            quotes[field] = pd.to_numeric(quotes[field], errors="raise").astype("Int8")
            continue
        # 市值和价格转为浮点数，遇到无法解析的非空值时报错。
        values = pd.to_numeric(quotes[field], errors="raise").astype(float)
        valid = values.gt(0) & values.lt(float("inf"))
        if field in ("FLOAT_MV", "TOTAL_MV"):
            # 流通市值和总市值缺失、非正或无穷时置空，保留该行。
            quotes[field] = values.where(valid)
        else:
            # 个股复权收盘价和指数收盘价必须为正且有限，缺失或无效时终止刷新。
            if not valid.all():
                raise ValueError("Wind 行情存在非正或非有限价格，已有行情文件保留。")
            quotes[field] = values
    return quotes


def _schema(columns):
    """根据输出列定义交易日、代码、价格和状态字段的 Arrow 存储类型。"""
    types = {"SW_L1": pa.string(), "TRADE_STATUS": pa.string(), "UP_DOWN_LIMIT_STATUS": pa.int8()}
    return pa.schema([
        (columns[0], pa.timestamp("ns")),
        (columns[1], pa.string()),
        *((field, types.get(field, pa.float64())) for field in columns[2:]),
    ])


def write_quotes_parquet(chunks, output_path, columns, keys, label, check=None):
    """把已清洗、按 keys 升序的行情块写成 Parquet。成功后替换文件，返回行数和最新行情日。"""
    output_path = Path(output_path)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    schema = _schema(columns)
    rows = 0
    any_valid = False
    last_key = None
    with TemporaryDirectory(dir=output_path.parent) as staging_dir:
        staged = Path(staging_dir) / output_path.name
        with pq.ParquetWriter(staged, schema, compression="zstd") as writer:
            for chunk in chunks:
                if chunk.empty:
                    continue
                any_valid |= bool(chunk[columns[2]].notna().any())
                if check is not None:
                    check(chunk)
                key_frame = chunk.loc[:, keys]
                if key_frame.duplicated().any() or (last_key and tuple(key_frame.iloc[0]) <= last_key):
                    raise ValueError(f"{label}存在重复的交易日和证券代码，已有行情文件保留。")
                last_key = tuple(key_frame.iloc[-1])
                writer.write_table(pa.Table.from_pandas(chunk, schema=schema, preserve_index=False))
                rows += len(chunk)
        if not rows or not any_valid:
            raise ValueError(f"未得到有效的{label}，已有行情文件保留。")
        staged.replace(output_path)
    return rows, f"{last_key[0]:%Y%m%d}"


def _check_index_code(quotes):
    """检查当前行情块中的指数代码是否全部为沪深 300。"""
    if not quotes["INDEX_CODE"].eq(INDEX_CODE).all():
        raise ValueError(f"返回了非 {INDEX_CODE} 的指数行情，已有指数行情文件保留。")


def _stage_source(connection, params, staging, source, snapshot, dirty, report):
    """按交易日批量取明细，逐季暂存。对照同一数据库快照核对每一天的行数。"""
    name, query, columns = source
    started = perf_counter()
    schema = _schema(columns)
    counts = Counter()
    rows = part_id = 0
    days = snapshot["days"]
    expected = {day: row[0] for day, row in days.items() if dirty is None or day in dirty}
    report(f"{name} 开始读取，共 {len(expected):,} 个交易日，预计 {sum(expected.values()):,} 行")
    for sql, binds in sync.detail_queries(query, params, dirty):
        for chunk in pd.read_sql_query(sql, connection, params=binds, chunksize=CHUNK_SIZE):
            if chunk.empty:
                continue
            frame = _normalize_quotes(chunk, columns)
            if name == "csi300":
                _check_index_code(frame)
            for day, n in frame["TRADE_DT"].value_counts().items():
                counts[day.strftime("%Y%m%d")] += int(n)
            rows += len(frame)
            for period, part in frame.groupby(frame["TRADE_DT"].dt.to_period("Q"), sort=False):
                folder = staging / name / str(period)
                folder.mkdir(parents=True, exist_ok=True)
                table = pa.Table.from_pandas(part, schema=schema, preserve_index=False)
                pq.write_table(table, folder / f"{part_id}.parquet", compression="snappy")
            part_id += 1
            report(f"{name} 暂存第 {part_id} 批，累计 {rows:,} 行，耗时 {perf_counter() - started:.2f} 秒")
    if dict(counts) != expected:
        raise ValueError(f"{name} 明细与按日汇总行数不符，停止发布。")
    report(f"{name} 读取及暂存 {rows:,} 行，耗时 {perf_counter() - started:.2f} 秒")


def _rebuild_quarter(staging, period, sources, columns):
    """以价格为主表，变化日期重新关联指标和当日申万行业。"""
    primary = staging / sources[0][0] / str(period)
    if not primary.is_dir():
        return pd.DataFrame(columns=columns)
    frame = pd.read_parquet(primary)
    for name, _, fields in sources[1:]:
        other = staging / name / str(period)
        if not other.exists():
            for field in fields[2:]:
                frame[field] = None
            continue
        try:
            frame = frame.merge(pd.read_parquet(other), on=STOCK_KEYS, how="left",
                                sort=False, validate="one_to_one")
        except pd.errors.MergeError as exc:
            raise ValueError(f"{period} 关联 {name} 时交易日和股票代码重复。") from exc
    return frame.loc[:, list(columns)]


def _count_changes(before, after, keys, counts):
    """对比受影响交易日的最终可见值，重复取回的未变记录不算历史修订。"""
    if before.empty or after.empty:
        counts["added"] += len(after)
        counts["deleted"] += len(before)
        return
    old = before.set_index(keys, verify_integrity=True)
    new = after.set_index(keys, verify_integrity=True)
    common = old.index.intersection(new.index)
    counts["added"] += len(new) - len(common)
    counts["deleted"] += len(old) - len(common)
    left, right = old.loc[common], new.loc[common]
    equal = left.eq(right).fillna(False) | (left.isna() & right.isna())
    counts["revised"] += int((~equal.all(axis=1)).sum())


def _output_chunks(target, staging, sources, columns, keys, days, dirty, counts):
    """逐季拼接旧数据与变动日。先删除旧版整日，再插入本次结果，覆盖直接删行的情形。"""
    all_days = set(days).union(dirty or ())
    periods = sorted(set(pd.to_datetime(sorted(all_days), format="%Y%m%d").to_period("Q")))
    changed = None if dirty is None else pd.to_datetime(sorted(dirty), format="%Y%m%d")
    for period in periods:
        fresh = _rebuild_quarter(staging, period, sources, columns)
        if changed is not None:
            old = pd.read_parquet(target, filters=[
                ("TRADE_DT", ">=", period.start_time),
                ("TRADE_DT", "<", (period + 1).start_time),
            ])
            mask = old["TRADE_DT"].isin(changed)
            _count_changes(old.loc[mask], fresh, keys, counts)
            old = old.loc[~mask]
            if not old.empty:
                fresh = old if fresh.empty else pd.concat([old, fresh], ignore_index=True)
        if not fresh.empty:
            yield fresh.sort_values(keys, ignore_index=True)


def _latest_trade_day(path):
    """优先只读 Parquet 页脚。旧文件缺少统计时只读交易日期列。"""
    if not path.is_file() or not path.stat().st_size:
        return ""
    try:
        with pq.ParquetFile(path) as source:
            meta = source.metadata
            idx = source.schema_arrow.get_field_index("TRADE_DT")
            if idx < 0 or not meta.num_rows:
                return ""
            stats = [meta.row_group(i).column(idx).statistics for i in range(meta.num_row_groups)]
            if all(stat and stat.has_min_max for stat in stats):
                return max(stat.max for stat in stats).strftime("%Y%m%d")
            return source.read(columns=["TRADE_DT"]).to_pandas()["TRADE_DT"].max().strftime("%Y%m%d")
    except (pa.ArrowInvalid, AttributeError, ValueError, TypeError):
        return ""  # 允许用已校验的新行情修复损坏的文件。


def _file_info(path, columns):
    """校验已有文件的结构、条数及最新交易日。外部替换过的文件需要重新建基准。"""
    if not path.is_file():
        return None
    try:
        with pq.ParquetFile(path) as reader:
            if not reader.schema_arrow.equals(_schema(columns)) or not reader.metadata.num_rows:
                return None
            rows = reader.metadata.num_rows
        stat = path.stat()
        latest = _latest_trade_day(path)
        if latest:
            return {"rows": rows, "latest_trade_date": latest, "size": stat.st_size, "mtime_ns": stat.st_mtime_ns}
    except (pa.ArrowInvalid, ValueError, IndexError, TypeError, AttributeError):
        pass
    return None


def _same_values(old, new):
    """按批比较结果，避免因 OPDATE 变化或重新建立基准使回测签名失效。"""
    try:
        with pq.ParquetFile(old) as a, pq.ParquetFile(new) as b:
            if a.metadata.num_rows != b.metadata.num_rows or not a.schema_arrow.equals(b.schema_arrow):
                return False
            return all(x is not None and y is not None and x.equals(y)
                       for x, y in zip_longest(a.iter_batches(), b.iter_batches()))
    except (pa.ArrowInvalid, OSError):
        return False


def _sync_group(connection, directory, staging, dates, state, sources, output, columns, keys,
                label, force_full, report):
    """一份输出一个同步单元。个股三表取受影响交易日的并集，指数独立处理。"""
    target = directory / output
    existing = _file_info(target, columns)
    previous = state["sources"]
    primary = sources[0][0]
    existing_day = existing["latest_trade_date"] if existing else _latest_trade_day(target)
    if existing_day > dates["end_dt"]:
        report(f"{output} 已有更晚行情 {existing_day}，保留共享文件。")
        return []
    valid = (existing is not None and existing == state["files"].get(output)
             and all(sync.has_baseline(state, name) for name, _, _ in sources)
             and existing["rows"] == previous[primary]["rows"]
             and existing["latest_trade_date"] == previous[primary]["latest_trade_date"])
    full = force_full or not valid
    if force_full:
        report(f"{label} · 强制全量更新")
    elif not valid:
        report(f"{label} · 全量初始化，建立同步基准（本地文件或同步记录缺失、不匹配）")
    else:
        report(f"{label} · 增量核对，本地最新交易日 {existing['latest_trade_date']}")

    current, dirty = {}, set()
    for name, query, fields in sources:
        params = dict(dates, index_code=INDEX_CODE) if name == "csi300" else dates
        report(f"核对 {name} 各交易日的行数、内容和更新时间…")
        info = sync.snapshot(connection, query, fields, params, report)
        current[name] = info
        report(f"{name} 共 {info['rows']:,} 行，最新交易日 {info['latest_trade_date'] or '无'}")
        if not info["rows"] and (name == primary or (existing_day and (not valid or previous[name]["rows"]))):
            raise ValueError(f"{name} 未返回任何记录，保留原行情。")
        if not full:
            dirty.update(sync.changed_days(previous[name], info, report))

    if not full and not dirty:
        report(f"{label} 无变化，跳过明细查询和写入。")
        return []
    if not full:
        report(f"{label} 需重建 {len(dirty)} 个交易日。")
    for source in sources:
        name = source[0]
        params = dict(dates, index_code=INDEX_CODE) if name == "csi300" else dates
        _stage_source(connection, params, staging, source, current[name], None if full else dirty, report)

    report(f"正在按季度合并并校验{label}…")
    main = current[primary]
    counts = Counter()
    chunks = _output_chunks(target, staging, sources, columns, keys, main["days"], None if full else dirty, counts)
    staged = staging / output
    rows, latest = write_quotes_parquet(chunks, staged, columns, keys, label)
    if rows != main["rows"] or latest != main["latest_trade_date"]:
        raise ValueError(f"{label} 合并结果与来源的行数或截止日不一致。")
    new_file = _file_info(staged, columns)
    if not new_file or new_file["rows"] != rows or new_file["latest_trade_date"] != latest:
        raise ValueError(f"{label} 暂存文件校验失败。")
    if not full:
        report(f"{output} 新增 {counts['added']:,} 行，历史修订 {counts['revised']:,} 行，"
               f"删除 {counts['deleted']:,} 行。")

    changed = not existing or not _same_values(target, staged)
    state["files"][output] = new_file if changed else existing
    now = sync.timestamp()
    for name, info in current.items():
        info["last_full_at"] = now if full else previous[name]["last_full_at"]
        info["last_synced_at"] = now
        previous[name] = info
    report(f"{output} 共 {rows:,} 行，最新行情日 {latest}，" +
           ("已通过校验，等待发布。" if changed else "内容一致，保留原文件。"))
    return [output, sync.SYNC_FILE] if changed else [sync.SYNC_FILE]


def refresh_all(connection, directory, *, as_of=None, force_full=False):
    """拿锁后再读取基准。四张表的每日汇总与明细来自同一 Oracle 只读事务。"""
    started = perf_counter()
    directory = Path(directory)
    directory.mkdir(parents=True, exist_ok=True)
    log_path = directory / "refresh_market_data.log"

    def report(message):
        print(message, flush=True)
        with log_path.open("a", encoding="utf-8") as log:
            print(f"{datetime.now():%Y-%m-%d %H:%M:%S} {message}", file=log)

    with FileLock(directory / ".market_refresh.lock"):
        try:
            recover_publication(directory, report)
            state = sync.load_state(directory)
            dates = _date_range(as_of)
            report(f"本次行情查询截止日 {dates['end_dt']}")
            if connection.dialect.name == "oracle":
                connection.exec_driver_sql("SET TRANSACTION READ ONLY")
            with TemporaryDirectory(dir=directory) as staging:
                staging = Path(staging)
                changed = _sync_group(connection, directory, staging, dates, state, STOCK_SOURCES,
                                      OUTPUT_FILE.name, STOCK_COLUMNS, STOCK_KEYS, "个股基础行情", force_full, report)
                changed += _sync_group(connection, directory, staging, dates, state, INDEX_SOURCES,
                                       INDEX_OUTPUT_FILE.name, INDEX_COLUMNS, ["TRADE_DT"], "沪深 300 行情",
                                       force_full, report)
                if changed:
                    (staging / sync.SYNC_FILE).write_text(
                        json.dumps(state, ensure_ascii=False, sort_keys=True, separators=(",", ":")), encoding="utf-8")
                    publish_files(directory, staging, list(dict.fromkeys(changed)), report)
                    report("已提交行情同步记录。")
                else:
                    report("未发现需要发布的变化，保留行情文件及同步记录。")
        except Exception as exc:
            report(f"行情刷新失败，耗时 {perf_counter() - started:.2f} 秒，{type(exc).__name__}")
            raise
        report(f"两份行情刷新完成，总耗时 {perf_counter() - started:.2f} 秒")


def main(argv=None):
    """解析刷新命令，连接 Wind 导出两份行情文件，并在结束时释放数据库连接池。"""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--force-full", action="store_true", help="强制重新查询全部历史数据并重建同步记录")
    parser.add_argument("--as-of", type=date.fromisoformat, default=datetime.now(timezone(timedelta(hours=8))).date(),
                        help="行情截止日 YYYY-MM-DD，默认北京时间当天")
    args = parser.parse_args(argv)
    from report_to_factor.factor_query_calculation.oracle import create_wind_engine

    engine = create_wind_engine()
    try:
        with engine.connect() as connection:
            refresh_all(connection, MARKET_DATA, as_of=args.as_of, force_full=args.force_full)
    finally:
        engine.dispose()


if __name__ == "__main__":
    main()
