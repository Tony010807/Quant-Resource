# 逻辑构造；使用配套 Wind SQL 的输出。
# 假设/待确认：Commercial property rental/leasing segment revenue from AShareSalesSegment is a feasible proxy for rental-type cash-flow exposure; occupancy and tenant sales data are not assumed available in Wind A-share tables.
# 假设/待确认：Annual report values are used instead of a TTM source because the previous TTM physical path failed Oracle precheck; the latest consolidated annual report available at the observation date is used to avoid look-ahead.
# 假设/待确认：If net profit attributable to parent or total operating revenue is non-positive, the ratio is treated as missing rather than assigned an artificial value.
# 假设/待确认：Dividend per share and close price must be on the same share basis; if share-capital changes prevent that alignment, the observation is treated as missing.
# 假设/待确认：The product form is a research convention for ranking the joint condition of high dividend yield, cash-flow support and commercial rental exposure; no fitted weights or backtest-based parameters are used.
# 假设/待确认：Segment classification must identify rental or leasing main-business items from reported segment data; company names, fixed security codes, industry membership and case values are not used as filters or constants.
# 假设/待确认：Operating cash flow may be negative; the cash-conversion ratio then lowers the signal, while missing operating cash flow makes the factor missing.
# 假设/待确认：Report period, announcement date and statement type are used only for availability alignment upstream; they are not additional economic signals.

import pandas as pd


def _to_date(series):
    """把 Wind 日期字段统一转换为规范化的 pandas Timestamp。"""
    s = series.astype("string").str.strip().str.replace(r"\.0$", "", regex=True)
    return pd.to_datetime(s, errors="coerce").dt.normalize()


def _norm_enum(series):
    """枚举/代码字段仅做字符串规范化，不把文字状态转成数字。"""
    s = series.astype("string").str.strip().str.lower()
    return s.str.replace(r"\.0$", "", regex=True)


def _is_consolidated(series):
    """筛选合并报表口径；兼容代码与中文文本两种表达。"""
    s = _norm_enum(series)
    return s.eq("408001000") | s.str.contains("合并", regex=False, na=False)


def _commercial_rental_mask(item, itemcode):
    """
    识别商业物业租赁/出租类主营分部。

    同时结合分部项目名称与分部项目代码，并要求出现商业物业语境和租赁语境；
    排除融资租赁、设备租赁、车辆/船舶/飞机等非商业物业租赁。
    """
    item_s = item.astype("string").fillna("").str.lower()
    code_s = itemcode.astype("string").fillna("").str.lower()
    combined = item_s.str.cat(code_s, sep=" ")

    rental_terms = r"租赁|出租|租金|经营租赁|租"
    commercial_terms = (
        r"商业|物业|地产|购物中心|商场|写字楼|商铺|"
        r"投资性房地产|投资物业|房屋|租赁物业"
    )
    exclude_terms = (
        r"融资租赁|设备租赁|机器|机械|车辆|汽车|船舶|飞机|"
        r"器械|通讯|软件|技术|售后回租|经营租入"
    )

    return (
        combined.str.contains(rental_terms, regex=True, na=False)
        & combined.str.contains(commercial_terms, regex=True, na=False)
        & ~combined.str.contains(exclude_terms, regex=True, na=False)
    )


