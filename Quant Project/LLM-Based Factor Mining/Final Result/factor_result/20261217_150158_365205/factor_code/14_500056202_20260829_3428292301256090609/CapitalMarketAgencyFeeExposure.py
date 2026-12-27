# 逻辑构造；使用配套 Wind SQL 的输出。
# 假设/待确认：代理业务收入子项在可用Wind字段中不可得，故以净手续费及佣金收入占营业收入比重作为费用型业务敞口代理；该代理无法区分代理、理财、托管、银行卡等手续费构成，若代理业务占比与净手续费占比背离，则敞口度量存在误差。
# 假设/待确认：净手续费及佣金收入与营业收入必须取同一报告期、同一公告可得版本，避免累计口径错配；若上游只能提供不同报告期数据，则该股当日缺失。
# 假设/待确认：市场成交额为A股全市场日成交额，由日行情成交额按交易日汇总；不设固定股票池，所有具备所需数据的股票按同一规则计算。
# 假设/待确认：20日和252日滚动均值要求完整窗口历史，任一窗口不足则因子缺失，不做插值或回填。
# 假设/待确认：该因子衡量手续费型业务对资本市场活跃度的敏感度，不等同于纯代理业务收入弹性；原文中的代理业务增长是机制证据，不是公司专属参数。

import pandas as pd


