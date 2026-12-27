# 逻辑构造；使用配套 Wind SQL 的输出。
# 假设/待确认：盈利收益率是原文15倍PE估值逻辑的横截面可比较实现，不直接复刻案例目标价。
# 假设/待确认：仅覆盖同时具备一致预测EPS和收盘价数据的股票；缺失不填充。
# 假设/待确认：价格与EPS口径需保持每股一致，若发生拆股等公司行动由上游统一调整。

import pandas as pd


def compute_EarningsYieldValuation(df):
    """
    计算盈利收益率因子：CONSENSUS_EPS_FY1 / PRICE_CLOSE。

    因子口径：
    1. 观察日为 A 股交易日，仅输出 2020-01-01 起的交易日。
    2. PRICE_CLOSE 取观察日收盘价；价格缺失、非正或非有限时因子为 NaN。
    3. CONSENSUS_EPS_FY1 取观察日当时可得的当前财年一致预测 EPS：
       - 显式按 rolling_type 定位当前财年 FY1 一致预测记录；
       - 以 est_dt 作为预测信息可得时间，向后对齐到观察日；
       - 仅匹配 benchmark_yr 等于观察日所在自然年的预测记录；
       - 同一证券、同一 est_dt、同一 benchmark_yr 下若存在多个不同 est_eps 值，
         视为统计口径冲突，保留缺失，不使用未来值或旧版本回退；
       - 若最新可得版本本身缺失，则因子保持 NaN，不回退到更早版本。
    4. 因子值保持真实个股差异，不做截面标准化、排名、去极值或填充。
    """
    required_columns = {
        "AShareConsensusRollingData": [
            "s_info_windcode",
            "est_dt",
            "benchmark_yr",
            "rolling_type",
            "est_eps",
        ],
        "AShareEODPrices": ["s_info_windcode", "trade_dt", "s_dq_close"],
        "AShareCalendar": ["trade_days"],
    }

    if not isinstance(df, dict):
        raise ValueError("输入 df 必须为按表名索引的字典。")

    for table_name, columns in required_columns.items():
        if table_name not in df:
            raise ValueError(f"缺少输入表：{table_name}")
        missing_columns = [col for col in columns if col not in df[table_name].columns]
        if missing_columns:
            raise ValueError(f"表 {table_name} 缺少列：{missing_columns}")

    start_date = pd.Timestamp("2020-01-01")
    output_columns = ["date", "instrument", "factor"]

    # 交易日历：严格使用传入的 A 股交易日，只保留 2020-01-01 之后的部分。
    calendar = df["AShareCalendar"][["trade_days"]].copy()
    calendar["trade_days"] = pd.to_datetime(
        calendar["trade_days"], errors="coerce"
    ).dt.normalize()
    trade_days = (
        calendar["trade_days"]
        .dropna()
        .drop_duplicates()
        .sort_values()
    )
    trade_days = trade_days[trade_days >= start_date].reset_index(drop=True)

    if trade_days.empty:
        return pd.DataFrame(columns=output_columns)

    min_year = int(trade_days.dt.year.min())
    max_year = int(trade_days.dt.year.max())

    # ------------------------------------------------------------------
    # 日频行情：以存在行情记录且属于交易日历的证券-日作为观察基础。
    # ------------------------------------------------------------------
    prices = df["AShareEODPrices"][
        ["s_info_windcode", "trade_dt", "s_dq_close"]
    ].copy()
    prices["trade_dt"] = pd.to_datetime(
        prices["trade_dt"], errors="coerce"
    ).dt.normalize()
    prices["s_dq_close"] = pd.to_numeric(prices["s_dq_close"], errors="coerce")

    prices = prices[prices["trade_dt"].notna()]
    prices = prices[prices["trade_dt"] >= start_date]
    prices = prices[prices["trade_dt"].isin(trade_days)]

    if prices.empty:
        return pd.DataFrame(columns=output_columns)

    prices = prices.rename(
        columns={
            "s_info_windcode": "instrument",
            "trade_dt": "date",
            "s_dq_close": "price",
        }
    )
    prices = prices[["instrument", "date", "price"]].copy()

    # 同一证券同一交易日若出现多条价格记录，只有价格唯一时可保留；
    # 多个不同价格视为无法确定，保留该证券-日并将价格置为 NaN。
    prices_unique = prices.drop_duplicates(
        subset=["instrument", "date", "price"]
    )
    price_count = prices_unique.groupby(
        ["instrument", "date"], as_index=False
    ).agg(price_nrows=("price", "size"))
    price_value = prices_unique.groupby(
        ["instrument", "date"], as_index=False
    ).agg(price=("price", "first"))

    price_panel = price_count.merge(
        price_value, on=["instrument", "date"], how="inner"
    )
    price_panel["price"] = price_panel["price"].where(
        price_panel["price_nrows"] == 1
    )
    price_panel = price_panel[["instrument", "date", "price"]].copy()

    # 观察日所在自然年，用作当前财年预测的匹配年份。
    price_panel["benchmark_yr"] = price_panel["date"].dt.year.astype(int)

    # ------------------------------------------------------------------
    # 一致预测 EPS：显式按 rolling_type 定位当前财年 FY1 记录，
    # 再按可得时间 est_dt 向后对齐到观察日。
    # ------------------------------------------------------------------
    consensus = df["AShareConsensusRollingData"][
        ["s_info_windcode", "est_dt", "benchmark_yr", "rolling_type", "est_eps"]
    ].copy()

    consensus["est_dt"] = pd.to_datetime(
        consensus["est_dt"], errors="coerce"
    ).dt.normalize()
    consensus["est_eps"] = pd.to_numeric(
        consensus["est_eps"], errors="coerce"
    )

    # 按审核口径显式筛选当前财年 FY1 一致预测记录。
    # 仅做字符串规范化，不猜测其他枚举值。
    rolling_type_norm = (
        consensus["rolling_type"]
        .astype("string")
        .str.strip()
        .str.upper()
    )
    consensus = consensus[
        rolling_type_norm.eq("FY1").fillna(False)
    ].copy()

    benchmark_yr_numeric = pd.to_numeric(
        consensus["benchmark_yr"], errors="coerce"
    )
    valid_benchmark_yr = (
        benchmark_yr_numeric.notna()
        & ((benchmark_yr_numeric % 1) == 0)
    )
    valid_consensus = valid_benchmark_yr & consensus["est_dt"].notna()

    consensus = consensus.loc[valid_consensus].copy()
    consensus["benchmark_yr"] = benchmark_yr_numeric.loc[valid_consensus].astype(int)
    consensus = consensus[
        consensus["benchmark_yr"].between(min_year, max_year)
    ].copy()

    if consensus.empty:
        merged = price_panel.copy()
        merged["est_eps_value"] = float("nan")
    else:
        # 同一证券、预测日、预测年份下，若存在多个不同 est_eps 值，
        # 不猜测统计口径优先级，直接视为该预测版本缺失。
        # 保留该事件本身，以阻止 merge_asof 回退到更早预测值。
        consensus_unique = consensus.drop_duplicates(
            subset=["s_info_windcode", "est_dt", "benchmark_yr", "est_eps"]
        )

        eps_count = consensus_unique.groupby(
            ["s_info_windcode", "est_dt", "benchmark_yr"], as_index=False
        ).agg(eps_nrows=("est_eps", "size"))
        eps_value = consensus_unique.groupby(
            ["s_info_windcode", "est_dt", "benchmark_yr"], as_index=False
        ).agg(est_eps_value=("est_eps", "first"))

        consensus_events = eps_count.merge(
            eps_value,
            on=["s_info_windcode", "est_dt", "benchmark_yr"],
            how="inner",
        )
        consensus_events["est_eps_value"] = consensus_events[
            "est_eps_value"
        ].where(consensus_events["eps_nrows"] == 1)

        consensus_events = consensus_events.rename(
            columns={
                "s_info_windcode": "instrument",
                "est_dt": "avail_date",
            }
        )
        consensus_events = consensus_events[
            ["instrument", "benchmark_yr", "avail_date", "est_eps_value"]
        ].copy()

        left_sorted = price_panel.sort_values(
            ["date", "instrument", "benchmark_yr"],
            kind="mergesort",
        )
        right_sorted = consensus_events.sort_values(
            ["avail_date", "instrument", "benchmark_yr"],
            kind="mergesort",
        )

        merged = pd.merge_asof(
            left_sorted,
            right_sorted,
            left_on="date",
            right_on="avail_date",
            by=["instrument", "benchmark_yr"],
            direction="backward",
        )

    # ------------------------------------------------------------------
    # 因子计算：CONSENSUS_EPS_FY1 / PRICE_CLOSE
    # ------------------------------------------------------------------
    merged["price"] = merged["price"].mask(
        merged["price"].isin([float("inf"), float("-inf")]), float("nan")
    )
    merged["est_eps_value"] = merged["est_eps_value"].mask(
        merged["est_eps_value"].isin([float("inf"), float("-inf")]), float("nan")
    )

    merged["factor"] = merged["est_eps_value"] / merged["price"]

    # 分母为零、为负或缺失时结果为 NaN。
    merged.loc[~(merged["price"] > 0), "factor"] = float("nan")

    # 非有限结果统一转为 NaN。
    merged["factor"] = merged["factor"].mask(
        merged["factor"].isin([float("inf"), float("-inf")]), float("nan")
    )
    merged["factor"] = pd.to_numeric(merged["factor"], errors="coerce")

    result = merged[["date", "instrument", "factor"]].copy()
    result = result.sort_values(["date", "instrument"]).reset_index(drop=True)

    return result[output_columns]
