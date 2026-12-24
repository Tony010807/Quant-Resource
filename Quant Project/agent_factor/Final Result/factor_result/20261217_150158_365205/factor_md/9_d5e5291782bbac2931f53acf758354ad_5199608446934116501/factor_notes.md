# 因子提取结果

投资逻辑研究假设及配套 SQL、Python 代码。

代码已通过生成校验，实际计算和回测在后续阶段执行。

来源研报：9_d5e5291782bbac2931f53acf758354ad_5199608446934116501.md
状态：partial

未完成阶段：generate_python；ValueError: {"stage": "code", "error": "多报表口径处理会误删大量有效事件。Wind AShareIncome 对同一证券、同一报告期通常同时存在合并报表、母公司报表等多个 statement_type，且同日公告；当前 n_typ==1 过滤会把这类股票整条事件丢弃，导致截面覆盖骤降、因子大面积缺失。应按同口径分别计算后，对同一 (date, instrument) 在多口径并存时统一选定一个口径（或一致的主口径）产出单一因子值，而不是直接删除。；公告日来源与声明输入不一致。场景专门提供 AShareIssuingDatePredict.s_stm_actual_issuingdate 作为“定期报告实际披露日期”，代码却完全忽略该表，仅用 AShareIncome.actual_ann_dt 作为事件日，易造成事件日错位或遗漏。应按 report_period 关联该表取得的实际披露日期作为 FINANCIAL_REPORT_ANNOUNCEMENT_DATE（收盘后顺延至下一交易日），并与财务数值按报告期同口径对齐。", "evaluation": {"static_warnings": [], "attempts": 3, "review": {"errors": ["多报表口径处理会误删大量有效事件。Wind AShareIncome 对同一证券、同一报告期通常同时存在合并报表、母公司报表等多个 statement_type，且同日公告；当前 n_typ==1 过滤会把这类股票整条事件丢弃，导致截面覆盖骤降、因子大面积缺失。应按同口径分别计算后，对同一 (date, instrument) 在多口径并存时统一选定一个口径（或一致的主口径）产出单一因子值，而不是直接删除。", "公告日来源与声明输入不一致。场景专门提供 AShareIssuingDatePredict.s_stm_actual_issuingdate 作为“定期报告实际披露日期”，代码却完全忽略该表，仅用 AShareIncome.actual_ann_dt 作为事件日，易造成事件日错位或遗漏。应按 report_period 关联该表取得的实际披露日期作为 FINANCIAL_REPORT_ANNOUNCEMENT_DATE（收盘后顺延至下一交易日），并与财务数值按报告期同口径对齐。"], "warnings": [], "mapping": []}}}
未完成阶段：generate_python；ValueError: {"stage": "code", "error": "输出对象范围错误：panel 以每只股票首末有效价格日之间的全部日历日展开，会在停牌或无当日收盘价的日子也输出 factor=NaN 的行；口径要求“按每日有效数据确定计算对象”，entity 也明确需具备当日未复权收盘价。应只对当日存在有效收盘价的 (date, instrument) 输出，避免多出无同日价格的 NaN 行，造成覆盖范围与数值对比偏差。；分红可得时点处理偏离最终公式：公式/算子为按除权日 252 个交易日窗口求和，除权日本身必在公告之后，窗口已天然无未来数据；实现对缺失 dvd_ann_dt 的事件在 [ex_idx, ex_idx+251] 整段置 NaN，与“缺失分红事件按 0 处理”相冲突，并会把仅有 ann_dt 的合法分红整段丢弃，导致分子被错误抑制或置空。应按除权日窗口统一汇总现金分红，公告字段仅用于避免未来数据而不应扩大为整段缺失，并确认公告可得时点所用字段与映射口径一致。", "evaluation": {"static_warnings": [], "attempts": 3, "review": {"errors": ["输出对象范围错误：panel 以每只股票首末有效价格日之间的全部日历日展开，会在停牌或无当日收盘价的日子也输出 factor=NaN 的行；口径要求“按每日有效数据确定计算对象”，entity 也明确需具备当日未复权收盘价。应只对当日存在有效收盘价的 (date, instrument) 输出，避免多出无同日价格的 NaN 行，造成覆盖范围与数值对比偏差。", "分红可得时点处理偏离最终公式：公式/算子为按除权日 252 个交易日窗口求和，除权日本身必在公告之后，窗口已天然无未来数据；实现对缺失 dvd_ann_dt 的事件在 [ex_idx, ex_idx+251] 整段置 NaN，与“缺失分红事件按 0 处理”相冲突，并会把仅有 ann_dt 的合法分红整段丢弃，导致分子被错误抑制或置空。应按除权日窗口统一汇总现金分红，公告字段仅用于避免未来数据而不应扩大为整段缺失，并确认公告可得时点所用字段与映射口径一致。"], "warnings": [], "mapping": []}}}
跳过因子：BrokerageMarginBalanceCreditSensitivity；ReviewBlocked: AShareIncome 同一报告期可能存在合并报表与母公司报表，当前按 statement_type 排序取最后一条属于猜测编码，可能选错总营业收入口径。应明确使用合并报表口径或提供 statement_type 映射后再筛选。

