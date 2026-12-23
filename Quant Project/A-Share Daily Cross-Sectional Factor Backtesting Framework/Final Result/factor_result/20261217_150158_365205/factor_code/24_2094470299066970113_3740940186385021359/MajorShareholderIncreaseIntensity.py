# 逻辑构造；使用配套 Wind SQL 的输出。
# 假设/待确认：原文为单一控股股东增持案例，推广为重要股东增持公告；受统一字段限制，未进一步区分增持主体是否为控股股东。
# 假设/待确认：60个交易日窗口为研究约定，用于覆盖近一个季度的增持事件；窗口不足时按已有事件求和。
# 假设/待确认：使用流通市值而非总市值作为规模基准，以降低总股本口径差异；流通市值缺失时该股票因子缺失。
# 假设/待确认：增持计划完成度、终止公告和减持事件未纳入主公式；主公式只度量正向增持强度。
# 假设/待确认：原始记录从2020-01-01起读取，历史窗口不足按已有数据或缺失处理。

import pandas as pd


def compute_MajorShareholderIncreaseIntensity(df):
    """
    计算重要股东增持强度因子。

    因子公式：
        rolling_sum(EVENT_INCREASE_AMOUNT, 60) / FLOAT_MARKET_CAP

    口径说明：
        - EVENT_INCREASE_AMOUNT 由 AShareMjrHolderTrade 中的增持记录派生：
          transact_quantity（万股） * 10000 * avg_price（元），单位为元。
        - transact_type 按 Wind 已知枚举识别增持；出现未识别枚举时按字段缺口
          报 [MAPPING]，不把任意文字状态猜测为增持或减持。
        - FLOAT_MARKET_CAP 由 s_dq_mv（万元） * 10000 转为元。
        - 增持公告按公告日对齐到公告日当日或之后的第一个交易日。
        - 滚动窗口为当前交易日及前 59 个交易日，共 60 个交易日，含观察日；
          窗口不足时按已有事件求和，无事件日按 0 处理。
        - 有事件但增持金额缺失的记录保留 NaN，不用 0 填充；滚动求和时若窗口内
          含有缺失事件金额，则滚动和按缺失传播。
        - 输出为 2020-01-01 起的 A 股交易日频，每个交易日和证券最多一行。
    """
    required_columns = {
        "AShareMjrHolderTrade": [
            "s_info_windcode",
            "ann_dt",
            "transact_type",
            "transact_quantity",
            "avg_price",
        ],
        "AShareEODDerivativeIndicator": [
            "s_info_windcode",
            "trade_dt",
            "s_dq_mv",
        ],
        "AShareCalendar": ["trade_days"],
    }

    # 检查输入表和字段是否齐备
    for table_name, cols in required_columns.items():
        if table_name not in df:
            raise ValueError(f"缺少输入表: {table_name}")
        if not isinstance(df[table_name], pd.DataFrame):
            raise ValueError(f"输入表不是 DataFrame: {table_name}")
        missing_cols = [c for c in cols if c not in df[table_name].columns]
        if missing_cols:
            raise ValueError(f"表 {table_name} 缺少字段: {missing_cols}")

    def _empty_result():
        return pd.DataFrame(
            {
                "date": pd.Series(dtype="datetime64[ns]"),
                "instrument": pd.Series(dtype="object"),
                "factor": pd.Series(dtype="float64"),
            }
        )

    start_date = pd.Timestamp("2020-01-01")

    # 独立复制所需工作表，避免修改传入数据
    cal_raw = df["AShareCalendar"][["trade_days"]].copy()
    eod_raw = df["AShareEODDerivativeIndicator"][
        ["s_info_windcode", "trade_dt", "s_dq_mv"]
    ].copy()
    event_raw = df["AShareMjrHolderTrade"][
        ["s_info_windcode", "ann_dt", "transact_type", "transact_quantity", "avg_price"]
    ].copy()

    # 交易日历
    cal_raw["date"] = pd.to_datetime(
        cal_raw["trade_days"], errors="coerce"
    ).dt.normalize()
    cal = (
        cal_raw.dropna(subset=["date"])
        .drop_duplicates(subset=["date"])
        .sort_values("date")
        .reset_index(drop=True)
    )
    if cal.empty:
        return _empty_result()

    cal = cal[cal["date"] >= start_date].reset_index(drop=True)
    if cal.empty:
        return _empty_result()

    # 行情流通市值：Wind 的 s_dq_mv 单位为万元，转为元
    eod_raw["date"] = pd.to_datetime(
        eod_raw["trade_dt"], errors="coerce"
    ).dt.normalize()
    eod_raw = eod_raw.dropna(subset=["date", "s_info_windcode"]).copy()
    eod_raw["instrument"] = eod_raw["s_info_windcode"].astype(str)
    eod_raw["FLOAT_MARKET_CAP"] = (
        pd.to_numeric(eod_raw["s_dq_mv"], errors="coerce") * 10000.0
    )

    # 只保留传入交易日历中的交易日
    eod = eod_raw.merge(cal[["date"]], on="date", how="inner")
    eod = eod[eod["date"] >= start_date].copy()
    if eod.empty:
        return _empty_result()

    output_end_date = eod["date"].max()
    cal_out = cal[
        (cal["date"] >= start_date) & (cal["date"] <= output_end_date)
    ].copy()
    if cal_out.empty:
        return _empty_result()

    # 同一证券同一交易日可能有多条行情记录，先做与顺序无关的聚合
    eod_agg = eod.groupby(
        ["date", "instrument"], as_index=False
    )["FLOAT_MARKET_CAP"].mean()

    # 每个证券在首末有效行情日之间保留交易日，缺失行情保留 NaN
    ranges = eod_agg.groupby("instrument", as_index=False).agg(
        first_date=("date", "min"),
        last_date=("date", "max"),
    )
    panel = ranges.merge(cal_out[["date"]], how="cross")
    panel = panel[
        (panel["date"] >= panel["first_date"])
        & (panel["date"] <= panel["last_date"])
    ].drop(columns=["first_date", "last_date"])
    panel = panel.merge(eod_agg, on=["date", "instrument"], how="left")

    panel_instruments = set(panel["instrument"].unique())

    # 重要股东增减持事件：识别增持记录
    event_raw["ann_dt"] = pd.to_datetime(
        event_raw["ann_dt"], errors="coerce"
    ).dt.normalize()
    event_raw = event_raw.dropna(subset=["ann_dt", "s_info_windcode"]).copy()
    event_raw["instrument"] = event_raw["s_info_windcode"].astype(str)
    event_raw = event_raw[event_raw["instrument"].isin(panel_instruments)].copy()
    event_raw = event_raw[
        (event_raw["ann_dt"] >= start_date)
        & (event_raw["ann_dt"] <= output_end_date)
    ].copy()

    # 无增持公告的股票滚动增持金额为 0；有增持公告的股票后续覆盖
    panel["rolling_amount"] = 0.0

    if not event_raw.empty:
        type_series = event_raw["transact_type"].astype("string").str.strip()
        type_norm = type_series.str.replace(r"\.0+$", "", regex=True)

        # Wind 已知枚举：增持为 1 或“增持”；减持/其他为 2、3、“减持”、“其他”。
        # 若出现未识别枚举，说明必要口径无法确定，按字段缺口报 [MAPPING]。
        increase_mask = type_norm.isin({"1", "增持"})
        known_non_increase_mask = type_norm.isin({"2", "3", "减持", "其他"})
        unknown_mask = type_norm.notna() & ~increase_mask & ~known_non_increase_mask
        if unknown_mask.any():
            unknown_values = sorted(
                type_series[unknown_mask].dropna().unique().tolist()
            )
            raise ValueError(
                "[MAPPING] AShareMjrHolderTrade.transact_type 存在未识别枚举值: "
                f"{unknown_values}"
            )

        events_inc = event_raw.loc[increase_mask].copy()
        if not events_inc.empty:
            # transact_quantity 单位为万股，avg_price 单位为元，金额转为元
            qty = pd.to_numeric(events_inc["transact_quantity"], errors="coerce")
            price = pd.to_numeric(events_inc["avg_price"], errors="coerce")
            events_inc["EVENT_INCREASE_AMOUNT"] = qty * 10000.0 * price

            # 公告日对齐到公告日当日或之后的第一个交易日
            events_sorted = events_inc.sort_values(
                ["ann_dt", "instrument"]
            ).reset_index(drop=True)
            cal_map = (
                cal_out[["date"]]
                .rename(columns={"date": "effective_date"})
                .sort_values("effective_date")
                .reset_index(drop=True)
            )
            mapped = pd.merge_asof(
                events_sorted,
                cal_map,
                left_on="ann_dt",
                right_on="effective_date",
                direction="forward",
            )
            mapped = mapped.dropna(subset=["effective_date"]).copy()
            mapped["date"] = mapped["effective_date"]

            # 同一证券同一有效交易日多笔增持合并。
            # 若同日存在金额缺失的增持记录，则该日合计金额未知，保留 NaN。
            event_agg = mapped.groupby(
                ["instrument", "date"], as_index=False
            ).agg(
                event_sum=("EVENT_INCREASE_AMOUNT", "sum"),
                valid_count=("EVENT_INCREASE_AMOUNT", "count"),
            )
            total_count = (
                mapped.groupby(["instrument", "date"], as_index=False)
                .size()
                .rename(columns={"size": "total_count"})
            )
            event_agg = event_agg.merge(
                total_count, on=["instrument", "date"], how="left"
            )
            event_agg["EVENT_INCREASE_AMOUNT"] = event_agg["event_sum"].where(
                event_agg["valid_count"] == event_agg["total_count"], float("nan")
            )
            event_agg = event_agg[["instrument", "date", "EVENT_INCREASE_AMOUNT"]]
            event_agg["has_event"] = 1

            event_instruments = event_agg["instrument"].unique().tolist()
            if event_instruments:
                grid = pd.MultiIndex.from_product(
                    [event_instruments, cal_out["date"].tolist()],
                    names=["instrument", "date"],
                ).to_frame(index=False)
                event_daily = grid.merge(
                    event_agg, on=["instrument", "date"], how="left"
                )

                # 无事件日填 0；有事件但金额缺失的记录保留 NaN
                event_daily["EVENT_INCREASE_AMOUNT"] = event_daily[
                    "EVENT_INCREASE_AMOUNT"
                ].where(event_daily["has_event"].notna(), 0.0)
                event_daily = event_daily.drop(columns=["has_event"])
                event_daily = event_daily.sort_values(
                    ["instrument", "date"]
                ).reset_index(drop=True)

                # skipna=False：窗口内一旦包含缺失事件金额，滚动和按缺失传播，
                # 避免把缺失金额静默当作 0 参与求和。
                event_daily["rolling_amount"] = (
                    event_daily.groupby("instrument")["EVENT_INCREASE_AMOUNT"]
                    .rolling(60, min_periods=1)
                    .sum(skipna=False)
                    .reset_index(level=0, drop=True)
                )

                # 仅覆盖发生过增持事件的股票；无增持公告的股票保持 0。
                # 对发生过增持事件的股票，缺失滚动和保持 NaN，不用 0 回填。
                panel = panel.merge(
                    event_daily[
                        ["instrument", "date", "rolling_amount"]
                    ].rename(columns={"rolling_amount": "rolling_amount_event"}),
                    on=["instrument", "date"],
                    how="left",
                )
                mask_event = panel["instrument"].isin(event_instruments)
                panel.loc[mask_event, "rolling_amount"] = panel.loc[
                    mask_event, "rolling_amount_event"
                ]
                panel = panel.drop(columns=["rolling_amount_event"])

    # 因子计算
    panel["factor"] = panel["rolling_amount"] / panel["FLOAT_MARKET_CAP"]
    panel.loc[
        panel["FLOAT_MARKET_CAP"].isna() | (panel["FLOAT_MARKET_CAP"] == 0),
        "factor",
    ] = float("nan")
    panel["factor"] = pd.to_numeric(panel["factor"], errors="coerce")
    panel["factor"] = panel["factor"].replace(
        [float("inf"), float("-inf")], float("nan")
    )

    result = (
        panel[["date", "instrument", "factor"]]
        .sort_values(["date", "instrument"])
        .reset_index(drop=True)
    )
    return result