def compute_CapitalMarketAgencyFeeExposure(df):
    """
    计算 CapitalMarketAgencyFeeExposure 因子。

    因子公式：
        NET_FEE_COMMISSION_INCOME / OPERATING_REVENUE
        * (ROLLING_MEAN(MARKET_TURNOVER, 20) / ROLLING_MEAN(MARKET_TURNOVER, 252))

    口径说明：
    - MARKET_TURNOVER 为 A 股全市场日成交额，由 AShareEODPrices.s_dq_amount 按交易日汇总。
    - 市场成交额 20 日与 252 日滚动均值均要求完整窗口，窗口内缺失不插补。
    - 财务数据使用 Wind 利润表合并报表累计口径（statement_type=408001000）。
    - 财务数据按 ann_dt 作为公告可得日对齐，不使用 actual_ann_dt 回退，避免未来信息。
    - 每个观察日取已公告的最新报告期，并在该报告期内取截至观察日的最新版本。
    - 仅输出 2020-01-01 起的 A 股交易日；窗口或报告期不足时保留 NaN。
    """
    required_columns = {
        "AShareIncome": [
            "s_info_windcode",
            "report_period",
            "ann_dt",
            "actual_ann_dt",
            "statement_type",
            "opdate",
            "net_handling_chrg_comm_inc",
            "oper_rev",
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

    # 检查输入表与字段是否齐备
    for table_name, columns in required_columns.items():
        if table_name not in df:
            raise KeyError(f"缺少输入表: {table_name}")
        missing_cols = [col for col in columns if col not in df[table_name].columns]
        if missing_cols:
            raise KeyError(f"表 {table_name} 缺少字段: {missing_cols}")

    def _to_datetime_safe(series):
        """将 YYYYMMDD、日期字符串或数值日期安全转换为 datetime。"""
        s = series.astype("string").str.strip()
        s = s.str.replace(r"\.0$", "", regex=True)

        # 先按常见的 YYYYMMDD 格式解析
        dt = pd.to_datetime(s, format="%Y%m%d", errors="coerce")

        # 对非 YYYYMMDD 格式再尝试通用解析
        mask = dt.isna() & s.notna() & (s != "")
        if mask.any():
            dt2 = pd.to_datetime(s.where(mask), errors="coerce")
            dt = dt.mask(mask, dt2)
        return dt

    def _to_code_safe(series):
        """将枚举代码列统一为去空格、去浮点尾缀的字符串。"""
        s = series.astype("string").str.strip()
        s = s.str.replace(r"\.0$", "", regex=True)
        return s

    def _finite_to_nan(series):
        """将正负无穷转为 NaN，保留原有 NaN。"""
        s = pd.to_numeric(series, errors="coerce").astype("float64")
        s = s.where(s != float("inf"), float("nan"))
        s = s.where(s != float("-inf"), float("nan"))
        return s

    empty_result = pd.DataFrame(columns=["date", "instrument", "factor"])

    # 交易日历：仅保留 2020-01-01 起的 A 股交易日
    calendar = df["AShareCalendar"][["trade_days"]].copy()
    calendar["date"] = _to_datetime_safe(calendar["trade_days"])
    calendar = (
        calendar.dropna(subset=["date"])
        .drop_duplicates(subset=["date"])
        .sort_values("date")
        .reset_index(drop=True)
    )
    obs_days = (
        calendar.loc[calendar["date"] >= pd.Timestamp("2020-01-01"), ["date"]]
        .drop_duplicates()
        .sort_values("date")
        .reset_index(drop=True)
    )
    if obs_days.empty:
        return empty_result

    max_obs_date = obs_days["date"].max()

    # A 股日行情：确定证券范围并汇总全市场日成交额
    eod = df["AShareEODPrices"].copy()
    eod["instrument"] = eod["s_info_windcode"].astype("string").str.strip()
    eod["date"] = _to_datetime_safe(eod["trade_dt"])
    eod["amount"] = pd.to_numeric(eod["s_dq_amount"], errors="coerce")
    eod = eod.dropna(subset=["instrument", "date"])
    eod = eod.loc[eod["date"].isin(obs_days["date"])].copy()
    if eod.empty:
        return empty_result

    # 同一证券同一交易日只保留一条日行情记录，避免重复汇总
    eod = (
        eod.groupby(["instrument", "date"], as_index=False)["amount"]
        .sum(min_count=1)
        .sort_values(["date", "instrument"])
        .reset_index(drop=True)
    )

    # 全市场日成交额：按交易日汇总，缺失交易日不插补
    market = (
        eod.groupby("date", as_index=False)["amount"]
        .sum(min_count=1)
        .rename(columns={"amount": "MARKET_TURNOVER"})
    )
    market = obs_days.merge(market, on="date", how="left")
    market = market.sort_values("date").reset_index(drop=True)

    # 20 日与 252 日滚动均值，要求完整窗口
    market["m20"] = market["MARKET_TURNOVER"].rolling(window=20, min_periods=20).mean()
    market["m252"] = market["MARKET_TURNOVER"].rolling(window=252, min_periods=252).mean()
    market["market_active"] = market["m20"] / market["m252"]
    market.loc[market["m252"] == 0, "market_active"] = float("nan")
    market["market_active"] = _finite_to_nan(market["market_active"])

    # 证券范围：以 2020 年后实际有 A 股日行情的证券为准，并在其首末出现日之间补齐交易日
    inst_span = eod.groupby("instrument", as_index=False)["date"].agg(
        first_date="min", last_date="max"
    )
    panel = inst_span.merge(obs_days, how="cross")
    panel = panel.loc[
        (panel["date"] >= panel["first_date"]) & (panel["date"] <= panel["last_date"]),
        ["date", "instrument"],
    ]
    panel = (
        panel.drop_duplicates(subset=["date", "instrument"])
        .sort_values(["date", "instrument"])
        .reset_index(drop=True)
    )
    if panel.empty:
        return empty_result

    # 财务数据：只保留合并报表累计口径（Wind 利润表 statement_type=408001000）
    fin = df["AShareIncome"].copy()
    fin["instrument"] = fin["s_info_windcode"].astype("string").str.strip()
    fin["report_period"] = _to_datetime_safe(fin["report_period"])
    fin["ann_dt"] = _to_datetime_safe(fin["ann_dt"])
    fin["avail_date"] = fin["ann_dt"]
    fin["_statement_type"] = _to_code_safe(fin["statement_type"])
    fin["net_fee"] = pd.to_numeric(fin["net_handling_chrg_comm_inc"], errors="coerce")
    fin["oper_rev"] = pd.to_numeric(fin["oper_rev"], errors="coerce")
    fin["opdate_dt"] = _to_datetime_safe(fin["opdate"])

    fin = fin.loc[fin["_statement_type"] == "408001000"].copy()
    fin = fin.dropna(subset=["instrument", "report_period", "avail_date"])
    fin = fin.loc[fin["avail_date"] >= pd.Timestamp("2020-01-01")].copy()
    fin = fin.loc[fin["avail_date"] <= max_obs_date].copy()

    if fin.empty:
        period_first = pd.DataFrame(
            columns=["instrument", "avail_date", "latest_report_period"]
        )
        fin_ver = pd.DataFrame(
            columns=[
                "instrument",
                "latest_report_period",
                "avail_date",
                "net_fee",
                "oper_rev",
            ]
        )
    else:
        # 同一证券、同一报告期、同一公告日若存在不同数值，版本无法唯一确定，按缺失处理
        fin["_pair"] = fin["net_fee"].astype(str) + "|" + fin["oper_rev"].astype(str)
        pair_nunique = fin.groupby(
            ["instrument", "report_period", "avail_date"], dropna=False
        )["_pair"].transform("nunique")
        ambiguous = pair_nunique > 1
        fin.loc[ambiguous, ["net_fee", "oper_rev"]] = float("nan")

        # 同一证券、同一报告期、同一公告日保留一条记录；按确定性字段排序，避免依赖查询顺序
        fin = fin.sort_values(
            ["instrument", "report_period", "avail_date", "opdate_dt"],
            kind="stable",
            na_position="first",
        )
        fin = fin.drop_duplicates(
            subset=["instrument", "report_period", "avail_date"], keep="last"
        ).copy()

        # 每个报告期首次可得日，并计算截至每个首次可得日已公告的最新报告期
        period_first = fin.groupby(
            ["instrument", "report_period"], as_index=False
        )["avail_date"].min()
        period_first = period_first.sort_values(
            ["instrument", "avail_date", "report_period"], kind="stable"
        )
        period_first["latest_report_period"] = period_first.groupby("instrument")[
            "report_period"
        ].cummax()
        period_first = period_first.groupby(
            ["instrument", "avail_date"], as_index=False
        )["latest_report_period"].max()
        period_first = period_first.sort_values(
            ["avail_date", "instrument"], kind="stable"
        ).reset_index(drop=True)

        # 财务版本表：用于按最新报告期和公告可得日取最新版本
        fin_ver = fin[
            ["instrument", "report_period", "avail_date", "net_fee", "oper_rev"]
        ].rename(columns={"report_period": "latest_report_period"})
        fin_ver = fin_ver.sort_values(
            ["avail_date", "instrument", "latest_report_period"], kind="stable"
        ).reset_index(drop=True)

    # 第一步：对每个证券-交易日，确定截至该日已公告的最新报告期
    panel = panel.sort_values(["date", "instrument"], kind="stable").reset_index(drop=True)
    if period_first.empty:
        panel["latest_report_period"] = pd.NaT
    else:
        panel = pd.merge_asof(
            panel.sort_values(["date", "instrument"], kind="stable"),
            period_first.sort_values("avail_date", kind="stable"),
            left_on="date",
            right_on="avail_date",
            by="instrument",
            direction="backward",
            allow_exact_matches=True,
        )
        panel = panel.drop(columns=["avail_date"], errors="ignore")

    # 第二步：在最新报告期内，取截至观察日已公告的最新财务版本
    panel_with = panel.loc[panel["latest_report_period"].notna()].copy()
    panel_without = panel.loc[panel["latest_report_period"].isna()].copy()

    if panel_with.empty or fin_ver.empty:
        panel_with["net_fee"] = float("nan")
        panel_with["oper_rev"] = float("nan")
        merged_with = panel_with
    else:
        merged_with = pd.merge_asof(
            panel_with.sort_values(
                ["date", "instrument", "latest_report_period"], kind="stable"
            ),
            fin_ver.sort_values("avail_date", kind="stable"),
            left_on="date",
            right_on="avail_date",
            by=["instrument", "latest_report_period"],
            direction="backward",
            allow_exact_matches=True,
        )
        merged_with = merged_with.drop(columns=["avail_date"], errors="ignore")

    panel_without["net_fee"] = float("nan")
    panel_without["oper_rev"] = float("nan")

    all_panel = pd.concat(
        [merged_with, panel_without], ignore_index=True, sort=False
    )

    # 财务比率：营业收入缺失、为零或负值时因子缺失
    all_panel["net_fee"] = pd.to_numeric(all_panel["net_fee"], errors="coerce")
    all_panel["oper_rev"] = pd.to_numeric(all_panel["oper_rev"], errors="coerce")
    all_panel["factor_ratio"] = all_panel["net_fee"] / all_panel["oper_rev"]
    all_panel.loc[
        all_panel["oper_rev"].isna() | (all_panel["oper_rev"] <= 0), "factor_ratio"
    ] = float("nan")
    all_panel["factor_ratio"] = _finite_to_nan(all_panel["factor_ratio"])

    # 乘以市场活跃度公共基准
    all_panel = all_panel.merge(
        market[["date", "market_active"]], on="date", how="left"
    )
    all_panel["factor"] = all_panel["factor_ratio"] * all_panel["market_active"]
    all_panel["factor"] = _finite_to_nan(all_panel["factor"])

    result = (
        all_panel[["date", "instrument", "factor"]]
        .drop_duplicates(subset=["date", "instrument"])
        .sort_values(["date", "instrument"])
        .reset_index(drop=True)
    )

    return result
