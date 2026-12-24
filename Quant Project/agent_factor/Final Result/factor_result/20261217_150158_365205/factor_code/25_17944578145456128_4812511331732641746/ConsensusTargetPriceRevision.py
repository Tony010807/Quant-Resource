# 逻辑构造；使用配套 Wind SQL 的输出。
# 假设/待确认：一致目标价修订能够代理盈利预测上修和合理市值区间上移带来的预期收益空间
# 假设/待确认：不复制原文DCF参数、合理市值区间和推荐评级，只保留目标价修订机制
# 假设/待确认：目标价可能受分析师乐观偏差、羊群效应和非基本面因素影响，属于代理变量局限
# 假设/待确认：无分析师覆盖或历史目标价缺失时保留缺失，不进行填充

import pandas as pd


def _parse_wind_dates(s):
    """将 Wind 日期列解析为按日归一化的 pandas 日期序列，保留原始索引。"""
    s = pd.Series(s).copy()
    if pd.api.types.is_datetime64_any_dtype(s):
        return pd.to_datetime(s, errors="coerce").dt.normalize()

    ss = s.astype("string").str.strip()
    ss = ss.mask(ss.isin(["", "None", "nan", "NaT"]))

    parsed = pd.to_datetime(ss, format="%Y%m%d", errors="coerce")
    mask = parsed.isna() & ss.notna()
    if mask.any():
        parsed_fallback = pd.to_datetime(ss.loc[mask], format="mixed", errors="coerce")
        parsed.loc[mask] = parsed_fallback

    return parsed.dt.normalize()


