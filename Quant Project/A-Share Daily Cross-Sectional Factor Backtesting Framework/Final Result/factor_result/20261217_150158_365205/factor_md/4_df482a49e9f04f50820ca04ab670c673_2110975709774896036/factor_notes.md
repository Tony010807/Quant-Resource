# 因子提取结果

投资逻辑研究假设及配套 SQL、Python 代码。

代码已通过生成校验，实际计算和回测在后续阶段执行。

来源研报：4_df482a49e9f04f50820ca04ab670c673_2110975709774896036.md
状态：partial

未完成阶段：generate_python；ValueError: {"stage": "code", "error": "代码硬编码了 2020-01-01 的日期过滤，因子定义未指定该起始日期，会丢弃 2020 年之前的所有有效数据，应移除该过滤或按因子定义输出全部可用日期。；财报和分部数据的可得日期计算错误：对 AShareIncome 应直接使用 actual_ann_dt，对 AShareIssuingDatePredict 应直接使用 s_stm_actual_issuingdate，对 AShareSalesSegment 应使用 opdate；当前用 max 合并 opdate 和 issuing_avail 会延迟数据可得时间，导致使用过时报告期或缺失。；代码通过 statement_type 包含“合并”或前缀“408001”来猜测合并报表口径，未提供编码映射，可能误删全部利润表记录；应使用明确的报表类型映射，或在不明确时避免无依据的编码猜测。", "evaluation": {"static_warnings": [], "attempts": 3, "review": {"errors": ["代码硬编码了 2020-01-01 的日期过滤，因子定义未指定该起始日期，会丢弃 2020 年之前的所有有效数据，应移除该过滤或按因子定义输出全部可用日期。", "财报和分部数据的可得日期计算错误：对 AShareIncome 应直接使用 actual_ann_dt，对 AShareIssuingDatePredict 应直接使用 s_stm_actual_issuingdate，对 AShareSalesSegment 应使用 opdate；当前用 max 合并 opdate 和 issuing_avail 会延迟数据可得时间，导致使用过时报告期或缺失。", "代码通过 statement_type 包含“合并”或前缀“408001”来猜测合并报表口径，未提供编码映射，可能误删全部利润表记录；应使用明确的报表类型映射，或在不明确时避免无依据的编码猜测。"], "warnings": [], "mapping": []}}}
未完成阶段：generate_python；ValueError: {"stage": "static", "error": "代码额外加入未在公式中定义的排名：LowValuationEarningsRevision"}
未完成阶段：generate_python；ValueError: {"stage": "code", "error": "Wind 的 s_dq_amount 为千元，而公式要求 AMOUNT 单位为元；当前直接用于 SAFE_DIVIDE 会使净买入/成交额比例放大1000倍，需先将成交额统一换算为元再参与5日滚动和与因子计算。", "evaluation": {"static_warnings": [], "attempts": 3, "review": {"errors": ["Wind 的 s_dq_amount 为千元，而公式要求 AMOUNT 单位为元；当前直接用于 SAFE_DIVIDE 会使净买入/成交额比例放大1000倍，需先将成交额统一换算为元再参与5日滚动和与因子计算。"], "warnings": ["HIST_PERCENTILE 使用 rolling.apply + Python 逐窗口循环，计算量随股票数和日期数线性放大且常数很高，建议改为向量化/批量分位计算以减少运行时间。"], "mapping": []}}}
未完成阶段：generate_python；ValueError: {"stage": "code", "error": "HIST_PERCENTILE 的 min_periods 实现错误：算子定义为 min_periods=min(n,252) 且不低于 60，本次 n=252，因此 min_periods 应为 252；当前代码使用 60，会在历史有效观测不足 252 个时提前产生因子值，需将滚动窗口的 min_periods 及函数内有效观测数门槛统一改为 252。", "evaluation": {"static_warnings": [], "attempts": 3, "review": {"errors": ["HIST_PERCENTILE 的 min_periods 实现错误：算子定义为 min_periods=min(n,252) 且不低于 60，本次 n=252，因此 min_periods 应为 252；当前代码使用 60，会在历史有效观测不足 252 个时提前产生因子值，需将滚动窗口的 min_periods 及函数内有效观测数门槛统一改为 252。"], "warnings": [], "mapping": []}}}
未完成阶段：generate_python；ValueError: {"stage": "code", "error": "代码在输出前强制筛选 date >= 2020-01-01，该日期限制不在因子定义中，会丢弃 2020 年以前所有有效股票日数据；应移除该限制，按输入数据和交易日历完整输出。", "evaluation": {"static_warnings": [], "attempts": 3, "review": {"errors": ["代码在输出前强制筛选 date >= 2020-01-01，该日期限制不在因子定义中，会丢弃 2020 年以前所有有效股票日数据；应移除该限制，按输入数据和交易日历完整输出。"], "warnings": [], "mapping": []}}}
未完成阶段：generate_python；ValueError: {"stage": "static", "error": "代码额外加入未在公式中定义的排名：ValuationCrowdingRisk"}
跳过因子：AnalystConsensusEPSRevision；ReviewBlocked: s_est_yeartype 的 TTM 识别依赖字符串包含 TTM/ROLL/滚动，未使用有依据的枚举映射，若实际为数值编码会无法识别 TTM 并导致因子缺失；应使用 Wind 字段的明确映射或仅基于 est_report_dt 选择当前财年口径。

