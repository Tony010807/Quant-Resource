# 因子提取结果

投资逻辑研究假设及配套 SQL、Python 代码。

代码已通过生成校验，实际计算和回测在后续阶段执行。

来源研报：6_399217_1788214824000_601355233208102724.md
状态：failed

未完成阶段：generate_python；ValueError: {"stage": "code", "error": "代码硬编码房地产行业代码 601011100，未使用可验证的 Wind 行业映射；若该代码与数据口径不一致，房地产行业收益和全部因子均错误。应使用输入中可确认的 Wind 行业映射或映射表确定房地产行业代码。；AShareBankIndicator 已包含 statement_type，但实现完全忽略该字段，可能将合并报表、母公司报表等不同版本混用，导致 TOTAL_LOANS 取错。应按 Wind 口径筛选正确的 statement_type（如合并报表）或明确处理多报表类型。；TOTAL_LOANS 最新版本处理不正确：对同一 report_period 使用 ffill 会在后续修订 total_loan 为缺失时沿用旧值，且同一公告日多 report_period 时 drop_duplicates 可能随机保留旧报告期，违反“取观察日当时已披露的最新报告版本”。应按证券和公告日保留最高 report_period 的最新公告值，缺失也应覆盖为缺失。", "evaluation": {"static_warnings": [], "attempts": 3, "review": {"errors": ["代码硬编码房地产行业代码 601011100，未使用可验证的 Wind 行业映射；若该代码与数据口径不一致，房地产行业收益和全部因子均错误。应使用输入中可确认的 Wind 行业映射或映射表确定房地产行业代码。", "AShareBankIndicator 已包含 statement_type，但实现完全忽略该字段，可能将合并报表、母公司报表等不同版本混用，导致 TOTAL_LOANS 取错。应按 Wind 口径筛选正确的 statement_type（如合并报表）或明确处理多报表类型。", "TOTAL_LOANS 最新版本处理不正确：对同一 report_period 使用 ffill 会在后续修订 total_loan 为缺失时沿用旧值，且同一公告日多 report_period 时 drop_duplicates 可能随机保留旧报告期，违反“取观察日当时已披露的最新报告版本”。应按证券和公告日保留最高 report_period 的最新公告值，缺失也应覆盖为缺失。"], "warnings": [], "mapping": []}}}
跳过因子：BankRealEstateNPLExposureToPropertyRisk；ReviewBlocked: Wind 行业分类仅给出 wind_ind_code，缺少将其对应到“银行”与“房地产”行业的必要业务映射依据；应按可获得的 Wind 行业代码体系（或行业分类层级/名称字段）建立该映射后识别成分股，而不是以映射缺失为由放弃整个因子计算；如确认数据中确实无任何可用依据，需明确按字段缺口处理。
本次没有成功提取到此研报的因子。

