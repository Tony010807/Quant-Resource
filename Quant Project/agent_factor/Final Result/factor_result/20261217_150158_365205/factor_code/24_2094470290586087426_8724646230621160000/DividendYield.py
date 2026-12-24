# 逻辑构造；使用配套 Wind SQL 的输出。
# 假设/待确认：以最新已公告年度每股现金分红作为未来现金分红的可观测代理，未公告或缺失时因子缺失。
# 假设/待确认：分红率提升和分红承诺不直接进入公式，避免与股息率重复加权；其经济含义通过股息率水平体现。
# 假设/待确认：收盘价与每股分红按同一股本口径；送转等导致口径不一致时由上游按除权调整后对齐。
# 假设/待确认：不将公司、行业或指数成分作为筛选条件。

import pandas as pd


def _empty_result():
    """返回符合因子输出格式的空表。"""
    return pd.DataFrame({
        "date": pd.Series(dtype="datetime64[ns]"),
        "instrument": pd.Series(dtype="object"),
        "factor": pd.Series(dtype="float64"),
    })


def _parse_wind_date(series):
    """解析 Wind 日期列，统一为按日归一化的 pandas Timestamp。

    支持 datetime、YYYYMMDD 数值/字符串、带时间的字符串等常见形式。
    解析失败保留 NaT，不进行填充。
    """
    if len(series) == 0:
        return pd.Series([], index=series.index, dtype="datetime64[ns]")

    if pd.api.types.is_datetime64_any_dtype(series):
        return pd.to_datetime(series, errors="coerce").dt.normalize()

    s = series.astype("string").str.strip()
    # 兼容数值日期被转成 "20201231.0" 的情况。
    s = s.str.replace(r"\.0+$", "", regex=True)
    return pd.to_datetime(s, errors="coerce", format="mixed").dt.normalize()


