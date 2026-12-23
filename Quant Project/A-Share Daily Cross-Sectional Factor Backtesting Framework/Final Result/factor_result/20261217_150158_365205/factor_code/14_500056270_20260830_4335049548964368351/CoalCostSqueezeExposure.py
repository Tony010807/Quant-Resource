# 逻辑构造；使用配套 Wind SQL 的输出。
# 假设/待确认：Wind A 股表没有秦皇岛 Q5500 日频现货价格，本方案用煤炭开采行业等权日收益减全市场等权日收益作为煤价冲击的市场隐含代理；这是原文未给出的研究约定，可能包含煤炭股情绪、流动性和其他非煤价因素，不能视为现货煤价的精确替代。
# 假设/待确认：煤炭行业标识使用观察日可得的最新申万行业分类（AShareSWIndustriesClass），行业名称含“煤炭”或“煤炭开采”判定为 1；若行业分类不能可靠识别煤炭开采，则该日相关均值缺失，不做主观补全。
# 假设/待确认：火电分业务成本仅识别项目名称含“火电”“燃煤发电”或“煤电”的项目；不使用泛化的“电力”项目，以避免把水电、核电、风电等非煤电业务误计为煤价敞口，因此覆盖公司数可能较低。
# 假设/待确认：分业务营业成本和营业总成本必须来自同一报告期并按公告日对齐；若公司未单独披露火电分业务成本、或营业总成本缺失/为 0，则因子缺失。
# 假设/待确认：行业均值和全市场均值均剔除当前股票自身，避免把个股自身收益机械带入市场基准；有效样本不足时保留缺失。
# 假设/待确认：因子是日频挤压敞口/条件信号，不是对煤价的预测；预期方向为正属于未经验证的投资假设。
# 假设/待确认：使用申万行业分类替代原方案中失败的 AShareIndustriesClassView，以解决 Oracle 表/视图不存在问题；若申万分类表字段不可用，则需上游提供等价的煤炭开采行业标记。
# 假设/待确认：使用 AShareSalesSegment 和 AShareIncome 的公告日对齐快照；若表名或字段不可用，需上游提供同口径分业务成本和营业总成本快照。

import pandas as pd


def _to_datetime(s):
    """将日期列统一转换为 pandas 日期类型，兼容字符串、数值和日期类型。"""
    if pd.api.types.is_numeric_dtype(s):
        s = s.round().astype("Int64").astype(str)
    else:
        s = s.astype(str)
    return pd.to_datetime(s, errors="coerce")


def _clean_code(s):
    """统一代码文本格式，去除数值转字符串可能产生的 .0 后缀。"""
    s = s.astype("string").str.strip()
    return s.str.replace(r"\.0$", "", regex=True)


