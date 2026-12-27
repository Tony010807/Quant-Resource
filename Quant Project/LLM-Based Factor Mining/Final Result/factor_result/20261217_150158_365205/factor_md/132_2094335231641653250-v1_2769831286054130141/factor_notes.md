# 因子提取结果

投资逻辑研究假设及配套 SQL、Python 代码。

代码已通过生成校验，实际计算和回测在后续阶段执行。

来源研报：132_2094335231641653250-v1_2769831286054130141.md
状态：failed

未完成阶段：generate_python；ValueError: {"stage": "static", "error": "代码额外加入未在公式中定义的排名：IndustrialCommodityPriceRepairExposure"}
未完成阶段：generate_python；ValueError: {"stage": "code", "error": "将 AShareSalesSegment 的 report_period 和 AShareIssuingDatePredict 的 avail_date 都过滤为 >= 2020-01-01，会剔除 2019 年报/三季报等公告可得日在 2020 年之前、但在 2020 年初仍是“观察日最新可得”的主营业务构成数据，导致 2020 年初（首个 2020 报告期公告前）大量股票 CONSTRUCTION_CHAIN_REVENUE_SHARE 被错误置为缺失、因子缺失；应保留历史报告并按公告可得日 asof 对齐取观察日最新可得报告期，仅把输出日期限定在 2020 之后，而非过滤报告期/公告日。；通过 s_segment_itemcode 的重复/唯一模式推断“分部维度”（by_code_dimension）并在重复时仅保留单一 itemcode 口径，属于猜测编码含义；若该字段实际是明细项目编码而非维度标识，会错误合并总收入或漏计建筑链收入，扭曲 CONSTRUCTION_CHAIN_REVENUE_SHARE 的分子与分母。应依据真实分部维度/口径结构确定聚合口径，避免以 itemcode 重复模式作为维度判据。", "evaluation": {"static_warnings": [], "attempts": 3, "review": {"errors": ["将 AShareSalesSegment 的 report_period 和 AShareIssuingDatePredict 的 avail_date 都过滤为 >= 2020-01-01，会剔除 2019 年报/三季报等公告可得日在 2020 年之前、但在 2020 年初仍是“观察日最新可得”的主营业务构成数据，导致 2020 年初（首个 2020 报告期公告前）大量股票 CONSTRUCTION_CHAIN_REVENUE_SHARE 被错误置为缺失、因子缺失；应保留历史报告并按公告可得日 asof 对齐取观察日最新可得报告期，仅把输出日期限定在 2020 之后，而非过滤报告期/公告日。", "通过 s_segment_itemcode 的重复/唯一模式推断“分部维度”（by_code_dimension）并在重复时仅保留单一 itemcode 口径，属于猜测编码含义；若该字段实际是明细项目编码而非维度标识，会错误合并总收入或漏计建筑链收入，扭曲 CONSTRUCTION_CHAIN_REVENUE_SHARE 的分子与分母。应依据真实分部维度/口径结构确定聚合口径，避免以 itemcode 重复模式作为维度判据。"], "warnings": [], "mapping": []}}}
跳过因子：InputOutputPriceScissorsCostPressure；ReviewBlocked: 代码将 `_chain_group` 全部置为缺失，导致 GROUP_RETURN_SPREAD 永远为 NaN、整个因子输出全部缺失；必须按最终定义补全 Wind 行业分类到 UPSTREAM_RESOURCE/DOWNSTREAM_MANUFACTURING 的映射并计算上下游等权收益价差，若该业务映射确实无法获得应明确报 [MAPPING]，不能静默输出全缺失。
本次没有成功提取到此研报的因子。