def compute_ConsensusTargetPriceRevision(df):
    """
    计算一致目标价 20 个交易日修订率因子。

    因子定义：
        (CONSENSUS_TARGET_PRICE - LAG(CONSENSUS_TARGET_PRICE, 20))
        / LAG(CONSENSUS_TARGET_PRICE, 20)

    计算口径：
    - CONSENSUS_TARGET_PRICE 由 AShareStockRatingConsus.s_est_price 按评级发布日期对齐到日频快照；
    - 仅保留目标价机构数 s_est_priceinstnum 为正的记录，零覆盖或无效覆盖不视为有效一致目标价；
    - 同一股票同一评级日期如有多条有效记录，取算术平均形成该日一致目标价；
    - 无新目标价调整时沿用最近可得一致目标价，最后一条有效目标价持续向后填充至交易日历末端；
    - LAG 按股票分组、交易日排序取 20 个交易日前值；
    - 历史窗口不足、分母缺失或为零时因子保留 NaN，非有限值转为 NaN。
    """
    required_columns = {
        "AShareStockRatingConsus": [
            "s_info_windcode",
            "rating_dt",
            "s_est_price",
            "s_est_priceinstnum",
            "s_wrating_instnum",
        ],
        "AShareCalendar": ["trade_days"],
    }

    missing_tables = [t for t in required_columns if t not in df]
    if missing_tables:
        raise KeyError(f"缺少输入表: {missing_tables}")

    for table, columns in required_columns.items():
        missing_cols = [c for c in columns if c not in df[table].columns]
        if missing_cols:
            raise KeyError(f"表 {table} 缺少列: {missing_cols}")

    empty_output = pd.DataFrame(
        {
            "date": pd.Series(dtype="datetime64[ns]"),
            "instrument": pd.Series(dtype="object"),
            "factor": pd.Series(dtype="float64"),
        }
    )

    rating_src = df["AShareStockRatingConsus"].copy(deep=True)
    calendar_src = df["AShareCalendar"].copy(deep=True)

    # 建立严格来自 AShareCalendar 的交易日序列。
    calendar = calendar_src[["trade_days"]].copy()
    calendar["date"] = _parse_wind_dates(calendar["trade_days"])
    calendar_dates = (
        calendar.loc[calendar["date"].notna(), "date"]
        .drop_duplicates()
        .sort_values()
        .reset_index(drop=True)
    )
    if calendar_dates.empty:
        return empty_output

    # 解析评级汇总表，构造有效覆盖记录。
    rating = rating_src.copy()
    rating["instrument"] = rating["s_info_windcode"].astype("string").str.strip()
    rating["rating_dt"] = _parse_wind_dates(rating["rating_dt"])
    rating["s_est_price"] = pd.to_numeric(rating["s_est_price"], errors="coerce")
    est_inst_num = pd.to_numeric(rating["s_est_priceinstnum"], errors="coerce")

    valid_instrument = rating["instrument"].notna() & rating["instrument"].ne("")
    valid_price = (
        rating["s_est_price"].notna()
        & ~rating["s_est_price"].isin([float("inf"), float("-inf")])
    )
    # 仅按目标价覆盖条件过滤：目标价机构数必须为正。
    valid_coverage = est_inst_num.gt(0)
    valid_rating = (
        valid_instrument
        & rating["rating_dt"].notna()
        & valid_price
        & valid_coverage
    )

    rating = rating.loc[valid_rating, ["instrument", "rating_dt", "s_est_price"]].copy()
    if rating.empty:
        return empty_output

    # 同一股票同一评级日期先归并为单条一致目标价，避免依赖输入返回顺序。
    rating = (
        rating.groupby(["instrument", "rating_dt"], as_index=False, sort=False)["s_est_price"]
        .mean()
        .sort_values(["rating_dt", "instrument"])
        .reset_index(drop=True)
    )
    rating["instrument"] = rating["instrument"].astype("object")

    # 每只股票的首条有效评级日期，映射到首个可得交易日。
    intervals = rating.groupby("instrument", as_index=False, sort=False).agg(
        first_valid=("rating_dt", "min")
    )

    calendar_trade = calendar_dates.rename("trade_day").to_frame()
    first_map = pd.merge_asof(
        intervals.sort_values("first_valid"),
        calendar_trade.sort_values("trade_day"),
        left_on="first_valid",
        right_on="trade_day",
        direction="forward",
    ).rename(columns={"trade_day": "first_trade"})

    intervals = first_map[["instrument", "first_trade"]].dropna(subset=["first_trade"]).copy()
    if intervals.empty:
        return empty_output

    # 计算每只股票在交易日历中的起始位置，并生成从起始日到日历末端的日频观察序列。
    calendar_index = pd.Index(calendar_dates)
    start_idx = calendar_index.searchsorted(intervals["first_trade"], side="left")
    n_days = len(calendar_dates)
    counts = n_days - start_idx
    valid_counts = counts > 0

    intervals = intervals.loc[valid_counts].copy()
    start_idx = start_idx[valid_counts]
    counts = counts[valid_counts]
    if intervals.empty:
        return empty_output

    intervals["date_idx"] = [list(range(int(s), n_days)) for s in start_idx]
    panel = intervals[["instrument", "date_idx"]].explode("date_idx", ignore_index=True)
    panel["date_idx"] = panel["date_idx"].astype(int)
    panel["date"] = calendar_dates.to_numpy()[panel["date_idx"].to_numpy()]
    panel = panel[["date", "instrument"]].copy()
    panel["instrument"] = panel["instrument"].astype("object")
    panel = panel.sort_values(["date", "instrument"]).reset_index(drop=True)

    # 按观察日向后取最近已发布且有效的目标价；无新调整时沿用最近值。
    panel = pd.merge_asof(
        panel.sort_values(["date", "instrument"]),
        rating.sort_values(["rating_dt", "instrument"]),
        left_on="date",
        right_on="rating_dt",
        by="instrument",
        direction="backward",
        allow_exact_matches=True,
    )

    # 按股票分组、交易日排序计算 20 个交易日前的值。
    panel = panel.sort_values(["instrument", "date"]).reset_index(drop=True)
    panel["lag20"] = panel.groupby("instrument", sort=False)["s_est_price"].shift(20)

    denominator = panel["lag20"]
    factor = (panel["s_est_price"] - denominator) / denominator
    factor = factor.mask(denominator.isna() | denominator.eq(0))
    factor = factor.mask(factor.isin([float("inf"), float("-inf")]))
    panel["factor"] = factor

    out = panel[["date", "instrument", "factor"]].copy()
    out = out.sort_values(["date", "instrument"]).reset_index(drop=True)
    out["date"] = pd.to_datetime(out["date"], errors="coerce").dt.normalize()
    out["instrument"] = out["instrument"].astype("object")
    out["factor"] = pd.to_numeric(out["factor"], errors="coerce").astype("float64")
    out = out.dropna(subset=["date", "instrument"]).copy()
    out = out.drop_duplicates(["date", "instrument"], keep="last")

    return out[["date", "instrument", "factor"]]
