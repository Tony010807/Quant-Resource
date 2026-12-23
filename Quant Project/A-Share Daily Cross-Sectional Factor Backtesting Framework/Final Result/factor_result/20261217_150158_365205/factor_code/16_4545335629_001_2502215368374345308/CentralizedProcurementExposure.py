# 逻辑构造；使用配套 Wind SQL 的输出。
# 假设/待确认：集采中标事件通过公告标题或事件内容关键词识别，事件日以公告日为准。
# 假设/待确认：中标产品收入占比采用最新可得主营业务分产品数据，缺失时该股因子缺失。
# 假设/待确认：平均降价幅度按公告披露的中标价相对原价计算，缺失时该股因子缺失。
# 假设/待确认：总市值取观察日可得值，不复权。
# 假设/待确认：同一产品多次中标按最新公告批次计数，避免重复。
# 假设/待确认：不设固定股票池，所有具备所需数据的股票按同一规则计算。
# 假设/待确认：事件和财务数据按公告时点对齐，避免前视；2020年前数据不读取，历史不足保留缺失。

import pandas as pd
import re


# 常见药品剂型/形态关键词，用于产品名称识别、产品级分部项识别和剂型匹配。
_DOSAGE_FORMS = [
    "冻干粉针", "缓释胶囊", "肠溶胶囊", "软胶囊", "硬胶囊", "缓释片",
    "分散片", "肠溶片", "泡腾片", "咀嚼片", "口崩片", "滴眼液", "口服液",
    "混悬液", "喷雾剂", "气雾剂", "注射液", "注射剂", "粉针", "颗粒",
    "胶囊", "片", "散", "丸", "软膏", "乳膏", "凝胶", "贴剂", "溶液",
    "洗剂", "栓", "酊", "糖浆", "合剂", "滴剂", "膜", "膏", "滴丸",
    "胶浆", "乳", "搽剂", "涂剂", "含片",
]

_DOSAGE_PATTERN = "|".join(_DOSAGE_FORMS)

_SEGMENT_EXCLUDE_WORDS = [
    "分行业", "分地区", "分区域", "行业", "地区", "区域",
    "境内", "境外", "国内", "国外",
    "华东", "华南", "华北", "华中", "西北", "西南", "东北",
    "合计", "小计",
]


def _extract_products(text):
    """从公告文本中保守提取中标/中选产品名称。"""
    if not isinstance(text, str):
        return []

    products = []

    # 优先解析显式字段，例如“中标产品：XX胶囊、YY片”。
    field_patterns = [
        r"(?:产品名称|药品名称|中标产品|中选产品|拟中标产品|拟中选产品|"
        r"中标品种|中选品种|中标药品|中选药品)[：:]\s*([^。；;\n]+)"
    ]
    for pat in field_patterns:
        for seg in re.findall(pat, text):
            for part in re.split(r"[、,，;；/\s]+", seg):
                part = part.strip("：:，,。；; ")
                if 2 <= len(part) <= 60 and re.search(rf"(?:{_DOSAGE_PATTERN})", part):
                    products.append(part)

    # 若显式字段未解析到，则在全文里匹配含剂型关键词的短语。
    if not products:
        pattern = (
            rf"([\u4e00-\u9fa5A-Za-z0-9\-–—（）()\[\]【】]{{2,40}}?"
            rf"(?:{_DOSAGE_PATTERN}))"
        )
        for part in re.findall(pattern, text):
            part = part.strip("：:，,。；; ")
            if 2 <= len(part) <= 60:
                products.append(part)

    cleaned = []
    for p in products:
        p = re.sub(
            r"^(?:公司|本公司|我公司|该|其|产品|药品|中标|中选|拟中标|拟中选)[：:为]?",
            "",
            p,
        ).strip("：:，,。；; ")
        if p and re.search(rf"(?:{_DOSAGE_PATTERN})", p):
            cleaned.append(p)

    # 保持出现顺序去重。
    return list(dict.fromkeys(cleaned))


