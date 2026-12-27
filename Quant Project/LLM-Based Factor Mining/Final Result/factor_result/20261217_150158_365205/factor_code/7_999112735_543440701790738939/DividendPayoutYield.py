# 逻辑构造；使用配套 Wind SQL 的输出。
# 假设/待确认：每股股利取最新已公告分红方案，税前/税后口径需一致；中期和年度分红均纳入，但比较双方须同口径。
# 假设/待确认：EPS取最新可得报告期基本每股收益；若EPS<=0，分红比例无经济意义，保留缺失。
# 假设/待确认：分红方案公告日之前不使用该方案；除权除息日价格跳空需用复权收盘价或调整后价格，避免股息率失真。
# 假设/待确认：仅覆盖已公告分红且有EPS的公司；无分红或未公告公司缺失。
# 假设/待确认：max(0, 分红比例变化) 将分红比例下降置零，形成条件触发信号；连续多日同值允许。

import pandas as pd


def _parse_date(series):
    """将 Wind 日期列解析为 pandas Timestamp，兼容 YYYYMMDD 数字/字符串和常见日期字符串。"""
    s = series.astype("string").str.strip()
    s = s.str.replace(r"\.0$", "", regex=True)
    parsed = pd.to_datetime(s, format="%Y%m%d", errors="coerce")
    mask = parsed.isna() & s.notna()
    if mask.any():
        parsed2 = pd.to_datetime(s[mask], errors="coerce")
        parsed.loc[mask] = parsed2
    return parsed


