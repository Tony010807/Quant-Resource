# 逻辑构造；使用配套 Wind SQL 的输出。
# 假设/待确认：原文仅给出单公司案例的非经常性公允价值变动收益金额，未定义TTM与市值归一化口径；本因子以（归母TTM－扣非TTM）/总市值作为可逐股逐日计算的统一代理，属研究约定。
# 假设/待确认：以总市值而非营业收入或扣非利润作分母，是为使非经常性收益规模与投资者实际支付的估值尺度可比，并使信号具备日频可更新的观测；该归一化不改变原文盈利质量机制。
# 假设/待确认：原文提及的私募股权基金等非上市资产重估无法日频化，本因子只度量非经常性损益在利润与估值中的存量占比，不度量其每日公允价值变动，属代理局限。
# 假设/待确认：预期方向为负基于原文'若以归母增速定价会高估主业景气度'的判断；若市场已充分识别非经常性收益，则该信号失效，方向不确定时不应据此交易。
# 假设/待确认：上市公司未披露扣非净利润、无TTM数据、无当日市值或上市不足一个完整报告期的，保留缺失，不做插值或行业填补。
# 假设/待确认：非经常性损益还可能来自政府补助、资产处置等，本因子不做来源拆分，只要机制上属于归母与扣非背离即纳入度量。

import pandas as pd


