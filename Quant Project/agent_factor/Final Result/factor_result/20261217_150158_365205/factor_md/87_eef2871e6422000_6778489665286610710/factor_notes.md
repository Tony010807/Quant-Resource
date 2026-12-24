# 因子提取结果

投资逻辑研究假设及配套 SQL、Python 代码。

代码已通过生成校验，实际计算和回测在后续阶段执行。

来源研报：87_eef2871e6422000_6778489665286610710.md
状态：failed

未完成阶段：generate_python；ValueError: {"stage": "code", "error": "statement_type 用文本\"合并\"过滤合并报表口径，若该字段实际为编码（如 408001000 等）而非文本，则所有记录会被误删，导致 ratio 全为缺失、因子全为 NaN；应核实 statement_type 实际格式并用正确的合并口径过滤，若无法确定映射应报 [MAPPING]。；事件识别 event_mask = content_hit & (category_hit | subsidiary_hit) 未强制要求\"子公司\"线索，content 含\"增资\"且 category 含\"股权\"即计为事件，会把母公司层面增资/股权事件误计为子公司事件，导致事件计数偏高；应要求子公司限定或使用能区分子公司的事件类别。；输出硬编码从 2020-01-01 起，与\"按每日有效数据确定计算对象\"不符，会丢弃更早的有效交易日；应核实任务是否要求该起始日，否则按数据实际有效日期输出。", "evaluation": {"static_warnings": [], "attempts": 3, "review": {"errors": ["statement_type 用文本\"合并\"过滤合并报表口径，若该字段实际为编码（如 408001000 等）而非文本，则所有记录会被误删，导致 ratio 全为缺失、因子全为 NaN；应核实 statement_type 实际格式并用正确的合并口径过滤，若无法确定映射应报 [MAPPING]。", "事件识别 event_mask = content_hit & (category_hit | subsidiary_hit) 未强制要求\"子公司\"线索，content 含\"增资\"且 category 含\"股权\"即计为事件，会把母公司层面增资/股权事件误计为子公司事件，导致事件计数偏高；应要求子公司限定或使用能区分子公司的事件类别。", "输出硬编码从 2020-01-01 起，与\"按每日有效数据确定计算对象\"不符，会丢弃更早的有效交易日；应核实任务是否要求该起始日，否则按数据实际有效日期输出。"], "warnings": [], "mapping": []}}}
跳过因子：NuclearApprovalOrderIntensity；ReviewBlocked: AShareIncome 未按 statement_type 固定合并报表口径，可能混用合并/母公司报表或把多版本判为冲突；需明确并筛选合并报表类型。
本次没有成功提取到此研报的因子。

