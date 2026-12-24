# 逻辑构造；使用配套 Wind SQL 的输出。
# 假设/待确认：公告标题或摘要中的关键词组合是订单/验证事件的可观测代理，原文未给出结构化订单金额数据。
# 假设/待确认：并非所有订单或验证事件都会公告，未公告事件不纳入，可能低估信号。
# 假设/待确认：关键词匹配可能产生误判或漏判，研究约定采用上述组合规则以降低噪声。
# 假设/待确认：公告条数仅衡量事件强度，不衡量订单金额或收入贡献。
# 假设/待确认：非交易日公告归入下一交易日，以避免使用未来信息。
# 假设/待确认：缺失公告数据记为空字符串，不参与匹配；无匹配公告的股票信号为0。
# 假设/待确认：2020-01-01之前的原始记录不读取，窗口不足时保留缺失。
# 假设/待确认：因子不限定行业或公司，任何具备公告数据的A股股票均可按同一规则计算。
# 假设/待确认：该因子为研究假设，不构成投资建议。

import pandas as pd
import re


def compute_AIEquipmentOrderAnnouncementIntensity(df):
    """
    计算 AI 设备订单/验证公告强度因子。

    对每只股票，在截至观察日（含）最近 20 个 A 股交易日内，统计标题或摘要满足
    已审核关键词组合的公告条数。公告按披露日期对齐，非交易日公告归入下一交易日；
    同一公告去重；窗口不足时保留 NaN；无匹配公告记 0；不进行排名。

    参数
    ----
    df : dict
        键为 Wind 原始表名，值为对应原始记录 DataFrame。

    返回
    ----
    pandas.DataFrame
        恰好包含 date、instrument、factor 三列，仅输出 2020-01-01 起的 A 股交易日。
    """
    required_columns = {
        "AShareAnnInf": [
            "s_info_windcode",
            "ann_dt",
            "n_info_title",
            "n_info_ftxt",
            "object_id",
        ],
        "AShareCompanyfilings": [
            "s_info_windcode",
            "ann_dt",
            "s_est_flstitle_inst",
            "s_est_flsabstract_inst",
            "object_id",
        ],
        "AShareCalendar": ["trade_days"],
    }

    # 检查表和列是否齐备
    for table, cols in required_columns.items():
        if table not in df:
            raise ValueError(f"缺少输入表：{table}")
        missing = [c for c in cols if c not in df[table].columns]
        if missing:
            raise ValueError(f"表 {table} 缺少列：{missing}")

    def _parse_date_series(s):
        """将日期列安全解析为 pandas datetime，并归一化到日。"""
        if pd.api.types.is_numeric_dtype(s):
            s = s.astype("Int64").astype(str)
        else:
            s = s.astype(str)
        return pd.to_datetime(s, errors="coerce").dt.normalize()

    # 建立 2020-01-01 起的 A 股交易日观察序列
    cal = df["AShareCalendar"][["trade_days"]].copy()
    cal["trade_days"] = _parse_date_series(cal["trade_days"])
    cal = cal.dropna(subset=["trade_days"]).drop_duplicates("trade_days")
    cal = cal.sort_values("trade_days").reset_index(drop=True)
    out_cal = cal.loc[cal["trade_days"] >= pd.Timestamp("2020-01-01"), "trade_days"]
    out_cal = out_cal.drop_duplicates().sort_values().reset_index(drop=True)

    if out_cal.empty:
        return pd.DataFrame(columns=["date", "instrument", "factor"])

    # 读取并合并两张公告表：标题优先取公告信息表，摘要取公司公告表
    ann = df["AShareAnnInf"][
        ["s_info_windcode", "ann_dt", "n_info_title", "object_id"]
    ].copy()
    ann = ann.rename(
        columns={
            "s_info_windcode": "instrument",
            "n_info_title": "title",
        }
    )
    ann["abstract"] = pd.NA
    ann["title_priority"] = 0

    comp = df["AShareCompanyfilings"][
        [
            "s_info_windcode",
            "ann_dt",
            "s_est_flstitle_inst",
            "s_est_flsabstract_inst",
            "object_id",
        ]
    ].copy()
    comp = comp.rename(
        columns={
            "s_info_windcode": "instrument",
            "s_est_flstitle_inst": "title",
            "s_est_flsabstract_inst": "abstract",
        }
    )
    comp["title_priority"] = 1

    events = pd.concat(
        [
            ann[["instrument", "ann_dt", "title", "abstract", "object_id", "title_priority"]],
            comp[["instrument", "ann_dt", "title", "abstract", "object_id", "title_priority"]],
        ],
        ignore_index=True,
    )

    events["instrument"] = events["instrument"].astype("string").str.strip()
    events["ann_dt"] = _parse_date_series(events["ann_dt"])
    events = events.dropna(subset=["instrument", "ann_dt"])
    events = events[events["instrument"] != ""]
    events = events[events["ann_dt"] >= pd.Timestamp("2020-01-01")].copy()

    if events.empty:
        return pd.DataFrame(columns=["date", "instrument", "factor"])

    events["object_id"] = events["object_id"].astype("string")
    events["object_id"] = events["object_id"].replace("", pd.NA)

    # 同一 object_id 合并标题和摘要；object_id 缺失的记录按标题/摘要文本去重
    has_id = events[events["object_id"].notna()].copy()
    no_id = events[events["object_id"].isna()].copy()

    if not has_id.empty:
        base = (
            has_id.sort_values(["object_id", "ann_dt"])
            .drop_duplicates("object_id")[["object_id", "instrument", "ann_dt"]]
        )

        titles = has_id[has_id["title"].notna()].copy()
        titles["title"] = titles["title"].astype(str).str.strip()
        titles = titles[titles["title"] != ""]
        titles = (
            titles.sort_values(["object_id", "title_priority", "ann_dt"])
            .drop_duplicates("object_id")[["object_id", "title"]]
        )

        abstracts = has_id[has_id["abstract"].notna()].copy()
        abstracts["abstract"] = abstracts["abstract"].astype(str).str.strip()
        abstracts = abstracts[abstracts["abstract"] != ""]
        abstracts = (
            abstracts.sort_values(["object_id", "ann_dt"])
            .drop_duplicates("object_id")[["object_id", "abstract"]]
        )

        merged_id = base.merge(titles, on="object_id", how="left")
        merged_id = merged_id.merge(abstracts, on="object_id", how="left")
        merged_id = merged_id[["instrument", "ann_dt", "title", "abstract"]]
    else:
        merged_id = pd.DataFrame(columns=["instrument", "ann_dt", "title", "abstract"])

    if not no_id.empty:
        merged_no_id = no_id[["instrument", "ann_dt", "title", "abstract"]].drop_duplicates()
    else:
        merged_no_id = pd.DataFrame(columns=["instrument", "ann_dt", "title", "abstract"])

    events_unique = pd.concat([merged_id, merged_no_id], ignore_index=True)
    events_unique["title"] = events_unique["title"].fillna("").astype(str)
    events_unique["abstract"] = events_unique["abstract"].fillna("").astype(str)

    # 关键词匹配规则
    g1_a = ["光模块", "点胶", "AOI", "800G", "1.6T"]
    g1_b = ["订单", "客户导入", "扩产", "批量", "出货"]

    g2_a = ["服务器", "焊接", "激光", "分板", "打标", "连接器", "散热"]
    g2_b = ["订单", "客户", "扩产", "批量", "出货"]

    g3_a = ["TCB", "HBM", "CoWoS", "CoPoS", "CPO", "先进封装"]
    g3_b = ["验证", "打样", "订单", "客户"]

    g4_a = ["共晶", "SiC", "烧结", "固晶", "甲酸", "封装AOI"]
    g4_b = ["订单", "复购", "客户", "批量"]

    def _contains_any(text_upper, keywords):
        pattern = "|".join(re.escape(k.upper()) for k in keywords)
        return text_upper.str.contains(pattern, regex=True, na=False)

    def _match_rule(text_upper, keywords_a, keywords_b):
        return _contains_any(text_upper, keywords_a) & _contains_any(text_upper, keywords_b)

    def _match_all(text_upper):
        return (
            _match_rule(text_upper, g1_a, g1_b)
            | _match_rule(text_upper, g2_a, g2_b)
            | _match_rule(text_upper, g3_a, g3_b)
            | _match_rule(text_upper, g4_a, g4_b)
        )

    title_upper = events_unique["title"].str.upper()
    abstract_upper = events_unique["abstract"].str.upper()
    events_unique["match"] = _match_all(title_upper) | _match_all(abstract_upper)

    # 证券范围：具备有效披露日期且至少有一条非空标题或摘要的股票
    text_available = (
        (events_unique["title"].str.strip() != "")
        | (events_unique["abstract"].str.strip() != "")
    )
    instruments = (
        events_unique.loc[text_available, "instrument"].dropna().unique().tolist()
    )
    instruments = sorted(set(str(x) for x in instruments))

    if not instruments:
        return pd.DataFrame(columns=["date", "instrument", "factor"])

    # 非交易日公告归入下一交易日
    cal_df = pd.DataFrame({"trade_days": out_cal.values})
    events_sorted = events_unique.sort_values("ann_dt").reset_index(drop=True)
    cal_sorted = cal_df.sort_values("trade_days").reset_index(drop=True)

    mapped = pd.merge_asof(
        events_sorted,
        cal_sorted,
        left_on="ann_dt",
        right_on="trade_days",
        direction="forward",
    )
    mapped = mapped.dropna(subset=["trade_days"])

    matched = mapped[mapped["match"]].copy()
    if not matched.empty:
        counts = (
            matched.groupby(["trade_days", "instrument"], as_index=False)
            .size()
            .rename(columns={"trade_days": "date", "size": "match_count"})
        )
        counts["instrument"] = counts["instrument"].astype(str)
        counts["match_count"] = counts["match_count"].astype(int)
    else:
        counts = pd.DataFrame(columns=["date", "instrument", "match_count"])

    # 构建日频面板：交易日 × 证券
    panel = pd.MultiIndex.from_product(
        [out_cal.values, instruments], names=["date", "instrument"]
    ).to_frame(index=False)
    panel["instrument"] = panel["instrument"].astype(str)
    panel = panel.merge(counts, on=["date", "instrument"], how="left")
    panel["match_count"] = panel["match_count"].fillna(0).astype(int)

    # 按证券分组、按交易日排序，计算最近 20 个交易日滚动公告条数
    panel = panel.sort_values(["instrument", "date"]).reset_index(drop=True)
    roll = (
        panel.groupby("instrument", sort=False)["match_count"]
        .rolling(window=20, min_periods=1)
        .sum()
    )
    roll = roll.reset_index(level=0, drop=True).reindex(panel.index)
    panel["factor"] = roll.astype(float)

    # 窗口不足：2020-01-01 起前 19 个交易日保留缺失
    first_19 = out_cal.iloc[:19]
    panel.loc[panel["date"].isin(first_19), "factor"] = float("nan")

    result = panel[["date", "instrument", "factor"]].copy()
    result = result.sort_values(["date", "instrument"]).reset_index(drop=True)
    result["factor"] = pd.to_numeric(result["factor"], errors="coerce")
    result["factor"] = result["factor"].replace(
        [float("inf"), float("-inf")], float("nan")
    )

    return result
