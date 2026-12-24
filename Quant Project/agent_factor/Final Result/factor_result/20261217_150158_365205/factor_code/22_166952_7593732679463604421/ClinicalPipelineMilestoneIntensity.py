# 逻辑构造；使用配套 Wind SQL 的输出。
# 假设/待确认：研究约定：里程碑事件的识别依赖公告标题与摘要的关键词与栏目规则，属于上游文本处理步骤；Wind表索引仅说明公告表用途，字段粒度与可解析性留待Wind_Mapping确认。
# 假设/待确认：原文事实：JX2414、JX2201、康复新肠溶胶囊、盐酸考来维仑片等具体管线与临床阶段仅为证据，不作为筛选条件、常量或缺失替代值，也未按治疗领域分组。
# 假设/待确认：研究约定：里程碑事件提升获批概率但不等于最终获批，且不同阶段（IND受理与III期数据）信息含量差异较大；本因子按事件次数等权计数，未区分阶段权重，属于简化研究约定。
# 假设/待确认：研究约定：研发费用、管线总数等低频辅助指标未进入公式，以避免季度数据主导日频信号；如需按投入规模标准化，须另行确认可得时点一致的季度字段。
# 假设/待确认：数据限制：公告覆盖不足、上市未满窗口或长期停牌的证券置缺失，不做填补；部分临床进展仅在定期报告或投资者关系活动中披露，可能造成事件漏识别。
# 假设/待确认：事件时点约定：以公告发布时点判断信息可得性，收盘后公告计入下一交易日。

import pandas as pd


def _map_to_trade_day(dt_series: pd.Series, trade_days: pd.DatetimeIndex) -> pd.Series:
    """
    将公告时点映射到可用的 A 股交易日。

    约定：
    - 若公告时间明确晚于 15:00:00，则视为收盘后公告，归入下一交易日；
    - 其余情况归入公告日期当日或之后的第一个交易日；
    - 无可用交易日时返回 NaT。
    """
    dt = pd.to_datetime(dt_series, errors="coerce")
    normalized = dt.dt.normalize()

    # 仅对带有明确时间且晚于 15:00:00 的公告顺延一日
    after_close = (
        (dt.dt.hour > 15)
        | ((dt.dt.hour == 15) & ((dt.dt.minute > 0) | (dt.dt.second > 0)))
    )
    base = normalized.copy()
    base = base.mask(after_close, normalized + pd.Timedelta(days=1))

    cal = pd.DatetimeIndex(trade_days).sort_values()
    mapped = pd.Series(pd.NaT, index=dt.index, dtype="datetime64[ns]")
    if len(cal) == 0:
        return mapped

    valid_base = base.notna()
    pos = pd.Series(len(cal), index=base.index, dtype="int64")
    if valid_base.any():
        pos.loc[valid_base] = cal.searchsorted(
            pd.DatetimeIndex(base.loc[valid_base]), side="left"
        )

    valid = valid_base & (pos < len(cal))
    if valid.any():
        mapped.loc[valid] = cal.take(pos.loc[valid].to_numpy())

    return mapped


