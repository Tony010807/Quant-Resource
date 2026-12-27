# 逻辑构造；使用配套 Wind SQL 的输出。
# 假设/待确认：以FY1和FY2一致预期营业收入度量收入增长预期；不同公司财年口径由上游按同一预测年度对齐，缺失或不可比时保留缺失。
# 假设/待确认：总市值用未复权收盘价乘总股本计算；送转、增发等股本变动按观察日实际生效版本处理，避免未来股本回填。
# 假设/待确认：该表达式是增长调整后远期PS的倒数形式，未使用原报告的目标价、可比公司均值或特定预测年份数值。
# 假设/待确认：FY2收入低于FY1收入时允许负值，不截断；市值非正或分母为零时因子缺失。
# 假设/待确认：不设行业或指数成分限制，任何具备所需数据的A股股票按统一公式计算。

import pandas as pd


def _to_date(series: pd.Series) -> pd.Series:
    """将 Wind 原始日期列尽量稳健地转换为 pandas datetime，并归一到日频。"""
    if pd.api.types.is_numeric_dtype(series):
        # Wind 日期常以 20200101 形式出现，数值型时按 %Y%m%d 解析。
        s = pd.to_numeric(series, errors="coerce").round().astype("Int64").astype(str)
        return pd.to_datetime(s, format="%Y%m%d", errors="coerce").dt.normalize()
    # 字符串、日期型等交给 pandas 解析；形如 20200101 的字符串也可正确解析。
    return pd.to_datetime(series, errors="coerce").dt.normalize()


def _valid_flag(series: pd.Series) -> pd.Series:
    """识别 is_valid 有效标记。仅做布尔/常见有效标记判断，不猜测业务枚举。"""
    if series.isna().all():
        return pd.Series(True, index=series.index)
    if pd.api.types.is_bool_dtype(series):
        return series.fillna(False).astype(bool)
    if pd.api.types.is_numeric_dtype(series):
        return pd.to_numeric(series, errors="coerce").fillna(0).eq(1)
    s = series.astype(str).str.strip().str.lower()
    return s.isin(["1", "1.0", "true", "t", "yes", "y", "是", "有效"])


