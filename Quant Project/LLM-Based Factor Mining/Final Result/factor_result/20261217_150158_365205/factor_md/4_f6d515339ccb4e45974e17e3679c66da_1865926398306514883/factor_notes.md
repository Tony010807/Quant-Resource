# 因子提取结果

投资逻辑研究假设及配套 SQL、Python 代码。

代码已通过生成校验，实际计算和回测在后续阶段执行。

来源研报：4_f6d515339ccb4e45974e17e3679c66da_1865926398306514883.md
状态：failed

未完成阶段：generate_python；ValueError: {"stage": "code", "error": "未按 period 约定对财务原始表做 2020-01-01 前的日期截断：AShareSalesSegment 的 report_period 和 AShareIncome 的 ann_dt 均未过滤，实际读取并使用了 2020 年前的财报记录。结果在 2020 年初新报告披露前，本应缺失的因子被旧报告取值填充，与“2020-01-01 之前原始记录不读取”的口径不一致。应按各表 date_filter_column 先剔除 2020 年前记录，缺失保留。；海外分部收入先按 (instrument, report_period, avail_date/opdate) 分组求和，再用 merge_asof 取最新版本；若同一报告期内不同境外分部 opdate 不同，后到的分组只包含部分分部，as-of 匹配会丢掉其它分部，低估海外收入占比。应对同一报告期全部境外/海外/外销分部汇总成期间总额，并以各分部完整可得日（取最新）作为该期间可用日后再做 as-of 对齐。；对 AShareIncome 与 AShareSalesSegment 的 crncy_code 强制匹配 CNY/RMB/人民币/156，会把 crncy_code 为空（常隐含本币）或以外币原币列示的记录整体删除，可能误删大量有效营业总收入/海外收入记录，导致因子大面积为空。应按实际字段口径处理空币种，不应仅因币种为空就直接剔除记录。", "evaluation": {"static_warnings": [], "attempts": 3, "review": {"errors": ["未按 period 约定对财务原始表做 2020-01-01 前的日期截断：AShareSalesSegment 的 report_period 和 AShareIncome 的 ann_dt 均未过滤，实际读取并使用了 2020 年前的财报记录。结果在 2020 年初新报告披露前，本应缺失的因子被旧报告取值填充，与“2020-01-01 之前原始记录不读取”的口径不一致。应按各表 date_filter_column 先剔除 2020 年前记录，缺失保留。", "海外分部收入先按 (instrument, report_period, avail_date/opdate) 分组求和，再用 merge_asof 取最新版本；若同一报告期内不同境外分部 opdate 不同，后到的分组只包含部分分部，as-of 匹配会丢掉其它分部，低估海外收入占比。应对同一报告期全部境外/海外/外销分部汇总成期间总额，并以各分部完整可得日（取最新）作为该期间可用日后再做 as-of 对齐。", "对 AShareIncome 与 AShareSalesSegment 的 crncy_code 强制匹配 CNY/RMB/人民币/156，会把 crncy_code 为空（常隐含本币）或以外币原币列示的记录整体删除，可能误删大量有效营业总收入/海外收入记录，导致因子大面积为空。应按实际字段口径处理空币种，不应仅因币种为空就直接剔除记录。"], "warnings": [], "mapping": []}}}
跳过因子：OilPriceMicroMobilityExposure；ReviewBlocked: OIL_CLOSE 是公式和 daily_update_variables 的必要日频输入，当前实现未从 df/上游读取该字段，而是把 oil_ret 硬编码为全缺失，导致最终因子恒为 NaN，日频驱动没有参与实际计算；应接入公共油价日频表并按 A 股交易日升序计算 pct_change(1)（min_periods=2、不填充/不前视）后再乘 exposure，若该必要原始字段确实未提供则应报 [MAPPING] 而不是输出全缺失。
本次没有成功提取到此研报的因子。

