# 逻辑构造；使用配套 Wind SQL 的输出。
# 假设/待确认：原文行业层面复合景气度迁移到个股层面，保留四因子方向与等权复合关系，不限定行业或指数成分。
# 假设/待确认：市场基准为A股全市场流通市值加权日收益；若不可得，可用等权全市场收益替代，但必须全样本口径一致。
# 假设/待确认：上行贝塔仅用市场正收益日估计，作为市场发动机特征代理；60日窗口至少40个有效正收益日。
# 假设/待确认：超预期用业绩快报实际净利润相对事件前一致预期净利润；无事件记0中性；若预期为0则该事件分项缺失。
# 假设/待确认：交易热度用20日换手率均值除以250日换手率均值，高热度作为负向剔除。
# 假设/待确认：Wind索引无点击量、搜索量或新闻关注度日频字段，关注情绪使用小单或散户买入额占总成交额20日均值代理；高零售关注视为拥挤负向，若数据覆盖偏差大则代理失效。
# 假设/待确认：所有分项在同一交易日横截面做百分位；任一分项缺失则该股当日综合分缺失，不填充。

import pandas as pd


def _parse_dates(s):
    """将 Wind 常见日期格式统一转换为 pandas Timestamp 并归一到日频。"""
    if pd.api.types.is_datetime64_any_dtype(s):
        return pd.to_datetime(s, errors="coerce").dt.normalize()
    if pd.api.types.is_numeric_dtype(s):
        s = s.round().astype("Int64").astype(str)
    else:
        s = s.astype(str)
    return pd.to_datetime(s, errors="coerce").dt.normalize()


def _finite_or_nan(s):
    """将非有限值转为 NaN。"""
    s = pd.to_numeric(s, errors="coerce")
    return s.where(s.notna() & (s != float("inf")) & (s != float("-inf")))


def _grouped_rolling_mean(df, col, window, min_periods):
    """按证券分组、按当前行顺序做滚动均值，并按原索引对齐。"""
    s = (
        df.groupby("instrument", sort=False)[col]
        .rolling(window=window, min_periods=min_periods)
        .mean()
    )
    s.index = s.index.droplevel(0)
    return s.reindex(df.index)


def _grouped_rolling_sum(df, col, window, min_periods=1):
    """按证券分组、按当前行顺序做滚动求和，并按原索引对齐。"""
    s = (
        df.groupby("instrument", sort=False)[col]
        .rolling(window=window, min_periods=min_periods)
        .sum()
    )
    s.index = s.index.droplevel(0)
    return s.reindex(df.index)


def _rank_pct_by_date(df, col):
    """同一交易日横截面百分位排名；n=1 时非缺失值记为 0.5，缺失保留缺失。"""
    cnt = df.groupby("date", sort=False)[col].transform("count")
    r = df.groupby("date", sort=False)[col].rank(
        method="average", pct=True, ascending=True, na_option="keep"
    )
    r = r.mask((cnt == 1) & df[col].notna(), 0.5)
    return r


def _empty_result():
    return pd.DataFrame(columns=["date", "instrument", "factor"])


