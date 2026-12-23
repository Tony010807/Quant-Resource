# 逻辑构造；使用配套 Wind SQL 的输出。
# 假设/待确认：涨停和一字板标记由日行情和官方涨跌停状态按板块与ST制度生成，属于上游日频事件准备，不是因子值。
# 假设/待确认：一字板仅用日线OHLC判断，无法识别盘中开板后重新封板；收盘涨停和全天一字板是可得的日频近似。
# 假设/待确认：停牌、无涨跌停状态或窗口不足时该股当日因子缺失。

import pandas as pd


def _coerce_trade_date(series):
    """将 Wind 交易日期列统一为 pandas Timestamp（仅保留日期）。"""
    if pd.api.types.is_numeric_dtype(series):
        # 兼容形如 20200101 的整数/浮点日期，不改变原始数据。
        s = series.copy().round().astype("Int64").astype("string")
        return pd.to_datetime(s, format="%Y%m%d", errors="coerce").dt.normalize()
    return pd.to_datetime(series, errors="coerce").dt.normalize()


def _limit_up_indicator(status_series):
    """
    将官方涨跌停状态转换为收盘涨停 0/1 标记。

    数值型状态按 Wind 映射：1 表示涨停；缺失保持缺失。
    文本型状态仅识别明确表示涨停的文字，不做文本到数值的强转。
    """
    s = status_series.copy()
    if pd.api.types.is_numeric_dtype(s):
        valid = s.notna()
        out = s.eq(1).astype("float64")
        return out.where(valid, float("nan"))

    txt = s.astype("string").str.strip()
    valid = txt.notna() & txt.ne("")
    is_lu = txt.str.fullmatch("涨停", na=False) | txt.str.fullmatch("涨停板", na=False)
    out = is_lu.astype("float64")
    return out.where(valid, float("nan"))


def _normal_trading_valid(trade_status_series):
    """
    根据交易状态判断是否为正常交易状态。

    数值型 Wind 交易状态中 1 视为正常交易；缺失不主动判停。
    文本型状态中明确包含“停牌”的视为停牌。
    """
    s = trade_status_series.copy()
    if pd.api.types.is_numeric_dtype(s):
        return s.eq(1) | s.isna()

    txt = s.astype("string").str.strip()
    suspended = txt.str.contains("停牌", na=False)
    return ~suspended


