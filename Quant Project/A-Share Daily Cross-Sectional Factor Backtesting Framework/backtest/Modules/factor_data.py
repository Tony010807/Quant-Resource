"""数据读取层：定位文件，校验并读取因子、复权价和基准行情。"""
import numpy as np
import pandas as pd
import pyarrow.parquet as pq


DATE = "TRADE_DT"
STOCK = "S_INFO_CODE"
PRICE = "ADJ_CLOSE"
KEYS = [DATE, STOCK]
# 内部交易状态：沿用 Wind 的 -1/0/1，另区分停牌与状态未知。
DOWN, NORMAL, UP, SUSPENDED, UNKNOWN = -1, 0, 1, 2, 3
FACTOR_SUFFIX = "_factor_values.parquet"


class InsufficientData(ValueError):
    """The input cannot form a portfolio with the requested groups."""


def parse_dates(values, path):
    """日期类型的列直接使用；文本日期须为 YYYY-MM-DD 或 YYYYMMDD。"""
    if pd.api.types.is_datetime64_any_dtype(values):
        if values.isna().any():
            raise ValueError(f"{path} 存在空日期")
        return values.dt.normalize()
    dates = values.astype("string").str.strip()
    if not dates.str.fullmatch(r"(?:\d{8}|\d{4}-\d{2}-\d{2})").fillna(False).all():
        raise ValueError(f"{path} 的日期必须为 YYYY-MM-DD 或 YYYYMMDD")
    return pd.to_datetime(dates, format="mixed", errors="raise")


def read_panel(path, *, code_column=STOCK, columns=None):
    """读取指定行情列，校验日期和证券代码的唯一组合，返回按两列排序的索引表。"""
    frame = pd.read_parquet(path, columns=columns)
    frame = frame.rename(columns={"trade_date": DATE, "stock_code": STOCK})
    keys = [DATE, code_column]
    if not frame.columns.is_unique or not set(keys).issubset(frame.columns):
        raise ValueError(f"{path} 需要唯一的列名和以下两列：{DATE}, {code_column}")
    frame[DATE] = parse_dates(frame[DATE], path)
    frame[code_column] = frame[code_column].astype("string").str.strip().str.upper()
    if frame.empty or frame[code_column].fillna("").eq("").any():
        raise ValueError(f"{path} 数据为空或存在空证券代码")
    if frame.duplicated(keys).any():
        raise ValueError(f"{path} 有重复的交易日和证券代码")
    return frame.set_index(keys).sort_index()


def numeric_columns(frame, columns, path):
    """将指定列转换为浮点数，遇到缺列、无法解析的值或无穷值时报错。"""
    missing = set(columns).difference(frame.columns)
    if missing:
        raise ValueError(f"{path} 缺少列：{', '.join(sorted(missing))}")
    numbers = frame[columns].apply(pd.to_numeric, errors="raise").astype(float)
    if np.isinf(numbers.to_numpy()).any():
        raise ValueError(f"{path} 包含无穷值")
    return numbers


def read_basic_data(path, *, use_cap, use_industry):
    """每次加载只读取所需列，共用一次日期、代码校验和索引排序。"""
    required = ["TRADE_STATUS", "UP_DOWN_LIMIT_STATUS"]
    missing = set(required).difference(pq.read_schema(path).names)
    if missing:
        raise ValueError(f"{path} 缺少 {', '.join(sorted(missing))}，请先更新 basic_data.parquet")
    columns = [*KEYS, PRICE, *required]
    if use_cap:
        columns.append("FLOAT_MV")
    if use_industry:
        columns.append("SW_L1")
    frame = read_panel(path, columns=columns)
    status = frame["TRADE_STATUS"].astype("string").str.strip().str.upper()
    limit = pd.to_numeric(frame["UP_DOWN_LIMIT_STATUS"], errors="coerce")
    ####### 识别正常交易及涨跌停状态，未识别的组合先记为未知
    known = status.isin(["交易", "XD", "XR", "DR", "N"]) & limit.isin([DOWN, NORMAL, UP])
    state = limit.where(known, UNKNOWN).astype("int8")
    ####### 停牌优先，即使涨跌停状态缺失也标记为停牌
    state.loc[status.eq("停牌").fillna(False)] = SUSPENDED
    return (_prices_from_panel(frame, path),
            _market_cap_from_panel(frame, path) if use_cap else None,
            _industry_from_panel(frame, path) if use_industry else None,
            state.unstack(fill_value=UNKNOWN))


def read_prices(path):
    """读取本地行情文件，返回以交易日为行、股票代码为列的复权收盘价矩阵。"""
    return _prices_from_panel(read_panel(path), path)


