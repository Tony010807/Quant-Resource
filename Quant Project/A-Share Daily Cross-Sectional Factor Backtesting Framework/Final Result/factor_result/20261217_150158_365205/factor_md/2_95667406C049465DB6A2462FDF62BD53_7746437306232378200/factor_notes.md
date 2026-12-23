# 因子提取结果

投资逻辑研究假设及配套 SQL、Python 代码。

代码已通过生成校验，实际计算和回测在后续阶段执行。

来源研报：2_95667406C049465DB6A2462FDF62BD53_7746437306232378200.md
状态：empty

跳过因子：ShareholderCashReturnYield；WindFieldsUnmapped: Wind 字典无法匹配：BUYBACK_AMOUNT：AShareMajorEvent 当前候选字段仅有事件类型、事件内容、发生日期、披露日期、失效日期等，缺少结构化“已实施回购增量金额（人民币元）”字段，无法区分计划金额与已实施金额，也无法按回购用途筛选注销式或股东回报型回购；AShareCompanyfilings 仅有公告标题和摘要文本，按定义不得解析文本替代结构化金额。；因 BUYBACK_AMOUNT 是公式分子中的必要分量，rolling_sum(BUYBACK_AMOUNT, 252) 无法按定义重建，故 mapping 返回空数组；CASH_DIVIDEND_AMOUNT 可由 AShareDividend 的每股派息结合 AShareCapitalization 的总股本换算，TOTAL_MARKET_CAP 可由 AShareEODDerivativeIndicator 的总市值提供，但不足以补齐缺失的回购分量。
本次没有成功提取到此研报的因子。

