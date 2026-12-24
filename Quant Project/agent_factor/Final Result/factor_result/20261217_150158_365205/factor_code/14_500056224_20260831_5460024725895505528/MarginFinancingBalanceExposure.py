# 逻辑构造；使用配套 Wind SQL 的输出。
# 假设/待确认：假设融出资金/总资产可代表两融业务敞口，且市场两融余额扩张能转化为个股两融利息收入；若利差收窄或份额下降，则转化可能弱化。
# 假设/待确认：未使用两融利息收入/利息收入作为主口径，因为融出资金/总资产与市场余额的资产负债表口径更直接匹配；缺失时保留NaN。
# 假设/待确认：不将原文中国银河的1647.57亿元、21.0%、33.05亿元等案例数值作为常量或筛选条件。

import pandas as pd


def compute_MarginFinancingBalanceExposure(df):
    """
    计算两融余额敞口因子。

    因子公式：
        (MARGIN_LENDING_BALANCE / TOTAL_ASSETS) *
        (MARKET_MARGIN_BALANCE / MEAN(MARKET_MARGIN_BALANCE, 20) - 1)

    口径说明：
    - MARGIN_LENDING_BALANCE 与 TOTAL_ASSETS 取同一证券、同一报告期、
      观察日不晚于公告日的最新可得版本；
    - 同一股票同一公告日存在多个报告期时，仅保留最新报告期；
    - 对较晚公告的旧报告期不覆盖已披露的新报告期；
    - MARKET_MARGIN_BALANCE 按交易日聚合，不猜测交易所枚举值；
      若数据中存在明确的合计行，则使用合计行，否则对当日可用记录求和；
      当日有效记录数少于典型记录数时按整体缺失处理；
    - 20 日均值按交易日滚动，min_periods=20，缺失不填充；
    - 仅输出 2020-01-01 起的 A 股交易日，每个交易日和证券最多一行。
    """
    required_columns = {
        "AShareBalanceSheet": [
            "s_info_windcode",
            "report_period",
            "ann_dt",
            "statement_type",
            "lending_funds",
            "tot_assets",
        ],
        "AShareMarginTradeSum": [
            "s_marsum_exchmarket",
            "trade_dt",
            "s_marsum_margintradebalance",
        ],
        "AShareCalendar": ["trade_days"],
    }

    # 检查输入表与字段是否齐备
    for table_name, cols in required_columns.items():
        if table_name not in df:
            raise KeyError(f"缺少输入表: {table_name}")
        missing_cols = [c for c in cols if c not in df[table_name].columns]
        if missing_cols:
            raise KeyError(f"表 {table_name} 缺少字段: {missing_cols}")

    # 使用独立副本，保持传入数据不变
    bs = df["AShareBalanceSheet"].copy()
    mt = df["AShareMarginTradeSum"].copy()
    cal = df["AShareCalendar"].copy()

    # 日期字段解析
    bs["ann_dt"] = pd.to_datetime(bs["ann_dt"], errors="coerce")
    bs["report_period"] = pd.to_datetime(bs["report_period"], errors="coerce")
    mt["trade_dt"] = pd.to_datetime(mt["trade_dt"], errors="coerce")
    cal["trade_days"] = pd.to_datetime(cal["trade_days"], errors="coerce")

    start_date = pd.Timestamp("2020-01-01")

    # 2020-01-01 之前原始记录不读取
    bs = bs[bs["ann_dt"].notna() & (bs["ann_dt"] >= start_date)].copy()
    mt = mt[mt["trade_dt"].notna() & (mt["trade_dt"] >= start_date)].copy()
    cal = cal[cal["trade_days"].notna() & (cal["trade_days"] >= start_date)].copy()

    # 数值字段转换
    bs["lending_funds"] = pd.to_numeric(bs["lending_funds"], errors="coerce")
    bs["tot_assets"] = pd.to_numeric(bs["tot_assets"], errors="coerce")
    mt["s_marsum_margintradebalance"] = pd.to_numeric(
        mt["s_marsum_margintradebalance"], errors="coerce"
    )

    # 总资产小于等于 0 按缺失处理
    bs.loc[bs["tot_assets"] <= 0, "tot_assets"] = float("nan")

    # 过滤必要键
    bs = bs[
        bs["s_info_windcode"].notna()
        & bs["report_period"].notna()
        & bs["ann_dt"].notna()
    ].copy()
    bs["instrument"] = bs["s_info_windcode"].astype(str).str.strip()

    # 交易日序列
    trade_days = (
        cal["trade_days"]
        .drop_duplicates()
        .sort_values()
        .reset_index(drop=True)
    )

    if trade_days.empty or bs.empty:
        return pd.DataFrame(columns=["date", "instrument", "factor"])

    # 财务记录去重：
    # 不按 statement_type 枚举值过滤，避免无依据地猜测报表类型编码；
    # 对同一证券、公告日、报告期的多条记录，按字段完整性及数值确定性排序。
    bs["_non_null_count"] = bs[["lending_funds", "tot_assets"]].notna().sum(axis=1)
    bs["_both_notna"] = (
        bs["lending_funds"].notna() & bs["tot_assets"].notna()
    ).astype(int)
    bs["_stmt_key"] = bs["statement_type"].astype("string").fillna("")

    bs = bs.sort_values(
        [
            "instrument",
            "ann_dt",
            "report_period",
            "_non_null_count",
            "_both_notna",
            "tot_assets",
            "lending_funds",
            "_stmt_key",
        ],
        ascending=[True, True, True, False, False, False, False, True],
        na_position="last",
    ).reset_index(drop=True)
    bs = bs.drop_duplicates(
        subset=["instrument", "ann_dt", "report_period"], keep="first"
    )

    # 同一股票同一公告日存在多个报告期时，只保留最新报告期
    bs = bs.sort_values(
        ["instrument", "ann_dt", "report_period"],
        ascending=[True, True, True],
        na_position="last",
    ).reset_index(drop=True)
    bs = bs.drop_duplicates(subset=["instrument", "ann_dt"], keep="last")

    # 按公告日推进，仅保留报告期达到历史最大值的版本，
    # 避免较晚公告的旧报告期覆盖较新的报告期
    bs = bs.sort_values(["instrument", "ann_dt"]).reset_index(drop=True)
    bs["_cummax_report_period"] = (
        bs.groupby("instrument", sort=False)["report_period"].cummax()
    )
    active_events = bs[
        bs["report_period"] == bs["_cummax_report_period"]
    ].copy()

    active_events = active_events[
        [
            "instrument",
            "ann_dt",
            "report_period",
            "lending_funds",
            "tot_assets",
        ]
    ].copy()
    active_events = active_events.sort_values(
        ["ann_dt", "instrument", "report_period"]
    ).reset_index(drop=True)

    # 证券范围来自资产负债表在 2020 年起可得的证券，不按行业、指数或固定代码缩小
    instruments = (
        active_events["instrument"]
        .drop_duplicates()
        .sort_values()
        .reset_index(drop=True)
    )

    if instruments.empty:
        return pd.DataFrame(columns=["date", "instrument", "factor"])

    # 市场两融余额聚合：
    # 不猜测交易所编码；按交易日聚合，动态处理缺失交易所与合计行。
    mt_valid = mt[
        mt["trade_dt"].notna()
        & mt["s_marsum_margintradebalance"].notna()
    ].copy()

    if mt_valid.empty:
        market_balance = pd.Series(
            index=trade_days, dtype="float64", name="market_balance"
        )
    else:
        agg = (
            mt_valid.groupby("trade_dt")["s_marsum_margintradebalance"]
            .agg(count="count", sum_val="sum", max_val="max")
        )

        # 典型每日有效记录数，用于识别缺失交易所记录的交易日
        counts = agg["count"].astype(int)
        mode_counts = counts.mode()
        if mode_counts.empty:
            n_mode = int(counts.max()) if not counts.empty else 0
        else:
            n_mode = int(mode_counts.iloc[0])
        if n_mode <= 0:
            n_mode = 1

        enough = agg["count"] >= n_mode

        # 判断是否存在明确的合计行：至少 3 条记录，且最大值约等于其余记录之和。
        # 该判断仅依赖数值关系，不依赖交易所或汇总枚举值。
        max_val = agg["max_val"]
        sum_val = agg["sum_val"]
        is_total = (
            (agg["count"] >= 3)
            & max_val.gt(0)
            & ((max_val - (sum_val - max_val)).abs() <= max_val.abs() * 1e-9)
        )

        values = pd.Series(float("nan"), index=agg.index, dtype="float64")
        values.loc[enough & is_total] = max_val.loc[enough & is_total]
        values.loc[enough & ~is_total] = sum_val.loc[enough & ~is_total]

        market_balance = values.reindex(trade_days)
        market_balance.name = "market_balance"

    # 20 个交易日滚动均值，min_periods=20，缺失不填充
    market_mean_20 = market_balance.rolling(
        window=20, min_periods=20
    ).mean()

    # 市场两融余额相对 20 日均值的扩张幅度
    market_expansion = market_balance / market_mean_20 - 1.0
    market_expansion = market_expansion.replace(
        [float("inf"), float("-inf")], float("nan")
    )

    market_df = pd.DataFrame(
        {
            "date": trade_days.to_numpy(),
            "market_expansion": market_expansion.to_numpy(),
        }
    )

    # 构造日频面板
    panel = (
        pd.MultiIndex.from_product(
            [trade_days, instruments], names=["date", "instrument"]
        )
        .to_frame(index=False)
        .sort_values(["date", "instrument"])
        .reset_index(drop=True)
    )

    # 按公告日向后对齐，只使用观察日当时已公告的版本
    panel = pd.merge_asof(
        panel.sort_values(["date", "instrument"]),
        active_events.sort_values(["ann_dt", "instrument", "report_period"]),
        left_on="date",
        right_on="ann_dt",
        by="instrument",
        direction="backward",
    )

    # 合并市场两融余额扩张幅度
    panel = panel.merge(market_df, on="date", how="left")

    # 个股两融敞口：融出资金 / 总资产
    panel["ratio"] = panel["lending_funds"] / panel["tot_assets"]
    panel.loc[panel["tot_assets"] <= 0, "ratio"] = float("nan")
    panel["ratio"] = panel["ratio"].replace(
        [float("inf"), float("-inf")], float("nan")
    )

    # 最终因子 = 个股两融敞口 * 市场两融余额扩张幅度
    panel["factor"] = panel["ratio"] * panel["market_expansion"]
    panel["factor"] = panel["factor"].replace(
        [float("inf"), float("-inf")], float("nan")
    )

    out = panel[["date", "instrument", "factor"]].copy()
    out = out[out["date"] >= start_date]
    out = out.drop_duplicates(subset=["date", "instrument"], keep="first")
    out = out.sort_values(["date", "instrument"]).reset_index(drop=True)

    return out
