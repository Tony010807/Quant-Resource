# 逻辑构造；使用配套 Wind SQL 的输出。
# 假设/待确认：原文未给出超跌窗口，采用60个交易日作为季度级别的估值修复观察窗口，属于研究约定。
# 假设/待确认：龙头地位用市值连续排序代理，不设固定市值阈值，避免任意截断；其余流动性或行业地位维度未纳入主定义。
# 假设/待确认：超跌为负向累计收益，不区分基本面恶化导致的下跌；该因子仅检验价格修复机制。
# 假设/待确认：停牌、未上市或历史价格不足导致ts_return缺失的股票不参与排名。

import pandas as pd


def compute_OversoldLeaderRebound(df):
    """
    计算 OversoldLeaderRebound 因子。

    因子公式：
        rank(-ts_return(ADJ_CLOSE, 60)) * rank(MKT_CAP)

    其中：
        ts_return(ADJ_CLOSE, 60) = ADJ_CLOSE_t / ADJ_CLOSE_{t-60} - 1
        且要求截至观察日包含基期的 61 个交易日调整收盘价均有效。

    截面 rank 按交易日分别计算，升序、平均并列排名、缺失保持缺失，
    使用百分位排名（pct=True）。最终仅输出 2020-01-01 起的 A 股交易日。
    """
    required_columns = {
        "AShareEODPrices": ["s_info_windcode", "trade_dt", "s_dq_adjclose"],
        "AShareEODDerivativeIndicator": ["s_info_windcode", "trade_dt", "s_val_mv"],
        "AShareCalendar": ["trade_days"],
    }

    # 检查输入表与字段是否齐备
    if not isinstance(df, dict):
        raise TypeError("df 必须是字典，键为原始表名，值为对应 DataFrame。")

    for table, cols in required_columns.items():
        if table not in df:
            raise KeyError(f"缺少原始表：{table}")
        missing_cols = [c for c in cols if c not in df[table].columns]
        if missing_cols:
            raise KeyError(f"表 {table} 缺少字段：{missing_cols}")

    # 使用独立工作表，保持传入数据不变
    prices = df["AShareEODPrices"][required_columns["AShareEODPrices"]].copy()
    mcap = df["AShareEODDerivativeIndicator"][required_columns["AShareEODDerivativeIndicator"]].copy()
    calendar = df["AShareCalendar"][required_columns["AShareCalendar"]].copy()

    # 日期与数值类型处理
    prices["trade_dt"] = pd.to_datetime(prices["trade_dt"], errors="coerce")
    mcap["trade_dt"] = pd.to_datetime(mcap["trade_dt"], errors="coerce")
    calendar["trade_days"] = pd.to_datetime(calendar["trade_days"], errors="coerce")

    prices["s_dq_adjclose"] = pd.to_numeric(prices["s_dq_adjclose"], errors="coerce")
    mcap["s_val_mv"] = pd.to_numeric(mcap["s_val_mv"], errors="coerce")

    # 清理关键字段缺失的记录
    prices = prices.dropna(subset=["trade_dt", "s_info_windcode"])
    mcap = mcap.dropna(subset=["trade_dt", "s_info_windcode"])
    calendar = calendar.dropna(subset=["trade_days"])

    prices_valid = prices.dropna(subset=["s_dq_adjclose"])
    mcap_valid = mcap.dropna(subset=["s_val_mv"])

    trade_days = calendar["trade_days"].drop_duplicates().sort_values().reset_index(drop=True)

    empty_result = pd.DataFrame(columns=["date", "instrument", "factor"])
    if trade_days.empty or prices_valid.empty or mcap_valid.empty:
        return empty_result

    # 确定数据的最晚日期，用于限定输出范围
    data_dates = pd.concat(
        [prices_valid["trade_dt"], mcap_valid["trade_dt"]],
        ignore_index=True,
    ).dropna()
    if data_dates.empty:
        return empty_result

    max_data_date = data_dates.max()

    # 将个股日频数据对齐到 A 股交易日历
    adj_close = prices_valid.pivot_table(
        index="trade_dt",
        columns="s_info_windcode",
        values="s_dq_adjclose",
        aggfunc="mean",
    ).sort_index()
    adj_close = adj_close.reindex(trade_days)

    market_cap = mcap_valid.pivot_table(
        index="trade_dt",
        columns="s_info_windcode",
        values="s_val_mv",
        aggfunc="mean",
    ).sort_index()
    market_cap = market_cap.reindex(trade_days)

    if adj_close.shape[1] == 0 or market_cap.shape[1] == 0:
        return empty_result

    # 计算 60 交易日累计收益：ADJ_CLOSE_t / ADJ_CLOSE_{t-60} - 1
    # 要求包含基期在内的 61 个交易日调整收盘价均有效。
    base_adj_close = adj_close.shift(60)
    valid_count = adj_close.rolling(window=61, min_periods=61).count()
    ts_return = adj_close / base_adj_close - 1.0
    ts_return = ts_return.where(
        (valid_count == 61) & adj_close.notna() & base_adj_close.notna(),
        float("nan"),
    )
    ts_return = ts_return.replace([float("inf"), float("-inf")], float("nan"))

    # 截面百分位排名：升序，平均并列排名，缺失保持缺失。
    # rank(-ts_return)：累计跌幅越大（收益越负），-ts_return 越大，排名越高。
    rank_oversold = (-ts_return).rank(
        axis=1,
        method="average",
        pct=True,
        na_option="keep",
    )
    rank_mcap = market_cap.rank(
        axis=1,
        method="average",
        pct=True,
        na_option="keep",
    )

    factor = rank_oversold * rank_mcap
    factor = factor.replace([float("inf"), float("-inf")], float("nan"))
    factor.index.name = "date"

    # 仅保留同时具备价格表和市值表记录的证券，作为可计算因子的证券范围。
    price_instruments = set(adj_close.columns)
    mcap_instruments = set(market_cap.columns)
    common_instruments = sorted(price_instruments & mcap_instruments)
    if not common_instruments:
        return empty_result

    # 每个证券的首末有效观测日：使用价格或市值任一有效记录确定范围。
    # 范围内保留每个 A 股交易日，缺失输入保持 NaN。
    common_price_dates = prices_valid.loc[
        prices_valid["s_info_windcode"].isin(common_instruments),
        ["s_info_windcode", "trade_dt"],
    ]
    common_mcap_dates = mcap_valid.loc[
        mcap_valid["s_info_windcode"].isin(common_instruments),
        ["s_info_windcode", "trade_dt"],
    ]
    inst_dates = pd.concat(
        [common_price_dates, common_mcap_dates],
        ignore_index=True,
    ).dropna()

    if inst_dates.empty:
        return empty_result

    inst_ranges = (
        inst_dates.groupby("s_info_windcode")["trade_dt"]
        .agg(first_date="min", last_date="max")
        .reset_index()
        .rename(columns={"s_info_windcode": "instrument"})
    )

    # 2020-01-01 起的交易日
    start_date = pd.Timestamp("2020-01-01")
    output_dates = trade_days[
        (trade_days >= start_date) & (trade_days <= max_data_date)
    ]
    if output_dates.empty:
        return empty_result

    # 构造证券在其首末观测日之间的日频面板
    calendar_out = pd.DataFrame({"date": output_dates.tolist()})
    panel = inst_ranges.merge(calendar_out, how="cross")
    panel = panel[
        (panel["date"] >= panel["first_date"])
        & (panel["date"] <= panel["last_date"])
    ][["date", "instrument"]]

    if panel.empty:
        return empty_result

    # 将宽表因子转换为长表，并与日频面板合并
    factor_long = (
        factor.loc[output_dates.tolist(), common_instruments]
        .reset_index()
        .melt(
            id_vars="date",
            var_name="instrument",
            value_name="factor",
        )
    )

    out = panel.merge(
        factor_long,
        on=["date", "instrument"],
        how="left",
    )
    out = out[["date", "instrument", "factor"]]
    out = out.sort_values(["date", "instrument"]).reset_index(drop=True)

    return out
