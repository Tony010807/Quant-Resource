# 因子提取结果

投资逻辑研究假设及配套 SQL、Python 代码。

代码已通过生成校验，实际计算和回测在后续阶段执行。

来源研报：6_399819_1788250191000_245285030468977654.md
状态：empty

跳过因子：FXExposureEarningsSensitivity；WindFieldsUnmapped: 无法在本次 Wind 表索引内取得与汇兑损益报告期匹配的日频汇率变动及累计汇率收益。AShareFinancialExpense 可提供汇兑损益，AShareIncome 可提供营业收入，AShareIssuingDatePredict 可提供财务数据可得日，但核心日频驱动变量 FX_DAILY_RETURN 与 FX_PERIOD_RETURN 缺失；若仅使用低频财务数据更新，或改用股价收益、行业收益、资金流等作为汇率替代，会改变原文“汇率变动→汇兑损益→归母净利润和净利率承压”的经济机制，并引入无法验证的代理误差。上一方案的日频汇率缺口未能在不虚构数据的情况下解决，故拒绝该候选。
跳过因子：GreenShippingTransitionExposure；ReviewBlocked: 停牌日收益未处理：DAILY_RETURN 定义要求停牌或缺失保留缺失，但代码未使用 s_dq_tradestatus 将停牌日收益置缺失，可能把停牌日 0 收益计入主题等权平均。需补充 s_dq_tradestatus 的停牌枚举映射；若无法确定映射则报 [MAPPING]。
本次没有成功提取到此研报的因子。

