# 因子提取结果

投资逻辑研究假设及配套 SQL、Python 代码。

代码已通过生成校验，实际计算和回测在后续阶段执行。

来源研报：9_060f1dc819e120a07bf5b4b30f2a1171_4749935151238558884.md
状态：failed

未完成阶段：generate_python；ValueError: {"stage": "code", "error": "`_select_consolidated` 按文本（'合并'/'母公司'）筛选 `statement_type` 与 `statement_typecode`，但 Wind 这两列通常是数字代码（如 408xxx）而非中文文本；一旦某表内存在多种报表类型（多数股票都会同时有合并报表与母公司报表），该函数既匹配不到'合并'也匹配不到'母公司'，且 `nunique > 1`，会直接返回空表，从而把 AShareIncome、AShareFinancialExpense、AShareBalanceSheet 的全部记录误删，导致整个因子无输出。请改为不依赖猜测编码的非破坏性处理：保留记录并以 (instrument, report_period, ann_dt, opdate) 去重取最新版本，或仅在有明确、有依据的合并报表标识时才做口径筛选，避免在无法确证时清空数据。", "evaluation": {"static_warnings": ["L68 PD101 Using `series.nunique()` for checking that a series is constant is inefficient"], "attempts": 3, "review": {"errors": ["`_select_consolidated` 按文本（'合并'/'母公司'）筛选 `statement_type` 与 `statement_typecode`，但 Wind 这两列通常是数字代码（如 408xxx）而非中文文本；一旦某表内存在多种报表类型（多数股票都会同时有合并报表与母公司报表），该函数既匹配不到'合并'也匹配不到'母公司'，且 `nunique > 1`，会直接返回空表，从而把 AShareIncome、AShareFinancialExpense、AShareBalanceSheet 的全部记录误删，导致整个因子无输出。请改为不依赖猜测编码的非破坏性处理：保留记录并以 (instrument, report_period, ann_dt, opdate) 去重取最新版本，或仅在有明确、有依据的合并报表标识时才做口径筛选，避免在无法确证时清空数据。"], "warnings": [], "mapping": []}}}
跳过因子：CoreCityEquityLandAcquisitionIntensity；WindFieldsUnmapped: 该候选的核心机制要求逐笔识别“新增土地获取事件”，并取得成交总价款、公司权益比例和项目所在城市能级；但是，在Wind A股表索引及其此前已核验的候选中，AShareCompanyfilings、AShareAnnInf、AShareMajorEvent只提供公告标题、摘要或事件内容文本，不提供结构化的土地获取成交金额、权益比例或项目城市字段；AShareEODDerivativeIndicator虽可提供观察日总市值，但没有前述事件字段，就无法构造公式分子。用财务报表存货、购建长期资产现金或资本运作金额替代，会丢失原文机制所必需的城市能级、权益比例和拿地事件，不属于同一经济机制；再次从公告文本抽取结构化字段，则重复此前两次Wind_Mapping失败路径，不能解决缺口。直接使用文本关键词计数或公告事件数，又缺少权益比例、金额和城市能级，无法验证“核心城市高权益拿地强度”机制，且不能形成具备所需数据的统一日频截面信号。因此没有合理替代方案，按规则拒绝，不虚构结构化土地获取数据，也不以无关变量凑造因子。
本次没有成功提取到此研报的因子。