def _pipeline_milestone_mask(content: pd.Series, title: pd.Series) -> pd.Series:
    """
    在公告标题与摘要范围内识别药品临床/注册里程碑事件。

    识别范围严格限定为：
    - 临床试验批准、临床批件、临床试验通知书、获准/同意开展临床试验；
    - IND、NDA、ANDA 等药品注册节点；
    - 药品注册/上市/临床申请受理、提交、递交、申报；
    - 临床阶段推进及关键临床节点。

    同时显式排除：
    - 非临床研究、临床前研究、毒理/药理/药代等非临床试验公告；
    - 首次公开发行、股票发行上市、可转债、配股、增发等股权融资公告；
    - 工商注册、商标注册、注册地址、域名注册、软件著作权、专利等非管线公告。

    参数
    ----
    content : pd.Series
        用于关键词匹配的文本，限定为公告标题或标题+摘要，不使用公告全文。
    title : pd.Series
        公告标题，用于排除非管线类公告，避免摘要背景性表述误伤。

    返回
    ----
    pd.Series
        布尔序列，True 表示该公告被识别为管线里程碑事件。
    """
    txt = content.fillna("").astype(str)
    title_txt = title.fillna("").astype(str)
    upper = txt.str.upper()

    # 显式排除股权发行上市、工商/商标注册、非临床研究等非管线公告。
    exclude = title_txt.str.contains(
        r"非临床|临床前|毒理|药理|药代|"
        r"首次公开发行|公开发行股票|向不特定对象发行|向特定对象发行|"
        r"可转换公司债券|可转债|配股|增发|股票上市|上市辅导|上市保荐|IPO|"
        r"并购重组|重大资产重组|工商|商标|注册地址|域名注册|软件著作权|专利",
        regex=True,
        na=False,
        case=False,
    )

    mask = pd.Series(False, index=txt.index, dtype=bool)

    # 1）临床试验批准、临床批件、临床试验通知书、获准/同意开展临床试验。
    # 使用 (?<!非) 与 (?!前) 排除“非临床”“临床前”等非临床试验语境。
    mask |= txt.str.contains(
        r"(?:药物)?(?<!非)临床(?!前)(?:试验)?(?:申请)?(?:获得|获|取得)?"
        r"(?:批准|批件|获准|同意|通知书|许可|备案)|"
        r"(?:批准|批件|获准|同意开展|通知书|许可|备案).{0,30}(?<!非)临床(?!前)|"
        r"临床试验通知书|临床批件|药物临床试验批准通知书",
        regex=True,
        na=False,
    )

    # 2）IND/NDA/ANDA 等英文药品注册节点。
    mask |= upper.str.contains(
        r"(?<![A-Z0-9])(?:IND|NDA|ANDA)(?![A-Z0-9])",
        regex=True,
        na=False,
    )

    # 3）药品注册/上市/临床申请受理、提交、递交、申报。
    drug_context = (
        r"(?:药品|药物|新药|仿制药|创新药|生物制品|化学药|中药|疫苗|抗体|"
        r"注射液|片剂|片|胶囊|颗粒|口服液|软膏|滴眼液|原料药|制剂)"
    )
    reg_action = r"(?:注册申请|上市申请|临床申请|注册受理|受理|提交|递交|申报)"
    mask |= txt.str.contains(
        drug_context + r".{0,30}" + reg_action
        + r"|"
        + reg_action + r".{0,30}" + drug_context,
        regex=True,
        na=False,
    )

    # 4）临床阶段推进或关键临床节点：临床II期、III期进展、入组、首例、数据、主要终点等。
    mask |= txt.str.contains(
        r"(?<!非)临床(?!前).{0,50}"
        r"(?:I期|II期|III期|IV期|1期|2期|3期|4期|阶段|进展|入组|首例|启动|"
        r"完成|数据|主要终点|期中分析|结果|达到|获批|推进)|"
        r"(?:I期|II期|III期|IV期|1期|2期|3期|4期).{0,50}(?<!非)临床(?!前)",
        regex=True,
        na=False,
    )

    # 5）英文临床节点。
    mask |= upper.str.contains(
        r"PHASE\s*(?:I|II|III|IV|1|2|3|4)",
        regex=True,
        na=False,
    )
    mask |= upper.str.contains(
        r"CLINICAL\s+(?:TRIAL|STUDY).{0,60}"
        r"(?:APPROV|ACCEPT|ENROLL|COMPLET|DATA|ENDPOINT|RESULT|INITIAT|START)",
        regex=True,
        na=False,
    )

    # 6）标题/摘要未出现“临床”字样但确属关键临床节点时，要求同时出现药品/剂型语境。
    clinical_node = (
        r"(?:完成|达到|获得).{0,20}"
        r"(?:首例|入组|主要终点|期中分析|临床数据|数据读出)"
    )
    mask |= txt.str.contains(
        drug_context + r".{0,50}" + clinical_node
        + r"|"
        + clinical_node + r".{0,50}" + drug_context,
        regex=True,
        na=False,
    )

    return mask & ~exclude


