# 因子提取结果

投资逻辑研究假设及配套 SQL、Python 代码。

代码已通过生成校验，实际计算和回测在后续阶段执行。

来源研报：22_166951_7488793108389420221.md
状态：failed

未完成阶段：generate_python；ValueError: {"stage": "code", "error": "在 `pd.merge_asof` 前 `panel` 已存在 `dps_ttm` 列，而 `events` 也有 `dps_ttm` 列，合并后会产生 `dps_ttm_x` 和 `dps_ttm_y`，导致后续对 `panel[\"dps_ttm\"]` 的引用失败。建议在合并前删除 `panel` 中的 `dps_ttm` 列，或重命名事件表的 `dps_ttm` 列，确保合并后只有一列 `dps_ttm`。；代码未使用 `s_dq_adjfactor`（或 `s_div_baseshare`）进行股本口径调整，导致送转/拆股后 DPS_TTM 与 CLOSE 可能不在同一股本口径，违反“股价与每股分红需使用同一股本口径”的假设。建议按上游调整因子统一调整收盘价或每股分红。", "evaluation": {"static_warnings": [], "attempts": 3, "review": {"errors": ["在 `pd.merge_asof` 前 `panel` 已存在 `dps_ttm` 列，而 `events` 也有 `dps_ttm` 列，合并后会产生 `dps_ttm_x` 和 `dps_ttm_y`，导致后续对 `panel[\"dps_ttm\"]` 的引用失败。建议在合并前删除 `panel` 中的 `dps_ttm` 列，或重命名事件表的 `dps_ttm` 列，确保合并后只有一列 `dps_ttm`。", "代码未使用 `s_dq_adjfactor`（或 `s_div_baseshare`）进行股本口径调整，导致送转/拆股后 DPS_TTM 与 CLOSE 可能不在同一股本口径，违反“股价与每股分红需使用同一股本口径”的假设。建议按上游调整因子统一调整收盘价或每股分红。"], "warnings": [], "mapping": []}}}
本次没有成功提取到此研报的因子。

