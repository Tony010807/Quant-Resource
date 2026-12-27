# 逻辑构造；使用配套 Wind SQL 的输出。
# 假设/待确认：市场成交额为全A日成交金额合计，60日均值为滚动窗口。
# 假设/待确认：经纪收入占比使用最新披露值；佣金率变化、成交量与收入非线性未建模。
# 假设/待确认：非券商或经纪收入缺失的股票保留缺失。

import pandas as pd


def compute_BrokerageRevenueTurnoverElasticity(df):
    """
    计算 BrokerageRevenueTurnoverElasticity 因子。

    因子公式：
        (BROKERAGE_FEE / OPERATING_REVENUE)
        * (MARKET_TURNOVER / MEAN(MARKET_TURNOVER, 60))

    其中：
    - BROKERAGE_FEE：最新已披露报告期经纪业务净收入，按公告日可得版本对齐；
    - OPERATING_REVENUE：同一报告期营业收入；
    - MARKET_TURNOVER：全市场 A 股日成交金额合计；
    - 市场成交额使用当日及过去 59 个交易日滚动均值，min_periods=60；
    - 仅输出 2020-01-01 起的 A 股交易日。

    参数
    ----
    df : dict
        键为 Wind 原始表名，值为对应原始记录 DataFrame。

    返回
    ----
    pandas.DataFrame
        恰好包含 date、instrument、factor 三列，每个交易日和证券最多一行。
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
            "oper_rev",
        ],
        "AShareEODPrices": ["s_info_windcode", "trade_dt", "s_dq_amount"],
        "AShareCalendar": ["trade_days"],
    }

    # 检查输入表和列是否齐备
    for table, cols in required_columns.items():
        if table not in df:
            raise ValueError(f"缺少输入表: {table}")
        missing = [c for c in cols if c not in df[table].columns]
        if missing:
            raise ValueError(f"输入表 {table} 缺少列: {missing}")

    start_date = pd.Timestamp("2020-01-01")
    out_cols = ["date", "instrument", "factor"]
    empty_out = pd.DataFrame(columns=out_cols)

    # 使用 AShareCalendar.trade_days 建立 2020-01-01 起的日频观察序列
    cal = df["AShareCalendar"][["trade_days"]].copy()
    cal["trade_days"] = pd.to_datetime(cal["trade_days"], errors="coerce").dt.normalize()
    cal = cal.dropna(subset=["trade_days"])
    obs_days = cal["trade_days"].drop_duplicates().sort_values()
    obs_days = obs_days[obs_days >= start_date].reset_index(drop=True)
    if obs_days.empty:
        return empty_out

    # 日行情：用于确定当日可得证券范围并汇总全市场成交额
    eod = df["AShareEODPrices"][["s_info_windcode", "trade_dt", "s_dq_amount"]].copy()
    eod["trade_dt"] = pd.to_datetime(eod["trade_dt"], errors="coerce").dt.normalize()
    eod["s_dq_amount"] = pd.to_numeric(eod["s_dq_amount"], errors="coerce")
    eod = eod.dropna(subset=["trade_dt", "s_info_windcode"])
    eod = eod[eod["trade_dt"] >= start_date]
    eod = eod[eod["trade_dt"].isin(obs_days)]
    if eod.empty:
        return empty_out

    eod["instrument"] = eod["s_info_windcode"].astype(str)

    # 全市场日成交金额合计
    market = (
        eod.groupby("trade_dt", as_index=False)["s_dq_amount"]
        .sum(min_count=1)
        .rename(columns={"trade_dt": "date", "s_dq_amount": "MARKET_TURNOVER"})
    )
    market_daily = pd.DataFrame({"date": obs_days})
    market_daily = market_daily.merge(market, on="date", how="left")
    market_daily = market_daily.sort_values("date").reset_index(drop=True)

    # 市场活跃度：当日成交额 / 过去 60 个交易日滚动均值
    market_daily["MARKET_MEAN_60"] = (
        market_daily["MARKET_TURNOVER"].rolling(window=60, min_periods=60).mean()
    )
    mean_safe = market_daily["MARKET_MEAN_60"].where(market_daily["MARKET_MEAN_60"] != 0)
    market_daily["market_ratio"] = market_daily["MARKET_TURNOVER"].div(mean_safe)
    market_daily["market_ratio"] = market_daily["market_ratio"].where(
        market_daily["market_ratio"].abs() != float("inf"), float("nan")
    )
    market_daily = market_daily[["date", "market_ratio"]]

    # 日频股票面板：以当日 EOD 中出现的 A 股为当时可得证券范围
    panel = (
        eod[["trade_dt", "instrument"]]
        .drop_duplicates()
        .rename(columns={"trade_dt": "date"})
        .sort_values(["date", "instrument"])
        .reset_index(drop=True)
    )
    if panel.empty:
        return empty_out

    # 财务数据清洗与派生
    inc = df["AShareIncome"][required_columns["AShareIncome"]].copy()
    inc["report_period"] = pd.to_datetime(inc["report_period"], errors="coerce").dt.normalize()
    inc["actual_ann_dt"] = pd.to_datetime(inc["actual_ann_dt"], errors="coerce").dt.normalize()
    inc["opdate"] = pd.to_datetime(inc["opdate"], errors="coerce")
    inc["BROKERAGE_FEE"] = pd.to_numeric(
        inc["net_inc_sec_trading_brok_bus"], errors="coerce"
    )
    inc["OPERATING_REVENUE"] = pd.to_numeric(inc["oper_rev"], errors="coerce")

    inc = inc.dropna(subset=["s_info_windcode", "report_period", "actual_ann_dt"])
    inc["instrument"] = inc["s_info_windcode"].astype(str)

    # 保留可能进入输出面板的证券；同时保留 2020 年前公告，用于 2020 年初按公告日对齐
    inc = inc[inc["instrument"].isin(panel["instrument"].unique())]

    if inc.empty:
        out = panel.merge(market_daily, on="date", how="left")
        out["factor"] = float("nan")
        return (
            out[out_cols]
            .drop_duplicates(["date", "instrument"])
            .sort_values(["date", "instrument"])
            .reset_index(drop=True)
        )

    # 经纪业务净收入 / 营业收入，分母为零时保留 NaN
    rev = inc["OPERATING_REVENUE"]
    inc["brokerage_ratio"] = inc["BROKERAGE_FEE"].div(rev.where(rev != 0))
    inc["brokerage_ratio"] = inc["brokerage_ratio"].where(
        inc["brokerage_ratio"].abs() != float("inf"), float("nan")
    )

    # 同一 (instrument, report_period, actual_ann_dt) 可能存在多个 statement_type。
    # 按最新 opdate 跨 statement_type 取一条记录，避免混用合并报表与母公司报表。
    inc = inc.reset_index(drop=True)
    inc["_orig_order"] = inc.index
    inc_sorted = inc.sort_values(
        ["instrument", "report_period", "actual_ann_dt", "opdate", "_orig_order"],
        na_position="first",
    )
    inc_dedup = inc_sorted.drop_duplicates(
        ["instrument", "report_period", "actual_ann_dt"], keep="last"
    )

    fin_versions = inc_dedup[
        ["instrument", "report_period", "actual_ann_dt", "brokerage_ratio"]
    ].copy()

    # 每个公告日可得的最高报告期
    ann_rep = (
        fin_versions[["instrument", "actual_ann_dt", "report_period"]]
        .drop_duplicates()
        .groupby(["instrument", "actual_ann_dt"], as_index=False)["report_period"]
        .max()
    )
    ann_rep = ann_rep.sort_values(["instrument", "actual_ann_dt"]).reset_index(drop=True)
    ann_rep["target_report_period"] = ann_rep.groupby("instrument")[
        "report_period"
    ].cummax()

    ann_rep_asof = (
        ann_rep[["actual_ann_dt", "instrument", "target_report_period"]]
        .sort_values(["actual_ann_dt", "instrument"])
        .reset_index(drop=True)
    )

    # 先对齐观察日当时可得的最新报告期
    panel_target = panel.sort_values(["date", "instrument"]).reset_index(drop=True)
    panel_target = pd.merge_asof(
        panel_target,
        ann_rep_asof,
        left_on="date",
        right_on="actual_ann_dt",
        by="instrument",
        direction="backward",
    )
    panel_target = panel_target.drop(columns=["actual_ann_dt"]).rename(
        columns={"target_report_period": "report_period"}
    )

    # 同一报告期取观察日当时最新公告版本
    versions_asof = (
        fin_versions[["actual_ann_dt", "instrument", "report_period", "brokerage_ratio"]]
        .sort_values(["actual_ann_dt", "instrument", "report_period"])
        .reset_index(drop=True)
    )

    valid_mask = panel_target["report_period"].notna()
    left_valid = (
        panel_target[valid_mask]
        .sort_values(["date", "instrument", "report_period"])
        .reset_index(drop=True)
    )
    left_missing = panel_target[~valid_mask].copy()
    left_missing["brokerage_ratio"] = float("nan")

    if left_valid.empty:
        panel_merged = left_missing
    else:
        merged_valid = pd.merge_asof(
            left_valid,
            versions_asof,
            left_on="date",
            right_on="actual_ann_dt",
            by=["instrument", "report_period"],
            direction="backward",
        )
        merged_valid = merged_valid.drop(columns=["actual_ann_dt"])
        panel_merged = pd.concat(
            [
                merged_valid[["date", "instrument", "report_period", "brokerage_ratio"]],
                left_missing[["date", "instrument", "report_period", "brokerage_ratio"]],
            ],
            ignore_index=True,
        )

    # 合并市场活跃度并计算最终因子
    out = panel_merged.merge(market_daily, on="date", how="left")
    out["factor"] = out["brokerage_ratio"] * out["market_ratio"]
    out["factor"] = out["factor"].where(
        out["factor"].abs() != float("inf"), float("nan")
    )

    out = out[out_cols]
    out = (
        out.drop_duplicates(["date", "instrument"])
        .sort_values(["date", "instrument"])
        .reset_index(drop=True)
    )
    return out
