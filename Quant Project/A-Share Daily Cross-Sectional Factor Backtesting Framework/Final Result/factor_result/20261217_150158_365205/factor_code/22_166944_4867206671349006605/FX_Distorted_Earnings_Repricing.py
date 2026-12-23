# 逻辑构造；使用配套 Wind SQL 的输出。
# 假设/待确认：原文仅给出单一公司半年报案例；本因子将机制推广到有汇兑损益披露且能计算表观与核心利润增速差的 A 股公司。
# 假设/待确认：核心利润代理为归母净利润加回汇兑损益，未调整所得税、少数股东损益及其他非经常性项目；汇兑损益正数表示损失、负数表示收益。
# 假设/待确认：要求上年同期归母净利润和上年同期加回汇兑损益后的核心利润均为正，以避免增速分母符号造成不可比；不满足时因子缺失。
# 假设/待确认：公告后负向超额收益被解释为市场可能过度反应表观利润下滑，这是原文未直接验证的研究假设，不是原文事实。
# 假设/待确认：事件窗口采用公告后 60 个交易日为研究约定；窗口外不更新信号，因子缺失。
# 假设/待确认：超额收益基准为每日等权截面平均收益，不采用行业中性化或指数基准；这是统一且可逐股计算的简单约定。
# 假设/待确认：Wind 表索引未提供日频汇率表，因此不直接构造日频汇率冲击乘以敞口，而使用公告后市场相对收益作为日频重定价观测；汇兑扰动由低频披露识别。
# 假设/待确认：财务数据必须按观察日已披露版本对齐；若报告期、汇兑损益或实际披露日期缺失，该股票当日因子缺失。
# 假设/待确认：不把案例公司、行业或具体汇兑损失金额作为筛选条件、常量或缺失替代值。

import pandas as pd

