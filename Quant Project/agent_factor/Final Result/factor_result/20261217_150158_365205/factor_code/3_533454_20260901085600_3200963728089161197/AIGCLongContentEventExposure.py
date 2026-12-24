# 逻辑构造；使用配套 Wind SQL 的输出。
# 假设/待确认：事件标记由上游基于公告标题、摘要或正文的关键词和规则分类生成，属于明确的数据准备条件；Wind索引未提供可直接读取的结构化行业新闻事件字段。
# 假设/待确认：仅覆盖A股公司公告可识别的事件；海外模型发布、非上市公司新闻、卫视排播等若未进入A股公司公告，则不会被捕捉，事件标记可能为0。
# 假设/待确认：概念成员数量是业务敞口的噪声代理，可能包含仅有主题关联但缺乏实际收入验证的公司；未按收入或利润加权。
# 假设/待确认：无匹配相关概念记0，概念成员数据缺失记缺失；非相关概念不纳入计数；不把行业或概念成分作为股票池筛选条件。
# 假设/待确认：事件标记在公告可得后的首个交易日生效，避免使用未来信息；不设置机械衰减或持有窗口。

import pandas as pd


def _union_concept_intervals(df):
    """
    对同一股票、同一 Wind 概念代码的多个有效区间做并集合并，
    避免同一概念因重叠区间被重复计数。
    """
    if df.empty:
        return df

    d = df.copy()
    d["remove_filled"] = d["remove_dt"].fillna(pd.Timestamp.max)
    d = d.sort_values(
        ["s_info_windcode", "wind_sec_code", "entry_dt", "remove_filled"]
    ).reset_index(drop=True)

    group_cols = ["s_info_windcode", "wind_sec_code"]
    d["_cummax_end"] = d.groupby(group_cols, sort=False)["remove_filled"].cummax()
    d["_prev_max_end"] = d.groupby(group_cols, sort=False)["_cummax_end"].shift(1)
    d["_new"] = d["_prev_max_end"].isna() | (d["entry_dt"] > d["_prev_max_end"])
    d["_grp"] = d.groupby(group_cols, sort=False)["_new"].cumsum()

    merged = d.groupby(
        group_cols + ["_grp"], as_index=False, sort=False
    ).agg(
        entry_dt=("entry_dt", "min"),
        remove_dt=("remove_filled", "max"),
    )
    merged["remove_dt"] = merged["remove_dt"].where(
        merged["remove_dt"] < pd.Timestamp.max, pd.NaT
    )
    return merged[["s_info_windcode", "wind_sec_code", "entry_dt", "remove_dt"]]


