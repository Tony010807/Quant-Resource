# 逻辑构造；使用配套 Wind SQL 的输出。
# 假设/待确认：原文“位置较底部的溢价”未给出精确定义，采用当前复权收盘价/过去250个交易日最低复权收盘价-1作为研究约定。
# 假设/待确认：原文“机构配置比例较低”未给出字段，采用最新可得机构持股比例作为代理；披露存在滞后，按公告日实际可得版本对齐，不使用未来数据。
# 假设/待确认：原文“优质股票”没有明确可观测标准，本因子不额外设置优质筛选，只度量低价格位置溢价和低机构持股比例两个可观测条件；这是保守处理。
# 假设/待确认：原文机制针对房地产板块短期政策冲击；量化时按同一防御机制推广至具备所需数据的股票，属于研究约定，可能引入非地产样本，需在回测中验证。
# 假设/待确认：低溢价低配置只表示潜在卖压较小和相对防御性，不保证正收益；缺失值不填充，也不以案例公司或行业成分作为默认替代。

import pandas as pd


def compute_LowPositionLowCrowdingDefensiveness(df):
    """
    计算低位置低拥挤防御性因子。

    因子公式：
        RANK(-1 * (ADJ_CLOSE / TS_MIN(ADJ_CLOSE, 250) - 1))
        + RANK(-1 * INST_HOLD_RATIO)

    其中：
    - ADJ_CLOSE 为日频复权收盘价；
    - TS_MIN 为按证券分组、过去 250 个交易日（含观察日）的最小值，min_periods=120；
    - INST_HOLD_RATIO 为按公告日可得的最新机构持股比例；
    - RANK 为每个观察日横截面百分位排名，升序，method='average'，pct=True。

    返回：
        DataFrame，恰好包含 date、instrument、factor 三列。
    """
    required_columns = {
        "AShareEODPrices": ["s_info_windcode", "trade_dt", "s_dq_adjclose"],
        "AShareinstHolderDerData": [
            "s_info_windcode",
            "ann_date",
            "report_period",
            "s_holder_holdercategory",
            "s_holder_pct",
        ],
        "AShareCalendar": ["trade_days"],
    }

    for table, cols in required_columns.items():
        if table not in df:
            raise ValueError(f"缺少表: {table}")
        missing = [c for c in cols if c not in df[table].columns]
        if missing:
            raise ValueError(f"表 {table} 缺少列: {missing}")

    eod = df["AShareEODPrices"].copy()
    inst = df["AShareinstHolderDerData"].copy()
    cal = df["AShareCalendar"].copy()

    # 日行情日期与数值类型转换
    eod["trade_dt"] = pd.to_datetime(eod["trade_dt"], errors="coerce").dt.normalize()
    eod["s_dq_adjclose"] = pd.to_numeric(eod["s_dq_adjclose"], errors="coerce")
    eod = eod.dropna(subset=["s_info_windcode", "trade_dt"]).copy()
    eod["s_info_windcode"] = eod["s_info_windcode"].astype(str)
    eod = eod[eod["trade_dt"] >= pd.Timestamp("2020-01-01")]

    # 交易日历
    cal["trade_days"] = pd.to_datetime(cal["trade_days"], errors="coerce").dt.normalize()
    cal = cal.dropna(subset=["trade_days"])
    trade_days = cal["trade_days"].drop_duplicates().sort_values()
    trade_days = trade_days[trade_days >= pd.Timestamp("2020-01-01")]

    if eod.empty or trade_days.empty:
        return pd.DataFrame(columns=["date", "instrument", "factor"])

    end_date = eod["trade_dt"].max()
    trade_days = trade_days[trade_days <= end_date]
    if trade_days.empty:
        return pd.DataFrame(columns=["date", "instrument", "factor"])

    # 机构持股比例：按公告日可得的最新快照对齐
    inst["ann_date"] = pd.to_datetime(inst["ann_date"], errors="coerce").dt.normalize()
    inst["report_period"] = pd.to_datetime(
        inst["report_period"], errors="coerce"
    ).dt.normalize()
    # Wind 的 s_holder_pct 通常为百分数，按输入口径转为小数；
    # 后续仅做横截面排名，正数缩放不影响排名结果。
    inst["s_holder_pct"] = (
        pd.to_numeric(inst["s_holder_pct"], errors="coerce") / 100.0
    )
    inst = inst.dropna(
        subset=["s_info_windcode", "ann_date", "s_holder_pct"]
    ).copy()
    inst["s_info_windcode"] = inst["s_info_windcode"].astype(str)
    inst = inst[inst["ann_date"] >= pd.Timestamp("2020-01-01")]

    if inst.empty:
        inst_agg = pd.DataFrame(
            columns=["instrument", "avail_date", "INST_HOLD_RATIO"]
        )
    else:
        # 同一股票、同一公告日、同一报告期下，将各机构持股比例加总为总机构持股比例
        inst_agg = inst.groupby(
            ["s_info_windcode", "ann_date", "report_period"], as_index=False
        )["s_holder_pct"].sum()

        # 同一公告日若存在多个报告期，保留最新报告期
        inst_agg = inst_agg.sort_values(
            ["s_info_windcode", "ann_date", "report_period"], na_position="first"
        )
        inst_agg = inst_agg.drop_duplicates(
            subset=["s_info_windcode", "ann_date"], keep="last"
        )
        inst_agg = inst_agg.rename(
            columns={
                "s_info_windcode": "instrument",
                "ann_date": "avail_date",
                "s_holder_pct": "INST_HOLD_RATIO",
            }
        )
        inst_agg = inst_agg[["avail_date", "instrument", "INST_HOLD_RATIO"]]

    # 日频价格面板：仅保留各股票首末有效价格之间的交易日
    eod_sel = eod[["s_info_windcode", "trade_dt", "s_dq_adjclose"]].rename(
        columns={
            "s_info_windcode": "instrument",
            "trade_dt": "date",
            "s_dq_adjclose": "ADJ_CLOSE",
        }
    )
    eod_sel = eod_sel.groupby(
        ["instrument", "date"], as_index=False
    )["ADJ_CLOSE"].mean()
    eod_sel = eod_sel[eod_sel["date"].isin(trade_days)]

    if eod_sel.empty:
        return pd.DataFrame(columns=["date", "instrument", "factor"])

    inst_bounds = (
        eod_sel.groupby("instrument")["date"]
        .agg(["min", "max"])
        .reset_index()
    )
    inst_bounds.columns = ["instrument", "first_date", "last_date"]

    trade_days_df = pd.DataFrame({"date": trade_days})
    instruments_df = pd.DataFrame(
        {"instrument": sorted(eod_sel["instrument"].unique())}
    )
    panel = trade_days_df.merge(instruments_df, how="cross")
    panel = panel.merge(inst_bounds, on="instrument", how="left")
    panel = panel[
        (panel["date"] >= panel["first_date"])
        & (panel["date"] <= panel["last_date"])
    ].drop(columns=["first_date", "last_date"])
    panel = panel.merge(eod_sel, on=["instrument", "date"], how="left")
    panel = panel.sort_values(["instrument", "date"]).reset_index(drop=True)

    # 过去 250 个交易日（含观察日）复权收盘价最小值，min_periods=120
    panel["ts_min"] = panel.groupby("instrument")["ADJ_CLOSE"].transform(
        lambda x: x.rolling(window=250, min_periods=120).min()
    )
    panel["ts_min_safe"] = panel["ts_min"].where(panel["ts_min"] != 0)
    panel["premium"] = panel["ADJ_CLOSE"] / panel["ts_min_safe"] - 1.0

    # 按公告日对齐机构持股比例
    panel = panel.sort_values(["date", "instrument"]).reset_index(drop=True)
    if not inst_agg.empty:
        inst_agg = inst_agg.sort_values(
            ["avail_date", "instrument"]
        ).reset_index(drop=True)
        panel = pd.merge_asof(
            panel,
            inst_agg,
            left_on="date",
            right_on="avail_date",
            by="instrument",
            direction="backward",
        )
        panel = panel.drop(columns=["avail_date"])
    else:
        panel["INST_HOLD_RATIO"] = float("nan")

    # 横截面百分位排名：RANK(-1 * premium) + RANK(-1 * INST_HOLD_RATIO)
    panel["neg_premium"] = -panel["premium"]
    panel["neg_inst"] = -panel["INST_HOLD_RATIO"]
    panel["rank_premium"] = panel.groupby("date")["neg_premium"].rank(
        method="average", pct=True
    )
    panel["rank_inst"] = panel.groupby("date")["neg_inst"].rank(
        method="average", pct=True
    )
    panel["factor"] = panel["rank_premium"] + panel["rank_inst"]

    result = (
        panel[["date", "instrument", "factor"]]
        .sort_values(["date", "instrument"])
        .reset_index(drop=True)
    )
    return result
