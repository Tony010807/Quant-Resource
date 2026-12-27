# 因子提取结果

投资逻辑研究假设及配套 SQL、Python 代码。

代码已通过生成校验，实际计算和回测在后续阶段执行。

来源研报：107_2094252800674398209_2296584383661301238.md
状态：failed

未完成阶段：generate_python；ValueError: {"stage": "code", "error": "ROE_TTM 聚合时要求同一报告期的所有 statement_type 完全一致，否则置缺失；AShareTTMAndMRQ 通常包含多个报表类型，这会导致大量有效 ROE 被误删。应按 Wind 的 statement_type 映射选取正确报表类型（如合并报表）后再计算，不能因多个类型不同而丢弃。；ROE_TTM 与公告日对齐存在未来数据风险：代码对每个报告期取最早 ann_dt，但 TTM 表若包含后续更正/重述版本，会把修订后的 ROE 提前到首次公告日使用；同时同一报告期存在多个不同值时直接置缺失，也会误删首次公告的有效值。应按公告日实际可得版本匹配 ROE 值，保留首次可用版本并避免使用修订值回填。", "evaluation": {"static_warnings": [], "attempts": 3, "review": {"errors": ["ROE_TTM 聚合时要求同一报告期的所有 statement_type 完全一致，否则置缺失；AShareTTMAndMRQ 通常包含多个报表类型，这会导致大量有效 ROE 被误删。应按 Wind 的 statement_type 映射选取正确报表类型（如合并报表）后再计算，不能因多个类型不同而丢弃。", "ROE_TTM 与公告日对齐存在未来数据风险：代码对每个报告期取最早 ann_dt，但 TTM 表若包含后续更正/重述版本，会把修订后的 ROE 提前到首次公告日使用；同时同一报告期存在多个不同值时直接置缺失，也会误删首次公告的有效值。应按公告日实际可得版本匹配 ROE 值，保留首次可用版本并避免使用修订值回填。"], "warnings": [], "mapping": []}}}
跳过因子：PerpetualBondRepurchaseInterestRelief；ReviewBlocked: AShareBalanceSheet/AShareCashFlow 的 statement_type 和 AShareFinancialExpense 的 statement_typecode 未被使用且去重分组未包含报表类型，无法保证取到合并报表口径；需明确报表类型映射并据此筛选/分组，否则同一报告期多口径记录会被混用或置空。
本次没有成功提取到此研报的因子。

