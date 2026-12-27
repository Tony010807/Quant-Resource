# 逻辑构造；使用配套 Wind SQL 的输出。
# 假设/待确认：Wind A股表索引未提供十债收益率字段，使用全市场20日收益的时序低位程度作为风险偏好下行的日频代理，不能完全等价于无风险利率下行。
# 假设/待确认：以ROE_TTM水平代理盈利稳定性和质量，未使用银行息差、不良率等银行专属字段，以免把行业作为硬筛选。
# 假设/待确认：财务数据按公告日可得版本对齐，不使用未来修正值。
# 假设/待确认：缺失值不填充，有效样本不足的股票当日不参与比较。

import pandas as pd


def _to_datetime_series(s):
    """将 Wind 日期列稳健转换为 datetime64[ns]，兼容 YYYYMMDD、带时间字符串及 datetime。"""
    if s is None:
        return pd.Series(dtype="datetime64[ns]")
    if pd.api.types.is_datetime64_any_dtype(s):
        return pd.to_datetime(s, errors="coerce")

    s_str = s.astype("string").str.strip()
    s_str = s_str.str.replace(r"\.0$", "", regex=True)

    out = pd.Series(pd.NaT, index=s_str.index, dtype="datetime64[ns]")

    mask8 = s_str.str.match(r"^\d{8}$", na=False)
    if mask8.any():
        out.loc[mask8] = pd.to_datetime(
            s_str.loc[mask8], format="%Y%m%d", errors="coerce"
        )

    rest = (~mask8) & s_str.notna()
    if rest.any():
        out.loc[rest] = pd.to_datetime(
            s_str.loc[rest], errors="coerce", format="mixed"
        )
    return out


def _ts_pct_rank_last(x):
    """
    对滚动窗口 x 计算当前值（x[-1]）在窗口非缺失样本中的百分位。
    返回 0 到 1；并列取平均秩；非缺失样本数少于 60 时返回 NaN。
    """
    if len(x) == 0:
        return float("nan")
    cur = x[-1]
    if pd.isna(cur):
        return float("nan")

    vals = [v for v in x if pd.notna(v)]
    n = len(vals)
    if n < 60:
        return float("nan")

    less = 0
    equal = 0
    for v in vals:
        if v < cur:
            less += 1
        elif v == cur:
            equal += 1

    if equal == 0:
        return float("nan")

    # 并列平均秩：less + 1 到 less + equal 的平均值
    rank_avg = less + (equal + 1.0) / 2.0
    denom = n - 1.0
    if denom <= 0:
        return float("nan")
    return (rank_avg - 1.0) / denom


