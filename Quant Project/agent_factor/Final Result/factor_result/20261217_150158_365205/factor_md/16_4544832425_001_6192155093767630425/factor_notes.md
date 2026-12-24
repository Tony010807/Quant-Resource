# 因子提取结果

投资逻辑研究假设及配套 SQL、Python 代码。

代码已通过生成校验，实际计算和回测在后续阶段执行。

来源研报：16_4544832425_001_6192155093767630425.md
状态：success

跳过因子：BondTradingBookSensitivity；WindFieldsUnmapped: 上一方案依赖 BOND_INDEX_RETURN_DAILY（中国债券市场综合指数或代表性债券指数日收益），但可用 Wind 能力仅包含 A 股行情、收益率及估值等股票市场数据，没有可核验的债券指数或交易所债券 ETF 日行情字段。若改用 A 股市场收益、银行指数收益或个股收益作为共同日频冲击，将不再代表债券交易簿公允价值变动，改变原文机制；若仅用交易性金融资产/总权益的静态敞口，则只在低频财报披露时变化，无法提供与债券市场变动直接相关的真实日频观测。故在没有合理物理实现且不虚构数据的前提下，BondTradingBookSensitivity 机制无法按日频、截面可排序方式量化，拒绝该候选。

## Wind 取数：QualityAdjustedPeerPBDiscount
- SQL：QualityAdjustedPeerPBDiscount.sql
- AShareEODDerivativeIndicator：s_info_windcode、trade_dt、s_val_pb_new、s_val_pe_ttm
- AShareIndustriesClass：s_info_windcode、wind_ind_code、entry_dt、remove_dt、cur_sign
- AShareCalendar：trade_days
## QualityAdjustedPeerPBDiscount
来源研报：16_4544832425_001_6192155093767630425.md
类型：逻辑构造
The original report argues that comprehensive-operation effectiveness and operating quality justify a target PB premium over comparable banks; if earnings quality is delivered, the current PB can repair toward the target/peer valuation. Generalized to a cross-sectional valuation factor: within the same industry on the same day, a stock whose current PB is below the peer mean has a relative valuation discount, and a stock with higher market-implied profitability per book has better quality. The factor combines the magnitude of the peer-PB discount with market-implied ROE = PB/PE_TTM. Individual differences come from each stock's own PB discount, its own PE_TTM, and its own industry peer group; industry is used only as a necessary valuation benchmark, not as a stock-selection filter. A higher factor means a larger peer-PB discount combined with higher profitability per unit of book equity, which is expected to be associated with stronger relative valuation repair.
公式：`((PEER_MEAN_EXCL(PB, INDUSTRY_CODE) - PB) / PEER_MEAN_EXCL(PB, INDUSTRY_CODE)) * (PB / PE_TTM)`

公式输入变量：
- PB：Each stock's same-day closing price-to-book ratio, daily, from A-share daily valuation derivative data such as AShareEODDerivativeIndicator field s_val_pb_new; must be positive; missing or non-positive values are not used in the peer mean and make the current stock missing.
- PE_TTM：Each stock's same-day trailing twelve-month price-to-earnings ratio, daily, from A-share daily valuation derivative data such as AShareEODDerivativeIndicator field s_val_pe_ttm; must be positive; missing, zero or negative values make the current stock missing.
- INDUSTRY_CODE：Each stock's effective industry classification code on the observation date, daily point-in-time snapshot; used only to form the same-day peer group for the peer PB mean; missing classification makes the peer mean unavailable.

算子定义：
- PEER_MEAN_EXCL：Group by INDUSTRY_CODE on the same observation date; compute the arithmetic mean of PB over all other stocks in that group; require at least 3 valid peer PB observations excluding the current stock, otherwise return missing; no lag, no filling, no forward-looking use; duplicate or tied values do not affect the arithmetic mean.

研究对象：Stocks with valid same-day PB, positive PE_TTM and an effective industry classification, and with at least 3 other stocks in the same industry on the same day having valid PB.
期间：Daily output on A-share trading days; same-day PB, PE_TTM and industry snapshot; no financial-statement lag; records before 2020-01-01 are not read; missing values or insufficient peers remain missing.
比较口径：Compare current PB with the same-day same-industry peer mean excluding self; multiply the relative discount by market-implied ROE PB/PE_TTM. Higher factor means larger peer PB discount combined with higher profitability per book. Cross-sectional ranking is by this factor.
定义指纹：df52323edf3dcbd4a21c2777f38f4a3163245548c99760a13e2b6a0956a258ea

