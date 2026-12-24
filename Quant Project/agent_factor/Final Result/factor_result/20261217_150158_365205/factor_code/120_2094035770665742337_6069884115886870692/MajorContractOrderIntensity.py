# 逻辑构造；使用配套 Wind SQL 的输出。
# 假设/待确认：原文使用在手订单余额、境外占比和单笔合同金额；Wind目录缺少可稳定结构化提取的合同金额和公告时分，因此本因子以合格公告条数作为订单获取活动强度的代理，不等同于合同金额或在手订单余额。
# 假设/待确认：同等公告条数下，大额合同与小额合同无法区分；若一家公司签署一笔大额合同而另一家签署多笔小额合同，本代理可能产生误判，这是数据限制下的研究约定。
# 假设/待确认：合格公告由上游基于公告标题或事件类型关键词识别，关键词规则可能产生误纳入或漏纳入；识别规则需在代码阶段固定，不按案例公司或行业调整。
# 假设/待确认：公告日期次一交易日生效，不区分盘中或盘后公告，以避免依赖不可得的公告时分并降低前视偏差。
# 假设/待确认：框架协议、意向书、无约束战略合作及终止/解除公告不作为有效订单事件。
# 假设/待确认：用前收盘总市值作为规模分母是原文未给出的研究约定，用于将公告频次转为相对公司规模的强度；原文未指定该缩放方式。
# 假设/待确认：60个A股交易日为近期订单获取活动的观察窗口，是研究约定；原文未指定该窗口长度。
# 假设/待确认：合同公告不保证最终收入确认；合同取消、延期或执行不及预期会使代理信号失效，本因子不额外做净额调整。
# 假设/待确认：缺失数据不填充、不插值，也不以案例公司数值替代；无合格公告但公告源覆盖完整时取0，公告源未覆盖时保留缺失。
# 假设/待确认：不设置行业、指数成分或固定公司名单筛选；所有具备所需数据的股票按同一规则逐日计算。

import pandas as pd


