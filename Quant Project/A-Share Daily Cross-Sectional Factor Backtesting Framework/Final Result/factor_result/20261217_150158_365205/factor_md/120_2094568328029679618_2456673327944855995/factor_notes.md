# 因子提取结果

投资逻辑研究假设及配套 SQL、Python 代码。

代码已通过生成校验，实际计算和回测在后续阶段执行。

来源研报：120_2094568328029679618_2456673327944855995.md
状态：partial

未完成阶段：generate_python；ValueError: {"stage": "code", "error": "SECTOR_ID 映射仅用 `industriesname` 子串匹配（`'煤炭开采|洗选'`、`'化工产品'`）且完全忽略 `levelnum`，跨层级都会命中（如含“化工产品”的“煤化工产品”也被归为化工、或更高层级聚合名被误归入），一旦实际 Wind 行业名称/层级与子串不一致，会把煤炭/化工篮子映射为空或错误成分，使 SECTOR_RET20 失真或全缺失；应按 Wind 行业代码在正确 `levelnum` 上精确匹配“煤炭开采/洗选”和“化工产品”两个行业，而非用名称子串。；结果由“全 instrument×全 trade_days”稠密网格构造，对尚未上市或当日无有效 CLOSE 的股票-日期也输出 factor=NaN 的行，未按“每日有效数据确定计算对象”；稠密网格用于计算 20 日窗口是必要的，但最终输出应仅保留当日存在有效观测（如 CLOSE 有效）的股票-日期，避免大量伪行（含上市前日期）与预期输出不一致。", "evaluation": {"static_warnings": ["L64 PD002 `inplace=True` should be avoided; it has inconsistent behavior", "L118 PD002 `inplace=True` should be avoided; it has inconsistent behavior", "L205 PD002 `inplace=True` should be avoided; it has inconsistent behavior", "L242 PD002 `inplace=True` should be avoided; it has inconsistent behavior", "L252 PD002 `inplace=True` should be avoided; it has inconsistent behavior", "L268 PD002 `inplace=True` should be avoided; it has inconsistent behavior"], "attempts": 3, "review": {"errors": ["SECTOR_ID 映射仅用 `industriesname` 子串匹配（`'煤炭开采|洗选'`、`'化工产品'`）且完全忽略 `levelnum`，跨层级都会命中（如含“化工产品”的“煤化工产品”也被归为化工、或更高层级聚合名被误归入），一旦实际 Wind 行业名称/层级与子串不一致，会把煤炭/化工篮子映射为空或错误成分，使 SECTOR_RET20 失真或全缺失；应按 Wind 行业代码在正确 `levelnum` 上精确匹配“煤炭开采/洗选”和“化工产品”两个行业，而非用名称子串。", "结果由“全 instrument×全 trade_days”稠密网格构造，对尚未上市或当日无有效 CLOSE 的股票-日期也输出 factor=NaN 的行，未按“每日有效数据确定计算对象”；稠密网格用于计算 20 日窗口是必要的，但最终输出应仅保留当日存在有效观测（如 CLOSE 有效）的股票-日期，避免大量伪行（含上市前日期）与预期输出不一致。"], "warnings": [], "mapping": []}}}
未完成阶段：generate_python；ValueError: {"stage": "static", "error": "代码额外加入未在公式中定义的排名：EnvironmentalHighDividendRecycling"}
未完成阶段：generate_python；ValueError: {"stage": "code", "error": "总营收历史修订存在未来数据：代码按 opdate 选取最新修订后丢弃历史修订，却只用 actual_ann_dt 做 merge_asof，导致在修订 opdate 之前就使用修订后的 oper_rev。应按观察日选择 opdate<=date 的该报告期最新修订（或取实际可得日作为合并键），保留历史修订，禁止使用未来版本。；镍相关行业识别过宽：只要 industriesname 含“镍”就取全部代码，未按“镍专属子行业/最窄层级”选择；若存在多层含镍行业，会把更宽行业成员纳入等权收益，扭曲 IND_RET20。应限定到最细的镍相关子行业代码（或按 levelnum 选最窄）再计算等权收益。；总营收取数硬编码 statement_type=408001000 作为合并报表口径，但数据口径未给出该枚举映射，存在误删总营收记录的风险。应使用实际提供的报表类型映射或明确字段口径，不得猜测编码含义。", "evaluation": {"static_warnings": [], "attempts": 3, "review": {"errors": ["总营收历史修订存在未来数据：代码按 opdate 选取最新修订后丢弃历史修订，却只用 actual_ann_dt 做 merge_asof，导致在修订 opdate 之前就使用修订后的 oper_rev。应按观察日选择 opdate<=date 的该报告期最新修订（或取实际可得日作为合并键），保留历史修订，禁止使用未来版本。", "镍相关行业识别过宽：只要 industriesname 含“镍”就取全部代码，未按“镍专属子行业/最窄层级”选择；若存在多层含镍行业，会把更宽行业成员纳入等权收益，扭曲 IND_RET20。应限定到最细的镍相关子行业代码（或按 levelnum 选最窄）再计算等权收益。", "总营收取数硬编码 statement_type=408001000 作为合并报表口径，但数据口径未给出该枚举映射，存在误删总营收记录的风险。应使用实际提供的报表类型映射或明确字段口径，不得猜测编码含义。"], "warnings": [], "mapping": []}}}
未完成阶段：generate_python；ValueError: {"stage": "code", "error": "利润表和资产负债表的合并口径筛选仅用中文“合并”子串并在单值时回退，未按 Wind statement_type 的合并报表累计枚举值精确过滤；在数字枚举下会清空表，或误用母公司/单季度口径，导致净利润和账面权益错误。应按文档化枚举值筛选合并累计口径，排除母公司及单季度报表，无法识别时按缺失处理。；保险内含价值未使用 AShareInsuranceIndicator 的 statement_type/report_type 筛选，直接按证券/报告期/公告日折叠会在多口径并存时将有效 EV 置空或混入非目标口径，从而错误回退 PB 或使用错误 PEV。应先按 Wind 内含价值口径的枚举映射筛选后再对齐。", "evaluation": {"static_warnings": ["L47 PD101 Using `series.nunique()` for checking that a series is constant is inefficient"], "attempts": 3, "review": {"errors": ["利润表和资产负债表的合并口径筛选仅用中文“合并”子串并在单值时回退，未按 Wind statement_type 的合并报表累计枚举值精确过滤；在数字枚举下会清空表，或误用母公司/单季度口径，导致净利润和账面权益错误。应按文档化枚举值筛选合并累计口径，排除母公司及单季度报表，无法识别时按缺失处理。", "保险内含价值未使用 AShareInsuranceIndicator 的 statement_type/report_type 筛选，直接按证券/报告期/公告日折叠会在多口径并存时将有效 EV 置空或混入非目标口径，从而错误回退 PB 或使用错误 PEV。应先按 Wind 内含价值口径的枚举映射筛选后再对齐。"], "warnings": ["HIST_PERCENTILE 使用 rolling.apply 逐窗口 Python 回调，在 2520 日窗口和全市场面板上计算量很大；建议改为基于排序/秩的向量化滚动百分位实现，并减少不必要的全量交叉面板。"], "mapping": []}}}
未完成阶段：generate_python；ValueError: {"stage": "code", "error": "收入占比锚定在最新利润表报告期，而非最新披露稀土分部数据的报告期；当最新利润表（如季报）无对应分部数据时，占比变为缺失且不回落至上一次有分部数据的报告期。应按观察日可得且同时有稀土分部收入和营业收入的最新报告期计算，并保证分子分母同报告期。；对于有分部数据但无稀土分部的公司，代码将稀土收入置为缺失而非 0；这会使无稀土敞口股票的因子缺失，而定义下其暴露应为 0（基准为 0）。应在该报告期存在分部数据但无稀土分部时令稀土收入为 0，仅在分部数据整体不可得时置为缺失。；代码按 statement_type 字典序选择利润表口径，属于对 Wind 枚举含义的任意猜测，可能选中母公司报表而非合并报表，导致营业收入分母错误。应使用定义对应的合并报表口径或明确的 Wind 映射；若映射缺失无法确定，应报 [MAPPING]。；稀土分部识别仅匹配“稀土”，会漏掉“磁材”“磁性材料”等最终定义下的稀土相关业务，造成收入占比覆盖不全。应纳入完整的稀土相关业务名称集合或基于明确映射识别，而不是只匹配“稀土”。；最终输出保留了价格面板中所有股票所有交易日的 NaN 因子行，未按每日有效数据确定计算对象；定义要求输出具备公式所需有效数据的股票。应在返回前过滤掉 RARE_EARTH_REVENUE_SHARE 或 factor 缺失的行，仅保留有效因子记录。", "evaluation": {"static_warnings": [], "attempts": 3, "review": {"errors": ["收入占比锚定在最新利润表报告期，而非最新披露稀土分部数据的报告期；当最新利润表（如季报）无对应分部数据时，占比变为缺失且不回落至上一次有分部数据的报告期。应按观察日可得且同时有稀土分部收入和营业收入的最新报告期计算，并保证分子分母同报告期。", "对于有分部数据但无稀土分部的公司，代码将稀土收入置为缺失而非 0；这会使无稀土敞口股票的因子缺失，而定义下其暴露应为 0（基准为 0）。应在该报告期存在分部数据但无稀土分部时令稀土收入为 0，仅在分部数据整体不可得时置为缺失。", "代码按 statement_type 字典序选择利润表口径，属于对 Wind 枚举含义的任意猜测，可能选中母公司报表而非合并报表，导致营业收入分母错误。应使用定义对应的合并报表口径或明确的 Wind 映射；若映射缺失无法确定，应报 [MAPPING]。", "稀土分部识别仅匹配“稀土”，会漏掉“磁材”“磁性材料”等最终定义下的稀土相关业务，造成收入占比覆盖不全。应纳入完整的稀土相关业务名称集合或基于明确映射识别，而不是只匹配“稀土”。", "最终输出保留了价格面板中所有股票所有交易日的 NaN 因子行，未按每日有效数据确定计算对象；定义要求输出具备公式所需有效数据的股票。应在返回前过滤掉 RARE_EARTH_REVENUE_SHARE 或 factor 缺失的行，仅保留有效因子记录。"], "warnings": [], "mapping": []}}}
跳过因子：CopperPriceExposure；WindFieldsUnmapped: 无法在不改造原文机制的前提下构造日频截面因子。原文核心条件是“美国铜关税预期→非美铜库存结构性紧张→铜价支撑→铜企盈利改善”，需要可观测的铜价、非美/全球铜库存及关税政策日频数据；Wind能力清单仅含A股公司、行情、财务和行业表，没有铜期货/现货价格、LME/COMEX/SHFE库存或美国铜关税事件字段。若改用A股铜业公司股价收益作为铜价代理，会引入原文未论证的股票动量机制，且无法保留关税与非美库存条件；若仅用铜收入占比，则缺少原文要求的日频驱动。故如实拒绝，不强行以无关代理替代。
跳过因子：GoldPriceExposure；WindFieldsUnmapped: 无法在可得日频数据中实现原文“金价上涨→单位毛利提升”的核心机制：Wind 能力清单无黄金现货/期货等商品价格表，AShareEODPrices 仅提供股票日行情，不能作为金价；若改用黄金股或行业指数日收益作为代理，会引入权益市场 beta、行业轮动和估值变化，改变原文金价对单位毛利的传导逻辑，属于另一投资机制。技改检修与产量恢复亦缺少统一、逐日可得的个股进度字段。因此不构造因子，避免虚构金价数据或重复上一方案。
跳过因子：MolybdenumPriceExposure；WindFieldsUnmapped: 上一方案所需的日频钼价或钼精矿价格序列在可用 Wind 表用途中仍无对应数据源，无法映射 MOLYBDENUM_PRICE_DAILY。若改用 A 股钼相关股票或行业指数日收益作为替代，会把原逻辑变为主题动量或行业 beta，不能保留“钼供需缺口→钼价→矿企盈利”的传导机制；若仅用财报中的钼收入占比，则为低频暴露，不能驱动日频信号。用个股日收益乘以钼收入占比也属于无关的动量组合，并非对钼价冲击的敞口。因此无合理日频可观测替代，按约束拒绝，避免重复上一失败方案。
跳过因子：RawMaterialAndFXExposure；WindFieldsUnmapped: 原机制要求以日频原材料价格变化和人民币汇率变化作为共同冲击，再乘以个股原材料成本占比和海外收入占比形成截面差异。Wind 目录中没有可映射的日频商品价格表，也没有日频汇率表；A 股日行情、财务和分部收入数据只能提供个股敞口，不能提供与原文机制直接相关的真实日频原材料价格与汇率观测。若改用原材料行业股票收益或出口板块收益作为替代，会引入行业/市场收益并改变原文的汇率与原材料价格传导机制，且需要未定义的复合基准；若仅使用低频敞口，则没有日频观测实际驱动信号。因此本轮没有合理可落地的替代实现，拒绝该候选。
跳过因子：CobaltPriceExposure；ReviewBlocked: 代码硬编码 statement_type=408001000 作为合并报表口径，但输入口径未提供该枚举映射，属于猜测编码，可能误删有效利润表记录；应使用有依据的映射或在不筛选枚举的情况下按报告期和公告可得时间处理。
跳过因子：GameProductCycleLowPE；ReviewBlocked: 未实现 GAME_REVENUE_GROWTH：在 AShareSalesSegment 已给出 s_segment_item / s_segment_itemcode / s_segment_sales 的情况下，直接置为缺失并连带使整个因子为空，属于必要的业务映射无法确定而非实现选择。应基于分部收入定位“游戏相关收入”口径，结合 AShareIssuingDatePredict 的公告可得日按观察日取最新可得财报或月度同比增速（单位小数、缺失不插补、不引入未来数据）；若确无依据识别游戏分部口径，则报 [MAPPING] 并说明所需映射。
跳过因子：GamingMidfieldLowEVEBITDA；ReviewBlocked: MIDFIELD_REVENUE_SHARE 未实现：AShareSalesSegment 仅被校验却未参与计算，代码将所有股票的中场收入占比置为缺失，导致最终因子恒为缺失；需依据分部项目识别中场/大众博彩收入与博彩总收入并取最新可得财报，若分部项目映射无依据应明确报映射缺口，不能静默返回全缺失。
跳过因子：LithiumPotashGrossProfitExposure；ReviewBlocked: 总毛利计算未按合并报表口径筛选 statement_type，而是按 statement_type 排序后任意取第一条，可能导致总毛利口径错误。应明确使用合并报表类型（如 consolidated statement）或按因子定义处理。
跳过因子：LithiumPriceExposure；ReviewBlocked: 硬编码 statement_type=408001000 作为合并报表口径，但输入未给出该编码映射；应依据明确映射选择报表类型，避免误删或错配营业收入。
跳过因子：NiobiumTantalumPriceExposure；ReviewBlocked: `statement_type` 的枚举含义与合并范围映射未提供依据，代码按报告期数量最多并字典序选择一个 statement_type 属于猜测，可能误选错误合并口径，导致 oper_rev 和收入占比错误；应使用声明/一致的合并范围映射，或将此作为必要映射缺失处理，不应自行猜测。
跳过因子：ThermalCoalContractExposure；ReviewBlocked: AShareSalesSegment 缺少公告日期字段，代码用营业收入公告日代替煤炭分部收入的可得时点，无法保证“按观察日实际公告时点”对齐；需补充分部公告时点映射或明确该代理。
跳过因子：TinPriceExposure；ReviewBlocked: AShareIncome 未按 statement_type 选择合并报表口径，同一报告期多口径 oper_rev 冲突时会被置缺失或分母错误；需补充 Wind statement_type 映射并筛选合并报表营业收入。

