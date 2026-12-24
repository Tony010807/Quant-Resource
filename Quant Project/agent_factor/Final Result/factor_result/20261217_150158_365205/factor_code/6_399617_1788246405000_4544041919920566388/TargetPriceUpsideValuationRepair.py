# 逻辑构造；使用配套 Wind SQL 的输出。
# 假设/待确认：一致目标价是分析师预期的噪声代理，可能滞后或覆盖不足；用观察日可得版本避免前视偏差。
# 假设/待确认：目标价与收盘价须为同一币种和同股本口径；A股统一按人民币元/股处理。
# 假设/待确认：目标价相对现价的上行空间在相同预测EPS下等价于目标P/E相对当前P/E的比值，因此保留原文估值修复机制。
# 假设/待确认：无一致目标价覆盖、收盘价缺失或非正时该股票当日信号缺失，不进行插值或虚构覆盖。
# 假设/待确认：不使用原文中顺丰的具体目标价、目标P/E或涨幅作为参数。

import pandas as pd


def compute_TargetPriceUpsideValuationRepair(df):
    """
    计算目标价上行空间估值修复因子。

    因子公式：
        factor = CONSENSUS_TARGET_PRICE / CLOSE_PRICE - 1

    其中：
    - CONSENSUS_TARGET_PRICE 为每只股票截至观察日可得的最新一致目标价；
    - CLOSE_PRICE 为观察日收盘价；
    - 目标价按评级/汇总日期向后沿用最近可得快照；
    - 收盘价缺失或非正时因子为 NaN；
    - 目标价缺失时因子为 NaN；
    - 仅输出 2020-01-01 起的 A 股交易日。

    参数
    ----------
    df : dict
        键为 Wind 原始表名，值为对应原始记录的 DataFrame。
        必须包含 AShareEODPrices、AShareStockRatingConsus、AShareCalendar。

    返回
    ----------
    pandas.DataFrame
        恰好包含 date、instrument、factor 三列的日频因子表。
    """
    required_columns = {
        "AShareEODPrices": ["s_info_windcode", "trade_dt", "s_dq_close"],
        "AShareStockRatingConsus": ["s_info_windcode", "rating_dt", "s_est_price"],
        "AShareCalendar": ["trade_days"],
    }

    if not isinstance(df, dict):
        raise TypeError("df 必须是字典，键为 Wind 原始表名。")

    for table, columns in required_columns.items():
        if table not in df:
            raise ValueError(f"缺少原始表：{table}")
        missing_columns = [col for col in columns if col not in df[table].columns]
        if missing_columns:
            raise ValueError(f"原始表 {table} 缺少列：{missing_columns}")

    def _empty_result():
        return pd.DataFrame(columns=["date", "instrument", "factor"])

    # 独立复制输入表，避免修改传入数据。
    prices = df["AShareEODPrices"].loc[:, required_columns["AShareEODPrices"]].copy()
    ratings = df["AShareStockRatingConsus"].loc[:, required_columns["AShareStockRatingConsus"]].copy()
    calendar = df["AShareCalendar"].loc[:, required_columns["AShareCalendar"]].copy()

    # 处理收盘价表：日期、证券代码、收盘价。
    prices["trade_dt"] = pd.to_datetime(prices["trade_dt"], errors="coerce")
    prices = prices.dropna(subset=["trade_dt", "s_info_windcode"]).copy()
    prices["s_info_windcode"] = prices["s_info_windcode"].astype(str)
    prices["s_dq_close"] = pd.to_numeric(prices["s_dq_close"], errors="coerce")
    prices = prices[prices["trade_dt"] >= pd.Timestamp("2020-01-01")].copy()
    prices = prices[prices["s_dq_close"].notna() & (prices["s_dq_close"] > 0)].copy()
    prices["s_dq_close"] = prices["s_dq_close"].where(
        prices["s_dq_close"].notna()
        & (prices["s_dq_close"] != float("inf"))
        & (prices["s_dq_close"] != float("-inf"))
    )
    prices = prices.rename(
        columns={
            "trade_dt": "date",
            "s_info_windcode": "instrument",
            "s_dq_close": "close",
        }
    )
    prices = prices[["date", "instrument", "close"]]
    if not prices.empty:
        # 同一证券同一交易日若存在重复记录，用均值形成确定性的日频收盘价。
        prices = prices.groupby(["date", "instrument"], as_index=False)["close"].mean()

    # 处理一致目标价表：评级/汇总日期、证券代码、目标价。
    ratings["rating_dt"] = pd.to_datetime(ratings["rating_dt"], errors="coerce")
    ratings = ratings.dropna(subset=["rating_dt", "s_info_windcode"]).copy()
    ratings["s_info_windcode"] = ratings["s_info_windcode"].astype(str)
    ratings["s_est_price"] = pd.to_numeric(ratings["s_est_price"], errors="coerce")
    ratings = ratings[ratings["rating_dt"] >= pd.Timestamp("2020-01-01")].copy()
    ratings["s_est_price"] = ratings["s_est_price"].where(
        ratings["s_est_price"].notna()
        & (ratings["s_est_price"] != float("inf"))
        & (ratings["s_est_price"] != float("-inf"))
    )
    ratings = ratings.dropna(subset=["s_est_price"]).copy()
    ratings = ratings.rename(
        columns={
            "rating_dt": "rating_dt",
            "s_info_windcode": "instrument",
            "s_est_price": "target",
        }
    )
    ratings = ratings[["rating_dt", "instrument", "target"]]
    if not ratings.empty:
        # 同一证券同一评级/汇总日期若存在重复快照，用均值形成确定性的目标价。
        ratings = ratings.groupby(["rating_dt", "instrument"], as_index=False)["target"].mean()

    # 使用 AShareCalendar.trade_days 建立 2020-01-01 起的日频观察序列。
    calendar["trade_days"] = pd.to_datetime(calendar["trade_days"], errors="coerce")
    calendar = calendar.dropna(subset=["trade_days"]).copy()
    trade_days = (
        calendar.loc[calendar["trade_days"] >= pd.Timestamp("2020-01-01"), "trade_days"]
        .drop_duplicates()
        .sort_values()
        .reset_index(drop=True)
    )

    if trade_days.empty or prices.empty:
        return _empty_result()

    # 证券范围由 2020-01-01 起存在有效收盘价的 A 股股票确定。
    instruments = (
        prices["instrument"]
        .drop_duplicates()
        .sort_values()
        .reset_index(drop=True)
    )
    if instruments.empty:
        return _empty_result()

    # 构造交易日 × 证券的日频面板，并左连接当日收盘价。
    panel = pd.MultiIndex.from_product(
        [trade_days.tolist(), instruments.tolist()],
        names=["date", "instrument"],
    ).to_frame(index=False)
    panel = panel.merge(prices, on=["date", "instrument"], how="left")
    panel = panel.sort_values(["date", "instrument"], kind="mergesort").reset_index(drop=True)

    # 按观察日向后对齐最近可得的一致目标价。
    if ratings.empty:
        panel["rating_dt"] = pd.NaT
        panel["target"] = float("nan")
    else:
        ratings = ratings.sort_values(
            ["rating_dt", "instrument"], kind="mergesort"
        ).reset_index(drop=True)
        panel = pd.merge_asof(
            panel,
            ratings,
            left_on="date",
            right_on="rating_dt",
            by="instrument",
            direction="backward",
            allow_exact_matches=True,
        )

    # 公式：目标价 / 收盘价 - 1；收盘价缺失或非正时结果为 NaN。
    close_price = panel["close"].where(panel["close"] > 0)
    factor = panel["target"] / close_price - 1.0
    factor = factor.where(
        factor.notna()
        & (factor != float("inf"))
        & (factor != float("-inf"))
    )

    result = panel[["date", "instrument"]].copy()
    result["factor"] = factor
    result = result[result["date"] >= pd.Timestamp("2020-01-01")].copy()
    result = result.sort_values(["date", "instrument"], kind="mergesort").reset_index(drop=True)

    return result[["date", "instrument", "factor"]]
