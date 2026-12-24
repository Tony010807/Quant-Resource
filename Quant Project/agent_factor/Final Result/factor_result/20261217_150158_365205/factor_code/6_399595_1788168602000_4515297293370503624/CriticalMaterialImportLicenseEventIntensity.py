# 逻辑构造；使用配套 Wind SQL 的输出。
# 假设/待确认：进口许可或通关公告只是供给改善的代理，许可不等于持续进口，首单进口也可能是一次性事件。
# 假设/待确认：仅计入公告明确指向公司关键原材料或关键生产投入的进口许可、检疫许可、海关放行或首单进口事件；一般进出口不纳入，识别规则需上游统一维护。
# 假设/待确认：252个交易日窗口为研究约定，近似一年内原料供给事件的可验证影响期。
# 假设/待确认：缺少海关进口量、库存和原料成本占比等数据，无法直接验证供给瓶颈缓解程度；因子只捕获事件强度。
# 假设/待确认：公告发布时间戳用于判断信息可得性；缺失时间戳按下一交易日生效，盘后公告顺延。
# 假设/待确认：无公告覆盖或未上市时保留缺失；无合格公告且公告覆盖完整时记0；rolling_sum要求至少一个非缺失值。
# 假设/待确认：不限定材料、行业或地理区域，但公司需有可识别的关键原料进口许可或通关公告披露。

import pandas as pd
import re


