# 逻辑构造；使用配套 Wind SQL 的输出。
# 假设/待确认：原文未披露单独代销金融产品收入，使用手续费及佣金净收入作为更宽的代理；该科目包含经纪、投行、资管等费用，可能稀释纯财富管理信号。
# 假设/待确认：使用全市场A股资金净流入额/成交额作为基金申赎与财富管理景气的日频代理；并非基金产品资金流本身，可能受股票交易、融资等影响。
# 假设/待确认：假设资金净流入增加提升客户风险偏好和基金产品申购/保有规模，进而提升代销收入；若赎回主导或资金流与基金申赎背离，方向可能相反。
# 假设/待确认：财务数据按公告日不晚于观察日的最新可得版本对齐，不使用未来信息；缺失保留NaN。
# 假设/待确认：个股自身NET_INFLOW或AMOUNT缺失不影响其信号，只要其财务字段有效且当日市场聚合有效；市场聚合剔除缺失个股。
# 假设/待确认：非金融企业费用收入占比可能不反映财富管理业务，信号噪声较大；因子不按行业筛选，仅要求公式所需数据有效。
# 假设/待确认：不将中国银河案例数值作为常量或筛选条件。

import pandas as pd


def _empty_result():
    """返回规范的空结果。"""
    return pd.DataFrame({
        "date": pd.Series(dtype="datetime64[ns]"),
        "instrument": pd.Series(dtype="object"),
        "factor": pd.Series(dtype="float64"),
    })


def _to_wind_date(series):
    """将 Wind 常见日期格式转换为 pandas 日期；无法转换的保留 NaT。"""
    s = series if isinstance(series, pd.Series) else pd.Series(series)

    if pd.api.types.is_datetime64_any_dtype(s):
        return pd.to_datetime(s, errors="coerce").dt.normalize()

    txt = s.astype("string").str.strip()
    # 兼容 20200101.0 / 20200101 这类数值转字符串后的形式
    txt = txt.str.replace(r"\.0$", "", regex=True)
    parsed = pd.to_datetime(txt, format="%Y%m%d", errors="coerce")

    mask = parsed.isna() & txt.notna() & txt.ne("")
    if mask.any():
        try:
            parsed2 = pd.to_datetime(s.loc[mask], errors="coerce", format="mixed")
        except TypeError:
            parsed2 = pd.to_datetime(s.loc[mask], errors="coerce")
        parsed.loc[mask] = parsed2

    return parsed.dt.normalize()


def _to_num(series):
    """转为浮点数，并将正负无穷设为缺失。"""
    out = pd.to_numeric(series, errors="coerce").astype("float64")
    return out.replace([float("inf"), float("-inf")], float("nan"))


def _clean_instrument(series):
    """清洗证券代码为字符串，空串转为缺失。"""
    s = series.astype("string").str.strip()
    s = s.mask(s.eq(""))
    return s.astype("object")


