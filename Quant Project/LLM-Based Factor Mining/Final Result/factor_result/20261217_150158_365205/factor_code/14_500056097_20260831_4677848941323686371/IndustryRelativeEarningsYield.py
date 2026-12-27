# 逻辑构造；使用配套 Wind SQL 的输出。
# 假设/待确认：原文2026年12倍PE和11.13元合理价值仅作为案例证据，不作为目标价、阈值或计算常量。
# 假设/待确认：使用TTM归母净利润而非原文盈利预测，是为了避免不可得的逐股一致预期时点数据；该替代保留低估值相对同业的机制。
# 假设/待确认：以同日同行业有效股票中位数作为可比公司基准；行业分类偏差、行业样本过少和跨行业会计差异会削弱可比性。
# 假设/待确认：负TTM盈利股票不进入有效估值计算，因为负PE和负盈利收益率的方向解释不稳定。
# 假设/待确认：未单独加入EV/EBITDA或现金流稳定性控制；公式聚焦相对盈利收益率折价，其他维度作为原文机制背景而非隐藏筛选条件。

import pandas as pd


def _to_datetime(series):
    """将 Wind 常见日期格式统一转换为 pandas 日期时间。"""
    s = series.astype('string').str.strip()
    s = s.str.replace(r'\.0$', '', regex=True)
    out = pd.to_datetime(s, errors='coerce')
    mask8 = s.str.fullmatch(r'\d{8}', na=False)
    if mask8.any():
        out.loc[mask8] = pd.to_datetime(
            s.loc[mask8], format='%Y%m%d', errors='coerce'
        )
    return out


