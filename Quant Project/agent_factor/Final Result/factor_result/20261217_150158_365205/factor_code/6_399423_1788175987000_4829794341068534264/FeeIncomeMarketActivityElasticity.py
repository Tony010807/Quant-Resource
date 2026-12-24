# 逻辑构造；使用配套 Wind SQL 的输出。
# 假设/待确认：原文为渝农商行案例，本因子将其推广为具有净手续费及佣金收入数据的股票，不按公司、行业、指数成分或固定代码筛选。
# 假设/待确认：净手续费及佣金收入和营业收入使用观察日已披露的最新报告期，不使用分析师预测或未来修订值。
# 假设/待确认：以全A股日成交额合计作为资本市场活跃度的日频公共代理；它不直接等于银行代理、财富管理等业务收入，但能反映交易活跃环境。
# 假设/待确认：以净手续费收入占营业收入比例作为个股业务敞口代理，未直接建模费率、产品结构和客户风险偏好。
# 假设/待确认：市场总成交额缺失或财报字段缺失时保留缺失，不填充、不插值；窗口不足15个交易日时因子缺失。

import pandas as pd


def compute_FeeIncomeMarketActivityElasticity(df):
    """
    计算 FeeIncomeMarketActivityElasticity 因子。

    公式：
        (NET_FEE_INCOME / OPERATING_REVENUE) *
        (MARKET_TOTAL_TURNOVER / mean(MARKET_TOTAL_TURNOVER, 20))

    其中：
    - NET_FEE_INCOME、OPERATING_REVENUE 为个股观察日已披露的最新报告期财务字段；
    - MARKET_TOTAL_TURNOVER 为全部 A 股当日成交金额合计；
    - 市场成交额 20 日均值使用过去 20 个 A 股交易日，min_periods=15，包含当日；
    - 财务数据仅使用观察日之前已公告的版本，公告前不可用；
    - 报表口径统一锁定为同一 statement_type，优先合并报表（408 开头），
      否则选择双字段非空记录最多的口径；
    - 按数据实际覆盖的 A 股交易日输出，不额外截断起始日期。

    返回日频 DataFrame，仅包含 date、instrument、factor 三列。
    """

    required_columns = {
        "AShareEODPrices": [
            "s_info_windcode",
            "trade_dt",
            "s_dq_amount",
            "s_dq_tradestatus",
        ],
        "AShareIncome": [
            "s_info_windcode",
            "ann_dt",
            "report_period",
            "statement_type",
            "net_handling_chrg_comm_inc",
            "oper_rev",
            "opdate",
        ],
        "AShareCalendar": ["trade_days"],
    }

    # 检查输入表和字段是否齐备
    for table, cols in required_columns.items():
        if table not in df:
            raise ValueError(f"缺少输入表: {table}")
        missing_cols = [c for c in cols if c not in df[table].columns]
        if missing_cols:
            raise ValueError(f"表 {table} 缺少字段: {missing_cols}")

    # 独立工作表，保持传入数据不变
    eod = df["AShareEODPrices"].copy()
    income = df["AShareIncome"].copy()
    cal = df["AShareCalendar"].copy()

    def _to_datetime(series):
        """将 Wind 常见日期格式（YYYYMMDD、日期字符串、datetime）统一转换为 datetime。"""
        s = series.astype("string").str.strip()
        s = s.str.replace(r"\.0$", "", regex=True)
        d = pd.to_datetime(s, format="%Y%m%d", errors="coerce")
        mask = d.isna() & s.notna()
        if mask.any():
            d2 = pd.to_datetime(s.where(mask), errors="coerce")
            d = d.fillna(d2)
        return d

    empty_result = pd.DataFrame(columns=["date", "instrument", "factor"])

    # 交易日历：使用传入日历建立完整日频观察序列
    cal["date"] = _to_datetime(cal["trade_days"])
    cal_dates = (
        cal["date"]
        .dropna()
        .drop_duplicates()
        .sort_values()
        .reset_index(drop=True)
    )
    if cal_dates.empty:
        return empty_result
    cal_df = pd.DataFrame({"date": cal_dates})

    # 行情数据清洗
    eod["date"] = _to_datetime(eod["trade_dt"])
    eod["instrument"] = eod["s_info_windcode"].astype("string")
    eod["s_dq_amount"] = pd.to_numeric(eod["s_dq_amount"], errors="coerce")
    eod = eod.dropna(subset=["date", "instrument"]).copy()
    eod = eod.drop_duplicates()

    # EOD 原始表按证券和交易日应唯一；若仍有重复，优先保留成交额非空记录
    eod["_amount_nonnull"] = eod["s_dq_amount"].notna().astype(int)
    eod = eod.sort_values(
        ["date", "instrument", "_amount_nonnull"],
        ascending=[True, True, False],
    )
    eod = eod.drop_duplicates(subset=["date", "instrument"], keep="first")
    if eod.empty:
        return empty_result

    # 全市场日成交额合计：按交易日对当日各股成交金额加总，全部缺失时保留 NaN
    market = (
        eod.groupby("date", as_index=False)["s_dq_amount"]
        .sum(min_count=1)
        .rename(columns={"s_dq_amount": "MARKET_TOTAL_TURNOVER"})
    )

    # 市场活跃度使用全部交易日历计算，保证窗口可回溯
    market_cal = cal_df.merge(market, on="date", how="left")
    market_cal = market_cal.sort_values("date").reset_index(drop=True)
    market_cal["market_mean20"] = (
        market_cal["MARKET_TOTAL_TURNOVER"]
        .rolling(window=20, min_periods=15)
        .mean()
    )
    market_cal["market_ratio"] = (
        market_cal["MARKET_TOTAL_TURNOVER"] / market_cal["market_mean20"]
    )

    # 财务数据清洗
    income["instrument"] = income["s_info_windcode"].astype("string")
    income["ann_dt"] = _to_datetime(income["ann_dt"])
    income["report_period"] = _to_datetime(income["report_period"])
    income["net_handling_chrg_comm_inc"] = pd.to_numeric(
        income["net_handling_chrg_comm_inc"], errors="coerce"
    )
    income["oper_rev"] = pd.to_numeric(income["oper_rev"], errors="coerce")
    income = income.dropna(
        subset=["instrument", "ann_dt", "report_period", "statement_type"]
    ).copy()

    if income.empty:
        panel = eod[["date", "instrument"]].drop_duplicates().copy()
        panel = panel[panel["date"].isin(cal_df["date"])].copy()
        panel["factor"] = float("nan")
        result = (
            panel[["date", "instrument", "factor"]]
            .sort_values(["date", "instrument"])
            .reset_index(drop=True)
        )
        return result

    # 统一锁定同一报表口径：优先 408 开头（合并报表），否则取双字段非空记录最多的口径
    income["_both_nonnull"] = (
        income["net_handling_chrg_comm_inc"].notna()
        & income["oper_rev"].notna()
    ).astype(int)
    st_stats = income.groupby("statement_type", dropna=False)["_both_nonnull"].sum()
    st_stats = st_stats.sort_values(ascending=False)
    st_str = st_stats.index.astype("string")
    mask_408 = st_str.str.startswith("408", na=False)
    if mask_408.any():
        candidates = st_stats[mask_408]
        selected_st = candidates.index[0]
    else:
        selected_st = st_stats.index[0]
    income = income[income["statement_type"] == selected_st].copy()

    # 每个证券、报告期的首次公告时间
    first_avail = (
        income.groupby(["instrument", "report_period"], as_index=False)["ann_dt"]
        .min()
        .rename(columns={"ann_dt": "first_ann_dt"})
    )
    first_avail = first_avail.sort_values(
        ["instrument", "first_ann_dt", "report_period"]
    ).reset_index(drop=True)

    # 截至每个首次公告时点，该证券已可得的最大报告期
    first_avail["cummax_report_period"] = first_avail.groupby("instrument")[
        "report_period"
    ].cummax()
    first_state = (
        first_avail.groupby(["instrument", "first_ann_dt"], as_index=False)
        .agg(current_report_period=("cummax_report_period", "max"))
    )

    # 观察面板：所有有行情的证券和交易日
    panel = eod[["date", "instrument"]].drop_duplicates().copy()
    panel = panel[panel["date"].isin(cal_df["date"])].copy()
    if panel.empty:
        return empty_result

    # 第一步：对齐到观察日可得的最新报告期
    left = panel.sort_values(["date", "instrument"]).reset_index(drop=True)
    right = first_state.sort_values(
        ["first_ann_dt", "instrument"]
    ).reset_index(drop=True)
    panel_rep = pd.merge_asof(
        left,
        right,
        left_on="date",
        right_on="first_ann_dt",
        by="instrument",
        direction="backward",
        allow_exact_matches=True,
    )

    # 第二步：对已确定报告期，取观察日之前的最新公告版本
    left2 = (
        panel_rep[["date", "instrument", "current_report_period"]]
        .dropna(subset=["current_report_period"])
        .rename(columns={"current_report_period": "report_period"})
        .copy()
    )
    left2 = left2.sort_values(
        ["date", "instrument", "report_period"]
    ).reset_index(drop=True)

    right2 = income[
        [
            "instrument",
            "report_period",
            "ann_dt",
            "net_handling_chrg_comm_inc",
            "oper_rev",
        ]
    ].sort_values(
        ["ann_dt", "instrument", "report_period"]
    ).reset_index(drop=True)

    fin_asof = pd.merge_asof(
        left2,
        right2,
        left_on="date",
        right_on="ann_dt",
        by=["instrument", "report_period"],
        direction="backward",
        allow_exact_matches=True,
    )

    # 合并回面板
    panel_out = panel.merge(
        fin_asof[
            [
                "date",
                "instrument",
                "net_handling_chrg_comm_inc",
                "oper_rev",
            ]
        ],
        on=["date", "instrument"],
        how="left",
    )

    # 合并市场活跃度乘数
    panel_out = panel_out.merge(
        market_cal[["date", "market_ratio"]],
        on="date",
        how="left",
    )

    # 计算个股手续费收入占比与市场活跃度乘数
    net_fee = pd.to_numeric(
        panel_out["net_handling_chrg_comm_inc"], errors="coerce"
    )
    oper_rev = pd.to_numeric(panel_out["oper_rev"], errors="coerce")

    fee_ratio = net_fee / oper_rev.where(oper_rev > 0)
    factor = fee_ratio * panel_out["market_ratio"]

    # 非有限值转为缺失
    factor = factor.replace([float("inf"), float("-inf")], float("nan"))
    factor = factor.where(pd.notna(factor), float("nan"))

    panel_out["factor"] = factor
    result = panel_out[["date", "instrument", "factor"]].copy()
    result = result.drop_duplicates(subset=["date", "instrument"], keep="first")
    result = result.sort_values(["date", "instrument"]).reset_index(drop=True)

    return result
