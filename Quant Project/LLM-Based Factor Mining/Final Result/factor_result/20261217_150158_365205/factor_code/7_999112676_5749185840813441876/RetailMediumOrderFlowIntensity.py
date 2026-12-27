# 逻辑构造；使用配套 Wind SQL 的输出。
# 假设/待确认：原文还提到社区和阅读指数，但Wind A股索引无日频股吧、公告阅读或研报阅读表；此处用可得的散户和中户分层资金流作为交易需求代理，不声称复刻关注度指标。
# 假设/待确认：分层资金流可能存在拆单和算法交易误差；以总成交额标准化降低规模偏差。
# 假设/待确认：无资金流分层数据或成交额缺失时该股因子缺失。

import pandas as pd


def compute_RetailMediumOrderFlowIntensity(df):
    """
    计算个股散户与中户净买入强度因子。

    因子公式：
        (BUY_SMALL_ORDER_AMOUNT + BUY_MEDIUM_ORDER_AMOUNT
         - SELL_SMALL_ORDER_AMOUNT - SELL_MEDIUM_ORDER_AMOUNT)
        / TOTAL_TURNOVER_AMOUNT

    口径说明：
    1. 使用观察日当日的分层资金流买入、卖出金额及当日总成交额，不做跨日平滑。
    2. 任一资金流分项或总成交额缺失时，该证券当日因子保留为 NaN；总成交额为 0 时同样为 NaN。
    3. 以 AShareCalendar.trade_days 建立日频观察序列，按输入数据实际可用的首末日期确定观察范围。
    4. 证券范围由输入 A 股数据中出现的证券代码确定，不按案例、行业或指数成分缩小。
    5. 分母使用个股总成交额做标准化，保留个股之间真实的资金流结构差异。
    6. 不引入候选代理之外的变量，不恢复已解除的限制，不使用未来数据或高频数据。

    参数
    ----------
    df : dict
        键为表名，值为对应 Wind 原始数据 DataFrame。
        必须包含 AShareMoneyflow、AShareEODPrices、AShareCalendar。

    返回
    -------
    pandas.DataFrame
        恰好包含 date、instrument、factor 三列，按日期、证券排序。
    """
    required_columns = {
        "AShareMoneyflow": [
            "s_info_windcode",
            "trade_dt",
            "buy_value_small_order",
            "buy_value_med_order",
            "sell_value_small_order",
            "sell_value_med_order",
        ],
        "AShareEODPrices": [
            "s_info_windcode",
            "trade_dt",
            "s_dq_amount",
        ],
        "AShareCalendar": [
            "trade_days",
        ],
    }

    # 检查输入表和必需列是否齐备。
    for table, cols in required_columns.items():
        if table not in df:
            raise ValueError(f"缺少输入表: {table}")
        missing_cols = [col for col in cols if col not in df[table].columns]
        if missing_cols:
            raise ValueError(f"输入表 {table} 缺少列: {missing_cols}")

    def _to_datetime_series(series):
        """兼容 Wind 常见的日期字符串、数值型和 datetime 类型日期。"""
        if pd.api.types.is_datetime64_any_dtype(series):
            return pd.to_datetime(series, errors="coerce")
        if pd.api.types.is_numeric_dtype(series):
            series_str = series.round().astype("Int64").astype("string")
        else:
            series_str = series.astype("string").str.strip()
        return pd.to_datetime(series_str, errors="coerce", format="mixed")

    def _empty_result():
        """返回带正确列名和类型的空结果。"""
        result = pd.DataFrame(
            {
                "date": pd.Series([], dtype="datetime64[ns]"),
                "instrument": pd.Series([], dtype="string"),
                "factor": pd.Series([], dtype="float64"),
            }
        )
        return result[["date", "instrument", "factor"]]

    # 交易日历：严格使用传入的 A 股交易日序列。
    cal = df["AShareCalendar"][required_columns["AShareCalendar"]].copy()
    cal["trade_days"] = _to_datetime_series(cal["trade_days"])
    cal = (
        cal.dropna(subset=["trade_days"])
        .drop_duplicates(subset=["trade_days"])
        .sort_values("trade_days")
        .reset_index(drop=True)
    )
    if cal.empty:
        return _empty_result()

    # 分层资金流：按证券、交易日整理为唯一记录。
    mf = df["AShareMoneyflow"][required_columns["AShareMoneyflow"]].copy()
    mf["date"] = _to_datetime_series(mf["trade_dt"])
    mf["instrument"] = (
        mf["s_info_windcode"]
        .where(mf["s_info_windcode"].notna())
        .astype("string")
    )
    moneyflow_cols = [
        "buy_value_small_order",
        "buy_value_med_order",
        "sell_value_small_order",
        "sell_value_med_order",
    ]
    for col in moneyflow_cols:
        mf[col] = pd.to_numeric(mf[col], errors="coerce")

    mf = mf.dropna(subset=["date", "instrument"])
    mf = mf.loc[mf["date"].isin(cal["trade_days"])]
    if mf.empty:
        return _empty_result()

    # 若存在重复证券-日期记录，在同一证券-交易日内汇总；全部缺失时保留 NaN。
    mf_key = (
        mf.groupby(["date", "instrument"], as_index=False)[moneyflow_cols]
        .sum(min_count=1)
    )

    # 个股总成交额：按证券、交易日整理为唯一记录。
    px = df["AShareEODPrices"][required_columns["AShareEODPrices"]].copy()
    px["date"] = _to_datetime_series(px["trade_dt"])
    px["instrument"] = (
        px["s_info_windcode"]
        .where(px["s_info_windcode"].notna())
        .astype("string")
    )
    px["s_dq_amount"] = pd.to_numeric(px["s_dq_amount"], errors="coerce")

    px = px.dropna(subset=["date", "instrument"])
    px = px.loc[px["date"].isin(cal["trade_days"])]
    if px.empty:
        return _empty_result()

    px_key = (
        px.groupby(["date", "instrument"], as_index=False)[["s_dq_amount"]]
        .sum(min_count=1)
    )

    # 以资金流与成交额共同覆盖的全局首末交易日作为观察范围。
    mf_min = mf_key["date"].min()
    mf_max = mf_key["date"].max()
    px_min = px_key["date"].min()
    px_max = px_key["date"].max()

    start_date = max(mf_min, px_min)
    end_date = min(mf_max, px_max)

    if pd.isna(start_date) or pd.isna(end_date) or start_date > end_date:
        return _empty_result()

    trade_days = cal.loc[
        (cal["trade_days"] >= start_date) & (cal["trade_days"] <= end_date),
        "trade_days",
    ].drop_duplicates().sort_values()

    if trade_days.empty:
        return _empty_result()

    # 证券范围由两张日频 A 股数据表出现过的代码并集确定，避免按行业或案例缩小。
    instruments = (
        pd.concat(
            [mf_key["instrument"], px_key["instrument"]],
            ignore_index=True,
        )
        .dropna()
        .drop_duplicates()
        .sort_values()
    )

    if instruments.empty:
        return _empty_result()

    trade_days_idx = pd.Index(trade_days, name="date")
    instruments_idx = pd.Index(instruments, name="instrument")

    # 建立完整的交易日 × 证券日频面板，缺失输入保留 NaN。
    panel = pd.MultiIndex.from_product(
        [trade_days_idx, instruments_idx],
        names=["date", "instrument"],
    ).to_frame(index=False)

    panel = panel.merge(
        mf_key,
        on=["date", "instrument"],
        how="left",
        sort=False,
    )
    panel = panel.merge(
        px_key,
        on=["date", "instrument"],
        how="left",
        sort=False,
    )

    numerator = (
        panel["buy_value_small_order"]
        + panel["buy_value_med_order"]
        - panel["sell_value_small_order"]
        - panel["sell_value_med_order"]
    )
    denominator = panel["s_dq_amount"]

    # 任一资金流分项或成交额缺失时，除法结果为 NaN；分母为 0 时同样置 NaN。
    factor = numerator / denominator
    factor = factor.mask(denominator == 0, float("nan"))
    factor = factor.replace([float("inf"), float("-inf")], float("nan"))

    result = pd.DataFrame(
        {
            "date": panel["date"],
            "instrument": panel["instrument"],
            "factor": factor,
        }
    )

    result = result.sort_values(["date", "instrument"]).reset_index(drop=True)
    return result[["date", "instrument", "factor"]]
