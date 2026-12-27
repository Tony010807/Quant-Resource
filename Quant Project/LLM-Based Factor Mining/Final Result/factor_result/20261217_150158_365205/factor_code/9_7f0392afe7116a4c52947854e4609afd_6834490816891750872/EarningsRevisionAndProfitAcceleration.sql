SELECT
    w.s_info_windcode AS "s_info_windcode",
    w.est_dt AS "est_dt",
    w.opdate AS "opdate",
    w.est_report_dt AS "est_report_dt",
    w.s_est_yeartype AS "s_est_yeartype",
    w.eps_avg AS "eps_avg",
    w.opmode AS "opmode"
FROM AShareConsensusData w
WHERE w.est_dt >= '20200101';

SELECT
    w.s_info_windcode AS "s_info_windcode",
    w.report_period AS "report_period",
    w.statement_type AS "statement_type",
    w.ann_dt AS "ann_dt",
    w.actual_ann_dt AS "actual_ann_dt",
    w.net_profit_excl_min_int_inc AS "net_profit_excl_min_int_inc",
    w.oper_rev AS "oper_rev",
    w.opdate AS "opdate",
    w.opmode AS "opmode"
FROM AShareIncome w
WHERE w.ann_dt >= '20200101';

SELECT
    w.trade_days AS "trade_days"
FROM AShareCalendar w
WHERE w.trade_days >= '20200101'
