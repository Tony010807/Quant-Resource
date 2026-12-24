# 逻辑构造；使用配套 Wind SQL 的输出。
# 假设/待确认：原文仅讨论两片罐与宝钢包装案例，本因子将其推广为铝密集型下游制造商的统一口径；保留铝为主要成本项、售价按合同或招标周期黏着、成本变动与售价重置存在时间差等必要条件。
# 假设/待确认：由于Wind摘要未提供可核验的日频铝价、调价重置价、铝成本占收入比重和套保比例，本重构以A股铝冶炼/铝加工等权组合日收盘点位作为铝成本侧共同冲击代理；该代理可能混入需求、市场风险和其他行业冲击，属于可观测的简化研究约定。
# 假设/待确认：滚动负向敏感度被解释为铝成本渠道暴露与价格传导滞后的净结果；若公司套保充分、定价权强或铝成本占比很低，其负向敏感度可能较低甚至为正，MAX(0,-β)会将其暴露截断为0，可能低估或漏掉部分适用公司。
# 假设/待确认：60个交易日铝成本代理涨跌幅用于近似原文所述季度或招标周期的成本变动窗口，并非公司实际合同重置日；公司实际调价时点与频率不可得时不作虚构，仅以统一窗口构造可比信号。
# 假设/待确认：不直接使用营业成本/营业收入作为成本强度尺度，以避免依赖此前SQL预检失败或不可核验的财务表字段；成本暴露的幅度由个股收益对铝成本代理的滚动β承担。
# 假设/待确认：AL_PROXY_CLOSE仅用于构造公共基准，不用于筛选目标股票池；行业分类变更或成分缺失时基准可能缺失，不插值、不用固定代码或案例值替代。
# 假设/待确认：STOCK_CLOSE采用复权序列以降低拆股送转和分红造成的伪收益；若供应商复权因子缺失，该股票对应日期保留缺失。
# 假设/待确认：该因子是成本传导滞后和价格黏性的日频代理，不是直接单罐利润或毛利率预测；预期方向依赖市场对成本冲击与售价重置时差的定价不充分，原文未提供回测证据。

import pandas as pd


