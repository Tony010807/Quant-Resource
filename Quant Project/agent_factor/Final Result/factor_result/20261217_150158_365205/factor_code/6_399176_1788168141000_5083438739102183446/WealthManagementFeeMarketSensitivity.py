# 逻辑构造；使用配套 Wind SQL 的输出。
# 假设/待确认：净手续费收入占比代理财富管理业务敞口，市场成交额/流通市值代理财富管理活动，均为研究约定，非原文直接给出。
# 假设/待确认：CS_SUM 使用当日全部 A 股中对应字段非缺失的股票汇总，不要求这些股票具备财务输入；目标股票自身需有净手续费收入、营业收入、日成交金额和流通市值。
# 假设/待确认：财务数据按公告日可得版本对齐，不使用未来修正值；2020-01-01 前记录不读取；财务或行情缺失时因子缺失。
# 假设/待确认：分母为零或缺失时因子缺失；不额外使用行业、指数成分或代码清单筛选。

import pandas as pd


def compute_WealthManagementFeeMarketSensitivity(df):
    """
    计算财富管理手续费收入对市场活跃度的敏感度因子。

    因子公式：
        SAFE_DIVIDE(NET_FEE_INCOME, OPERATING_INCOME)
        * SAFE_DIVIDE(CS_SUM(DAILY_AMOUNT), CS_SUM(FLOAT_MARKET_CAP))

    - 财务数据固定使用合并报表口径，按公告日可得版本对齐，取观察日已公告的最新报告期及其最新版本。
    - 日频成交金额、流通市值取观察日当日。
    - CS_SUM 在每个交易日对全部 A 股中对应字段非缺失的观测独立求和。
    - 目标股票自身需有当日成交金额和流通市值；财务缺失时保留 NaN。
    """
    required_columns = {
        "AShareIncome": [
            "s_info_windcode",
            "net_handling_chrg_comm_inc",
            "oper_rev",
            "report_period",
            "statement_type",
            "ann_dt",
            "opdate",
        ],
        "AShareEODPrices": ["s_info_windcode", "trade_dt", "s_dq_amount"],
        "AShareEODDerivativeIndicator": ["s_info_windcode", "trade_dt", "s_dq_mv"],
        "AShareCalendar": ["trade_days"],
    }

    for table_name, cols in required_columns.items():
        if table_name not in df:
            raise ValueError(f"缺少输入表: {table_name}")
        table = df[table_name]
        if not isinstance(table, pd.DataFrame):
            raise ValueError(f"输入表 {table_name} 不是 DataFrame")
        missing_cols = [c for c in cols if c not in table.columns]
        if missing_cols:
            raise ValueError(f"输入表 {table_name} 缺少字段: {missing_cols}")

    def _to_datetime(series):
        """兼容 datetime、YYYYMMDD 字符串/整数及常见日期字符串。"""
        if pd.api.types.is_datetime64_any_dtype(series):
            return pd.to_datetime(series, errors="coerce").dt.normalize()
        series_str = (
            series.astype("string")
            .str.strip()
            .str.replace(r"\.0+$", "", regex=True)
        )
        return pd.to_datetime(
            series_str, errors="coerce", format="mixed"
        ).dt.normalize()

    def _to_numeric(series):
        """转为数值，非数值、无穷值转为缺失。"""
        if not pd.api.types.is_numeric_dtype(series):
            series = series.astype("string").str.replace(",", "", regex=False)
        out = pd.to_numeric(series, errors="coerce")
        out = out.mask(out.isin([float("inf"), float("-inf")]), float("nan"))
        return out

    def _safe_divide(numerator, denominator):
        """安全除法：分子分母均非缺失且分母非零时返回商，否则缺失。"""
        out = numerator / denominator
        valid = numerator.notna() & denominator.notna() & (denominator != 0)
        out = out.where(valid)
        out = out.mask(out.isin([float("inf"), float("-inf")]), float("nan"))
        return out

    start_date = pd.Timestamp("2020-01-01")

    # 1. 交易日历
    cal = df["AShareCalendar"][required_columns["AShareCalendar"]].copy()
    cal["date"] = _to_datetime(cal["trade_days"])
    cal = cal.dropna(subset=["date"])
    trade_dates = (
        cal.loc[cal["date"] >= start_date, "date"]
        .drop_duplicates()
        .sort_values()
        .reset_index(drop=True)
    )
    if trade_dates.empty:
        return pd.DataFrame(columns=["date", "instrument", "factor"])

    # 2. 日频成交金额
    prices = df["AShareEODPrices"][required_columns["AShareEODPrices"]].copy()
    prices["date"] = _to_datetime(prices["trade_dt"])
    prices["instrument"] = prices["s_info_windcode"].astype("string")
    prices["amount"] = _to_numeric(prices["s_dq_amount"])
    prices = prices.dropna(subset=["date", "instrument"])
    prices = prices.loc[
        prices["date"].isin(trade_dates), ["date", "instrument", "amount"]
    ].copy()
    prices = prices.sort_values(
        ["date", "instrument", "amount"], na_position="first"
    )
    prices = prices.drop_duplicates(
        ["date", "instrument"], keep="last"
    ).reset_index(drop=True)

    # 3. 日频流通市值
    mv = df["AShareEODDerivativeIndicator"][
        required_columns["AShareEODDerivativeIndicator"]
    ].copy()
    mv["date"] = _to_datetime(mv["trade_dt"])
    mv["instrument"] = mv["s_info_windcode"].astype("string")
    mv["float_market_cap"] = _to_numeric(mv["s_dq_mv"])
    mv = mv.dropna(subset=["date", "instrument"])
    mv = mv.loc[
        mv["date"].isin(trade_dates), ["date", "instrument", "float_market_cap"]
    ].copy()
    mv = mv.sort_values(
        ["date", "instrument", "float_market_cap"], na_position="first"
    )
    mv = mv.drop_duplicates(
        ["date", "instrument"], keep="last"
    ).reset_index(drop=True)

    if prices.empty or mv.empty:
        return pd.DataFrame(columns=["date", "instrument", "factor"])

    # 目标股票自身需同时具备当日成交金额和流通市值
    base = prices.merge(mv, on=["date", "instrument"], how="inner")
    base = base.dropna(subset=["amount", "float_market_cap"])
    base = base[["date", "instrument"]].drop_duplicates(
        ["date", "instrument"]
    )
    base = base.sort_values(["date", "instrument"]).reset_index(drop=True)
    if base.empty:
        return pd.DataFrame(columns=["date", "instrument", "factor"])

    # 4. 全市场横截面汇总：成交金额和流通市值独立汇总，缺失值不参与求和
    amount_sum = (
        prices.groupby("date", as_index=False)["amount"]
        .sum(min_count=1)
        .rename(columns={"amount": "amount_sum"})
    )
    mv_sum = (
        mv.groupby("date", as_index=False)["float_market_cap"]
        .sum(min_count=1)
        .rename(columns={"float_market_cap": "float_market_cap_sum"})
    )
    market = amount_sum.merge(mv_sum, on="date", how="outer")
    market["market_ratio"] = _safe_divide(
        market["amount_sum"], market["float_market_cap_sum"]
    )
    market = market[["date", "market_ratio"]].copy()

    # 5. 财务数据准备：固定使用合并报表口径
    # Wind 合并报表 statement_type 枚举值为 408001000
    consolidated_statement_type = "408001000"

    income = df["AShareIncome"][required_columns["AShareIncome"]].copy()
    income["ann_dt"] = _to_datetime(income["ann_dt"])
    income["report_period"] = _to_datetime(income["report_period"])
    income["opdate"] = _to_datetime(income["opdate"])
    income["instrument"] = income["s_info_windcode"].astype("string")
    income["net_fee_income"] = _to_numeric(
        income["net_handling_chrg_comm_inc"]
    )
    income["operating_income"] = _to_numeric(income["oper_rev"])

    # 明确固定报表类型，避免混入母公司报表或错误报表类型
    income["_statement_type"] = (
        income["statement_type"]
        .astype("string")
        .str.strip()
        .str.replace(r"\.0+$", "", regex=True)
    )
    income = income.loc[
        income["_statement_type"] == consolidated_statement_type
    ].copy()
    income = income.drop(columns=["_statement_type"])

    income = income.dropna(
        subset=["ann_dt", "report_period", "instrument"]
    ).copy()
    # 2020-01-01 前记录不读取
    income = income.loc[income["ann_dt"] >= start_date].copy()

    if not income.empty:
        # 同一证券、报告期、公告日的多行按明确字段稳定排序后保留一条，
        # 不依赖输入表原始返回顺序。
        income = income.sort_values(
            [
                "instrument",
                "report_period",
                "ann_dt",
                "opdate",
            ],
            na_position="first",
        )
        income = income.drop_duplicates(
            ["instrument", "report_period", "ann_dt"], keep="last"
        )
        income = income.reset_index(drop=True)

    fin = base.copy().reset_index(drop=True)
    fin["_row_id"] = range(len(fin))
    fin_fin = None

    if not income.empty:
        max_date = fin["date"].max()
        income_use = income.loc[income["ann_dt"] <= max_date].copy()

        if not income_use.empty:
            # 1) 每个证券、报告期首次可得的公告日
            periods = (
                income_use.groupby(
                    ["instrument", "report_period"], as_index=False
                )["ann_dt"]
                .min()
                .rename(columns={"ann_dt": "first_ann_dt"})
            )
            periods = periods.sort_values(
                ["instrument", "first_ann_dt", "report_period"],
                na_position="first",
            )
            periods["latest_report_period"] = periods.groupby("instrument")[
                "report_period"
            ].cummax()

            # 同一首次公告日对应多个报告期时，保留截至该日可得的最大报告期
            periods = periods.sort_values(
                ["instrument", "first_ann_dt", "latest_report_period"],
                na_position="first",
            )
            periods = periods.drop_duplicates(
                ["instrument", "first_ann_dt"], keep="last"
            )
            periods_for_asof = periods[
                ["first_ann_dt", "instrument", "latest_report_period"]
            ].sort_values(["first_ann_dt", "instrument"])

            # 2) 每个观察日得到当时已公告的最大报告期
            left_first = fin.sort_values(["date", "instrument"])
            merged_period = pd.merge_asof(
                left_first,
                periods_for_asof,
                left_on="date",
                right_on="first_ann_dt",
                by="instrument",
                direction="backward",
                allow_exact_matches=True,
            )

            valid_period = merged_period.loc[
                merged_period["latest_report_period"].notna()
            ].copy()

            if not valid_period.empty:
                valid_period["report_period"] = valid_period[
                    "latest_report_period"
                ]
                valid_period = valid_period.sort_values(
                    ["date", "instrument", "report_period"]
                )

                right_versions = income_use[
                    [
                        "ann_dt",
                        "instrument",
                        "report_period",
                        "net_fee_income",
                        "operating_income",
                    ]
                ].sort_values(["ann_dt", "instrument", "report_period"])

                # 3) 在选定报告期内，取观察日已公告的最新版本
                merged_version = pd.merge_asof(
                    valid_period,
                    right_versions,
                    left_on="date",
                    right_on="ann_dt",
                    by=["instrument", "report_period"],
                    direction="backward",
                    allow_exact_matches=True,
                )

                fin_fin = merged_version[
                    ["_row_id", "net_fee_income", "operating_income"]
                ].copy()
                fin_fin = fin_fin.drop_duplicates("_row_id", keep="last")

    if fin_fin is None:
        fin["net_fee_income"] = float("nan")
        fin["operating_income"] = float("nan")
    else:
        fin = fin.merge(fin_fin, on="_row_id", how="left")

    # 营业收入要求为正；其他缺失、非有限值由安全除法处理
    operating_for_division = fin["operating_income"].where(
        fin["operating_income"] > 0
    )
    fin["financial_ratio"] = _safe_divide(
        fin["net_fee_income"], operating_for_division
    )

    # 6. 合并全市场活跃度比率并计算最终因子
    fin = fin.merge(market, on="date", how="left")
    fin["factor"] = fin["financial_ratio"] * fin["market_ratio"]
    fin["factor"] = fin["factor"].mask(
        fin["factor"].isin([float("inf"), float("-inf")]), float("nan")
    )

    out = fin.loc[
        fin["date"] >= start_date, ["date", "instrument", "factor"]
    ].copy()
    out = out.drop_duplicates(["date", "instrument"], keep="last")
    out = out.sort_values(["date", "instrument"]).reset_index(drop=True)
    return out
