# 逻辑构造；使用配套 Wind SQL 的输出。
# 假设/待确认：原文未提供可直接映射的权益资产配置比例、股票基金配置规模或投资资产合计字段；上一轮映射表明AShareInsuranceIndicator与AShareBalanceSheet无法构造该敞口。改用个股对权益市场的滚动beta作为市场可观测的敞口代理，保留“市场冲击×个股敞口”的核心机制。
# 假设/待确认：以全部A股当日PCT_CHG剔除当前股票后的等权平均作为权益市场冲击代理；原文未指定具体指数，等权全市场收益仅作共同冲击基准，个股差异由beta提供。
# 假设/待确认：beta用60个交易日、min_periods=20、ddof=1、滞后1日估计，避免使用当日收益估计beta造成机械相关；窗口不足不填充。
# 假设/待确认：该beta代理无法区分承保负债、财务杠杆、对冲和会计分类的影响，可能与真实权益资产配置比例偏离；经济解释对持有较大权益资产的金融企业更强，非金融企业beta含经营风险。
# 假设/待确认：不按行业、指数成分或原文推荐个股筛选；对同日具备数据的股票统一计算，缺失或停牌保留缺失。
# 假设/待确认：因子为日频，不依赖低频财务输入；若未来获得直接权益配置披露，应优先替换beta代理。

import pandas as pd