## Wind 取数：CrowdedMomentumReversal
- SQL：CrowdedMomentumReversal.sql
- AShareEODPrices：s_info_windcode、trade_dt、s_dq_adjclose、s_dq_amount
- AShareEODDerivativeIndicator：s_info_windcode、trade_dt、s_dq_turn
- AShareCalendar：trade_days
## CrowdedMomentumReversal
来源研报：4_df482a49e9f04f50820ca04ab670c673_2110975709774896036.md
类型：逻辑构造
原文判断科技抱团瓦解和成交额下降使资金从高涨幅、高集中板块撤出并转向资源品和中小盘，前期涨幅较高和抱团集中领域跑输。个股差异来自60日前期涨幅和换手率一年分位：前期涨幅越高、拥挤度越高，预期相对收益越低。
公式：`-(RETURN_60D + HIST_PERCENTILE(TURNOVER_MA5, 252))`

公式输入变量：
- RETURN_60D：每只股票过去60个交易日复权收益率，小数，日频。
- TURNOVER_MA5：每只股票观察日5日均换手率，单位百分比，日频。

算子定义：
- HIST_PERCENTILE：对每只股票，在自身过去n个交易日（含当日）内计算当前值的百分位，返回0到1；min_periods=min(n,252)且不低于60，不足返回缺失；并列取平均秩；不跨股票分组。

研究对象：具备60日复权收益和换手率历史数据的A股股票
期间：日频输出；60个交易日复权收益；换手率5日均值，历史分位252日（min 60）。
比较口径：负的60日收益与换手率1年分位之和，横截面排序；分值越高表示前期涨幅和拥挤度越低。
定义指纹：32b779f5a1cde37ae5a669eab793f46393d9af8c2335abc68916394fbef52cc1

通过方案 1
- 将风格再平衡推广为个股前期涨幅、成交集中度和资金流敞口的差异，比较同一日不同拥挤度和风格敞口股票的表现。
- 保留条件：保留抱团瓦解、成交额下降和存量博弈的条件。
- 保留条件：保留资金再平衡到风格收益的传导。
- 解除限制：解除仅限A股市场层面和报告期限制。
- 解除限制：解除对具体资源品或科技板块名单的依赖，改为使用个股前期涨幅和拥挤度。

原文依据：
- Markdown 原文第 11 行到第 11 行：➢  市场表现复盘：过去一个月 A 股探底回升。行情本质是 7 月科技抱团瓦解后的“定价权转移”，资金从 AI 算力硬件转向资源品与中小盘再平衡，月末借英伟达财报重回科技修复。节奏上，各指数 7 月 30 日见底，8 月 18日迫近 4000 点后回落，经历两次急跌，月末企稳。日均成交额降至 2 万亿附近，呈存量博弈下的结构轮动。行业涨多跌少，有色、煤炭、石化、农业、化工领涨，核心驱动在于供给收缩、避险溢价与中报业绩共振；消费板块表现落后。科技板块先扩散均衡，月末受英伟达催化修复。 
- Markdown 原文第 554 行到第 554 行：过去一个月（2026/07/30-2026/08/28），A 股市场探底回升，上证指数上涨 3.23%，沪深 300 上涨 0.19%，科创 50下跌 0.99%，创业板上涨 1.35%，同时中证 500、中证 1000 分别上涨 4.9%和 8.6%。行情的本质是 7 月科技抱团瓦解后的一次“定价权转移”：资金从 AI 算力硬件单极抱团，转向“资源品+中小盘”再平衡，月末又借英伟达财报重启 AI 定价。 
- Markdown 原文第 603 行到第 603 行：节奏上，几乎所有宽基指数都在 7 月 30 日见到区间低点，在 8 月 18 日见到区间高点，距 4000 点整数关口一步之遥，随后经历 8 月 19 日、8 月 24 日两次急跌，月末在英伟达财报催化下企稳修复。日成交额基本维持 2-2.5 万亿左右，月末回落至 2 万亿元附近，较 6 月高点明显降温，属于典型的存量博弈下的结构轮动行情。 
- Markdown 原文第 1478 行到第 1478 行：前期表现：过去两个月市场由前期集中抱团转为更加均衡风格，整体跑输万得全 A 指数主要集中前期涨幅较高的领域，如半导体、通信设备、光伏设备、风电设备、自动化设备、能源金属等。高资源品和部分低估值行业明显跑赢大盘，如煤炭、养殖业、化学制药、保险、工业金属、石油石化、造纸等。 

补充假设/待确认：
- 收益按复权价计算。
- 历史不足min_periods时保留缺失。
- 换手率分位含当日，并列取平均秩。

代码：CrowdedMomentumReversal.py

