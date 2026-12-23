# 逻辑构造；使用配套 Wind SQL 的输出。
# 假设/待确认：公告标题关键词匹配是海外拓展进展的代理，可能包含非实质性或重复公告。
# 假设/待确认：海外公告披露频率和公司规模会影响计数，计数高低不完全等同于境外收入金额。
# 假设/待确认：无匹配公告按0处理，但若股票完全不在公告表覆盖则缺失。
# 假设/待确认：不验证公告后境外收入实现，20日窗口为研究约定。
# 假设/待确认：不构成收益保证。

import pandas as pd


def compute_OverseasExpansionAnnouncementIntensity(df):
    """
    计算海外拓展公告强度因子。

    因子口径：
    对每只公告表覆盖的 A 股股票，在每个 2020-01-01 起的 A 股交易日，
    统计公告日期位于该日及前 19 个 A 股交易日（共 20 个交易日）区间内的公告条数；
    公告标题包含关键词集合 {海外, 境外, 出口, 海外客户, 出货} 之一即计数。
    窗口内无匹配公告计 0；min_periods=1；不插值、不衰减。
    公告日期早于 2020-01-01 的记录不参与窗口计数。
    仅当股票在公告表中完全没有任何有效记录时缺失。

    返回列：date、instrument、factor。
    """

    required_columns = {
        "AShareAnnInf": [
            "s_info_windcode",
            "ann_dt",
            "n_info_title",
            "n_info_fcode",
        ],
        "AShareCalendar": ["trade_days"],
    }

    # 检查输入表与字段是否齐备，不修改传入的 df。
    for table_name, columns in required_columns.items():
        if table_name not in df or df[table_name] is None:
            raise ValueError(f"缺少输入表：{table_name}")
        missing_cols = [col for col in columns if col not in df[table_name].columns]
        if missing_cols:
            raise ValueError(f"输入表 {table_name} 缺少字段：{missing_cols}")

    def _parse_date(series):
        """将 Wind 日期列稳健地解析为按日归一化的 pandas 日期时间。"""
        if pd.api.types.is_datetime64_any_dtype(series):
            parsed = series.copy()
        else:
            text = series.astype("string").str.strip()
            # 兼容形如 20200102.0 的数值转换结果。
            text = text.str.replace(r"\.0$", "", regex=True)
            parsed = pd.to_datetime(text, errors="coerce", format="mixed")

        # 去除时区，统一为无时区的日频日期。
        if isinstance(parsed.dtype, pd.DatetimeTZDtype):
            parsed = parsed.dt.tz_localize(None)
        elif parsed.dtype == object:
            parsed = pd.to_datetime(parsed, errors="coerce", utc=True)
            parsed = parsed.dt.tz_convert(None)

        return parsed.dt.normalize()

    # 交易日历：保留全部交易日，用于确定 20 个 A 股交易日窗口。
    cal = df["AShareCalendar"][["trade_days"]].copy()
    cal["trade_days"] = _parse_date(cal["trade_days"])
    cal = (
        cal.dropna(subset=["trade_days"])
        .drop_duplicates(subset=["trade_days"])
        .sort_values("trade_days")
        .reset_index(drop=True)
    )
    if cal.empty:
        return pd.DataFrame(columns=["date", "instrument", "factor"])

    # 每个交易日对应的 20 日窗口起点（含该日及前 19 个交易日）。
    # 日历起始不足 19 日时，min_periods=1，使用日历中已有的最早交易日。
    cal["window_start_date"] = cal["trade_days"].shift(19)
    cal["window_start_date"] = cal["window_start_date"].fillna(
        cal["trade_days"].iloc[0]
    )

    cutoff_date = pd.Timestamp("2020-01-01")
    obs = cal.loc[
        cal["trade_days"] >= cutoff_date,
        ["trade_days", "window_start_date"],
    ].copy()
    obs = obs.rename(columns={"trade_days": "date"})
    if obs.empty:
        return pd.DataFrame(columns=["date", "instrument", "factor"])

    observation_dates = obs["date"].to_numpy()
    window_start_dates = obs["window_start_date"].to_numpy()

    # 公告表：仅保留有效证券代码，用于确定公告表覆盖的股票范围。
    ann = df["AShareAnnInf"][
        ["s_info_windcode", "ann_dt", "n_info_title", "n_info_fcode"]
    ].copy()
    ann["instrument"] = ann["s_info_windcode"].astype("string").str.strip()
    ann["ann_date"] = _parse_date(ann["ann_dt"])

    valid_code_mask = ann["instrument"].notna() & (ann["instrument"] != "")
    ann_valid = ann.loc[valid_code_mask].copy()
    if ann_valid.empty:
        return pd.DataFrame(columns=["date", "instrument", "factor"])

    ann_valid["instrument"] = ann_valid["instrument"].astype(str)
    covered_instruments = sorted(ann_valid["instrument"].unique().tolist())

    # 公告标题关键词匹配：任一固定关键词出现即计数一次。
    keyword_pattern = r"海外|境外|出口|海外客户|出货"
    title_text = ann_valid["n_info_title"].astype("string")
    matched_title = title_text.str.contains(
        keyword_pattern, regex=True, na=False
    )

    # 2020-01-01 前公告不参与窗口计数，避免读取窗口外历史公告。
    events = ann_valid.loc[
        matched_title
        & ann_valid["ann_date"].notna()
        & (ann_valid["ann_date"] >= cutoff_date),
        ["instrument", "ann_date"],
    ].copy()

    # 按证券整理匹配公告日期，保持升序，供窗口计数使用。
    events = events.sort_values(["instrument", "ann_date"]).reset_index(drop=True)
    event_dict = {}
    if not events.empty:
        for inst, group in events.groupby("instrument", sort=False):
            event_dict[inst] = group["ann_date"].to_numpy()

    # 对每只公告表覆盖的股票，计算每个观察日的 20 交易日窗口计数。
    factor_dict = {}
    n_obs = len(observation_dates)
    for inst in covered_instruments:
        if inst in event_dict:
            event_dates = event_dict[inst]
            event_index = pd.Index(event_dates)
            right_idx = event_index.searchsorted(
                observation_dates, side="right"
            )
            left_idx = event_index.searchsorted(
                window_start_dates, side="left"
            )
            counts = right_idx - left_idx
        else:
            counts = pd.Series(0, index=range(n_obs)).to_numpy()
        factor_dict[inst] = counts

    # 构建日频宽表并转为长表。
    result = pd.DataFrame(factor_dict, index=obs["date"])
    result = result.reset_index().melt(
        id_vars="date", var_name="instrument", value_name="factor"
    )
    result = result.sort_values(["date", "instrument"]).reset_index(drop=True)

    # 计数转为浮点并进行有限值检查；非有限值保留为 NaN。
    result["factor"] = pd.to_numeric(
        result["factor"], errors="coerce"
    ).astype(float)
    result["factor"] = result["factor"].where(
        result["factor"].abs() < float("inf")
    )

    return result[["date", "instrument", "factor"]]
