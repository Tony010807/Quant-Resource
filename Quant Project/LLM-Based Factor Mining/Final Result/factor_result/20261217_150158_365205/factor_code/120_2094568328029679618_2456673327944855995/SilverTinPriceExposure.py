# 逻辑构造；使用配套 Wind SQL 的输出。
# 假设/待确认：Wind目录无商品价格表，因此以银/锡收入敞口为正的矿企股票等权组合的20日收益率作为银/锡价格变化的日频代理；该代理受股票市场整体波动影响，可能引入噪声。
# 假设/待确认：银/锡收入占比取观察日可得的最新财报期，由AShareSalesSegment按产品名称匹配白银/锡相关项目计算；未披露或无法匹配视为缺失，不插补。
# 假设/待确认：组合内股票需有至少20个交易日价格历史，不足20日不纳入组合；若某日组合无合格股票，则该日因子缺失。
# 假设/待确认：不将案例公司、行业或指数成分作为筛选条件；所有具备所需数据的股票按统一规则计算。
# 假设/待确认：2020-01-01之前的原始记录不读取，窗口或基期不足时保留缺失。

import pandas as pd


def compute_SilverTinPriceExposure(df):
    """
    计算 SilverTinPriceExposure 因子。

    因子定义：
        PEER_RET20(AShareEODPrices, SILVER_REVENUE_SHARE) * SILVER_REVENUE_SHARE
      + PEER_RET20(AShareEODPrices, TIN_REVENUE_SHARE) * TIN_REVENUE_SHARE

    其中 PEER_RET20 为每个观察日对相应收入敞口大于 0 且具有 20 个可得价格交易日历史的股票，
    计算 20 日简单收益率后等权平均。收入敞口取观察日可得的最新财报期，由 AShareSalesSegment
    按产品名称匹配白银/锡相关项目，除以 AShareIncome 同报告期营业收入得到。

    返回列：date、instrument、factor。
    """
    required_columns = {
        "AShareEODPrices": ["s_info_windcode", "trade_dt", "s_dq_adjclose"],
        "AShareSalesSegment": [
            "s_info_windcode",
            "report_period",
            "s_segment_item",
            "s_segment_itemcode",
            "s_segment_sales",
            "opdate",
        ],
        "AShareIncome": [
            "s_info_windcode",
            "report_period",
            "actual_ann_dt",
            "ann_dt",
            "statement_type",
            "oper_rev",
            "opdate",
        ],
        "AShareCalendar": ["trade_days"],
    }

    # 检查输入表与字段是否齐备
    for table, cols in required_columns.items():
        if table not in df:
            raise ValueError(f"缺少表: {table}")
        missing = [c for c in cols if c not in df[table].columns]
        if missing:
            raise ValueError(f"表 {table} 缺少列: {missing}")

    # 独立工作表，保持传入数据不变
    eod = df["AShareEODPrices"].copy()
    seg = df["AShareSalesSegment"].copy()
    inc = df["AShareIncome"].copy()
    cal = df["AShareCalendar"].copy()

    # 交易日历
    cal["trade_days"] = pd.to_datetime(cal["trade_days"], errors="coerce").dt.normalize()
    cal_dates = cal["trade_days"].dropna().drop_duplicates().sort_values()
    cal_dates = cal_dates[cal_dates >= pd.Timestamp("2020-01-01")]
    if cal_dates.empty:
        return pd.DataFrame(columns=["date", "instrument", "factor"])

    # 行情数据处理
    eod["trade_dt"] = pd.to_datetime(eod["trade_dt"], errors="coerce").dt.normalize()
    eod["s_dq_adjclose"] = pd.to_numeric(eod["s_dq_adjclose"], errors="coerce")
    eod = eod.dropna(subset=["s_info_windcode", "trade_dt"]).copy()
    eod = eod[eod["trade_dt"] >= pd.Timestamp("2020-01-01")].copy()
    if eod.empty:
        return pd.DataFrame(columns=["date", "instrument", "factor"])

    max_eod = eod["trade_dt"].max()
    trade_days = cal_dates[cal_dates <= max_eod]
    if trade_days.empty:
        return pd.DataFrame(columns=["date", "instrument", "factor"])

    eod = eod[eod["trade_dt"].isin(trade_days)].copy()
    if eod.empty:
        return pd.DataFrame(columns=["date", "instrument", "factor"])

    eod = eod.sort_values(["s_info_windcode", "trade_dt"]).drop_duplicates(
        subset=["s_info_windcode", "trade_dt"], keep="last"
    )
    eod = eod.rename(columns={"s_info_windcode": "instrument", "trade_dt": "date"})
    eod = eod.sort_values(["instrument", "date"]).copy()

    # 按证券、按可得交易日计算 20 日简单收益率
    eod["price_lag20"] = eod.groupby("instrument", sort=False)["s_dq_adjclose"].shift(20)
    eod["ret20"] = eod["s_dq_adjclose"] / eod["price_lag20"] - 1.0
    eod["ret20"] = eod["ret20"].where(
        (eod["s_dq_adjclose"] > 0) & (eod["price_lag20"] > 0)
    )
    eod["ret20"] = eod["ret20"].replace([float("inf"), float("-inf")], float("nan"))
    ret_df = eod[["date", "instrument", "ret20"]].copy()

    # 分部收入：按产品名称匹配白银/锡相关项目
    seg["report_period"] = pd.to_datetime(seg["report_period"], errors="coerce").dt.normalize()
    seg["opdate"] = pd.to_datetime(seg["opdate"], errors="coerce").dt.normalize()
    seg["s_segment_sales"] = pd.to_numeric(seg["s_segment_sales"], errors="coerce")
    seg = seg.dropna(subset=["s_info_windcode", "report_period", "opdate"]).copy()
    seg = seg[seg["opdate"] >= pd.Timestamp("2020-01-01")].copy()

    if not seg.empty:
        item_str = seg["s_segment_item"].astype("string")
        silver_mask = (
            item_str.str.contains("银", na=False)
            & ~item_str.str.contains("银行", na=False)
        )
        tin_mask = item_str.str.contains("锡", na=False)

        seg["silver_sales_raw"] = seg["s_segment_sales"].where(silver_mask)
        seg["tin_sales_raw"] = seg["s_segment_sales"].where(tin_mask)

        seg_agg = seg.groupby(
            ["s_info_windcode", "report_period", "opdate"], as_index=False
        )[["silver_sales_raw", "tin_sales_raw"]].sum(min_count=1)

        seg_agg = seg_agg.rename(
            columns={
                "s_info_windcode": "instrument",
                "opdate": "avail_seg",
                "silver_sales_raw": "silver_sales",
                "tin_sales_raw": "tin_sales",
            }
        )
    else:
        seg_agg = pd.DataFrame(
            columns=["instrument", "report_period", "avail_seg", "silver_sales", "tin_sales"]
        )

    # 营业收入
    inc["report_period"] = pd.to_datetime(inc["report_period"], errors="coerce").dt.normalize()
    inc["actual_ann_dt"] = pd.to_datetime(inc["actual_ann_dt"], errors="coerce").dt.normalize()
    inc["oper_rev"] = pd.to_numeric(inc["oper_rev"], errors="coerce")
    inc = inc.dropna(subset=["s_info_windcode", "report_period", "actual_ann_dt", "oper_rev"]).copy()
    inc = inc[inc["actual_ann_dt"] >= pd.Timestamp("2020-01-01")].copy()

    if not inc.empty:
        # 同一证券、报告期、公告日存在多条记录时取最大值
        inc_agg = inc.groupby(
            ["s_info_windcode", "report_period", "actual_ann_dt"], as_index=False
        )["oper_rev"].max()
        inc_agg = inc_agg.rename(
            columns={"s_info_windcode": "instrument", "actual_ann_dt": "avail_inc"}
        )
    else:
        inc_agg = pd.DataFrame(
            columns=["instrument", "report_period", "avail_inc", "oper_rev"]
        )

    if inc_agg.empty:
        merged2 = ret_df.copy()
        merged2["silver_share"] = float("nan")
        merged2["tin_share"] = float("nan")
    else:
        # 以营业收入表确定观察日可得的最新财报期
        inc_report = inc_agg.groupby(
            ["instrument", "report_period"], as_index=False
        )["avail_inc"].min()
        inc_report = inc_report.rename(columns={"avail_inc": "first_avail_inc"})
        inc_report = inc_report.sort_values(
            ["instrument", "first_avail_inc", "report_period"]
        ).copy()

        inc_report["report_period_int"] = inc_report["report_period"].astype("int64")
        inc_report["selected_int"] = inc_report.groupby(
            "instrument", sort=False
        )["report_period_int"].cummax()
        inc_report["selected_report_period"] = pd.to_datetime(
            inc_report["selected_int"], unit="ns"
        )

        inc_events = inc_report.sort_values(
            ["instrument", "first_avail_inc", "report_period"]
        ).drop_duplicates(
            subset=["instrument", "first_avail_inc"], keep="last"
        ).copy()
        inc_events = inc_events[
            ["first_avail_inc", "instrument", "selected_report_period"]
        ]

        left1 = ret_df.sort_values(["date", "instrument"]).copy()
        right1 = inc_events.sort_values(["first_avail_inc", "instrument"]).copy()
        panel1 = pd.merge_asof(
            left1,
            right1,
            left_on="date",
            right_on="first_avail_inc",
            by="instrument",
            direction="backward",
            allow_exact_matches=True,
        )
        panel1["selected_report_period_key"] = panel1[
            "selected_report_period"
        ].fillna(pd.Timestamp("1900-01-01"))

        # 同一最新财报期的最新营业收入版本
        inc_versions = inc_agg.rename(
            columns={"report_period": "selected_report_period"}
        ).copy()
        inc_versions["selected_report_period_key"] = inc_versions[
            "selected_report_period"
        ]

        left_inc = panel1.sort_values(
            ["date", "instrument", "selected_report_period_key"]
        ).copy()
        right_inc = inc_versions.sort_values(
            ["avail_inc", "instrument", "selected_report_period_key"]
        ).copy()

        panel_inc = pd.merge_asof(
            left_inc,
            right_inc[
                ["avail_inc", "instrument", "selected_report_period_key", "oper_rev"]
            ],
            left_on="date",
            right_on="avail_inc",
            by=["instrument", "selected_report_period_key"],
            direction="backward",
            allow_exact_matches=True,
        )
        panel_inc.loc[left_inc["selected_report_period"].isna(), "oper_rev"] = float("nan")

        # 同一最新财报期的最新分部收入版本
        if seg_agg.empty:
            panel_seg = panel_inc.copy()
            panel_seg["silver_sales"] = float("nan")
            panel_seg["tin_sales"] = float("nan")
        else:
            seg_versions = seg_agg.rename(
                columns={"report_period": "selected_report_period"}
            ).copy()
            seg_versions["selected_report_period_key"] = seg_versions[
                "selected_report_period"
            ]

            left_seg = panel_inc.sort_values(
                ["date", "instrument", "selected_report_period_key"]
            ).copy()
            right_seg = seg_versions.sort_values(
                ["avail_seg", "instrument", "selected_report_period_key"]
            ).copy()

            panel_seg = pd.merge_asof(
                left_seg,
                right_seg[
                    [
                        "avail_seg",
                        "instrument",
                        "selected_report_period_key",
                        "silver_sales",
                        "tin_sales",
                    ]
                ],
                left_on="date",
                right_on="avail_seg",
                by=["instrument", "selected_report_period_key"],
                direction="backward",
                allow_exact_matches=True,
            )
            panel_seg.loc[
                left_seg["selected_report_period"].isna(),
                ["silver_sales", "tin_sales"],
            ] = float("nan")

        panel_seg["silver_share"] = panel_seg["silver_sales"] / panel_seg["oper_rev"]
        panel_seg["tin_share"] = panel_seg["tin_sales"] / panel_seg["oper_rev"]

        valid_rev = panel_seg["oper_rev"] > 0
        panel_seg[["silver_share", "tin_share"]] = panel_seg[
            ["silver_share", "tin_share"]
        ].mask(~valid_rev, float("nan"))
        panel_seg[["silver_share", "tin_share"]] = panel_seg[
            ["silver_share", "tin_share"]
        ].replace([float("inf"), float("-inf")], float("nan"))

        merged2 = panel_seg.drop(
            columns=[
                "first_avail_inc",
                "selected_report_period",
                "selected_report_period_key",
                "avail_inc",
                "avail_seg",
            ],
            errors="ignore",
        )

    # 分别计算白银、锡收入敞口等权组合的 20 日收益率
    silver_qual = merged2[
        (merged2["silver_share"] > 0) & merged2["ret20"].notna()
    ].copy()
    tin_qual = merged2[
        (merged2["tin_share"] > 0) & merged2["ret20"].notna()
    ].copy()

    if not silver_qual.empty:
        silver_peer = silver_qual.groupby("date", as_index=False)["ret20"].mean().rename(
            columns={"ret20": "silver_peer_ret"}
        )
    else:
        silver_peer = pd.DataFrame(columns=["date", "silver_peer_ret"])

    if not tin_qual.empty:
        tin_peer = tin_qual.groupby("date", as_index=False)["ret20"].mean().rename(
            columns={"ret20": "tin_peer_ret"}
        )
    else:
        tin_peer = pd.DataFrame(columns=["date", "tin_peer_ret"])

    merged2 = merged2.merge(silver_peer, on="date", how="left")
    merged2 = merged2.merge(tin_peer, on="date", how="left")

    # 个股因子 = 银代理收益 * 银收入占比 + 锡代理收益 * 锡收入占比
    silver_contrib = merged2["silver_share"] * merged2["silver_peer_ret"]
    tin_contrib = merged2["tin_share"] * merged2["tin_peer_ret"]

    # 收入占比已知为 0 时，即使对应代理收益缺失，该项贡献为 0
    silver_contrib = silver_contrib.mask(
        merged2["silver_share"].eq(0) & merged2["silver_peer_ret"].isna(), 0.0
    )
    tin_contrib = tin_contrib.mask(
        merged2["tin_share"].eq(0) & merged2["tin_peer_ret"].isna(), 0.0
    )

    factor = silver_contrib + tin_contrib
    factor = factor.where(
        merged2["silver_share"].notna() & merged2["tin_share"].notna(), float("nan")
    )
    factor = factor.replace([float("inf"), float("-inf")], float("nan"))

    out = merged2[["date", "instrument"]].copy()
    out["factor"] = factor
    out = out.drop_duplicates(subset=["date", "instrument"], keep="last")
    out = out[out["date"] >= pd.Timestamp("2020-01-01")].copy()
    out = out.sort_values(["date", "instrument"]).reset_index(drop=True)

    return out[["date", "instrument", "factor"]]
