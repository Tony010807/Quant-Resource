SELECT
    w.s_info_windcode AS "s_info_windcode",
    w.report_period AS "report_period",
    w.statement_type AS "statement_type",
    w.ann_dt AS "ann_dt",
    w.actual_ann_dt AS "actual_ann_dt",
    w.net_profit_excl_min_int_inc AS "net_profit_excl_min_int_inc",
    w.net_profit_after_ded_nr_lp AS "net_profit_after_ded_nr_lp"
FROM AShareIncome w
WHERE w.actual_ann_dt >= '20200101';

SELECT
    w.s_info_windcode AS "s_info_windcode",
    w.trade_dt AS "trade_dt",
    w.s_val_mv AS "s_val_mv"
FROM AShareEODDerivativeIndicator w
WHERE w.trade_dt >= '20200101';

SELECT
    w.trade_days AS "trade_days"
FROM AShareCalendar w
WHERE w.trade_days >= '20200101'
