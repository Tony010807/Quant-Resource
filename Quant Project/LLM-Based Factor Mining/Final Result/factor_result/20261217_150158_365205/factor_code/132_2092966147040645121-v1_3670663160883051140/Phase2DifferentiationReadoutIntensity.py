# 逻辑构造；使用配套 Wind SQL 的输出。
# 假设/待确认：事件识别依赖公告文本/类型，需上游按统一规则映射；仅纳入可核验的II期终点或差异化数据披露。
# 假设/待确认：未使用具体疗效数值，事件计数为日频代理。
# 假设/待确认：早期临床数据外推风险高，事件计数不能完全反映成功概率。
# 假设/待确认：无事件或公告覆盖不足按缺失/零处理。

import pandas as pd
import re


def compute_Phase2DifferentiationReadoutIntensity(df):
    """
    计算 Phase2DifferentiationReadoutIntensity 因子。

    因子定义：
        对每只股票，按 A 股交易日计算过去 252 个交易日
        PHASE2_DIFFERENTIATION_EVENT_COUNT 的滚动和，min_periods=1。

    事件识别：
        从公司公告标题与全文中识别同时涉及 II 期临床，并且包含
        终点达成/阳性读出、起效/给药间隔/ADA 等差异化属性披露、
        或多适应症临床推进的公告。每条合格公告计 1 个事件。

    参数
    ----
    df : dict
        键为 Wind 原始表名，值为对应表的 DataFrame。
        必须包含 AShareAnnInf 与 AShareCalendar 两张表。

    返回
    ----
    pandas.DataFrame
        恰好包含 date、instrument、factor 三列，仅输出 2020-01-01
        起的 A 股交易日，每个交易日和证券最多一行。
    """
    required_columns = {
        "AShareAnnInf": [
            "s_info_windcode",
            "ann_dt",
            "n_info_fcode",
            "n_info_title",
            "n_info_ftxt",
        ],
        "AShareCalendar": ["trade_days"],
    }

    # 检查输入表与列是否齐备
    for table, cols in required_columns.items():
        if table not in df:
            raise ValueError(f"缺少表: {table}")
        missing = [c for c in cols if c not in df[table].columns]
        if missing:
            raise ValueError(f"表 {table} 缺少列: {missing}")

    ann = df["AShareAnnInf"].copy()
    cal = df["AShareCalendar"].copy()

    # 日期解析与标准化
    ann["ann_dt"] = pd.to_datetime(ann["ann_dt"], errors="coerce")
    if ann["ann_dt"].dt.tz is not None:
        ann["ann_dt"] = ann["ann_dt"].dt.tz_localize(None)
    ann["ann_dt"] = ann["ann_dt"].dt.normalize()
    ann = ann.dropna(subset=["ann_dt", "s_info_windcode"]).copy()

    cal["trade_days"] = pd.to_datetime(cal["trade_days"], errors="coerce")
    if cal["trade_days"].dt.tz is not None:
        cal["trade_days"] = cal["trade_days"].dt.tz_localize(None)
    cal["trade_days"] = cal["trade_days"].dt.normalize()
    cal = cal.dropna(subset=["trade_days"]).copy()

    trade_days = (
        cal["trade_days"].drop_duplicates().sort_values().reset_index(drop=True)
    )
    if trade_days.empty or ann.empty:
        return pd.DataFrame(columns=["date", "instrument", "factor"])

    # 合并公告标题与全文，用于文本事件识别
    title = ann["n_info_title"].fillna("").astype(str)
    text = ann["n_info_ftxt"].fillna("").astype(str)
    ann_text = title + " " + text

    # 事件识别正则
    # II 期：避免把 III 期误判为 II 期
    phase2_pat = (
        r"(?<!I)II(?!I)\s*期|"
        r"(?<!\d)2(?!\d)\s*期|"
        r"二期|"
        r"Phase\s*II(?!I)|"
        r"Phase\s*2(?!\d)|"
        r"临床\s*(?<!I)II(?!I)\s*期|"
        r"临床\s*(?<!\d)2(?!\d)\s*期|"
        r"(?<!I)IIa(?!I)|"
        r"(?<!I)IIb(?!I)|"
        r"(?<!I)II(?!I)\s*临床|"
        r"(?<!\d)2(?!\d)\s*临床"
    )
    # 终点达成、阳性读出等
    endpoint_pat = (
        r"达到.*终点|主要终点|全部终点|终点达成|达到研究终点|"
        r"阳性|积极|显著|优效|成功|读出|临床结果|研究结果|"
        r"试验结果|达到预期|临床成功|达到主要|达到次要|终点指标"
    )
    # 起效、给药间隔、ADA 等差异化属性
    diff_pat = (
        r"起效|快速起效|给药间隔|用药间隔|给药频率|长效|"
        r"低\s*ADA|(?<![A-Za-z])ADA(?![A-Za-z])|"
        r"免疫原性|抗药抗体|半衰期|暴露量|药代|药效|"
        r"安全性|耐受性|差异化|优势"
    )
    # 多适应症临床推进
    indication_pat = (
        r"多适应症|新适应症|新增适应症|扩展适应症|"
        r"适应症.*(推进|进展|启动|入组|首例|获批|临床|注册|"
        r"上市申请|补充申请)|"
        r"(推进|进展|启动|入组|首例|获批|临床|注册|"
        r"上市申请|补充申请).*适应症"
    )

    has_phase2 = ann_text.str.contains(
        phase2_pat, case=False, regex=True, na=False
    )
    has_endpoint = ann_text.str.contains(
        endpoint_pat, case=False, regex=True, na=False
    )
    has_diff = ann_text.str.contains(
        diff_pat, case=False, regex=True, na=False
    )
    has_indication = ann_text.str.contains(
        indication_pat, case=False, regex=True, na=False
    )

    event_mask = has_phase2 & (has_endpoint | has_diff | has_indication)
    events = ann.loc[event_mask, ["s_info_windcode", "ann_dt"]].copy()
    events = events.rename(columns={"s_info_windcode": "instrument"})

    # 将公告日映射到首个不早于公告日的交易日
    trade_days_df = trade_days.to_frame(name="trade_days")
    events_sorted = events.sort_values("ann_dt")
    trade_days_sorted = trade_days_df.sort_values("trade_days")
    events_mapped = pd.merge_asof(
        events_sorted,
        trade_days_sorted,
        left_on="ann_dt",
        right_on="trade_days",
        direction="forward",
    )
    events_mapped = events_mapped.dropna(subset=["trade_days"]).copy()
    events_mapped = events_mapped.rename(columns={"trade_days": "date"})

    # 按交易日和证券统计合格事件数
    event_counts = events_mapped.groupby(
        ["date", "instrument"], as_index=False
    ).size()
    event_counts = event_counts.rename(columns={"size": "event_count"})

    # 证券范围：公告表中出现的全部证券
    instruments = (
        ann["s_info_windcode"]
        .drop_duplicates()
        .sort_values()
        .reset_index(drop=True)
    )

    # 构建完整日频面板
    panel = pd.MultiIndex.from_product(
        [trade_days, instruments], names=["date", "instrument"]
    ).to_frame(index=False)
    panel = panel.merge(event_counts, on=["date", "instrument"], how="left")
    panel["event_count"] = panel["event_count"].fillna(0).astype(float)

    # 每只证券首个公告日之前视为公告数据缺失
    first_ann = (
        ann.groupby("s_info_windcode")["ann_dt"]
        .min()
        .reset_index()
        .rename(
            columns={
                "s_info_windcode": "instrument",
                "ann_dt": "first_ann_dt",
            }
        )
    )
    panel = panel.merge(first_ann, on="instrument", how="left")
    panel.loc[
        panel["date"] < panel["first_ann_dt"], "event_count"
    ] = float("nan")

    # 按证券分组，按交易日计算 252 日滚动和
    panel = panel.sort_values(["instrument", "date"]).reset_index(drop=True)
    panel["factor"] = (
        panel.groupby("instrument")["event_count"]
        .rolling(window=252, min_periods=1)
        .sum()
        .reset_index(level=0, drop=True)
    )

    # 仅输出 2020-01-01 起的交易日
    panel = panel[panel["date"] >= pd.Timestamp("2020-01-01")].copy()
    panel = (
        panel[["date", "instrument", "factor"]]
        .sort_values(["date", "instrument"])
        .reset_index(drop=True)
    )
    return panel
