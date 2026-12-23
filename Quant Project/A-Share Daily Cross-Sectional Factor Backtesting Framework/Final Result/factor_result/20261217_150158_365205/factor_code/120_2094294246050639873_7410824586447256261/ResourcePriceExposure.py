# 逻辑构造；使用配套 Wind SQL 的输出。
# 假设/待确认：原文未提供可直接映射的日频商品价格和分产品收入拆分；用资源行业等权日收益作为资源品价格冲击的市场代理，用滚动beta作为个股资源价格暴露的市场隐含代理。
# 假设/待确认：资源行业基准集合依据原文提到的石化、煤炭、有色、化工，仅用于构造公共基准，不筛选目标股票；目标股票可为任意有足够价格历史的A股。
# 假设/待确认：beta捕捉市场定价的暴露，可能受套保、长协、成本传导、行业分类变化和风格因子影响；若beta不能代表真实收入敞口则失效。
# 假设/待确认：行业分类按观察日可得版本，缺失不参与基准；个股自身行业缺失不影响其beta计算，只要价格历史足够且基准可计算。
# 假设/待确认：WIND_IND_CODE为静态行业分类，仅用于构造公共基准，不构成低频财务依赖；日频价格观测驱动全部信号变化。
# 假设/待确认：2020-01-01前记录不读取，窗口不足保留缺失，不填充；不把缺失当零。
# 假设/待确认：该因子不是纯行业轮动，因为同一行业内不同股票的滚动beta不同，且非资源行业股票也可有不同beta。

import pandas as pd


