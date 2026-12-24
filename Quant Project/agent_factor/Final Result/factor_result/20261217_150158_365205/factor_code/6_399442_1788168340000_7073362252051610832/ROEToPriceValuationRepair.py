# 逻辑构造；使用配套 Wind SQL 的输出。
# 假设/待确认：ROE采用最新公告可得口径，P/B采用当日行情估值。
# 假设/待确认：P/B非正或ROE缺失时该股票当日不计算。
# 假设/待确认：ROE/PB作为估值修复的横截面度量，不包含分析师目标价和评级。

import pandas as pd


def compute_ROEToPriceValuationRepair(df):
    """
    计算 ROE / PB 估值修复因子。

    因子口径：
        factor = ROE / PB

    其中：
        - PB 取 AShareEODDerivativeIndicator 当日 s_val_pb_new，要求为正；
        - ROE 取 AShareFinancialIndicator 中观察日最新已公告财务指标；
        - PB 非正或缺失、ROE 缺失时因子为 NaN；
        - 使用 AShareCalendar.trade_days 与行情数据覆盖的完整可用日期范围，
          按观察日可得 PB 和最新已公告 ROE 统一计算，不做无依据的日期截断。

    参数
    ----------
    df : dict
        键为 Wind 原始表名，值为对应表的 DataFrame。

    返回
    ----------
    pandas.DataFrame
        包含 date、instrument、factor 三列的日频因子表。
    """
    # 显式声明所需表与列，覆盖方案交付的全部表和列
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
        ],
        "AShareCalendar": [
            "trade_days",
        ],
    }

    # 检查输入表与列是否齐备
    if not isinstance(df, dict):
        raise ValueError("df 必须是字典，键为表名，值为 DataFrame。")

    for table, cols in required_columns.items():
        if table not in df:
            raise ValueError(f"缺少输入表: {table}")
        missing_cols = [c for c in cols if c not in df[table].columns]
        if missing_cols:
            raise ValueError(f"表 {table} 缺少列: {missing_cols}")

    # 使用独立副本，保持传入数据不变
    eod = df["AShareEODDerivativeIndicator"].copy()
    fin = df["AShareFinancialIndicator"].copy()
    cal = df["AShareCalendar"].copy()

    # 日期与数值类型转换
    eod["trade_dt"] = pd.to_datetime(eod["trade_dt"], errors="coerce")
    eod["s_val_pb_new"] = pd.to_numeric(eod["s_val_pb_new"], errors="coerce")

    fin["report_period"] = pd.to_datetime(fin["report_period"], errors="coerce")
    fin["ann_dt"] = pd.to_datetime(fin["ann_dt"], errors="coerce")
    fin["opdate"] = pd.to_datetime(fin["opdate"], errors="coerce")
    fin["s_fa_roe"] = pd.to_numeric(fin["s_fa_roe"], errors="coerce")

    cal["trade_days"] = pd.to_datetime(cal["trade_days"], errors="coerce")

    # 清理无效记录，并在删除空证券代码后再统一转字符串，避免把空值转成字符串
    eod = eod.dropna(subset=["s_info_windcode", "trade_dt"]).copy()
    eod["s_info_windcode"] = eod["s_info_windcode"].astype(str)

    fin = fin.dropna(subset=["s_info_windcode", "report_period", "ann_dt"]).copy()
    fin["s_info_windcode"] = fin["s_info_windcode"].astype(str)

    # 使用 AShareCalendar.trade_days 建立交易日序列
    trade_days = cal["trade_days"].dropna().drop_duplicates().sort_values()

    empty_result = pd.DataFrame(columns=["date", "instrument", "factor"])
    if eod.empty or trade_days.empty:
        return empty_result

    # 观察范围为行情数据与交易日历共同覆盖的完整可用日期范围
    min_eod_date = eod["trade_dt"].min()
    max_eod_date = eod["trade_dt"].max()
    if pd.isna(min_eod_date) or pd.isna(max_eod_date):
        return empty_result

    valid_trade_days = trade_days[
        (trade_days >= min_eod_date) & (trade_days <= max_eod_date)
    ]
    if valid_trade_days.empty:
        return empty_result

    # 仅保留传入交易日历中的交易日
    eod = eod[eod["trade_dt"].isin(valid_trade_days)].copy()
    if eod.empty:
        return empty_result

    # 同一证券同一交易日去重，显式排序后保留最后一条
    eod = eod.sort_values(["s_info_windcode", "trade_dt"], kind="stable")
    eod = eod.drop_duplicates(
        subset=["s_info_windcode", "trade_dt"], keep="last"
    ).copy()

    # 财务数据版本处理：
    # 1. 同一公告日下，优先选择报告期最新的记录；
    # 2. 同一公告日、同一报告期下，优先选择 opdate 最新的记录；
    # 3. 按公告日累积最大报告期，保留每个公告日刷新或维持最新报告期的记录。
    if fin.empty:
        fin_events = pd.DataFrame(
            columns=["instrument", "ann_dt", "s_fa_roe"]
        )
    else:
        fin = fin.sort_values(
            ["s_info_windcode", "ann_dt", "report_period", "opdate"],
            na_position="first",
            kind="stable",
        )
        fin_ann = fin.groupby(
            ["s_info_windcode", "ann_dt"], as_index=False
        ).tail(1).copy()

        # 将报告期转为可比较整数
        fin_ann["_rp_int"] = (
            fin_ann["report_period"].dt.year * 10000
            + fin_ann["report_period"].dt.month * 100
            + fin_ann["report_period"].dt.day
        )

        fin_ann = fin_ann.sort_values(
            ["s_info_windcode", "ann_dt"], kind="stable"
        ).reset_index(drop=True)

        # 每个证券截至当前公告日已公告的最大报告期
        fin_ann["_cummax_rp"] = fin_ann.groupby(
            "s_info_windcode"
        )["_rp_int"].cummax()

        # 仅保留公告日当时最新报告期的记录
        fin_events = fin_ann[
            fin_ann["_rp_int"] == fin_ann["_cummax_rp"]
        ].copy()

        fin_events = fin_events[
            ["s_info_windcode", "ann_dt", "s_fa_roe"]
        ].rename(columns={"s_info_windcode": "instrument"})

        # 先按时间键与证券键稳定排序，供 merge_asof 使用
        fin_events = fin_events.sort_values(
            ["ann_dt", "instrument"], kind="stable"
        ).reset_index(drop=True)

    # 构造日频面板
    panel = eod.rename(
        columns={
            "trade_dt": "date",
            "s_info_windcode": "instrument",
            "s_val_pb_new": "pb",
        }
    )
    panel = panel[["date", "instrument", "pb"]].copy()
    panel = panel.sort_values(["date", "instrument"], kind="stable").reset_index(drop=True)

    # 按可得公告日向后匹配最新已公告 ROE
    if fin_events.empty:
        merged = panel.copy()
        merged["s_fa_roe"] = pd.NA
    else:
        panel_sorted = panel.sort_values(["date", "instrument"], kind="stable")
        fin_events_sorted = fin_events.sort_values(
            ["ann_dt", "instrument"], kind="stable"
        )
        merged = pd.merge_asof(
            panel_sorted,
            fin_events_sorted,
            left_on="date",
            right_on="ann_dt",
            by="instrument",
            direction="backward",
        )

    # 计算 ROE / PB，分母非正或缺失、分子缺失或非有限时保留 NaN
    roe = pd.to_numeric(merged["s_fa_roe"], errors="coerce")
    pb = pd.to_numeric(merged["pb"], errors="coerce")

    roe = roe.replace([float("inf"), float("-inf")], float("nan"))
    pb = pb.replace([float("inf"), float("-inf")], float("nan"))

    factor = roe / pb.where(pb > 0)
    factor = factor.replace([float("inf"), float("-inf")], float("nan"))
    merged["factor"] = pd.to_numeric(factor, errors="coerce")

    # 输出恰好三列，并按日期、证券排序
    out = merged[["date", "instrument", "factor"]].copy()
    out = out.sort_values(["date", "instrument"], kind="stable").reset_index(drop=True)

    return out