def compute_NonRecurringEarningsQualitySpread(df):
    """
    计算非经常性损益盈利质量价差因子。

    因子定义：
        factor = safe_divide(PARENT_NETPROFIT_TTM - DEDUCTED_NETPROFIT_TTM,
                             TOTAL_MARKET_CAP)

    其中：
        PARENT_NETPROFIT_TTM     为观察日实际可得的最新公告期归母净利润TTM；
        DEDUCTED_NETPROFIT_TTM   为同一证券、同一报告期、同一公告时点可得的
                                 扣非归母净利润TTM；
        TOTAL_MARKET_CAP         为观察日收盘总市值，Wind 市值字段按万元转元。

    财务数据按实际公告日对齐，TTM 仅在所需报告期均已在观察时点公告时计算，
    不使用未来数据回填。总市值非正或缺失时分母无效，因子保留 NaN。
    """
    required_columns = {
        "AShareIncome": [
            "s_info_windcode",
            "report_period",
            "statement_type",
            "ann_dt",
            "actual_ann_dt",
            "net_profit_excl_min_int_inc",
            "net_profit_after_ded_nr_lp",
        ],
        "AShareEODDerivativeIndicator": [
            "s_info_windcode",
            "trade_dt",
            "s_val_mv",
        ],
        "AShareCalendar": [
            "trade_days",
        ],
    }

    # 检查输入表和列是否齐备
    for table, cols in required_columns.items():
        if table not in df:
            raise ValueError(f"缺少表: {table}")
        missing = [c for c in cols if c not in df[table].columns]
        if missing:
            raise ValueError(f"表 {table} 缺少列: {missing}")

    def _empty_result():
        return pd.DataFrame(columns=["date", "instrument", "factor"])

    def _unique_or_nan(s):
        """同一键下若值唯一则保留；含缺失混杂或多个不同值时返回 NaN。"""
        return s.iloc[0] if s.drop_duplicates().size == 1 else float("nan")

    def _finalize(panel):
        """统一整理输出格式。"""
        result = panel[["date", "instrument", "factor"]].copy()
        result["date"] = pd.to_datetime(result["date"], errors="coerce").dt.normalize()
        result["instrument"] = result["instrument"].astype(str).str.strip()
        result = result.dropna(subset=["date", "instrument"])
        result = result.drop_duplicates(["date", "instrument"])
        result = result.sort_values(["date", "instrument"]).reset_index(drop=True)
        return result

    # -------------------- 交易日历 --------------------
    cal = df["AShareCalendar"].copy()
    cal["trade_days"] = pd.to_datetime(cal["trade_days"], errors="coerce").dt.normalize()
    trade_days = (
        cal["trade_days"]
        .dropna()
        .drop_duplicates()
        .sort_values()
        .reset_index(drop=True)
    )
    if trade_days.empty:
        return _empty_result()

    # -------------------- 日行情估值指标 --------------------
    eod = df["AShareEODDerivativeIndicator"].copy()
    eod["trade_dt"] = pd.to_datetime(eod["trade_dt"], errors="coerce").dt.normalize()
    eod = eod.dropna(subset=["trade_dt"])
    eod["s_info_windcode"] = eod["s_info_windcode"].astype(str).str.strip()

    # Wind 的 s_val_mv 为万元，公式单位为元，统一换算为元
    eod["s_val_mv"] = pd.to_numeric(eod["s_val_mv"], errors="coerce") * 10000.0

    # 严格使用传入的 A 股交易日历
    eod = eod[eod["trade_dt"].isin(trade_days)]
    eod = eod.rename(
        columns={
            "s_info_windcode": "instrument",
            "trade_dt": "date",
            "s_val_mv": "total_market_cap",
        }
    )
    eod = eod[["date", "instrument", "total_market_cap"]]

    if eod.empty:
        return _empty_result()

    # 同一证券同一交易日如有多行，值唯一则保留，否则置缺失
    eod = eod.groupby(["date", "instrument"], as_index=False, sort=False).agg(
        total_market_cap=("total_market_cap", _unique_or_nan)
    )

    # 无当日总市值的记录不作为可计算对象
    eod = eod.dropna(subset=["total_market_cap"]).copy()
    if eod.empty:
        return _empty_result()

    # -------------------- 财务利润表 --------------------
    income = df["AShareIncome"].copy()
    income["s_info_windcode"] = income["s_info_windcode"].astype(str).str.strip()
    income["report_period"] = pd.to_datetime(
        income["report_period"], errors="coerce"
    ).dt.normalize()
    income["actual_ann_dt"] = pd.to_datetime(
        income["actual_ann_dt"], errors="coerce"
    ).dt.normalize()

    income = income.dropna(
        subset=["s_info_windcode", "report_period", "actual_ann_dt"]
    )

    if income.empty:
        panel = eod.copy()
        panel["factor"] = float("nan")
        return _finalize(panel)

    # 依据 statement_type 选取累计合并口径报表。
    # Wind 常见累计合并报表代码为 408001000；同时兼容中文描述形式。
    st = (
        income["statement_type"]
        .astype(str)
        .str.strip()
        .str.replace(r"\.0$", "", regex=True)
    )
    consolidated_mask = st.eq("408001000") | (
        st.str.contains("合并", na=False)
        & ~st.str.contains("单季|母公司", na=False, regex=True)
    )
    selected = income.loc[consolidated_mask].copy()
    if not selected.empty:
        income = selected

    income["parent_cum"] = pd.to_numeric(
        income["net_profit_excl_min_int_inc"], errors="coerce"
    )
    income["deducted_cum"] = pd.to_numeric(
        income["net_profit_after_ded_nr_lp"], errors="coerce"
    )

    income = income.rename(
        columns={
            "s_info_windcode": "instrument",
            "actual_ann_dt": "avail_date",
        }
    )

    income_versions = income[
        ["instrument", "report_period", "avail_date", "parent_cum", "deducted_cum"]
    ].copy()

    # 同一证券、报告期、公告日下若存在多行，值唯一则保留，否则置缺失
    income_versions = income_versions.groupby(
        ["instrument", "report_period", "avail_date"],
        as_index=False,
        sort=False,
    ).agg(
        parent_cum=("parent_cum", _unique_or_nan),
        deducted_cum=("deducted_cum", _unique_or_nan),
    )

    if income_versions.empty:
        panel = eod.copy()
        panel["factor"] = float("nan")
        return _finalize(panel)

    # -------------------- 构造公告事件与当时最新报告期 --------------------
    # 每个公告日可能披露一个或多个报告期，取该公告日已披露的最大报告期。
    daily_is = income_versions.groupby(
        ["instrument", "avail_date"], as_index=False, sort=False
    )["report_period"].max()

    daily_is = daily_is.sort_values(["instrument", "avail_date"]).reset_index(drop=True)

    # 在公告日序列上取截至当日已公告的最大报告期
    daily_is["_report_int"] = daily_is["report_period"].astype("int64")
    daily_is["_current_int"] = daily_is.groupby(
        "instrument", sort=False
    )["_report_int"].cummax()
    daily_is["current_report_period"] = pd.to_datetime(daily_is["_current_int"])

    events = daily_is[
        ["instrument", "avail_date", "current_report_period"]
    ].rename(columns={"avail_date": "event_date"})
    events = (
        events.drop_duplicates(["instrument", "event_date"])
        .sort_values(["event_date", "instrument"])
        .reset_index(drop=True)
    )

    base = events[
        ["instrument", "event_date", "current_report_period"]
    ].copy()
    base["quarter"] = base["current_report_period"].dt.quarter
    base["year"] = base["current_report_period"].dt.year

    req_current = base[
        ["instrument", "event_date", "current_report_period"]
    ].rename(columns={"current_report_period": "report_period"})
    req_current["role"] = "current"

    mask_q123 = base["quarter"].isin([1, 2, 3])

    # Q1-Q3 计算 TTM 时需要上一年度年报累计值
    req_prior_annual = base.loc[
        mask_q123, ["instrument", "event_date", "year"]
    ].copy()
    req_prior_annual["report_period"] = pd.NaT
    if not req_prior_annual.empty:
        req_prior_annual["year"] = req_prior_annual["year"].astype(int)
        req_prior_annual["report_period"] = pd.to_datetime(
            (req_prior_annual["year"] - 1).astype(str) + "-12-31"
        )
    req_prior_annual["role"] = "prior_annual"

    # Q1-Q3 计算 TTM 时需要上年同期累计值
    req_prior_same = base.loc[
        mask_q123, ["instrument", "event_date", "current_report_period"]
    ].copy()
    req_prior_same["report_period"] = pd.NaT
    if not req_prior_same.empty:
        req_prior_same["report_period"] = (
            req_prior_same["current_report_period"] - pd.DateOffset(years=1)
        )
    req_prior_same["role"] = "prior_same"

    required = pd.concat(
        [
            req_current[["instrument", "event_date", "role", "report_period"]],
            req_prior_annual[["instrument", "event_date", "role", "report_period"]],
            req_prior_same[["instrument", "event_date", "role", "report_period"]],
        ],
        ignore_index=True,
    )

    # -------------------- 按事件日取当时可得的最新组件版本 --------------------
    merged = required.merge(
        income_versions,
        on=["instrument", "report_period"],
        how="left",
    )
    merged = merged[merged["avail_date"] <= merged["event_date"]]

    if merged.empty:
        ttm_event = base[
            ["instrument", "event_date", "current_report_period", "quarter"]
        ].copy()
        for col in [
            "current_parent",
            "prior_annual_parent",
            "prior_same_parent",
            "current_deducted",
            "prior_annual_deducted",
            "prior_same_deducted",
        ]:
            ttm_event[col] = float("nan")
    else:
        merged = merged.sort_values(
            ["instrument", "event_date", "role", "avail_date"]
        ).reset_index(drop=True)

        # 每个事件日、每个角色取当时已公告的最新版本
        latest = merged.groupby(
            ["instrument", "event_date", "role"], sort=False
        ).tail(1)

        def _pivot_metric(value_col, prefix):
            p = latest.pivot_table(
                index=["instrument", "event_date"],
                columns="role",
                values=value_col,
                aggfunc="first",
            ).reset_index()
            p.columns.name = None
            p = p.rename(
                columns={
                    "current": f"current_{prefix}",
                    "prior_annual": f"prior_annual_{prefix}",
                    "prior_same": f"prior_same_{prefix}",
                }
            )
            return p

        parent_pivot = _pivot_metric("parent_cum", "parent")
        deducted_pivot = _pivot_metric("deducted_cum", "deducted")

        ttm_event = base[
            ["instrument", "event_date", "current_report_period", "quarter"]
        ].merge(
            parent_pivot,
            on=["instrument", "event_date"],
            how="left",
        ).merge(
            deducted_pivot,
            on=["instrument", "event_date"],
            how="left",
        )

        for col in [
            "current_parent",
            "prior_annual_parent",
            "prior_same_parent",
            "current_deducted",
            "prior_annual_deducted",
            "prior_same_deducted",
        ]:
            if col not in ttm_event.columns:
                ttm_event[col] = float("nan")

    # -------------------- 计算 TTM --------------------
    ttm_event["parent_ttm"] = float("nan")
    ttm_event["deducted_ttm"] = float("nan")

    # Q4：年报累计值即 TTM
    q4_mask = ttm_event["quarter"].eq(4)
    ttm_event.loc[q4_mask, "parent_ttm"] = ttm_event.loc[q4_mask, "current_parent"]
    ttm_event.loc[q4_mask, "deducted_ttm"] = ttm_event.loc[
        q4_mask, "current_deducted"
    ]

    # Q1-Q3：当前累计 + 上一年年报累计 - 上年同期累计
    q123_mask = ttm_event["quarter"].isin([1, 2, 3])
    ttm_event.loc[q123_mask, "parent_ttm"] = (
        ttm_event.loc[q123_mask, "current_parent"]
        + ttm_event.loc[q123_mask, "prior_annual_parent"]
        - ttm_event.loc[q123_mask, "prior_same_parent"]
    )
    ttm_event.loc[q123_mask, "deducted_ttm"] = (
        ttm_event.loc[q123_mask, "current_deducted"]
        + ttm_event.loc[q123_mask, "prior_annual_deducted"]
        - ttm_event.loc[q123_mask, "prior_same_deducted"]
    )

    ttm_event = (
        ttm_event[["instrument", "event_date", "parent_ttm", "deducted_ttm"]]
        .drop_duplicates(["instrument", "event_date"])
        .sort_values(["event_date", "instrument"])
        .reset_index(drop=True)
    )

    # -------------------- 日频面板与因子计算 --------------------
    panel = eod.sort_values(["date", "instrument"]).reset_index(drop=True)

    panel = pd.merge_asof(
        panel,
        ttm_event,
        left_on="date",
        right_on="event_date",
        by="instrument",
        direction="backward",
    )

    numerator = panel["parent_ttm"] - panel["deducted_ttm"]
    denominator = panel["total_market_cap"]

    factor = numerator.div(denominator)
    factor = factor.where(denominator.notna() & (denominator > 0))
    factor = factor.replace([float("inf"), float("-inf")], float("nan"))

    panel["factor"] = factor

    return _finalize(panel)
