# 因子提取结果

投资逻辑研究假设及配套 SQL、Python 代码。

代码已通过生成校验，实际计算和回测在后续阶段执行。

来源研报：16_4545284887_001_572148235813323157.md
状态：failed

未完成阶段：generate_python；ValueError: {"stage": "code", "error": "TCM成本汇总首次合并 tcm_generic 后列名仍为 cost_sum/present，并未生成 cost_sum_generic/present_generic，后续引用这两个列会触发 KeyError，导致因子无法计算；应在首次合并后统一将 generic 汇总列重命名为 _generic 后缀，或在后续选择时使用无后缀的 generic 列。", "evaluation": {"static_warnings": [], "attempts": 3, "review": {"errors": ["TCM成本汇总首次合并 tcm_generic 后列名仍为 cost_sum/present，并未生成 cost_sum_generic/present_generic，后续引用这两个列会触发 KeyError，导致因子无法计算；应在首次合并后统一将 generic 汇总列重命名为 _generic 后缀，或在后续选择时使用无后缀的 generic 列。"], "warnings": [], "mapping": []}}}
跳过因子：RespiratoryDemandExposure；WindFieldsUnmapped: 无法在不改变原文机制的前提下构造日频可计算信号：Wind 能力清单中没有每日呼吸道疾病活动度、流感样病例监测或呼吸相关搜索指数等日频需求冲击代理；个股呼吸类/呼吸系统中成药产品收入占营业收入比例及公告日也没有明确可得字段，AShareSalesSegment 仅提供主营业务分部且缺少可识别的呼吸类产品口径和公告时点。若改用股价动量、资金流或行业分类等日频变量，将不再是原文的发病率变化→终端需求→呼吸线收入机制，且无法形成有经济依据的个股呼吸需求敞口。因此 RespiratoryDemandExposure 候选拒绝，不重复上一方案。
本次没有成功提取到此研报的因子。

