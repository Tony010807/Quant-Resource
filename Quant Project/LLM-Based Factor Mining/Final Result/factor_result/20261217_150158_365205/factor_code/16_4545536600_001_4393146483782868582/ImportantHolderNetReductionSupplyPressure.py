# 逻辑构造；使用配套 Wind SQL 的输出。
# 假设/待确认：回购侧未纳入主公式：Wind索引中没有可直接取用的逐股日频回购金额或回购预案金额数值表，因此本因子只量化重要股东净减持这一有明确数值披露的供给压力分支。
# 假设/待确认：重要股东增持以负净减持进入公式，和减持方向相反；净减持金额用净变动股数乘以成交均价构造。
# 假设/待确认：过去20个交易日无有效披露记0，表示无新增产业资本供给压力；流通市值缺失或非正时保留缺失。
# 假设/待确认：公告披露存在滞后，减持计划不等于实际减持；因子按实际增减持披露而非计划披露计算。

import pandas as pd


def compute_ImportantHolderNetReductionSupplyPressure(df):
    """
    计算重要股东净减持供给压力因子。

    公式：
        过去20个A股交易日重要股东净减持金额之和 / 当日流通市值

    其中：
        净减持金额 = -重要股东净变动股数 × 成交均价
        IMPORTANT_SHAREHOLDER_NET_CHANGE_SHARES 按定义直接使用带符号的
        transact_quantity，正为增持、负为减持，不做任何枚举推断或符号猜测。

    事件处理：
        1. 同一证券同一公告披露日的多笔事件先求和；
        2. 公告披露日按实际可得时间对齐到下一可用A股交易日；
        3. 在观察日t对交易日索引位于 [t-19, t] 的事件值求和；
        4. 窗口内无有效事件时分子记为0；
        5. 平均成交价缺失的事件剔除；
        6. 流通市值缺失或非正时因子为NaN。

    返回：
        date、instrument、factor 三列日频数据，每个交易日和证券最多一行。
    """
    required_columns = {
        "AShareMjrHolderTrade": [
            "s_info_windcode",
            "ann_dt",
            "holder_type",
            "transact_type",
            "transact_quantity",
            "avg_price",
        ],
        "AShareEODDerivativeIndicator": [
            "s_info_windcode",
            "trade_dt",
            "s_dq_mv",
        ],
        "AShareCalendar": [
            "trade_days",
        ],
    }

    # 检查表和列是否齐备
    for table, cols in required_columns.items():
        if table not in df:
            raise ValueError(f"缺少表: {table}")
        missing = [c for c in cols if c not in df[table].columns]
        if missing:
            raise ValueError(f"表 {table} 缺少列: {missing}")

    # 使用独立工作表，保持传入数据不变
    trade_raw = df["AShareMjrHolderTrade"].copy()
    eod_raw = df["AShareEODDerivativeIndicator"].copy()
    cal_raw = df["AShareCalendar"].copy()

    # 建立交易日历及交易日索引
    cal_raw["trade_days"] = pd.to_datetime(
        cal_raw["trade_days"], errors="coerce"
    ).dt.normalize()
    trade_days = (
        cal_raw["trade_days"]
        .dropna()
        .drop_duplicates()
        .sort_values()
        .reset_index(drop=True)
    )
    if trade_days.empty:
        return pd.DataFrame(columns=["date", "instrument", "factor"])

    trade_days_df = pd.DataFrame(
        {
            "trade_dt": trade_days,
            "trade_index": pd.RangeIndex(len(trade_days)),
        }
    )
    trade_index_map = trade_days_df.set_index("trade_dt")["trade_index"]

    # 处理重要股东增减持事件
    trade_df = trade_raw[
        ["s_info_windcode", "ann_dt", "transact_quantity", "avg_price"]
    ].copy()
    trade_df["ann_dt"] = pd.to_datetime(
        trade_df["ann_dt"], errors="coerce"
    ).dt.normalize()
    trade_df["transact_quantity"] = pd.to_numeric(
        trade_df["transact_quantity"], errors="coerce"
    )
    trade_df["avg_price"] = pd.to_numeric(
        trade_df["avg_price"], errors="coerce"
    )

    # 平均成交价缺失的事件剔除；公告日、证券代码、净变动股数缺失也剔除
    trade_df = trade_df.dropna(
        subset=["s_info_windcode", "ann_dt", "transact_quantity", "avg_price"]
    ).copy()

    # 严格按传入交易日历处理事件可得时间
    first_trade_day = trade_days.iloc[0]
    last_trade_day = trade_days.iloc[-1]
    trade_df = trade_df[
        (trade_df["ann_dt"] >= first_trade_day)
        & (trade_df["ann_dt"] <= last_trade_day)
    ].copy()

    # 按字段定义，transact_quantity 即带符号净变动股数，正为增持、负为减持
    trade_df["net_change_shares"] = trade_df["transact_quantity"]

    # 事件值：-净变动股数 × 成交均价
    trade_df["event_value"] = (
        -trade_df["net_change_shares"] * trade_df["avg_price"]
    )
    trade_df = trade_df.dropna(subset=["event_value"]).copy()

    # 同一证券同一公告披露日的多笔事件先求和
    event_ann = (
        trade_df.groupby(["s_info_windcode", "ann_dt"], as_index=False)[
            "event_value"
        ]
        .sum()
    )

    # 将公告披露日按实际可得时间对齐到首个大于等于公告日的交易日
    event_ann = event_ann.sort_values(
        ["ann_dt", "s_info_windcode"]
    ).reset_index(drop=True)
    trade_days_sorted = trade_days_df.sort_values(
        ["trade_dt"]
    ).reset_index(drop=True)

    mapped_event = pd.merge_asof(
        event_ann,
        trade_days_sorted,
        left_on="ann_dt",
        right_on="trade_dt",
        direction="forward",
    )
    mapped_event = mapped_event.dropna(subset=["trade_dt"]).copy()

    # 不同公告日若映射到同一可用交易日，再在该交易日汇总
    event_daily = mapped_event.groupby(
        ["s_info_windcode", "trade_dt"], as_index=False
    )["event_value"].sum()
    event_daily = event_daily.rename(
        columns={"s_info_windcode": "instrument", "trade_dt": "event_date"}
    )
    event_daily["trade_index"] = event_daily["event_date"].map(
        trade_index_map
    )
    event_daily = event_daily.dropna(subset=["trade_index"]).copy()
    event_daily["trade_index"] = event_daily["trade_index"].astype(int)

    # 按证券、交易日索引排序后计算累计事件金额，用于区间滚动求和
    event_cum = event_daily.sort_values(
        ["instrument", "trade_index"]
    ).copy()
    if not event_cum.empty:
        event_cum["cum_event_value"] = (
            event_cum.groupby("instrument", sort=False)["event_value"].cumsum()
        )
    else:
        event_cum["cum_event_value"] = pd.Series(dtype="float64")

    # 当日累计事件金额：截至观察日 t 的事件金额累计
    right_cur = event_cum.sort_values(
        ["trade_index", "instrument"]
    ).reset_index(drop=True)

    # 处理日行情估值指标
    eod_df = eod_raw[
        ["s_info_windcode", "trade_dt", "s_dq_mv"]
    ].copy()
    eod_df["trade_dt"] = pd.to_datetime(
        eod_df["trade_dt"], errors="coerce"
    ).dt.normalize()
    eod_df["s_dq_mv"] = pd.to_numeric(
        eod_df["s_dq_mv"], errors="coerce"
    )
    eod_df = eod_df.dropna(
        subset=["s_info_windcode", "trade_dt"]
    ).copy()

    # 严格使用传入交易日历
    eod_df = eod_df[eod_df["trade_dt"].isin(trade_days)].copy()
    eod_df["trade_index"] = eod_df["trade_dt"].map(trade_index_map)
    eod_df = eod_df.dropna(subset=["trade_index"]).copy()
    eod_df["trade_index"] = eod_df["trade_index"].astype(int)

    # 每个证券、交易日最多一行
    eod_df = eod_df.sort_values(
        ["trade_dt", "s_info_windcode"]
    ).reset_index(drop=True)
    eod_df = eod_df.drop_duplicates(
        subset=["s_info_windcode", "trade_dt"], keep="first"
    ).copy()

    if eod_df.empty:
        return pd.DataFrame(columns=["date", "instrument", "factor"])

    eod_panel = eod_df.rename(
        columns={"s_info_windcode": "instrument"}
    )[["instrument", "trade_dt", "trade_index", "s_dq_mv"]].copy()
    eod_panel["row_id"] = pd.RangeIndex(len(eod_panel))

    # 截至观察日 t 的累计事件金额
    left_cur = eod_panel.sort_values(
        ["trade_index", "instrument"]
    ).reset_index(drop=True)
    merged_cur = pd.merge_asof(
        left_cur,
        right_cur[["trade_index", "instrument", "cum_event_value"]],
        on="trade_index",
        by="instrument",
        direction="backward",
    )

    # 截至 t-20 的累计事件金额：在 t 时窗口为 [t-19, t]
    left_prev = eod_panel[
        ["row_id", "instrument", "trade_index"]
    ].copy()
    left_prev["threshold_index"] = left_prev["trade_index"] - 20
    left_prev = left_prev.sort_values(
        ["threshold_index", "instrument"]
    ).reset_index(drop=True)

    right_prev = event_cum.rename(
        columns={"trade_index": "event_trade_index"}
    )
    right_prev = right_prev.sort_values(
        ["event_trade_index", "instrument"]
    ).reset_index(drop=True)

    merged_prev = pd.merge_asof(
        left_prev,
        right_prev[
            ["event_trade_index", "instrument", "cum_event_value"]
        ],
        left_on="threshold_index",
        right_on="event_trade_index",
        by="instrument",
        direction="backward",
    )

    cur = merged_cur[["row_id", "cum_event_value"]].rename(
        columns={"cum_event_value": "cum_cur"}
    )
    prev = merged_prev[["row_id", "cum_event_value"]].rename(
        columns={"cum_event_value": "cum_prev"}
    )

    rolling_df = cur.merge(prev, on="row_id", how="left")
    rolling_df["cum_cur"] = rolling_df["cum_cur"].fillna(0.0)
    rolling_df["cum_prev"] = rolling_df["cum_prev"].fillna(0.0)
    rolling_df["rolling_event_sum"] = (
        rolling_df["cum_cur"] - rolling_df["cum_prev"]
    )

    panel = eod_panel.merge(
        rolling_df[["row_id", "rolling_event_sum"]],
        on="row_id",
        how="left",
    )
    panel["rolling_event_sum"] = panel["rolling_event_sum"].fillna(0.0)

    # 分母流通市值必须为正，否则缺失
    panel["factor"] = float("nan")
    valid_mv = panel["s_dq_mv"] > 0
    panel.loc[valid_mv, "factor"] = (
        panel.loc[valid_mv, "rolling_event_sum"]
        / panel.loc[valid_mv, "s_dq_mv"]
    )

    # 非有限值转为 NaN
    panel["factor"] = panel["factor"].where(
        panel["factor"].notna()
        & (panel["factor"] != float("inf"))
        & (panel["factor"] != float("-inf")),
        float("nan"),
    )

    # 统一输出格式
    result = panel[["trade_dt", "instrument", "factor"]].rename(
        columns={"trade_dt": "date"}
    )
    result = result.sort_values(
        ["date", "instrument"]
    ).reset_index(drop=True)
    return result
