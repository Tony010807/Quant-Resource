# 逻辑构造；使用配套 Wind SQL 的输出。
# 假设/待确认：研报未提供设备订单或下游纺织印花需求的日频数据，本因子使用一致预期营业收入修正作为设备销售收入和需求变化的可观测日频代理，未把代理写成原文事实
# 假设/待确认：20个交易日窗口是研究约定，用于捕捉约一个月的预期修正，原文未指定该窗口
# 假设/待确认：一致预期数据的更新频率和覆盖度由数据源决定；无分析师覆盖、历史快照不足或基期非正的股票当日缺失
# 假设/待确认：未按行业或原文公司筛选，因子值仅由各股自身收入预期修正产生；行业属性不进入公式
# 假设/待确认：预期方向假设收入预期上调对应正向未来收益，该假设需样本外检验，本文不提供回测证据

import pandas as pd


def compute_DemandDrivenRevenueForecastRevision(df):
    """
    计算需求驱动的营业收入预测修正因子。

    因子定义：
        (当前会计年度营业收入一致预测均值 - 20个交易日前同口径预测值)
        / 20个交易日前同口径预测值

    数据口径：
        - 使用 AShareConsensusData 中 est_dt 作为预测可得日期，仅读取 est_dt >= 2020-01-01 的记录。
        - 通过 est_report_dt 识别年度预测（12月31日）并提取会计年度，不猜测枚举值。
        - 对每个观察日，取该日所处会计年度的最新可得一致预测均值。
        - 20个交易日前同口径预测值：在同一证券、同一会计年度下，
          取观察日往前20个交易日当日可获得的最新预测。
        - 分母小于等于0或缺失时因子为 NaN。
        - 不使用未来信息；日频快照按最新可得值自然延续，不插值、不人为制造变化。
    """
    # 显式声明所需字段，覆盖方案交付的全部表和列
    required_columns = {
        'AShareConsensusData': [
            's_info_windcode', 'est_dt', 'est_report_dt', 's_est_yeartype',
            'consen_data_cycle_typ', 'main_bus_inc_avg', 'opdate'
        ],
        'AShareCalendar': ['trade_days'],
    }

    for table, cols in required_columns.items():
        if table not in df:
            raise KeyError(f"缺少表: {table}")
        missing = [c for c in cols if c not in df[table].columns]
        if missing:
            raise KeyError(f"表 {table} 缺少列: {missing}")

    def _parse_date(s):
        s = pd.to_datetime(s, errors='coerce')
        if getattr(s.dt, 'tz', None) is not None:
            s = s.dt.tz_localize(None)
        return s.dt.normalize()

    # 使用独立工作表，保持传入数据不变
    cal = df['AShareCalendar'].copy()
    cons = df['AShareConsensusData'].copy()

    # 建立日频交易日序列
    cal['trade_days'] = _parse_date(cal['trade_days'])
    trade_days = cal['trade_days'].dropna().drop_duplicates().sort_values()
    trade_days = trade_days[trade_days >= pd.Timestamp('2020-01-01')].reset_index(drop=True)
    if trade_days.empty:
        return pd.DataFrame(columns=['date', 'instrument', 'factor'])

    # 一致预期数据清洗
    cons['est_dt'] = _parse_date(cons['est_dt'])
    cons['est_report_dt'] = _parse_date(cons['est_report_dt'])
    cons['main_bus_inc_avg'] = pd.to_numeric(cons['main_bus_inc_avg'], errors='coerce')

    # 2020-01-01 之前的记录不读取
    cons = cons[
        cons['est_dt'].notna()
        & (cons['est_dt'] >= pd.Timestamp('2020-01-01'))
        & cons['main_bus_inc_avg'].notna()
    ].copy()

    if cons.empty:
        return pd.DataFrame(columns=['date', 'instrument', 'factor'])

    instruments = cons['s_info_windcode'].dropna().unique()
    if len(instruments) == 0:
        return pd.DataFrame(columns=['date', 'instrument', 'factor'])

    # 年度预测：会计年度末为12月31日。不猜测枚举值，直接用报告期日期识别。
    cons = cons[cons['est_report_dt'].notna()].copy()
    cons = cons[
        (cons['est_report_dt'].dt.month == 12)
        & (cons['est_report_dt'].dt.day == 31)
    ].copy()

    if cons.empty:
        panel = pd.MultiIndex.from_product(
            [trade_days, instruments], names=['date', 'instrument']
        ).to_frame(index=False)
        panel['factor'] = float('nan')
        return panel[['date', 'instrument', 'factor']]

    cons['fiscal_year'] = cons['est_report_dt'].dt.year
    cons['avail_date'] = cons['est_dt']
    cons['instrument'] = cons['s_info_windcode']

    # 同一证券、会计年度、可得日期上若有多条记录，取均值作为一致预测值
    events = (
        cons.groupby(['instrument', 'fiscal_year', 'avail_date'], as_index=False)
        ['main_bus_inc_avg']
        .mean()
        .rename(columns={'main_bus_inc_avg': 'CONSENSUS_REVENUE_FORECAST'})
    )
    events = events.sort_values(['avail_date', 'instrument', 'fiscal_year']).reset_index(drop=True)

    # 构建日频面板
    panel = pd.MultiIndex.from_product(
        [trade_days, instruments], names=['date', 'instrument']
    ).to_frame(index=False)
    panel['fiscal_year'] = panel['date'].dt.year

    # 当前观察日：该日所属会计年度的最新可得预测
    panel_sorted = panel.sort_values(['date', 'instrument', 'fiscal_year']).reset_index(drop=True)
    current_merged = pd.merge_asof(
        panel_sorted,
        events,
        left_on='date',
        right_on='avail_date',
        by=['instrument', 'fiscal_year'],
        direction='backward',
        allow_exact_matches=True,
    )
    current_merged = current_merged.rename(
        columns={'CONSENSUS_REVENUE_FORECAST': 'CURRENT_FORECAST'}
    )
    current_merged = current_merged[['date', 'instrument', 'fiscal_year', 'CURRENT_FORECAST']]

    # 20个交易日前的日期映射
    td = pd.Series(trade_days.values)
    lag_dates = td.shift(20)
    lag_date_map = pd.Series(lag_dates.values, index=td.values)

    panel['lag_date'] = panel['date'].map(lag_date_map)

    # 20个交易日前：同一证券、同一会计年度的最新可得预测
    lag_panel = panel[['date', 'instrument', 'fiscal_year', 'lag_date']].copy()
    lag_panel = lag_panel.dropna(subset=['lag_date'])
    lag_panel_sorted = lag_panel.sort_values(
        ['lag_date', 'instrument', 'fiscal_year']
    ).reset_index(drop=True)

    events_lag = (
        events.rename(columns={'CONSENSUS_REVENUE_FORECAST': 'LAG_FORECAST'})
        .sort_values(['avail_date', 'instrument', 'fiscal_year'])
        .reset_index(drop=True)
    )
    lag_merged = pd.merge_asof(
        lag_panel_sorted,
        events_lag,
        left_on='lag_date',
        right_on='avail_date',
        by=['instrument', 'fiscal_year'],
        direction='backward',
        allow_exact_matches=True,
    )
    lag_merged = lag_merged[['date', 'instrument', 'fiscal_year', 'LAG_FORECAST']]

    # 合并当前值与滞后值
    panel_combined = pd.merge(
        current_merged,
        lag_merged,
        on=['date', 'instrument', 'fiscal_year'],
        how='left',
    )

    cur = panel_combined['CURRENT_FORECAST']
    lag = panel_combined['LAG_FORECAST']
    factor = (cur - lag) / lag
    # 分母必须为正
    factor = factor.where(lag > 0)
    # 非有限值转为 NaN
    factor = factor.replace([float('inf'), float('-inf')], float('nan'))

    panel_combined['factor'] = factor
    out = panel_combined[['date', 'instrument', 'factor']].copy()
    out = out.sort_values(['date', 'instrument']).reset_index(drop=True)
    return out
