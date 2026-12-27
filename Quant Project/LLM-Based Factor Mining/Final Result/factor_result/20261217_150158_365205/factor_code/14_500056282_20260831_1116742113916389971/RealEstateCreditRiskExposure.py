# 逻辑构造；使用配套 Wind SQL 的输出。
# 假设/待确认：原计划所需的银行贷款分项余额和申万房地产行业指数收盘点位在给定Wind表用途摘要及上次映射中不可得；本方案继续用日行情收益与行业分类构造房地产行业等权收益基准，并以银行收益对该基准的60日滚动beta作为市场隐含地产敞口代理。
# 假设/待确认：Plan 2 的 Oracle 预检因所引用对象不存在失败；本方案不再引用 AShareIndustriesClassView 视图，行业分类改为 AShareIndustriesClass 基础表的观察日快照；若该基础表仍不可得，相应日期或股票缺失，不用固定清单替代。
# 假设/待确认：滚动beta是权益市场对地产冲击的敏感度，不等同于合同层面的涉房贷款占比；它可能受银行其他业务、市场情绪、政策干预和个股新闻影响，属于可观测但带噪声的敞口代理。
# 假设/待确认：以不良贷款率升高和拨备覆盖率下降作为风控不到位的调节变量，保留原文“敞口×风控质量”的必要条件；不良率和拨备覆盖率按同一报告期对齐，缺失时不进入当日有效截面。
# 假设/待确认：不良率按小数口径使用；若上游提供百分比口径则需先除以100。拨备覆盖率按小数口径使用且必须大于0；若上游提供250表示250%则需先除以100。
# 假设/待确认：MAX(...,0)把负的beta视为无正向地产信用风险敞口，是研究约定；不做行业中性化、市值中性化或其他与原文机制无关的调整。
# 假设/待确认：房地产行业收益基准由观察日时点可得的行业分类和日收益率等权构造，不使用固定成分股名单；分类或日收益缺失时不填充。
# 假设/待确认：截面标准化要求至少5只有效股票且标准差非零，否则该日该因子缺失；这是可排序截面信号的完整性约定，不构成股票池限制。
# 假设/待确认：财报数据按公告日实际可得版本对齐，不使用后续重述值回填；未披露、口径缺失或历史窗口不足时保留缺失，不插值、不填充。2020-01-01之前记录不读取，窗口或基期不足时保留缺失。
# 假设/待确认：wind_capabilities仅说明表用途，不证明字段一定可得；若AShareBankIndicator、AShareEODPrices或AShareIndustriesClass字段实际不可得，相应股票或日期缺失。

import math
import pandas as pd


