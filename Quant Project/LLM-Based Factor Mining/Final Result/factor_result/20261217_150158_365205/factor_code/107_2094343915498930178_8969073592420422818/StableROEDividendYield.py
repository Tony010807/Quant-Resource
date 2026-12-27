# 逻辑构造；使用配套 Wind SQL 的输出。
# 假设/待确认：原文机制针对银行高股息稳健逻辑；按候选generalization解除固定公司及行业名单限制，公式适用于任何具备所需分红、ROE和价格数据的股票，但机制仍要求稳定盈利和可持续分红。
# 假设/待确认：DPS_TTM采用现金分红每股口径，包含观察日前12个月内已实施现金分红；无分红股票取0，不因无分红而剔除。
# 假设/待确认：ROE_TTM及上年同期ROE必须按观察日实际可得版本对齐；缺失时不插值、不使用未来修正值。
# 假设/待确认：ROE稳定性用绝对同比变化惩罚，是原文“ROE稳定”的日频可计算研究约定，并非原文给出的算术式。
# 假设/待确认：未单独使用分红比例水平，因为分红比例高低本身不等于可持续；股息金额与ROE稳定性共同约束高股息陷阱。

import pandas as pd


def compute_StableROEDividendYield(df):
    """
    计算 StableROEDividendYield 因子。

    因子公式：
        DPS_TTM / CLOSE * ROE_TTM / (1 + ABS(ROE_TTM - ROE_TTM_PRIOR_YEAR))

    口径说明：
    - DPS_TTM：观察日往前 12 个月内已实施现金分红每股合计，单位 CNY/股；
      无现金分红记为 0。分红状态字段 s_div_progress 的枚举值未在输入中给出，
      因此不猜测、不强转其文字状态；以 ex_dt 已到达作为该笔分红可纳入
      已实施口径的时点。
    - CLOSE：观察日未复权收盘价，非正或缺失时该股当日因子为 NaN。
    - ROE_TTM：截至观察日已披露的最新 TTM ROE，按实际公告日对齐；
      不使用观察日之后才披露的数值。
    - ROE_TTM_PRIOR_YEAR：与 ROE_TTM 同一报告期口径的上年同期 TTM ROE，
      且上年同期值在观察日必须已经可得。
    - 输出仅包含 2020-01-01 起的 A 股交易日，每个交易日和证券最多一行。
    """
    required_columns = {
        "AShareEODPrices": ["s_info_windcode", "trade_dt", "s_dq_close"],
        "AShareDividend": [
            "s_info_windcode",
            "ex_dt",
            "cash_dvd_per_sh_pre_tax",
            "s_div_progress",
        ],
        "AShareTTMAndMRQ": [
            "s_info_windcode",
            "report_period",
            "statement_type",
            "s_fa_roe_ttm",
        ],
        "AShareIssuingDatePredict": [
            "s_info_windcode",
            "report_period",
            "s_stm_actual_issuingdate",
        ],
        "AShareCalendar": ["trade_days"],
    }

    if not isinstance(df, dict):
        raise ValueError("输入 df 必须是包含 Wind 原始表的字典")

    for table_name, cols in required_columns.items():
        if table_name not in df:
            raise ValueError(f"缺少输入表：{table_name}")
        missing_cols = [c for c in cols if c not in df[table_name].columns]
        if missing_cols:
            raise ValueError(f"表 {table_name} 缺少字段：{missing_cols}")

    empty_result = pd.DataFrame(columns=["date", "instrument", "factor"])

    # ---------- 交易日历与日频股票池 ----------
    cal = df["AShareCalendar"].loc[:, required_columns["AShareCalendar"]].copy()
    cal = cal.rename(columns={"trade_days": "date"})
    cal["date"] = pd.to_datetime(cal["date"], errors="coerce")
    cal = (
        cal.dropna(subset=["date"])
        .drop_duplicates(subset=["date"])
        .sort_values("date")
    )

    eod = df["AShareEODPrices"].loc[:, required_columns["AShareEODPrices"]].copy()
    eod = eod.rename(
        columns={
            "s_info_windcode": "instrument",
            "trade_dt": "date",
            "s_dq_close": "close",
        }
    )
    eod["date"] = pd.to_datetime(eod["date"], errors="coerce")
    eod["close"] = pd.to_numeric(eod["close"], errors="coerce")
    eod = eod.dropna(subset=["instrument", "date"])

    if eod.empty or cal.empty:
        return empty_result

    eod_max_date = eod["date"].max()
    obs_dates = cal.loc[
        (cal["date"] >= pd.Timestamp("2020-01-01"))
        & (cal["date"] <= eod_max_date),
        "date",
    ]
    if obs_dates.empty:
        return empty_result

    eod = eod.loc[eod["date"].isin(obs_dates)].copy()
    if eod.empty:
        return empty_result

    # 同一证券同一交易日若存在重复收盘价记录，无法唯一确定版本时置为缺失。
    if eod.duplicated(["date", "instrument"], keep=False).any():
        close_nunique = (
            eod.groupby(["date", "instrument"])["close"]
            .nunique(dropna=False)
            .reset_index(name="close_nunique")
        )
        eod = eod.sort_values(
            ["date", "instrument", "close"], na_position="last"
        ).drop_duplicates(["date", "instrument"], keep="first")
        eod = eod.merge(close_nunique, on=["date", "instrument"], how="left")
        eod.loc[eod["close_nunique"] > 1, "close"] = float("nan")
        eod = eod.drop(columns=["close_nunique"])

    eod = eod.sort_values(["date", "instrument"]).reset_index(drop=True)

    panel = eod[["date", "instrument", "close"]].copy()
    panel = panel.reset_index(drop=True)
    panel["row_id"] = panel.index

    # ---------- DPS_TTM：观察日往前 12 个月已实施现金分红合计 ----------
    div = df["AShareDividend"].loc[:, required_columns["AShareDividend"]].copy()
    div = div.rename(
        columns={
            "s_info_windcode": "instrument",
            "ex_dt": "ex_dt",
            "cash_dvd_per_sh_pre_tax": "cash",
        }
    )
    div["ex_dt"] = pd.to_datetime(div["ex_dt"], errors="coerce")
    div["cash"] = pd.to_numeric(div["cash"], errors="coerce")
    div = div.dropna(subset=["instrument", "ex_dt"])
    # 现金分红字段缺失时按 0 处理，不影响合计。
    div["cash"] = div["cash"].fillna(0.0)
    # 仅保留观察区间终点之前（含）可能进入累计的事件；更晚事件不会进入窗口。
    div = div.loc[div["ex_dt"] <= obs_dates.max()].copy()

    div_agg = div.groupby(["instrument", "ex_dt"], as_index=False)["cash"].sum()

    if div_agg.empty:
        m2 = panel.copy()
        m2["dps_ttm"] = 0.0
    else:
        div_agg = div_agg.sort_values(["instrument", "ex_dt"])
        div_agg["cum_cash"] = div_agg.groupby("instrument")["cash"].cumsum()

        panel_sorted = panel.sort_values(["date", "instrument"])
        div_event = div_agg[["ex_dt", "instrument", "cum_cash"]].sort_values(
            ["ex_dt", "instrument"]
        )

        # 截至观察日的累计分红
        m1 = pd.merge_asof(
            panel_sorted,
            div_event,
            left_on="date",
            right_on="ex_dt",
            by="instrument",
            direction="backward",
        )
        m1 = m1.rename(columns={"cum_cash": "cum_date"})
        m1 = m1.drop(columns=["ex_dt"])
        m1["cum_date"] = m1["cum_date"].fillna(0.0)

        # 观察日往前 12 个月的累计分红，用于差分得到 TTM 窗口
        m1["cutoff"] = m1["date"] - pd.DateOffset(months=12)
        left2 = m1.sort_values(["cutoff", "instrument"])
        right2 = div_event.sort_values(["ex_dt", "instrument"])

        m2 = pd.merge_asof(
            left2,
            right2,
            left_on="cutoff",
            right_on="ex_dt",
            by="instrument",
            direction="backward",
        )
        m2 = m2.rename(columns={"cum_cash": "cum_cutoff"})
        m2 = m2.drop(columns=["ex_dt"])
        m2["cum_cutoff"] = m2["cum_cutoff"].fillna(0.0)
        m2["dps_ttm"] = m2["cum_date"] - m2["cum_cutoff"]

    # ---------- ROE_TTM 与上年同期 ROE ----------
    ttm = df["AShareTTMAndMRQ"].loc[:, required_columns["AShareTTMAndMRQ"]].copy()
    ttm = ttm.rename(
        columns={
            "s_info_windcode": "instrument",
            "report_period": "report_period",
            "statement_type": "statement_type",
            "s_fa_roe_ttm": "roe",
        }
    )
    ttm["report_period"] = pd.to_datetime(ttm["report_period"], errors="coerce")
    ttm["roe"] = pd.to_numeric(ttm["roe"], errors="coerce")
    ttm = ttm.dropna(subset=["instrument", "report_period", "roe"])

    # 固定财务口径：statement_type 必须唯一；若存在多个口径且无映射，报 [MAPPING]。
    stmt_vals = ttm["statement_type"].dropna().astype(str).unique()
    if len(stmt_vals) == 0:
        raise ValueError(
            "[MAPPING] AShareTTMAndMRQ.statement_type 无有效值，无法固定财务口径"
        )
    if len(stmt_vals) > 1:
        raise ValueError(
            f"[MAPPING] AShareTTMAndMRQ.statement_type 存在多个口径 {stmt_vals.tolist()}，"
            "无法确定固定财务口径"
        )
    fixed_statement_type = stmt_vals[0]
    ttm = ttm.loc[ttm["statement_type"].astype(str) == fixed_statement_type].copy()

    # 同一证券同一报告期若存在多个不同 ROE 版本，且缺少版本可得日，报 [MAPPING]。
    roe_nunique = ttm.groupby(["instrument", "report_period"])["roe"].nunique()
    if (roe_nunique > 1).any():
        raise ValueError(
            "[MAPPING] 同一证券同一报告期存在多个 ROE 版本，且缺少版本可得日，"
            "无法按观察日当时可得版本对齐"
        )
    ttm = ttm.drop_duplicates(["instrument", "report_period", "roe"])

    issuing = df["AShareIssuingDatePredict"].loc[
        :, required_columns["AShareIssuingDatePredict"]
    ].copy()
    issuing = issuing.rename(
        columns={
            "s_info_windcode": "instrument",
            "report_period": "report_period",
            "s_stm_actual_issuingdate": "avail_date",
        }
    )
    issuing["report_period"] = pd.to_datetime(
        issuing["report_period"], errors="coerce"
    )
    issuing["avail_date"] = pd.to_datetime(
        issuing["avail_date"], errors="coerce"
    )
    issuing = issuing.dropna(
        subset=["instrument", "report_period", "avail_date"]
    )

    # 同一证券同一报告期若存在多个不同公告日，无法确定版本可得日，报 [MAPPING]。
    avail_nunique = issuing.groupby(["instrument", "report_period"])[
        "avail_date"
    ].nunique()
    if (avail_nunique > 1).any():
        raise ValueError(
            "[MAPPING] 同一证券同一报告期存在多个公告日，无法确定版本可得日"
        )
    issuing = issuing.drop_duplicates(
        ["instrument", "report_period", "avail_date"]
    )

    roe_data = ttm.merge(
        issuing,
        on=["instrument", "report_period"],
        how="inner",
    )

    roe_vals = None

    if not roe_data.empty:
        # 构造每个证券在公告日可得的最新报告期事件。
        roe_events = roe_data[
            ["instrument", "avail_date", "report_period", "roe"]
        ].copy()
        roe_events = roe_events.sort_values(
            ["instrument", "avail_date", "report_period"]
        )
        roe_events = roe_events.drop_duplicates(
            ["instrument", "avail_date"], keep="last"
        )
        roe_events = roe_events.sort_values(["avail_date", "instrument"])

        base = m2[["row_id", "date", "instrument"]].copy()
        base = base.sort_values(["date", "instrument"])

        m_period = pd.merge_asof(
            base,
            roe_events[["avail_date", "instrument", "report_period", "roe"]],
            left_on="date",
            right_on="avail_date",
            by="instrument",
            direction="backward",
        )
        m_period = m_period.drop(columns=["avail_date"])

        # 上年同期 ROE：同一证券、同一财务口径、报告期减一年。
        prior = roe_data[
            ["instrument", "report_period", "roe", "avail_date"]
        ].copy()
        prior = prior.rename(
            columns={
                "report_period": "prior_report_period",
                "roe": "prior_roe",
                "avail_date": "prior_avail_date",
            }
        )

        m_period["prior_report_period"] = m_period[
            "report_period"
        ] - pd.DateOffset(years=1)

        m_roe = m_period.merge(
            prior,
            on=["instrument", "prior_report_period"],
            how="left",
        )

        # 上年同期 ROE 必须在观察日已经可得。
        m_roe.loc[
            m_roe["prior_avail_date"] > m_roe["date"], "prior_roe"
        ] = float("nan")

        roe_vals = m_roe[["row_id", "roe", "prior_roe"]].rename(
            columns={"roe": "roe_ttm", "prior_roe": "roe_prior"}
        )

    if roe_vals is not None and not roe_vals.empty:
        m3 = m2.merge(roe_vals, on="row_id", how="left")
    else:
        m3 = m2.copy()
        m3["roe_ttm"] = float("nan")
        m3["roe_prior"] = float("nan")

    # ---------- 因子计算 ----------
    m3["factor"] = float("nan")

    valid = (
        m3["close"].notna()
        & (m3["close"] > 0)
        & m3["dps_ttm"].notna()
        & m3["roe_ttm"].notna()
        & m3["roe_prior"].notna()
    )

    roe_diff_abs = (m3["roe_ttm"] - m3["roe_prior"]).abs()
    denominator = 1.0 + roe_diff_abs

    m3.loc[valid, "factor"] = (
        m3.loc[valid, "dps_ttm"] / m3.loc[valid, "close"]
    ) * (m3.loc[valid, "roe_ttm"] / denominator.loc[valid])

    # 非有限值置为缺失。
    m3["factor"] = m3["factor"].replace(
        [float("inf"), float("-inf")], float("nan")
    )

    result = m3.loc[
        m3["date"] >= pd.Timestamp("2020-01-01"),
        ["date", "instrument", "factor"],
    ].copy()
    result = result.drop_duplicates(["date", "instrument"], keep="first")
    result = result.sort_values(["date", "instrument"]).reset_index(drop=True)

    return result