def compute_ResourcePriceExposure(df):
    """
    计算资源价格暴露因子 ResourcePriceExposure。

    因子定义：
        BETA(个股日收益, 资源行业等权日收益, 60)
        * RETURN_20D(资源行业等权日收益)

    其中：
    - 个股日收益：S_DQ_ADJCLOSE / LAG(S_DQ_ADJCLOSE, 1) - 1；
    - 资源行业等权日收益：每个交易日对 WIND_IND_CODE 属于
      石油石化、煤炭、有色金属、基础化工且当日日收益有效的全部 A 股取等权平均，
      有效样本数不足 5 只时保留缺失；
    - BETA：滚动 60 个交易日，协方差 / 方差，ddof=1，min_periods=40；
    - RETURN_20D：当前值 / LAG(当前值, 20) - 1，min_periods=21。

    输出为从 2020-01-01 起的 A 股交易日日频数据，每行包含
    date、instrument、factor 三列。
    """
    required_columns = {
        "AShareEODPrices": [
            "s_info_windcode",
            "trade_dt",
            "s_dq_adjclose",
            "s_dq_tradestatus",
        ],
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
        ],
        "AShareCalendar": [
            "trade_days",
        ],
    }

    for table_name, cols in required_columns.items():
        if table_name not in df:
            raise ValueError(f"缺少输入表：{table_name}")
        missing_cols = [col for col in cols if col not in df[table_name].columns]
        if missing_cols:
            raise ValueError(f"输入表 {table_name} 缺少列：{missing_cols}")

    def _parse_dates(series):
        """将 Wind 常见日期格式统一转换为规范化的日期时间。"""
        s = series.astype(str).str.strip()
        s = s.str.replace(r"\.0$", "", regex=True)
        return pd.to_datetime(s, errors="coerce").dt.normalize()

    def _to_str_key(series):
        """将证券代码、行业代码等统一为去空格字符串，保留空值为缺失。"""
        s = series.astype(str).str.strip()
        s = s.str.replace(r"\.0$", "", regex=True)
        s = s.mask(s.isin(["nan", "None", ""]))
        return s

    empty_result = pd.DataFrame(columns=["date", "instrument", "factor"])

    # 交易日历：仅建立 2020-01-01 起的观察序列。
    calendar = df["AShareCalendar"][required_columns["AShareCalendar"]].copy()
    calendar["trade_days"] = _parse_dates(calendar["trade_days"])
    calendar = calendar.dropna(subset=["trade_days"]).drop_duplicates()
    start_date = pd.Timestamp("2020-01-01")
    calendar = calendar.loc[
        calendar["trade_days"] >= start_date, ["trade_days"]
    ].sort_values("trade_days")
    if calendar.empty:
        return empty_result

    # 个股日行情：2020-01-01 前记录不读取。
    prices = df["AShareEODPrices"][required_columns["AShareEODPrices"]].copy()
    prices["s_info_windcode"] = _to_str_key(prices["s_info_windcode"])
    prices["trade_dt"] = _parse_dates(prices["trade_dt"])
    prices["s_dq_adjclose"] = pd.to_numeric(
        prices["s_dq_adjclose"], errors="coerce"
    )
    prices = prices.dropna(subset=["trade_dt", "s_info_windcode"])
    prices = prices.loc[prices["trade_dt"] >= start_date].copy()
    prices = prices.loc[prices["s_info_windcode"].notna()].copy()
    prices["s_dq_adjclose"] = prices["s_dq_adjclose"].where(
        prices["s_dq_adjclose"].notna()
        & (prices["s_dq_adjclose"] != float("inf"))
        & (prices["s_dq_adjclose"] != float("-inf"))
    )
    if prices.empty:
        return empty_result

    max_price_date = prices["trade_dt"].max()
    obs_dates = calendar.loc[
        calendar["trade_days"] <= max_price_date, ["trade_days"]
    ].rename(columns={"trade_days": "date"})
    obs_dates = obs_dates.sort_values("date").reset_index(drop=True)
    if obs_dates.empty:
        return empty_result

    # 每只证券在 2020-01-01 之后的首末有效行情日期，用于确定观察区间。
    instrument_range = (
        prices.groupby("s_info_windcode", sort=True)["trade_dt"]
        .agg(first_date="min", last_date="max")
        .reset_index()
        .rename(columns={"s_info_windcode": "instrument"})
    )

    # 构造证券 × 交易日面板；未上市前和退市后不生成行，停牌等中间缺失保留为 NaN。
    panel = obs_dates.merge(
        instrument_range[["instrument"]], how="cross"
    )
    panel = panel.merge(instrument_range, on="instrument", how="left", sort=False)
    panel = panel.loc[
        (panel["date"] >= panel["first_date"])
        & (panel["date"] <= panel["last_date"]),
        ["date", "instrument"],
    ].copy()
    panel = panel.sort_values(["date", "instrument"]).reset_index(drop=True)

    # 合并复权收盘价。
    price_use = prices[
        ["s_info_windcode", "trade_dt", "s_dq_adjclose"]
    ].rename(columns={"s_info_windcode": "instrument", "trade_dt": "date"})
    if price_use.duplicated(["date", "instrument"]).any():
        raise ValueError("AShareEODPrices 在同一证券和交易日存在重复记录")
    panel = panel.merge(price_use, on=["date", "instrument"], how="left", sort=False)

    # 个股日收益 RETURN_1D：按证券分组、按交易日排序。
    panel = panel.sort_values(["instrument", "date"]).reset_index(drop=True)
    panel["prev_adjclose"] = panel.groupby(
        "instrument", sort=False
    )["s_dq_adjclose"].shift(1)

    ret_1d = panel["s_dq_adjclose"] / panel["prev_adjclose"] - 1.0
    invalid_ret = (
        panel["s_dq_adjclose"].isna()
        | panel["prev_adjclose"].isna()
        | (panel["s_dq_adjclose"] <= 0)
        | (panel["prev_adjclose"] <= 0)
    )
    ret_1d = ret_1d.mask(invalid_ret)
    ret_1d = ret_1d.where(
        ret_1d.notna()
        & (ret_1d != float("inf"))
        & (ret_1d != float("-inf"))
    )
    panel["ret_1d"] = ret_1d

    # 行业分类：按观察日对齐当时可得的行业版本。
    industries = df["AShareIndustriesClass"][
        required_columns["AShareIndustriesClass"]
    ].copy()
    industries["s_info_windcode"] = _to_str_key(industries["s_info_windcode"])
    industries["wind_ind_code"] = _to_str_key(industries["wind_ind_code"])
    industries["entry_dt"] = _parse_dates(industries["entry_dt"])
    industries["remove_dt"] = _parse_dates(industries["remove_dt"])
    industries = industries.dropna(subset=["s_info_windcode", "entry_dt"]).copy()
    industries = industries.rename(columns={"s_info_windcode": "instrument"})

    panel_for_industry = panel.sort_values(["date", "instrument"]).reset_index(
        drop=True
    )
    industries_sorted = industries.sort_values(
        ["entry_dt", "instrument"]
    ).reset_index(drop=True)

    panel_for_industry = pd.merge_asof(
        panel_for_industry,
        industries_sorted[
            ["entry_dt", "instrument", "wind_ind_code", "remove_dt"]
        ],
        left_on="date",
        right_on="entry_dt",
        by="instrument",
        direction="backward",
    )

    invalid_industry = (
        panel_for_industry["remove_dt"].notna()
        & (panel_for_industry["date"] > panel_for_industry["remove_dt"])
    )
    panel_for_industry["wind_ind_code"] = panel_for_industry[
        "wind_ind_code"
    ].mask(invalid_industry, pd.NA)
    panel = panel_for_industry

    # 识别资源行业代码：仅用于构造公共基准，不筛选目标股票。
    industry_codes = df["AShareIndustriesCode"][
        required_columns["AShareIndustriesCode"]
    ].copy()
    industry_codes["industriescode"] = _to_str_key(
        industry_codes["industriescode"]
    )
    industry_codes["industriesname"] = (
        industry_codes["industriesname"].astype(str).str.strip()
    )

    resource_industry_names = ["石油石化", "煤炭", "有色金属", "基础化工"]
    resource_codes = (
        industry_codes.loc[
            industry_codes["industriesname"].isin(resource_industry_names),
            "industriescode",
        ]
        .dropna()
        .unique()
    )
    panel["is_resource"] = panel["wind_ind_code"].isin(resource_codes)

    # 资源行业等权日收益：每个交易日对资源行业且日收益有效的全部 A 股取等权平均。
    resource_returns = panel.loc[
        panel["is_resource"] & panel["ret_1d"].notna(), ["date", "ret_1d"]
    ].copy()

    if resource_returns.empty:
        market = obs_dates[["date"]].copy()
        market["mkt_ret"] = float("nan")
    else:
        market_agg = (
            resource_returns.groupby("date", sort=True)["ret_1d"]
            .agg(mean="mean", count="count")
            .reset_index()
        )
        market_agg["mkt_ret"] = market_agg["mean"].where(
            market_agg["count"] >= 5
        )
        market = obs_dates[["date"]].merge(
            market_agg[["date", "mkt_ret"]], on="date", how="left", sort=False
        )

    market["mkt_ret"] = market["mkt_ret"].where(
        market["mkt_ret"].notna()
        & (market["mkt_ret"] != float("inf"))
        & (market["mkt_ret"] != float("-inf"))
    )

    # 资源行业收益的 20 日动量：RETURN_20D(RESOURCE_SECTOR_RETURN)。
    market_mom = market.sort_values("date").reset_index(drop=True).copy()
    mkt_ret_series = market_mom["mkt_ret"]
    valid_count_21 = (
        mkt_ret_series.notna()
        .astype(float)
        .rolling(21, min_periods=21)
        .sum()
    )
    lag20 = mkt_ret_series.shift(20)
    mkt_mom_20 = mkt_ret_series / lag20 - 1.0
    mkt_mom_20 = mkt_mom_20.where(
        (valid_count_21 >= 21)
        & mkt_ret_series.notna()
        & lag20.notna()
    )
    mkt_mom_20 = mkt_mom_20.where(
        mkt_mom_20.notna()
        & (mkt_mom_20 != float("inf"))
        & (mkt_mom_20 != float("-inf"))
    )
    market_mom["mkt_mom_20"] = mkt_mom_20

    panel = panel.merge(
        market_mom[["date", "mkt_ret", "mkt_mom_20"]],
        on="date",
        how="left",
        sort=False,
    )

    # 滚动 60 日 BETA，min_periods=40，ddof=1。
    panel = panel.sort_values(["instrument", "date"]).reset_index(drop=True)

    x = panel["ret_1d"]
    y = panel["mkt_ret"]
    valid_pair = x.notna() & y.notna()
    x_valid = x.where(valid_pair)
    y_valid = y.where(valid_pair)

    panel["_valid"] = valid_pair.astype(float)
    panel["_x"] = x_valid
    panel["_y"] = y_valid
    panel["_xy"] = x_valid * y_valid
    panel["_y2"] = y_valid * y_valid

    rolling_sums = (
        panel.groupby("instrument", sort=False)[
            ["_valid", "_x", "_y", "_xy", "_y2"]
        ]
        .rolling(60, min_periods=40)
        .sum()
    )
    rolling_sums = rolling_sums.reset_index(level=0, drop=True).sort_index()

    n_obs = rolling_sums["_valid"]
    sum_x = rolling_sums["_x"]
    sum_y = rolling_sums["_y"]
    sum_xy = rolling_sums["_xy"]
    sum_y2 = rolling_sums["_y2"]

    numerator = sum_xy - sum_x * sum_y / n_obs
    denominator = sum_y2 - sum_y * sum_y / n_obs
    beta_60 = numerator / denominator

    beta_60 = beta_60.where((n_obs >= 40) & (denominator > 0))
    beta_60 = beta_60.where(
        beta_60.notna()
        & (beta_60 != float("inf"))
        & (beta_60 != float("-inf"))
    )
    panel["beta_60"] = beta_60

    # 因子 = 个股滚动 beta × 资源行业 20 日动量。
    panel["factor"] = panel["beta_60"] * panel["mkt_mom_20"]
    panel["factor"] = panel["factor"].where(
        panel["factor"].notna()
        & (panel["factor"] != float("inf"))
        & (panel["factor"] != float("-inf"))
    )

    result = (
        panel[["date", "instrument", "factor"]]
        .sort_values(["date", "instrument"])
        .reset_index(drop=True)
    )
    return result
