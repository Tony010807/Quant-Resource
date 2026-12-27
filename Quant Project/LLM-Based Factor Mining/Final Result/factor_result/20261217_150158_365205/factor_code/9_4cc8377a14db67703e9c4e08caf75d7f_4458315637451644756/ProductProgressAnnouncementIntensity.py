# 逻辑构造；使用配套 Wind SQL 的输出。
# 假设/待确认：公告标题关键词匹配是产品进展的代理，可能包含非实质性或重复公告。
# 假设/待确认：公告披露频率和公司规模会影响计数，计数高低不完全等同于订单金额。
# 假设/待确认：无匹配公告按0处理，但若股票完全不在公告表覆盖则缺失。
# 假设/待确认：不验证公告后订单和收入实现，20日窗口为研究约定。
# 假设/待确认：不构成收益保证。

import pandas as pd


def compute_ProductProgressAnnouncementIntensity(df):
    """
    计算产品进展公告强度因子。

    因子定义：
    按股票分组，对每个 A 股交易日统计该日及前 19 个 A 股交易日（共 20 个交易日）
    内，公告标题包含固定关键词集合 {验证, 量产, 订单, 客户, 出货, 先进制程, 新产品}
    的公告条数。窗口内无匹配公告计 0；若股票在公告表完全无记录则不输出；
    窗口不足（20 个交易日窗口起点早于 2020-01-01）时因子为缺失值。
    公告记录仅读取 2020-01-01 及以后，不使用未来公告。

    参数
    ----------
    df : dict
        键为 Wind 表名，值为对应原始记录 DataFrame。需包含：
        - AShareAnnInf: s_info_windcode, ann_dt, n_info_title, n_info_fcode
        - AShareCalendar: trade_days

    返回
    -------
    pandas.DataFrame
        恰好包含 date、instrument、factor 三列，仅输出 2020-01-01 起的 A 股交易日，
        每个交易日和证券最多一行。
    """
    required_columns = {
        "AShareAnnInf": ["s_info_windcode", "ann_dt", "n_info_title", "n_info_fcode"],
        "AShareCalendar": ["trade_days"],
    }

    # 检查输入表与列是否齐备
    for table, cols in required_columns.items():
        if table not in df:
            raise ValueError(f"缺少输入表: {table}")
        missing_cols = [c for c in cols if c not in df[table].columns]
        if missing_cols:
            raise ValueError(f"表 {table} 缺少列: {missing_cols}")

    # 使用独立工作表，保持传入数据不变
    ann_raw = df["AShareAnnInf"].copy()
    cal_raw = df["AShareCalendar"].copy()

    # 日期格式统一为日频日期
    ann_raw["ann_dt"] = pd.to_datetime(ann_raw["ann_dt"], errors="coerce").dt.normalize()
    cal_raw["trade_days"] = pd.to_datetime(cal_raw["trade_days"], errors="coerce").dt.normalize()

    # 证券范围：公告表覆盖的股票（完全无记录的不输出）
    stocks = ann_raw["s_info_windcode"].dropna().unique()
    stocks = stocks[stocks != ""]
    if len(stocks) == 0:
        return pd.DataFrame(columns=["date", "instrument", "factor"])

    # 交易日历：保留全部历史交易日用于计算窗口起点
    cal = (
        cal_raw[["trade_days"]]
        .dropna()
        .drop_duplicates()
        .sort_values("trade_days")
        .reset_index(drop=True)
    )
    if cal.empty:
        return pd.DataFrame(columns=["date", "instrument", "factor"])

    # 窗口起点：该日及前 19 个交易日，共 20 个交易日
    cal["window_start"] = cal["trade_days"].shift(19)

    # 观察日：仅 2020-01-01 起的 A 股交易日
    obs = cal.loc[
        cal["trade_days"] >= pd.Timestamp("2020-01-01"),
        ["trade_days", "window_start"],
    ].rename(columns={"trade_days": "date"})
    if obs.empty:
        return pd.DataFrame(columns=["date", "instrument", "factor"])

    # 公告事件：仅读取 2020-01-01 及以后，不使用未来公告
    ann = ann_raw.loc[
        ann_raw["ann_dt"].notna()
        & (ann_raw["ann_dt"] >= pd.Timestamp("2020-01-01"))
    ].copy()

    # 标题关键词匹配
    keywords = ["验证", "量产", "订单", "客户", "出货", "先进制程", "新产品"]
    pattern = "|".join(keywords)
    title = ann["n_info_title"].astype("string")
    matched = title.str.contains(pattern, na=False, regex=True)
    event = ann.loc[matched].copy()

    # 事件按股票和公告日期聚合，并计算累计计数
    if not event.empty:
        event_counts = (
            event.groupby(["s_info_windcode", "ann_dt"])
            .size()
            .reset_index(name="event_count")
            .rename(
                columns={
                    "s_info_windcode": "instrument",
                    "ann_dt": "event_date",
                }
            )
        )
        event_counts = event_counts.sort_values(
            ["instrument", "event_date"]
        ).reset_index(drop=True)
        event_counts["cum_count"] = event_counts.groupby("instrument")[
            "event_count"
        ].cumsum()
    else:
        event_counts = pd.DataFrame(
            columns=["instrument", "event_date", "event_count", "cum_count"]
        )

    # 构建日频面板：观察日 × 公告表覆盖股票
    obs["_key"] = 1
    stocks_df = pd.DataFrame({"instrument": stocks})
    stocks_df["_key"] = 1
    panel = obs.merge(stocks_df, on="_key").drop(columns="_key")
    panel = panel.reset_index(drop=True)
    panel["_row"] = range(len(panel))
    panel["window_start_minus_1"] = panel["window_start"] - pd.Timedelta(days=1)

    if event_counts.empty:
        panel["cum_t"] = 0.0
        panel["cum_s"] = 0.0
    else:
        # 第一次 merge_asof：取观察日及之前的累计匹配公告数
        # 左表按时间键 date 全局升序，证券列 instrument 放在其后
        left = panel.sort_values(["date", "instrument"], kind="stable").reset_index(drop=True)
        right = event_counts.sort_values(
            ["event_date", "instrument"], kind="stable"
        ).reset_index(drop=True)
        merged = pd.merge_asof(
            left,
            right[["event_date", "instrument", "cum_count"]],
            left_on="date",
            right_on="event_date",
            by="instrument",
            direction="backward",
        )
        merged = merged.sort_values("_row").reset_index(drop=True)
        panel = panel.merge(
            merged[["_row", "cum_count"]].rename(columns={"cum_count": "cum_t"}),
            on="_row",
            how="left",
        )

        # 第二次 merge_asof：取窗口起点前一日及之前的累计匹配公告数。
        # 对 window_start_minus_1 为 NaT 的子集不参与合并，保留缺失并在后续置 NaN。
        left2 = panel.loc[panel["window_start_minus_1"].notna()].copy()
        left2 = left2.sort_values(
            ["window_start_minus_1", "instrument"], kind="stable"
        ).reset_index(drop=True)
        right2 = event_counts.sort_values(
            ["event_date", "instrument"], kind="stable"
        ).reset_index(drop=True)
        merged2 = pd.merge_asof(
            left2,
            right2[["event_date", "instrument", "cum_count"]],
            left_on="window_start_minus_1",
            right_on="event_date",
            by="instrument",
            direction="backward",
        )
        merged2 = merged2.sort_values("_row").reset_index(drop=True)
        panel = panel.merge(
            merged2[["_row", "cum_count"]].rename(columns={"cum_count": "cum_s"}),
            on="_row",
            how="left",
        )

    # 窗口内匹配公告数 = 截至观察日累计 - 截至窗口起点前一日累计
    panel["factor"] = panel["cum_t"].fillna(0.0) - panel["cum_s"].fillna(0.0)
    panel["factor"] = pd.to_numeric(panel["factor"], errors="coerce").astype(float)
    panel["factor"] = panel["factor"].replace(
        [float("inf"), float("-inf")], float("nan")
    )

    # 窗口不足时保留缺失：窗口起点早于 2020-01-01 或缺失
    invalid_window = panel["window_start"].isna() | (
        panel["window_start"] < pd.Timestamp("2020-01-01")
    )
    panel.loc[invalid_window, "factor"] = float("nan")

    out = (
        panel[["date", "instrument", "factor"]]
        .sort_values(["date", "instrument"], kind="stable")
        .reset_index(drop=True)
    )
    return out
