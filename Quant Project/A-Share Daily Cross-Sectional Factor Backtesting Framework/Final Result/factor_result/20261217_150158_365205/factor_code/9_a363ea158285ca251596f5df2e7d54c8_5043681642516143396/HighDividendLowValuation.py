# 逻辑构造；使用配套 Wind SQL 的输出。
# 假设/待确认：原文以高派息率、股息率和低PE支撑买入评级；本因子以股息收益率与盈利收益率合计代理高股息低估值，不单独使用派息率。
# 假设/待确认：每股现金分红与收盘价币种需统一；若上游为不同币种，需先换算，否则该股票当日不计算。
# 假设/待确认：PE_TTM为日频估值表中的TTM市盈率，使用其倒数作为盈利收益率，与TTM净利润/总市值口径等价；PE_TTM小于等于0或缺失视为低估值机制不适用。
# 假设/待确认：最近12个月已公告现金分红可能包含特别股息，可能高估可持续股息率；分红可持续性未验证。
# 假设/待确认：未使用固定公司、行业或指数成分作为筛选条件；案例公司仅作证据。
# 假设/待确认：若上游无法提供日频PE_TTM或分红公告日期对齐，则该股票当日不计算，不插值、不填充。

import pandas as pd

def compute_HighDividendLowValuation(df):
    """
    计算高股息低估值因子：
    DIVIDEND_PER_SHARE_TTM / CLOSE_PRICE + 1 / PE_TTM

    其中：
    - DIVIDEND_PER_SHARE_TTM 为观察日之前最近 12 个月已公告的每股现金分红合计（税前），
      按公告日可得版本对齐；同一报告期后续公告替换前次公告。
    - CLOSE_PRICE 为观察日个股收盘价。
    - PE_TTM 为观察日个股市盈率 PE(TTM)。
    - 分母小于等于 0 或缺失时对应项为 NaN。
    """
    required_columns = {
        "AShareEODPrices": ["s_info_windcode", "trade_dt", "s_dq_close", "crncy_code"],
        "AShareDividend": [
            "s_info_windcode", "ann_dt", "report_period", "cash_dvd_per_sh_pre_tax",
            "s_div_progress", "is_changed", "s_div_change", "crncy_code"
        ],
        "AShareEODDerivativeIndicator": ["s_info_windcode", "trade_dt", "s_val_pe_ttm"],
        "AShareCalendar": ["trade_days"]
    }
    for table, cols in required_columns.items():
        if table not in df:
            raise ValueError(f"缺少表: {table}")
        missing = [c for c in cols if c not in df[table].columns]
        if missing:
            raise ValueError(f"表 {table} 缺少列: {missing}")

    # 交易日历：仅保留 2020-01-01 起的 A 股交易日
    cal = df["AShareCalendar"].copy()
    cal["trade_days"] = pd.to_datetime(cal["trade_days"], errors="coerce")
    trade_days = cal["trade_days"].dropna().drop_duplicates().sort_values()
    trade_days = trade_days[trade_days >= pd.Timestamp("2020-01-01")]
    if trade_days.empty:
        return pd.DataFrame(columns=["date", "instrument", "factor"])
    min_trade_day = trade_days.min()
    max_trade_day = trade_days.max()

    # 日频收盘价
    prices = df["AShareEODPrices"].copy()
    prices = prices.rename(columns={
        "s_info_windcode": "instrument",
        "trade_dt": "date",
        "s_dq_close": "close",
        "crncy_code": "price_crncy"
    })
    prices["date"] = pd.to_datetime(prices["date"], errors="coerce")
    prices["close"] = pd.to_numeric(prices["close"], errors="coerce")
    prices = prices.dropna(subset=["instrument", "date"])
    prices = prices[prices["date"].isin(trade_days)]
    prices = prices.sort_values(["instrument", "date"]).drop_duplicates(
        subset=["instrument", "date"], keep="first"
    )

    # 日频 PE(TTM)
    pe = df["AShareEODDerivativeIndicator"].copy()
    pe = pe.rename(columns={
        "s_info_windcode": "instrument",
        "trade_dt": "date",
        "s_val_pe_ttm": "pe_ttm"
    })
    pe["date"] = pd.to_datetime(pe["date"], errors="coerce")
    pe["pe_ttm"] = pd.to_numeric(pe["pe_ttm"], errors="coerce")
    pe = pe.dropna(subset=["instrument", "date"])
    pe = pe[pe["date"].isin(trade_days)]
    pe = pe.sort_values(["instrument", "date"]).drop_duplicates(
        subset=["instrument", "date"], keep="first"
    )

    # 分红公告：按公告日可得版本对齐
    div = df["AShareDividend"].copy()
    div = div.rename(columns={
        "s_info_windcode": "instrument",
        "ann_dt": "ann_date",
        "report_period": "report_period",
        "cash_dvd_per_sh_pre_tax": "cash_dvd",
        "crncy_code": "div_crncy"
    })
    div["ann_date"] = pd.to_datetime(div["ann_date"], errors="coerce")
    div["report_period"] = pd.to_datetime(div["report_period"], errors="coerce")
    div["cash_dvd"] = pd.to_numeric(div["cash_dvd"], errors="coerce")
    div = div.dropna(subset=["instrument", "ann_date", "report_period", "cash_dvd"])
    div = div[div["ann_date"] <= max_trade_day]
    div = div[div["ann_date"] + pd.DateOffset(months=12) > min_trade_day]
    div = div.sort_values(["instrument", "report_period", "ann_date"]).drop_duplicates(
        subset=["instrument", "report_period", "ann_date"], keep="last"
    )

    if not div.empty:
        div = div.sort_values(["instrument", "report_period", "ann_date"])
        div["next_ann_date"] = div.groupby(["instrument", "report_period"])["ann_date"].shift(-1)
        div["expiry"] = div["ann_date"] + pd.DateOffset(months=12)
        div["end_date"] = div["expiry"]
        mask = div["next_ann_date"].notna() & (div["next_ann_date"] < div["expiry"])
        div.loc[mask, "end_date"] = div.loc[mask, "next_ann_date"]
        div = div[(div["end_date"] > min_trade_day) & (div["ann_date"] <= max_trade_day)]

    # 构建日频证券面板
    instruments = prices["instrument"].unique()
    if len(instruments) == 0:
        return pd.DataFrame(columns=["date", "instrument", "factor"])
    grid = pd.MultiIndex.from_product(
        [trade_days, instruments], names=["date", "instrument"]
    ).to_frame(index=False)
    panel = grid.merge(
        prices[["instrument", "date", "close", "price_crncy"]],
        on=["instrument", "date"], how="left"
    )
    panel = panel.merge(
        pe[["instrument", "date", "pe_ttm"]],
        on=["instrument", "date"], how="left"
    )

    # 计算观察日之前最近 12 个月已公告现金分红合计
    if not div.empty:
        events_total = pd.concat([
            div[["instrument", "ann_date", "cash_dvd"]].rename(
                columns={"ann_date": "date", "cash_dvd": "delta_sum"}
            ).assign(delta_count=1),
            div[["instrument", "end_date", "cash_dvd"]].rename(
                columns={"end_date": "date", "cash_dvd": "delta_sum"}
            ).assign(
                delta_sum=lambda x: -x["delta_sum"],
                delta_count=-1
            )
        ], ignore_index=True)
        events_total = events_total.groupby(
            ["instrument", "date"], as_index=False
        ).agg({"delta_sum": "sum", "delta_count": "sum"})
        events_total = events_total.sort_values(["date", "instrument"])
        events_total["total_active_sum"] = events_total.groupby("instrument")["delta_sum"].cumsum()
        events_total["total_active_count"] = events_total.groupby("instrument")["delta_count"].cumsum()

        # 按分红币种分别累计，用于校验分红币种与价格币种是否一致
        currencies = div["div_crncy"].dropna().unique()
        currency_data = {}
        for c in currencies:
            sub = div[div["div_crncy"] == c]
            ev = pd.concat([
                sub[["instrument", "ann_date", "cash_dvd"]].rename(
                    columns={"ann_date": "date", "cash_dvd": "delta_sum"}
                ).assign(delta_count=1),
                sub[["instrument", "end_date", "cash_dvd"]].rename(
                    columns={"end_date": "date", "cash_dvd": "delta_sum"}
                ).assign(
                    delta_sum=lambda x: -x["delta_sum"],
                    delta_count=-1
                )
            ], ignore_index=True)
            ev = ev.groupby(
                ["instrument", "date"], as_index=False
            ).agg({"delta_sum": "sum", "delta_count": "sum"})
            ev = ev.sort_values(["date", "instrument"])
            ev[f"active_sum_{c}"] = ev.groupby("instrument")["delta_sum"].cumsum()
            ev[f"active_count_{c}"] = ev.groupby("instrument")["delta_count"].cumsum()
            currency_data[c] = ev[
                ["instrument", "date", f"active_sum_{c}", f"active_count_{c}"]
            ]

        events_total_sorted = events_total.sort_values(
            ["date", "instrument"], kind="stable"
        )
        panel = pd.merge_asof(
            panel.sort_values(["date", "instrument"], kind="stable"),
            events_total_sorted[
                ["date", "instrument", "total_active_sum", "total_active_count"]
            ],
            on="date", by="instrument", direction="backward"
        )
        panel["total_active_sum"] = panel["total_active_sum"].fillna(0.0)
        panel["total_active_count"] = panel["total_active_count"].fillna(0)

        for c, ev in currency_data.items():
            ev_sorted = ev.sort_values(["date", "instrument"], kind="stable")
            panel = pd.merge_asof(
                panel.sort_values(["date", "instrument"], kind="stable"),
                ev_sorted[
                    ["date", "instrument", f"active_sum_{c}", f"active_count_{c}"]
                ],
                on="date", by="instrument", direction="backward"
            )
            panel[f"active_sum_{c}"] = panel[f"active_sum_{c}"].fillna(0.0)
            panel[f"active_count_{c}"] = panel[f"active_count_{c}"].fillna(0)

        panel["active_sum_price"] = 0.0
        panel["active_count_price"] = 0
        for c in currencies:
            mask_c = panel["price_crncy"] == c
            panel.loc[mask_c, "active_sum_price"] = panel.loc[mask_c, f"active_sum_{c}"]
            panel.loc[mask_c, "active_count_price"] = panel.loc[mask_c, f"active_count_{c}"]

        panel["DIVIDEND_PER_SHARE_TTM"] = float("nan")
        mask_valid = (
            (panel["total_active_count"] > 0)
            & (panel["total_active_count"] == panel["active_count_price"])
        )
        panel.loc[mask_valid, "DIVIDEND_PER_SHARE_TTM"] = panel.loc[
            mask_valid, "total_active_sum"
        ]
    else:
        panel["DIVIDEND_PER_SHARE_TTM"] = float("nan")

    # 股息收益率：DIVIDEND_PER_SHARE_TTM / CLOSE_PRICE
    panel["div_yield"] = float("nan")
    mask_close = panel["close"] > 0
    panel.loc[mask_close, "div_yield"] = (
        panel.loc[mask_close, "DIVIDEND_PER_SHARE_TTM"]
        / panel.loc[mask_close, "close"]
    )

    # 盈利收益率：1 / PE_TTM
    panel["earnings_yield"] = float("nan")
    mask_pe = panel["pe_ttm"] > 0
    panel.loc[mask_pe, "earnings_yield"] = 1.0 / panel.loc[mask_pe, "pe_ttm"]

    panel["factor"] = panel["div_yield"] + panel["earnings_yield"]
    panel["factor"] = panel["factor"].replace(
        [float("inf"), -float("inf")], float("nan")
    )

    result = panel[["date", "instrument", "factor"]].copy()
    result = result.sort_values(["date", "instrument"]).reset_index(drop=True)
    return result
