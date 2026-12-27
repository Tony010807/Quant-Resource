# 逻辑构造；使用配套 Wind SQL 的输出。
# 假设/待确认：EPS预测修订相对营业收入预测修订的差值，是单票成本增幅低于单票收入增幅、毛利率改善的可实现日频代理。
# 假设/待确认：该代理不能完全拆分单票收入和单票成本，仅反映预期利润率变化方向。
# 假设/待确认：仅覆盖同时具备EPS和营业收入一致预测的股票；缺失不填充。

import pandas as pd


def compute_MarginExpansionForecastRevision(df):
    """
    计算 MarginExpansionForecastRevision 因子。

    因子定义：
        (CONSENSUS_EPS_FY1 - CONSENSUS_EPS_FY1_PREV) / ABS(CONSENSUS_EPS_FY1_PREV)
        - (CONSENSUS_REV_FY1 - CONSENSUS_REV_FY1_PREV) / ABS(CONSENSUS_REV_FY1_PREV)

    其中：
        CONSENSUS_EPS_FY1 / CONSENSUS_REV_FY1 为观察日当前财年一致预测快照；
        CONSENSUS_EPS_FY1_PREV / CONSENSUS_REV_FY1_PREV 为上一交易日快照。
        上一交易日缺失时保留 NaN，不用更早数值回填。

    参数
    ----
    df : dict
        键为表名，值为对应 Wind 原始数据 DataFrame。必须包含：
        - AShareConsensusRollingData
        - AShareCalendar

    返回
    ----
    pandas.DataFrame
        恰好包含 date、instrument、factor 三列，仅输出 2020-01-01 起的 A 股交易日，
        每个交易日和证券最多一行。
    """
    required_columns = {
        "AShareConsensusRollingData": [
            "s_info_windcode",
            "est_dt",
            "benchmark_yr",
            "rolling_type",
            "est_eps",
            "est_oper_revenue",
        ],
        "AShareCalendar": ["trade_days"],
    }

    # 显式检查表与列是否齐备。
    for table_name, cols in required_columns.items():
        if table_name not in df:
            raise KeyError(f"缺少输入表: {table_name}")
        missing_cols = [c for c in cols if c not in df[table_name].columns]
        if missing_cols:
            raise KeyError(f"输入表 {table_name} 缺少列: {missing_cols}")

    # 交易日历：保留原始表不变，使用独立副本。
    cal = df["AShareCalendar"][["trade_days"]].copy()
    cal["trade_days"] = pd.to_datetime(cal["trade_days"], errors="coerce").dt.normalize()
    cal = cal.dropna(subset=["trade_days"]).drop_duplicates()
    cal = cal.sort_values("trade_days").reset_index(drop=True)

    if cal.empty:
        return pd.DataFrame(columns=["date", "instrument", "factor"])

    # 输出起点为 2020-01-01 起；为正确计算首个输出交易日的上一交易日快照，
    # 计算面板额外纳入首个输出日之前的最后一个交易日。
    all_trade_days = cal["trade_days"]
    output_trade_days = all_trade_days[all_trade_days >= pd.Timestamp("2020-01-01")]

    if output_trade_days.empty:
        return pd.DataFrame(columns=["date", "instrument", "factor"])

    first_output_date = output_trade_days.iloc[0]
    prior_days = all_trade_days[all_trade_days < first_output_date]

    if not prior_days.empty:
        calc_start_date = prior_days.iloc[-1]
        calc_trade_days = all_trade_days[all_trade_days >= calc_start_date].reset_index(drop=True)
    else:
        calc_start_date = first_output_date
        calc_trade_days = output_trade_days.reset_index(drop=True)

    # 一致预测表：使用独立副本。
    cons = df["AShareConsensusRollingData"][
        required_columns["AShareConsensusRollingData"]
    ].copy()

    cons["s_info_windcode"] = cons["s_info_windcode"].astype("string").str.strip()
    cons["est_dt"] = pd.to_datetime(cons["est_dt"], errors="coerce").dt.normalize()
    cons["est_eps"] = pd.to_numeric(cons["est_eps"], errors="coerce")
    cons["est_oper_revenue"] = pd.to_numeric(cons["est_oper_revenue"], errors="coerce")

    cons = cons.dropna(subset=["s_info_windcode", "est_dt"]).copy()
    cons["s_info_windcode"] = cons["s_info_windcode"].astype(str)

    # 严格按 rolling_type 的 FY1 标识选择当前财年一致预测，不猜测其他枚举值。
    rolling_type = cons["rolling_type"].astype("string").str.strip().str.upper()
    cons = cons.loc[rolling_type.eq("FY1").fillna(False)].copy()

    if cons.empty:
        return pd.DataFrame(columns=["date", "instrument", "factor"])

    cons = cons.rename(
        columns={
            "s_info_windcode": "instrument",
            "est_dt": "date",
            "est_eps": "eps",
            "est_oper_revenue": "rev",
        }
    )
    cons = cons[["date", "instrument", "eps", "rev"]].copy()

    # 只保留计算面板起点及之后的一致预测记录。
    cons = cons.loc[cons["date"] >= calc_start_date].copy()

    if cons.empty:
        return pd.DataFrame(columns=["date", "instrument", "factor"])

    # 同一证券、同一日期若存在多个不同版本，无法在不猜测的前提下确定版本，
    # 因此只保留唯一版本；存在冲突的键按缺失处理。
    cons = cons.drop_duplicates(subset=["date", "instrument", "eps", "rev"])
    version_counts = (
        cons.groupby(["date", "instrument"])
        .size()
        .reset_index(name="size")
    )
    valid_keys = version_counts.loc[
        version_counts["size"] == 1, ["date", "instrument"]
    ]
    cons = cons.merge(valid_keys, on=["date", "instrument"], how="inner")

    if cons.empty:
        return pd.DataFrame(columns=["date", "instrument", "factor"])

    instruments = sorted(cons["instrument"].dropna().unique().tolist())
    if not instruments:
        return pd.DataFrame(columns=["date", "instrument", "factor"])

    # 建立日频观察面板：交易日 × 证券。
    panel_index = pd.MultiIndex.from_product(
        [calc_trade_days.tolist(), instruments],
        names=["date", "instrument"],
    )
    panel = panel_index.to_frame(index=False)

    # 精确对齐当日快照；缺失日期保留 NaN，不做前向填充。
    panel = panel.merge(cons, on=["date", "instrument"], how="left", sort=False)

    # 按证券、交易日排序后取上一交易日快照。
    panel = panel.sort_values(["instrument", "date"], kind="mergesort")
    panel["eps_prev"] = panel.groupby("instrument", sort=False)["eps"].shift(1)
    panel["rev_prev"] = panel.groupby("instrument", sort=False)["rev"].shift(1)

    # 按公式计算 EPS 修订幅度与营业收入修订幅度之差。
    eps_change = (panel["eps"] - panel["eps_prev"]) / panel["eps_prev"].abs()
    rev_change = (panel["rev"] - panel["rev_prev"]) / panel["rev_prev"].abs()
    factor = eps_change - rev_change

    # 非有限值转为 NaN；分母为零时由除零产生的 inf 也转 NaN。
    factor = factor.replace([float("inf"), float("-inf")], float("nan"))
    panel["factor"] = factor

    out = panel[["date", "instrument", "factor"]].copy()
    out = out.loc[out["date"] >= pd.Timestamp("2020-01-01")].copy()
    out = out.sort_values(["date", "instrument"], kind="mergesort").reset_index(drop=True)

    return out
