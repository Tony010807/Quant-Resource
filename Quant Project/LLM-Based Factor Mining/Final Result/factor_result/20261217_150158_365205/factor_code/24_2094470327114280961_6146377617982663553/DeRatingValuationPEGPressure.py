# 逻辑构造；使用配套 Wind SQL 的输出。
# 假设/待确认：用PEG刻画高估值/长久期资产在杀估值环境中的脆弱性，是原文未给出的研究约定。
# 假设/待确认：仅对正增长公司计算PEG，负增长或亏损公司保留缺失，避免扭曲排名。
# 假设/待确认：市场级隐含杀估值没有直接日频观测，因子通过个股估值与盈利增长截面暴露实现。

import pandas as pd


def compute_DeRatingValuationPEGPressure(df):
    """
    计算 DeRatingValuationPEGPressure 因子。

    公式：-RANK(PE_RATIO / EARNINGS_GROWTH_YOY)
    - PE_RATIO 为个股日频市盈率，PE_RATIO > 0 时有效；
    - EARNINGS_GROWTH_YOY 为观察日已公告的最新报告期净利润同比增长率，
      以小数表示，EARNINGS_GROWTH_YOY > 0 时有效；
    - RANK 为每个交易日横截面百分位排名，采用平均名次并列处理，取值 0 到 1；
    - 无效或缺失输入不参与当日排名，输出为 NaN。
    """
    required_columns = {
        "AShareEODDerivativeIndicator": ["s_info_windcode", "trade_dt", "s_val_pe"],
        "AShareFinancialIndicator": [
            "s_info_windcode",
            "report_period",
            "ann_dt",
            "opdate",
            "s_fa_yoynetprofit",
        ],
        "AShareCalendar": ["trade_days"],
    }

    for table, cols in required_columns.items():
        if table not in df:
            raise ValueError(f"缺少表: {table}")
        missing = [c for c in cols if c not in df[table].columns]
        if missing:
            raise ValueError(f"表 {table} 缺少列: {missing}")

    # 日频估值数据
    pe = df["AShareEODDerivativeIndicator"].copy()
    pe = pe.rename(
        columns={
            "s_info_windcode": "instrument",
            "trade_dt": "date",
            "s_val_pe": "pe",
        }
    )
    pe = pe.dropna(subset=["instrument", "date"]).copy()
    pe["date"] = pd.to_datetime(pe["date"], errors="coerce").dt.normalize()
    pe["instrument"] = pe["instrument"].astype(str)
    pe["pe"] = pd.to_numeric(pe["pe"], errors="coerce")
    pe = pe.dropna(subset=["instrument", "date"]).copy()
    pe["pe"] = pe["pe"].replace([float("inf"), float("-inf")], float("nan"))
    pe["pe"] = pe["pe"].where(pe["pe"] > 0, float("nan"))
    pe = pe.sort_values(
        ["date", "instrument", "pe"], na_position="first"
    ).drop_duplicates(["date", "instrument"], keep="last")

    if pe.empty:
        return pd.DataFrame(columns=["date", "instrument", "factor"])

    instruments = pe["instrument"].dropna().unique()
    if len(instruments) == 0:
        return pd.DataFrame(columns=["date", "instrument", "factor"])

    # 以估值数据的实际首末日期界定观察范围，不额外截断
    min_date = pe["date"].min()
    max_date = pe["date"].max()

    # 交易日历
    cal = df["AShareCalendar"].copy()
    cal = cal.rename(columns={"trade_days": "date"})
    cal["date"] = pd.to_datetime(cal["date"], errors="coerce").dt.normalize()
    cal = cal.dropna(subset=["date"]).drop_duplicates(subset=["date"])
    cal = cal[(cal["date"] >= min_date) & (cal["date"] <= max_date)]
    cal = cal.sort_values("date")
    dates = cal["date"].unique()

    if len(dates) == 0:
        return pd.DataFrame(columns=["date", "instrument", "factor"])

    # 全证券 × 交易日面板
    panel = pd.MultiIndex.from_product(
        [dates, instruments], names=["date", "instrument"]
    ).to_frame(index=False)
    panel = panel.merge(
        pe[["date", "instrument", "pe"]],
        on=["date", "instrument"],
        how="left",
        sort=False,
    )

    # 财务指标：按公告时点选择观察日当时可得的最新报告期及其版本
    fin = df["AShareFinancialIndicator"].copy()
    fin = fin.rename(
        columns={
            "s_info_windcode": "instrument",
            "report_period": "report_period",
            "ann_dt": "ann_dt",
            "s_fa_yoynetprofit": "growth_raw",
        }
    )
    fin = fin.dropna(subset=["instrument", "ann_dt", "report_period"]).copy()
    fin["instrument"] = fin["instrument"].astype(str)
    fin["ann_dt"] = pd.to_datetime(fin["ann_dt"], errors="coerce").dt.normalize()
    fin["report_period"] = pd.to_datetime(
        fin["report_period"], errors="coerce"
    ).dt.normalize()
    # Wind 净利润同比增长率以百分比数值存储，转换为小数口径
    fin["growth"] = pd.to_numeric(fin["growth_raw"], errors="coerce") / 100.0
    fin["growth"] = fin["growth"].replace(
        [float("inf"), float("-inf")], float("nan")
    )
    fin = fin.dropna(subset=["instrument", "ann_dt", "report_period"]).copy()
    fin = fin[fin["instrument"].isin(instruments)].copy()

    if fin.empty:
        panel["growth"] = float("nan")
        panel_sorted = panel
    else:
        # 每个证券、报告期的最早可得公告日
        period_first = fin.groupby(
            ["instrument", "report_period"], as_index=False
        )["ann_dt"].min()
        period_first = period_first.sort_values(
            ["instrument", "ann_dt", "report_period"]
        ).reset_index(drop=True)
        period_first["max_report_period"] = period_first.groupby("instrument")[
            "report_period"
        ].cummax()

        # 每个公告日当时可得的最新报告期
        period_avail = period_first.groupby(
            ["instrument", "ann_dt"], as_index=False
        )["max_report_period"].max()
        period_avail = period_avail.sort_values(
            ["ann_dt", "instrument"]
        ).reset_index(drop=True)

        panel_sorted = panel.sort_values(["date", "instrument"]).reset_index(
            drop=True
        )
        panel_sorted = pd.merge_asof(
            panel_sorted,
            period_avail,
            left_on="date",
            right_on="ann_dt",
            by="instrument",
            direction="backward",
        )
        panel_sorted = panel_sorted.drop(columns=["ann_dt"], errors="ignore")

        # 对选定的最新报告期，按观察日取当时已公告的最新版本
        left = panel_sorted.rename(columns={"max_report_period": "report_period"})
        left = left.sort_values(
            ["date", "instrument", "report_period"]
        ).reset_index(drop=True)
        left_valid = left.dropna(subset=["report_period"]).copy()

        fin_sorted = fin.sort_values(
            ["ann_dt", "instrument", "report_period", "growth"]
        ).reset_index(drop=True)
        fin_sorted = fin_sorted.drop_duplicates(
            ["ann_dt", "instrument", "report_period"], keep="last"
        )

        if left_valid.empty:
            left["growth"] = float("nan")
            panel_sorted = left
        else:
            merged = pd.merge_asof(
                left_valid,
                fin_sorted[
                    ["ann_dt", "instrument", "report_period", "growth"]
                ],
                left_on="date",
                right_on="ann_dt",
                by=["instrument", "report_period"],
                direction="backward",
            )
            growth_map = merged[
                ["date", "instrument", "growth"]
            ].drop_duplicates(["date", "instrument"], keep="last")
            left = left.merge(
                growth_map,
                on=["date", "instrument"],
                how="left",
                sort=False,
            )
            panel_sorted = left

    # 构建 PEG：仅正 PE 与正增长参与
    valid = (panel_sorted["pe"] > 0) & (panel_sorted["growth"] > 0)
    panel_sorted["peg"] = float("nan")
    panel_sorted.loc[valid, "peg"] = (
        panel_sorted.loc[valid, "pe"]
        / panel_sorted.loc[valid, "growth"]
    )
    panel_sorted["peg"] = panel_sorted["peg"].replace(
        [float("inf"), float("-inf")], float("nan")
    )

    # 每日横截面百分位排名，并列取平均名次，再取反向排名
    panel_sorted["rank"] = panel_sorted.groupby("date", sort=False)["peg"].rank(
        method="average", pct=True
    )
    panel_sorted["factor"] = -panel_sorted["rank"]

    result = panel_sorted[["date", "instrument", "factor"]].sort_values(
        ["date", "instrument"]
    ).reset_index(drop=True)
    return result
