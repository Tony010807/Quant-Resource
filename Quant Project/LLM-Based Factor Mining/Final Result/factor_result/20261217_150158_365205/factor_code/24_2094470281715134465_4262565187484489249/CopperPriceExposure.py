# 逻辑构造；使用配套 Wind SQL 的输出。
# 假设/待确认：原文分别讨论铜矿供给、铜杆开工与库存、LME挤仓、关税套利和非美库存紧张，这些均通过铜价影响铜企；量化合并为铜价敞口因子，不单独复刻TC、库存和价差指标。
# 假设/待确认：Wind A股表索引未提供铜价、铜精矿TC、LME和SHFE库存及Cash-3M价差；本因子用铜业务收入>0的A股同业组日收益作为铜价变动的日频市场代理，属于研究约定代理。
# 假设/待确认：同业组收益可能混入股票市场风险、风格和流动性影响；当需求崩塌主导价格或铜价与铜股走势脱钩时，因子有效性下降。
# 假设/待确认：分部收入按公告日可得版本对齐，缺失或无法归类不填充；无铜业务按0暴露处理，但不纳入实体。

import pandas as pd


def compute_CopperPriceExposure(df):
    """
    计算铜价敞口因子 CopperPriceExposure。

    因子公式：
        (COPPER_SEGMENT_REVENUE / TOTAL_REVENUE) * peer_return_20d(ADJ_CLOSE, COPPER_SEGMENT_REVENUE)

    主要口径：
    - COPPER_SEGMENT_REVENUE：观察日已公告最新报告期主营业务分产品收入中，
      属于铜矿、铜冶炼或铜加工类别的收入合计。按公告/修订可得日对齐；
      无铜业务为 0，铜业务收入 > 0 的股票进入铜同业组。
    - TOTAL_REVENUE：与铜分部收入同一报告期的合并报表营业收入。
      按 Wind 标准合并报表 statement_type 选择，并按公告/修订可得日做 point-in-time 对齐。
    - peer_return_20d：同日横截面中铜业务收入 > 0 且复权收盘价有效的其他股票，
      各自计算过去 20 个交易日累计收益后等权平均；剔除当前股票；
      有效同业少于 5 只时缺失。

    返回恰好包含 date、instrument、factor 三列的日频 DataFrame。
    仅输出 2020-01-01 起的 A 股交易日，每个交易日和证券最多一行。
    """
    required_columns = {
        "AShareEODPrices": [
            "s_info_windcode",
            "trade_dt",
            "s_dq_adjclose",
            "s_dq_tradestatus",
        ],
        "AShareSalesSegment": [
            "s_info_windcode",
            "report_period",
            "s_segment_item",
            "s_segment_sales",
            "opdate",
        ],
        "AShareIncome": [
            "s_info_windcode",
            "report_period",
            "ann_dt",
            "actual_ann_dt",
            "statement_type",
            "oper_rev",
            "opdate",
        ],
        "AShareIssuingDatePredict": [
            "s_info_windcode",
            "report_period",
            "s_stm_actual_issuingdate",
            "s_stm_correct_issuingdate",
        ],
        "AShareCalendar": ["trade_days"],
    }

    for table_name, cols in required_columns.items():
        if table_name not in df:
            raise KeyError(f"缺少输入表: {table_name}")
        missing_cols = [c for c in cols if c not in df[table_name].columns]
        if missing_cols:
            raise KeyError(f"表 {table_name} 缺少列: {missing_cols}")

    start_date = pd.Timestamp("2020-01-01")

    # Wind 标准合并报表代码。若数据中没有该报表类型，则营业收入口径无法确定并保留缺失。
    wind_merged_statement_types = {"408001000"}
    # Wind 交易状态：1 表示正常交易。非正常交易或缺失状态视为不可用价格，不插值。
    wind_trading_status = {"1"}

    def _parse_dt(series):
        """兼容 datetime、YYYYMMDD、YYYY-MM-DD 等常见日期格式。"""
        s = series.copy()
        if pd.api.types.is_datetime64_any_dtype(s):
            return pd.to_datetime(s, errors="coerce")

        s_str = s.astype("string").str.strip()
        s_str = s_str.str.replace(r"\.0$", "", regex=True)
        out = pd.Series(pd.NaT, index=s.index, dtype="datetime64[ns]")

        mask8 = s_str.str.fullmatch(r"\d{8}", na=False)
        if mask8.any():
            out.loc[mask8] = pd.to_datetime(
                s_str.loc[mask8], format="%Y%m%d", errors="coerce"
            )

        mask_rest = (~mask8) & s_str.notna()
        mask_rest &= s_str.ne("")
        mask_rest &= ~s_str.str.lower().isin(["nat", "nan"]).fillna(False)
        if mask_rest.any():
            out.loc[mask_rest] = pd.to_datetime(
                s_str.loc[mask_rest], format="mixed", errors="coerce"
            )
        return out

    def _max_dates(a, b):
        """逐元素取两个日期序列中的较晚非空值。"""
        a = pd.to_datetime(a, errors="coerce")
        b = pd.to_datetime(b, errors="coerce")
        out = a.copy()
        mask = b.notna() & (out.isna() | (b > out))
        out.loc[mask] = b.loc[mask]
        return out

    def _empty_out():
        return pd.DataFrame(
            {
                "date": pd.Series(dtype="datetime64[ns]"),
                "instrument": pd.Series(dtype="object"),
                "factor": pd.Series(dtype="float64"),
            }
        )

    # ------------------------------------------------------------------
    # 1. 交易日历
    # ------------------------------------------------------------------
    cal = df["AShareCalendar"][required_columns["AShareCalendar"]].copy()
    cal["trade_days"] = _parse_dt(cal["trade_days"])
    cal_dates = (
        cal.dropna(subset=["trade_days"])
        .drop_duplicates()
        .rename(columns={"trade_days": "date"})
    )
    cal_dates = (
        cal_dates[cal_dates["date"] >= start_date]
        .sort_values("date")
        .reset_index(drop=True)
    )
    if cal_dates.empty:
        return _empty_out()

    # ------------------------------------------------------------------
    # 2. 财务报告预计/实际披露日期，用于分部收入和营业收入公告日缺失时回退
    # ------------------------------------------------------------------
    iss = df["AShareIssuingDatePredict"][
        required_columns["AShareIssuingDatePredict"]
    ].copy()
    iss["instrument"] = iss["s_info_windcode"].astype("string").str.strip()
    iss = iss.dropna(subset=["instrument"])
    iss["instrument"] = iss["instrument"].astype(str)
    iss["report_period"] = _parse_dt(iss["report_period"])
    iss["actual_date"] = _parse_dt(iss["s_stm_actual_issuingdate"])
    iss["correct_date"] = _parse_dt(iss["s_stm_correct_issuingdate"])
    iss["issue_date"] = iss["actual_date"].where(
        iss["actual_date"].notna(), iss["correct_date"]
    )
    iss = iss.dropna(subset=["instrument", "report_period", "issue_date"])
    iss = iss[iss["report_period"] >= start_date].copy()

    if iss.empty:
        issue_map = pd.DataFrame(
            columns=["instrument", "report_period", "issue_date"]
        )
    else:
        issue_map = (
            iss.groupby(["instrument", "report_period"], as_index=False)[
                "issue_date"
            ]
            .min()
            .reset_index(drop=True)
        )

    # ------------------------------------------------------------------
    # 3. 营业收入：仅使用 Wind 标准合并报表，按公告日和修订可得日对齐版本
    # ------------------------------------------------------------------
    inc = df["AShareIncome"][required_columns["AShareIncome"]].copy()
    inc["instrument"] = inc["s_info_windcode"].astype("string").str.strip()
    inc = inc.dropna(subset=["instrument"])
    inc["instrument"] = inc["instrument"].astype(str)
    inc["report_period"] = _parse_dt(inc["report_period"])
    inc["actual_ann_dt"] = _parse_dt(inc["actual_ann_dt"])
    inc["ann_dt"] = _parse_dt(inc["ann_dt"])
    inc["opdate"] = _parse_dt(inc["opdate"])
    inc["oper_rev"] = pd.to_numeric(inc["oper_rev"], errors="coerce")

    statement_type = (
        inc["statement_type"]
        .astype("string")
        .str.strip()
        .str.replace(r"\.0$", "", regex=True)
    )
    inc = inc[statement_type.isin(wind_merged_statement_types)].copy()
    inc = inc[inc["report_period"] >= start_date].copy()

    inc = inc.merge(
        issue_map, on=["instrument", "report_period"], how="left"
    )
    ann_available = inc["actual_ann_dt"].where(
        inc["actual_ann_dt"].notna(), inc["ann_dt"]
    )
    ann_available = ann_available.where(ann_available.notna(), inc["issue_date"])
    inc["avail_date_inc"] = _max_dates(ann_available, inc["opdate"])
    inc = inc.dropna(subset=["instrument", "report_period", "avail_date_inc"])
    inc = inc[inc["avail_date_inc"] >= start_date].copy()

    if inc.empty:
        inc_ver = pd.DataFrame(
            columns=["instrument", "report_period", "avail_date_inc", "oper_rev"]
        )
    else:
        inc_g = (
            inc.groupby(
                ["instrument", "report_period", "avail_date_inc"], as_index=False
            )
            .agg(
                oper_rev_min=("oper_rev", "min"),
                oper_rev_max=("oper_rev", "max"),
            )
            .reset_index(drop=True)
        )
        # 同一证券、报告期和可得日内，若存在不同值则无法可靠确定版本，保留缺失。
        inc_g["oper_rev"] = inc_g["oper_rev_max"]
        inc_g.loc[
            inc_g["oper_rev_min"].ne(inc_g["oper_rev_max"]), "oper_rev"
        ] = float("nan")
        inc_ver = inc_g[
            ["instrument", "report_period", "avail_date_inc", "oper_rev"]
        ].copy()

    # ------------------------------------------------------------------
    # 4. 铜业务分部收入：严格限定铜矿、铜冶炼、铜加工类别，排除铜贸易等
    # ------------------------------------------------------------------
    seg = df["AShareSalesSegment"][required_columns["AShareSalesSegment"]].copy()
    seg["instrument"] = seg["s_info_windcode"].astype("string").str.strip()
    seg = seg.dropna(subset=["instrument"])
    seg["instrument"] = seg["instrument"].astype(str)
    seg["report_period"] = _parse_dt(seg["report_period"])
    seg["opdate"] = _parse_dt(seg["opdate"])
    seg["s_segment_sales"] = pd.to_numeric(
        seg["s_segment_sales"], errors="coerce"
    )

    seg = seg[seg["report_period"] >= start_date].copy()
    seg = seg.merge(
        issue_map, on=["instrument", "report_period"], how="left"
    )
    seg["avail_date_seg"] = _max_dates(seg["opdate"], seg["issue_date"])
    seg = seg.dropna(subset=["instrument", "report_period", "avail_date_seg"])
    seg = seg[seg["avail_date_seg"] >= start_date].copy()

    if seg.empty:
        return _empty_out()

    item_text = seg["s_segment_item"].fillna("").astype(str)
    copper_words = item_text.str.contains("铜", regex=False)
    copper_category = item_text.str.contains(
        r"铜矿|铜精矿|铜冶炼|铜加工|阴极铜|电解铜|精炼铜|铜材|铜管|铜杆|"
        r"铜板|铜带|铜箔|铜线|铜棒|铜合金|铜产品",
        regex=True,
    )
    exclude_trade = item_text.str.contains(
        r"贸易|物流|金融|投资|回收|废旧", regex=True
    )
    seg["is_copper"] = copper_words & copper_category & (~exclude_trade)
    seg["copper_sales"] = seg["s_segment_sales"].where(seg["is_copper"])
    seg["copper_missing"] = seg["is_copper"] & seg["s_segment_sales"].isna()

    seg_ver = (
        seg.groupby(
            ["instrument", "report_period", "avail_date_seg"], as_index=False
        )
        .agg(
            copper_rev=("copper_sales", lambda s: s.sum(min_count=1)),
            copper_count=("is_copper", "sum"),
            copper_missing=("copper_missing", "sum"),
        )
        .reset_index(drop=True)
    )

    # 无铜项目为 0；铜项目收入缺失导致合计不完整时为缺失。
    seg_ver["copper_rev"] = seg_ver["copper_rev"].where(
        seg_ver["copper_count"] > 0, 0.0
    )
    seg_ver.loc[seg_ver["copper_missing"] > 0, "copper_rev"] = float("nan")
    seg_ver = seg_ver[
        ["instrument", "report_period", "avail_date_seg", "copper_rev"]
    ].copy()

    copper_instruments = seg_ver.loc[
        seg_ver["copper_rev"] > 0, "instrument"
    ].unique()
    if len(copper_instruments) == 0:
        return _empty_out()

    seg_ver = seg_ver[
        seg_ver["instrument"].isin(copper_instruments)
    ].copy()
    if seg_ver.empty:
        return _empty_out()

    # ------------------------------------------------------------------
    # 5. 构造观察日已公告最新报告期状态：
    #    每个观察日，在 avail_date_seg <= date 的报告期中取最大 report_period；
    #    旧报告期晚公告时不得覆盖已公告的更新报告期。
    # ------------------------------------------------------------------
    seg_first = (
        seg_ver.groupby(["instrument", "report_period"], as_index=False)[
            "avail_date_seg"
        ]
        .min()
        .reset_index(drop=True)
    )
    cand_day = (
        seg_first.groupby(
            ["instrument", "avail_date_seg"], as_index=False
        )["report_period"]
        .max()
        .reset_index(drop=True)
    )
    cand_day = (
        cand_day.sort_values(["instrument", "avail_date_seg"])
        .reset_index(drop=True)
    )
    cand_day["running_max"] = cand_day.groupby(
        "instrument", sort=False
    )["report_period"].cummax()
    prev_max = cand_day.groupby("instrument", sort=False)["running_max"].shift(1)
    change = cand_day[
        prev_max.isna() | (cand_day["running_max"] > prev_max)
    ].copy()

    state_changes = (
        change.rename(
            columns={
                "avail_date_seg": "state_date",
                "running_max": "report_period",
            }
        )[["instrument", "state_date", "report_period"]]
        .sort_values(["state_date", "instrument"])
        .reset_index(drop=True)
    )

    # ------------------------------------------------------------------
    # 6. 日频复权收盘价：仅保留正常交易且价格有效的观测，停牌不插值
    # ------------------------------------------------------------------
    eod = df["AShareEODPrices"][required_columns["AShareEODPrices"]].copy()
    eod["instrument"] = eod["s_info_windcode"].astype("string").str.strip()
    eod = eod.dropna(subset=["instrument"])
    eod["instrument"] = eod["instrument"].astype(str)
    eod["trade_dt"] = _parse_dt(eod["trade_dt"])
    eod["s_dq_adjclose"] = pd.to_numeric(
        eod["s_dq_adjclose"], errors="coerce"
    )

    status = (
        eod["s_dq_tradestatus"]
        .astype("string")
        .str.strip()
        .str.replace(r"\.0$", "", regex=True)
    )
    valid_status = status.isin(wind_trading_status).fillna(False)
    price_ok = (
        eod["s_dq_adjclose"].notna()
        & (eod["s_dq_adjclose"] > 0)
        & valid_status
    )
    eod["adj_close"] = eod["s_dq_adjclose"].where(price_ok, float("nan"))

    eod = eod[eod["trade_dt"] >= start_date].copy()
    eod = eod[eod["instrument"].isin(copper_instruments)].copy()
    eod = eod.dropna(subset=["instrument", "trade_dt"])
    eod = eod[eod["adj_close"].notna()].copy()
    if eod.empty:
        return _empty_out()

    eod = (
        eod.sort_values(["instrument", "trade_dt"])
        .drop_duplicates(subset=["instrument", "trade_dt"], keep="last")
        .reset_index(drop=True)
    )
    max_date = eod["trade_dt"].max()
    eod_instruments = eod["instrument"].unique()

    cal_dates = cal_dates[cal_dates["date"] <= max_date].copy()
    if cal_dates.empty:
        return _empty_out()

    # ------------------------------------------------------------------
    # 7. 建立证券-交易日面板并计算个股 20 日累计收益
    # ------------------------------------------------------------------
    inst = pd.DataFrame({"instrument": eod_instruments})
    panel = inst.merge(cal_dates, how="cross")
    panel = panel.merge(
        eod[["instrument", "trade_dt", "adj_close"]],
        left_on=["instrument", "date"],
        right_on=["instrument", "trade_dt"],
        how="left",
    ).drop(columns=["trade_dt"])

    panel["valid_price"] = panel["adj_close"].notna() & (
        panel["adj_close"] > 0
    )
    panel = (
        panel.sort_values(["instrument", "date"])
        .reset_index(drop=True)
    )

    panel["valid_price_int"] = panel["valid_price"].astype("int64")
    panel["valid_count_20"] = panel.groupby(
        "instrument", sort=False
    )["valid_price_int"].transform(
        lambda s: s.rolling(window=20, min_periods=1).sum()
    )
    panel["adj_close_lag20"] = panel.groupby(
        "instrument", sort=False
    )["adj_close"].shift(20)

    panel["return_20d"] = panel["adj_close"] / panel["adj_close_lag20"] - 1.0
    ret_mask = (
        panel["valid_price"]
        & panel["adj_close_lag20"].notna()
        & (panel["adj_close_lag20"] > 0)
        & (panel["valid_count_20"] >= 15)
    )
    panel["return_20d"] = panel["return_20d"].where(ret_mask, float("nan"))
    panel["return_20d"] = panel["return_20d"].replace(
        [float("inf"), float("-inf")], float("nan")
    )

    # ------------------------------------------------------------------
    # 8. 对齐观察日已公告最新报告期及该报告期的铜业务收入
    # ------------------------------------------------------------------
    panel = (
        panel.sort_values(["date", "instrument"])
        .reset_index(drop=True)
    )
    panel = pd.merge_asof(
        panel,
        state_changes,
        left_on="date",
        right_on="state_date",
        by="instrument",
        direction="backward",
    )

    panel_rp = panel[panel["report_period"].notna()].copy()
    panel_no_rp = panel[panel["report_period"].isna()].copy()
    panel_no_rp["copper_rev"] = float("nan")
    panel_no_rp["seg_avail_date"] = pd.NaT

    if not panel_rp.empty:
        panel_rp = (
            panel_rp.sort_values(["date", "instrument", "report_period"])
            .reset_index(drop=True)
        )
        seg_ver_sorted = (
            seg_ver.rename(columns={"avail_date_seg": "seg_avail_date"})
            .sort_values(["seg_avail_date", "instrument", "report_period"])
            .reset_index(drop=True)
        )
        panel_rp = pd.merge_asof(
            panel_rp,
            seg_ver_sorted[
                ["instrument", "report_period", "seg_avail_date", "copper_rev"]
            ],
            left_on="date",
            right_on="seg_avail_date",
            by=["instrument", "report_period"],
            direction="backward",
        )
    else:
        panel_rp["copper_rev"] = float("nan")
        panel_rp["seg_avail_date"] = pd.NaT

    panel = pd.concat(
        [panel_rp, panel_no_rp], ignore_index=True, sort=False
    )

    # ------------------------------------------------------------------
    # 9. 对齐同一报告期的营业收入
    # ------------------------------------------------------------------
    panel = (
        panel.sort_values(["date", "instrument"])
        .reset_index(drop=True)
    )
    panel_rp2 = panel[panel["report_period"].notna()].copy()
    panel_no_rp2 = panel[panel["report_period"].isna()].copy()
    panel_no_rp2["oper_rev"] = float("nan")
    panel_no_rp2["inc_avail_date"] = pd.NaT

    if not panel_rp2.empty and not inc_ver.empty:
        panel_rp2 = (
            panel_rp2.sort_values(["date", "instrument", "report_period"])
            .reset_index(drop=True)
        )
        inc_ver_sorted = (
            inc_ver.rename(columns={"avail_date_inc": "inc_avail_date"})
            .sort_values(["inc_avail_date", "instrument", "report_period"])
            .reset_index(drop=True)
        )
        panel_rp2 = pd.merge_asof(
            panel_rp2,
            inc_ver_sorted[
                ["instrument", "report_period", "inc_avail_date", "oper_rev"]
            ],
            left_on="date",
            right_on="inc_avail_date",
            by=["instrument", "report_period"],
            direction="backward",
        )
    else:
        panel_rp2["oper_rev"] = float("nan")
        panel_rp2["inc_avail_date"] = pd.NaT

    panel = pd.concat(
        [panel_rp2, panel_no_rp2], ignore_index=True, sort=False
    )

    panel["copper_rev"] = pd.to_numeric(
        panel["copper_rev"], errors="coerce"
    )
    panel["oper_rev"] = pd.to_numeric(panel["oper_rev"], errors="coerce")

    # ------------------------------------------------------------------
    # 10. 同日铜同业组 20 日等权收益，剔除当前股票
    # ------------------------------------------------------------------
    peer_pool = panel[
        (panel["copper_rev"] > 0)
        & panel["return_20d"].notna()
        & panel["valid_price"]
    ].copy()

    if peer_pool.empty:
        panel["total_sum"] = 0.0
        panel["total_count"] = 0
    else:
        daily_stats = (
            peer_pool.groupby("date", as_index=False)
            .agg(
                total_sum=("return_20d", "sum"),
                total_count=("return_20d", "size"),
            )
            .reset_index(drop=True)
        )
        panel = panel.merge(daily_stats, on="date", how="left")

    panel["total_sum"] = panel["total_sum"].fillna(0.0)
    panel["total_count"] = panel["total_count"].fillna(0).astype("int64")

    row_in_pool = (
        (panel["copper_rev"] > 0)
        & panel["return_20d"].notna()
        & panel["valid_price"]
    ).astype("int64")
    own_return = panel["return_20d"].fillna(0.0)

    peer_sum = panel["total_sum"] - own_return * row_in_pool
    peer_count = panel["total_count"] - row_in_pool

    panel["peer_return_20d"] = float("nan")
    valid_peer = peer_count >= 5
    panel.loc[valid_peer, "peer_return_20d"] = (
        peer_sum.loc[valid_peer] / peer_count.loc[valid_peer]
    )

    # ------------------------------------------------------------------
    # 11. 铜业务收入占比 * 同业组 20 日收益
    # ------------------------------------------------------------------
    panel["exposure"] = float("nan")
    exp_mask = (panel["copper_rev"] > 0) & (panel["oper_rev"] > 0)
    panel.loc[exp_mask, "exposure"] = (
        panel.loc[exp_mask, "copper_rev"]
        / panel.loc[exp_mask, "oper_rev"]
    )

    panel["factor"] = panel["exposure"] * panel["peer_return_20d"]
    panel["factor"] = panel["factor"].replace(
        [float("inf"), float("-inf")], float("nan")
    )

    # 实体要求：正铜业务收入、有效营业收入、观察日有效复权收盘价。
    out = panel[
        (panel["date"] >= start_date)
        & panel["valid_price"]
        & (panel["copper_rev"] > 0)
        & (panel["oper_rev"] > 0)
    ].copy()

    out = (
        out[["date", "instrument", "factor"]]
        .sort_values(["date", "instrument"])
        .drop_duplicates(subset=["date", "instrument"], keep="last")
        .reset_index(drop=True)
    )
    return out
