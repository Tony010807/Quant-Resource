# 因子提取结果

投资逻辑研究假设及配套 SQL、Python 代码。

代码已通过生成校验，实际计算和回测在后续阶段执行。

来源研报：120_2094303801908277249_8592268315517760229.md
状态：failed

未完成阶段：generate_python；ValueError: {"stage": "code", "error": "事件状态仅用 seo_dt 窗口判断，未用 ann_dt/first_ann_date 限制观察日不早于事件公告可得日，可能在公告前提前激活事件而产生未来数据；应按观察日可得信息，要求事件公告日或首次公告日不晚于观察日后再判断窗口。；事件识别仅靠关键词包含且完全忽略 progress，未排除“未完成/终止/未出售”等否定或未完成状态，可能把未完成或非置出事件纳入；应结合 progress/event 状态校验已完成置出并排除否定/终止表述。；事件活跃判断与财务数值非空绑定：inc_agg 先丢弃 net_profit 缺失记录，若期后财报已披露但净利润缺失，代码会置 event_active=0、factor=0，而定义要求事件仍为 1、因子缺失；应独立判断期后财报是否已披露，再单独处理净利润缺失。；非事件股票在 mkt_cap 为 NaN 或非正时仍被赋值为 0；定义规定市值缺失或非正则因子缺失，应统一将无效市值对应日期的因子置为 NaN 或剔除该证券记录，而不是因 EVENT_INDICATOR=0 输出 0。", "evaluation": {"static_warnings": [], "attempts": 3, "review": {"errors": ["事件状态仅用 seo_dt 窗口判断，未用 ann_dt/first_ann_date 限制观察日不早于事件公告可得日，可能在公告前提前激活事件而产生未来数据；应按观察日可得信息，要求事件公告日或首次公告日不晚于观察日后再判断窗口。", "事件识别仅靠关键词包含且完全忽略 progress，未排除“未完成/终止/未出售”等否定或未完成状态，可能把未完成或非置出事件纳入；应结合 progress/event 状态校验已完成置出并排除否定/终止表述。", "事件活跃判断与财务数值非空绑定：inc_agg 先丢弃 net_profit 缺失记录，若期后财报已披露但净利润缺失，代码会置 event_active=0、factor=0，而定义要求事件仍为 1、因子缺失；应独立判断期后财报是否已披露，再单独处理净利润缺失。", "非事件股票在 mkt_cap 为 NaN 或非正时仍被赋值为 0；定义规定市值缺失或非正则因子缺失，应统一将无效市值对应日期的因子置为 NaN 或剔除该证券记录，而不是因 EVENT_INDICATOR=0 输出 0。"], "warnings": [], "mapping": []}}}
跳过因子：PerformanceCompensationShortfallRisk；WindFieldsUnmapped: 无法按原机制构造可计算因子：Wind 目录缺少并购业绩承诺约定净利润、对应承诺期经审计实际归母净利润及业绩承诺补偿金额的结构化字段；AShareMajorEvent 仅有事件文本或类型代码，不能提供缺口或补偿金额，AShareRestructuringEvents.estimatednetprofit 是预测净利润而非业绩承诺或实际净利润。若仅用事件是否发生构造 0/1 信号，会丢失原文强调的补偿/缺口相对市值规模这一核心风险暴露，且无法形成有经济依据的日频截面差异，因此拒绝。
跳过因子：PrivatePlacementAcquisitionScale；ReviewBlocked: 事件识别和活跃状态没有按定义使用 AShareRestructuringEvents 的 progress、is_m_a、type、purpose 等字段，无法区分定增/资产注入收购与非收购重组，也无法在完成/终止/取消时结束事件；需先补齐 Wind 进度/类型/用途枚举映射并按公告可得版本判断。
本次没有成功提取到此研报的因子。