def compute_LimitUpSealStrength(df):
    """
    计算个股涨停封板强度因子 LimitUpSealStrength。

    因子公式：
        ts_sum(IS_LIMIT_UP_CLOSE, 20) / 20
        + ts_max_run(IS_LIMIT_UP_CLOSE, 20) / 10
        + ts_sum(IS_ONE_WORD_LIMIT_UP, 20) / 20

    其中：
    - IS_LIMIT_UP_CLOSE：观察日收盘涨停为 1，否则为 0；状态缺失或停牌为 NaN。
    - IS_ONE_WORD_LIMIT_UP：收盘涨停且开盘、最高、最低、收盘均相等的一字涨停为 1，否则为 0；输入缺失为 NaN。
    - 所有滚动窗口均为包含当前日在内的最近 20 个交易日，窗口内有效值不足 20 日时因子保留 NaN。
    - 仅使用 2020-01-01 起的日频数据，按 A 股交易日历生成日频观察序列。
    """
    required_columns = {
        "AShareEODPrices": [
            "s_info_windcode",
            "trade_dt",
            "s_dq_open",
            "s_dq_high",
            "s_dq_low",
            "s_dq_close",
            "s_dq_preclose",
            "s_dq_pctchange",
            "s_dq_amount",
            "s_dq_adjfactor",
            "s_dq_tradestatus",
        ],
        "AShareEODDerivativeIndicator": [
            "s_info_windcode",
            "trade_dt",
            "up_down_limit_status",
        ],
        "AShareCalendar": ["trade_days"],
    }

    for table, cols in required_columns.items():
        if table not in df:
            raise ValueError(f"缺少输入表: {table}")
        missing_cols = [c for c in cols if c not in df[table].columns]
        if missing_cols:
            raise ValueError(f"表 {table} 缺少列: {missing_cols}")

    prices = df["AShareEODPrices"].loc[:, required_columns["AShareEODPrices"]].copy()
    deriv = df["AShareEODDerivativeIndicator"].loc[:, required_columns["AShareEODDerivativeIndicator"]].copy()
    calendar = df["AShareCalendar"].loc[:, required_columns["AShareCalendar"]].copy()

    prices["trade_dt"] = _coerce_trade_date(prices["trade_dt"])
    deriv["trade_dt"] = _coerce_trade_date(deriv["trade_dt"])
    calendar["trade_days"] = _coerce_trade_date(calendar["trade_days"])

    price_numeric_cols = [
        "s_dq_open",
        "s_dq_high",
        "s_dq_low",
        "s_dq_close",
        "s_dq_preclose",
        "s_dq_pctchange",
        "s_dq_amount",
        "s_dq_adjfactor",
    ]
    for col in price_numeric_cols:
        prices[col] = pd.to_numeric(prices[col], errors="coerce")

    start_date = pd.Timestamp("2020-01-01")

    prices = prices[prices["trade_dt"].notna() & (prices["trade_dt"] >= start_date)].copy()
    deriv = deriv[deriv["trade_dt"].notna() & (deriv["trade_dt"] >= start_date)].copy()
    calendar = calendar[calendar["trade_days"].notna() & (calendar["trade_days"] >= start_date)].copy()

    if prices.empty or calendar.empty:
        return pd.DataFrame(columns=["date", "instrument", "factor"])

    prices = prices.drop_duplicates(subset=["s_info_windcode", "trade_dt"], keep="first")
    deriv = deriv.drop_duplicates(subset=["s_info_windcode", "trade_dt"], keep="first")

    merged = prices.merge(
        deriv,
        on=["s_info_windcode", "trade_dt"],
        how="left",
        sort=False,
    )

    trading_valid = _normal_trading_valid(merged["s_dq_tradestatus"])
    is_limit_up_close = _limit_up_indicator(merged["up_down_limit_status"])
    is_limit_up_close = is_limit_up_close.where(trading_valid, float("nan"))
    merged["IS_LIMIT_UP_CLOSE"] = is_limit_up_close

    ohlc_ready = merged[["s_dq_open", "s_dq_high", "s_dq_low", "s_dq_close"]].notna().all(axis=1)
    same_ohlc = (
        merged["s_dq_open"].eq(merged["s_dq_high"])
        & merged["s_dq_high"].eq(merged["s_dq_low"])
        & merged["s_dq_low"].eq(merged["s_dq_close"])
    )
    is_one_word = (merged["IS_LIMIT_UP_CLOSE"].eq(1) & same_ohlc).astype("float64")
    is_one_word = is_one_word.where(
        merged["IS_LIMIT_UP_CLOSE"].notna() & ohlc_ready & trading_valid,
        float("nan"),
    )
    merged["IS_ONE_WORD_LIMIT_UP"] = is_one_word

    active_range = (
        prices.groupby("s_info_windcode", sort=False)["trade_dt"]
        .agg(first_date="min", last_date="max")
        .reset_index()
    )

    calendar_daily = (
        calendar[["trade_days"]]
        .drop_duplicates()
        .rename(columns={"trade_days": "date"})
        .sort_values("date")
    )

    max_price_date = prices["trade_dt"].max()
    calendar_daily = calendar_daily[calendar_daily["date"] <= max_price_date].copy()

    if calendar_daily.empty:
        return pd.DataFrame(columns=["date", "instrument", "factor"])

    panel = active_range.merge(calendar_daily, how="cross")
    panel = panel[
        (panel["date"] >= panel["first_date"]) & (panel["date"] <= panel["last_date"])
    ].copy()
    panel = panel.rename(columns={"s_info_windcode": "instrument"})
    panel = panel[["date", "instrument"]]

    flag_df = merged[
        [
            "trade_dt",
            "s_info_windcode",
            "IS_LIMIT_UP_CLOSE",
            "IS_ONE_WORD_LIMIT_UP",
        ]
    ].rename(columns={"trade_dt": "date", "s_info_windcode": "instrument"})
    flag_df = flag_df.drop_duplicates(subset=["date", "instrument"], keep="first")

    panel = panel.merge(
        flag_df,
        on=["date", "instrument"],
        how="left",
        sort=False,
        validate="many_to_one",
    )
    panel = panel.sort_values(["instrument", "date"]).reset_index(drop=True)

    # 计算截至当前日的连续涨停长度（缺失状态视为中断）。
    is_one = panel["IS_LIMIT_UP_CLOSE"].eq(1)
    panel["_row_no"] = panel.groupby("instrument", sort=False).cumcount() + 1
    break_row = panel["_row_no"].where(~is_one)
    last_break_row = break_row.groupby(panel["instrument"], sort=False).ffill().fillna(0)
    panel["_run_len"] = (panel["_row_no"] - last_break_row).where(is_one, 0.0).astype("float64")

    # 计算最近 20 个交易日内连续为 1 的最大天数。
    # 对窗口内的每个位置 j，其对窗口的贡献为 min(run_len_j, 20 - (i-j))，
    # 再对 j 取最大值即可得到滚动窗口内的最大连续涨停高度。
    max_run = pd.Series(0.0, index=panel.index)
    run_len_group = panel.groupby("instrument", sort=False)["_run_len"]
    for d in range(20):
        shifted = run_len_group.shift(d)
        cap = 20 - d
        candidate = shifted.clip(upper=cap).fillna(0.0)
        max_run = max_run.where(max_run >= candidate, candidate)
    panel["_max_run_20"] = max_run

    # 窗口有效性：20 日窗口内涨停状态必须全部非缺失。
    panel["_valid_flag"] = panel["IS_LIMIT_UP_CLOSE"].notna().astype("float64")
    grouped = panel.groupby("instrument", sort=False)

    panel["_valid_count_20"] = (
        grouped["_valid_flag"]
        .rolling(20, min_periods=20)
        .sum()
        .reset_index(level=0, drop=True)
        .sort_index()
    )
    panel["_sum_lu_20"] = (
        grouped["IS_LIMIT_UP_CLOSE"]
        .rolling(20, min_periods=20)
        .sum()
        .reset_index(level=0, drop=True)
        .sort_index()
    )
    panel["_sum_ow_20"] = (
        grouped["IS_ONE_WORD_LIMIT_UP"]
        .rolling(20, min_periods=20)
        .sum()
        .reset_index(level=0, drop=True)
        .sort_index()
    )

    valid_window = panel["_valid_count_20"].eq(20)
    panel["_sum_lu_20"] = panel["_sum_lu_20"].where(valid_window)
    panel["_sum_ow_20"] = panel["_sum_ow_20"].where(valid_window)
    panel["_max_run_20"] = panel["_max_run_20"].where(valid_window)

    panel["factor"] = (
        panel["_sum_lu_20"] / 20.0
        + panel["_max_run_20"] / 10.0
        + panel["_sum_ow_20"] / 20.0
    )
    panel["factor"] = panel["factor"].replace([float("inf"), float("-inf")], float("nan"))

    result = panel[["date", "instrument", "factor"]].copy()
    result = result[result["date"] >= start_date]
    result = result.drop_duplicates(subset=["date", "instrument"], keep="first")
    result = result.sort_values(["date", "instrument"]).reset_index(drop=True)

    return result
