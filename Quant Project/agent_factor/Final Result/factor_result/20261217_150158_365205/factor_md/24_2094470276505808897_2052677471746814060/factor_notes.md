# 因子提取结果

投资逻辑研究假设及配套 SQL、Python 代码。

代码已通过生成校验，实际计算和回测在后续阶段执行。

来源研报：24_2094470276505808897_2052677471746814060.md
状态：partial

未完成阶段：generate_python；ValueError: {"stage": "code", "error": "代码对 AShareCapitalization.is_valid 假设 0 为无效并据此过滤，但未提供该字段的枚举映射，属于猜测编码含义，可能误删有效股本记录；应移除该过滤或明确映射依据，否则报 [MAPPING]。", "evaluation": {"static_warnings": [], "attempts": 3, "review": {"errors": ["代码对 AShareCapitalization.is_valid 假设 0 为无效并据此过滤，但未提供该字段的枚举映射，属于猜测编码含义，可能误删有效股本记录；应移除该过滤或明确映射依据，否则报 [MAPPING]。"], "warnings": [], "mapping": []}}}
未完成阶段：generate_python；ValueError: {"stage": "code", "error": "对 statement_type 硬编码过滤为 \"408001000\"（推断为合并报表口径）并同时作用于 AShareTTMAndMRQ 与 AShareIncome，但数据口径并未给出该枚举值的含义依据，属猜测编码含义。若两表报表类型编码与此不一致，会误删全部记录使因子恒为缺失。应按可核实的报表口径一致筛选（或不在未证实前提下用硬编码枚举剔除记录）。；物业管理分部收入仅用中文自由文本关键词（物业管理|物业服务|物管）匹配 s_segment_item，未与定义要求的“主营业务分类”口径保持一致，且完全忽略了同表的分类字段 s_segment_itemcode；这会漏掉以其他命名披露的物管分部或误配相近分部，使物管收入占比（PROPERTY_MANAGEMENT_REVENUE / TOTAL_OPERATING_REVENUE）的个股截面差异偏离定义。应保证物管分部识别口径稳定且与主营业务分类一致，避免因命名差异漏配/错配。", "evaluation": {"static_warnings": [], "attempts": 3, "review": {"errors": ["对 statement_type 硬编码过滤为 \"408001000\"（推断为合并报表口径）并同时作用于 AShareTTMAndMRQ 与 AShareIncome，但数据口径并未给出该枚举值的含义依据，属猜测编码含义。若两表报表类型编码与此不一致，会误删全部记录使因子恒为缺失。应按可核实的报表口径一致筛选（或不在未证实前提下用硬编码枚举剔除记录）。", "物业管理分部收入仅用中文自由文本关键词（物业管理|物业服务|物管）匹配 s_segment_item，未与定义要求的“主营业务分类”口径保持一致，且完全忽略了同表的分类字段 s_segment_itemcode；这会漏掉以其他命名披露的物管分部或误配相近分部，使物管收入占比（PROPERTY_MANAGEMENT_REVENUE / TOTAL_OPERATING_REVENUE）的个股截面差异偏离定义。应保证物管分部识别口径稳定且与主营业务分类一致，避免因命名差异漏配/错配。"], "warnings": [], "mapping": []}}}

## Wind 取数：CommercialRentalDividendQuality
- SQL：CommercialRentalDividendQuality.sql
- AShareEODPrices：s_info_windcode、trade_dt、s_dq_close
- AShareDividend：s_info_windcode、report_period、ann_dt、ex_dt、cash_dvd_per_sh_pre_tax、s_div_progress、is_changed
- AShareCashFlow：s_info_windcode、report_period、statement_type、actual_ann_dt、opdate、net_cash_flows_oper_act
- AShareIncome：s_info_windcode、report_period、statement_type、actual_ann_dt、opdate、net_profit_excl_min_int_inc、tot_oper_rev
- AShareSalesSegment：s_info_windcode、report_period、s_segment_item、s_segment_itemcode、s_segment_sales
- AShareCalendar：trade_days
## CommercialRentalDividendQuality
来源研报：24_2094470276505808897_2052677471746814060.md
类型：逻辑构造
The report argues that commercial property landlords with strong commercial operation and stable rental cash flow have more robust operating cash flow and therefore stronger dividend sustainability, making them attractive in a high-dividend allocation. For each stock, commercial property rental/leasing segment revenue divided by total operating revenue measures its exposure to rental-type cash flow; annual operating cash flow divided by annual net profit attributable to parent measures how well accounting profit is backed by cash generation; announced cash dividend per share divided by daily close price measures the observable dividend yield. Multiplying these three terms ranks stocks jointly by rental exposure, cash-flow support for dividends and dividend yield. Cross-sectional differences come from each stock's own rental revenue share, cash conversion, dividend per share and daily price, not from a common market or industry signal.
公式：`(DIVIDEND_PER_SHARE / CLOSE_PRICE) * (OPERATING_CASH_FLOW / NET_PROFIT) * (COMMERCIAL_RENTAL_REVENUE / TOTAL_OPERATING_REVENUE)`

