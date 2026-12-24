# 逻辑构造；使用配套 Wind SQL 的输出。
# 假设/待确认：仅当PE_TTM为正且行业分类有效时计算，负值或缺失保留缺失。
# 假设/待确认：行业分类使用中信行业代码，并按生效日期匹配观察日有效归属。
# 假设/待确认：行业组内正PE_TTM股票数少于5只时信号缺失，不填充。
# 假设/待确认：不将案例公司、可比公司名单或固定行业样本作为筛选条件或计算常量。

import pandas as pd


def _parse_wind_date(s):
    """将 Wind 日期列稳妥转换为 pandas datetime，无法解析的日期转为 NaT。"""
    if pd.api.types.is_datetime64_any_dtype(s):
        return pd.to_datetime(s, errors="coerce")

    s_str = s.astype("string").str.strip()
    s_str = s_str.str.replace(r"\.0$", "", regex=True)
    s_str = s_str.mask(s_str.isin(["", "nan", "None", "<NA>"]))

    dt = pd.to_datetime(s_str, format="%Y%m%d", errors="coerce")
    mask = dt.isna() & s_str.notna()
    if mask.any():
        dt2 = pd.to_datetime(s_str[mask], errors="coerce")
        dt.loc[mask] = dt2
    return pd.to_datetime(dt, errors="coerce")


def _to_code(s):
    """将证券代码统一为去空格字符串，并保留缺失。"""
    out = s.astype("string").str.strip()
    out = out.mask(out.isin(["", "nan", "None", "<NA>"]))
    return out


