# 逻辑构造；使用配套 Wind SQL 的输出。
# 假设/待确认：Plan 1 failed because the AShareTTMAndMRQ/AShareTTMHistory/AShareBankIndicator path raised ORA-00942. This plan uses only daily valuation fields from AShareEODDerivativeIndicator and industry classification from AShareIndustriesClass, avoiding unavailable specialized statement and bank tables.
# 假设/待确认：PB/PE_TTM is treated as a market-implied ROE proxy: (P/B)/(P/E)=E/B. It measures trailing earnings per unit of book equity and preserves the profitability/quality dimension of the original valuation argument without using unavailable low-frequency bank indicators.
# 假设/待确认：The proxy does not directly capture non-performing loan ratio or cost-income ratio; those original quality dimensions are omitted because their specialized table failed in the prior plan and no direct daily substitute is available in the surviving inputs. The factor is therefore a narrower quality-adjusted peer-PB discount.
# 假设/待确认：The peer mean replaces the report's target PB, avoiding any case-specific target multiple or company constant. Industry classification is used only as a necessary peer benchmark, not as a stock-selection filter.
# 假设/待确认：A same-day industry group must contain at least three other valid PB observations; otherwise the stock is missing, with no filling or expansion of the peer group.
# 假设/待确认：PB and PE_TTM must be positive for this implementation; loss-making or missing-valuation stocks are excluded by data availability rather than by a named stock pool.
# 假设/待确认：No adjustment is made for A/H share liquidity, market segmentation or accounting differences; such differences may weaken the valuation-repair relation.

import pandas as pd


