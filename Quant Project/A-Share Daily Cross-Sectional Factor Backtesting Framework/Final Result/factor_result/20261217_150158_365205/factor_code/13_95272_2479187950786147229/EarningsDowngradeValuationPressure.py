# 逻辑构造；使用配套 Wind SQL 的输出。
# 假设/待确认：一个月修正窗口是研究约定，用于捕捉近期预测修正；不对其他窗口做扩展。
# 假设/待确认：仅保留当前和一个月前FY1 EPS均为正的股票，负EPS会使远期PE失去经济含义。
# 假设/待确认：一致预期和一个月前快照均按观察日实际可得的版本对齐，不使用全样本最新修正值回填。
# 假设/待确认：未纳入后续景气验证的时点信息；因子度量的是验证前的下修与估值压力，若后续验证被市场提前定价，关系可能减弱。
# 假设/待确认：覆盖不足、预测中断或价格缺失的股票保留缺失。

import pandas as pd


def compute_EarningsDowngradeValuationPressure(df):
    """
    计算盈利预测下修与估值压力因子。

    因子公式：
        -((CONSENSUS_EPS_FY1 - CONSENSUS_EPS_FY1_1M_AGO)
          / abs(CONSENSUS_EPS_FY1_1M_AGO))
        * (CLOSE / CONSENSUS_EPS_FY1)

    口径说明：
        1. 使用 AShareCalendar.trade_days 建立 2020-01-01 起的 A 股交易日序列。
        2. 一致预期数据按 Wind 的 s_est_yeartype 映射筛选 FY1，不使用 est_report_dt
           推断期别；仅在匹配后检查该 FY1 报告期是否仍位于观察日之后。
        3. 当前 FY1 快照：在观察日实际可得的最新 FY1 一致预期 EPS。
        4. 一个月前 FY1 快照：先将观察日减一个日历月，再按交易日历取不晚于该日期的
           最近交易日，并在该历史时点独立取当时可得的最新 FY1 一致预期 EPS。
        5. 一致预期记录只使用 est_dt >= 2020-01-01 的快照；2020 年前记录不纳入。
        6. 仅当当前与一个月前 EPS 预测均为正、收盘价有效时计算因子，否则保留缺失。
    """
    required_columns = {
        "AShareConsensusData": [
            "s_info_windcode",
            "est_dt",
            "est_report_dt",
            "s_est_yeartype",
            "eps_avg",
        ],
        "AShareEODPrices": ["s_info_windcode", "trade_dt", "s_dq_close"],
        "AShareCalendar": ["trade_days"],
    }

    # 检查输入表和字段是否齐备。
    for table, cols in required_columns.items():
        if table not in df:
            raise KeyError(f"缺少输入表: {table}")
        missing = [c for c in cols if c not in df[table].columns]
        if missing:
            raise KeyError(f"表 {table} 缺少字段: {missing}")

    # 交易日历：保留全部日历用于一个月前日期映射；输出只从 2020-01-01 起。
    cal = df["AShareCalendar"][required_columns["AShareCalendar"]].copy()
    cal["trade_days"] = pd.to_datetime(cal["trade_days"], errors="coerce").dt.normalize()
    cal = cal.dropna(subset=["trade_days"]).drop_duplicates()
    cal_all = cal["trade_days"].sort_values().reset_index(drop=True)

    trade_days = cal_all[cal_all >= pd.Timestamp("2020-01-01")].reset_index(drop=True)
    if trade_days.empty:
        return pd.DataFrame(columns=["date", "instrument", "factor"])

    # 日频收盘价：使用实际存在的证券-交易日记录，重复记录取均值以消除行粒度差异。
    px = df["AShareEODPrices"][required_columns["AShareEODPrices"]].copy()
    px["instrument"] = px["s_info_windcode"].astype("string").str.strip()
    px["date"] = pd.to_datetime(px["trade_dt"], errors="coerce").dt.normalize()
    px["CLOSE"] = pd.to_numeric(px["s_dq_close"], errors="coerce")
    px = px.dropna(subset=["instrument", "date"])
    px = px[px["date"].isin(trade_days)]

    if px.empty:
        return pd.DataFrame(columns=["date", "instrument", "factor"])

    px = px.groupby(["date", "instrument"], as_index=False)["CLOSE"].mean()
    panel = (
        px[["date", "instrument", "CLOSE"]]
        .sort_values(["date", "instrument"])
        .reset_index(drop=True)
    )
    panel["row_id"] = panel.index

    # 一致预期数据：保留实际可得时间 est_dt，预测报告期 est_report_dt 用于未来年度检查。
    cons = df["AShareConsensusData"][required_columns["AShareConsensusData"]].copy()
    cons["instrument"] = cons["s_info_windcode"].astype("string").str.strip()
    cons["est_dt"] = pd.to_datetime(cons["est_dt"], errors="coerce").dt.normalize()
    cons["est_report_dt"] = pd.to_datetime(
        cons["est_report_dt"], errors="coerce"
    ).dt.normalize()
    cons["eps_avg"] = pd.to_numeric(cons["eps_avg"], errors="coerce")

    # 按 Wind 的 s_est_yeartype 映射筛选 FY1；若无法识别则报 [MAPPING]。
    cons["s_est_yeartype"] = (
        cons["s_est_yeartype"].astype("string").str.strip().str.upper()
    )
    if not cons.empty:
        year_types = set(cons["s_est_yeartype"].dropna().unique())
        if "FY1" not in year_types:
            raise ValueError(
                "[MAPPING] 无法从 AShareConsensusData.s_est_yeartype 识别 FY1，"
                f"现有取值: {sorted(year_types)}"
            )

    cons = cons[cons["s_est_yeartype"] == "FY1"].copy()

    # 2020 年前一致预期记录不纳入。
    cons = cons[cons["est_dt"] >= pd.Timestamp("2020-01-01")]
    cons = cons.dropna(subset=["instrument", "est_dt"])

    # 同一证券、同一快照日的重复记录先聚合；eps_avg 缺失保持缺失。
    if not cons.empty:
        cons = cons.groupby(["instrument", "est_dt"], as_index=False).agg(
            eps_avg=("eps_avg", "mean"),
            est_report_dt=("est_report_dt", "max"),
        )
        cons = cons.sort_values(["est_dt", "instrument"]).reset_index(drop=True)

    # 为每个观察日映射一个月前对应的最近交易日（不晚于该日历月同日）。
    unique_dates = (
        panel[["date"]].drop_duplicates().sort_values("date").reset_index(drop=True)
    )
    unique_dates["target_date"] = unique_dates["date"] - pd.DateOffset(months=1)

    cal_right = (
        cal_all.rename("old_trade_date")
        .to_frame()
        .sort_values("old_trade_date")
        .reset_index(drop=True)
    )
    mapped_old = pd.merge_asof(
        unique_dates.sort_values(["target_date", "date"]).reset_index(drop=True),
        cal_right,
        left_on="target_date",
        right_on="old_trade_date",
        direction="backward",
        allow_exact_matches=True,
    )

    panel = panel.merge(
        mapped_old[["date", "old_trade_date"]], on="date", how="left"
    )

    # 当前 FY1 一致预期 EPS。
    if cons.empty:
        panel["CONSENSUS_EPS_FY1"] = float("nan")
        panel["CONSENSUS_EPS_FY1_1M_AGO"] = float("nan")
    else:
        panel_sorted = panel.sort_values(["date", "instrument"]).reset_index(drop=True)

        cons_cur = (
            cons.rename(
                columns={
                    "est_dt": "avail_date",
                    "eps_avg": "CONSENSUS_EPS_FY1",
                }
            )[["instrument", "avail_date", "est_report_dt", "CONSENSUS_EPS_FY1"]]
            .sort_values(["avail_date", "instrument"])
            .reset_index(drop=True)
        )

        cur = pd.merge_asof(
            panel_sorted,
            cons_cur,
            left_on="date",
            right_on="avail_date",
            by="instrument",
            direction="backward",
            allow_exact_matches=True,
        )
        # 仅当该 FY1 报告期仍位于观察日之后时，才视为未来年度一致预期。
        cur["CONSENSUS_EPS_FY1"] = cur["CONSENSUS_EPS_FY1"].where(
            cur["est_report_dt"] > cur["date"], float("nan")
        )

        # 一个月前 FY1 一致预期 EPS：在历史时点独立取当时可得的最新 FY1。
        panel_old = panel.sort_values(["old_trade_date", "instrument"]).reset_index(
            drop=True
        )

        cons_old = (
            cons.rename(
                columns={
                    "est_dt": "avail_date",
                    "eps_avg": "CONSENSUS_EPS_FY1_1M_AGO",
                }
            )[
                [
                    "instrument",
                    "avail_date",
                    "est_report_dt",
                    "CONSENSUS_EPS_FY1_1M_AGO",
                ]
            ]
            .sort_values(["avail_date", "instrument"])
            .reset_index(drop=True)
        )

        old = pd.merge_asof(
            panel_old,
            cons_old,
            left_on="old_trade_date",
            right_on="avail_date",
            by="instrument",
            direction="backward",
            allow_exact_matches=True,
        )
        # 仅当该历史 FY1 报告期仍位于一个月前观察日之后时，才视为未来年度一致预期。
        old["CONSENSUS_EPS_FY1_1M_AGO"] = old[
            "CONSENSUS_EPS_FY1_1M_AGO"
        ].where(old["est_report_dt"] > old["old_trade_date"], float("nan"))

        # 回填当前与一个月前 EPS 预测；未匹配到的证券-交易日保留 NaN。
        panel = panel.merge(
            cur[["row_id", "CONSENSUS_EPS_FY1"]], on="row_id", how="left"
        )
        panel = panel.merge(
            old[["row_id", "CONSENSUS_EPS_FY1_1M_AGO"]], on="row_id", how="left"
        )

    eps_cur = pd.to_numeric(panel["CONSENSUS_EPS_FY1"], errors="coerce")
    eps_old = pd.to_numeric(panel["CONSENSUS_EPS_FY1_1M_AGO"], errors="coerce")
    close = pd.to_numeric(panel["CLOSE"], errors="coerce")

    # 仅保留当前和一个月前 EPS 均为正、收盘价有效的股票。
    valid = (
        eps_cur.notna()
        & eps_old.notna()
        & close.notna()
        & (eps_cur > 0)
        & (eps_old > 0)
        & (close > 0)
    )

    factor = pd.Series(float("nan"), index=panel.index, dtype="float64")
    if valid.any():
        factor.loc[valid] = -(
            (eps_cur.loc[valid] - eps_old.loc[valid])
            / eps_old.loc[valid].abs()
        ) * (close.loc[valid] / eps_cur.loc[valid])

    # 非有限值转为 NaN。
    factor = factor.replace([float("inf"), float("-inf")], float("nan"))

    out = panel[["date", "instrument"]].copy()
    out["factor"] = factor
    out = out[out["date"] >= pd.Timestamp("2020-01-01")]
    out = (
        out.dropna(subset=["date", "instrument"])
        .sort_values(["date", "instrument"])
        .drop_duplicates(["date", "instrument"], keep="first")
        .reset_index(drop=True)
    )
    return out[["date", "instrument", "factor"]]