def compute_DividendYield(df):
    """
    计算股息率因子 DividendYield。

    因子口径：
        CASH_DIVIDEND_PER_SHARE / CLOSE_PRICE

    其中：
    - CLOSE_PRICE：观察日 A 股收盘价；
    - CASH_DIVIDEND_PER_SHARE：观察日已公告的最新年度每股现金分红（税前）。
      按公告日 ann_dt 做 point-in-time 对齐，公告日前不可用；缺失不填充。
      最新年度按 report_period（年度报告期）选择；同一报告期存在多次公告时，
      使用观察日之前最近一次公告的版本。
      按定义不读取 2020-01-01 前的分红公告，期初无符合条件的公告时保持缺失。

    输出为 2020-01-01 起的 A 股交易日日频数据，每个交易日和证券最多一行。
    仅使用传入的 Wind 原始表，不联网、不读写文件。
    """
    required_columns = {
        "AShareDividend": [
            "s_info_windcode",
            "report_period",
            "ann_dt",
            "ex_dt",
            "cash_dvd_per_sh_pre_tax",
            "s_div_progress",
            "is_changed",
        ],
        "AShareEODPrices": [
            "s_info_windcode",
            "trade_dt",
            "s_dq_close",
        ],
        "AShareCalendar": [
            "trade_days",
        ],
    }

    # 检查输入表与字段是否齐备。
    for table, cols in required_columns.items():
        if table not in df:
            raise ValueError(f"缺少输入表: {table}")
        missing = [c for c in cols if c not in df[table].columns]
        if missing:
            raise ValueError(f"输入表 {table} 缺少字段: {missing}")

    start_date = pd.Timestamp("2020-01-01")

    # 1. 交易日历：建立 2020-01-01 起的日频观察日期序列。
    cal = df["AShareCalendar"][required_columns["AShareCalendar"]].copy()
    cal["trade_days"] = _parse_wind_date(cal["trade_days"])
    cal = cal.dropna(subset=["trade_days"])
    obs_dates = cal["trade_days"].drop_duplicates()
    obs_dates = obs_dates[obs_dates >= start_date].sort_values().reset_index(drop=True)

    if obs_dates.empty:
        return _empty_result()

    # 2. 日频收盘价：以 A 股行情表中实际存在的股票-交易日为观察基础。
    price = df["AShareEODPrices"][required_columns["AShareEODPrices"]].copy()
    price["trade_dt"] = _parse_wind_date(price["trade_dt"])
    price["s_dq_close"] = pd.to_numeric(price["s_dq_close"], errors="coerce")
    price = price.dropna(subset=["trade_dt", "s_info_windcode"]).copy()
    price["s_info_windcode"] = price["s_info_windcode"].astype("string")
    price = price[price["trade_dt"].isin(obs_dates)]
    price = price.rename(columns={
        "trade_dt": "date",
        "s_info_windcode": "instrument",
        "s_dq_close": "close_price",
    })
    price = price[price["date"] >= start_date].copy()

    if price.empty:
        return _empty_result()

    # 同一证券同一交易日若出现重复行情，保留唯一值；若重复且值冲突，按缺失处理。
    if price.duplicated(["date", "instrument"]).any():
        price = (
            price.groupby(["date", "instrument"], as_index=False, dropna=False)
            .agg(
                close_price=("close_price", "first"),
                _nunique=("close_price", lambda x: x.nunique(dropna=False)),
            )
        )
        price.loc[price["_nunique"] > 1, "close_price"] = float("nan")
        price = price[["date", "instrument", "close_price"]]
    else:
        price = price[["date", "instrument", "close_price"]]

    price = price.sort_values(["date", "instrument"], kind="mergesort").reset_index(drop=True)
    max_obs_date = price["date"].max()

    # 3. 分红数据：仅使用年度报告期，按公告日构造截至各公告日的最新年度分红状态。
    div = df["AShareDividend"][required_columns["AShareDividend"]].copy()
    div["ann_dt"] = _parse_wind_date(div["ann_dt"])
    div["report_period"] = _parse_wind_date(div["report_period"])
    div["cash_dvd"] = pd.to_numeric(div["cash_dvd_per_sh_pre_tax"], errors="coerce")
    div = div.dropna(subset=["s_info_windcode", "ann_dt", "report_period"]).copy()
    div["s_info_windcode"] = div["s_info_windcode"].astype("string")

    # 年度报告期：仅保留 12 月 31 日报告期，避免把中期或季度分红混入年度口径。
    div = div[
        (div["report_period"].dt.month == 12)
        & (div["report_period"].dt.day == 31)
    ].copy()

    # 按定义不读取 2020-01-01 前的公告；同时未来公告对当前观察日无影响。
    div = div[
        (div["ann_dt"] >= start_date)
        & (div["ann_dt"] <= max_obs_date)
    ].copy()

    if div.empty:
        div_state = pd.DataFrame(columns=[
            "instrument",
            "ann_dt",
            "cash_dividend_per_share",
            "report_period_used",
        ])
    else:
        def _unique_cash(x):
            """同一证券、公告日、报告期内的现金分红若唯一则使用，否则按缺失处理。"""
            vals = x.dropna().unique()
            if len(vals) == 0:
                return float("nan")
            if len(vals) == 1:
                return float(vals[0])
            return float("nan")

        # 先按证券、公告日、报告期聚合，避免重复行依赖输入顺序。
        div_agg = (
            div.groupby(["s_info_windcode", "ann_dt", "report_period"], as_index=False, dropna=False)
            .agg(cash_dvd=("cash_dvd", _unique_cash))
        )

        # 同一公告日若出现多个报告期，取报告期最新的年度记录。
        div_agg = div_agg.sort_values(
            ["s_info_windcode", "ann_dt", "report_period"],
            kind="mergesort",
        )
        div_agg = div_agg.drop_duplicates(
            subset=["s_info_windcode", "ann_dt"],
            keep="last",
        )

        # 逐证券按公告日滚动维护：当前可得的最高年度报告期及其最新公告版本。
        state_records = []
        for inst, g in div_agg.groupby("s_info_windcode", sort=False):
            g = g.sort_values("ann_dt", kind="mergesort")
            best_period = pd.NaT
            best_cash = float("nan")

            for row in g.itertuples(index=False):
                period = row.report_period
                cash = row.cash_dvd

                if pd.isna(best_period) or period > best_period:
                    best_period = period
                    best_cash = cash
                elif period == best_period:
                    # 同一报告期的后续公告视为更新版本。
                    best_cash = cash

                state_records.append((
                    inst,
                    row.ann_dt,
                    best_cash,
                    best_period,
                ))

        div_state = pd.DataFrame(
            state_records,
            columns=[
                "instrument",
                "ann_dt",
                "cash_dividend_per_share",
                "report_period_used",
            ],
        )

    # 4. 将最新已公告年度每股现金分红按公告日对齐到日频价格面板。
    if div_state.empty:
        merged = price.copy()
        merged["cash_dividend_per_share"] = float("nan")
    else:
        div_state = div_state.sort_values(
            ["ann_dt", "instrument"],
            kind="mergesort",
        )
        merged = pd.merge_asof(
            price.sort_values(["date", "instrument"], kind="mergesort"),
            div_state[["instrument", "ann_dt", "cash_dividend_per_share"]],
            left_on="date",
            right_on="ann_dt",
            by="instrument",
            direction="backward",
            allow_exact_matches=True,
        )

    # 5. 计算因子：每股现金分红 / 当日收盘价。
    close_price = pd.to_numeric(merged["close_price"], errors="coerce").astype(float)
    cash_dividend = pd.to_numeric(
        merged["cash_dividend_per_share"], errors="coerce"
    ).astype(float)

    # 分母为零或缺失时结果为 NaN。
    denominator = close_price.mask(close_price == 0)
    factor = cash_dividend / denominator
    factor = factor.replace([float("inf"), float("-inf")], float("nan"))
    factor = factor.astype(float)

    out = merged[["date", "instrument"]].copy()
    out["factor"] = factor
    out = out[out["date"] >= start_date].copy()
    out = out.sort_values(["date", "instrument"], kind="mergesort").reset_index(drop=True)

    return out[["date", "instrument", "factor"]]
