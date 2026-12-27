# 逻辑构造；使用配套 Wind SQL 的输出。
# 假设/待确认：原计划因缺少可判定公告在观察日收盘前是否已披露的精确时间戳而无法映射；本重构不再要求时:分:秒，只使用公告日期，并将任何公告日期严格早于观察日的事件推迟到公告日之后的第一个A股交易日开盘计入，属于保守的可得性处理。
# 假设/待确认：原文仅提供天坛生物的具体品种案例，本因子将事件口径推广到所有披露同类监管事件的A股公司，品种、地区、行业和具体公司不作为筛选条件。
# 假设/待确认：假设Wind公告表至少提供公告标题或摘要以及到日的公告日期；事件识别依赖上游冻结的文本规则，存在漏识与误识。
# 假设/待确认：事件分类规则（关键词与命名实体清单）属上游数据准备条件，须在代码阶段一次性冻结并公开，不得随回测调整。
# 假设/待确认：同一事件的受理、获批、规格变更等多条公告按上游事件ID去重；无法去重时按公告条数计，并视为噪声来源。
# 假设/待确认：63个交易日窗口为本研究约定，原文未给出；依据是约一个季度的研发兑现节奏，窗口不同会改变水平值但不改变机制。
# 假设/待确认：事件到收入与毛利率的转化存在时滞，因子只刻画近期监管兑现强度，不假设公告当日价格完全反应。
# 假设/待确认：上市后无相关公告的交易日计0；未上市、公告覆盖缺失或滚动窗口不足时保留缺失，避免把“未披露”或“未上市”当作“无事件”。
# 假设/待确认：不设行业或股票池限制；不具备药品、血制品或生物制品业务的公司通常无此类公告，其事件计数长期为0，自然处于分布低端。

import pandas as pd

# 一次性冻结的事件识别文本规则（公开、不随回测调整）
_PRODUCT_RE = (
    r"(药品|血制品|血液制品|生物制品|疫苗|单抗|抗体|重组|注射液|注射剂|"
    r"胶囊|片剂|颗粒|滴眼液|软膏|凝胶|喷雾剂|口服液|冻干|制剂|原料药|"
    r"产品|品种|上市申请|注册申请|上市许可申请|NDA|BLA|ANDA|"
    r"适应症|规格|注册|上市许可|生产批件)"
)
_APPROVAL_RE = (
    r"(药品注册证书|注册证书|注册批件|生产批件|上市许可|获批上市|批准上市|"
    r"注册申请.*批准|批准.*注册|注册.*批准|获得.*注册.*批准|获得.*上市.*批准|获批)"
)
_APPROVAL_EXPLICIT_RE = (
    r"(药品注册证书|注册证书|注册批件|生产批件|上市许可|获批上市|批准上市|"
    r"注册申请.*批准|批准.*注册|注册.*批准|获得.*注册.*批准|获得.*上市.*批准)"
)
_ACCEPTANCE_RE = r"(受理|获得受理|已受理)"
_ACCEPTANCE_PRODUCT_RE = r"(上市申请|注册申请|上市许可申请|NDA|BLA|ANDA)"
_INDICATION_RE = r"(适应症)"
_INDICATION_CHANGE_RE = r"(新增|扩展|增加|获批|批准)"
_SPEC_RE = r"(规格)"
_SPEC_CHANGE_RE = r"(新增|增加|变更|获批|批准)"


def _is_a_share_code(code):
    """按 Wind 代码后缀与代码段判断是否为 A 股证券。"""
    if not isinstance(code, str):
        return False
    code = code.strip().upper()
    if "." not in code:
        return False
    num, market = code.split(".", 1)
    if len(num) != 6 or not num.isdigit():
        return False
    if market == "SH":
        return num.startswith("6")
    if market == "SZ":
        return num.startswith(("0", "3"))
    if market == "BJ":
        return True
    return False


def _empty_result():
    """返回符合输出列要求的空表。"""
    return pd.DataFrame(columns=["date", "instrument", "factor"])


def _empty_event_counts():
    """构造空的事件计数表，明确日期列类型。"""
    return pd.DataFrame(
        {
            "s_info_windcode": pd.Series(dtype="object"),
            "avail_date": pd.Series(dtype="datetime64[ns]"),
            "event_count": pd.Series(dtype="int64"),
        }
    )


