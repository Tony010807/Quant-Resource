# 逻辑构造；使用配套 Wind SQL 的输出。
# 假设/待确认：使用最新一致预期EPS作为盈利增长代理，未单独建模PE和PB的账面价值口径。
# 假设/待确认：一致预期可能滞后或存在分析师覆盖偏差，预测修订和缺失值不进行插值。
# 假设/待确认：缺失EPS_FORWARD或收盘价的股票在当日不参与计算。

import pandas as pd


def compute_ForwardEarningsYield(df):
    """
    计算前瞻盈利收益率 ForwardEarningsYield = EPS_FORWARD / PRICE。

    数据口径：
    - EPS_FORWARD：AShareConsensusData 中按预测日期 est_dt 实际可得的一致预期每股收益。
      同一预测日期若存在多个预测年度，按预测报告期 est_report_dt 的最大值作为最新可得预测年度；
      不猜测 s_est_yeartype 的枚举含义。
    - PRICE：AShareEODPrices 中观察日收盘价 s_dq_close。
    - 观察日：AShareCalendar.trade_days 中 2020-01-01 起的 A 股交易日。

    返回 date、instrument、factor 三列的日频 DataFrame。
    """
    required_columns = {
        "AShareConsensusData": [
            "s_info_windcode",
            "est_dt",
            "est_report_dt",
            "eps_avg",
            "s_est_yeartype",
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

    # 检查输入表与字段是否齐备，不修改传入数据。
    for table, cols in required_columns.items():
        if table not in df:
            raise ValueError(f"缺少输入表：{table}")
        missing_cols = [c for c in cols if c not in df[table].columns]
        if missing_cols:
            raise ValueError(f"输入表 {table} 缺少字段：{missing_cols}")

    empty_result = pd.DataFrame(
        {
            "date": pd.Series(dtype="datetime64[ns]"),
            "instrument": pd.Series(dtype="object"),
            "factor": pd.Series(dtype="float64"),
        }
    )

    start_date = pd.Timestamp("2020-01-01")

    # 1. 交易日历
    calendar = df["AShareCalendar"].copy()
    calendar["trade_days"] = pd.to_datetime(
        calendar["trade_days"], errors="coerce"
    )
    calendar = calendar.dropna(subset=["trade_days"])
    calendar_dates = (
        calendar["trade_days"]
        .drop_duplicates()
        .sort_values()
        .reset_index(drop=True)
    )
    calendar_dates = calendar_dates[calendar_dates >= start_date]
    if calendar_dates.empty:
        return empty_result

    # 2. 日频价格
    prices = df["AShareEODPrices"].copy()
    prices = prices.rename(
        columns={
            "s_info_windcode": "instrument",
            "trade_dt": "date",
            "s_dq_close": "price",
        }
    )
    prices["date"] = pd.to_datetime(prices["date"], errors="coerce")
    prices["instrument"] = prices["instrument"].astype("string")
    prices["price"] = pd.to_numeric(prices["price"], errors="coerce")
    prices = prices.dropna(subset=["instrument", "date"])
    prices = prices[prices["date"] >= start_date]
    if prices.empty:
        return empty_result

    max_observation_date = prices["date"].max()
    observation_dates = calendar_dates[calendar_dates <= max_observation_date]
    if observation_dates.empty:
        return empty_result

    # 严格使用交易日历中的日期。
    prices = prices[prices["date"].isin(observation_dates)]
    if prices.empty:
        return empty_result

    prices["instrument"] = prices["instrument"].astype(str)
    prices = prices[["date", "instrument", "price"]]

    # 保证每个交易日、每只证券最多一条价格记录。
    prices = (
        prices.sort_values(["date", "instrument"], kind="mergesort")
        .drop_duplicates(subset=["date", "instrument"], keep="last")
        .reset_index(drop=True)
    )

    # 3. 一致预期 EPS
    consensus = df["AShareConsensusData"].copy()
    consensus = consensus.rename(
        columns={
            "s_info_windcode": "instrument",
            "est_dt": "avail_date",
            "eps_avg": "eps_forward",
        }
    )
    consensus["avail_date"] = pd.to_datetime(
        consensus["avail_date"], errors="coerce"
    )
    consensus["est_report_dt"] = pd.to_datetime(
        consensus["est_report_dt"], errors="coerce"
    )
    consensus["instrument"] = consensus["instrument"].astype("string")
    consensus["eps_forward"] = pd.to_numeric(
        consensus["eps_forward"], errors="coerce"
    )
    consensus = consensus.dropna(subset=["instrument", "avail_date"])
    consensus = consensus[consensus["avail_date"] >= start_date]
    consensus = consensus[consensus["avail_date"] <= max_observation_date]

    if consensus.empty:
        result = prices.copy()
        result["factor"] = float("nan")
    else:
        consensus["instrument"] = consensus["instrument"].astype(str)

        # 同一预测日期可能存在多个预测年度，按预测报告期最大者作为最新可得预测年度。
        # 不根据 s_est_yeartype 猜测枚举值或筛选业务含义。
        consensus = consensus[
            ["instrument", "avail_date", "est_report_dt", "eps_forward"]
        ]
        consensus = consensus.sort_values(
            ["instrument", "avail_date", "est_report_dt"],
            ascending=[True, True, True],
            na_position="first",
            kind="mergesort",
        )
        consensus = consensus.drop_duplicates(
            subset=["instrument", "avail_date"], keep="last"
        )

        consensus = consensus.sort_values(
            ["avail_date", "instrument"], kind="mergesort"
        )
        prices = prices.sort_values(
            ["date", "instrument"], kind="mergesort"
        )

        result = pd.merge_asof(
            prices,
            consensus[["avail_date", "instrument", "eps_forward"]],
            left_on="date",
            right_on="avail_date",
            by="instrument",
            direction="backward",
            allow_exact_matches=True,
        )

        # 公式计算：EPS_FORWARD / PRICE。
        result["factor"] = result["eps_forward"] / result["price"]
        result["factor"] = result["factor"].replace(
            [float("inf"), float("-inf")], float("nan")
        )
        result["factor"] = result["factor"].astype(float)

    result = result[["date", "instrument", "factor"]]
    result = result.sort_values(
        ["date", "instrument"], kind="mergesort"
    ).reset_index(drop=True)
    result["date"] = pd.to_datetime(result["date"], errors="coerce")
    result["instrument"] = result["instrument"].astype(str)
    result["factor"] = pd.to_numeric(result["factor"], errors="coerce")

    return result
