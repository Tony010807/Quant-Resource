# 逻辑构造；使用配套 Wind SQL 的输出。
# 假设/待确认：原文未给出“前期下跌”的具体窗口，采用60个A股交易日作为固定研究约定，不使用未来数据；该窗口不是原文事实，仅用于量化实现。
# 假设/待确认：AI硬件相关分部收入由主营业务构成中产品/分部名称包含AI服务器、存储、光模块、算力硬件或直接相关零部件等关键词的分部收入加总；若无法完成分部映射或总营业收入缺失，则该股票当日缺失。
# 假设/待确认：分部收入和总营业收入使用同一报告期，并按公告日可得版本对齐；公告前使用上一期，不得用全样本最新修正值回填。
# 假设/待确认：复权收盘价缺失或停牌不插值；60日窗口不足保留缺失；2020年前记录不读取。
# 假设/待确认：该因子不限定行业股票池或固定公司名单，所有具备所需数据的股票按同一公式计算；行业与主题暴露来自个股自身收入结构。
# 假设/待确认：原文并未给出可直接回测的收益预测，因子方向依据“前期下跌带来更好的参与位置”和“悲观预期修复”的文字逻辑，实际有效性需另行检验。

import pandas as pd


def compute_AIHardwareDrawdownReversal(df):
    """
    计算 AIHardwareDrawdownReversal 因子。

    因子公式：
        -1 * (ADJ_CLOSE / LAG(ADJ_CLOSE, 60) - 1)
           * (AI_HARDWARE_SEGMENT_REVENUE / TOTAL_REVENUE)

    实现要点：
    1. ADJ_CLOSE 为 A 股日频复权收盘价，按证券和交易日排序，取当前观察日前第 60 个
       A 股交易日的复权收盘价；不足 61 个交易日时保留缺失。
    2. AI_HARDWARE_SEGMENT_REVENUE 为最新已公告报告期中，主营业务构成里产品/分部名称
       指向 AI 服务器、存储、光模块、算力硬件、AI 硬件及带明确 AI/算力/存储/光模块
       上下文的直接零部件的分部收入合计。
    3. TOTAL_REVENUE 为与 AI 分部收入同一报告期的合并报表总营业收入。
    4. 报告期时间轴由分部公告日驱动：先确定观察日已公告的最新分部报告期，再检查该报告期
       的 AI 分部收入和同报告期总营业收入；若该期缺失任一输入，则因子缺失，不回退到旧报告期。
    5. 财务数据按公告日实际可得版本对齐，不使用观察日之后公告的值。
    6. 仅输出 2020-01-01 起的 A 股交易日，每个交易日和证券最多一行。

    参数
    ----------
    df : dict
        键为 Wind 原始表名，值为对应原始记录的 DataFrame。

    返回
    -------
    pandas.DataFrame
        恰好包含 date、instrument、factor 三列的日频 DataFrame。
    """
    required_columns = {
        "AShareEODPrices": ["s_info_windcode", "trade_dt", "s_dq_adjclose"],
        "AShareSalesSegment": [
            "s_info_windcode",
            "report_period",
            "s_segment_item",
            "s_segment_sales",
        ],
        "AShareIssuingDatePredict": [
            "s_info_windcode",
            "report_period",
            "s_stm_actual_issuingdate",
        ],
        "AShareIncome": [
            "s_info_windcode",
            "report_period",
            "tot_oper_rev",
            "actual_ann_dt",
            "statement_type",
        ],
        "AShareCalendar": ["trade_days"],
    }

    for table, cols in required_columns.items():
        if table not in df:
            raise ValueError(f"缺少输入表: {table}")
        missing = [c for c in cols if c not in df[table].columns]
        if missing:
            raise ValueError(f"表 {table} 缺少列: {missing}")

    # Wind 利润表报表类型映射：408001000 为合并报表。
    # 若原始数据中完全找不到该映射类型，则单独报 MAPPING，不猜测其他枚举值。
    WIND_STATEMENT_TYPE_MAP = {"408001000": "合并报表"}

    def _to_datetime(s):
        """将 Wind 日期列统一解析为 pandas datetime。"""
        if pd.api.types.is_datetime64_any_dtype(s):
            return pd.to_datetime(s).dt.normalize()

        s_str = s.astype(str).str.strip().str.replace(r"\.0$", "", regex=True)
        parsed = pd.to_datetime(s_str, format="%Y%m%d", errors="coerce")

        mask = (
            parsed.isna()
            & (s_str != "")
            & (s_str.str.lower() != "nan")
            & (s_str.str.lower() != "nat")
        )
        if mask.any():
            parsed2 = pd.to_datetime(
                s_str[mask], format="mixed", errors="coerce"
            )
            parsed.loc[mask] = parsed2

        return parsed.dt.normalize()

    def _empty_result():
        return pd.DataFrame(columns=["date", "instrument", "factor"])

    start_date = pd.Timestamp("2020-01-01")

    # ------------------------------------------------------------------
    # 1. 交易日历与价格面板
    # ------------------------------------------------------------------
    cal = df["AShareCalendar"].copy()
    cal["trade_days"] = _to_datetime(cal["trade_days"])
    trade_days_all = (
        cal["trade_days"].dropna().drop_duplicates().sort_values()
    )
    if trade_days_all.empty:
        return _empty_result()

    price = df["AShareEODPrices"].copy()
    price["trade_dt"] = _to_datetime(price["trade_dt"])
    price["s_dq_adjclose"] = pd.to_numeric(
        price["s_dq_adjclose"], errors="coerce"
    )
    price = price.dropna(subset=["s_info_windcode", "trade_dt"])
    if price.empty:
        return _empty_result()

    price["instrument"] = price["s_info_windcode"].astype(str).str.strip()
    price = price.rename(
        columns={"trade_dt": "date", "s_dq_adjclose": "ADJ_CLOSE"}
    )

    # 2020-01-01 之前原始价格记录不读取。
    price = price[price["date"] >= start_date].copy()
    if price.empty:
        return _empty_result()

    max_price_date = price["date"].max()
    trade_days = trade_days_all[
        (trade_days_all >= start_date) & (trade_days_all <= max_price_date)
    ]
    if trade_days.empty:
        return _empty_result()

    # 同一证券同一交易日多条价格记录时，仅当非空值唯一时保留，否则视为缺失。
    price_nonnull = price.dropna(subset=["ADJ_CLOSE"]).copy()
    if price_nonnull.empty:
        return _empty_result()

    price_agg = price_nonnull.groupby(
        ["instrument", "date"], as_index=False
    ).agg(
        ADJ_CLOSE=("ADJ_CLOSE", "first"),
        _nunique=("ADJ_CLOSE", "nunique"),
    )
    price_agg["ADJ_CLOSE"] = price_agg["ADJ_CLOSE"].where(
        price_agg["_nunique"] == 1
    )
    price_agg = price_agg[["instrument", "date", "ADJ_CLOSE"]]

    # 证券范围由 2020 起至少存在一个非空复权收盘价的 A 股确定，不按行业或名单缩小。
    valid_instruments = price_nonnull["instrument"].unique()
    if len(valid_instruments) == 0:
        return _empty_result()

    instruments = list(valid_instruments)
    panel = pd.MultiIndex.from_product(
        [instruments, trade_days.tolist()], names=["instrument", "date"]
    ).to_frame(index=False)
    panel = panel.merge(price_agg, on=["instrument", "date"], how="left")
    panel = panel.sort_values(["instrument", "date"]).reset_index(drop=True)
    panel["_row_id"] = pd.RangeIndex(len(panel))

    # LAG(ADJ_CLOSE, 60)：按证券分组、按交易日序列取前第 60 个交易日值。
    panel["lag_close"] = panel.groupby("instrument", sort=False)[
        "ADJ_CLOSE"
    ].shift(60)
    panel["ret"] = (
        panel["ADJ_CLOSE"]
        / panel["lag_close"].where(panel["lag_close"] != 0)
        - 1
    )

    # ------------------------------------------------------------------
    # 2. 分部收入：严格筛选 AI 硬件/存储/光模块/算力硬件相关分部
    # ------------------------------------------------------------------
    seg = df["AShareSalesSegment"].copy()
    seg["instrument"] = seg["s_info_windcode"].astype(str).str.strip()
    seg["report_period"] = _to_datetime(seg["report_period"])
    seg["s_segment_sales"] = pd.to_numeric(
        seg["s_segment_sales"], errors="coerce"
    )
    seg["item_norm"] = (
        seg["s_segment_item"]
        .fillna("")
        .astype(str)
        .str.upper()
        .str.replace(r"\s+", "", regex=True)
    )
    seg = seg.dropna(subset=["instrument", "report_period"])

    # 基础关键词：不包含单独“服务器”“算力”，避免把传统服务器、算力服务/租赁等
    # 非 AI 硬件业务纳入。
    base_terms = ["AI服务器", "AI硬件", "算力硬件", "光模块", "存储"]
    comp_terms = ["零部件", "组件", "配件"]
    comp_context = "AI|算力|存储|光模块"

    if seg.empty:
        seg_ai = seg.copy()
    else:
        mask_base = seg["item_norm"].str.contains(
            "|".join(base_terms), regex=True, na=False
        )
        mask_comp = seg["item_norm"].str.contains(
            "|".join(comp_terms), regex=True, na=False
        ) & seg["item_norm"].str.contains(
            comp_context, regex=True, na=False
        )
        seg_ai = seg.loc[mask_base | mask_comp].copy()

    if seg_ai.empty:
        ai_period = pd.DataFrame(
            columns=["instrument", "report_period", "AI_REV"]
        )
    else:
        seg_nonnull = seg_ai.dropna(subset=["s_segment_sales"]).copy()
        if seg_nonnull.empty:
            ai_period = pd.DataFrame(
                columns=["instrument", "report_period", "AI_REV"]
            )
        else:
            item_agg = seg_nonnull.groupby(
                ["instrument", "report_period", "item_norm"], as_index=False
            ).agg(
                rev=("s_segment_sales", "first"),
                _nunique=("s_segment_sales", "nunique"),
            )
            item_agg["rev"] = item_agg["rev"].where(
                item_agg["_nunique"] == 1
            )

            period_agg = item_agg.groupby(
                ["instrument", "report_period"], as_index=False
            ).agg(
                AI_REV=("rev", "sum"),
                _cnt=("rev", "count"),
                _size=("rev", "size"),
            )
            period_agg["AI_REV"] = period_agg["AI_REV"].where(
                period_agg["_cnt"] == period_agg["_size"]
            )
            ai_period = period_agg[
                ["instrument", "report_period", "AI_REV"]
            ].dropna(subset=["AI_REV"])

    # ------------------------------------------------------------------
    # 3. 分部公告日与总营业收入
    # ------------------------------------------------------------------
    issuing = df["AShareIssuingDatePredict"].copy()
    issuing["instrument"] = issuing["s_info_windcode"].astype(str).str.strip()
    issuing["report_period"] = _to_datetime(issuing["report_period"])
    issuing["s_stm_actual_issuingdate"] = _to_datetime(
        issuing["s_stm_actual_issuingdate"]
    )
    issuing = issuing.dropna(
        subset=[
            "instrument",
            "report_period",
            "s_stm_actual_issuingdate",
        ]
    )
    # 2020-01-01 之前原始公告记录不读取。
    issuing = issuing[
        issuing["s_stm_actual_issuingdate"] >= start_date
    ].copy()

    # 报告期时间轴由分部公告日驱动：只保留有分部记录的报告期。
    if seg.empty or issuing.empty:
        seg_avail_all = pd.DataFrame(
            columns=["instrument", "report_period", "seg_first_avail"]
        )
    else:
        seg_periods = seg[["instrument", "report_period"]].drop_duplicates()
        seg_avail = seg_periods.merge(
            issuing[
                [
                    "instrument",
                    "report_period",
                    "s_stm_actual_issuingdate",
                ]
            ],
            on=["instrument", "report_period"],
            how="inner",
        )
        if seg_avail.empty:
            seg_avail_all = pd.DataFrame(
                columns=["instrument", "report_period", "seg_first_avail"]
            )
        else:
            seg_avail_all = seg_avail.groupby(
                ["instrument", "report_period"], as_index=False
            ).agg(
                seg_first_avail=("s_stm_actual_issuingdate", "min")
            )

    # 每个公告日取截至该日已公告的最大报告期。
    if seg_avail_all.empty:
        latest_events = pd.DataFrame(
            columns=["instrument", "seg_first_avail", "current_report_period"]
        )
    else:
        events = seg_avail_all.groupby(
            ["instrument", "seg_first_avail"], as_index=False
        ).agg(report_period=("report_period", "max"))
        events = events.sort_values(
            ["instrument", "seg_first_avail"]
        ).copy()
        events["_rp_int"] = events["report_period"].astype("int64")
        events["_cur_int"] = events.groupby(
            "instrument", sort=False
        )["_rp_int"].cummax()
        events["current_report_period"] = pd.to_datetime(events["_cur_int"])
        latest_events = events[
            ["instrument", "seg_first_avail", "current_report_period"]
        ]

    # 将观察日已公告的最新分部报告期对齐到日频面板。
    if latest_events.empty:
        panel["latest_report_period"] = pd.NaT
    else:
        panel_for_asof = panel[
            ["_row_id", "date", "instrument"]
        ].sort_values(["date", "instrument"])
        events_sorted = latest_events.sort_values(
            ["seg_first_avail", "instrument"]
        )
        merged_latest = pd.merge_asof(
            panel_for_asof,
            events_sorted,
            left_on="date",
            right_on="seg_first_avail",
            by="instrument",
            direction="backward",
        )
        panel = panel.merge(
            merged_latest[["_row_id", "current_report_period"]],
            on="_row_id",
            how="left",
        )
        panel = panel.rename(
            columns={"current_report_period": "latest_report_period"}
        )

    # ------------------------------------------------------------------
    # 4. 最新报告期的 AI 分部收入与同报告期总营业收入
    # ------------------------------------------------------------------
    fp = panel.loc[
        panel["latest_report_period"].notna(),
        ["_row_id", "date", "instrument", "latest_report_period"],
    ].copy()

    if fp.empty:
        panel["AI_REV"] = float("nan")
        panel["TOTAL_REV"] = float("nan")
    else:
        fp = fp.rename(columns={"latest_report_period": "report_period"})

        # AI 分部收入：同一最新报告期必须在观察日已公告且存在 AI 映射，否则缺失。
        if ai_period.empty:
            fp_ai = fp.copy()
            fp_ai["AI_REV"] = float("nan")
        else:
            fp_ai = fp.merge(
                ai_period,
                on=["instrument", "report_period"],
                how="left",
            )
        panel = panel.merge(
            fp_ai[["_row_id", "AI_REV"]], on="_row_id", how="left"
        )

        # 总营业收入：同一最新报告期按观察日取最近已公告版本。
        # 若最新版本值缺失，则保留缺失，不回退到旧版本。
        inc = df["AShareIncome"].copy()
        inc["instrument"] = inc["s_info_windcode"].astype(str).str.strip()
        inc["statement_type"] = (
            inc["statement_type"]
            .astype(str)
            .str.strip()
            .str.replace(r"\.0$", "", regex=True)
        )

        if (
            not inc.empty
            and not inc["statement_type"]
            .isin(list(WIND_STATEMENT_TYPE_MAP.keys()))
            .any()
        ):
            raise ValueError(
                "MAPPING: AShareIncome.statement_type 中未找到 Wind 合并报表类型 "
                "408001000 的映射"
            )

        inc = inc[
            inc["statement_type"].isin(list(WIND_STATEMENT_TYPE_MAP.keys()))
        ].copy()
        inc["report_period"] = _to_datetime(inc["report_period"])
        inc["actual_ann_dt"] = _to_datetime(inc["actual_ann_dt"])
        inc["tot_oper_rev"] = pd.to_numeric(
            inc["tot_oper_rev"], errors="coerce"
        )
        inc = inc.dropna(
            subset=["instrument", "report_period", "actual_ann_dt"]
        )
        # 2020-01-01 之前原始公告记录不读取。
        inc = inc[inc["actual_ann_dt"] >= start_date].copy()

        if inc.empty:
            inc_versions = pd.DataFrame(
                columns=[
                    "instrument",
                    "report_period",
                    "actual_ann_dt",
                    "TOTAL_REV",
                ]
            )
        else:
            inc_versions = inc.groupby(
                ["instrument", "report_period", "actual_ann_dt"],
                as_index=False,
            ).agg(
                TOTAL_REV=("tot_oper_rev", "first"),
                _nunique=("tot_oper_rev", "nunique"),
            )
            inc_versions["TOTAL_REV"] = inc_versions["TOTAL_REV"].where(
                inc_versions["_nunique"] == 1
            )
            inc_versions = inc_versions[
                ["instrument", "report_period", "actual_ann_dt", "TOTAL_REV"]
            ]

        if inc_versions.empty:
            panel["TOTAL_REV"] = float("nan")
        else:
            fp_total = fp.sort_values(
                ["date", "instrument", "report_period"]
            ).copy()
            inc_sorted = inc_versions.sort_values(
                ["actual_ann_dt", "instrument", "report_period"]
            )
            total_matched = pd.merge_asof(
                fp_total,
                inc_sorted,
                left_on="date",
                right_on="actual_ann_dt",
                by=["instrument", "report_period"],
                direction="backward",
            )
            panel = panel.merge(
                total_matched[["_row_id", "TOTAL_REV"]],
                on="_row_id",
                how="left",
            )

    # ------------------------------------------------------------------
    # 5. 计算因子并输出
    # ------------------------------------------------------------------
    panel["AI_REV"] = pd.to_numeric(panel["AI_REV"], errors="coerce")
    panel["TOTAL_REV"] = pd.to_numeric(
        panel["TOTAL_REV"], errors="coerce"
    )

    denom = panel["TOTAL_REV"].where(panel["TOTAL_REV"] != 0)
    panel["ratio"] = panel["AI_REV"] / denom
    panel["factor"] = -1 * panel["ret"] * panel["ratio"]
    panel["factor"] = panel["factor"].replace(
        [float("inf"), float("-inf")], pd.NA
    )
    panel["factor"] = pd.to_numeric(panel["factor"], errors="coerce")

    out = panel[["date", "instrument", "factor"]].copy()
    out = out[out["date"] >= start_date]
    out = out.sort_values(["date", "instrument"]).reset_index(drop=True)
    return out
