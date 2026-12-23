# 逻辑构造；使用配套 Wind SQL 的输出。
# 假设/待确认：原文只说明新品上市/获批及其增长意义，未给出事件频率与持续期；252个交易日窗口为研究约定，近似一年内新品商业化可见期。
# 假设/待确认：事件计数由公告标题/摘要的关键词与规则识别，需上游维护统一词典；这是原文未列出的代理，误分类和漏报会造成噪声。
# 假设/待确认：同一公告多次提及同一产品只计一次；同日多个不同产品可计数多次。
# 假设/待确认：公告发布时间戳用于判断信息可得性；缺失时间戳按下一交易日生效，盘后公告顺延。
# 假设/待确认：新品获批/上市不等于销售成功；因子只度量产品组合扩张和增长期权强度，不直接预测具体收入。
# 假设/待确认：无公告覆盖或未上市时保留缺失；无合格公告且公告覆盖完整时记0；rolling_sum要求至少一个非缺失值。
# 假设/待确认：不限定行业或产品品类，但公司需有可识别的产品注册、上市或获批公告披露。

import pandas as pd
import re


def compute_ProductPortfolioExpansionEventIntensity(df):
    """
    计算产品组合扩张事件强度因子。

    因子口径：
    - 从 AShareAnnInf 与 AShareCompanyfilings 的公告标题、摘要中，按统一产品事件词典识别
      产品上市、获批、获得注册证/批准文号、首款认定、新品类推出等事件；
    - 同一公告优先按 object_id 跨表去重；object_id 缺失时使用稳定键去重；
    - 同一公告保留有效时间戳优先、且同日取最早的有效公告时间；
    - 按公告首次可得日进入当日事件计数，盘后公告、缺失时间戳公告顺延至下一交易日；
    - 先对公告去重并计算首次可得日，再剔除首次可得日早于 2020-01-01 的记录；
    - 对每只股票按交易日升序计算 252 个 A 股交易日的滚动事件计数和，min_periods=1；
    - 股票在公告覆盖开始前保留缺失，覆盖开始后无合格事件计 0；
    - 仅输出 2020-01-01 起的 A 股交易日，每证券每日最多一行。

    参数
    ----------
    df : dict
        键为表名，值为 Wind 原始记录 DataFrame。需要包含：
        AShareAnnInf、AShareCompanyfilings、AShareCalendar。

    返回
    ----------
    pandas.DataFrame
        恰好包含 date、instrument、factor 三列。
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

    # 显式检查表和列是否齐备
    for table, cols in required_columns.items():
        if table not in df:
            raise ValueError(f"缺少输入表：{table}")
        missing_cols = [c for c in cols if c not in df[table].columns]
        if missing_cols:
            raise ValueError(f"表 {table} 缺少列：{missing_cols}")

    def _empty_output():
        return pd.DataFrame(columns=["date", "instrument", "factor"])

    # 交易日历：严格使用传入的 AShareCalendar.trade_days
    cal = df["AShareCalendar"][["trade_days"]].copy()
    cal["trade_date"] = pd.to_datetime(cal["trade_days"], errors="coerce").dt.normalize()
    cal = (
        cal.dropna(subset=["trade_date"])
        .drop_duplicates("trade_date")
        .sort_values("trade_date")
    )
    trade_days = cal["trade_date"].reset_index(drop=True)
    if trade_days.empty:
        return _empty_output()

    trade_index = pd.DatetimeIndex(trade_days)
    output_days = trade_days[trade_days >= pd.Timestamp("2020-01-01")].reset_index(drop=True)
    if output_days.empty:
        return _empty_output()

    def _prep_ann(table, inst_col, ann_col, title_col, abstract_col, source):
        """提取并统一公告表字段，不修改传入数据。"""
        raw = df[table][[inst_col, ann_col, title_col, abstract_col, "object_id"]].copy()
        raw = raw.rename(
            columns={
                inst_col: "instrument",
                ann_col: "ann_dt",
                title_col: "title",
                abstract_col: "abstract",
            }
        )
        raw["instrument"] = raw["instrument"].astype("string").str.strip().str.upper()
        raw["ann_dt"] = pd.to_datetime(raw["ann_dt"], errors="coerce")
        if getattr(raw["ann_dt"].dt, "tz", None) is not None:
            raw["ann_dt"] = raw["ann_dt"].dt.tz_localize(None)
        raw["title"] = raw["title"].astype("string").fillna("")
        raw["abstract"] = raw["abstract"].astype("string").fillna("")
        raw["object_id"] = raw["object_id"].astype("string").str.strip().fillna("")
        raw["source"] = source
        return raw

    ann1 = _prep_ann(
        "AShareAnnInf",
        "s_info_windcode",
        "ann_dt",
        "n_info_title",
        "n_info_ftxt",
        "AnnInf",
    )
    ann2 = _prep_ann(
        "AShareCompanyfilings",
        "s_info_windcode",
        "ann_dt",
        "s_est_flstitle_inst",
        "s_est_flsabstract_inst",
        "Companyfilings",
    )

    announcements = pd.concat([ann1, ann2], ignore_index=True)
    announcements = announcements.dropna(subset=["instrument", "ann_dt"]).copy()
    announcements = announcements[announcements["instrument"] != ""].copy()

    # 仅保留 A 股 Wind 代码格式，并排除 B 股代码；不按公司、行业或指数成分缩小范围
    a_share_mask = announcements["instrument"].str.match(
        r"^\d{6}\.(SH|SZ|BJ)$", na=False
    ) & ~announcements["instrument"].str.match(
        r"^(900|200)\d{3}\.(SH|SZ)$", na=False
    )
    announcements = announcements[a_share_mask].copy()
    if announcements.empty:
        return _empty_output()

    announcements["ann_date"] = announcements["ann_dt"].dt.normalize()
    hour = announcements["ann_dt"].dt.hour
    minute = announcements["ann_dt"].dt.minute
    second = announcements["ann_dt"].dt.second
    announcements["missing_time"] = (hour == 0) & (minute == 0) & (second == 0)
    announcements["after_hours"] = hour >= 15

    # 跨表去重：优先 object_id；同一 object_id 优先有效时间戳，再取最早公告时间。
    announcements["sort_missing"] = announcements["missing_time"].astype("int8")
    announcements["sort_dt"] = announcements["ann_dt"]

    has_id = announcements["object_id"].notna() & (announcements["object_id"] != "")
    id_part = (
        announcements[has_id]
        .sort_values(["sort_missing", "sort_dt", "instrument", "source"])
        .drop_duplicates("object_id", keep="first")
        .copy()
    )

    no_id = announcements[~has_id].copy()

    def _norm_text(text_series):
        """归一化文本，用于 object_id 缺失时的稳定去重键。"""
        return (
            text_series.fillna("")
            .astype(str)
            .str.lower()
            .str.replace(r"[^\u4e00-\u9fffA-Za-z0-9]+", "", regex=True)
        )

    if not no_id.empty:
        norm_title = _norm_text(no_id["title"])
        norm_abstract = _norm_text(no_id["abstract"])
        stable_key = (
            no_id["instrument"].fillna("")
            + "|"
            + no_id["ann_dt"].dt.strftime("%Y%m%d%H%M%S").fillna("")
            + "|"
            + norm_title
            + "|"
            + norm_abstract
        )
        # 文本均为空时加入原行号，避免把同日同公司的不同空白公告误合并
        empty_text = (norm_title == "") & (norm_abstract == "")
        if empty_text.any():
            stable_key.loc[empty_text] = (
                stable_key.loc[empty_text]
                + "|row"
                + no_id.index[empty_text].astype(str)
            )
        no_id["dedup_key"] = stable_key
        no_id = (
            no_id.sort_values(["sort_missing", "sort_dt", "instrument", "dedup_key"])
            .drop_duplicates("dedup_key", keep="first")
            .copy()
        )

    if id_part.empty and no_id.empty:
        return _empty_output()

    announcements = pd.concat([id_part, no_id], ignore_index=True, sort=False)
    if announcements.empty:
        return _empty_output()

    # 判断公告首次可得日：盘前/盘中公告且公告日为交易日时当日生效；
    # 盘后公告、缺失时间戳公告、非交易日公告均顺延至下一交易日。
    ann_dates = pd.DatetimeIndex(announcements["ann_date"])
    len_td = len(trade_index)

    pos_same = trade_index.searchsorted(ann_dates, side="left")
    pos_same_clipped = pos_same.clip(max=len_td - 1)
    same_or_next = pd.Series(
        trade_days.iloc[pos_same_clipped].to_numpy(),
        index=announcements.index,
        dtype="datetime64[ns]",
    )
    is_trade_day = pd.Series(
        (pos_same < len_td)
        & (same_or_next.to_numpy() == announcements["ann_date"].to_numpy()),
        index=announcements.index,
    )

    pos_next = trade_index.searchsorted(ann_dates, side="right")
    next_strict = pd.Series(pd.NaT, index=announcements.index, dtype="datetime64[ns]")
    mask_next = pos_next < len_td
    if mask_next.any():
        next_strict.loc[mask_next] = trade_days.iloc[pos_next[mask_next]].to_numpy()

    effective_same_day = (~announcements["missing_time"]) & (~announcements["after_hours"])
    avail_date = next_strict.copy()
    use_same = effective_same_day & is_trade_day
    avail_date.loc[use_same] = announcements.loc[use_same, "ann_date"]
    announcements["avail_date"] = avail_date

    announcements = announcements.dropna(subset=["avail_date"]).copy()
    # 先完成去重，再按首次可得日剔除 2020-01-01 前记录
    announcements = announcements[
        announcements["avail_date"] >= pd.Timestamp("2020-01-01")
    ].reset_index(drop=True)
    if announcements.empty:
        return _empty_output()

    def _contains_any(text_series, terms):
        """向量化判断文本是否包含任一关键词。"""
        if not terms:
            return pd.Series(False, index=text_series.index)
        pattern = "|".join(re.escape(t) for t in terms)
        return text_series.str.contains(pattern, regex=True, na=False)

    def _mark_product_events(ann):
        """按收紧后的产品上市/获批事件词典标记公告事件。"""
        title_text = ann["title"].fillna("").astype(str)
        abstract_text = ann["abstract"].fillna("").astype(str)

        # 产品对象词：用于与完成性动作强共现，避免服务、品牌宣传等噪声
        product_terms = [
            "产品",
            "药品",
            "药物",
            "医疗器械",
            "器械",
            "保健食品",
            "食品",
            "化妆品",
            "消费品",
            "商品",
            "制剂",
            "疫苗",
            "中药",
            "化药",
            "生物药",
            "设备",
            "试剂",
            "原料药",
            "注册证",
            "注册证书",
            "注册批件",
            "生产批件",
            "批准文号",
            "注册证号",
            "批件",
            "管线",
            "适应症",
            "剂型",
            "配方",
            "生物制品",
            "血液制品",
            "诊断试剂",
            "医用耗材",
            "医疗设备",
            "中药饮片",
            "中成药",
            "化学药",
            "创新药",
            "仿制药",
            "保健品",
            "特医食品",
            "婴幼儿配方乳粉",
            "农药",
            "兽药",
            "饲料添加剂",
            "肥料",
            "种子",
            "新材料",
            "新设备",
            "新工艺",
            "新配方",
            "新剂型",
            "新规格",
        ]

        # 获批/注册类完成性动作：不包含单独的“注册申请”“注册受理”
        approval_terms = [
            "获批",
            "批准",
            "获准上市",
            "批准上市",
            "获批上市",
            "获得批准",
            "取得批准",
            "批准注册",
            "注册批准",
            "获批注册",
            "获准注册",
            "通过注册",
            "获得上市批准",
            "上市许可",
            "生产许可",
            "批准生产",
            "获得注册证",
            "取得注册证",
            "获批注册证",
            "批准注册证",
            "注册证获批",
            "获得注册证书",
            "取得注册证书",
            "注册证书获批",
            "获得注册批件",
            "取得注册批件",
            "注册批件获批",
            "获得生产批件",
            "取得生产批件",
            "生产批件获批",
            "获得批准文号",
            "取得批准文号",
            "批准文号获批",
            "药品注册证书",
            "医疗器械注册证",
            "批准通知书",
            "批准证书",
            "许可证书",
            "获得许可",
            "取得许可",
            "批准证明文件",
            "注册证明文件",
            "注册申请获批",
            "上市申请获批",
            "通过审批",
            "获得审批",
        ]

        # 上市/商业化类强动作（不含“推出”“发布”，后者需与首款/新品类共现）
        launch_terms = [
            "上市",
            "商业化",
            "获准上市",
            "批准上市",
            "获批上市",
        ]

        # 首款、首证、新品类等对象/首款词，仅作为对象词使用
        first_new_terms = [
            "首款",
            "首个",
            "首例",
            "首证",
            "首仿",
            "首台",
            "首批",
            "新品类",
            "新品",
            "新产品",
            "产品线",
            "系列产品",
        ]

        # 与首款/新品类共现的商业化动作，排除“获得”“取得”“通过”等宽词
        commercial_terms = (
            approval_terms
            + launch_terms
            + ["推出", "发布", "认定", "商业化"]
        )

        # 强制排除定期报告、公司治理、公司上市等非产品事件公告；
        # 不包含“董事会”，避免误排“董事会关于获得药品注册证书的公告”。
        hard_noise_terms = [
            "年度报告",
            "半年度报告",
            "季度报告",
            "定期报告",
            "年报",
            "半年报",
            "季报",
            "报告摘要",
            "业绩预告",
            "业绩快报",
            "招股说明书",
            "上市公告书",
            "募集说明书",
            "债券",
            "评级报告",
            "审计报告",
            "内部控制",
            "社会责任",
            "环境、社会及管治",
            "ESG",
            "股东大会",
            "公司章程",
            "独立董事",
            "法律意见书",
            "保荐",
            "持续督导",
            "关联交易",
            "对外担保",
            "诉讼",
            "仲裁",
            "风险提示",
            "股票交易异常波动",
            "停牌",
            "复牌",
            "退市",
            "分红",
            "权益分派",
            "回购",
            "增持",
            "减持",
            "股权激励",
            "员工持股",
            "可转债",
            "投资者关系",
            "调研",
            "路演",
            "媒体",
            "澄清",
            "更正",
            "人事变动",
            "证券变动",
            "股份变动",
        ]

        # 营销、合作、合同等软噪声：仅在标题本身不是强产品事件时过滤
        soft_noise_terms = [
            "品牌宣传",
            "广告",
            "营销",
            "推广",
            "赞助",
            "展会",
            "品牌活动",
            "战略合作",
            "签约",
            "合作协议",
            "框架协议",
            "谅解备忘录",
            "中标",
            "合同",
            "订单",
            "采购",
            "招标",
            "投资",
            "融资",
            "质押",
            "解除质押",
            "发布会",
            "品牌",
            "宣传",
            "活动",
        ]

        # 公司上市相关噪声，与产品上市区分
        company_listing_terms = [
            "首次公开发行",
            "股票上市",
            "上市公告书",
            "上市规则",
            "上市交易",
            "上市地位",
            "上市日期",
            "于香港联合交易所上市",
            "于上海证券交易所上市",
            "于深圳证券交易所上市",
            "于北京证券交易所上市",
            "发行股份",
            "发行股票",
            "股票发行",
            "IPO",
            "招股说明书",
            "募集说明书",
        ]

        # 标题事件：产品对象 + 获批/上市完成性动作；
        # 或首款/新品类 + 明确商业化动作。
        has_product_title = _contains_any(title_text, product_terms)
        has_approval_title = _contains_any(title_text, approval_terms)
        has_launch_title = _contains_any(title_text, launch_terms)
        has_first_new_title = _contains_any(title_text, first_new_terms)
        has_commercial_title = _contains_any(title_text, commercial_terms)

        title_event = (
            (has_product_title & (has_approval_title | has_launch_title))
            | (has_first_new_title & has_commercial_title)
        )

        # 摘要事件：摘要可独立提供产品对象与动作共现，不要求标题先含产品对象词
        has_product_abstract = _contains_any(abstract_text, product_terms)
        has_approval_abstract = _contains_any(abstract_text, approval_terms)
        has_launch_abstract = _contains_any(abstract_text, launch_terms)
        has_first_new_abstract = _contains_any(abstract_text, first_new_terms)
        has_commercial_abstract = _contains_any(abstract_text, commercial_terms)

        abstract_event = (
            (has_product_abstract & (has_approval_abstract | has_launch_abstract))
            | (has_first_new_abstract & has_commercial_abstract)
        )

        hard_noise_title = _contains_any(title_text, hard_noise_terms)
        soft_noise_title = _contains_any(title_text, soft_noise_terms)
        company_listing_noise_title = _contains_any(title_text, company_listing_terms)

        # 噪声过滤：定期报告/公司上市等硬噪声无条件排除；
        # 营销合作等软噪声仅在标题自身不是强产品事件时生效，避免误排“新产品发布会”等。
        event_flag = (
            (title_event | abstract_event)
            & ~hard_noise_title
            & ~company_listing_noise_title
            & (~soft_noise_title | title_event)
        )
        return event_flag.astype(int)

    announcements["event_flag"] = _mark_product_events(announcements)

    # 每只股票的公告覆盖开始日：过滤后公告中首次出现的可得日
    coverage = (
        announcements.groupby("instrument", as_index=False)["avail_date"]
        .min()
        .rename(columns={"avail_date": "coverage_start"})
    )

    # 每只股票每日合格事件计数：同一公告已去重，每个公告计 1 件
    events = (
        announcements[announcements["event_flag"] == 1]
        .groupby(["instrument", "avail_date"], as_index=False)
        .size()
        .rename(columns={"size": "event_count"})
    )

    instruments = (
        announcements["instrument"].drop_duplicates().sort_values().reset_index(drop=True)
    )
    if instruments.empty:
        return _empty_output()

    # 构造日频面板：公告覆盖股票池 × 2020-01-01 起交易日
    panel = output_days.rename("date").to_frame()
    panel["key"] = 1
    inst_df = pd.DataFrame({"instrument": instruments, "key": 1})
    panel = panel.merge(inst_df, on="key", how="inner").drop(columns="key")
    panel = panel.sort_values(["instrument", "date"]).reset_index(drop=True)

    # 合并覆盖开始日
    panel = panel.merge(coverage, on="instrument", how="left")

    # 合并每日事件计数
    panel = panel.merge(
        events,
        left_on=["instrument", "date"],
        right_on=["instrument", "avail_date"],
        how="left",
    )
    if "avail_date" in panel.columns:
        panel = panel.drop(columns="avail_date")

    # 覆盖开始后无合格事件计 0；覆盖开始前保留缺失
    panel["event_count"] = panel["event_count"].fillna(0)
    panel.loc[panel["date"] < panel["coverage_start"], "event_count"] = float("nan")

    # 按证券分组，按交易日升序，252 个 A 股交易日滚动求和，min_periods=1
    panel = panel.sort_values(["instrument", "date"]).reset_index(drop=True)
    panel["factor"] = panel.groupby("instrument", sort=False)["event_count"].transform(
        lambda s: s.rolling(window=252, min_periods=1).sum()
    )

    # 非有限值转为缺失
    panel["factor"] = pd.to_numeric(panel["factor"], errors="coerce")
    panel["factor"] = panel["factor"].replace(
        [float("inf"), float("-inf")], float("nan")
    )

    out = panel[["date", "instrument", "factor"]].copy()
    out = out[out["date"] >= pd.Timestamp("2020-01-01")]
    out = (
        out.drop_duplicates(["date", "instrument"])
        .sort_values(["date", "instrument"])
        .reset_index(drop=True)
    )
    return out
