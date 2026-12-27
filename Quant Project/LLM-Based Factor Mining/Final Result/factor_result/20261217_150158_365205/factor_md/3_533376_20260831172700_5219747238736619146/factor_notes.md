# 因子提取结果

投资逻辑研究假设及配套 SQL、Python 代码。

代码已通过生成校验，实际计算和回测在后续阶段执行。

来源研报：3_533376_20260831172700_5219747238736619146.md
状态：failed

未完成阶段：generate_python；ValueError: {"stage": "code", "error": "对齐日期用错。因子定义要求按“预测更新日期”（est_dt，raw_input_tables 的 date_filter_column）对齐观察日可得的一致预期值，但实现以 opdate 作为 merge_asof 的可获得日期，并在 opdate 缺失时直接 dropna 丢弃记录，导致可得时点整体偏移、且可能误删 est_dt 有效而 opdate 缺失的记录。应以 est_dt 作为一致预期的生效/对齐日期（opdate 仅用于防未来数据校验），保证每个交易日取到的是“截至该日 est_dt 可得的最新预测”。；无依据地把输出硬性限制为 2020-01-01 起。因子定义未规定起始日期，此截断会丢弃 2020 年之前有效的日频因子值，应按每个交易日有效数据自然输出，删除该人为日期过滤（除非数据口径确有该起始约束）。", "evaluation": {"static_warnings": ["L61 F841 Local variable `trade_dates` is assigned to but never used"], "attempts": 3, "review": {"errors": ["对齐日期用错。因子定义要求按“预测更新日期”（est_dt，raw_input_tables 的 date_filter_column）对齐观察日可得的一致预期值，但实现以 opdate 作为 merge_asof 的可获得日期，并在 opdate 缺失时直接 dropna 丢弃记录，导致可得时点整体偏移、且可能误删 est_dt 有效而 opdate 缺失的记录。应以 est_dt 作为一致预期的生效/对齐日期（opdate 仅用于防未来数据校验），保证每个交易日取到的是“截至该日 est_dt 可得的最新预测”。", "无依据地把输出硬性限制为 2020-01-01 起。因子定义未规定起始日期，此截断会丢弃 2020 年之前有效的日频因子值，应按每个交易日有效数据自然输出，删除该人为日期过滤（除非数据口径确有该起始约束）。"], "warnings": ["events 事件表被重复构建两次（先构造后丢弃再重建）、trade_dates 变量声明后未使用。应删除重复的构造逻辑与未使用变量，仅保留一次按 est_dt 选版的实现，减少不必要的排序与去重开销。"], "mapping": []}}}
未完成阶段：generate_python；ValueError: {"stage": "code", "error": "事件公告日通过 merge_asof(direction=\"backward\") 映射到“之前最近交易日”，会把非交易日公告提前计入前一交易日，造成未来数据泄漏；应改为映射到公告日当日或之后最近交易日（forward），确保公告在可得时点之后才进入滚动和。；代码额外限定仅输出 2020-01-01 之后的日期，因子定义未包含该起始日期限制，会丢弃更早的有效日频结果；应移除该任意日期截断，或严格按因子定义指定输出区间。", "evaluation": {"static_warnings": [], "attempts": 3, "review": {"errors": ["事件公告日通过 merge_asof(direction=\"backward\") 映射到“之前最近交易日”，会把非交易日公告提前计入前一交易日，造成未来数据泄漏；应改为映射到公告日当日或之后最近交易日（forward），确保公告在可得时点之后才进入滚动和。", "代码额外限定仅输出 2020-01-01 之后的日期，因子定义未包含该起始日期限制，会丢弃更早的有效日频结果；应移除该任意日期截断，或严格按因子定义指定输出区间。"], "warnings": [], "mapping": []}}}
跳过因子：TaxIncentiveLossImpact；ReviewBlocked: AShareIncome 的 statement_type 缺少必要枚举映射，当前用字符串排序任意保留一条记录，可能混入母公司报表、调整报表等非目标口径；需按合并报表等定义明确筛选，若无法确定映射应报 [MAPPING]。
本次没有成功提取到此研报的因子。

