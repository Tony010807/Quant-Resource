# 逻辑构造；使用配套 Wind SQL 的输出。
# 假设/待确认：行业收益离散度被用作轮动速度代理，可能同时受市场波动影响；未额外加入波动率控制以避免无关变量。
# 假设/待确认：行业分类为低频归属数据，但实际驱动因子变化的是每日行业收益。
# 假设/待确认：行业数量不足5个或历史不足时ROTATION_SPEED_5D缺失，不填充。

import pandas as pd


def _to_datetime(series: pd.Series) -> pd.Series:
    """将常见 Wind 日期格式统一转换为 pandas datetime，无法解析的保留 NaT。"""
    s = series.copy()
    if pd.api.types.is_datetime64_any_dtype(s):
        return pd.to_datetime(s, errors="coerce")
    if pd.api.types.is_numeric_dtype(s):
        s = s.round().astype("Int64").astype("string")
    else:
        s = s.astype("string")
    return pd.to_datetime(s.astype(object), errors="coerce")


def compute_HighRotationMomentumReversal(df):
    """
    HighRotationMomentumReversal 因子。

    公式：
        -INDUSTRY_MOMENTUM_20D(DAILY_RETURN, INDUSTRY_CODE)
        * ROTATION_SPEED_5D(DAILY_RETURN, INDUSTRY_CODE)

    口径：
    1. 个股日收益由 Wind 日涨跌幅转换为小数；依据交易状态将停牌日收益置为缺失。
    2. 行业归属按 entry_dt/remove_dt 区间对齐到每个股票交易日。
    3. 先对行业内有效个股日收益等权平均，得到行业日收益。
    4. 行业动量：行业日收益最近 20 个交易日算术平均，min_periods=15。
    5. 轮动速度：行业日收益最近 5 个交易日算术平均，min_periods=4；
       再在当日所有有效行业间计算样本标准差（ddof=1），至少需要 5 个行业。
    6. 个股因子取所属行业动量与全市场当日轮动速度的反向乘积。
    7. 行业日收益先对齐到交易日历后再滚动，窗口内缺失日计入窗口但受 min_periods 约束。
    """
    required_columns = {
        "AShareEODPrices": [
            "s_info_windcode",
            "trade_dt",
            "s_dq_pctchange",
            "s_dq_tradestatus",
        ],
        "AShareIndustriesClass": [
            "s_info_windcode",
            "wind_ind_code",
            "entry_dt",
            "remove_dt",
        ],
        "AShareCalendar": ["trade_days"],
    }

    # 输入表和字段完整性检查
    for table, cols in required_columns.items():
        if table not in df:
            raise KeyError(f"缺少输入表: {table}")
        missing = [c for c in cols if c not in df[table].columns]
        if missing:
            raise KeyError(f"表 {table} 缺少字段: {missing}")

    empty_result = pd.DataFrame(
        {
            "date": pd.Series(dtype="datetime64[ns]"),
            "instrument": pd.Series(dtype="object"),
            "factor": pd.Series(dtype="float64"),
        }
    )

    # ------------------------------------------------------------------
    # 1. 价格、交易状态与日收益
    # ------------------------------------------------------------------
    prices = df["AShareEODPrices"][required_columns["AShareEODPrices"]].copy()
    prices = prices.dropna(subset=["s_info_windcode"])
    if prices.empty:
        return empty_result

    prices["instrument"] = prices["s_info_windcode"].astype("string").astype(object)
    prices["date"] = _to_datetime(prices["trade_dt"])
    prices = prices.dropna(subset=["date"])
    if prices.empty:
        return empty_result

    # Wind 交易状态：1 为正常交易；其他非空状态视为非正常交易，日收益置缺失。
    # 若状态列全部缺失或找不到正常交易编码，则无法确定停牌口径，按字段缺口报 [MAPPING]。
    status = prices["s_dq_tradestatus"].astype("string").str.strip()
    status = status.str.replace(r"\.0$", "", regex=True)
    if status.dropna().empty:
        raise ValueError("[MAPPING] s_dq_tradestatus 全部缺失，无法确定停牌状态")
    if not status.eq("1").any():
        raise ValueError("[MAPPING] 未找到正常交易状态编码 1，无法确定停牌状态")

    normal_mask = status.eq("1").fillna(False)
    prices["daily_return"] = (
        pd.to_numeric(prices["s_dq_pctchange"], errors="coerce") / 100.0
    )
    prices.loc[~normal_mask, "daily_return"] = float("nan")
    prices["daily_return"] = prices["daily_return"].replace(
        [float("inf"), float("-inf")], float("nan")
    )

    # ------------------------------------------------------------------
    # 2. 交易日历
    # ------------------------------------------------------------------
    calendar = df["AShareCalendar"][required_columns["AShareCalendar"]].copy()
    calendar["date"] = _to_datetime(calendar["trade_days"])
    trade_days = (
        calendar["date"]
        .dropna()
        .drop_duplicates()
        .sort_values()
        .reset_index(drop=True)
    )
    if trade_days.empty:
        return empty_result

    # 严格使用传入交易日历，非交易日价格记录不参与计算。
    prices = prices[prices["date"].isin(trade_days)]
    if prices.empty:
        return empty_result

    # 同一证券同一交易日仅保留一行日收益；重复记录取均值，避免重复加权。
    price_daily = (
        prices.groupby(["date", "instrument"], as_index=False)["daily_return"]
        .mean()
        .sort_values(["date", "instrument"])
        .reset_index(drop=True)
    )

    # ------------------------------------------------------------------
    # 3. 行业归属区间
    # ------------------------------------------------------------------
    inds = df["AShareIndustriesClass"][
        required_columns["AShareIndustriesClass"]
    ].copy()
    inds = inds.dropna(subset=["s_info_windcode"])
    inds["instrument"] = inds["s_info_windcode"].astype("string").astype(object)
    inds["industry_code"] = (
        inds["wind_ind_code"].astype("string").replace("", pd.NA)
    )
    inds["entry_dt"] = _to_datetime(inds["entry_dt"])
    inds["remove_dt"] = _to_datetime(inds["remove_dt"])
    # Wind 常用 99999999 表示尚未结束，统一视为缺失。
    inds.loc[
        inds["remove_dt"] > pd.Timestamp("2100-01-01"), "remove_dt"
    ] = pd.NaT
    inds = inds.dropna(subset=["entry_dt"])

    inds = inds.drop_duplicates(
        subset=["instrument", "entry_dt", "industry_code", "remove_dt"]
    )

    # 同一证券同一 entry_dt 若存在多条不同记录，无法依赖返回顺序确定版本，
    # 按字段缺口处理：该生效日行业设为缺失。
    if not inds.empty:
        dup_mask = inds.duplicated(subset=["instrument", "entry_dt"], keep=False)
        if dup_mask.any():
            conflict = inds.loc[
                dup_mask, ["instrument", "entry_dt"]
            ].drop_duplicates()
            conflict["_conflict"] = True
            inds = inds.merge(
                conflict, on=["instrument", "entry_dt"], how="left"
            )
            inds["_conflict"] = inds["_conflict"].fillna(False).astype(bool)
            inds.loc[inds["_conflict"], "industry_code"] = pd.NA
            inds.loc[inds["_conflict"], "remove_dt"] = pd.NaT
            inds = inds.drop(columns=["_conflict"])
            inds = inds.drop_duplicates(
                subset=["instrument", "entry_dt"], keep="first"
            )

    inds = inds.sort_values(["entry_dt", "instrument"]).reset_index(drop=True)

    # ------------------------------------------------------------------
    # 4. 为价格日记录对齐有效行业
    # ------------------------------------------------------------------
    if inds.empty:
        price_ind = price_daily.copy()
        price_ind["industry_code"] = pd.NA
        price_ind["remove_dt"] = pd.NaT
    else:
        price_ind = pd.merge_asof(
            price_daily.sort_values(["date", "instrument"]),
            inds,
            left_on="date",
            right_on="entry_dt",
            by="instrument",
            direction="backward",
            allow_exact_matches=True,
        )
        # 行业区间采用 [entry_dt, remove_dt)，remove_dt 缺失表示仍在有效区间。
        valid_ind = price_ind["remove_dt"].isna() | (
            price_ind["date"] < price_ind["remove_dt"]
        )
        price_ind.loc[~valid_ind, "industry_code"] = pd.NA

    price_ind = price_ind[
        ["date", "instrument", "daily_return", "industry_code"]
    ].copy()
    price_ind["industry_code"] = price_ind["industry_code"].astype("string")

    # ------------------------------------------------------------------
    # 5. 行业日收益
    # ------------------------------------------------------------------
    industry_ret = (
        price_ind.dropna(subset=["industry_code", "daily_return"])
        .groupby(["date", "industry_code"], as_index=False)["daily_return"]
        .mean()
        .rename(columns={"daily_return": "industry_return"})
    )
    industry_ret["industry_code"] = industry_ret["industry_code"].astype("string")

    # 输出日期范围由价格数据可用区间与交易日历共同确定，不硬编码固定起始日。
    min_date = price_daily["date"].min()
    max_date = price_daily["date"].max()
    out_dates = trade_days[
        (trade_days >= min_date) & (trade_days <= max_date)
    ].reset_index(drop=True)
    if out_dates.empty:
        return empty_result

    # ------------------------------------------------------------------
    # 6. 行业日收益对齐交易日历后滚动
    # ------------------------------------------------------------------
    industries = (
        price_ind["industry_code"].dropna().astype("string").unique()
    )
    if len(industries) == 0:
        out = price_ind[["date", "instrument"]].copy()
        out["factor"] = float("nan")
        out = out[out["date"].isin(out_dates)]
        out = (
            out[["date", "instrument", "factor"]]
            .sort_values(["date", "instrument"])
            .reset_index(drop=True)
        )
        return out

    industry_panel = pd.MultiIndex.from_product(
        [industries, out_dates], names=["industry_code", "date"]
    ).to_frame(index=False)
    industry_panel["industry_code"] = industry_panel["industry_code"].astype(
        "string"
    )
    industry_panel = industry_panel.merge(
        industry_ret, on=["date", "industry_code"], how="left"
    )
    industry_panel = industry_panel.sort_values(
        ["industry_code", "date"]
    ).reset_index(drop=True)

    # 行业动量：最近 20 个交易日算术平均，min_periods=15。
    industry_panel["industry_momentum_20d"] = (
        industry_panel.groupby("industry_code")["industry_return"]
        .transform(lambda s: s.rolling(window=20, min_periods=15).mean())
    )

    # 行业 5 日均收益：最近 5 个交易日算术平均，min_periods=4。
    industry_panel["industry_ret_5d"] = (
        industry_panel.groupby("industry_code")["industry_return"]
        .transform(lambda s: s.rolling(window=5, min_periods=4).mean())
    )

    # ------------------------------------------------------------------
    # 7. 行业间轮动速度
    # ------------------------------------------------------------------
    rot = (
        industry_panel.groupby("date", as_index=False)
        .agg(
            rot_std=("industry_ret_5d", "std"),
            rot_count=("industry_ret_5d", "count"),
        )
    )
    # std 默认 ddof=1；至少 5 个有效行业才保留轮动速度。
    rot["rotation_speed_5d"] = rot["rot_std"].where(rot["rot_count"] >= 5)
    rot = rot[["date", "rotation_speed_5d"]]

    industry_mom = industry_panel[
        ["date", "industry_code", "industry_momentum_20d"]
    ].copy()

    # ------------------------------------------------------------------
    # 8. 合并到个股并计算因子
    # ------------------------------------------------------------------
    out = price_ind.merge(
        industry_mom, on=["date", "industry_code"], how="left"
    )
    out = out.merge(rot, on="date", how="left")

    out["factor"] = (
        -out["industry_momentum_20d"] * out["rotation_speed_5d"]
    )

    # 个股当日无有效日收益或无有效行业归属时，因子保留缺失。
    invalid_entity = out["daily_return"].isna() | out["industry_code"].isna()
    out.loc[invalid_entity, "factor"] = float("nan")
    out["factor"] = out["factor"].replace(
        [float("inf"), float("-inf")], float("nan")
    )

    out = out[out["date"].isin(out_dates)]
    out = (
        out[["date", "instrument", "factor"]]
        .sort_values(["date", "instrument"])
        .reset_index(drop=True)
    )
    return out
