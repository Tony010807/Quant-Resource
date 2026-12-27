# 逻辑构造；使用配套 Wind SQL 的输出。
# 假设/待确认：原文未提供日频具身智能收入或订单数据，以机器人相关订单/验证/送样公告强度代理未来收入增长，属于研究约定。
# 假设/待确认：仅统计公告中带有明确机器人/具身智能客户订单、验证、送样或量产信息的 event；仅凭公司泛泛提及机器人方向而不含订单或验证进展的公告不计入。
# 假设/待确认：原文“头部客户”难以在公告文本中严格验证，本因子按已披露机器人客户订单/验证事件纳入，不额外验证客户排名。
# 假设/待确认：事件分类依赖公告标题与内容的上游文本规则，可能存在漏识别或误识别；公告覆盖不完整时因子应缺失。
# 假设/待确认：60个A股交易日窗口用于衡量近期机器人订单/验证事件流，是研究约定，不进行参数优化。
# 假设/待确认：总市值归一化用于比较同等事件数量对不同规模公司的经济重要性，不是原文事实。
# 假设/待确认：使用披露日而非事件发生日以避免前视偏差；同一事件跨表重复时按证券代码+披露日+标题去重。
# 假设/待确认：不限制行业；无相关事件且在公告覆盖完整时事件标记为0；未上市、停牌、窗口不足或市值缺失保留缺失。

import pandas as pd