def compute_AluminumCostStickyPriceMargin(df):
    """
    计算 AluminumCostStickyPriceMargin 日频因子。

    公式：
        MAX(0, -ROLLING_BETA(PCT_CHANGE(STOCK_CLOSE, 1),
                             PCT_CHANGE(AL_PROXY_CLOSE, 1), 120))
        * (-PCT_CHANGE(AL_PROXY_CLOSE, 60))

    其中：
    - STOCK_CLOSE 为个股复权收盘价；
    - AL_PROXY_CLOSE 为按观察日已生效申万行业分类中铝相关行业股票
      复权收盘价等权平均构造的公共铝成本代理；
    - 滚动 beta 使用截至观察日 120 个交易日窗口，至少 60 个配对有效日收益，
      样本协方差和样本方差均按 ddof=1 计算；
    - 行业仅用于构造公共基准，不用于筛选目标股票池。

    返回列：date、instrument、factor。
    """

    # 显式声明并校验所需原始表及字段，保持传入 df 不变。
    required_columns = {
        "AShareEODPrices": ["s_info_windcode", "trade_dt", "s_dq_adjclose"],
        "AShareSWIndustriesClass": ["s_info_windcode", "sw_ind_code", "entry_dt", "remove_dt"],
        "AShareIndustriesCode": ["industriescode", "industriesname", "levelnum", "used"],
        "AShareCalendar": ["trade_days"],
    }

    if not isinstance(df, dict):
        raise ValueError("输入 df 必须为字典，键为原始表名。")

    for table, cols in required_columns.items():
        if table not in df:
            raise ValueError(f"缺少原始表：{table}")
        if not isinstance(df[table], pd.DataFrame):
            raise ValueError(f"原始表 {table} 必须为 DataFrame。")
        missing_cols = [c for c in cols if c not in df[table].columns]
        if missing_cols:
            raise ValueError(f"原始表 {table} 缺少字段：{missing_cols}")

    nan = float("nan")
    inf = float("inf")
    start_date = pd.Timestamp("2020-01-01")
    empty_result = pd.DataFrame(columns=["date", "instrument", "factor"])

    # ------------------------------------------------------------------
    # 1. 交易日历：仅使用 2020-01-01 起的 A 股交易日。
    # ------------------------------------------------------------------
    cal = df["AShareCalendar"][["trade_days"]].copy()
    cal["trade_days"] = pd.to_datetime(cal["trade_days"], errors="coerce")
    cal = cal.dropna(subset=["trade_days"]).drop_duplicates()
    cal = cal[cal["trade_days"] >= start_date]
    trading_days = (
        cal.rename(columns={"trade_days": "date"})
        .sort_values("date")
        .drop_duplicates(subset=["date"])
        .reset_index(drop=True)
    )

    if trading_days.empty:
        return empty_result

    min_trade_date = trading_days["date"].min()
    max_trade_date = trading_days["date"].max()

    # ------------------------------------------------------------------
    # 2. 个股复权收盘价：仅保留 2020-01-01 起的交易日观测。
    # ------------------------------------------------------------------
    prices = df["AShareEODPrices"][
        ["s_info_windcode", "trade_dt", "s_dq_adjclose"]
    ].copy()

    prices["date"] = pd.to_datetime(prices["trade_dt"], errors="coerce")
    prices["instrument"] = prices["s_info_windcode"].astype("string")
    prices["close_adj"] = pd.to_numeric(prices["s_dq_adjclose"], errors="coerce")

    prices = prices.dropna(subset=["date", "instrument"])
    prices = prices[prices["date"] >= start_date]
    prices = prices[prices["date"].isin(trading_days["date"])]

    # 每证券每日最多一条记录；排序后去重，避免依赖查询返回顺序。
    prices = (
        prices.sort_values(["date", "instrument"])
        .drop_duplicates(subset=["date", "instrument"], keep="first")
        .reset_index(drop=True)
    )

    # 后续窗口仅基于有有效复权收盘价的证券观测构建。
    prices_obs = prices.dropna(subset=["close_adj"]).copy()
    if prices_obs.empty:
        return empty_result

    # ------------------------------------------------------------------
    # 3. 识别铝冶炼/铝加工相关申万行业代码。
    #    只按输入行业名称中是否含“铝”识别，不猜测枚举值、不硬编码行业代码。
    # ------------------------------------------------------------------
    industries = df["AShareIndustriesCode"][
        ["industriescode", "industriesname", "levelnum", "used"]
    ].copy()
    industries["industriescode"] = industries["industriescode"].astype("string")
    industries["industriesname"] = industries["industriesname"].astype("string")

    alum_name_mask = industries["industriesname"].str.contains("铝", na=False)
    alum_codes = set(
        industries.loc[alum_name_mask, "industriescode"].dropna().astype(str).tolist()
    )

    # ------------------------------------------------------------------
    # 4. 行业分类历史区间：用于判断观察日某股票是否处于铝相关行业。
    #    保留 entry_dt <= 观察日且 remove_dt 为空或晚于观察日的区间。
    # ------------------------------------------------------------------
    sw_class = df["AShareSWIndustriesClass"][
        ["s_info_windcode", "sw_ind_code", "entry_dt", "remove_dt"]
    ].copy()

    sw_class["instrument"] = sw_class["s_info_windcode"].astype("string")
    sw_class["sw_ind_code"] = sw_class["sw_ind_code"].astype("string")
    sw_class["entry_dt"] = pd.to_datetime(sw_class["entry_dt"], errors="coerce")
    sw_class["remove_dt"] = pd.to_datetime(sw_class["remove_dt"], errors="coerce")

    sw_class = sw_class.dropna(subset=["instrument", "entry_dt"])
    sw_class = sw_class[
        (sw_class["entry_dt"] <= max_trade_date)
        & (
            sw_class["remove_dt"].isna()
            | (sw_class["remove_dt"] > min_trade_date)
        )
    ].copy()

    alum_class = sw_class.loc[
        sw_class["sw_ind_code"].isin(alum_codes),
        ["instrument", "entry_dt", "remove_dt", "sw_ind_code"],
    ].copy()

    # 仅用当日有有效正价格的铝行业股票构造公共基准。
    proxy_obs = prices_obs.loc[
        prices_obs["close_adj"].notna() & (prices_obs["close_adj"] > 0),
        ["date", "instrument", "close_adj"],
    ].copy()

    if not alum_class.empty and not proxy_obs.empty:
        # 行业区间与个股日观测按证券关联，再判断观察日是否落在区间内。
        alum_obs_pairs = proxy_obs.merge(
            alum_class, on="instrument", how="inner"
        )
        active_mask = (
            (alum_obs_pairs["entry_dt"] <= alum_obs_pairs["date"])
            & (
                alum_obs_pairs["remove_dt"].isna()
                | (alum_obs_pairs["date"] < alum_obs_pairs["remove_dt"])
            )
        )
        alum_obs = alum_obs_pairs.loc[
            active_mask, ["date", "instrument", "close_adj"]
        ].drop_duplicates(subset=["date", "instrument"])
    else:
        alum_obs = pd.DataFrame(
            {
                "date": pd.Series(dtype="datetime64[ns]"),
                "instrument": pd.Series(dtype="string"),
                "close_adj": pd.Series(dtype="float64"),
            }
        )

    if not alum_obs.empty:
        proxy_mean = (
            alum_obs.groupby("date", as_index=False)["close_adj"]
            .mean()
            .rename(columns={"close_adj": "al_proxy_close"})
        )
    else:
        proxy_mean = pd.DataFrame(
            {
                "date": pd.Series(dtype="datetime64[ns]"),
                "al_proxy_close": pd.Series(dtype="float64"),
            }
        )

    # 公共铝成本代理序列：每个交易日保留一行，若当日无有效成分或价格则为 NaN。
    proxy_df = trading_days.merge(proxy_mean, on="date", how="left")
    proxy_df = proxy_df.sort_values("date").reset_index(drop=True)

    # PCT_CHANGE(AL_PROXY_CLOSE, 1) 与 PCT_CHANGE(AL_PROXY_CLOSE, 60)。
    proxy_df["proxy_ret"] = (
        proxy_df["al_proxy_close"] / proxy_df["al_proxy_close"].shift(1) - 1.0
    )
    proxy_df["proxy_ret60"] = (
        proxy_df["al_proxy_close"] / proxy_df["al_proxy_close"].shift(60) - 1.0
    )
    proxy_df[["proxy_ret", "proxy_ret60"]] = proxy_df[
        ["proxy_ret", "proxy_ret60"]
    ].replace([inf, -inf], nan)

    # ------------------------------------------------------------------
    # 5. 构建每只股票在其首末有效价格之间每个交易日的面板。
    #    中间缺失交易日保留空价格，不插值；用于严格按交易日推进滚动窗口。
    # ------------------------------------------------------------------
    price_first_last = (
        prices_obs.groupby("instrument", as_index=False)["date"]
        .agg(first="min", last="max")
        .reset_index(drop=True)
    )

    panel = trading_days.merge(price_first_last, how="cross")
    panel = panel[
        (panel["date"] >= panel["first"]) & (panel["date"] <= panel["last"])
    ].copy()
    panel = panel.drop(columns=["first", "last"])

    panel = panel.merge(
        prices_obs[["date", "instrument", "close_adj"]],
        on=["date", "instrument"],
        how="left",
    )
    panel = panel.merge(
        proxy_df[["date", "proxy_ret", "proxy_ret60"]],
        on="date",
        how="left",
    )
    panel = panel.sort_values(["instrument", "date"]).reset_index(drop=True)

    # 个股日简单收益：按证券分组、按交易日排序后取前一日价格。
    panel["stock_prev"] = panel.groupby("instrument", sort=False)["close_adj"].shift(1)
    panel["stock_ret"] = panel["close_adj"] / panel["stock_prev"] - 1.0
    panel["stock_ret"] = panel["stock_ret"].replace([inf, -inf], nan)

    # ------------------------------------------------------------------
    # 6. 滚动 beta：在截至观察日的 120 个交易日窗口内，
    #    至少 60 个配对有效日收益，cov(stock_ret, proxy_ret) / var(proxy_ret)。
    #    使用滚动和向量化实现，按证券独立计算。
    # ------------------------------------------------------------------
    valid_pair = panel["stock_ret"].notna() & panel["proxy_ret"].notna()

    x_stock = panel["stock_ret"].where(valid_pair, nan)
    y_proxy = panel["proxy_ret"].where(valid_pair, nan)

    def _group_rolling_sum(series, window=120):
        """按 panel 中证券分组，对序列做 120 行滚动求和，并恢复原索引顺序。"""
        return (
            series.groupby(panel["instrument"], sort=False)
            .rolling(window=window, min_periods=1)
            .sum()
            .reset_index(level=0, drop=True)
            .sort_index()
        )

    pair_count = _group_rolling_sum(valid_pair.astype("float64"))
    sum_x = _group_rolling_sum(x_stock)
    sum_y = _group_rolling_sum(y_proxy)
    sum_xy = _group_rolling_sum(x_stock * y_proxy)
    sum_y2 = _group_rolling_sum(y_proxy * y_proxy)

    # 样本协方差与样本方差，ddof=1。
    cov_xy = (sum_xy - sum_x * sum_y / pair_count) / (pair_count - 1.0)
    var_y = (sum_y2 - sum_y * sum_y / pair_count) / (pair_count - 1.0)

    rolling_beta = cov_xy / var_y
    rolling_beta = rolling_beta.where(
        (pair_count >= 60.0) & (var_y > 0.0), nan
    )
    rolling_beta = rolling_beta.replace([inf, -inf], nan)

    # MAX(0, -beta)：只保留历史收益对铝成本代理呈负向敏感的成本渠道暴露。
    negative_exposure = (-rolling_beta).clip(lower=0.0)

    # 铝成本代理 60 日涨跌幅的负值。
    factor = negative_exposure * (-panel["proxy_ret60"])

    # 因子有效性仅取决于滚动 beta 是否可计算以及 proxy_ret60 是否可用；
    # 不额外要求当日 close_adj 或当日 stock_ret 有效。
    valid_factor = rolling_beta.notna() & panel["proxy_ret60"].notna()
    factor = factor.where(valid_factor, nan)
    factor = factor.replace([inf, -inf], nan)

    panel["factor"] = factor

    # ------------------------------------------------------------------
    # 7. 输出：恰好 date、instrument、factor 三列，日频，每证券每日最多一行。
    # ------------------------------------------------------------------
    out = panel[["date", "instrument", "factor"]].copy()
    out = out[out["date"] >= start_date]
    out = out.drop_duplicates(subset=["date", "instrument"], keep="first")
    out = out.sort_values(["date", "instrument"]).reset_index(drop=True)

    return out
