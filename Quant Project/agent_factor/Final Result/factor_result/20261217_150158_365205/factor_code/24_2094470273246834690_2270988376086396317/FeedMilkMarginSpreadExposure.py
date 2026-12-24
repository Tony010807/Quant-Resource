# 逻辑构造；使用配套 Wind SQL 的输出。
# 假设/待确认：计划 1 因 Wind 表索引缺少公共日频乳品价格指数和饲料成本指数而失败；计划 2 因 Oracle 报告 AShareIndustriesClassView 表或视图不存在而失败。本方案保留原经济机制，改用分部收入识别乳品相关和饲料相关股票并构造等权日收益差，不再依赖商品价格字段和 AShareIndustriesClassView。
# 假设/待确认：原文未提供公共日频乳品价格和饲料成本序列；本方案以乳品相关分部股票与饲料相关分部股票的等权日收益差作为市场隐含的奶料价差代理，假设其方向与原料奶售价减饲料成本的变化一致；该代理受股票市场情绪、估值和行业 beta 影响，不是商品现货或期货价格。
# 假设/待确认：分部名称匹配采用原料奶、生鲜乳、乳品等乳品相关关键词和饲料、饲料原料等饲料相关关键词；名称不明确或未披露分部收入时不计入公共代理组，不把缺失记为零；多个同类分部合并。
# 假设/待确认：公共代理组由 AShareEODPrices 个股日收益按 AShareSalesSegment 最新已公告分部收入为正的股票等权平均；分部收入分组低频更新，但每日股票收益更新；缺失日不参与平均。
# 假设/待确认：营业成本率作为饲料成本敏感度代理，假设原料奶业务中饲料是重要成本且营业成本率高的企业毛利率对价差更敏感；若成本结构差异过大，该代理存在噪声。
# 假设/待确认：原料奶分部收入来自主营业务构成；若公司未单独披露原料奶/生鲜乳分部，则视为缺失而非零；多个同类分部合并。
# 假设/待确认：财务数据按公告日实际可得版本对齐，使用同一报告期的营业收入、营业成本和分部收入，不使用未来修订值回填。
# 假设/待确认：滚动 beta 是市场隐含敞口，假设过去 252 个交易日的关系可外推；结构变化、套保、配方调整、售价转嫁时滞或停牌可能造成估计偏差，有效配对不足时保留缺失。
# 假设/待确认：candidate_0008 的原材料涨价反向条件已由价差负值体现，不重复输出反向因子。
# 假设/待确认：覆盖范围限于有原料奶分部披露且乳品/饲料公共收益代理可得的 A 股股票，不虚构覆盖；行业或分部名称仅用于构造公共基准，不作为目标股票池筛选条件。
# 假设/待确认：2020-01-01 之前原始记录不读取，上市或披露不足导致窗口不足时保留缺失。

import pandas as pd