def compute_CommercialRentalDividendQuality(df):
    """
    计算 CommercialRentalDividendQuality 因子。

    因子公式：
        (DIVIDEND_PER_SHARE / CLOSE_PRICE)
        * (OPERATING_CASH_FLOW / NET_PROFIT)
        * (COMMERCIAL_RENTAL_REVENUE / TOTAL_OPERATING_REVENUE)

    变量口径：
    - DIVIDEND_PER_SHARE：
      观察日可得的、最近已完成财年的最新公告每股税前现金分红。
    - CLOSE_PRICE：
      观察日收盘价，日频。
    - OPERATING_CASH_FLOW：
      观察日可得的最新年度合并报告经营活动现金流量净额。
    - NET_PROFIT：
      与 OPERATING_CASH_FLOW 同一报告期的归母净利润，且观察日已公告；
      仅当为正数时参与计算。
    - COMMERCIAL_RENTAL_REVENUE：
      观察日可得的最新年度报告中，商业物业租赁/出租类主营分部收入合计。
    - TOTAL_OPERATING_REVENUE：
      与 COMMERCIAL_RENTAL_REVENUE 同一报告期的营业总收入，
      取观察日可得的最新合并报表版本；仅当为正数时参与计算。

    输出仅包含 date、instrument、factor 三列，日频，2020-01-01 起。
    """

    required_columns = {
        "AShareEODPrices": ["s_info_windcode", "trade_dt", "s_dq_close"],
        "AShareDividend": [
            "s_info_windcode",
            "report_period",
            "ann_dt",
            "ex_dt",
            "cash_dvd_per_sh_pre_tax",
            "s_div_progress",
            "is_changed",
        ],
        "AShareCashFlow": [
            "s_info_windcode",
            "report_period",
            "statement_type",
            "actual_ann_dt",
            "opdate",
            "net_cash_flows_oper_act",
        ],
        "AShareIncome": [
            "s_info_windcode",
            "report_period",
            "statement_type",
            "actual_ann_dt",
            "opdate",
            "net_profit_excl_min_int_inc",
            "tot_oper_rev",
        ],
        "AShareSalesSegment": [
            "s_info_windcode",
            "report_period",
            "s_segment_item",
            "s_segment_itemcode",
            "s_segment_sales",
        ],
        "AShareCalendar": ["trade_days"],
    }

    for table, cols in required_columns.items():
        if table not in df:
            raise ValueError(f"缺少原始表：{table}")
        missing_cols = [c for c in cols if c not in df[table].columns]
        if missing_cols:
            raise ValueError(f"表 {table} 缺少字段：{missing_cols}")

    prices = df["AShareEODPrices"][
        ["s_info_windcode", "trade_dt", "s_dq_close"]
    ].copy()
    dividends = df["AShareDividend"][
        [
            "s_info_windcode",
            "report_period",
            "ann_dt",
            "ex_dt",
            "cash_dvd_per_sh_pre_tax",
            "s_div_progress",
            "is_changed",
        ]
    ].copy()
    cashflow = df["AShareCashFlow"][
        [
            "s_info_windcode",
            "report_period",
            "statement_type",
            "actual_ann_dt",
            "opdate",
            "net_cash_flows_oper_act",
        ]
    ].copy()
    income = df["AShareIncome"][
        [
            "s_info_windcode",
            "report_period",
            "statement_type",
            "actual_ann_dt",
            "opdate",
            "net_profit_excl_min_int_inc",
            "tot_oper_rev",
        ]
    ].copy()
    segments = df["AShareSalesSegment"][
        [
            "s_info_windcode",
            "report_period",
            "s_segment_item",
            "s_segment_itemcode",
            "s_segment_sales",
        ]
    ].copy()
    calendar = df["AShareCalendar"][["trade_days"]].copy()

    prices["trade_dt"] = _to_date(prices["trade_dt"])
    dividends["report_period"] = _to_date(dividends["report_period"])
    dividends["ann_dt"] = _to_date(dividends["ann_dt"])
    dividends["ex_dt"] = _to_date(dividends["ex_dt"])
    cashflow["report_period"] = _to_date(cashflow["report_period"])
    cashflow["actual_ann_dt"] = _to_date(cashflow["actual_ann_dt"])
    cashflow["opdate"] = _to_date(cashflow["opdate"])
    income["report_period"] = _to_date(income["report_period"])
    income["actual_ann_dt"] = _to_date(income["actual_ann_dt"])
    income["opdate"] = _to_date(income["opdate"])
    segments["report_period"] = _to_date(segments["report_period"])
    calendar["trade_days"] = _to_date(calendar["trade_days"])

    start_date = pd.Timestamp("2020-01-01")
    prices_valid = prices.dropna(subset=["s_info_windcode", "trade_dt"]).copy()
    if prices_valid.empty:
        return pd.DataFrame(columns=["date", "instrument", "factor"])

    end_date = prices_valid["trade_dt"].max()
    if pd.isna(end_date) or end_date < start_date:
        return pd.DataFrame(columns=["date", "instrument", "factor"])

    trade_days = (
        calendar.loc[
            (calendar["trade_days"] >= start_date)
            & (calendar["trade_days"] <= end_date),
            "trade_days",
        ]
        .dropna()
        .drop_duplicates()
        .sort_values()
        .reset_index(drop=True)
    )
    if trade_days.empty:
        return pd.DataFrame(columns=["date", "instrument", "factor"])

    instruments = (
        prices_valid.loc[
            prices_valid["trade_dt"] >= start_date, "s_info_windcode"
        ]
        .dropna()
        .drop_duplicates()
        .sort_values()
        .reset_index(drop=True)
    )
    if instruments.empty:
        return pd.DataFrame(columns=["date", "instrument", "factor"])

    panel = pd.MultiIndex.from_product(
        [trade_days, instruments], names=["date", "instrument"]
    ).to_frame(index=False)

    # 收盘价对齐
    prices_dedup = prices_valid[
        ["s_info_windcode", "trade_dt", "s_dq_close"]
    ].rename(columns={"s_info_windcode": "instrument", "trade_dt": "date"})
    prices_dedup["CLOSE_PRICE"] = pd.to_numeric(
        prices_dedup["s_dq_close"], errors="coerce"
    )
    prices_dedup = (
        prices_dedup.sort_values(["date", "instrument"])
        .drop_duplicates(subset=["date", "instrument"], keep="last")
    )
    panel = panel.merge(
        prices_dedup[["date", "instrument", "CLOSE_PRICE"]],
        on=["date", "instrument"],
        how="left",
    )

    # 股息：最近已完成财年的最新公告常规现金分红
    div = dividends.dropna(
        subset=["s_info_windcode", "report_period", "ann_dt"]
    ).copy()
    div = div[
        (div["report_period"].dt.month == 12)
        & (div["report_period"].dt.day == 31)
    ].copy()
    div["cash_dvd_per_sh_pre_tax"] = pd.to_numeric(
        div["cash_dvd_per_sh_pre_tax"], errors="coerce"
    )
    div = div.dropna(subset=["cash_dvd_per_sh_pre_tax"]).copy()
    div = div[div["cash_dvd_per_sh_pre_tax"] >= 0].copy()

    progress_norm = _norm_enum(div["s_div_progress"])
    changed_norm = _norm_enum(div["is_changed"])
    invalid_text = (
        progress_norm.str.contains(
            "取消|终止|停止|失效|否决|未通过|不实施|不分配|特别|特殊",
            regex=True,
            na=False,
        )
        | changed_norm.str.contains(
            "取消|终止|停止|失效|否决|未通过|不实施|不分配|特别|特殊",
            regex=True,
            na=False,
        )
    )
    div = div.loc[~invalid_text].copy()

    div["progress_norm"] = _norm_enum(div["s_div_progress"])
    div["changed_norm"] = _norm_enum(div["is_changed"])
    div["changed_priority"] = (
        div["changed_norm"]
        .map(lambda x: 0 if x in ("0", "否", "false", "no", "n") else 1)
        .fillna(1)
    )
    div = div.rename(
        columns={
            "s_info_windcode": "instrument",
            "cash_dvd_per_sh_pre_tax": "DIVIDEND_PER_SHARE",
        }
    )
    div = div[
        [
            "instrument",
            "report_period",
            "ann_dt",
            "DIVIDEND_PER_SHARE",
            "changed_priority",
        ]
    ].copy()
    div = (
        div.sort_values(
            ["instrument", "report_period", "ann_dt", "changed_priority"]
        )
        .drop_duplicates(
            subset=["instrument", "report_period", "ann_dt"], keep="first"
        )
    )

    panel["target_report_period"] = pd.to_datetime(
        (panel["date"].dt.year - 1).astype(str) + "-12-31",
        errors="coerce",
    )
    panel_div = panel[
        ["date", "instrument", "target_report_period"]
    ].merge(
        div,
        left_on=["instrument", "target_report_period"],
        right_on=["instrument", "report_period"],
        how="left",
    )
    panel_div = panel_div[
        panel_div["ann_dt"].isna() | (panel_div["ann_dt"] <= panel_div["date"])
    ].copy()
    panel_div = (
        panel_div.sort_values(
            ["date", "instrument", "ann_dt", "changed_priority"]
        )
        .drop_duplicates(subset=["date", "instrument"], keep="last")
    )
    panel = panel.merge(
        panel_div[["date", "instrument", "DIVIDEND_PER_SHARE"]],
        on=["date", "instrument"],
        how="left",
    )

    # 现金流：只看年度合并报表；先确定观察日可得的最新报告期，再取该报告期截至观察日的最新版本
    cf = cashflow.dropna(
        subset=["s_info_windcode", "report_period", "actual_ann_dt"]
    ).copy()
    cf = cf[
        (cf["report_period"].dt.month == 12)
        & (cf["report_period"].dt.day == 31)
    ].copy()
    cf = cf.loc[_is_consolidated(cf["statement_type"])].copy()
    cf["net_cash_flows_oper_act"] = pd.to_numeric(
        cf["net_cash_flows_oper_act"], errors="coerce"
    )
    cf = cf.rename(
        columns={
            "s_info_windcode": "instrument",
            "actual_ann_dt": "cf_ann_dt",
            "net_cash_flows_oper_act": "OPERATING_CASH_FLOW",
        }
    )
    cf_versions = cf[
        ["instrument", "report_period", "cf_ann_dt", "OPERATING_CASH_FLOW"]
    ].copy()

    if cf_versions.empty:
        cf_period = pd.DataFrame(
            columns=["instrument", "report_period", "cf_period_avail_dt"]
        )
    else:
        cf_period = (
            cf_versions.groupby(["instrument", "report_period"], as_index=False)[
                "cf_ann_dt"
            ]
            .min()
            .rename(columns={"cf_ann_dt": "cf_period_avail_dt"})
        )

    cf_period_sorted = cf_period.sort_values(
        ["cf_period_avail_dt", "instrument", "report_period"]
    ).reset_index(drop=True)
    panel_cf = (
        panel[["date", "instrument"]]
        .sort_values(["date", "instrument"])
        .reset_index(drop=True)
    )
    panel_cf = pd.merge_asof(
        panel_cf,
        cf_period_sorted,
        left_on="date",
        right_on="cf_period_avail_dt",
        by="instrument",
        direction="backward",
        allow_exact_matches=True,
    )
    panel_cf = panel_cf.merge(
        cf_versions, on=["instrument", "report_period"], how="left"
    )
    panel_cf = panel_cf[
        panel_cf["cf_ann_dt"].isna()
        | (panel_cf["cf_ann_dt"] <= panel_cf["date"])
    ].copy()
    panel_cf = (
        panel_cf.sort_values(["date", "instrument", "cf_ann_dt"])
        .drop_duplicates(subset=["date", "instrument"], keep="last")
        .rename(columns={"report_period": "cf_report_period"})
    )
    panel = panel.merge(
        panel_cf[
            [
                "date",
                "instrument",
                "cf_report_period",
                "OPERATING_CASH_FLOW",
            ]
        ],
        on=["date", "instrument"],
        how="left",
    )

    # 利润表：用于同一报告期归母净利润，以及分部报告期对应的营业总收入
    inc = income.dropna(
        subset=["s_info_windcode", "report_period", "actual_ann_dt"]
    ).copy()
    inc = inc[
        (inc["report_period"].dt.month == 12)
        & (inc["report_period"].dt.day == 31)
    ].copy()
    inc = inc.loc[_is_consolidated(inc["statement_type"])].copy()
    inc["net_profit_excl_min_int_inc"] = pd.to_numeric(
        inc["net_profit_excl_min_int_inc"], errors="coerce"
    )
    inc["tot_oper_rev"] = pd.to_numeric(inc["tot_oper_rev"], errors="coerce")
    inc = inc.rename(
        columns={
            "s_info_windcode": "instrument",
            "actual_ann_dt": "inc_ann_dt",
            "net_profit_excl_min_int_inc": "NET_PROFIT",
            "tot_oper_rev": "TOTAL_OPERATING_REVENUE",
        }
    )
    inc_versions = inc[
        [
            "instrument",
            "report_period",
            "inc_ann_dt",
            "NET_PROFIT",
            "TOTAL_OPERATING_REVENUE",
        ]
    ].copy()

    # 归母净利润：与现金流报告期相同，取观察日可得的最新合并报表版本
    panel_np = panel[
        ["date", "instrument", "cf_report_period"]
    ].rename(columns={"cf_report_period": "report_period"})
    panel_np = panel_np.merge(
        inc_versions, on=["instrument", "report_period"], how="left"
    )
    panel_np = panel_np[
        panel_np["inc_ann_dt"].isna()
        | (panel_np["inc_ann_dt"] <= panel_np["date"])
    ].copy()
    panel_np = (
        panel_np.sort_values(["date", "instrument", "inc_ann_dt"])
        .drop_duplicates(subset=["date", "instrument"], keep="last")
    )
    panel = panel.merge(
        panel_np[["date", "instrument", "NET_PROFIT"]],
        on=["date", "instrument"],
        how="left",
    )

    # 分部收入：先确定观察日可得的最新年度分部报告期，再取该报告期商业物业租赁收入
    seg = segments.dropna(
        subset=["s_info_windcode", "report_period"]
    ).copy()
    seg = seg[
        (seg["report_period"].dt.month == 12)
        & (seg["report_period"].dt.day == 31)
    ].copy()
    seg["s_segment_sales"] = pd.to_numeric(
        seg["s_segment_sales"], errors="coerce"
    )
    seg = seg.rename(columns={"s_info_windcode": "instrument"})

    seg_periods = seg[["instrument", "report_period"]].drop_duplicates().copy()

    rental_mask = _commercial_rental_mask(
        seg["s_segment_item"], seg["s_segment_itemcode"]
    )
    seg_rental = seg.loc[rental_mask & seg["s_segment_sales"].notna()].copy()
    if seg_rental.empty:
        rental_agg = pd.DataFrame(
            columns=[
                "instrument",
                "report_period",
                "COMMERCIAL_RENTAL_REVENUE",
            ]
        )
    else:
        rental_agg = (
            seg_rental.groupby(["instrument", "report_period"], as_index=False)[
                "s_segment_sales"
            ]
            .sum()
            .rename(columns={"s_segment_sales": "COMMERCIAL_RENTAL_REVENUE"})
        )

    seg_periods = seg_periods.merge(
        rental_agg, on=["instrument", "report_period"], how="left"
    )

    if inc_versions.empty:
        inc_period = pd.DataFrame(
            columns=["instrument", "report_period", "seg_avail_dt"]
        )
    else:
        inc_period = (
            inc_versions.groupby(["instrument", "report_period"], as_index=False)[
                "inc_ann_dt"
            ]
            .min()
            .rename(columns={"inc_ann_dt": "seg_avail_dt"})
        )

    seg_periods = seg_periods.merge(
        inc_period, on=["instrument", "report_period"], how="left"
    )
    seg_avail = (
        seg_periods.dropna(subset=["seg_avail_dt"])
        .sort_values(["seg_avail_dt", "instrument", "report_period"])
        .reset_index(drop=True)
    )

    panel_seg = (
        panel[["date", "instrument"]]
        .sort_values(["date", "instrument"])
        .reset_index(drop=True)
    )
    panel_seg = pd.merge_asof(
        panel_seg,
        seg_avail,
        left_on="date",
        right_on="seg_avail_dt",
        by="instrument",
        direction="backward",
        allow_exact_matches=True,
    )

    # 同一分部报告期的营业总收入：取观察日可得的最新合并报表版本；
    # 若该报告期营业总收入缺失，则保留缺失，不回退到更早报告期。
    panel_seg = panel_seg.merge(
        inc_versions[
            [
                "instrument",
                "report_period",
                "inc_ann_dt",
                "TOTAL_OPERATING_REVENUE",
            ]
        ],
        on=["instrument", "report_period"],
        how="left",
    )
    panel_seg = panel_seg[
        panel_seg["inc_ann_dt"].isna()
        | (panel_seg["inc_ann_dt"] <= panel_seg["date"])
    ].copy()
    panel_seg = (
        panel_seg.sort_values(["date", "instrument", "inc_ann_dt"])
        .drop_duplicates(subset=["date", "instrument"], keep="last")
    )
    panel = panel.merge(
        panel_seg[
            [
                "date",
                "instrument",
                "COMMERCIAL_RENTAL_REVENUE",
                "TOTAL_OPERATING_REVENUE",
            ]
        ],
        on=["date", "instrument"],
        how="left",
    )

    # 因子计算
    close_price = pd.to_numeric(panel["CLOSE_PRICE"], errors="coerce")
    dividend_per_share = pd.to_numeric(
        panel["DIVIDEND_PER_SHARE"], errors="coerce"
    )
    operating_cash_flow = pd.to_numeric(
        panel["OPERATING_CASH_FLOW"], errors="coerce"
    )
    net_profit = pd.to_numeric(panel["NET_PROFIT"], errors="coerce")
    commercial_rental_revenue = pd.to_numeric(
        panel["COMMERCIAL_RENTAL_REVENUE"], errors="coerce"
    )
    total_operating_revenue = pd.to_numeric(
        panel["TOTAL_OPERATING_REVENUE"], errors="coerce"
    )

    close_price = close_price.where(close_price > 0)
    net_profit = net_profit.where(net_profit > 0)
    total_operating_revenue = total_operating_revenue.where(
        total_operating_revenue > 0
    )
    commercial_rental_revenue = commercial_rental_revenue.where(
        commercial_rental_revenue > 0
    )

    factor = (
        (dividend_per_share / close_price)
        * (operating_cash_flow / net_profit)
        * (commercial_rental_revenue / total_operating_revenue)
    )
    factor = factor.replace([float("inf"), float("-inf")], pd.NA)
    factor = pd.to_numeric(factor, errors="coerce")

    result = panel[["date", "instrument"]].copy()
    result["factor"] = factor
    result = result.dropna(subset=["date", "instrument"])
    result = (
        result.sort_values(["date", "instrument"])
        .drop_duplicates(subset=["date", "instrument"], keep="last")
        .reset_index(drop=True)
    )
    result = result[["date", "instrument", "factor"]]
    return result