## Wind 取数：BrokerageTurnoverRevenueSensitivity
- SQL：BrokerageTurnoverRevenueSensitivity.sql
- AShareSalesSegment：s_info_windcode、report_period、s_segment_item、s_segment_itemcode、s_segment_sales
- AShareIncome：s_info_windcode、report_period、actual_ann_dt、ann_dt、statement_type、tot_oper_rev、opdate
- AShareEODPrices：s_info_windcode、trade_dt、s_dq_amount
- AShareCalendar：trade_days
## BrokerageTurnoverRevenueSensitivity
来源研报：9_d5e5291782bbac2931f53acf758354ad_5199608446934116501.md
类型：逻辑构造
市场成交额和换手率反映交投活跃度，是券商经纪佣金收入的核心驱动。对披露经纪业务分项收入的股票，以经纪业务收入占总营业收入的比例作为个股对市场交投冲击的敞口；市场成交额相对其20个交易日中枢的抬升，乘以该敞口，得到个股经纪业务收入敏感度。同日市场冲击相同，但经纪收入占比越高，单位市场成交变化带来的收入弹性越大，因此截面信号不同。
公式：`(BROKERAGE_SEGMENT_REVENUE / TOTAL_OPERATING_REVENUE) * (MARKET_SUM(STOCK_TURNOVER_AMOUNT) / MEAN(MARKET_SUM(STOCK_TURNOVER_AMOUNT), 20) - 1)`

公式输入变量：
- BROKERAGE_SEGMENT_REVENUE：个股经纪业务分项收入，人民币元，低频披露；取观察日已公告的最新报告期，无经纪分项则缺失。
- TOTAL_OPERATING_REVENUE：个股总营业收入，人民币元，低频披露；与经纪业务分项同一报告期，取观察日已公告版本。
- STOCK_TURNOVER_AMOUNT：个股日成交金额，人民币元，日频；每个交易日收盘后可得，用于汇总市场成交额。

算子定义：
- MARKET_SUM：在每个交易日，对全部A股中该字段非缺失的股票求和，形成公共市场总额；缺失股票剔除，不按行业分组。
- MEAN：对操作数取截至观察日（含）最近20个交易日的简单算术平均，min_periods=20；不足20日返回缺失；不使用未来数据。

研究对象：具备有效经纪业务分项收入、同报告期营业收入和当日成交金额数据的股票
期间：日频输出；市场成交额使用20个交易日滚动均值；经纪业务收入和总营业收入采用观察日已公告的最新报告期；2020-01-01之前记录不读取。
比较口径：市场成交额相对自身20个交易日中枢的偏离，乘以个股经纪业务收入占比；成交额越高且经纪收入占比越高的股票，信号越强。
定义指纹：e250ef49f401b2cbdce39471d4048e96645a527a567b90b2a092ad40e3155276

通过方案 1
- 对具有经纪业务披露的上市券商，以经纪业务收入占比或佣金收入敏感度作为敞口，乘以每日市场成交额或换手率变化，构造截面信号；不限定报告期和特定券商。
- 保留条件：市场成交额和换手率是经纪收入核心驱动
- 保留条件：需要个股经纪业务敞口
- 保留条件：佣金率下滑会削弱传导
- 解除限制：仅限2026年8月周度样本
- 解除限制：仅限报告列出的券商
- 解除限制：仅限非银板块

原文依据：
- Markdown 原文第 85 行到第 85 行：市场：市场热度有所下降，两市日均成交额 19,892.00 亿元，环比-12.28%，日均换手率 1.98%，环比-29.80BP；杠杆资金规模回落，两融余额 2.67 万亿元，环比-0.05%；股指上涨，债指下跌，本周万得全 A 指数上涨 0.61%，中债总全价指数下跌 0.13%；长端利率有所回升，10 年期国债收益率+1.10BP 至 1.6949%。 
- Markdown 原文第 473 行到第 473 行：重点关注：本周权益市场整体下跌，沪深 300 指数下跌 0.21%，创业板指下跌 3.42%，日均成交环比-12.28%，两融余额环比-0.05%。 
- Markdown 原文第 477 行到第 477 行：两市交投有所回落。截至 8 月 28 日，两市日均成交额 19,892.00 亿元，环比-12.28%，日均换手率 1.98%，环比-29.80BP。2025 年两市周度日均成交额和换手率均值分别为
- Markdown 原文第 491 行到第 491 行：17225.05 亿元、1.98%，本周日均成交额高于 2025 年中枢、换手率略低于 2025 年中枢。 

补充假设/待确认：
- 经纪业务分项收入占比作为佣金收入敏感度的代理；佣金率变化、业务结构和市场份额差异会削弱该代理的精确性。
- 市场成交额由全部A股当日成交金额汇总，缺失股票剔除；20日均值不足时信号缺失。
- 未使用固定行业或固定公司清单，仅要求个股披露经纪业务分项和同报告期营业收入。
- 未上市、停牌或报告期分项缺失的股票保留缺失，不插值、不填充。

代码：BrokerageTurnoverRevenueSensitivity.py

