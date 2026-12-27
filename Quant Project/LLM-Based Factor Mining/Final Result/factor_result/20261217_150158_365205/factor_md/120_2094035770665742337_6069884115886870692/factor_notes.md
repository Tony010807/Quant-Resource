# 因子提取结果

投资逻辑研究假设及配套 SQL、Python 代码。

代码已通过生成校验，实际计算和回测在后续阶段执行。

来源研报：120_2094035770665742337_6069884115886870692.md
状态：success


## Wind 取数：MajorContractOrderIntensity
- SQL：MajorContractOrderIntensity.sql
- AShareCompanyfilings：s_info_windcode、ann_dt、s_est_flstitle_inst、s_est_flsabstract_inst
- AShareEODDerivativeIndicator：s_info_windcode、trade_dt、s_val_mv
- AShareCalendar：trade_days
## MajorContractOrderIntensity
来源研报：120_2094035770665742337_6069884115886870692.md
类型：逻辑构造
原文判断在手订单增长和新签重大项目合同将支撑后续施工、收入确认及收入/毛利率改善。由于Wind目录缺少可稳定结构化提取的合同金额和公告时分，本因子改用近期重大合同/中标/订单公告条数作为订单获取活动强度的日频代理：单位市值对应的合格公告条数越多，代表公司近期新增订单获取活动相对自身规模越活跃，未来收入转化和盈利改善的潜在弹性越大。个股差异来自每只股票自身在60个交易日窗口内的合格公告计数及前收盘总市值，不使用行业、指数成分或固定公司名单。
公式：`safe_divide(sum(MAJOR_CONTRACT_ORDER_ANNOUNCEMENT_COUNT, 60), PREV_CLOSE_MARKET_CAP)`

公式输入变量：
- MAJOR_CONTRACT_ORDER_ANNOUNCEMENT_COUNT：个股在每个A股交易日生效的、经上游按公告标题或事件类型关键词识别并计数的重大合同/中标/订单公告条数，单位：条/日，日频；由AShareCompanyfilings/AShareMajorEvent的公告标题或事件内容及公告日期生成；公告日期次一交易日生效；识别关键词包括重大合同、中标、中标通知、订单、供货合同、采购合同、工程合同、销售合同等，剔除框架协议、意向、战略合作、终止、解除等非约束性公告；无合格公告且源覆盖时取0，源缺失时保留缺失。
- PREV_CLOSE_MARKET_CAP：个股观察日前一交易日收盘总市值，人民币元，日频；在观察日开盘前可得，用于将近期订单公告频次缩放为公司规模相对强度；前一交易日停牌、无收盘市值或市值非正时保留缺失，不向前填充。

算子定义：
- SAFE_DIVIDE：分母 PREV_CLOSE_MARKET_CAP 缺失或小于等于0时返回缺失；分子缺失时返回缺失；否则返回分子/分母；不做截尾、填充或行业调整。
- SUM：按股票分组，对观察日及前59个A股交易日共60日的 MAJOR_CONTRACT_ORDER_ANNOUNCEMENT_COUNT 求和；窗口为60个A股交易日，min_periods=60；若60日内任一必要交易日的事件计数缺失则返回缺失；若公告源覆盖该股该日且无合格公告，输入应为0并参与求和；不填充、不插值、不截尾。

研究对象：具备连续60个A股交易日重大合同/中标/订单公告事件计数覆盖和有效前收盘总市值的股票
期间：日频输出，以A股交易日为观察日；事件计数窗口为观察日及前59个A股交易日；公告按公告日期次一交易日生效；前收盘总市值取观察日前一交易日收盘；2020-01-01之前记录不读取；窗口不足60个交易日或公告源覆盖不足时保留缺失。
比较口径：比较观察日及前59个A股交易日经标题/事件类型识别的重大合同/中标/订单公告条数总和除以前一交易日收盘总市值；该比值越高，代表单位市值对应的近期重大订单公告强度越高，排序越靠前。仅在同一观察日具有完整60日事件计数覆盖和有效前收盘总市值的股票之间横向比较。
定义指纹：ef49b831174d08fe95953a28264b0ac359684ff6860bf9b686db9c56131396c5

通过方案 2
- 可推广到所有披露重大合同/中标公告的工程、设备、总包类公司：个股在获取订单上的差异形成同日可比信号；合同公告为日期明确事件，直接反映订单驱动，不依赖旧值沿用
- 保留条件：必须有可获取的重大合同/中标或订单公告
- 保留条件：订单须能真实转化为未来收入（工程施工/设备交付类业务口径）
- 解除限制：圣晖集成这一特定公司
- 解除限制：PCB/半导体特定下游
- 解除限制：2026H1特定时点与3.36亿元这一具体合同金额
- 调整：Plan 1 failed because Wind lacked structured NEW_CONTRACT_AMOUNT and announcement timestamps. This plan removes contract-amount extraction, replaces it with daily count of qualifying major contract/order announcements identified by announcement title or event-type keywords from AShareCompanyfilings/AShareMajorEvent, aligns each announcement to the next A-share trading day after its announcement date instead of using intraday timestamps, and keeps PREV_CLOSE_MARKET_CAP as the scale denominator. This preserves the order-intake-to-future-revenue mechanism but proxies amount with announcement frequency; limitations are recorded in assumptions.

原文依据：
- Markdown 原文第 19 行到第 19 行：在手订单稳健增长，PCB 重大项目落地支撑后续收入转化。截至 2026 年6 月底，公司在手订单余额 29.3 亿元（未含税），同比增长 4%。其中境内/境外订单分别为 13.6/15.7 亿元，境外占比 54%。公司 7 月签署庆鼎精密电子（淮安）厂房内装及动力机房一次配工程合同，合同金额 3.36亿元（未税），有望进一步补充 PCB 领域订单储备。随着公司坚持“国内外并重、以案件毛利率为优先考虑”的接单策略，叠加在手订单逐步进入施工及收入确认阶段，收入与毛利率均有望改善。 

补充假设/待确认：
- 原文使用在手订单余额、境外占比和单笔合同金额；Wind目录缺少可稳定结构化提取的合同金额和公告时分，因此本因子以合格公告条数作为订单获取活动强度的代理，不等同于合同金额或在手订单余额。
- 同等公告条数下，大额合同与小额合同无法区分；若一家公司签署一笔大额合同而另一家签署多笔小额合同，本代理可能产生误判，这是数据限制下的研究约定。
- 合格公告由上游基于公告标题或事件类型关键词识别，关键词规则可能产生误纳入或漏纳入；识别规则需在代码阶段固定，不按案例公司或行业调整。
- 公告日期次一交易日生效，不区分盘中或盘后公告，以避免依赖不可得的公告时分并降低前视偏差。
- 框架协议、意向书、无约束战略合作及终止/解除公告不作为有效订单事件。
- 用前收盘总市值作为规模分母是原文未给出的研究约定，用于将公告频次转为相对公司规模的强度；原文未指定该缩放方式。
- 60个A股交易日为近期订单获取活动的观察窗口，是研究约定；原文未指定该窗口长度。
- 合同公告不保证最终收入确认；合同取消、延期或执行不及预期会使代理信号失效，本因子不额外做净额调整。
- 缺失数据不填充、不插值，也不以案例公司数值替代；无合格公告但公告源覆盖完整时取0，公告源未覆盖时保留缺失。
- 不设置行业、指数成分或固定公司名单筛选；所有具备所需数据的股票按同一规则逐日计算。

代码：MajorContractOrderIntensity.py

