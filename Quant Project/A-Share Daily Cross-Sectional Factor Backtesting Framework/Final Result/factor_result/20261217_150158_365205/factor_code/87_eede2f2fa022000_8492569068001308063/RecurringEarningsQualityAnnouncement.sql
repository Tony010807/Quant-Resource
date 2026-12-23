SELECT
    w.s_info_windcode AS "s_info_windcode",
    w.report_period AS "report_period",
    w.s_stm_actual_issuingdate AS "s_stm_actual_issuingdate",
    w.s_stm_correct_num AS "s_stm_correct_num",
    w.opdate AS "opdate"
FROM AShareIssuingDatePredict w;

SELECT
    w.s_info_windcode AS "s_info_windcode",
    w.report_period AS "report_period",
    w.ann_dt AS "ann_dt",
    w.s_fa_deductedprofit AS "s_fa_deductedprofit",
    w.opdate AS "opdate"
FROM AShareFinancialIndicator w;

SELECT
    w.s_info_windcode AS "s_info_windcode",
    w.report_period AS "report_period",
    w.actual_ann_dt AS "actual_ann_dt",
    w.ann_dt AS "ann_dt",
    w.statement_type AS "statement_type",
    w.net_profit_excl_min_int_inc AS "net_profit_excl_min_int_inc",
    w.opdate AS "opdate"
FROM AShareIncome w;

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
