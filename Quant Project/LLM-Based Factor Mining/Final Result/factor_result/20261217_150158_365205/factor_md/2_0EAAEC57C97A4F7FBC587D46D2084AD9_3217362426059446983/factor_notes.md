# 因子提取结果

投资逻辑研究假设及配套 SQL、Python 代码。

代码已通过生成校验，实际计算和回测在后续阶段执行。

来源研报：2_0EAAEC57C97A4F7FBC587D46D2084AD9_3217362426059446983.md
状态：empty

跳过因子：ExportDemandExposure；ReviewBlocked: 缺少出口导向行业映射，代码将 EXPORT_BASKET_RETURN 全部置为缺失，最终因子全缺失；需提供/使用 Wind 行业到出口导向行业的映射，或按定义可实现的代理构建等权组合，不能直接输出全缺失。；缺少 statement_type 到合并报表的映射，当前将同一证券同一报告期存在多个 statement_type 的记录全部剔除，导致总营业收入大量缺失；需使用正确的合并报表类型或明确规则。
跳过因子：InfrastructurePolicyDemandExposure；ReviewBlocked: AShareIncome 的 statement_type 未做任何筛选，可能混入母公司报表等非合并口径记录，导致 TOTAL_REVENUE 口径错误。需按合并报表口径筛选或明确该枚举映射后再取总营收。
跳过因子：UpstreamCommodityCostExposure；ReviewBlocked: 上游资源品行业对应的 wind_ind_code 集合缺失，无法构建等权组合日收益。需补充上游行业代码范围或明确映射依据，不能因缺少该映射就放弃整个因子。
本次没有成功提取到此研报的因子。

