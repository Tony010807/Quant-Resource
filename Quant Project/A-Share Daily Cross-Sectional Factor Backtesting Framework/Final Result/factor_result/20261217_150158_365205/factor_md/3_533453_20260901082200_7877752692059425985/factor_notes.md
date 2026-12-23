# 因子提取结果

投资逻辑研究假设及配套 SQL、Python 代码。

代码已通过生成校验，实际计算和回测在后续阶段执行。

来源研报：3_533453_20260901082200_7877752692059425985.md
状态：success


## Wind 取数：IndustryRelativeHistoricalValuationPercentile
- SQL：IndustryRelativeHistoricalValuationPercentile.sql
- AShareEODDerivativeIndicator：s_info_windcode、trade_dt、s_val_pe_ttm、s_val_pb_new
- AShareIndustriesClass：s_info_windcode、wind_ind_code、entry_dt、remove_dt、cur_sign
- AShareCalendar：trade_days
## IndustryRelativeHistoricalValuationPercentile
来源研报：3_533453_20260901082200_7877752692059425985.md
类型：逻辑构造
The report argues that low valuation percentiles and low absolute PE levels indicate more valuation-repair space and better stock-bond relative value. At the stock level, a stock whose PE and PB are low relative to its own recent history and also cheap versus its industry peers has more room for valuation repair. Daily PE and PB updates create stock-specific historical percentiles, while point-in-time industry classification is used to remove cross-industry valuation-level differences. The factor therefore measures relative valuation cheapness, not a market-wide timing signal.
公式：`group_demean(-0.5 * (percent_rank(PE_TTM, 750) + percent_rank(PB_MRQ, 750)), INDUSTRY_CODE)`

公式输入变量：
- PE_TTM：Per stock daily trailing twelve-month price-to-earnings ratio from AShareEODDerivativeIndicator, unit x, observed at close on each A-share trading day; non-positive or missing values treated as missing.
- PB_MRQ：Per stock daily most-recent-quarter price-to-book ratio from AShareEODDerivativeIndicator, unit x, observed at close on each A-share trading day; non-positive or missing values treated as missing.
- INDUSTRY_CODE：Per stock Wind industry classification code effective on the observation date from AShareIndustriesClass, categorical; point-in-time assignment, missing when no effective classification exists.

算子定义：
- GROUP_DEMEAN：On each observation date, subtract the cross-sectional mean of the first argument within each INDUSTRY_CODE group. Groups are formed from the point-in-time industry classification on that date. Require at least 5 stocks with non-missing first argument in the group; otherwise output missing. No lookahead and no forward filling.
- PERCENT_RANK：For each stock, compute the percentile rank of the current daily value within its own trailing 750-trading-day window including the current day. Use min_periods=250; ascending order so larger PE/PB values receive higher ranks; ties receive average rank; output in [0,1]. Missing or non-positive PE/PB are excluded from the window and make the current value missing.

研究对象：A-share stocks with valid daily PE(TTM), PB(MRQ), point-in-time industry classification, and at least 250 valid observations in the trailing 750 trading-day window
期间：Daily output on A-share trading days. The percentile window is the trailing 750 trading days including the current day, with min_periods=250. No pre-2020 records are used, so early observations with insufficient history remain missing.
比较口径：Higher factor values mean lower average historical PE/PB percentile and cheaper valuation relative to the stock's own history and its industry peers on the same date. The final comparison is cross-sectional after industry demeaning.
定义指纹：d6c597521f455443808f87d40370f0e09290955b18fc4f7572531547ee669041

通过方案 1
- 对任何有盈利、价格和利率数据的股票，可按PE/PB历史分位与ERP分位构建跨市场或跨股估值性价比因子；不限定标普500、沪深300等指数。
- 保留条件：需有同口径盈利与无风险利率
- 保留条件：ERP需用一致盈利收益率计算
- 保留条件：行业可比性需保留
- 解除限制：指数成分限制
- 解除限制：特定全球指数比较限制
- 解除限制：特定报告日限制

原文依据：
- Markdown 原文第 134 行到第 134 行：全球资产性价比指标：截至 2026/8/29，市盈率分位数角度上看，上证指数的估值分位数低于标普 500 和法国 CAC40， ◼ 
- Markdown 原文第 136 行到第 136 行：高于德国 DAX 和沪深 300，达到过去 10 年来的 78.3%，但是从 PE 的绝对水平来看，上证指数、沪深 300 和恒生国企的估值依旧大幅低于美股。ERP 角度上来看，巴西圣保罗、沪深 300 和上证指数的 ERP 分位数仍然较高，从股债性价比的角度来说，中国股市相比全球仍有较好的配置价值。截至 2026/8/28，标普 500、道琼斯指数、纳斯达克指数和欧洲斯托克 600 指数的 ERP 分位数分别为 2%、12%、16%、2%。标普 500 与纳斯达克 100 的动态风险调整后收益分位数分别回升至 67%和 62%，欧洲 Stoxx600 同步升至 70%；沪深 300、恒生指数与日经 225 分位数则分别回落至 65%、35%和 61%；商品类资产分位数普遍下行，中国国债分位数升至 71%。 

补充假设/待确认：
- The original evidence reports index-level 10-year PE percentiles and ERP percentiles. This factor implements the directly observable stock-level valuation-percentile component using PE and PB history; it does not claim to replicate the bond-relative ERP because the provided Wind A-share table index contains no risk-free yield table.
- A 750-trading-day window with min_periods=250 is used because the task only reads data from 2020 onward, making a full 10-year stock-level history unavailable for most of the sample.
- PE and PB are used together as valuation proxies; non-positive or missing PE/PB are treated as missing rather than winsorized or imputed.
- Industry demeaning is used to preserve cross-industry comparability. Industry groups with fewer than 5 valid stocks on an observation date are set missing to avoid unstable group means.
- Industry classification is aligned point-in-time using effective dates; no future industry assignment is used.
- The factor applies uniformly to all stocks with valid data and does not restrict the universe by index membership, industry, company name, or fixed code list.

代码：IndustryRelativeHistoricalValuationPercentile.py