## Wind 取数：SilverTinPriceExposure
- SQL：SilverTinPriceExposure.sql
- AShareEODPrices：s_info_windcode、trade_dt、s_dq_adjclose
- AShareSalesSegment：s_info_windcode、report_period、s_segment_item、s_segment_itemcode、s_segment_sales、opdate
- AShareIncome：s_info_windcode、report_period、actual_ann_dt、ann_dt、statement_type、oper_rev、opdate
- AShareCalendar：trade_days
## SilverTinPriceExposure
来源研报：120_2094568328029679618_2456673327944855995.md
类型：逻辑构造
原文判断白银量价齐升推动利润高增，锡产量下滑部分拖累，矿业收并购扩张长期产能；个股差异来自白银和锡收入敞口。由于Wind目录无商品价格字段，使用银/锡收入敞口为正的矿企股票等权组合的20日收益率作为银/锡价格变化的日频代理，个股因子值为该代理收益乘以其银/锡收入占比，从而刻画同一商品价格冲击下不同收入敞口股票的非对称受益。
公式：`PEER_RET20(AShareEODPrices, SILVER_REVENUE_SHARE) * SILVER_REVENUE_SHARE + PEER_RET20(AShareEODPrices, TIN_REVENUE_SHARE) * TIN_REVENUE_SHARE`

