# 逻辑构造；使用配套 Wind SQL 的输出。
# 假设/待确认：原文使用30城地产销售、港口吞吐和韩国出口等宏观数据；给定Wind能力摘要中不存在可直接映射的日频序列，故改用A股日频价格构造的行业收益差作为市场隐含的内外需相对强弱高频代理，属研究约定。
# 假设/待确认：外需代理行业篮子和内需地产链代理行业篮子仅用于构造公共基准，不用于筛选股票；所有具备足够价格与代理收益数据的股票均按同一规则计算。
# 假设/待确认：滚动beta估计的是个股日收益对代理收益的统计敏感度，不等同于按收入分部披露的真实外需敞口；存在噪声、风格暴露和共同因子混淆，需在后续检验中约束。
# 假设/待确认：60日窗口与40个最小有效配对为可解释的研究约定，未按回测或IC优化选择；缺失日不插值、不前值填充，窗口不足保留缺失。
# 假设/待确认：代理行业当日有效成分少于5只时该日代理收益缺失；行业分类采用观察日可得的AShareIndustriesClass版本，避免使用未来分类调整。
# 假设/待确认：停牌、涨跌停和复权处理可能使日收益与真实可交易收益偏离；使用前复权收盘价，停牌日收益缺失。
# 假设/待确认：当外需与内需代理收益差接近零时，信号按设计趋近于零，截面排序可能不稳定；若二者同向，本文不额外制造分化。
# 假设/待确认：该因子为条件暴露得分：当外需代理弱于内需地产链代理时，净外需beta高的股票会得到较低得分，符号反转是机制的一部分而非数据错误。
# 假设/待确认：不再依赖上一方案中不可得的分部收入公告日、30城商品房日频成交、港口集装箱吞吐同比和韩国前20日出口同比字段。

import pandas as pd