def compute_InvestmentSentimentComposite(df):
    """
    投资景气度复合因子。

    公式：
        RANK_PCT(UPSIDE_BETA) + RANK_PCT(EVENT_SURPRISE)
        - RANK_PCT(RELATIVE_TURNOVER) - RANK_PCT(RETAIL_ATTENTION)

    处理要点：
    1. 仅使用 2020-01-01 及以后的数据建立日频观察面板，窗口不足保留缺失。
    2. 上行贝塔仅使用市场收益为正且个股与市场收益均有效的交易日估计。
    3. 业绩超预期事件按公告日识别，一致预期取公告日之前最近且预测期匹配的版本。
    4. 换手率按有效观测序列滚动，再对齐到日频面板；关注度按日频面板滚动。
    5. 四个分项在同一交易日横截面做百分位排名，任一分项缺失则综合分缺失。
    """
    required_columns = {
        "AShareEODPrices": ["s_info_windcode", "trade_dt", "s_dq_adjclose"],
        "AShareEODDerivativeIndicator": [
            "s_info_windcode",
            "trade_dt",
            "s_dq_turn",
            "s_dq_mv",
        ],
        "AShareProfitExpress": [
            "s_info_windcode",
            "ann_dt",
            "report_period",
            "net_profit_excl_min_int_inc",
        ],
        "AShareConsensusData": [
            "s_info_windcode",
            "est_dt",
            "est_report_dt",
            "net_profit_avg",
        ],
        "AShareMoneyflow": [
            "s_info_windcode",
            "trade_dt",
            "buy_value_small_order",
            "buy_value_exlarge_order",
            "buy_value_large_order",
            "buy_value_med_order",
        ],
        "AShareCalendar": ["trade_days"],
    }

    if not isinstance(df, dict):
        raise TypeError("df 必须是按表名索引的字典。")

    for table, cols in required_columns.items():
        if table not in df:
            raise KeyError(f"缺少数据表：{table}")
        missing = [c for c in cols if c not in df[table].columns]
        if missing:
            raise KeyError(f"表 {table} 缺少字段：{missing}")

    start_date = pd.Timestamp("2020-01-01")

    # ------------------------------------------------------------------
    # 交易日历
    # ------------------------------------------------------------------
    cal_raw = df["AShareCalendar"][required_columns["AShareCalendar"]].copy()
    cal_raw["trade_days"] = _parse_dates(cal_raw["trade_days"])
    cal_raw = cal_raw.dropna(subset=["trade_days"])
    cal_days = pd.DatetimeIndex(
        cal_raw["trade_days"].drop_duplicates().sort_values()
    )
    cal_days = cal_days[cal_days >= start_date]
    if len(cal_days) == 0:
        return _empty_result()

    # ------------------------------------------------------------------
    # 个股复权收盘价与日收益
    # ------------------------------------------------------------------
    price = df["AShareEODPrices"][required_columns["AShareEODPrices"]].copy()
    price.columns = ["instrument", "date", "adjclose"]
    price["date"] = _parse_dates(price["date"])
    price["adjclose"] = pd.to_numeric(price["adjclose"], errors="coerce")
    price = price.dropna(subset=["instrument", "date"])
    price = price[price["date"] >= start_date]
    if price.empty:
        return _empty_result()

    max_data_date = price["date"].max()
    dates = cal_days[cal_days <= max_data_date]
    if len(dates) == 0:
        return _empty_result()

    price = price[price["date"].isin(dates)].copy()
    price = price.dropna(subset=["adjclose"])
    if price.empty:
        return _empty_result()

    universe = sorted(price["instrument"].unique().tolist())
    if len(universe) == 0:
        return _empty_result()

    price = price.sort_values(["instrument", "date"], kind="mergesort")
    price = price.drop_duplicates(["instrument", "date"], keep="last")

    # 只在可得交易日上计算收益；缺失日不进入滚动窗口。
    price["stock_ret"] = price.groupby("instrument", sort=False)["adjclose"].pct_change(
        fill_method=None
    )
    price["stock_ret"] = _finite_or_nan(price["stock_ret"])

    # ------------------------------------------------------------------
    # 流通市值、换手率、市场收益
    # ------------------------------------------------------------------
    deriv = df["AShareEODDerivativeIndicator"][
        required_columns["AShareEODDerivativeIndicator"]
    ].copy()
    deriv.columns = ["instrument", "date", "turnover_rate", "float_mv"]
    deriv["date"] = _parse_dates(deriv["date"])
    deriv["turnover_rate"] = pd.to_numeric(deriv["turnover_rate"], errors="coerce")
    deriv["float_mv"] = pd.to_numeric(deriv["float_mv"], errors="coerce")
    deriv = deriv.dropna(subset=["instrument", "date"])
    deriv = deriv[deriv["date"].isin(dates)]
    deriv = deriv.sort_values(["instrument", "date"], kind="mergesort")
    deriv = deriv.drop_duplicates(["instrument", "date"], keep="last")

    # 全市场流通市值加权日收益；统一使用该口径，无有效权重时保留缺失，不逐日回退。
    mkt_input = price[["date", "instrument", "stock_ret"]].merge(
        deriv[["date", "instrument", "float_mv"]],
        on=["date", "instrument"],
        how="left",
        sort=False,
    )
    mkt_input = mkt_input[mkt_input["stock_ret"].notna()].copy()
    mkt_input["_w"] = mkt_input["float_mv"].where(mkt_input["float_mv"] > 0)
    mkt_input["_ret_w"] = mkt_input["stock_ret"] * mkt_input["_w"]

    mkt_agg = (
        mkt_input.groupby("date", sort=False)
        .agg(
            _sum_ret_w=("_ret_w", "sum"),
            _sum_w=("_w", "sum"),
        )
        .reset_index()
    )
    mkt_agg["market_ret"] = mkt_agg["_sum_ret_w"] / mkt_agg["_sum_w"].where(
        mkt_agg["_sum_w"] > 0
    )
    mkt_agg["market_ret"] = _finite_or_nan(mkt_agg["market_ret"])
    mkt_ret = mkt_agg[["date", "market_ret"]]

    # ------------------------------------------------------------------
    # 资金流：散户买入额与总成交额
    # AShareMoneyflow 未直接给出总成交额字段；四个买卖档位买入金额求和后
    # 为总买入金额，成交撮合下与小单买入额同口径且等于总成交金额。
    # ------------------------------------------------------------------
    mf = df["AShareMoneyflow"][required_columns["AShareMoneyflow"]].copy()
    mf.columns = [
        "instrument",
        "date",
        "buy_small",
        "buy_exlarge",
        "buy_large",
        "buy_med",
    ]
    mf["date"] = _parse_dates(mf["date"])
    for col in ["buy_small", "buy_exlarge", "buy_large", "buy_med"]:
        mf[col] = pd.to_numeric(mf[col], errors="coerce")
    mf = mf.dropna(subset=["instrument", "date"])
    mf = mf[mf["date"].isin(dates)]
    mf = mf.sort_values(["instrument", "date"], kind="mergesort")
    mf = mf.drop_duplicates(["instrument", "date"], keep="last")

    mf["retail_buy_amount"] = mf["buy_small"]
    # 要求四个档位同时有效，避免用部分分项低估总成交额。
    mf["total_amount"] = mf[
        ["buy_small", "buy_exlarge", "buy_large", "buy_med"]
    ].sum(axis=1, min_count=4)
    mf["total_amount"] = _finite_or_nan(mf["total_amount"])

    # ------------------------------------------------------------------
    # 日频观察面板
    # ------------------------------------------------------------------
    panel = pd.MultiIndex.from_product(
        [dates, universe], names=["date", "instrument"]
    ).to_frame(index=False)

    panel = panel.merge(
        price[["date", "instrument", "stock_ret"]],
        on=["date", "instrument"],
        how="left",
        sort=False,
    )
    panel = panel.merge(mkt_ret, on="date", how="left", sort=False)
    panel = panel.merge(
        deriv[["date", "instrument", "turnover_rate"]],
        on=["date", "instrument"],
        how="left",
        sort=False,
    )
    panel = panel.merge(
        mf[["date", "instrument", "retail_buy_amount", "total_amount"]],
        on=["date", "instrument"],
        how="left",
        sort=False,
    )

    panel = panel.sort_values(["instrument", "date"], kind="mergesort").reset_index(
        drop=True
    )

    # ------------------------------------------------------------------
    # 交易热度：先按证券剔除缺失的换手率观测，在有效观测序列上滚动，
    # 再按日期对齐到日频面板；缺失日沿用最近有效观测的滚动均值。
    # ------------------------------------------------------------------
    turn_valid = panel.loc[
        panel["turnover_rate"].notna(), ["date", "instrument", "turnover_rate"]
    ].copy()
    if not turn_valid.empty:
        turn_valid = turn_valid.sort_values(
            ["instrument", "date"], kind="mergesort"
        ).reset_index(drop=True)
        turn_valid["turn_mean_20"] = (
            turn_valid.groupby("instrument", sort=False)["turnover_rate"]
            .rolling(window=20, min_periods=15)
            .mean()
            .reset_index(level=0, drop=True)
        )
        turn_valid["turn_mean_250"] = (
            turn_valid.groupby("instrument", sort=False)["turnover_rate"]
            .rolling(window=250, min_periods=120)
            .mean()
            .reset_index(level=0, drop=True)
        )
        panel = panel.drop(
            columns=["turn_mean_20", "turn_mean_250"], errors="ignore"
        )
        panel = panel.merge(
            turn_valid[["date", "instrument", "turn_mean_20", "turn_mean_250"]],
            on=["date", "instrument"],
            how="left",
            sort=False,
        )
        panel = panel.sort_values(["instrument", "date"], kind="mergesort")
        panel[["turn_mean_20", "turn_mean_250"]] = panel.groupby(
            "instrument", sort=False
        )[["turn_mean_20", "turn_mean_250"]].ffill()
        panel = panel.sort_values(["date", "instrument"], kind="mergesort").reset_index(
            drop=True
        )
    else:
        panel["turn_mean_20"] = float("nan")
        panel["turn_mean_250"] = float("nan")

    panel["relative_turnover"] = panel["turn_mean_20"] / panel[
        "turn_mean_250"
    ].where(panel["turn_mean_250"] > 0)
    panel["relative_turnover"] = _finite_or_nan(panel["relative_turnover"])

    # ------------------------------------------------------------------
    # 零售关注度：20 日散户买入额均值 / 20 日总成交额均值
    # ------------------------------------------------------------------
    panel["retail_mean_20"] = _grouped_rolling_mean(
        panel, "retail_buy_amount", 20, 15
    )
    panel["total_mean_20"] = _grouped_rolling_mean(panel, "total_amount", 20, 15)
    panel["retail_attention"] = panel["retail_mean_20"] / panel[
        "total_mean_20"
    ].where(panel["total_mean_20"] > 0)
    panel["retail_attention"] = _finite_or_nan(panel["retail_attention"])

    # ------------------------------------------------------------------
    # 上行贝塔：最近 60 个交易日中，市场收益为正且两收益均有效的日子，
    # 至少 40 个；仅用这些日子估计 beta。
    # ------------------------------------------------------------------
    panel["_valid_pos"] = (
        (panel["market_ret"] > 0)
        & panel["market_ret"].notna()
        & panel["stock_ret"].notna()
    ).astype(float)
    panel["_x"] = panel["market_ret"].where(panel["_valid_pos"] > 0, 0.0)
    panel["_y"] = panel["stock_ret"].where(panel["_valid_pos"] > 0, 0.0)
    panel["_xy"] = panel["_x"] * panel["_y"]
    panel["_x2"] = panel["_x"] * panel["_x"]

    panel["_cnt"] = _grouped_rolling_sum(panel, "_valid_pos", 60, 1)
    panel["_sx"] = _grouped_rolling_sum(panel, "_x", 60, 1)
    panel["_sy"] = _grouped_rolling_sum(panel, "_y", 60, 1)
    panel["_sxy"] = _grouped_rolling_sum(panel, "_xy", 60, 1)
    panel["_sx2"] = _grouped_rolling_sum(panel, "_x2", 60, 1)

    n_safe = panel["_cnt"].where(panel["_cnt"] > 0)
    mean_x = panel["_sx"] / n_safe
    mean_y = panel["_sy"] / n_safe
    var_x = panel["_sx2"] / n_safe - mean_x * mean_x
    cov_xy = panel["_sxy"] / n_safe - mean_x * mean_y

    upside_beta = cov_xy / var_x
    upside_beta = upside_beta.where((panel["_cnt"] >= 40) & (var_x > 0))
    panel["upside_beta"] = _finite_or_nan(upside_beta)

    # ------------------------------------------------------------------
    # 业绩超预期事件
    # 实际值来自业绩快报/公告；一致预期取公告日之前最近且预测期匹配的版本。
    # ------------------------------------------------------------------
    pe = df["AShareProfitExpress"][required_columns["AShareProfitExpress"]].copy()
    pe.columns = ["instrument", "ann_dt", "report_period", "actual_profit"]
    pe["ann_dt"] = _parse_dates(pe["ann_dt"])
    pe["report_period"] = _parse_dates(pe["report_period"])
    pe["actual_profit"] = pd.to_numeric(pe["actual_profit"], errors="coerce")
    pe = pe.dropna(subset=["instrument", "ann_dt", "report_period"])
    pe = pe[pe["ann_dt"] >= start_date]
    if not pe.empty:
        pe = (
            pe.groupby(
                ["instrument", "ann_dt", "report_period"],
                as_index=False,
                sort=False,
            )["actual_profit"]
            .mean()
        )

    cs = df["AShareConsensusData"][required_columns["AShareConsensusData"]].copy()
    cs.columns = ["instrument", "est_dt", "report_period", "consensus_profit"]
    cs["est_dt"] = _parse_dates(cs["est_dt"])
    cs["report_period"] = _parse_dates(cs["report_period"])
    cs["consensus_profit"] = pd.to_numeric(cs["consensus_profit"], errors="coerce")
    cs = cs.dropna(subset=["instrument", "est_dt", "report_period"])
    cs = cs[cs["est_dt"] >= start_date]
    if not cs.empty:
        cs = (
            cs.groupby(
                ["instrument", "report_period", "est_dt"],
                as_index=False,
                sort=False,
            )["consensus_profit"]
            .mean()
        )

    if not pe.empty and not cs.empty:
        left_pe = pe.sort_values(
            ["ann_dt", "instrument", "report_period"], kind="mergesort"
        )
        right_cs = cs.sort_values(
            ["est_dt", "instrument", "report_period"], kind="mergesort"
        )
        matched = pd.merge_asof(
            left_pe,
            right_cs,
            left_on="ann_dt",
            right_on="est_dt",
            by=["instrument", "report_period"],
            direction="backward",
            allow_exact_matches=False,
        )
    else:
        matched = pe.copy()
        matched["est_dt"] = pd.NaT
        matched["consensus_profit"] = float("nan")

    matched["event_surprise"] = (
        matched["actual_profit"] - matched["consensus_profit"]
    ) / matched["consensus_profit"].abs()
    matched.loc[
        matched["actual_profit"].isna()
        | matched["consensus_profit"].isna()
        | (matched["consensus_profit"] == 0),
        "event_surprise",
    ] = float("nan")
    matched["event_surprise"] = _finite_or_nan(matched["event_surprise"])

    # 将公告日映射到不早于公告日的首个交易日。
    if not matched.empty:
        cal_series = pd.Series(dates)
        idx = cal_series.searchsorted(matched["ann_dt"].to_numpy(), side="left")
        matched["event_idx"] = idx
        valid_eff = idx < len(cal_series)
        matched["effective_date"] = pd.NaT
        if valid_eff.any():
            matched.loc[valid_eff, "effective_date"] = cal_series.iloc[
                idx[valid_eff]
            ].to_numpy()
        matched.loc[~valid_eff, "event_idx"] = -1

        ev = matched[matched["event_idx"] >= 0].copy()
    else:
        ev = matched.copy()

    if not ev.empty:
        # 同一证券同一生效交易日有多条事件时，取最近公告日；同日再按报告期确定性保留。
        ev = ev.sort_values(
            ["instrument", "effective_date", "ann_dt", "report_period"],
            kind="mergesort",
        )
        ev = ev.drop_duplicates(["instrument", "effective_date"], keep="last")

        panel = panel.reset_index(drop=True)
        panel["_row_id"] = panel.index
        date_idx_map = {d: i for i, d in enumerate(dates)}
        panel["date_idx"] = panel["date"].map(date_idx_map)

        left_ev = panel[["_row_id", "date", "instrument", "date_idx"]].sort_values(
            ["date", "instrument"], kind="mergesort"
        )
        right_ev = ev[
            ["effective_date", "instrument", "event_idx", "event_surprise"]
        ].sort_values(["effective_date", "instrument"], kind="mergesort")

        panel_ev = pd.merge_asof(
            left_ev,
            right_ev,
            left_on="date",
            right_on="effective_date",
            by="instrument",
            direction="backward",
        )

        panel_ev["event_component"] = 0.0
        days_since = panel_ev["date_idx"] - panel_ev["event_idx"]
        # 观察日及之前 20 个交易日内：days_since 取 0 到 19，共 20 个交易日。
        within_20 = (
            panel_ev["effective_date"].notna()
            & (days_since >= 0)
            & (days_since <= 19)
        )
        panel_ev.loc[within_20, "event_component"] = panel_ev.loc[
            within_20, "event_surprise"
        ]

        panel = panel.merge(
            panel_ev[["_row_id", "event_component"]],
            on="_row_id",
            how="left",
            sort=False,
        )
        panel = panel.drop(columns=["_row_id"])
    else:
        panel["event_component"] = 0.0

    if "date_idx" in panel.columns:
        panel = panel.drop(columns=["date_idx"])

    # ------------------------------------------------------------------
    # 横截面排名与综合分
    # ------------------------------------------------------------------
    panel = panel.sort_values(["date", "instrument"], kind="mergesort").reset_index(
        drop=True
    )

    panel["rank_beta"] = _rank_pct_by_date(panel, "upside_beta")
    panel["rank_event"] = _rank_pct_by_date(panel, "event_component")
    panel["rank_turn"] = _rank_pct_by_date(panel, "relative_turnover")
    panel["rank_retail"] = _rank_pct_by_date(panel, "retail_attention")

    panel["factor"] = (
        panel["rank_beta"]
        + panel["rank_event"]
        - panel["rank_turn"]
        - panel["rank_retail"]
    )
    panel["factor"] = _finite_or_nan(panel["factor"])

    out = panel[["date", "instrument", "factor"]].copy()
    out = out[out["date"] >= start_date]
    out = (
        out.drop_duplicates(["date", "instrument"])
        .sort_values(["date", "instrument"], kind="mergesort")
        .reset_index(drop=True)
    )
    return out
