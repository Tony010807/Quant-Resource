# 逻辑构造；使用配套 Wind SQL 的输出。
# 假设/待确认：252日滚动最大回撤是原文危机窗口跌幅的滚动代理。
# 假设/待确认：全市场融资余额变化是流动性修复的A股日频代理。
# 假设/待确认：2020-01-01之前数据不读取，窗口不足保留缺失。

import pandas as pd

def compute_CrisisDrawdownRebound(df):
    """
    计算 CrisisDrawdownRebound 因子。

    因子公式：
        (-(SAFE_DIV(ADJ_CLOSE, MAX(ADJ_CLOSE, 252)) - 1)) *
        (SAFE_DIV(MARGIN_BALANCE, MARGIN_BALANCE_LAG20) - 1)

    其中：
        - ADJ_CLOSE 为个股日频复权收盘价。
        - MAX(ADJ_CLOSE, 252) 为逐股 252 个交易日滚动最大值，min_periods=120。
        - MARGIN_BALANCE 为全市场融资余额（按日汇总 AShareMarginTrade）。
        - MARGIN_BALANCE_LAG20 为全市场融资余额 20 个交易日前值。
        - SAFE_DIV 在分母为 0 或缺失时返回缺失。

    返回：
        DataFrame，包含 date、instrument、factor 三列，仅输出 2020-01-01 起的 A 股交易日。
    """
    # 显式声明所需表和列
    required_columns = {
        'AShareEODPrices': ['s_info_windcode', 'trade_dt', 's_dq_adjclose'],
        'AShareMarginTrade': ['s_info_windcode', 'trade_dt', 's_margin_tradingbalance'],
        'AShareCalendar': ['trade_days']
    }

    # 检查表和列是否齐备
    for table, cols in required_columns.items():
        if table not in df:
            raise ValueError(f"缺少表: {table}")
        missing = [c for c in cols if c not in df[table].columns]
        if missing:
            raise ValueError(f"表 {table} 缺少列: {missing}")

    # 使用独立工作表，保持传入数据不变
    eod = df['AShareEODPrices'].copy()
    margin = df['AShareMarginTrade'].copy()
    cal = df['AShareCalendar'].copy()

    # 类型转换
    eod['trade_dt'] = pd.to_datetime(eod['trade_dt'], errors='coerce')
    eod['s_dq_adjclose'] = pd.to_numeric(eod['s_dq_adjclose'], errors='coerce')
    margin['trade_dt'] = pd.to_datetime(margin['trade_dt'], errors='coerce')
    margin['s_margin_tradingbalance'] = pd.to_numeric(margin['s_margin_tradingbalance'], errors='coerce')
    cal['trade_days'] = pd.to_datetime(cal['trade_days'], errors='coerce')

    # 仅保留 2020-01-01 及之后的数据
    start_date = pd.Timestamp('2020-01-01')
    eod = eod[eod['trade_dt'] >= start_date].copy()
    margin = margin[margin['trade_dt'] >= start_date].copy()
    cal = cal[cal['trade_days'] >= start_date].copy()

    # 建立交易日历
    trade_days = cal['trade_days'].dropna().drop_duplicates().sort_values().reset_index(drop=True)
    if trade_days.empty:
        return pd.DataFrame(columns=['date', 'instrument', 'factor'])

    # 清洗价格数据
    eod = eod.dropna(subset=['trade_dt', 's_info_windcode', 's_dq_adjclose'])
    eod = eod[eod['trade_dt'].isin(trade_days)].copy()
    eod = eod.sort_values(['s_info_windcode', 'trade_dt']).reset_index(drop=True)
    # 同一股票同一交易日最多保留一条（假设原始数据无冲突重复）
    eod = eod.drop_duplicates(subset=['s_info_windcode', 'trade_dt'], keep='first')

    # 逐股 252 日滚动最大值，min_periods=120
    eod['rolling_max'] = eod.groupby('s_info_windcode')['s_dq_adjclose'].transform(
        lambda x: x.rolling(window=252, min_periods=120).max()
    )

    # 计算回撤深度：-(SAFE_DIV(ADJ_CLOSE, MAX) - 1) = 1 - ADJ_CLOSE / MAX
    num_price = eod['s_dq_adjclose']
    denom_price = eod['rolling_max']
    safe_div_price = num_price / denom_price
    safe_div_price = safe_div_price.where(
        (denom_price != 0) & denom_price.notna() & num_price.notna()
    )
    eod['drawdown_depth'] = 1 - safe_div_price

    # 计算全市场融资余额：按日汇总所有股票融资余额
    margin = margin.dropna(subset=['trade_dt', 's_margin_tradingbalance'])
    margin = margin.drop_duplicates()  # 去除完全重复行
    market_margin = margin.groupby('trade_dt', as_index=False)['s_margin_tradingbalance'].sum()
    market_margin = market_margin.rename(columns={'s_margin_tradingbalance': 'margin_balance'})

    # 对齐到交易日历
    market_margin = (
        market_margin.set_index('trade_dt')
        .reindex(trade_days)
        .rename_axis('trade_dt')
        .reset_index()
    )
    market_margin = market_margin.sort_values('trade_dt').reset_index(drop=True)

    # 20 个交易日前值
    market_margin['margin_balance_lag20'] = market_margin['margin_balance'].shift(20)

    # 计算融资余额 20 日变化：SAFE_DIV(MARGIN_BALANCE, MARGIN_BALANCE_LAG20) - 1
    num_margin = market_margin['margin_balance']
    denom_margin = market_margin['margin_balance_lag20']
    safe_div_margin = num_margin / denom_margin
    safe_div_margin = safe_div_margin.where(
        (denom_margin != 0) & denom_margin.notna() & num_margin.notna()
    )
    market_margin['margin_change'] = safe_div_margin - 1

    # 合并市场融资余额变化到个股日频面板
    eod = eod.merge(
        market_margin[['trade_dt', 'margin_change']],
        on='trade_dt',
        how='left'
    )

    # 计算最终因子
    eod['factor'] = eod['drawdown_depth'] * eod['margin_change']
    eod['factor'] = eod['factor'].replace([float('inf'), float('-inf')], float('nan'))

    # 整理输出
    result = eod[['trade_dt', 's_info_windcode', 'factor']].rename(
        columns={'trade_dt': 'date', 's_info_windcode': 'instrument'}
    )
    result = result.sort_values(['date', 'instrument']).reset_index(drop=True)
    result = result[result['date'] >= start_date]

    return result
