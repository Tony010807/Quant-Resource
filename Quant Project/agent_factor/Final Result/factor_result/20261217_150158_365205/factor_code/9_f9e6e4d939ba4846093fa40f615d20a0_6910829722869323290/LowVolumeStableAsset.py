# 逻辑构造；使用配套 Wind SQL 的输出。
# 假设/待确认：以全市场成交金额作为市场量能代理，原文未指定具体量能指标。
# 假设/待确认：以股息率和60日收益波动率代理稳定类资产特征，未使用煤炭、电力等行业限定。
# 假设/待确认：股息率缺失或长期无分红股票不参与当日比较；不填充缺失值。
# 假设/待确认：市场量能是共同状态变量，个股排序差异由股息率和波动率提供。

import pandas as pd


def compute_LowVolumeStableAsset(df):
    """
    计算 LowVolumeStableAsset 因子。

    因子公式：
        (RANK_PCT(DIVIDEND_YIELD) + (1 - RANK_PCT(TS_STD(DAILY_RETURN, 60))))
        * (1 - TS_PCT_RANK(TS_MEAN(MARKET_TOTAL_AMOUNT, 20), 252))

    说明：
    - DAILY_RETURN 由观察日收盘价相对前收盘价派生。
    - DIVIDEND_YIELD 使用 Wind 每股股利字段 s_price_div_dps 除以观察日收盘价派生。
    - MARKET_TOTAL_AMOUNT 为全市场 A 股日成交金额合计。
    - 输出仅保留 2020-01-01 起的 A 股交易日，缺失或窗口不足保留 NaN。
    """
    required_columns = {
        'AShareEODPrices': [
            's_info_windcode', 'trade_dt', 's_dq_close',
            's_dq_preclose', 's_dq_amount'
        ],
        'AShareEODDerivativeIndicator': [
            's_info_windcode', 'trade_dt', 's_price_div_dps'
        ],
        'AShareCalendar': ['trade_days'],
    }

    # 检查输入表和字段是否齐备
    for table, cols in required_columns.items():
        if table not in df:
            raise ValueError(f"缺少表: {table}")
        missing = [c for c in cols if c not in df[table].columns]
        if missing:
            raise ValueError(f"表 {table} 缺少列: {missing}")

    start_date = pd.Timestamp('2020-01-01')
    empty_result = pd.DataFrame(columns=['date', 'instrument', 'factor'])

    # 使用独立副本，避免修改传入数据
    prices = df['AShareEODPrices'].copy()
    deriv = df['AShareEODDerivativeIndicator'].copy()
    cal = df['AShareCalendar'].copy()

    # 日期字段标准化
    prices['trade_dt'] = pd.to_datetime(prices['trade_dt'], errors='coerce')
    deriv['trade_dt'] = pd.to_datetime(deriv['trade_dt'], errors='coerce')
    cal['trade_days'] = pd.to_datetime(cal['trade_days'], errors='coerce')

    # 键字段缺失记录剔除
    prices = prices.dropna(subset=['s_info_windcode', 'trade_dt'])
    deriv = deriv.dropna(subset=['s_info_windcode', 'trade_dt'])
    cal = cal.dropna(subset=['trade_days'])

    # 2020-01-01 前不读取
    prices = prices[prices['trade_dt'] >= start_date].copy()
    deriv = deriv[deriv['trade_dt'] >= start_date].copy()

    if prices.empty:
        return empty_result

    # 数值列转换，非有限值转为 NaN
    for col in ['s_dq_close', 's_dq_preclose', 's_dq_amount']:
        prices[col] = pd.to_numeric(prices[col], errors='coerce')
        prices[col] = prices[col].replace(
            [float('inf'), float('-inf')], float('nan')
        )

    deriv['s_price_div_dps'] = pd.to_numeric(
        deriv['s_price_div_dps'], errors='coerce'
    )
    deriv['s_price_div_dps'] = deriv['s_price_div_dps'].replace(
        [float('inf'), float('-inf')], float('nan')
    )

    # 字段重命名，保持日频粒度
    prices = prices.rename(columns={
        's_info_windcode': 'instrument',
        'trade_dt': 'date',
    })
    deriv = deriv.rename(columns={
        's_info_windcode': 'instrument',
        'trade_dt': 'date',
        's_price_div_dps': 'DIVIDEND_PER_SHARE',
    })

    prices['instrument'] = prices['instrument'].astype(str)
    deriv['instrument'] = deriv['instrument'].astype(str)

    # 同一证券同一交易日去重，保证面板最多一行
    prices = (
        prices.sort_values(['instrument', 'date'])
        .drop_duplicates(subset=['instrument', 'date'], keep='first')
    )
    deriv = (
        deriv.sort_values(['instrument', 'date'])
        .drop_duplicates(subset=['instrument', 'date'], keep='first')
    )

    max_date = prices['date'].max()
    if pd.isna(max_date) or max_date < start_date:
        return empty_result

    # 严格使用传入交易日历建立日频观察序列
    trade_days_all = (
        cal['trade_days'].dropna().drop_duplicates().sort_values()
    )
    trade_days = pd.DatetimeIndex(
        trade_days_all[
            (trade_days_all >= start_date) & (trade_days_all <= max_date)
        ]
    )
    if trade_days.empty:
        return empty_result

    # 证券范围：2020-01-01 起在价格表中出现过的全部 A 股
    instruments = pd.Index(prices['instrument'].dropna().unique()).sort_values()
    if len(instruments) == 0:
        return empty_result

    # 构建日频面板
    panel = pd.MultiIndex.from_product(
        [trade_days, instruments], names=['date', 'instrument']
    ).to_frame(index=False)

    panel = panel.merge(
        prices[['date', 'instrument', 's_dq_close', 's_dq_preclose', 's_dq_amount']],
        on=['date', 'instrument'],
        how='left',
    )
    panel = panel.merge(
        deriv[['date', 'instrument', 'DIVIDEND_PER_SHARE']],
        on=['date', 'instrument'],
        how='left',
    )

    close = pd.to_numeric(panel['s_dq_close'], errors='coerce')
    preclose = pd.to_numeric(panel['s_dq_preclose'], errors='coerce')

    # 个股日收益率：观察日收盘价 / 前收盘价 - 1
    panel['DAILY_RETURN'] = close / preclose - 1.0
    panel.loc[~(close > 0), 'DAILY_RETURN'] = float('nan')
    panel.loc[~(preclose > 0), 'DAILY_RETURN'] = float('nan')
    panel['DAILY_RETURN'] = panel['DAILY_RETURN'].replace(
        [float('inf'), float('-inf')], float('nan')
    )

    # 股息率：每股股利 / 观察日收盘价
    dps = pd.to_numeric(panel['DIVIDEND_PER_SHARE'], errors='coerce')
    panel['DIVIDEND_YIELD'] = dps / close
    panel.loc[~(close > 0), 'DIVIDEND_YIELD'] = float('nan')
    panel['DIVIDEND_YIELD'] = panel['DIVIDEND_YIELD'].replace(
        [float('inf'), float('-inf')], float('nan')
    )

    # 时间序列计算按证券分组、按交易日排序
    panel = panel.sort_values(['instrument', 'date']).reset_index(drop=True)

    # 个股 60 日收益波动率，min_periods=20，ddof=1
    vol_series = (
        panel.groupby('instrument', sort=False)['DAILY_RETURN']
        .rolling(window=60, min_periods=20)
        .std(ddof=1)
        .reset_index(level=0, drop=True)
        .sort_index()
    )
    panel['VOL_60'] = vol_series

    # 股息率横截面百分位排名，有效样本少于 5 只返回缺失
    panel['DIV_RANK'] = (
        panel.groupby('date', sort=False)['DIVIDEND_YIELD']
        .rank(pct=True, method='average')
    )
    panel['DIV_COUNT'] = (
        panel.groupby('date', sort=False)['DIVIDEND_YIELD']
        .transform('count')
    )
    panel.loc[panel['DIV_COUNT'] < 5, 'DIV_RANK'] = float('nan')

    # 波动率横截面百分位排名，有效样本少于 5 只返回缺失
    panel['VOL_RANK'] = (
        panel.groupby('date', sort=False)['VOL_60']
        .rank(pct=True, method='average')
    )
    panel['VOL_COUNT'] = (
        panel.groupby('date', sort=False)['VOL_60']
        .transform('count')
    )
    panel.loc[panel['VOL_COUNT'] < 5, 'VOL_RANK'] = float('nan')

    # 全市场日成交金额合计
    market_amount = (
        prices.groupby('date', sort=True)['s_dq_amount']
        .sum(min_count=1)
    )
    market_amount = market_amount.reindex(trade_days).sort_index()

    # 全市场成交金额 20 日简单移动平均，min_periods=5
    market_ma20 = market_amount.rolling(window=20, min_periods=5).mean()

    def _pct_rank_last(x):
        """计算窗口内最后一个有效值在有效样本中的平均秩百分位。"""
        if len(x) == 0:
            return float('nan')

        current = x[-1]
        if pd.isna(current):
            return float('nan')

        valid = [v for v in x if not pd.isna(v)]
        n = len(valid)
        if n < 60:
            return float('nan')

        less = 0
        equal = 0
        for v in valid:
            if v < current:
                less += 1
            elif v == current:
                equal += 1

        return (less + (equal + 1.0) / 2.0) / n

    # 市场量能 252 日时序百分位，min_periods=60
    market_pct = (
        market_ma20.rolling(window=252, min_periods=60)
        .apply(_pct_rank_last, raw=True)
    )
    market_condition = (
        (1.0 - market_pct)
        .rename('MARKET_CONDITION')
        .reset_index()
    )
    market_condition.columns = ['date', 'MARKET_CONDITION']

    panel = panel.merge(market_condition, on='date', how='left')

    # 因子计算
    panel['factor'] = (
        panel['DIV_RANK'] + (1.0 - panel['VOL_RANK'])
    ) * panel['MARKET_CONDITION']
    panel['factor'] = panel['factor'].replace(
        [float('inf'), float('-inf')], float('nan')
    )

    out = panel[['date', 'instrument', 'factor']].copy()
    out = out.sort_values(['date', 'instrument']).reset_index(drop=True)
    return out
