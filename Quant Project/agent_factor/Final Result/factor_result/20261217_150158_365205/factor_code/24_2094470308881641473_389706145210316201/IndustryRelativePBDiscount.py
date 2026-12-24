# 逻辑构造；使用配套 Wind SQL 的输出。
# 假设/待确认：BVPS取最新已披露报告期，按公告日对齐，不使用预测值或未来修正值。
# 假设/待确认：PB使用未复权收盘价与每股净资产同币种、同会计口径；负净资产或缺失剔除。
# 假设/待确认：行业中性化使用观察日有效行业分类，同日同行业至少5只股票；不足时用全市场PB中位数替代。
# 假设/待确认：低PB可能反映资产质量或盈利风险，本因子仅做行业相对估值，不额外风险调整。
# 假设/待确认：2020-01-01前不读取，窗口不足保留缺失。

import pandas as pd


def compute_IndustryRelativePBDiscount(df):
    """
    计算行业相对 PB 折价因子 IndustryRelativePBDiscount。

    因子定义：
        同日同行业 PB 中位数 - 个股 PB

    处理口径：
        1. 个股 PB = 观察日未复权收盘价 / 观察日已披露最新报告期每股净资产(BPS)。
        2. 仅使用 PB 非缺失且 BPS 大于 0 的股票参与中位数计算。
        3. 行业分组以观察日有效行业分类为准；组内有效股票少于 5 只时使用全市场 PB 中位数。
        4. 财务数据严格按公告日对齐，不使用观察日之后公告的版本。
        5. 输出 2020-01-01 起的 A 股交易日，保留首末观察日之间的交易日，缺失保留 NaN。
    """
    required_columns = {
        "AShareEODPrices": ["s_info_windcode", "trade_dt", "s_dq_close"],
        "AShareFinancialIndicator": [
            "s_info_windcode",
            "report_period",
            "ann_dt",
            "s_fa_bps",
            "opdate",
        ],
        "AShareIndustriesClass": [
            "s_info_windcode",
            "wind_ind_code",
            "entry_dt",
            "remove_dt",
            "cur_sign",
        ],
        "AShareCalendar": ["trade_days"],
    }

    for table_name, cols in required_columns.items():
        if table_name not in df:
            raise ValueError(f"缺少输入表: {table_name}")
        missing_cols = [col for col in cols if col not in df[table_name].columns]
        if missing_cols:
            raise ValueError(f"表 {table_name} 缺少字段: {missing_cols}")

    def empty_result():
        return pd.DataFrame(
            {
                "date": pd.Series(dtype="datetime64[ns]"),
                "instrument": pd.Series(dtype="string"),
                "factor": pd.Series(dtype="float64"),
            }
        )

    start_date = pd.Timestamp("2020-01-01")

    # ------------------------------------------------------------------
    # 1. 交易日历
    # ------------------------------------------------------------------
    calendar = df["AShareCalendar"][["trade_days"]].copy()
    calendar["trade_days"] = pd.to_datetime(
        calendar["trade_days"], errors="coerce"
    ).dt.normalize()
    trade_days = (
        calendar["trade_days"]
        .dropna()
        .drop_duplicates()
        .sort_values()
        .reset_index(drop=True)
    )
    trade_days = trade_days[trade_days >= start_date].reset_index(drop=True)
    if trade_days.empty:
        return empty_result()

    # ------------------------------------------------------------------
    # 2. 日频收盘价
    # ------------------------------------------------------------------
    eod = df["AShareEODPrices"][["s_info_windcode", "trade_dt", "s_dq_close"]].copy()
    eod["instrument"] = eod["s_info_windcode"].astype("string")
    eod["date"] = pd.to_datetime(eod["trade_dt"], errors="coerce").dt.normalize()
    eod["close"] = pd.to_numeric(eod["s_dq_close"], errors="coerce")
    eod = eod.dropna(subset=["instrument", "date"])
    eod = eod[eod["date"] >= start_date]
    eod = eod[eod["date"].isin(trade_days)]
    if eod.empty:
        return empty_result()

    max_date = eod["date"].max()
    trade_days = trade_days[trade_days <= max_date].reset_index(drop=True)
    if trade_days.empty:
        return empty_result()

    instruments = (
        eod["instrument"]
        .dropna()
        .drop_duplicates()
        .sort_values()
        .reset_index(drop=True)
    )
    if instruments.empty:
        return empty_result()

    # 同一证券同一交易日去重；排序后保留最后一条，避免依赖查询返回顺序。
    eod_prices = eod[["date", "instrument", "close"]].copy()
    eod_prices = (
        eod_prices.sort_values(
            ["date", "instrument", "close"], na_position="first"
        )
        .drop_duplicates(["date", "instrument"], keep="last")
        .reset_index(drop=True)
    )

    # 每个证券的首末价格观察日，用于保留其上市/观察区间内的全部交易日。
    ranges = (
        eod.groupby("instrument", as_index=False)["date"]
        .agg(start_date="min", end_date="max")
    )

    # ------------------------------------------------------------------
    # 3. 构建日频观察面板：证券 × 交易日，并按各证券首末价格日截取
    # ------------------------------------------------------------------
    dates_df = pd.DataFrame({"date": trade_days})
    inst_df = pd.DataFrame({"instrument": instruments})
    panel = dates_df.merge(inst_df, how="cross")
    panel = panel.merge(ranges, on="instrument", how="inner")
    panel = panel[
        (panel["date"] >= panel["start_date"])
        & (panel["date"] <= panel["end_date"])
    ]
    panel = panel.drop(columns=["start_date", "end_date"]).reset_index(drop=True)
    panel = panel.sort_values(["date", "instrument"]).reset_index(drop=True)
    panel = panel.merge(
        eod_prices, on=["date", "instrument"], how="left", sort=False
    )

    # ------------------------------------------------------------------
    # 4. 财务每股净资产：按公告日对齐，并选择观察日已披露最新报告期
    # ------------------------------------------------------------------
    fin = df["AShareFinancialIndicator"][
        ["s_info_windcode", "report_period", "ann_dt", "s_fa_bps", "opdate"]
    ].copy()
    fin["instrument"] = fin["s_info_windcode"].astype("string")
    fin["report_period"] = pd.to_datetime(
        fin["report_period"], errors="coerce"
    ).dt.normalize()
    fin["ann_dt"] = pd.to_datetime(fin["ann_dt"], errors="coerce").dt.normalize()
    fin["bps"] = pd.to_numeric(fin["s_fa_bps"], errors="coerce")
    fin = fin.dropna(subset=["instrument", "report_period", "ann_dt"])
    fin = fin[fin["instrument"].isin(instruments)]
    fin = fin[fin["ann_dt"] <= max_date]

    fin_events = fin[["instrument", "report_period", "ann_dt", "bps"]].copy()
    if not fin_events.empty:
        # 同一证券、同一报告期、同一公告日存在重复时，保留确定的一条。
        fin_events = fin_events.sort_values(
            ["ann_dt", "instrument", "report_period", "bps"],
            na_position="first",
        ).drop_duplicates(
            ["instrument", "report_period", "ann_dt"], keep="last"
        )

    if fin_events.empty:
        panel["report_period_current"] = pd.NaT
        panel["bps"] = float("nan")
    else:
        # 每个报告期首次可得的公告日。
        avail = (
            fin_events.groupby(
                ["instrument", "report_period"], as_index=False, sort=False
            )["ann_dt"]
            .min()
            .rename(columns={"ann_dt": "avail_date"})
        )

        # 按公告日推进，当前最新报告期取截至该日已披露报告期的最大值。
        avail = avail.sort_values(
            ["instrument", "avail_date", "report_period"]
        ).reset_index(drop=True)
        avail["report_period_current"] = avail.groupby("instrument")[
            "report_period"
        ].cummax()

        # 同一证券同一公告日只保留当日结束后的当前最新报告期。
        avail_events = (
            avail.sort_values(["avail_date", "instrument", "report_period"])
            .drop_duplicates(["instrument", "avail_date"], keep="last")
            .sort_values(["avail_date", "instrument"])
            .reset_index(drop=True)
        )

        panel = panel.sort_values(["date", "instrument"]).reset_index(drop=True)
        panel = pd.merge_asof(
            panel,
            avail_events[["avail_date", "instrument", "report_period_current"]],
            left_on="date",
            right_on="avail_date",
            by="instrument",
            direction="backward",
            allow_exact_matches=True,
        )
        panel = panel.reset_index(drop=True)
        panel["bps"] = float("nan")

        # 对当前最新报告期，再取观察日当时已公告的最新版本。
        mask = panel["report_period_current"].notna()
        if mask.any():
            left = panel.loc[
                mask, ["date", "instrument", "report_period_current"]
            ].copy()
            left["_orig_idx"] = left.index
            left = left.rename(
                columns={"report_period_current": "report_period"}
            )
            left = left.sort_values(
                ["date", "instrument", "report_period"]
            ).reset_index(drop=True)

            right = (
                fin_events[
                    ["ann_dt", "instrument", "report_period", "bps"]
                ]
                .sort_values(["ann_dt", "instrument", "report_period"])
                .reset_index(drop=True)
            )

            merged = pd.merge_asof(
                left,
                right,
                left_on="date",
                right_on="ann_dt",
                by=["instrument", "report_period"],
                direction="backward",
                allow_exact_matches=True,
            )
            bps_series = merged.set_index("_orig_idx")["bps"]
            panel["bps"] = bps_series.reindex(panel.index)

    # ------------------------------------------------------------------
    # 5. 行业分类：按证券和归属区间对齐观察日有效行业
    # ------------------------------------------------------------------
    ind = df["AShareIndustriesClass"][
        ["s_info_windcode", "wind_ind_code", "entry_dt", "remove_dt", "cur_sign"]
    ].copy()
    ind["instrument"] = ind["s_info_windcode"].astype("string")
    ind["industry"] = ind["wind_ind_code"].astype("string")
    ind["industry"] = ind["industry"].where(ind["industry"] != "", pd.NA)
    ind["entry_dt"] = pd.to_datetime(
        ind["entry_dt"], errors="coerce"
    ).dt.normalize()
    ind["remove_dt"] = pd.to_datetime(
        ind["remove_dt"], errors="coerce"
    ).dt.normalize()
    ind = ind.dropna(subset=["instrument", "entry_dt"])
    ind = ind[ind["instrument"].isin(instruments)]
    ind = ind[ind["entry_dt"] <= max_date]

    if ind.empty:
        panel["industry"] = pd.NA
    else:
        # 同一证券同一进入日存在多条记录时，按行业代码确定性保留一条。
        ind_sorted = (
            ind.sort_values(
                ["entry_dt", "instrument", "industry"], na_position="first"
            )
            .drop_duplicates(["instrument", "entry_dt"], keep="last")
            .sort_values(["entry_dt", "instrument"])
            .reset_index(drop=True)
        )

        panel = panel.sort_values(["date", "instrument"]).reset_index(drop=True)
        panel = pd.merge_asof(
            panel,
            ind_sorted[["entry_dt", "instrument", "industry", "remove_dt"]],
            left_on="date",
            right_on="entry_dt",
            by="instrument",
            direction="backward",
            allow_exact_matches=True,
        )

        # 归属区间按 [entry_dt, remove_dt) 理解；remove_dt 缺失表示仍然有效。
        invalid = panel["remove_dt"].notna() & (
            panel["date"] >= panel["remove_dt"]
        )
        panel.loc[invalid, "industry"] = pd.NA

    # ------------------------------------------------------------------
    # 6. 计算个股 PB，并做同日同行业中位数比较
    # ------------------------------------------------------------------
    close = pd.to_numeric(panel["close"], errors="coerce")
    bps = pd.to_numeric(panel["bps"], errors="coerce")
    pb = close / bps
    valid_pb = (bps > 0) & (close > 0) & pb.notna()
    pb = pb.where(valid_pb, float("nan"))
    pb = pb.replace([float("inf"), float("-inf")], float("nan"))
    panel["pb"] = pb
    panel["factor"] = float("nan")

    valid = panel.loc[
        panel["pb"].notna(), ["date", "instrument", "industry", "pb"]
    ].copy()

    if not valid.empty:
        valid["_orig_idx"] = valid.index

        # 全市场 PB 中位数用于行业有效样本少于 5 只时的回退。
        market_med = (
            valid.groupby("date", sort=False)["pb"]
            .median()
            .rename("market_median")
        )

        valid_ind = valid.loc[valid["industry"].notna()].copy()
        if not valid_ind.empty:
            group_stats = (
                valid_ind.groupby(
                    ["date", "industry"], sort=False
                )["pb"]
                .agg(group_median="median", group_count="size")
                .reset_index()
            )

            valid_ind = valid_ind.merge(
                group_stats,
                on=["date", "industry"],
                how="left",
                sort=False,
            )
            valid_ind = valid_ind.merge(
                market_med.reset_index(),
                on="date",
                how="left",
                sort=False,
            )

            use_group_median = valid_ind["group_count"] >= 5
            valid_ind["industry_median"] = valid_ind[
                "group_median"
            ].where(use_group_median, valid_ind["market_median"])
            valid_ind["factor"] = (
                valid_ind["industry_median"] - valid_ind["pb"]
            )

            panel.loc[
                valid_ind["_orig_idx"], "factor"
            ] = valid_ind["factor"]

    # ------------------------------------------------------------------
    # 7. 输出
    # ------------------------------------------------------------------
    out = panel[["date", "instrument", "factor"]].copy()
    out["instrument"] = out["instrument"].astype("string")
    out = (
        out.sort_values(["date", "instrument"])
        .reset_index(drop=True)
    )
    return out
