# 逻辑构造；使用配套 Wind SQL 的输出。
# 假设/待确认：黄金/贵金属行业等权日收益率作为美元/实际利率共同冲击的市场隐含代理，依据原文“美元走强、黄金冲高回落、利率敏感资产承压”的日频可观测传导；该代理不是原文直接给出的宏观序列。
# 假设/待确认：滚动beta是个股对黄金冲击历史敏感度的净敞口降维代理，不等同于原文的美元收入占比、浮动利率负债占比或久期；因A股数据目录无法按公告日可靠对齐海外收入分段数据，本轮不使用低频财务敞口字段。
# 假设/待确认：黄金行业等权收益按AShareIndustriesClass中黄金/贵金属行业全部A股成分和AShareEODPrices收盘价计算；行业分类或价格缺失的股票不纳入当日等权平均；有效成分少于2只时该日基准缺失。
# 假设/待确认：滚动beta在最近60个A股交易日上估计，至少40个有效配对观测；黄金行业收益方差为0时beta缺失；不缩尾、不横截面排名。
# 假设/待确认：个股收益率按观察日收盘价相对前一交易日收盘价计算；停牌或价格缺失时缺失，不插值。
# 假设/待确认：2020-01-01前原始记录不读取；基准或滚动窗口不足时保留缺失，不虚构覆盖。
# 假设/待确认：信号为条件敞口：黄金行业收益为负时，高beta股票信号较低并预期相对承压；黄金行业收益为正时横截面排序反向，符合原机制的方向对称性。

import pandas as pd