def compute_IndustryRelativeEarningsYield(df):
    """
    计算行业相对盈利收益率因子。

    因子定义：
        TTM_NET_PROFIT_ATTRIBUTABLE / TOTAL_MARKET_VALUE
        - 同日同行业有效股票的中位盈利收益率

    有效样本条件：
        1. TTM 归母净利润为正；
        2. 日总市值有效且大于 0；
        3. 观察日存在有效行业分类；
        4. 同日同行业有效股票数不少于 5 只，否则该组因子为缺失。

    说明：
        - 使用 AShareCalendar.trade_days 构造 2020-01-01 起的日频观察序列；
        - 每日总市值与 TTM 归母净利润来自 AShareEODDerivativeIndicator 当日记录；
        - 行业分类按 entry_dt / remove_dt 区间对齐观察日，不根据 cur_sign 猜测枚举含义；
        - 行业基准为同日横截面中位数，不滞后、不插值、不跨日填充；
        - 输入表保持原样，所有中间处理均使用副本。
    """
    required_columns = {
        'AShareEODDerivativeIndicator': [
            's_info_windcode',
            'trade_dt',
            'net_profit_parent_comp_ttm',
            's_val_mv',
        ],
        'AShareIndustriesClass': [
            's_info_windcode',
            'wind_ind_code',
            'entry_dt',
            'remove_dt',
            'cur_sign',
        ],
        'AShareCalendar': ['trade_days'],
    }

    # 检查表与字段是否齐备。
    for table, cols in required_columns.items():
        if table not in df:
            raise ValueError(f"缺少输入表: {table}")
        missing = [c for c in cols if c not in df[table].columns]
        if missing:
            raise ValueError(f"表 {table} 缺少字段: {missing}")

    # 独立副本，保持传入数据不变。
    eod = df['AShareEODDerivativeIndicator'].copy()
    ind = df['AShareIndustriesClass'].copy()
    cal = df['AShareCalendar'].copy()

    # 交易日历。
    cal['trade_days'] = _to_datetime(cal['trade_days'])
    cal = cal.dropna(subset=['trade_days']).copy()
    cal = cal.drop_duplicates(subset=['trade_days']).sort_values('trade_days')

    # 日行情与衍生指标。
    eod['trade_dt'] = _to_datetime(eod['trade_dt'])
    eod = eod.dropna(subset=['trade_dt', 's_info_windcode']).copy()
    eod['s_info_windcode'] = eod['s_info_windcode'].astype('string').str.strip()

    eod = eod.rename(columns={
        's_info_windcode': 'instrument',
        'trade_dt': 'date',
        'net_profit_parent_comp_ttm': 'TTM_NET_PROFIT_ATTRIBUTABLE',
        's_val_mv': 'TOTAL_MARKET_VALUE',
    })

    eod['TTM_NET_PROFIT_ATTRIBUTABLE'] = pd.to_numeric(
        eod['TTM_NET_PROFIT_ATTRIBUTABLE'], errors='coerce'
    )
    eod['TOTAL_MARKET_VALUE'] = pd.to_numeric(
        eod['TOTAL_MARKET_VALUE'], errors='coerce'
    )

    start_date = pd.Timestamp('2020-01-01')
    eod_all = eod.loc[eod['date'] >= start_date].copy()
    if eod_all.empty:
        return pd.DataFrame(columns=['date', 'instrument', 'factor'])

    max_date = eod_all['date'].max()
    dates = cal.loc[
        (cal['trade_days'] >= start_date) & (cal['trade_days'] <= max_date),
        'trade_days',
    ]
    dates = pd.DatetimeIndex(dates.drop_duplicates().sort_values())
    if len(dates) == 0:
        return pd.DataFrame(columns=['date', 'instrument', 'factor'])

    # 只在观察日范围内读取日行情记录。
    eod_period = eod_all.loc[eod_all['date'].isin(dates)].copy()
    if eod_period.empty:
        return pd.DataFrame(columns=['date', 'instrument', 'factor'])

    # 证券范围：观察期内出现在 A 股日行情衍生指标中的全部证券。
    instruments = (
        eod_period[['instrument']]
        .drop_duplicates()
        .sort_values('instrument')
        .reset_index(drop=True)
    )

    # 构造日频面板：所有观察日 × 观察期内出现过的证券。
    panel = pd.MultiIndex.from_product(
        [dates, instruments['instrument'].tolist()],
        names=['date', 'instrument'],
    ).to_frame(index=False)

    # 日行情数据按证券和日期合并；重复记录按日期、证券排序后保留首条，
    # Wind 表中同一证券同一交易日应只有一条日行情记录。
    eod_period = eod_period.sort_values(['date', 'instrument'])
    eod_period = eod_period.drop_duplicates(
        subset=['date', 'instrument'], keep='first'
    )

    panel = panel.merge(
        eod_period[
            [
                'date',
                'instrument',
                'TTM_NET_PROFIT_ATTRIBUTABLE',
                'TOTAL_MARKET_VALUE',
            ]
        ],
        on=['date', 'instrument'],
        how='left',
        validate='many_to_one',
    )

    # 行业分类：使用 entry_dt / remove_dt 定义的有效区间按观察日对齐。
    ind = ind.rename(columns={
        's_info_windcode': 'instrument',
        'wind_ind_code': 'wind_ind_code',
        'entry_dt': 'entry_dt',
        'remove_dt': 'remove_dt',
    })
    ind['instrument'] = ind['instrument'].astype('string').str.strip()
    ind['wind_ind_code'] = ind['wind_ind_code'].astype('string').str.strip()
    ind['entry_dt'] = _to_datetime(ind['entry_dt'])
    ind['remove_dt'] = _to_datetime(ind['remove_dt'])

    ind = ind.dropna(subset=['instrument', 'entry_dt']).copy()
    ind = ind.loc[ind['entry_dt'] <= max_date].copy()
    ind = ind.loc[
        ind['remove_dt'].isna() | (ind['remove_dt'] > start_date)
    ].copy()

    # merge_asof 前按要求分别排序：时间键在前，证券键在后。
    panel_sorted = panel.sort_values(['date', 'instrument'])
    ind_sorted = ind.sort_values(
        ['entry_dt', 'instrument', 'remove_dt', 'wind_ind_code'],
        na_position='last',
    )

    panel = pd.merge_asof(
        panel_sorted,
        ind_sorted[['instrument', 'entry_dt', 'remove_dt', 'wind_ind_code']],
        left_on='date',
        right_on='entry_dt',
        by='instrument',
        direction='backward',
    )

    # 只有观察日落在 [entry_dt, remove_dt) 内的行业分类才有效。
    active_industry = (
        panel['remove_dt'].isna() | (panel['date'] < panel['remove_dt'])
    )
    panel['wind_ind_code'] = panel['wind_ind_code'].where(active_industry)

    # 个股盈利收益率：仅正 TTM 归母净利润、正且有效总市值、有效行业分类进入计算。
    ttm = panel['TTM_NET_PROFIT_ATTRIBUTABLE']
    mv = panel['TOTAL_MARKET_VALUE']
    valid_stock = (
        ttm.notna()
        & mv.notna()
        & (ttm > 0)
        & (mv > 0)
        & panel['wind_ind_code'].notna()
    )

    panel['earnings_yield'] = float('nan')
    panel.loc[valid_stock, 'earnings_yield'] = (
        ttm.loc[valid_stock] / mv.loc[valid_stock]
    )
    panel['earnings_yield'] = panel['earnings_yield'].replace(
        [float('inf'), -float('inf')], float('nan')
    )

    # 同日同行业中位数：只统计有效盈利收益率样本；每组至少 5 只有效股票。
    grouped = panel.groupby(
        ['date', 'wind_ind_code'], dropna=False
    )['earnings_yield']
    industry_median = grouped.transform('median')
    industry_count = grouped.transform('count')

    panel['industry_median_earnings_yield'] = industry_median.where(
        industry_count >= 5
    )

    panel['factor'] = (
        panel['earnings_yield'] - panel['industry_median_earnings_yield']
    )
    panel['factor'] = panel['factor'].replace(
        [float('inf'), -float('inf')], float('nan')
    )

    out = panel[['date', 'instrument', 'factor']].copy()
    out = out.sort_values(['date', 'instrument']).reset_index(drop=True)
    return out
