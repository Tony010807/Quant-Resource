# 逻辑构造；使用配套 Wind SQL 的输出。
# 假设/待确认：融资净买入额按融资买入减融资偿还计算，若上游只提供净买入字段则直接使用。
# 假设/待确认：成交额与融资净买入额需统一货币单位；非两融标的或无两融明细时因子缺失。
# 假设/待确认：强平或被动去杠杆可能使融资余额变化与主动看多方向相反，该风险由日频数据本身反映。

import pandas as pd


def compute_MarginFinancingNetBuyIntensity(df):
    """
    计算融资净买入强度因子：
    最近 20 个交易日累计融资净买入额 / 最近 20 个交易日累计成交额。

    融资净买入额 = 融资买入额 - 融资偿还额。
    Wind 原始两融金额字段单位为元，AShareEODPrices.s_dq_amount 单位为千元，
    因此先将融资净买入额统一换算为千元，再与成交额计算比例。

    对每只证券按交易日排序，使用包含当前日在内、min_periods=20 的滚动窗口。
    窗口不足、缺失、无两融明细或分母为零时，因子保留为 NaN。
    """
    required_columns = {
        "AShareMarginTrade": [
            "s_info_windcode",
            "trade_dt",
            "s_margin_purchwithborrowmoney",
            "s_margin_repaymenttobroker",
        ],
        "AShareEODPrices": [
            "s_info_windcode",
            "trade_dt",
            "s_dq_amount",
        ],
        "AShareCalendar": [
            "trade_days",
        ],
    }

    # 检查输入表及字段是否齐备
    for table_name, columns in required_columns.items():
        if table_name not in df or df[table_name] is None:
            raise KeyError(f"缺少输入表: {table_name}")
        missing_columns = [col for col in columns if col not in df[table_name].columns]
        if missing_columns:
            raise KeyError(f"表 {table_name} 缺少字段: {missing_columns}")

    def _parse_date_series(values):
        """兼容 Wind 日期字段的 datetime、YYYYMMDD 数字及字符串格式。"""
        s = pd.Series(values)
        if pd.api.types.is_datetime64_any_dtype(s):
            return pd.to_datetime(s, errors="coerce").dt.normalize()

        if pd.api.types.is_numeric_dtype(s):
            s_int = s.astype("Int64")
            return pd.to_datetime(
                s_int.astype("string"), format="%Y%m%d", errors="coerce"
            ).dt.normalize()

        s_str = s.astype("string").str.strip()
        mask_8 = s_str.str.fullmatch(r"\d{8}", na=False)

        parsed = pd.Series(pd.NaT, index=s_str.index, dtype="datetime64[ns]")
        if (~mask_8).any():
            parsed.loc[~mask_8] = pd.to_datetime(s_str[~mask_8], errors="coerce")
        if mask_8.any():
            parsed.loc[mask_8] = pd.to_datetime(
                s_str[mask_8], format="%Y%m%d", errors="coerce"
            )
        return parsed.dt.normalize()

    start_date = pd.Timestamp("2020-01-01")
    empty_result = pd.DataFrame(columns=["date", "instrument", "factor"])

    # 交易日历：只使用 2020-01-01 起的交易日
    cal = df["AShareCalendar"][["trade_days"]].copy()
    cal["date"] = _parse_date_series(cal["trade_days"])
    cal = cal.dropna(subset=["date"])

    if cal.empty:
        return empty_result

    cal_dates = pd.Series(cal["date"].dropna().unique()).sort_values().reset_index(drop=True)
    cal_dates = pd.to_datetime(cal_dates, errors="coerce")
    cal_dates = cal_dates[cal_dates >= start_date].reset_index(drop=True)

    if cal_dates.empty:
        return empty_result

    # 行情成交额
    eod = df["AShareEODPrices"][required_columns["AShareEODPrices"]].copy()
    eod["date"] = _parse_date_series(eod["trade_dt"])
    eod["instrument"] = eod["s_info_windcode"].astype("string").str.strip()
    eod["amount"] = pd.to_numeric(eod["s_dq_amount"], errors="coerce")
    eod = eod[["date", "instrument", "amount"]]
    eod = eod.dropna(subset=["date", "instrument"])
    eod = eod[eod["date"] >= start_date]

    # 两融明细：融资买入额、融资偿还额均来自 Wind 原始表
    margin = df["AShareMarginTrade"][required_columns["AShareMarginTrade"]].copy()
    margin["date"] = _parse_date_series(margin["trade_dt"])
    margin["instrument"] = margin["s_info_windcode"].astype("string").str.strip()
    margin["purchase"] = pd.to_numeric(
        margin["s_margin_purchwithborrowmoney"], errors="coerce"
    )
    margin["repayment"] = pd.to_numeric(
        margin["s_margin_repaymenttobroker"], errors="coerce"
    )

    # 融资净买入额：元 -> 千元，与 s_dq_amount 的千元口径保持一致
    margin["margin_net_buy"] = (
        margin["purchase"] - margin["repayment"]
    ) / 1000.0
    margin = margin[["date", "instrument", "margin_net_buy"]]
    margin = margin.dropna(subset=["date", "instrument"])
    margin = margin[margin["date"] >= start_date]

    # 以日历交易日为准确定数据末端，避免把日历中未来日期扩展为无意义空行
    eod_in_cal = eod[eod["date"].isin(cal_dates)]
    margin_in_cal = margin[margin["date"].isin(cal_dates)]
    data_dates = pd.concat(
        [eod_in_cal["date"], margin_in_cal["date"]], ignore_index=True
    ).dropna()

    if data_dates.empty:
        return empty_result

    end_date = data_dates.max()
    trade_dates = pd.DatetimeIndex(
        cal_dates[cal_dates <= end_date].sort_values().unique()
    ).sort_values()

    if len(trade_dates) == 0:
        return empty_result

    eod = eod[eod["date"].isin(trade_dates)]
    margin = margin[margin["date"].isin(trade_dates)]

    # 同一证券同一交易日若存在多条记录，按金额求和；全为缺失时保留 NaN
    if eod.empty:
        eod_daily = pd.DataFrame(columns=["date", "instrument", "amount"])
    else:
        eod_daily = eod.groupby(
            ["date", "instrument"], as_index=False
        )["amount"].sum(min_count=1)

    if margin.empty:
        margin_daily = pd.DataFrame(
            columns=["date", "instrument", "margin_net_buy"]
        )
    else:
        margin_daily = margin.groupby(
            ["date", "instrument"], as_index=False
        )["margin_net_buy"].sum(min_count=1)

    # 证券范围取行情表与两融表中出现的全部证券；不因两融缺失删除行情股票
    instrument_parts = []
    if not eod_daily.empty:
        instrument_parts.append(eod_daily["instrument"])
    if not margin_daily.empty:
        instrument_parts.append(margin_daily["instrument"])

    if not instrument_parts:
        return empty_result

    instruments = pd.Index(
        pd.concat(instrument_parts, ignore_index=True)
        .dropna()
        .astype("string")
        .unique()
    ).sort_values()

    if len(instruments) == 0:
        return empty_result

    # 构造完整日频观察面板：每个交易日 × 每只证券，缺失值自然保留为 NaN
    base = pd.MultiIndex.from_product(
        [trade_dates, instruments], names=["date", "instrument"]
    ).to_frame(index=False)

    base = base.merge(eod_daily, on=["date", "instrument"], how="left")
    base = base.merge(margin_daily, on=["date", "instrument"], how="left")

    # 显式保证数值类型，避免空表合并后出现 object 列
    base["amount"] = pd.to_numeric(base["amount"], errors="coerce")
    base["margin_net_buy"] = pd.to_numeric(
        base["margin_net_buy"], errors="coerce"
    )

    # 时间序列计算按证券分组、按交易日排序
    base = base.sort_values(["instrument", "date"], kind="mergesort").reset_index(
        drop=True
    )

    grouped = base.groupby("instrument", sort=False)
    base["sum_margin_net_buy"] = grouped["margin_net_buy"].transform(
        lambda s: s.rolling(window=20, min_periods=20).sum()
    )
    base["sum_trading_amount"] = grouped["amount"].transform(
        lambda s: s.rolling(window=20, min_periods=20).sum()
    )

    # 分母为零或缺失时因子为 NaN
    denominator = base["sum_trading_amount"].where(
        base["sum_trading_amount"] != 0.0
    )
    factor = base["sum_margin_net_buy"] / denominator
    factor = factor.where(
        (factor != float("inf")) & (factor != -float("inf")), float("nan")
    )

    base["factor"] = factor

    result = base.loc[
        base["date"] >= start_date, ["date", "instrument", "factor"]
    ].copy()
    result = result.sort_values(
        ["date", "instrument"], kind="mergesort"
    ).reset_index(drop=True)

    return result
