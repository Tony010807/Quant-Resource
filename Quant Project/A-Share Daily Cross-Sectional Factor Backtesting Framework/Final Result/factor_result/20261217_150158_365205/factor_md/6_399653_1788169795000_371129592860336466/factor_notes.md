# 因子提取结果

投资逻辑研究假设及配套 SQL、Python 代码。

代码已通过生成校验，实际计算和回测在后续阶段执行。

来源研报：6_399653_1788169795000_371129592860336466.md
状态：failed

未完成阶段：generate_python；ValueError: {"stage": "code", "error": "分部与事件的主题匹配把 VC、均热板、均温板、vapor chamber、液冷板 等散热词单独视为命中，未强制要求同时出现光模块/光通信/optical 语境，会把手机/消费电子/汽车等非光模块散热分部或公告纳入，违反“仅明确光模块 VC/散热组件”口径；应要求所有散热词均与光模块/光通信语境共同出现，或仅保留明确光模块 VC/均热板等组合。；AShareMajorEvent 在 s_event_anncedate 缺失时用 s_event_hapdate 作为事件日期，s_event_hapdate 是事件发生日而非公告/披露日，可能把尚未公告的事件提前计入，造成未来数据；应仅使用公告/披露日期，缺失则不计入。；AShareAnnInf 使用 n_info_ftxt 全文参与关键词匹配，而定义要求标题/摘要匹配，全文会引入正文中的非事件表述导致过度计入；应仅用标题和摘要字段，或明确限定为标题/摘要口径。；事件关键词“认证”和“入股/参股/合资”未要求客户/下游光模块客户语境，会把 ISO 认证、一般股权投资或非客户合资计入，偏离“customer certification / customer equity/JV binding”；应增加客户/下游客户或光模块客户绑定条件，或收窄关键词。", "evaluation": {"static_warnings": [], "attempts": 3, "review": {"errors": ["分部与事件的主题匹配把 VC、均热板、均温板、vapor chamber、液冷板 等散热词单独视为命中，未强制要求同时出现光模块/光通信/optical 语境，会把手机/消费电子/汽车等非光模块散热分部或公告纳入，违反“仅明确光模块 VC/散热组件”口径；应要求所有散热词均与光模块/光通信语境共同出现，或仅保留明确光模块 VC/均热板等组合。", "AShareMajorEvent 在 s_event_anncedate 缺失时用 s_event_hapdate 作为事件日期，s_event_hapdate 是事件发生日而非公告/披露日，可能把尚未公告的事件提前计入，造成未来数据；应仅使用公告/披露日期，缺失则不计入。", "AShareAnnInf 使用 n_info_ftxt 全文参与关键词匹配，而定义要求标题/摘要匹配，全文会引入正文中的非事件表述导致过度计入；应仅用标题和摘要字段，或明确限定为标题/摘要口径。", "事件关键词“认证”和“入股/参股/合资”未要求客户/下游光模块客户语境，会把 ISO 认证、一般股权投资或非客户合资计入，偏离“customer certification / customer equity/JV binding”；应增加客户/下游客户或光模块客户绑定条件，或收窄关键词。"], "warnings": [], "mapping": []}}}
未完成阶段：generate_python；ValueError: {"stage": "static", "error": "第 404 行 merge_asof 右表需要按 'trade_date' 全局升序。请在参数中显式使用 .sort_values('trade_date', kind='stable')，证券、报告期等分组列不能排在时间键之前。"}
未完成阶段：generate_python；ValueError: {"stage": "code", "error": "AShareIncome 的 statement_type 未参与筛选，同一报告期存在合并报表、母公司报表等多套口径时会被误判为多个不同总收入并将因子置为缺失；应先按定义选择与分部收入口径一致的报表类型（如合并报表）再去重，而不是因多值直接置空。；将非交易日公告顺延到下一交易日计入事件数，改变了“公告日当天计数”的算子口径；应仅按公告日是否落在 A 股交易日进行计数，非交易日公告不应顺延，否则会改变 20 日滚动和值。", "evaluation": {"static_warnings": [], "attempts": 3, "review": {"errors": ["AShareIncome 的 statement_type 未参与筛选，同一报告期存在合并报表、母公司报表等多套口径时会被误判为多个不同总收入并将因子置为缺失；应先按定义选择与分部收入口径一致的报表类型（如合并报表）再去重，而不是因多值直接置空。", "将非交易日公告顺延到下一交易日计入事件数，改变了“公告日当天计数”的算子口径；应仅按公告日是否落在 A 股交易日进行计数，非交易日公告不应顺延，否则会改变 20 日滚动和值。"], "warnings": [], "mapping": []}}}
跳过因子：LiquidCoolingSystemOrderConversion；ReviewBlocked: AShareIncome 未按 statement_type 区分合并/母公司/单季等报表口径，仅按 (instrument, report_period, ann_dt) 以营收金额取最大值去重，可能选中非合并或单季口径，导致“同一报告期总营收”分母失真；应按财报口径字段选取合并（全期）报表口径，若口径编码无可靠映射依据应报 [MAPPING]，不要用金额大小臆测。
跳过因子：TIMInterfaceMaterialUpgrade；ReviewBlocked: statement_type 编码含义未知：代码按 statement_type 排序取第一个作为合并报表，这是对编码的猜测。若编码顺序与假设不符（如母公司报表排在前面），总收入会取错，导致因子值错误。应使用更稳健的口径选择方式（如取总收入最大的口径，或使用已知的合并报表编码），不应猜测编码含义。
本次没有成功提取到此研报的因子。

