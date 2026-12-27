# 逻辑构造；使用配套 Wind SQL 的输出。
# 假设/待确认：假设PB历史分位可代表相对自身估值高低，市场成交额相对60日均值的扩张可代表风险偏好和增量资金改善，净利润同比为正可代表盈利上行。
# 假设/待确认：若上年同期净利润小于等于0，同比口径不稳定，按缺失处理；若上游只能提供已计算同比而不提供上年同期快照，则不符合本公式输入要求。
# 假设/待确认：未将基金持仓比例纳入公式，因为原文只将其作为行业低估佐证；本因子保留低估、风险偏好改善和盈利上行三个必要条件。
# 假设/待确认：不将原文中国银河的1.2倍PB、14.24元、1-1.9xPB区间等案例估值结论作为常量或筛选条件。

import pandas as pd


def compute_LowPBRiskAppetiteRepair(df):
    """
    计算 LowPBRiskAppetiteRepair 日频因子。

    已审核公式：
        (1 - PERCENTILE_RANK(PB_LF, 750))
        * MAX(MARKET_TURNOVER / MEAN(MARKET_TURNOVER, 60) - 1, 0)
        * MAX((NET_PROFIT_CURRENT - NET_PROFIT_PRIOR_YEAR_SAME_PERIOD)
              / ABS(NET_PROFIT_PRIOR_YEAR_SAME_PERIOD), 0)

    实现口径：
    - PB_LF 来自 Wind 字段 s_val_pb_new，按证券、交易日去重后使用，缺失不填充。
    - MARKET_TURNOVER 为 A 股市场日成交额汇总，按交易日滚动 60 日算术平均；
      缺失不填充，min_periods=60。
    - PB 历史分位按证券分组、交易日排序，使用包含当前值在内的过去 750 个交易日，
      min_periods=250，返回 0 到 1，0 为窗口最低、1 为窗口最高，并列取平均秩。
    - 财务数据仅使用 Wind 合并报表累计口径（含合并报表调整版本），
      按公告日不晚于观察日的最新可得版本对齐。
    - 当前净利润取观察日已公告的最新报告期；上年同期取该报告期上一年同期。
    - 按审核假设，上年同期净利润小于等于 0 或缺失时同比口径不稳定，置为缺失。
    - 仅输出 2020-01-01 起的 A 股交易日，按日频返回 date、instrument、factor。
    """
    required_columns = {
        "AShareEODDerivativeIndicator": ["s_info_windcode", "trade_dt", "s_val_pb_new"],
        "AShareEODPrices": ["s_info_windcode", "trade_dt", "s_dq_amount"],
        "AShareIncome": [
            "s_info_windcode",
            "report_period",
            "ann_dt",
            "statement_type",
            "net_profit_excl_min_int_inc",
        ],
        "AShareCalendar": ["trade_days"],
    }

    for table_name, cols in required_columns.items():
        if table_name not in df:
            raise ValueError(f"缺少输入表: {table_name}")
        missing_cols = [c for c in cols if c not in df[table_name].columns]
        if missing_cols:
            raise ValueError(f"表 {table_name} 缺少列: {missing_cols}")

    empty_result = pd.DataFrame(columns=["date", "instrument", "factor"])
    start_date = pd.Timestamp("2020-01-01")
    inf_vals = [float("inf"), float("-inf")]

    # ------------------------------------------------------------------
    # 交易日历：严格使用传入的 AShareCalendar.trade_days
    # ------------------------------------------------------------------
    cal = df["AShareCalendar"][["trade_days"]].copy()
    cal["date"] = pd.to_datetime(cal["trade_days"], errors="coerce").dt.normalize()
    cal = cal.dropna(subset=["date"])
    cal = cal[cal["date"] >= start_date][["date"]]
    cal = cal.drop_duplicates().sort_values("date").reset_index(drop=True)
    if cal.empty:
        return empty_result

    # ------------------------------------------------------------------
    # PB(LF) 日频数据
    # ------------------------------------------------------------------
    pb = df["AShareEODDerivativeIndicator"].copy()
    raw_code = pb["s_info_windcode"]
    pb["date"] = pd.to_datetime(pb["trade_dt"], errors="coerce").dt.normalize()
    pb["instrument"] = raw_code.astype(str).str.strip()
    pb.loc[raw_code.isna(), "instrument"] = pd.NA
    pb["instrument"] = pb["instrument"].replace({"": pd.NA})
    pb["PB_LF"] = pd.to_numeric(pb["s_val_pb_new"], errors="coerce")
    pb = pb.dropna(subset=["date", "instrument"])
    pb = pb[pb["date"] >= start_date].copy()
    pb["PB_LF"] = pb["PB_LF"].replace(inf_vals, float("nan"))
    pb = pb[["date", "instrument", "PB_LF"]].copy()
    if not pb.empty:
        pb = pb.groupby(
            ["date", "instrument"], as_index=False, sort=False
        )["PB_LF"].mean()

    # ------------------------------------------------------------------
    # 个股成交额汇总为 A 股市场总成交额
    # ------------------------------------------------------------------
    px = df["AShareEODPrices"].copy()
    raw_code = px["s_info_windcode"]
    px["date"] = pd.to_datetime(px["trade_dt"], errors="coerce").dt.normalize()
    px["instrument"] = raw_code.astype(str).str.strip()
    px.loc[raw_code.isna(), "instrument"] = pd.NA
    px["instrument"] = px["instrument"].replace({"": pd.NA})
    px["s_dq_amount"] = pd.to_numeric(px["s_dq_amount"], errors="coerce")
    px = px.dropna(subset=["date", "instrument"])
    px = px[px["date"] >= start_date].copy()
    px = px[["date", "instrument", "s_dq_amount"]].copy()

    if not px.empty:
        px = px.groupby(
            ["date", "instrument"], as_index=False, sort=False
        )["s_dq_amount"].mean()
        market = (
            px.groupby("date", as_index=False, sort=False)["s_dq_amount"]
            .sum(min_count=1)
            .rename(columns={"s_dq_amount": "mkt_turnover"})
        )
    else:
        market = pd.DataFrame(
            {
                "date": pd.Series(dtype="datetime64[ns]"),
                "mkt_turnover": pd.Series(dtype="float64"),
            }
        )

    # ------------------------------------------------------------------
    # 财务数据：合并报表累计口径（含调整版本）
    # Wind AShareIncome statement_type 映射：
    #   408001000 = 合并报表
    #   408003000 = 合并报表(调整)
    # 不使用单季度报表或母公司报表口径。
    # ------------------------------------------------------------------
    inc = df["AShareIncome"].copy()
    raw_code = inc["s_info_windcode"]
    inc["instrument"] = raw_code.astype(str).str.strip()
    inc.loc[raw_code.isna(), "instrument"] = pd.NA
    inc["instrument"] = inc["instrument"].replace({"": pd.NA})
    inc["report_period"] = pd.to_datetime(
        inc["report_period"], errors="coerce"
    ).dt.normalize()
    inc["ann_dt"] = pd.to_datetime(inc["ann_dt"], errors="coerce").dt.normalize()
    inc["net_profit"] = pd.to_numeric(
        inc["net_profit_excl_min_int_inc"], errors="coerce"
    )
    inc["statement_type"] = (
        inc["statement_type"]
        .astype(str)
        .str.strip()
        .str.replace(r"\.0$", "", regex=True)
    )

    inc_instruments = inc["instrument"].dropna().unique()

    inc = inc.dropna(subset=["instrument", "report_period", "ann_dt"])
    inc = inc[inc["ann_dt"] >= start_date].copy()
    inc["net_profit"] = inc["net_profit"].replace(inf_vals, float("nan"))
    inc = inc[inc["statement_type"].isin(["408001000", "408003000"])].copy()

    if not inc.empty:
        # 同一证券、报告期、公告日、报表类型内，若净利润唯一则保留，否则缺失。
        grouped_inc = inc.groupby(
            ["instrument", "report_period", "ann_dt", "statement_type"],
            as_index=False,
            sort=False,
        ).agg(
            np_min=("net_profit", "min"),
            np_nunique=("net_profit", "nunique"),
        )
        grouped_inc["net_profit"] = grouped_inc["np_min"].where(
            grouped_inc["np_nunique"] <= 1
        )
        grouped_inc["type_priority"] = grouped_inc["statement_type"].map(
            {"408001000": 1, "408003000": 2}
        ).fillna(0)
        grouped_inc["_has_np"] = grouped_inc["net_profit"].notna()

        # 同一公告日同时存在普通合并报表与调整版时，优先使用有有效值的调整版；
        # 若调整版无有效值，则回退到普通合并报表。
        grouped_inc = grouped_inc.sort_values(
            ["_has_np", "type_priority"], ascending=[False, False]
        )
        versions = grouped_inc.drop_duplicates(
            subset=["instrument", "report_period", "ann_dt"], keep="first"
        )
        versions = (
            versions[["instrument", "report_period", "ann_dt", "net_profit"]]
            .sort_values(["ann_dt", "instrument", "report_period"])
            .reset_index(drop=True)
        )
    else:
        versions = pd.DataFrame(
            columns=["instrument", "report_period", "ann_dt", "net_profit"]
        )

    # ------------------------------------------------------------------
    # 观察区间与证券范围
    # ------------------------------------------------------------------
    daily_max_candidates = []
    if not pb.empty and not pd.isna(pb["date"].max()):
        daily_max_candidates.append(pb["date"].max())
    if not px.empty and not pd.isna(px["date"].max()):
        daily_max_candidates.append(px["date"].max())
    if not daily_max_candidates:
        return empty_result

    daily_max = max(daily_max_candidates)
    dates = cal[
        (cal["date"] >= start_date) & (cal["date"] <= daily_max)
    ]["date"]
    dates = dates.drop_duplicates().sort_values().reset_index(drop=True)
    if dates.empty:
        return empty_result

    inst_series = []
    if not pb.empty:
        inst_series.append(pb["instrument"])
    if not px.empty:
        inst_series.append(px["instrument"])
    if len(inc_instruments) > 0:
        inst_series.append(pd.Series(inc_instruments, dtype="object"))
    if not inst_series:
        return empty_result

    instruments = pd.Index(
        pd.unique(pd.concat(inst_series, ignore_index=True).dropna())
    ).sort_values()
    if len(instruments) == 0:
        return empty_result

    # 交易日 × 证券日频观察面板；缺失输入保留 NaN。
    panel = pd.MultiIndex.from_product(
        [dates.tolist(), instruments.tolist()], names=["date", "instrument"]
    ).to_frame(index=False)
    panel = panel.sort_values(["date", "instrument"]).reset_index(drop=True)
    panel["_row_id"] = range(len(panel))

    panel = panel.merge(pb, on=["date", "instrument"], how="left", sort=False)

    # ------------------------------------------------------------------
    # 市场成交额相对 60 日均值的扩张幅度
    # ------------------------------------------------------------------
    market_daily = pd.DataFrame({"date": dates})
    market_daily = market_daily.merge(market, on="date", how="left", sort=False)
    market_daily = market_daily.sort_values("date").reset_index(drop=True)

    mkt_turnover = market_daily["mkt_turnover"]
    mean_60 = mkt_turnover.rolling(window=60, min_periods=60).mean()
    market_expansion = mkt_turnover / mean_60 - 1.0
    market_expansion = market_expansion.replace(inf_vals, float("nan"))
    market_expansion = market_expansion.clip(lower=0)
    market_daily["market_expansion"] = market_expansion

    panel = panel.merge(
        market_daily[["date", "market_expansion"]],
        on="date",
        how="left",
        sort=False,
    )

    # ------------------------------------------------------------------
    # PB 过去 750 个交易日滚动百分位排名
    # ------------------------------------------------------------------
    p_sorted = panel.sort_values(["instrument", "date"]).reset_index(drop=True)
    grouped_pb = p_sorted.groupby("instrument", sort=False)["PB_LF"]

    pb_rank = grouped_pb.rolling(window=750, min_periods=250).rank(
        method="average"
    )
    pb_rank = pb_rank.reset_index(level=0, drop=True)

    pb_count = grouped_pb.rolling(window=750, min_periods=250).count()
    pb_count = pb_count.reset_index(level=0, drop=True)

    # 0 为窗口最低、1 为窗口最高；并列由 average 平均秩处理。
    pb_pct_rank = (pb_rank - 1.0) / (pb_count - 1.0)
    pb_pct_rank = pb_pct_rank.replace(inf_vals, float("nan"))
    p_sorted["low_pb_score"] = 1.0 - pb_pct_rank

    panel = panel.merge(
        p_sorted[["_row_id", "low_pb_score"]],
        on="_row_id",
        how="left",
        sort=False,
    )

    # ------------------------------------------------------------------
    # 财务数据对齐：当前净利润与同报告期上年同期净利润
    # ------------------------------------------------------------------
    if versions.empty:
        panel["profit_growth"] = float("nan")
    else:
        # 每个报告期的首次公告日，用于确定观察日已公告的最新报告期。
        first_ann = versions.groupby(
            ["instrument", "report_period"], as_index=False, sort=False
        )["ann_dt"].min()

        schedule = first_ann.sort_values(
            ["ann_dt", "instrument", "report_period"]
        ).reset_index(drop=True)
        schedule["current_report_period"] = schedule.groupby(
            "instrument", sort=False
        )["report_period"].cummax()

        schedule_day = schedule.groupby(
            ["instrument", "ann_dt"], as_index=False, sort=False
        )["current_report_period"].max()
        schedule_day = schedule_day.sort_values(
            ["ann_dt", "instrument"]
        ).reset_index(drop=True)

        fin_left = panel[["_row_id", "date", "instrument"]].copy()
        fin_left = fin_left.sort_values(["date", "instrument"]).reset_index(drop=True)
        fin_left = pd.merge_asof(
            fin_left,
            schedule_day,
            left_on="date",
            right_on="ann_dt",
            by="instrument",
            direction="backward",
        )
        fin_left = fin_left.drop(columns=["ann_dt"], errors="ignore")

        # 当前报告期净利润：取观察日当时该报告期最新可得版本。
        cur_left = fin_left[fin_left["current_report_period"].notna()].copy()
        cur_left["report_period"] = cur_left["current_report_period"]
        cur_left = cur_left.sort_values(
            ["date", "instrument", "report_period"]
        ).reset_index(drop=True)

        cur_right = versions.sort_values(
            ["ann_dt", "instrument", "report_period"]
        ).reset_index(drop=True)

        if cur_left.empty:
            cur_merged = cur_left.copy()
            cur_merged["NET_PROFIT_CURRENT"] = float("nan")
        else:
            cur_merged = pd.merge_asof(
                cur_left,
                cur_right,
                left_on="date",
                right_on="ann_dt",
                left_by=["instrument", "report_period"],
                right_by=["instrument", "report_period"],
                direction="backward",
                suffixes=("", "_fin"),
            )
            cur_merged = cur_merged.rename(
                columns={"net_profit": "NET_PROFIT_CURRENT"}
            )

        cur_invalid = fin_left[fin_left["current_report_period"].isna()].copy()
        cur_invalid["NET_PROFIT_CURRENT"] = float("nan")
        cur_all = pd.concat(
            [cur_merged, cur_invalid], ignore_index=True, sort=False
        )
        cur_all = cur_all[
            [
                "_row_id",
                "date",
                "instrument",
                "current_report_period",
                "NET_PROFIT_CURRENT",
            ]
        ].copy()

        # 上年同期报告期净利润。
        cur_all["prior_report_period"] = (
            cur_all["current_report_period"] - pd.DateOffset(years=1)
        )
        prior_left = cur_all[cur_all["prior_report_period"].notna()].copy()
        prior_left = prior_left.rename(columns={"prior_report_period": "report_period"})
        prior_left = prior_left.sort_values(
            ["date", "instrument", "report_period"]
        ).reset_index(drop=True)

        if prior_left.empty:
            prior_merged = prior_left.copy()
            prior_merged["NET_PROFIT_PRIOR_YEAR_SAME_PERIOD"] = float("nan")
        else:
            prior_merged = pd.merge_asof(
                prior_left,
                cur_right,
                left_on="date",
                right_on="ann_dt",
                left_by=["instrument", "report_period"],
                right_by=["instrument", "report_period"],
                direction="backward",
                suffixes=("", "_fin"),
            )
            prior_merged = prior_merged.rename(
                columns={"net_profit": "NET_PROFIT_PRIOR_YEAR_SAME_PERIOD"}
            )

        prior_invalid = cur_all[cur_all["prior_report_period"].isna()].copy()
        prior_invalid["NET_PROFIT_PRIOR_YEAR_SAME_PERIOD"] = float("nan")
        prior_all = pd.concat(
            [prior_merged, prior_invalid], ignore_index=True, sort=False
        )
        prior_all = prior_all[
            ["_row_id", "NET_PROFIT_PRIOR_YEAR_SAME_PERIOD"]
        ].copy()

        fin = cur_all[["_row_id", "NET_PROFIT_CURRENT"]].merge(
            prior_all, on="_row_id", how="left", sort=False
        )

        current_profit = pd.to_numeric(fin["NET_PROFIT_CURRENT"], errors="coerce")
        prior_profit = pd.to_numeric(
            fin["NET_PROFIT_PRIOR_YEAR_SAME_PERIOD"], errors="coerce"
        )

        # 按审核假设：上年同期净利润小于等于 0 或缺失时，同比口径不稳定，置缺失。
        prior_profit_valid = prior_profit.where(prior_profit > 0.0)
        profit_growth = (
            current_profit - prior_profit_valid
        ) / prior_profit_valid.abs()
        profit_growth = profit_growth.replace(inf_vals, float("nan"))
        profit_growth = profit_growth.clip(lower=0)
        fin["profit_growth"] = profit_growth

        panel = panel.merge(
            fin[["_row_id", "profit_growth"]],
            on="_row_id",
            how="left",
            sort=False,
        )

    if "profit_growth" not in panel.columns:
        panel["profit_growth"] = float("nan")

    # ------------------------------------------------------------------
    # 合成因子
    # ------------------------------------------------------------------
    factor = (
        panel["low_pb_score"]
        * panel["market_expansion"]
        * panel["profit_growth"]
    )
    factor = factor.replace(inf_vals, float("nan"))
    factor = pd.to_numeric(factor, errors="coerce")

    result = panel[["date", "instrument"]].copy()
    result["factor"] = factor
    result = result.sort_values(["date", "instrument"]).reset_index(drop=True)

    return result[["date", "instrument", "factor"]]