def _extract_price_cut(text):
    """
    从公告文本中提取平均降价幅度。

    优先使用公告披露的降幅百分比；若无百分比，则用公告披露的中标价相对原价
    计算降价幅度。多个可比价格或百分比取平均；无法确定时返回 NaN。
    """
    if not isinstance(text, str):
        return float("nan")

    # 1. 显式降幅百分比。
    patterns = [
        r"(?:平均降幅|降价幅度|价格降幅|降幅|降价|下浮|较原价|较最高有效申报价)"
        r"[^。；;%]{0,60}?(\d+(?:\.\d+)?)\s*%",
        r"(\d+(?:\.\d+)?)\s*%\s*(?:的)?(?:降幅|降价)",
    ]
    vals = []
    for pat in patterns:
        vals.extend(re.findall(pat, text))

    pct_cuts = []
    for v in vals:
        try:
            x = float(v) / 100.0
        except Exception:
            continue
        if 0.0 <= x <= 1.0:
            pct_cuts.append(x)

    if pct_cuts:
        return sum(pct_cuts) / len(pct_cuts)

    # 2. 公告只给中标价和原价时，按 (原价 - 中标价) / 原价 计算。
    win_labels = (
        r"(?:中标价(?:格)?|中选价(?:格)?|拟中标价(?:格)?|拟中选价(?:格)?|"
        r"中标价格|中选价格|供应价|供货价)"
    )
    orig_labels = (
        r"(?:原价|原采购价|现行价|现价|原挂网价|最高有效申报价|最高申报价|"
        r"最高限价|基准价|最高采购价)"
    )

    pat_win_then_orig = re.compile(
        win_labels
        + r"[^。；;]{0,100}?(\d+(?:\.\d+)?)\s*元"
        + r"[^。；;]{0,100}?"
        + orig_labels
        + r"[^。；;]{0,100}?(\d+(?:\.\d+)?)\s*元"
    )
    pat_orig_then_win = re.compile(
        orig_labels
        + r"[^。；;]{0,100}?(\d+(?:\.\d+)?)\s*元"
        + r"[^。；;]{0,100}?"
        + win_labels
        + r"[^。；;]{0,100}?(\d+(?:\.\d+)?)\s*元"
    )

    price_cuts = []

    for m in pat_win_then_orig.finditer(text):
        win = float(m.group(1))
        orig = float(m.group(2))
        if orig > 0 and 0 <= win <= orig:
            price_cuts.append(1.0 - win / orig)

    for m in pat_orig_then_win.finditer(text):
        orig = float(m.group(1))
        win = float(m.group(2))
        if orig > 0 and 0 <= win <= orig:
            price_cuts.append(1.0 - win / orig)

    if price_cuts:
        return sum(price_cuts) / len(price_cuts)

    return float("nan")


def _normalize_product(name):
    """将产品名称归一化为稳定计数键，去除规格、包装数量、标点及剂型同义写法。"""
    if not isinstance(name, str):
        return ""

    s = name
    s = s.replace("（", "(").replace("）", ")").replace("【", "[").replace("】", "]")

    # 去除括号中的规格、包装等信息。
    s = re.sub(r"\([^)]*\)", "", s)
    s = re.sub(r"\[[^\]]*\]", "", s)

    # 去除常见前导词。
    s = re.sub(
        r"^(?:公司|本公司|我公司|该|其|产品|药品|中标|中选|拟中标|拟中选)[：:为]?",
        "",
        s,
    )

    # 去除含量/浓度单位。
    s = re.sub(
        r"\d+(?:\.\d+)?\s*(?:mg|MG|ug|UG|μg|g|G|ml|ML|毫升|毫克|克|万单位|IU|iu|单位)",
        "",
        s,
    )

    # 去除包装数量，例如 24片、10粒、1支。
    s = re.sub(
        r"\d+(?:\.\d+)?\s*(?:片|粒|袋|支|瓶|丸|枚|贴|喷|揿|吸|包|盒|瓶装|袋装)",
        "",
        s,
    )

    # 去除规格说明词。
    s = re.sub(
        r"(?:规格|型号|每片|每粒|每支|每袋|每瓶|每丸|每枚|每贴|每喷|每揿|每吸|包装)",
        "",
        s,
    )

    # 去除标点与空白。
    s = re.sub(r"[\s\-_/\\，,。；;：:、]+", "", s)

    # 归一化剂型同义写法。
    replace_dict = [
        ("注射剂", "注射液"),
        ("胶囊剂", "胶囊"),
        ("片剂", "片"),
        ("颗粒剂", "颗粒"),
        ("软膏剂", "软膏"),
        ("乳膏剂", "乳膏"),
        ("滴眼剂", "滴眼液"),
        ("栓剂", "栓"),
        ("酊剂", "酊"),
        ("糖浆剂", "糖浆"),
        ("膜剂", "膜"),
        ("膏剂", "膏"),
        ("滴丸剂", "滴丸"),
        ("胶浆剂", "胶浆"),
        ("硬胶囊", "胶囊"),
    ]
    for a, b in replace_dict:
        s = s.replace(a, b)

    return s.strip()


