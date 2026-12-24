# 逻辑构造；使用配套 Wind SQL 的输出。
# 假设/待确认：The original evidence reports index-level 10-year PE percentiles and ERP percentiles. This factor implements the directly observable stock-level valuation-percentile component using PE and PB history; it does not claim to replicate the bond-relative ERP because the provided Wind A-share table index contains no risk-free yield table.
# 假设/待确认：A 750-trading-day window with min_periods=250 is used because the task only reads data from 2020 onward, making a full 10-year stock-level history unavailable for most of the sample.
# 假设/待确认：PE and PB are used together as valuation proxies; non-positive or missing PE/PB are treated as missing rather than winsorized or imputed.
# 假设/待确认：Industry demeaning is used to preserve cross-industry comparability. Industry groups with fewer than 5 valid stocks on an observation date are set missing to avoid unstable group means.
# 假设/待确认：Industry classification is aligned point-in-time using effective dates; no future industry assignment is used.
# 假设/待确认：The factor applies uniformly to all stocks with valid data and does not restrict the universe by index membership, industry, company name, or fixed code list.

import pandas as pd


def compute_IndustryRelativeHistoricalValuationPercentile(df):
    """
    计算行业相对历史估值分位因子。

    因子定义：
        group_demean(
            -0.5 * (percent_rank(PE_TTM, 750) + percent_rank(PB_MRQ, 750)),
            INDUSTRY_CODE
        )

    其中：
        - PE_TTM、PB_MRQ 为每日收盘估值指标，非正或缺失视为缺失；
        - percent_rank 为个股自身 trailing 750 个交易日窗口内的百分位排名，
          含当前日，min_periods=250，升序，较大值排名更高，并列取平均排名；
        - 行业去均值按观察日 point-in-time 行业分类分组，组内有效股票数少于 5 时输出缺失；
        - 仅使用 2020-01-01 及之后的 A 股交易日数据，不向前回填。

    参数：
        df: dict，键为 Wind 原始表名，值为对应原始记录的 DataFrame。

    返回：
        DataFrame，恰好包含 date、instrument、factor 三列，日频。
    """
    required_columns = {
        "AShareEODDerivativeIndicator": [
            "s_info_windcode",
            "trade_dt",
            "s_val_pe_ttm",
            "s_val_pb_new",
        ],
        "AShareIndustriesClass": [
            "s_info_windcode",
            "wind_ind_code",
            "entry_dt",
            "remove_dt",
            "cur_sign",
        ],
        "AShareCalendar": ["trade_days"],
    }

    # 检查输入表和列是否齐备
    for table, cols in required_columns.items():
        if table not in df:
            raise ValueError(f"缺少输入表: {table}")
        missing_cols = [c for c in cols if c not in df[table].columns]
        if missing_cols:
            raise ValueError(f"表 {table} 缺少列: {missing_cols}")

    # 独立工作表，避免修改传入数据
    eod = df["AShareEODDerivativeIndicator"].copy()
    industry = df["AShareIndustriesClass"].copy()
    calendar = df["AShareCalendar"].copy()

    # 交易日历：仅保留 2020-01-01 及之后的 A 股交易日
    calendar["trade_days"] = pd.to_datetime(
        calendar["trade_days"], errors="coerce"
    ).dt.normalize()
    trade_days = (
        calendar["trade_days"]
        .dropna()
        .drop_duplicates()
        .sort_values()
        .reset_index(drop=True)
    )
    trade_days = trade_days[trade_days >= pd.Timestamp("2020-01-01")].reset_index(
        drop=True
    )
    if trade_days.empty:
        return pd.DataFrame(columns=["date", "instrument", "factor"])

    # 日频估值数据
    eod["trade_dt"] = pd.to_datetime(eod["trade_dt"], errors="coerce").dt.normalize()
    # 先剔除缺失键，再转字符串，避免缺失值变成字符串 'nan'
    eod = eod.dropna(subset=["s_info_windcode", "trade_dt"]).copy()
    eod["s_info_windcode"] = eod["s_info_windcode"].astype(str)
    eod.loc[eod["s_info_windcode"] == "nan", "s_info_windcode"] = pd.NA
    eod = eod.dropna(subset=["s_info_windcode"])
    eod = eod[eod["trade_dt"] >= pd.Timestamp("2020-01-01")].copy()

    eod["s_val_pe_ttm"] = pd.to_numeric(eod["s_val_pe_ttm"], errors="coerce")
    eod["s_val_pb_new"] = pd.to_numeric(eod["s_val_pb_new"], errors="coerce")

    # 非正估值视为缺失
    eod.loc[eod["s_val_pe_ttm"] <= 0, "s_val_pe_ttm"] = float("nan")
    eod.loc[eod["s_val_pb_new"] <= 0, "s_val_pb_new"] = float("nan")

    # 同一证券同一交易日保留唯一记录
    eod = (
        eod.sort_values(["s_info_windcode", "trade_dt"])
        .drop_duplicates(subset=["s_info_windcode", "trade_dt"], keep="last")
        .rename(columns={"s_info_windcode": "instrument", "trade_dt": "date"})
    )

    instruments = eod["instrument"].dropna().unique()
    if len(instruments) == 0:
        return pd.DataFrame(columns=["date", "instrument", "factor"])

    # 构建日频面板：每个交易日 × 每只证券
    panel = pd.MultiIndex.from_product(
        [trade_days, instruments], names=["date", "instrument"]
    ).to_frame(index=False)
    panel = panel.merge(
        eod[["date", "instrument", "s_val_pe_ttm", "s_val_pb_new"]],
        on=["date", "instrument"],
        how="left",
    )
    panel = panel.sort_values(["instrument", "date"]).reset_index(drop=True)

    # 计算个股自身 trailing 750 交易日窗口内的百分位排名
    pe_rank = (
        panel.groupby("instrument")["s_val_pe_ttm"]
        .rolling(window=750, min_periods=250)
        .rank(method="average", ascending=True)
        .reset_index(level=0, drop=True)
    )
    pe_count = (
        panel.groupby("instrument")["s_val_pe_ttm"]
        .rolling(window=750, min_periods=1)
        .count()
        .reset_index(level=0, drop=True)
    )
    pb_rank = (
        panel.groupby("instrument")["s_val_pb_new"]
        .rolling(window=750, min_periods=250)
        .rank(method="average", ascending=True)
        .reset_index(level=0, drop=True)
    )
    pb_count = (
        panel.groupby("instrument")["s_val_pb_new"]
        .rolling(window=750, min_periods=1)
        .count()
        .reset_index(level=0, drop=True)
    )

    # percent_rank = (average_rank - 1) / (有效观测数 - 1)
    panel["pe_pct"] = (pe_rank - 1.0) / (pe_count - 1.0)
    panel["pb_pct"] = (pb_rank - 1.0) / (pb_count - 1.0)

    # 有效观测数不足 250 时保持缺失
    panel.loc[pe_count < 250, "pe_pct"] = float("nan")
    panel.loc[pb_count < 250, "pb_pct"] = float("nan")

    # 合成估值分位
    panel["combined"] = -0.5 * (panel["pe_pct"] + panel["pb_pct"])

    # 行业分类 point-in-time 处理
    # 先剔除缺失键，再转字符串
    industry = industry.dropna(
        subset=["s_info_windcode", "wind_ind_code", "entry_dt"]
    ).copy()
    industry["s_info_windcode"] = industry["s_info_windcode"].astype(str)
    industry["wind_ind_code"] = industry["wind_ind_code"].astype(str)
    industry.loc[industry["s_info_windcode"] == "nan", "s_info_windcode"] = pd.NA
    industry.loc[industry["wind_ind_code"] == "nan", "wind_ind_code"] = pd.NA
    industry = industry.dropna(subset=["s_info_windcode", "wind_ind_code"]).copy()

    industry["entry_dt"] = pd.to_datetime(
        industry["entry_dt"], errors="coerce"
    ).dt.normalize()
    industry["remove_dt"] = pd.to_datetime(
        industry["remove_dt"], errors="coerce"
    ).dt.normalize()
    industry = industry.dropna(subset=["entry_dt"]).copy()

    # Wind 常见未移除哨兵日期 1900-01-01 视为无移除日期
    industry.loc[
        industry["remove_dt"] <= pd.Timestamp("1900-01-01"), "remove_dt"
    ] = pd.NaT

    # 按 (instrument, entry_dt) 聚合，检测同一生效日多条记录（如不同行业层级）
    # 若同一证券同一生效日存在多条记录，则无法确定 INDUSTRY_CODE，置为缺失
    industry_agg = (
        industry.groupby(["s_info_windcode", "entry_dt"], as_index=False)
        .agg(
            n=("wind_ind_code", "size"),
            wind_ind_code=("wind_ind_code", "first"),
            remove_dt=("remove_dt", "first"),
        )
    )
    industry_agg.loc[industry_agg["n"] > 1, "wind_ind_code"] = pd.NA
    industry_agg = industry_agg.rename(columns={"s_info_windcode": "instrument"})

    # 按观察日匹配最近一次生效的行业分类
    panel = panel.sort_values(["date", "instrument"]).reset_index(drop=True)
    industry_agg = industry_agg.sort_values(["entry_dt", "instrument"]).reset_index(
        drop=True
    )

    panel = pd.merge_asof(
        panel,
        industry_agg,
        left_on="date",
        right_on="entry_dt",
        by="instrument",
        direction="backward",
        allow_exact_matches=True,
    )

    # 仅当观察日处于 [entry_dt, remove_dt) 内时行业有效
    valid_ind = panel["remove_dt"].isna() | (panel["date"] < panel["remove_dt"])
    panel.loc[~valid_ind, "wind_ind_code"] = pd.NA
    panel.loc[panel["entry_dt"].isna(), "wind_ind_code"] = pd.NA
    # 同一生效日多条记录的歧义情况，在有效期内也输出缺失
    panel.loc[panel["n"] > 1, "wind_ind_code"] = pd.NA

    # 行业去均值：每个观察日、每个行业组内减去 combined 的截面均值
    group_stats = (
        panel.dropna(subset=["wind_ind_code"])
        .groupby(["date", "wind_ind_code"])["combined"]
        .agg(["mean", "count"])
        .reset_index()
        .rename(columns={"mean": "ind_mean", "count": "ind_count"})
    )
    panel = panel.merge(group_stats, on=["date", "wind_ind_code"], how="left")

    panel["factor"] = panel["combined"] - panel["ind_mean"]

    # 组内有效股票数少于 5 或行业缺失时输出缺失
    panel.loc[panel["ind_count"] < 5, "factor"] = float("nan")
    panel.loc[panel["wind_ind_code"].isna(), "factor"] = float("nan")

    # 非有限值转为 NaN
    panel["factor"] = panel["factor"].replace(
        [float("inf"), float("-inf")], float("nan")
    )

    # 输出统一日频结果
    result = panel[["date", "instrument", "factor"]].copy()

    # 仅保留有 EOD 记录的 (date, instrument) 行，以确定当时可得的证券范围
    result = result.merge(
        eod[["date", "instrument"]].drop_duplicates(),
        on=["date", "instrument"],
        how="inner",
    )

    result = result.sort_values(["date", "instrument"]).reset_index(drop=True)
    result = result[result["date"] >= pd.Timestamp("2020-01-01")]

    return result[["date", "instrument", "factor"]]