def compute_FX_Distorted_Earnings_Repricing(df):
    """
    计算 FX_Distorted_Earnings_Repricing 因子。

    因子定义：
        MAX(0, (NET_PROFIT_CURRENT + FX_LOSS_CURRENT)
                / (NET_PROFIT_PRIOR_YOY + FX_LOSS_PRIOR_YOY)
                - NET_PROFIT_CURRENT / NET_PROFIT_PRIOR_YOY)
        * (-EXCESS_CAR_SINCE_EVENT(STOCK_RET, EVENT_DATE))

    其中：
        - 最新报告期按归母净利润的实际披露日期确定；同一报告期的汇兑损益若在观察日
          尚未披露或缺失，则因子缺失，不回退到更早报告期。
        - 上年同期使用相同会计口径，且两个输入在观察日均已可得。
        - 上一年同期归母净利润和加回汇兑损益后的核心利润均须为正。
        - 事件后累计超额收益窗口为公告后第一个交易日至观察日，最多 60 个交易日。
        - 市场基准为每日等权截面平均收益。
        - 停牌或交易状态异常日的个股收益视为缺失，不进入窗口累计。
        - 输出日频，仅保留 2020-01-01 起的 A 股交易日。
    """
    # 1. 显式声明所需表与列，并检查完整性
    required_columns = {
        'AShareIncome': [
            's_info_windcode', 'report_period', 'statement_type', 'ann_dt',
            'actual_ann_dt', 'opdate', 'net_profit_excl_min_int_inc'
        ],
        'AShareFinancialExpense': [
            's_info_windcode', 'report_period', 'statement_typecode', 'ann_dt',
            'opdate', 's_stmnote_exch'
        ],
        'AShareIssuingDatePredict': [
            's_info_windcode', 'report_period', 'ann_dt', 'opdate',
            's_stm_predict_issuingdate', 's_stm_actual_issuingdate',
            's_stm_correct_issuingdate', 's_stm_correct_num'
        ],
        'AShareEODPrices': [
            's_info_windcode', 'trade_dt', 's_dq_adjclose', 's_dq_tradestatus'
        ],
        'AShareCalendar': ['trade_days']
    }
    for table, cols in required_columns.items():
        if table not in df:
            raise ValueError(f"缺少表：{table}")
        missing = [c for c in cols if c not in df[table].columns]
        if missing:
            raise ValueError(f"表 {table} 缺少列：{missing}")

    # 独立副本，避免修改传入数据
    inc = df['AShareIncome'].copy()
    fx = df['AShareFinancialExpense'].copy()
    idp = df['AShareIssuingDatePredict'].copy()
    eod = df['AShareEODPrices'].copy()
    cal = df['AShareCalendar'].copy()

    def to_date(s):
        """将字符串、整数或日期型字段统一转换为 pandas 日期。"""
        return pd.to_datetime(s.astype('string'), errors='coerce')

    # 2. 交易日历（仅保留 2020-01-01 起的 A 股交易日）
    cal['trade_days'] = to_date(cal['trade_days'])
    cal = cal[cal['trade_days'].notna() & (cal['trade_days'] >= pd.Timestamp('2020-01-01'))]
    trade_days = cal['trade_days'].drop_duplicates().sort_values().reset_index(drop=True)
    if trade_days.empty:
        return pd.DataFrame(columns=['date', 'instrument', 'factor'])
    n_cal = len(trade_days)
    cal_dates = pd.DatetimeIndex(trade_days)

    # 3. 归母净利润表：按 Wind 约定 1 为合并报表口径
    inc['actual_ann_dt'] = to_date(inc['actual_ann_dt'])
    inc['report_period'] = to_date(inc['report_period'])
    inc['net_profit_excl_min_int_inc'] = pd.to_numeric(
        inc['net_profit_excl_min_int_inc'], errors='coerce'
    )
    inc_stmt = inc['statement_type'].astype('string').str.strip().str.replace(r'\.0$', '', regex=True)
    inc = inc[inc_stmt.eq('1')].copy()
    inc = inc[
        inc['actual_ann_dt'].notna()
        & inc['report_period'].notna()
        & inc['net_profit_excl_min_int_inc'].notna()
    ].copy()
    inc = inc.rename(columns={'s_info_windcode': 'instrument'})
    inc = inc.sort_values(['instrument', 'report_period', 'actual_ann_dt']).drop_duplicates(
        ['instrument', 'report_period', 'actual_ann_dt'], keep='last'
    )
    inc = inc[['instrument', 'report_period', 'actual_ann_dt', 'net_profit_excl_min_int_inc']]

    # 4. 汇兑损益表：按 Wind 约定 1 为合并报表口径
    fx['ann_dt'] = to_date(fx['ann_dt'])
    fx['report_period'] = to_date(fx['report_period'])
    fx['s_stmnote_exch'] = pd.to_numeric(fx['s_stmnote_exch'], errors='coerce')
    fx_stmt = fx['statement_typecode'].astype('string').str.strip().str.replace(r'\.0$', '', regex=True)
    fx = fx[fx_stmt.eq('1')].copy()
    fx = fx[
        fx['ann_dt'].notna()
        & fx['report_period'].notna()
        & fx['s_stmnote_exch'].notna()
    ].copy()
    fx = fx.rename(columns={'s_info_windcode': 'instrument'})
    fx = fx.sort_values(['instrument', 'report_period', 'ann_dt']).drop_duplicates(
        ['instrument', 'report_period', 'ann_dt'], keep='last'
    )
    fx = fx[['instrument', 'report_period', 'ann_dt', 's_stmnote_exch']]

    # 5. 实际披露日期（EVENT_DATE）
    idp['report_period'] = to_date(idp['report_period'])
    idp['s_stm_actual_issuingdate'] = to_date(idp['s_stm_actual_issuingdate'])
    idp = idp[
        idp['report_period'].notna() & idp['s_stm_actual_issuingdate'].notna()
    ].copy()
    idp = idp.rename(columns={'s_info_windcode': 'instrument'})
    event_df = idp.groupby(
        ['instrument', 'report_period'], as_index=False
    )['s_stm_actual_issuingdate'].max()
    event_df = event_df.rename(columns={'s_stm_actual_issuingdate': 'event_date'})

    # 6. 日行情与个股收益
    eod['trade_dt'] = to_date(eod['trade_dt'])
    eod['s_dq_adjclose'] = pd.to_numeric(eod['s_dq_adjclose'], errors='coerce')
    eod = eod[
        eod['trade_dt'].notna() & (eod['trade_dt'] >= pd.Timestamp('2020-01-01'))
    ].copy()
    eod = eod[eod['trade_dt'].isin(trade_days)].copy()
    eod = eod.rename(columns={'s_info_windcode': 'instrument'})

    # 交易状态：Wind 约定 1 为正常交易，其余（含停牌、缺失）不参与收益计算
    status_str = eod['s_dq_tradestatus'].astype('string').str.strip().str.replace(r'\.0$', '', regex=True)
    eod['is_normal_trade'] = status_str.eq('1')
    eod = eod.sort_values(['instrument', 'trade_dt']).drop_duplicates(
        ['instrument', 'trade_dt'], keep='last'
    )
    eod['prev_adjclose'] = eod.groupby('instrument')['s_dq_adjclose'].shift(1)
    eod['STOCK_RET'] = eod['s_dq_adjclose'] / eod['prev_adjclose'] - 1
    eod['STOCK_RET'] = eod['STOCK_RET'].replace([float('inf'), float('-inf')], float('nan'))
    eod.loc[~eod['is_normal_trade'], 'STOCK_RET'] = float('nan')
    eod.loc[eod['prev_adjclose'].isna() | (eod['prev_adjclose'] <= 0), 'STOCK_RET'] = float('nan')
    stock_ret_df = eod[['instrument', 'trade_dt', 'STOCK_RET']].rename(
        columns={'trade_dt': 'date'}
    )

    # 7. 构建日频面板（交易日 × 股票池）
    instruments = eod['instrument'].unique()
    if len(instruments) == 0:
        return pd.DataFrame(columns=['date', 'instrument', 'factor'])

    cal_df = pd.DataFrame({'date': trade_days, 'date_idx': range(n_cal)})
    panel = pd.MultiIndex.from_product(
        [trade_days, instruments], names=['date', 'instrument']
    ).to_frame(index=False)
    panel = panel.merge(cal_df, on='date', how='left')
    panel = panel.merge(stock_ret_df, on=['date', 'instrument'], how='left')

    # 每日等权截面平均收益
    mkt_ret = stock_ret_df.groupby('date', as_index=False)['STOCK_RET'].mean().rename(
        columns={'STOCK_RET': 'mkt_ret'}
    )
    panel = panel.merge(mkt_ret, on='date', how='left')
    panel = panel.sort_values(['date', 'instrument']).reset_index(drop=True)
    panel['_row_id'] = range(len(panel))

    # 8. 按净利润披露确定最新报告期
    inc_sorted = inc.sort_values(['actual_ann_dt', 'instrument']).copy()
    panel_sorted = panel.sort_values(['date', 'instrument']).copy()
    panel_sorted = pd.merge_asof(
        panel_sorted,
        inc_sorted[['actual_ann_dt', 'instrument', 'report_period', 'net_profit_excl_min_int_inc']],
        left_on='date',
        right_on='actual_ann_dt',
        by='instrument',
        direction='backward'
    )
    panel_sorted = panel_sorted.rename(columns={
        'report_period': 'current_report_period',
        'net_profit_excl_min_int_inc': 'current_net_profit'
    })
    panel_sorted = panel_sorted.drop(columns=['actual_ann_dt'])
    panel = panel.merge(
        panel_sorted[['_row_id', 'current_report_period', 'current_net_profit']],
        on='_row_id', how='left'
    )

    # 9. 当前期汇兑损益（同一报告期，观察日当时可得的最新版本）
    mask_cur = panel['current_report_period'].notna()
    if mask_cur.any():
        left_cur = panel.loc[
            mask_cur, ['_row_id', 'date', 'instrument', 'current_report_period']
        ].copy()
        left_cur = left_cur.rename(columns={'current_report_period': 'report_period'})
        left_cur = left_cur.sort_values(['date', 'instrument', 'report_period'])
        right_fx = fx.sort_values(['ann_dt', 'instrument', 'report_period']).copy()
        cur_fx = pd.merge_asof(
            left_cur,
            right_fx,
            left_on='date',
            right_on='ann_dt',
            by=['instrument', 'report_period'],
            direction='backward'
        )
        cur_fx = cur_fx[['_row_id', 's_stmnote_exch']].rename(
            columns={'s_stmnote_exch': 'current_fx_loss'}
        )
        panel = panel.merge(cur_fx, on='_row_id', how='left')
    else:
        panel['current_fx_loss'] = float('nan')

    # 10. 上年同期报告期
    panel['prior_report_period'] = panel['current_report_period'] - pd.DateOffset(years=1)
    mask_prior = panel['prior_report_period'].notna()

    # 上年同期归母净利润
    if mask_prior.any():
        left_prior = panel.loc[
            mask_prior, ['_row_id', 'date', 'instrument', 'prior_report_period']
        ].copy()
        left_prior = left_prior.rename(columns={'prior_report_period': 'report_period'})
        left_prior = left_prior.sort_values(['date', 'instrument', 'report_period'])
        right_inc = inc.sort_values(['actual_ann_dt', 'instrument', 'report_period']).copy()
        prior_net = pd.merge_asof(
            left_prior,
            right_inc,
            left_on='date',
            right_on='actual_ann_dt',
            by=['instrument', 'report_period'],
            direction='backward'
        )
        prior_net = prior_net[['_row_id', 'net_profit_excl_min_int_inc']].rename(
            columns={'net_profit_excl_min_int_inc': 'prior_net_profit'}
        )
        panel = panel.merge(prior_net, on='_row_id', how='left')
    else:
        panel['prior_net_profit'] = float('nan')

    # 上年同期汇兑损益
    if mask_prior.any():
        left_prior_fx = panel.loc[
            mask_prior, ['_row_id', 'date', 'instrument', 'prior_report_period']
        ].copy()
        left_prior_fx = left_prior_fx.rename(columns={'prior_report_period': 'report_period'})
        left_prior_fx = left_prior_fx.sort_values(['date', 'instrument', 'report_period'])
        right_fx = fx.sort_values(['ann_dt', 'instrument', 'report_period']).copy()
        prior_fx = pd.merge_asof(
            left_prior_fx,
            right_fx,
            left_on='date',
            right_on='ann_dt',
            by=['instrument', 'report_period'],
            direction='backward'
        )
        prior_fx = prior_fx[['_row_id', 's_stmnote_exch']].rename(
            columns={'s_stmnote_exch': 'prior_fx_loss'}
        )
        panel = panel.merge(prior_fx, on='_row_id', how='left')
    else:
        panel['prior_fx_loss'] = float('nan')

    # 11. 关联最新报告期的实际披露日期
    panel = panel.merge(
        event_df,
        left_on=['instrument', 'current_report_period'],
        right_on=['instrument', 'report_period'],
        how='left'
    )
    panel = panel.drop(columns=['report_period'])

    # 12. 计算表观利润增速与加回汇兑后的核心利润增速之差
    for col in ['current_net_profit', 'current_fx_loss', 'prior_net_profit', 'prior_fx_loss']:
        panel[col] = pd.to_numeric(panel[col], errors='coerce')

    valid_fin = panel[
        ['current_net_profit', 'current_fx_loss', 'prior_net_profit', 'prior_fx_loss']
    ].notna().all(axis=1)
    prior_net = panel['prior_net_profit']
    prior_core = panel['prior_net_profit'] + panel['prior_fx_loss']
    valid_denom = (prior_net > 0) & (prior_core > 0)
    current_core = panel['current_net_profit'] + panel['current_fx_loss']

    growth_diff = pd.Series(float('nan'), index=panel.index, dtype='float64')
    valid_mask = valid_fin & valid_denom
    if valid_mask.any():
        growth_diff.loc[valid_mask] = (
            current_core.loc[valid_mask] / prior_core.loc[valid_mask]
            - panel.loc[valid_mask, 'current_net_profit'] / panel.loc[valid_mask, 'prior_net_profit']
        )
    panel['max_growth'] = growth_diff.clip(lower=0)

    # 13. 计算事件后累计超额收益 EXCESS_CAR_SINCE_EVENT
    panel['s0_idx'] = -1
    mask_event = panel['event_date'].notna() & (panel['event_date'] >= cal_dates[0])
    if mask_event.any():
        s0_vals = cal_dates.searchsorted(
            panel.loc[mask_event, 'event_date'].values, side='right'
        )
        panel.loc[mask_event, 's0_idx'] = s0_vals

    # 按证券和交易日排序，计算累计乘积与缺失计数
    panel = panel.sort_values(['instrument', 'date_idx']).reset_index(drop=True)
    panel['ret_plus1'] = 1 + panel['STOCK_RET']
    panel['ret_plus1_filled'] = panel['ret_plus1'].fillna(1.0)
    panel['cum_prod'] = panel.groupby('instrument')['ret_plus1_filled'].cumprod()
    panel['is_missing'] = panel['STOCK_RET'].isna().astype(int)
    panel['missing_cum'] = panel.groupby('instrument')['is_missing'].cumsum()

    # 市场基准累计乘积与缺失计数
    mkt_df = panel[['date_idx', 'mkt_ret']].drop_duplicates('date_idx').sort_values('date_idx').copy()
    mkt_df['mkt_plus1_filled'] = (1 + mkt_df['mkt_ret']).fillna(1.0)
    mkt_df['mkt_cum_prod'] = mkt_df['mkt_plus1_filled'].cumprod()
    mkt_df['mkt_is_missing'] = mkt_df['mkt_ret'].isna().astype(int)
    mkt_df['mkt_missing_cum'] = mkt_df['mkt_is_missing'].cumsum()
    panel = panel.merge(
        mkt_df[['date_idx', 'mkt_cum_prod', 'mkt_missing_cum']],
        on='date_idx', how='left'
    )

    # 查找窗口起点前一日（s0_idx - 1）的累计值
    panel['prev_idx'] = panel['s0_idx'] - 1
    cum_lookup = panel[['instrument', 'date_idx', 'cum_prod', 'missing_cum']].copy()
    panel['cum_prod_prev'] = float('nan')
    panel['missing_prev'] = float('nan')
    mask_prev = panel['prev_idx'] >= 0
    if mask_prev.any():
        prev_df = panel.loc[mask_prev, ['_row_id', 'instrument', 'prev_idx']].copy()
        prev_df = prev_df.rename(columns={'prev_idx': 'date_idx'})
        prev_vals = prev_df.merge(cum_lookup, on=['instrument', 'date_idx'], how='left')
        prev_vals.index = prev_df.index
        panel.loc[mask_prev, 'cum_prod_prev'] = prev_vals['cum_prod']
        panel.loc[mask_prev, 'missing_prev'] = prev_vals['missing_cum']
    panel.loc[panel['prev_idx'] < 0, 'cum_prod_prev'] = 1.0
    panel.loc[panel['prev_idx'] < 0, 'missing_prev'] = 0

    # 个股窗口累计收益
    panel['window_missing'] = panel['missing_cum'] - panel['missing_prev']
    panel['stock_cum'] = panel['cum_prod'] / panel['cum_prod_prev'] - 1
    panel.loc[panel['window_missing'] > 0, 'stock_cum'] = float('nan')

    # 市场基准窗口累计收益
    mkt_lookup = mkt_df[['date_idx', 'mkt_cum_prod', 'mkt_missing_cum']].copy()
    panel['mkt_cum_prod_prev'] = float('nan')
    panel['mkt_missing_prev'] = float('nan')
    if mask_prev.any():
        prev_mkt_df = panel.loc[mask_prev, ['_row_id', 'prev_idx']].copy()
        prev_mkt_df = prev_mkt_df.rename(columns={'prev_idx': 'date_idx'})
        prev_mkt_vals = prev_mkt_df.merge(mkt_lookup, on='date_idx', how='left')
        prev_mkt_vals.index = prev_mkt_df.index
        panel.loc[mask_prev, 'mkt_cum_prod_prev'] = prev_mkt_vals['mkt_cum_prod']
        panel.loc[mask_prev, 'mkt_missing_prev'] = prev_mkt_vals['mkt_missing_cum']
    panel.loc[panel['prev_idx'] < 0, 'mkt_cum_prod_prev'] = 1.0
    panel.loc[panel['prev_idx'] < 0, 'mkt_missing_prev'] = 0

    panel['mkt_window_missing'] = panel['mkt_missing_cum'] - panel['mkt_missing_prev']
    panel['mkt_cum'] = panel['mkt_cum_prod'] / panel['mkt_cum_prod_prev'] - 1
    panel.loc[panel['mkt_window_missing'] > 0, 'mkt_cum'] = float('nan')

    # 有效窗口：事件后第一个交易日至观察日，最多 60 个交易日
    valid_window = (
        (panel['s0_idx'] >= 0)
        & (panel['s0_idx'] < n_cal)
        & (panel['date_idx'] >= panel['s0_idx'])
        & (panel['date_idx'] < panel['s0_idx'] + 60)
    )
    panel['excess'] = panel['stock_cum'] - panel['mkt_cum']
    panel.loc[~valid_window, 'excess'] = float('nan')

    # 14. 最终因子
    panel['factor'] = panel['max_growth'] * (-panel['excess'])
    panel['factor'] = panel['factor'].replace([float('inf'), float('-inf')], float('nan'))
    panel['factor'] = pd.to_numeric(panel['factor'], errors='coerce')

    # 15. 输出
    result = panel[['date', 'instrument', 'factor']].copy()
    result = result.drop_duplicates(['date', 'instrument'])
    result = result.sort_values(['date', 'instrument']).reset_index(drop=True)
    return result