def compute_DividendPayoutYield(df):
    """
    计算 DividendPayoutYield 因子。

    因子公式：
        (DPS_LATEST / CLOSE) * max(0, (DPS_LATEST / EPS_LATEST) - (DPS_PRIOR / EPS_PRIOR))

    口径说明：
    - DPS 使用税前每股现金股利 cash_dvd_per_sh_pre_tax，最新与上期保持同一口径。
    - CLOSE 使用复权收盘价 s_dq_adjclose，避免除权除息日价格跳空导致股息率失真。
    - 分红方案按公告日 ann_dt 对齐，公告日之前不使用该方案。
    - EPS 取与分红方案同一报告期、且观察日当时已公告的最新版本。
    - 上一可比期间按最新分红报告期减一年、同月同日匹配。
    - EPS <= 0 或分母缺失时，对应分红比例保留 NaN；max(0, ...) 对缺失传播。
    - 按原始交易日历和每日有效数据计算输出，不固定截断观察起始日期。
    """
    required_columns = {
        "AShareDividend": [
            "s_info_windcode",
            "report_period",
            "ann_dt",
            "s_div_prelandate",
            "ex_dt",
            "s_div_progress",
            "cash_dvd_per_sh_pre_tax",
            "cash_dvd_per_sh_after_tax",
        ],
        "AShareEODPrices": [
            "s_info_windcode",
            "trade_dt",
            "s_dq_close",
            "s_dq_adjclose",
        ],
        "AShareFinancialIndicator": [
            "s_info_windcode",
            "report_period",
            "ann_dt",
            "s_fa_eps_basic",
        ],
        "AShareCalendar": ["trade_days"],
    }

    if not isinstance(df, dict):
        raise ValueError("df 必须是字典，键为 Wind 表名。")

    for table, cols in required_columns.items():
        if table not in df:
            raise ValueError(f"缺少表: {table}")
        missing = [c for c in cols if c not in df[table].columns]
        if missing:
            raise ValueError(f"表 {table} 缺少列: {missing}")

    # 交易日历：使用原始交易日历，不固定截断起始日期
    cal = df["AShareCalendar"][["trade_days"]].copy()
    cal["trade_days"] = _parse_date(cal["trade_days"])
    cal = cal.dropna(subset=["trade_days"])
    cal = cal.drop_duplicates(subset=["trade_days"]).sort_values("trade_days")
    if cal.empty:
        return pd.DataFrame(columns=["date", "instrument", "factor"])

    trade_dates = cal["trade_days"].reset_index(drop=True)

    # 价格数据：使用复权收盘价作为 CLOSE
    px_full = df["AShareEODPrices"][
        ["s_info_windcode", "trade_dt", "s_dq_close", "s_dq_adjclose"]
    ].copy()
    px_full["instrument"] = px_full["s_info_windcode"].astype("string").str.strip()
    px_full["date"] = _parse_date(px_full["trade_dt"])
    px_full["CLOSE"] = pd.to_numeric(px_full["s_dq_adjclose"], errors="coerce")
    px_full = px_full.dropna(subset=["instrument", "date"])
    px_full = px_full.sort_values(["instrument", "date"]).drop_duplicates(
        ["instrument", "date"], keep="last"
    )
    px_full = px_full[["instrument", "date", "CLOSE"]]

    if px_full.empty:
        return pd.DataFrame(columns=["date", "instrument", "factor"])

    # 证券范围：从完整价格表确定，不按固定日期后重新确定
    instruments = pd.Index(px_full["instrument"].dropna().unique()).sort_values()
    if len(instruments) == 0:
        return pd.DataFrame(columns=["date", "instrument", "factor"])

    # 每个证券在价格表中出现的最小/最大日期，用于限定观察区间
    px_range = (
        px_full.groupby("instrument", as_index=False)["date"]
        .agg(min_date="min", max_date="max")
    )

    # 日频观察面板：交易日 × 证券，并限定在各自价格表出现的日期范围内
    panel = pd.MultiIndex.from_product(
        [trade_dates, instruments], names=["date", "instrument"]
    ).to_frame(index=False)
    panel = panel.merge(px_range, on="instrument", how="left")
    panel = panel[
        (panel["date"] >= panel["min_date"]) & (panel["date"] <= panel["max_date"])
    ].copy()
    panel = panel.drop(columns=["min_date", "max_date"])
    panel = panel.merge(px_full, on=["date", "instrument"], how="left")
    panel = panel.sort_values(["date", "instrument"]).reset_index(drop=True)

    # 分红事件表：按公告日可得，税前每股股利
    div = df["AShareDividend"][
        ["s_info_windcode", "report_period", "ann_dt", "cash_dvd_per_sh_pre_tax"]
    ].copy()
    div["instrument"] = div["s_info_windcode"].astype("string").str.strip()
    div["ann_dt"] = _parse_date(div["ann_dt"])
    div["report_period"] = _parse_date(div["report_period"])
    div["dps"] = pd.to_numeric(div["cash_dvd_per_sh_pre_tax"], errors="coerce")
    div = div.dropna(subset=["instrument", "ann_dt", "report_period"])
    div = div.sort_values(["instrument", "report_period", "ann_dt"]).drop_duplicates(
        ["instrument", "report_period", "ann_dt"], keep="last"
    )

    # 最新已公告分红方案：同一证券同一公告日保留报告期最新的方案
    div_events = div.sort_values(
        ["instrument", "ann_dt", "report_period"]
    ).drop_duplicates(["instrument", "ann_dt"], keep="last")
    div_events = div_events[
        ["instrument", "ann_dt", "report_period", "dps"]
    ].rename(
        columns={
            "ann_dt": "div_ann_dt",
            "report_period": "latest_report_period",
            "dps": "DPS_LATEST",
        }
    )
    div_events = div_events.sort_values(["div_ann_dt", "instrument"]).reset_index(
        drop=True
    )

    # 取观察日当时最新已公告分红方案
    if div_events.empty:
        panel["div_ann_dt"] = pd.NaT
        panel["latest_report_period"] = pd.NaT
        panel["DPS_LATEST"] = float("nan")
    else:
        panel = pd.merge_asof(
            panel.sort_values(["date", "instrument"]),
            div_events,
            left_on="date",
            right_on="div_ann_dt",
            by="instrument",
            direction="backward",
        )

    # 上一可比报告期：最新分红报告期减一年、同月同日
    panel["prior_report_period"] = panel["latest_report_period"] - pd.DateOffset(
        years=1
    )

    # 上一可比期间每股股利：同一证券、同一可比报告期，观察日已公告的最新版本
    div_prior = div[["instrument", "report_period", "ann_dt", "dps"]].rename(
        columns={
            "report_period": "prior_report_period",
            "ann_dt": "prior_ann_dt",
            "dps": "DPS_PRIOR_raw",
        }
    )

    panel_prior = panel[["date", "instrument", "prior_report_period"]].dropna(
        subset=["prior_report_period"]
    ).copy()

    if not panel_prior.empty and not div_prior.empty:
        merged_prior = panel_prior.merge(
            div_prior,
            on=["instrument", "prior_report_period"],
            how="left",
        )
        merged_prior["_valid_prior"] = merged_prior["prior_ann_dt"].notna() & (
            merged_prior["prior_ann_dt"] <= merged_prior["date"]
        )
        merged_prior["_prior_ann_sort"] = merged_prior["prior_ann_dt"].where(
            merged_prior["_valid_prior"], pd.Timestamp("1900-01-01")
        )
        merged_prior["DPS_PRIOR"] = merged_prior["DPS_PRIOR_raw"].where(
            merged_prior["_valid_prior"], float("nan")
        )
        merged_prior = merged_prior.sort_values(
            ["date", "instrument", "_prior_ann_sort"]
        ).drop_duplicates(["date", "instrument"], keep="last")
        merged_prior = merged_prior[["date", "instrument", "DPS_PRIOR"]]
        panel = panel.merge(merged_prior, on=["date", "instrument"], how="left")
    else:
        panel["DPS_PRIOR"] = float("nan")

    # 财务指标事件表：基本每股收益
    eps = df["AShareFinancialIndicator"][
        ["s_info_windcode", "report_period", "ann_dt", "s_fa_eps_basic"]
    ].copy()
    eps["instrument"] = eps["s_info_windcode"].astype("string").str.strip()
    eps["ann_dt"] = _parse_date(eps["ann_dt"])
    eps["report_period"] = _parse_date(eps["report_period"])
    eps["eps"] = pd.to_numeric(eps["s_fa_eps_basic"], errors="coerce")
    eps = eps.dropna(subset=["instrument", "ann_dt", "report_period"])
    eps = eps.sort_values(
        ["instrument", "report_period", "ann_dt"]
    ).drop_duplicates(["instrument", "report_period", "ann_dt"], keep="last")

    eps_events = eps[["instrument", "report_period", "ann_dt", "eps"]].rename(
        columns={
            "report_period": "eps_report_period",
            "ann_dt": "eps_ann_dt",
            "eps": "EPS_raw",
        }
    )

    # 最新分红报告期对应的 EPS：观察日已公告的最新版本
    panel_eps_latest = panel[
        ["date", "instrument", "latest_report_period"]
    ].dropna(subset=["latest_report_period"]).copy()

    if not panel_eps_latest.empty and not eps_events.empty:
        merged_eps_latest = panel_eps_latest.merge(
            eps_events,
            left_on=["instrument", "latest_report_period"],
            right_on=["instrument", "eps_report_period"],
            how="left",
        )
        merged_eps_latest["_valid_eps_latest"] = merged_eps_latest[
            "eps_ann_dt"
        ].notna() & (merged_eps_latest["eps_ann_dt"] <= merged_eps_latest["date"])
        merged_eps_latest["_eps_latest_ann_sort"] = merged_eps_latest[
            "eps_ann_dt"
        ].where(
            merged_eps_latest["_valid_eps_latest"], pd.Timestamp("1900-01-01")
        )
        merged_eps_latest["EPS_LATEST"] = merged_eps_latest["EPS_raw"].where(
            merged_eps_latest["_valid_eps_latest"], float("nan")
        )
        merged_eps_latest = merged_eps_latest.sort_values(
            ["date", "instrument", "_eps_latest_ann_sort"]
        ).drop_duplicates(["date", "instrument"], keep="last")
        merged_eps_latest = merged_eps_latest[
            ["date", "instrument", "EPS_LATEST"]
        ]
        panel = panel.merge(
            merged_eps_latest, on=["date", "instrument"], how="left"
        )
    else:
        panel["EPS_LATEST"] = float("nan")

    # 上一可比报告期对应的 EPS：观察日已公告的最新版本
    panel_eps_prior = panel[
        ["date", "instrument", "prior_report_period"]
    ].dropna(subset=["prior_report_period"]).copy()

    if not panel_eps_prior.empty and not eps_events.empty:
        merged_eps_prior = panel_eps_prior.merge(
            eps_events,
            left_on=["instrument", "prior_report_period"],
            right_on=["instrument", "eps_report_period"],
            how="left",
        )
        merged_eps_prior["_valid_eps_prior"] = merged_eps_prior[
            "eps_ann_dt"
        ].notna() & (merged_eps_prior["eps_ann_dt"] <= merged_eps_prior["date"])
        merged_eps_prior["_eps_prior_ann_sort"] = merged_eps_prior[
            "eps_ann_dt"
        ].where(
            merged_eps_prior["_valid_eps_prior"], pd.Timestamp("1900-01-01")
        )
        merged_eps_prior["EPS_PRIOR"] = merged_eps_prior["EPS_raw"].where(
            merged_eps_prior["_valid_eps_prior"], float("nan")
        )
        merged_eps_prior = merged_eps_prior.sort_values(
            ["date", "instrument", "_eps_prior_ann_sort"]
        ).drop_duplicates(["date", "instrument"], keep="last")
        merged_eps_prior = merged_eps_prior[
            ["date", "instrument", "EPS_PRIOR"]
        ]
        panel = panel.merge(
            merged_eps_prior, on=["date", "instrument"], how="left"
        )
    else:
        panel["EPS_PRIOR"] = float("nan")

    # 分红比例：EPS 必须为正，否则无经济意义，保留缺失
    ratio_latest = panel["DPS_LATEST"] / panel["EPS_LATEST"]
    ratio_latest = ratio_latest.where(panel["EPS_LATEST"] > 0, float("nan"))

    ratio_prior = panel["DPS_PRIOR"] / panel["EPS_PRIOR"]
    ratio_prior = ratio_prior.where(panel["EPS_PRIOR"] > 0, float("nan"))

    delta_ratio = ratio_latest - ratio_prior

    # max(0, 分红比例变化)，缺失传播
    max_delta = delta_ratio.clip(lower=0)

    # 股息率：最新每股股利 / 当日复权收盘价
    dividend_yield = panel["DPS_LATEST"] / panel["CLOSE"]
    dividend_yield = dividend_yield.where(panel["CLOSE"] > 0, float("nan"))

    factor = dividend_yield * max_delta
    factor = factor.replace([float("inf"), float("-inf")], float("nan"))
    panel["factor"] = factor

    out = panel[["date", "instrument", "factor"]].copy()
    out = out.drop_duplicates(["date", "instrument"])
    out = out.sort_values(["date", "instrument"]).reset_index(drop=True)
    return out
