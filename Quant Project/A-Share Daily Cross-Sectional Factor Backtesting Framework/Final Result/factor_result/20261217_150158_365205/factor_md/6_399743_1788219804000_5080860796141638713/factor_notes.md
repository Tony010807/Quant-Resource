# 因子提取结果

投资逻辑研究假设及配套 SQL、Python 代码。

代码已通过生成校验，实际计算和回测在后续阶段执行。

来源研报：6_399743_1788219804000_5080860796141638713.md
状态：failed

未完成阶段：generate_python；ValueError: {"stage": "code", "error": "TTM 计算中 prev_year_end 使用了报告期当年年末而非上年年末，导致非年度报告期的 TTM 无法匹配上年全年累计，ICT 和总营收 TTM 在多数季度/半年度报告期均为缺失，因子大量缺失。应改为报告期年份减一的 12-31，并确保按公告可得日对齐。；总营业收入可用日使用 actual_ann_dt 缺失时回退 ann_dt，可能引入未来数据；原始表指定日期过滤列为 actual_ann_dt，应仅使用 actual_ann_dt 作为可得日，缺失则剔除或保留缺失，避免使用计划公告日。", "evaluation": {"static_warnings": [], "attempts": 3, "review": {"errors": ["TTM 计算中 prev_year_end 使用了报告期当年年末而非上年年末，导致非年度报告期的 TTM 无法匹配上年全年累计，ICT 和总营收 TTM 在多数季度/半年度报告期均为缺失，因子大量缺失。应改为报告期年份减一的 12-31，并确保按公告可得日对齐。", "总营业收入可用日使用 actual_ann_dt 缺失时回退 ann_dt，可能引入未来数据；原始表指定日期过滤列为 actual_ann_dt，应仅使用 actual_ann_dt 作为可得日，缺失则剔除或保留缺失，避免使用计划公告日。"], "warnings": [], "mapping": []}}}
未完成阶段：generate_python；ValueError: {"stage": "code", "error": "一致预期计算未按 num_est_inst 剔除无覆盖记录，零覆盖的 eps_avg/net_profit_avg 会被当作有效一致预期，违反“无覆盖时缺失”；应在当前EPS和事件前净利润一致预期中仅保留有效覆盖（num_est_inst>0）的记录。；业绩事件去重前未过滤 report_period 缺失行，排序时 NaT 置后会被 keep='last' 保留，随后整条事件被 dropna 删除，可能误删同一事件日的有效记录；应在快报/预告去重前先剔除 report_period 缺失的行。", "evaluation": {"static_warnings": [], "attempts": 3, "review": {"errors": ["一致预期计算未按 num_est_inst 剔除无覆盖记录，零覆盖的 eps_avg/net_profit_avg 会被当作有效一致预期，违反“无覆盖时缺失”；应在当前EPS和事件前净利润一致预期中仅保留有效覆盖（num_est_inst>0）的记录。", "业绩事件去重前未过滤 report_period 缺失行，排序时 NaT 置后会被 keep='last' 保留，随后整条事件被 dropna 删除，可能误删同一事件日的有效记录；应在快报/预告去重前先剔除 report_period 缺失的行。"], "warnings": [], "mapping": []}}}
跳过因子：MinorityStakeAcquisitionEPSAccretion；ReviewBlocked: 以 statement_type==1 判定合并报表，属对 Wind 枚举编码含义的假定，而因子要求“合并口径少数股东损益TTM”；若该编码无明确业务依据，需核实合并/母公司报表口径映射，否则会误删合并口径少数股东损益行或混入母公司口径记录，导致 TTM 计算错误。
本次没有成功提取到此研报的因子。

