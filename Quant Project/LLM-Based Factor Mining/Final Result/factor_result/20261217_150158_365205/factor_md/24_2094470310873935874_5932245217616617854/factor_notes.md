# 因子提取结果

投资逻辑研究假设及配套 SQL、Python 代码。

代码已通过生成校验，实际计算和回测在后续阶段执行。

来源研报：24_2094470310873935874_5932245217616617854.md
状态：failed

未完成阶段：generate_python；ValueError: {"stage": "code", "error": "代码按数据完整性和记录数任意选择 statement_type，未按定义统一报表口径，可能混用合并报表与母公司报表，导致财务收入敞口不可比；应使用定义指定的报表类型，若无法确定应报 [MAPPING] 而非启发式选择。", "evaluation": {"static_warnings": [], "attempts": 3, "review": {"errors": ["代码按数据完整性和记录数任意选择 statement_type，未按定义统一报表口径，可能混用合并报表与母公司报表，导致财务收入敞口不可比；应使用定义指定的报表类型，若无法确定应报 [MAPPING] 而非启发式选择。"], "warnings": [], "mapping": []}}}
未完成阶段：generate_python；ValueError: {"stage": "static", "error": "第 171 行 merge_asof 右表需要按 'avail_date' 全局升序。请在参数中显式使用 .sort_values('avail_date', kind='stable')，证券、报告期等分组列不能排在时间键之前。"}
跳过因子：BrokerStarMarketInvestmentExposure；ReviewBlocked: AShareBalanceSheet 的 statement_type 存在多个枚举值时直接报错，缺少合并报表枚举映射；需明确并应用合并报表口径，否则无法生成因子。
跳过因子：QualityAdjustedDividendYield；ReviewBlocked: 资产负债表未按 Wind 映射确定 statement_type 的合并/母公司口径，代码按覆盖数任意选择并删除缺失 statement_type 的记录，可能取错总负债/总资产口径或误删有效记录；应使用定义指定的报表类型，无法确定则报映射缺失。
本次没有成功提取到此研报的因子。

