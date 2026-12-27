# 逻辑构造；使用配套 Wind SQL 的输出。
# 假设/待确认：有息债务以短期借款、长期借款和应付债券合计代理。
# 假设/待确认：股东权益为资产负债表账面权益。
# 假设/待确认：融资净买入比例是流动性/融资条件的A股日频代理。
# 假设/待确认：2020-01-01之前数据不读取。

import pandas as pd


def _parse_datetime(s):
    """将 Wind 日期列统一转换为 datetime，兼容整数、字符串及日期格式。"""
    if pd.api.types.is_datetime64_any_dtype(s):
        return pd.to_datetime(s, errors="coerce")
    s_str = s.astype("string").str.strip()
    return pd.to_datetime(s_str, errors="coerce", format="mixed")


def _to_numeric(s):
    """将数值列转换为 float，无法转换的置为 NaN。"""
    return pd.to_numeric(s, errors="coerce")


def compute_LeverageLiquiditySensitivity(df):
    """
    计算 LeverageLiquiditySensitivity 因子。

    公式：
        SAFE_DIV(NET_DEBT, EQUITY) * MARGIN_NET_BUY_RATIO

    其中：
        NET_DEBT = 短期借款 + 长期借款 + 应付债券 - 货币资金
        EQUITY = 股东权益合计（含少数股东权益）
        MARGIN_NET_BUY_RATIO = 全市场融资净买入额 / 全市场日成交额

    财务数据仅保留合并报表口径（Wind statement_type = 408001000），
    按证券和报告期选择观察日当时已公告的最新报告期及该报告期的最新可得版本；
    债务分项、货币资金或权益缺失时均保持缺失，不回退到旧报告期，最终因子缺失并剔除。
    融资净买入比例为日频全市场比例，按交易日对齐。
    """
    required_columns = {
        "AShareBalanceSheet": [
            "s_info_windcode",
            "report_period",
            "ann_dt",
            "actual_ann_dt",
            "statement_type",
            "st_borrow",
            "lt_borrow",
            "bonds_payable",
            "monetary_cap",
            "tot_shrhldr_eqy_incl_min_int",
        ],
        "AShareMarginTrade": [
            "s_info_windcode",
            "trade_dt",
            "s_margin_purchwithborrowmoney",
            "s_margin_repaymenttobroker",
        ],
        "AShareEODPrices": [
            "s_info_windcode",
            "trade_dt",
            "s_dq_amount",
        ],
        "AShareCalendar": ["trade_days"],
    }

    for table, cols in required_columns.items():
        if table not in df:
            raise KeyError(f"缺少输入表: {table}")
        missing = [c for c in cols if c not in df[table].columns]
        if missing:
            raise KeyError(f"表 {table} 缺少列: {missing}")

    start_date = pd.Timestamp("2020-01-01")
    empty_result = pd.DataFrame(columns=["date", "instrument", "factor"])

    # ------------------------------------------------------------------
    # 1. 交易日历
    # ------------------------------------------------------------------
    cal = df["AShareCalendar"].copy()
    cal["trade_days"] = _parse_datetime(cal["trade_days"])
    cal = cal.dropna(subset=["trade_days"])
    cal = cal[cal["trade_days"] >= start_date]
    calendar_dates = (
        cal["trade_days"].drop_duplicates().sort_values().reset_index(drop=True)
    )
    if calendar_dates.empty:
        return empty_result

    # ------------------------------------------------------------------
    # 2. 全市场融资净买入额
    # ------------------------------------------------------------------
    margin = df["AShareMarginTrade"].copy()
    margin["trade_dt"] = _parse_datetime(margin["trade_dt"])
    margin = margin.dropna(subset=["trade_dt"])
    margin = margin[margin["trade_dt"] >= start_date]
    margin["s_margin_purchwithborrowmoney"] = _to_numeric(
        margin["s_margin_purchwithborrowmoney"]
    )
    margin["s_margin_repaymenttobroker"] = _to_numeric(
        margin["s_margin_repaymenttobroker"]
    )
    margin["net_buy"] = (
        margin["s_margin_purchwithborrowmoney"]
        - margin["s_margin_repaymenttobroker"]
    )
    margin_agg = (
        margin.groupby("trade_dt", as_index=False)["net_buy"]
        .sum(min_count=1)
        .rename(columns={"net_buy": "margin_net_buy"})
    )

    # ------------------------------------------------------------------
    # 3. 全市场日成交额
    # ------------------------------------------------------------------
    eod = df["AShareEODPrices"].copy()
    eod["trade_dt"] = _parse_datetime(eod["trade_dt"])
    eod = eod.dropna(subset=["trade_dt"])
    eod = eod[eod["trade_dt"] >= start_date]
    eod["s_dq_amount"] = _to_numeric(eod["s_dq_amount"])
    eod_agg = (
        eod.groupby("trade_dt", as_index=False)["s_dq_amount"]
        .sum(min_count=1)
        .rename(columns={"s_dq_amount": "total_amount"})
    )

    # ------------------------------------------------------------------
    # 4. 融资净买入占全市场成交额比例
    # ------------------------------------------------------------------
    ratio = margin_agg.merge(eod_agg, on="trade_dt", how="inner")
    denom = ratio["total_amount"].where(ratio["total_amount"] != 0)
    ratio["margin_ratio"] = ratio["margin_net_buy"] / denom
    ratio["margin_ratio"] = ratio["margin_ratio"].replace(
        [float("inf"), float("-inf")], float("nan")
    )
    ratio = ratio.dropna(subset=["margin_ratio"])
    ratio = ratio.rename(columns={"trade_dt": "date"})[["date", "margin_ratio"]]

    # 仅保留交易日历中且融资比例可得的观察日
    obs = calendar_dates.to_frame(name="date").merge(ratio, on="date", how="left")
    obs = obs.dropna(subset=["margin_ratio"])
    obs = obs.sort_values("date").reset_index(drop=True)
    if obs.empty:
        return empty_result
    obs_dates = obs["date"].drop_duplicates().sort_values().reset_index(drop=True)

    # ------------------------------------------------------------------
    # 5. 资产负债表：合并报表口径、派生 NET_DEBT / EQUITY
    # ------------------------------------------------------------------
    bs = df["AShareBalanceSheet"].copy()
    bs["instrument"] = bs["s_info_windcode"].astype("string").str.strip()
    bs["report_period"] = _parse_datetime(bs["report_period"])
    bs["ann_dt"] = _parse_datetime(bs["ann_dt"])
    bs["actual_ann_dt"] = _parse_datetime(bs["actual_ann_dt"])

    # 明确保留合并报表口径。Wind 合并报表 statement_type 为 408001000。
    # 先做字符串规范化，避免数值型枚举被 astype 成带 .0 的形式。
    bs["statement_type"] = (
        bs["statement_type"]
        .astype("string")
        .str.strip()
        .str.replace(r"\.0$", "", regex=True)
    )
    bs = bs[bs["statement_type"] == "408001000"].copy()
    if bs.empty:
        return empty_result

    # 仅使用实际公告日判断已公告可得时间；实际公告日缺失时剔除，不以计划公告日替代。
    bs = bs.dropna(subset=["instrument", "report_period", "actual_ann_dt"])
    bs["avail_date"] = bs["actual_ann_dt"]
    bs = bs[bs["avail_date"] >= start_date]
    if bs.empty:
        return empty_result
    bs["instrument"] = bs["instrument"].astype(str)

    for c in [
        "st_borrow",
        "lt_borrow",
        "bonds_payable",
        "monetary_cap",
        "tot_shrhldr_eqy_incl_min_int",
    ]:
        bs[c] = _to_numeric(bs[c])

    # 债务分项缺失保持缺失，从而 NET_DEBT 缺失；货币资金和权益同样保持缺失语义。
    bs["net_debt"] = (
        bs["st_borrow"] + bs["lt_borrow"] + bs["bonds_payable"]
        - bs["monetary_cap"]
    )
    bs["equity"] = bs["tot_shrhldr_eqy_incl_min_int"]

    # 同一报告期同一公告日只保留一个确定性版本
    bs = bs.sort_values(
        ["instrument", "report_period", "avail_date", "ann_dt"],
        na_position="first",
    )
    bs = bs.drop_duplicates(
        subset=["instrument", "report_period", "avail_date"], keep="last"
    )

    # 按公告时间推进，确保报告期不因旧报告期修正版而倒退。
    # 同一报告期的后续修正版可以保留，并在日频对齐时按公告时间取最新版本。
    bs = bs.sort_values(
        ["instrument", "avail_date", "report_period", "ann_dt"],
        na_position="first",
    ).reset_index(drop=True)
    bs["_cummax"] = bs.groupby("instrument", sort=False)["report_period"].cummax()
    bs["_prev_max"] = bs.groupby("instrument", sort=False)["_cummax"].shift(1)
    bs_sel = bs.loc[
        bs["_prev_max"].isna() | (bs["report_period"] >= bs["_prev_max"])
    ].copy()

    # 同一公告日若出现多个报告期（例如新报告期与旧报告期修正同日），保留报告期最大的版本
    bs_sel = bs_sel.sort_values(
        ["instrument", "avail_date", "report_period", "ann_dt"],
        na_position="first",
    )
    bs_sel = bs_sel.drop_duplicates(subset=["instrument", "avail_date"], keep="last")

    fin_events = bs_sel[
        ["instrument", "avail_date", "report_period", "net_debt", "equity"]
    ].copy()
    if fin_events.empty:
        return empty_result

    # ------------------------------------------------------------------
    # 6. 构建日频面板：仅从每个证券首次可得公告日之后开始
    # ------------------------------------------------------------------
    first_avail = (
        fin_events.groupby("instrument", as_index=False)["avail_date"]
        .min()
        .rename(columns={"avail_date": "_first_avail"})
    )
    instruments = (
        fin_events["instrument"].drop_duplicates().sort_values().reset_index(drop=True)
    )
    if instruments.empty:
        return empty_result

    panel = pd.MultiIndex.from_product(
        [obs_dates, instruments], names=["date", "instrument"]
    ).to_frame(index=False)
    panel = panel.merge(first_avail, on="instrument", how="left")
    panel = panel[panel["date"] >= panel["_first_avail"]].copy()
    panel = panel.drop(columns=["_first_avail"])
    if panel.empty:
        return empty_result

    panel = panel.merge(obs[["date", "margin_ratio"]], on="date", how="left")

    # merge_asof 前双方均按时间键第一、证券第二全局升序排列
    panel = panel.sort_values(
        ["date", "instrument"], kind="mergesort"
    ).reset_index(drop=True)
    fin_events = fin_events.sort_values(
        ["avail_date", "instrument"], kind="mergesort"
    ).reset_index(drop=True)

    panel = pd.merge_asof(
        panel,
        fin_events,
        left_on="date",
        right_on="avail_date",
        by="instrument",
        direction="backward",
        allow_exact_matches=True,
    )

    # ------------------------------------------------------------------
    # 7. SAFE_DIV(NET_DEBT, EQUITY) * MARGIN_NET_BUY_RATIO
    # ------------------------------------------------------------------
    equity_den = panel["equity"].where(panel["equity"] != 0)
    panel["leverage"] = panel["net_debt"] / equity_den
    panel["leverage"] = panel["leverage"].replace(
        [float("inf"), float("-inf")], float("nan")
    )

    panel["factor"] = panel["leverage"] * panel["margin_ratio"]
    panel["factor"] = panel["factor"].replace(
        [float("inf"), float("-inf")], float("nan")
    )

    # 最新已公告报告期若 NET_DEBT 或 EQUITY 缺失，则因子缺失，不回退旧报告期
    out = panel.dropna(subset=["factor"])[["date", "instrument", "factor"]].copy()
    out = out.sort_values(["date", "instrument"]).reset_index(drop=True)
    return out
