SELECT
    w.s_info_windcode AS "s_info_windcode",
    w.net_handling_chrg_comm_inc AS "net_handling_chrg_comm_inc",
    w.oper_rev AS "oper_rev",
    w.report_period AS "report_period",
    w.statement_type AS "statement_type",
    w.ann_dt AS "ann_dt",
    w.opdate AS "opdate"
FROM AShareIncome w
WHERE w.ann_dt >= '20200101';

SELECT
    w.s_info_windcode AS "s_info_windcode",
    w.trade_dt AS "trade_dt",
    w.s_dq_amount AS "s_dq_amount"
FROM AShareEODPrices w
WHERE w.trade_dt >= '20200101';

SELECT
    w.s_info_windcode AS "s_info_windcode",
    w.trade_dt AS "trade_dt",
    w.s_dq_mv AS "s_dq_mv"
FROM AShareEODDerivativeIndicator w
WHERE w.trade_dt >= '20200101';

SELECT
    w.trade_days AS "trade_days"
FROM AShareCalendar w
WHERE w.trade_days >= '20200101'
