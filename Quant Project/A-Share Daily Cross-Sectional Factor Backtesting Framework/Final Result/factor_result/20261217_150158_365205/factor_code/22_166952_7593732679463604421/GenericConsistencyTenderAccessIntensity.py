# 逻辑构造；使用配套 Wind SQL 的输出。
# 假设/待确认：研究约定：'一致性评价通过'与'集采中选'事件的识别依赖公告标题与摘要的关键词规则，属于上游文本处理；Wind表索引只说明公告表用途，未保证字段可解析性，物理字段与解析逻辑留待Wind_Mapping确认。
# 假设/待确认：原文事实：具体品种名称、集采批次与院内排名仅为证据，不作为筛选条件或常量；院内市场份额无结构化可得字段，故未纳入公式。
# 假设/待确认：研究约定：集采中选同时意味着价格下降，因子只度量准入宽度带来的收入稳定性，不度量降价幅度，因此对盈利的影响方向不一定与收入稳定性一致；原文的净效应判断（稳定基本盘缓冲降价冲击）被作为方向假设。
# 假设/待确认：研究约定：一致性评价通过为集采准入的前置条件，二者在同一窗口内可能重复计次；去重按同日同证券计1次，跨日分别计次，未做通过-中标配对。
# 假设/待确认：数据限制：公告覆盖不足或上市未满窗口的证券置缺失，不填补；集采结果公告可能以省级联盟联合发布形式出现，公司层面披露存在滞后。
# 假设/待确认：事件时点约定：以公告发布时点判断可得性，收盘后公告计入下一交易日。

import pandas as pd
import re


