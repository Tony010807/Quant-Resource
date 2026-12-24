# 逻辑构造；使用配套 Wind SQL 的输出。
# 假设/待确认：以全市场流通市值加权收益作为市场反弹状态的代理，原文未指定具体指数。
# 假设/待确认：以总市值排名代理大盘属性，以营业收入同比排名代理成长属性；未额外使用行业或固定指数成分过滤。
# 假设/待确认：财务同比按公告可得时点对齐，不使用全样本修正值回填。
# 假设/待确认：缺失值不填充，有效样本不足时该股票当日不参与比较。

import pandas as pd


def _to_datetime_wind(series: pd.Series) -> pd.Series:
    """将 Wind 常见的 YYYYMMDD 字符串/数值日期转换为 pandas 日期。"""
    if pd.api.types.is_datetime64_any_dtype(series):
        return pd.to_datetime(series, errors="coerce")

    s = series.astype(str).str.strip()
    s = s.str.replace(r"\.0$", "", regex=True)
    s = s.mask(s.isin(["nan", "None", "NaT", ""]))
    out = pd.to_datetime(s, format="%Y%m%d", errors="coerce")
    mask = out.isna() & s.notna()
    if mask.any():
        out = out.copy()
        out.loc[mask] = pd.to_datetime(s[mask], errors="coerce")
    return out


