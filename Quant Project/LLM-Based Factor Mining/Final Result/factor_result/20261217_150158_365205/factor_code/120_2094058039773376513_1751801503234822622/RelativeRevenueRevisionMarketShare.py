# 逻辑构造；使用配套 Wind SQL 的输出。
# 假设/待确认：一致预测营业收入相对行业 median 的修订是件量增速高于行业和市占率提升的可实现日频代理，不能完全等同于实际件量增速。
# 假设/待确认：行业分类使用观察日可得的 Wind 行业代码；行业样本不足5只时保留缺失。
# 假设/待确认：仅覆盖有一致预测营业收入和行业分类数据的股票；缺失不填充。

import pandas as pd


def compute_RelativeRevenueRevisionMarketShare(df):
    """
    计算 RelativeRevenueRevisionMarketShare 因子。

    因子定义：
        (CONSENSUS_REV_FY1 - CONSENSUS_REV_FY1_PREV) / ABS(CONSENSUS_REV_FY1_PREV)
        - 同日、同 Wind 行业 median(个股修订幅度)

    说明：
    1. CONSENSUS_REV_FY1 取 AShareConsensusRollingData 中 rolling_type 为 FY1 的
       当前财年一致预测营业收入；按证券和 est_dt 精确对齐到观察日。
    2. CONSENSUS_REV_FY1_PREV 取同一证券上一交易日的一致预测营业收入。
       若上一交易日无快照，则保留缺失，不使用最新值或更早值回填。
    3. INDUSTRY_CODE 取观察日有效的 Wind 行业代码，用于按日、按行业计算 median。
       行业有效样本少于 5 只时，行业 median 缺失，因子为缺失。
    4. 仅输出 2020-01-01 之后的 A 股交易日，每个交易日、每只证券最多一行。

    参数
    ----
    df : dict
        键为 Wind 原始表名，值为对应原始记录的 DataFrame。

    返回
    ----
    pandas.DataFrame
        仅包含 date、instrument、factor 三列的日频 DataFrame。
    """
    required_columns = {
        "AShareConsensusRollingData": [
            "s_info_windcode",
            "est_dt",
            "benchmark_yr",
            "rolling_type",
            "est_oper_revenue",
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

    # 检查输入表及列是否齐备。
    for table_name, columns in required_columns.items():
        if table_name not in df:
            raise ValueError(f"缺少输入表：{table_name}")
        missing_columns = [col for col in columns if col not in df[table_name].columns]
        if missing_columns:
            raise ValueError(f"输入表 {table_name} 缺少字段：{missing_columns}")

    # 使用独立工作表处理，保持传入数据不变。
    cons = df["AShareConsensusRollingData"].copy()
    industries = df["AShareIndustriesClass"].copy()
    calendar = df["AShareCalendar"].copy()

    # 建立交易日序列。
    calendar["trade_days"] = pd.to_datetime(calendar["trade_days"], errors="coerce")
    trade_days_all = (
        pd.Series(calendar["trade_days"].dropna().unique())
        .sort_values()
        .reset_index(drop=True)
    )
    if trade_days_all.empty:
        return pd.DataFrame(
            {
                "date": pd.Series(dtype="datetime64[ns]"),
                "instrument": pd.Series(dtype="object"),
                "factor": pd.Series(dtype="float64"),
            }
        )

    output_start_date = pd.Timestamp("2020-01-01")
    if not (trade_days_all >= output_start_date).any():
        return pd.DataFrame(
            {
                "date": pd.Series(dtype="datetime64[ns]"),
                "instrument": pd.Series(dtype="object"),
                "factor": pd.Series(dtype="float64"),
            }
        )

    # 处理一致预测营业收入：仅保留 FY1 的当前财年一致预测。
    cons["est_dt"] = pd.to_datetime(cons["est_dt"], errors="coerce")
    cons["est_oper_revenue"] = pd.to_numeric(cons["est_oper_revenue"], errors="coerce")
    cons["benchmark_yr"] = pd.to_numeric(cons["benchmark_yr"], errors="coerce")
    cons["rolling_type_norm"] = (
        cons["rolling_type"].astype("string").str.strip().str.upper()
    )
    cons = cons.loc[
        cons["rolling_type_norm"].eq("FY1").fillna(False)
    ].copy()
    cons = cons.dropna(subset=["s_info_windcode", "est_dt", "est_oper_revenue"])

    # 同一证券、同一观察日若存在多条 FY1 记录，按 benchmark_yr 排序后保留一条，
    # 避免依赖原始查询返回顺序。
    cons = cons.sort_values(
        ["s_info_windcode", "est_dt", "benchmark_yr"], na_position="last"
    )
    cons = cons.drop_duplicates(
        subset=["s_info_windcode", "est_dt"], keep="first"
    )
    cons["s_info_windcode"] = cons["s_info_windcode"].astype(str)
    cons = cons.rename(
        columns={
            "s_info_windcode": "instrument",
            "est_dt": "date",
            "est_oper_revenue": "cons_rev",
        }
    )
    cons = cons[["instrument", "date", "cons_rev"]].copy()

    # 处理行业分类：保留 entry_dt/remove_dt 定义的有效区间。
    industries["entry_dt"] = pd.to_datetime(industries["entry_dt"], errors="coerce")
    industries["remove_dt"] = pd.to_datetime(industries["remove_dt"], errors="coerce")
    industries = industries.dropna(
        subset=["s_info_windcode", "wind_ind_code", "entry_dt"]
    )
    industries["s_info_windcode"] = industries["s_info_windcode"].astype(str)

    # 同一证券、同一 entry_dt 若有多条记录，按 remove_dt 排序后保留一条，
    # 避免依赖原始查询返回顺序。
    industries = industries.sort_values(
        ["s_info_windcode", "entry_dt", "remove_dt"], na_position="last"
    )
    industries = industries.drop_duplicates(
        subset=["s_info_windcode", "entry_dt"], keep="last"
    )
    industries = industries.rename(
        columns={
            "s_info_windcode": "instrument",
            "entry_dt": "ind_entry_dt",
            "remove_dt": "ind_remove_dt",
            "wind_ind_code": "industry",
        }
    )
    industries = industries[
        ["instrument", "ind_entry_dt", "ind_remove_dt", "industry"]
    ].copy()

    # 确定 2020 年后仍有可用数据的证券范围：
    # - 2020-01-01 后至少存在一条 FY1 一致预测营业收入；
    # - 行业记录在 2020-01-01 后仍有效或尚无 remove_dt。
    cons_recent_instruments = set(
        cons.loc[cons["date"] >= output_start_date, "instrument"].dropna().unique()
    )
    ind_recent = industries.loc[
        industries["ind_remove_dt"].isna()
        | (industries["ind_remove_dt"] >= output_start_date)
    ]
    ind_recent_instruments = set(ind_recent["instrument"].dropna().unique())
    instruments = sorted(cons_recent_instruments & ind_recent_instruments)

    if not instruments:
        return pd.DataFrame(
            {
                "date": pd.Series(dtype="datetime64[ns]"),
                "instrument": pd.Series(dtype="object"),
                "factor": pd.Series(dtype="float64"),
            }
        )

    # 构建证券 × 交易日的日频基础面板。
    panel = (
        pd.MultiIndex.from_product(
            [instruments, trade_days_all], names=["instrument", "date"]
        )
        .to_frame(index=False)
    )

    # 将一致预测营业收入按证券和观察日精确对齐。
    panel = panel.merge(
        cons, on=["instrument", "date"], how="left", validate="many_to_one"
    )

    # 按证券、交易日排序后取上一交易日快照。
    panel = panel.sort_values(["instrument", "date"]).reset_index(drop=True)
    panel["cons_rev_prev"] = panel.groupby("instrument", sort=False)[
        "cons_rev"
    ].shift(1)

    # 计算个股一致预测营业收入修订幅度。
    denominator = panel["cons_rev_prev"].abs()
    panel["revision"] = (
        panel["cons_rev"] - panel["cons_rev_prev"]
    ) / denominator
    panel.loc[~(denominator > 0), "revision"] = float("nan")
    panel["revision"] = panel["revision"].replace(
        [float("inf"), float("-inf")], float("nan")
    )

    # 将行业分类按观察日 as-of 对齐到面板。
    panel_for_ind = panel.sort_values(["date", "instrument"])
    industries_for_merge = industries.sort_values(["ind_entry_dt", "instrument"])
    panel = pd.merge_asof(
        panel_for_ind,
        industries_for_merge,
        left_on="date",
        right_on="ind_entry_dt",
        by="instrument",
        direction="backward",
    )

    # 仅保留在观察日有效的行业分类；区间失效时行业置为缺失。
    industry_active = panel["ind_remove_dt"].isna() | (
        panel["date"] <= panel["ind_remove_dt"]
    )
    panel["industry"] = panel["industry"].where(industry_active)

    # 按日、按行业计算个股修订幅度的 median，min_periods=5。
    valid_revision = panel.dropna(
        subset=["date", "industry", "revision"]
    ).copy()
    if valid_revision.empty:
        panel["ind_med"] = float("nan")
    else:
        industry_median = (
            valid_revision.groupby(["date", "industry"], dropna=True)["revision"]
            .agg(median="median", count="count")
            .reset_index()
        )
        industry_median["ind_med"] = industry_median["median"].where(
            industry_median["count"] >= 5
        )
        panel = panel.merge(
            industry_median[["date", "industry", "ind_med"]],
            on=["date", "industry"],
            how="left",
        )

    # 最终因子 = 个股修订幅度 - 同行业 median 修订幅度。
    panel["factor"] = panel["revision"] - panel["ind_med"]

    # 仅输出 2020-01-01 之后的交易日，并保证列和顺序。
    panel_out = panel.loc[
        panel["date"] >= output_start_date, ["date", "instrument", "factor"]
    ].copy()
    panel_out["factor"] = panel_out["factor"].replace(
        [float("inf"), float("-inf")], float("nan")
    )
    panel_out = panel_out.sort_values(["date", "instrument"]).reset_index(drop=True)

    return panel_out
