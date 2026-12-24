# 逻辑构造；使用配套 Wind SQL 的输出。
# 假设/待确认：原文未提供统一的公告事件分类口径，本因子假设上游可依据公告文本识别定点、量产、客户导入或批量交付事件；若无法结构化识别，则该股票缺失。
# 假设/待确认：同等对待所有合格事件，不按客户名单、具体车型或公告金额加权；事件可能重复、延迟确认或最终失败，计数只是放量概率的代理。
# 假设/待确认：分部收入仅在披露时更新，且要求车载光学收入和总营业收入同一报告期；不能分离车载光学收入的公司不纳入计算，这不是行业或代码筛选，而是机制所需数据条件。
# 假设/待确认：252日滚动和需要满窗，上市不足252个交易日或公告历史不足的股票保留缺失。
# 假设/待确认：因子不包含具体公司、客户或全球排名等原文案例约束；事件公告到收入确认存在时滞。

import pandas as pd
from bisect import bisect_left


def compute_VehicleOpticsEventRevenueExposure(df):
    """
    计算车载光学事件驱动收入敞口因子。

    因子口径：
        factor = ROLLING_SUM(VEHICLE_OPTICS_EVENT_FLAG, 252)
                 * SAFE_DIVIDE(AUTO_OPTICS_REVENUE, TOTAL_REVENUE)

    其中：
        VEHICLE_OPTICS_EVENT_FLAG 为每只股票每个 A 股交易日的车载光学/汽车光学
        相关公告事件条数；公告发布时间戳归属交易日，收盘后公告计入下一交易日。
        252 日滚动和按证券分组、按交易日排序，min_periods=252。
        分部收入与营业收入取同一证券、同一报告期、同一币种的最新可得披露值，
        仅在观察日已披露时使用。

    参数
    ----
    df : dict
        键为 Wind 原始表名，值为对应原始记录 DataFrame。必须包含：
        AShareAnnInf、AShareSalesSegment、AShareIncome、AShareCalendar。

    返回
    ----
    pandas.DataFrame
        恰好包含 date、instrument、factor 三列的日频 DataFrame，
        仅保留 2020-01-01 起的 A 股交易日，每个交易日和证券最多一行。
    """
    required_columns = {
        "AShareAnnInf": [
            "s_info_windcode",
            "ann_dt",
            "n_info_title",
            "n_info_ftxt",
        ],
        "AShareSalesSegment": [
            "s_info_windcode",
            "report_period",
            "crncy_code",
            "s_segment_item",
            "s_segment_itemcode",
            "s_segment_sales",
        ],
        "AShareIncome": [
            "s_info_windcode",
            "report_period",
            "ann_dt",
            "actual_ann_dt",
            "statement_type",
            "crncy_code",
            "oper_rev",
            "tot_oper_rev",
        ],
        "AShareCalendar": ["trade_days"],
    }

    # 检查表和列是否齐备
    for table, cols in required_columns.items():
        if table not in df or not isinstance(df[table], pd.DataFrame):
            raise ValueError(f"缺少表或表类型不正确: {table}")
        missing_cols = [c for c in cols if c not in df[table].columns]
        if missing_cols:
            raise ValueError(f"表 {table} 缺少列: {missing_cols}")

    # 独立工作表，保持传入数据不变
    ann = df["AShareAnnInf"].copy()
    seg = df["AShareSalesSegment"].copy()
    inc = df["AShareIncome"].copy()
    cal = df["AShareCalendar"].copy()

    # 交易日历：严格使用传入 A 股交易日，并且不读取 2020-01-01 之前记录
    cal["trade_days"] = pd.to_datetime(cal["trade_days"], errors="coerce")
    trade_days_all = (
        cal["trade_days"]
        .dropna()
        .drop_duplicates()
        .sort_values()
        .reset_index(drop=True)
    )
    trade_days_all = trade_days_all[
        trade_days_all >= pd.Timestamp("2020-01-01")
    ].reset_index(drop=True)

    if trade_days_all.empty:
        return pd.DataFrame(columns=["date", "instrument", "factor"])

    # ------------------------------------------------------------------
    # 公告事件：解析公告时间、归属交易日并识别车载光学相关事件
    # ------------------------------------------------------------------
    ann["ann_dt_raw"] = pd.to_datetime(ann["ann_dt"], errors="coerce")
    ann = ann[ann["ann_dt_raw"].notna()].copy()
    ann = ann[ann["ann_dt_raw"] >= pd.Timestamp("2020-01-01")].copy()

    if not ann.empty:
        ann["base_date"] = ann["ann_dt_raw"].dt.normalize()
        # 收盘后：15:00:00 之后发布计入下一交易日；无时间信息的日期按盘中处理
        ann["after_close"] = (
            (ann["ann_dt_raw"].dt.hour > 15)
            | (
                (ann["ann_dt_raw"].dt.hour == 15)
                & (
                    (ann["ann_dt_raw"].dt.minute > 0)
                    | (ann["ann_dt_raw"].dt.second > 0)
                )
            )
        )

        # 对唯一日期组合映射到实际交易日
        date_map = ann[["base_date", "after_close"]].drop_duplicates().copy()
        trade_list = list(trade_days_all)
        effective_dates = []
        for base_date, after_close in date_map[
            ["base_date", "after_close"]
        ].itertuples(index=False):
            if after_close:
                search_date = base_date + pd.Timedelta(days=1)
            else:
                search_date = base_date
            pos = bisect_left(trade_list, search_date)
            effective_dates.append(
                trade_list[pos] if pos < len(trade_list) else pd.NaT
            )
        date_map["effective_date"] = effective_dates
        ann = ann.merge(
            date_map,
            on=["base_date", "after_close"],
            how="left",
        )

        # 公告文本分类：同时出现车载光学相关产品词与定点/量产/客户导入/批量交付动作词
        title = ann["n_info_title"].fillna("").astype(str)
        full_text = ann["n_info_ftxt"].fillna("").astype(str)
        text = title + " " + full_text
        has_text = (title.str.strip() != "") | (full_text.str.strip() != "")
        product_pattern = (
            r"车载镜头|HUD|激光雷达光学件|电子后视|智能车灯|车载光学|汽车光学"
        )
        action_pattern = r"定点|量产|客户导入|批量交付"
        has_product = text.str.contains(
            product_pattern, case=False, regex=True, na=False
        )
        has_action = text.str.contains(
            action_pattern, regex=True, na=False
        )
        ann["event_match"] = has_text & has_product & has_action

        ann_eff_valid = ann[ann["effective_date"].notna()].copy()
    else:
        ann_eff_valid = pd.DataFrame(
            columns=list(ann.columns)
            + ["base_date", "after_close", "effective_date", "event_match"]
        )

    # ------------------------------------------------------------------
    # 分部收入：车载光学/汽车光学业务收入
    # ------------------------------------------------------------------
    seg["report_period_dt"] = pd.to_datetime(
        seg["report_period"], errors="coerce"
    )
    seg["s_segment_sales_num"] = pd.to_numeric(
        seg["s_segment_sales"], errors="coerce"
    )
    seg["item_name"] = seg["s_segment_item"].fillna("").astype(str)

    seg_work = seg[
        seg["report_period_dt"].notna()
        & seg["s_segment_sales_num"].notna()
        & seg["crncy_code"].notna()
        & (seg["report_period_dt"] >= pd.Timestamp("2020-01-01"))
        & seg["item_name"].str.contains(
            "车载光学|汽车光学", regex=True, na=False
        )
    ].copy()

    if seg_work.empty:
        seg_agg = pd.DataFrame(
            columns=[
                "instrument",
                "report_period",
                "crncy_code",
                "auto_optics_revenue",
            ]
        )
    else:
        seg_agg = (
            seg_work.groupby(
                ["s_info_windcode", "report_period_dt", "crncy_code"],
                as_index=False,
            )["s_segment_sales_num"]
            .sum(min_count=1)
            .rename(
                columns={
                    "s_info_windcode": "instrument",
                    "report_period_dt": "report_period",
                    "s_segment_sales_num": "auto_optics_revenue",
                }
            )
        )

    # ------------------------------------------------------------------
    # 营业收入：与分部收入同报告期、同币种，按实际公告日确定可得时间
    # ------------------------------------------------------------------
    inc["report_period_dt"] = pd.to_datetime(
        inc["report_period"], errors="coerce"
    )
    inc["avail_dt"] = pd.to_datetime(
        inc["actual_ann_dt"], errors="coerce"
    )
    inc["total_revenue"] = pd.to_numeric(
        inc["tot_oper_rev"], errors="coerce"
    )

    inc_work = inc[
        inc["report_period_dt"].notna()
        & inc["avail_dt"].notna()
        & inc["total_revenue"].notna()
        & inc["crncy_code"].notna()
        & (inc["avail_dt"] >= pd.Timestamp("2020-01-01"))
    ].copy()

    if inc_work.empty:
        inc_sel = pd.DataFrame(
            columns=[
                "instrument",
                "report_period",
                "crncy_code",
                "avail_date",
                "total_revenue",
            ]
        )
    else:
        # 同一实际公告日下若存在多个报表口径，按营业收入最大值保留；
        # 不硬编码 statement_type 枚举值，避免猜测口径。
        inc_work = inc_work.sort_values(
            [
                "s_info_windcode",
                "report_period_dt",
                "crncy_code",
                "avail_dt",
                "total_revenue",
            ],
            ascending=True,
        )
        inc_work = inc_work.drop_duplicates(
            subset=[
                "s_info_windcode",
                "report_period_dt",
                "crncy_code",
                "avail_dt",
            ],
            keep="last",
        )
        inc_sel = inc_work.rename(
            columns={
                "s_info_windcode": "instrument",
                "report_period_dt": "report_period",
                "avail_dt": "avail_date",
            }
        )[
            [
                "instrument",
                "report_period",
                "crncy_code",
                "avail_date",
                "total_revenue",
            ]
        ]

    # 分部收入与总营业收入必须同一证券、同一报告期、同一币种
    if not inc_sel.empty and not seg_agg.empty:
        fin = pd.merge(
            inc_sel,
            seg_agg,
            on=["instrument", "report_period", "crncy_code"],
            how="inner",
        )
        fin = fin[
            fin["auto_optics_revenue"].notna()
            & fin["total_revenue"].notna()
        ].copy()

        denom = fin["total_revenue"]
        fin["auto_optics_ratio"] = fin["auto_optics_revenue"].div(
            denom.where(denom > 0)
        )
        fin = fin[fin["auto_optics_ratio"].notna()].copy()

        # 同一证券同一可得日只保留一个最新报告期记录
        fin = fin.sort_values(
            ["avail_date", "instrument", "report_period", "crncy_code"]
        )
        fin = fin.drop_duplicates(
            subset=["avail_date", "instrument"], keep="last"
        )
    else:
        fin = pd.DataFrame(
            columns=["instrument", "avail_date", "auto_optics_ratio"]
        )

    # ------------------------------------------------------------------
    # 确定观察范围与证券范围
    # ------------------------------------------------------------------
    max_dates = []
    if not ann_eff_valid.empty:
        max_dates.append(ann_eff_valid["effective_date"].max())
    if not inc_work.empty:
        max_dates.append(inc_work["avail_dt"].max())
    if not seg_work.empty:
        max_dates.append(seg_work["report_period_dt"].max())

    if not max_dates:
        return pd.DataFrame(columns=["date", "instrument", "factor"])

    max_input_date = max(pd.Timestamp(d) for d in max_dates if pd.notna(d))
    if pd.isna(max_input_date) or max_input_date < pd.Timestamp("2020-01-01"):
        return pd.DataFrame(columns=["date", "instrument", "factor"])

    trade_days = trade_days_all[
        trade_days_all <= max_input_date
    ].reset_index(drop=True)
    if trade_days.empty:
        return pd.DataFrame(columns=["date", "instrument", "factor"])

    instruments = pd.Index(
        pd.concat(
            [
                ann["s_info_windcode"],
                inc["s_info_windcode"],
                seg["s_info_windcode"],
            ],
            ignore_index=True,
        )
        .dropna()
        .unique()
    ).sort_values()

    if len(instruments) == 0:
        return pd.DataFrame(columns=["date", "instrument", "factor"])

    # ------------------------------------------------------------------
    # 事件可用起点：用于避免在未上市/无数据覆盖期将无公告机械填成 0
    # ------------------------------------------------------------------
    ann_instruments = set(
        ann_eff_valid["s_info_windcode"].dropna().unique()
    )

    if not ann_eff_valid.empty:
        earliest_ann = ann_eff_valid.groupby("s_info_windcode")[
            "effective_date"
        ].min()
    else:
        earliest_ann = pd.Series(dtype="datetime64[ns]")

    inc_any = inc[
        inc["avail_dt"].notna()
        & (inc["avail_dt"] >= pd.Timestamp("2020-01-01"))
    ]
    if not inc_any.empty:
        earliest_inc = inc_any.groupby("s_info_windcode")["avail_dt"].min()
    else:
        earliest_inc = pd.Series(dtype="datetime64[ns]")

    source_start = pd.concat(
        [earliest_ann, earliest_inc], axis=1
    ).min(axis=1)
    source_start = source_start[
        source_start.index.isin(ann_instruments)
    ]

    if source_start.empty:
        source_start_df = pd.DataFrame(
            {
                "instrument": pd.Series(dtype=object),
                "source_start": pd.Series(dtype="datetime64[ns]"),
            }
        )
    else:
        source_start_df = (
            source_start.rename("source_start")
            .reset_index()
            .rename(columns={source_start.index.name: "instrument"})
        )
        if source_start_df.columns[0] != "instrument":
            source_start_df = source_start_df.rename(
                columns={source_start_df.columns[0]: "instrument"}
            )

    # ------------------------------------------------------------------
    # 每日事件条数
    # ------------------------------------------------------------------
    if not ann_eff_valid.empty:
        event_daily = (
            ann_eff_valid[ann_eff_valid["event_match"]]
            .groupby(
                ["effective_date", "s_info_windcode"],
                as_index=False,
            )
            .size()
            .rename(
                columns={
                    "effective_date": "date",
                    "s_info_windcode": "instrument",
                    "size": "event_count",
                }
            )
        )
    else:
        event_daily = pd.DataFrame(
            columns=["date", "instrument", "event_count"]
        )

    # ------------------------------------------------------------------
    # 构建日频面板
    # ------------------------------------------------------------------
    panel = pd.MultiIndex.from_product(
        [trade_days, instruments],
        names=["date", "instrument"],
    ).to_frame(index=False)

    panel = panel.merge(
        source_start_df, on="instrument", how="left"
    )
    panel = panel.merge(
        event_daily, on=["date", "instrument"], how="left"
    )
    panel["event_count"] = panel["event_count"].fillna(0)

    # 只有公告源存在且从可用起点开始，才将无事件日填 0；否则保留 NaN
    panel["event_flag"] = float("nan")
    mask_source = (
        panel["source_start"].notna()
        & (panel["date"] >= panel["source_start"])
    )
    panel.loc[mask_source, "event_flag"] = panel.loc[
        mask_source, "event_count"
    ].astype(float)

    # ------------------------------------------------------------------
    # 合并最新可得分部收入占比
    # ------------------------------------------------------------------
    panel = panel.sort_values(["date", "instrument"]).reset_index(
        drop=True
    )

    if fin.empty:
        panel["auto_optics_ratio"] = float("nan")
    else:
        fin_sorted = fin.sort_values(
            ["avail_date", "instrument"]
        ).reset_index(drop=True)
        panel = pd.merge_asof(
            panel,
            fin_sorted[
                ["avail_date", "instrument", "auto_optics_ratio"]
            ],
            left_on="date",
            right_on="avail_date",
            by="instrument",
            direction="backward",
        )

    # ------------------------------------------------------------------
    # 252 日滚动和与因子计算
    # ------------------------------------------------------------------
    panel = panel.sort_values(["instrument", "date"]).reset_index(
        drop=True
    )

    panel["event_sum_252"] = (
        panel.groupby("instrument", sort=False)["event_flag"]
        .rolling(window=252, min_periods=252)
        .sum()
        .reset_index(level=0, drop=True)
    )

    panel["factor"] = (
        panel["event_sum_252"] * panel["auto_optics_ratio"]
    )
    panel["factor"] = panel["factor"].replace(
        [float("inf"), float("-inf")], pd.NA
    )
    panel["factor"] = pd.to_numeric(panel["factor"], errors="coerce")

    out = panel[["date", "instrument", "factor"]].copy()
    out = out[out["date"] >= pd.Timestamp("2020-01-01")].copy()
    out = out.sort_values(["date", "instrument"]).reset_index(drop=True)

    return out
