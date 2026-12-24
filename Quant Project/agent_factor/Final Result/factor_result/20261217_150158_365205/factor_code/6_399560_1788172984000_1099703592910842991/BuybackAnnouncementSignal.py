# 逻辑构造；使用配套 Wind SQL 的输出。
# 假设/待确认：以公告事件存在性代理回购信号强度；未使用回购金额和价格上限，因Wind索引无结构化回购字段。
# 假设/待确认：20日窗口为研究约定；公告文本识别可能遗漏或误判。
# 假设/待确认：事件标志不区分回购用于股权激励还是其他用途，若公告栏目可区分则优先股权激励用途。

import pandas as pd


def _parse_date_series(series: pd.Series) -> pd.Series:
    """将 Wind 日期列解析为规范化的日频时间戳。"""
    if pd.api.types.is_datetime64_any_dtype(series):
        return series.dt.normalize()

    s = series.astype("string").str.strip()
    s = s.str.replace(r"\.0$", "", regex=True)

    result = pd.Series(pd.NaT, index=s.index, dtype="datetime64[ns]")
    formats = [
        "%Y%m%d",
        "%Y-%m-%d",
        "%Y/%m/%d",
        "%Y-%m-%d %H:%M:%S",
        "%Y/%m/%d %H:%M:%S",
    ]
    for fmt in formats:
        mask = result.isna() & s.notna()
        if not mask.any():
            break
        parsed = pd.to_datetime(s[mask], format=fmt, errors="coerce")
        result.loc[mask] = parsed
    return result.dt.normalize()


def _empty_output() -> pd.DataFrame:
    """返回符合因子输出格式的空表。"""
    return pd.DataFrame(
        {
            "date": pd.Series(dtype="datetime64[ns]"),
            "instrument": pd.Series(dtype="object"),
            "factor": pd.Series(dtype="float64"),
        }
    )


def compute_BuybackAnnouncementSignal(df):
    """
    计算回购公告信号因子 BuybackAnnouncementSignal。

    因子定义：
    - 从 AShareAnnInf 中识别公告标题包含“回购”的股份回购公告；
    - 公告按披露日期对齐到其后的首个交易日；
    - 对每只股票构造日度 BUYBACK_ANNOUNCEMENT_FLAG，公告日取 1，其余有公告覆盖的交易日取 0；
    - 按股票分组，对过去 20 个交易日（含观察日）的标志取滚动最大值，min_periods=1；
    - 股票在首次出现公告前视为尚未形成公告覆盖，因子保留缺失值；
    - 仅输出 2020-01-01 起的 A 股交易日。
    """
    required_columns = {
        "AShareAnnInf": [
            "s_info_windcode",
            "ann_dt",
            "n_info_title",
            "n_info_fcode",
            "n_info_ftxt",
        ],
        "AShareCalendar": ["trade_days"],
    }

    # 检查输入表和字段是否齐备。
    for table, cols in required_columns.items():
        if table not in df:
            raise KeyError(f"缺少输入表: {table}")
        missing = [c for c in cols if c not in df[table].columns]
        if missing:
            raise KeyError(f"输入表 {table} 缺少字段: {missing}")

    # 使用独立副本，保持传入数据不变。
    ann = df["AShareAnnInf"][required_columns["AShareAnnInf"]].copy()
    cal = df["AShareCalendar"][required_columns["AShareCalendar"]].copy()

    start_date = pd.Timestamp("2020-01-01")

    # 构建交易日序列。
    cal["trade_days"] = _parse_date_series(cal["trade_days"])
    cal = cal.dropna(subset=["trade_days"]).drop_duplicates(subset=["trade_days"])
    cal = cal[cal["trade_days"] >= start_date].sort_values("trade_days").reset_index(drop=True)
    if cal.empty:
        return _empty_output()

    trade_days_index = pd.DatetimeIndex(cal["trade_days"], name="date")

    # 解析公告日期，并限制在 2020-01-01 及以后。
    ann["ann_dt"] = _parse_date_series(ann["ann_dt"])
    ann = ann.dropna(subset=["ann_dt", "s_info_windcode"]).copy()
    ann = ann[ann["ann_dt"] >= start_date].copy()
    if ann.empty:
        return _empty_output()

    ann["s_info_windcode"] = ann["s_info_windcode"].astype("string").astype(str)
    instruments = sorted(ann["s_info_windcode"].dropna().unique().tolist())
    if not instruments:
        return _empty_output()

    # 以公告标题中的“回购”作为可判定的文本事件信号。
    # 不使用 n_info_fcode 猜测枚举含义；标题可识别时优先使用标题文本。
    title = ann["n_info_title"].astype("string")
    is_buyback = title.str.contains("回购", na=False)

    buyback_events = ann.loc[is_buyback, ["ann_dt", "s_info_windcode"]].copy()
    buyback_events = buyback_events.dropna().drop_duplicates()
    buyback_events = buyback_events.rename(
        columns={"ann_dt": "event_date", "s_info_windcode": "instrument"}
    )

    # 构造“交易日 × 股票”的事件标志矩阵。
    if buyback_events.empty:
        flag_matrix = pd.DataFrame(
            0, index=trade_days_index, columns=instruments, dtype="int8"
        )
    else:
        trade_cal = pd.DataFrame({"trade_days": trade_days_index})

        # merge_asof 双方必须先按时间键全局升序排列。
        buyback_events = buyback_events.sort_values(
            ["event_date", "instrument"]
        ).reset_index(drop=True)
        trade_cal = trade_cal.sort_values(["trade_days"]).reset_index(drop=True)

        # 将非交易日公告对齐到其后的首个交易日。
        mapped = pd.merge_asof(
            buyback_events,
            trade_cal,
            left_on="event_date",
            right_on="trade_days",
            direction="forward",
        )
        mapped = mapped.dropna(subset=["trade_days"])

        if mapped.empty:
            flag_matrix = pd.DataFrame(
                0, index=trade_days_index, columns=instruments, dtype="int8"
            )
        else:
            event_flag = mapped[["trade_days", "instrument"]].drop_duplicates()
            event_flag = event_flag.rename(columns={"trade_days": "date"})
            event_flag["flag"] = 1

            flag_matrix = event_flag.pivot(
                index="date", columns="instrument", values="flag"
            )
            flag_matrix = flag_matrix.reindex(
                index=trade_days_index, columns=instruments, fill_value=0
            )
            flag_matrix = flag_matrix.fillna(0).astype("int8")
            flag_matrix.index.name = "date"

    flag_matrix.index.name = "date"

    # 每只股票的公告覆盖起点：首次出现公告的日期。
    # 覆盖起点之前保留 NaN，覆盖起点之后缺失公告日按 0 处理。
    first_ann = ann.groupby("s_info_windcode")["ann_dt"].min().reindex(instruments)
    coverage = (
        flag_matrix.index.to_numpy()[:, None]
        >= first_ann.to_numpy()[None, :]
    )
    flag_matrix = flag_matrix.where(coverage)
    flag_matrix.index.name = "date"

    # 过去 20 个交易日滚动最大值，含观察日，min_periods=1。
    factor_matrix = flag_matrix.rolling(window=20, min_periods=1).max()

    out = factor_matrix.reset_index().melt(
        id_vars="date",
        var_name="instrument",
        value_name="factor",
    )
    out = out[["date", "instrument", "factor"]]
    out["instrument"] = out["instrument"].astype(str)
    out["factor"] = pd.to_numeric(out["factor"], errors="coerce").astype("float64")
    out = out.sort_values(["date", "instrument"]).reset_index(drop=True)
    return out