通过方案 2
- 适用于有PB、BVPS和可比银行估值数据的上市银行；以当前PB相对可比银行PB均值或模型化合理PB的折价，结合ROE、成本收入比、不良率等经营质效变量，构造估值修复因子。
- 保留条件：必须有可靠的PB、BVPS和可比银行估值数据
- 保留条件：需控制A/H股流动性、市场分割和会计口径差异
- 保留条件：目标PB不能直接作为通用常数，需用可比均值或模型化合理PB替代
- 解除限制：解除仅限渝农商行A/H股的案例限制，允许其他上市银行
- 解除限制：解除特定目标PB和评级限制，改为相对可比均值和经营质效条件
- 调整：Rebuilt from plan 1 by removing AShareTTMAndMRQ, AShareTTMHistory and AShareBankIndicator, which caused ORA-00942 in Oracle precheck. The physical implementation now uses daily PB and PE_TTM from AShareEODDerivativeIndicator and effective industry from AShareIndustriesClass. The quality score is changed from ROE_TTM/(COST_INCOME_RATIO+NPL_RATIO) to the daily market-implied ROE PB/PE_TTM, preserving the profitability-per-book mechanism while eliminating unavailable low-frequency bank fields. Peer PB mean excluding self and the at-least-three-peer requirement are retained.