公式输入变量：
- AShareEODPrices：每只股票日频收盘价（复权），单位元，观察日收盘可得；用于计算20日简单收益率，停牌或缺失按可得交易日对齐，不足20日返回缺失。
- SILVER_REVENUE_SHARE：每只股票最新财报披露的白银相关业务收入占营业收入比例，单位比例；观察日可得；由AShareSalesSegment按产品名称匹配白银相关项目计算，缺失则因子缺失。
- TIN_REVENUE_SHARE：每只股票最新财报披露的锡相关业务收入占营业收入比例，单位比例；观察日可得；由AShareSalesSegment按产品名称匹配锡相关项目计算，缺失则因子缺失。

算子定义：
- PEER_RET20：在每一观察日，对给定敞口字段（SILVER_REVENUE_SHARE或TIN_REVENUE_SHARE）大于0且AShareEODPrices有至少20个交易日历史的股票，计算各自20日简单收益率 P_t/P_{t-20}-1；对合格股票等权平均，得到该敞口组合的日频20日收益率；若合格股票数为0则返回缺失。min_periods=20；停牌或缺失按可得交易日对齐，不足20日不纳入组合。

研究对象：具备公式所需有效数据的股票
期间：日频输出；AShareEODPrices取观察日及前20个交易日；SILVER_REVENUE_SHARE和TIN_REVENUE_SHARE取观察日可得的最新财报期；2020-01-01前记录不读取，窗口不足返回缺失。
比较口径：横截面比较银/锡收入敞口乘以银/锡矿企等权组合20日收益率的加权值；基准为0，正值表示银/锡价格上涨的受益暴露。
定义指纹：a8f87da3ec85eb781c629d8a19980c297ece82819ec410d8e33327c004fd2499

