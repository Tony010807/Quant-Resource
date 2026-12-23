# 逻辑构造；使用配套 Wind SQL 的输出。
# 假设/待确认：一致预测营业收入修订是单票收入同比提升和价格修复的可实现日频代理，不能完全等同于单票收入。
# 假设/待确认：仅覆盖有一致预测营业收入数据的股票；覆盖不足或预测缺失时保留缺失，不虚构覆盖。
# 假设/待确认：上一交易日快照由上游按实际可得版本提供，不使用未来修正值回填。

import pandas as pd


def _empty_factor_frame():
    """构造空的因子结果表，保持固定三列和类型。"""
    return pd.DataFrame({
        "date": pd.Series(dtype="datetime64[ns]"),
        "instrument": pd.Series(dtype="object"),
        "factor": pd.Series(dtype="float64"),
    })


def compute_PriceRepairRevenueRevision(df):
    """
    计算 PriceRepairRevenueRevision 因子。

    公式：
        (CONSENSUS_REV_FY1 - CONSENSUS_REV_FY1_PREV) / ABS(CONSENSUS_REV_FY1_PREV)

    口径：
    1. CONSENSUS_REV_FY1 为每只股票当前财年一致预测营业收入，按观察日实际可得版本对齐。
    2. CONSENSUS_REV_FY1_PREV 为同一证券上一交易日的一致预测营业收入快照，不用未来值回填。
    3. 当前财年由 Wind rolling_type 中的 FY1 标识确定；不对 benchmark_yr 与观察日历年做强行匹配。
    4. 使用传入的 A 股交易日历构建日频观察序列，仅输出 2020-01-01 起的交易日。
    5. 同一证券、同一 est_dt 若存在多个不同预测值，无法在不依赖返回顺序的前提下确定版本，按缺失处理。
    6. rolling_type 到 FY1 的枚举映射若无法从数据中识别，显式报 [MAPPING]，不静默返回空表。
    """
    required_columns = {
        "AShareConsensusRollingData": [
            "s_info_windcode",
            "est_dt",
            "benchmark_yr",
            "rolling_type",
            "est_oper_revenue",
        ],
        "AShareCalendar": ["trade_days"],
    }

    if not isinstance(df, dict):
        raise TypeError("df 必须是字典，键为原始表名。")

    for table_name, cols in required_columns.items():
        if table_name not in df:
            raise KeyError(f"缺少原始表：{table_name}")
        missing_cols = [c for c in cols if c not in df[table_name].columns]
        if missing_cols:
            raise ValueError(f"表 {table_name} 缺少列：{missing_cols}")

    # 使用独立工作表创建中间列，不修改传入数据。
    cons = df["AShareConsensusRollingData"].copy()
    cal = df["AShareCalendar"].copy()

    # 交易日历：严格使用传入的 trade_days。
    cal_dates = pd.to_datetime(cal["trade_days"], errors="coerce").dt.normalize()
    cal_dates = cal_dates.dropna().drop_duplicates().sort_values()
    if cal_dates.empty:
        return _empty_factor_frame()

    obs_start = pd.Timestamp("2020-01-01")
    cal_obs = cal_dates[cal_dates >= obs_start]
    if cal_obs.empty:
        return _empty_factor_frame()

    # 为 2020 年首个交易日的“上一交易日快照”保留一个 2019 年最后交易日。
    pre_dates = cal_dates[cal_dates < obs_start]
    if not pre_dates.empty:
        panel_dates = pd.Index([pre_dates.iloc[-1]]).append(pd.Index(cal_obs))
    else:
        panel_dates = pd.Index(cal_obs)
    panel_dates = panel_dates.drop_duplicates().sort_values()

    # 一致预测原始数据整理。
    cons["instrument"] = cons["s_info_windcode"].astype("string").str.strip()
    cons["instrument"] = cons["instrument"].mask(cons["instrument"] == "", pd.NA)
    cons["est_dt"] = pd.to_datetime(cons["est_dt"], errors="coerce").dt.normalize()
    cons["rolling_type_norm"] = (
        cons["rolling_type"].astype("string").str.strip().str.upper()
    )
    cons["value"] = pd.to_numeric(cons["est_oper_revenue"], errors="coerce")
    cons["value"] = cons["value"].replace([float("inf"), float("-inf")], float("nan"))

    # 当前财年 FY1 由 rolling_type 确定；不猜测其他枚举值。
    fy1_mask = cons["rolling_type_norm"].eq("FY1")
    if not fy1_mask.any():
        if cons.empty:
            return _empty_factor_frame()
        raise ValueError(
            "[MAPPING] 无法从 rolling_type 确定当前财年 FY1 预测；"
            "请提供 Wind rolling_type 枚举映射。"
        )

    cons_fy1 = cons.loc[fy1_mask].copy()
    cons_fy1 = cons_fy1[
        cons_fy1["instrument"].notna()
        & (cons_fy1["instrument"].astype(str).str.len() > 0)
        & cons_fy1["est_dt"].notna()
    ].copy()

    if cons_fy1.empty:
        return _empty_factor_frame()

    cons_fy1["instrument"] = cons_fy1["instrument"].astype(object)

    # 同一证券、同一 est_dt：
    # - 仅一个非空唯一预测值时使用该值；
    # - 多个不同预测值时无法确定版本，置为缺失；
    # - 无有效预测值时保留为缺失。
    # 保留缺失事件本身，使后续 as-of 不会用更早值回填最新缺失快照。
    grp = cons_fy1.groupby(["instrument", "est_dt"], sort=False)
    cnt = grp["value"].nunique(dropna=True).rename("_nunique")
    val_first = (
        cons_fy1.sort_values(["instrument", "est_dt", "value"], na_position="last")
        .groupby(["instrument", "est_dt"], sort=False)["value"]
        .first()
    )

    events = pd.concat([val_first, cnt], axis=1).reset_index()
    events["value"] = events["value"].where(events["_nunique"] <= 1)
    events = events[["instrument", "est_dt", "value"]].copy()

    events = events.sort_values(["est_dt", "instrument"]).reset_index(drop=True)
    if events.empty:
        return _empty_factor_frame()

    instruments = pd.Index(
        sorted(events["instrument"].dropna().unique()),
        name="instrument",
    )
    if len(instruments) == 0:
        return _empty_factor_frame()

    # 完整日频面板：观察交易日 × 当前财年一致预测中出现过的证券。
    dates_df = pd.DataFrame({"date": pd.to_datetime(panel_dates)})
    inst_df = pd.DataFrame({"instrument": instruments.astype(object)})
    panel = dates_df.merge(inst_df, how="cross")
    panel = panel.sort_values(["date", "instrument"]).reset_index(drop=True)

    # 按实际可得时间向后对齐最近一次 FY1 快照。
    left_sorted = panel.sort_values(["date", "instrument"])
    right_sorted = events.sort_values(["est_dt", "instrument"])

    merged = pd.merge_asof(
        left_sorted,
        right_sorted,
        left_on="date",
        right_on="est_dt",
        by="instrument",
        direction="backward",
        allow_exact_matches=True,
    )

    snapshot = merged[["date", "instrument", "value"]].rename(
        columns={"value": "CONSENSUS_REV_FY1"}
    )

    # 上一交易日快照：按证券分组、按交易日排序后 shift(1)。
    snapshot = snapshot.sort_values(["instrument", "date"]).reset_index(drop=True)
    snapshot["CONSENSUS_REV_FY1_PREV"] = (
        snapshot.groupby("instrument", sort=False)["CONSENSUS_REV_FY1"].shift(1)
    )

    current = pd.to_numeric(snapshot["CONSENSUS_REV_FY1"], errors="coerce")
    prev = pd.to_numeric(snapshot["CONSENSUS_REV_FY1_PREV"], errors="coerce")

    denom = prev.abs()
    factor = (current - prev) / denom.where(denom != 0)
    factor = factor.replace([float("inf"), float("-inf")], float("nan"))

    # 只输出当日当前快照存在的股票；上一交易日快照缺失时因子保留 NaN。
    mask = (snapshot["date"] >= obs_start) & current.notna()
    result = snapshot.loc[mask, ["date", "instrument"]].copy()
    result["factor"] = factor.loc[mask].astype("float64")

    result = result.sort_values(["date", "instrument"]).reset_index(drop=True)
    result = result[["date", "instrument", "factor"]]

    return result