def compute_MarketReboundLargeCapGrowth(df: dict) -> pd.DataFrame:
    """
    计算 MarketReboundLargeCapGrowth 因子。

    因子定义：
        TS_PCT_RANK(MARKET_RET_20D, 252)
        * RANK_PCT(TOTAL_MARKET_CAP)
        * RANK_PCT(REVENUE_YOY)

    其中：
        MARKET_RET_20D    = 全市场流通市值加权日收益率最近 20 个交易日的累计值；
        TOTAL_MARKET_CAP  = 个股总市值；
        REVENUE_YOY       = 公告日可得的最新营业收入同比增长率。

    输出为 2020-01-01 起的日频 A 股股票因子，保留缺失值为 NaN。
    """
    required_columns = {
        "AShareEODPrices": [
            "s_info_windcode",
            "trade_dt",
            "s_dq_close",
            "s_dq_preclose",
            "s_dq_amount",
        ],
        "AShareEODDerivativeIndicator": [
            "s_info_windcode",
            "trade_dt",
            "s_dq_mv",
            "s_val_mv",
        ],
        "AShareFinancialIndicator": [
            "s_info_windcode",
            "report_period",
            "ann_dt",
            "s_fa_yoy_or",
        ],
        "AShareCalendar": ["trade_days"],
    }

    # 检查输入表及字段是否齐备。
    for table, cols in required_columns.items():
        if table not in df:
            raise KeyError(f"缺少输入表: {table}")
        missing = [c for c in cols if c not in df[table].columns]
        if missing:
            raise KeyError(f"表 {table} 缺少字段: {missing}")

    start_date = pd.Timestamp("2020-01-01")

    # ------------------------------------------------------------------
    # 1. 日频行情：计算个股日收益率，并准备总市值/流通市值。
    # ------------------------------------------------------------------
    prices = df["AShareEODPrices"][required_columns["AShareEODPrices"]].copy()
    prices["trade_dt"] = _to_datetime_wind(prices["trade_dt"])
    prices["s_info_windcode"] = prices["s_info_windcode"].astype(str).str.strip()

    for col in ["s_dq_close", "s_dq_preclose", "s_dq_amount"]:
        prices[col] = pd.to_numeric(prices[col], errors="coerce")

    prices = prices[prices["trade_dt"] >= start_date].copy()
    prices = prices.dropna(subset=["trade_dt", "s_info_windcode"])
    prices = prices.sort_values(["trade_dt", "s_info_windcode"])
    prices = prices.drop_duplicates(
        subset=["trade_dt", "s_info_windcode"], keep="last"
    )

    prices["ret"] = prices["s_dq_close"] / prices["s_dq_preclose"] - 1.0
    prices["ret"] = prices["ret"].where(prices["s_dq_preclose"] != 0)
    prices["ret"] = prices["ret"].where(prices["ret"].abs() != float("inf"))

    deriv = df["AShareEODDerivativeIndicator"][
        required_columns["AShareEODDerivativeIndicator"]
    ].copy()
    deriv["trade_dt"] = _to_datetime_wind(deriv["trade_dt"])
    deriv["s_info_windcode"] = deriv["s_info_windcode"].astype(str).str.strip()

    for col in ["s_dq_mv", "s_val_mv"]:
        deriv[col] = pd.to_numeric(deriv[col], errors="coerce")

    deriv = deriv[deriv["trade_dt"] >= start_date].copy()
    deriv = deriv.dropna(subset=["trade_dt", "s_info_windcode"])
    deriv = deriv.sort_values(["trade_dt", "s_info_windcode"])
    deriv = deriv.drop_duplicates(
        subset=["trade_dt", "s_info_windcode"], keep="last"
    )

    # 以行情表为主表，保留所有有行情的 A 股；缺失市值保留为 NaN。
    px = prices.merge(
        deriv[["s_info_windcode", "trade_dt", "s_dq_mv", "s_val_mv"]],
        on=["s_info_windcode", "trade_dt"],
        how="left",
        sort=False,
    )

    if prices.empty:
        return pd.DataFrame(columns=["date", "instrument", "factor"])

    # ------------------------------------------------------------------
    # 2. 交易日历与市场 20 日累计收益、时序百分位。
    # ------------------------------------------------------------------
    cal = df["AShareCalendar"][required_columns["AShareCalendar"]].copy()
    cal["trade_days"] = _to_datetime_wind(cal["trade_days"])
    cal_dates = cal["trade_days"].dropna().drop_duplicates().sort_values()
    cal_dates = cal_dates[cal_dates >= start_date]

    max_date = prices["trade_dt"].max()
    if pd.isna(max_date) or cal_dates.empty:
        return pd.DataFrame(columns=["date", "instrument", "factor"])

    trade_days = cal_dates[cal_dates <= max_date].copy()
    if trade_days.empty:
        return pd.DataFrame(columns=["date", "instrument", "factor"])

    trade_index = pd.DatetimeIndex(trade_days)

    # 全市场流通市值加权日收益率：使用当日收盘可得的流通市值作为权重。
    valid_mkt = px.dropna(subset=["ret", "s_val_mv"]).copy()
    valid_mkt = valid_mkt[valid_mkt["s_val_mv"] > 0]

    daily_mkt = pd.Series(dtype="float64")
    if not valid_mkt.empty:
        daily_num = (
            valid_mkt["ret"] * valid_mkt["s_val_mv"]
        ).groupby(valid_mkt["trade_dt"]).sum()
        daily_den = valid_mkt.groupby("trade_dt")["s_val_mv"].sum()
        daily_mkt = daily_num / daily_den
        daily_mkt = daily_mkt.where(daily_den != 0)
        daily_mkt = daily_mkt.where(daily_mkt.abs() != float("inf"))

    daily_mkt = daily_mkt.reindex(trade_index)
    daily_mkt.index.name = "date"

    # 最近 20 个交易日累计收益；不足 20 个有效观测保留缺失。
    market_ret_20d = daily_mkt.rolling(window=20, min_periods=20).sum()

    # 当前值在过去 252 个交易日中的百分位；不足 60 个有效观测保留缺失。
    market_ts_pct = market_ret_20d.rolling(
        window=252, min_periods=60
    ).rank(method="average", pct=True)

    market_ts_pct.index.name = "date"
    mkt_state = market_ts_pct.rename("market_ts_pct").reset_index()

    # ------------------------------------------------------------------
    # 3. 财务指标：按公告日对齐观察日当时可得的最新营收同比。
    # ------------------------------------------------------------------
    fin = df["AShareFinancialIndicator"][
        required_columns["AShareFinancialIndicator"]
    ].copy()
    fin["ann_dt"] = _to_datetime_wind(fin["ann_dt"])
    fin["report_period"] = _to_datetime_wind(fin["report_period"])
    fin["s_info_windcode"] = fin["s_info_windcode"].astype(str).str.strip()
    fin["s_fa_yoy_or"] = pd.to_numeric(fin["s_fa_yoy_or"], errors="coerce")

    fin = fin[fin["ann_dt"] >= start_date].copy()
    fin = fin.dropna(subset=["ann_dt", "s_info_windcode"])

    # 同一公告日若存在多期数据，保留报告期最新的一条，避免 merge_asof 右键重复。
    fin = fin.sort_values(
        ["s_info_windcode", "ann_dt", "report_period"], na_position="last"
    )
    fin = fin.drop_duplicates(subset=["s_info_windcode", "ann_dt"], keep="last")

    fin_events = fin.rename(
        columns={
            "s_info_windcode": "instrument",
            "ann_dt": "avail_date",
            "s_fa_yoy_or": "REVENUE_YOY",
        }
    )[["avail_date", "instrument", "REVENUE_YOY"]]

    fin_events = fin_events.sort_values(["avail_date", "instrument"]).reset_index(
        drop=True
    )

    # ------------------------------------------------------------------
    # 4. 组装日频面板，并对齐市场状态、总市值与营收同比。
    # ------------------------------------------------------------------
    panel = px.loc[
        px["trade_dt"].isin(trade_index),
        ["trade_dt", "s_info_windcode", "s_dq_mv"],
    ].copy()
    panel = panel.rename(
        columns={
            "trade_dt": "date",
            "s_info_windcode": "instrument",
            "s_dq_mv": "TOTAL_MARKET_CAP",
        }
    )
    panel = panel.sort_values(["date", "instrument"])
    panel = panel.drop_duplicates(subset=["date", "instrument"], keep="last")

    panel = panel.merge(mkt_state, on="date", how="left")

    # 财务数据按公告日向后对齐，观察日只能看到已经公告的数据。
    panel = pd.merge_asof(
        panel.sort_values(["date", "instrument"]),
        fin_events,
        left_on="date",
        right_on="avail_date",
        by="instrument",
        direction="backward",
        allow_exact_matches=True,
    )
    panel = panel.drop(columns=["avail_date"], errors="ignore")

    panel["TOTAL_MARKET_CAP"] = pd.to_numeric(
        panel["TOTAL_MARKET_CAP"], errors="coerce"
    )
    panel["REVENUE_YOY"] = pd.to_numeric(panel["REVENUE_YOY"], errors="coerce")

    # ------------------------------------------------------------------
    # 5. 横截面百分位排名与因子合成。
    # ------------------------------------------------------------------
    panel["cap_rank"] = panel.groupby("date")["TOTAL_MARKET_CAP"].rank(
        method="average", pct=True
    )
    cap_count = panel.groupby("date")["TOTAL_MARKET_CAP"].transform("count")
    panel.loc[cap_count < 5, "cap_rank"] = float("nan")

    panel["rev_rank"] = panel.groupby("date")["REVENUE_YOY"].rank(
        method="average", pct=True
    )
    rev_count = panel.groupby("date")["REVENUE_YOY"].transform("count")
    panel.loc[rev_count < 5, "rev_rank"] = float("nan")

    panel["factor"] = (
        panel["market_ts_pct"] * panel["cap_rank"] * panel["rev_rank"]
    )
    panel["factor"] = panel["factor"].where(
        panel["factor"].abs() != float("inf")
    )

    result = panel[["date", "instrument", "factor"]].copy()
    result = result.sort_values(["date", "instrument"])
    result = result.drop_duplicates(subset=["date", "instrument"], keep="last")
    result = result.reset_index(drop=True)
    result["factor"] = pd.to_numeric(result["factor"], errors="coerce")

    return result
