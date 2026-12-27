# 逻辑构造；使用配套 Wind SQL 的输出。
# 假设/待确认：Wind索引不保证提供大财富相关手续费的细分科目，因此以手续费及佣金净收入占营业总收入的比例作为统一代理；若上游能提供更细分的大财富手续费，可保持公式结构替换分子口径。
# 假设/待确认：市场成交额使用全部A股日成交金额汇总作为资本市场活跃度的日频代理；原文还提到基金发行和指数收益，但本主定义只采用成交额，避免多代理混用。
# 假设/待确认：信用卡、担保承诺手续费与实体信贷需求的关系未单独入式，因缺少可观测的日频个股实体信贷需求敞口；本因子聚焦资本市场活跃度通过手续费收入占比产生的截面差异。
# 假设/待确认：财务字段按公告日对齐，不使用未来修订值回填；缺失不插值，不虚构覆盖。
# 假设/待确认：因子只覆盖同时具备银行利润表科目和当日全A市场成交额汇总的股票；不设置固定股票池或案例公司名单。

import pandas as pd


def compute_BankFeeIncomeMarketActivitySensitivity(df):
    """
    计算银行手续费收入结构对资本市场活跃度的敏感度因子。

    因子公式：
        (NET_FEE_INCOME / OPERATING_REVENUE)
        * (MARKET_TURNOVER / rolling_mean(MARKET_TURNOVER, 20))

    实现口径：
    1. 财务数据按证券、报告期选择观察日当时已公告的最新版本；
       同一报告期存在多次公告时，取公告日不晚于观察日的最新一次。
    2. 观察日已可得的最新报告期按“已披露报告期最大值”确定，
       避免较晚公告的旧报告期覆盖已披露的更新报告期。
    3. 全A成交额由 AShareEODPrices 按交易日汇总 s_dq_amount 得到；
       20 日移动平均只使用 2020-01-01 起传入交易日历中的交易日，
       min_periods=15，包含当前观察日，不使用未来数据。
    4. 仅输出 2020-01-01 起的交易日；缺失输入、历史窗口不足或分母为零时保留 NaN。
    """
    required_columns = {
        "AShareIncome": [
            "s_info_windcode",
            "ann_dt",
            "report_period",
            "statement_type",
            "opdate",
            "net_handling_chrg_comm_inc",
            "tot_oper_rev",
        ],
        "AShareEODPrices": [
            "s_info_windcode",
            "trade_dt",
            "s_dq_amount",
            "s_dq_tradestatus",
        ],
        "AShareCalendar": [
            "trade_days",
        ],
    }

    if not isinstance(df, dict):
        raise TypeError("df 必须是包含 Wind 原始表的字典。")

    for table, cols in required_columns.items():
        if table not in df:
            raise KeyError(f"缺少输入表：{table}")
        if not isinstance(df[table], pd.DataFrame):
            raise TypeError(f"输入表 {table} 必须是 pandas DataFrame。")
        missing_cols = [c for c in cols if c not in df[table].columns]
        if missing_cols:
            raise KeyError(f"输入表 {table} 缺少字段：{missing_cols}")

    start_date = pd.Timestamp("2020-01-01")

    def empty_result():
        return pd.DataFrame(
            {
                "date": pd.Series(dtype="datetime64[ns]"),
                "instrument": pd.Series(dtype="object"),
                "factor": pd.Series(dtype="float64"),
            }
        )

    # 独立工作表，避免修改传入数据。
    inc = df["AShareIncome"].copy()
    eod = df["AShareEODPrices"].copy()
    cal = df["AShareCalendar"].copy()

    # ----------------------------
    # 交易日历
    # ----------------------------
    cal["trade_days"] = pd.to_datetime(cal["trade_days"], errors="coerce")
    cal = cal.dropna(subset=["trade_days"])
    cal = cal[cal["trade_days"] >= start_date]

    trade_dates = (
        cal[["trade_days"]]
        .drop_duplicates()
        .rename(columns={"trade_days": "date"})
        .sort_values("date", kind="mergesort")
        .reset_index(drop=True)
    )
    if trade_dates.empty:
        return empty_result()

    # ----------------------------
    # 全A市场日成交额汇总及20日均值
    # ----------------------------
    eod["trade_dt"] = pd.to_datetime(eod["trade_dt"], errors="coerce")
    eod["s_dq_amount"] = pd.to_numeric(eod["s_dq_amount"], errors="coerce")
    eod = eod.dropna(subset=["trade_dt"])
    eod = eod[eod["trade_dt"] >= start_date]

    market_daily = (
        eod.groupby("trade_dt")["s_dq_amount"]
        .sum(min_count=1)
        .reset_index()
        .rename(columns={"trade_dt": "date", "s_dq_amount": "market_turnover"})
    )

    market = trade_dates.merge(market_daily, on="date", how="left")
    market = market.sort_values("date", kind="mergesort").reset_index(drop=True)

    market["market_turnover_mean20"] = (
        market["market_turnover"]
        .rolling(window=20, min_periods=15)
        .mean()
    )
    market["market_activity"] = (
        market["market_turnover"] / market["market_turnover_mean20"]
    )
    market["market_activity"] = market["market_activity"].replace(
        [float("inf"), float("-inf")], float("nan")
    )

    # ----------------------------
    # 财务数据清洗
    # ----------------------------
    inc = inc.dropna(subset=["s_info_windcode"])
    inc["s_info_windcode"] = inc["s_info_windcode"].astype(str)
    inc["ann_dt"] = pd.to_datetime(inc["ann_dt"], errors="coerce")
    inc["report_period"] = pd.to_datetime(inc["report_period"], errors="coerce")
    inc["net_handling_chrg_comm_inc"] = pd.to_numeric(
        inc["net_handling_chrg_comm_inc"], errors="coerce"
    )
    inc["tot_oper_rev"] = pd.to_numeric(inc["tot_oper_rev"], errors="coerce")

    inc = inc.dropna(subset=["s_info_windcode", "ann_dt", "report_period"])
    inc = inc[inc["ann_dt"] >= start_date]

    if inc.empty:
        return empty_result()

    # 同一证券、同一报告期、同一公告日可能有多条记录。
    # 这里以确定性排序后去重，不依赖原始查询返回顺序。
    inc = inc.sort_values(
        [
            "s_info_windcode",
            "report_period",
            "ann_dt",
            "net_handling_chrg_comm_inc",
            "tot_oper_rev",
        ],
        na_position="first",
        kind="mergesort",
    )
    inc_versions = inc.drop_duplicates(
        subset=["s_info_windcode", "report_period", "ann_dt"],
        keep="last",
    ).copy()

    # 只用至少存在过一版“手续费及佣金净收入”和“营业总收入”同时有效的证券。
    valid_mask = (
        inc_versions["net_handling_chrg_comm_inc"].notna()
        & inc_versions["tot_oper_rev"].notna()
    )
    valid_instruments = (
        inc_versions.loc[valid_mask, "s_info_windcode"]
        .drop_duplicates()
        .sort_values(kind="mergesort")
        .reset_index(drop=True)
    )
    if valid_instruments.empty:
        return empty_result()

    inc_versions = inc_versions[
        inc_versions["s_info_windcode"].isin(valid_instruments)
    ].copy()

    # 每个证券最早出现财报公告的日期，用于确定日频输出起点。
    first_any = (
        inc_versions.groupby("s_info_windcode", as_index=False)["ann_dt"]
        .min()
        .rename(columns={"s_info_windcode": "instrument", "ann_dt": "first_event_date"})
    )

    # 每个证券、每个报告期的首次可得公告日。
    first_avail = (
        inc_versions.groupby(["s_info_windcode", "report_period"], as_index=False)[
            "ann_dt"
        ]
        .min()
        .rename(
            columns={
                "s_info_windcode": "instrument",
                "ann_dt": "avail_date",
            }
        )
    )

    # 对任一观察日，选择当时已首次可得的最大报告期。
    # 用按公告日排序后的累计最大 report_period 处理“旧报告期晚公告”的情况。
    report_avail = first_avail.copy()
    report_avail = report_avail.sort_values(
        ["instrument", "avail_date", "report_period"],
        kind="mergesort",
    )
    report_avail["_rp_int"] = report_avail["report_period"].astype("int64")
    report_avail["_selected_rp_int"] = (
        report_avail.groupby("instrument", sort=False)["_rp_int"].cummax()
    )
    report_avail["selected_report_period"] = pd.to_datetime(
        report_avail["_selected_rp_int"]
    )

    # 同一证券、同一公告日只保留累计最大报告期结果。
    report_avail = report_avail.drop_duplicates(
        subset=["instrument", "avail_date"],
        keep="last",
    )[
        ["instrument", "avail_date", "selected_report_period"]
    ].copy()

    # ----------------------------
    # 构建证券-交易日面板
    # ----------------------------
    panel = trade_dates.merge(first_any, how="cross")
    panel = panel[panel["date"] >= panel["first_event_date"]][
        ["date", "instrument"]
    ].copy()

    if panel.empty:
        return empty_result()

    # 第一步：按观察日确定当时已披露的最大报告期。
    panel = pd.merge_asof(
        panel.sort_values(["date", "instrument"], kind="mergesort"),
        report_avail.sort_values(
            ["avail_date", "instrument", "selected_report_period"],
            kind="mergesort",
        ),
        left_on="date",
        right_on="avail_date",
        by="instrument",
        direction="backward",
    )
    panel = panel.drop(columns=["avail_date"])

    # 第二步：在已选报告期下，按观察日取该报告期当时可得的最新公告版本。
    versions = inc_versions.rename(
        columns={
            "s_info_windcode": "instrument",
            "ann_dt": "avail_date",
            "net_handling_chrg_comm_inc": "net_fee_income",
            "tot_oper_rev": "operating_revenue",
        }
    )[
        [
            "instrument",
            "report_period",
            "avail_date",
            "net_fee_income",
            "operating_revenue",
        ]
    ].copy()

    panel = panel.rename(columns={"selected_report_period": "report_period"})

    panel = pd.merge_asof(
        panel.sort_values(
            ["date", "instrument", "report_period"], kind="mergesort"
        ),
        versions.sort_values(
            ["avail_date", "instrument", "report_period"], kind="mergesort"
        ),
        left_on="date",
        right_on="avail_date",
        by=["instrument", "report_period"],
        direction="backward",
    )
    panel = panel.drop(columns=["avail_date"])

    # 左连接市场活跃度，保留证券行；市场数据缺失时因子为 NaN。
    panel = panel.merge(
        market[["date", "market_activity"]],
        on="date",
        how="left",
    )

    # ----------------------------
    # 因子计算
    # ----------------------------
    fee_ratio = (
        panel["net_fee_income"] / panel["operating_revenue"]
    )
    fee_ratio = fee_ratio.replace(
        [float("inf"), float("-inf")], float("nan")
    )

    factor = fee_ratio * panel["market_activity"]
    factor = factor.replace(
        [float("inf"), float("-inf")], float("nan")
    )

    panel["factor"] = factor

    out = panel[["date", "instrument", "factor"]].copy()
    out = out.drop_duplicates(subset=["date", "instrument"], keep="last")
    out = out.sort_values(["date", "instrument"], kind="mergesort").reset_index(
        drop=True
    )

    return out
