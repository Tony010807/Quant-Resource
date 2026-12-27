# 逻辑构造；使用配套 Wind SQL 的输出。
# 假设/待确认：仅覆盖两融标的，非两融标的保留缺失；两融资格变化按观察日实际可得状态处理。
# 假设/待确认：融资净买入定义为融资买入额减融资偿还额；融资余额变化不单独加入，避免同一机制重复计算。
# 假设/待确认：成交额为0或停牌时缺失；强平可能导致被动卖出，属于杠杆资金机制的噪声。
# 假设/待确认：市场整体融资交易活跃度和担保比例是聚合指标，不进入个股主公式。

import pandas as pd


def compute_MarginNetBuyIntensity(df):
    """
    计算融资净买入强度因子。

    因子公式：
        factor = (融资买入额 - 融资偿还额) / 成交额

    口径说明：
    - 使用观察日当日融资买入额、融资偿还额和同日成交额；
    - 融资买入额、融资偿还额或成交额缺失时，因子记为缺失；
    - 成交额小于等于零时，因子记为缺失；
    - Wind 日行情 s_dq_amount 以千元计，转换为人民币元后参与计算；
    - 使用 AShareCalendar 中实际可用的交易日，不额外增加固定起始日截断；
    - 非两融标的或缺少融资交易数据的证券保留为缺失值，不虚构融资数据。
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

    if not isinstance(df, dict):
        raise TypeError("df 必须为字典，键为原始表名。")

    for table, cols in required_columns.items():
        if table not in df:
            raise KeyError(f"缺少原始表: {table}")
        missing_cols = [c for c in cols if c not in df[table].columns]
        if missing_cols:
            raise KeyError(f"表 {table} 缺少字段: {missing_cols}")

    def _to_datetime(series):
        """兼容 datetime、YYYYMMDD 数字/字符串以及常见日期字符串。"""
        s = pd.Series(series)
        if pd.api.types.is_datetime64_any_dtype(s):
            return pd.to_datetime(s, errors="coerce").dt.normalize()

        if pd.api.types.is_numeric_dtype(s):
            s2 = s.astype("Int64").astype("string")
            return pd.to_datetime(
                s2, format="%Y%m%d", errors="coerce"
            ).dt.normalize()

        s2 = s.astype("string")
        out = pd.to_datetime(s2, format="%Y%m%d", errors="coerce")
        mask = out.isna() & s2.notna()
        if mask.any():
            out = out.copy()
            out.loc[mask] = pd.to_datetime(s2.loc[mask], errors="coerce")
        return pd.to_datetime(out, errors="coerce").dt.normalize()

    empty_out = pd.DataFrame({
        "date": pd.Series(dtype="datetime64[ns]"),
        "instrument": pd.Series(dtype="object"),
        "factor": pd.Series(dtype="float64"),
    })

    # 交易日历：保留原始全部可用交易日，不做固定起始日截断。
    cal = df["AShareCalendar"].copy()
    cal["date"] = _to_datetime(cal["trade_days"])
    trade_days = (
        cal["date"]
        .dropna()
        .drop_duplicates()
        .sort_values()
        .reset_index(drop=True)
    )
    if trade_days.empty:
        return empty_out

    # 融资融券交易明细。
    margin = df["AShareMarginTrade"].copy()
    margin["date"] = _to_datetime(margin["trade_dt"])
    margin["instrument"] = (
        margin["s_info_windcode"].astype("string").str.strip().astype("object")
    )
    margin["margin_buy"] = pd.to_numeric(
        margin["s_margin_purchwithborrowmoney"], errors="coerce"
    )
    margin["margin_repay"] = pd.to_numeric(
        margin["s_margin_repaymenttobroker"], errors="coerce"
    )
    margin = margin.loc[
        margin["date"].notna()
        & margin["instrument"].notna()
        & margin["date"].isin(trade_days)
    ].copy()

    # 日行情成交额。Wind 日行情成交额字段 s_dq_amount 以千元计，转换为人民币元。
    eod = df["AShareEODPrices"].copy()
    eod["date"] = _to_datetime(eod["trade_dt"])
    eod["instrument"] = (
        eod["s_info_windcode"].astype("string").str.strip().astype("object")
    )
    eod["turnover"] = pd.to_numeric(
        eod["s_dq_amount"], errors="coerce"
    ) * 1000.0
    eod = eod.loc[
        eod["date"].notna()
        & eod["instrument"].notna()
        & eod["date"].isin(trade_days)
    ].copy()

    # 去除完全重复的原始记录，再按证券-交易日聚合，保证唯一粒度。
    margin = margin.drop_duplicates(
        subset=["date", "instrument", "margin_buy", "margin_repay"]
    )
    eod = eod.drop_duplicates(subset=["date", "instrument", "turnover"])

    if margin.empty:
        margin_agg = pd.DataFrame({
            "date": pd.Series(dtype="datetime64[ns]"),
            "instrument": pd.Series(dtype="object"),
            "margin_buy": pd.Series(dtype="float64"),
            "margin_repay": pd.Series(dtype="float64"),
        })
    else:
        margin_agg = (
            margin.groupby(["date", "instrument"], as_index=False)[
                ["margin_buy", "margin_repay"]
            ]
            .sum(min_count=1)
        )

    if eod.empty:
        eod_agg = pd.DataFrame({
            "date": pd.Series(dtype="datetime64[ns]"),
            "instrument": pd.Series(dtype="object"),
            "turnover": pd.Series(dtype="float64"),
        })
    else:
        eod_agg = (
            eod.groupby(["date", "instrument"], as_index=False)[["turnover"]]
            .sum(min_count=1)
        )

    if margin_agg.empty and eod_agg.empty:
        return empty_out

    # 以行情和融资融券明细中实际出现的证券-交易日为观察范围。
    # 非两融标的会因缺少融资数据而保留为缺失值。
    keys = pd.concat(
        [
            eod_agg[["date", "instrument"]],
            margin_agg[["date", "instrument"]],
        ],
        ignore_index=True,
    ).drop_duplicates()

    panel = keys.merge(
        eod_agg, on=["date", "instrument"], how="left", sort=False
    )
    panel = panel.merge(
        margin_agg, on=["date", "instrument"], how="left", sort=False
    )

    panel["factor"] = (
        (panel["margin_buy"] - panel["margin_repay"]) / panel["turnover"]
    )
    panel["factor"] = pd.to_numeric(panel["factor"], errors="coerce")

    invalid = (
        panel["turnover"].isna()
        | (panel["turnover"] <= 0)
        | panel["margin_buy"].isna()
        | panel["margin_repay"].isna()
    )
    panel.loc[invalid, "factor"] = float("nan")
    panel["factor"] = panel["factor"].where(
        panel["factor"].notna()
        & (panel["factor"].abs() != float("inf")),
        float("nan"),
    )

    out = panel[["date", "instrument", "factor"]].copy()
    out = out.sort_values(["date", "instrument"]).reset_index(drop=True)
    out["factor"] = pd.to_numeric(out["factor"], errors="coerce")
    return out
