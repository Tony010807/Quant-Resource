# 逻辑构造；使用配套 Wind SQL 的输出。
# 假设/待确认：原文仅以中无人机为案例给出订单节奏与收入利润波动的证据，未提供全样本检验；把“订单确认节奏→收入利润大幅波动”推广为“合同/订单类公告频率相对自身常态→未来收入可见度”属于研究约定。
# 假设/待确认：上一方案所需的重大合同/订单公告金额字段在Wind公告类表中不存在；本方案改用公告事件发生次数，依据是原候选generalization已列明“每日重大合同/订单公告的数量与金额（经公司市值或营收标准化）”作为代理，数量维度不依赖缺失的金额字段。
# 假设/待确认：事件识别规则为固定关键词匹配，属确定性文本规则而非模型调用；同一公告多条记录按公告编号去重；若上游完全无法提供标题文本或事件类型，则该股当日缺失，不以0替代。
# 假设/待确认：无此类公告的交易日事件标记记0，属定义性取值而非插值或填充。
# 假设/待确认：分母基准使用含观察日在内的过去252个交易日事件标记均值乘以60，与分子窗口存在重叠；该约定使基准随近期事件上升而抬升，信号偏保守，且不引入时间衰减。
# 假设/待确认：公告披露存在选择性：未达披露标准的订单、保密项目不进入信号，覆盖偏向披露充分的公司，可能低估部分公司真实订单强度。
# 假设/待确认：上市或数据历史不足252个交易日的股票当日缺失，不参与排序；2020-01-01之前记录不读取。
# 假设/待确认：订单公告到收入确认存在会计滞后，本信号是领先指标，其有效性不由本阶段数据验证。

import pandas as pd


