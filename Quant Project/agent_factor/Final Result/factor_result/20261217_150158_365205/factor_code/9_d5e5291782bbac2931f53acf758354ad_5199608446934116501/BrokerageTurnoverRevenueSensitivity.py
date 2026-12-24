# 逻辑构造；使用配套 Wind SQL 的输出。
# 假设/待确认：经纪业务分项收入占比作为佣金收入敏感度的代理；佣金率变化、业务结构和市场份额差异会削弱该代理的精确性。
# 假设/待确认：市场成交额由全部A股当日成交金额汇总，缺失股票剔除；20日均值不足时信号缺失。
# 假设/待确认：未使用固定行业或固定公司清单，仅要求个股披露经纪业务分项和同报告期营业收入。
# 假设/待确认：未上市、停牌或报告期分项缺失的股票保留缺失，不插值、不填充。

import pandas as pd


def compute_BrokerageTurnoverRevenueSensitivity(df):
    """
    计算券商经纪业务收入对市场成交额相对中枢变化的敏感度因子。

    因子公式：
        (经纪业务分项收入 / 同报告期总营业收入)
        * (全市场日成交金额 / 其截至观察日最近20个交易日均值 - 1)

    输入 df 为 Wind 原始表字典，函数只使用 raw_input_tables 中列出的字段。
    返回日频 DataFrame，恰好包含 date、instrument、factor 三列。
    """
    required_columns = {
        "AShareSalesSegment": [
            "s_info_windcode",
            "report_period",
            "s_segment_item",
            "s_segment_itemcode",
            "s_segment_sales",
        ],
        "AShareIncome": [
            "s_info_windcode",
            "report_period",
            "actual_ann_dt",
            "ann_dt",
            "statement_type",
            "tot_oper_rev",
            "opdate",
        ],
        "AShareEODPrices": [
            "s_info_windcode",
            "trade_dt",
            "s_dq_amount",
        ],
        "AShareCalendar": [
            "trade_days",
        ],
    }

    if not isinstance(df, dict):
        raise TypeError("df 必须为字典，键为表名，值为原始记录 DataFrame。")

    for table_name, cols in required_columns.items():
        if table_name not in df:
            raise KeyError(f"缺少必需表：{table_name}")
        missing_cols = [c for c in cols if c not in df[table_name].columns]
        if missing_cols:
            raise KeyError(f"表 {table_name} 缺少必需列：{missing_cols}")

    start_date = pd.Timestamp("2020-01-01")
    empty_result = pd.DataFrame(columns=["date", "instrument", "factor"])

    # 交易日历：只保留 2020-01-01 起的 A 股交易日
    cal = df["AShareCalendar"].loc[:, ["trade_days"]].copy()
    cal["trade_days"] = pd.to_datetime(cal["trade_days"], errors="coerce").dt.normalize()
    cal_days = cal["trade_days"].dropna().drop_duplicates().sort_values()
    cal_days = cal_days[cal_days >= start_date]
    if cal_days.empty:
        return empty_result
    cal_days = pd.DatetimeIndex(cal_days)

    # 个股日行情：用于构造个股日频观察行及全市场成交额汇总
    px = df["AShareEODPrices"].loc[
        :, ["s_info_windcode", "trade_dt", "s_dq_amount"]
    ].copy()
    px["s_info_windcode"] = px["s_info_windcode"].astype("string")
    px["trade_dt"] = pd.to_datetime(px["trade_dt"], errors="coerce").dt.normalize()
    px["s_dq_amount"] = pd.to_numeric(px["s_dq_amount"], errors="coerce")
    px = px.dropna(subset=["s_info_windcode", "trade_dt"])
    px = px[px["trade_dt"].isin(cal_days)]
    if px.empty:
        return empty_result

    # 日行情表按证券和交易日唯一化，优先保留成交金额非缺失的记录
    px = px.sort_values(
        ["trade_dt", "s_info_windcode", "s_dq_amount"], na_position="last"
    )
    px = (
        px.drop_duplicates(["trade_dt", "s_info_windcode"], keep="first")
        .reset_index(drop=True)
    )

    # 全市场日成交额：对当日该字段非缺失的股票求和；全部缺失时保留 NaN
    mkt = (
        px.groupby("trade_dt", as_index=False)["s_dq_amount"]
        .sum(min_count=1)
        .rename(columns={"trade_dt": "date", "s_dq_amount": "market_amount"})
    )
    mkt = mkt.set_index("date").reindex(cal_days).rename_axis("date").reset_index()
    mkt["market_mean20"] = mkt["market_amount"].rolling(
        window=20, min_periods=20
    ).mean()
    mkt["market_shock"] = mkt["market_amount"] / mkt["market_mean20"] - 1.0
    mkt["market_shock"] = mkt["market_shock"].replace(
        [float("inf"), float("-inf")], float("nan")
    )

    # 经纪业务分项收入：按分项名称文本识别经纪业务，不猜测分项代码枚举值
    seg = df["AShareSalesSegment"].loc[
        :,
        [
            "s_info_windcode",
            "report_period",
            "s_segment_item",
            "s_segment_itemcode",
            "s_segment_sales",
        ],
    ].copy()
    seg["s_info_windcode"] = seg["s_info_windcode"].astype("string")
    seg["report_period"] = pd.to_datetime(
        seg["report_period"], errors="coerce"
    ).dt.normalize()
    seg["s_segment_sales"] = pd.to_numeric(seg["s_segment_sales"], errors="coerce")
    seg = seg.dropna(subset=["s_info_windcode", "report_period"])

    item_text = seg["s_segment_item"].astype("string").fillna("")
    is_broker_item = (
        item_text.str.contains("经纪", case=False, na=False)
        & ~item_text.str.contains("非经纪", case=False, na=False)
    ) | (
        item_text.str.contains("brokerage", case=False, na=False)
        & ~item_text.str.contains("non-brokerage", case=False, na=False)
    )

    seg_broker = seg.loc[is_broker_item & seg["s_segment_sales"].notna()].copy()
    if seg_broker.empty:
        broker = pd.DataFrame(
            {
                "instrument": pd.Series(dtype="string"),
                "report_period": pd.Series(dtype="datetime64[ns]"),
                "brokerage_revenue": pd.Series(dtype="float64"),
            }
        )
    else:
        broker = (
            seg_broker.groupby(
                ["s_info_windcode", "report_period"], as_index=False
            )["s_segment_sales"]
            .sum(min_count=1)
            .rename(
                columns={
                    "s_info_windcode": "instrument",
                    "s_segment_sales": "brokerage_revenue",
                }
            )
        )

    # 总营业收入：保留实际可得时间，按证券、报告期和公告日形成版本事件
    inc = df["AShareIncome"].loc[
        :,
        [
            "s_info_windcode",
            "report_period",
            "actual_ann_dt",
            "ann_dt",
            "statement_type",
            "tot_oper_rev",
            "opdate",
        ],
    ].copy()
    inc["s_info_windcode"] = inc["s_info_windcode"].astype("string")
    inc["report_period"] = pd.to_datetime(
        inc["report_period"], errors="coerce"
    ).dt.normalize()
    inc["actual_ann_dt"] = pd.to_datetime(
        inc["actual_ann_dt"], errors="coerce"
    ).dt.normalize()
    inc["ann_dt"] = pd.to_datetime(inc["ann_dt"], errors="coerce").dt.normalize()
    inc["tot_oper_rev"] = pd.to_numeric(inc["tot_oper_rev"], errors="coerce")

    # 实际公告日优先；若实际公告日缺失，则使用计划公告日作为可得时间兜底
    inc["avail_date"] = inc["actual_ann_dt"].where(
        inc["actual_ann_dt"].notna(), inc["ann_dt"]
    )
    inc = inc.dropna(subset=["s_info_windcode", "report_period", "avail_date"])

    if inc.empty:
        total_events = pd.DataFrame(
            {
                "instrument": pd.Series(dtype="string"),
                "report_period": pd.Series(dtype="datetime64[ns]"),
                "total_avail_date": pd.Series(dtype="datetime64[ns]"),
                "total_rev": pd.Series(dtype="float64"),
            }
        )
        period_first = pd.DataFrame(
            {
                "instrument": pd.Series(dtype="string"),
                "first_avail_date": pd.Series(dtype="datetime64[ns]"),
                "report_period": pd.Series(dtype="datetime64[ns]"),
            }
        )
    else:
        # 统一报表口径：每个证券优先选择合并报表口径；若无合并口径，
        # 则选择该证券记录数最多的口径，避免同一证券混用合并/母公司口径。
        inc["statement_type_str"] = (
            inc["statement_type"].astype("string").fillna("")
        )
        inc["is_consolidated"] = inc["statement_type_str"].str.contains(
            "合并|consolidated", case=False, na=False
        )

        st_counts = (
            inc.groupby(
                ["s_info_windcode", "statement_type_str"], as_index=False
            )
            .agg(
                n=("tot_oper_rev", "size"),
                is_cons=("is_consolidated", "max"),
            )
        )
        st_counts = st_counts.sort_values(
            ["s_info_windcode", "is_cons", "n", "statement_type_str"],
            ascending=[True, False, False, True],
        )
        chosen = st_counts.drop_duplicates(
            "s_info_windcode", keep="first"
        )[["s_info_windcode", "statement_type_str"]]
        inc = inc.merge(
            chosen,
            on=["s_info_windcode", "statement_type_str"],
            how="inner",
        )

        # 同一证券、同一报告期、同一公告日存在多个不同总营业收入值时，
        # 无法在不猜测口径的前提下确定唯一值，保留 NaN。
        tmp_total = (
            inc.groupby(
                ["s_info_windcode", "report_period", "avail_date"],
                as_index=False,
            )
            .agg(
                total_rev=("tot_oper_rev", "max"),
                n_unique=("tot_oper_rev", "nunique"),
            )
        )
        tmp_total.loc[tmp_total["n_unique"] != 1, "total_rev"] = float("nan")
        total_events = tmp_total[
            ["s_info_windcode", "report_period", "avail_date", "total_rev"]
        ].rename(
            columns={
                "s_info_windcode": "instrument",
                "avail_date": "total_avail_date",
            }
        )

        # 每个报告期首次可得时间
        period_first = (
            inc.groupby(
                ["s_info_windcode", "report_period"], as_index=False
            )["avail_date"]
            .min()
            .rename(
                columns={
                    "s_info_windcode": "instrument",
                    "avail_date": "first_avail_date",
                }
            )
        )

        # 观察日应取已公告的最新报告期，而不是最近一次公告事件对应的报告期。
        # 对每个证券按首次可得时间排序，取报告期的累计最大值，避免旧报告期
        # 后续更正导致报告期回退。
        period_first = period_first.sort_values(
            ["instrument", "first_avail_date", "report_period"]
        ).copy()
        period_first["report_period_cummax"] = period_first.groupby(
            "instrument"
        )["report_period"].cummax()
        period_first = (
            period_first.sort_values(
                ["instrument", "first_avail_date", "report_period_cummax"]
            )
            .drop_duplicates(["instrument", "first_avail_date"], keep="last")
        )
        period_first = period_first[
            ["instrument", "first_avail_date", "report_period_cummax"]
        ].rename(columns={"report_period_cummax": "report_period"})

    # 个股日频观察行：以日行情表实际存在的证券-交易日记录为底表
    base = (
        px.loc[:, ["trade_dt", "s_info_windcode", "s_dq_amount"]]
        .rename(columns={"trade_dt": "date", "s_info_windcode": "instrument"})
        .copy()
    )
    base = base.sort_values(["date", "instrument"]).reset_index(drop=True)
    base["_row_id"] = base.index

    # 第一步：按观察日取得当时已公告的最新报告期
    base_sorted = base.sort_values(["date", "instrument"]).copy()
    if period_first.empty:
        base_period = base_sorted.copy()
        base_period["report_period"] = pd.NaT
    else:
        period_first_sorted = period_first.sort_values(
            ["first_avail_date", "instrument"]
        ).copy()
        base_period = pd.merge_asof(
            base_sorted,
            period_first_sorted,
            left_on="date",
            right_on="first_avail_date",
            by="instrument",
            direction="backward",
        )

    # 第二步：对已选出的最新报告期，取得观察日当时已公告的最新总营业收入版本
    if total_events.empty or not base_period["report_period"].notna().any():
        base_fin = base_period.copy()
        base_fin["total_rev"] = float("nan")
    else:
        left_total = base_period.loc[
            base_period["report_period"].notna(),
            ["_row_id", "date", "instrument", "report_period"],
        ].copy()

        if left_total.empty:
            base_fin = base_period.copy()
            base_fin["total_rev"] = float("nan")
        else:
            left_total = left_total.sort_values(
                ["date", "instrument", "report_period"]
            ).reset_index(drop=True)
            right_total = total_events.sort_values(
                ["total_avail_date", "instrument", "report_period"]
            ).copy()
            total_merged = pd.merge_asof(
                left_total,
                right_total,
                left_on="date",
                right_on="total_avail_date",
                by=["instrument", "report_period"],
                direction="backward",
            )
            total_merged = total_merged[["_row_id", "total_rev"]]
            base_fin = base_period.merge(
                total_merged, on="_row_id", how="left", validate="one_to_one"
            )

    # 第三步：合并同报告期经纪业务分项收入
    base_fin = base_fin.merge(
        broker,
        on=["instrument", "report_period"],
        how="left",
        validate="many_to_one",
    )

    # 第四步：计算经纪业务收入占比，分母为零或缺失时保留 NaN
    numerator = base_fin["brokerage_revenue"]
    denominator = base_fin["total_rev"]
    revenue_ratio = numerator / denominator
    revenue_ratio = revenue_ratio.where(
        numerator.notna() & denominator.notna() & (denominator != 0)
    )
    revenue_ratio = revenue_ratio.replace(
        [float("inf"), float("-inf")], float("nan")
    )
    base_fin["revenue_ratio"] = revenue_ratio

    # 第五步：合并市场成交额相对20日中枢的偏离
    base_fin = base_fin.merge(
        mkt.loc[:, ["date", "market_shock"]],
        on="date",
        how="left",
        validate="many_to_one",
    )

    # 第六步：公式为个股收入占比 * 市场成交冲击；
    # 个股当日成交金额缺失时不满足实体条件，因子保留 NaN。
    factor = base_fin["revenue_ratio"] * base_fin["market_shock"]
    factor = factor.where(base_fin["s_dq_amount"].notna())
    factor = factor.replace([float("inf"), float("-inf")], float("nan"))
    base_fin["factor"] = factor

    out = base_fin.loc[:, ["date", "instrument", "factor"]].copy()
    out = out.dropna(subset=["date", "instrument"])
    out = (
        out.sort_values(["date", "instrument"])
        .drop_duplicates(["date", "instrument"], keep="last")
        .reset_index(drop=True)
    )
    out["factor"] = pd.to_numeric(out["factor"], errors="coerce")
    return out
