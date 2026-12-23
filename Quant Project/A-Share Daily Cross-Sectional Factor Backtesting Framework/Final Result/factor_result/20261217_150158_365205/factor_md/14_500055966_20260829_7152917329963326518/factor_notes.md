# 因子提取结果

投资逻辑研究假设及配套 SQL、Python 代码。

代码已通过生成校验，实际计算和回测在后续阶段执行。

来源研报：14_500055966_20260829_7152917329963326518.md
状态：failed

未完成阶段：generate_python；ValueError: {"stage": "code", "error": "AShareIncome 未按 statement_type 口径过滤，同一证券同一 report_period、同一公告日通常同时存在合并报表与母公司报表，后续 drop_duplicates(['instrument','report_period','avail_date']) 会任意保留其中一条，使营业成本/营业收入混用甚至错取，TTM 数值失真；应先依实际数据把 statement_type 限定为单一一致口径（如合并报表）再做报告期去重与 TTM 累计。；构造上游等权日收益时未剔除停牌样本：代码虽在 required_columns 中要求 s_dq_tradestatus，但从未使用，停牌日 s_dq_pctchange 常为 0 而非缺失，会被当作有效收益计入均值使基准向 0 偏；应依据该字段实际编码在计算 UPSTREAM_COST_RETURN 时剔除停牌样本（仅影响基准，不改变目标股票输出范围）。；未按“统一为小数”处理 s_dq_pctchange 单位：Wind 日行情该字段一般为百分比（百分点），代码直接使用未除以 100，导致 upstream 收益、DELTA 及因子绝对值整体放大约 100 倍；应按口径转换为小数后再参与计算。；上游行业仅按精确名称选取且用“化学原料”“化学纤维”替代定义列举的“化工”“化纤”，既可能遗漏其它化工子行业使共同成本冲击代理变窄，也可能因字典实际 industryname 与硬编码名称不一致导致上游股票集为空、因子全空；应结合 AShareIndustriesCode 的实际层级与名称（含 levelnum、used 有效标记）核对并覆盖定义所指的化工类行业。", "evaluation": {"static_warnings": [], "attempts": 3, "review": {"errors": ["AShareIncome 未按 statement_type 口径过滤，同一证券同一 report_period、同一公告日通常同时存在合并报表与母公司报表，后续 drop_duplicates(['instrument','report_period','avail_date']) 会任意保留其中一条，使营业成本/营业收入混用甚至错取，TTM 数值失真；应先依实际数据把 statement_type 限定为单一一致口径（如合并报表）再做报告期去重与 TTM 累计。", "构造上游等权日收益时未剔除停牌样本：代码虽在 required_columns 中要求 s_dq_tradestatus，但从未使用，停牌日 s_dq_pctchange 常为 0 而非缺失，会被当作有效收益计入均值使基准向 0 偏；应依据该字段实际编码在计算 UPSTREAM_COST_RETURN 时剔除停牌样本（仅影响基准，不改变目标股票输出范围）。", "未按“统一为小数”处理 s_dq_pctchange 单位：Wind 日行情该字段一般为百分比（百分点），代码直接使用未除以 100，导致 upstream 收益、DELTA 及因子绝对值整体放大约 100 倍；应按口径转换为小数后再参与计算。", "上游行业仅按精确名称选取且用“化学原料”“化学纤维”替代定义列举的“化工”“化纤”，既可能遗漏其它化工子行业使共同成本冲击代理变窄，也可能因字典实际 industryname 与硬编码名称不一致导致上游股票集为空、因子全空；应结合 AShareIndustriesCode 的实际层级与名称（含 levelnum、used 有效标记）核对并覆盖定义所指的化工类行业。"], "warnings": [], "mapping": []}}}
跳过因子：OverseasCapacityScarcity；WindFieldsUnmapped: 该候选的核心必要条件为海外生产基地产能占比/总产能，以及日频贸易政策或关税冲击。给定 Wind 能力摘要中没有海外产能、总产能、海外产能国家分布或产能利用率的结构化字段；AShareSalesSegment 仅能提供主营业务或地区收入构成，不能等同海外产能，且海外收入可能来自出口而非海外生产，符号可能与“海外产能规避关税、承接订单集中”的机制相反。给定能力中亦无可映射的日频贸易政策/关税新闻指数；若用海外收入占比与日频行情收益价差构造市场隐含贸易紧张代理，会改变原文机制并依赖未证实的代理，属于为凑日频而改造逻辑。前次方案的 TRADE_TENSION_INDEX、OVERSEAS_CAPACITY、TOTAL_CAPACITY 均不可映射，且无合理替代物理实现，故拒绝。
跳过因子：TariffClarityUSExposure；WindFieldsUnmapped: 上一轮已暴露的缺口无法在给定 Wind 能力内可靠修复：日频关税政策不确定性指数没有可证明可得的字段；美国分部收入即使来自主营业务构成，也缺少可与观察日对齐的实际公告时间戳，无法按信息可得时点使用。若改用日频行情、资金流或分析师预测作为关税明朗化或下游订单恢复的代理，将偏离原文“关税政策明朗化→品牌客户减少观望、下单和出货节奏恢复→代工订单与营收改善”的机制，且无法从个股美国收入敞口形成有依据的截面暴露。因此如实拒绝，不重复上一轮失败定义，也不以无关日频变量强凑因子。
跳过因子：FreightInventoryRisk；ReviewBlocked: 代码硬编码 statement_type 为 "408001000" 并假定为合并报表口径，但因子定义未指定报表类型，该映射缺乏依据；应使用有依据的报表类型映射或不过滤报表类型。
本次没有成功提取到此研报的因子。