def compute_WealthManagementFundFlowExposure(df):
    """
    计算财富管理资金流暴露因子。

    因子：
        (手续费及佣金净收入 / 营业收入) *
        (全市场A股资金净流入额 / 全市场A股成交额)

    其中：
    - 财务字段使用观察日已公告的最新报告期版本，且手续费及佣金净收入、营业收入
      必须来自同一证券、同一报告期，并均大于 0；
    - 同一证券、同一报告期、同一公告日若存在多个 statement_type，按稳定排序
      选取单一记录参与计算，不解释枚举含义，也不要求不同 statement_type 数值一致；
    - 市场资金流强度按每个交易日对全部 A 股有效样本横截面求和后计算；
    - 个股自身 NET_INFLOW 或 AMOUNT 缺失不影响其信号，只要其财务字段有效且当日
      市场聚合有效；
    - 仅读取 2020-01-01 起的数据，缺失保留 NaN。
    """
    required_columns = {
        "AShareIncome": [
            "s_info_windcode",
            "report_period",
            "ann_dt",
            "statement_type",
            "net_handling_chrg_comm_inc",
            "oper_rev",
        ],
        "AShareMoneyflow": [
            "s_info_windcode",
            "trade_dt",
            "s_mfd_inflow",
        ],
        "AShareEODPrices": [
            "s_info_windcode",
            "trade_dt",
            "s_dq_amount",
        ],
        "AShareCalendar": [
            "trade_days",
        ],
    }

    # 检查输入表及列是否齐备
    for table, cols in required_columns.items():
        if table not in df:
            raise ValueError(f"缺少输入表：{table}")
        missing = [c for c in cols if c not in df[table].columns]
        if missing:
            raise ValueError(f"表 {table} 缺少列：{missing}")

    start_date = pd.Timestamp("2020-01-01")

    # ------------------------------------------------------------------
    # 交易日历
    # ------------------------------------------------------------------
    cal = df["AShareCalendar"][["trade_days"]].copy()
    cal["date"] = _to_wind_date(cal["trade_days"])
    cal = cal.dropna(subset=["date"])
    cal = cal[cal["date"] >= start_date]
    cal_dates = cal["date"].drop_duplicates().sort_values().reset_index(drop=True)

    if cal_dates.empty:
        return _empty_result()

    # ------------------------------------------------------------------
    # 日频资金流与成交额
    # ------------------------------------------------------------------
    flow = df["AShareMoneyflow"][["s_info_windcode", "trade_dt", "s_mfd_inflow"]].copy()
    flow["date"] = _to_wind_date(flow["trade_dt"])
    flow["instrument"] = _clean_instrument(flow["s_info_windcode"])
    flow["net_inflow"] = _to_num(flow["s_mfd_inflow"])
    flow = flow.dropna(subset=["date", "instrument"])
    flow = flow[(flow["date"] >= start_date) & (flow["date"].isin(cal_dates))]
    flow = flow[["date", "instrument", "net_inflow"]].copy()

    amount = df["AShareEODPrices"][["s_info_windcode", "trade_dt", "s_dq_amount"]].copy()
    amount["date"] = _to_wind_date(amount["trade_dt"])
    amount["instrument"] = _clean_instrument(amount["s_info_windcode"])
    amount["amount"] = _to_num(amount["s_dq_amount"])
    amount = amount.dropna(subset=["date", "instrument"])
    amount = amount[(amount["date"] >= start_date) & (amount["date"].isin(cal_dates))]
    amount = amount[["date", "instrument", "amount"]].copy()

    # 当日 A 股证券范围：由资金流表与行情表当日出现的证券共同决定
    flow_keys = flow[["date", "instrument"]].copy()
    amount_keys = amount[["date", "instrument"]].copy()
    daily_universe = pd.concat([flow_keys, amount_keys], ignore_index=True)
    daily_universe = daily_universe.dropna(subset=["date", "instrument"])
    daily_universe = daily_universe.drop_duplicates(subset=["date", "instrument"])

    if daily_universe.empty:
        return _empty_result()

    # 全市场横截面求和：缺失值忽略，全缺失时保留 NaN
    if flow.empty:
        m_inflow = pd.DataFrame({
            "date": pd.Series(dtype="datetime64[ns]"),
            "market_inflow": pd.Series(dtype="float64"),
        })
    else:
        m_inflow = (
            flow.groupby("date", as_index=False)["net_inflow"]
            .sum(min_count=1)
            .rename(columns={"net_inflow": "market_inflow"})
        )

    if amount.empty:
        m_amount = pd.DataFrame({
            "date": pd.Series(dtype="datetime64[ns]"),
            "market_amount": pd.Series(dtype="float64"),
        })
    else:
        m_amount = (
            amount.groupby("date", as_index=False)["amount"]
            .sum(min_count=1)
            .rename(columns={"amount": "market_amount"})
        )

    market = m_inflow.merge(m_amount, on="date", how="outer")
    market["market_ratio"] = market["market_inflow"] / market["market_amount"]
    market["market_ratio"] = market["market_ratio"].replace(
        [float("inf"), float("-inf")], float("nan")
    )
    # 分母为 0 时返回 NaN
    market.loc[market["market_amount"].eq(0), "market_ratio"] = float("nan")

    # ------------------------------------------------------------------
    # 财务数据：按证券、报告期、公告日选取单一报表记录参与计算
    # ------------------------------------------------------------------
    inc = df["AShareIncome"][
        [
            "s_info_windcode",
            "report_period",
            "ann_dt",
            "statement_type",
            "net_handling_chrg_comm_inc",
            "oper_rev",
        ]
    ].copy()

    inc["instrument"] = _clean_instrument(inc["s_info_windcode"])
    inc["ann_dt"] = _to_wind_date(inc["ann_dt"])
    inc["report_period"] = _to_wind_date(inc["report_period"])
    inc["fee"] = _to_num(inc["net_handling_chrg_comm_inc"])
    inc["revenue"] = _to_num(inc["oper_rev"])

    # 2020-01-01 之前原始记录不读取
    inc = inc.dropna(subset=["instrument", "ann_dt", "report_period"])
    inc = inc[inc["ann_dt"] >= start_date]

    if inc.empty:
        return _empty_result()

    # 同一证券、同一报告期、同一公告日可能存在多个 statement_type。
    # 不解释报表类型枚举，仅按稳定排序选取单一记录，避免依赖查询返回顺序。
    inc["_stmt_sort"] = inc["statement_type"].astype("string")
    inc = inc.sort_values(
        ["instrument", "ann_dt", "report_period", "_stmt_sort"],
        kind="mergesort",
        na_position="last",
    )
    inc_single = inc.drop_duplicates(
        subset=["instrument", "ann_dt", "report_period"],
        keep="first",
    ).copy()

    inc_single["fin_ratio"] = (
        inc_single["fee"] / inc_single["revenue"]
    ).where(
        (inc_single["fee"] > 0) & (inc_single["revenue"] > 0)
    )
    inc_single["fin_ratio"] = inc_single["fin_ratio"].replace(
        [float("inf"), float("-inf")], float("nan")
    )

    if inc_single.empty:
        return _empty_result()

    # 为 merge_asof 准备财务版本记录：同一报告期保留不同公告日版本
    records = inc_single[["instrument", "report_period", "ann_dt", "fin_ratio"]].copy()
    records["chosen_period_int"] = records["report_period"].astype("int64")
    records = records[["instrument", "chosen_period_int", "ann_dt", "fin_ratio"]].copy()

    # 每个公告日，计算截至该日已公告的最大报告期作为当时的最新报告期
    ann_max = (
        inc_single.groupby(["instrument", "ann_dt"], as_index=False)["report_period"]
        .max()
    )
    ann_max["report_period_int"] = ann_max["report_period"].astype("int64")
    ann_max = ann_max.sort_values(["instrument", "ann_dt"], kind="mergesort")
    ann_max["chosen_period_int"] = (
        ann_max.groupby("instrument", sort=False)["report_period_int"].cummax()
    )

    events_base = ann_max[["instrument", "ann_dt", "chosen_period_int"]].rename(
        columns={"ann_dt": "avail_date"}
    )
    events_base = events_base.sort_values(
        ["avail_date", "instrument", "chosen_period_int"],
        kind="mergesort",
    )
    records = records.sort_values(
        ["ann_dt", "instrument", "chosen_period_int"],
        kind="mergesort",
    )

    # 对每个公告事件，取当时最新报告期下、公告日不晚于该事件的最新版本
    events = pd.merge_asof(
        events_base,
        records,
        left_on="avail_date",
        right_on="ann_dt",
        by=["instrument", "chosen_period_int"],
        direction="backward",
    )
    events = events[["avail_date", "instrument", "fin_ratio"]].copy()

    # 只保留在 2020 年后至少出现过一次有效财务比率的证券
    valid_inst = set(events.loc[events["fin_ratio"].notna(), "instrument"])
    if not valid_inst:
        return _empty_result()

    # ------------------------------------------------------------------
    # 构造日频面板：按证券在 A 股日频数据中的首末出现日保留交易日
    # ------------------------------------------------------------------
    active_range = (
        daily_universe.groupby("instrument", as_index=False)
        .agg(min_date=("date", "min"), max_date=("date", "max"))
    )
    active_range = active_range[active_range["instrument"].isin(valid_inst)]

    if active_range.empty:
        return _empty_result()

    cal_df = cal_dates.rename("date").to_frame()
    panel = active_range.merge(cal_df, how="cross")
    panel = panel[
        (panel["date"] >= panel["min_date"]) & (panel["date"] <= panel["max_date"])
    ]
    panel = panel[["date", "instrument"]].copy()

    if panel.empty:
        return _empty_result()

    # ------------------------------------------------------------------
    # 财务比率按公告日 as-of 对齐到日频；市场资金流强度按日期对齐
    # ------------------------------------------------------------------
    panel = panel.sort_values(["date", "instrument"], kind="mergesort")
    events = events.sort_values(["avail_date", "instrument"], kind="mergesort")

    panel = pd.merge_asof(
        panel,
        events,
        left_on="date",
        right_on="avail_date",
        by="instrument",
        direction="backward",
    )

    panel = panel.merge(
        market[["date", "market_ratio"]],
        on="date",
        how="left",
        sort=False,
    )

    panel["factor"] = panel["fin_ratio"] * panel["market_ratio"]
    panel["factor"] = panel["factor"].replace(
        [float("inf"), float("-inf")], float("nan")
    )

    out = panel[["date", "instrument", "factor"]].copy()
    out = out.drop_duplicates(subset=["date", "instrument"], keep="last")
    out = out.sort_values(["date", "instrument"], kind="mergesort").reset_index(drop=True)

    return out
