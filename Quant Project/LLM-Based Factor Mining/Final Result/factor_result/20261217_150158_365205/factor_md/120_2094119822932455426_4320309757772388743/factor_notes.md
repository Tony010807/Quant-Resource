# 因子提取结果

投资逻辑研究假设及配套 SQL、Python 代码。

代码已通过生成校验，实际计算和回测在后续阶段执行。

来源研报：120_2094119822932455426_4320309757772388743.md
状态：failed

未完成阶段：generate_python；ValueError: {"stage": "static", "error": "代码额外加入未在公式中定义的排名：ProductCycleValuationRevision"}
跳过因子：EquityPlacementDilutionGrowthUse；ReviewBlocked: HIGH_GROWTH_USE_SCORE 依赖对 SEO_FELLOW_OBJECTIVE_CODE 值做中文关键词文本匹配。若该 Wind 字段实际是数字分类枚举（字段名为“代码”，通常为编码而非文本描述），该映射会对所有事件返回缺失，导致整个因子为空。应依据 Wind 增发目的编码→类别（AI/研发/基础设施/新业务/技术升级→1；产能扩张/一般收购→0.5；补流/偿债→0）的实际定义做确定性映射。
本次没有成功提取到此研报的因子。