def compute_FeedMilkMarginSpreadExposure(df):
    """
    计算 FeedMilkMarginSpreadExposure 因子。

    因子公式：
        (RAW_MILK_SEGMENT_REVENUE / TOTAL_OPERATING_REVENUE)
        * (OPERATING_COST / TOTAL_OPERATING_REVENUE)
        * ROLLING_BETA(STOCK_RETURN - MARKET_RETURN,
                       DAIRY_SEGMENT_RETURN - FEED_SEGMENT_RETURN,
                       252, 120)
        * (SUM(DAIRY_SEGMENT_RETURN, 20) - SUM(FEED_SEGMENT_RETURN, 20))

    实现要点：
        - 仅使用传入的 Wind 原始表，不修改输入数据；
        - 严格使用 AShareCalendar.trade_days 生成日频观察序列；
        - 日收益按复权收盘价 / 复权前收盘价 - 1 派生，停牌日收益置为缺失；
        - 财务与分部收入按实际可得日对齐，保留历史版本，不使用未来公告值；
        - 营业收入、营业成本和原料奶分部收入必须使用同一 report_period；
        - 公共乳品/饲料代理组按最新已公告分部报告期逐日更新；
        - 滚动 beta 使用过去 252 个交易日配对非缺失观测，min_periods=120；
        - 20 日价差动量使用过去 20 个交易日简单求和，窗口内缺失则结果缺失；
        - 输出 date、instrument、factor 三列，仅保留 2020-01-01 起的 A 股交易日。
    """
    required_columns = {
        "AShareEODPrices": [
            "s_info_windcode",
            "trade_dt",
            "s_dq_adjclose",
            "s_dq_adjpreclose",
            "s_dq_tradestatus",
        ],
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
            "ann_dt",
            "actual_ann_dt",
            "statement_type",
            "opdate",
            "oper_rev",
            "less_oper_cost",
        ],
        "AShareIssuingDatePredict": [
            "s_info_windcode",
            "report_period",
            "s_stm_actual_issuingdate",
        ],
        "AShareCalendar": [
            "trade_days",
        ],
    }

    # 检查输入表与列是否齐备
    for table, cols in required_columns.items():
        if table not in df:
            raise KeyError(f"缺少输入表: {table}")
        missing_cols = [c for c in cols if c not in df[table].columns]
        if missing_cols:
            raise KeyError(f"表 {table} 缺少列: {missing_cols}")

    # 独立工作表，避免修改传入数据
    eod = df["AShareEODPrices"].copy()
    seg = df["AShareSalesSegment"].copy()
    inc = df["AShareIncome"].copy()
    issue = df["AShareIssuingDatePredict"].copy()
    cal = df["AShareCalendar"].copy()

    # ------------------------------------------------------------------
    # 1. 交易日历
    # ------------------------------------------------------------------
    cal["trade_days"] = pd.to_datetime(cal["trade_days"], errors="coerce")
    trade_days = (
        cal.loc[cal["trade_days"].notna(), "trade_days"]
        .drop_duplicates()
        .sort_values()
        .reset_index(drop=True)
    )
    trade_days = trade_days[trade_days >= pd.Timestamp("2020-01-01")].reset_index(drop=True)
    if trade_days.empty:
        return pd.DataFrame(columns=["date", "instrument", "factor"])

    # ------------------------------------------------------------------
    # 2. 日行情、个股收益与全 A 股等权市场收益
    # ------------------------------------------------------------------
    eod["trade_dt"] = pd.to_datetime(eod["trade_dt"], errors="coerce")
    eod["s_info_windcode"] = eod["s_info_windcode"].astype("string")
    eod["s_dq_adjclose"] = pd.to_numeric(eod["s_dq_adjclose"], errors="coerce")
    eod["s_dq_adjpreclose"] = pd.to_numeric(eod["s_dq_adjpreclose"], errors="coerce")

    eod = eod[
        eod["trade_dt"].notna()
        & eod["s_info_windcode"].notna()
        & (eod["trade_dt"] >= pd.Timestamp("2020-01-01"))
    ].copy()

    # 交易状态：兼容文本“停牌”、数值 0 及常见 S 状态；不把整列文字强转为数字。
    status = eod["s_dq_tradestatus"].astype("string").str.strip()
    status_norm = status.str.replace(r"\.0$", "", regex=True)
    suspended = (
        status.str.contains("停", na=False)
        | status_norm.eq("0").fillna(False)
        | status.str.lower().eq("s").fillna(False)
    )

    # 个股日收益：复权收盘价 / 复权前收盘价 - 1；停牌、缺失或分母为零时缺失。
    valid_price = (
        eod["s_dq_adjclose"].notna()
        & eod["s_dq_adjpreclose"].notna()
        & (eod["s_dq_adjpreclose"] != 0)
        & (~suspended)
    )
    eod["STOCK_RETURN"] = pd.NA
    eod.loc[valid_price, "STOCK_RETURN"] = (
        eod.loc[valid_price, "s_dq_adjclose"]
        / eod.loc[valid_price, "s_dq_adjpreclose"]
        - 1.0
    )
    eod["STOCK_RETURN"] = pd.to_numeric(eod["STOCK_RETURN"], errors="coerce")

    # 同一股票同一交易日去重
    eod = (
        eod.sort_values(["trade_dt", "s_info_windcode"])
        .drop_duplicates(subset=["trade_dt", "s_info_windcode"], keep="last")
        .reset_index(drop=True)
    )

    # 全 A 股等权日收益：缺失收益不参与平均
    market_ret = (
        eod.groupby("trade_dt", as_index=False)["STOCK_RETURN"]
        .mean()
        .rename(columns={"trade_dt": "date", "STOCK_RETURN": "MARKET_RETURN"})
    )
    market_ret = market_ret.sort_values("date").reset_index(drop=True)

    # 证券范围：由 AShareEODPrices 中出现的 A 股股票及其首末交易记录确定，
    # 不按行业、指数或代码清单缩小。
    eod_dates = (
        eod.groupby("s_info_windcode")["trade_dt"]
        .agg(min_date="min", max_date="max")
        .reset_index()
    )
    if eod_dates.empty:
        return pd.DataFrame(columns=["date", "instrument", "factor"])

    calendar_df = pd.DataFrame({"date": trade_days})
    panel = eod_dates.merge(calendar_df, how="cross")
    panel = panel[
        (panel["date"] >= panel["min_date"]) & (panel["date"] <= panel["max_date"])
    ].copy()
    panel = panel[["date", "s_info_windcode"]].rename(
        columns={"s_info_windcode": "instrument"}
    )
    panel["instrument"] = panel["instrument"].astype("string")
    panel = panel.sort_values(["date", "instrument"]).reset_index(drop=True)

    # 左连接个股日收益
    eod_ret = eod[["trade_dt", "s_info_windcode", "STOCK_RETURN"]].rename(
        columns={"trade_dt": "date", "s_info_windcode": "instrument"}
    )
    eod_ret = eod_ret.sort_values(["date", "instrument"]).reset_index(drop=True)
    panel = panel.merge(
        eod_ret,
        on=["date", "instrument"],
        how="left",
        validate="one_to_one",
    )

    # 左连接全 A 股等权市场收益
    panel = panel.merge(
        market_ret,
        on="date",
        how="left",
        validate="many_to_one",
    )

    # ------------------------------------------------------------------
    # 3. 分部收入：原料奶、乳品公共组、饲料公共组
    # ------------------------------------------------------------------
    seg["s_info_windcode"] = seg["s_info_windcode"].astype("string")
    seg["report_period"] = pd.to_datetime(seg["report_period"], errors="coerce")
    seg["opdate"] = pd.to_datetime(seg["opdate"], errors="coerce")
    seg["s_segment_sales"] = pd.to_numeric(seg["s_segment_sales"], errors="coerce")
    seg["s_segment_item"] = seg["s_segment_item"].astype("string")

    # 2020-01-01 前原始记录不读取；分部数据的日期过滤列是 report_period。
    seg = seg[
        seg["s_info_windcode"].notna()
        & seg["report_period"].notna()
        & seg["opdate"].notna()
        & (seg["report_period"] >= pd.Timestamp("2020-01-01"))
    ].copy()

    if seg.empty:
        seg_state = pd.DataFrame(
            columns=[
                "avail_date",
                "instrument",
                "report_period",
                "raw_milk_rev",
                "dairy_public_rev",
                "feed_rev",
            ]
        )
    else:
        item = seg["s_segment_item"].fillna("")
        raw_milk_mask = item.str.contains("原料奶|生鲜乳", regex=True, na=False)
        dairy_mask = item.str.contains("原料奶|生鲜乳|乳品", regex=True, na=False)
        feed_mask = item.str.contains("饲料|饲料原料", regex=True, na=False)

        keys = ["s_info_windcode", "report_period", "opdate"]

        has_seg = (
            seg.groupby(keys, as_index=False)
            .size()
            .rename(columns={"size": "has_segment"})
        )

        raw_agg = (
            seg.loc[raw_milk_mask]
            .groupby(keys, as_index=False)["s_segment_sales"]
            .sum(min_count=1)
            .rename(columns={"s_segment_sales": "raw_milk_rev"})
        )
        dairy_agg = (
            seg.loc[dairy_mask]
            .groupby(keys, as_index=False)["s_segment_sales"]
            .sum(min_count=1)
            .rename(columns={"s_segment_sales": "dairy_public_rev"})
        )
        feed_agg = (
            seg.loc[feed_mask]
            .groupby(keys, as_index=False)["s_segment_sales"]
            .sum(min_count=1)
            .rename(columns={"s_segment_sales": "feed_rev"})
        )

        seg_agg = (
            has_seg.merge(raw_agg, on=keys, how="left")
            .merge(dairy_agg, on=keys, how="left")
            .merge(feed_agg, on=keys, how="left")
        )

        # 对每只股票，按公告日推进最新报告期；同一报告期的后续公告版本覆盖旧版本。
        # 只保留每个公告日时点的当前最新报告期状态，避免未来函数和跨报告期混用。
        seg_agg = seg_agg.sort_values(
            ["s_info_windcode", "opdate", "report_period"]
        ).reset_index(drop=True)
        seg_agg["_cummax_rp"] = seg_agg.groupby(
            "s_info_windcode", sort=False
        )["report_period"].cummax()
        seg_state = seg_agg.loc[
            seg_agg["report_period"] == seg_agg["_cummax_rp"]
        ].copy()
        seg_state = (
            seg_state.sort_values(["s_info_windcode", "opdate", "report_period"])
            .drop_duplicates(subset=["s_info_windcode", "opdate"], keep="last")
            .reset_index(drop=True)
        )
        seg_state = seg_state.rename(
            columns={"s_info_windcode": "instrument", "opdate": "avail_date"}
        )
        seg_state = seg_state[
            [
                "avail_date",
                "instrument",
                "report_period",
                "raw_milk_rev",
                "dairy_public_rev",
                "feed_rev",
            ]
        ].copy()
        seg_state = seg_state.sort_values(["avail_date", "instrument"]).reset_index(
            drop=True
        )

    # 将分部状态按公告日对齐到日频观察面板；非公告日沿用最近可得状态。
    if seg_state.empty:
        panel["report_period"] = pd.NaT
        panel["raw_milk_rev"] = pd.NA
        panel["dairy_public_rev"] = pd.NA
        panel["feed_rev"] = pd.NA
    else:
        panel = pd.merge_asof(
            panel.sort_values(["date", "instrument"]),
            seg_state.sort_values(["avail_date", "instrument"]),
            left_on="date",
            right_on="avail_date",
            by="instrument",
            direction="backward",
        )

    # ------------------------------------------------------------------
    # 4. 公共乳品/饲料代理组等权日收益
    # ------------------------------------------------------------------
    panel["_in_dairy"] = (
        pd.to_numeric(panel["dairy_public_rev"], errors="coerce").notna()
        & (pd.to_numeric(panel["dairy_public_rev"], errors="coerce") > 0)
    )
    panel["_in_feed"] = (
        pd.to_numeric(panel["feed_rev"], errors="coerce").notna()
        & (pd.to_numeric(panel["feed_rev"], errors="coerce") > 0)
    )

    dairy_daily = (
        panel.loc[panel["_in_dairy"] & panel["STOCK_RETURN"].notna()]
        .groupby("date", as_index=False)["STOCK_RETURN"]
        .mean()
        .rename(columns={"STOCK_RETURN": "DAIRY_SEGMENT_RETURN"})
    )
    feed_daily = (
        panel.loc[panel["_in_feed"] & panel["STOCK_RETURN"].notna()]
        .groupby("date", as_index=False)["STOCK_RETURN"]
        .mean()
        .rename(columns={"STOCK_RETURN": "FEED_SEGMENT_RETURN"})
    )

    panel = panel.merge(
        dairy_daily,
        on="date",
        how="left",
        validate="many_to_one",
    )
    panel = panel.merge(
        feed_daily,
        on="date",
        how="left",
        validate="many_to_one",
    )

    # 20 日公共价差动量：在交易日历上逐日滚动，窗口内任一缺失则结果缺失。
    proxy = pd.DataFrame({"date": trade_days})
    proxy = proxy.merge(dairy_daily, on="date", how="left")
    proxy = proxy.merge(feed_daily, on="date", how="left")
    proxy = proxy.sort_values("date").reset_index(drop=True)

    proxy["_dairy_sum20"] = (
        proxy["DAIRY_SEGMENT_RETURN"]
        .rolling(window=20, min_periods=20)
        .sum()
    )
    proxy["_feed_sum20"] = (
        proxy["FEED_SEGMENT_RETURN"]
        .rolling(window=20, min_periods=20)
        .sum()
    )
    proxy["_spread_momentum20"] = proxy["_dairy_sum20"] - proxy["_feed_sum20"]
    proxy["_spread_ret"] = (
        proxy["DAIRY_SEGMENT_RETURN"] - proxy["FEED_SEGMENT_RETURN"]
    )

    panel = panel.merge(
        proxy[["date", "_spread_momentum20", "_spread_ret"]],
        on="date",
        how="left",
        validate="many_to_one",
    )

    # ------------------------------------------------------------------
    # 5. 合并利润表：营业收入与营业成本
    # ------------------------------------------------------------------
    inc["s_info_windcode"] = inc["s_info_windcode"].astype("string")
    inc["report_period"] = pd.to_datetime(inc["report_period"], errors="coerce")
    inc["ann_dt"] = pd.to_datetime(inc["ann_dt"], errors="coerce")
    inc["actual_ann_dt"] = pd.to_datetime(inc["actual_ann_dt"], errors="coerce")
    inc["opdate"] = pd.to_datetime(inc["opdate"], errors="coerce")
    inc["oper_rev"] = pd.to_numeric(inc["oper_rev"], errors="coerce")
    inc["less_oper_cost"] = pd.to_numeric(inc["less_oper_cost"], errors="coerce")

    # 合并利润表口径：Wind statement_type 中 408001000 为合并报表；
    # 同时兼容文本形式的“合并报表”，排除单季度和母公司报表。
    statement_type = inc["statement_type"].astype("string").str.strip()
    statement_norm = statement_type.str.replace(r"\.0$", "", regex=True)
    is_consolidated = (
        statement_norm.eq("408001000")
        | (
            statement_type.str.contains("合并", na=False)
            & ~statement_type.str.contains("单季|单季度|母公司", na=False)
        )
    )
    inc = inc.loc[is_consolidated].copy()

    # 实际可得日：优先 actual_ann_dt，缺失时使用 ann_dt；仍缺失时用实际披露日补充。
    inc["avail_date"] = inc["actual_ann_dt"].where(
        inc["actual_ann_dt"].notna(), inc["ann_dt"]
    )

    issue["s_info_windcode"] = issue["s_info_windcode"].astype("string")
    issue["report_period"] = pd.to_datetime(issue["report_period"], errors="coerce")
    issue["s_stm_actual_issuingdate"] = pd.to_datetime(
        issue["s_stm_actual_issuingdate"], errors="coerce"
    )
    issue = issue[
        issue["s_info_windcode"].notna()
        & issue["report_period"].notna()
        & issue["s_stm_actual_issuingdate"].notna()
        & (issue["s_stm_actual_issuingdate"] >= pd.Timestamp("2020-01-01"))
    ].copy()

    if not issue.empty:
        issue_agg = (
            issue.sort_values(
                ["s_info_windcode", "report_period", "s_stm_actual_issuingdate"]
            )
            .drop_duplicates(subset=["s_info_windcode", "report_period"], keep="last")
            [
                [
                    "s_info_windcode",
                    "report_period",
                    "s_stm_actual_issuingdate",
                ]
            ]
        )
        inc = inc.merge(
            issue_agg,
            on=["s_info_windcode", "report_period"],
            how="left",
        )
        inc["avail_date"] = inc["avail_date"].where(
            inc["avail_date"].notna(), inc["s_stm_actual_issuingdate"]
        )
    else:
        inc["s_stm_actual_issuingdate"] = pd.NaT

    # 2020-01-01 前原始记录不读取；财务数据的日期过滤列是 actual_ann_dt，
    # 最终以实际可得日 avail_date 控制观察时点。
    inc = inc[
        inc["s_info_windcode"].notna()
        & inc["report_period"].notna()
        & inc["avail_date"].notna()
        & (inc["avail_date"] >= pd.Timestamp("2020-01-01"))
    ].copy()

    # 保留同一报告期的所有公告版本，按 (股票, 报告期, 可得日) 去重；
    # 同一可得日若有多条记录，用 opdate 作为版本顺序，避免依赖查询返回顺序。
    inc["_version_order"] = inc["opdate"].where(inc["opdate"].notna(), inc["avail_date"])
    inc = (
        inc.sort_values(
            ["s_info_windcode", "report_period", "avail_date", "_version_order"]
        )
        .drop_duplicates(
            subset=["s_info_windcode", "report_period", "avail_date"], keep="last"
        )
        .reset_index(drop=True)
    )

    inc_versions = inc[
        [
            "s_info_windcode",
            "report_period",
            "avail_date",
            "oper_rev",
            "less_oper_cost",
        ]
    ].rename(columns={"s_info_windcode": "instrument"})

    if not inc_versions.empty:
        inc_versions = inc_versions.sort_values(
            ["avail_date", "instrument", "report_period"]
        ).reset_index(drop=True)

    # 将财务数据按“同一 report_period”对齐到分部状态；只匹配报告期相同且
    # 截至观察日已公告的最新财务版本。不同报告期不混用。
    panel = panel.reset_index(drop=True)
    panel["_row_id"] = panel.index

    if inc_versions.empty:
        panel["TOTAL_OPERATING_REVENUE"] = pd.NA
        panel["OPERATING_COST"] = pd.NA
    else:
        left_fin = panel.loc[
            panel["report_period"].notna(),
            ["_row_id", "date", "instrument", "report_period"],
        ].sort_values(["date", "instrument", "report_period"])

        merged_fin = pd.merge_asof(
            left_fin,
            inc_versions.sort_values(["avail_date", "instrument", "report_period"]),
            left_on="date",
            right_on="avail_date",
            by=["instrument", "report_period"],
            direction="backward",
        )

        panel = panel.merge(
            merged_fin[["_row_id", "oper_rev", "less_oper_cost"]],
            on="_row_id",
            how="left",
        )
        panel = panel.rename(
            columns={
                "oper_rev": "TOTAL_OPERATING_REVENUE",
                "less_oper_cost": "OPERATING_COST",
            }
        )

    # ------------------------------------------------------------------
    # 6. 个股比率与滚动 beta
    # ------------------------------------------------------------------
    rev = pd.to_numeric(panel["TOTAL_OPERATING_REVENUE"], errors="coerce")
    cost = pd.to_numeric(panel["OPERATING_COST"], errors="coerce")
    raw_milk = pd.to_numeric(panel["raw_milk_rev"], errors="coerce")

    valid_rev = rev.notna() & (rev != 0)
    panel["_raw_ratio"] = raw_milk / rev
    panel["_cost_ratio"] = cost / rev
    panel.loc[~valid_rev, "_raw_ratio"] = pd.NA
    panel.loc[~valid_rev, "_cost_ratio"] = pd.NA

    panel = panel.sort_values(["instrument", "date"]).reset_index(drop=True)

    # y = 个股超额收益；x = 乳品公共组收益 - 饲料公共组收益。
    panel["_excess_ret"] = (
        pd.to_numeric(panel["STOCK_RETURN"], errors="coerce")
        - pd.to_numeric(panel["MARKET_RETURN"], errors="coerce")
    )
    pair_valid = panel["_excess_ret"].notna() & panel["_spread_ret"].notna()
    panel["_y_pair"] = panel["_excess_ret"].where(pair_valid)
    panel["_x_pair"] = panel["_spread_ret"].where(pair_valid)

    def _rolling_beta(group):
        """含截距 OLS 斜率 = Cov(y, x) / Var(x)，使用配对非缺失观测。"""
        y = group["_y_pair"]
        x = group["_x_pair"]
        cov_xy = y.rolling(window=252, min_periods=120).cov(x)
        var_x = x.rolling(window=252, min_periods=120).var(ddof=1)
        beta = cov_xy / var_x.where(var_x != 0)
        return beta

    # 按证券分组计算滚动 beta，结果按原索引回填。
    beta_values = pd.Series(index=panel.index, dtype="float64")
    for _, group in panel.groupby("instrument", sort=False):
        beta_values.loc[group.index] = _rolling_beta(group).to_numpy()
    panel["_rolling_beta"] = beta_values

    # ------------------------------------------------------------------
    # 7. 合成因子
    # ------------------------------------------------------------------
    panel["factor"] = (
        pd.to_numeric(panel["_raw_ratio"], errors="coerce")
        * pd.to_numeric(panel["_cost_ratio"], errors="coerce")
        * pd.to_numeric(panel["_rolling_beta"], errors="coerce")
        * pd.to_numeric(panel["_spread_momentum20"], errors="coerce")
    )
    panel["factor"] = pd.to_numeric(panel["factor"], errors="coerce")
    panel["factor"] = panel["factor"].where(
        panel["factor"].abs() != float("inf")
    )

    # 仅输出 2020-01-01 起的 A 股交易日，每个交易日和证券最多一行。
    panel = panel[panel["date"] >= pd.Timestamp("2020-01-01")].copy()
    out = panel[["date", "instrument", "factor"]].copy()
    out = (
        out.sort_values(["date", "instrument"])
        .drop_duplicates(subset=["date", "instrument"], keep="last")
        .reset_index(drop=True)
    )

    return out