def compute_EmbodiedAiOrderValidationIntensity(df):
    """
    计算 EmbodiedAiOrderValidationIntensity 因子。

    因子定义：
        rolling_sum(ROBOT_ORDER_EVENT_FLAG, 60) / MARKET_CAP

    其中：
        ROBOT_ORDER_EVENT_FLAG 为个股在每个 A 股交易日是否发生机器人/具身智能
        客户批量订单、框架协议、客户验证、送样、量产或规模化出货事件的 0/1 标记；
        MARKET_CAP 为观察日收盘总市值，人民币元。

    处理要点：
        1. 仅使用 2020-01-01 及之后的原始记录；
        2. 事件按公告披露日进入，公告披露日必须不晚于观察日；
        3. 同一证券、同一披露日、同一标题的公告去重；
        4. 公告覆盖区间由 AShareAnnInf 与 AShareMajorEvent 的全局公告日期范围联合确定，
           个股有效公告覆盖区间为全局公告覆盖区间与该股上市/有效交易覆盖区间的交集；
           区间外事件标记缺失；
        5. 滚动窗口为当前及前 59 个 A 股交易日，min_periods=60；
        6. 总市值按观察日精确匹配，不向前填充；
        7. 分母为零或缺失时因子为 NaN，非有限值转为 NaN。

    参数
    ----------
    df : dict
        键为 Wind 原始表名，值为对应原始记录的 DataFrame。

    返回
    -------
    pandas.DataFrame
        恰好包含 date、instrument、factor 三列，按 date、instrument 排序。
    """
    required_columns = {
        "AShareAnnInf": [
            "s_info_windcode",
            "ann_dt",
            "n_info_title",
            "n_info_ftxt",
            "n_info_fcode",
        ],
        "AShareMajorEvent": [
            "s_info_windcode",
            "s_event_categorycode",
            "s_event_content",
            "s_event_hapdate",
            "s_event_anncedate",
            "s_event_templateid",
        ],
        "AShareEODDerivativeIndicator": [
            "s_info_windcode",
            "trade_dt",
            "s_val_mv",
        ],
        "AShareCalendar": [
            "trade_days",
        ],
    }

    # 检查输入表和字段是否齐备
    for table_name, cols in required_columns.items():
        if table_name not in df:
            raise ValueError(f"缺少输入表: {table_name}")
        missing_cols = [c for c in cols if c not in df[table_name].columns]
        if missing_cols:
            raise ValueError(f"表 {table_name} 缺少字段: {missing_cols}")

    start_date = pd.Timestamp("2020-01-01")

    # 独立工作表，避免修改传入数据
    ann = df["AShareAnnInf"].copy()
    major = df["AShareMajorEvent"].copy()
    eod = df["AShareEODDerivativeIndicator"].copy()
    cal = df["AShareCalendar"].copy()

    # 日期类型转换
    ann["ann_dt"] = pd.to_datetime(ann["ann_dt"], errors="coerce")
    major["s_event_anncedate"] = pd.to_datetime(
        major["s_event_anncedate"], errors="coerce"
    )
    eod["trade_dt"] = pd.to_datetime(eod["trade_dt"], errors="coerce")
    cal["trade_days"] = pd.to_datetime(cal["trade_days"], errors="coerce")

    # 仅保留 2020-01-01 及之后记录
    ann = ann[ann["ann_dt"].notna() & (ann["ann_dt"] >= start_date)].copy()
    major = major[
        major["s_event_anncedate"].notna()
        & (major["s_event_anncedate"] >= start_date)
    ].copy()
    eod = eod[eod["trade_dt"].notna() & (eod["trade_dt"] >= start_date)].copy()
    cal = cal[cal["trade_days"].notna() & (cal["trade_days"] >= start_date)].copy()

    # 无行情市值数据或交易日历时无法计算因子
    if eod.empty or cal.empty:
        return pd.DataFrame(columns=["date", "instrument", "factor"])

    # 确定观察结束日：取行情、公告、重大事件中的最大日期
    date_candidates = [eod["trade_dt"].max()]
    if not ann.empty:
        date_candidates.append(ann["ann_dt"].max())
    if not major.empty:
        date_candidates.append(major["s_event_anncedate"].max())
    end_date = max(date_candidates)

    # 严格使用传入的 A 股交易日历
    trade_days = cal.loc[
        (cal["trade_days"] >= start_date) & (cal["trade_days"] <= end_date),
        "trade_days",
    ].drop_duplicates()
    trade_days = pd.DatetimeIndex(sorted(trade_days.unique()))

    if len(trade_days) == 0:
        return pd.DataFrame(columns=["date", "instrument", "factor"])

    # 证券范围：取日行情估值表中的 A 股证券并集，避免按固定代码或行业缩小股票池
    instruments = pd.Index(
        sorted(eod["s_info_windcode"].dropna().astype(str).unique())
    )
    if len(instruments) == 0:
        return pd.DataFrame(columns=["date", "instrument", "factor"])

    # 构建日频面板：交易日 × 证券
    panel = pd.MultiIndex.from_product(
        [trade_days, instruments], names=["date", "instrument"]
    ).to_frame(index=False)

    # 机器人/具身智能关键词：不限定具体机器人场景，避免恢复已解除的限制
    robot_keywords = [
        "机器人",
        "具身智能",
        "具身",
        "robot",
        "robotics",
        "embodied",
    ]

    # 事件关键词：仅保留与客户订单、客户验证/送样、量产/规模化出货直接对应的词
    event_keywords = [
        "订单",
        "框架协议",
        "客户验证",
        "验证通过",
        "送样",
        "样品",
        "量产",
        "规模化出货",
        "批量出货",
        "规模化生产",
        "批量生产",
        "order",
        "framework agreement",
        "customer validation",
        "sample",
        "mass production",
        "mass shipment",
        "scale shipment",
        "volume shipment",
        "batch order",
    ]

    robot_pattern = "|".join(robot_keywords)
    event_pattern = "|".join(event_keywords)

    # 从 AShareAnnInf 提取事件
    ann_events = pd.DataFrame(columns=["instrument", "event_date", "title"])
    if not ann.empty:
        ann_text = (
            ann["n_info_title"].fillna("").astype(str)
            + " "
            + ann["n_info_ftxt"].fillna("").astype(str)
        ).str.lower()

        ann_mask = ann_text.str.contains(
            robot_pattern, regex=True, na=False
        ) & ann_text.str.contains(event_pattern, regex=True, na=False)

        if ann_mask.any():
            ann_events = ann.loc[
                ann_mask,
                ["s_info_windcode", "ann_dt", "n_info_title", "n_info_ftxt"],
            ].copy()
            ann_events["title"] = (
                ann_events["n_info_title"]
                .fillna(ann_events["n_info_ftxt"])
                .fillna("")
                .astype(str)
            )
            ann_events = ann_events.rename(
                columns={
                    "s_info_windcode": "instrument",
                    "ann_dt": "event_date",
                }
            )[["instrument", "event_date", "title"]]

    # 从 AShareMajorEvent 提取事件
    major_events = pd.DataFrame(columns=["instrument", "event_date", "title"])
    if not major.empty:
        major_text = major["s_event_content"].fillna("").astype(str).str.lower()

        major_mask = major_text.str.contains(
            robot_pattern, regex=True, na=False
        ) & major_text.str.contains(event_pattern, regex=True, na=False)

        if major_mask.any():
            major_events = major.loc[
                major_mask,
                ["s_info_windcode", "s_event_anncedate", "s_event_content"],
            ].copy()
            major_events["title"] = (
                major_events["s_event_content"].fillna("").astype(str)
            )
            major_events = major_events.rename(
                columns={
                    "s_info_windcode": "instrument",
                    "s_event_anncedate": "event_date",
                }
            )[["instrument", "event_date", "title"]]

    # 合并事件并按证券 + 披露日 + 标题去重
    events = pd.concat([ann_events, major_events], ignore_index=True)
    if not events.empty:
        events = events[
            events["instrument"].notna()
            & events["event_date"].notna()
            & (events["event_date"] >= start_date)
            & (events["event_date"] <= end_date)
        ].copy()
        events["instrument"] = events["instrument"].astype(str)
        events = events.drop_duplicates(
            subset=["instrument", "event_date", "title"]
        ).copy()

    # 事件日标记：同一证券同一日只要存在事件即为 1
    if not events.empty:
        event_daily = (
            events[["instrument", "event_date"]]
            .drop_duplicates()
            .rename(columns={"event_date": "date"})
        )
        event_daily["event_indicator"] = 1.0
    else:
        event_daily = pd.DataFrame(
            columns=["instrument", "date", "event_indicator"]
        )

    # 公告数据源全局覆盖区间：联合 AShareAnnInf 与 AShareMajorEvent
    coverage_start_candidates = []
    coverage_end_candidates = []
    if not ann.empty:
        coverage_start_candidates.append(ann["ann_dt"].min())
        coverage_end_candidates.append(ann["ann_dt"].max())
    if not major.empty:
        coverage_start_candidates.append(major["s_event_anncedate"].min())
        coverage_end_candidates.append(major["s_event_anncedate"].max())

    if coverage_start_candidates:
        global_ann_start = min(coverage_start_candidates)
        global_ann_end = max(coverage_end_candidates)
    else:
        global_ann_start = pd.NaT
        global_ann_end = pd.NaT

    # 合并事件日标记
    panel = panel.merge(event_daily, on=["date", "instrument"], how="left")

    # 每只股票的上市/有效交易覆盖区间：以日行情估值表中该股最早/最晚交易日近似
    eod_clean = eod[["s_info_windcode", "trade_dt", "s_val_mv"]].copy()
    eod_clean = eod_clean.rename(
        columns={
            "s_info_windcode": "instrument",
            "trade_dt": "date",
            "s_val_mv": "market_cap",
        }
    )
    eod_clean = eod_clean[eod_clean["instrument"].notna()].copy()
    eod_clean["instrument"] = eod_clean["instrument"].astype(str)
    eod_clean["market_cap"] = pd.to_numeric(
        eod_clean["market_cap"].astype(str).str.replace(",", "", regex=False),
        errors="coerce",
    )
    eod_clean = eod_clean.drop_duplicates(
        subset=["instrument", "date"], keep="first"
    )

    stock_coverage = (
        eod_clean.groupby("instrument", sort=False)["date"]
        .agg(["min", "max"])
        .reset_index()
        .rename(
            columns={
                "min": "stock_first_eod",
                "max": "stock_last_eod",
            }
        )
    )

    panel = panel.merge(stock_coverage, on="instrument", how="left")

    # 个股有效公告覆盖区间 = 全局公告覆盖区间 ∩ 个股上市/有效交易覆盖区间
    panel["global_ann_start"] = global_ann_start
    panel["global_ann_end"] = global_ann_end

    if pd.isna(global_ann_start) or pd.isna(global_ann_end):
        inside_coverage = pd.Series(False, index=panel.index)
    else:
        valid_start = panel[["global_ann_start", "stock_first_eod"]].max(axis=1)
        valid_end = panel[["global_ann_end", "stock_last_eod"]].min(axis=1)
        inside_coverage = panel["date"].ge(valid_start) & panel["date"].le(
            valid_end
        )

    # 公告覆盖区间内：无事件为 0，有事件为 1；区间外为缺失
    event_flag = pd.Series(float("nan"), index=panel.index)
    event_flag.loc[inside_coverage] = panel.loc[
        inside_coverage, "event_indicator"
    ].fillna(0.0)
    panel["event_flag"] = event_flag

    panel = panel.drop(
        columns=[
            "event_indicator",
            "global_ann_start",
            "global_ann_end",
            "stock_first_eod",
            "stock_last_eod",
        ],
        errors="ignore",
    )

    # 合并观察日总市值
    panel = panel.merge(eod_clean, on=["date", "instrument"], how="left")

    # 按证券分组、按交易日排序后计算 60 日滚动求和
    panel = panel.sort_values(["instrument", "date"]).reset_index(drop=True)

    panel["rolling_sum"] = (
        panel.groupby("instrument", sort=False)["event_flag"]
        .rolling(window=60, min_periods=60)
        .sum()
        .reset_index(level=0, drop=True)
    )

    # 因子 = 滚动事件和 / 观察日总市值
    panel["factor"] = panel["rolling_sum"] / panel["market_cap"]

    # 分母为零或缺失时结果为 NaN
    panel.loc[
        panel["market_cap"].isna() | (panel["market_cap"] == 0), "factor"
    ] = float("nan")

    # 非有限值转为 NaN
    panel["factor"] = panel["factor"].where(
        panel["factor"].notna()
        & (panel["factor"] != float("inf"))
        & (panel["factor"] != float("-inf")),
        float("nan"),
    )

    # 仅输出 2020-01-01 起的 A 股交易日
    panel = panel[panel["date"] >= start_date].copy()

    result = panel[["date", "instrument", "factor"]].copy()
    result = result.sort_values(["date", "instrument"]).reset_index(drop=True)

    return result
