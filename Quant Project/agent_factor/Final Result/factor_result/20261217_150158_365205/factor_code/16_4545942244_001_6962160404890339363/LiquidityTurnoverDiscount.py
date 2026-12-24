# 逻辑构造；使用配套 Wind SQL 的输出。
# 假设/待确认：原文使用6个月平均日成交额评估流动性；为降低市值规模对成交额的自然影响，本因子除以自由流通市值，形成规模调整后的成交额流动性指标。
# 假设/待确认：自由流通市值缺失或为0时因子缺失；成交额有效天数少于60日时缺失，不用短窗口或插值补足。
# 假设/待确认：未做行业、指数成分或自由流通比例之外的额外中性化；高换手也可能包含投机交易，属于该流动性代理的已知局限。
# 假设/待确认：方向按原文流动性折价逻辑设定：流动性越高、折价越小，对估值修复约束越弱；未额外假设流动性风险溢价方向。

import pandas as pd


def compute_LiquidityTurnoverDiscount(df):
    """
    计算 LiquidityTurnoverDiscount 因子。

    因子定义：
        MEAN(DAILY_TRADING_AMOUNT, 126) / FREE_FLOAT_MARKET_CAP

    其中：
        DAILY_TRADING_AMOUNT = AShareEODPrices.s_dq_amount
        FREE_FLOAT_MARKET_CAP =
            AShareEODDerivativeIndicator.free_shares_today
            * AShareEODDerivativeIndicator.s_dq_close_today

    计算规则：
        1. 按 AShareCalendar.trade_days 构建 A 股交易日序列，只输出 2020-01-01 起的交易日。
        2. 每只股票在可观察区间内保留连续交易日，停牌或缺失行情日保留为 NaN。
        3. 成交额使用最近 126 个交易日滚动简单平均，min_periods=60；不跨股票、不使用未来数据。
        4. 分母为观察日自由流通市值；缺失、非正数或无穷大时因子为 NaN。
        5. 不进行额外排名、标准化、行业中性化或插值。
    """
    required_columns = {
        "AShareEODPrices": [
            "s_info_windcode",
            "trade_dt",
            "s_dq_amount",
        ],
        "AShareEODDerivativeIndicator": [
            "s_info_windcode",
            "trade_dt",
            "free_shares_today",
            "s_dq_close_today",
        ],
        "AShareCalendar": [
            "trade_days",
        ],
    }

    # 检查输入表与字段是否齐备
    for table, cols in required_columns.items():
        if table not in df:
            raise ValueError(f"缺少工作表: {table}")
        missing_cols = [c for c in cols if c not in df[table].columns]
        if missing_cols:
            raise ValueError(f"工作表 {table} 缺少列: {missing_cols}")

    def _to_datetime(series):
        """将 Wind 日期字段稳健转换为 pandas datetime64[ns] 并归一化到日。"""
        s = pd.Series(series).copy()
        if pd.api.types.is_datetime64_any_dtype(s):
            return pd.to_datetime(s, errors="coerce").dt.normalize()

        ss = s.astype("string").str.strip()
        # 兼容 20200102、20200102.0 等常见格式
        ss = ss.str.replace(r"\.0$", "", regex=True)

        dt = pd.to_datetime(ss, format="%Y%m%d", errors="coerce")
        mask = dt.isna() & ss.notna()
        if mask.any():
            dt2 = pd.to_datetime(ss[mask], errors="coerce")
            dt.loc[mask] = dt2
        return pd.to_datetime(dt, errors="coerce").dt.normalize()

    empty_result = pd.DataFrame(
        {
            "date": pd.Series(dtype="datetime64[ns]"),
            "instrument": pd.Series(dtype="object"),
            "factor": pd.Series(dtype="float64"),
        }
    )

    start_date = pd.Timestamp("2020-01-01")

    # 交易日历
    calendar_raw = df["AShareCalendar"][["trade_days"]].copy()
    calendar_raw["date"] = _to_datetime(calendar_raw["trade_days"])
    calendar = (
        calendar_raw.dropna(subset=["date"])
        .drop_duplicates(subset=["date"])
        .loc[lambda x: x["date"] >= start_date, ["date"]]
        .sort_values("date")
        .reset_index(drop=True)
    )
    if calendar.empty:
        return empty_result

    calendar_dates = calendar["date"]

    # 日行情：成交金额
    price_raw = df["AShareEODPrices"][
        ["s_info_windcode", "trade_dt", "s_dq_amount"]
    ].copy()
    price_raw["date"] = _to_datetime(price_raw["trade_dt"])
    price_raw["instrument"] = (
        price_raw["s_info_windcode"].astype("string").str.strip()
    )
    price_raw["DAILY_TRADING_AMOUNT"] = pd.to_numeric(
        price_raw["s_dq_amount"], errors="coerce"
    )
    price_raw = price_raw.dropna(subset=["date", "instrument"])
    price_raw = price_raw[
        (price_raw["date"] >= start_date)
        & (price_raw["instrument"] != "")
        & (price_raw["date"].isin(calendar_dates))
    ]

    # 日估值：自由流通市值 = 自由流通股本 * 当日收盘价
    deriv_raw = df["AShareEODDerivativeIndicator"][
        [
            "s_info_windcode",
            "trade_dt",
            "free_shares_today",
            "s_dq_close_today",
        ]
    ].copy()
    deriv_raw["date"] = _to_datetime(deriv_raw["trade_dt"])
    deriv_raw["instrument"] = (
        deriv_raw["s_info_windcode"].astype("string").str.strip()
    )
    deriv_raw["free_shares_today"] = pd.to_numeric(
        deriv_raw["free_shares_today"], errors="coerce"
    )
    deriv_raw["s_dq_close_today"] = pd.to_numeric(
        deriv_raw["s_dq_close_today"], errors="coerce"
    )
    deriv_raw["FREE_FLOAT_MARKET_CAP"] = (
        deriv_raw["free_shares_today"] * deriv_raw["s_dq_close_today"]
    )
    deriv_raw = deriv_raw.dropna(subset=["date", "instrument"])
    deriv_raw = deriv_raw[
        (deriv_raw["date"] >= start_date)
        & (deriv_raw["instrument"] != "")
        & (deriv_raw["date"].isin(calendar_dates))
    ]

    if price_raw.empty and deriv_raw.empty:
        return empty_result

    # 确定实际数据覆盖的最后一个交易日
    data_dates = pd.concat(
        [price_raw["date"], deriv_raw["date"]], ignore_index=True
    ).dropna()
    data_dates = data_dates[data_dates.isin(calendar_dates)]
    if data_dates.empty:
        return empty_result

    global_end = data_dates.max()
    output_days = calendar.loc[
        calendar["date"] <= global_end, ["date"]
    ].copy()
    if output_days.empty:
        return empty_result

    price_raw = price_raw[price_raw["date"] <= global_end]
    deriv_raw = deriv_raw[deriv_raw["date"] <= global_end]

    # 日行情表正常情况下每个证券每日一条；若存在重复，按日均值归并以保证最终日频唯一。
    price_daily = (
        price_raw.groupby(["date", "instrument"], as_index=False)
        .agg(DAILY_TRADING_AMOUNT=("DAILY_TRADING_AMOUNT", "mean"))
    )
    deriv_daily = (
        deriv_raw.groupby(["date", "instrument"], as_index=False)
        .agg(FREE_FLOAT_MARKET_CAP=("FREE_FLOAT_MARKET_CAP", "mean"))
    )

    # 每只股票可观察区间由其在行情或估值表中的首末出现日期确定；
    # 区间内所有交易日保留，停牌或缺失数据日以 NaN 参与滚动窗口长度。
    all_obs = pd.concat(
        [
            price_daily[["date", "instrument"]],
            deriv_daily[["date", "instrument"]],
        ],
        ignore_index=True,
    )
    all_obs = all_obs.dropna(subset=["date", "instrument"]).drop_duplicates()
    if all_obs.empty:
        return empty_result

    ranges = all_obs.groupby("instrument", as_index=False).agg(
        first_date=("date", "min"),
        last_date=("date", "max"),
    )

    # 构建股票 × 交易日面板，并限定在各自首末观察日之间
    ranges = ranges.copy()
    ranges["_key"] = 1
    days = output_days.copy()
    days["_key"] = 1

    grid = ranges.merge(days, on="_key", how="inner")
    grid = grid[
        (grid["date"] >= grid["first_date"])
        & (grid["date"] <= grid["last_date"])
    ]
    grid = grid.drop(columns=["first_date", "last_date", "_key"])
    if grid.empty:
        return empty_result

    grid = grid.merge(price_daily, on=["date", "instrument"], how="left")
    grid = grid.merge(deriv_daily, on=["date", "instrument"], how="left")
    grid = grid.sort_values(["instrument", "date"]).reset_index(drop=True)

    # 最近 126 个交易日成交额滚动平均，至少 60 个有效值
    rolled_mean = (
        grid.groupby("instrument", sort=False)["DAILY_TRADING_AMOUNT"]
        .rolling(window=126, min_periods=60)
        .mean()
        .reset_index(level=0, drop=True)
    )
    grid["AVG_AMOUNT_126"] = rolled_mean

    denom = grid["FREE_FLOAT_MARKET_CAP"]
    valid_denom = denom.where((denom > 0) & (denom != float("inf")))
    grid["factor"] = grid["AVG_AMOUNT_126"] / valid_denom

    # 非有限值转为 NaN
    grid["factor"] = grid["factor"].replace(
        [float("inf"), -float("inf")], float("nan")
    )
    grid["factor"] = pd.to_numeric(grid["factor"], errors="coerce")

    result = grid[["date", "instrument", "factor"]].copy()
    result = result.sort_values(["date", "instrument"]).reset_index(drop=True)
    result["factor"] = result["factor"].astype("float64")
    result["instrument"] = result["instrument"].astype(str)

    return result