def compute_NetExternalDemandExposure(df):
    """
    计算 NetExternalDemandExposure 因子。

    因子定义：
        (ROLLING_BETA(个股日收益, 外需代理日收益, 60, 40)
         - ROLLING_BETA(个股日收益, 内需地产链代理日收益, 60, 40))
        * (外需代理日收益 - 内需地产链代理日收益)

    其中：
    - 个股日收益 = 当日前复权收盘价 / 上一 A 股交易日之前复权收盘价 - 1；
      前值缺失、停牌、前值 <= 0 或当前值无效时，日收益为 NaN，不跨缺失日填补。
    - 外需代理日收益 = 外贸相关行业股票当日有效日收益等权平均；
      当日有效成分少于 5 只时为 NaN。
    - 内需地产链代理日收益 = 地产链行业股票当日有效日收益等权平均；
      当日有效成分少于 5 只时为 NaN。
    - 滚动 beta 使用观察日（含）前最近 60 个 A 股交易日，
      有效配对不少于 40 对时计算 OLS 斜率 cov(Y, X) / var(X)，否则为 NaN。

    返回列：date、instrument、factor。
    仅输出 2020-01-01 起的 A 股交易日。
    """
    required_columns = {
        "AShareEODPrices": ["s_info_windcode", "trade_dt", "s_dq_adjclose"],
        "AShareIndustriesClass": ["s_info_windcode", "wind_ind_code", "entry_dt", "remove_dt"],
        "AShareIndustriesCode": ["industriescode", "industriesname"],
        "AShareCalendar": ["trade_days"],
    }

    # 检查输入表和列是否齐备
    for table, cols in required_columns.items():
        if table not in df:
            raise ValueError(f"缺少输入表: {table}")
        missing = [c for c in cols if c not in df[table].columns]
        if missing:
            raise ValueError(f"输入表 {table} 缺少列: {missing}")

    # 使用独立工作表，避免修改传入数据
    prices = df["AShareEODPrices"][required_columns["AShareEODPrices"]].copy()
    ind_class = df["AShareIndustriesClass"][required_columns["AShareIndustriesClass"]].copy()
    ind_code = df["AShareIndustriesCode"][required_columns["AShareIndustriesCode"]].copy()
    calendar = df["AShareCalendar"][required_columns["AShareCalendar"]].copy()

    # 建立 A 股交易日观察序列，仅保留 2020-01-01 起
    calendar["trade_days"] = pd.to_datetime(calendar["trade_days"], errors="coerce").dt.normalize()
    calendar = calendar.dropna(subset=["trade_days"])
    obs_dates = calendar["trade_days"].drop_duplicates().sort_values()
    obs_dates = obs_dates[obs_dates >= pd.Timestamp("2020-01-01")].reset_index(drop=True)

    empty_result = pd.DataFrame(columns=["date", "instrument", "factor"])
    if obs_dates.empty:
        return empty_result

    # 处理个股日频价格
    prices["trade_dt"] = pd.to_datetime(prices["trade_dt"], errors="coerce").dt.normalize()
    prices["s_dq_adjclose"] = pd.to_numeric(prices["s_dq_adjclose"], errors="coerce")
    prices = prices.dropna(subset=["s_info_windcode", "trade_dt"])
    prices["s_info_windcode"] = prices["s_info_windcode"].astype(str).str.strip()
    prices = prices[prices["trade_dt"].isin(obs_dates)]

    if prices.empty:
        return empty_result

    # 每只股票从首次价格日到末次价格日之间补齐全部 A 股交易日，
    # 以便滚动窗口严格按 A 股交易日计数，停牌日保留为缺失。
    ranges = prices.groupby("s_info_windcode")["trade_dt"].agg(["min", "max"]).reset_index()
    ranges = ranges.rename(
        columns={"s_info_windcode": "instrument", "min": "first_date", "max": "last_date"}
    )

    dates_df = pd.DataFrame({"date": obs_dates, "key": 1})
    ranges["key"] = 1
    panel = pd.merge(ranges, dates_df, on="key", how="inner").drop(columns="key")
    panel = panel[
        (panel["date"] >= panel["first_date"]) & (panel["date"] <= panel["last_date"])
    ]
    panel = panel[["instrument", "date"]].copy()

    # 合并前复权收盘价
    prices_small = prices.rename(
        columns={
            "s_info_windcode": "instrument",
            "trade_dt": "date",
            "s_dq_adjclose": "adjclose",
        }
    )[["instrument", "date", "adjclose"]]
    # 价格表主键应为证券 + 交易日；防御性去重，避免重复记录扩大面板
    prices_small = prices_small.drop_duplicates(subset=["instrument", "date"], keep="first")

    panel = panel.merge(prices_small, on=["instrument", "date"], how="left")
    panel = panel.sort_values(["instrument", "date"]).reset_index(drop=True)

    # 个股日收益：必须使用上一 A 股交易日的有效价格，不跨缺失日
    panel["adjclose_prev"] = panel.groupby("instrument", sort=False)["adjclose"].shift(1)
    panel["ret"] = panel["adjclose"] / panel["adjclose_prev"] - 1.0
    valid_ret = (
        panel["adjclose"].notna()
        & panel["adjclose_prev"].notna()
        & (panel["adjclose_prev"] > 0)
        & (panel["adjclose"] > 0)
    )
    panel.loc[~valid_ret, "ret"] = float("nan")
    panel["ret"] = panel["ret"].replace([float("inf"), -float("inf")], float("nan"))

    # 处理行业分类
    ind_class["entry_dt"] = pd.to_datetime(ind_class["entry_dt"], errors="coerce").dt.normalize()
    ind_class["remove_dt"] = pd.to_datetime(ind_class["remove_dt"], errors="coerce").dt.normalize()
    ind_class = ind_class.dropna(subset=["s_info_windcode", "wind_ind_code", "entry_dt"])
    ind_class["s_info_windcode"] = ind_class["s_info_windcode"].astype(str).str.strip()

    def _norm_code(series):
        return (
            series.astype(str)
            .str.strip()
            .str.replace(r"\.0$", "", regex=True)
        )

    ind_class["wind_ind_code"] = _norm_code(ind_class["wind_ind_code"])
    ind_code = ind_code.dropna(subset=["industriescode", "industriesname"])
    ind_code["industriescode"] = _norm_code(ind_code["industriescode"])
    ind_code["industriesname"] = ind_code["industriesname"].astype(str).str.strip()

    ind_map = ind_class.merge(
        ind_code, left_on="wind_ind_code", right_on="industriescode", how="inner"
    )
    if not ind_map.empty:
        # 按定义中的行业名称关键词识别外需与内需地产链行业篮子。
        # 仅使用定义明确列出的行业类别，不额外猜测行业映射。
        ext_keywords = ["港口", "航运", "物流"]
        dom_keywords = ["房地产开发", "建筑装饰", "建筑材料", "家居"]
        ind_names = ind_map["industriesname"]
        ind_map["flag_ext"] = ind_names.str.contains(
            "|".join(ext_keywords), regex=True, na=False
        )
        ind_map["flag_dom"] = ind_names.str.contains(
            "|".join(dom_keywords), regex=True, na=False
        )
        ind_map = ind_map[(ind_map["flag_ext"]) | (ind_map["flag_dom"])].copy()
        ind_map = ind_map.rename(columns={"s_info_windcode": "instrument"})
        ind_map = ind_map[["instrument", "entry_dt", "remove_dt", "flag_ext", "flag_dom"]]
    else:
        ind_map = pd.DataFrame(
            columns=["instrument", "entry_dt", "remove_dt", "flag_ext", "flag_dom"]
        )

    # 只对有有效日收益的股票日关联行业区间，计算公共代理收益
    rets = panel[panel["ret"].notna()][["date", "instrument", "ret"]].copy()

    if not rets.empty and not ind_map.empty:
        merged = rets.merge(ind_map, on="instrument", how="inner")
        merged = merged[
            (merged["entry_dt"] <= merged["date"])
            & (merged["remove_dt"].isna() | (merged["date"] < merged["remove_dt"]))
        ]
    else:
        merged = pd.DataFrame(
            columns=["date", "instrument", "ret", "flag_ext", "flag_dom"]
        )

    if not merged.empty:
        daily_flag = merged.groupby(["date", "instrument"], as_index=False).agg(
            ret=("ret", "first"),
            flag_ext=("flag_ext", "max"),
            flag_dom=("flag_dom", "max"),
        )

        # 外需代理：当日有效成分至少 5 只，等权平均；否则缺失
        ext_daily = (
            daily_flag[daily_flag["flag_ext"]]
            .groupby("date")["ret"]
            .agg(["mean", "count"])
            .reset_index()
        )
        ext_daily["ext_ret"] = ext_daily["mean"].where(
            ext_daily["count"] >= 5, float("nan")
        )
        ext_daily = ext_daily[["date", "ext_ret"]]

        # 内需地产链代理：当日有效成分至少 5 只，等权平均；否则缺失
        dom_daily = (
            daily_flag[daily_flag["flag_dom"]]
            .groupby("date")["ret"]
            .agg(["mean", "count"])
            .reset_index()
        )
        dom_daily["dom_ret"] = dom_daily["mean"].where(
            dom_daily["count"] >= 5, float("nan")
        )
        dom_daily = dom_daily[["date", "dom_ret"]]
    else:
        ext_daily = pd.DataFrame(columns=["date", "ext_ret"])
        dom_daily = pd.DataFrame(columns=["date", "dom_ret"])

    # 将公共代理收益按交易日对齐到个股面板；缺失不延用前值
    panel = panel.merge(ext_daily, on="date", how="left")
    panel = panel.merge(dom_daily, on="date", how="left")

    if "ext_ret" not in panel.columns:
        panel["ext_ret"] = float("nan")
    if "dom_ret" not in panel.columns:
        panel["dom_ret"] = float("nan")

    def _calc_rolling_beta(panel_df, x_col):
        """
        在每只股票内，按 A 股交易日顺序计算最近 60 个交易日窗口的 OLS beta：
            beta = cov(Y, X) / var(X)
        仅使用 Y 与 X 同时有效的配对；有效配对少于 40 时返回 NaN。
        """
        valid = panel_df["ret"].notna() & panel_df[x_col].notna()

        tmp = pd.DataFrame(
            {
                "instrument": panel_df["instrument"],
                "valid": valid.astype(float),
                "x": panel_df[x_col].where(valid),
                "y": panel_df["ret"].where(valid),
            },
            index=panel_df.index,
        )
        tmp["xy"] = tmp["x"] * tmp["y"]
        tmp["x2"] = tmp["x"] * tmp["x"]

        rolled = (
            tmp.groupby("instrument", sort=False)[["valid", "x", "y", "xy", "x2"]]
            .rolling(window=60, min_periods=1)
            .sum()
        )
        # groupby.rolling 返回 (instrument, 原索引) 多级索引，去掉 instrument 层
        rolled = rolled.reset_index(level=0, drop=True)
        rolled = rolled.reindex(panel_df.index)

        n = rolled["valid"]
        sx = rolled["x"]
        sy = rolled["y"]
        sxy = rolled["xy"]
        sx2 = rolled["x2"]

        numerator = sxy - sx * sy / n
        denominator = sx2 - sx * sx / n
        beta = numerator / denominator
        beta = beta.where(n >= 40, float("nan"))
        beta = beta.replace([float("inf"), -float("inf")], float("nan"))
        return beta

    panel["beta_ext"] = _calc_rolling_beta(panel, "ext_ret")
    panel["beta_dom"] = _calc_rolling_beta(panel, "dom_ret")

    # 净外需 beta 乘以当日外需减内需代理收益差
    panel["factor"] = (
        (panel["beta_ext"] - panel["beta_dom"])
        * (panel["ext_ret"] - panel["dom_ret"])
    )
    panel["factor"] = panel["factor"].replace([float("inf"), -float("inf")], float("nan"))

    result = panel[["date", "instrument", "factor"]].copy()
    result = result.drop_duplicates(subset=["date", "instrument"], keep="first")
    result = result.sort_values(["date", "instrument"]).reset_index(drop=True)

    return result