def compute_InsuranceEquityMarketExposure(df):
    """
    计算 InsuranceEquityMarketExposure 因子。

    因子口径：
        1. 每日先按全部有效 A 股 PCT_CHG 计算剔除当前股票自身的等权平均，
           作为当前股票对应的权益市场冲击代理；min_periods=20。
        2. 按股票分组，使用 t-1 至 t-60 共 60 个交易日窗口，计算个股 PCT_CHG
           对上述剔除自身市场收益的滚动 beta；lag=1，min_periods=20，ddof=1。
        3. 因子值 = 当日剔除自身的市场等权收益 * 滞后 1 日的个股滚动 beta。
        4. 仅输出 2020-01-01 起的 A 股交易日；缺失、停牌、窗口不足或方差为 0
           时保留 NaN，不填充、不外推。

    参数
    ----------
    df : dict
        键为 Wind 原始表名，值为对应原始记录 DataFrame。必须包含：
        - AShareEODPrices: s_info_windcode, trade_dt, s_dq_pctchange
        - AShareCalendar: trade_days

    返回
    ----------
    pandas.DataFrame
        恰好包含 date、instrument、factor 三列，日频，每个交易日和证券最多一行。
    """
    required_columns = {
        "AShareEODPrices": ["s_info_windcode", "trade_dt", "s_dq_pctchange"],
        "AShareCalendar": ["trade_days"],
    }

    if not isinstance(df, dict):
        raise TypeError("df 必须是字典，键为表名，值为 DataFrame。")

    for table_name, cols in required_columns.items():
        if table_name not in df:
            raise KeyError(f"缺少输入表：{table_name}")
        if not isinstance(df[table_name], pd.DataFrame):
            raise TypeError(f"{table_name} 必须是 pandas DataFrame。")
        missing_cols = [c for c in cols if c not in df[table_name].columns]
        if missing_cols:
            raise ValueError(f"{table_name} 缺少字段：{missing_cols}")

    def _empty_result():
        return pd.DataFrame(
            {
                "date": pd.Series(dtype="datetime64[ns]"),
                "instrument": pd.Series(dtype="object"),
                "factor": pd.Series(dtype="float64"),
            }
        )

    start_date = pd.Timestamp("2020-01-01")

    # 使用独立工作表，避免修改传入原始数据。
    eod = df["AShareEODPrices"].loc[:, required_columns["AShareEODPrices"]].copy()
    calendar = df["AShareCalendar"].loc[:, required_columns["AShareCalendar"]].copy()

    eod["trade_dt"] = pd.to_datetime(eod["trade_dt"], errors="coerce").dt.normalize()
    calendar["trade_days"] = pd.to_datetime(
        calendar["trade_days"], errors="coerce"
    ).dt.normalize()

    eod = eod.dropna(subset=["trade_dt"])
    calendar = calendar.dropna(subset=["trade_days"])

    # 2020-01-01 之前原始记录不读取。
    eod = eod[eod["trade_dt"] >= start_date].copy()
    calendar = calendar[calendar["trade_days"] >= start_date].copy()

    trade_days = pd.Index(
        calendar["trade_days"].drop_duplicates().sort_values().to_list(),
        name="date",
    )

    if trade_days.empty:
        return _empty_result()

    eod = eod.dropna(subset=["s_info_windcode"]).copy()
    eod["instrument"] = eod["s_info_windcode"]
    eod["pct_chg"] = pd.to_numeric(eod["s_dq_pctchange"], errors="coerce")

    # 日行情表正常情况下每个证券、交易日一条记录；如存在重复行，先做确定性排序，
    # 再仅保留一条，避免输出出现同一证券同一交易日多行。
    eod = eod.sort_values(
        ["trade_dt", "instrument", "pct_chg"], na_position="last"
    ).drop_duplicates(subset=["trade_dt", "instrument"], keep="last")

    instruments = pd.Index(
        eod["instrument"].drop_duplicates().sort_values().to_list(),
        name="instrument",
    )

    if instruments.empty:
        return _empty_result()

    # 按交易日历与证券范围建立完整日频观察面板，缺失输入保留 NaN。
    panel = pd.MultiIndex.from_product(
        [trade_days, instruments], names=["date", "instrument"]
    ).to_frame(index=False)

    eod_daily = eod[["trade_dt", "instrument", "pct_chg"]].rename(
        columns={"trade_dt": "date"}
    )
    panel = panel.merge(
        eod_daily, on=["date", "instrument"], how="left", sort=False
    )

    # 计算每日全部有效 PCT_CHG 的总和与数量。
    daily_stats = (
        panel.groupby("date", sort=False)["pct_chg"]
        .agg(valid_sum="sum", valid_count="count")
        .reset_index()
    )
    panel = panel.merge(daily_stats, on="date", how="left", sort=False)

    own_valid = panel["pct_chg"].notna()
    panel["mkt_count_excl"] = panel["valid_count"] - own_valid.astype("int64")
    panel["mkt_sum_excl"] = panel["valid_sum"] - panel["pct_chg"].fillna(0.0)

    # 剔除当前股票自身后的等权市场收益，min_periods=20。
    # 对当日自身 PCT_CHG 缺失的股票，仅在需要构造 beta 配对时使用；
    # 最终因子仍要求当日自身 PCT_CHG 有效，因此停牌或缺失日不会输出非缺失因子。
    count_excl = panel["mkt_count_excl"]
    denom = count_excl.where(count_excl > 0)
    panel["market_shock"] = (panel["mkt_sum_excl"] / denom).where(
        count_excl >= 20, float("nan")
    )

    # 按证券、交易日排序，用于分组滚动计算。
    panel = panel.sort_values(["instrument", "date"]).copy()

    # 滚动 beta 的配对要求：个股收益与剔除自身市场收益同时有效。
    pair_valid = panel["pct_chg"].notna() & panel["market_shock"].notna()
    panel["_pair_valid"] = pair_valid.astype(float)
    panel["_x"] = panel["pct_chg"].where(pair_valid, 0.0)
    panel["_y"] = panel["market_shock"].where(pair_valid, 0.0)
    panel["_xx"] = panel["_x"] * panel["_x"]
    panel["_yy"] = panel["_y"] * panel["_y"]
    panel["_xy"] = panel["_x"] * panel["_y"]

    roll_cols = ["_pair_valid", "_x", "_y", "_xx", "_yy", "_xy"]

    grouped = panel.groupby("instrument", sort=False, group_keys=False)
    rolled = grouped[roll_cols].rolling(window=60, min_periods=1).sum()

    if isinstance(rolled.index, pd.MultiIndex):
        rolled = rolled.reset_index(level=0, drop=True)

    rolled = rolled.rename(
        columns={
            "_pair_valid": "roll_n",
            "_x": "roll_sx",
            "_y": "roll_sy",
            "_xx": "roll_sxx",
            "_yy": "roll_syy",
            "_xy": "roll_sxy",
        }
    )
    panel = panel.join(rolled)

    # t 日使用 t-1 至 t-60 的窗口，因此对已滚动汇总结果再做组内 shift(1)。
    shifted_cols = [
        "roll_n",
        "roll_sx",
        "roll_sy",
        "roll_sxx",
        "roll_syy",
        "roll_sxy",
    ]
    grouped_shift = panel.groupby("instrument", sort=False, group_keys=False)
    shifted = grouped_shift[shifted_cols].shift(1)
    shifted = shifted.rename(
        columns={
            "roll_n": "prev_n",
            "roll_sx": "prev_sx",
            "roll_sy": "prev_sy",
            "roll_sxx": "prev_sxx",
            "roll_syy": "prev_syy",
            "roll_sxy": "prev_sxy",
        }
    )
    panel = panel.join(shifted)

    n = panel["prev_n"]
    sx = panel["prev_sx"]
    sy = panel["prev_sy"]
    sxx = panel["prev_sxx"]
    syy = panel["prev_syy"]
    sxy = panel["prev_sxy"]

    # 样本协方差与市场方差，ddof=1。
    cov_num = sxy - sx * sy / n
    var_num = syy - sy * sy / n

    cov = cov_num / (n - 1.0)
    market_var = var_num / (n - 1.0)

    valid_beta = n.ge(20) & market_var.gt(0)
    beta = cov / market_var
    beta = beta.where(valid_beta, float("nan"))

    panel["beta"] = beta

    # 因子 = 当日剔除自身的市场冲击 * 滞后 1 日滚动 beta。
    factor = panel["market_shock"] * panel["beta"]

    # 当日自身 PCT_CHG 缺失、停牌或无行情时，因子保留 NaN。
    factor = factor.where(panel["pct_chg"].notna(), float("nan"))

    # 非有限值转为 NaN。
    factor = factor.where(
        factor.notna()
        & (factor != float("inf"))
        & (factor != float("-inf")),
        float("nan"),
    )

    panel["factor"] = factor

    out = panel[["date", "instrument", "factor"]].copy()
    out = out.sort_values(["date", "instrument"]).reset_index(drop=True)

    return out
