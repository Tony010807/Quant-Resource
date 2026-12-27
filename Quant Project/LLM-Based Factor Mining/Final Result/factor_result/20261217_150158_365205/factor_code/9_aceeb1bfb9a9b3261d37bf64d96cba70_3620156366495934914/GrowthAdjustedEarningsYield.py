# 逻辑构造；使用配套 Wind SQL 的输出。
# 假设/待确认：EPS_FY1/FY2为日度一致预期快照；增长率用FY2相对FY1；EPS_FY1<=0置空。
# 假设/待确认：未设PEG上限；未做行业中性化；一致预期可能滞后。
# 假设/待确认：2020-01-01前不读取，预测缺失保留缺失。

import pandas as pd


def compute_GrowthAdjustedEarningsYield(df):
    """
    计算增长调整后盈利收益率因子。

    因子公式：
        (EPS_FY1 / CLOSE) * (1 + (EPS_FY2 - EPS_FY1) / abs(EPS_FY1))

    实现口径：
    - 使用 AShareCalendar.trade_days 建立 2020-01-01 起的日频观察范围；
    - CLOSE 取每个证券每个交易日的当日有效收盘价；
    - EPS_FY1、EPS_FY2 分别按证券取观察日当时最近可得的一致预期快照；
    - 一致预期快照的实际可得日取预测日期 est_dt 与发布相关日期 opdate 的较晚者；
    - EPS_FY1 必须为正，EPS_FY1、EPS_FY2、CLOSE 任一缺失或 CLOSE 非正则因子置空；
    - 不做排名、标准化、行业中性化或额外筛选。
    """
    required_columns = {
        "AShareConsensusData": [
            "s_info_windcode",
            "est_dt",
            "opdate",
            "est_report_dt",
            "s_est_yeartype",
            "eps_avg",
            "s_est_epsinstnum",
        ],
        "AShareEODPrices": ["s_info_windcode", "trade_dt", "s_dq_close"],
        "AShareCalendar": ["trade_days"],
    }

    if not isinstance(df, dict):
        raise TypeError("df 必须是字典")

    for table, cols in required_columns.items():
        if table not in df:
            raise KeyError(f"缺少表: {table}")
        missing = [c for c in cols if c not in df[table].columns]
        if missing:
            raise KeyError(f"表 {table} 缺少列: {missing}")

    # 交易日历：仅保留 2020-01-01 起的 A 股交易日
    cal = df["AShareCalendar"].copy()
    cal["trade_days"] = pd.to_datetime(cal["trade_days"], errors="coerce").dt.normalize()
    cal = cal.dropna(subset=["trade_days"])
    cal = cal[cal["trade_days"] >= pd.Timestamp("2020-01-01")]
    trade_days = (
        cal["trade_days"].drop_duplicates().sort_values(kind="stable").reset_index(drop=True)
    )

    if trade_days.empty:
        return pd.DataFrame(columns=["date", "instrument", "factor"])

    trade_day_set = set(trade_days.tolist())

    # 日频收盘价
    prices = df["AShareEODPrices"].copy()
    prices["instrument"] = prices["s_info_windcode"].astype("string").str.strip()
    prices["date"] = pd.to_datetime(prices["trade_dt"], errors="coerce").dt.normalize()
    prices["CLOSE"] = pd.to_numeric(prices["s_dq_close"], errors="coerce")

    prices = prices.dropna(subset=["instrument", "date"])
    prices = prices[prices["date"].isin(trade_day_set)]

    # 若 EOD 表同一证券同一交易日有重复记录，按确定性规则保留一条有效价格记录。
    prices = prices.sort_values(
        ["date", "instrument", "CLOSE"],
        kind="stable",
        na_position="first",
    )
    prices = prices.drop_duplicates(["date", "instrument"], keep="last")
    prices = prices[["date", "instrument", "CLOSE"]].reset_index(drop=True)

    if prices.empty:
        return pd.DataFrame(columns=["date", "instrument", "factor"])

    def _prep_consensus(year_type):
        """整理 FY1 或 FY2 的一致预期快照，并返回按可得时间排序的事件表。"""
        c = df["AShareConsensusData"].copy()

        c["instrument"] = c["s_info_windcode"].astype("string").str.strip()
        c["est_dt"] = pd.to_datetime(c["est_dt"], errors="coerce").dt.normalize()
        c["opdate"] = pd.to_datetime(c["opdate"], errors="coerce").dt.normalize()
        c["est_report_dt"] = pd.to_datetime(c["est_report_dt"], errors="coerce").dt.normalize()
        c["s_est_yeartype"] = (
            c["s_est_yeartype"].astype("string").str.strip().str.upper()
        )
        c["eps_avg"] = pd.to_numeric(c["eps_avg"], errors="coerce")
        c["s_est_epsinstnum"] = pd.to_numeric(c["s_est_epsinstnum"], errors="coerce")

        c = c[c["s_est_yeartype"] == year_type]

        # 实际可得日取预测日期与发布日期的较晚者；任一缺失时取另一可用日期。
        c["avail_date"] = c[["est_dt", "opdate"]].max(axis=1, skipna=True)

        c = c.dropna(subset=["instrument", "avail_date", "eps_avg"])
        c = c[c["avail_date"] >= pd.Timestamp("2020-01-01")]

        # 同一证券同一可得日若有多条快照，选择预测日期最新、其次发布/报告期最新的记录。
        c = c.sort_values(
            ["instrument", "avail_date", "est_dt", "opdate", "est_report_dt"],
            kind="stable",
            na_position="last",
        )
        c = c.drop_duplicates(["instrument", "avail_date"], keep="last")

        c = c[["instrument", "avail_date", "eps_avg"]].rename(
            columns={"eps_avg": f"EPS_{year_type}"}
        )
        return c.reset_index(drop=True)

    fy1 = _prep_consensus("FY1")
    fy2 = _prep_consensus("FY2")

    panel = prices.copy()

    # 按观察日取最近可得的 EPS_FY1 快照。
    if not fy1.empty:
        panel = pd.merge_asof(
            panel.sort_values("date", kind="stable"),
            fy1.sort_values("avail_date", kind="stable"),
            left_on="date",
            right_on="avail_date",
            by="instrument",
            direction="backward",
        )
        panel = panel.drop(columns=["avail_date"])
    else:
        panel["EPS_FY1"] = float("nan")

    # 按观察日取最近可得的 EPS_FY2 快照。
    if not fy2.empty:
        panel = pd.merge_asof(
            panel.sort_values("date", kind="stable"),
            fy2.sort_values("avail_date", kind="stable"),
            left_on="date",
            right_on="avail_date",
            by="instrument",
            direction="backward",
        )
        panel = panel.drop(columns=["avail_date"])
    else:
        panel["EPS_FY2"] = float("nan")

    eps1 = panel["EPS_FY1"]
    eps2 = panel["EPS_FY2"]
    close = panel["CLOSE"]
    denom_abs = eps1.abs()

    valid = (
        eps1.notna()
        & eps2.notna()
        & close.notna()
        & (eps1 > 0)
        & (close > 0)
        & denom_abs.notna()
    )

    factor = (eps1 / close) * (1.0 + (eps2 - eps1) / denom_abs)
    factor = factor.where(valid)
    factor = factor.replace([float("inf"), float("-inf")], float("nan"))

    out = panel.loc[factor.notna(), ["date", "instrument"]].copy()
    out["factor"] = factor.loc[out.index]
    out = out[["date", "instrument", "factor"]]
    out = out.sort_values(["date", "instrument"], kind="stable").reset_index(drop=True)
    return out
