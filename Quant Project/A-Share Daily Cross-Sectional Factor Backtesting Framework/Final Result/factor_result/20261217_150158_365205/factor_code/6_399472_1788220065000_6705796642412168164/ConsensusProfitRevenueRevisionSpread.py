# 逻辑构造；使用配套 Wind SQL 的输出。
# 假设/待确认：一致预期数据按观察日实际可得版本对齐，不使用事后修正值回填。
# 假设/待确认：仅当FY1营业收入和净利润一致预期均为正时计算比率，否则保留缺失。
# 假设/待确认：至少需要21个交易日历史快照；分析师覆盖不足或预测年度不明确时保留缺失。
# 假设/待确认：不将案例公司数值、行业或固定股票池作为计算常量或筛选条件。

import pandas as pd


def compute_ConsensusProfitRevenueRevisionSpread(df):
    """
    计算一致预期净利润FY1修正率与营业收入FY1修正率之差。

    因子公式：
        (NET_PROFIT_FY1 / LAG(NET_PROFIT_FY1, 20) - 1)
        - (REVENUE_FY1 / LAG(REVENUE_FY1, 20) - 1)

    口径说明：
    - REVENUE_FY1 来自 AShareConsensusData.main_bus_inc_avg；
    - NET_PROFIT_FY1 来自 AShareConsensusData.net_profit_avg；
    - 仅使用 s_est_yeartype 为 FY1 的一致预期；
    - 按证券、交易日排序后取 20 个交易日前值，且要求前后预测年度一致；
    - 当前值与 20 个交易日前值均须为正，否则保留 NaN；
    - 使用传入的 A 股交易日历构建日频观察序列，不对日期范围做额外硬编码截断；
    - 一致预期按 est_dt 的可得时间向后对齐，不使用未来可得信息。
    """

    required_columns = {
        "AShareConsensusData": [
            "s_info_windcode",
            "est_dt",
            "est_report_dt",
            "s_est_yeartype",
            "main_bus_inc_avg",
            "net_profit_avg",
            "num_est_inst",
        ],
        "AShareCalendar": ["trade_days"],
    }

    # 检查输入表与字段是否齐备
    for table, cols in required_columns.items():
        if table not in df:
            raise ValueError(f"缺少输入表: {table}")
        table_cols = set(df[table].columns)
        missing = [c for c in cols if c not in table_cols]
        if missing:
            raise ValueError(f"输入表 {table} 缺少列: {missing}")

    empty_result = pd.DataFrame(columns=["date", "instrument", "factor"])

    # 独立复制，保持传入数据不变
    consensus_raw = df["AShareConsensusData"].copy()
    calendar_raw = df["AShareCalendar"].copy()

    # 建立交易日历
    trade_days = pd.to_datetime(calendar_raw["trade_days"], errors="coerce")
    trade_days = (
        trade_days.dropna()
        .drop_duplicates()
        .sort_values()
        .reset_index(drop=True)
    )
    if trade_days.empty:
        return empty_result

    # 解析一致预期数据
    consensus_raw["est_dt"] = pd.to_datetime(
        consensus_raw["est_dt"], errors="coerce"
    )
    consensus_raw["est_report_dt"] = pd.to_datetime(
        consensus_raw["est_report_dt"], errors="coerce"
    )
    consensus_raw["instrument"] = (
        consensus_raw["s_info_windcode"].astype("string").str.strip()
    )
    consensus_raw["REVENUE_FY1"] = pd.to_numeric(
        consensus_raw["main_bus_inc_avg"], errors="coerce"
    )
    consensus_raw["NET_PROFIT_FY1"] = pd.to_numeric(
        consensus_raw["net_profit_avg"], errors="coerce"
    )

    # 仅保留 FY1（当前预测年度）；按字段定义使用 Wind 的 s_est_yeartype
    yeartype = (
        consensus_raw["s_est_yeartype"]
        .astype("string")
        .str.strip()
        .str.upper()
    )
    fy1_mask = yeartype.eq("FY1").fillna(False)
    consensus = consensus_raw.loc[fy1_mask].copy()

    # 记录预测年度，用于约束 LAG 必须为同一预测年度
    consensus["forecast_year"] = consensus["est_report_dt"].dt.year

    # 丢弃无法用于时间对齐的观测
    consensus = consensus.loc[
        consensus["est_dt"].notna() & consensus["instrument"].notna()
    ].copy()

    if consensus.empty:
        return empty_result

    # 确定性排序，不依赖查询返回顺序；同一证券同一 est_dt 若有多条 FY1，
    # 按预测年度排序后保留最后一条。
    consensus = consensus.sort_values(
        ["est_dt", "instrument", "forecast_year"],
        na_position="last",
    ).reset_index(drop=True)
    consensus = consensus.drop_duplicates(
        subset=["instrument", "est_dt"],
        keep="last",
    )

    events = consensus[
        [
            "est_dt",
            "instrument",
            "REVENUE_FY1",
            "NET_PROFIT_FY1",
            "forecast_year",
        ]
    ].copy()

    # merge_asof 右表必须按时间键第一、证券键第二全局升序
    events = events.sort_values(["est_dt", "instrument"]).reset_index(drop=True)

    if events.empty:
        return empty_result

    instruments = events["instrument"].dropna().unique()
    if len(instruments) == 0:
        return empty_result

    # 观察范围：从最早一致预期可得日开始，到交易日历末尾。
    first_event_date = events["est_dt"].min()
    first_pos = trade_days.searchsorted(first_event_date, side="left")
    if first_pos >= len(trade_days):
        return empty_result
    panel_dates = trade_days.iloc[first_pos:].reset_index(drop=True)

    if panel_dates.empty:
        return empty_result

    # 构造日频面板：交易日 × 证券
    panel = pd.MultiIndex.from_product(
        [panel_dates, instruments],
        names=["date", "instrument"],
    ).to_frame(index=False)
    panel = panel.sort_values(["date", "instrument"]).reset_index(drop=True)

    # 按可得时间对齐：每个交易日取不超过该日的最新一致预期快照
    panel = pd.merge_asof(
        panel,
        events,
        left_on="date",
        right_on="est_dt",
        by="instrument",
        direction="backward",
        allow_exact_matches=True,
    )
    panel = panel.drop(columns=["est_dt"])

    # 按证券、交易日排序后计算 20 个交易日前值
    panel = panel.sort_values(["instrument", "date"]).reset_index(drop=True)
    grouped = panel.groupby("instrument", sort=False)
    panel["REVENUE_LAG20"] = grouped["REVENUE_FY1"].shift(20)
    panel["NET_PROFIT_LAG20"] = grouped["NET_PROFIT_FY1"].shift(20)
    panel["forecast_year_lag20"] = grouped["forecast_year"].shift(20)

    # LAG 必须为同一预测年度
    same_year = (
        panel["forecast_year"].notna()
        & panel["forecast_year_lag20"].notna()
        & (panel["forecast_year"] == panel["forecast_year_lag20"])
    )

    rev_cur = panel["REVENUE_FY1"]
    rev_lag = panel["REVENUE_LAG20"]
    net_cur = panel["NET_PROFIT_FY1"]
    net_lag = panel["NET_PROFIT_LAG20"]

    # 当前值与 20 个交易日前值均须为正
    valid = (
        same_year
        & (rev_cur > 0)
        & (rev_lag > 0)
        & (net_cur > 0)
        & (net_lag > 0)
    )

    # 避免分母为零时触发除零告警
    rev_lag_safe = rev_lag.where(rev_lag > 0)
    net_lag_safe = net_lag.where(net_lag > 0)

    factor = (net_cur / net_lag_safe - 1.0) - (rev_cur / rev_lag_safe - 1.0)
    factor = factor.where(valid)
    factor = factor.replace([float("inf"), float("-inf")], float("nan"))
    panel["factor"] = factor

    out = panel[["date", "instrument", "factor"]].copy()
    out = out.sort_values(["date", "instrument"]).reset_index(drop=True)
    return out
