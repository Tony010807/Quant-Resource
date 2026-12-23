# 因子提取结果

投资逻辑研究假设及配套 SQL、Python 代码。

代码已通过生成校验，实际计算和回测在后续阶段执行。

来源研报：7_999112641_2633239816082771770.md
状态：failed

未完成阶段：generate_python；ValueError: {"stage": "code", "error": "财务记录在 point-in-time 选择前被 `avail_date >= 2020-01-01` 和 `<= max_panel_date` 过滤，会丢弃 2020 年前已公告但 2020 年初仍有效的报告，以及因后续更正日期超出面板而丢弃早期可用版本；应只限制输出日期，财务记录保留所有公告版本，由 asof 按观察日选择当时可见版本。；财务版本先按证券/报告期 `drop_duplicates(keep='last')` 再计算 `first_avail_date` 和 asof，导致 `first_avail_date` 实际是最新公告日，且观察日只能匹配最新版本；应保留同一报告期的所有公告版本，用全部版本计算首次可用日，并在观察日选择不晚于该日的最新版本。；多处 `merge_asof(..., by=...)` 的右表按日期在前排序，而 pandas 要求按 by 键（instrument/selected_report_period）在前、日期在后排序；否则会报错或匹配错误。应按 by 键和日期排序右表。；财务可得日优先使用 `actual_ann_dt` 而非声明的 `ann_dt`，属于未声明的日期映射，可能改变 point-in-time 可用时点；应按字段映射使用 `ann_dt`，除非有明确依据。", "evaluation": {"static_warnings": [], "attempts": 3, "review": {"errors": ["财务记录在 point-in-time 选择前被 `avail_date >= 2020-01-01` 和 `<= max_panel_date` 过滤，会丢弃 2020 年前已公告但 2020 年初仍有效的报告，以及因后续更正日期超出面板而丢弃早期可用版本；应只限制输出日期，财务记录保留所有公告版本，由 asof 按观察日选择当时可见版本。", "财务版本先按证券/报告期 `drop_duplicates(keep='last')` 再计算 `first_avail_date` 和 asof，导致 `first_avail_date` 实际是最新公告日，且观察日只能匹配最新版本；应保留同一报告期的所有公告版本，用全部版本计算首次可用日，并在观察日选择不晚于该日的最新版本。", "多处 `merge_asof(..., by=...)` 的右表按日期在前排序，而 pandas 要求按 by 键（instrument/selected_report_period）在前、日期在后排序；否则会报错或匹配错误。应按 by 键和日期排序右表。", "财务可得日优先使用 `actual_ann_dt` 而非声明的 `ann_dt`，属于未声明的日期映射，可能改变 point-in-time 可用时点；应按字段映射使用 `ann_dt`，除非有明确依据。"], "warnings": [], "mapping": []}}}
未完成阶段：generate_python；ValueError: {"stage": "static", "error": "代码额外加入未在公式中定义的排名：LowValuationRelativeROEImprovement"}
本次没有成功提取到此研报的因子。

