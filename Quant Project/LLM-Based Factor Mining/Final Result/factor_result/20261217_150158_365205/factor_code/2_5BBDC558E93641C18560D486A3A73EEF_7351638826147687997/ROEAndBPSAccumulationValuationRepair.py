# 逻辑构造；使用配套 Wind SQL 的输出。
# 假设/待确认：PB取自日频估值表或由收盘价/每股净资产计算；ROE与BPS使用观察日已披露的最新报告期。
# 假设/待确认：上年同期BPS和ROE使用独立输入并由上游按当时可得版本提供，不用最新修正值回填。
# 假设/待确认：未披露或窗口不足记为缺失；未考虑分红、增发对BPS的即时影响。
# 假设/待确认：ROE变化与BPS增长率简单相加作为研究约定，用于刻画净资产积累与盈利改善的联合速度。

import pandas as pd

def compute_ROEAndBPSAccumulationValuationRepair(df):
    """
    计算 ROEAndBPSAccumulationValuationRepair 因子。

    因子口径：
        ((ROE_TTM - ROE_TTM_YOY) / 100 + (BPS_CURRENT / BPS_YOY_BASE - 1)) / PB

    - ROE、BPS 取自 Wind 财务指标表，按公告日 ann_dt 判断观察日当时可得的版本。
    - 当前报告期为观察日已披露的最新报告期；上年同期为同一报告期上一年度对应报告期。
    - 当前期与上年同期均需在观察日已可得；否则保留 NaN。
    - PB 取自日频估值表 s_val_pb_new。
    - 输出仅保留 2020-01-01 起的交易日，每个交易日和证券最多一行。
    """
    required_columns = {
        "AShareEODDerivativeIndicator": [
            "s_info_windcode",
            "trade_dt",
            "s_val_pb_new",
        ],
        "AShareFinancialIndicator": [
            "s_info_windcode",
            "report_period",
            "ann_dt",
            "opdate",
            "s_fa_roe",
            "s_fa_bps",
        ],
        "AShareCalendar": ["trade_days"],
    }

    # 检查输入表和字段是否齐备，不改变传入数据。
    for table, cols in required_columns.items():
        if table not in df:
            raise KeyError(f"缺少输入表: {table}")
        missing_cols = [c for c in cols if c not in df[table].columns]
        if missing_cols:
            raise KeyError(f"输入表 {table} 缺少字段: {missing_cols}")

    eod = df["AShareEODDerivativeIndicator"].copy()
    fin = df["AShareFinancialIndicator"].copy()
    cal = df["AShareCalendar"].copy()

    start_date = pd.Timestamp("2020-01-01")

    # 交易日历：严格使用 AShareCalendar.trade_days。
    cal["date"] = pd.to_datetime(cal["trade_days"], errors="coerce").dt.normalize()
    trade_days = cal["date"].dropna().drop_duplicates().sort_values()
    trade_days = trade_days[trade_days >= start_date]
    if trade_days.empty:
        return pd.DataFrame(columns=["date", "instrument", "factor"])

    max_trade = trade_days.max()

    # 日频估值表：个股 PB。
    eod["instrument"] = eod["s_info_windcode"].astype("string").str.strip()
    eod["date"] = pd.to_datetime(eod["trade_dt"], errors="coerce").dt.normalize()
    eod["PB"] = pd.to_numeric(eod["s_val_pb_new"], errors="coerce")
    eod = eod.dropna(subset=["instrument", "date"]).copy()
    eod = eod[eod["date"] <= max_trade].copy()
    if eod.empty:
        return pd.DataFrame(columns=["date", "instrument", "factor"])

    # 日频表按证券和日期应唯一；若重复，保留排序后的最后一条。
    eod = (
        eod.sort_values(["date", "instrument"], na_position="first")
        .drop_duplicates(["date", "instrument"], keep="last")
        .reset_index(drop=True)
    )

    # 对每只证券确定首末 PB 观察区间，在该区间内保留所有交易日；
    # 区间内缺失 PB 的交易日保留 NaN，不回填未来数据。
    ranges = eod.groupby("instrument", as_index=False).agg(
        first_date=("date", "min"),
        last_date=("date", "max"),
    )
    ranges = ranges[ranges["last_date"] >= start_date].copy()
    ranges["range_start"] = ranges["first_date"].clip(lower=start_date)
    ranges["range_end"] = ranges["last_date"]
    ranges = ranges[ranges["range_start"] <= ranges["range_end"]].copy()
    if ranges.empty:
        return pd.DataFrame(columns=["date", "instrument", "factor"])

    cal_df = trade_days.reset_index(drop=True).rename("date").to_frame()
    panel = ranges[["instrument", "range_start", "range_end"]].merge(
        cal_df, how="cross"
    )
    panel = panel[
        (panel["date"] >= panel["range_start"])
        & (panel["date"] <= panel["range_end"])
    ][["date", "instrument"]].copy()

    panel = panel.merge(
        eod[["date", "instrument", "PB"]],
        on=["date", "instrument"],
        how="left",
    )
    panel = panel.sort_values(["date", "instrument"]).reset_index(drop=True)

    # 财务指标：按公告日判断观察日当时可得的版本。
    fin["instrument"] = fin["s_info_windcode"].astype("string").str.strip()
    fin["report_period"] = pd.to_datetime(
        fin["report_period"], errors="coerce"
    ).dt.normalize()
    fin["ann_dt"] = pd.to_datetime(fin["ann_dt"], errors="coerce").dt.normalize()
    fin["roe"] = pd.to_numeric(fin["s_fa_roe"], errors="coerce")
    fin["bps"] = pd.to_numeric(fin["s_fa_bps"], errors="coerce")
    fin["opdate_dt"] = pd.to_datetime(fin["opdate"], errors="coerce").dt.normalize()

    fin = fin.dropna(subset=["instrument", "report_period", "ann_dt"]).copy()
    fin = fin[fin["ann_dt"] <= max_trade].copy()

    # 同一证券、报告期、公告日视为同一版本的重复记录。
    # opdate 仅作为同日重复记录的稳定排序辅助，不用来决定公告可得时点。
    fin = fin.sort_values(
        ["instrument", "report_period", "ann_dt", "opdate_dt"],
        na_position="first",
    )
    fin = fin.drop_duplicates(
        ["instrument", "report_period", "ann_dt"], keep="last"
    ).reset_index(drop=True)

    fin_clean = fin[["instrument", "report_period", "ann_dt", "roe", "bps"]].copy()

    if fin_clean.empty:
        panel["factor"] = float("nan")
        out = panel.loc[panel["date"] >= start_date, ["date", "instrument", "factor"]]
        out = out.sort_values(["date", "instrument"]).reset_index(drop=True)
        return out

    # 计算观察日已披露的最新报告期。
    # 按证券、公告日排序后取报告期的累计最大值，确保旧报告期的后续修订
    # 不会把当前报告期错误回退到更早报告期。
    fin_sorted = fin_clean.sort_values(
        ["instrument", "ann_dt", "report_period"]
    ).copy()
    fin_sorted["_rp_int"] = fin_sorted["report_period"].astype("int64")
    fin_sorted["_cum_rp_int"] = fin_sorted.groupby(
        "instrument", sort=False
    )["_rp_int"].cummax()
    fin_sorted["current_report_period"] = pd.to_datetime(
        fin_sorted["_cum_rp_int"], unit="ns"
    )

    events = (
        fin_sorted.drop_duplicates(["instrument", "ann_dt"], keep="last")
        [["instrument", "ann_dt", "current_report_period"]]
        .rename(columns={"ann_dt": "ann_dt_event"})
        .sort_values(["ann_dt_event", "instrument"])
        .reset_index(drop=True)
    )

    # 将最新已披露报告期按公告日对齐到日频观察序列。
    panel = pd.merge_asof(
        panel.sort_values(["date", "instrument"]),
        events,
        left_on="date",
        right_on="ann_dt_event",
        by="instrument",
        direction="backward",
        allow_exact_matches=True,
    )
    panel = panel.drop(columns=["ann_dt_event"], errors="ignore")

    # 取当前最新报告期在观察日已可得的最新版本 ROE、BPS。
    fin_current = (
        fin_clean[["instrument", "report_period", "ann_dt", "roe", "bps"]]
        .rename(
            columns={
                "report_period": "current_report_period",
                "ann_dt": "ann_dt_cur",
                "roe": "roe_cur",
                "bps": "bps_cur",
            }
        )
        .sort_values(["ann_dt_cur", "instrument", "current_report_period"])
    )

    panel = pd.merge_asof(
        panel.sort_values(["date", "instrument", "current_report_period"]),
        fin_current,
        left_on="date",
        right_on="ann_dt_cur",
        by=["instrument", "current_report_period"],
        direction="backward",
        allow_exact_matches=True,
    )

    # 上年同期报告期：当前报告期减去一年；再取该报告期观察日已可得的最新版本。
    panel["prior_report_period"] = (
        panel["current_report_period"] - pd.DateOffset(years=1)
    )

    fin_prior = (
        fin_clean[["instrument", "report_period", "ann_dt", "roe", "bps"]]
        .rename(
            columns={
                "report_period": "prior_report_period",
                "ann_dt": "ann_dt_prior",
                "roe": "roe_prior",
                "bps": "bps_prior",
            }
        )
        .sort_values(["ann_dt_prior", "instrument", "prior_report_period"])
    )

    panel = pd.merge_asof(
        panel.sort_values(["date", "instrument", "prior_report_period"]),
        fin_prior,
        left_on="date",
        right_on="ann_dt_prior",
        by=["instrument", "prior_report_period"],
        direction="backward",
        allow_exact_matches=True,
    )

    roe_cur = pd.to_numeric(panel["roe_cur"], errors="coerce")
    roe_prior = pd.to_numeric(panel["roe_prior"], errors="coerce")
    bps_cur = pd.to_numeric(panel["bps_cur"], errors="coerce")
    bps_prior = pd.to_numeric(panel["bps_prior"], errors="coerce")
    pb = pd.to_numeric(panel["PB"], errors="coerce")

    roe_term = (roe_cur - roe_prior) / 100.0

    bps_growth = bps_cur / bps_prior - 1.0
    bps_growth = bps_growth.where(
        bps_prior.notna() & (bps_prior != 0), other=float("nan")
    )

    factor = (roe_term + bps_growth) / pb
    factor = factor.where(pb.notna() & (pb != 0), other=float("nan"))
    factor = pd.to_numeric(factor, errors="coerce")
    factor = factor.replace([float("inf"), float("-inf")], float("nan"))

    panel["factor"] = factor

    out = panel.loc[
        panel["date"] >= start_date, ["date", "instrument", "factor"]
    ].copy()
    out = out.sort_values(["date", "instrument"]).reset_index(drop=True)

    return out