原文依据：
- Markdown 原文第 102 行到第 102 行：预测 26-28 年净利润为 131.0/142.0/154.5 亿元（较前值基本持平/基本持平/-0.7%）。预测 26 年 BVPS 为 12.38 元（前值 12.38 元），A/H 股对应PB0.55/0.45 倍。A/H 股可比公司 26 年 Wind 一致预期  PB0.52/0.45 倍（前值 0.53/0.46 倍）。公司综合化经营显效，给予 A/H 股 26 年目标 PB0.69/0.66倍（前值 0.70/0.68 倍），A/H 股目标价 8.53 元/9.53 港币（8.67 元/9.57港币），A 股维持“增持”评级，H 股维持“买入”评级。 
- Markdown 原文第 293 行到第 302 行：| 代码| 简称| 2026 年 PB 估值（倍） |
| --- | --- | --- |
| 601860 CH| 紫金银行| 0.44 |
| 601128 CH| 常熟银行| 0.65 |
| 600908 CH| 无锡银行| 0.50 |
| 603323 CH| 苏农银行| 0.47 |
| 002807 CH| 江阴银行| 0.52 |
| 002829 CH| 张家港行| 0.52 |
| | 均值| 0.52 |
> 资料来源：Wind，华泰研究 
- Markdown 原文第 398 行到第 431 行：| 业绩指标| | | | |  |
| --- | --- | --- | --- | --- | --- |
| 会计年度| 2024| 2025| 2026E| 2027E| 2028E |
| 增长率(%)| | | | |  |
| 贷款| 5.65| 12.00| 12.65| 14.04| 11.00 |
| 存款| 5.10| 9.21| 13.14| 12.22| 11.06 |
| 利息收入净额| (4.25)| 7.85| 13.00| 11.60| 10.80 |
| 手续费收入净额| (10.00)| (19.70)| 5.00| 5.00| 5.00 |
| 总营业费用| (4.34)| 0.33| 3.19| 7.19| 6.07 |
| 归母净利润| 5.60| 5.35| 7.99| 8.44| 8.75 |
| 盈利能力比率(%)| | | | |  |
| ROA| 0.80| 0.78| 0.76| 0.75| 0.73 |
| ROE| 9.40| 9.32| 9.52| 9.64| 9.77 |
| 成本收入比| 31.86| 31.22| 29.80| 29.50| 28.80 |
| 营业收入结构(%)| | | | |  |
| 净利息收入/营业收入| 79.59| 84.68| 88.61| 91.23| 92.98 |
| 净手续费收入/营业收入| 5.70| 4.52| 4.39| 4.26| 4.11 |
| 成本收入比| 31.86| 31.22| 29.80| 29.50| 28.80 |
| 减值损失/营业收入| 21.30| 19.15| 20.30| 20.58| 21.05 |
| 资产质量(人民币百万)| | | | |  |
| 贷款减值准备| 30,442| 31,394| 33,530| 36,389| 39,657 |
| 不良贷款| 8,069| 8,272| 9,145| 10,330| 11,467 |
| 不良贷款率(%)| 1.18| 1.08| 1.06| 1.05| 1.05 |
| 不良贷款拨备覆盖率(%)| 363.44| 363.44| 366.65| 352.25| 345.84 |
| 贷款拨备率(%)| 4.45| 4.10| 3.89| 3.70| 3.63 |
| 信用成本(%)| 0.93| 0.80| 0.82| 0.80| 0.78 |
| 资本(人民币百万)| | | | |  |
| 核心一级资本净额| 126,456| 131,119| 140,593| 150,867| 162,053 |
| 一级资本净额| 132,592| 137,275| 146,591| 156,865| 168,051 |
| 资本净额| 143,120| 149,589| 161,305| 172,350| 184,393 |
| RWA| | | | 860,8851,034,811 1,143,948 1,274,037 1,409,644|  |
| 核心一级资本充足率(%)| 14.69| 12.67| 12.29| 11.84| 11.50 |
| 一级资本充足率(%)| 15.40| 13.27| 12.81| 12.31| 11.92 |
| 资本充足率(%)| 16.62| 14.46| 14.10| 13.53| 13.08 |
- Markdown 原文第 80 行到第 94 行：| 会计年度  (人民币)| 2025| 2026E| 2027E| 2028E |
| --- | --- | --- | --- | --- |
| 营业收入  (百万)| | 28,648  30,939  33,537  36,458| |  |
| +/-%| 1.37| 8.00| 8.40| 8.71 |
| 归母净利润  (百万)| | 12,128  13,098  14,204  15,447| |  |
| +/-%| 5.35| 7.99| 8.44| 8.75 |
| 不良贷款率  (%)| 1.08| 1.06| 1.05| 1.05 |
| 核心一级资本充足| 12.67| 12.29| 11.84| 11.50 |
| 率  (%)| | | |  |
| ROE (%)| 9.32| 9.52| 9.64| 9.77 |
| EPS| 1.07| 1.15| 1.25| 1.36 |
| PE (倍)| 6.37| 5.90| 5.44| 5.00 |
| PB (倍)| 0.59| 0.55| 0.51| 0.48 |
| 股息率  (%)| 4.71| 5.09| 5.52| 6.00 |
## 不良率稳步下行，资本水平充足   

补充假设/待确认：
- Plan 1 failed because the AShareTTMAndMRQ/AShareTTMHistory/AShareBankIndicator path raised ORA-00942. This plan uses only daily valuation fields from AShareEODDerivativeIndicator and industry classification from AShareIndustriesClass, avoiding unavailable specialized statement and bank tables.
- PB/PE_TTM is treated as a market-implied ROE proxy: (P/B)/(P/E)=E/B. It measures trailing earnings per unit of book equity and preserves the profitability/quality dimension of the original valuation argument without using unavailable low-frequency bank indicators.
- The proxy does not directly capture non-performing loan ratio or cost-income ratio; those original quality dimensions are omitted because their specialized table failed in the prior plan and no direct daily substitute is available in the surviving inputs. The factor is therefore a narrower quality-adjusted peer-PB discount.
- The peer mean replaces the report's target PB, avoiding any case-specific target multiple or company constant. Industry classification is used only as a necessary peer benchmark, not as a stock-selection filter.
- A same-day industry group must contain at least three other valid PB observations; otherwise the stock is missing, with no filling or expansion of the peer group.
- PB and PE_TTM must be positive for this implementation; loss-making or missing-valuation stocks are excluded by data availability rather than by a named stock pool.
- No adjustment is made for A/H share liquidity, market segmentation or accounting differences; such differences may weaken the valuation-repair relation.

代码：QualityAdjustedPeerPBDiscount.py