通过方案 2
- 适用于白银、锡等金属矿企。
- 保留条件：白银、锡价格日频
- 保留条件：公司矿产银/锡产量和成本
- 保留条件：收并购是事件但需保留
- 解除限制：解除兴业银锡单一案例限制
- 解除限制：不限定市场
- 调整：原计划使用白银/锡日频价格，但Wind目录无商品价格表；改为使用银/锡收入敞口为正的矿企股票等权组合的20日收益率作为商品价格变化的日频代理，保留收入占比作为个股敞口，经济机制不变。

原文依据：
- Markdown 原文第 835 行到第 835 行：公司发布 2026 年半年度报告。2026 年上半年实现营业收入 42.8 亿元，同比+73.1%，归母净利润 22.6 亿元，同比+184%，扣非归母净利润 18.2 亿元，同比+127%；2026 年二季度实现营业收入 21.5 亿元，同比+62.6%，环比+1.03%，归母净利润 9.25 亿元，同比+120%，环比-30.8%，扣非归母净利润 9.25 亿元，同比+117%，环比+3.9%。 
- Markdown 原文第 837 行到第 837 行：上半年矿产银产量同比增长，矿产锡产量同比下滑。 
- Markdown 原文第 839 行到第 839 行：上半年公司持续推进矿业板块收并购。 
- Markdown 原文第 841 行到第 841 行：投资建议：考虑公司未来各矿产产能持续扩张，我们预计公司 2026-2028 年营业收入分别为 95.3/98.7/129.2 亿元，归母净利润分别为 44.3/46.2/61.9 亿元，对应 PE 分别为 16.7/16.0/11.9 倍。维持“买入”评级。 

补充假设/待确认：
- Wind目录无商品价格表，因此以银/锡收入敞口为正的矿企股票等权组合的20日收益率作为银/锡价格变化的日频代理；该代理受股票市场整体波动影响，可能引入噪声。
- 银/锡收入占比取观察日可得的最新财报期，由AShareSalesSegment按产品名称匹配白银/锡相关项目计算；未披露或无法匹配视为缺失，不插补。
- 组合内股票需有至少20个交易日价格历史，不足20日不纳入组合；若某日组合无合格股票，则该日因子缺失。
- 不将案例公司、行业或指数成分作为筛选条件；所有具备所需数据的股票按统一规则计算。
- 2020-01-01之前的原始记录不读取，窗口或基期不足时保留缺失。

代码：SilverTinPriceExposure.py