def compute_CoalCostSqueezeExposure(df):
    """
    计算 CoalCostSqueezeExposure 日频因子。

    因子定义：
        -1 * (煤炭开采行业等权日收益均值 - 全市场等权日收益均值)
             * (火电/燃煤发电/煤电分业务营业成本之和 / 同报告期营业总成本)

    其中：
    - 煤炭开采行业均值按观察日 t 的申万行业分类快照判定，行业名称含“煤炭”或“煤炭开采”；
    - 两个均值均剔除当前股票自身（若当前股票在对应集合中且日收益非缺失）；
    - 分业务成本取观察日 t 已公告的最新报告期，项目名称含“火电”“燃煤发电”或“煤电”；
    - 营业总成本取与分业务成本同一报告期、观察日 t 已公告的最新版本；
    - 当前股票日收益缺失、行业标记无法判定、成本占比缺失时因子为 NaN。

    参数
    ----
    df : dict
        键为 Wind 原始表名，值为对应原始记录的 DataFrame。

    返回
    ----
    pandas.DataFrame
        恰好包含 date、instrument、factor 三列的日频 DataFrame。
    """
    required_columns = {
        "AShareEODPrices": ["s_info_windcode", "trade_dt", "s_dq_adjclose"],
        "AShareSWIndustriesClass": ["s_info_windcode", "sw_ind_code", "entry_dt", "remove_dt", "cur_sign"],
        "AShareIndustriesCode": ["industriescode", "industriesname"],
        "AShareSalesSegment": ["s_info_windcode", "report_period", "s_segment_item", "s_segment_cost", "opdate"],
        "AShareIncome": ["s_info_windcode", "report_period", "ann_dt", "statement_type", "tot_oper_cost", "opdate"],
        "AShareCalendar": ["trade_days"],
    }

    if not isinstance(df, dict):
        raise ValueError("df 必须是字典，键为 Wind 原始表名。")

    for table, cols in required_columns.items():
        if table not in df:
            raise ValueError(f"缺少原始表：{table}")
        missing = [c for c in cols if c not in df[table].columns]
        if missing:
            raise ValueError(f"表 {table} 缺少字段：{missing}")

    # 交易日历：仅保留 2020-01-01 起的 A 股交易日
    cal = df["AShareCalendar"][required_columns["AShareCalendar"]].copy()
    cal["date"] = _to_datetime(cal["trade_days"])
    cal = cal.dropna(subset=["date"])
    cal = cal[cal["date"] >= pd.Timestamp("2020-01-01")]
    trade_dates = cal["date"].drop_duplicates().sort_values().reset_index(drop=True)
    if trade_dates.empty:
        return pd.DataFrame(columns=["date", "instrument", "factor"])

    # 日频价格与日收益：2020-01-01 之前原始记录不读取
    prices = df["AShareEODPrices"][required_columns["AShareEODPrices"]].copy()
    prices["date"] = _to_datetime(prices["trade_dt"])
    prices["instrument"] = _clean_code(prices["s_info_windcode"])
    prices["adjclose"] = pd.to_numeric(prices["s_dq_adjclose"], errors="coerce")
    prices = prices.dropna(subset=["date", "instrument"])
    prices = prices[prices["date"] >= pd.Timestamp("2020-01-01")]

    if not prices.empty:
        # 同一证券同一交易日若存在重复价格，仅当价格唯一时保留，否则视为无法确定
        prices_grp = prices.groupby(["instrument", "date"], as_index=False).agg(
            adjclose_nunique=("adjclose", "nunique"),
            adjclose_first=("adjclose", "first"),
        )
        prices2 = prices_grp[["instrument", "date"]].copy()
        prices2["adjclose"] = prices_grp["adjclose_first"].where(
            prices_grp["adjclose_nunique"] <= 1, pd.NA
        )
        prices2["adjclose"] = pd.to_numeric(prices2["adjclose"], errors="coerce")
        prices2 = prices2.sort_values(["instrument", "date"]).reset_index(drop=True)
        prices2["DAILY_RETURN"] = prices2.groupby("instrument")["adjclose"].pct_change(
            fill_method=None
        )
        prices2["DAILY_RETURN"] = prices2["DAILY_RETURN"].replace(
            [float("inf"), float("-inf")], pd.NA
        )
        prices2["DAILY_RETURN"] = pd.to_numeric(prices2["DAILY_RETURN"], errors="coerce")
        prices_daily = prices2[["date", "instrument", "DAILY_RETURN"]].copy()
    else:
        prices_daily = pd.DataFrame(columns=["date", "instrument", "DAILY_RETURN"])

    if prices_daily.empty:
        return pd.DataFrame(columns=["date", "instrument", "factor"])

    # 以当日有价格记录的证券作为观察面板基础；停牌/无记录日不参与当日均值与因子输出
    panel = prices_daily.copy()
    panel = panel.sort_values(["date", "instrument"]).reset_index(drop=True)

    # 申万行业分类：按观察日取 entry_dt <= t 的最新快照，并检查 remove_dt 是否仍有效
    ind_class = df["AShareSWIndustriesClass"][required_columns["AShareSWIndustriesClass"]].copy()
    ind_class["instrument"] = _clean_code(ind_class["s_info_windcode"])
    ind_class["entry_dt"] = _to_datetime(ind_class["entry_dt"])
    ind_class["remove_dt"] = _to_datetime(ind_class["remove_dt"])
    ind_class["sw_ind_code"] = _clean_code(ind_class["sw_ind_code"])
    ind_class = ind_class.dropna(subset=["instrument", "entry_dt"])

    if not ind_class.empty:
        ind_class_grp = ind_class.groupby(["instrument", "entry_dt"], as_index=False).agg(
            sw_ind_code_nunique=("sw_ind_code", "nunique"),
            sw_ind_code_first=("sw_ind_code", "first"),
            remove_dt=("remove_dt", "max"),
        )
        ind_events = ind_class_grp[["instrument", "entry_dt", "remove_dt"]].copy()
        ind_events["sw_ind_code"] = ind_class_grp["sw_ind_code_first"].where(
            ind_class_grp["sw_ind_code_nunique"] <= 1, pd.NA
        )

        ind_code = df["AShareIndustriesCode"][required_columns["AShareIndustriesCode"]].copy()
        ind_code["industriescode"] = _clean_code(ind_code["industriescode"])
        ind_code["industriesname"] = (
            ind_code["industriesname"].astype("string").str.strip().replace("", pd.NA)
        )
        ind_code = ind_code.dropna(subset=["industriescode"])

        if not ind_code.empty:
            ind_code_grp = ind_code.groupby("industriescode", as_index=False).agg(
                industriesname_nunique=("industriesname", "nunique"),
                industriesname_first=("industriesname", "first"),
            )
            ind_code_agg = ind_code_grp[["industriescode"]].copy()
            ind_code_agg["industriesname"] = ind_code_grp["industriesname_first"].where(
                ind_code_grp["industriesname_nunique"] <= 1, pd.NA
            )
        else:
            ind_code_agg = pd.DataFrame(columns=["industriescode", "industriesname"])

        ind_events = ind_events.merge(
            ind_code_agg, left_on="sw_ind_code", right_on="industriescode", how="left"
        )
        ind_events = ind_events[["instrument", "entry_dt", "remove_dt", "industriesname"]]

        panel = panel.sort_values(["date", "instrument"]).reset_index(drop=True)
        ind_events = ind_events.sort_values(["entry_dt", "instrument"]).reset_index(drop=True)
        panel = pd.merge_asof(
            panel,
            ind_events,
            left_on="date",
            right_on="entry_dt",
            by="instrument",
            direction="backward",
        )

        valid_ind = (
            panel["entry_dt"].notna()
            & (panel["remove_dt"].isna() | (panel["remove_dt"] > panel["date"]))
            & panel["industriesname"].notna()
        )
        panel["COAL_MINING_FLAG"] = float("nan")
        panel.loc[valid_ind, "COAL_MINING_FLAG"] = (
            panel.loc[valid_ind, "industriesname"]
            .str.contains("煤炭|煤炭开采", regex=True, na=False)
            .astype(float)
        )
    else:
        panel["COAL_MINING_FLAG"] = float("nan")

    # 分业务营业成本：按公告日 opdate 对齐，取观察日已公告的最新报告期
    seg = df["AShareSalesSegment"][required_columns["AShareSalesSegment"]].copy()
    seg["instrument"] = _clean_code(seg["s_info_windcode"])
    seg["report_period"] = _to_datetime(seg["report_period"])
    seg["opdate"] = _to_datetime(seg["opdate"])
    seg["s_segment_cost"] = pd.to_numeric(seg["s_segment_cost"], errors="coerce")
    seg = seg.dropna(subset=["instrument", "report_period", "opdate"])
    seg = seg[seg["opdate"] >= pd.Timestamp("2020-01-01")]

    if not seg.empty:
        seg["is_match"] = (
            seg["s_segment_item"]
            .astype("string")
            .str.contains("火电|燃煤发电|煤电", regex=True, na=False)
        )
        seg["seg_cost_match"] = seg["s_segment_cost"].where(seg["is_match"])
        seg_ver = seg.groupby(
            ["instrument", "report_period", "opdate"], as_index=False
        )["seg_cost_match"].sum(min_count=1)
        seg_ver = seg_ver.rename(columns={"seg_cost_match": "seg_cost_sum"})

        # 每个报告期的首次可得公告日，用于确定观察日 t 的最新报告期
        report_period_events = seg_ver.groupby(
            ["instrument", "report_period"], as_index=False
        )["opdate"].min()
        report_period_events = report_period_events.rename(columns={"opdate": "first_opdate"})
        report_period_events = (
            report_period_events.sort_values(["instrument", "first_opdate", "report_period"])
            .drop_duplicates(subset=["instrument", "first_opdate"], keep="last")
        )

        panel = panel.sort_values(["date", "instrument"]).reset_index(drop=True)
        report_period_events = report_period_events.sort_values(
            ["first_opdate", "instrument"]
        ).reset_index(drop=True)
        panel = pd.merge_asof(
            panel,
            report_period_events,
            left_on="date",
            right_on="first_opdate",
            by="instrument",
            direction="backward",
        )

        # 在已确定的最新报告期内，取观察日 t 已公告的最新版本
        panel = panel.sort_values(["date", "instrument", "report_period"]).reset_index(drop=True)
        seg_ver = seg_ver.sort_values(["opdate", "instrument", "report_period"]).reset_index(drop=True)
        panel = pd.merge_asof(
            panel,
            seg_ver,
            left_on="date",
            right_on="opdate",
            by=["instrument", "report_period"],
            direction="backward",
        )
    else:
        panel["report_period"] = pd.NaT
        panel["seg_cost_sum"] = float("nan")

    # 营业总成本：与分业务成本同一报告期，按 ann_dt 对齐，取观察日已公告的最新版本
    # 定义未指定 statement_type，为避免同一报告期多报表类型导致 nunique 检查误置缺失，
    # 按公告日、证券、报告期、报表类型排序后保留首个非空营业总成本。
    inc = df["AShareIncome"][required_columns["AShareIncome"]].copy()
    inc["instrument"] = _clean_code(inc["s_info_windcode"])
    inc["report_period"] = _to_datetime(inc["report_period"])
    inc["ann_dt"] = _to_datetime(inc["ann_dt"])
    inc["tot_oper_cost"] = pd.to_numeric(inc["tot_oper_cost"], errors="coerce")
    inc = inc.dropna(subset=["instrument", "report_period", "ann_dt"])
    inc = inc[inc["ann_dt"] >= pd.Timestamp("2020-01-01")]

    if not inc.empty:
        inc = inc.sort_values(["ann_dt", "instrument", "report_period", "statement_type"])
        inc_agg = inc.groupby(
            ["instrument", "report_period", "ann_dt"], as_index=False
        ).agg(tot_oper_cost=("tot_oper_cost", "first"))

        panel = panel.sort_values(["date", "instrument", "report_period"]).reset_index(drop=True)
        inc_agg = inc_agg.sort_values(["ann_dt", "instrument", "report_period"]).reset_index(drop=True)
        panel = pd.merge_asof(
            panel,
            inc_agg,
            left_on="date",
            right_on="ann_dt",
            by=["instrument", "report_period"],
            direction="backward",
        )
    else:
        panel["tot_oper_cost"] = float("nan")

    # 成本占比：分业务成本之和 / 同报告期营业总成本
    panel["seg_cost_sum"] = pd.to_numeric(panel["seg_cost_sum"], errors="coerce")
    panel["tot_oper_cost"] = pd.to_numeric(panel["tot_oper_cost"], errors="coerce")
    denom = panel["tot_oper_cost"]
    panel["cost_ratio"] = panel["seg_cost_sum"] / denom.where(denom != 0)
    panel["cost_ratio"] = panel["cost_ratio"].replace(
        [float("inf"), float("-inf")], pd.NA
    )
    panel["cost_ratio"] = pd.to_numeric(panel["cost_ratio"], errors="coerce")

    # 每日全市场等权均值（剔除当前股票自身）
    panel["DAILY_RETURN"] = pd.to_numeric(panel["DAILY_RETURN"], errors="coerce")
    panel["COAL_MINING_FLAG"] = pd.to_numeric(panel["COAL_MINING_FLAG"], errors="coerce")

    daily_all = panel.groupby("date", as_index=False).agg(
        market_sum=("DAILY_RETURN", "sum"),
        market_count=("DAILY_RETURN", "count"),
    )
    panel = panel.merge(daily_all, on="date", how="left")
    panel["market_sum_ex_self"] = panel["market_sum"] - panel["DAILY_RETURN"].fillna(0)
    panel["market_count_ex_self"] = panel["market_count"] - panel["DAILY_RETURN"].notna().astype(int)
    panel["market_mean_ex_self"] = panel["market_sum_ex_self"] / panel[
        "market_count_ex_self"
    ].where(panel["market_count_ex_self"] > 0)

    # 每日煤炭开采行业等权均值（若当前股票属于煤炭行业且日收益非缺失，则剔除自身）
    panel["coal_return"] = panel["DAILY_RETURN"].where(panel["COAL_MINING_FLAG"] == 1)
    daily_coal = panel.groupby("date", as_index=False).agg(
        coal_sum=("coal_return", "sum"),
        coal_count=("coal_return", "count"),
    )
    panel = panel.merge(daily_coal, on="date", how="left")
    panel["is_own_coal"] = (panel["COAL_MINING_FLAG"] == 1) & panel["DAILY_RETURN"].notna()
    panel["coal_sum_ex_self"] = panel["coal_sum"] - panel["DAILY_RETURN"].where(
        panel["is_own_coal"], 0
    ).fillna(0)
    panel["coal_count_ex_self"] = panel["coal_count"] - panel["is_own_coal"].astype(int)
    panel["coal_mean_ex_self"] = panel["coal_sum_ex_self"] / panel[
        "coal_count_ex_self"
    ].where(panel["coal_count_ex_self"] > 0)

    # 因子计算
    panel["spread"] = panel["coal_mean_ex_self"] - panel["market_mean_ex_self"]
    panel["factor"] = -1.0 * panel["spread"] * panel["cost_ratio"]

    # 当前股票日收益缺失、行业标记无法判定、成本占比缺失时因子为 NaN
    valid = (
        panel["DAILY_RETURN"].notna()
        & panel["COAL_MINING_FLAG"].notna()
        & panel["cost_ratio"].notna()
    )
    panel["factor"] = panel["factor"].where(valid)
    panel["factor"] = panel["factor"].replace([float("inf"), float("-inf")], pd.NA)
    panel["factor"] = pd.to_numeric(panel["factor"], errors="coerce")

    result = panel[["date", "instrument", "factor"]].copy()
    result = result[result["date"] >= pd.Timestamp("2020-01-01")]
    result = result[result["date"].isin(trade_dates)]
    result = result.sort_values(["date", "instrument"]).reset_index(drop=True)
    return result