def compute_GenericConsistencyTenderAccessIntensity(df):
    """
    计算 GenericConsistencyTenderAccessIntensity 因子。

    因子定义：
    - 从公告表中识别个股在观察日发生的“通过仿制药一致性评价（含视同通过）”
      或“国家/省级联盟集采中选、拟中选”事件；
    - 事件按公告披露时点归属交易日：公告时间早于 15:00 的归当日/下一交易日，
      15:00 及以后视为收盘后公告，归下一交易日；
    - 同日同证券事件去重后，事件计数取 0 或 1；无事件日为 0，无公告覆盖的证券为缺失；
    - 按证券分组，在观察日（含）向前 250 个 A 股交易日窗口内对事件计数求和，
      min_periods = 250，窗口不足时因子为缺失；
    - 仅输出 2020-01-01 起的 A 股交易日，返回 date、instrument、factor 三列。

    输入 df 为 Wind 原始表字典，列名以 raw_input_tables 中的 columns 为准。
    """
    required_columns = {
        "AShareAnnInf": [
            "s_info_windcode",
            "ann_dt",
            "n_info_title",
            "n_info_ftxt",
            "n_info_fcode",
        ],
        "AShareCompanyfilings": [
            "s_info_windcode",
            "ann_dt",
            "s_est_flstitle_inst",
            "s_est_flsabstract_inst",
        ],
        "AShareEODPrices": ["s_info_windcode", "trade_dt", "s_dq_tradestatus"],
        "AShareDescription": ["s_info_windcode", "s_info_listdate"],
        "AShareCalendar": ["trade_days"],
    }

    # 检查表和列是否齐备
    for table, cols in required_columns.items():
        if table not in df:
            raise KeyError(f"缺少输入表：{table}")
        if not isinstance(df[table], pd.DataFrame):
            raise TypeError(f"输入表 {table} 不是 DataFrame")
        missing = [c for c in cols if c not in df[table].columns]
        if missing:
            raise KeyError(f"表 {table} 缺少列：{missing}")

    # 独立工作表，避免修改传入数据
    ann = df["AShareAnnInf"].copy()
    comp = df["AShareCompanyfilings"].copy()
    eod = df["AShareEODPrices"].copy()
    desc = df["AShareDescription"].copy()
    cal = df["AShareCalendar"].copy()

    # 交易日历：仅保留 2020-01-01 起的 A 股交易日
    cal["trade_days"] = pd.to_datetime(cal["trade_days"], errors="coerce")
    cal = cal.dropna(subset=["trade_days"]).drop_duplicates()
    cal = (
        cal[cal["trade_days"] >= pd.Timestamp("2020-01-01")]
        .sort_values("trade_days")
        .reset_index(drop=True)
    )

    # 日行情：仅保留 2020-01-01 起记录，并用于确定证券范围及首末观察日
    eod["trade_dt"] = pd.to_datetime(eod["trade_dt"], errors="coerce")
    eod = eod.dropna(subset=["s_info_windcode", "trade_dt"])
    eod = eod[eod["trade_dt"] >= pd.Timestamp("2020-01-01")].copy()

    if cal.empty or eod.empty:
        return pd.DataFrame(columns=["date", "instrument", "factor"])

    max_eod_date = eod["trade_dt"].max()
    cal = cal[cal["trade_days"] <= max_eod_date].copy()
    trade_days = cal["trade_days"].sort_values().reset_index(drop=True)
    if trade_days.empty:
        return pd.DataFrame(columns=["date", "instrument", "factor"])

    # 按证券确定首末行情日期
    eod_group = eod.groupby("s_info_windcode", as_index=False)["trade_dt"].agg(
        first_eod="min", last_eod="max"
    )
    eod_group = eod_group[eod_group["last_eod"] >= eod_group["first_eod"]].copy()

    # 解析上市日期，用于确保观察起点不早于上市日
    desc["s_info_listdate"] = pd.to_datetime(desc["s_info_listdate"], errors="coerce")
    desc_unique = (
        desc.dropna(subset=["s_info_windcode"])
        .groupby("s_info_windcode", as_index=False)["s_info_listdate"]
        .min()
    )

    inst_info = eod_group.merge(desc_unique, on="s_info_windcode", how="left")
    inst_info["start_date"] = inst_info["first_eod"]
    # 若上市日晚于首条行情日，则以上市日为观察起点
    mask_list_after = inst_info["s_info_listdate"] > inst_info["start_date"]
    inst_info.loc[mask_list_after, "start_date"] = inst_info["s_info_listdate"]
    inst_info = inst_info[inst_info["start_date"] <= inst_info["last_eod"]].copy()

    if inst_info.empty:
        return pd.DataFrame(columns=["date", "instrument", "factor"])

    # 公告表日期解析。覆盖集合使用原始公告表中出现过的证券，
    # 事件本身仅使用 2020-01-01 至行情末日之间的公告。
    ann["ann_dt"] = pd.to_datetime(ann["ann_dt"], errors="coerce")
    comp["ann_dt"] = pd.to_datetime(comp["ann_dt"], errors="coerce")

    ann_codes = set(ann["s_info_windcode"].dropna().astype(str).unique()) if not ann.empty else set()
    comp_codes = set(comp["s_info_windcode"].dropna().astype(str).unique()) if not comp.empty else set()
    covered_codes = ann_codes | comp_codes

    ann = ann.dropna(subset=["ann_dt"])
    comp = comp.dropna(subset=["ann_dt"])
    ann = ann[
        (ann["ann_dt"] >= pd.Timestamp("2020-01-01")) & (ann["ann_dt"] <= max_eod_date)
    ].copy()
    comp = comp[
        (comp["ann_dt"] >= pd.Timestamp("2020-01-01")) & (comp["ann_dt"] <= max_eod_date)
    ].copy()

    # 否定语义词：同时检查匹配词前后文，避免把“未通过”“中选后终止”等误判为正向事件
    neg_words = [
        "未通过",
        "不通过",
        "尚未通过",
        "未获通过",
        "未成功",
        "未能",
        "未中选",
        "不中选",
        "未中标",
        "落选",
        "终止",
        "失败",
        "取消",
        "暂停",
        "未入选",
        "未纳入",
        "未获准",
        "未批准",
        "无效",
    ]

    consistency_pat = re.compile(
        r"(?:视同通过|通过).{0,10}一致性评价|一致性评价.{0,10}(?:视同通过|通过)"
    )
    tender_pat = re.compile(r"拟中选|中选|中标")

    def is_positive_event(text, pattern):
        """判断文本中是否存在未被否定的正向事件匹配。"""
        for m in pattern.finditer(text):
            start = max(0, m.start() - 12)
            end = min(len(text), m.end() + 12)
            context = text[start:end]
            if any(neg in context for neg in neg_words):
                continue
            return True
        return False

    def extract_events(table_df, title_col, text_col):
        """从单张公告表中提取一致性评价通过或集采中选/拟中选事件。"""
        if table_df.empty:
            return pd.DataFrame(columns=["instrument", "ann_dt"])

        tmp = table_df[["s_info_windcode", "ann_dt", title_col, text_col]].copy()
        tmp.columns = ["instrument", "ann_dt", "title", "text"]
        tmp = tmp.dropna(subset=["ann_dt", "instrument"])
        if tmp.empty:
            return pd.DataFrame(columns=["instrument", "ann_dt"])

        tmp["instrument"] = tmp["instrument"].astype(str)
        tmp["title"] = tmp["title"].fillna("").astype(str)
        tmp["text"] = tmp["text"].fillna("").astype(str)
        full_text = tmp["title"] + " " + tmp["text"]

        # 一致性评价通过候选
        cons_cand = full_text.str.contains("一致性评价", regex=False, na=False)
        cons_flags = pd.Series(False, index=tmp.index)
        if cons_cand.any():
            sub = full_text[cons_cand]
            cons_flags.loc[cons_cand] = sub.map(
                lambda t: is_positive_event(t, consistency_pat)
            )

        # 国家/省级联盟集采中选、拟中选候选
        tender_kw = (
            full_text.str.contains("集采", regex=False, na=False)
            | full_text.str.contains("集中采购", regex=False, na=False)
            | full_text.str.contains("带量采购", regex=False, na=False)
        )
        tender_act = (
            full_text.str.contains("中选", regex=False, na=False)
            | full_text.str.contains("拟中选", regex=False, na=False)
            | full_text.str.contains("中标", regex=False, na=False)
        )
        tender_reg = (
            full_text.str.contains("国家", regex=False, na=False)
            | full_text.str.contains("省级", regex=False, na=False)
            | full_text.str.contains("省际", regex=False, na=False)
            | full_text.str.contains("联盟", regex=False, na=False)
            | full_text.str.contains("区域", regex=False, na=False)
        )
        tender_cand = tender_kw & tender_act & tender_reg
        tender_flags = pd.Series(False, index=tmp.index)
        if tender_cand.any():
            sub = full_text[tender_cand]
            tender_flags.loc[tender_cand] = sub.map(
                lambda t: is_positive_event(t, tender_pat)
            )

        events = tmp.loc[cons_flags | tender_flags, ["instrument", "ann_dt"]].copy()
        return events

    events1 = extract_events(ann, "n_info_title", "n_info_ftxt")
    events2 = extract_events(
        comp, "s_est_flstitle_inst", "s_est_flsabstract_inst"
    )
    events = pd.concat([events1, events2], ignore_index=True)

    # 事件去重和交易日归属：
    # 1) 先按“证券 + 公告自然日”去重，保留当日最早公告时间，避免同日多条公告
    #    因不同时刻被映射到不同交易日而重复计数；
    # 2) 映射到交易日后，再按“证券 + 交易日”去重，保证同一观察日最多计 1 次。
    if not events.empty:
        events = events.dropna(subset=["instrument", "ann_dt"]).copy()
        events["instrument"] = events["instrument"].astype(str)
        events["event_date"] = events["ann_dt"].dt.normalize()

        events = events.sort_values(
            ["instrument", "event_date", "ann_dt"]
        ).drop_duplicates(subset=["instrument", "event_date"], keep="first")

        dt = events["ann_dt"]
        has_time = (
            (dt.dt.hour != 0)
            | (dt.dt.minute != 0)
            | (dt.dt.second != 0)
            | (dt.dt.microsecond != 0)
        )
        # 15:00 整点及以后视为收盘后公告，顺延至下一自然日再寻找交易日
        after_close = has_time & (dt.dt.hour >= 15)
        events["effective_start"] = dt.dt.normalize() + pd.to_timedelta(
            after_close.astype(int), unit="D"
        )

        events_sorted = events.sort_values(["effective_start", "instrument"])
        cal_trade = (
            trade_days.rename("trade_days").to_frame().sort_values("trade_days")
        )

        mapped = pd.merge_asof(
            events_sorted,
            cal_trade,
            left_on="effective_start",
            right_on="trade_days",
            direction="forward",
        )
        mapped = mapped.dropna(subset=["trade_days"])

        if mapped.empty:
            event_ind = pd.DataFrame(columns=["instrument", "date", "event_count"])
        else:
            event_ind = (
                mapped[["instrument", "trade_days"]]
                .drop_duplicates(subset=["instrument", "trade_days"])
                .copy()
            )
            event_ind["event_count"] = 1.0
            event_ind = event_ind.rename(columns={"trade_days": "date"})
    else:
        event_ind = pd.DataFrame(columns=["instrument", "date", "event_count"])

    # 构建日频面板：每个证券在首末行情日之间保留每个 A 股交易日
    inst_info["_key"] = 1
    trade_df = trade_days.rename("date").to_frame()
    trade_df["_key"] = 1

    panel = inst_info.merge(trade_df, on="_key", how="inner")
    panel = panel[
        (panel["date"] >= panel["start_date"]) & (panel["date"] <= panel["last_eod"])
    ].copy()
    panel = panel[["date", "s_info_windcode"]].rename(
        columns={"s_info_windcode": "instrument"}
    )
    panel = panel.sort_values(["instrument", "date"]).reset_index(drop=True)

    # 合并日事件计数；无事件日填 0
    panel = panel.merge(event_ind, on=["instrument", "date"], how="left")
    panel["event_count"] = pd.to_numeric(
        panel["event_count"], errors="coerce"
    ).fillna(0.0)

    # 无公告覆盖的证券置缺失
    mask_uncovered = ~panel["instrument"].isin(covered_codes)
    panel.loc[mask_uncovered, "event_count"] = float("nan")

    # 按证券分组，250 个 A 股交易日滚动求和，窗口不足保持缺失
    panel = panel.sort_values(["instrument", "date"]).reset_index(drop=True)
    panel["factor"] = panel.groupby("instrument", group_keys=False)[
        "event_count"
    ].transform(lambda s: s.rolling(window=250, min_periods=250).sum())

    # 非有限值转为缺失
    panel["factor"] = pd.to_numeric(panel["factor"], errors="coerce").replace(
        [float("inf"), float("-inf")], float("nan")
    )

    result = panel[["date", "instrument", "factor"]].copy()
    result = result[result["date"] >= pd.Timestamp("2020-01-01")].copy()
    result = result.sort_values(["date", "instrument"]).reset_index(drop=True)

    return result
