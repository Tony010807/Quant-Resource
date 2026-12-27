# 逻辑构造；使用配套 Wind SQL 的输出。
# 假设/待确认：原文为单一公司分红承诺案例，推广为有现金分红记录的公司；使用实际已公告分红而非承诺分红比例作为统一可观测代理。
# 假设/待确认：过去12个月现金分红每股合计作为年度分红代理；特别股息、分红政策变化和盈利波动可能造成偏差。
# 假设/待确认：无风险利率为全市场共同基准，横截面排序不受其水平影响，故主公式只保留个股股息率。
# 假设/待确认：无现金分红记录按0处理；分红数据缺失保留缺失；使用未复权收盘价与每股现金分红口径匹配。
# 假设/待确认：原始记录从2020-01-01起读取，历史分红窗口不足按可得记录合计或缺失处理。

import pandas as pd

def compute_DividendYieldLevel(df):
    """
    计算股息率水平因子（DividendYieldLevel）。

    公式：过去12个月已公告现金分红每股合计 / 观察日未复权收盘价。
    分红按公告日进入过去12个月窗口，旧公告到期滚出窗口；
    无现金分红记录按0处理，分红字段缺失保留缺失。
    仅输出2020-01-01起的A股交易日，每个交易日和证券最多一行。
    """
    # 1. 检查表和列是否齐备
    required_columns = {
        'AShareDividend': ['s_info_windcode', 'ann_dt', 'report_period', 'ex_dt', 'cash_dvd_per_sh_pre_tax'],
        'AShareEODPrices': ['s_info_windcode', 'trade_dt', 's_dq_close'],
        'AShareCalendar': ['trade_days']
    }
    for table, cols in required_columns.items():
        if table not in df:
            raise KeyError(f"缺少表: {table}")
        missing = [c for c in cols if c not in df[table].columns]
        if missing:
            raise KeyError(f"表 {table} 缺少列: {missing}")

    # 2. 复制数据，避免修改原始传入数据
    div = df['AShareDividend'].copy()
    eod = df['AShareEODPrices'].copy()
    cal = df['AShareCalendar'].copy()

    # 3. 日期类型转换
    cal['trade_days'] = pd.to_datetime(cal['trade_days'])
    div['ann_dt'] = pd.to_datetime(div['ann_dt'])
    eod['trade_dt'] = pd.to_datetime(eod['trade_dt'])

    # 4. 确定观察交易日范围（2020-01-01起）
    trade_dates = cal.loc[cal['trade_days'] >= pd.Timestamp('2020-01-01'), 'trade_days'].drop_duplicates().sort_values()

    # 5. 过滤行情数据到观察交易日
    eod = eod.dropna(subset=['s_info_windcode']).copy()
    eod = eod[eod['trade_dt'].isin(trade_dates)].copy()

    # 构建面板
    panel = eod[['s_info_windcode', 'trade_dt', 's_dq_close']].copy()
    panel.rename(columns={'s_info_windcode': 'instrument', 'trade_dt': 'date', 's_dq_close': 'CLOSE_PRICE'}, inplace=True)
    # 确保每个交易日和证券最多一行（去重）
    panel = panel.drop_duplicates(subset=['date', 'instrument'], keep='first')
    panel.sort_values(['date', 'instrument'], inplace=True)

    # 6. 处理分红事件
    div = div.dropna(subset=['s_info_windcode', 'ann_dt']).copy()
    # 只保留在观察期内可能影响分红窗口的事件（公告日 <= 最大交易日）
    max_date = trade_dates.max()
    div = div[div['ann_dt'] <= max_date].copy()

    div_events = div[['s_info_windcode', 'ann_dt', 'cash_dvd_per_sh_pre_tax']].copy()
    div_events['is_missing'] = div_events['cash_dvd_per_sh_pre_tax'].isna()
    # 对于缺失值，在累积和中按0处理，但记录缺失计数
    div_events['delta_value'] = div_events['cash_dvd_per_sh_pre_tax'].fillna(0.0)
    div_events['delta_missing'] = div_events['is_missing'].astype(int)

    # 创建事件开始和结束行（窗口为 [ann_dt, ann_dt + 12个月) ）
    start_events = div_events[['s_info_windcode', 'ann_dt', 'delta_value', 'delta_missing']].copy()
    start_events.rename(columns={'ann_dt': 'date'}, inplace=True)

    end_events = div_events[['s_info_windcode', 'ann_dt', 'delta_value', 'delta_missing']].copy()
    end_events['date'] = end_events['ann_dt'] + pd.DateOffset(months=12)
    end_events['delta_value'] = -end_events['delta_value']
    end_events['delta_missing'] = -end_events['delta_missing']
    end_events = end_events[['s_info_windcode', 'date', 'delta_value', 'delta_missing']]

    all_events = pd.concat([start_events, end_events], ignore_index=True)

    # 按证券和日期聚合变化量
    all_events = all_events.groupby(['s_info_windcode', 'date'], as_index=False)[['delta_value', 'delta_missing']].sum()

    # 计算累积和
    all_events.sort_values(['s_info_windcode', 'date'], inplace=True)
    all_events['cum_value'] = all_events.groupby('s_info_windcode')['delta_value'].cumsum()
    all_events['cum_missing'] = all_events.groupby('s_info_windcode')['delta_missing'].cumsum()

    cum_table = all_events[['s_info_windcode', 'date', 'cum_value', 'cum_missing']].copy()
    cum_table.rename(columns={'s_info_windcode': 'instrument'}, inplace=True)
    cum_table.sort_values(['date', 'instrument'], inplace=True)

    # 7. 将累积分红状态按公告日对齐到每个交易日
    merged = pd.merge_asof(
        panel.sort_values(['date', 'instrument']),
        cum_table.sort_values(['date', 'instrument']),
        on='date',
        by='instrument',
        direction='backward'
    )

    # 对于没有分红事件的证券/日期，累积值填0（无现金分红记录按0处理）
    merged['cum_value'] = merged['cum_value'].fillna(0.0)
    merged['cum_missing'] = merged['cum_missing'].fillna(0)

    # 计算过去12个月已公告现金分红每股合计
    # 若存在缺失分红字段的事件处于活跃窗口，则保留缺失
    merged['DIVIDEND_PER_SHARE'] = merged['cum_value'].mask(merged['cum_missing'] != 0)

    # 8. 计算股息率因子
    merged['factor'] = merged['DIVIDEND_PER_SHARE'] / merged['CLOSE_PRICE']
    # 处理除零和非有限值
    merged['factor'] = merged['factor'].replace([float('inf'), float('-inf')], float('nan'))

    # 9. 整理输出
    result = merged[['date', 'instrument', 'factor']].copy()
    result = result[result['date'] >= pd.Timestamp('2020-01-01')]
    result = result[result['date'].isin(trade_dates)]
    result.sort_values(['date', 'instrument'], inplace=True)
    result.reset_index(drop=True, inplace=True)

    return result
