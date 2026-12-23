# 逻辑构造；使用配套 Wind SQL 的输出。
# 假设/待确认：原文未给出统一的公告后持有窗口，20个A股交易日为研究约定，用于近似业绩公告后的重新定价和估值锚定阶段；证据重点在公告后首个交易日及随后估值验证。
# 假设/待确认：公告实际披露日期仅有日粒度，无法判断是否收盘后发布；统一按披露日收盘后可得处理，生效日顺延至下一A股交易日，避免使用未公开信息。
# 假设/待确认：采用最新定期报告年初至今累计口径；同一股票当前期与上年同期必须保持同一累计口径，不混用单季度与累计值。若上游仅有单季度数据，应转换为同口径累计后再输入。
# 假设/待确认：扣非归母净利润口径由Wind财务字段定义，可能仍包含部分非经常性或一次性项目；若扣非口径不可比或关键字段缺失，则该股票当日不进入有效信号。
# 假设/待确认：要求上年同期扣非和归母净利润均为正、扣非TTM和归母TTM均为正、归母TTM不为0、总市值大于0；否则该日不计算，不插值、不填充。
# 假设/待确认：总市值采用与利润TTM口径匹配的个股日度总市值；仅使用个股自身市值和利润数据，不使用行业、指数成分或案例公司数值作为参数。
# 假设/待确认：财务数据按实际可得时间对齐；若公告在收盘后才可得，信号从下一交易日开始计算，不使用未来公告或后续修正值回填。

import pandas as pd


