# 因子提取结果

投资逻辑研究假设及配套 SQL、Python 代码。

代码已通过生成校验，实际计算和回测在后续阶段执行。

来源研报：6_399703_1788215530000_1231569390014965435.md
状态：failed

未完成阶段：generate_python；ValueError: {"stage": "code", "error": "实现只保留 report_period 为 12-31 的年度分红并取单条最新年度 cash_dvd 作为 DIVIDEND_PER_SHARE_TTM，既未按“最新已公告TTM口径/累计拆单季”在观察日累计过去期间已宣告的每股现金分红，也会丢弃中期/半年度/特别分红以及仅宣告中期分红的股票，导致分红被低估或因子在有效分红股票上缺失。应按观察日已可得的分红事件累计 TTM 每股现金分红（按公告可得时间对齐），而非只取单条 12-31 年度记录。；分红去重按 (instrument, report_period, event_avail_date) 和 (instrument, event_avail_date) 取最后一条，会把同一报告期/同一公告日内相互独立的多笔分红（如年度分红加特别分红）合并为一条，进一步低估每股分红。应在同一可得时点对多笔已公告分红求和，仅对同一笔分红的版本修订（is_changed）取最新版本，而不是整体去重为单值。", "evaluation": {"static_warnings": [], "attempts": 3, "review": {"errors": ["实现只保留 report_period 为 12-31 的年度分红并取单条最新年度 cash_dvd 作为 DIVIDEND_PER_SHARE_TTM，既未按“最新已公告TTM口径/累计拆单季”在观察日累计过去期间已宣告的每股现金分红，也会丢弃中期/半年度/特别分红以及仅宣告中期分红的股票，导致分红被低估或因子在有效分红股票上缺失。应按观察日已可得的分红事件累计 TTM 每股现金分红（按公告可得时间对齐），而非只取单条 12-31 年度记录。", "分红去重按 (instrument, report_period, event_avail_date) 和 (instrument, event_avail_date) 取最后一条，会把同一报告期/同一公告日内相互独立的多笔分红（如年度分红加特别分红）合并为一条，进一步低估每股分红。应在同一可得时点对多笔已公告分红求和，仅对同一笔分红的版本修订（is_changed）取最新版本，而不是整体去重为单值。"], "warnings": [], "mapping": []}}}
本次没有成功提取到此研报的因子。

