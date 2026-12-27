# 逻辑构造；使用配套 Wind SQL 的输出。
# 假设/待确认：以全A股日成交金额汇总作为沪深股基成交额的代理；若Wind无全市场汇总字段，则按A股日行情成交金额加总。
# 假设/待确认：经纪业务收入使用利润表或财务指标中可得口径；若仅披露手续费及佣金收入，则以其作为经纪收入代理。
# 假设/待确认：财务数据按公告日实际可得版本对齐，不使用全样本最新修正值回填；缺失不填充。

import pandas as pd


def compute_BrokerageTurnoverSensitivity(df):
    """
    计算经纪业务收入敞口对市场交投活跃度的日频敏感度因子。

    因子公式：
        (MARKET_TURNOVER / TS_MEAN(MARKET_TURNOVER, 252, 60) - 1)
        * (BROKERAGE_REVENUE / REVENUE)

    其中：
    - MARKET_TURNOVER 为全 A 股日度成交金额汇总（亿元），按交易日历对齐；
    - TS_MEAN 为 252 个交易日滚动均值，min_periods=60，不分组、不滞后；
    - BROKERAGE_REVENUE 使用手续费及佣金收入，REVENUE 使用营业收入；
    - 财务数据按实际公告日（缺失时用公告日）向后对齐，未公告时沿用最近可得值；
    - 仅输出 2020-01-01 起的 A 股交易日，每个交易日和证券最多一行。
    """
    required_columns = {
        "AShareEODPrices": ["s_info_windcode", "trade_dt", "s_dq_amount"],
        "AShareIncome": [
            "s_info_windcode",
            "report_period",
            "ann_dt",
            "actual_ann_dt",
            "statement_type",
            "handling_chrg_comm_inc",
            "oper_rev",
        ],
        "AShareCalendar": ["trade_days"],
    }

    if not isinstance(df, dict):
        raise ValueError("df 必须是包含 Wind 原始表的字典。")

    for table, cols in required_columns.items():
        if table not in df:
            raise ValueError(f"缺少输入表：{table}")
        missing = [c for c in cols if c not in df[table].columns]
        if missing:
            raise ValueError(f"表 {table} 缺少列：{missing}")

    empty_result = pd.DataFrame(
        {
            "date": pd.Series(dtype="datetime64[ns]"),
            "instrument": pd.Series(dtype="object"),
            "factor": pd.Series(dtype="float64"),
        }
    )

    # 独立工作表，避免修改传入数据。
    eod = df["AShareEODPrices"].copy()
    income = df["AShareIncome"].copy()
    calendar = df["AShareCalendar"].copy()

    # 日期与数值类型转换。
    eod["trade_dt"] = pd.to_datetime(eod["trade_dt"], errors="coerce").dt.normalize()
    eod["s_dq_amount"] = pd.to_numeric(eod["s_dq_amount"], errors="coerce")
    eod = eod.dropna(subset=["trade_dt", "s_info_windcode"])
    eod = eod[eod["trade_dt"] >= pd.Timestamp("2020-01-01")]

    calendar["trade_days"] = pd.to_datetime(
        calendar["trade_days"], errors="coerce"
    ).dt.normalize()
    calendar = calendar.dropna(subset=["trade_days"])
    calendar = calendar[calendar["trade_days"] >= pd.Timestamp("2020-01-01")]

    if eod.empty or calendar.empty:
        return empty_result

    max_date = eod["trade_dt"].max()
    if pd.isna(max_date):
        return empty_result

    trade_days = (
        calendar.loc[calendar["trade_days"] <= max_date, "trade_days"]
        .drop_duplicates()
        .sort_values()
        .reset_index(drop=True)
    )
    if trade_days.empty:
        return empty_result

    eod = eod[eod["trade_dt"].isin(trade_days)].copy()
    if eod.empty:
        return empty_result

    # 全 A 股日度成交金额汇总，单位由元转为亿元。
    market = (
        eod.groupby("trade_dt", as_index=False)["s_dq_amount"]
        .sum(min_count=1)
        .rename(columns={"trade_dt": "date"})
    )
    market["MARKET_TURNOVER"] = market["s_dq_amount"] / 1e8

    # 按交易日历保留每个交易日，缺失日不填充。
    market = (
        market.set_index("date")
        .reindex(pd.Index(trade_days))
        .rename_axis("date")
        .reset_index()
    )

    # TS_MEAN：252 个交易日滚动均值，min_periods=60，不分组、不滞后。
    market["TS_MEAN"] = market["MARKET_TURNOVER"].rolling(
        window=252, min_periods=60
    ).mean()
    market["market_dev"] = market["MARKET_TURNOVER"] / market["TS_MEAN"] - 1
    market["market_dev"] = market["market_dev"].replace(
        [float("inf"), float("-inf")], float("nan")
    )

    # 财务数据：实际公告日优先，缺失时使用公告日。
    income["report_period"] = pd.to_datetime(
        income["report_period"], errors="coerce"
    ).dt.normalize()
    income["ann_dt"] = pd.to_datetime(
        income["ann_dt"], errors="coerce"
    ).dt.normalize()
    income["actual_ann_dt"] = pd.to_datetime(
        income["actual_ann_dt"], errors="coerce"
    ).dt.normalize()
    income["avail_date"] = income["actual_ann_dt"].fillna(income["ann_dt"])
    income["handling_chrg_comm_inc"] = pd.to_numeric(
        income["handling_chrg_comm_inc"], errors="coerce"
    )
    income["oper_rev"] = pd.to_numeric(income["oper_rev"], errors="coerce")

    income = income.dropna(subset=["s_info_windcode", "report_period", "avail_date"])
    income = income[income["avail_date"] >= pd.Timestamp("2020-01-01")].copy()

    if income.empty:
        events = pd.DataFrame(columns=["avail_date", "instrument", "ratio"])
    else:
        # 同一证券、同一报告期、同一报表口径内计算经纪收入占营业收入比重。
        income["ratio"] = income["handling_chrg_comm_inc"] / income[
            "oper_rev"
        ].replace(0, float("nan"))
        income["ratio"] = income["ratio"].replace(
            [float("inf"), float("-inf")], float("nan")
        )

        # 同一公告日若披露多个报告期，选择最新报告期。
        income["max_report_period"] = income.groupby(
            ["s_info_windcode", "avail_date"]
        )["report_period"].transform("max")
        latest = income[
            income["report_period"] == income["max_report_period"]
        ].copy()

        # 同一公告日、同一最新报告期若存在多个不同报表口径，无法确定统一口径，按缺失处理。
        def _pick_ratio(s):
            vals = s.dropna().unique()
            if len(vals) == 1:
                return vals[0]
            return float("nan")

        events = (
            latest.groupby(["s_info_windcode", "avail_date"], as_index=False)
            .agg(ratio=("ratio", _pick_ratio))
            .rename(columns={"s_info_windcode": "instrument"})
        )
        events = (
            events[["avail_date", "instrument", "ratio"]]
            .sort_values(["avail_date", "instrument"])
            .reset_index(drop=True)
        )

    # 个股日频观察面板：以当时可得的 A 股日行情证券和交易日确定范围。
    panel = (
        eod[["trade_dt", "s_info_windcode"]]
        .drop_duplicates()
        .rename(columns={"trade_dt": "date", "s_info_windcode": "instrument"})
        .sort_values(["date", "instrument"])
        .reset_index(drop=True)
    )

    panel = panel.merge(market[["date", "market_dev"]], on="date", how="left")

    if events.empty:
        panel["ratio"] = float("nan")
    else:
        panel = pd.merge_asof(
            panel.sort_values(["date", "instrument"]),
            events.sort_values(["avail_date", "instrument"]),
            left_on="date",
            right_on="avail_date",
            by="instrument",
            direction="backward",
        )

    panel["factor"] = panel["market_dev"] * panel["ratio"]
    panel["factor"] = panel["factor"].replace(
        [float("inf"), float("-inf")], float("nan")
    )

    result = panel[["date", "instrument", "factor"]].copy()
    result = result.sort_values(["date", "instrument"]).reset_index(drop=True)
    return result