def compute_RecurringEarningsQualityAnnouncement(df):
    """
    计算 RecurringEarningsQualityAnnouncement 因子。

    因子逻辑：
    1. 对每只股票，取观察日已公开的最近一次定期报告公告对应的生效日；
       生效日定义为实际披露日后的第一个 A 股交易日。
    2. 事件窗口为生效日起第 0 至 20 个 A 股交易日（含首尾）。
    3. 窗口内按公式计算：
       ((扣非当前期 / 扣非上年同期) - (归母当前期 / 归母上年同期))
       * (扣非TTM / 归母TTM)
       * (扣非TTM / 总市值)
    4. 窗口外因子为 0；窗口内关键数据缺失或分母非正时因子为 NaN。
    5. 财务数据按观察日当时可得的公告版本对齐，不使用未来公告或修正值。
       同一报告期的多次修订公告按各自生效日依次可用，修订生效后窗口重新起算；
       旧报告期的修订公告不会覆盖已公开的更新报告期。
    """
    required_columns = {
        "AShareIssuingDatePredict": [
            "s_info_windcode",
            "report_period",
            "s_stm_actual_issuingdate",
            "s_stm_correct_num",
            "opdate",
        ],
        "AShareFinancialIndicator": [
            "s_info_windcode",
            "report_period",
            "ann_dt",
            "s_fa_deductedprofit",
            "opdate",
        ],
        "AShareIncome": [
            "s_info_windcode",
            "report_period",
            "actual_ann_dt",
            "ann_dt",
            "statement_type",
            "net_profit_excl_min_int_inc",
            "opdate",
        ],
        "AShareEODDerivativeIndicator": [
            "s_info_windcode",
            "trade_dt",
            "s_val_mv",
        ],
        "AShareCalendar": [
            "trade_days",
        ],
    }

    empty_result = pd.DataFrame(columns=["date", "instrument", "factor"])

    # 检查输入表与列是否齐备
    for table, cols in required_columns.items():
        if table not in df:
            return empty_result
        if not set(cols).issubset(df[table].columns):
            return empty_result

    def _to_date(series):
        """将日期列统一转换为 pandas 日期类型。"""
        if pd.api.types.is_datetime64_any_dtype(series):
            return pd.to_datetime(series, errors="coerce")
        s = series.astype(str).str.replace(r"\.0$", "", regex=True)
        return pd.to_datetime(s, errors="coerce")

    # 交易日历
    cal = df["AShareCalendar"][["trade_days"]].copy()
    cal["trade_days"] = _to_date(cal["trade_days"])
    cal = cal.dropna().drop_duplicates().sort_values("trade_days").reset_index(drop=True)
    if cal.empty:
        return empty_result

    cal["trade_idx"] = range(len(cal))
    cal_index = cal.set_index("trade_days")["trade_idx"]
    cal_df = cal[["trade_days"]].copy()

    # 观察日从 2020-01-01 起
    obs_start = pd.Timestamp("2020-01-01")
    if cal.loc[cal["trade_days"] >= obs_start].empty:
        return empty_result

    # 日度总市值：Wind 字段 s_val_mv 单位为万元，转换为元以与利润字段匹配
    mv = df["AShareEODDerivativeIndicator"][
        ["s_info_windcode", "trade_dt", "s_val_mv"]
    ].copy()
    mv["trade_dt"] = _to_date(mv["trade_dt"])
    mv["s_val_mv"] = pd.to_numeric(mv["s_val_mv"], errors="coerce")
    mv = mv.dropna(subset=["s_info_windcode", "trade_dt", "s_val_mv"])
    mv = mv[mv["s_val_mv"] > 0]
    mv = mv[mv["trade_dt"] >= obs_start]
    mv = mv[mv["trade_dt"].isin(cal["trade_days"])]
    mv = mv.rename(
        columns={
            "s_info_windcode": "instrument",
            "trade_dt": "date",
            "s_val_mv": "market_cap",
        }
    )
    mv["market_cap"] = mv["market_cap"] * 10000.0
    mv = mv.sort_values(["date", "instrument"]).drop_duplicates(
        ["date", "instrument"], keep="last"
    )
    panel = mv[["date", "instrument", "market_cap"]].copy()
    if panel.empty:
        return empty_result
    panel = panel.sort_values(["date", "instrument"]).reset_index(drop=True)
    panel["row_id"] = range(len(panel))

    # ------------------------------------------------------------------
    # 1. 定期报告实际披露日与事件生效日
    # ------------------------------------------------------------------
    issue = df["AShareIssuingDatePredict"][
        [
            "s_info_windcode",
            "report_period",
            "s_stm_actual_issuingdate",
            "s_stm_correct_num",
            "opdate",
        ]
    ].copy()
    issue["report_period"] = _to_date(issue["report_period"])
    issue["disclosure_date"] = _to_date(issue["s_stm_actual_issuingdate"])
    issue["opdate"] = _to_date(issue["opdate"])
    issue["s_stm_correct_num"] = pd.to_numeric(
        issue["s_stm_correct_num"], errors="coerce"
    ).fillna(-1)
    issue = issue.dropna(
        subset=["s_info_windcode", "report_period", "disclosure_date"]
    )
    issue = issue.rename(columns={"s_info_windcode": "instrument"})

    # 同一报告期、同一披露日期存在多条记录时，取 opdate 最新的版本；
    # 不同披露日期（首次公告、更正公告）均保留，作为不同可用版本。
    issue = issue.sort_values(
        ["instrument", "report_period", "disclosure_date", "opdate", "s_stm_correct_num"],
        ascending=[True, True, True, False, False],
        na_position="last",
    )
    issue = issue.drop_duplicates(
        ["instrument", "report_period", "disclosure_date"], keep="first"
    )

    # 公告日收盘后可得，生效日为披露日后的第一个交易日
    issue["search_date"] = issue["disclosure_date"] + pd.Timedelta(days=1)
    issue_sorted = issue.sort_values("search_date")
    eff = pd.merge_asof(
        issue_sorted,
        cal_df,
        left_on="search_date",
        right_on="trade_days",
        direction="forward",
    )
    eff = eff.dropna(subset=["trade_days"])
    eff = eff.rename(columns={"trade_days": "effective_date"})
    events = eff[["instrument", "report_period", "effective_date"]].copy()

    # 按生效日排序，计算截至每个公告日的累积最大报告期。
    # 同一报告期的多次修订按各自生效日更新窗口；旧报告期修订不会覆盖更新报告期。
    events = events.sort_values(
        ["instrument", "effective_date", "report_period"],
        ascending=[True, True, False],
    )
    events["rp_int"] = events["report_period"].astype("int64")
    events["cum_max_rp_int"] = events.groupby("instrument")["rp_int"].cummax()
    events["is_new_max"] = events["rp_int"] == events["cum_max_rp_int"]
    events["eff_for_max"] = events["effective_date"].where(events["is_new_max"])
    events["eff_for_max"] = events.groupby("instrument")["eff_for_max"].ffill()
    events["cum_max_rp"] = pd.to_datetime(events["cum_max_rp_int"])

    # 每个生效日只保留一行，取该日截止的最大报告期状态
    events = events.sort_values(
        ["instrument", "effective_date", "cum_max_rp"],
        ascending=[True, True, False],
    )
    events = events.drop_duplicates(["instrument", "effective_date"], keep="first")
    events_max = events[
        ["instrument", "effective_date", "cum_max_rp", "eff_for_max"]
    ].copy()
    events_max = events_max.rename(
        columns={
            "effective_date": "event_avail_date",
            "cum_max_rp": "report_period",
            "eff_for_max": "event_effective_date",
        }
    )
    events_max = events_max.sort_values(["event_avail_date", "instrument"])

    # 将最近公告状态对齐到日频面板
    panel = panel.sort_values(["date", "instrument"])
    panel = pd.merge_asof(
        panel,
        events_max,
        left_on="date",
        right_on="event_avail_date",
        by="instrument",
        direction="backward",
    )

    # 计算观察日相对事件生效日的交易日距离
    panel["date_idx"] = panel["date"].map(cal_index)
    panel["eff_idx"] = panel["event_effective_date"].map(cal_index)
    panel["dist"] = panel["date_idx"] - panel["eff_idx"]
    panel["window"] = (
        (panel["dist"] >= 0) & (panel["dist"] <= 20)
    ).astype(int)

    # ------------------------------------------------------------------
    # 2. 财务数据：扣非归母净利润
    # ------------------------------------------------------------------
    ded = df["AShareFinancialIndicator"][
        ["s_info_windcode", "report_period", "ann_dt", "s_fa_deductedprofit", "opdate"]
    ].copy()
    ded["report_period"] = _to_date(ded["report_period"])
    ded["ann_dt"] = _to_date(ded["ann_dt"])
    ded["opdate"] = _to_date(ded["opdate"])
    ded["s_fa_deductedprofit"] = pd.to_numeric(
        ded["s_fa_deductedprofit"], errors="coerce"
    )
    ded = ded.dropna(
        subset=["s_info_windcode", "report_period", "s_fa_deductedprofit"]
    )
    ded = ded.rename(
        columns={
            "s_info_windcode": "instrument",
            "s_fa_deductedprofit": "deducted_profit",
        }
    )

    # 实际可得时间：公告日与 opdate 的较晚者，收盘后可得，顺延至下一交易日
    ded["base_date"] = pd.concat(
        [ded["ann_dt"], ded["opdate"]], axis=1
    ).max(axis=1)
    ded = ded.dropna(subset=["base_date"])
    ded["search_date"] = ded["base_date"] + pd.Timedelta(days=1)
    ded_sorted = ded.sort_values("search_date")
    ded_avail = pd.merge_asof(
        ded_sorted,
        cal_df,
        left_on="search_date",
        right_on="trade_days",
        direction="forward",
    )
    ded_avail = ded_avail.dropna(subset=["trade_days"])
    ded_avail = ded_avail.rename(columns={"trade_days": "avail_date"})

    # 同一证券、报告期、可用日存在多个版本时，取公告日/opdate 最新的有效版本
    ded_avail = ded_avail.sort_values(
        ["instrument", "report_period", "avail_date", "ann_dt", "opdate"],
        ascending=[True, True, True, False, False],
        na_position="last",
    )
    ded_avail = ded_avail.drop_duplicates(
        ["instrument", "report_period", "avail_date"], keep="first"
    )
    fin_ded = ded_avail[
        ["instrument", "report_period", "avail_date", "deducted_profit"]
    ].copy()
    fin_ded = fin_ded.sort_values(["avail_date", "instrument", "report_period"])

    # ------------------------------------------------------------------
    # 3. 财务数据：归母净利润（合并报表口径）
    # ------------------------------------------------------------------
    rep = df["AShareIncome"][
        [
            "s_info_windcode",
            "report_period",
            "actual_ann_dt",
            "ann_dt",
            "statement_type",
            "net_profit_excl_min_int_inc",
            "opdate",
        ]
    ].copy()

    # Wind AShareIncome.statement_type：408001000 为合并报表。
    # 仅使用合并报表口径，避免与母公司报表混用。
    rep["statement_type"] = pd.to_numeric(rep["statement_type"], errors="coerce")
    rep = rep[rep["statement_type"] == 408001000]

    rep["report_period"] = _to_date(rep["report_period"])
    rep["actual_ann_dt"] = _to_date(rep["actual_ann_dt"])
    rep["ann_dt"] = _to_date(rep["ann_dt"])
    rep["opdate"] = _to_date(rep["opdate"])
    rep["net_profit_excl_min_int_inc"] = pd.to_numeric(
        rep["net_profit_excl_min_int_inc"], errors="coerce"
    )
    rep = rep.dropna(
        subset=["s_info_windcode", "report_period", "net_profit_excl_min_int_inc"]
    )
    rep = rep.rename(
        columns={
            "s_info_windcode": "instrument",
            "net_profit_excl_min_int_inc": "reported_profit",
        }
    )

    rep["ann_date"] = rep["actual_ann_dt"].fillna(rep["ann_dt"])
    rep["base_date"] = pd.concat(
        [rep["ann_date"], rep["opdate"]], axis=1
    ).max(axis=1)
    rep = rep.dropna(subset=["base_date"])
    rep["search_date"] = rep["base_date"] + pd.Timedelta(days=1)
    rep_sorted = rep.sort_values("search_date")
    rep_avail = pd.merge_asof(
        rep_sorted,
        cal_df,
        left_on="search_date",
        right_on="trade_days",
        direction="forward",
    )
    rep_avail = rep_avail.dropna(subset=["trade_days"])
    rep_avail = rep_avail.rename(columns={"trade_days": "avail_date"})

    rep_avail = rep_avail.sort_values(
        ["instrument", "report_period", "avail_date", "ann_date", "opdate"],
        ascending=[True, True, True, False, False],
        na_position="last",
    )
    rep_avail = rep_avail.drop_duplicates(
        ["instrument", "report_period", "avail_date"], keep="first"
    )
    fin_rep = rep_avail[
        ["instrument", "report_period", "avail_date", "reported_profit"]
    ].copy()
    fin_rep = fin_rep.sort_values(["avail_date", "instrument", "report_period"])

    # ------------------------------------------------------------------
    # 4. 事件窗口内计算因子
    # ------------------------------------------------------------------
    panel["factor"] = 0.0
    event_panel = panel[panel["window"] == 1].copy()

    if not event_panel.empty:
        event_panel["prior_period"] = event_panel[
            "report_period"
        ] - pd.DateOffset(years=1)
        years = event_panel["report_period"].dt.year - 1
        event_panel["prior_fy_period"] = pd.to_datetime(
            years.astype("Int64").astype(str) + "-12-31",
            format="%Y-%m-%d",
            errors="coerce",
        )

        def _merge_fin(panel_sub, fin, period_col, value_col, out_col):
            """按观察日对齐指定报告期的财务值（取观察日当时可得最新版本）。"""
            left = panel_sub[["row_id", "date", "instrument", period_col]].copy()
            left = left.rename(columns={period_col: "report_period"})
            left = left.dropna(subset=["report_period"])
            if left.empty:
                panel_sub[out_col] = float("nan")
                return panel_sub

            left = left.sort_values(["date", "instrument", "report_period"])
            right = fin.sort_values(["avail_date", "instrument", "report_period"])
            merged = pd.merge_asof(
                left,
                right,
                left_on="date",
                right_on="avail_date",
                by=["instrument", "report_period"],
                direction="backward",
            )
            merged = merged[["row_id", value_col]].rename(
                columns={value_col: out_col}
            )
            merged = merged.drop_duplicates("row_id")
            panel_sub = panel_sub.merge(merged, on="row_id", how="left")
            return panel_sub

        # 当前期、上年同期、上年年报的扣非与归母累计值
        event_panel = _merge_fin(
            event_panel, fin_ded, "report_period", "deducted_profit", "current_ded"
        )
        event_panel = _merge_fin(
            event_panel, fin_ded, "prior_period", "deducted_profit", "prior_ded"
        )
        event_panel = _merge_fin(
            event_panel, fin_ded, "prior_fy_period", "deducted_profit", "prior_fy_ded"
        )
        event_panel = _merge_fin(
            event_panel, fin_rep, "report_period", "reported_profit", "current_rep"
        )
        event_panel = _merge_fin(
            event_panel, fin_rep, "prior_period", "reported_profit", "prior_rep"
        )
        event_panel = _merge_fin(
            event_panel, fin_rep, "prior_fy_period", "reported_profit", "prior_fy_rep"
        )

        # TTM：年报直接取累计值；非年报按 当前累计 + 上年年报 - 上年同期
        is_fy = (
            (event_panel["report_period"].dt.month == 12)
            & (event_panel["report_period"].dt.day == 31)
        )

        event_panel["ttm_ded"] = float("nan")
        event_panel.loc[is_fy, "ttm_ded"] = event_panel.loc[is_fy, "current_ded"]
        event_panel.loc[~is_fy, "ttm_ded"] = (
            event_panel.loc[~is_fy, "current_ded"]
            + event_panel.loc[~is_fy, "prior_fy_ded"]
            - event_panel.loc[~is_fy, "prior_ded"]
        )

        event_panel["ttm_rep"] = float("nan")
        event_panel.loc[is_fy, "ttm_rep"] = event_panel.loc[is_fy, "current_rep"]
        event_panel.loc[~is_fy, "ttm_rep"] = (
            event_panel.loc[~is_fy, "current_rep"]
            + event_panel.loc[~is_fy, "prior_fy_rep"]
            - event_panel.loc[~is_fy, "prior_rep"]
        )

        # 有效条件：分母为正、TTM 为正、总市值为正、当前值非空
        valid = (
            event_panel["prior_ded"].notna()
            & (event_panel["prior_ded"] > 0)
            & event_panel["prior_rep"].notna()
            & (event_panel["prior_rep"] > 0)
            & event_panel["ttm_ded"].notna()
            & (event_panel["ttm_ded"] > 0)
            & event_panel["ttm_rep"].notna()
            & (event_panel["ttm_rep"] > 0)
            & event_panel["market_cap"].notna()
            & (event_panel["market_cap"] > 0)
            & event_panel["current_ded"].notna()
            & event_panel["current_rep"].notna()
        )

        event_panel["factor_event"] = float("nan")
        if valid.any():
            event_panel.loc[valid, "factor_event"] = (
                (
                    event_panel.loc[valid, "current_ded"]
                    / event_panel.loc[valid, "prior_ded"]
                )
                - (
                    event_panel.loc[valid, "current_rep"]
                    / event_panel.loc[valid, "prior_rep"]
                )
            ) * (
                event_panel.loc[valid, "ttm_ded"]
                / event_panel.loc[valid, "ttm_rep"]
            ) * (
                event_panel.loc[valid, "ttm_ded"]
                / event_panel.loc[valid, "market_cap"]
            )

        event_panel["factor_event"] = event_panel["factor_event"].replace(
            [float("inf"), float("-inf")], float("nan")
        )

        # 窗口内使用计算值，窗口外保持 0
        panel = panel.merge(
            event_panel[["row_id", "factor_event"]], on="row_id", how="left"
        )
        panel["factor"] = panel["factor"].where(
            panel["window"] == 0, panel["factor_event"]
        )

    out = panel[["date", "instrument", "factor"]].copy()
    out = out[out["date"] >= obs_start]
    out = out.sort_values(["date", "instrument"]).reset_index(drop=True)
    out["factor"] = out["factor"].replace(
        [float("inf"), float("-inf")], float("nan")
    )
    return out
