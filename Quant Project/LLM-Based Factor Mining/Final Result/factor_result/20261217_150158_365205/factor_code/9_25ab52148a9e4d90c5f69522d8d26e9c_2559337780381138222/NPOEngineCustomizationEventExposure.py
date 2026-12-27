# 逻辑构造；使用配套 Wind SQL 的输出。
# 假设/待确认：NPO/PIC产品收入可能未单独披露，未披露则缺失，不虚构覆盖。
# 假设/待确认：公告关键词分类为上游数据准备，不使用固定公司名单。
# 假设/待确认：CSP客户名称不进入公式，仅作为需求特征。
# 假设/待确认：事件计数仅覆盖个股公告，行业级事件未转化为个股公告时不进入信号。

import pandas as pd


def compute_NPOEngineCustomizationEventExposure(df):
    """
    计算 NPO 定制化事件暴露因子。

    因子公式：
        NPO_ENGINE_EVENT_COUNT * SAFE_DIVIDE(NPO_ENGINE_SEGMENT_REVENUE, TOTAL_OPERATING_REVENUE)

    - NPO_ENGINE_EVENT_COUNT：个股公告标题匹配 NPO/近封装/光引擎/PIC/硅光/CSP/定制/送样/认证/订单/扩产
      等关键词的公告条数；公告日收盘后可得，次一交易日生效；无匹配为 0。
    - NPO_ENGINE_SEGMENT_REVENUE：最近一期已披露主营业务构成中匹配 NPO/光引擎/PIC 的产品收入合计。
      每个报告期使用观察日当时最新版本；最新版本无匹配分部时保留缺失，不回退旧版本。
    - TOTAL_OPERATING_REVENUE：同一报告期合并报表营业收入；按公告日收盘后可得、次一交易日生效。
    """
    required_columns = {
        'AShareAnnInf': ['s_info_windcode', 'ann_dt', 'n_info_title'],
        'AShareSalesSegment': [
            's_info_windcode', 'report_period', 's_segment_item', 's_segment_sales', 'opdate'
        ],
        'AShareIncome': [
            's_info_windcode', 'report_period', 'ann_dt', 'statement_type', 'oper_rev', 'opdate'
        ],
        'AShareCalendar': ['trade_days'],
    }

    for table, cols in required_columns.items():
        if table not in df:
            raise ValueError(f"Missing table: {table}")
        missing = [c for c in cols if c not in df[table].columns]
        if missing:
            raise ValueError(f"Missing columns in {table}: {missing}")

    empty_result = pd.DataFrame({
        'date': pd.Series(dtype='datetime64[ns]'),
        'instrument': pd.Series(dtype='object'),
        'factor': pd.Series(dtype='float64'),
    })

    trade_days = (
        pd.to_datetime(df['AShareCalendar']['trade_days'], errors='coerce')
        .dropna()
        .dt.normalize()
        .drop_duplicates()
        .sort_values()
        .reset_index(drop=True)
    )
    if trade_days.empty:
        return empty_result

    def _next_trade_day(raw_dates, td):
        """将原始日期映射到严格大于该日期的第一个交易日。"""
        raw = pd.to_datetime(raw_dates, errors='coerce').dt.normalize()
        positions = pd.Series(range(len(raw)), index=raw.index)
        tmp = pd.DataFrame({'pos': positions, 'raw_date': raw})
        tmp['eff_date'] = tmp['raw_date'] + pd.Timedelta(days=1)
        tmp = tmp.dropna(subset=['eff_date'])
        if tmp.empty or td.empty:
            return pd.Series(pd.NaT, index=raw.index, dtype='datetime64[ns]')

        td_df = pd.DataFrame({'trade_day': td})
        merged = pd.merge_asof(
            tmp.sort_values('eff_date'),
            td_df.sort_values('trade_day'),
            left_on='eff_date',
            right_on='trade_day',
            direction='forward',
        )
        result = pd.Series(pd.NaT, index=raw.index, dtype='datetime64[ns]')
        valid = merged.dropna(subset=['trade_day'])
        result.iloc[valid['pos'].astype(int).to_numpy()] = valid['trade_day'].to_numpy()
        return result

    # ---------- 公告事件计数 ----------
    ann = df['AShareAnnInf'][['s_info_windcode', 'ann_dt', 'n_info_title']].copy()
    ann = ann.rename(columns={'s_info_windcode': 'instrument'})
    ann = ann[ann['instrument'].notna()].copy()
    ann['instrument'] = ann['instrument'].astype(str)
    ann['ann_dt'] = pd.to_datetime(ann['ann_dt'], errors='coerce').dt.normalize()
    ann = ann.dropna(subset=['ann_dt'])
    ann['n_info_title'] = ann['n_info_title'].fillna('').astype(str)

    event_pattern = r'NPO|近封装|光引擎|PIC|硅光|CSP|定制|送样|认证|订单|扩产'
    ann_match = ann[
        ann['n_info_title'].str.contains(event_pattern, case=False, regex=True, na=False)
    ].copy()

    if not ann_match.empty:
        ann_match['eff_date'] = _next_trade_day(ann_match['ann_dt'], trade_days)
        ann_match = ann_match.dropna(subset=['eff_date'])
        event_counts = (
            ann_match.groupby(['eff_date', 'instrument'], as_index=False)
            .agg(event_count=('n_info_title', 'size'))
            .rename(columns={'eff_date': 'date'})
        )
    else:
        event_counts = pd.DataFrame(columns=['date', 'instrument', 'event_count'])

    # ---------- 主营业务构成：NPO/光引擎/PIC 相关收入 ----------
    seg = df['AShareSalesSegment'][
        ['s_info_windcode', 'report_period', 's_segment_item', 's_segment_sales', 'opdate']
    ].copy()
    seg = seg.rename(columns={'s_info_windcode': 'instrument'})
    seg = seg[seg['instrument'].notna()].copy()
    seg['instrument'] = seg['instrument'].astype(str)
    seg['report_period'] = pd.to_datetime(seg['report_period'], errors='coerce').dt.normalize()
    seg['opdate'] = pd.to_datetime(seg['opdate'], errors='coerce').dt.normalize()
    seg['s_segment_sales'] = pd.to_numeric(seg['s_segment_sales'], errors='coerce')
    seg['s_segment_item'] = seg['s_segment_item'].fillna('').astype(str)
    seg = seg.dropna(subset=['instrument', 'report_period', 'opdate'])
    if seg.empty:
        return empty_result

    seg_pattern = r'NPO|光引擎|PIC'
    seg['_matched'] = seg['s_segment_item'].str.contains(
        seg_pattern, case=False, regex=True, na=False
    )
    seg['_matched_sales'] = seg['s_segment_sales'].where(seg['_matched'])

    # 每个公告日版本内汇总匹配分部收入，并记录是否存在匹配分部。
    seg_ver = (
        seg.groupby(['instrument', 'report_period', 'opdate'], as_index=False)
        .agg(
            segment_revenue=('_matched_sales', lambda x: x.sum(min_count=1)),
            matched_count=('_matched', 'sum'),
        )
    )
    seg_ver['segment_revenue'] = seg_ver['segment_revenue'].where(
        seg_ver['matched_count'] > 0
    )
    seg_ver['avail_date'] = _next_trade_day(seg_ver['opdate'], trade_days)
    seg_ver = seg_ver.dropna(subset=['avail_date']).copy()
    if seg_ver.empty:
        return empty_result

    seg_match_inst = set(seg_ver.loc[seg_ver['matched_count'] > 0, 'instrument'])
    if not seg_match_inst:
        return empty_result

    # ---------- 营业收入：合并报表口径，同一报告期 ----------
    inc = df['AShareIncome'][
        ['s_info_windcode', 'report_period', 'ann_dt', 'statement_type', 'oper_rev', 'opdate']
    ].copy()
    inc = inc.rename(columns={'s_info_windcode': 'instrument'})
    inc = inc[inc['instrument'].notna()].copy()
    inc['instrument'] = inc['instrument'].astype(str)
    inc['report_period'] = pd.to_datetime(inc['report_period'], errors='coerce').dt.normalize()
    inc['ann_dt'] = pd.to_datetime(inc['ann_dt'], errors='coerce').dt.normalize()
    inc['oper_rev'] = pd.to_numeric(inc['oper_rev'], errors='coerce')
    inc['statement_type_str'] = (
        inc['statement_type']
        .astype('string')
        .str.strip()
        .str.replace(r'\.0$', '', regex=True)
    )
    inc = inc.dropna(subset=['instrument', 'report_period', 'ann_dt'])

    # Wind 合并报表类型编码：408001000
    inc = inc[inc['statement_type_str'] == '408001000'].copy()
    if inc.empty:
        return empty_result

    inc_ver = (
        inc.groupby(['instrument', 'report_period', 'ann_dt'], as_index=False)
        .agg(oper_rev=('oper_rev', 'first'))
    )
    inc_ver['avail_date'] = _next_trade_day(inc_ver['ann_dt'], trade_days)
    inc_ver = inc_ver.dropna(subset=['avail_date']).copy()
    if inc_ver.empty:
        return empty_result

    inc_inst = set(inc_ver['instrument'])
    universe = sorted(seg_match_inst.intersection(inc_inst))
    if not universe:
        return empty_result

    seg_ver = seg_ver[seg_ver['instrument'].isin(universe)].copy()
    inc_ver = inc_ver[inc_ver['instrument'].isin(universe)].copy()
    if seg_ver.empty or inc_ver.empty:
        return empty_result

    # 每个观察日先取当时已披露的最新报告期；同一报告期再取最新公告版本。
    seg_ver['report_period_int'] = seg_ver['report_period'].astype('int64')
    seg_ver_sorted = seg_ver.sort_values(
        ['instrument', 'avail_date', 'report_period_int']
    ).reset_index(drop=True)
    seg_ver_sorted['cummax_report_period_int'] = (
        seg_ver_sorted.groupby('instrument')['report_period_int'].cummax()
    )

    seg_cum = (
        seg_ver_sorted.drop_duplicates(
            subset=['instrument', 'avail_date'], keep='last'
        )[['instrument', 'avail_date', 'cummax_report_period_int']]
        .rename(columns={'avail_date': 'seg_cum_avail_date'})
    )
    seg_cum = seg_cum.sort_values(
        ['seg_cum_avail_date', 'instrument']
    ).reset_index(drop=True)

    seg_ver_ren = seg_ver.rename(
        columns={'report_period': 'seg_report_period', 'avail_date': 'seg_avail_date'}
    )
    seg_ver_ren = seg_ver_ren[
        ['instrument', 'seg_report_period', 'seg_avail_date', 'opdate', 'segment_revenue']
    ].sort_values(['seg_avail_date', 'instrument', 'seg_report_period', 'opdate'])

    inc_ver_ren = inc_ver.rename(
        columns={'report_period': 'seg_report_period', 'avail_date': 'inc_avail_date'}
    )
    inc_ver_ren = inc_ver_ren[
        ['instrument', 'seg_report_period', 'inc_avail_date', 'ann_dt', 'oper_rev']
    ].sort_values(['inc_avail_date', 'instrument', 'seg_report_period', 'ann_dt'])

    # ---------- 构建日频面板 ----------
    panel = (
        pd.MultiIndex.from_product(
            [trade_days, universe], names=['date', 'instrument']
        )
        .to_frame(index=False)
    )
    panel['instrument'] = panel['instrument'].astype(str)
    panel = panel.sort_values(['date', 'instrument']).reset_index(drop=True)

    if not event_counts.empty:
        event_counts = event_counts[event_counts['instrument'].isin(universe)].copy()
        event_counts = event_counts.sort_values(['date', 'instrument'])
        panel = panel.merge(event_counts, on=['date', 'instrument'], how='left')
        panel['event_count'] = panel['event_count'].fillna(0)
    else:
        panel['event_count'] = 0

    # 最近一期已披露主营业务构成报告期
    panel = pd.merge_asof(
        panel.sort_values(['date', 'instrument']),
        seg_cum.sort_values(['seg_cum_avail_date', 'instrument']),
        left_on='date',
        right_on='seg_cum_avail_date',
        by='instrument',
        direction='backward',
    )
    panel['seg_report_period'] = pd.to_datetime(
        panel['cummax_report_period_int'], unit='ns', errors='coerce'
    )

    # 该报告期的相关收入：使用观察日当时最新版本，最新版本无匹配则缺失
    panel = pd.merge_asof(
        panel.sort_values(['date', 'instrument', 'seg_report_period']),
        seg_ver_ren,
        left_on='date',
        right_on='seg_avail_date',
        by=['instrument', 'seg_report_period'],
        direction='backward',
    )

    # 同一报告期的合并报表营业收入
    panel = pd.merge_asof(
        panel.sort_values(['date', 'instrument', 'seg_report_period']),
        inc_ver_ren,
        left_on='date',
        right_on='inc_avail_date',
        by=['instrument', 'seg_report_period'],
        direction='backward',
    )
    panel['total_operating_revenue'] = panel['oper_rev']

    # ---------- 计算因子 ----------
    panel['event_count'] = pd.to_numeric(
        panel['event_count'], errors='coerce'
    ).fillna(0)
    panel['segment_revenue'] = pd.to_numeric(
        panel['segment_revenue'], errors='coerce'
    )
    panel['total_operating_revenue'] = pd.to_numeric(
        panel['total_operating_revenue'], errors='coerce'
    )

    # SAFE_DIVIDE：分母大于 0 时返回分子/分母，否则返回缺失。
    ratio = panel['segment_revenue'] / panel['total_operating_revenue']
    ratio = ratio.where(panel['total_operating_revenue'] > 0)

    panel['factor'] = panel['event_count'] * ratio
    panel['factor'] = panel['factor'].replace(
        [float('inf'), float('-inf')], float('nan')
    )

    out = panel[['date', 'instrument', 'factor']].copy()
    out = out.dropna(subset=['factor'])
    out = out.sort_values(['date', 'instrument']).reset_index(drop=True)
    return out
