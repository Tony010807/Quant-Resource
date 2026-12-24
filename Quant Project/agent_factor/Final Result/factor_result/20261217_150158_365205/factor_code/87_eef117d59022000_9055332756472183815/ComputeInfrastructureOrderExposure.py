# 逻辑构造；使用配套 Wind SQL 的输出。
# 假设/待确认：原文未给出公司级订单金额数据；因结构化订单金额字段不可得，使用按披露日识别的相关订单、中标或开工事件计数作为订单强度代理，忽略单笔金额大小，可能将多笔小订单与单笔大订单等同处理。
# 假设/待确认：事件计数为上游按事件类型或内容识别后的日频快照，不是Wind原始数值字段；若上游无法稳定识别相关事件，则信号缺失或低估。
# 假设/待确认：AShareMajorEvent仅覆盖重大事件，未达到披露标准或未披露的订单不计入，信号可能稀疏。
# 假设/待确认：事件披露日缺失的事件不计入，以避免前视；事件发生日与披露日不一致时以披露日进入窗口。
# 假设/待确认：分部收入占比为低频披露，按实际披露日对齐；两次披露之间保持不变，但事件计数和流通市值每日变化仍改变信号。
# 假设/待确认：分部披露存在但无算力或IDC相关收入时取0；分部数据缺失时信号缺失。
# 假设/待确认：60个交易日窗口为研究约定，用于捕捉近期订单流，并非原文给定参数。
# 假设/待确认：2020-01-01前数据不读取；窗口不足时按可得事件计算，无事件为0。
# 假设/待确认：不按行业或概念名称筛选样本；纯概念无相关收入的公司收入占比为0。

import pandas as pd


