# 因子提取结果

投资逻辑研究假设及配套 SQL、Python 代码。

代码已通过生成校验，实际计算和回测在后续阶段执行。

来源研报：16_4544647675_001_963054318912857910.md
状态：empty

跳过因子：FXLossExposure；WindFieldsUnmapped: candidate_0007的核心机制要求每日汇率变动与个股外币敞口相乘，形成同日可比的汇兑损失冲击。提供的Wind能力清单中没有USD/CNY或其他汇率日行情字段；AShareEODPrices仅为A股日行情，AShareEODDerivativeIndicator为估值指标，均不能提供汇率日变动。AShareFinancialExpense中的汇兑损益为报告期低频数据，单独使用只在公告日更新，不满足日频驱动要求；AShareSalesSegment虽可提供分部收入，但缺少公告日期和明确的海外分类，即使以AShareIncome公告日对齐，仍无法得到每日汇率冲击。用个股日收益、市场资金流或行业相对收益替代汇率变动会改变原文机制，并引入循环或无关变量。因此无法在保留经济机制、日频驱动和截面差异的前提下构造FXLossExposure，拒绝该候选。
本次没有成功提取到此研报的因子。

