# 因子提取结果

投资逻辑研究假设及配套 SQL、Python 代码。

代码已通过生成校验，实际计算和回测在后续阶段执行。

来源研报：25_17945649491480576_4810391244518810671.md
状态：failed

未完成阶段：generate_python；ValueError: {"stage": "code", "error": "总收入/总成本取数时用硬编码 statement_type==\"408001000\" 判定合并报表，该编码值并未在因子定义的输入口径或算子中给出，属于猜测枚举含义；若实际编码不同，is_consolidated 会整列为 False，随后 `(~grp_has_consolidated)` 回退逻辑会把母公司报表及其他口径一并纳入，再按 keep=\"last\" 任意保留一条，导致 total_revenue/total_cost 取错并传导到 exposure 及全部因子值。应按数据实际的 statement_type 取值确认合并报表口径后再筛选，且回退时不要静默混用不同报表口径。", "evaluation": {"static_warnings": [], "attempts": 3, "review": {"errors": ["总收入/总成本取数时用硬编码 statement_type==\"408001000\" 判定合并报表，该编码值并未在因子定义的输入口径或算子中给出，属于猜测枚举含义；若实际编码不同，is_consolidated 会整列为 False，随后 `(~grp_has_consolidated)` 回退逻辑会把母公司报表及其他口径一并纳入，再按 keep=\"last\" 任意保留一条，导致 total_revenue/total_cost 取错并传导到 exposure 及全部因子值。应按数据实际的 statement_type 取值确认合并报表口径后再筛选，且回退时不要静默混用不同报表口径。"], "warnings": [], "mapping": []}}}
本次没有成功提取到此研报的因子。

