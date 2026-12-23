# 因子提取结果

投资逻辑研究假设及配套 SQL、Python 代码。

代码已通过生成校验，实际计算和回测在后续阶段执行。

来源研报：14_500056162_20260829_2066519757564630830.md
状态：failed

未完成阶段：generate_python；ValueError: {"stage": "code", "error": "金额来源优先级错误：AShareMajorEvent 无结构化金额字段时，代码仍优先从 s_event_content 解析金额，并据此排除同日 AShareCompanyfilings；口径要求此时用 AShareCompanyfilings 公告原文抽取重大合同事件金额，AShareMajorEvent 仅用于识别事件与公告时间。应改为按重大合同事件公告匹配 filings 取金额，避免使用事件摘要中的不完整金额。；AShareCompanyfilings 回退范围过宽：代码把标题/摘要含“重大合同|合同金额|中标金额|合同总金额|合同额”的所有公告都作为日频重大合同事件，会纳入定期报告、普通合同等非重大合同公告，导致滚动252日金额虚增；且按股票+公告日排除会误删同日多笔独立重大合同公告。应仅对 AShareMajorEvent 识别出的重大合同公告（或明确重大合同公告类型）做 filings 金额回退，并按公告粒度去重/汇总。；REVENUE_TTM 的报表口径和币种筛选不可靠：代码用文本包含“合并/consolidated”“CNY/RMB/人民币”判断，未命中时保留全部记录并用 keep='last' 去重，可能选中母公司报表或非人民币记录，导致 TTM 错误。应使用 Wind 的 statement_type 和 crncy_code 代码映射选择合并报表、人民币口径；若映射不可得应报 [MAPPING]，不能任意保留最后一条。", "evaluation": {"static_warnings": [], "attempts": 3, "review": {"errors": ["金额来源优先级错误：AShareMajorEvent 无结构化金额字段时，代码仍优先从 s_event_content 解析金额，并据此排除同日 AShareCompanyfilings；口径要求此时用 AShareCompanyfilings 公告原文抽取重大合同事件金额，AShareMajorEvent 仅用于识别事件与公告时间。应改为按重大合同事件公告匹配 filings 取金额，避免使用事件摘要中的不完整金额。", "AShareCompanyfilings 回退范围过宽：代码把标题/摘要含“重大合同|合同金额|中标金额|合同总金额|合同额”的所有公告都作为日频重大合同事件，会纳入定期报告、普通合同等非重大合同公告，导致滚动252日金额虚增；且按股票+公告日排除会误删同日多笔独立重大合同公告。应仅对 AShareMajorEvent 识别出的重大合同公告（或明确重大合同公告类型）做 filings 金额回退，并按公告粒度去重/汇总。", "REVENUE_TTM 的报表口径和币种筛选不可靠：代码用文本包含“合并/consolidated”“CNY/RMB/人民币”判断，未命中时保留全部记录并用 keep='last' 去重，可能选中母公司报表或非人民币记录，导致 TTM 错误。应使用 Wind 的 statement_type 和 crncy_code 代码映射选择合并报表、人民币口径；若映射不可得应报 [MAPPING]，不能任意保留最后一条。"], "warnings": [], "mapping": []}}}
本次没有成功提取到此研报的因子。

