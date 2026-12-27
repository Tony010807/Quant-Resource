# 逻辑构造；使用配套 Wind SQL 的输出。
# 假设/待确认：现金分红按税前金额计量，未考虑红利税、特别股息和分红可持续性差异。
# 假设/待确认：过去12个月已实施现金分红按除权除息日归属，且仅使用观察日之前已可得信息，避免前视偏差。
# 假设/待确认：若股票上市满12个月且数据可确认无现金分红，则每股分红设为0；若无法区分无分红与缺数，则信号缺失。
# 假设/待确认：Wind A股索引未提供可直接合并的专用回购金额字段，本因子仅覆盖现金分红股东回报成分，不虚构回购收益率。
# 假设/待确认：收盘价缺失或非正时信号缺失，不进行插值或使用案例公司数值填充。

import pandas as pd

def compute_CashDividendYieldShareholderReturn(df):
    """
    计算现金分红收益率股东回报因子。

    公式：CASH_DIVIDEND_PER_SHARE_TTM / CLOSE_PRICE
    其中 CASH_DIVIDEND_PER_SHARE_TTM 为过去12个月已实施现金分红每股合计（税前），
    按除权除息日归属，且仅使用观察日之前已可得信息。
    收盘价缺失或非正时信号缺失；无法确认分红记录时保留缺失。
    """
    required_columns = {
        "AShareEODPrices": ["s_info_windcode", "trade_dt", "s_dq_close"],
        "AShareDividend": ["s_info_windcode", "cash_dvd_per_sh_pre_tax", "ann_dt", "ex_dt", "s_div_progress"],
        "AShareCalendar": ["trade_days"]
    }

    # 检查表和列是否齐备
    for table, cols in required_columns.items():
        if table not in df:
            raise ValueError(f"缺少表: {table}")
        missing = [c for c in cols if c not in df[table].columns]
        if missing:
            raise ValueError(f"表 {table} 缺少列: {missing}")

    # 复制数据，避免修改传入的原始数据
    prices = df["AShareEODPrices"].copy()
    dividends = df["AShareDividend"].copy()
    calendar = df["AShareCalendar"].copy()

    # 日期格式转换
    prices["trade_dt"] = pd.to_datetime(prices["trade_dt"], errors="coerce")
    dividends["ann_dt"] = pd.to_datetime(dividends["ann_dt"], errors="coerce")
    dividends["ex_dt"] = pd.to_datetime(dividends["ex_dt"], errors="coerce")
    calendar["trade_days"] = pd.to_datetime(calendar["trade_days"], errors="coerce")

    # 仅保留 2020-01-01 及之后的数据
    start_date = pd.Timestamp("2020-01-01")
    prices = prices[prices["trade_dt"] >= start_date].copy()
    dividends = dividends[dividends["ex_dt"] >= start_date].copy()
    calendar = calendar[calendar["trade_days"] >= start_date].copy()

    # 清洗价格数据
    prices = prices.rename(columns={
        "s_info_windcode": "instrument",
        "trade_dt": "date",
        "s_dq_close": "close"
    })
    prices["close"] = pd.to_numeric(prices["close"], errors="coerce")
    prices = prices.dropna(subset=["instrument", "date", "close"])
    prices = prices[prices["close"] > 0].copy()
    prices = prices.drop_duplicates(subset=["instrument", "date"], keep="last")

    # 清洗分红数据
    dividends = dividends.rename(columns={
        "s_info_windcode": "instrument",
        "cash_dvd_per_sh_pre_tax": "cash_dvd",
        "ann_dt": "ann_date",
        "ex_dt": "ex_date"
    })
    dividends["cash_dvd"] = pd.to_numeric(dividends["cash_dvd"], errors="coerce")
    dividends = dividends.dropna(subset=["instrument", "ex_date", "cash_dvd"])

    # 不依赖 s_div_progress 枚举值，以 ex_date 非空作为已实施现金分红的判定依据
    # 计算可得日期：公告日优先，缺失则用除权除息日
    dividends["avail_date"] = dividends["ann_date"].fillna(dividends["ex_date"])
    # 事件开始贡献日期：可得日期与除权除息日的较晚者
    dividends["include_date"] = dividends["avail_date"].where(
        dividends["avail_date"] > dividends["ex_date"],
        dividends["ex_date"]
    )
    # 事件结束日期：除权除息日 + 12个月（窗口为左闭右开）
    dividends["end_date"] = dividends["ex_date"] + pd.DateOffset(months=12)
    # 仅保留在窗口内有效的事件
    dividends = dividends[dividends["include_date"] < dividends["end_date"]].copy()

    # 构建变化事件：开始 +amount，结束 -amount
    pos = dividends[["instrument", "include_date", "cash_dvd"]].rename(
        columns={"include_date": "date", "cash_dvd": "delta"}
    )
    neg = dividends[["instrument", "end_date", "cash_dvd"]].rename(
        columns={"end_date": "date", "cash_dvd": "delta"}
    )
    neg["delta"] = -neg["delta"]
    changes = pd.concat([pos, neg], ignore_index=True)
    changes = changes.groupby(["instrument", "date"], as_index=False)["delta"].sum()

    # 合并所有日期（价格日期 + 变化日期）以计算累计和
    all_dates = pd.concat([
        prices[["instrument", "date"]],
        changes[["instrument", "date"]]
    ], ignore_index=True).drop_duplicates()
    all_dates = all_dates.merge(changes, on=["instrument", "date"], how="left")
    all_dates["delta"] = all_dates["delta"].fillna(0)
    all_dates = all_dates.sort_values(["instrument", "date"])
    all_dates["ttm_dividend"] = all_dates.groupby("instrument")["delta"].cumsum()

    # 将 TTM 分红合并回价格面板
    panel = prices.merge(
        all_dates[["instrument", "date", "ttm_dividend"]],
        on=["instrument", "date"],
        how="left"
    )

    # 计算每个证券的首个价格日期
    first_price = prices.groupby("instrument")["date"].min().reset_index().rename(
        columns={"date": "first_price_date"}
    )
    panel = panel.merge(first_price, on="instrument", how="left")

    # 计算窗口起始日
    panel["window_start"] = panel["date"] - pd.DateOffset(months=12)

    # 2020年数据窗口不完整，TTM 设为缺失
    panel.loc[panel["date"] < pd.Timestamp("2021-01-01"), "ttm_dividend"] = float("nan")

    # 对于 2021-01-01 及之后，若 TTM 为 0 且上市不足 12 个月，则无法确认无分红，设为缺失
    mask = (
        (panel["date"] >= pd.Timestamp("2021-01-01")) &
        (panel["ttm_dividend"] == 0) &
        (panel["first_price_date"] > panel["window_start"])
    )
    panel.loc[mask, "ttm_dividend"] = float("nan")

    # 计算因子
    panel["factor"] = panel["ttm_dividend"] / panel["close"]

    # 仅保留交易日历中的日期
    trade_days = calendar["trade_days"].dropna().unique()
    panel = panel[panel["date"].isin(trade_days)].copy()

    # 选择输出列并排序
    result = panel[["date", "instrument", "factor"]].sort_values(
        ["date", "instrument"]
    ).reset_index(drop=True)
    return result
