"""一次刷新 Wind 个股基础行情 basic_data.parquet 和沪深 300 行情 csi300.parquet。"""

# 在项目根目录（main.py 所在目录）运行。行情和日志写入 Final Result/market_data/，目录不存在时自动创建。
# Windows（PowerShell）
# .\windows_runtime\python\python.exe -X utf8 -B .\backtest\refresh_market_data.py

# macOS（aiagent_env）
# /opt/anaconda3/envs/aiagent_env/bin/python -B backtest/refresh_market_data.py

# 单独运行默认截至北京时间当天。main.py 传入 --as-of YYYY-MM-DD 固定本次行情与因子的截止日。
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
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from tempfile import TemporaryDirectory
from time import perf_counter

import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq
from sqlalchemy import text

ROOT = Path(__file__).resolve().parents[1]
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
    ORDER BY trade_dt
""")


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
                if key_frame.duplicated().any() or tuple(key_frame.iloc[0]) == last_key:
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


def _stage_source(connection, dates, staging, name, query, columns, report):
    """每张表只查询一次。按季度暂存，避免同时载入三份全量数据。"""
    started = perf_counter()
    report(f"开始读取 {name}")
    schema = _schema(columns)
    rows = 0
    chunks = pd.read_sql_query(query, connection, params=dates, chunksize=CHUNK_SIZE)
    for number, chunk in enumerate(chunks):
        if chunk.empty:
            continue
        frame = _normalize_quotes(chunk, columns)
        if rows == 0:
            report(f"{name} 首批返回并清洗完成，耗时 {perf_counter() - started:.2f} 秒")
        rows += len(frame)
        for period, part in frame.groupby(frame["TRADE_DT"].dt.to_period("Q"), sort=False):
            folder = staging / name / str(period)
            folder.mkdir(parents=True, exist_ok=True)
            table = pa.Table.from_pandas(part, schema=schema, preserve_index=False)
            pq.write_table(table, folder / f"{number}.parquet", compression="snappy")
    report(f"{name} 读取及暂存 {rows:,} 行，耗时 {perf_counter() - started:.2f} 秒")


def _merged_stock_chunks(connection, dates, staging, report):
    """分别读取三张个股表，逐季以行情为主表左连接市值和行业，按日期和股票代码排序后逐块返回。"""
    for source in STOCK_SOURCES:
        _stage_source(connection, dates, staging, *source, report)

    started = perf_counter()
    report("开始在本地按交易日、股票代码左连接并写入个股基础行情")
    for folder in sorted((staging / "prices").glob("*")):
        frame = pd.read_parquet(folder)
        for name, _, columns in STOCK_SOURCES[1:]:
            other = staging / name / folder.name
            if not other.exists():
                # 整季没有匹配数据时也保留全部行情行。
                for field in columns[2:]:
                    frame[field] = None
                continue
            try:
                frame = frame.merge(pd.read_parquet(other), on=STOCK_KEYS, how="left",
                                    sort=False, validate="one_to_one")
            except pd.errors.MergeError as exc:
                raise ValueError(f"{folder.name} 关联 {name} 时交易日和股票代码重复：{exc}") from exc
        yield frame.loc[:, list(STOCK_COLUMNS)].sort_values(STOCK_KEYS, ignore_index=True)
    report(f"本地合并及写入耗时 {perf_counter() - started:.2f} 秒")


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
    except pa.ArrowInvalid:
        return ""  # 允许用已校验的新行情修复损坏的文件。


def _publish_quotes(staging, directory, end_dt, report):
    """串行检查并发布共享行情，避免旧批次续跑覆盖其他批次的较新数据。"""
    from factor_query_calculation.wind_cache import file_lock

    with file_lock(directory / ".market_refresh.lock"):
        for filename in (OUTPUT_FILE.name, INDEX_OUTPUT_FILE.name):
            target = directory / filename
            latest = _latest_trade_day(target)
            if latest > end_dt:
                report(f"{filename} 已有更晚行情 {latest}，保留共享文件，本批次截止 {end_dt}")
                continue
            (staging / filename).replace(target)


def refresh_all(connection, directory, *, as_of=None):
    """在同一只读事务中导出个股与基准行情，记录各阶段耗时，两份文件均通过校验后再发布。"""
    started = perf_counter()
    Path(directory).mkdir(parents=True, exist_ok=True)
    log_path = Path(directory) / "refresh_market_data.log"

    def report(message):
        """将刷新进度打印到终端，并附带时间戳追加到日志文件。"""
        print(message, flush=True)
        with log_path.open("a", encoding="utf-8") as log:
            print(f"{datetime.now():%Y-%m-%d %H:%M:%S} {message}", file=log)

    connection.exec_driver_sql("SET TRANSACTION READ ONLY")
    dates = _date_range(as_of)
    report(f"本次行情查询截止日 {dates['end_dt']}")
    with TemporaryDirectory(dir=directory) as staging:
        staging = Path(staging)
        try:
            chunks = _merged_stock_chunks(connection, dates, staging, report)
            rows, latest = write_quotes_parquet(
                chunks, staging / OUTPUT_FILE.name, STOCK_COLUMNS, STOCK_KEYS, "个股基础行情",
            )
            report(f"{OUTPUT_FILE.name}：{rows:,} 行，最新行情日 {latest}")

            index_start = perf_counter()
            report(f"开始读取 {INDEX_OUTPUT_FILE.name}")
            index_chunks = pd.read_sql_query(
                CSI300_CLOSE_QUERY, connection, params=dict(dates, index_code=INDEX_CODE),
                chunksize=CHUNK_SIZE,
            )
            rows, latest = write_quotes_parquet(
                (_normalize_quotes(chunk, INDEX_COLUMNS) for chunk in index_chunks if not chunk.empty),
                staging / INDEX_OUTPUT_FILE.name, INDEX_COLUMNS, ["TRADE_DT"],
                f"{INDEX_CODE} 指数行情", _check_index_code,
            )
            report(f"{INDEX_OUTPUT_FILE.name}：{rows:,} 行，最新行情日 {latest}，耗时 {perf_counter() - index_start:.2f} 秒")
        except Exception as exc:
            report(f"行情刷新失败，耗时 {perf_counter() - started:.2f} 秒，{type(exc).__name__}")
            raise
        _publish_quotes(staging, Path(directory), dates["end_dt"], report)
    report(f"两份行情刷新完成，总耗时 {perf_counter() - started:.2f} 秒")


def main(argv=None):
    """解析刷新命令，连接 Wind 导出两份行情文件，并在结束时释放数据库连接池。"""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--as-of", type=date.fromisoformat, default=datetime.now(timezone(timedelta(hours=8))).date(),
                        help="行情截止日 YYYY-MM-DD，默认北京时间当天")
    args = parser.parse_args(argv)
    from factor_query_calculation.oracle import create_wind_engine

    engine = create_wind_engine()
    try:
        with engine.connect() as connection:
            refresh_all(connection, MARKET_DATA, as_of=args.as_of)
    finally:
        engine.dispose()


if __name__ == "__main__":
    # The bundled Windows interpreter may omit the project root from sys.path.
    sys.path.insert(0, str(ROOT))
    main()
