# 逻辑构造；使用配套 Wind SQL 的输出。
# 假设/待确认：原文未提供可用的结构化首付款、里程碑付款或交易方向字段；本方案以公告标题/摘要关键词识别授权许可事件，并以事件窗口累计收益作为市场隐含净验证价值的代理，不直接度量合同金额。
# 假设/待确认：关键词识别不能可靠区分License-out与License-in；方向由事件窗口收益符号体现，正收益视为市场认定的净正向交易，负收益视为净负向交易。
# 假设/待确认：公告表可能只有标题、摘要或正文链接；若文本缺失或关键词未匹配，则按无事件处理，可能低估实际授权事件覆盖。
# 假设/待确认：由于缺少可靠公告时点和盘后标志，公告日后的下一个A股交易日保守视为首次可交易日，避免使用公告日盘中信息造成前视偏差。
# 假设/待确认：20个A股交易日窗口是研究约定，用于捕捉公告后市场对交易条款的定价和消化；不是原文给定的最优窗口。
# 假设/待确认：同一股票多笔授权公告窗口重叠时只取最近一次事件的首次可交易日，不按公告数量或金额加总；这会忽略多笔交易的规模差异。
# 假设/待确认：事件窗口累计收益按日收益率简单加总，不进行复利；该代理约等于窗口内市值变化除以事件起点市值，但不同于精确的合同净现金/市值。
# 假设/待确认：本方案不使用市值字段作为输入；累计收益本身以事件起点市值为隐含分母。
# 假设/待确认：因子只度量公告后市场隐含验证强度，不代表临床疗效、审批成功或里程碑必然兑现；需后续临床与审批进展跟踪。
# 假设/待确认：2020-01-01之前的原始公告和行情记录不会被读取；上市不足、公告覆盖不足或收益缺失时保留缺失。

import pandas as pd
import re


