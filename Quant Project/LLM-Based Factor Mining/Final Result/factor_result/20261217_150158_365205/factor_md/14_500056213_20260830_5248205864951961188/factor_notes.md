# 因子提取结果

投资逻辑研究假设及配套 SQL、Python 代码。

代码已通过生成校验，实际计算和回测在后续阶段执行。

来源研报：14_500056213_20260830_5248205864951961188.md
状态：failed

未完成阶段：generate_python；ValueError: {"stage": "code", "error": "分部收入匹配的布尔掩码仅定义为局部变量，却以 seg['foreign_flag']、seg['oil_total_flag']、seg['oil_comp_flag'] 等不存在的列名参与分组和筛选，运行时会触发 KeyError；应将这三个掩码正确写入数据列或直接在分组、筛选、赋值处使用对应的布尔序列。", "evaluation": {"static_warnings": ["L175 F841 Local variable `foreign_flag` is assigned to but never used", "L181 F841 Local variable `oil_total_flag` is assigned to but never used", "L187 F841 Local variable `oil_comp_flag` is assigned to but never used"], "attempts": 3, "review": {"errors": ["分部收入匹配的布尔掩码仅定义为局部变量，却以 seg['foreign_flag']、seg['oil_total_flag']、seg['oil_comp_flag'] 等不存在的列名参与分组和筛选，运行时会触发 KeyError；应将这三个掩码正确写入数据列或直接在分组、筛选、赋值处使用对应的布尔序列。"], "warnings": [], "mapping": []}}}
本次没有成功提取到此研报的因子。

