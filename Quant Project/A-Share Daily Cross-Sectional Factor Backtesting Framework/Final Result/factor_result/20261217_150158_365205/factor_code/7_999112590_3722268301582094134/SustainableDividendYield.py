# 逻辑构造；使用配套 Wind SQL 的输出。
# 假设/待确认：DPS_LATEST使用最新公告的常规现金分红每股股利，排除特别分红、送股和转增；若同一公司有多次分红公告，取观察日之前最近一次常规现金分红。
# 假设/待确认：NET_PROFIT_TTM为TTM归母净利润，按公告日不晚于观察日对齐；若为负，盈利覆盖经MAX截断为0，因子值降为0。
# 假设/待确认：TOTAL_SHARES为与DPS同一股本口径的总股本；若观察日前发生股本变动，使用最近生效版本。
# 假设/待确认：CLOSE_PRICE使用未复权收盘价；若DPS公告后发生拆股、送转等影响每股口径的公司行动，需由上游将DPS或价格调整至同一股本口径，否则因子可能失真。
# 假设/待确认：仅对DPS_LATEST为正、收盘价、TTM归母净利润和总股本均有效的股票计算；缺失或分母为零时保留缺失，不填充。
# 假设/待确认：原文的75%分红率下限和1.22元/股下限是伊利股份的案例证据，不作为公式常量或股票池条件。
# 假设/待确认：盈利覆盖是可持续性的简化代理；未单独加入自由现金流覆盖、连续分红年数或分红稳定性历史，因这些低频字段的日频对齐和可得性需上游进一步确认。
# 假设/待确认：该因子度量股息收益支撑机制，不保证未来收益，不包含回测或有效性结论。

import pandas as pd