def compute_OrderAwardIntensityToRevenue(df):
    """
    计算 OrderAwardIntensityToRevenue 因子。

    因子公式：
        (ROLLING_SUM(ORDER_CONTRACT_EVENT_FLAG, 60) + 1)
        / (ROLLING_MEAN(ORDER_CONTRACT_EVENT_FLAG, 252) * 60 + 1)

    其中 ORDER_CONTRACT_EVENT_FLAG 为逐日合同/订单类公告事件标记（0 或 1）：
        - 公告标题或事件类型命中固定关键词集合 {合同、订单、中标、采购、供货、框架协议} 记为 1；
        - 同一股票同一交易日存在多公告时仍记为 1；
        - 无此类公告的交易日记为 0；
        - 若上游完全无法提供标题文本或事件类型，则该股不进入有效事件标记计算，因子为缺失。

    公告按披露时间戳对齐到披露后首个 A 股交易日：
        - 若公告时间在 15:00 收盘后，则顺延至下一交易日；
        - 非交易日公告顺延至下一交易日；
        - 2020-01-01 之前记录不读取。

    返回列：date、instrument、factor。
    """

    required_columns = {
        "AShareCompanyfilings": ["s_info_windcode", "ann_dt", "s_est_flstitle_inst"],
        "AShareMajorEvent": ["s_info_windcode", "s_event_anncedate", "s_event_categorycode"],
        "AShareTypeCode": ["s_typcode", "s_typname"],
        "AShareCalendar": ["trade_days"],
    }

    # 检查输入表及列是否齐备
    for table, cols in required_columns.items():
        if table not in df:
            raise ValueError(f"缺少输入表：{table}")
        missing_cols = [c for c in cols if c not in df[table].columns]
        if missing_cols:
            raise ValueError(f"表 {table} 缺少列：{missing_cols}")

    def _parse_date_column(series):
        """将 Wind 日期列稳健解析为 datetime，并去除时区。"""
        s = series.copy()
        if pd.api.types.is_numeric_dtype(s):
            nonnull = s.dropna()
            if len(nonnull) > 0:
                # 常见 Wind 日期为 YYYYMMDD 整数
                if (nonnull >= 19000101).all() and (nonnull <= 21000101).all():
                    s = s.astype("Int64").astype("string")
                else:
                    s = s.astype("string")
        dt = pd.to_datetime(s, errors="coerce")
        if getattr(dt.dt, "tz", None) is not None:
            dt = dt.dt.tz_localize(None)
        return dt

    def _normalize_code(series):
        """统一代码列格式：转字符串、去空格、去掉尾部 .0。"""
        s = series.astype("string").str.strip()
        s = s.str.replace(r"\.0$", "", regex=True)
        return s

    # -------------------- 交易日历 --------------------
    cal = df["AShareCalendar"][["trade_days"]].copy()
    cal["trade_day"] = _parse_date_column(cal["trade_days"]).dt.normalize()
    cal = cal.dropna(subset=["trade_day"])
    cal = cal.drop_duplicates(subset=["trade_day"]).sort_values("trade_day")
    cal = cal[cal["trade_day"] >= pd.Timestamp("2020-01-01")]

    if cal.empty:
        return pd.DataFrame(columns=["date", "instrument", "factor"])

    trade_days_obs = cal["trade_day"].tolist()
    cal_df = cal[["trade_day"]].copy()

    # -------------------- 公告标题（AShareCompanyfilings） --------------------
    fil = df["AShareCompanyfilings"].copy()
    fil["instrument"] = fil["s_info_windcode"].astype("string").str.strip()
    fil["event_time"] = _parse_date_column(fil["ann_dt"])
    fil["title"] = (
        fil["s_est_flstitle_inst"].astype("string").str.strip().fillna("")
    )

    fil = fil.dropna(subset=["instrument", "event_time"])
    fil = fil[fil["event_time"] >= pd.Timestamp("2020-01-01")]

    keyword_pattern = "合同|订单|中标|采购|供货|框架协议"
    fil["has_title"] = fil["title"].ne("")
    fil["title_match"] = fil["title"].str.contains(
        keyword_pattern, regex=True, na=False
    )

    # 同一公告因多记录重复时，按可得字段去重；日频标记仍为 0/1
    fil = fil.drop_duplicates(subset=["instrument", "event_time", "title"])

    # -------------------- 重大事件（AShareMajorEvent） --------------------
    me = df["AShareMajorEvent"].copy()
    me["instrument"] = me["s_info_windcode"].astype("string").str.strip()
    me["event_time"] = _parse_date_column(me["s_event_anncedate"])
    me["category_code"] = _normalize_code(me["s_event_categorycode"])

    me = me.dropna(subset=["instrument", "event_time"])
    me = me[me["event_time"] >= pd.Timestamp("2020-01-01")]
    me = me.drop_duplicates(subset=["instrument", "event_time", "category_code"])

    # 事件类型映射表
    tc = df["AShareTypeCode"].copy()
    tc["category_code"] = _normalize_code(tc["s_typcode"])
    tc["type_name"] = tc["s_typname"].astype("string").str.strip().fillna("")
    tc = tc[
        tc["category_code"].notna()
        & tc["category_code"].ne("")
        & tc["type_name"].ne("")
    ]
    tc = tc.drop_duplicates(subset=["category_code", "type_name"])

    if not tc.empty:
        # 同一代码若映射多个名称，合并所有名称，避免依赖查询顺序选择单一版本
        tc_group = (
            tc.groupby("category_code", as_index=False)["type_name"]
            .agg(lambda s: " ".join(sorted(set(s))))
            .rename(columns={"type_name": "event_type_text"})
        )
        me = me.merge(tc_group, on="category_code", how="left")
    else:
        me["event_type_text"] = ""

    me["event_type_text"] = me["event_type_text"].fillna("")
    me["has_type"] = me["event_type_text"].ne("")
    me["type_match"] = me["event_type_text"].str.contains(
        keyword_pattern, regex=True, na=False
    )

    # -------------------- 有效股票与事件可用范围 --------------------
    fil_inst = set(fil["instrument"].dropna().unique())
    me_inst = set(me["instrument"].dropna().unique())
    all_instruments = sorted(fil_inst | me_inst)

    usable_fil_inst = set(fil.loc[fil["has_title"], "instrument"].unique())
    usable_me_inst = set(me.loc[me["has_type"], "instrument"].unique())
    usable_instruments = sorted(usable_fil_inst | usable_me_inst)

    if not usable_instruments:
        return pd.DataFrame(columns=["date", "instrument", "factor"])

    # -------------------- 合并事件并做交易日对齐 --------------------
    fil_events = fil[["instrument", "event_time", "title_match", "has_title"]].copy()
    fil_events["match"] = fil_events["title_match"]
    fil_events["usable"] = fil_events["has_title"]
    fil_events = fil_events[["instrument", "event_time", "match", "usable"]]

    me_events = me[["instrument", "event_time", "type_match", "has_type"]].copy()
    me_events["match"] = me_events["type_match"]
    me_events["usable"] = me_events["has_type"]
    me_events = me_events[["instrument", "event_time", "match", "usable"]]

    events = pd.concat([fil_events, me_events], ignore_index=True)
    events = events.dropna(subset=["instrument", "event_time"])

    # 收盘后公告顺延到下一天再寻找首个交易日
    events["base_date"] = events["event_time"].dt.normalize()
    after_close = (
        events["event_time"].dt.hour * 60 + events["event_time"].dt.minute
    ) >= 15 * 60
    events.loc[after_close, "base_date"] = (
        events.loc[after_close, "base_date"] + pd.Timedelta(days=1)
    )

    events["_row_id"] = range(len(events))

    events_sorted = events.sort_values("base_date")
    cal_sorted = cal_df.sort_values("trade_day")

    aligned = pd.merge_asof(
        events_sorted,
        cal_sorted,
        left_on="base_date",
        right_on="trade_day",
        direction="forward",
    )
    aligned = aligned.dropna(subset=["trade_day"])
    aligned = aligned[aligned["trade_day"] >= pd.Timestamp("2020-01-01")]

    if aligned.empty:
        # 没有可对齐到观察区间内的事件，因子全部缺失
        start_df = pd.DataFrame(columns=["instrument", "start_date"])
        match_daily = pd.DataFrame(columns=["date", "instrument", "match_count"])
    else:
        # 各股票有效事件数据的最早可用交易日，用于区分上市前/数据缺失前的 NaN 与 0
        start_df = (
            aligned[aligned["usable"]]
            .groupby("instrument")["trade_day"]
            .min()
            .reset_index()
            .rename(columns={"trade_day": "start_date"})
        )

        # 命中关键词的日频事件标记（同日多事件仍记 1）
        match_daily = (
            aligned[aligned["match"]]
            .groupby(["instrument", "trade_day"])
            .size()
            .reset_index(name="match_count")
            .rename(columns={"trade_day": "date"})
        )

    # -------------------- 构建日频面板 --------------------
    idx = pd.MultiIndex.from_product(
        [trade_days_obs, usable_instruments], names=["date", "instrument"]
    )
    panel = pd.DataFrame(index=idx).reset_index()

    panel = panel.merge(start_df, on="instrument", how="left")
    panel = panel.merge(
        match_daily[["date", "instrument", "match_count"]],
        on=["date", "instrument"],
        how="left",
    )

    # 事件标记：起始可用日之前为 NaN；起始可用日及以后无命中为 0，有命中为 1
    panel["flag"] = 0.0
    panel.loc[panel["date"] < panel["start_date"], "flag"] = float("nan")
    panel.loc[panel["start_date"].isna(), "flag"] = float("nan")
    panel.loc[
        (panel["date"] >= panel["start_date"]) & (panel["match_count"] > 0),
        "flag",
    ] = 1.0

    # -------------------- 滚动计算 --------------------
    panel = panel.sort_values(["instrument", "date"]).reset_index(drop=True)

    g = panel.groupby("instrument", sort=False)["flag"]
    panel["roll_sum_60"] = (
        g.rolling(window=60, min_periods=60)
        .sum()
        .reset_index(level=0, drop=True)
    )
    panel["roll_mean_252"] = (
        g.rolling(window=252, min_periods=252)
        .mean()
        .reset_index(level=0, drop=True)
    )

    panel["factor"] = (panel["roll_sum_60"] + 1.0) / (
        panel["roll_mean_252"] * 60.0 + 1.0
    )
    panel["factor"] = panel["factor"].replace(
        [float("inf"), float("-inf")], float("nan")
    )

    # -------------------- 输出 --------------------
    out = panel[["date", "instrument", "factor"]].copy()
    out = out.sort_values(["date", "instrument"]).reset_index(drop=True)
    return out