def compute_CriticalMaterialImportLicenseEventIntensity(df):
    """
    计算关键原料进口许可/通关事件强度因子。

    因子公式：
        rolling_sum(CRITICAL_MATERIAL_IMPORT_EVENT_COUNT, 252)

    口径要点：
    1. 从 AShareAnnInf 与 AShareCompanyfilings 的公告标题、摘要/正文中，
       识别同时包含“关键原料/关键生产投入”等关键投入语义，
       以及“进口许可/检疫许可/海关放行/首单进口”等许可通关语义的公告。
    2. 同一公告按 object_id 去重；object_id 缺失时按证券、公告时间、标题、文本去重。
    3. 公告按首次可得日对齐：缺失时间戳或盘后公告顺延至下一交易日；
       2020-01-01 前公告不读取。
    4. 对每只股票，从其在公告数据中出现的最早有效公告日开始视为公告覆盖完整；
       覆盖开始前保留 NaN，覆盖开始后无合格事件日记为 0。
    5. 按股票分组、按交易日升序，做 252 个 A 股交易日滚动求和，min_periods=1。
    """
    required_columns = {
        "AShareAnnInf": [
            "s_info_windcode",
            "ann_dt",
            "n_info_title",
            "n_info_ftxt",
            "n_info_fcode",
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

    for table, cols in required_columns.items():
        if table not in df:
            raise ValueError(f"缺少输入表：{table}")
        if not isinstance(df[table], pd.DataFrame):
            raise ValueError(f"输入表 {table} 不是 DataFrame")
        missing = [c for c in cols if c not in df[table].columns]
        if missing:
            raise ValueError(f"输入表 {table} 缺少字段：{missing}")

    def _empty_result():
        return pd.DataFrame(
            {
                "date": pd.Series(dtype="datetime64[ns]"),
                "instrument": pd.Series(dtype="object"),
                "factor": pd.Series(dtype="float64"),
            }
        )

    # 交易日历，保持传入数据不变
    cal = df["AShareCalendar"][["trade_days"]].copy()
    cal["trade_days"] = pd.to_datetime(cal["trade_days"], errors="coerce").dt.normalize()
    cal = (
        cal.dropna(subset=["trade_days"])
        .drop_duplicates(subset=["trade_days"])
        .sort_values("trade_days")
        .reset_index(drop=True)
    )
    if cal.empty:
        return _empty_result()

    obs_days = (
        cal.loc[cal["trade_days"] >= pd.Timestamp("2020-01-01"), "trade_days"]
        .drop_duplicates()
        .sort_values()
        .reset_index(drop=True)
    )
    if obs_days.empty:
        return _empty_result()

    max_obs_day = obs_days.max()

    # 统一两个公告表的字段，所有中间处理均使用副本
    def _prep_ann(table_name, title_col, text_col):
        tmp = df[table_name][
            ["s_info_windcode", "ann_dt", title_col, text_col, "object_id"]
        ].copy()
        tmp["s_info_windcode"] = tmp["s_info_windcode"].astype("string").str.strip()
        tmp["ann_dt"] = pd.to_datetime(tmp["ann_dt"], errors="coerce")
        tmp["_title"] = tmp[title_col].fillna("").astype(str)
        tmp["_text"] = tmp[text_col].fillna("").astype(str)
        tmp = tmp.rename(columns={"s_info_windcode": "instrument"})
        return tmp[["instrument", "ann_dt", "_title", "_text", "object_id"]]

    ann = _prep_ann("AShareAnnInf", "n_info_title", "n_info_ftxt")
    fil = _prep_ann(
        "AShareCompanyfilings", "s_est_flstitle_inst", "s_est_flsabstract_inst"
    )
    all_ann = pd.concat([ann, fil], ignore_index=True)

    all_ann = all_ann.dropna(subset=["instrument", "ann_dt"]).copy()
    all_ann["instrument"] = all_ann["instrument"].astype(str).str.strip()
    all_ann = all_ann[
        (all_ann["instrument"] != "")
        & (all_ann["instrument"].str.lower() != "nan")
        & (all_ann["ann_dt"] >= pd.Timestamp("2020-01-01"))
    ].copy()
    if all_ann.empty:
        return _empty_result()

    # 关键词识别：必须同时出现关键生产投入语义和进口许可/检疫/放行/首单进口语义
    material_keywords = [
        "关键原料",
        "关键原材料",
        "关键生产投入",
        "关键原辅料",
        "关键物料",
        "主要原料",
        "主要原材料",
        "主要生产投入",
        "核心原料",
        "核心原材料",
        "核心生产投入",
        "重要原料",
        "重要原材料",
        "重要生产投入",
    ]
    license_keywords = [
        "进口许可",
        "进口许可证",
        "进口审批",
        "进境许可",
        "进境动植物检疫许可证",
        "进境动植物检疫许可",
        "检疫许可证",
        "检疫许可",
        "海关放行",
        "通关放行",
        "进口通关",
        "进口清关",
        "首单进口",
        "首批进口",
        "首次进口",
        "首船进口",
        "首单到港",
    ]
    material_pattern = "|".join(re.escape(k) for k in material_keywords)
    license_pattern = "|".join(re.escape(k) for k in license_keywords)

    text_all = all_ann["_title"] + " " + all_ann["_text"]
    all_ann["_qualified"] = text_all.str.contains(
        material_pattern, regex=True, na=False
    ) & text_all.str.contains(license_pattern, regex=True, na=False)

    # 同一公告去重：有 object_id 时按 object_id 聚合，合格标记取 any，公告时间取最早；
    # object_id 缺失时按证券、公告时间、标题、文本去重，并优先保留合格记录。
    all_ann["_object_id_str"] = all_ann["object_id"].astype("string").str.strip()
    oid = all_ann["_object_id_str"]
    has_id = (
        oid.notna()
        & (oid.str.len().fillna(0) > 0)
        & (~oid.str.lower().isin(["nan"]))
    )

    with_id = all_ann.loc[has_id].copy()
    without_id = all_ann.loc[~has_id].copy()

    if not with_id.empty:
        grouped_with_id = with_id.groupby("_object_id_str", as_index=False).agg(
            instrument=("instrument", "first"),
            ann_dt=("ann_dt", "min"),
            _qualified=("_qualified", "any"),
        )
    else:
        grouped_with_id = pd.DataFrame(
            columns=["instrument", "ann_dt", "_qualified"]
        )

    if not without_id.empty:
        without_id = without_id.sort_values(
            ["instrument", "ann_dt", "_title", "_text", "_qualified"],
            ascending=[True, True, True, True, False],
        )
        without_id = without_id.drop_duplicates(
            subset=["instrument", "ann_dt", "_title", "_text"], keep="first"
        )
        grouped_without_id = without_id[
            ["instrument", "ann_dt", "_qualified"]
        ].copy()
    else:
        grouped_without_id = pd.DataFrame(
            columns=["instrument", "ann_dt", "_qualified"]
        )

    announcements = pd.concat(
        [grouped_with_id, grouped_without_id], ignore_index=True
    ).dropna(subset=["instrument", "ann_dt"])
    if announcements.empty:
        return _empty_result()

    # 公告首次可得日：缺失时间戳或盘后公告顺延至下一交易日
    dt = announcements["ann_dt"]
    time_of_day = (
        dt.dt.hour * 3600
        + dt.dt.minute * 60
        + dt.dt.second
        + dt.dt.microsecond / 1_000_000.0
    )
    no_time = time_of_day == 0
    after_close = time_of_day > 15 * 3600
    next_day = no_time | after_close

    base_date = dt.dt.normalize()
    base_date = base_date.where(
        ~next_day, base_date + pd.Timedelta(days=1)
    )
    announcements["base_date"] = base_date

    # merge_asof 前双方分别按时间键全局升序排列
    events_sorted = announcements.sort_values("base_date")
    cal_sorted = cal.sort_values("trade_days")

    merged = pd.merge_asof(
        events_sorted,
        cal_sorted,
        left_on="base_date",
        right_on="trade_days",
        direction="forward",
    )
    merged = merged.rename(columns={"trade_days": "effective_date"})
    merged = merged.dropna(subset=["effective_date"])
    merged = merged[
        (merged["effective_date"] >= pd.Timestamp("2020-01-01"))
        & (merged["effective_date"] <= max_obs_day)
    ].copy()
    if merged.empty:
        return _empty_result()

    # 每只股票的公告覆盖开始日：取该证券最早有效公告日
    coverage = (
        merged.groupby("instrument", as_index=False)["effective_date"]
        .min()
        .rename(columns={"effective_date": "coverage_start"})
    )

    # 合格事件按证券和有效交易日计数，单位：件/日
    qualified = merged.loc[merged["_qualified"]].copy()
    if not qualified.empty:
        event_counts = (
            qualified.groupby(["instrument", "effective_date"], as_index=False)
            .size()
            .rename(columns={"size": "event_count"})
        )
    else:
        event_counts = pd.DataFrame(
            columns=["instrument", "effective_date", "event_count"]
        )

    instruments = (
        coverage["instrument"].dropna().astype(str).unique().tolist()
    )
    if not instruments:
        return _empty_result()
    instruments = sorted(instruments)

    # 构建日频面板：每个观察交易日 × 每只公告覆盖证券
    panel = pd.MultiIndex.from_product(
        [obs_days.tolist(), instruments], names=["date", "instrument"]
    ).to_frame(index=False)

    panel = panel.merge(coverage, on="instrument", how="left")

    if not event_counts.empty:
        event_counts = event_counts.rename(
            columns={"effective_date": "date"}
        )
        panel = panel.merge(
            event_counts, on=["date", "instrument"], how="left"
        )
    else:
        panel["event_count"] = float("nan")

    # 覆盖开始前：缺失；覆盖开始后：无合格事件记 0，有事件记计数
    panel["_event"] = float("nan")
    covered_mask = panel["coverage_start"].notna() & (
        panel["date"] >= panel["coverage_start"]
    )
    panel.loc[covered_mask, "_event"] = panel.loc[
        covered_mask, "event_count"
    ].fillna(0.0)

    # 按证券分组、按交易日升序，做 252 日滚动求和
    panel = panel.sort_values(["instrument", "date"]).reset_index(drop=True)
    rolling_sum = (
        panel.groupby("instrument", sort=False)["_event"]
        .rolling(window=252, min_periods=1)
        .sum()
    )
    panel["factor"] = (
        rolling_sum.reset_index(level=0, drop=True).sort_index()
    )

    panel["factor"] = pd.to_numeric(panel["factor"], errors="coerce")
    panel["factor"] = panel["factor"].replace(
        [float("inf"), float("-inf")], float("nan")
    )

    out = panel[["date", "instrument", "factor"]].copy()
    out = out.sort_values(["date", "instrument"]).reset_index(drop=True)
    return out
