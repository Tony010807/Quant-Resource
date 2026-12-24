# 逻辑构造；使用配套 Wind SQL 的输出。
# 假设/待确认：原文涉及银行资本充足率，但该字段跨行业不可得，本因子不将其作为硬条件，保留高成长与低PB的核心机制。
# 假设/待确认：净利润同比使用归母净利润口径，按公告时点可得版本对齐，不使用未来修正值。
# 假设/待确认：PB_LF为日频估值字段，负净资产或缺失股票不参与比较。
# 假设/待确认：未使用行业、指数成分或固定银行清单作为筛选条件。

import pandas as pd


def compute_HighGrowthLowPB(df):
    """
    计算 HighGrowthLowPB 因子。

    因子公式：
        RANK_PCT(NET_PROFIT_YOY) * (1 - RANK_PCT(PB_LF))

    其中：
    - NET_PROFIT_YOY 为观察日已公告的最新报告期归母净利润同比增长率；
    - PB_LF 为观察日日频市净率 LF；
    - RANK_PCT 为每个交易日内对全部有效股票做升序横截面百分位排名，
      并列取平均秩，有效样本少于 5 只时返回缺失。

    返回列：date、instrument、factor。
    """
    # 显式声明所需表与字段，并检查输入是否齐备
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
            "s_fa_yoynetprofit",
        ],
        "AShareCalendar": ["trade_days"],
    }

    if not isinstance(df, dict):
        raise ValueError("df 必须是字典，键为表名，值为 DataFrame。")

    for table, cols in required_columns.items():
        if table not in df:
            raise ValueError(f"缺少输入表：{table}")
        if not isinstance(df[table], pd.DataFrame):
            raise ValueError(f"输入表 {table} 必须是 DataFrame。")
        missing_cols = [c for c in cols if c not in df[table].columns]
        if missing_cols:
            raise ValueError(f"输入表 {table} 缺少字段：{missing_cols}")

    # 使用独立副本，保持传入数据不变
    eod = df["AShareEODDerivativeIndicator"].copy()
    fin = df["AShareFinancialIndicator"].copy()
    cal = df["AShareCalendar"].copy()

    # 交易日历：仅保留 2020-01-01 起的 A 股交易日
    cal["trade_days"] = pd.to_datetime(cal["trade_days"], errors="coerce").dt.normalize()
    trade_dates = (
        cal["trade_days"]
        .dropna()
        .drop_duplicates()
        .sort_values()
    )
    trade_dates = trade_dates[trade_dates >= pd.Timestamp("2020-01-01")]

    empty_result = pd.DataFrame(columns=["date", "instrument", "factor"])
    if trade_dates.empty:
        return empty_result

    max_trade_date = trade_dates.max()

    # 日频估值数据：PB_LF
    eod["instrument"] = eod["s_info_windcode"].astype(str)
    eod["date"] = pd.to_datetime(eod["trade_dt"], errors="coerce").dt.normalize()
    eod["pb_raw"] = pd.to_numeric(eod["s_val_pb_new"], errors="coerce")

    # 非有限值转为缺失
    eod["pb_raw"] = eod["pb_raw"].where(
        eod["pb_raw"].notna()
        & (eod["pb_raw"] != float("inf"))
        & (eod["pb_raw"] != float("-inf"))
    )

    eod = eod.dropna(subset=["date", "instrument"])
    eod = eod[eod["instrument"] != ""].copy()
    eod = eod[eod["date"] >= pd.Timestamp("2020-01-01")].copy()

    if eod.empty:
        return empty_result

    # 证券范围：2020-01-01 起在日频估值表中出现过的 A 股证券
    instruments = sorted(eod["instrument"].unique())
    if not instruments:
        return empty_result

    # 同一证券同一交易日去重，保留排序后的最后一条
    eod = (
        eod.sort_values(["instrument", "date"])
        .drop_duplicates(subset=["instrument", "date"], keep="last")
        .copy()
    )

    # 负净资产或缺失股票不参与比较：PB <= 0 视为缺失
    eod["PB_LF"] = eod["pb_raw"].where(eod["pb_raw"] > 0)
    eod_pb = eod[["instrument", "date", "PB_LF"]].copy()

    # 构建日频观察面板：交易日 × 证券
    panel = pd.MultiIndex.from_product(
        [trade_dates, instruments], names=["date", "instrument"]
    ).to_frame(index=False)
    panel = panel.merge(eod_pb, on=["date", "instrument"], how="left")

    # 财务数据：归母净利润同比增长率
    fin["instrument"] = fin["s_info_windcode"].astype(str)
    fin["report_period"] = pd.to_datetime(
        fin["report_period"], errors="coerce"
    ).dt.normalize()
    fin["ann_dt"] = pd.to_datetime(fin["ann_dt"], errors="coerce").dt.normalize()
    fin["NET_PROFIT_YOY_raw"] = pd.to_numeric(
        fin["s_fa_yoynetprofit"], errors="coerce"
    )

    # 非有限值转为缺失
    fin["NET_PROFIT_YOY_raw"] = fin["NET_PROFIT_YOY_raw"].where(
        fin["NET_PROFIT_YOY_raw"].notna()
        & (fin["NET_PROFIT_YOY_raw"] != float("inf"))
        & (fin["NET_PROFIT_YOY_raw"] != float("-inf"))
    )

    fin = fin.dropna(subset=["instrument", "report_period", "ann_dt"])
    fin = fin[fin["instrument"] != ""].copy()

    # 按 period 要求：2020-01-01 前不读取财务公告
    fin = fin[fin["ann_dt"] >= pd.Timestamp("2020-01-01")].copy()
    fin = fin[fin["ann_dt"] <= max_trade_date].copy()

    if fin.empty:
        panel["NET_PROFIT_YOY"] = float("nan")
    else:
        # 同一证券、同一报告期、同一公告日去重
        fin = (
            fin.sort_values(["instrument", "report_period", "ann_dt"])
            .drop_duplicates(
                subset=["instrument", "report_period", "ann_dt"], keep="last"
            )
            .copy()
        )

        # 按证券分组，报告期降序、公告日降序：
        # 对任意观察日，选择已公告事件中报告期最大者；
        # 同一报告期选择观察日之前最新公告版本。
        fin = fin.sort_values(
            ["instrument", "report_period", "ann_dt"],
            ascending=[True, False, False],
        ).copy()

        # 前面事件（更高报告期或同报告期更晚公告）的最小公告日
        fin["prev_min_ann_dt"] = fin.groupby("instrument")["ann_dt"].transform(
            lambda s: s.shift().cummin()
        )

        # 每个事件成为“当前最新可得版本”的生效区间
        fin["eff_start"] = fin["ann_dt"]
        fin["eff_end"] = (
            fin["prev_min_ann_dt"] - pd.Timedelta(days=1)
        ).fillna(pd.Timestamp.max)

        fin_intervals = fin[
            fin["eff_start"] <= fin["eff_end"]
        ][["instrument", "eff_start", "eff_end", "NET_PROFIT_YOY_raw"]].copy()

        if fin_intervals.empty:
            panel["NET_PROFIT_YOY"] = float("nan")
        else:
            # merge_asof 前双方按时间键、证券键全局升序排列
            panel_sorted = panel.sort_values(["date", "instrument"]).copy()
            fin_intervals = fin_intervals.sort_values(
                ["eff_start", "instrument"]
            ).copy()

            panel_sorted = pd.merge_asof(
                panel_sorted,
                fin_intervals,
                left_on="date",
                right_on="eff_start",
                by="instrument",
                direction="backward",
            )

            # 仅当观察日落在该事件生效区间内时，才使用该版本
            panel_sorted["NET_PROFIT_YOY"] = panel_sorted[
                "NET_PROFIT_YOY_raw"
            ].where(
                panel_sorted["date"] <= panel_sorted["eff_end"],
                other=float("nan"),
            )

            panel = panel_sorted.drop(
                columns=["eff_start", "eff_end", "NET_PROFIT_YOY_raw"]
            )

    # 横截面百分位排名：每个交易日分别对 NET_PROFIT_YOY 和 PB_LF 排名
    panel["count_yoy"] = panel.groupby("date")["NET_PROFIT_YOY"].transform("count")
    panel["rank_yoy"] = panel.groupby("date")["NET_PROFIT_YOY"].rank(
        pct=True, method="average"
    )
    panel.loc[panel["count_yoy"] < 5, "rank_yoy"] = float("nan")

    panel["count_pb"] = panel.groupby("date")["PB_LF"].transform("count")
    panel["rank_pb"] = panel.groupby("date")["PB_LF"].rank(
        pct=True, method="average"
    )
    panel.loc[panel["count_pb"] < 5, "rank_pb"] = float("nan")

    # 因子公式：高成长排名 × 低 PB 排名反向值
    panel["factor"] = panel["rank_yoy"] * (1.0 - panel["rank_pb"])

    # 非有限值转为 NaN
    panel["factor"] = panel["factor"].where(
        panel["factor"].notna()
        & (panel["factor"] != float("inf"))
        & (panel["factor"] != float("-inf"))
    )

    result = panel[["date", "instrument", "factor"]].copy()
    result = result.sort_values(["date", "instrument"]).reset_index(drop=True)

    return result
