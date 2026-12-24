# 逻辑构造；使用配套 Wind SQL 的输出。
# 假设/待确认：一致预期EPS_FY1/EPS_FY0取观察日可得的最新快照，不用全样本最新修正值回填。
# 假设/待确认：PE_FY1为正，非正或缺失时该股票当日不计算。
# 假设/待确认：EPS_FY0为零或负值时增速无经济意义，按缺失处理。
# 假设/待确认：一致预期更新稀疏，日变化主要来自P/E；不进行插值或填充。
# 假设/待确认：该因子衡量增长相对估值的覆盖能力，不构成收益保证。

import pandas as pd


def compute_EarningsGrowthValuationCoverage(df):
    """
    计算盈利增长对估值覆盖能力因子。

    公式：
        (CONSENSUS_EPS_FY1 / CONSENSUS_EPS_FY0 - 1) / PE_FY1
    其中：
        PE_FY1 = 当日收盘价 / CONSENSUS_EPS_FY1

    数据口径：
    - 一致预期使用 Wind AShareConsensusData，筛选年度口径（consen_data_cycle_typ == 'Y'），
      并分别取 s_est_yeartype 为 'FY1' 和 'FY0' 的 EPS 均值。
    - 观察日使用当日或之前最新一致预期快照，不使用未来数据回填。
    - FY1 报告期必须严格晚于观察日；FY0 必须为 FY1 的前一个财年。
    - EPS_FY0、EPS_FY1 均要求为正；PE_FY1 要求为正。
    - 不插值、不填充；缺失或非正分母保留 NaN。

    返回：
        日频 DataFrame，列：date, instrument, factor。
    """
    required_columns = {
        'AShareConsensusData': [
            's_info_windcode', 'est_dt', 'est_report_dt',
            's_est_yeartype', 'consen_data_cycle_typ', 'eps_avg'
        ],
        'AShareEODPrices': [
            's_info_windcode', 'trade_dt', 's_dq_close'
        ],
        'AShareCalendar': [
            'trade_days'
        ],
    }

    # 检查输入表与字段是否齐备
    for table, cols in required_columns.items():
        if table not in df:
            raise ValueError(f"缺少输入表: {table}")
        missing = [c for c in cols if c not in df[table].columns]
        if missing:
            raise ValueError(f"表 {table} 缺少必需列: {missing}")

    # 交易日历
    cal = df['AShareCalendar'].copy()
    cal['trade_days'] = pd.to_datetime(cal['trade_days'], errors='coerce').dt.normalize()
    cal = cal.dropna(subset=['trade_days'])
    trade_days = cal['trade_days'].drop_duplicates().sort_values().reset_index(drop=True)
    if trade_days.empty:
        return pd.DataFrame(columns=['date', 'instrument', 'factor'])

    # 行情数据
    eod = df['AShareEODPrices'].copy()
    eod = eod.dropna(subset=['s_info_windcode', 'trade_dt'])
    eod['s_info_windcode'] = eod['s_info_windcode'].astype(str)
    eod['trade_dt'] = pd.to_datetime(eod['trade_dt'], errors='coerce').dt.normalize()
    eod['s_dq_close'] = pd.to_numeric(eod['s_dq_close'], errors='coerce')
    eod = eod.dropna(subset=['trade_dt'])
    eod = eod.rename(columns={
        's_info_windcode': 'instrument',
        'trade_dt': 'date',
        's_dq_close': 'close'
    })
    # 严格使用传入的交易日历
    eod = eod[eod['date'].isin(trade_days)]
    if eod.empty:
        return pd.DataFrame(columns=['date', 'instrument', 'factor'])

    # 同一 date/instrument 若有多条不同收盘价，则视为口径不明确，置为 NaN
    price_grp = eod.groupby(['date', 'instrument'], as_index=False).agg(
        close=('close', 'first'),
        n_close=('close', 'nunique')
    )
    price_grp.loc[price_grp['n_close'] != 1, 'close'] = float('nan')
    panel = price_grp[['date', 'instrument', 'close']].copy()
    panel = panel.sort_values(['date', 'instrument']).reset_index(drop=True)

    # 一致预期数据
    cons = df['AShareConsensusData'].copy()
    cons = cons.dropna(subset=['s_info_windcode', 'est_dt'])
    cons['s_info_windcode'] = cons['s_info_windcode'].astype(str)
    cons['est_dt'] = pd.to_datetime(cons['est_dt'], errors='coerce').dt.normalize()
    cons['est_report_dt'] = pd.to_datetime(cons['est_report_dt'], errors='coerce').dt.normalize()
    cons['eps_avg'] = pd.to_numeric(cons['eps_avg'], errors='coerce')
    cons['yeartype'] = cons['s_est_yeartype'].astype(str).str.strip().str.upper()
    cons['cycle'] = cons['consen_data_cycle_typ'].astype(str).str.strip().str.upper()
    cons = cons.dropna(subset=['est_dt'])
    cons = cons.rename(columns={
        's_info_windcode': 'instrument',
        'est_dt': 'snap_dt',
        'est_report_dt': 'report_dt',
        'eps_avg': 'eps'
    })
    cons = cons[['instrument', 'snap_dt', 'report_dt', 'yeartype', 'cycle', 'eps']]

    # 筛选年度一致预期，并保留 FY0/FY1
    cons_ann = cons[(cons['cycle'] == 'Y') & (cons['yeartype'].isin(['FY0', 'FY1']))].copy()

    if cons_ann.empty:
        out = panel[['date', 'instrument']].copy()
        out['factor'] = float('nan')
        out = out.sort_values(['date', 'instrument']).reset_index(drop=True)
        return out[['date', 'instrument', 'factor']]

    # 同一快照同一财年类型若有多条不同 EPS 或报告期，视为口径不明确，置为 NaN
    grp = cons_ann.groupby(['instrument', 'snap_dt', 'yeartype'], as_index=False).agg(
        eps=('eps', 'first'),
        eps_nunique=('eps', 'nunique'),
        report_dt=('report_dt', 'first'),
        report_nunique=('report_dt', 'nunique')
    )
    grp.loc[grp['eps_nunique'] > 1, 'eps'] = float('nan')
    grp.loc[grp['report_nunique'] > 1, 'report_dt'] = pd.NaT

    # 透视为每个快照一行，包含 FY1/FY0 的 EPS 与报告期
    pivot = grp.pivot(
        index=['instrument', 'snap_dt'],
        columns='yeartype',
        values=['eps', 'report_dt']
    )
    pivot.columns = [f'{val}_{yt}' for val, yt in pivot.columns]
    pivot = pivot.reset_index()

    # 确保所需列存在
    for c in ['eps_FY0', 'eps_FY1', 'report_dt_FY0', 'report_dt_FY1']:
        if c not in pivot.columns:
            pivot[c] = float('nan') if 'eps' in c else pd.NaT

    pivot = pivot.rename(columns={
        'eps_FY0': 'eps_fy0',
        'eps_FY1': 'eps_fy1',
        'report_dt_FY0': 'report_dt_fy0',
        'report_dt_FY1': 'report_dt_fy1'
    })

    # 确保报告期为日期类型
    pivot['report_dt_fy0'] = pd.to_datetime(pivot['report_dt_fy0'], errors='coerce')
    pivot['report_dt_fy1'] = pd.to_datetime(pivot['report_dt_fy1'], errors='coerce')

    # 校验 FY0 是否为 FY1 的前一个财年
    yr_fy1 = pivot['report_dt_fy1'].dt.year
    yr_fy0 = pivot['report_dt_fy0'].dt.year
    adjacent = (
        (yr_fy1 == yr_fy0 + 1)
        & pivot['report_dt_fy1'].notna()
        & pivot['report_dt_fy0'].notna()
    )
    pivot.loc[~adjacent, 'eps_fy0'] = float('nan')

    # 转为数值
    pivot['eps_fy1'] = pd.to_numeric(pivot['eps_fy1'], errors='coerce')
    pivot['eps_fy0'] = pd.to_numeric(pivot['eps_fy0'], errors='coerce')

    snap = pivot[['instrument', 'snap_dt', 'eps_fy1', 'eps_fy0', 'report_dt_fy1']].copy()
    snap = snap.sort_values(['snap_dt', 'instrument']).reset_index(drop=True)

    # 为每个日频行情行匹配观察日可得的最新一致预期快照
    panel_sorted = panel.sort_values(['date', 'instrument']).reset_index(drop=True)
    merged = pd.merge_asof(
        panel_sorted,
        snap,
        left_on='date',
        right_on='snap_dt',
        by='instrument',
        direction='backward',
        allow_exact_matches=True
    )

    # FY1 报告期必须严格晚于观察日，确保其为前瞻财年
    fy1_future = merged['report_dt_fy1'] > merged['date']
    merged.loc[~fy1_future, 'eps_fy1'] = float('nan')

    # 计算因子
    close = merged['close']
    eps_fy1 = pd.to_numeric(merged['eps_fy1'], errors='coerce')
    eps_fy0 = pd.to_numeric(merged['eps_fy0'], errors='coerce')
    pe_fy1 = close / eps_fy1
    factor = (eps_fy1 / eps_fy0 - 1.0) / pe_fy1

    valid = (
        (close > 0)
        & (eps_fy1 > 0)
        & (eps_fy0 > 0)
        & (pe_fy1 > 0)
        & pe_fy1.notna()
    )
    factor = factor.where(valid)
    factor = factor.replace([float('inf'), float('-inf')], float('nan'))
    factor = pd.to_numeric(factor, errors='coerce')
    merged['factor'] = factor

    out = merged[['date', 'instrument', 'factor']].copy()
    out = out.sort_values(['date', 'instrument']).reset_index(drop=True)
    out = out.drop_duplicates(subset=['date', 'instrument'], keep='first')
    return out[['date', 'instrument', 'factor']]