def compute_RiskAversionDividendQuality(df):
    """
    计算 RiskAversionDividendQuality 因子。

    公式：
        (1 - TS_PCT_RANK(MARKET_RETURN_20D, 252))
        * RANK_PCT(DIVIDEND_YIELD)
        * RANK_PCT(ROE_TTM)

    口径：
    - MARKET_RETURN_20D：全市场流通市值加权日收益率最近 20 个交易日的累计值（复利），
      市场日收益由 AShareEODPrices 收盘价/前收盘价计算，以 AShareEODDerivativeIndicator.s_dq_mv 加权。
    - DIVIDEND_YIELD：使用 AShareEODDerivativeIndicator.s_price_div_dps 作为日频股息率。
    - ROE_TTM：使用 AShareFinancialIndicator.s_fa_roe，按公告日 ann_dt 取观察日已公告的最新版本。
    - TS_PCT_RANK：过去 252 个交易日（含当前）内的时序百分位，min_periods=60。
    - RANK_PCT：每个交易日内对全部有效股票做升序百分位排名，min_n=5，并列取平均秩。
    - 缺失或窗口不足保留 NaN，不回填未来数据。
    """
    required_columns = {
        "AShareEODPrices": [
            "s_info_windcode",
            "trade_dt",
            "s_dq_close",
            "s_dq_preclose",
        ],
        "AShareEODDerivativeIndicator": [
            "s_info_windcode",
            "trade_dt",
            "s_price_div_dps",
            "s_dq_mv",
        ],
        "AShareFinancialIndicator": [
            "s_info_windcode",
            "report_period",
            "ann_dt",
            "s_fa_roe",
        ],
        "AShareCalendar": ["trade_days"],
    }

    for table, cols in required_columns.items():
        if table not in df:
            raise ValueError(f"缺少输入表：{table}")
        missing = [c for c in cols if c not in df[table].columns]
        if missing:
            raise ValueError(f"输入表 {table} 缺少字段：{missing}")

    start_date = pd.Timestamp("2020-01-01")

    # 独立工作表，避免修改传入数据
    cal_raw = df["AShareCalendar"].copy()
    eod_raw = df["AShareEODPrices"].copy()
    deriv_raw = df["AShareEODDerivativeIndicator"].copy()
    fin_raw = df["AShareFinancialIndicator"].copy()

    # 仅访问已声明列进行类型转换
    cal_raw["trade_days"] = _to_datetime_series(cal_raw["trade_days"])
    eod_raw["trade_dt"] = _to_datetime_series(eod_raw["trade_dt"])
    eod_raw["s_dq_close"] = pd.to_numeric(eod_raw["s_dq_close"], errors="coerce")
    eod_raw["s_dq_preclose"] = pd.to_numeric(
        eod_raw["s_dq_preclose"], errors="coerce"
    )
    deriv_raw["trade_dt"] = _to_datetime_series(deriv_raw["trade_dt"])
    deriv_raw["s_price_div_dps"] = pd.to_numeric(
        deriv_raw["s_price_div_dps"], errors="coerce"
    )
    deriv_raw["s_dq_mv"] = pd.to_numeric(deriv_raw["s_dq_mv"], errors="coerce")
    fin_raw["ann_dt"] = _to_datetime_series(fin_raw["ann_dt"])
    fin_raw["report_period"] = _to_datetime_series(fin_raw["report_period"])
    fin_raw["s_fa_roe"] = pd.to_numeric(fin_raw["s_fa_roe"], errors="coerce")

    # 构造新列名的工作表（不再直接引用输入表变量）
    cal = pd.DataFrame({"trade_days": cal_raw["trade_days"]})
    eod = pd.DataFrame(
        {
            "date": eod_raw["trade_dt"],
            "instrument": eod_raw["s_info_windcode"].astype("string").str.strip(),
            "close": eod_raw["s_dq_close"],
            "preclose": eod_raw["s_dq_preclose"],
        }
    )
    deriv = pd.DataFrame(
        {
            "date": deriv_raw["trade_dt"],
            "instrument": deriv_raw["s_info_windcode"].astype("string").str.strip(),
            "div_yield": deriv_raw["s_price_div_dps"],
            "mv": deriv_raw["s_dq_mv"],
        }
    )
    fin = pd.DataFrame(
        {
            "instrument": fin_raw["s_info_windcode"].astype("string").str.strip(),
            "report_period": fin_raw["report_period"],
            "ann_dt": fin_raw["ann_dt"],
            "roe_ttm": fin_raw["s_fa_roe"],
        }
    )

    # 清理缺失键
    cal = cal.dropna(subset=["trade_days"])
    eod = eod.dropna(subset=["instrument", "date"])
    deriv = deriv.dropna(subset=["instrument", "date"])
    fin = fin.dropna(subset=["instrument", "ann_dt"])

    # 2020-01-01 前不形成日频观察
    eod = eod[eod["date"] >= start_date]
    deriv = deriv[deriv["date"] >= start_date]

    max_eod = eod["date"].max() if not eod.empty else pd.NaT
    max_deriv = deriv["date"].max() if not deriv.empty else pd.NaT
    candidates = [d for d in [max_eod, max_deriv] if pd.notna(d)]
    max_data_date = max(candidates) if candidates else pd.NaT

    if pd.isna(max_data_date) or max_data_date < start_date:
        return pd.DataFrame(columns=["date", "instrument", "factor"])

    trade_days = cal["trade_days"].drop_duplicates().sort_values()
    trade_days = trade_days[
        (trade_days >= start_date) & (trade_days <= max_data_date)
    ].reset_index(drop=True)

    if trade_days.empty:
        return pd.DataFrame(columns=["date", "instrument", "factor"])

    eod = eod[eod["date"].isin(trade_days)]
    deriv = deriv[deriv["date"].isin(trade_days)]

    # 日频表按日期和证券去重
    eod = eod.sort_values(["date", "instrument"], kind="mergesort")
    eod = eod.drop_duplicates(["date", "instrument"], keep="last")
    deriv = deriv.sort_values(["date", "instrument"], kind="mergesort")
    deriv = deriv.drop_duplicates(["date", "instrument"], keep="last")

    # ---------- 全市场流通市值加权日收益率 ----------
    market_input = pd.merge(
        eod[["date", "instrument", "close", "preclose"]],
        deriv[["date", "instrument", "mv"]],
        on=["date", "instrument"],
        how="inner",
    )
    market_input["ret"] = market_input["close"] / market_input["preclose"] - 1.0
    market_input = market_input.replace(
        [float("inf"), float("-inf")], float("nan")
    )
    market_input = market_input[
        market_input["mv"].notna()
        & market_input["ret"].notna()
        & (market_input["mv"] > 0)
    ].copy()
    market_input["weighted_ret"] = market_input["mv"] * market_input["ret"]

    market_daily = market_input.groupby("date", as_index=False).agg(
        weighted_ret_sum=("weighted_ret", "sum"),
        mv_sum=("mv", "sum"),
    )
    market_daily["market_ret"] = (
        market_daily["weighted_ret_sum"] / market_daily["mv_sum"]
    )
    market_daily.loc[market_daily["mv_sum"] <= 0, "market_ret"] = float("nan")

    market_daily = market_daily.set_index("date")["market_ret"]
    market_daily = market_daily.reindex(trade_days)

    # 最近 20 个交易日累计收益（复利）
    market_ret_20d = (
        (1.0 + market_daily)
        .rolling(window=20, min_periods=20)
        .apply(lambda x: x.prod(), raw=False)
        - 1.0
    )
    market_ret_20d = market_ret_20d.replace(
        [float("inf"), float("-inf")], float("nan")
    )

    # 过去 252 个交易日（含当前）的时序百分位，min_periods=60
    market_ts_rank = market_ret_20d.rolling(window=252, min_periods=60).apply(
        _ts_pct_rank_last, raw=True
    )
    market_ts_rank = market_ts_rank.replace(
        [float("inf"), float("-inf")], float("nan")
    )
    market_condition = 1.0 - market_ts_rank

    market_df = pd.DataFrame(
        {
            "date": trade_days.reset_index(drop=True),
            "market_condition": market_condition.reset_index(drop=True),
        }
    )

    # ---------- 构造个股日频观察骨架 ----------
    bounds = deriv.groupby("instrument")["date"].agg(["min", "max"]).reset_index()
    if bounds.empty:
        return pd.DataFrame(columns=["date", "instrument", "factor"])

    trade_days_df = pd.DataFrame({"date": trade_days})
    skeleton = bounds.merge(trade_days_df, how="cross")
    skeleton = skeleton[
        (skeleton["date"] >= skeleton["min"]) & (skeleton["date"] <= skeleton["max"])
    ][["date", "instrument"]]

    panel = skeleton.merge(
        deriv[["date", "instrument", "div_yield"]],
        on=["date", "instrument"],
        how="left",
    )

    # ---------- ROE_TTM 按公告日向后对齐 ----------
    fin_events = fin[["instrument", "ann_dt", "report_period", "roe_ttm"]].copy()
    fin_events = fin_events.dropna(subset=["instrument", "ann_dt", "roe_ttm"])
    fin_events = fin_events[fin_events["ann_dt"] <= max_data_date]

    # 同一证券同一公告日若有多条记录，保留报告期最新的一条；不依赖原始行顺序
    fin_events = fin_events.sort_values(
        ["instrument", "ann_dt", "report_period"], kind="mergesort"
    )
    fin_events = fin_events.drop_duplicates(["instrument", "ann_dt"], keep="last")
    fin_events = fin_events.sort_values(["ann_dt", "instrument"], kind="mergesort")

    panel = panel.sort_values(["date", "instrument"], kind="mergesort").reset_index(
        drop=True
    )

    if not fin_events.empty:
        panel = pd.merge_asof(
            panel,
            fin_events,
            left_on="date",
            right_on="ann_dt",
            by="instrument",
            direction="backward",
            allow_exact_matches=True,
        ).reset_index(drop=True)
    else:
        panel["roe_ttm"] = float("nan")

    panel["div_yield"] = pd.to_numeric(panel["div_yield"], errors="coerce").replace(
        [float("inf"), float("-inf")], float("nan")
    )
    panel["roe_ttm"] = pd.to_numeric(panel["roe_ttm"], errors="coerce").replace(
        [float("inf"), float("-inf")], float("nan")
    )

    # ---------- 横截面百分位排名 ----------
    # RANK_PCT(DIVIDEND_YIELD)
    div_s = pd.to_numeric(panel["div_yield"], errors="coerce").replace(
        [float("inf"), float("-inf")], float("nan")
    )
    div_grouped = div_s.groupby(panel["date"])
    div_rank = div_grouped.rank(method="average", ascending=True, na_option="keep")
    div_n = div_grouped.transform("count")
    div_denom = (div_n - 1.0).where(div_n >= 5)
    panel["div_rank"] = (div_rank - 1.0) / div_denom

    # RANK_PCT(ROE_TTM)
    roe_s = pd.to_numeric(panel["roe_ttm"], errors="coerce").replace(
        [float("inf"), float("-inf")], float("nan")
    )
    roe_grouped = roe_s.groupby(panel["date"])
    roe_rank = roe_grouped.rank(method="average", ascending=True, na_option="keep")
    roe_n = roe_grouped.transform("count")
    roe_denom = (roe_n - 1.0).where(roe_n >= 5)
    panel["roe_rank"] = (roe_rank - 1.0) / roe_denom

    # 市场状态为共同条件，通过日期对齐进入公式，个股差异仍来自股息率与 ROE
    panel = panel.merge(market_df, on="date", how="left")

    panel["factor"] = (
        panel["market_condition"] * panel["div_rank"] * panel["roe_rank"]
    )
    panel["factor"] = pd.to_numeric(panel["factor"], errors="coerce").replace(
        [float("inf"), float("-inf")], float("nan")
    )

    out = panel[["date", "instrument", "factor"]].copy()
    out = out.dropna(subset=["date", "instrument"])
    out = out.sort_values(["date", "instrument"], kind="mergesort")
    out = out.drop_duplicates(["date", "instrument"], keep="last")
    out = out.reset_index(drop=True)
    return out
