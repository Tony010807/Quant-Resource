# 逻辑构造；使用配套 Wind SQL 的输出。
# 假设/待确认：Wind A股表索引未提供单独的日频回购金额字段，使用自由现金流与股息率代理分红回购能力和已实现红利价值。
# 假设/待确认：自由现金流按经营现金流TTM减资本开支TTM计算，资本开支符号按上游现金流表口径统一。
# 假设/待确认：财务数据按公告日可得版本对齐，不使用未来修正值。
# 假设/待确认：缺失值不填充，总市值或自由现金流为负时按实际值参与排名并在有效样本内比较。

import pandas as pd


def compute_CashFlowDividendValue(df):
    """
    计算 CashFlowDividendValue 因子。

    因子公式：
        RANK_PCT(DIVIDEND_YIELD) *
        RANK_PCT(FREE_CASH_FLOW_TTM / TOTAL_MARKET_CAP)

    说明：
    - 股息率、总市值使用观察日日频数据；
    - 自由现金流 TTM 使用观察日已公告的最新报告期版本；
    - 财务累计值按公告日做时点对齐，不使用未来修正值；
    - 每个交易日内分别对股息率和自由现金流市值比做升序百分位排名，
      有效样本少于 5 只时该横截面排名记为缺失；
    - 输出为 2020-01-01 起 A 股交易日频数据，缺失保留 NaN。
    """
    required_columns = {
        "AShareEODDerivativeIndicator": [
            "s_info_windcode",
            "trade_dt",
            "s_price_div_dps",
            "s_val_mv",
        ],
        "AShareCashFlow": [
            "s_info_windcode",
            "report_period",
            "ann_dt",
            "statement_type",
            "net_cash_flows_oper_act",
            "cash_pay_acq_const_fiolta",
        ],
        "AShareCalendar": [
            "trade_days",
        ],
    }

    # 检查表和字段是否齐备
    for table, cols in required_columns.items():
        if table not in df:
            raise ValueError(f"缺少输入表：{table}")
        missing_cols = [c for c in cols if c not in df[table].columns]
        if missing_cols:
            raise ValueError(f"表 {table} 缺少字段：{missing_cols}")

    # ------------------------------------------------------------------
    # 1. 交易日历
    # ------------------------------------------------------------------
    cal = df["AShareCalendar"][required_columns["AShareCalendar"]].copy()
    cal["trade_days"] = pd.to_datetime(cal["trade_days"], errors="coerce").dt.normalize()
    cal_dates = (
        cal["trade_days"]
        .dropna()
        .drop_duplicates()
        .sort_values()
        .reset_index(drop=True)
    )
    cal_dates = cal_dates[cal_dates >= pd.Timestamp("2020-01-01")].reset_index(drop=True)

    if cal_dates.empty:
        return pd.DataFrame(columns=["date", "instrument", "factor"])

    # ------------------------------------------------------------------
    # 2. 日频衍生指标：股息率、总市值
    # ------------------------------------------------------------------
    eod = df["AShareEODDerivativeIndicator"][
        required_columns["AShareEODDerivativeIndicator"]
    ].copy()

    eod["instrument"] = eod["s_info_windcode"].astype("string").str.strip()
    eod["date"] = pd.to_datetime(eod["trade_dt"], errors="coerce").dt.normalize()

    # Wind 股息率字段通常为百分比，转换为小数；总市值字段通常为万元，转换为元。
    # 因子只做横截面排名，正比例单位变化不影响排名结果，但此处按字段口径转换。
    eod["dividend_yield"] = pd.to_numeric(eod["s_price_div_dps"], errors="coerce") / 100.0
    eod["total_market_cap"] = pd.to_numeric(eod["s_val_mv"], errors="coerce") * 10000.0

    eod = eod.dropna(subset=["instrument", "date"])
    eod["instrument"] = eod["instrument"].astype(str)
    eod = eod[eod["date"].isin(cal_dates)]
    eod = eod[eod["date"] >= pd.Timestamp("2020-01-01")]

    if eod.empty:
        return pd.DataFrame(columns=["date", "instrument", "factor"])

    eod = (
        eod.sort_values(["date", "instrument"])
        .drop_duplicates(["date", "instrument"], keep="last")
    )
    eod_daily = eod[["date", "instrument", "dividend_yield", "total_market_cap"]].copy()

    # ------------------------------------------------------------------
    # 3. 构造日频观察面板：每只股票在其首个和末个可得日之间保留每个交易日
    # ------------------------------------------------------------------
    bounds = (
        eod_daily.groupby("instrument", as_index=False)["date"]
        .agg(first_date="min", last_date="max")
    )
    cal_df = pd.DataFrame({"date": cal_dates})

    grid = bounds[["instrument", "first_date", "last_date"]].merge(
        cal_df, how="cross"
    )
    grid = grid[(grid["date"] >= grid["first_date"]) & (grid["date"] <= grid["last_date"])]
    grid = grid[["date", "instrument"]].sort_values(["date", "instrument"]).reset_index(drop=True)

    panel = grid.merge(
        eod_daily,
        on=["date", "instrument"],
        how="left",
        sort=False,
    )
    panel = panel.sort_values(["date", "instrument"]).reset_index(drop=True)

    # ------------------------------------------------------------------
    # 4. 现金流数据：合并报表、季度口径、公告日版本
    # ------------------------------------------------------------------
    cf = df["AShareCashFlow"][required_columns["AShareCashFlow"]].copy()

    cf["instrument"] = cf["s_info_windcode"].astype("string").str.strip()
    cf["report_period"] = pd.to_datetime(cf["report_period"], errors="coerce").dt.normalize()
    cf["ann_dt"] = pd.to_datetime(cf["ann_dt"], errors="coerce").dt.normalize()
    cf["ocf_cum"] = pd.to_numeric(cf["net_cash_flows_oper_act"], errors="coerce")
    cf["capex_cum"] = pd.to_numeric(cf["cash_pay_acq_const_fiolta"], errors="coerce")

    cf = cf.dropna(subset=["instrument", "report_period", "ann_dt"])
    cf["instrument"] = cf["instrument"].astype(str)

    # 仅保留季度报告期，保证累计值拆单季和 TTM 口径一致
    cf = cf[cf["report_period"].dt.is_quarter_end]

    # Wind 合并报表 statement_type 编码
    cf["statement_type"] = (
        cf["statement_type"]
        .astype(str)
        .str.strip()
        .str.replace(r"\.0$", "", regex=True)
    )
    cf = cf[cf["statement_type"] == "408001000"]

    if cf.empty:
        panel["factor"] = float("nan")
        out = panel[["date", "instrument", "factor"]].copy()
        out = out[out["date"] >= pd.Timestamp("2020-01-01")]
        return out.sort_values(["date", "instrument"]).reset_index(drop=True)

    # 同一证券、同一报告期、同一公告日只保留一条记录
    cf = (
        cf.sort_values(["instrument", "report_period", "ann_dt"])
        .drop_duplicates(["instrument", "report_period", "ann_dt"], keep="last")
    )

    # 用于按公告日对齐的最新可用报告期事件表
    cf_event = cf[["instrument", "ann_dt", "report_period"]].copy()
    cf_event["report_period_int"] = (
        cf_event["report_period"].dt.strftime("%Y%m%d").astype("Int64")
    )
    cf_event = cf_event.dropna(subset=["report_period_int"])
    cf_event = cf_event.sort_values(["instrument", "ann_dt", "report_period_int"])
    cf_event["max_report_period_int"] = (
        cf_event.groupby("instrument", sort=False)["report_period_int"].cummax()
    )
    cf_event = (
        cf_event.groupby(["instrument", "ann_dt"], as_index=False)["max_report_period_int"]
        .max()
    )
    cf_event["latest_report_period"] = pd.to_datetime(
        cf_event["max_report_period_int"].astype(str),
        format="%Y%m%d",
        errors="coerce",
    )
    cf_event = cf_event[["instrument", "ann_dt", "latest_report_period"]].sort_values(
        ["ann_dt", "instrument"]
    )

    right_cf = cf[
        ["ann_dt", "instrument", "report_period", "ocf_cum", "capex_cum"]
    ].copy().sort_values(["ann_dt", "instrument", "report_period"])

    # ------------------------------------------------------------------
    # 5. 将最新可用报告期按公告日对齐到日频面板
    # ------------------------------------------------------------------
    panel_sorted = panel.sort_values(["date", "instrument"]).reset_index(drop=True)
    panel_r = pd.merge_asof(
        panel_sorted,
        cf_event,
        left_on="date",
        right_on="ann_dt",
        by="instrument",
        direction="backward",
    )
    panel_r = panel_r.drop(columns=["ann_dt"], errors="ignore")

    # 初始化累计值列
    for col in [
        "ocf_cur",
        "capex_cur",
        "ocf_prev_same",
        "capex_prev_same",
        "ocf_prev_q4",
        "capex_prev_q4",
    ]:
        panel_r[col] = float("nan")

    # 5.1 当前最新报告期的累计值（取观察日已公告的最新版本）
    mask_cur = panel_r["latest_report_period"].notna()
    if mask_cur.any():
        left_cur = panel_r.loc[
            mask_cur, ["date", "instrument", "latest_report_period"]
        ].copy()
        left_cur["report_period"] = left_cur["latest_report_period"]
        left_cur["_idx"] = left_cur.index
        left_cur = left_cur.sort_values(["date", "instrument", "report_period"])

        merged_cur = pd.merge_asof(
            left_cur,
            right_cf,
            left_on="date",
            right_on="ann_dt",
            by=["instrument", "report_period"],
            direction="backward",
        )
        merged_cur = merged_cur.set_index("_idx")

        panel_r.loc[merged_cur.index, "ocf_cur"] = merged_cur["ocf_cum"]
        panel_r.loc[merged_cur.index, "capex_cur"] = merged_cur["capex_cum"]

    # 5.2 对 Q1、Q2、Q3，需要上年同期和上年 Q4 的累计值
    panel_r["quarter"] = panel_r["latest_report_period"].dt.quarter
    mask_prior = panel_r["latest_report_period"].notna() & panel_r["quarter"].isin(
        [1, 2, 3]
    )

    if mask_prior.any():
        # 上年同期
        left_ps = panel_r.loc[
            mask_prior, ["date", "instrument", "latest_report_period"]
        ].copy()
        left_ps["report_period"] = left_ps["latest_report_period"] - pd.DateOffset(years=1)
        left_ps = left_ps.dropna(subset=["report_period"])
        left_ps["_idx"] = left_ps.index
        left_ps = left_ps.sort_values(["date", "instrument", "report_period"])

        merged_ps = pd.merge_asof(
            left_ps,
            right_cf,
            left_on="date",
            right_on="ann_dt",
            by=["instrument", "report_period"],
            direction="backward",
        )
        merged_ps = merged_ps.set_index("_idx")

        panel_r.loc[merged_ps.index, "ocf_prev_same"] = merged_ps["ocf_cum"]
        panel_r.loc[merged_ps.index, "capex_prev_same"] = merged_ps["capex_cum"]

        # 上年 Q4
        left_pq4 = panel_r.loc[
            mask_prior, ["date", "instrument", "latest_report_period"]
        ].copy()
        prev_year = left_pq4["latest_report_period"].dt.year.sub(1)
        prev_year_str = prev_year.round().astype("Int64").astype(str)
        left_pq4["report_period"] = pd.to_datetime(
            prev_year_str + "-12-31", errors="coerce"
        )
        left_pq4 = left_pq4.dropna(subset=["report_period"])
        left_pq4["_idx"] = left_pq4.index
        left_pq4 = left_pq4.sort_values(["date", "instrument", "report_period"])

        merged_pq4 = pd.merge_asof(
            left_pq4,
            right_cf,
            left_on="date",
            right_on="ann_dt",
            by=["instrument", "report_period"],
            direction="backward",
        )
        merged_pq4 = merged_pq4.set_index("_idx")

        panel_r.loc[merged_pq4.index, "ocf_prev_q4"] = merged_pq4["ocf_cum"]
        panel_r.loc[merged_pq4.index, "capex_prev_q4"] = merged_pq4["capex_cum"]

    # ------------------------------------------------------------------
    # 6. 计算 TTM 自由现金流
    # ------------------------------------------------------------------
    panel_r["ttm_ocf"] = float("nan")
    panel_r["ttm_capex"] = float("nan")

    # Q4：全年累计即 TTM
    mask_q4 = panel_r["latest_report_period"].notna() & (panel_r["quarter"] == 4)
    panel_r.loc[mask_q4, "ttm_ocf"] = panel_r.loc[mask_q4, "ocf_cur"]
    panel_r.loc[mask_q4, "ttm_capex"] = panel_r.loc[mask_q4, "capex_cur"]

    # Q1-Q3：C(当前季度) + C(上年Q4) - C(上年同期)
    if mask_prior.any():
        panel_r.loc[mask_prior, "ttm_ocf"] = (
            panel_r.loc[mask_prior, "ocf_cur"]
            + panel_r.loc[mask_prior, "ocf_prev_q4"]
            - panel_r.loc[mask_prior, "ocf_prev_same"]
        )
        panel_r.loc[mask_prior, "ttm_capex"] = (
            panel_r.loc[mask_prior, "capex_cur"]
            + panel_r.loc[mask_prior, "capex_prev_q4"]
            - panel_r.loc[mask_prior, "capex_prev_same"]
        )

    panel_r["free_cash_flow_ttm"] = panel_r["ttm_ocf"] - panel_r["ttm_capex"]

    # ------------------------------------------------------------------
    # 7. 自由现金流市值比与横截面排名
    # ------------------------------------------------------------------
    panel_r["fcf_yield"] = panel_r["free_cash_flow_ttm"] / panel_r[
        "total_market_cap"
    ].where(panel_r["total_market_cap"] != 0)

    # 非有限值转为缺失
    panel_r["fcf_yield"] = panel_r["fcf_yield"].replace(
        [float("inf"), float("-inf")], float("nan")
    )
    panel_r["dividend_yield"] = panel_r["dividend_yield"].replace(
        [float("inf"), float("-inf")], float("nan")
    )

    panel_r["dividend_yield"] = pd.to_numeric(
        panel_r["dividend_yield"], errors="coerce"
    )
    panel_r["fcf_yield"] = pd.to_numeric(panel_r["fcf_yield"], errors="coerce")

    div_count = panel_r.groupby("date")["dividend_yield"].transform("count")
    fcf_count = panel_r.groupby("date")["fcf_yield"].transform("count")

    panel_r["div_rank"] = panel_r.groupby("date")["dividend_yield"].rank(
        method="average", pct=True, ascending=True
    )
    panel_r["fcf_rank"] = panel_r.groupby("date")["fcf_yield"].rank(
        method="average", pct=True, ascending=True
    )

    panel_r.loc[div_count < 5, "div_rank"] = float("nan")
    panel_r.loc[fcf_count < 5, "fcf_rank"] = float("nan")

    panel_r["factor"] = panel_r["div_rank"] * panel_r["fcf_rank"]

    # ------------------------------------------------------------------
    # 8. 输出
    # ------------------------------------------------------------------
    out = panel_r[["date", "instrument", "factor"]].copy()
    out = out[out["date"] >= pd.Timestamp("2020-01-01")]
    out = out.sort_values(["date", "instrument"]).reset_index(drop=True)

    return out[["date", "instrument", "factor"]]