def _product_base(product_key):
    """从归一化产品名中提取用于分部收入匹配的基础名称。"""
    if not isinstance(product_key, str):
        return ""

    s = product_key
    s = re.sub(r"^注射用", "", s)

    changed = True
    while changed:
        changed = False
        for df in _DOSAGE_FORMS:
            if s.endswith(df) and len(s) > len(df):
                s = s[:-len(df)]
                changed = True
                break

    return s.strip()


def _product_dosage(product_key):
    """提取产品名称的末位剂型；特殊处理“注射用”前缀。"""
    if not isinstance(product_key, str):
        return ""

    s = product_key
    for df in sorted(_DOSAGE_FORMS, key=len, reverse=True):
        if s.endswith(df):
            return df
    if s.startswith("注射用"):
        return "注射用"
    return ""


def _is_product_segment(raw_item, norm_item):
    """
    判断分部项是否属于产品级明细。

    仅保留含药品剂型且不属于行业、地区、区域、合计等分类口径的分部项，
    避免把行业/地区收入误当作中标产品收入。
    """
    if not isinstance(raw_item, str):
        return False
    if not isinstance(norm_item, str) or norm_item == "":
        return False

    raw = raw_item.strip()
    norm = norm_item.strip()

    for w in _SEGMENT_EXCLUDE_WORDS:
        if w in raw or w in norm:
            return False

    dosage = _product_dosage(norm)
    if dosage == "":
        return False

    # 排除仅为剂型本身的记录，要求产品名部分非空。
    if len(norm) <= len(dosage):
        return False

    return True


def _match_product_segment(product_key, product_base, product_dosage,
                           segment_norm, segment_dosage):
    """
    中标产品与产品级分部项匹配。

    优先用归一化产品全名进行包含匹配；若未匹配，再用基础名且要求剂型一致，
    避免“XX片”误匹配到“XX胶囊”等其他剂型。
    """
    pk = product_key if isinstance(product_key, str) else ""
    pb = product_base if isinstance(product_base, str) else ""
    pdose = product_dosage if isinstance(product_dosage, str) else ""
    sn = segment_norm if isinstance(segment_norm, str) else ""
    sdose = segment_dosage if isinstance(segment_dosage, str) else ""

    if sn == "":
        return False

    if pk and (pk in sn or sn in pk):
        return True

    if pb and pdose and sdose == pdose and pb in sn:
        return True

    return False


