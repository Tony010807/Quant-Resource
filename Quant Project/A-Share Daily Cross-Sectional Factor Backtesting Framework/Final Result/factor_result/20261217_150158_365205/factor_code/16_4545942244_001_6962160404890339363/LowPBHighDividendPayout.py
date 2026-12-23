# 逻辑构造；使用配套 Wind SQL 的输出。
# 假设/待确认：原文为港股公司的低PB、高股息及前瞻分红承诺；A股缺少统一的前瞻分红承诺字段，因此以已公告现金分红和实际分红比例作为分红可信度的可观测代理，不等同于原文的前瞻承诺。
# 假设/待确认：若观察日前无现金分红公告，按现金分红为0处理；若TTM归母净利润非正，则分红比例无经济意义，该股票当日因子值缺失。
# 假设/待确认：PB和收盘价来自日行情与估值表，财务与分红字段必须按公告日对齐，禁止用全样本最新修正值回填。
# 假设/待确认：CS_RANK仅作横截面可比化处理，不改变低PB、高股息和分红比例的方向；并列值取平均排名。

import pandas as pd


def compute_LowPBHighDividendPayout(df):
    """
    计算低PB、高股息与现金分红比例综合因子 LowPBHighDividendPayout。

    公式：
        CS_RANK(CASH_DIVIDEND_PER_SHARE_TTM / CLOSE_PRICE)
        + CS_RANK(-PB_LF)
        + CS_RANK(CASH_DIVIDEND_PER_SHARE_TTM * TOTAL_SHARES / NET_PROFIT_TTM)

    说明：
        1. CASH_DIVIDEND_PER_SHARE_TTM 为观察日前最近12个月已公告的每股现金分红之和。
           同一证券同一报告期存在多版本公告时，仅使用观察日当时已公告的最新版本；
           无有效分红公告时按0处理。
        2. CLOSE_PRICE、PB_LF 使用观察日行情与估值数据。
        3. TOTAL_SHARES 使用公告日不晚于观察日的最新总股本快照。
        4. NET_PROFIT_TTM 使用观察日可得的TTM归母净利润，仅对正净利润样本计算分红比例。
        5. 每个交易日按全市场非缺失样本做升序百分位排名，并列取平均；因子为三项排名之和。
        6. 仅输出2020-01-01起的A股交易日。为正确对齐观察日快照，允许读取2020年前的分红公告
           和股本公告，但仅用于观察日当时可得的最新值，不回填未来数据。
    """
    required_columns = {
        'AShareDividend': [
            's_info_windcode', 'ann_dt', 'report_period',
            'cash_dvd_per_sh_pre_tax', 's_div_progress'
        ],
        'AShareEODPrices': ['s_info_windcode', 'trade_dt', 's_dq_close'],
        'AShareEODDerivativeIndicator': [
            's_info_windcode', 'trade_dt', 's_val_pb_new',
            'net_profit_parent_comp_ttm'
        ],
        'AShareCapitalization': ['s_info_windcode', 'ann_dt', 'tot_shr'],
        'AShareCalendar': ['trade_days']
    }

    for table, cols in required_columns.items():
        if table not in df:
            raise ValueError(f"缺少表: {table}")
        missing = [c for c in cols if c not in df[table].columns]
        if missing:
            raise ValueError(f"表 {table} 缺少列: {missing}")

    start_date = pd.Timestamp('2020-01-01')
    empty_result = pd.DataFrame(columns=['date', 'instrument', 'factor'])

    # 交易日历
    calendar = df['AShareCalendar'].copy()
    calendar['trade_days'] = pd.to_datetime(
        calendar['trade_days'], errors='coerce'
    ).dt.normalize()
    calendar = calendar.dropna(subset=['trade_days'])
    calendar = calendar.drop_duplicates(
        subset=['trade_days']
    ).sort_values('trade_days')

    # 日行情
    prices = df['AShareEODPrices'].copy()
    prices['trade_dt'] = pd.to_datetime(
        prices['trade_dt'], errors='coerce'
    ).dt.normalize()
    prices['s_dq_close'] = pd.to_numeric(prices['s_dq_close'], errors='coerce')
    prices = prices.dropna(subset=['s_info_windcode', 'trade_dt'])
    prices = prices.sort_values(
        ['trade_dt', 's_info_windcode']
    ).drop_duplicates(
        subset=['trade_dt', 's_info_windcode'], keep='last'
    )

    # 日估值与TTM归母净利润
    deriv = df['AShareEODDerivativeIndicator'].copy()
    deriv['trade_dt'] = pd.to_datetime(
        deriv['trade_dt'], errors='coerce'
    ).dt.normalize()
    deriv['s_val_pb_new'] = pd.to_numeric(
        deriv['s_val_pb_new'], errors='coerce'
    )
    deriv['net_profit_parent_comp_ttm'] = pd.to_numeric(
        deriv['net_profit_parent_comp_ttm'], errors='coerce'
    )
    deriv = deriv.dropna(subset=['s_info_windcode', 'trade_dt'])
    deriv = deriv.sort_values(
        ['trade_dt', 's_info_windcode']
    ).drop_duplicates(
        subset=['trade_dt', 's_info_windcode'], keep='last'
    )

    # 确定日频观察终点，不扩展到未来日期
    daily_dates = pd.concat(
        [
            prices.loc[prices['trade_dt'] >= start_date, ['trade_dt']],
            deriv.loc[deriv['trade_dt'] >= start_date, ['trade_dt']],
        ],
        ignore_index=True,
    ).dropna()

    if daily_dates.empty:
        return empty_result

    max_daily_date = daily_dates['trade_dt'].max()
    if pd.isna(max_daily_date) or max_daily_date < start_date:
        return empty_result

    cal_series = calendar.loc[
        (calendar['trade_days'] >= start_date) &
        (calendar['trade_days'] <= max_daily_date),
        'trade_days',
    ].drop_duplicates().sort_values()
    cal_dates = pd.DatetimeIndex(cal_series.to_numpy())

    if len(cal_dates) == 0:
        return empty_result

    # 证券范围由观察期内实际出现的A股日行情或日估值记录确定
    daily_union = pd.concat(
        [
            prices.loc[
                (prices['trade_dt'] >= start_date) &
                (prices['trade_dt'] <= max_daily_date),
                ['s_info_windcode', 'trade_dt'],
            ],
            deriv.loc[
                (deriv['trade_dt'] >= start_date) &
                (deriv['trade_dt'] <= max_daily_date),
                ['s_info_windcode', 'trade_dt'],
            ],
        ],
        ignore_index=True,
    )
    daily_union = daily_union.dropna(
        subset=['s_info_windcode', 'trade_dt']
    ).drop_duplicates()

    if daily_union.empty:
        return empty_result

    bounds = daily_union.groupby(
        's_info_windcode'
    )['trade_dt'].agg(['min', 'max']).reset_index()
    bounds.columns = ['instrument', 'min_date', 'max_date']

    # 在每只证券的首末出现日之间，保留交易日历中的每个交易日
    cal_df = pd.DataFrame({'date': cal_dates})
    panel = bounds.merge(cal_df, how='cross')
    panel = panel[
        (panel['date'] >= panel['min_date']) &
        (panel['date'] <= panel['max_date'])
    ][['date', 'instrument']].copy()
    panel = panel.drop_duplicates(
        subset=['date', 'instrument']
    ).sort_values(
        ['date', 'instrument']
    ).reset_index(drop=True)

    prices_ren = prices[['trade_dt', 's_info_windcode', 's_dq_close']].rename(
        columns={
            'trade_dt': 'date',
            's_info_windcode': 'instrument',
            's_dq_close': 'close',
        }
    )

    deriv_ren = deriv[
        ['trade_dt', 's_info_windcode', 's_val_pb_new',
         'net_profit_parent_comp_ttm']
    ].rename(
        columns={
            'trade_dt': 'date',
            's_info_windcode': 'instrument',
            's_val_pb_new': 'pb',
            'net_profit_parent_comp_ttm': 'net_profit',
        }
    )

    panel = panel.merge(prices_ren, on=['date', 'instrument'], how='left')
    panel = panel.merge(deriv_ren, on=['date', 'instrument'], how='left')

    # 分红公告：不猜测 s_div_progress 枚举，不据此过滤；仅使用公告日与现金分红字段。
    # 为计算2020年初的最近12个月分红，保留2019年起公告，但输出仍从2020-01-01开始。
    dividend = df['AShareDividend'].copy()
    dividend['ann_dt'] = pd.to_datetime(
        dividend['ann_dt'], errors='coerce'
    ).dt.normalize()
    dividend['cash_dvd_per_sh_pre_tax'] = pd.to_numeric(
        dividend['cash_dvd_per_sh_pre_tax'], errors='coerce'
    )
    dividend = dividend.dropna(
        subset=['s_info_windcode', 'ann_dt', 'cash_dvd_per_sh_pre_tax']
    )

    div_cutoff = start_date - pd.DateOffset(months=12)
    dividend = dividend[dividend['ann_dt'] >= div_cutoff].copy()

    if not dividend.empty:
        # 同一报告期使用同一键；报告期缺失时生成唯一缺失键，避免不同缺失报告期被错误合并。
        report_period_dt = pd.to_datetime(
            dividend['report_period'], errors='coerce'
        )
        report_key = report_period_dt.dt.strftime('%Y-%m-%d').astype('string')
        missing_mask = report_key.isna()
        if missing_mask.any():
            report_key = report_key.copy()
            report_key.loc[missing_mask] = (
                'MISSING_' + dividend.index[missing_mask].astype(str)
            )
        dividend['report_key'] = report_key

        # 同一证券、同一报告期、同一公告日若有多条记录，确定性取现金分红最大者。
        dividend = dividend.sort_values(
            ['s_info_windcode', 'report_key', 'ann_dt',
             'cash_dvd_per_sh_pre_tax']
        ).drop_duplicates(
            subset=['s_info_windcode', 'report_key', 'ann_dt'], keep='last'
        )

        # 同一报告期后公告更新时，旧版本在下一版本公告前一日失效。
        dividend = dividend.sort_values(
            ['s_info_windcode', 'report_key', 'ann_dt']
        )
        dividend['next_ann_dt'] = dividend.groupby(
            ['s_info_windcode', 'report_key'], sort=False
        )['ann_dt'].shift(-1)

        dividend['expire_dt'] = (
            dividend['ann_dt'] + pd.DateOffset(months=12) - pd.Timedelta(days=1)
        )
        next_minus = dividend['next_ann_dt'] - pd.Timedelta(days=1)
        dividend['end_dt'] = pd.concat(
            [dividend['expire_dt'], next_minus], axis=1
        ).min(axis=1)
        dividend = dividend[
            dividend['end_dt'] >= dividend['ann_dt']
        ].copy()

    # 将每笔分红公告映射到交易日索引的有效区间，并滚动求和得到最近12个月已公告分红。
    if not dividend.empty:
        start_idx = cal_dates.searchsorted(
            dividend['ann_dt'].to_numpy(), side='left'
        )
        end_idx = cal_dates.searchsorted(
            dividend['end_dt'].to_numpy(), side='right'
        ) - 1
        valid_mask = (
            (start_idx <= end_idx) &
            (start_idx < len(cal_dates)) &
            (end_idx >= 0)
        )
    else:
        valid_mask = pd.Series([], dtype=bool)

    if not dividend.empty and valid_mask.any():
        d = dividend.loc[valid_mask].copy()
        s_idx = start_idx[valid_mask]
        e_idx = end_idx[valid_mask]

        start_events = pd.DataFrame({
            'instrument': d['s_info_windcode'].to_numpy(),
            'date_idx': s_idx,
            'delta': d['cash_dvd_per_sh_pre_tax'].to_numpy(),
        })
        end_events = pd.DataFrame({
            'instrument': d['s_info_windcode'].to_numpy(),
            'date_idx': e_idx + 1,
            'delta': -d['cash_dvd_per_sh_pre_tax'].to_numpy(),
        })
        events = pd.concat([start_events, end_events], ignore_index=True)
        events = events[
            (events['date_idx'] >= 0) &
            (events['date_idx'] < len(cal_dates))
        ]

        if not events.empty:
            events = events.groupby(
                ['instrument', 'date_idx'], as_index=False
            )['delta'].sum()

            pivot = events.pivot_table(
                index='instrument',
                columns='date_idx',
                values='delta',
                aggfunc='sum',
                fill_value=0,
            )
            pivot = pivot.reindex(
                columns=range(len(cal_dates)), fill_value=0
            )
            cum = pivot.cumsum(axis=1)

            div_ttm = cum.reset_index().melt(
                id_vars='instrument',
                var_name='date_idx',
                value_name='cash_div_ttm',
            )
            div_ttm['date'] = cal_dates[
                div_ttm['date_idx'].to_numpy()
            ]
            div_ttm = div_ttm[['instrument', 'date', 'cash_div_ttm']]

            panel = panel.merge(
                div_ttm, on=['instrument', 'date'], how='left'
            )
            panel['cash_div_ttm'] = panel['cash_div_ttm'].fillna(0.0)
        else:
            panel['cash_div_ttm'] = 0.0
    else:
        panel['cash_div_ttm'] = 0.0

    # 总股本：使用公告日不晚于观察日的最新快照。
    # 不预先过滤2020年前公告，避免总股本长期未变动股票在2020年后丢失最新快照。
    cap = df['AShareCapitalization'].copy()
    cap['ann_dt'] = pd.to_datetime(
        cap['ann_dt'], errors='coerce'
    ).dt.normalize()
    cap['tot_shr'] = pd.to_numeric(cap['tot_shr'], errors='coerce')
    cap = cap.dropna(subset=['s_info_windcode', 'ann_dt', 'tot_shr'])

    cap = cap.sort_values(
        ['ann_dt', 's_info_windcode', 'tot_shr']
    ).drop_duplicates(
        subset=['ann_dt', 's_info_windcode'], keep='last'
    )
    cap = cap.rename(columns={'s_info_windcode': 'instrument'})
    cap = cap[['ann_dt', 'instrument', 'tot_shr']].sort_values(
        ['ann_dt', 'instrument']
    )

    panel = panel.sort_values(['date', 'instrument']).reset_index(drop=True)
    if cap.empty:
        panel['tot_shr'] = float('nan')
    else:
        panel = pd.merge_asof(
            panel,
            cap,
            left_on='date',
            right_on='ann_dt',
            by='instrument',
            direction='backward',
        )
        panel = panel.drop(columns=['ann_dt'])

    # 计算原始变量
    panel['close'] = pd.to_numeric(panel['close'], errors='coerce')
    panel['pb'] = pd.to_numeric(panel['pb'], errors='coerce')
    panel['net_profit'] = pd.to_numeric(panel['net_profit'], errors='coerce')
    panel['tot_shr'] = pd.to_numeric(panel['tot_shr'], errors='coerce')
    panel['cash_div_ttm'] = pd.to_numeric(
        panel['cash_div_ttm'], errors='coerce'
    ).fillna(0.0)

    panel['yield'] = panel['cash_div_ttm'] / panel['close']
    panel['payout'] = (
        panel['cash_div_ttm'] * panel['tot_shr'] / panel['net_profit']
    )
    panel['neg_pb'] = -panel['pb']

    for col in ['yield', 'payout', 'neg_pb']:
        panel[col] = panel[col].replace(
            [float('inf'), float('-inf')], float('nan')
        )

    # 有效样本条件：正PB、正TTM归母净利润、正收盘价、可用总股本。
    eligible = (
        panel['pb'].notna() & (panel['pb'] > 0) &
        panel['net_profit'].notna() & (panel['net_profit'] > 0) &
        panel['close'].notna() & (panel['close'] > 0) &
        panel['tot_shr'].notna() & (panel['tot_shr'] > 0) &
        panel['yield'].notna() &
        panel['payout'].notna() &
        panel['neg_pb'].notna()
    )
    panel.loc[~eligible, ['yield', 'payout', 'neg_pb']] = float('nan')

    # 同日全市场横截面升序百分位排名，并列取平均。
    panel['rank_yield'] = panel.groupby(
        'date', sort=False
    )['yield'].rank(pct=True, method='average')
    panel['rank_pb'] = panel.groupby(
        'date', sort=False
    )['neg_pb'].rank(pct=True, method='average')
    panel['rank_payout'] = panel.groupby(
        'date', sort=False
    )['payout'].rank(pct=True, method='average')

    panel['factor'] = (
        panel['rank_yield'] + panel['rank_pb'] + panel['rank_payout']
    )

    result = panel[['date', 'instrument', 'factor']].copy()
    result = result.sort_values(['date', 'instrument']).reset_index(drop=True)
    return result
