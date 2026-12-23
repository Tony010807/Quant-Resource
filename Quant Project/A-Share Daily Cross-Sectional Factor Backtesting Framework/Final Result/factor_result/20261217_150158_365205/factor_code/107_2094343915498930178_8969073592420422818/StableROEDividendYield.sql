SELECT
    w.s_info_windcode AS "s_info_windcode",
    w.trade_dt AS "trade_dt",
    w.s_dq_close AS "s_dq_close"
FROM AShareEODPrices w
WHERE w.trade_dt >= '20200101';

SELECT
    w.s_info_windcode AS "s_info_windcode",
    w.ex_dt AS "ex_dt",
    w.cash_dvd_per_sh_pre_tax AS "cash_dvd_per_sh_pre_tax",
    w.s_div_progress AS "s_div_progress"
FROM AShareDividend w
WHERE w.ex_dt >= '20200101';

SELECT
    w.s_info_windcode AS "s_info_windcode",
    w.report_period AS "report_period",
    w.statement_type AS "statement_type",
    w.s_fa_roe_ttm AS "s_fa_roe_ttm"
FROM AShareTTMAndMRQ w
WHERE w.report_period >= '20200101';

SELECT
    w.s_info_windcode AS "s_info_windcode",
    w.report_period AS "report_period",
    w.s_stm_actual_issuingdate AS "s_stm_actual_issuingdate"
FROM AShareIssuingDatePredict w
WHERE w.s_stm_actual_issuingdate >= '20200101';

SELECT
    w.trade_days AS "trade_days"
FROM AShareCalendar w
WHERE w.trade_days >= '20200101'