def compute_CentralizedProcurementExposure(df):
    """
    计算集采中标暴露因子。

    因子公式：
        PROCUREMENT_WIN_COUNT
        * (1 - PROCUREMENT_AVG_PRICE_CUT)
        * PROCUREMENT_PRODUCT_REVENUE_SHARE
        / MARKET_CAP

    实现口径：
    - 仅使用 2020-01-01 起的记录和 A 股交易日历。
    - 集采中标事件从公告标题、摘要、全文或重大事件内容中按关键词识别，事件日
      使用公告日；非公告日沿用最近可得事件状态。
    - 中标产品数按归一化产品键去重，同一产品多次中标保留观察日前最新公告批次。
    - 平均降价幅度优先取公告披露百分比，否则按中标价相对原价计算；缺失时因子缺失。
    - 中标产品收入占比以观察日可得的最新产品级分部报告期为准，并与同报告期、
      同一合并报表口径的营业收入匹配；任一已公告中标产品无法匹配产品级分部收入
      或分部收入缺失时，该股因子缺失。
    - 总市值取 AShareEODDerivativeIndicator.s_val_mv，按观察日对齐。
    - 输出 date、instrument、factor 三列日频数据，每个交易日和证券最多一行。
    """
    required_columns = {
        "AShareMajorEvent": [
            "s_info_windcode",
            "s_event_categorycode",
            "s_event_content",
            "s_event_hapdate",
            "s_event_anncedate",
        ],
        "AShareAnnInf": [
            "s_info_windcode",
            "ann_dt",
            "n_info_title",
            "n_info_fcode",
            "n_info_ftxt",
        ],
        "AShareCompanyfilings": [
            "s_info_windcode",
            "ann_dt",
            "s_est_flstitle_inst",
            "s_est_flsabstract_inst",
        ],
        "AShareEODDerivativeIndicator": [
            "s_info_windcode",
            "trade_dt",
            "s_val_mv",
        ],
        "AShareSalesSegment": [
            "s_info_windcode",
            "report_period",
            "s_segment_item",
            "s_segment_sales",
            "opdate",
        ],
        "AShareIncome": [
            "s_info_windcode",
            "report_period",
            "oper_rev",
            "ann_dt",
            "actual_ann_dt",
            "statement_type",
            "opdate",
        ],
        "AShareCalendar": [
            "trade_days",
        ],
    }

    for table, cols in required_columns.items():
        if table not in df:
            raise ValueError(f"缺少输入表: {table}")
        missing = [c for c in cols if c not in df[table].columns]
        if missing:
            raise ValueError(f"输入表 {table} 缺少字段: {missing}")

    # ------------------------------------------------------------------
    # 交易日历：只保留 2020-01-01 起的 A 股交易日。
    # ------------------------------------------------------------------
    cal = df["AShareCalendar"][["trade_days"]].copy()
    cal["trade_days"] = pd.to_datetime(
        cal["trade_days"], errors="coerce"
    ).dt.normalize()
    cal = cal.dropna(subset=["trade_days"])
    cal = cal[cal["trade_days"] >= pd.Timestamp("2020-01-01")]

    calendar_dates = (
        cal["trade_days"].drop_duplicates().sort_values().reset_index(drop=True)
    )

    if calendar_dates.empty:
        return pd.DataFrame(columns=["date", "instrument", "factor"])

    first_date = calendar_dates.min()
    last_date = calendar_dates.max()

    # ------------------------------------------------------------------
    # 日频市值面板：以 EOD 市值记录确定当日可观察的证券。
    # ------------------------------------------------------------------
    eod = df["AShareEODDerivativeIndicator"].copy()
    eod["instrument"] = eod["s_info_windcode"].astype(str).str.strip()
    eod["date"] = pd.to_datetime(eod["trade_dt"], errors="coerce").dt.normalize()
    eod["market_cap"] = pd.to_numeric(eod["s_val_mv"], errors="coerce")
    eod = eod.dropna(subset=["instrument", "date", "market_cap"])
    eod = eod[(eod["date"] >= first_date) & (eod["date"] <= last_date)]
    eod = eod[eod["date"].isin(calendar_dates)]

    panel = (
        eod[["instrument", "date", "market_cap"]]
        .sort_values(["date", "instrument"])
        .drop_duplicates(["date", "instrument"], keep="last")
        .reset_index(drop=True)
    )

    if panel.empty:
        return pd.DataFrame(columns=["date", "instrument", "factor"])

    # ------------------------------------------------------------------
    # 集采中标公告文本：合并重大事件、公告信息、公司公告摘要。
    # ------------------------------------------------------------------
    event_frames = []

    me = df["AShareMajorEvent"].copy()
    if not me.empty:
        me["ann_date"] = pd.to_datetime(
            me["s_event_anncedate"], errors="coerce"
        ).dt.normalize()
        me = me[me["ann_date"] >= pd.Timestamp("2020-01-01")]
        me["instrument"] = me["s_info_windcode"].astype(str).str.strip()
        me["text"] = me["s_event_content"].fillna("").astype(str)
        me["source"] = "AShareMajorEvent"
        event_frames.append(
            me[["instrument", "ann_date", "text", "source"]]
        )

    ann = df["AShareAnnInf"].copy()
    if not ann.empty:
        ann["ann_date"] = pd.to_datetime(
            ann["ann_dt"], errors="coerce"
        ).dt.normalize()
        ann = ann[ann["ann_date"] >= pd.Timestamp("2020-01-01")]
        ann["instrument"] = ann["s_info_windcode"].astype(str).str.strip()
        ann["text"] = (
            ann["n_info_title"].fillna("").astype(str)
            + " "
            + ann["n_info_ftxt"].fillna("").astype(str)
        )
        ann["source"] = "AShareAnnInf"
        event_frames.append(
            ann[["instrument", "ann_date", "text", "source"]]
        )

    fil = df["AShareCompanyfilings"].copy()
    if not fil.empty:
        fil["ann_date"] = pd.to_datetime(
            fil["ann_dt"], errors="coerce"
        ).dt.normalize()
        fil = fil[fil["ann_date"] >= pd.Timestamp("2020-01-01")]
        fil["instrument"] = fil["s_info_windcode"].astype(str).str.strip()
        fil["text"] = (
            fil["s_est_flstitle_inst"].fillna("").astype(str)
            + " "
            + fil["s_est_flsabstract_inst"].fillna("").astype(str)
        )
        fil["source"] = "AShareCompanyfilings"
        event_frames.append(
            fil[["instrument", "ann_date", "text", "source"]]
        )

    if event_frames:
        events = pd.concat(event_frames, ignore_index=True)
    else:
        events = pd.DataFrame(
            columns=["instrument", "ann_date", "text", "source"]
        )

    events = events.dropna(subset=["instrument", "ann_date"])
    events = events[
        (events["ann_date"] >= pd.Timestamp("2020-01-01"))
        & (events["ann_date"] <= last_date)
    ]

    if not events.empty:
        is_cp = events["text"].str.contains(
            r"(?:集采|集中采购|带量采购|省级集中采购|联盟集采)",
            regex=True,
            na=False,
        )
        is_win = events["text"].str.contains(
            r"(?:中标|中选|拟中标|拟中选|中选结果|中标结果)",
            regex=True,
            na=False,
        )
        events = events[is_cp & is_win].copy()
    else:
        events = events.copy()

    # 解析产品与降价幅度。
    if not events.empty:
        events["products"] = events["text"].map(_extract_products)
        events["price_cut_text"] = events["text"].map(_extract_price_cut)
        events = events[events["products"].map(len) > 0].copy()

        ev = (
            events[
                ["instrument", "ann_date", "products", "price_cut_text", "source"]
            ]
            .explode("products")
            .rename(columns={"products": "product_raw"})
        )
        ev = ev.dropna(subset=["product_raw"])
        ev["product_raw"] = ev["product_raw"].astype(str).str.strip()
        ev = ev[ev["product_raw"] != ""]

        ev["product_key"] = ev["product_raw"].map(_normalize_product)
        ev = ev[ev["product_key"] != ""]

        # 同一公告同一归一化产品只保留一行；优先保留有降价幅度的版本。
        ev["_has_cut"] = ev["price_cut_text"].notna()
        ev = ev.sort_values(
            ["instrument", "ann_date", "product_key", "_has_cut"],
            ascending=[True, True, True, False],
        )
        ev = ev.drop_duplicates(
            ["instrument", "ann_date", "product_key"], keep="first"
        )

        product_event = ev[
            ["instrument", "product_key", "ann_date", "price_cut_text"]
        ].rename(columns={"price_cut_text": "price_cut"})
    else:
        product_event = pd.DataFrame(
            columns=["instrument", "product_key", "ann_date", "price_cut"]
        )

    # ------------------------------------------------------------------
    # 事件状态日频化：每个观察日取每个产品截至该日的最新公告批次，
    # 然后计算中标产品数与平均降价幅度。
    # ------------------------------------------------------------------
    if not product_event.empty:
        pe = product_event.sort_values(
            ["instrument", "product_key", "ann_date"]
        ).copy()

        pe["prev_cut"] = pe.groupby(
            ["instrument", "product_key"], sort=False
        )["price_cut"].shift(1)
        pe["is_first"] = (
            pe.groupby(["instrument", "product_key"], sort=False).cumcount() == 0
        )

        pe["delta_count"] = pe["is_first"].astype(int)
        pe["delta_sum"] = 0.0
        pe["delta_missing"] = 0

        # 首次出现：产品数 +1，有降价则累加，无降价则缺失计数 +1。
        m = pe["is_first"] & pe["price_cut"].notna()
        pe.loc[m, "delta_sum"] = pe.loc[m, "price_cut"]

        m = pe["is_first"] & pe["price_cut"].isna()
        pe.loc[m, "delta_missing"] = 1

        # 同一产品后续公告：用新版本替换旧版本。
        sub = ~pe["is_first"]
        prev = pe["prev_cut"]
        curr = pe["price_cut"]

        m = sub & prev.notna()
        pe.loc[m, "delta_sum"] = pe.loc[m, "delta_sum"] - prev[m]

        m = sub & prev.isna()
        pe.loc[m, "delta_missing"] = pe.loc[m, "delta_missing"] - 1

        m = sub & curr.notna()
        pe.loc[m, "delta_sum"] = pe.loc[m, "delta_sum"] + curr[m]

        m = sub & curr.isna()
        pe.loc[m, "delta_missing"] = pe.loc[m, "delta_missing"] + 1

        state_updates = pe.groupby(
            ["instrument", "ann_date"], as_index=False
        ).agg(
            delta_count=("delta_count", "sum"),
            delta_sum=("delta_sum", "sum"),
            delta_missing=("delta_missing", "sum"),
        )

        state_updates = state_updates.sort_values(
            ["instrument", "ann_date"]
        ).reset_index(drop=True)

        state_updates["win_count"] = state_updates.groupby(
            "instrument", sort=False
        )["delta_count"].cumsum()
        state_updates["sum_cut"] = state_updates.groupby(
            "instrument", sort=False
        )["delta_sum"].cumsum()
        state_updates["missing_count"] = state_updates.groupby(
            "instrument", sort=False
        )["delta_missing"].cumsum()

        state_updates["avg_cut"] = (
            state_updates["sum_cut"] / state_updates["win_count"]
        )
        state_updates["avg_cut"] = state_updates["avg_cut"].where(
            state_updates["missing_count"] == 0, float("nan")
        )
        state_updates.loc[
            state_updates["win_count"] <= 0, "avg_cut"
        ] = float("nan")

        state = state_updates[
            ["instrument", "ann_date", "win_count", "avg_cut"]
        ]
    else:
        state = pd.DataFrame(
            columns=["instrument", "ann_date", "win_count", "avg_cut"]
        )

    # 将事件状态按公告日向后对齐到日频面板。
    if not state.empty:
        left_state = panel[["instrument", "date", "market_cap"]].sort_values(
            ["date", "instrument"]
        )
        right_state = state.sort_values(["ann_date", "instrument"])

        state_daily = pd.merge_asof(
            left_state,
            right_state,
            left_on="date",
            right_on="ann_date",
            by="instrument",
            direction="backward",
            allow_exact_matches=True,
        )
        state_daily = state_daily.drop(columns=["ann_date"])
    else:
        state_daily = panel.copy()
        state_daily["win_count"] = float("nan")
        state_daily["avg_cut"] = float("nan")

    # ------------------------------------------------------------------
    # 营业收入：按证券和报告期保留观察日当时可得的版本。
    # AShareIncome 的日期过滤列是 ann_dt；实际可得日优先使用 actual_ann_dt。
    # statement_type 选取合并报表累计口径，避免与母公司报表并存时整体置缺失。
    # ------------------------------------------------------------------
    inc = df["AShareIncome"].copy()
    inc["instrument"] = inc["s_info_windcode"].astype(str).str.strip()
    inc["report_period"] = pd.to_datetime(
        inc["report_period"], errors="coerce"
    ).dt.normalize()
    inc["ann_dt"] = pd.to_datetime(
        inc["ann_dt"], errors="coerce"
    ).dt.normalize()
    inc["actual_ann_dt"] = pd.to_datetime(
        inc["actual_ann_dt"], errors="coerce"
    ).dt.normalize()
    inc["opdate"] = pd.to_datetime(
        inc["opdate"], errors="coerce"
    ).dt.normalize()
    inc["oper_rev"] = pd.to_numeric(inc["oper_rev"], errors="coerce")

    inc = inc[inc["ann_dt"] >= pd.Timestamp("2020-01-01")]
    inc["avail_date"] = inc["actual_ann_dt"].where(
        inc["actual_ann_dt"].notna(), inc["ann_dt"]
    )
    inc = inc.dropna(subset=["instrument", "report_period", "avail_date"])
    inc = inc[inc["avail_date"] <= last_date]

    # Wind statement_type 合并报表口径编码为 408001000；同时兼容文本含“合并”的口径。
    st = inc["statement_type"].astype(str).str.strip()
    st_code = st.str.replace(r"\.0$", "", regex=True)
    is_consolidated = (
        st_code.eq("408001000")
        | (
            st.str.contains("合并", na=False)
            & ~st.str.contains("单季|季度", na=False)
        )
    )
    inc = inc[is_consolidated].copy()

    if not inc.empty:
        inc_grp = inc.groupby(
            ["instrument", "report_period", "avail_date"], as_index=False
        ).agg(
            oper_rev_min=("oper_rev", "min"),
            oper_rev_max=("oper_rev", "max"),
            oper_rev_nuniq=("oper_rev", "nunique"),
            oper_rev_count=("oper_rev", "count"),
        )
        # 同一合并口径下，同一证券、同一报告期、同一可得日若仍存在多个不同数值，
        # 不猜测口径，保留 NaN。
        inc_grp["oper_rev"] = inc_grp["oper_rev_min"].where(
            (inc_grp["oper_rev_nuniq"] == 1)
            & (inc_grp["oper_rev_count"] > 0),
            float("nan"),
        )
        inc_ver = inc_grp[
            ["instrument", "report_period", "avail_date", "oper_rev"]
        ]
    else:
        inc_ver = pd.DataFrame(
            columns=["instrument", "report_period", "avail_date", "oper_rev"]
        )

    # ------------------------------------------------------------------
    # 主营业务分产品收入：AShareSalesSegment 的日期过滤列是 report_period。
    # opdate 仅用于判断观察日当时是否可得。
    # 仅保留产品级分部项，避免行业/地区分类金额被误并。
    # ------------------------------------------------------------------
    seg = df["AShareSalesSegment"].copy()
    seg["instrument"] = seg["s_info_windcode"].astype(str).str.strip()
    seg["report_period"] = pd.to_datetime(
        seg["report_period"], errors="coerce"
    ).dt.normalize()
    seg["opdate"] = pd.to_datetime(
        seg["opdate"], errors="coerce"
    ).dt.normalize()
    seg["segment_item"] = seg["s_segment_item"].fillna("").astype(str).str.strip()
    seg["segment_sales"] = pd.to_numeric(
        seg["s_segment_sales"], errors="coerce"
    )

    seg = seg[seg["report_period"] >= pd.Timestamp("2020-01-01")]
    seg = seg.dropna(subset=["instrument", "report_period", "opdate"])
    seg = seg[seg["opdate"] <= last_date]

    seg["segment_item_norm"] = seg["segment_item"].map(_normalize_product)
    seg = seg[seg["segment_item_norm"] != ""]

    product_segment_mask = [
        _is_product_segment(raw, norm)
        for raw, norm in zip(
            seg["segment_item"], seg["segment_item_norm"], strict=False
        )
    ]
    seg = seg[product_segment_mask].copy()
    seg["segment_dosage"] = seg["segment_item_norm"].map(_product_dosage)

    # ------------------------------------------------------------------
    # 计算中标产品收入占比：以观察日可得的最新产品级分部报告期为准，
    # 并与同报告期、观察日已可得的合并营业收入匹配。
    # ------------------------------------------------------------------
    event_daily = state_daily[
        state_daily["win_count"].notna() & (state_daily["win_count"] > 0)
    ][["instrument", "date"]].drop_duplicates()

    if (
        not event_daily.empty
        and not product_event.empty
        and not inc_ver.empty
        and not seg.empty
    ):
        # 每个中标产品首次公告日；同一产品多次中标只计一次。
        product_first = product_event.groupby(
            ["instrument", "product_key"], as_index=False
        ).agg(first_ann_date=("ann_date", "min"))

        # 每个分部报告期首次可得日。
        seg_period_first = seg.groupby(
            ["instrument", "report_period"], as_index=False
        ).agg(first_avail=("opdate", "min"))

        left_fin = event_daily.sort_values(["date", "instrument"]).copy()
        right_seg = seg_period_first.sort_values(
            ["first_avail", "instrument", "report_period"]
        ).copy()

        income_match = pd.merge_asof(
            left_fin,
            right_seg,
            left_on="date",
            right_on="first_avail",
            by="instrument",
            direction="backward",
            allow_exact_matches=True,
        )
        income_match = income_match.dropna(subset=["report_period"])

        # 为该分部报告期匹配观察日已可得的最新合并营业收入版本。
        inc_cand = income_match.merge(
            inc_ver[["instrument", "report_period", "avail_date", "oper_rev"]],
            on=["instrument", "report_period"],
            how="inner",
        )
        inc_cand = inc_cand[inc_cand["avail_date"] <= inc_cand["date"]]
        inc_cand = inc_cand.sort_values(
            ["date", "instrument", "avail_date"]
        ).drop_duplicates(["date", "instrument"], keep="last")

        income_daily = inc_cand[
            ["instrument", "date", "report_period", "oper_rev"]
        ]

        # 每个观察日/证券截至当日已公告的中标产品。
        active = event_daily.merge(
            product_first[["instrument", "product_key", "first_ann_date"]],
            on="instrument",
            how="inner",
        )
        active = active[active["first_ann_date"] <= active["date"]]
        active = active[
            ["instrument", "date", "product_key"]
        ].drop_duplicates()

        active["product_base"] = active["product_key"].map(_product_base)
        active["product_dosage"] = active["product_key"].map(_product_dosage)

        product_income = active.merge(
            income_daily, on=["instrument", "date"], how="inner"
        )

        if not product_income.empty:
            # 对每个 instrument/date/report_period 取截至观察日最新的产品级分部版本。
            unique_fin = product_income[
                ["instrument", "date", "report_period"]
            ].drop_duplicates()

            seg_join = unique_fin.merge(
                seg[
                    [
                        "instrument",
                        "report_period",
                        "segment_item_norm",
                        "segment_sales",
                        "opdate",
                        "segment_dosage",
                    ]
                ],
                on=["instrument", "report_period"],
                how="inner",
            )
            seg_join = seg_join[seg_join["opdate"] <= seg_join["date"]]

            if not seg_join.empty:
                seg_join = seg_join.sort_values(
                    [
                        "date",
                        "instrument",
                        "report_period",
                        "segment_item_norm",
                        "opdate",
                    ]
                ).drop_duplicates(
                    [
                        "date",
                        "instrument",
                        "report_period",
                        "segment_item_norm",
                    ],
                    keep="last",
                )

            product_seg = product_income.merge(
                seg_join,
                on=["instrument", "date", "report_period"],
                how="left",
            )

            pk = product_seg["product_key"].fillna("").astype(str)
            pb = product_seg["product_base"].fillna("").astype(str)
            pdose = product_seg["product_dosage"].fillna("").astype(str)
            sn = product_seg["segment_item_norm"].fillna("").astype(str)
            sdose = product_seg["segment_dosage"].fillna("").astype(str)

            product_seg["match"] = [
                _match_product_segment(k, b, d, s, sd)
                for k, b, d, s, sd in zip(
                    pk, pb, pdose, sn, sdose, strict=False
                )
            ]

            matched = product_seg[product_seg["match"]].copy()

            if not matched.empty:
                matched_products = matched[
                    ["instrument", "date", "product_key"]
                ].drop_duplicates()

                active_check = active.merge(
                    matched_products,
                    on=["instrument", "date", "product_key"],
                    how="left",
                    indicator=True,
                )
                active_check["_missing"] = (
                    active_check["_merge"] == "left_only"
                )
                any_missing = active_check.groupby(
                    ["instrument", "date"], as_index=False
                )["_missing"].any()

                # 汇总匹配到的不同产品级分部收入，避免同一分部因多个产品重复加总。
                matched_seg = matched[
                    [
                        "instrument",
                        "date",
                        "segment_item_norm",
                        "segment_sales",
                    ]
                ].drop_duplicates(
                    ["instrument", "date", "segment_item_norm"]
                )
                matched_seg["_sales_missing"] = matched_seg["segment_sales"].isna()
                seg_sum = matched_seg.groupby(
                    ["instrument", "date"], as_index=False
                ).agg(
                    segment_sales=("segment_sales", "sum"),
                    _sales_missing=("_sales_missing", "any"),
                )
            else:
                seg_sum = pd.DataFrame(
                    columns=["instrument", "date", "segment_sales", "_sales_missing"]
                )
                any_missing = active[
                    ["instrument", "date"]
                ].drop_duplicates()
                any_missing["_missing"] = True

            rev = income_daily[
                ["instrument", "date", "oper_rev"]
            ].drop_duplicates(["date", "instrument"], keep="last")

            if not rev.empty:
                share_agg = rev.merge(
                    seg_sum, on=["instrument", "date"], how="left"
                )
                share_agg = share_agg.merge(
                    any_missing, on=["instrument", "date"], how="left"
                )

                share_agg["_missing"] = (
                    share_agg["_missing"].fillna(True).astype(bool)
                )
                share_agg["_sales_missing"] = (
                    share_agg["_sales_missing"].fillna(True).astype(bool)
                )

                share_agg["share"] = (
                    share_agg["segment_sales"] / share_agg["oper_rev"]
                )
                share_agg.loc[
                    share_agg["_missing"]
                    | share_agg["_sales_missing"]
                    | share_agg["oper_rev"].isna()
                    | (share_agg["oper_rev"] == 0)
                    | share_agg["segment_sales"].isna(),
                    "share",
                ] = float("nan")

                share_daily = share_agg[["instrument", "date", "share"]]
            else:
                share_daily = pd.DataFrame(
                    columns=["instrument", "date", "share"]
                )
        else:
            share_daily = pd.DataFrame(
                columns=["instrument", "date", "share"]
            )
    else:
        share_daily = pd.DataFrame(
            columns=["instrument", "date", "share"]
        )

    # ------------------------------------------------------------------
    # 合并并计算最终因子。
    # ------------------------------------------------------------------
    final = state_daily[
        ["instrument", "date", "market_cap", "win_count", "avg_cut"]
    ].copy()
    final = final.merge(share_daily, on=["instrument", "date"], how="left")

    denom = final["market_cap"].where(final["market_cap"] != 0)
    final["factor"] = (
        final["win_count"]
        * (1.0 - final["avg_cut"])
        * final["share"]
        / denom
    )
    final["factor"] = pd.to_numeric(final["factor"], errors="coerce")
    final["factor"] = final["factor"].replace(
        [float("inf"), float("-inf")], float("nan")
    )

    final = final[final["date"] >= pd.Timestamp("2020-01-01")]
    final = final.drop_duplicates(["date", "instrument"], keep="last")
    final = final.sort_values(["date", "instrument"]).reset_index(drop=True)

    return final[["date", "instrument", "factor"]]