def compute_AIGCLongContentEventExposure(df):
    """
    计算 AIGC 长内容事件暴露因子。

    因子公式：
        factor = AIGC_LONG_CONTENT_EVENT * AIGC_CONTENT_CONCEPT_COUNT

    - AIGC_LONG_CONTENT_EVENT：全市场共同日频 0/1 事件标记。
      公告标题或正文中同时出现 AIGC、长剧/长内容，以及上线/定档/卫视/
      主流平台/播出/边审边播等明确能力验证词时，视为合格事件。
      公告时间戳在开盘前或交易时段内，映射到当日或其后首个交易日；
      收盘后公告映射到下一自然日后的首个交易日。
      事件只在公告可得后的首个 A 股交易日取 1，其余交易日为 0。
    - AIGC_CONTENT_CONCEPT_COUNT：个股在观察日有效的、名称显式匹配
      AIGC、AI视频、内容制作、内容平台等方案列明类别的 Wind 概念代码数量。
      同一股票同一概念代码的多个有效区间先做并集，避免重叠重复计数。
      无匹配相关概念记 0；股票在概念表中完全没有记录时视为概念数据缺失。
    - 非事件日因子为 0；事件日若概念数据缺失则因子为缺失。
    """
    required_columns = {
        "AShareAnnInf": [
            "s_info_windcode",
            "ann_dt",
            "n_info_title",
            "n_info_ftxt",
        ],
        "AShareConseption": [
            "s_info_windcode",
            "wind_sec_code",
            "wind_sec_name",
            "entry_dt",
            "remove_dt",
        ],
        "AShareCalendar": ["trade_days"],
    }

    # 表和列齐备性检查
    for table, cols in required_columns.items():
        if table not in df:
            raise KeyError(f"缺少输入表：{table}")
        missing = [c for c in cols if c not in df[table].columns]
        if missing:
            raise KeyError(f"输入表 {table} 缺少字段：{missing}")

    start_ts = pd.Timestamp("2020-01-01")

    ann = df["AShareAnnInf"].loc[:, required_columns["AShareAnnInf"]].copy()
    con = df["AShareConseption"].loc[:, required_columns["AShareConseption"]].copy()
    cal = df["AShareCalendar"].loc[:, required_columns["AShareCalendar"]].copy()

    # 交易日历：严格使用传入的 A 股交易日，并从 2020-01-01 起保留
    cal["trade_days"] = pd.to_datetime(cal["trade_days"], errors="coerce")
    cal = cal.dropna(subset=["trade_days"])
    trade_days = (
        cal["trade_days"]
        .dt.normalize()
        .drop_duplicates()
        .sort_values()
        .reset_index(drop=True)
    )
    trade_days = trade_days[trade_days >= start_ts].reset_index(drop=True)
    if trade_days.empty:
        return pd.DataFrame(columns=["date", "instrument", "factor"])

    start_date = trade_days.iloc[0]

    # 公告日期与概念有效日期解析
    ann["ann_dt"] = pd.to_datetime(ann["ann_dt"], errors="coerce")
    ann = ann.dropna(subset=["ann_dt"])
    ann = ann[ann["ann_dt"] >= start_ts].copy()

    con["entry_dt"] = pd.to_datetime(con["entry_dt"], errors="coerce")
    con["remove_dt"] = pd.to_datetime(con["remove_dt"], errors="coerce")
    con["entry_dt"] = con["entry_dt"].dt.normalize()
    con["remove_dt"] = con["remove_dt"].dt.normalize()

    # 概念表股票集合：用于区分“无匹配概念记 0”与“概念数据缺失”
    con_codes_avail = con["s_info_windcode"].dropna().astype(str).str.strip()
    concept_stock_set = set(
        con_codes_avail[
            (con_codes_avail != "") & (con_codes_avail.str.lower() != "nan")
        ]
    )

    # 证券范围：由当时可得的公告与概念表证券代码并集确定，
    # 不按案例公司、行业、指数成分或固定代码清单缩小。
    ann_codes = ann["s_info_windcode"].dropna().astype(str).str.strip()
    con_codes = con["s_info_windcode"].dropna().astype(str).str.strip()
    instruments = pd.concat([ann_codes, con_codes], ignore_index=True)
    instruments = instruments[
        (instruments != "") & (instruments.str.lower() != "nan")
    ]
    instruments = instruments.drop_duplicates().sort_values().reset_index(drop=True)
    if instruments.empty:
        return pd.DataFrame(columns=["date", "instrument", "factor"])

    # 以证券在公告或概念表中的最早可得日期作为观察起点，
    # 避免使用数据中不可得的未上市区间。
    first_ann = ann[["s_info_windcode", "ann_dt"]].copy()
    first_ann["first_date"] = first_ann["ann_dt"].dt.normalize()
    first_ann = first_ann[["s_info_windcode", "first_date"]]

    first_con = con.dropna(subset=["entry_dt"])[
        ["s_info_windcode", "entry_dt"]
    ].copy()
    first_con["first_date"] = first_con["entry_dt"]
    first_con = first_con[["s_info_windcode", "first_date"]]

    first_all = pd.concat([first_ann, first_con], ignore_index=True)
    first_all["s_info_windcode"] = first_all["s_info_windcode"].astype(str).str.strip()
    first_all = first_all[
        (first_all["s_info_windcode"] != "")
        & (first_all["s_info_windcode"].str.lower() != "nan")
    ]
    first_map = first_all.groupby("s_info_windcode")["first_date"].min()
    first_map = first_map.reindex(instruments.values).fillna(start_date)

    # 构建日频证券面板
    panel = pd.MultiIndex.from_product(
        [trade_days, instruments], names=["date", "instrument"]
    ).to_frame(index=False)
    panel["first_date"] = panel["instrument"].map(first_map)
    panel = panel[panel["date"] >= panel["first_date"]].drop(
        columns=["first_date"]
    )
    panel = panel.reset_index(drop=True)
    if panel.empty:
        return pd.DataFrame(columns=["date", "instrument", "factor"])

    # 合格 AIGC 长内容事件识别：仅使用方案列明的关键词组合
    all_text = (
        ann["n_info_title"].fillna("").astype(str)
        + " "
        + ann["n_info_ftxt"].fillna("").astype(str)
    )
    event_mask = all_text.str.contains("AIGC", case=False, regex=False, na=False)
    event_mask &= all_text.str.contains("长剧|长内容", regex=True, na=False)
    event_mask &= all_text.str.contains(
        "上线|定档|卫视|主流平台|播出|边审边播", regex=True, na=False
    )

    ann_ev = ann.loc[event_mask, ["ann_dt"]].copy()
    event_days = pd.Series(dtype="datetime64[ns]")

    if not ann_ev.empty:
        # 按公告时间戳确定候选生效日：
        # 15:00:00 及之前视为当日可得；15:00:00 之后视为下一自然日可得。
        # 随后向前匹配首个 A 股交易日，使开盘前公告计入当日交易日。
        ann_ev["_hour"] = ann_ev["ann_dt"].dt.hour
        ann_ev["_minute"] = ann_ev["ann_dt"].dt.minute
        ann_ev["_second"] = ann_ev["ann_dt"].dt.second
        ann_ev["_after_close"] = (
            (ann_ev["_hour"] > 15)
            | ((ann_ev["_hour"] == 15) & (ann_ev["_minute"] > 0))
            | (
                (ann_ev["_hour"] == 15)
                & (ann_ev["_minute"] == 0)
                & (ann_ev["_second"] > 0)
            )
        )
        ann_ev["candidate_eff"] = ann_ev["ann_dt"].dt.normalize() + pd.to_timedelta(
            ann_ev["_after_close"].astype(int), unit="D"
        )

        trade_day_df = (
            pd.DataFrame({"trade_day": trade_days.to_numpy()})
            .sort_values(["trade_day"])
            .reset_index(drop=True)
        )
        ann_ev = ann_ev.sort_values(["candidate_eff"]).reset_index(drop=True)
        ann_ev = pd.merge_asof(
            ann_ev,
            trade_day_df,
            left_on="candidate_eff",
            right_on="trade_day",
            direction="forward",
        )
        event_days = ann_ev["trade_day"].dropna().drop_duplicates()

    event_series = pd.Series(
        0,
        index=trade_days.to_numpy(),
        dtype="int8",
        name="AIGC_LONG_CONTENT_EVENT",
    )
    if not event_days.empty:
        event_series.loc[event_series.index.isin(event_days)] = 1

    panel["AIGC_LONG_CONTENT_EVENT"] = (
        panel["date"].map(event_series).fillna(0).astype("int8")
    )

    # 相关概念筛选：仅使用方案显式列明的类别标签，
    # 不额外猜测行业或业务含义。
    con_rel = con.copy()
    con_rel["wind_sec_name"] = con_rel["wind_sec_name"].fillna("").astype(str)
    rel_mask = con_rel["wind_sec_name"].str.contains(
        r"AIGC", case=False, regex=True, na=False
    )
    rel_mask |= con_rel["wind_sec_name"].str.contains(
        r"AI\s*视频", case=False, regex=True, na=False
    )
    rel_mask |= con_rel["wind_sec_name"].str.contains(
        r"内容制作", case=False, regex=True, na=False
    )
    rel_mask |= con_rel["wind_sec_name"].str.contains(
        r"内容平台", case=False, regex=True, na=False
    )
    con_rel = con_rel.loc[rel_mask].copy()

    con_rel["s_info_windcode"] = con_rel["s_info_windcode"].astype(str).str.strip()
    con_rel["wind_sec_code"] = con_rel["wind_sec_code"].astype(str).str.strip()
    con_rel = con_rel[
        (con_rel["s_info_windcode"] != "")
        & (con_rel["s_info_windcode"].str.lower() != "nan")
    ]
    con_rel = con_rel[
        (con_rel["wind_sec_code"] != "")
        & (con_rel["wind_sec_code"].str.lower() != "nan")
    ]
    con_rel = con_rel.dropna(subset=["entry_dt"])
    con_rel = con_rel[
        con_rel["remove_dt"].isna()
        | (con_rel["remove_dt"] > con_rel["entry_dt"])
    ]
    con_rel = con_rel[
        con_rel["remove_dt"].isna() | (con_rel["remove_dt"] > start_date)
    ]
    con_rel = con_rel.drop_duplicates(
        subset=["s_info_windcode", "wind_sec_code", "entry_dt", "remove_dt"]
    )

    # 将概念有效区间转换为纳入/剔除事件，再在日频面板上累计得到有效概念数
    events = pd.DataFrame(
        {
            "date": pd.Series(dtype="datetime64[ns]"),
            "instrument": pd.Series(dtype="object"),
            "delta": pd.Series(dtype="int64"),
        }
    )

    if not con_rel.empty:
        con_rel = _union_concept_intervals(con_rel)

        trade_day_df = (
            pd.DataFrame({"trade_day": trade_days.to_numpy()})
            .sort_values(["trade_day"])
            .reset_index(drop=True)
        )

        starts = con_rel[
            ["s_info_windcode", "wind_sec_code", "entry_dt"]
        ].copy().sort_values(["entry_dt"]).reset_index(drop=True)
        starts = pd.merge_asof(
            starts,
            trade_day_df,
            left_on="entry_dt",
            right_on="trade_day",
            direction="forward",
        )
        starts = starts.dropna(subset=["trade_day"])

        start_events = starts[["trade_day", "s_info_windcode"]].rename(
            columns={"trade_day": "date", "s_info_windcode": "instrument"}
        )
        start_events["delta"] = 1

        ends = con_rel[con_rel["remove_dt"].notna()][
            ["s_info_windcode", "wind_sec_code", "remove_dt"]
        ].copy().sort_values(["remove_dt"]).reset_index(drop=True)

        if not ends.empty:
            ends = pd.merge_asof(
                ends,
                trade_day_df,
                left_on="remove_dt",
                right_on="trade_day",
                direction="forward",
            )
            ends = ends.dropna(subset=["trade_day"])
            end_events = ends[["trade_day", "s_info_windcode"]].rename(
                columns={"trade_day": "date", "s_info_windcode": "instrument"}
            )
            end_events["delta"] = -1
        else:
            end_events = pd.DataFrame(
                {
                    "date": pd.Series(dtype="datetime64[ns]"),
                    "instrument": pd.Series(dtype="object"),
                    "delta": pd.Series(dtype="int64"),
                }
            )

        events = pd.concat([start_events, end_events], ignore_index=True)
        if not events.empty:
            events = events.groupby(
                ["date", "instrument"], as_index=False, sort=False
            )["delta"].sum()

    panel = panel.merge(events, on=["date", "instrument"], how="left")
    panel["delta"] = panel["delta"].fillna(0).astype("int64")

    panel = panel.sort_values(["instrument", "date"]).reset_index(drop=True)
    panel["AIGC_CONTENT_CONCEPT_COUNT"] = panel.groupby(
        "instrument", sort=False
    )["delta"].cumsum()
    panel["AIGC_CONTENT_CONCEPT_COUNT"] = (
        panel["AIGC_CONTENT_CONCEPT_COUNT"].clip(lower=0).astype(float)
    )
    panel = panel.drop(columns=["delta"])

    # 概念数据缺失：股票在概念表中完全没有记录时，概念计数记为缺失；
    # 有概念记录但当前无相关概念时，计数为 0。
    missing_concept = ~panel["instrument"].isin(concept_stock_set)
    panel.loc[missing_concept, "AIGC_CONTENT_CONCEPT_COUNT"] = float("nan")

    # 按公式计算因子；非事件日明确为 0。
    event_float = panel["AIGC_LONG_CONTENT_EVENT"].astype(float)
    count_float = panel["AIGC_CONTENT_CONCEPT_COUNT"].astype(float)
    factor = (event_float * count_float).where(event_float != 0, 0.0)
    factor = factor.replace([float("inf"), float("-inf")], float("nan"))

    panel["factor"] = factor

    out = panel[["date", "instrument", "factor"]].sort_values(
        ["date", "instrument"]
    ).reset_index(drop=True)
    return out