def compute_SustainableDividendYield(df):
    """
    计算可持续股息率因子。

    因子公式：
        (DPS_LATEST / CLOSE_PRICE) *
        MAX(0, MIN(1, NET_PROFIT_TTM / (TOTAL_SHARES * DPS_LATEST)))

    其中：
        DPS_LATEST      最新公告的常规现金分红每股股利（税前，元/股），
                        排除特别分红、送股和转增；按公告日不晚于观察日对齐。
        CLOSE_PRICE     观察日未复权收盘价（元/股），日频行情。
        NET_PROFIT_TTM  最新公告的 TTM 归母净利润（元），合并报表口径；
                        按公告日不晚于观察日对齐。
        TOTAL_SHARES    观察日前最近生效的总股本（股），按变动生效日对齐。

    低频数据按各自可得时间向后对齐到日频交易日，不使用观察日之后的数据。
    仅对 DPS_LATEST 为正、收盘价、TTM 归母净利润和总股本均有效的股票计算；
    缺失、分母为零或非有限值保留为 NaN，最终仅输出因子非缺失的记录。
    """

    required_columns = {
        "AShareDividend": [
            "s_info_windcode", "ann_dt", "dvd_ann_dt", "s_div_prelandate",
            "s_div_preanndt", "s_div_smtgdate", "eqy_record_dt", "ex_dt",
            "dvd_payout_dt", "report_period", "cash_dvd_per_sh_pre_tax",
            "cash_dvd_per_sh_after_tax", "s_div_bonusrate",
            "s_div_conversedrate", "s_div_progress", "s_div_object", "memo",
            "s_div_change", "is_changed", "crncy_code",
        ],
        "AShareCompanyfilings": [
            "s_info_windcode", "ann_dt", "s_est_flstitle_inst",
            "s_est_flsabstract_inst",
        ],
        "AShareEODPrices": [
            "s_info_windcode", "trade_dt", "s_dq_close", "s_dq_tradestatus",
        ],
        "AShareTTMAndMRQ": [
            "s_info_windcode", "report_period", "statement_type",
            "s_fa_netprofit_ttm", "opdate",
        ],
        "AShareIssuingDatePredict": [
            "s_info_windcode", "report_period", "s_stm_actual_issuingdate",
            "s_stm_correct_issuingdate", "s_stm_predict_issuingdate", "ann_dt",
        ],
        "AShareCapitalization": [
            "s_info_windcode", "change_dt", "ann_dt", "tot_shr", "is_valid",
            "cur_sign",
        ],
        "AShareCalendar": ["trade_days"],
    }

    # 检查输入表和列是否齐备
    for table, cols in required_columns.items():
        if table not in df:
            raise ValueError(f"缺少输入表: {table}")
        missing = [c for c in cols if c not in df[table].columns]
        if missing:
            raise ValueError(f"表 {table} 缺少列: {missing}")

    start_date = pd.Timestamp("2020-01-01")
    empty_result = pd.DataFrame(columns=["date", "instrument", "factor"])

    # 1. 交易日历
    cal = df["AShareCalendar"][["trade_days"]].copy()
    cal["trade_days"] = pd.to_datetime(cal["trade_days"], errors="coerce")
    cal = cal.dropna(subset=["trade_days"]).drop_duplicates()
    cal = cal.sort_values("trade_days")
    cal = cal[cal["trade_days"] >= start_date]
    trade_dates = cal["trade_days"].drop_duplicates().sort_values()
    if trade_dates.empty:
        return empty_result

    # 2. 日频行情：以当日存在有效收盘价的证券作为基础计算对象
    eod = df["AShareEODPrices"][
        ["s_info_windcode", "trade_dt", "s_dq_close", "s_dq_tradestatus"]
    ].copy()
    eod["trade_dt"] = pd.to_datetime(eod["trade_dt"], errors="coerce")
    eod["s_dq_close"] = pd.to_numeric(eod["s_dq_close"], errors="coerce")
    eod = eod.dropna(subset=["s_info_windcode", "trade_dt", "s_dq_close"])
    eod = eod[eod["s_dq_close"] > 0]
    eod = eod[eod["trade_dt"] >= start_date]
    eod = eod[eod["trade_dt"].isin(trade_dates)]

    if eod.empty:
        return empty_result

    # 同一证券同一交易日只保留一条有效行情记录
    eod = eod.sort_values(
        ["trade_dt", "s_info_windcode", "s_dq_close"], na_position="last"
    )
    eod = eod.drop_duplicates(
        subset=["trade_dt", "s_info_windcode"], keep="last"
    )
    base = eod[
        ["trade_dt", "s_info_windcode", "s_dq_close"]
    ].rename(
        columns={
            "trade_dt": "date",
            "s_info_windcode": "instrument",
            "s_dq_close": "CLOSE_PRICE",
        }
    )
    base = base.sort_values(["date", "instrument"]).reset_index(drop=True)
    if base.empty:
        return empty_result

    # 3. DPS_LATEST：最新公告的常规现金分红每股股利
    div = df["AShareDividend"].copy()
    div["ann_dt"] = pd.to_datetime(div["ann_dt"], errors="coerce")
    div["report_period"] = pd.to_datetime(div["report_period"], errors="coerce")
    div["ex_dt"] = pd.to_datetime(div["ex_dt"], errors="coerce")
    div["dvd_payout_dt"] = pd.to_datetime(div["dvd_payout_dt"], errors="coerce")
    div["cash_dvd_per_sh_pre_tax"] = pd.to_numeric(
        div["cash_dvd_per_sh_pre_tax"], errors="coerce"
    )

    div = div.dropna(
        subset=["s_info_windcode", "ann_dt", "cash_dvd_per_sh_pre_tax"]
    )
    div = div[div["cash_dvd_per_sh_pre_tax"] > 0]

    # 排除特别分红：利用 memo 和 s_div_object 中的文本标识
    special_memo = div["memo"].astype(str).str.contains("特别", na=False)
    special_object = div["s_div_object"].astype(str).str.contains("特别", na=False)
    div = div[~(special_memo | special_object)]

    if not div.empty:
        div = div.sort_values(
            [
                "ann_dt", "s_info_windcode", "report_period", "ex_dt",
                "dvd_payout_dt", "cash_dvd_per_sh_pre_tax",
            ],
            na_position="last",
        )
        div = div.drop_duplicates(
            subset=["ann_dt", "s_info_windcode"], keep="last"
        )
        div_ev = div[
            ["s_info_windcode", "ann_dt", "cash_dvd_per_sh_pre_tax"]
        ].rename(
            columns={
                "s_info_windcode": "instrument",
                "ann_dt": "dps_avail_date",
                "cash_dvd_per_sh_pre_tax": "DPS_LATEST",
            }
        )
        div_ev = div_ev.sort_values(["dps_avail_date", "instrument"])
    else:
        div_ev = pd.DataFrame(
            columns=["instrument", "dps_avail_date", "DPS_LATEST"]
        )

    # 4. NET_PROFIT_TTM：合并报表口径的 TTM 归母净利润
    ttm = df["AShareTTMAndMRQ"].copy()
    ttm["report_period"] = pd.to_datetime(
        ttm["report_period"], errors="coerce"
    )
    ttm["opdate"] = pd.to_datetime(ttm["opdate"], errors="coerce")
    ttm["s_fa_netprofit_ttm"] = pd.to_numeric(
        ttm["s_fa_netprofit_ttm"], errors="coerce"
    )
    ttm = ttm.dropna(
        subset=["s_info_windcode", "opdate", "s_fa_netprofit_ttm"]
    )

    # Wind 合并报表类型代码为 408001000；先筛选报表口径，再按公告日对齐
    st = (
        ttm["statement_type"]
        .astype(str)
        .str.replace(".0", "", regex=False)
        .str.strip()
    )
    ttm = ttm[st == "408001000"]

    if not ttm.empty:
        ttm = ttm.sort_values(
            ["opdate", "s_info_windcode", "report_period"], na_position="last"
        )
        ttm = ttm.drop_duplicates(
            subset=["opdate", "s_info_windcode"], keep="last"
        )
        ttm_ev = ttm[
            ["s_info_windcode", "opdate", "s_fa_netprofit_ttm"]
        ].rename(
            columns={
                "s_info_windcode": "instrument",
                "opdate": "np_avail_date",
                "s_fa_netprofit_ttm": "NET_PROFIT_TTM",
            }
        )
        ttm_ev = ttm_ev.sort_values(["np_avail_date", "instrument"])
    else:
        ttm_ev = pd.DataFrame(
            columns=["instrument", "np_avail_date", "NET_PROFIT_TTM"]
        )

    # 5. TOTAL_SHARES：观察日前最近生效的总股本
    cap = df["AShareCapitalization"].copy()
    cap["change_dt"] = pd.to_datetime(cap["change_dt"], errors="coerce")
    cap["ann_dt"] = pd.to_datetime(cap["ann_dt"], errors="coerce")
    cap["tot_shr"] = pd.to_numeric(cap["tot_shr"], errors="coerce")
    cap = cap.dropna(subset=["s_info_windcode", "change_dt", "tot_shr"])
    cap = cap[cap["tot_shr"] > 0]

    if not cap.empty:
        cap = cap.sort_values(
            ["change_dt", "s_info_windcode", "ann_dt", "tot_shr"],
            na_position="last",
        )
        cap = cap.drop_duplicates(
            subset=["change_dt", "s_info_windcode"], keep="last"
        )
        cap_ev = cap[
            ["s_info_windcode", "change_dt", "tot_shr"]
        ].rename(
            columns={
                "s_info_windcode": "instrument",
                "change_dt": "shr_avail_date",
                "tot_shr": "TOTAL_SHARES",
            }
        )
        cap_ev = cap_ev.sort_values(["shr_avail_date", "instrument"])
    else:
        cap_ev = pd.DataFrame(
            columns=["instrument", "shr_avail_date", "TOTAL_SHARES"]
        )

    # 6. 按可得时间将低频数据向后对齐到日频基础面板
    panel = base.copy()

    if not div_ev.empty:
        panel = pd.merge_asof(
            panel.sort_values(["date", "instrument"]),
            div_ev.sort_values(["dps_avail_date", "instrument"]),
            left_on="date",
            right_on="dps_avail_date",
            by="instrument",
            direction="backward",
        )
        panel = panel.drop(columns=["dps_avail_date"])
    else:
        panel["DPS_LATEST"] = float("nan")

    if not ttm_ev.empty:
        panel = pd.merge_asof(
            panel.sort_values(["date", "instrument"]),
            ttm_ev.sort_values(["np_avail_date", "instrument"]),
            left_on="date",
            right_on="np_avail_date",
            by="instrument",
            direction="backward",
        )
        panel = panel.drop(columns=["np_avail_date"])
    else:
        panel["NET_PROFIT_TTM"] = float("nan")

    if not cap_ev.empty:
        panel = pd.merge_asof(
            panel.sort_values(["date", "instrument"]),
            cap_ev.sort_values(["shr_avail_date", "instrument"]),
            left_on="date",
            right_on="shr_avail_date",
            by="instrument",
            direction="backward",
        )
        panel = panel.drop(columns=["shr_avail_date"])
    else:
        panel["TOTAL_SHARES"] = float("nan")

    # 7. 计算因子
    dps = pd.to_numeric(panel["DPS_LATEST"], errors="coerce")
    close = pd.to_numeric(panel["CLOSE_PRICE"], errors="coerce")
    net_profit = pd.to_numeric(panel["NET_PROFIT_TTM"], errors="coerce")
    total_shares = pd.to_numeric(panel["TOTAL_SHARES"], errors="coerce")

    valid = (
        dps.notna() & (dps > 0)
        & close.notna() & (close > 0)
        & net_profit.notna()
        & total_shares.notna() & (total_shares > 0)
    )

    coverage = net_profit / (total_shares * dps)
    coverage = coverage.where(valid)
    coverage = coverage.clip(lower=0, upper=1)

    factor = (dps / close) * coverage
    factor = factor.where(valid)
    factor = factor.replace([float("inf"), float("-inf")], float("nan"))

    result = panel[["date", "instrument"]].copy()
    result["factor"] = factor
    result = result.dropna(subset=["factor"])
    result = result[result["date"] >= start_date]
    result = result.sort_values(["date", "instrument"]).reset_index(drop=True)

    return result[["date", "instrument", "factor"]]
