# 因子提取结果

投资逻辑研究假设及配套 SQL、Python 代码。

代码已通过生成校验，实际计算和回测在后续阶段执行。

来源研报：25_17944733364391936_3822375962010374863.md
状态：failed

未完成阶段：generate_python；ValueError: {"stage": "code", "error": "代码在计算股息率时未将分红公告日限制在 2020-01-01 及以后，保留了 2020 年前的历史分红公告用于向后对齐，违反“2020-01-01前数据不读取”的口径。应过滤 AShareDividend 的 ann_dt >= 2020-01-01 后再做最近一期公告对齐，缺失则信号缺失。", "evaluation": {"static_warnings": [], "attempts": 3, "review": {"errors": ["代码在计算股息率时未将分红公告日限制在 2020-01-01 及以后，保留了 2020 年前的历史分红公告用于向后对齐，违反“2020-01-01前数据不读取”的口径。应过滤 AShareDividend 的 ann_dt >= 2020-01-01 后再做最近一期公告对齐，缺失则信号缺失。"], "warnings": [], "mapping": []}}}
跳过因子：AIExportRevenueExposure；ReviewBlocked: 缺少必要的 Wind 业务映射：AI 供应链行业对应的 wind_ind_code、海外/电子出口分部对应的 s_segment_itemcode/s_segment_item 映射在代码中为空集，导致 AI_SUPPLY_CHAIN_FLAG 恒为 0、EXPORT_REVENUE_SHARE 恒缺失；需补充有依据的 Wind 映射或元数据，不得猜测编码。；AShareIncome 的 statement_type 合并/母公司报表口径映射缺失，当前用 nunique 处理多口径冲突会把同一报告期的营业收入全部置缺失；需明确并筛选单一合并报表口径，否则出口收入占比无法计算。
跳过因子：EnergyPriceExposure；ReviewBlocked: `ENERGY_PRODUCER_FLAG` 硬编码 Wind 行业代码 `8824100000`/`882410`，但输入未给出该代码映射依据；若实际 `wind_ind_code` 不匹配，所有股票标记为 0，组均值为空。应使用有依据的 Wind 行业代码映射，否则按映射缺失处理。
跳过因子：IndustrialMetalPriceExposure；ReviewBlocked: INDUSTRIAL_METAL_PRODUCER_FLAG 直接以 wind_ind_code 前缀 60102040 判定有色金属行业，缺少明确的行业代码映射依据；应使用可验证的有色金属/工业金属行业代码集合，避免编码猜测导致行业标记误判。
跳过因子：InputCostMarginSqueeze；ReviewBlocked: 缺少将 AShareIndustriesClass 的 wind_ind_code 映射为上游商品/能源生产行业的业务规则，当前将所有股票 COMMODITY_PRODUCER_FLAG 置 0，导致商品组截面均值恒为空、因子全缺失；应依据 entry_dt/remove_dt 逐日构建该 0/1 标记（无匹配视为 0），若映射确实无法确定则按 MAPPING 处理，不能以全 0 代替。
跳过因子：SoftCommodityPriceExposure；ReviewBlocked: SOFT_COMMODITY_PRODUCER_FLAG 未实现：代码将全市场固定为0，未使用 AShareIndustriesClass 的 wind_ind_code 及 entry_dt/remove_dt 有效区间；缺少“农业或软商品生产行业”的 Wind 行业代码映射，无法确定分组。需补充该映射后按日期生成0/1标记，缺失按0处理；当前写法导致分组为空、因子全缺失。；SOFT_COMMODITY_REVENUE_SHARE 未实现：代码将收入占比固定为 NaN，未使用 AShareSalesSegment、AShareIncome 及公告日期字段；缺少分部项目/代码到“棕榈油等软商品收入”的映射，无法计算收入占比。需补充映射后按公告可得日对齐最近一期，以营业收入为分母并处理历史修订，避免未来数据；当前写法使乘积全缺失。
本次没有成功提取到此研报的因子。