def compute_ComputeInfrastructureOrderExposure(df):
    """
    计算算力基础设施订单需求受益暴露因子。

    因子口径：
        (SUM_60D(COMPUTE_INFRA_ORDER_EVENT_COUNT) / FLOAT_MARKET_CAP)
        * COMPUTE_INFRASTRUCTURE_REVENUE_SHARE

    实现说明：
    1. 事件计数按 AShareMajorEvent 的公告披露日进入 60 个 A 股交易日窗口；
       事件识别同时结合 s_event_categorycode 与 s_event_content 的可读文本，
       不猜测未知编码映射。非交易日披露的事件顺延至下一个 A 股交易日进入窗口。
    2. 流通市值使用 AShareEODDerivativeIndicator.s_dq_mv，按日对齐；
       同证券同日重复记录取均值，避免依赖查询返回顺序。
    3. 分部收入占比使用 AShareSalesSegment 中相关算力/IDC/数字基础设施分部收入，
       除以同一证券、同一报告期已披露分部销售收入合计；按 AShareIssuingDatePredict
       的实际披露日确定观察日可得的最新报告期。保留 2019 报告期，以支持 2020 年初
       已披露的最新报告期对齐。
    4. 仅在 2020-01-01 及之后的 A 股交易日输出；数据缺失、窗口不足或分母无效时保留 NaN。
    """
    required_columns = {
        'AShareMajorEvent': [
            's_info_windcode',
            's_event_anncedate',
            's_event_categorycode',
            's_event_content',
        ],
        'AShareEODDerivativeIndicator': [
            's_info_windcode',
            'trade_dt',
            's_dq_mv',
        ],
        'AShareSalesSegment': [
            's_info_windcode',
            'report_period',
            's_segment_item',
            's_segment_itemcode',
            's_segment_sales',
        ],
        'AShareIssuingDatePredict': [
            's_info_windcode',
            'report_period',
            's_stm_actual_issuingdate',
        ],
        'AShareCalendar': [
            'trade_days',
        ],
    }

    if not isinstance(df, dict):
        raise ValueError("df 必须是字典")

    for table, cols in required_columns.items():
        if table not in df:
            raise ValueError(f"缺少表: {table}")
        missing = [c for c in cols if c not in df[table].columns]
        if missing:
            raise ValueError(f"表 {table} 缺少列: {missing}")

    start_date = pd.Timestamp('2020-01-01')

    # 交易日历：仅保留 2020-01-01 及之后的 A 股交易日
    cal = df['AShareCalendar'][['trade_days']].copy()
    cal['trade_days'] = pd.to_datetime(cal['trade_days'], errors='coerce').dt.normalize()
    trade_days_all = cal['trade_days'].dropna().drop_duplicates().sort_values()
    trade_days_all = trade_days_all[trade_days_all >= start_date].reset_index(drop=True)
    if trade_days_all.empty:
        return pd.DataFrame(columns=['date', 'instrument', 'factor'])

    # 流通市值：按 Wind 映射使用 s_dq_mv
    mcap = df['AShareEODDerivativeIndicator'][
        ['s_info_windcode', 'trade_dt', 's_dq_mv']
    ].copy()
    mcap = mcap.rename(columns={
        's_info_windcode': 'instrument',
        'trade_dt': 'date',
        's_dq_mv': 'market_cap',
    })
    mcap['date'] = pd.to_datetime(mcap['date'], errors='coerce').dt.normalize()
    mcap['market_cap'] = pd.to_numeric(
        mcap['market_cap'].astype(str).str.replace(',', '', regex=False),
        errors='coerce',
    )
    mcap = mcap.dropna(subset=['instrument', 'date'])
    # 同证券同日重复市值记录取均值，避免依赖行序
    mcap = mcap.groupby(['date', 'instrument'], as_index=False)['market_cap'].mean()
    if mcap.empty:
        return pd.DataFrame(columns=['date', 'instrument', 'factor'])

    # 以证券在市值表中的首末日确定数据覆盖区间，区间内保留全部 A 股交易日
    ranges = mcap.groupby('instrument')['date'].agg(
        first_date='min',
        last_date='max',
    ).reset_index()
    trade_days_df = pd.DataFrame({'date': trade_days_all})
    panel = ranges.merge(trade_days_df, how='cross')
    panel = panel[
        (panel['date'] >= panel['first_date'])
        & (panel['date'] <= panel['last_date'])
    ]
    panel = panel[['date', 'instrument']].drop_duplicates()
    panel = panel.merge(mcap, on=['date', 'instrument'], how='left')
    if panel.empty:
        return pd.DataFrame(columns=['date', 'instrument', 'factor'])

    # 事件识别：结合事件类型编码与内容文本，识别算力/IDC/智算中心/算力网相关订单、中标或开工事件
    events = df['AShareMajorEvent'][
        ['s_info_windcode', 's_event_anncedate', 's_event_categorycode', 's_event_content']
    ].copy()
    events = events.rename(columns={
        's_info_windcode': 'instrument',
        's_event_anncedate': 'event_date',
    })
    events['event_date'] = pd.to_datetime(events['event_date'], errors='coerce').dt.normalize()
    events = events.dropna(subset=['instrument', 'event_date'])
    events = events[events['event_date'] >= start_date]

    events['category_text'] = events['s_event_categorycode'].fillna('').astype(str).str.upper()
    events['content_text'] = events['s_event_content'].fillna('').astype(str).str.upper()
    events['combined_text'] = events['category_text'] + ' ' + events['content_text']

    infra_mask = events['combined_text'].str.contains(
        '算力|IDC|智算|数据中心|算力网',
        regex=True,
        na=False,
    )
    action_mask = events['combined_text'].str.contains(
        '订单|中标|开工',
        regex=True,
        na=False,
    )
    events = events[infra_mask & action_mask].copy()

    if events.empty:
        panel['event_daily'] = 0.0
    else:
        # 公告日若为非交易日，则顺延到下一个 A 股交易日进入窗口
        events = events.sort_values('event_date')
        cal_df = pd.DataFrame({'date': trade_days_all}).sort_values('date')
        mapped = pd.merge_asof(
            events,
            cal_df,
            left_on='event_date',
            right_on='date',
            direction='forward',
        )
        mapped = mapped.dropna(subset=['date'])
        if mapped.empty:
            panel['event_daily'] = 0.0
        else:
            event_daily = mapped.groupby(['date', 'instrument'], as_index=False).size()
            event_daily = event_daily.rename(columns={'size': 'event_daily'})
            panel = panel.merge(event_daily, on=['date', 'instrument'], how='left')
            panel['event_daily'] = panel['event_daily'].fillna(0.0)

    # 按个股分组、交易日排序，计算当前及前 59 个交易日窗口内事件计数合计
    panel = panel.sort_values(['instrument', 'date'])
    panel['event_sum_60'] = panel.groupby('instrument')['event_daily'].transform(
        lambda s: s.rolling(window=60, min_periods=1).sum()
    )

    # 分部收入占比：相关算力/IDC/数字基础设施收入 / 已披露分部销售收入合计
    seg = df['AShareSalesSegment'][
        ['s_info_windcode', 'report_period', 's_segment_item',
         's_segment_itemcode', 's_segment_sales']
    ].copy()
    seg = seg.rename(columns={
        's_info_windcode': 'instrument',
        's_segment_sales': 'segment_sales',
    })
    seg['report_period'] = pd.to_datetime(seg['report_period'], errors='coerce').dt.normalize()
    seg['segment_sales'] = pd.to_numeric(
        seg['segment_sales'].astype(str).str.replace(',', '', regex=False),
        errors='coerce',
    )
    seg = seg.dropna(subset=['instrument', 'report_period'])

    rev = pd.DataFrame(columns=['instrument', 'report_period', 'avail_date', 'revenue_share'])
    if not seg.empty:
        seg['item_text'] = (
            seg['s_segment_item'].fillna('').astype(str).str.upper()
            + ' '
            + seg['s_segment_itemcode'].fillna('').astype(str).str.upper()
        )
        seg['is_related'] = seg['item_text'].str.contains(
            '算力|IDC|智算|数据中心|数字基础设施|算力网',
            regex=True,
            na=False,
        )

        total = seg.groupby(
            ['instrument', 'report_period'],
            as_index=False,
        )['segment_sales'].sum(min_count=1)
        total = total.rename(columns={'segment_sales': 'total_sales'})

        related = seg[seg['is_related']].groupby(
            ['instrument', 'report_period'],
            as_index=False,
        )['segment_sales'].sum(min_count=1)
        related = related.rename(columns={'segment_sales': 'related_sales'})

        share_df = total.merge(
            related,
            on=['instrument', 'report_period'],
            how='left',
            indicator=True,
        )
        # 分部披露存在但无相关收入时取 0；相关分部存在但数值缺失时保持 NaN
        share_df.loc[share_df['_merge'] == 'left_only', 'related_sales'] = 0.0
        share_df = share_df.drop(columns=['_merge'])
        share_df['revenue_share'] = share_df['related_sales'] / share_df['total_sales']
        share_df.loc[share_df['total_sales'] <= 0, 'revenue_share'] = float('nan')
        share_df.loc[
            (share_df['revenue_share'] < 0) | (share_df['revenue_share'] > 1),
            'revenue_share',
        ] = float('nan')

        issue = df['AShareIssuingDatePredict'][
            ['s_info_windcode', 'report_period', 's_stm_actual_issuingdate']
        ].copy()
        issue = issue.rename(columns={
            's_info_windcode': 'instrument',
            's_stm_actual_issuingdate': 'avail_date',
        })
        issue['report_period'] = pd.to_datetime(issue['report_period'], errors='coerce').dt.normalize()
        issue['avail_date'] = pd.to_datetime(issue['avail_date'], errors='coerce').dt.normalize()
        issue = issue.dropna(subset=['instrument', 'report_period', 'avail_date'])
        # 同一报告期多次记录时取最晚实际披露日，避免使用可能尚未公告的修订版本
        issue = issue.groupby(
            ['instrument', 'report_period'],
            as_index=False,
        )['avail_date'].max()

        rev = share_df.merge(issue, on=['instrument', 'report_period'], how='inner')
        rev = rev.dropna(subset=['avail_date'])

    # 按观察日选择当时已实际披露的最新报告期
    panel = panel.sort_values(['date', 'instrument'])
    if rev.empty:
        panel['revenue_share'] = float('nan')
    else:
        rev = rev.sort_values(['instrument', 'avail_date', 'report_period']).copy()
        # 截至每个披露日，历史上已披露的最大报告期
        rev['cummax_report_period'] = rev.groupby('instrument')['report_period'].cummax()

        # 获取 cummax_report_period 对应的 revenue_share
        rev_unique = rev[['instrument', 'report_period', 'revenue_share']].drop_duplicates(
            ['instrument', 'report_period']
        ).rename(columns={'report_period': 'cummax_report_period'})

        rev = rev.merge(
            rev_unique,
            on=['instrument', 'cummax_report_period'],
            how='left',
            suffixes=('', '_cum'),
        )

        # 每个 instrument, avail_date 保留一行
        rev_asof = rev[['instrument', 'avail_date', 'revenue_share_cum']].rename(
            columns={'revenue_share_cum': 'revenue_share'}
        )
        rev_asof = rev_asof.drop_duplicates(['instrument', 'avail_date'], keep='last')
        rev_asof = rev_asof.sort_values(['avail_date', 'instrument'])

        panel = pd.merge_asof(
            panel,
            rev_asof,
            left_on='date',
            right_on='avail_date',
            by='instrument',
            direction='backward',
        )
        panel = panel.drop(columns=['avail_date'])

    # 计算因子
    panel['factor'] = (panel['event_sum_60'] / panel['market_cap']) * panel['revenue_share']
    panel['factor'] = pd.to_numeric(panel['factor'], errors='coerce')
    panel['factor'] = panel['factor'].where(panel['factor'].abs() != float('inf'))
    panel.loc[panel['market_cap'] <= 0, 'factor'] = float('nan')
    panel.loc[panel['market_cap'].isna(), 'factor'] = float('nan')

    result = panel[['date', 'instrument', 'factor']].copy()
    result = result.sort_values(['date', 'instrument']).reset_index(drop=True)
    return result