def _prices_from_panel(frame, path):
    """兼容历史价格列名，校验复权收盘价并按股票展开，保留原交易日历。"""
    if PRICE not in frame:
        frame = frame.rename(columns={"S_DQ_ADJCLOSE": PRICE, "adj_close": PRICE})
    if not frame.columns.is_unique:
        raise ValueError(f"{path} 有多列复权收盘价")
    close = numeric_columns(frame, [PRICE], path)[PRICE]
    if close.le(0).any():
        raise ValueError(f"{path} 的复权收盘价必须为正数")
    # Keep the full trading calendar even when all quotes on a date are missing.
    return close.unstack().sort_index(axis=1)


def read_market_cap(path):
    """读取原始流通市值，缺失或非正值不参与回归。"""
    return _market_cap_from_panel(read_panel(path), path)


def _market_cap_from_panel(frame, path):
    """将流通市值按股票展开，非正或非有限的市值记为缺失。"""
    if "FLOAT_MV" not in frame:
        raise ValueError(f"{path} 缺少 FLOAT_MV")
    cap = pd.to_numeric(frame["FLOAT_MV"], errors="raise").astype(float)
    ####### 将缺失、无穷或非正的流通市值置空
    return cap.where(np.isfinite(cap) & cap.gt(0)).unstack()


def read_industry(path):
    """将历史行业归属编码为非负整数，缺失值使用 -1。"""
    return _industry_from_panel(read_panel(path), path)


def _industry_from_panel(frame, path):
    """将申万一级行业编码为整数矩阵，用 -1 标记缺失的行业归属。"""
    if "SW_L1" not in frame:
        raise ValueError(f"{path} 缺少 SW_L1")
    labels = frame["SW_L1"].astype("string").str.strip().str.upper()
    ####### 将行业缺失或空字符串编码为 -1，供行业筛选使用
    codes, _ = pd.factorize(labels.mask(labels.eq("")))
    return pd.Series(codes, index=frame.index, dtype="int32").unstack(fill_value=-1)


def read_benchmark(path):
    """校验基准文件只包含一个指数，返回以交易日为索引的收盘价序列。"""
    frame = read_panel(path, code_column="INDEX_CODE")
    codes = frame.index.get_level_values("INDEX_CODE").unique()
    if len(codes) != 1:
        raise ValueError(f"{path} 必须只包含一个基准指数")
    close = numeric_columns(frame, ["CLOSE"], path)["CLOSE"].droplevel("INDEX_CODE")
    if not close.gt(0).all():
        raise ValueError(f"{path} 的基准收盘点位必须为正数")
    return close.rename(codes[0])


def factor_chunks(path, columns, chunksize=500_000):
    """按块读取因子结果 Parquet。"""
    for batch in pq.ParquetFile(path).iter_batches(batch_size=chunksize, columns=columns):
        yield batch.to_pandas()


def factor_name(path):
    """去掉因子结果文件名的约定后缀，得到因子名称。"""
    return path.name.removesuffix(FACTOR_SUFFIX)


def find_factor_files(root):
    """递归查找因子结果 Parquet。"""
    return sorted(path for path in root.rglob(f"*{FACTOR_SUFFIX}") if path.is_file())


def read_batch_factor(path, quotes, name):
    """Discard rows outside the quoted calendar in chunks before building the panel."""
    kept = []
    for chunk in factor_chunks(path, [DATE, STOCK, "factor"]):
        values = pd.to_numeric(chunk["factor"], errors="raise").astype(float)
        ####### 读取因子时剔除空值和无穷值
        chunk = chunk.assign(factor=values).loc[np.isfinite(values)].copy()
        if chunk.empty:
            continue
        chunk[DATE] = parse_dates(chunk[DATE], path)
        chunk[STOCK] = chunk[STOCK].astype("string").str.strip().str.upper()
        if chunk[DATE].isna().any() or chunk[STOCK].fillna("").eq("").any():
            raise ValueError("非空因子行包含空日期或股票代码")
        ####### 仅保留行情日历和股票范围内的因子记录
        valid = chunk[DATE].isin(quotes.index) & chunk[STOCK].isin(quotes.columns)
        if valid.any():
            kept.append(chunk.loc[valid])
    if not kept:
        raise InsufficientData("因子为空或没有进入行情日期与证券范围的有效信号")
    panel = pd.concat(kept, ignore_index=True).set_index(KEYS).sort_index()
    if panel.index.has_duplicates:
        raise ValueError("行情范围内存在重复的交易日和股票代码")
    return panel.rename(columns={"factor": name})