def compute_RealEstateCreditRiskExposure(df):
    """
    计算 RealEstateCreditRiskExposure 因子。

    因子含义：
    以银行日收益对 A 股房地产行业等权日收益的 60 日滚动 beta 作为市场隐含地产敞口，
    乘以由不良率与拨备覆盖率构成的风控质量乘数，得到个股风险敞口；
    再对每日有效截面做 z-score 标准化，并乘以房地产行业最近 20 个交易日累计收益。

    返回：
    DataFrame，恰好包含 date、instrument、factor 三列，日频。
    """

    required_columns = {
        "AShareEODPrices": [
            "s_info_windcode",
            "trade_dt",
            "s_dq_pctchange",
            "s_dq_adjclose",
            "s_dq_tradestatus",
        ],
        "AShareIndustriesClass": [
            "s_info_windcode",
            "wind_ind_code",
            "entry_dt",
            "remove_dt",
            "cur_sign",
        ],
        "AShareIndustriesCode": ["industriescode", "industriesname"],
        "AShareBankIndicator": [
            "s_info_windcode",
            "ann_dt",
            "report_period",
            "statement_type",
            "npl_ratio",
            "npl_provision_coverage",
            "opdate",
        ],
        "AShareCalendar": ["trade_days"],
    }

    # 检查输入表与字段是否齐备
    for table_name, cols in required_columns.items():
        if table_name not in df:
            raise ValueError(f"缺少输入表：{table_name}")
        missing_cols = [c for c in cols if c not in df[table_name].columns]
        if missing_cols:
            raise ValueError(f"输入表 {table_name} 缺少字段：{missing_cols}")

    def _parse_date(series):
        """兼容 Wind 常见日期格式：YYYYMMDD、字符串日期、datetime。"""
        if pd.api.types.is_datetime64_any_dtype(series):
            return pd.to_datetime(series, errors="coerce")
        s = series.astype("string")
        s = s.str.replace(r"\.0$", "", regex=True)
        dt = pd.to_datetime(s, format="%Y%m%d", errors="coerce")
        mask = dt.isna()
        if mask.any():
            dt2 = pd.to_datetime(s[mask], errors="coerce")
            dt.loc[mask] = dt2
        return dt

    # 交易日历：只使用 2020-01-01 起的 A 股交易日
    cal = df["AShareCalendar"][["trade_days"]].copy()
    cal["trade_days"] = _parse_date(cal["trade_days"])
    cal = cal.dropna(subset=["trade_days"]).drop_duplicates()
    obs_dates = cal.loc[
        cal["trade_days"] >= pd.Timestamp("2020-01-01"), "trade_days"
    ].sort_values().unique()
    obs_dates = pd.DatetimeIndex(obs_dates)

    if len(obs_dates) == 0:
        return pd.DataFrame(columns=["date", "instrument", "factor"])

    # 个股日行情：派生 STOCK_DAILY_RETURN
    eod = df["AShareEODPrices"][
        [
            "s_info_windcode",
            "trade_dt",
            "s_dq_pctchange",
            "s_dq_adjclose",
            "s_dq_tradestatus",
        ]
    ].copy()
    eod["instrument"] = eod["s_info_windcode"].astype(str)
    eod["date"] = _parse_date(eod["trade_dt"])
    eod = eod.dropna(subset=["instrument", "date"])
    eod = eod[
        (eod["date"] >= pd.Timestamp("2020-01-01"))
        & (eod["date"].isin(obs_dates))
    ].copy()

    eod["tradestatus_num"] = pd.to_numeric(eod["s_dq_tradestatus"], errors="coerce")
    # Wind 交易状态数值口径：1 表示正常交易；其他或无法解析均视为非正常交易。
    # 停牌/无交易日收益置为缺失，不用 0 收益填充。
    eod["trade_ok"] = eod["tradestatus_num"].eq(1)
    eod["pct_num"] = pd.to_numeric(eod["s_dq_pctchange"], errors="coerce")
    eod["adjclose_num"] = pd.to_numeric(eod["s_dq_adjclose"], errors="coerce")

    # 同一证券同一交易日若有多条记录，优先正常交易且复权价非空者；保持确定性
    eod = eod.sort_values(
        ["instrument", "date", "trade_ok", "adjclose_num"],
        ascending=[True, True, False, False],
        na_position="last",
    )
    eod = eod.drop_duplicates(["instrument", "date"], keep="first")
    eod = eod.sort_values(["instrument", "date"]).reset_index(drop=True)

    # 直接收益率：Wind 百分比口径转小数，停牌/非正常交易置缺失
    eod["ret_direct"] = eod["pct_num"] / 100.0
    eod["ret_direct"] = eod["ret_direct"].where(eod["trade_ok"])

    # 复权收盘价回算收益率；当前日必须正常交易
    eod["prev_adjclose"] = eod.groupby("instrument", sort=False)[
        "adjclose_num"
    ].shift(1)
    adj_ret = eod["adjclose_num"] / eod["prev_adjclose"] - 1.0
    adj_valid = (
        eod["trade_ok"]
        & eod["adjclose_num"].notna()
        & eod["prev_adjclose"].notna()
        & (eod["prev_adjclose"] != 0)
    )
    eod["adj_ret"] = adj_ret.where(adj_valid)
    eod["ret"] = eod["ret_direct"].where(eod["ret_direct"].notna(), eod["adj_ret"])
    eod["ret"] = eod["ret"].replace([float("inf"), float("-inf")], float("nan"))

    all_stock_daily = eod[["date", "instrument", "ret"]].copy().reset_index(drop=True)

    # 房地产行业代码映射：仅使用行业名称精确等于“房地产”的代码；
    # 无法确定时视为无房地产成员，不用关键词模糊匹配或固定代码猜测。
    code_map = df["AShareIndustriesCode"].copy()
    code_map["industriescode"] = code_map["industriescode"].astype(str).str.strip()
    code_map["industriesname"] = code_map["industriesname"].astype(str).str.strip()
    re_codes = set(
        code_map.loc[
            code_map["industriesname"] == "房地产", "industriescode"
        ].dropna().unique()
    )

    # 行业分类基础表：保留区间记录，按观察日与 entry_dt/remove_dt 判断是否房地产。
    ind = df["AShareIndustriesClass"][
        ["s_info_windcode", "wind_ind_code", "entry_dt", "remove_dt", "cur_sign"]
    ].copy()
    ind["instrument"] = ind["s_info_windcode"].astype(str)
    ind["wind_ind_code"] = ind["wind_ind_code"].astype(str).str.strip()
    ind["entry_dt"] = _parse_date(ind["entry_dt"])
    ind["remove_dt"] = _parse_date(ind["remove_dt"])
    ind = ind.dropna(subset=["instrument", "entry_dt"])
    # 明显无效的 remove_dt（早于 entry_dt）视为无失效日
    invalid_remove = ind["remove_dt"].notna() & (ind["remove_dt"] < ind["entry_dt"])
    ind.loc[invalid_remove, "remove_dt"] = pd.NaT

    if len(re_codes) > 0:
        re_ind = ind[ind["wind_ind_code"].isin(re_codes)][
            ["instrument", "entry_dt", "remove_dt"]
        ].copy()
    else:
        re_ind = pd.DataFrame(columns=["instrument", "entry_dt", "remove_dt"])

    # 判断每只股票每个日收益观测日是否属于房地产行业。
    # 保留同一股票的多条行业记录，只要存在一条覆盖观察日的房地产记录即标记为真。
    if len(re_ind) > 0 and len(all_stock_daily) > 0:
        left = all_stock_daily[["date", "instrument"]].copy()
        left["_row"] = left.index
        left = left[["_row", "date", "instrument"]]
        merged_ind = left.merge(re_ind, on="instrument", how="inner")
        mask = (merged_ind["date"] >= merged_ind["entry_dt"]) & (
            merged_ind["remove_dt"].isna()
            | (merged_ind["date"] < merged_ind["remove_dt"])
        )
        hit_rows = merged_ind.loc[mask, "_row"].drop_duplicates()
        all_stock_daily["is_re"] = all_stock_daily.index.isin(hit_rows)
    else:
        all_stock_daily["is_re"] = False

    # 房地产行业等权日收益：最少 5 只有效房地产行业成员，否则该日基准缺失。
    re_members = all_stock_daily[
        all_stock_daily["is_re"] & all_stock_daily["ret"].notna()
    ]
    re_daily = (
        re_members.groupby("date")["ret"]
        .agg(count="count", mean="mean")
        .reset_index()
    )
    re_daily["re_ret"] = re_daily["mean"].where(re_daily["count"] >= 5)
    re_daily = re_daily[["date", "re_ret"]]
    re_series = re_daily.set_index("date")["re_ret"].reindex(obs_dates)
    re_series = re_series.replace([float("inf"), float("-inf")], float("nan"))
    re_df = pd.DataFrame({"date": obs_dates, "re_ret": re_series.to_numpy()})

    # 银行指标：ann_dt >= 2020-01-01 的记录；按报告期、公告日和口径选择完整记录。
    bank_raw = df["AShareBankIndicator"].copy()
    bank_raw["instrument"] = bank_raw["s_info_windcode"].astype(str)
    bank_raw["ann_dt"] = _parse_date(bank_raw["ann_dt"])
    bank_raw["report_period"] = _parse_date(bank_raw["report_period"])
    bank_raw["opdate"] = _parse_date(bank_raw["opdate"])

    bank_universe = bank_raw["instrument"].dropna().unique()

    bank = bank_raw[bank_raw["ann_dt"] >= pd.Timestamp("2020-01-01")].copy()
    # Wind 银行指标通常为百分比口径，转小数：不良率 1.5 -> 0.015，拨备覆盖率 250 -> 2.5
    bank["npl_decimal"] = pd.to_numeric(bank["npl_ratio"], errors="coerce") / 100.0
    bank["cov_decimal"] = (
        pd.to_numeric(bank["npl_provision_coverage"], errors="coerce") / 100.0
    )
    bank["npl_decimal"] = bank["npl_decimal"].replace(
        [float("inf"), float("-inf")], float("nan")
    )
    bank["cov_decimal"] = bank["cov_decimal"].replace(
        [float("inf"), float("-inf")], float("nan")
    )

    # 只保留不良率与拨备覆盖率同时有效且满足符号条件的记录，确保二者来自同一行。
    row_valid = (
        bank["npl_decimal"].notna()
        & bank["cov_decimal"].notna()
        & (bank["npl_decimal"] >= 0)
        & (bank["cov_decimal"] > 0)
    )
    bank_valid = bank[row_valid].copy()

    # 同一 (instrument, report_period, statement_type, ann_dt) 取 opdate 最新记录。
    bank_valid = bank_valid.sort_values(
        ["instrument", "report_period", "statement_type", "ann_dt", "opdate"],
        na_position="first",
    )
    bank_valid = bank_valid.drop_duplicates(
        ["instrument", "report_period", "statement_type", "ann_dt"], keep="last"
    )

    # 同一 (instrument, report_period, ann_dt) 存在多个 statement_type 时：
    # 仅当数值完全一致才可用；若口径不同且数值不同，视为口径不确定，该公告事件缺失。
    group_cols = ["instrument", "report_period", "ann_dt"]
    if len(bank_valid) > 0:
        agg = (
            bank_valid.groupby(group_cols, sort=False)
            .agg(
                n_stmt=("statement_type", "nunique"),
                n_npl=("npl_decimal", "nunique"),
                n_cov=("cov_decimal", "nunique"),
                n_rows=("npl_decimal", "size"),
            )
            .reset_index()
        )
        agg["ambiguous"] = (
            (agg["n_stmt"] > 1) | (agg["n_rows"] > 1)
        ) & ((agg["n_npl"] > 1) | (agg["n_cov"] > 1))
        bank_valid = bank_valid.merge(
            agg[group_cols + ["ambiguous"]], on=group_cols, how="left"
        )
        bank_valid = bank_valid[~bank_valid["ambiguous"].fillna(False)].copy()
        # 非歧义时每个公告事件只保留一条
        bank_valid = bank_valid.sort_values(
            group_cols + ["statement_type"]
        ).drop_duplicates(group_cols, keep="first")
        events = bank_valid[
            ["instrument", "ann_dt", "report_period", "npl_decimal", "cov_decimal"]
        ].rename(columns={"npl_decimal": "npl", "cov_decimal": "cov"})
    else:
        events = pd.DataFrame(
            columns=["instrument", "ann_dt", "report_period", "npl", "cov"]
        )

    # 构建状态表：每个公告日记录截至该日已公告的最近一期报告期及其同口径不良率/拨备覆盖率。
    states = []
    if len(events) > 0:
        for inst, grp in events.groupby("instrument", sort=False):
            grp = grp.sort_values(["ann_dt", "report_period"])
            best_rp = None
            best_npl = float("nan")
            best_cov = float("nan")
            for ann_dt, sub in grp.groupby("ann_dt", sort=True):
                sub = sub.sort_values("report_period")
                row = sub.iloc[-1]
                rp = row["report_period"]
                if best_rp is None or rp >= best_rp:
                    best_rp = rp
                    best_npl = row["npl"]
                    best_cov = row["cov"]
                if best_rp is not None:
                    states.append((inst, ann_dt, best_rp, best_npl, best_cov))

    if len(states) > 0:
        bank_states = pd.DataFrame(
            states, columns=["instrument", "ann_dt", "report_period_sel", "npl", "cov"]
        )
        bank_states["ann_dt"] = pd.to_datetime(
            bank_states["ann_dt"], errors="coerce"
        )
        bank_states["npl"] = pd.to_numeric(bank_states["npl"], errors="coerce")
        bank_states["cov"] = pd.to_numeric(bank_states["cov"], errors="coerce")
    else:
        bank_states = pd.DataFrame(
            columns=["instrument", "ann_dt", "report_period_sel", "npl", "cov"]
        )

    # 银行股票池：银行指标表证券与日行情证券的交集；不按行业或指数缩小输出股票池。
    eod_instruments = set(all_stock_daily["instrument"].unique())
    bank_codes = sorted(set(bank_universe) & eod_instruments)
    if len(bank_codes) == 0:
        return pd.DataFrame(columns=["date", "instrument", "factor"])

    # 日频面板：交易日 × 银行股票
    panel = pd.MultiIndex.from_product(
        [obs_dates, bank_codes], names=["date", "instrument"]
    ).to_frame(index=False)

    bank_returns = all_stock_daily[
        all_stock_daily["instrument"].isin(bank_codes)
    ][["date", "instrument", "ret"]]
    panel = panel.merge(bank_returns, on=["date", "instrument"], how="left")
    panel = panel.merge(re_df, on="date", how="left")
    panel = panel.sort_values(["instrument", "date"]).reset_index(drop=True)

    # 60 日滚动 beta：有效配对至少 40 个，Cov/Var 均按总体口径 ddof=0。
    panel["valid_pair"] = panel["ret"].notna() & panel["re_ret"].notna()
    panel["x"] = panel["re_ret"].where(panel["valid_pair"])
    panel["y"] = panel["ret"].where(panel["valid_pair"])
    panel["x2"] = panel["x"] * panel["x"]
    panel["xy"] = panel["x"] * panel["y"]
    panel["n_valid"] = panel["valid_pair"].astype(float)

    g = panel.groupby("instrument", sort=False)

    def _roll_sum(col):
        return (
            g[col]
            .rolling(window=60, min_periods=1)
            .sum()
            .reset_index(level=0, drop=True)
            .sort_index()
        )

    panel["n_roll"] = _roll_sum("n_valid")
    panel["sx_roll"] = _roll_sum("x")
    panel["sy_roll"] = _roll_sum("y")
    panel["sxx_roll"] = _roll_sum("x2")
    panel["sxy_roll"] = _roll_sum("xy")

    n = panel["n_roll"]
    n_safe = n.where(n > 0)
    mean_x = panel["sx_roll"] / n_safe
    mean_y = panel["sy_roll"] / n_safe
    var_x = panel["sxx_roll"] / n_safe - mean_x * mean_x
    cov_xy = panel["sxy_roll"] / n_safe - mean_x * mean_y
    beta = cov_xy / var_x.where(var_x > 0)
    beta = beta.where((n >= 40) & (var_x > 0))
    beta = beta.replace([float("inf"), float("-inf")], float("nan"))
    panel["beta"] = beta

    # MAX(ROLLING_BETA, 0)，缺失保持缺失
    panel["beta_pos"] = panel["beta"].clip(lower=0)

    # 将银行低频指标按公告日对齐到日频观察日。
    if len(bank_states) > 0:
        panel["_row"] = panel.index
        left_panel = panel.sort_values(["date", "instrument"])
        right_states = bank_states.sort_values(["ann_dt", "instrument"])
        merged = pd.merge_asof(
            left_panel,
            right_states[["ann_dt", "instrument", "npl", "cov"]],
            left_on="date",
            right_on="ann_dt",
            by="instrument",
            direction="backward",
        )
        merged = merged.sort_values("_row").reset_index(drop=True)
        panel = merged
    else:
        panel["npl"] = float("nan")
        panel["cov"] = float("nan")

    # 个股风险敞口：((1 + NPL) / 拨备覆盖率) * MAX(beta, 0)；
    # 停牌/无当日收益时缺失（不填充）。
    panel["npl_valid"] = panel["npl"].where(panel["npl"] >= 0)
    panel["cov_valid"] = panel["cov"].where(panel["cov"] > 0)
    raw_exposure = (
        ((1.0 + panel["npl_valid"]) / panel["cov_valid"]) * panel["beta_pos"]
    )
    panel["raw_exposure"] = raw_exposure.where(panel["ret"].notna())
    panel["raw_exposure"] = panel["raw_exposure"].replace(
        [float("inf"), float("-inf")], float("nan")
    )

    # 每日截面 z-score：至少 5 只有效股票且总体标准差非零。
    group_date = panel.groupby("date")
    panel["raw_count"] = group_date["raw_exposure"].transform("count")
    panel["raw_mean"] = group_date["raw_exposure"].transform("mean")
    panel["raw_std"] = group_date["raw_exposure"].transform(
        lambda s: s.std(ddof=0)
    )
    panel["zscore"] = (panel["raw_exposure"] - panel["raw_mean"]) / panel["raw_std"]
    invalid_z = (
        (panel["raw_count"] < 5)
        | panel["raw_std"].isna()
        | (panel["raw_std"] == 0)
        | panel["raw_exposure"].isna()
    )
    panel.loc[invalid_z, "zscore"] = float("nan")
    panel["zscore"] = panel["zscore"].replace(
        [float("inf"), float("-inf")], float("nan")
    )

    # 房地产行业最近 20 个交易日累计收益：需要 20 个连续有效交易日。
    r1 = 1.0 + re_series
    cum_prod = r1.rolling(window=20, min_periods=20).apply(math.prod, raw=True)
    cum_ret = cum_prod - 1.0
    cum_df = pd.DataFrame({"date": obs_dates, "cum_ret": cum_ret.to_numpy()})
    panel = panel.merge(cum_df, on="date", how="left")

    # 最终因子
    panel["factor"] = panel["zscore"] * panel["cum_ret"]
    panel["factor"] = panel["factor"].replace(
        [float("inf"), float("-inf")], float("nan")
    )

    out = panel[["date", "instrument", "factor"]].copy()
    out = out.sort_values(["date", "instrument"]).reset_index(drop=True)
    return out
