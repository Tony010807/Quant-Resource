# 逻辑构造；使用配套 Wind SQL 的输出。
# 假设/待确认：市场收益为全A等权或流通市值加权日收益的20日累计，作为共同冲击。
# 假设/待确认：业务条线收入来自券商专用指标或利润表可得科目；非券商或缺失条线数据保留缺失。
# 假设/待确认：未建模对冲、业务分类变化和收入确认差异；收入结构使用最新披露值。

import pandas as pd


def compute_MarketSensitiveRevenueMixExposure(df):
    """
    计算市场敏感收入占比与 20 日市场累计收益的乘积因子。

    因子公式：
        ((经纪业务净收入 + 投资净收入 + 利息净收入) / 营业收入)
        * 全市场最近 20 个交易日累计收益

    实现要点：
    1. 财务数据统一使用 Wind 合并报表口径（statement_type = 408001000）。
    2. 对每个 report_period 按公告可得时间 actual_ann_dt 取最新版本（同公告日按 opdate 取最新），
       再在每个观察日选择当时已披露的最新报告期。
    3. 市场收益为全 A 等权日收益的 20 个交易日累计值，窗口不足保留 NaN。
    4. 仅输出 2020-01-01 起的 A 股交易日；财务缺失、窗口不足或收入占比无法计算时保留 NaN。
    """
    required_columns = {
        "AShareIncome": [
            "s_info_windcode",
            "report_period",
            "ann_dt",
            "actual_ann_dt",
            "statement_type",
            "opdate",
            "net_inc_sec_trading_brok_bus",
            "plus_net_invest_inc",
            "net_int_inc",
            "oper_rev",
        ],
        "AShareEODPrices": [
            "s_info_windcode",
            "trade_dt",
            "s_dq_pctchange",
        ],
        "AShareCalendar": [
            "trade_days",
        ],
    }

    # 检查输入表与列是否齐备
    for table, cols in required_columns.items():
        if table not in df:
            raise ValueError(f"缺少表: {table}")
        missing = [c for c in cols if c not in df[table].columns]
        if missing:
            raise ValueError(f"表 {table} 缺少列: {missing}")

    inc = df["AShareIncome"].copy()
    eod = df["AShareEODPrices"].copy()
    cal = df["AShareCalendar"].copy()

    def _parse_date(series):
        """将常见 Wind 日期格式统一解析为 pandas 日期。"""
        if pd.api.types.is_datetime64_any_dtype(series):
            return pd.to_datetime(series, errors="coerce")
        s = series.astype(str).str.strip()
        parsed = pd.to_datetime(s, format="%Y%m%d", errors="coerce")
        mask = (
            parsed.isna()
            & s.notna()
            & (s != "")
            & (s.str.lower() != "nan")
            & (s.str.lower() != "none")
        )
        if mask.any():
            parsed.loc[mask] = pd.to_datetime(s[mask], errors="coerce")
        return parsed

    # ------------------ 财务数据处理 ------------------
    inc = inc.dropna(subset=["s_info_windcode", "report_period", "actual_ann_dt"]).copy()
    inc["s_info_windcode"] = inc["s_info_windcode"].astype(str).str.strip()
    inc["statement_type"] = (
        inc["statement_type"].astype(str).str.strip().str.replace(r"\.0$", "", regex=True)
    )
    inc["report_period"] = _parse_date(inc["report_period"])
    inc["actual_ann_dt"] = _parse_date(inc["actual_ann_dt"])
    inc["opdate"] = _parse_date(inc["opdate"])

    # 固定使用合并报表口径（Wind 408001000），避免不同报表口径混在一起
    inc = inc[inc["statement_type"] == "408001000"].copy()

    inc_num_cols = [
        "net_inc_sec_trading_brok_bus",
        "plus_net_invest_inc",
        "net_int_inc",
        "oper_rev",
    ]
    for col in inc_num_cols:
        inc[col] = pd.to_numeric(inc[col], errors="coerce")

    # 计算条线收入占比
    numerator = (
        inc["net_inc_sec_trading_brok_bus"]
        + inc["plus_net_invest_inc"]
        + inc["net_int_inc"]
    )
    denominator = inc["oper_rev"].where(inc["oper_rev"] != 0)
    inc["row_ratio"] = numerator / denominator
    inc["row_ratio"] = inc["row_ratio"].replace(
        [float("inf"), -float("inf")], float("nan")
    )

    # 同一证券、同一报告期、同一公告日，按 opdate 取最新版本
    inc = inc.sort_values(
        ["s_info_windcode", "report_period", "actual_ann_dt", "opdate"],
        na_position="first",
    )
    inc = inc.drop_duplicates(
        subset=["s_info_windcode", "report_period", "actual_ann_dt"],
        keep="last",
    )
    versions = inc.rename(
        columns={"s_info_windcode": "instrument", "actual_ann_dt": "avail_date"}
    )[["instrument", "report_period", "avail_date", "row_ratio"]]

    # 每个报告期首次可得日期
    first_avail = (
        versions.groupby(["instrument", "report_period"], as_index=False)["avail_date"]
        .min()
        .rename(columns={"avail_date": "first_avail_date"})
    )
    # 同一首次可得日期若有多个报告期，取最新报告期
    first_avail_max = (
        first_avail.groupby(["instrument", "first_avail_date"], as_index=False)[
            "report_period"
        ]
        .max()
    )

    # ------------------ 行情数据处理 ------------------
    eod = eod.dropna(subset=["s_info_windcode", "trade_dt"]).copy()
    eod["s_info_windcode"] = eod["s_info_windcode"].astype(str).str.strip()
    eod["trade_dt"] = _parse_date(eod["trade_dt"])
    eod["s_dq_pctchange"] = pd.to_numeric(eod["s_dq_pctchange"], errors="coerce")
    eod = eod[eod["trade_dt"] >= pd.Timestamp("2020-01-01")].copy()

    # 交易日历
    cal["trade_days"] = _parse_date(cal["trade_days"])
    calendar_days = (
        cal["trade_days"]
        .dropna()
        .drop_duplicates()
        .sort_values()
        .reset_index(drop=True)
    )
    if calendar_days.empty:
        return pd.DataFrame(columns=["date", "instrument", "factor"])

    if eod.empty:
        return pd.DataFrame(columns=["date", "instrument", "factor"])

    max_eod_date = eod["trade_dt"].max()
    min_eod_date = eod["trade_dt"].min()
    obs_start = max(pd.Timestamp("2020-01-01"), min_eod_date)
    obs_end = max_eod_date

    cal_obs = (
        calendar_days[(calendar_days >= obs_start) & (calendar_days <= obs_end)]
        .reset_index(drop=True)
    )
    if cal_obs.empty:
        return pd.DataFrame(columns=["date", "instrument", "factor"])

    eod = eod[eod["trade_dt"].isin(cal_obs)].copy()
    if eod.empty:
        return pd.DataFrame(columns=["date", "instrument", "factor"])

    # 全市场等权日收益（Wind 涨跌幅为百分数，转为小数）
    eod["ret"] = eod["s_dq_pctchange"] / 100.0
    eod["ret"] = eod["ret"].replace([float("inf"), -float("inf")], float("nan"))
    mkt_daily = (
        eod.groupby("trade_dt", as_index=False)["ret"]
        .mean()
        .rename(columns={"trade_dt": "date", "ret": "mkt_ret"})
    )

    cal_df = pd.DataFrame({"date": cal_obs})
    cal_df = cal_df.merge(mkt_daily, on="date", how="left")

    # 最近 20 个交易日累计收益
    cal_df["mkt_cum_20"] = (
        (1.0 + cal_df["mkt_ret"])
        .rolling(window=20, min_periods=20)
        .apply(lambda x: x.prod() - 1.0, raw=True)
    )

    # ------------------ 构建日频面板 ------------------
    # 证券范围：观察日历内出现过的全部 A 股，按各自首末交易日期确定存续区间
    inst_bounds = (
        eod.groupby("s_info_windcode")["trade_dt"]
        .agg(first_trade="min", last_trade="max")
        .reset_index()
        .rename(columns={"s_info_windcode": "instrument"})
    )
    if inst_bounds.empty:
        return pd.DataFrame(columns=["date", "instrument", "factor"])

    panel = (
        inst_bounds.assign(_key=1)
        .merge(cal_df.assign(_key=1), on="_key", how="inner")
        .drop(columns="_key")
    )
    panel = panel[
        (panel["date"] >= panel["first_trade"]) & (panel["date"] <= panel["last_trade"])
    ].copy()
    panel = panel[["date", "instrument", "mkt_cum_20"]]

    # ------------------ 财务敞口对齐 ------------------
    if first_avail_max.empty or versions.empty:
        panel["exposure"] = float("nan")
    else:
        # 第一步：在每个观察日选择当时已披露的最新报告期
        panel_sorted = panel.sort_values(["date", "instrument"])
        events_sorted = first_avail_max.sort_values(["first_avail_date", "instrument"])
        panel = pd.merge_asof(
            panel_sorted,
            events_sorted,
            left_on="date",
            right_on="first_avail_date",
            by="instrument",
            direction="backward",
        )
        panel = panel.drop(columns=["first_avail_date"])

        # 第二步：对选定的报告期，取观察日当时可得的最新版本
        panel_sorted2 = panel.sort_values(
            ["date", "instrument", "report_period"], na_position="first"
        )
        versions_sorted = versions.sort_values(
            ["avail_date", "instrument", "report_period"], na_position="first"
        )
        panel = pd.merge_asof(
            panel_sorted2,
            versions_sorted,
            left_on="date",
            right_on="avail_date",
            by=["instrument", "report_period"],
            direction="backward",
        )
        panel = panel.drop(columns=["avail_date"])
        panel = panel.rename(columns={"row_ratio": "exposure"})

    # ------------------ 计算因子 ------------------
    panel["factor"] = panel["exposure"] * panel["mkt_cum_20"]
    panel["factor"] = pd.to_numeric(panel["factor"], errors="coerce")
    panel["factor"] = panel["factor"].replace(
        [float("inf"), -float("inf")], float("nan")
    )

    out = panel[["date", "instrument", "factor"]].copy()
    out = out.sort_values(["date", "instrument"]).reset_index(drop=True)
    out = out[out["date"] >= pd.Timestamp("2020-01-01")].copy()

    return out
