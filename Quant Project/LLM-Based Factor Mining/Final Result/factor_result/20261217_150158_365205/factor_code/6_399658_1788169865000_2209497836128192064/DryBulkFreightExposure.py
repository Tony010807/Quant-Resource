# 逻辑构造；使用配套 Wind SQL 的输出。
# 假设/待确认：Wind A股表索引无BDI等日频运价指数，使用航运行业等权日收益减全市场等权日收益作为干散货航运景气冲击的日频代理；该代理受股票市场情绪影响，不能完全等同于BDI。
# 假设/待确认：干散货分部收入取观察日已公告的最新报告期，按公告日对齐；未披露干散货分部或营业总收入缺失的股票当日不计算。
# 假设/待确认：行业收益按Wind航运行业成分等权计算，市场收益按全部A股等权计算；成分和归属按观察日有效版本。
# 假设/待确认：2020-01-01前记录不读取，窗口不足保留缺失。
# 假设/待确认：高干散货收入占比代表更高运价弹性，假设成本相对刚性且即期敞口足够。

import pandas as pd


def compute_DryBulkFreightExposure(df):
    """
    计算干散货航运景气敞口因子。

    公式：
        (DRY_BULK_SEGMENT_REVENUE / OPERATING_REVENUE)
        * (SHIPPING_INDUSTRY_DAILY_RETURN - MARKET_DAILY_RETURN)

    实现口径：
    - 干散货分部收入：从 AShareSalesSegment 的 s_segment_item 文本中识别干散货运输分部，
      按证券、报告期、opdate 汇总 s_segment_sales；结合 AShareIssuingDatePredict 的实际披露日
      与 AShareSalesSegment.opdate 确定可得日，按观察日做 as-of 对齐。
    - 营业总收入：AShareIncome.tot_oper_rev，按 actual_ann_dt / ann_dt / opdate 确定可得日。
    - 分部收入与营业总收入必须使用同一证券、同一报告期，并在观察日均已可得后才计算比值。
    - 航运行业日收益：按 Wind 行业分类中航运行业代码 601010 的日度有效成分股，
      以 AShareEODPrices.s_dq_adjclose 计算个股日收益后等权平均。
    - 市场日收益：全部 A 股当日有效个股日收益等权平均。
    - 仅输出 2020-01-01 起的 A 股交易日；缺少输入、历史窗口或基期时保留 NaN。
    """
    required_columns = {
        "AShareSalesSegment": [
            "s_info_windcode",
            "report_period",
            "s_segment_item",
            "s_segment_itemcode",
            "s_segment_sales",
            "crncy_code",
            "opdate",
        ],
        "AShareIssuingDatePredict": [
            "s_info_windcode",
            "report_period",
            "s_stm_actual_issuingdate",
            "s_stm_predict_issuingdate",
            "s_stm_correct_issuingdate",
            "s_stm_correct_num",
            "ann_dt",
            "opdate",
        ],
        "AShareIncome": [
            "s_info_windcode",
            "report_period",
            "ann_dt",
            "actual_ann_dt",
            "statement_type",
            "tot_oper_rev",
            "crncy_code",
            "opdate",
        ],
        "AShareEODPrices": [
            "s_info_windcode",
            "trade_dt",
            "s_dq_adjclose",
        ],
        "AShareIndustriesClass": [
            "s_info_windcode",
            "wind_ind_code",
            "entry_dt",
            "remove_dt",
            "cur_sign",
        ],
        "AShareCalendar": [
            "trade_days",
        ],
    }

    if not isinstance(df, dict):
        raise ValueError("df 必须是字典")

    for table, cols in required_columns.items():
        if table not in df:
            raise ValueError(f"缺少表 {table}")
        missing = [c for c in cols if c not in df[table].columns]
        if missing:
            raise ValueError(f"表 {table} 缺少列 {missing}")

    def _rmb_mask(s):
        """将明确为人民币或币种缺失的记录视为可用于人民币口径；不猜测其他币种映射。"""
        ss = s.astype("string").str.strip().str.upper()
        return ss.isna() | (ss == "") | ss.isin(["CNY", "RMB", "人民币", "156"])

    # ------------------------------------------------------------------
    # 1. 交易日历与价格日收益
    # ------------------------------------------------------------------
    cal = df["AShareCalendar"][["trade_days"]].copy()
    cal["trade_days"] = pd.to_datetime(cal["trade_days"], errors="coerce").dt.normalize()
    trade_days = (
        cal["trade_days"]
        .dropna()
        .drop_duplicates()
        .sort_values()
    )
    trade_days = trade_days[trade_days >= pd.Timestamp("2020-01-01")].reset_index(drop=True)
    if trade_days.empty:
        return pd.DataFrame(columns=["date", "instrument", "factor"])

    prices = df["AShareEODPrices"][
        ["s_info_windcode", "trade_dt", "s_dq_adjclose"]
    ].copy()
    prices["s_info_windcode"] = prices["s_info_windcode"].astype(str).str.strip()
    prices["trade_dt"] = pd.to_datetime(prices["trade_dt"], errors="coerce").dt.normalize()
    prices["s_dq_adjclose"] = pd.to_numeric(prices["s_dq_adjclose"], errors="coerce")
    prices = prices.dropna(subset=["s_info_windcode", "trade_dt"]).copy()
    prices = prices[prices["trade_dt"].isin(trade_days)].copy()

    if prices.empty:
        return pd.DataFrame(columns=["date", "instrument", "factor"])

    prices = prices.sort_values(["s_info_windcode", "trade_dt"]).reset_index(drop=True)
    prices["prev_adjclose"] = prices.groupby("s_info_windcode")["s_dq_adjclose"].shift(1)
    prices["ret"] = prices["s_dq_adjclose"] / prices["prev_adjclose"] - 1.0
    prices["ret"] = prices["ret"].replace([float("inf"), -float("inf")], float("nan"))

    # 市场等权日收益：全部 A 股当日有有效日收益的证券等权平均
    market_ret = (
        prices.groupby("trade_dt", as_index=False)["ret"]
        .mean()
        .rename(columns={"trade_dt": "date", "ret": "MARKET_DAILY_RETURN"})
    )

    # ------------------------------------------------------------------
    # 2. 航运行业成分与行业等权日收益
    # ------------------------------------------------------------------
    ind = df["AShareIndustriesClass"][
        ["s_info_windcode", "wind_ind_code", "entry_dt", "remove_dt", "cur_sign"]
    ].copy()
    ind["instrument"] = ind["s_info_windcode"].astype(str).str.strip()
    ind["wind_ind_code"] = ind["wind_ind_code"].astype(str).str.strip().str.upper()
    ind["ind_code_num"] = ind["wind_ind_code"].str.extract(r"(\d{6})", expand=False)
    ind["entry_dt"] = pd.to_datetime(ind["entry_dt"], errors="coerce").dt.normalize()
    ind["remove_dt"] = pd.to_datetime(ind["remove_dt"], errors="coerce").dt.normalize()

    # Wind 行业分类中航运行业代码为 601010；仅按该行业口径取有效成分。
    shipping_intervals = ind[
        (ind["ind_code_num"] == "601010") & ind["entry_dt"].notna()
    ][["instrument", "entry_dt", "remove_dt"]].copy()
    shipping_intervals = shipping_intervals.drop_duplicates()

    if shipping_intervals.empty:
        shipping_ret = pd.DataFrame({
            "date": pd.Series(dtype="datetime64[ns]"),
            "SHIPPING_INDUSTRY_DAILY_RETURN": pd.Series(dtype="float64"),
        })
    else:
        # 将航运行业有效区间与交易日交叉，得到每个观察日有效的行业成分
        trade_days_df = pd.DataFrame({"date": trade_days})
        shipping_intervals["_key"] = 1
        trade_days_df["_key"] = 1
        member_daily = shipping_intervals.merge(trade_days_df, on="_key", how="inner")
        member_daily = member_daily.drop(columns=["_key"])
        member_daily = member_daily[
            (member_daily["entry_dt"] <= member_daily["date"])
            & (
                member_daily["remove_dt"].isna()
                | (member_daily["date"] <= member_daily["remove_dt"])
            )
        ][["date", "instrument"]].drop_duplicates()

        if member_daily.empty:
            shipping_ret = pd.DataFrame({
                "date": pd.Series(dtype="datetime64[ns]"),
                "SHIPPING_INDUSTRY_DAILY_RETURN": pd.Series(dtype="float64"),
            })
        else:
            prices_ret = prices[["trade_dt", "s_info_windcode", "ret"]].dropna(
                subset=["ret"]
            )
            member_prices = member_daily.merge(
                prices_ret,
                left_on=["date", "instrument"],
                right_on=["trade_dt", "s_info_windcode"],
                how="inner",
            )
            if member_prices.empty:
                shipping_ret = pd.DataFrame({
                    "date": pd.Series(dtype="datetime64[ns]"),
                    "SHIPPING_INDUSTRY_DAILY_RETURN": pd.Series(dtype="float64"),
                })
            else:
                shipping_ret = (
                    member_prices.groupby("date", as_index=False)["ret"]
                    .mean()
                    .rename(columns={"ret": "SHIPPING_INDUSTRY_DAILY_RETURN"})
                )

    shipping_ret_daily = pd.DataFrame({"date": trade_days}).merge(
        shipping_ret, on="date", how="left"
    )

    # ------------------------------------------------------------------
    # 3. 干散货分部收入：文本识别、汇总及公告日对齐
    # ------------------------------------------------------------------
    seg = df["AShareSalesSegment"][
        [
            "s_info_windcode",
            "report_period",
            "s_segment_item",
            "s_segment_itemcode",
            "s_segment_sales",
            "crncy_code",
            "opdate",
        ]
    ].copy()
    seg["instrument"] = seg["s_info_windcode"].astype(str).str.strip()
    seg["report_period"] = pd.to_datetime(seg["report_period"], errors="coerce").dt.normalize()
    seg["opdate"] = pd.to_datetime(seg["opdate"], errors="coerce").dt.normalize()
    seg["s_segment_sales"] = pd.to_numeric(seg["s_segment_sales"], errors="coerce")

    # 仅使用明确人民币或币种缺失的记录；不对其他币种做猜测换算。
    seg = seg[_rmb_mask(seg["crncy_code"])].copy()

    item = seg["s_segment_item"].astype("string").fillna("")
    contains_dry = item.str.contains("干散货", case=False, na=False) | item.str.contains(
        r"dry\s*bulk", case=False, na=False, regex=True
    )
    contains_bulk_transport = item.str.contains("散货", case=False, na=False) & (
        item.str.contains("运输", case=False, na=False)
        | item.str.contains("航运", case=False, na=False)
        | item.str.contains("海运", case=False, na=False)
        | item.str.contains("船", case=False, na=False)
    )
    # 排除液体散货、油散及散货码头/港口等非干散货运输分部。
    exclude_item = item.str.contains(
        "液体散货|油散|散货码头|散货港|散货堆场|liquid\\s*bulk",
        case=False,
        na=False,
        regex=True,
    )
    is_dry_bulk = (contains_dry | contains_bulk_transport) & (~exclude_item)

    seg = seg[
        is_dry_bulk
        & seg["instrument"].notna()
        & seg["report_period"].notna()
        & seg["s_segment_sales"].notna()
    ].copy()

    if seg.empty:
        seg_versions = pd.DataFrame({
            "instrument": pd.Series(dtype="object"),
            "report_period": pd.Series(dtype="datetime64[ns]"),
            "avail_date": pd.Series(dtype="datetime64[ns]"),
            "DRY_BULK_SEGMENT_REVENUE": pd.Series(dtype="float64"),
        })
    else:
        seg_ver = (
            seg.groupby(
                ["instrument", "report_period", "opdate"],
                as_index=False,
                dropna=False,
            )["s_segment_sales"]
            .sum()
            .rename(columns={"s_segment_sales": "DRY_BULK_SEGMENT_REVENUE"})
        )

        # 使用 AShareIssuingDatePredict 的实际披露日；同时保留分部表 opdate 作为版本时间。
        issue = df["AShareIssuingDatePredict"][
            [
                "s_info_windcode",
                "report_period",
                "s_stm_actual_issuingdate",
                "s_stm_predict_issuingdate",
                "s_stm_correct_issuingdate",
                "s_stm_correct_num",
                "ann_dt",
                "opdate",
            ]
        ].copy()
        issue["instrument"] = issue["s_info_windcode"].astype(str).str.strip()
        issue["report_period"] = pd.to_datetime(
            issue["report_period"], errors="coerce"
        ).dt.normalize()
        issue["issue_date_actual"] = pd.to_datetime(
            issue["s_stm_actual_issuingdate"], errors="coerce"
        ).dt.normalize()
        issue["issue_date_ann"] = pd.to_datetime(
            issue["ann_dt"], errors="coerce"
        ).dt.normalize()
        issue["issue_date_op"] = pd.to_datetime(
            issue["opdate"], errors="coerce"
        ).dt.normalize()
        issue["issue_date"] = (
            issue["issue_date_actual"]
            .fillna(issue["issue_date_ann"])
            .fillna(issue["issue_date_op"])
        )
        issue_map = issue.dropna(
            subset=["instrument", "report_period", "issue_date"]
        ).sort_values(["instrument", "report_period", "issue_date", "issue_date_op"])
        issue_map = issue_map.drop_duplicates(
            ["instrument", "report_period"], keep="first"
        )[["instrument", "report_period", "issue_date"]]

        seg_ver = seg_ver.merge(
            issue_map, on=["instrument", "report_period"], how="left"
        )
        seg_ver["avail_date"] = seg_ver[["issue_date", "opdate"]].max(axis=1)
        seg_ver = seg_ver.dropna(subset=["avail_date"]).copy()

        # 同一证券、报告期、可得日保留最新 opdate 版本。
        seg_ver = seg_ver.sort_values(
            ["instrument", "report_period", "avail_date", "opdate"]
        )
        seg_ver = seg_ver.drop_duplicates(
            ["instrument", "report_period", "avail_date"], keep="last"
        )
        seg_versions = seg_ver[
            ["instrument", "report_period", "avail_date", "DRY_BULK_SEGMENT_REVENUE"]
        ].copy()

    # ------------------------------------------------------------------
    # 4. 营业总收入：公告日对齐
    # ------------------------------------------------------------------
    inc = df["AShareIncome"][
        [
            "s_info_windcode",
            "report_period",
            "ann_dt",
            "actual_ann_dt",
            "statement_type",
            "tot_oper_rev",
            "crncy_code",
            "opdate",
        ]
    ].copy()
    inc["instrument"] = inc["s_info_windcode"].astype(str).str.strip()
    inc["report_period"] = pd.to_datetime(inc["report_period"], errors="coerce").dt.normalize()
    inc["ann_dt"] = pd.to_datetime(inc["ann_dt"], errors="coerce").dt.normalize()
    inc["actual_ann_dt"] = pd.to_datetime(
        inc["actual_ann_dt"], errors="coerce"
    ).dt.normalize()
    inc["opdate"] = pd.to_datetime(inc["opdate"], errors="coerce").dt.normalize()
    inc["tot_oper_rev"] = pd.to_numeric(inc["tot_oper_rev"], errors="coerce")
    inc = inc[_rmb_mask(inc["crncy_code"])].copy()
    inc["avail_date"] = (
        inc["actual_ann_dt"].fillna(inc["ann_dt"]).fillna(inc["opdate"])
    )
    inc = inc.dropna(
        subset=["instrument", "report_period", "avail_date", "tot_oper_rev"]
    ).copy()

    # 不猜测 statement_type 枚举；同一证券、报告期、可得日按 opdate 最新保留。
    inc = inc.sort_values(["instrument", "report_period", "avail_date", "opdate"])
    inc = inc.drop_duplicates(
        ["instrument", "report_period", "avail_date"], keep="last"
    )
    inc_versions = inc[
        ["instrument", "report_period", "avail_date", "tot_oper_rev"]
    ].rename(columns={"tot_oper_rev": "OPERATING_REVENUE"})

    # ------------------------------------------------------------------
    # 5. 同一证券、同一报告期合并分部收入与营业总收入，并计算收入占比
    # ------------------------------------------------------------------
    if seg_versions.empty or inc_versions.empty:
        ratio_events = pd.DataFrame({
            "instrument": pd.Series(dtype="object"),
            "avail_date": pd.Series(dtype="datetime64[ns]"),
            "ratio": pd.Series(dtype="float64"),
        })
    else:
        merged_fin = seg_versions.merge(
            inc_versions,
            on=["instrument", "report_period"],
            how="inner",
            suffixes=("_seg", "_inc"),
        )
        if merged_fin.empty:
            ratio_events = pd.DataFrame({
                "instrument": pd.Series(dtype="object"),
                "avail_date": pd.Series(dtype="datetime64[ns]"),
                "ratio": pd.Series(dtype="float64"),
            })
        else:
            # 两个输入在观察日均已可得才计算：事件可用日取二者较晚者。
            merged_fin["avail_date"] = merged_fin[
                ["avail_date_seg", "avail_date_inc"]
            ].max(axis=1)
            denom = merged_fin["OPERATING_REVENUE"]
            merged_fin["ratio"] = merged_fin["DRY_BULK_SEGMENT_REVENUE"] / denom
            merged_fin["ratio"] = merged_fin["ratio"].replace(
                [float("inf"), -float("inf")], float("nan")
            )
            merged_fin = merged_fin.dropna(subset=["ratio"]).copy()

            # 同一证券、同一可用日若存在多个报告期版本，保留报告期较新的记录，
            # 使 as-of 在当日优先对齐最新报告期。
            merged_fin = merged_fin.sort_values(
                ["instrument", "avail_date", "report_period"]
            )
            ratio_events = merged_fin.drop_duplicates(
                ["instrument", "avail_date"], keep="last"
            )[["instrument", "avail_date", "ratio"]].copy()

    ratio_events = ratio_events.sort_values(
        ["avail_date", "instrument"]
    ).reset_index(drop=True)

    # ------------------------------------------------------------------
    # 6. 构建日频面板并计算最终因子
    # ------------------------------------------------------------------
    panel = (
        prices[["trade_dt", "s_info_windcode"]]
        .drop_duplicates()
        .rename(columns={"trade_dt": "date", "s_info_windcode": "instrument"})
    )
    panel = panel.sort_values(["date", "instrument"]).reset_index(drop=True)
    panel = panel.merge(market_ret, on="date", how="left")
    panel = panel.merge(shipping_ret_daily, on="date", how="left")

    panel_sorted = panel.sort_values(["date", "instrument"]).reset_index(drop=True)
    ratio_events = ratio_events.sort_values(
        ["avail_date", "instrument"]
    ).reset_index(drop=True)

    panel_fin = pd.merge_asof(
        panel_sorted,
        ratio_events,
        left_on="date",
        right_on="avail_date",
        by="instrument",
        direction="backward",
        allow_exact_matches=True,
    )

    excess = (
        panel_fin["SHIPPING_INDUSTRY_DAILY_RETURN"]
        - panel_fin["MARKET_DAILY_RETURN"]
    )
    panel_fin["factor"] = panel_fin["ratio"] * excess
    panel_fin["factor"] = panel_fin["factor"].replace(
        [float("inf"), -float("inf")], float("nan")
    )

    result = panel_fin[["date", "instrument", "factor"]].copy()
    result = result.dropna(subset=["date", "instrument"])
    result = result.sort_values(["date", "instrument"]).reset_index(drop=True)
    return result
