# 逻辑构造；使用配套 Wind SQL 的输出。
# 假设/待确认：一致预期覆盖不足或停止更新时因子缺失，不作填充。
# 假设/待确认：使用FY1 EPS均值作为利润预期代理，未使用目标价或评级，因为原文机制侧重盈利上修和利润加速。
# 假设/待确认：原文使用扣非归母净利润；本定义使用归母净利润作为可统一取得的利润加速代理，可能含一次性损益，扣非口径不可得时不强凑。
# 假设/待确认：财务数据按公告日对齐，不使用最新修正值回填；上年同期为同报告期、同报表类型的独立快照，不用shift(252)替代财务同比对齐。
# 假设/待确认：SAFE_GROWTH要求基期为正，基期非正或缺失时对应项缺失，可能降低覆盖。
# 假设/待确认：20个交易日修订窗口为研究约定，用于捕捉近期预期修正，并非原文给定参数。
# 假设/待确认：未剔除并购、会计变更和一次性损益影响，相关事件可能带来噪声。

import pandas as pd


def compute_EarningsRevisionAndProfitAcceleration(df):
    """
    计算“盈利上修与利润加速”因子。

    因子公式：
        SAFE_GROWTH(EPS_FY1_MEAN, TS_LAG(EPS_FY1_MEAN, 20))
        + SAFE_GROWTH(NET_PROFIT_CURRENT, NET_PROFIT_PRIOR_YEAR)
        - SAFE_GROWTH(REVENUE_CURRENT, REVENUE_PRIOR_YEAR)

    其中：
    - EPS_FY1_MEAN 为观察日可得的最新 FY1 EPS 一致预期均值；
    - TS_LAG 为同一股票 20 个 A 股交易日前的值；
    - SAFE_GROWTH 仅在当前值与基期值均非缺失且基期值 > 0 时计算，否则为缺失；
    - 财务数据严格按公告日 ann_dt 对齐，取观察日已公告最新报告期及其同报告期、
      同报表类型的上年同期快照，不使用未来公告或未来修正值；
    - 财务快照限定为合并报表口径，避免混入母公司报表。
    """

    required_columns = {
        "AShareConsensusData": [
            "s_info_windcode",
            "est_dt",
            "opdate",
            "est_report_dt",
            "s_est_yeartype",
            "eps_avg",
            "opmode",
        ],
        "AShareIncome": [
            "s_info_windcode",
            "report_period",
            "statement_type",
            "ann_dt",
            "actual_ann_dt",
            "net_profit_excl_min_int_inc",
            "oper_rev",
            "opdate",
            "opmode",
        ],
        "AShareCalendar": ["trade_days"],
    }

    # 检查输入表与字段是否齐备。
    for table, cols in required_columns.items():
        if table not in df:
            raise ValueError(f"缺少输入表：{table}")
        missing_cols = [c for c in cols if c not in df[table].columns]
        if missing_cols:
            raise ValueError(f"表 {table} 缺少字段：{missing_cols}")

    start_date = pd.Timestamp("2020-01-01")

    # 使用独立工作表，避免修改传入数据。
    cal = df["AShareCalendar"][["trade_days"]].copy()
    cons = df["AShareConsensusData"][required_columns["AShareConsensusData"]].copy()
    inc = df["AShareIncome"][required_columns["AShareIncome"]].copy()

    # 建立 A 股交易日序列。
    cal["trade_days"] = pd.to_datetime(cal["trade_days"], errors="coerce")
    trade_days = (
        cal["trade_days"]
        .dropna()
        .dt.normalize()
        .drop_duplicates()
        .sort_values()
    )
    trade_days = trade_days[trade_days >= start_date].reset_index(drop=True)

    if trade_days.empty:
        return pd.DataFrame(columns=["date", "instrument", "factor"])

    # ------------------------------------------------------------------
    # 准备一致预期数据：仅保留 FY1，按股票和预测日期对齐最新可得值。
    # ------------------------------------------------------------------
    cons["est_dt"] = pd.to_datetime(cons["est_dt"], errors="coerce").dt.normalize()
    cons["est_report_dt"] = pd.to_datetime(cons["est_report_dt"], errors="coerce")
    cons["opdate"] = pd.to_datetime(cons["opdate"], errors="coerce")
    cons["eps_avg"] = pd.to_numeric(cons["eps_avg"], errors="coerce")
    cons["s_est_yeartype"] = (
        cons["s_est_yeartype"]
        .astype("string")
        .str.strip()
        .str.upper()
    )

    cons = cons[
        cons["s_est_yeartype"].eq("FY1").fillna(False)
    ].copy()
    cons = cons.dropna(subset=["s_info_windcode", "est_dt"])
    cons = cons.rename(
        columns={
            "s_info_windcode": "instrument",
            "est_dt": "est_date",
            "eps_avg": "eps_fy1_mean",
        }
    )

    if not cons.empty:
        # 同一股票同一预测发布日只保留一条：优先 opdate、est_report_dt 更新者。
        cons = cons.sort_values(
            ["instrument", "est_date", "opdate", "est_report_dt"],
            na_position="first",
        )
        cons = cons.drop_duplicates(["instrument", "est_date"], keep="last")
        cons = cons[["est_date", "instrument", "eps_fy1_mean"]].copy()
    else:
        cons = pd.DataFrame(columns=["est_date", "instrument", "eps_fy1_mean"])

    # ------------------------------------------------------------------
    # 准备财务数据：保留公告可得时间、报告期、报表类型及财务字段。
    # 财务数据可得日严格使用声明字段 ann_dt，不使用 actual_ann_dt。
    # ------------------------------------------------------------------
    inc["report_period"] = pd.to_datetime(inc["report_period"], errors="coerce")
    inc["ann_dt"] = pd.to_datetime(inc["ann_dt"], errors="coerce")
    inc["actual_ann_dt"] = pd.to_datetime(inc["actual_ann_dt"], errors="coerce")
    inc["opdate"] = pd.to_datetime(inc["opdate"], errors="coerce")
    inc["net_profit_excl_min_int_inc"] = pd.to_numeric(
        inc["net_profit_excl_min_int_inc"], errors="coerce"
    )
    inc["oper_rev"] = pd.to_numeric(inc["oper_rev"], errors="coerce")

    # 严格按公告日 ann_dt 对齐，避免改变可得时点。
    inc["avail_date"] = inc["ann_dt"]
    inc = inc.dropna(
        subset=["s_info_windcode", "report_period", "avail_date"]
    )
    inc = inc.rename(columns={"s_info_windcode": "instrument"})

    # 财务快照限定合并报表口径。
    # Wind 合并报表标准代码为 408001000；同时兼容文本形式“合并报表”及含“合并”的文本口径。
    # 统一标记为同一合并报表类型，并按同类型匹配上年同期快照。
    st_norm = inc["statement_type"].astype("string").str.strip()
    st_code = st_norm.str.replace(r"\.0$", "", regex=True)
    exact_consolidated = (
        st_code.eq("408001000").fillna(False)
        | st_norm.eq("合并报表").fillna(False)
    )
    is_consolidated = exact_consolidated | st_norm.str.contains("合并", na=False)

    inc = inc.loc[is_consolidated].copy()

    if not inc.empty:
        inc["_st_priority"] = exact_consolidated.loc[inc.index].astype("int64")
        inc["statement_type"] = "CONSOLIDATED"

        # 同一股票、报告期、报表类型、公告日只保留一个确定版本。
        inc = inc.sort_values(
            [
                "instrument",
                "report_period",
                "statement_type",
                "avail_date",
                "_st_priority",
                "opdate",
            ],
            na_position="first",
        )
        inc = inc.drop_duplicates(
            ["instrument", "report_period", "statement_type", "avail_date"],
            keep="last",
        )

        inc_versions = inc[
            [
                "instrument",
                "report_period",
                "statement_type",
                "avail_date",
                "net_profit_excl_min_int_inc",
                "oper_rev",
            ]
        ].rename(
            columns={
                "net_profit_excl_min_int_inc": "net_profit",
                "oper_rev": "revenue",
            }
        )
    else:
        inc_versions = pd.DataFrame(
            columns=[
                "instrument",
                "report_period",
                "statement_type",
                "avail_date",
                "net_profit",
                "revenue",
            ]
        )

    # 证券范围由当时可得数据确定：保留在 2020-01-01 之后仍有一致预期或财务数据的股票。
    cons_inst = set()
    if not cons.empty:
        cons_inst = set(
            cons.loc[cons["est_date"] >= start_date, "instrument"].dropna()
        )

    inc_inst = set()
    if not inc_versions.empty:
        inc_inst = set(
            inc_versions.loc[
                inc_versions["avail_date"] >= start_date, "instrument"
            ].dropna()
        )

    instruments = sorted(cons_inst | inc_inst)
    if not instruments:
        return pd.DataFrame(columns=["date", "instrument", "factor"])

    # 建立日频面板：每个交易日、每只证券一行。
    panel = pd.MultiIndex.from_product(
        [trade_days, instruments], names=["date", "instrument"]
    ).to_frame(index=False)
    panel["_row_id"] = pd.RangeIndex(len(panel))

    # ------------------------------------------------------------------
    # 一致预期：按观察日取最新可得 FY1 EPS，并计算 20 个交易日滞后。
    # ------------------------------------------------------------------
    if not cons.empty:
        panel = panel.sort_values(["date", "instrument"])
        cons_sorted = cons.sort_values(["est_date", "instrument"])
        panel = pd.merge_asof(
            panel,
            cons_sorted,
            left_on="date",
            right_on="est_date",
            by="instrument",
            direction="backward",
        )
        panel = panel.drop(columns=["est_date"])
    else:
        panel["eps_fy1_mean"] = pd.NA

    panel["eps_fy1_mean"] = pd.to_numeric(
        panel["eps_fy1_mean"], errors="coerce"
    )

    # 严格按交易日计数，取同一股票 20 个交易日前的值。
    panel = panel.sort_values(["instrument", "date"])
    panel["eps_fy1_mean_lag20"] = (
        panel.groupby("instrument")["eps_fy1_mean"].shift(20)
    )

    # ------------------------------------------------------------------
    # 财务数据：确定观察日已公告的最新报告期。
    # ------------------------------------------------------------------
    if not inc_versions.empty:
        # 每个报告期首次可得的公告日；用累计最大值保证选择最新报告期。
        period_avail = (
            inc_versions.groupby(
                ["instrument", "report_period"], as_index=False
            )["avail_date"]
            .min()
        )
        period_avail = period_avail.sort_values(
            ["instrument", "avail_date", "report_period"]
        )
        period_avail["latest_report_period"] = (
            period_avail.groupby("instrument")["report_period"].cummax()
        )
        period_avail = period_avail.sort_values(
            ["instrument", "avail_date", "report_period"]
        )
        period_avail = period_avail.drop_duplicates(
            ["instrument", "avail_date"], keep="last"
        )
        period_avail_for_merge = period_avail[
            ["avail_date", "instrument", "latest_report_period"]
        ].sort_values(["avail_date", "instrument"])

        panel = panel.sort_values(["date", "instrument"])
        panel = pd.merge_asof(
            panel,
            period_avail_for_merge,
            left_on="date",
            right_on="avail_date",
            by="instrument",
            direction="backward",
        )
        panel = panel.rename(columns={"latest_report_period": "report_period"})
        panel = panel.drop(columns=["avail_date"])
    else:
        panel["report_period"] = pd.Series(
            pd.NaT, index=panel.index, dtype="datetime64[ns]"
        )

    # ------------------------------------------------------------------
    # 当前报告期财务值：选择该报告期在观察日已可得的最新版本。
    # ------------------------------------------------------------------
    current_cols = [
        "net_profit_current",
        "revenue_current",
        "statement_type_current",
        "current_avail_date",
    ]

    if not inc_versions.empty:
        inc_current = inc_versions.copy()
        inc_current = inc_current.sort_values(
            ["instrument", "report_period", "avail_date", "statement_type"],
            na_position="first",
        )
        inc_current = inc_current.drop_duplicates(
            ["instrument", "report_period", "avail_date"], keep="last"
        )
        inc_current = inc_current[
            [
                "avail_date",
                "instrument",
                "report_period",
                "statement_type",
                "net_profit",
                "revenue",
            ]
        ].sort_values(["avail_date", "instrument", "report_period"])

        left_current = panel.loc[
            panel["report_period"].notna(),
            ["_row_id", "date", "instrument", "report_period"],
        ].copy()
        left_current = left_current.sort_values(
            ["date", "instrument", "report_period"]
        )

        merged_current = pd.merge_asof(
            left_current,
            inc_current,
            left_on="date",
            right_on="avail_date",
            by=["instrument", "report_period"],
            direction="backward",
        )
        merged_current = merged_current.rename(
            columns={
                "net_profit": "net_profit_current",
                "revenue": "revenue_current",
                "statement_type": "statement_type_current",
                "avail_date": "current_avail_date",
            }
        )

        for col in current_cols:
            if col not in merged_current.columns:
                merged_current[col] = pd.NA

        panel = panel.merge(
            merged_current[["_row_id"] + current_cols],
            on="_row_id",
            how="left",
        )
    else:
        for col in current_cols:
            panel[col] = pd.NA

    # ------------------------------------------------------------------
    # 上年同期财务值：同报告期、同报表类型的独立快照，按观察日可得版本对齐。
    # ------------------------------------------------------------------
    panel["prior_report_period"] = (
        panel["report_period"] - pd.DateOffset(years=1)
    )

    prior_cols = [
        "net_profit_prior_year",
        "revenue_prior_year",
        "prior_avail_date",
    ]

    if not inc_versions.empty:
        left_prior = panel.loc[
            panel["prior_report_period"].notna()
            & panel["statement_type_current"].notna(),
            [
                "_row_id",
                "date",
                "instrument",
                "prior_report_period",
                "statement_type_current",
            ],
        ].copy()
        left_prior = left_prior.rename(
            columns={
                "prior_report_period": "report_period",
                "statement_type_current": "statement_type",
            }
        )
        left_prior = left_prior.sort_values(
            ["date", "instrument", "report_period", "statement_type"]
        )

        inc_versions_sorted = inc_versions.sort_values(
            ["avail_date", "instrument", "report_period", "statement_type"]
        )

        merged_prior = pd.merge_asof(
            left_prior,
            inc_versions_sorted,
            left_on="date",
            right_on="avail_date",
            by=["instrument", "report_period", "statement_type"],
            direction="backward",
        )
        merged_prior = merged_prior.rename(
            columns={
                "net_profit": "net_profit_prior_year",
                "revenue": "revenue_prior_year",
                "avail_date": "prior_avail_date",
            }
        )

        for col in prior_cols:
            if col not in merged_prior.columns:
                merged_prior[col] = pd.NA

        panel = panel.merge(
            merged_prior[["_row_id"] + prior_cols],
            on="_row_id",
            how="left",
        )
    else:
        for col in prior_cols:
            panel[col] = pd.NA

    # ------------------------------------------------------------------
    # 按公式计算三个 SAFE_GROWTH 分量并合成因子。
    # ------------------------------------------------------------------
    eps_current = pd.to_numeric(panel["eps_fy1_mean"], errors="coerce")
    eps_prior = pd.to_numeric(panel["eps_fy1_mean_lag20"], errors="coerce")

    eps_growth = eps_current / eps_prior - 1.0
    eps_growth = eps_growth.where(
        eps_current.notna() & eps_prior.notna() & (eps_prior > 0)
    )

    np_current = pd.to_numeric(panel["net_profit_current"], errors="coerce")
    np_prior = pd.to_numeric(panel["net_profit_prior_year"], errors="coerce")

    np_growth = np_current / np_prior - 1.0
    np_growth = np_growth.where(
        np_current.notna() & np_prior.notna() & (np_prior > 0)
    )

    rev_current = pd.to_numeric(panel["revenue_current"], errors="coerce")
    rev_prior = pd.to_numeric(panel["revenue_prior_year"], errors="coerce")

    rev_growth = rev_current / rev_prior - 1.0
    rev_growth = rev_growth.where(
        rev_current.notna() & rev_prior.notna() & (rev_prior > 0)
    )

    factor = eps_growth + np_growth - rev_growth
    factor = factor.where(
        ~factor.isin([float("inf"), float("-inf")])
    )
    panel["factor"] = factor

    # ------------------------------------------------------------------
    # 输出：仅保留 2020-01-01 起的 A 股交易日，date、instrument、factor 三列。
    # ------------------------------------------------------------------
    result = panel[["date", "instrument", "factor"]].copy()
    result = result[result["date"] >= start_date]
    result = result.sort_values(["date", "instrument"]).reset_index(drop=True)

    return result