def compute_QualityAdjustedPeerPBDiscount(df):
    """
    计算 QualityAdjustedPeerPBDiscount 因子。

    因子定义：
        同一交易日、同一行业分类下，计算剔除自身后的行业 PB 均值；
        再以相对行业 PB 均值的折价乘以市场隐含 ROE（PB / PE_TTM），
        即：
            ((PEER_MEAN_EXCL(PB, INDUSTRY_CODE) - PB)
             / PEER_MEAN_EXCL(PB, INDUSTRY_CODE))
            * (PB / PE_TTM)

    约束：
        - PB 必须为正，且属于有效行业分类，才可用于自身计算及同行均值。
        - PE_TTM 必须为正，自身因子才有效。
        - 同一日同一行业至少需要 3 个其他有效 PB 观测，否则该股票因子为缺失。
        - 行业分类按 entry_dt / remove_dt 做观察日时点匹配，不使用未来行业状态。
        - 仅输出 2020-01-01 起的 A 股交易日。
        - 返回 date、instrument、factor 三列，保留缺失因子为 NaN。
    """
    required_columns = {
        "AShareEODDerivativeIndicator": [
            "s_info_windcode",
            "trade_dt",
            "s_val_pb_new",
            "s_val_pe_ttm",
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

    if not isinstance(df, dict):
        raise TypeError("df 必须是按表名索引的字典。")

    for table, cols in required_columns.items():
        if table not in df:
            raise KeyError(f"缺少输入表：{table}")
        missing_cols = [col for col in cols if col not in df[table].columns]
        if missing_cols:
            raise KeyError(f"表 {table} 缺少字段：{missing_cols}")

    # 使用独立工作表，避免修改传入数据。
    valuation = df["AShareEODDerivativeIndicator"].copy()
    industry = df["AShareIndustriesClass"].copy()
    calendar = df["AShareCalendar"].copy()

    # 交易日历：严格使用传入的 AShareCalendar.trade_days。
    calendar["trade_days"] = pd.to_datetime(calendar["trade_days"], errors="coerce")
    calendar = calendar.dropna(subset=["trade_days"])
    trade_dates = (
        calendar["trade_days"]
        .dt.normalize()
        .drop_duplicates()
        .sort_values()
    )
    trade_dates = trade_dates[trade_dates >= pd.Timestamp("2020-01-01")]

    if trade_dates.empty:
        return pd.DataFrame(
            {
                "date": pd.Series(dtype="datetime64[ns]"),
                "instrument": pd.Series(dtype="object"),
                "factor": pd.Series(dtype="float64"),
            }
        )

    # 日频估值数据。
    valuation["date"] = pd.to_datetime(
        valuation["trade_dt"], errors="coerce"
    ).dt.normalize()
    valuation = valuation.dropna(subset=["date", "s_info_windcode"]).copy()
    valuation = valuation[valuation["date"] >= pd.Timestamp("2020-01-01")]
    valuation["instrument"] = valuation["s_info_windcode"].astype(str)
    valuation["PB"] = pd.to_numeric(valuation["s_val_pb_new"], errors="coerce")
    valuation["PE_TTM"] = pd.to_numeric(
        valuation["s_val_pe_ttm"], errors="coerce"
    )

    # 严格限定在交易日历内。
    valuation = valuation[valuation["date"].isin(trade_dates)].copy()

    if valuation.empty:
        return pd.DataFrame(
            {
                "date": pd.Series(dtype="datetime64[ns]"),
                "instrument": pd.Series(dtype="object"),
                "factor": pd.Series(dtype="float64"),
            }
        )

    # 每个交易日和证券最多保留一条记录；优先保留排序后的首条。
    valuation = valuation.sort_values(
        ["date", "instrument"], kind="mergesort"
    ).drop_duplicates(subset=["date", "instrument"], keep="first")

    panel = valuation[["date", "instrument", "PB", "PE_TTM"]].copy()
    panel = panel.sort_values(["date", "instrument"], kind="mergesort")

    # 行业分类：按 entry_dt / remove_dt 做 point-in-time 匹配。
    industry = industry.dropna(subset=["s_info_windcode", "entry_dt"]).copy()
    industry["instrument"] = industry["s_info_windcode"].astype(str)
    industry["entry_dt"] = pd.to_datetime(
        industry["entry_dt"], errors="coerce"
    ).dt.normalize()
    industry["remove_dt"] = pd.to_datetime(
        industry["remove_dt"], errors="coerce"
    ).dt.normalize()
    industry = industry.dropna(subset=["entry_dt"])

    # 去掉完全重复的行业记录，并保证 merge_asof 排序要求：
    # 时间键 entry_dt 排第一，by 键 instrument 排第二。
    industry_for_merge = industry[
        ["instrument", "entry_dt", "remove_dt", "wind_ind_code"]
    ].drop_duplicates(
        subset=["instrument", "entry_dt", "remove_dt", "wind_ind_code"]
    )

    if industry_for_merge.empty:
        panel["entry_dt"] = pd.NaT
        panel["remove_dt"] = pd.NaT
        panel["wind_ind_code"] = pd.NA
    else:
        industry_for_merge = industry_for_merge.sort_values(
            ["entry_dt", "instrument", "remove_dt", "wind_ind_code"],
            kind="mergesort",
        )
        panel = pd.merge_asof(
            panel.sort_values(["date", "instrument"], kind="mergesort"),
            industry_for_merge,
            left_on="date",
            right_on="entry_dt",
            by="instrument",
            direction="backward",
        )

    # 行业记录在观察日有效：entry_dt <= date 且 remove_dt 为空或晚于 date。
    effective_industry = panel["entry_dt"].notna() & (
        panel["remove_dt"].isna() | (panel["remove_dt"] > panel["date"])
    )

    industry_code = panel["wind_ind_code"].astype("string").str.strip()
    has_industry = (
        effective_industry
        & industry_code.notna()
        & (industry_code != "")
    )
    panel["INDUSTRY_CODE"] = industry_code.where(has_industry, pd.NA)

    # 有效数值条件：正且有限的 PB / PE_TTM。
    pb_finite = (
        panel["PB"].notna()
        & (panel["PB"] > 0)
        & (panel["PB"] < float("inf"))
    )
    pe_finite = (
        panel["PE_TTM"].notna()
        & (panel["PE_TTM"] > 0)
        & (panel["PE_TTM"] < float("inf"))
    )

    current_pb_valid = pb_finite & has_industry
    current_pe_valid = pe_finite

    # 计算同日同行业的有效 PB 统计量。
    peer_base = panel.loc[
        current_pb_valid, ["date", "INDUSTRY_CODE", "instrument", "PB"]
    ].copy()
    peer_base = peer_base.drop_duplicates(subset=["date", "instrument"])

    if peer_base.empty:
        panel["peer_sum"] = float("nan")
        panel["peer_count"] = float("nan")
    else:
        peer_stats = (
            peer_base.groupby(
                ["date", "INDUSTRY_CODE"],
                as_index=False,
                observed=True,
            )
            .agg(
                peer_sum=("PB", "sum"),
                peer_count=("PB", "count"),
            )
        )
        panel = panel.merge(
            peer_stats,
            on=["date", "INDUSTRY_CODE"],
            how="left",
        )

    # 剔除自身后的同行 PB 均值。
    peer_n = panel["peer_count"] - 1.0
    pb_for_peer = panel["PB"].where(current_pb_valid, other=float("nan"))
    peer_sum_excl_self = panel["peer_sum"] - pb_for_peer
    peer_mean = peer_sum_excl_self / peer_n.where(peer_n >= 3.0)

    # 相对行业 PB 折价 * 市场隐含 ROE。
    rel_discount = (peer_mean - panel["PB"]) / peer_mean
    implied_roe = panel["PB"] / panel["PE_TTM"]
    factor = rel_discount * implied_roe

    valid_factor = (
        current_pb_valid
        & current_pe_valid
        & (peer_n >= 3.0)
        & peer_mean.notna()
    )
    factor = factor.where(valid_factor)
    factor = factor.replace(
        [float("inf"), float("-inf")], float("nan")
    ).astype("float64")

    result = panel[["date", "instrument"]].copy()
    result["factor"] = factor

    result = result.sort_values(
        ["date", "instrument"], kind="mergesort"
    ).reset_index(drop=True)

    return result[["date", "instrument", "factor"]]