def compute_IndustryRelativePEDiscount(df):
    """
    计算行业相对 PE 折价因子。

    公式：
        IND_MEDIAN(PE_TTM, INDUSTRY_CODE) / PE_TTM - 1

    口径：
        1. PE_TTM 为当日收盘后估值数据，仅 PE_TTM > 0 的股票参与行业截面中位数；
        2. 行业分类使用中信行业代码，并按 entry_dt 向后对齐观察日，
           同时检查 remove_dt 是否覆盖观察日；
        3. 行业组内有效正 PE_TTM 股票数少于 5 只时，行业中位数与因子均缺失；
        4. 不填充、不回填，非有限值转为 NaN。
    """
    required_columns = {
        "AShareEODDerivativeIndicator": [
            "s_info_windcode",
            "trade_dt",
            "s_val_pe_ttm",
        ],
        "AShareIndustriesClassCITICS": [
            "s_info_windcode",
            "citics_ind_code",
            "entry_dt",
            "remove_dt",
            "cur_sign",
        ],
        "AShareCalendar": ["trade_days"],
    }

    if not isinstance(df, dict):
        raise ValueError("输入 df 必须为字典")

    # 检查表与字段是否齐备。
    for table, cols in required_columns.items():
        if table not in df:
            raise ValueError(f"缺少表: {table}")
        if not isinstance(df[table], pd.DataFrame):
            raise ValueError(f"表 {table} 不是 DataFrame")
        missing = [c for c in cols if c not in df[table].columns]
        if missing:
            raise ValueError(f"表 {table} 缺少列: {missing}")

    # 使用独立工作表，避免修改传入数据。
    val = df["AShareEODDerivativeIndicator"].copy()
    ind = df["AShareIndustriesClassCITICS"].copy()
    cal = df["AShareCalendar"].copy()

    # 严格使用传入的 A 股交易日历建立观察日序列。
    cal["trade_days"] = _parse_wind_date(cal["trade_days"])
    cal_days = (
        cal["trade_days"]
        .dropna()
        .drop_duplicates()
        .sort_values()
        .reset_index(drop=True)
    )

    if cal_days.empty:
        return pd.DataFrame(columns=["date", "instrument", "factor"])

    # 日频估值数据：每只股票每日收盘后的 PE_TTM。
    val["date"] = _parse_wind_date(val["trade_dt"])
    val["instrument"] = _to_code(val["s_info_windcode"])
    val["pe"] = pd.to_numeric(val["s_val_pe_ttm"], errors="coerce")
    val["pe"] = val["pe"].where(
        ~val["pe"].isin([float("inf"), float("-inf")])
    )
    val = val.dropna(subset=["date", "instrument"])

    # 仅保留传入交易日历上的估值观测。
    val = val[val["date"].isin(cal_days)]
    if val.empty:
        return pd.DataFrame(columns=["date", "instrument", "factor"])

    # 同一证券同一交易日最多保留一条日频估值记录。
    val = val.sort_values(["date", "instrument"]).drop_duplicates(
        ["date", "instrument"], keep="last"
    )

    # 中信行业分类区间数据。
    ind["instrument"] = _to_code(ind["s_info_windcode"])
    ind["entry_date"] = _parse_wind_date(ind["entry_dt"])
    ind["remove_date"] = _parse_wind_date(ind["remove_dt"])
    ind["industry"] = ind["citics_ind_code"].astype("string").str.strip()
    ind["industry"] = ind["industry"].mask(
        ind["industry"].isin(["", "nan", "None", "<NA>"])
    )
    ind = ind.dropna(subset=["instrument", "entry_date"])

    # 同一证券同一生效日若存在多条记录，保留 remove_date 最晚的一条，
    # 避免依赖查询返回顺序。
    ind = ind.sort_values(
        ["entry_date", "instrument", "remove_date"], na_position="last"
    )
    ind = ind.drop_duplicates(["instrument", "entry_date"], keep="last")

    # 按证券和观察日向后对齐最近一次生效的行业分类。
    panel = val[["date", "instrument", "pe"]].copy()
    panel = panel.sort_values(["date", "instrument"])

    ind_sorted = ind[
        ["instrument", "entry_date", "remove_date", "industry"]
    ].sort_values(["entry_date", "instrument"])

    merged = pd.merge_asof(
        panel,
        ind_sorted,
        left_on="date",
        right_on="entry_date",
        by="instrument",
        direction="backward",
    )

    # remove_dt 缺失或观察日早于 remove_dt 时，行业分类有效。
    active = merged["remove_date"].isna() | (
        merged["date"] < merged["remove_date"]
    )
    merged["industry"] = merged["industry"].where(active)

    # 行业中位数仅纳入 PE_TTM > 0 且行业有效的股票。
    base = merged[["date", "instrument", "industry", "pe"]].copy()
    valid_pe = (
        base["pe"].notna()
        & (base["pe"] > 0)
        & base["industry"].notna()
    )
    base_valid = base.loc[valid_pe]

    if base_valid.empty:
        merged["factor"] = float("nan")
    else:
        agg = (
            base_valid.groupby(["date", "industry"], dropna=True)["pe"]
            .agg(["count", "median"])
            .reset_index()
        )
        # 组内有效正 PE_TTM 股票数少于 5 只时，行业中位数缺失。
        agg["industry_median"] = agg["median"].where(agg["count"] >= 5)

        merged = merged.merge(
            agg[["date", "industry", "industry_median"]],
            on=["date", "industry"],
            how="left",
        )

        factor = merged["industry_median"] / merged["pe"] - 1.0
        valid_factor = (
            merged["pe"].notna()
            & (merged["pe"] > 0)
            & merged["industry"].notna()
            & merged["industry_median"].notna()
        )
        factor = factor.where(valid_factor)
        factor = factor.where(
            ~factor.isin([float("inf"), float("-inf")])
        )
        merged["factor"] = factor

    out = merged[["date", "instrument", "factor"]].copy()
    out = out.dropna(subset=["date", "instrument"])
    out = out.sort_values(["date", "instrument"]).drop_duplicates(
        ["date", "instrument"], keep="last"
    )
    out = out.reset_index(drop=True)
    return out