def compute_ProductApprovalRealizationIntensity(df):
    """
    计算产品注册获批、上市申请获受理、新增适应症、新增规格类监管事件
    在最近 63 个 A 股交易日内的滚动累计条数。

    事件按公告日期严格早于观察日的保守 T+1 规则，在公告日之后的第一个
    A 股交易日开盘计入；同一事件跨表或多次公告按证券代码与 object_id 去重，
    取最早公告日并只计一次；上市后无事件交易日计 0；未上市、公告数据整体
    不可用或滚动窗口不足时保留缺失。
    """
    required_columns = {
        "AShareCompanyfilings": [
            "s_info_windcode",
            "ann_dt",
            "s_est_flstitle_inst",
            "s_est_flsabstract_inst",
            "object_id",
        ],
        "AShareAnnInf": [
            "s_info_windcode",
            "ann_dt",
            "n_info_title",
            "n_info_ftxt",
            "n_info_fcode",
            "object_id",
        ],
        "AShareDescription": [
            "s_info_windcode",
            "s_info_listdate",
            "s_info_delistdate",
            "s_info_name",
        ],
        "AShareCalendar": ["trade_days"],
    }

    # 检查输入表与列是否齐备
    for table, cols in required_columns.items():
        if table not in df:
            raise ValueError(f"缺少输入表: {table}")
        missing = [c for c in cols if c not in df[table].columns]
        if missing:
            raise ValueError(f"表 {table} 缺少列: {missing}")

    # 使用独立工作表，避免修改传入数据
    filings = df["AShareCompanyfilings"][required_columns["AShareCompanyfilings"]].copy()
    anninf = df["AShareAnnInf"][required_columns["AShareAnnInf"]].copy()
    desc = df["AShareDescription"][required_columns["AShareDescription"]].copy()
    cal = df["AShareCalendar"][required_columns["AShareCalendar"]].copy()

    # 交易日历：保留 2020-01-01 起的完整 A 股交易日，不截断到公告最大日期
    cal["trade_days"] = pd.to_datetime(cal["trade_days"], errors="coerce").dt.normalize()
    trade_days = cal["trade_days"].dropna().drop_duplicates().sort_values()
    trade_days = trade_days[trade_days >= pd.Timestamp("2020-01-01")].reset_index(drop=True)
    if trade_days.empty:
        return _empty_result()

    # 统一两个公告表的字段口径
    filings["title"] = filings["s_est_flstitle_inst"]
    filings["text"] = filings["s_est_flsabstract_inst"]
    anninf["title"] = anninf["n_info_title"]
    anninf["text"] = anninf["n_info_ftxt"]

    filings = filings[["s_info_windcode", "ann_dt", "object_id", "title", "text"]]
    anninf = anninf[["s_info_windcode", "ann_dt", "object_id", "title", "text"]]
    all_ann = pd.concat([filings, anninf], ignore_index=True)

    # 清理证券代码、公告日期与事件 ID
    all_ann = all_ann[all_ann["s_info_windcode"].notna()].copy()
    all_ann["s_info_windcode"] = (
        all_ann["s_info_windcode"].astype(str).str.strip().str.upper()
    )
    all_ann = all_ann[all_ann["s_info_windcode"] != ""]
    all_ann["ann_dt"] = pd.to_datetime(all_ann["ann_dt"], errors="coerce").dt.normalize()
    all_ann = all_ann[all_ann["ann_dt"].notna()]
    all_ann = all_ann[all_ann["s_info_windcode"].map(_is_a_share_code)]

    obj = all_ann["object_id"]
    all_ann["object_id"] = obj.where(obj.isna(), obj.astype(str).str.strip())

    # 同一事件按证券代码 + object_id 去重；object_id 缺失时按公告条数计
    has_obj = all_ann["object_id"].notna() & (all_ann["object_id"] != "")
    obj_rows = all_ann[has_obj].copy()
    no_obj = all_ann[~has_obj].copy()

    if not obj_rows.empty:
        # 只使用该事件最早公告日对应的文本，避免引入较晚公告文本
        min_dt = obj_rows.groupby(["s_info_windcode", "object_id"])["ann_dt"].transform("min")
        obj_rows = obj_rows[obj_rows["ann_dt"] == min_dt].copy()
        obj_rows["title"] = obj_rows["title"].fillna("").astype(str)
        obj_rows["text"] = obj_rows["text"].fillna("").astype(str)
        obj_rows = obj_rows.groupby(
            ["s_info_windcode", "object_id"], as_index=False
        ).agg(
            ann_dt=("ann_dt", "min"),
            title=("title", " ".join),
            text=("text", " ".join),
        )
        no_obj = no_obj[["s_info_windcode", "object_id", "ann_dt", "title", "text"]]
        all_ann = pd.concat([obj_rows, no_obj], ignore_index=True)
    else:
        all_ann = no_obj

    # 原始记录自 2020-01-01 起读取；先去重再按公告日期过滤，避免重复公告被重复计入
    all_ann = all_ann[all_ann["ann_dt"] >= pd.Timestamp("2020-01-01")].copy()
    max_ann_dt = all_ann["ann_dt"].max() if not all_ann.empty else pd.NaT

    # 识别四类合格监管事件
    if not all_ann.empty:
        all_ann["title"] = all_ann["title"].fillna("").astype(str)
        all_ann["text"] = all_ann["text"].fillna("").astype(str)
        full_text = all_ann["title"] + " " + all_ann["text"]

        product = full_text.str.contains(_PRODUCT_RE, regex=True, na=False, case=False)
        approval_words = full_text.str.contains(_APPROVAL_RE, regex=True, na=False, case=False)
        explicit_reg = full_text.str.contains(
            _APPROVAL_EXPLICIT_RE, regex=True, na=False, case=False
        )
        clinical = full_text.str.contains("临床试验", regex=True, na=False, case=False)

        # 药品/血制品/生物制品注册获批：排除仅临床试验获批的情形
        approval = product & approval_words & ((~clinical) | explicit_reg)
        # 上市申请获受理：不依赖其他产品词，确保“上市申请获受理”可单独识别
        acceptance = full_text.str.contains(
            _ACCEPTANCE_RE, regex=True, na=False, case=False
        ) & full_text.str.contains(
            _ACCEPTANCE_PRODUCT_RE, regex=True, na=False, case=False
        )
        # 新增/扩展适应症
        indication = full_text.str.contains(
            _INDICATION_RE, regex=True, na=False, case=False
        ) & full_text.str.contains(
            _INDICATION_CHANGE_RE, regex=True, na=False, case=False
        )
        # 新增/变更规格
        spec = full_text.str.contains(
            _SPEC_RE, regex=True, na=False, case=False
        ) & full_text.str.contains(
            _SPEC_CHANGE_RE, regex=True, na=False, case=False
        )

        # 同一公告即使同时满足多个类型，也只计一次
        all_ann["is_event"] = approval | acceptance | indication | spec
        events = all_ann[all_ann["is_event"]].copy()
    else:
        events = pd.DataFrame(
            columns=["s_info_windcode", "ann_dt", "object_id", "title", "text", "is_event"]
        )

    # 事件可用日期：公告日之后第一个 A 股交易日（保守 T+1 开盘）
    if not events.empty:
        trade_days_arr = trade_days.to_numpy()
        ann_dt_arr = events["ann_dt"].to_numpy()
        pos = trade_days_arr.searchsorted(ann_dt_arr, side="right")
        valid = pos < len(trade_days_arr)
        if valid.any():
            events_valid = events.loc[valid].copy()
            events_valid["avail_date"] = trade_days_arr[pos[valid]]
            event_counts = (
                events_valid.groupby(["s_info_windcode", "avail_date"])
                .size()
                .reset_index(name="event_count")
            )
        else:
            event_counts = _empty_event_counts()
    else:
        event_counts = _empty_event_counts()

    # 证券描述：全部有效 A 股，不按是否有公告记录过滤
    desc = desc[desc["s_info_windcode"].notna()].copy()
    desc["s_info_windcode"] = desc["s_info_windcode"].astype(str).str.strip().str.upper()
    desc["s_info_listdate"] = pd.to_datetime(
        desc["s_info_listdate"], errors="coerce"
    ).dt.normalize()
    desc["s_info_delistdate"] = pd.to_datetime(
        desc["s_info_delistdate"], errors="coerce"
    ).dt.normalize()
    desc = desc[desc["s_info_windcode"].map(_is_a_share_code)]
    desc = desc[desc["s_info_listdate"].notna()]
    if desc.empty:
        return _empty_result()

    # 同一证券保留一条描述；按上市日期最早优先
    desc = desc.sort_values(
        ["s_info_windcode", "s_info_listdate", "s_info_delistdate"]
    )
    desc = desc.drop_duplicates(subset=["s_info_windcode"], keep="first")

    # 构建日频面板：交易日 × 上市后且未退市的证券
    trade_days_df = pd.DataFrame({"date": trade_days.to_numpy()})
    panel = trade_days_df.merge(
        desc[["s_info_windcode", "s_info_listdate", "s_info_delistdate"]],
        how="cross",
    )
    panel = panel.rename(columns={"s_info_windcode": "instrument"})
    panel = panel[panel["date"] >= panel["s_info_listdate"]]
    panel = panel[
        panel["s_info_delistdate"].isna()
        | (panel["date"] <= panel["s_info_delistdate"])
    ]
    panel = panel[["date", "instrument"]].drop_duplicates()
    if panel.empty:
        return _empty_result()

    # 合并每日新增事件计数；上市后无事件日计 0
    panel = panel.merge(
        event_counts,
        left_on=["date", "instrument"],
        right_on=["avail_date", "s_info_windcode"],
        how="left",
    )
    panel = panel.drop(columns=["avail_date", "s_info_windcode"], errors="ignore")
    panel["event_count"] = panel["event_count"].fillna(0).astype("int64")

    # 按证券分组、按交易日排序，计算 63 个 A 股交易日滚动和
    panel = panel.sort_values(["instrument", "date"]).reset_index(drop=True)
    rolled = panel.groupby("instrument", sort=False)["event_count"].rolling(
        window=63, min_periods=63
    ).sum()
    rolled = rolled.reset_index(level=0, drop=True)
    panel["factor"] = rolled

    # 公告数据整体最大日期之后视为公告数据不可用，保留行但因子缺失
    if pd.isna(max_ann_dt):
        panel["factor"] = float("nan")
    else:
        panel.loc[panel["date"] > max_ann_dt, "factor"] = float("nan")

    # 输出三列，非有限值转为缺失
    out = panel[["date", "instrument", "factor"]].copy()
    out["factor"] = pd.to_numeric(out["factor"], errors="coerce")
    out["factor"] = out["factor"].replace(
        [float("inf"), float("-inf")], float("nan")
    )
    out = out.sort_values(["date", "instrument"]).reset_index(drop=True)
    return out