def compute_ClinicalPipelineMilestoneIntensity(df: dict) -> pd.DataFrame:
    """
    计算 ClinicalPipelineMilestoneIntensity 因子。

    因子定义为：
        rolling_sum(PIPELINE_MILESTONE_EVENT_COUNT, 250)

    其中 PIPELINE_MILESTONE_EVENT_COUNT 为个股日频事件计数：
    - 公告经通用文本规则识别为临床试验批准/临床批件、IND/NDA/ANDA
      注册受理、临床阶段推进或关键临床节点披露时记为 1；
    - 同日同证券多份里程碑公告去重后最多计 1 次；
    - 已覆盖公告但无里程碑事件的交易日计 0；
    - 无公告表覆盖的证券保持缺失；
    - 按证券分组，在观察日（含）向前 250 个 A 股交易日窗口内求和，
      min_periods=250，窗口不足时保持缺失。

    输出仅包含 2020-01-01 起的 A 股交易日，每个交易日和证券最多一行。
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
        "AShareEODPrices": [
            "s_info_windcode",
            "trade_dt",
            "s_dq_tradestatus",
        ],
        "AShareDescription": [
            "s_info_windcode",
            "s_info_listdate",
        ],
        "AShareCalendar": [
            "trade_days",
        ],
    }

    # 显式检查输入表与字段是否齐备。
    for table, cols in required_columns.items():
        if table not in df:
            raise ValueError(f"缺少输入表: {table}")
        missing = [c for c in cols if c not in df[table].columns]
        if missing:
            raise ValueError(f"表 {table} 缺少列: {missing}")

    start_date = pd.Timestamp("2020-01-01")

    # ------------------------------------------------------------------
    # 1. 构建 A 股交易日历，仅保留 2020-01-01 起的交易日。
    # ------------------------------------------------------------------
    cal = df["AShareCalendar"][["trade_days"]].copy()
    cal["trade_days"] = pd.to_datetime(
        cal["trade_days"], errors="coerce"
    ).dt.normalize()
    trade_days = (
        cal["trade_days"]
        .dropna()
        .drop_duplicates()
        .sort_values()
        .reset_index(drop=True)
    )
    trade_days = trade_days[trade_days >= start_date].reset_index(drop=True)

    if trade_days.empty:
        return pd.DataFrame(columns=["date", "instrument", "factor"])

    trade_day_index = pd.DatetimeIndex(trade_days)

    # ------------------------------------------------------------------
    # 2. 从交易所日行情确定输出证券范围及日频输出行。
    #    不猜测交易状态枚举，仅使用行情表覆盖的证券和交易日。
    # ------------------------------------------------------------------
    eod = df["AShareEODPrices"][
        ["s_info_windcode", "trade_dt", "s_dq_tradestatus"]
    ].copy()
    eod = eod.dropna(subset=["s_info_windcode", "trade_dt"])
    eod["instrument"] = eod["s_info_windcode"].astype(str)
    eod["date"] = pd.to_datetime(eod["trade_dt"], errors="coerce").dt.normalize()
    eod = eod.dropna(subset=["date"])
    eod = eod[eod["date"] >= start_date]
    eod = eod[eod["date"].isin(trade_day_index)]

    eod_panel = (
        eod[["date", "instrument"]]
        .drop_duplicates()
        .sort_values(["date", "instrument"])
        .reset_index(drop=True)
    )

    if eod_panel.empty:
        return pd.DataFrame(columns=["date", "instrument", "factor"])

    # ------------------------------------------------------------------
    # 3. 读取上市日期，构造每个证券滚动窗口的起始交易日。
    #    缺失上市日期时使用该证券首个行情日作为可用起点。
    # ------------------------------------------------------------------
    desc = df["AShareDescription"][["s_info_windcode", "s_info_listdate"]].copy()
    desc = desc.dropna(subset=["s_info_windcode"])
    desc["instrument"] = desc["s_info_windcode"].astype(str)
    desc["list_dt"] = pd.to_datetime(desc["s_info_listdate"], errors="coerce")

    list_raw = desc.groupby("instrument", as_index=False)["list_dt"].min()
    if list_raw.empty:
        list_raw = pd.DataFrame(
            columns=["instrument", "list_dt", "list_trade_date"]
        )
    else:
        list_raw["list_trade_date"] = _map_to_trade_day(
            list_raw["list_dt"], trade_day_index
        )

    first_quote = (
        eod_panel.groupby("instrument", as_index=False)["date"]
        .min()
        .rename(columns={"date": "first_quote_date"})
    )

    start_df = first_quote.merge(
        list_raw[["instrument", "list_trade_date"]],
        on="instrument",
        how="left",
    )
    start_df["start_trade_date"] = start_df["list_trade_date"].fillna(
        start_df["first_quote_date"]
    )

    # ------------------------------------------------------------------
    # 4. 合并公告表，按标题与摘要范围识别里程碑事件。
    #    n_info_ftxt 仅用于字段齐备检查，不参与关键词匹配，
    #    避免公告全文中的零散关键词造成误报。
    # ------------------------------------------------------------------
    ann_inf = df["AShareAnnInf"][
        ["s_info_windcode", "ann_dt", "n_info_title"]
    ].copy()
    ann_inf = ann_inf.rename(
        columns={
            "s_info_windcode": "instrument",
            "n_info_title": "title",
        }
    )
    ann_inf["content"] = ann_inf["title"].fillna("").astype(str)

    filings = df["AShareCompanyfilings"][
        [
            "s_info_windcode",
            "ann_dt",
            "s_est_flstitle_inst",
            "s_est_flsabstract_inst",
        ]
    ].copy()
    filings = filings.rename(
        columns={
            "s_info_windcode": "instrument",
            "s_est_flstitle_inst": "title",
            "s_est_flsabstract_inst": "abstract",
        }
    )
    filings["content"] = (
        filings["title"].fillna("").astype(str)
        + " "
        + filings["abstract"].fillna("").astype(str)
    )

    ann_all = pd.concat(
        [
            ann_inf[["instrument", "ann_dt", "title", "content"]],
            filings[["instrument", "ann_dt", "title", "content"]],
        ],
        ignore_index=True,
    )

    ann_all = ann_all.dropna(subset=["instrument", "ann_dt"])
    ann_all["ann_dt"] = pd.to_datetime(ann_all["ann_dt"], errors="coerce")
    ann_all = ann_all.dropna(subset=["ann_dt"])
    ann_all = ann_all[ann_all["ann_dt"] >= start_date].copy()
    ann_all["instrument"] = ann_all["instrument"].astype(str)
    ann_all["title"] = ann_all["title"].fillna("").astype(str)
    ann_all["content"] = ann_all["content"].fillna("").astype(str)

    if ann_all.empty:
        covered_instruments = set()
        factor_out = pd.DataFrame(columns=["date", "instrument", "factor"])
    else:
        ann_all["is_event"] = _pipeline_milestone_mask(
            ann_all["content"], ann_all["title"]
        )

        # 有公告表覆盖的证券：即使当日无里程碑事件，也应按 0 进入滚动求和。
        covered_instruments = set(ann_all["instrument"].unique())

        eod_instruments = set(eod_panel["instrument"].unique())
        grid_instruments = sorted(covered_instruments & eod_instruments)

        if not grid_instruments:
            factor_out = pd.DataFrame(columns=["date", "instrument", "factor"])
        else:
            start_sub = start_df[
                start_df["instrument"].isin(grid_instruments)
            ][["instrument", "start_trade_date"]].copy()

            # 为有公告覆盖且有行情的证券建立连续 A 股交易日网格。
            grid = pd.MultiIndex.from_product(
                [trade_day_index, grid_instruments],
                names=["date", "instrument"],
            ).to_frame(index=False)

            grid = grid.merge(start_sub, on="instrument", how="left")
            grid = grid[
                grid["start_trade_date"].notna()
                & (grid["date"] >= grid["start_trade_date"])
            ].copy()

            if grid.empty:
                factor_out = pd.DataFrame(
                    columns=["date", "instrument", "factor"]
                )
            else:
                # 事件按公告披露时点归属交易日，同日同证券最多计 1 次。
                events = ann_all[ann_all["is_event"]].copy()
                if events.empty:
                    event_day = pd.DataFrame(
                        columns=["instrument", "date", "event_one"]
                    )
                else:
                    events["date"] = _map_to_trade_day(
                        events["ann_dt"], trade_day_index
                    )
                    events = events.dropna(subset=["date"])
                    event_day = (
                        events[["instrument", "date"]]
                        .drop_duplicates()
                        .copy()
                    )
                    event_day["event_one"] = 1.0

                grid = grid.merge(
                    event_day, on=["instrument", "date"], how="left"
                )
                grid["event_count"] = (
                    grid["event_one"].fillna(0.0).astype(float)
                )

                # 按证券分组、按交易日排序，计算 250 个 A 股交易日滚动求和。
                grid = grid.sort_values(["instrument", "date"]).reset_index(
                    drop=True
                )
                grid["factor"] = (
                    grid.groupby("instrument", sort=False)["event_count"]
                    .transform(
                        lambda s: s.rolling(
                            window=250, min_periods=250
                        ).sum()
                    )
                )

                grid["factor"] = pd.to_numeric(
                    grid["factor"], errors="coerce"
                ).replace([float("inf"), -float("inf")], float("nan"))

                factor_out = grid[["date", "instrument", "factor"]].copy()

    # ------------------------------------------------------------------
    # 5. 仅在行情覆盖的交易日和证券上输出；无公告覆盖的证券保留 NaN。
    # ------------------------------------------------------------------
    out = eod_panel.merge(
        factor_out, on=["date", "instrument"], how="left"
    )
    out = out[["date", "instrument", "factor"]].copy()
    out["factor"] = pd.to_numeric(
        out["factor"], errors="coerce"
    ).replace([float("inf"), -float("inf")], float("nan"))
    out = out.sort_values(["date", "instrument"]).reset_index(drop=True)

    return out