def compute_MajorContractOrderIntensity(df):
    """
    计算重大合同/中标/订单公告强度因子。

    公式：
        safe_divide(
            sum(MAJOR_CONTRACT_ORDER_ANNOUNCEMENT_COUNT, 60),
            PREV_CLOSE_MARKET_CAP
        )

    变量口径：
    - MAJOR_CONTRACT_ORDER_ANNOUNCEMENT_COUNT：个股在每个 A 股交易日生效的
      经公告标题关键词识别的重大合同/中标/订单公告条数。公告按公告日期的
      次一 A 股交易日生效；无合格公告且源覆盖时取 0。
    - PREV_CLOSE_MARKET_CAP：观察日前一交易日收盘总市值（人民币元）。
    - SUM 按股票分组，窗口为观察日及前 59 个 A 股交易日，min_periods=60。
    - safe_divide：分母缺失或 <=0 返回缺失；分子缺失返回缺失。

    识别与剔除均只依据公告标题，不使用摘要叙述文本做版本判定，避免摘要中的
    法律套话导致有效公告被误删。

    返回
    -------
    pandas.DataFrame
        恰好包含 date、instrument、factor 三列，日频，仅输出 2020-01-01 起的
        A 股交易日，每个交易日和证券最多一行。
    """
    required_columns = {
        "AShareCompanyfilings": [
            "s_info_windcode",
            "ann_dt",
            "s_est_flstitle_inst",
            "s_est_flsabstract_inst",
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

    # 检查输入表和必要字段是否齐备
    for table_name, columns in required_columns.items():
        if table_name not in df:
            raise ValueError(f"缺少输入表: {table_name}")
        missing_cols = [c for c in columns if c not in df[table_name].columns]
        if missing_cols:
            raise ValueError(f"输入表 {table_name} 缺少列: {missing_cols}")

    def _parse_date_series(series):
        """将 Wind 日期字段解析为按日归一化的 pandas 日期序列。"""
        if pd.api.types.is_datetime64_any_dtype(series):
            return pd.to_datetime(series, errors="coerce").dt.normalize()

        s = series.astype("string").str.strip()
        s = s.str.replace(r"\.0$", "", regex=True)

        result = pd.Series(pd.NaT, index=series.index, dtype="datetime64[ns]")

        # 优先处理常见的 YYYYMMDD 整数/字符串
        mask8 = s.str.fullmatch(r"\d{8}", na=False)
        if mask8.any():
            result.loc[mask8] = pd.to_datetime(
                s[mask8], format="%Y%m%d", errors="coerce"
            )

        # 其余日期格式使用混合解析
        mask_other = s.notna() & ~mask8
        if mask_other.any():
            result.loc[mask_other] = pd.to_datetime(
                s[mask_other], errors="coerce", format="mixed"
            )

        return result.dt.normalize()

    start_date = pd.Timestamp("2020-01-01")

    # 使用 AShareCalendar.trade_days 建立日频观察序列
    calendar = df["AShareCalendar"].copy()
    calendar["trade_days"] = _parse_date_series(calendar["trade_days"])
    trade_days = calendar["trade_days"].dropna()
    trade_days = trade_days[trade_days >= start_date]
    trade_days = trade_days.drop_duplicates().sort_values()
    trade_days = pd.DatetimeIndex(trade_days)

    if len(trade_days) == 0:
        return pd.DataFrame(columns=["date", "instrument", "factor"])

    # 处理 EOD 市值数据
    eod = df["AShareEODDerivativeIndicator"].copy()
    eod["instrument"] = eod["s_info_windcode"].astype("string")
    eod["date"] = _parse_date_series(eod["trade_dt"])
    eod["s_val_mv"] = pd.to_numeric(eod["s_val_mv"], errors="coerce")

    eod = eod[
        eod["instrument"].notna()
        & eod["date"].notna()
        & (eod["date"] >= start_date)
    ]
    eod = eod[["instrument", "date", "s_val_mv"]].copy()
    eod = eod.drop_duplicates(subset=["instrument", "date"], keep="first")

    if eod.empty:
        return pd.DataFrame(columns=["date", "instrument", "factor"])

    # 每只证券在 EOD 中的覆盖区间。
    # 以具备 EOD 记录的上市可交易股票作为公告源覆盖基础。
    eod_span = (
        eod.groupby("instrument", as_index=False)
        .agg(first_date=("date", "min"), last_date=("date", "max"))
    )
    instruments = eod_span["instrument"].unique()

    # 构造日频面板：交易日 × 证券，保留每只证券 EOD 覆盖区间内的交易日
    panel = pd.MultiIndex.from_product(
        [trade_days, instruments], names=["date", "instrument"]
    ).to_frame(index=False)
    panel["instrument"] = panel["instrument"].astype("string")

    panel = panel.merge(eod_span, on="instrument", how="left")
    panel = panel[
        (panel["date"] >= panel["first_date"])
        & (panel["date"] <= panel["last_date"])
    ].drop(columns=["first_date", "last_date"])

    # 对齐当日收盘总市值；停牌或无记录日为 NaN
    panel = panel.merge(
        eod.rename(columns={"s_val_mv": "market_cap"}),
        on=["instrument", "date"],
        how="left",
    )

    # 处理公告数据
    filings = df["AShareCompanyfilings"].copy()
    filings["instrument"] = filings["s_info_windcode"].astype("string")
    filings["ann_dt"] = _parse_date_series(filings["ann_dt"])

    filings = filings[
        filings["instrument"].notna()
        & filings["ann_dt"].notna()
        & (filings["ann_dt"] >= start_date)
    ].copy()

    # 识别与剔除均仅基于公告标题，避免摘要中的法律套话导致有效公告被误删
    title_text = filings["s_est_flstitle_inst"].fillna("").astype(str)

    include_pattern = r"重大合同|中标|订单|供货合同|采购合同|工程合同|销售合同"
    exclude_pattern = r"框架协议|意向|战略合作|终止|解除"

    mask_include = title_text.str.contains(include_pattern, regex=True, na=False)
    mask_exclude = title_text.str.contains(exclude_pattern, regex=True, na=False)

    qualified = filings.loc[mask_include & ~mask_exclude].copy()

    # 公告日期次一 A 股交易日生效：严格取大于公告日期的第一个交易日
    if qualified.empty:
        event_counts = pd.DataFrame(
            columns=["instrument", "effective_date", "event_count"]
        )
    else:
        unique_ann_dates = (
            qualified["ann_dt"].drop_duplicates().sort_values().reset_index(drop=True)
        )
        positions = trade_days.searchsorted(
            pd.DatetimeIndex(unique_ann_dates), side="right"
        )
        valid_mask = positions < len(trade_days)

        date_mapping = pd.DataFrame(
            {
                "ann_dt": unique_ann_dates[valid_mask].reset_index(drop=True),
                "effective_date": pd.Series(trade_days[positions[valid_mask]]),
            }
        )

        qualified = qualified.merge(date_mapping, on="ann_dt", how="left")
        qualified = qualified[qualified["effective_date"].notna()].copy()

        event_counts = (
            qualified.groupby(["instrument", "effective_date"])
            .size()
            .reset_index(name="event_count")
        )

    # 对齐事件计数：面板覆盖即为公告源覆盖基础，无合格公告时计 0
    panel = panel.merge(
        event_counts,
        left_on=["instrument", "date"],
        right_on=["instrument", "effective_date"],
        how="left",
    )
    panel = panel.drop(columns=["effective_date"], errors="ignore")
    panel["event_count"] = panel["event_count"].fillna(0.0)

    # 按证券、交易日排序后做 60 个 A 股交易日滚动求和
    panel = panel.sort_values(["instrument", "date"]).reset_index(drop=True)
    panel["event_sum_60"] = panel.groupby(
        "instrument", sort=False
    )["event_count"].transform(
        lambda s: s.rolling(window=60, min_periods=60).sum()
    )

    # 前收盘总市值：取同一证券上一 A 股交易日的收盘总市值。
    # 市值缺失或非正时置为缺失；停牌日不向前填充。
    panel["market_cap"] = panel["market_cap"].where(panel["market_cap"] > 0)
    panel["prev_close_market_cap"] = panel.groupby(
        "instrument", sort=False
    )["market_cap"].shift(1)

    # safe_divide：分母缺失或 <=0 返回缺失；分子缺失返回缺失
    panel["factor"] = panel["event_sum_60"] / panel["prev_close_market_cap"]
    panel.loc[
        ~(panel["prev_close_market_cap"] > 0), "factor"
    ] = float("nan")
    panel.loc[panel["event_sum_60"].isna(), "factor"] = float("nan")

    # 非有限值转为缺失
    inf_mask = panel["factor"].isin([float("inf"), float("-inf")])
    panel.loc[inf_mask, "factor"] = float("nan")

    out = panel[["date", "instrument", "factor"]].copy()
    out = out[out["date"] >= start_date]
    out = out.drop_duplicates(subset=["date", "instrument"])
    out = out.sort_values(["date", "instrument"]).reset_index(drop=True)

    return out