def compute_CrossBorderLicenseNetCashValue(df):
    """
    计算 CrossBorderLicenseNetCashValue 因子。

    因子逻辑：
    1. 从 AShareAnnInf 与 AShareCompanyfilings 的标题/摘要/正文中识别跨境授权许可关键词；
    2. 公告日后的下一个 A 股交易日作为事件首次可交易日 f；
    3. 对每个观察日 t，若存在 f <= t 且 t <= f + 19 个 A 股交易日，则取最近一次事件；
    4. 在事件窗口 [f, t] 内对个股日收益做简单加总，缺失日收益跳过；
    5. 窗口内没有任何有效日收益时返回 NaN，无活跃事件时返回 0。

    参数
    ----
    df : dict
        键为 Wind 表名，值为原始记录 DataFrame。

    返回
    ----
    pandas.DataFrame
        恰好包含 date、instrument、factor 三列的日频 DataFrame。
    """
    required_columns = {
        "AShareAnnInf": [
            "s_info_windcode",
            "ann_dt",
            "n_info_title",
            "n_info_ftxt",
        ],
        "AShareCompanyfilings": [
            "s_info_windcode",
            "ann_dt",
            "s_est_flstitle_inst",
            "s_est_flsabstract_inst",
        ],
        "AShareMajorEvent": [
            "s_info_windcode",
            "s_event_categorycode",
            "s_event_content",
            "s_event_anncedate",
            "s_event_hapdate",
        ],
        "AShareEODPrices": [
            "s_info_windcode",
            "trade_dt",
            "s_dq_adjclose",
        ],
        "AShareCalendar": [
            "trade_days",
        ],
    }

    if not isinstance(df, dict):
        raise ValueError("df 必须为字典，键为表名，值为原始记录 DataFrame。")

    for table, cols in required_columns.items():
        if table not in df:
            raise ValueError(f"缺少表 {table}。")
        missing_cols = [c for c in cols if c not in df[table].columns]
        if missing_cols:
            raise ValueError(f"表 {table} 缺少列：{missing_cols}。")

    # ------------------------------------------------------------------
    # 1. 读取行情并计算个股日收益
    # ------------------------------------------------------------------
    eod_raw = df["AShareEODPrices"][
        ["s_info_windcode", "trade_dt", "s_dq_adjclose"]
    ].copy()
    eod_raw.columns = ["instrument", "date", "adjclose"]
    eod_raw["date"] = pd.to_datetime(eod_raw["date"], errors="coerce").dt.normalize()
    eod_raw["adjclose"] = pd.to_numeric(eod_raw["adjclose"], errors="coerce")
    eod_raw = eod_raw.dropna(subset=["instrument", "date", "adjclose"])
    eod_raw["instrument"] = eod_raw["instrument"].astype(str)
    eod_raw = eod_raw[eod_raw["date"] >= pd.Timestamp("2020-01-01")].copy()

    if eod_raw.empty:
        return pd.DataFrame(columns=["date", "instrument", "factor"])

    # ------------------------------------------------------------------
    # 2. 读取交易日历，只保留 2020-01-01 之后且与行情可对齐的交易日
    # ------------------------------------------------------------------
    cal_raw = df["AShareCalendar"][["trade_days"]].copy()
    cal_raw["date"] = pd.to_datetime(cal_raw["trade_days"], errors="coerce").dt.normalize()
    cal_raw = cal_raw.dropna(subset=["date"])
    cal_raw = cal_raw[cal_raw["date"] >= pd.Timestamp("2020-01-01")]
    cal_raw = (
        cal_raw[["date"]]
        .drop_duplicates()
        .sort_values("date")
        .reset_index(drop=True)
    )

    if cal_raw.empty:
        return pd.DataFrame(columns=["date", "instrument", "factor"])

    # 行情日期必须落在交易日历内
    eod = eod_raw[eod_raw["date"].isin(cal_raw["date"])].copy()
    if eod.empty:
        return pd.DataFrame(columns=["date", "instrument", "factor"])

    max_date = eod["date"].max()
    cal = cal_raw[cal_raw["date"] <= max_date].copy()
    cal = cal.sort_values("date").reset_index(drop=True)
    cal["date_idx"] = range(len(cal))

    if cal.empty:
        return pd.DataFrame(columns=["date", "instrument", "factor"])

    eod = eod[eod["date"] <= max_date].copy()

    # ------------------------------------------------------------------
    # 3. 计算个股日收益、累计收益和有效收益计数
    # ------------------------------------------------------------------
    eod = (
        eod.sort_values(["instrument", "date"])
        .drop_duplicates(["instrument", "date"], keep="last")
        .reset_index(drop=True)
    )
    eod["prev_close"] = eod.groupby("instrument")["adjclose"].shift(1)
    eod["STOCK_RETURN"] = eod["adjclose"] / eod["prev_close"] - 1.0
    eod["STOCK_RETURN"] = eod["STOCK_RETURN"].replace(
        [float("inf"), float("-inf")], float("nan")
    )

    eod["ret_fill"] = eod["STOCK_RETURN"].fillna(0.0)
    eod["cum_incl"] = eod.groupby("instrument")["ret_fill"].cumsum()
    eod["valid_flag"] = eod["STOCK_RETURN"].notna().astype(int)
    eod["valid_count_incl"] = eod.groupby("instrument")["valid_flag"].cumsum()

    eod_align = eod[
        ["date", "instrument", "cum_incl", "valid_count_incl"]
    ].copy()

    # ------------------------------------------------------------------
    # 4. 构造证券日频网格：每只证券在其首末有行情日之间保留每个交易日
    # ------------------------------------------------------------------
    inst_ranges = (
        eod.groupby("instrument")["date"]
        .agg(min_date="min", max_date="max")
        .reset_index()
    )

    grid = cal[["date", "date_idx"]].merge(inst_ranges, how="cross")
    grid = grid[
        (grid["date"] >= grid["min_date"]) & (grid["date"] <= grid["max_date"])
    ].copy()
    grid = grid.drop(columns=["min_date", "max_date"])
    grid = grid.sort_values(["date", "instrument"]).reset_index(drop=True)

    # 将截至每个观察日的累计收益和有效收益计数对齐到日频网格
    eod_align = eod_align.sort_values(["date", "instrument"]).reset_index(drop=True)
    grid = pd.merge_asof(
        grid,
        eod_align,
        on="date",
        by="instrument",
        direction="backward",
    )
    grid["cum_incl"] = grid["cum_incl"].fillna(0.0)
    grid["valid_count_incl"] = grid["valid_count_incl"].fillna(0).astype(int)

    # ------------------------------------------------------------------
    # 5. 从公告标题/摘要/正文中识别跨境授权许可事件
    # ------------------------------------------------------------------
    keywords = [
        "license out",
        "license-out",
        "license in",
        "license-in",
        "licensing",
        "对外授权",
        "许可协议",
        "授权协议",
        "独家许可",
        "全球许可",
        "引进",
    ]
    pattern = "|".join(re.escape(k) for k in keywords)

    def _extract_matching_announcements(
        table: str,
        date_col: str,
        title_col: str,
        summary_col: str,
    ) -> pd.DataFrame:
        d = df[table][["s_info_windcode", date_col, title_col, summary_col]].copy()
        d.columns = ["instrument", "ann_dt", "title", "summary"]
        d["ann_dt"] = pd.to_datetime(d["ann_dt"], errors="coerce").dt.normalize()
        d = d.dropna(subset=["instrument", "ann_dt"])
        d["instrument"] = d["instrument"].astype(str)
        d = d[d["ann_dt"] >= pd.Timestamp("2020-01-01")].copy()

        if d.empty:
            return d[["instrument", "ann_dt"]]

        title = d["title"].astype("string").fillna("")
        summary = d["summary"].astype("string").fillna("")
        text = (title + " " + summary).str.lower()
        mask = text.str.contains(pattern, case=False, na=False, regex=True)
        return d[mask][["instrument", "ann_dt"]].copy()

    ann1 = _extract_matching_announcements(
        "AShareAnnInf",
        "ann_dt",
        "n_info_title",
        "n_info_ftxt",
    )
    ann2 = _extract_matching_announcements(
        "AShareCompanyfilings",
        "ann_dt",
        "s_est_flstitle_inst",
        "s_est_flsabstract_inst",
    )
    events_raw = pd.concat([ann1, ann2], ignore_index=True)

    # ------------------------------------------------------------------
    # 6. 公告日后下一个 A 股交易日作为事件首次可交易日 f
    # ------------------------------------------------------------------
    if not events_raw.empty:
        cal_dates = cal["date"].to_numpy()
        f_idx = cal_dates.searchsorted(
            events_raw["ann_dt"].to_numpy(), side="right"
        )
        events_raw = events_raw.assign(f_idx=f_idx)
        events_raw = events_raw[events_raw["f_idx"] < len(cal_dates)].copy()

        if not events_raw.empty:
            f_dates = cal["date"].to_numpy()
            events_raw["f"] = f_dates[events_raw["f_idx"].astype(int)]
            events = (
                events_raw[["instrument", "f", "f_idx"]]
                .drop_duplicates(["instrument", "f"])
                .reset_index(drop=True)
            )
        else:
            events = pd.DataFrame(columns=["instrument", "f", "f_idx"])
    else:
        events = pd.DataFrame(columns=["instrument", "f", "f_idx"])

    # ------------------------------------------------------------------
    # 7. 计算事件起点 f 之前已实现的累计收益，用于窗口差分
    # ------------------------------------------------------------------
    if not events.empty:
        eod_before = eod_align.sort_values(["date", "instrument"]).reset_index(drop=True)
        events_sort = events.sort_values(["f", "instrument"]).reset_index(drop=True)

        events_before = pd.merge_asof(
            events_sort,
            eod_before,
            left_on="f",
            right_on="date",
            by="instrument",
            direction="backward",
            allow_exact_matches=False,
        )
        events_before["sum_before_f"] = events_before["cum_incl"].fillna(0.0)
        events_before["count_before_f"] = (
            events_before["valid_count_incl"].fillna(0).astype(int)
        )
        events = events_before[
            ["instrument", "f", "f_idx", "sum_before_f", "count_before_f"]
        ].copy()

    # ------------------------------------------------------------------
    # 8. 每个观察日匹配最近一次事件
    # ------------------------------------------------------------------
    grid = grid.sort_values(["date", "instrument"]).reset_index(drop=True)

    if not events.empty:
        events_merge = events.sort_values(["f", "instrument"]).reset_index(drop=True)
        merged = pd.merge_asof(
            grid,
            events_merge,
            left_on="date",
            right_on="f",
            by="instrument",
            direction="backward",
        )
    else:
        merged = grid.copy()
        merged["f"] = pd.NaT
        merged["f_idx"] = float("nan")
        merged["sum_before_f"] = 0.0
        merged["count_before_f"] = 0

    merged["sum_before_f"] = merged["sum_before_f"].fillna(0.0)
    merged["count_before_f"] = merged["count_before_f"].fillna(0).astype(int)

    # ------------------------------------------------------------------
    # 9. 计算事件窗口内累计收益及有效收益计数
    # ------------------------------------------------------------------
    merged["days_since"] = merged["date_idx"] - merged["f_idx"]
    merged["window_sum"] = merged["cum_incl"] - merged["sum_before_f"]
    merged["count_window"] = (
        merged["valid_count_incl"] - merged["count_before_f"]
    )

    active = merged["f"].notna() & (merged["days_since"] <= 19)
    active_valid = active & (merged["count_window"] > 0)
    active_invalid = active & (merged["count_window"] <= 0)

    merged["factor"] = 0.0
    merged.loc[active_valid, "factor"] = merged.loc[active_valid, "window_sum"]
    merged.loc[active_invalid, "factor"] = float("nan")

    # ------------------------------------------------------------------
    # 10. 输出统一日频结果
    # ------------------------------------------------------------------
    result = (
        merged[["date", "instrument", "factor"]]
        .sort_values(["date", "instrument"])
        .reset_index(drop=True)
    )
    result["factor"] = pd.to_numeric(result["factor"], errors="coerce")
    result["factor"] = result["factor"].replace(
        [float("inf"), float("-inf")], float("nan")
    )
    result = result[result["date"] >= pd.Timestamp("2020-01-01")].copy()

    return result
