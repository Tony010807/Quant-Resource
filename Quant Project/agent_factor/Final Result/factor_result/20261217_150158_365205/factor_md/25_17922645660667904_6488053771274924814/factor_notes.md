# 因子提取结果

投资逻辑研究假设及配套 SQL、Python 代码。

代码已通过生成校验，实际计算和回测在后续阶段执行。

来源研报：25_17922645660667904_6488053771274924814.md
状态：failed

未完成阶段：generate_python；ValueError: {"stage": "static", "error": "第 258 行 merge_asof 右表需要按 'avail_first' 全局升序。请在参数中显式使用 .sort_values('avail_first', kind='stable')，证券、报告期等分组列不能排在时间键之前。"}
未完成阶段：generate_python；ValueError: {"stage": "code", "error": "对 s_est_yeartype 与 consen_data_cycle_typ 用字符串包含 'Y'/'年'/'1'/'12' 猜测年度口径毫无依据；若实际枚举值不含这些字符会过滤掉全部年度一致预期记录，使 FORECAST_NET_PROFIT_GROWTH 及因子整体为缺失，或混入错误周期口径。应使用有据的枚举含义，或仅依据 EST_REPORT_DT 为年结（12 月 31 日）筛选年度预测，不得猜测编码含义。；增速强行按观察日所在自然年对齐（当前年度取 date.year、上一年取 date.year-1），并非“观察日最新可得预测年度快照”的口径：跨年时基准年度无预测更新也会切换，非 12 月财年及年初易产生不应有的缺失或错配。应按观察日当时最新可得快照所含的预测年度（结合 EST_REPORT_DT 可得性）确定当前与上一预测年度并在预测更新时才变化。", "evaluation": {"static_warnings": [], "attempts": 3, "review": {"errors": ["对 s_est_yeartype 与 consen_data_cycle_typ 用字符串包含 'Y'/'年'/'1'/'12' 猜测年度口径毫无依据；若实际枚举值不含这些字符会过滤掉全部年度一致预期记录，使 FORECAST_NET_PROFIT_GROWTH 及因子整体为缺失，或混入错误周期口径。应使用有据的枚举含义，或仅依据 EST_REPORT_DT 为年结（12 月 31 日）筛选年度预测，不得猜测编码含义。", "增速强行按观察日所在自然年对齐（当前年度取 date.year、上一年取 date.year-1），并非“观察日最新可得预测年度快照”的口径：跨年时基准年度无预测更新也会切换，非 12 月财年及年初易产生不应有的缺失或错配。应按观察日当时最新可得快照所含的预测年度（结合 EST_REPORT_DT 可得性）确定当前与上一预测年度并在预测更新时才变化。"], "warnings": [], "mapping": []}}}
本次没有成功提取到此研报的因子。