def compute_USD_Rate_Sensitive_Exposure(df):
    """
    计算 USD_Rate_Sensitive_Exposure 因子。

    因子定义：
        GOLD_INDUSTRY_RETURN * ROLLING_BETA(STOCK_RETURN, GOLD_INDUSTRY_RETURN, 60)

    其中：
        - GOLD_INDUSTRY_RETURN 为 Wind 黄金/贵金属行业全部 A 股成分的等权日收益率；
        - STOCK_RETURN 为个股日收益率，使用观察日收盘价相对前一 A 股交易日收盘价；
        - ROLLING_BETA 使用最近 60 个 A 股交易日、min_periods=40、OLS 斜率
          beta = cov(STOCK_RETURN, GOLD_INDUSTRY_RETURN) / var(GOLD_INDUSTRY_RETURN)；
        - 黄金行业收益方差为 0 或有效配对观测少于 40 时 beta 为缺失；
        - 不插值、不向前填充、不做横截面排名、不缩尾。

    返回：
        恰好包含 date、instrument、factor 三列的日频 DataFrame。
    """
    required_columns = {
        "AShareEODPrices": ["s_info_windcode", "trade_dt", "s_dq_adjclose"],
        "AShareIndustriesClass": [
            "s_info_windcode",
            "wind_ind_code",
            "entry_dt",
            "remove_dt",
            "cur_sign",
        ],
        "AShareIndustriesCode": [
            "industriescode",
            "industriesname",
            "levelnum",
            "used",
        ],
        "AShareCalendar": ["trade_days"],
    }

    # 输入表与字段完整性检查
    for table, cols in required_columns.items():
        if table not in df:
            raise ValueError(f"缺少输入表: {table}")
        missing = [c for c in cols if c not in df[table].columns]
        if missing:
            raise ValueError(f"表 {table} 缺少字段: {missing}")

    def _empty_result():
        return pd.DataFrame(
            {
                "date": pd.Series(dtype="datetime64[ns]"),
                "instrument": pd.Series(dtype="object"),
                "factor": pd.Series(dtype="float64"),
            }
        )

    def _parse_wind_date(series):
        """兼容 Wind 常见 YYYYMMDD、带时间字符串及空值。"""
        s = series.astype(str).str.strip()
        s = s.str.replace(r"\.0$", "", regex=True)
        return pd.to_datetime(s, errors="coerce").dt.normalize()

    def _clean_code(series):
        """清洗行业代码，避免数值型代码尾部 .0 造成关联失败。"""
        return series.astype(str).str.strip().str.replace(r"\.0$", "", regex=True)

    # 建立 2020-01-01 起的 A 股交易日序列
    cal = df["AShareCalendar"][["trade_days"]].copy()
    cal["date"] = _parse_wind_date(cal["trade_days"])
    cal = cal.dropna(subset=["date"])
    cal = cal[cal["date"] >= pd.Timestamp("2020-01-01")]
    cal = cal.drop_duplicates(subset=["date"]).sort_values("date").reset_index(drop=True)
    cal = cal[["date"]].copy()

    if cal.empty:
        return _empty_result()

    cal["prev_date"] = cal["date"].shift(1)
    prev_map = cal.set_index("date")["prev_date"]
    cal_dates = cal["date"]

    # 读取并整理 A 股日行情
    px = df["AShareEODPrices"][["s_info_windcode", "trade_dt", "s_dq_adjclose"]].copy()
    px.columns = ["instrument", "date", "close"]
    px["instrument"] = px["instrument"].astype(str).str.strip()
    px["date"] = _parse_wind_date(px["date"])
    px["close"] = pd.to_numeric(px["close"], errors="coerce")
    px = px.dropna(subset=["instrument", "date"])
    px = px[px["date"] >= pd.Timestamp("2020-01-01")]
    px = px[px["date"].isin(cal_dates)]
    px = (
        px.sort_values(["instrument", "date"])
        .drop_duplicates(subset=["instrument", "date"], keep="last")
        .copy()
    )

    if px.empty:
        return _empty_result()

    # 计算个股日收益率：观察日收盘价 / 前一 A 股交易日收盘价 - 1
    # 若前一交易日无价格、停牌或价格缺失，则收益率为 NaN，不用更早价格替代。
    px["expected_prev_date"] = px["date"].map(prev_map)
    px = px.sort_values(["instrument", "date"])
    px["prev_date_data"] = px.groupby("instrument", sort=False)["date"].shift(1)
    px["prev_close"] = px.groupby("instrument", sort=False)["close"].shift(1)

    ret_mask = (
        px["prev_date_data"].eq(px["expected_prev_date"])
        & px["close"].gt(0)
        & px["prev_close"].gt(0)
    )
    px["stock_return"] = float("nan")
    px.loc[ret_mask, "stock_return"] = (
        px.loc[ret_mask, "close"] / px.loc[ret_mask, "prev_close"] - 1.0
    )

    # 非有限收益转缺失
    sr = px["stock_return"]
    px.loc[sr.notna() & (sr.abs() == float("inf")), "stock_return"] = float("nan")

    px_ret = px[["instrument", "date", "stock_return"]].copy()

    # 识别 Wind 黄金/贵金属行业代码：通过行业名称匹配，不猜测额外行业枚举
    code_df = df["AShareIndustriesCode"][
        ["industriescode", "industriesname", "levelnum", "used"]
    ].copy()
    code_df["industriescode"] = _clean_code(code_df["industriescode"])
    code_df["industriesname"] = code_df["industriesname"].astype(str).str.strip()

    gold_code_mask = code_df["industriesname"].str.contains(
        "黄金|贵金属", regex=True, na=False
    )
    gold_codes = set(
        code_df.loc[gold_code_mask, "industriescode"].dropna().unique()
    )

    # 建立黄金/贵金属行业每日有效成分
    cls = df["AShareIndustriesClass"][
        ["s_info_windcode", "wind_ind_code", "entry_dt", "remove_dt", "cur_sign"]
    ].copy()
    cls["instrument"] = cls["s_info_windcode"].astype(str).str.strip()
    cls["wind_ind_code"] = _clean_code(cls["wind_ind_code"])
    cls["entry_dt"] = _parse_wind_date(cls["entry_dt"])
    cls["remove_dt"] = _parse_wind_date(cls["remove_dt"])

    empty_gold = pd.DataFrame(
        {
            "date": pd.Series(dtype="datetime64[ns]"),
            "gold_return": pd.Series(dtype="float64"),
        }
    )

    if gold_codes:
        gold_cls = cls[cls["wind_ind_code"].isin(gold_codes)].copy()
        gold_cls = gold_cls.dropna(subset=["entry_dt"])

        cal_min = cal_dates.min()
        cal_max = cal_dates.max()
        gold_cls = gold_cls[
            (gold_cls["entry_dt"] <= cal_max)
            & (
                gold_cls["remove_dt"].isna()
                | (gold_cls["remove_dt"] > cal_min)
            )
        ]

        if not gold_cls.empty:
            gm = gold_cls.assign(_key=1).merge(
                cal[["date"]].assign(_key=1), on="_key", how="inner"
            )
            gm = gm[
                (gm["entry_dt"] <= gm["date"])
                & (
                    gm["remove_dt"].isna()
                    | (gm["date"] < gm["remove_dt"])
                )
            ]
            gold_members = gm[["instrument", "date"]].drop_duplicates()
        else:
            gold_members = pd.DataFrame(columns=["instrument", "date"])
    else:
        gold_members = pd.DataFrame(columns=["instrument", "date"])

    # 黄金/贵金属行业等权日收益率：仅纳入当日有效成分且当日收益率非缺失的股票；
    # 有效成分少于 2 只时该日基准缺失。
    if not gold_members.empty:
        member_ret = gold_members.merge(
            px_ret, on=["instrument", "date"], how="inner"
        )
        member_ret = member_ret[member_ret["stock_return"].notna()].copy()

        if not member_ret.empty:
            gold_daily = (
                member_ret.groupby("date")["stock_return"]
                .agg(["count", "mean"])
                .reset_index()
            )
            gold_daily = gold_daily[gold_daily["count"] >= 2][
                ["date", "mean"]
            ].rename(columns={"mean": "gold_return"})
        else:
            gold_daily = empty_gold.copy()
    else:
        gold_daily = empty_gold.copy()

    # 构造证券-交易日面板：按每只股票实际价格覆盖区间，补齐区间内全部 A 股交易日，
    # 使滚动 beta 严格按最近 60 个 A 股交易日计数，而不是按有效收益观测数滚动。
    inst_active = (
        px.groupby("instrument")["date"]
        .agg(first_date="min", last_date="max")
        .reset_index()
    )

    if inst_active.empty:
        return _empty_result()

    panel = inst_active.assign(_key=1).merge(
        cal[["date"]].assign(_key=1), on="_key", how="inner"
    )
    panel = panel[
        (panel["date"] >= panel["first_date"])
        & (panel["date"] <= panel["last_date"])
    ][["instrument", "date"]].drop_duplicates()

    if panel.empty:
        return _empty_result()

    panel = panel.sort_values(["instrument", "date"]).reset_index(drop=True)
    panel = panel.merge(px_ret, on=["instrument", "date"], how="left")
    panel = panel.merge(gold_daily, on="date", how="left")
    panel = panel.sort_values(["instrument", "date"]).reset_index(drop=True)

    # 滚动 beta：窗口 60 个 A 股交易日，min_periods=40，ddof=1。
    # 仅有股票收益与黄金行业收益同时非缺失的交易日进入配对计算。
    panel["_valid_pair"] = (
        panel["gold_return"].notna() & panel["stock_return"].notna()
    )
    panel["_x"] = panel["gold_return"].where(panel["_valid_pair"])
    panel["_y"] = panel["stock_return"].where(panel["_valid_pair"])
    panel["_xy"] = panel["_x"] * panel["_y"]
    panel["_x2"] = panel["_x"] * panel["_x"]

    grp = panel.groupby("instrument", sort=False)

    def _rolling_mean(col):
        s = grp[col].rolling(window=60, min_periods=40).mean()
        return s.reset_index(level=0, drop=True).sort_index()

    def _rolling_count(col):
        s = grp[col].rolling(window=60, min_periods=40).count()
        return s.reset_index(level=0, drop=True).sort_index()

    panel["_mean_x"] = _rolling_mean("_x")
    panel["_mean_y"] = _rolling_mean("_y")
    panel["_mean_xy"] = _rolling_mean("_xy")
    panel["_mean_x2"] = _rolling_mean("_x2")
    panel["_count"] = _rolling_count("_x")

    # beta = [E(xy)-E(x)E(y)] / [E(x^2)-E(x)^2]
    # 样本协方差与样本方差同用 ddof=1，比值中 ddof 抵消。
    denom = panel["_mean_x2"] - panel["_mean_x"] * panel["_mean_x"]
    numer = panel["_mean_xy"] - panel["_mean_x"] * panel["_mean_y"]

    beta = numer / denom
    invalid = (
        denom.isna()
        | (denom <= 0)
        | panel["_count"].isna()
        | (panel["_count"] < 40)
        | numer.isna()
    )
    beta.loc[invalid] = float("nan")
    beta.loc[beta.notna() & (beta.abs() == float("inf"))] = float("nan")

    panel["beta"] = beta
    panel["factor"] = panel["gold_return"] * panel["beta"]
    panel.loc[
        panel["factor"].notna() & (panel["factor"].abs() == float("inf")),
        "factor",
    ] = float("nan")

    out = panel[["date", "instrument", "factor"]].copy()
    out = out[out["date"] >= pd.Timestamp("2020-01-01")]
    out = out.drop_duplicates(subset=["date", "instrument"], keep="last")
    out = out.sort_values(["date", "instrument"]).reset_index(drop=True)

    return out
