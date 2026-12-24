# 因子提取结果

投资逻辑研究假设及配套 SQL、Python 代码。

代码已通过生成校验，实际计算和回测在后续阶段执行。

来源研报：6_399808_1788249106000_1290732400598699539.md
状态：failed

未完成阶段：generate_python；ValueError: {"stage": "code", "error": "硬编码输出起点为 2020-01-01，这缺乏因子定义依据，会系统性地裁掉 2020 年前存在数据的有效交易日，使日频覆盖与\"日频输出\"不一致；应去掉该无依据的起始日裁剪，按输入数据实际可用的全部 A 股交易日回溯计算并输出。", "evaluation": {"static_warnings": [], "attempts": 3, "review": {"errors": ["硬编码输出起点为 2020-01-01，这缺乏因子定义依据，会系统性地裁掉 2020 年前存在数据的有效交易日，使日频覆盖与\"日频输出\"不一致；应去掉该无依据的起始日裁剪，按输入数据实际可用的全部 A 股交易日回溯计算并输出。"], "warnings": ["先用 from_product 构造\"全部面板日 × 全部股票\"的完整笛卡尔积再按存续区间过滤，样本量大时内存与中间结果显著偏高；建议改为按各股票实际存续区间构造面板，或采用按证券分块/向量化的交易日对齐方式以减少中间数据。"], "mapping": []}}}
未完成阶段：generate_python；ValueError: {"stage": "code", "error": "代码在合并前对一致预期数据执行 dropna(subset=[\"s_est_avgdps\"])，会丢弃最新预测记录中 DPS 缺失的行，导致后续 merge_asof 回退到更早的 DPS 值，形成前向填充。因子定义要求缺失不填充，应保留最新记录并让因子为 NaN，而不是使用历史 DPS。；代码在一致预期数据中 dropna(subset=[\"est_report_dt\"]) 会误删 est_report_dt 缺失但 DPS 和 est_dt 有效的记录，造成因子值缺失。est_report_dt 不是公式必需字段，应避免因该字段缺失而删除记录，或仅在确实需要时单独处理。", "evaluation": {"static_warnings": [], "attempts": 3, "review": {"errors": ["代码在合并前对一致预期数据执行 dropna(subset=[\"s_est_avgdps\"])，会丢弃最新预测记录中 DPS 缺失的行，导致后续 merge_asof 回退到更早的 DPS 值，形成前向填充。因子定义要求缺失不填充，应保留最新记录并让因子为 NaN，而不是使用历史 DPS。", "代码在一致预期数据中 dropna(subset=[\"est_report_dt\"]) 会误删 est_report_dt 缺失但 DPS 和 est_dt 有效的记录，造成因子值缺失。est_report_dt 不是公式必需字段，应避免因该字段缺失而删除记录，或仅在确实需要时单独处理。"], "warnings": [], "mapping": []}}}
本次没有成功提取到此研报的因子。

