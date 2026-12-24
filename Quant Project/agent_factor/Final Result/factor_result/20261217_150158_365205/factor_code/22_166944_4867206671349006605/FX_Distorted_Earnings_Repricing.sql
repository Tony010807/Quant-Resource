SELECT
    w.s_info_windcode AS "s_info_windcode",
    w.report_period AS "report_period",
    w.statement_type AS "statement_type",
    w.ann_dt AS "ann_dt",
    w.actual_ann_dt AS "actual_ann_dt",
    w.opdate AS "opdate",
    w.net_profit_excl_min_int_inc AS "net_profit_excl_min_int_inc"
FROM AShareIncome w
WHERE w.actual_ann_dt >= '20200101';

SELECT
    w.s_info_windcode AS "s_info_windcode",
    w.report_period AS "report_period",
    w.statement_typecode AS "statement_typecode",
    w.ann_dt AS "ann_dt",
    w.opdate AS "opdate",
    w.s_stmnote_exch AS "s_stmnote_exch"
FROM AShareFinancialExpense w
WHERE w.ann_dt >= '20200101';

SELECT
    w.s_info_windcode AS "s_info_windcode",
    w.report_period AS "report_period",
    w.ann_dt AS "ann_dt",
    w.opdate AS "opdate",
    w.s_stm_predict_issuingdate AS "s_stm_predict_issuingdate",
    w.s_stm_actual_issuingdate AS "s_stm_actual_issuingdate",
    w.s_stm_correct_issuingdate AS "s_stm_correct_issuingdate",
    w.s_stm_correct_num AS "s_stm_correct_num"
FROM AShareIssuingDatePredict w
WHERE w.s_stm_actual_issuingdate >= '20200101';

SELECT
    w.s_info_windcode AS "s_info_windcode",
    w.trade_dt AS "trade_dt",
    w.s_dq_adjclose AS "s_dq_adjclose",
    w.s_dq_tradestatus AS "s_dq_tradestatus"
FROM AShareEODPrices w
WHERE w.trade_dt >= '20200101';

SELECT
    w.trade_days AS "trade_days"
FROM AShareCalendar w
WHERE w.trade_days >= '20200101'
