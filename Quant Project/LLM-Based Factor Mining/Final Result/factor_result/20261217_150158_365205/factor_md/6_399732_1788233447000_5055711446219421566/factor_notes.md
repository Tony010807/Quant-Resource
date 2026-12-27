# 因子提取结果

投资逻辑研究假设及配套 SQL、Python 代码。

代码已通过生成校验，实际计算和回测在后续阶段执行。

来源研报：6_399732_1788233447000_5055711446219421566.md
状态：empty

跳过因子：FXExposureEarningsSensitivity；WindFieldsUnmapped: 无法在不改变经济机制的前提下重构 FXExposureEarningsSensitivity。Wind 索引中没有 USDCNY 或其他汇率日频行情表，无法取得每日汇率变动及 20 个 A 股交易日历史；AShareFinancialExpense 仅提供低频汇兑损益/财务费用，AShareSalesSegment 与 AShareIncome 仅提供低频境外收入和归母净利润，均不能形成原文机制所需的日频汇率冲击。若改用 A 股日行情、资金流或技术指标替代汇率，会改变“汇率变动→汇兑损益→财务费用率→净利率”的核心传导，属于无关变量替换。因此如实拒绝，不重复 plan 1 的失败路径。
本次没有成功提取到此研报的因子。