def compute_GrowthAdjustedForwardPS(df: dict) -> pd.DataFrame:
    """
    计算 GrowthAdjustedForwardPS 因子。

    公式：
        (FY2一致预期营业收入 - FY1一致预期营业收入) / (未复权收盘价 × 实际生效总股本)

    计算口径：
    - 以 A 股交易日为日频观察序列，仅输出 2020-01-01 及以后的交易日。
    - 价格取未复权收盘价；总股本按观察日当时已知且实际生效的最近版本对齐。
    - FY1/FY2 收入一致预期按观察日实际可得快照对齐；版本选择同时考虑数据日期与可得时间，
      不使用观察日之后才可得的版本。
    - 缺失、分母非正或非有限值均保留为 NaN。
    - 不设行业、指数或固定代码池限制。
    """
    required_columns = {
        "AShareEODPrices": ["s_info_windcode", "trade_dt", "s_dq_close"],
        "AShareCapitalization": ["s_info_windcode", "change_dt", "ann_dt", "tot_shr", "is_valid"],
        "AShareConsensusData": [
            "s_info_windcode",
            "est_dt",
            "est_report_dt",
            "s_est_yeartype",
            "consen_data_cycle_typ",
            "main_bus_inc_avg",
            "opdate",
        ],
        "AShareCalendar": ["trade_days"],
    }

    # 检查表与字段齐备性
    for table, cols in required_columns.items():
        if table not in df:
            raise KeyError(f"缺少输入表: {table}")
        missing = [c for c in cols if c not in df[table].columns]
        if missing:
            raise KeyError(f"表 {table} 缺少字段: {missing}")

    # 1. 交易日历
    cal = df["AShareCalendar"][["trade_days"]].copy()
    cal["trade_days"] = _to_date(cal["trade_days"])
    trade_days = (
        cal["trade_days"]
        .dropna()
        .drop_duplicates()
        .sort_values()
        .reset_index(drop=True)
    )
    trade_days = trade_days[trade_days >= pd.Timestamp("2020-01-01")]
    if trade_days.empty:
        return pd.DataFrame(columns=["date", "instrument", "factor"])

    # 2. 日频价格：建立证券可用区间，并在区间内补齐交易日，停牌/缺失日保留 NaN
    px = df["AShareEODPrices"][["s_info_windcode", "trade_dt", "s_dq_close"]].copy()
    px["instrument"] = px["s_info_windcode"].astype(str).str.strip()
    px = px[px["s_info_windcode"].notna()].copy()
    px["date"] = _to_date(px["trade_dt"])
    px["close"] = pd.to_numeric(px["s_dq_close"], errors="coerce")
    px = px.dropna(subset=["instrument", "date"])
    px = px[px["date"].isin(trade_days)]
    px = px[["instrument", "date", "close"]]
    # 同一证券同一交易日理论上唯一；若有重复，保留最后一条（无版本字段时避免扩大行数）
    px = (
        px.sort_values(["instrument", "date"])
        .drop_duplicates(["instrument", "date"], keep="last")
        .reset_index(drop=True)
    )
    if px.empty:
        return pd.DataFrame(columns=["date", "instrument", "factor"])

    # 每个证券的价格覆盖区间；区间内所有交易日都保留，缺失价格即 NaN
    ranges = (
        px.groupby("instrument", as_index=False)["date"]
        .agg(min_date="min", max_date="max")
    )
    global_min = ranges["min_date"].min()
    global_max = ranges["max_date"].max()

    td = pd.DataFrame({"date": trade_days})
    td = td[(td["date"] >= global_min) & (td["date"] <= global_max)]

    # 交易日 × 证券区间，再过滤为各证券自身覆盖区间
    grid = td.merge(ranges, how="cross")
    grid = grid[(grid["date"] >= grid["min_date"]) & (grid["date"] <= grid["max_date"])]
    grid = grid[["date", "instrument"]]

    panel = grid.merge(px, on=["instrument", "date"], how="left")

    # 3. 总股本：按实际生效日期与公告可得日期选择观察日当时最近的有效版本
    cap = df["AShareCapitalization"][
        ["s_info_windcode", "change_dt", "ann_dt", "tot_shr", "is_valid"]
    ].copy()
    cap["instrument"] = cap["s_info_windcode"].astype(str).str.strip()
    cap = cap[cap["s_info_windcode"].notna()].copy()
    cap["change_dt"] = _to_date(cap["change_dt"])
    cap["ann_dt"] = _to_date(cap["ann_dt"])
    cap["tot_shr"] = pd.to_numeric(cap["tot_shr"], errors="coerce")
    cap = cap.dropna(subset=["instrument", "change_dt", "tot_shr"])

    # 只保留有效记录
    cap = cap[_valid_flag(cap["is_valid"])].copy()

    if cap.empty:
        cap_events = pd.DataFrame(columns=["instrument", "known_dt", "tot_shr"])
    else:
        # 版本在 max(生效日, 公告日) 后才视为在实际观察中可得
        known_dt = cap["change_dt"].copy()
        mask = cap["ann_dt"].notna() & (cap["ann_dt"] > known_dt)
        known_dt.loc[mask] = cap.loc[mask, "ann_dt"]
        cap["known_dt"] = known_dt

        # 同一证券按可得时间推进，只保留“生效日创新高”的记录。
        # 这样可避免晚公告的旧生效版本覆盖已经生效的更新版本。
        cap = cap.sort_values(
            ["instrument", "known_dt", "change_dt", "ann_dt"],
            na_position="first",
        )
        cap["cummax_change"] = cap.groupby("instrument", sort=False)["change_dt"].cummax()
        cap["prev_cummax"] = cap.groupby("instrument", sort=False)["cummax_change"].shift(1)
        cap = cap[
            cap["prev_cummax"].isna() | (cap["change_dt"] >= cap["prev_cummax"])
        ].copy()

        # 同一证券同一可得时点只保留最新生效日版本
        cap = cap.sort_values(
            ["instrument", "known_dt", "change_dt", "ann_dt"],
            na_position="first",
        )
        cap = cap.drop_duplicates(["instrument", "known_dt"], keep="last")
        cap_events = cap[["instrument", "known_dt", "tot_shr"]].dropna(
            subset=["known_dt"]
        )

    # 将总股本按可得日期对齐到日频面板
    if not cap_events.empty:
        cap_events = cap_events.sort_values(["known_dt", "instrument"])
        panel = pd.merge_asof(
            panel.sort_values(["date", "instrument"]),
            cap_events,
            left_on="date",
            right_on="known_dt",
            by="instrument",
            direction="backward",
        )
        panel = panel.drop(columns=["known_dt"])
    else:
        panel["tot_shr"] = float("nan")

    # 4. 一致预期营业收入 FY1 / FY2
    cons = df["AShareConsensusData"][
        [
            "s_info_windcode",
            "est_dt",
            "est_report_dt",
            "s_est_yeartype",
            "consen_data_cycle_typ",
            "main_bus_inc_avg",
            "opdate",
        ]
    ].copy()
    cons["instrument"] = cons["s_info_windcode"].astype(str).str.strip()
    cons = cons[cons["s_info_windcode"].notna()].copy()
    cons["est_dt"] = _to_date(cons["est_dt"])
    cons["est_report_dt"] = _to_date(cons["est_report_dt"])
    cons["opdate"] = _to_date(cons["opdate"])
    cons["rev"] = pd.to_numeric(cons["main_bus_inc_avg"], errors="coerce")

    # 预测年度类型：按 Wind 的 FY1/FY2 标识筛选
    year_type = (
        cons["s_est_yeartype"]
        .astype(str)
        .str.strip()
        .str.upper()
        .str.replace(r"\s+", "", regex=True)
    )
    cons["year_type"] = year_type.where(year_type.isin(["FY1", "FY2"]))

    cons = cons.dropna(subset=["instrument", "est_dt", "rev", "year_type"])

    # 年度报告期筛选：只保留预测报告期为 12-31 的年度收入预测
    cons["_annual_date"] = (
        cons["est_report_dt"].dt.month.eq(12) & cons["est_report_dt"].dt.day.eq(31)
    )

    # 若周期类型可区分年度/季度，则优先保留其预测报告期均为年末的周期类型。
    # 不硬编码具体枚举值，按数据中的报告期分布确定。
    cons["_cycle"] = cons["consen_data_cycle_typ"].astype(str).str.strip().str.upper()
    has_date = cons["est_report_dt"].notna()
    if has_date.any():
        cycle_check = (
            cons.loc[has_date]
            .groupby("_cycle", sort=False)["_annual_date"]
            .agg(lambda x: bool(x.all()))
        )
        annual_cycles = set(cycle_check[cycle_check].index)
        if annual_cycles:
            cons = cons[cons["_cycle"].isin(annual_cycles)].copy()

    cons = cons[cons["_annual_date"]].copy()
    if cons.empty:
        fy1_events = pd.DataFrame(columns=["instrument", "avail_dt", "FY1_rev"])
        fy2_events = pd.DataFrame(columns=["instrument", "avail_dt", "FY2_rev"])
    else:
        # 一致预期版本可得时间：数据日期与记录可得日期取较晚者，避免未来信息
        cons["avail_dt"] = cons["est_dt"]
        mask = cons["opdate"].notna() & (cons["opdate"] > cons["avail_dt"])
        cons.loc[mask, "avail_dt"] = cons.loc[mask, "opdate"]

        # 同一证券、年度类型、数据日期、可得日期若有多条，取均值，随后做版本推进
        cons = (
            cons.groupby(
                ["instrument", "year_type", "est_dt", "avail_dt"],
                as_index=False,
            )
            .agg(rev=("rev", "mean"), opdate=("opdate", "max"))
        )

        fy1_events = pd.DataFrame(columns=["instrument", "avail_dt", "FY1_rev"])
        fy2_events = pd.DataFrame(columns=["instrument", "avail_dt", "FY2_rev"])

        for yt, out_col in [("FY1", "FY1_rev"), ("FY2", "FY2_rev")]:
            c = cons[cons["year_type"] == yt].copy()
            if c.empty:
                continue

            # 按可得时间推进，只保留“数据日期创新高或同值修订”的记录。
            # 这样可避免晚到的旧数据日期版本覆盖已经可得的新数据日期版本。
            c = c.sort_values(
                ["instrument", "avail_dt", "est_dt", "opdate"],
                na_position="first",
            )
            c["cummax_est"] = c.groupby("instrument", sort=False)["est_dt"].cummax()
            c["prev_cummax"] = c.groupby("instrument", sort=False)["cummax_est"].shift(1)
            c = c[
                c["prev_cummax"].isna() | (c["est_dt"] >= c["prev_cummax"])
            ].copy()

            # 同一证券同一可得时点保留最新数据日期版本
            c = c.sort_values(
                ["instrument", "avail_dt", "est_dt", "opdate"],
                na_position="first",
            )
            c = c.drop_duplicates(["instrument", "avail_dt"], keep="last")
            c = c.rename(columns={"rev": out_col})
            c = c[["instrument", "avail_dt", out_col]]

            if yt == "FY1":
                fy1_events = c
            else:
                fy2_events = c

    # 将 FY1、FY2 一致预期分别按可得日期对齐到日频面板
    panel = panel.sort_values(["date", "instrument"])
    if not fy1_events.empty:
        ev1 = fy1_events.rename(
            columns={"avail_dt": "FY1_avail_dt", "FY1_rev": "FY1_rev"}
        ).sort_values(["FY1_avail_dt", "instrument"])
        panel = pd.merge_asof(
            panel,
            ev1,
            left_on="date",
            right_on="FY1_avail_dt",
            by="instrument",
            direction="backward",
        )
        panel = panel.drop(columns=["FY1_avail_dt"])
    else:
        panel["FY1_rev"] = float("nan")

    panel = panel.sort_values(["date", "instrument"])
    if not fy2_events.empty:
        ev2 = fy2_events.rename(
            columns={"avail_dt": "FY2_avail_dt", "FY2_rev": "FY2_rev"}
        ).sort_values(["FY2_avail_dt", "instrument"])
        panel = pd.merge_asof(
            panel,
            ev2,
            left_on="date",
            right_on="FY2_avail_dt",
            by="instrument",
            direction="backward",
        )
        panel = panel.drop(columns=["FY2_avail_dt"])
    else:
        panel["FY2_rev"] = float("nan")

    # 5. 计算因子
    denom = panel["close"] * panel["tot_shr"]
    denom = denom.where(denom > 0)  # 总市值非正或分母为零时因子缺失
    panel["factor"] = (panel["FY2_rev"] - panel["FY1_rev"]) / denom
    panel["factor"] = panel["factor"].replace(
        [float("inf"), float("-inf")], float("nan")
    )

    out = panel[["date", "instrument", "factor"]].copy()
    out = out[out["date"] >= pd.Timestamp("2020-01-01")]
    out = out.dropna(subset=["date", "instrument"])
    out = out.sort_values(["date", "instrument"]).reset_index(drop=True)

    return out
