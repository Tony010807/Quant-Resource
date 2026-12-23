# 逻辑构造；使用配套 Wind SQL 的输出。
# 假设/待确认：煤炭业务分部收入来自 AShareSalesSegment，若公司未披露煤炭分部则无法纳入。
# 假设/待确认：总营业收入来自 AShareIncome，按公告日对齐，避免使用未来信息。
# 假设/待确认：行业分类来自 AShareSWIndustriesClass，用于计算等权行业日收益率。
# 假设/待确认：煤炭行业日收益率被假设为煤价支撑冲击的市场代理，能反映市场对安监驱动供给收缩的定价；若该假设不成立，因子失效。
# 假设/待确认：原计划使用的停产产能和区域产量占比字段在 Wind 目录中不可得，故改用煤炭收入占比和行业收益率实现同一经济机制。
# 假设/待确认：非煤炭业务收入占比高的公司信号值较低，符合其较低煤价暴露。

import pandas as pd


def compute_SafetySupplyEventExposure(df):
    """
    计算 SafetySupplyEventExposure 因子。

    因子定义：
        (COAL_SEGMENT_REVENUE / TOTAL_OPERATING_REVENUE)
        * INDUSTRY_MEAN_RETURN(STOCK_DAILY_RETURN, INDUSTRY_CLASSIFICATION)

    实现口径：
    - 煤炭分部收入来自 AShareSalesSegment，仅使用年报/半年报报告期；
    - 总营业收入来自 AShareIncome，选择 Wind 合并报表口径 statement_type = 408001000；
    - 煤炭收入占比以同一证券、同一报告期、同一会计口径计算，并按公告日确定可得时间；
    - 个股日收益率来自 AShareEODPrices，Wind 百分比字段转换为小数；
    - 申万行业分类来自 AShareSWIndustriesClass，按 entry_dt/remove_dt 构建有效区间；
    - 行业日收益率按申万行业对当日有效个股收益率做等权平均，窗口 1 日，不滞后；
    - 最终输出 2020-01-01 起的 A 股交易日频面板，保留缺失值为 NaN。

    返回列：
        date, instrument, factor
    """
    required_columns = {
        "AShareSalesSegment": [
            "s_info_windcode",
            "report_period",
            "s_segment_item",
            "s_segment_sales",
        ],
        "AShareIncome": [
            "s_info_windcode",
            "report_period",
            "ann_dt",
            "tot_oper_rev",
            "statement_type",
        ],
        "AShareEODPrices": [
            "s_info_windcode",
            "trade_dt",
            "s_dq_pctchange",
        ],
        "AShareSWIndustriesClass": [
            "s_info_windcode",
            "sw_ind_code",
            "entry_dt",
            "remove_dt",
            "cur_sign",
        ],
        "AShareCalendar": [
            "trade_days",
        ],
    }

    if not isinstance(df, dict):
        raise ValueError("df 必须是表名到 DataFrame 的字典")

    for table, cols in required_columns.items():
        if table not in df:
            raise ValueError(f"缺少输入表: {table}")
        if not isinstance(df[table], pd.DataFrame):
            raise ValueError(f"输入表 {table} 必须是 DataFrame")
        missing_cols = [c for c in cols if c not in df[table].columns]
        if missing_cols:
            raise ValueError(f"表 {table} 缺少列: {missing_cols}")

    def _parse_date_series(s):
        """兼容 Wind 常见 YYYYMMDD 整数日期、字符串日期和 datetime。"""
        if pd.api.types.is_numeric_dtype(s):
            s2 = s.round().astype("Int64").astype("string")
        else:
            s2 = s
        return pd.to_datetime(s2, errors="coerce")

    start_date = pd.Timestamp("2020-01-01")
    empty_result = pd.DataFrame(columns=["date", "instrument", "factor"])

    # 独立工作表，避免修改传入数据
    cal = df["AShareCalendar"].copy()
    prices = df["AShareEODPrices"].copy()
    industry = df["AShareSWIndustriesClass"].copy()
    sales = df["AShareSalesSegment"].copy()
    income = df["AShareIncome"].copy()

    # 严格使用传入的 A 股交易日历，并仅保留 2020-01-01 之后
    cal["trade_days"] = _parse_date_series(cal["trade_days"])
    trade_days = cal["trade_days"].dropna().drop_duplicates().sort_values()
    trade_days = trade_days[trade_days >= start_date].reset_index(drop=True)
    if trade_days.empty:
        return empty_result
    trade_days_set = set(trade_days.tolist())

    # 日行情：构建日频证券范围
    prices["trade_dt"] = _parse_date_series(prices["trade_dt"])
    prices["instrument"] = prices["s_info_windcode"].astype("string").str.strip()
    prices = prices.dropna(subset=["trade_dt", "instrument"]).copy()
    prices = prices[prices["trade_dt"] >= start_date]
    prices = prices[prices["trade_dt"].isin(trade_days_set)].copy()

    # Wind 涨跌幅字段为百分数，转为小数收益率
    prices["stock_return"] = pd.to_numeric(
        prices["s_dq_pctchange"], errors="coerce"
    ) / 100.0
    prices["stock_return"] = prices["stock_return"].replace(
        [float("inf"), float("-inf")], float("nan")
    )
    prices["date"] = prices["trade_dt"]
    prices = prices[["date", "instrument", "stock_return"]].copy()
    prices = prices.sort_values(["date", "instrument"]).drop_duplicates(
        ["date", "instrument"], keep="last"
    )
    prices = prices.reset_index(drop=True)
    if prices.empty:
        return empty_result

    # 申万行业分类：按 entry_dt 前向匹配，再用 remove_dt 判断区间是否仍然有效
    industry["entry_dt"] = _parse_date_series(industry["entry_dt"])
    industry["remove_dt"] = _parse_date_series(industry["remove_dt"])
    industry["instrument"] = industry["s_info_windcode"].astype("string").str.strip()
    industry["sw_ind_code"] = industry["sw_ind_code"].astype("string").str.strip()

    industry_events = industry.dropna(
        subset=["entry_dt", "instrument", "sw_ind_code"]
    ).copy()
    industry_events = industry_events[
        ["entry_dt", "instrument", "sw_ind_code", "remove_dt"]
    ].copy()
    industry_events = industry_events.sort_values(
        ["entry_dt", "instrument", "sw_ind_code"]
    )
    industry_events = industry_events.drop_duplicates(
        ["entry_dt", "instrument"], keep="last"
    )
    industry_events = industry_events.reset_index(drop=True)

    if industry_events.empty:
        panel = prices.copy()
        panel["sw_ind_code"] = pd.NA
        panel["remove_dt"] = pd.NaT
    else:
        panel = pd.merge_asof(
            prices.sort_values(["date", "instrument"]),
            industry_events.sort_values(["entry_dt", "instrument"]),
            left_on="date",
            right_on="entry_dt",
            by="instrument",
            direction="backward",
            how="left",
        )
        valid_ind = panel["remove_dt"].isna() | (
            panel["date"] < panel["remove_dt"]
        )
        panel.loc[~valid_ind, "sw_ind_code"] = pd.NA

    # 行业等权平均日收益率：窗口 1 日，min_periods=1，不滞后
    ret_valid = panel.dropna(subset=["sw_ind_code", "stock_return"]).copy()
    if ret_valid.empty:
        industry_mean = pd.DataFrame(
            columns=["date", "sw_ind_code", "industry_mean_return"]
        )
    else:
        industry_mean = ret_valid.groupby(
            ["date", "sw_ind_code"], as_index=False
        )["stock_return"].mean()
        industry_mean = industry_mean.rename(
            columns={"stock_return": "industry_mean_return"}
        )

    panel = panel.merge(
        industry_mean, on=["date", "sw_ind_code"], how="left"
    )

    # 煤炭分部收入：仅使用年报/半年报报告期，且识别煤炭业务分部
    sales["report_period"] = _parse_date_series(sales["report_period"])
    sales["instrument"] = sales["s_info_windcode"].astype("string").str.strip()
    sales["segment_revenue_num"] = pd.to_numeric(
        sales["s_segment_sales"], errors="coerce"
    )
    sales = sales.dropna(subset=["report_period", "instrument"]).copy()
    sales = sales[sales["report_period"] >= start_date].copy()

    segment_item = sales["s_segment_item"].astype("string")
    coal_mask = (
        segment_item.str.contains("煤炭", na=False, regex=False)
        | segment_item.str.strip().eq("煤").fillna(False)
    )
    coal = sales[coal_mask].copy()

    # 煤炭分部收入限定为报告期 6/30 或 12/31 的低频披露
    if coal.empty:
        coal = coal.copy()
        coal["report_period"] = pd.to_datetime([], errors="coerce")
    is_coal_half_year = (
        ((coal["report_period"].dt.month == 6) & (coal["report_period"].dt.day == 30))
        | ((coal["report_period"].dt.month == 12) & (coal["report_period"].dt.day == 31))
    )
    coal = coal[is_coal_half_year].copy()

    if coal.empty:
        coal_agg = pd.DataFrame(
            columns=["instrument", "report_period", "coal_segment_revenue"]
        )
    else:
        coal_agg = coal.groupby(
            ["instrument", "report_period"], as_index=False
        )["segment_revenue_num"].sum(min_count=1)
        coal_agg = coal_agg.rename(
            columns={"segment_revenue_num": "coal_segment_revenue"}
        )

    # 总营业收入：选择 Wind 合并报表口径 statement_type = 408001000
    income["report_period"] = _parse_date_series(income["report_period"])
    income["ann_dt"] = _parse_date_series(income["ann_dt"])
    income["instrument"] = income["s_info_windcode"].astype("string").str.strip()
    income["total_operating_revenue"] = pd.to_numeric(
        income["tot_oper_rev"], errors="coerce"
    )

    # 兼容 statement_type 以字符串或浮点数值给出
    income["statement_type_norm"] = (
        income["statement_type"]
        .astype("string")
        .str.strip()
        .str.replace(r"\.0+$", "", regex=True)
    )
    income = income[
        income["statement_type_norm"].eq("408001000")
    ].copy()

    income = income.dropna(
        subset=["report_period", "ann_dt", "instrument"]
    ).copy()
    income = income[income["ann_dt"] >= start_date].copy()

    if income.empty:
        events = pd.DataFrame(
            columns=["avail_date", "instrument", "coal_ratio"]
        )
    else:
        # 同一证券、报告期、公告日下若同口径仍有多个不同总营收值，说明口径无法唯一确定，按缺失处理。
        inc_agg = income.groupby(
            ["instrument", "report_period", "ann_dt"], as_index=False
        ).agg(
            total_operating_revenue=("total_operating_revenue", "first"),
            n_values=("total_operating_revenue", "nunique"),
        )
        inc_agg.loc[
            inc_agg["n_values"] > 1, "total_operating_revenue"
        ] = float("nan")
        inc_agg = inc_agg.drop(columns=["n_values"])

        # 煤炭分部收入为低频年报/半年报，比值仅在半年报/年报报告期更新。
        rep = inc_agg["report_period"]
        is_income_half_year = (
            ((rep.dt.month == 6) & (rep.dt.day == 30))
            | ((rep.dt.month == 12) & (rep.dt.day == 31))
        )
        inc_period = inc_agg[is_income_half_year].copy()

        # 左连接煤炭分部收入：已公告半年报/年报但未披露煤炭分部时，保留 NaN 并覆盖旧值。
        events = inc_period.merge(
            coal_agg, on=["instrument", "report_period"], how="left"
        )
        events["avail_date"] = events["ann_dt"]

        denominator = pd.to_numeric(
            events["total_operating_revenue"], errors="coerce"
        )
        numerator = pd.to_numeric(
            events["coal_segment_revenue"], errors="coerce"
        )
        ratio = numerator / denominator
        ratio = ratio.where(denominator != 0, float("nan"))
        ratio = ratio.replace([float("inf"), float("-inf")], float("nan"))
        events["coal_ratio"] = ratio

        events = events.dropna(subset=["avail_date", "instrument"]).copy()
        # 同一公告日若存在多个报告期版本，显式选择报告期较新的一个。
        events = events.sort_values(
            ["avail_date", "instrument", "report_period"]
        )
        events = events.drop_duplicates(
            ["avail_date", "instrument"], keep="last"
        )

    # 将最近已公告的煤炭收入占比按公告日对齐到日频面板
    panel = panel.sort_values(["date", "instrument"]).reset_index(drop=True)
    if events.empty:
        panel["coal_ratio"] = float("nan")
    else:
        events_attach = events[
            ["avail_date", "instrument", "coal_ratio"]
        ].sort_values(["avail_date", "instrument"])
        panel = pd.merge_asof(
            panel.sort_values(["date", "instrument"]),
            events_attach,
            left_on="date",
            right_on="avail_date",
            by="instrument",
            direction="backward",
            how="left",
        )

    # 最终因子：个股煤炭收入占比 * 所属行业当日等权平均收益率
    panel["factor"] = (
        pd.to_numeric(panel["coal_ratio"], errors="coerce")
        * pd.to_numeric(panel["industry_mean_return"], errors="coerce")
    )
    panel["factor"] = pd.to_numeric(panel["factor"], errors="coerce").replace(
        [float("inf"), float("-inf")], float("nan")
    )

    out = panel[["date", "instrument", "factor"]].copy()
    out = out.drop_duplicates(["date", "instrument"], keep="last")
    out = out.sort_values(["date", "instrument"]).reset_index(drop=True)
    return out