公式输入变量：
- DIVIDEND_PER_SHARE：Cash dividend per share pre-tax in CNY per share for the most recent completed fiscal year, latest announced regular cash dividend available as of the observation date; missing if no announced cash dividend or if announcement date is after the observation date.
- CLOSE_PRICE：Observation-date closing price in CNY per share, daily frequency, adjusted to the same share basis as DIVIDEND_PER_SHARE; missing if no valid trading price.
- OPERATING_CASH_FLOW：Net cash flow from operating activities in CNY from the latest consolidated annual report available as of the observation date; missing if unavailable.
- NET_PROFIT：Net profit attributable to parent in CNY from the same latest consolidated annual report as OPERATING_CASH_FLOW; used only when positive, otherwise missing.
- COMMERCIAL_RENTAL_REVENUE：Sum of sales revenue in CNY of main-business segment items classified as commercial property rental or leasing for the latest annual report period available as of the observation date; missing if no such segment revenue is reported.
- TOTAL_OPERATING_REVENUE：Total operating revenue in CNY for the same annual report period as COMMERCIAL_RENTAL_REVENUE, latest reported consolidated version available as of the observation date; missing if non-positive.

研究对象：A-share stocks with positive reported annual commercial property rental or leasing segment revenue, positive annual net profit attributable to parent, positive annual total operating revenue, a valid announced cash dividend per share, and a valid observation-date close price.
期间：Daily output from 2020-01-01 onward where data are available; operating cash flow, net profit, segment revenue and total operating revenue use the latest consolidated annual report whose announcement date is on or before the observation date; dividend uses the latest announced regular cash dividend for the most recent completed fiscal year available as of the observation date; no forward fill beyond the latest actually available annual report or dividend; missing when any required report, segment, dividend or price is unavailable.
比较口径：Cross-sectional level of cash-flow-supported commercial rental dividend yield. Higher product means higher dividend yield combined with stronger cash conversion and greater commercial rental revenue exposure; no external market or industry benchmark is subtracted.
定义指纹：5876ef4a5eab8a9489a3b87176fac525b867050f88f2ac8e406dff0e0cde4d66

通过方案 2
- 将高股息商业地产龙头逻辑推广到具备租金型现金流和分红数据的上市商业地产公司，以股息率日更、运营和现金流指标低频过滤形成截面比较。
- 保留条件：保留商业地产租金型现金流和高股息配置机制
- 保留条件：保留现金流稳健、派息可持续的必要条件
- 解除限制：解除仅限太古地产、恒隆地产的限制
- 解除限制：解除仅限香港市场的限制
- 调整：Plan 2 replaces the failed previous physical path through AShareTTMHistory, which could not pass Oracle precheck (ORA-00942), with latest consolidated annual operating cash flow from AShareCashFlow and latest consolidated annual net profit and total operating revenue from AShareIncome. The commercial rental revenue share still uses AShareSalesSegment, and dividend yield still uses AShareDividend and AShareEODPrices. This preserves the original economic mechanism—rental exposure, cash conversion and dividend yield—while changing the physical implementation to available annual-report tables and avoiding the unavailable TTM table.

原文依据：
- Markdown 原文第 67 行到第 67 行：⚫  关注港资开发商的β机会和红利配置价值：中国香港楼市率先止跌回稳，建议关注 1）商业运营能力突出、现金流稳健的高股息商业地产龙头太古地产、恒隆地产；2）推货积极、销售表现强劲的香港开发龙头新鸿基地产、恒基地产、嘉里建设。 

补充假设/待确认：
- Commercial property rental/leasing segment revenue from AShareSalesSegment is a feasible proxy for rental-type cash-flow exposure; occupancy and tenant sales data are not assumed available in Wind A-share tables.
- Annual report values are used instead of a TTM source because the previous TTM physical path failed Oracle precheck; the latest consolidated annual report available at the observation date is used to avoid look-ahead.
- If net profit attributable to parent or total operating revenue is non-positive, the ratio is treated as missing rather than assigned an artificial value.
- Dividend per share and close price must be on the same share basis; if share-capital changes prevent that alignment, the observation is treated as missing.
- The product form is a research convention for ranking the joint condition of high dividend yield, cash-flow support and commercial rental exposure; no fitted weights or backtest-based parameters are used.
- Segment classification must identify rental or leasing main-business items from reported segment data; company names, fixed security codes, industry membership and case values are not used as filters or constants.
- Operating cash flow may be negative; the cash-conversion ratio then lowers the signal, while missing operating cash flow makes the factor missing.
- Report period, announcement date and statement type are used only for availability alignment upstream; they are not additional economic signals.

代码：CommercialRentalDividendQuality.py

