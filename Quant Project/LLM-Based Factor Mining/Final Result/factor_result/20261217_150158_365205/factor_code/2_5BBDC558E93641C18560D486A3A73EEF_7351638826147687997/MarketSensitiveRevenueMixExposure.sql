SELECT
    w.s_info_windcode AS "s_info_windcode",
    w.report_period AS "report_period",
    w.ann_dt AS "ann_dt",
    w.actual_ann_dt AS "actual_ann_dt",
    w.statement_type AS "statement_type",
    w.opdate AS "opdate",
    w.net_inc_sec_trading_brok_bus AS "net_inc_sec_trading_brok_bus",
    w.plus_net_invest_inc AS "plus_net_invest_inc",
    w.net_int_inc AS "net_int_inc",
    w.oper_rev AS "oper_rev"
FROM AShareIncome w
WHERE w.actual_ann_dt >= '20200101';

SELECT
    w.s_info_windcode AS "s_info_windcode",
    w.trade_dt AS "trade_dt",
    w.s_dq_pctchange AS "s_dq_pctchange"
FROM AShareEODPrices w
WHERE w.trade_dt >= '20200101';

SELECT
    w.trade_days AS "trade_days"
FROM AShareCalendar w
WHERE w.trade_days >= '20200101'
