# 因子提取结果

投资逻辑研究假设及配套 SQL、Python 代码。

代码已通过生成校验，实际计算和回测在后续阶段执行。

来源研报：13_95266_2813926477568520484.md
状态：failed

未完成阶段：generate_python；ValueError: {"stage": "code", "error": "TTM 窗口的到期移除日按最早公告日加 366 天计算，导致公告事件在公告日后第 365 天仍被计入；365 个自然日含公告日当日的窗口应在最早公告日加 365 天时不再包含该事件，应修正到期日以避免分子多计。；过滤掉现金股利为 0 的记录会把已公告不派现的股票误当作“无分红记录”而返回缺失，违背仅“无记录”才缺失的口径；应保留有效的 0 股利记录参与求和并得到 0 股息率，仅剔除缺失或无效值。", "evaluation": {"static_warnings": [], "attempts": 3, "review": {"errors": ["TTM 窗口的到期移除日按最早公告日加 366 天计算，导致公告事件在公告日后第 365 天仍被计入；365 个自然日含公告日当日的窗口应在最早公告日加 365 天时不再包含该事件，应修正到期日以避免分子多计。", "过滤掉现金股利为 0 的记录会把已公告不派现的股票误当作“无分红记录”而返回缺失，违背仅“无记录”才缺失的口径；应保留有效的 0 股利记录参与求和并得到 0 股息率，仅剔除缺失或无效值。"], "warnings": [], "mapping": []}}}
未完成阶段：generate_python；ValueError: {"stage": "code", "error": "对 AShareMjrHolderTrade 仅用 transact_quantity>0 判定增持方向，未使用 transact_type 区分“已实施增持”与“减持”；若数量字段为无符号数值，减持金额会被错误计入分子，破坏因子含义。应按 transact_type 明确筛选增持记录；若该字段编码无法可靠映射，则报 [MAPPING]。；对 holder_type、related_manager_post、trader_manager_relation 采用硬编码关键词白名单进行主体筛选，会丢弃 Wind 中表述不同或字段为空但确为已实施增持的记录（如“核心技术人员”不含“核心骨干”、空值直接判 False），造成分子系统性少计；由于最终公式对内部人与重要股东金额是直接求和，这类白名单过滤只会误删有效金额。应改用 Wind 明确的增持方向/主体分类字段，无法可靠映射时报 [MAPPING]。", "evaluation": {"static_warnings": [], "attempts": 3, "review": {"errors": ["对 AShareMjrHolderTrade 仅用 transact_quantity>0 判定增持方向，未使用 transact_type 区分“已实施增持”与“减持”；若数量字段为无符号数值，减持金额会被错误计入分子，破坏因子含义。应按 transact_type 明确筛选增持记录；若该字段编码无法可靠映射，则报 [MAPPING]。", "对 holder_type、related_manager_post、trader_manager_relation 采用硬编码关键词白名单进行主体筛选，会丢弃 Wind 中表述不同或字段为空但确为已实施增持的记录（如“核心技术人员”不含“核心骨干”、空值直接判 False），造成分子系统性少计；由于最终公式对内部人与重要股东金额是直接求和，这类白名单过滤只会误删有效金额。应改用 Wind 明确的增持方向/主体分类字段，无法可靠映射时报 [MAPPING]。"], "warnings": [], "mapping": []}}}
本次没有成功提取到此研报的因子。

