SELECT
    w.s_info_windcode AS "s_info_windcode",
    w.ann_dt AS "ann_dt",
    w.dvd_ann_dt AS "dvd_ann_dt",
    w.s_div_prelandate AS "s_div_prelandate",
    w.s_div_preanndt AS "s_div_preanndt",
    w.s_div_smtgdate AS "s_div_smtgdate",
    w.eqy_record_dt AS "eqy_record_dt",
    w.ex_dt AS "ex_dt",
    w.dvd_payout_dt AS "dvd_payout_dt",
    w.report_period AS "report_period",
    w.cash_dvd_per_sh_pre_tax AS "cash_dvd_per_sh_pre_tax",
    w.cash_dvd_per_sh_after_tax AS "cash_dvd_per_sh_after_tax",
    w.s_div_bonusrate AS "s_div_bonusrate",
    w.s_div_conversedrate AS "s_div_conversedrate",
    w.s_div_progress AS "s_div_progress",
    w.s_div_object AS "s_div_object",
    w.memo AS "memo",
    w.s_div_change AS "s_div_change",
    w.is_changed AS "is_changed",
    w.crncy_code AS "crncy_code"
FROM AShareDividend w
WHERE w.ann_dt >= '20200101';

SELECT
    w.s_info_windcode AS "s_info_windcode",
    w.ann_dt AS "ann_dt",
    w.s_est_flstitle_inst AS "s_est_flstitle_inst",
    w.s_est_flsabstract_inst AS "s_est_flsabstract_inst"
FROM AShareCompanyfilings w
WHERE w.ann_dt >= '20200101';

SELECT
    w.s_info_windcode AS "s_info_windcode",
    w.trade_dt AS "trade_dt",
    w.s_dq_close AS "s_dq_close",
    w.s_dq_tradestatus AS "s_dq_tradestatus"
FROM AShareEODPrices w
WHERE w.trade_dt >= '20200101';

SELECT
    w.s_info_windcode AS "s_info_windcode",
    w.report_period AS "report_period",
    w.statement_type AS "statement_type",
    w.s_fa_netprofit_ttm AS "s_fa_netprofit_ttm",
    w.opdate AS "opdate"
FROM AShareTTMAndMRQ w
WHERE w.report_period >= '20200101';

SELECT
    w.s_info_windcode AS "s_info_windcode",
    w.report_period AS "report_period",
    w.s_stm_actual_issuingdate AS "s_stm_actual_issuingdate",
    w.s_stm_correct_issuingdate AS "s_stm_correct_issuingdate",
    w.s_stm_predict_issuingdate AS "s_stm_predict_issuingdate",
    w.ann_dt AS "ann_dt"
FROM AShareIssuingDatePredict w
WHERE w.ann_dt >= '20200101';

SELECT
    w.s_info_windcode AS "s_info_windcode",
    w.change_dt AS "change_dt",
    w.ann_dt AS "ann_dt",
    w.tot_shr AS "tot_shr",
    w.is_valid AS "is_valid",
    w.cur_sign AS "cur_sign"
FROM AShareCapitalization w
WHERE w.change_dt >= '20200101';

SELECT
    w.trade_days AS "trade_days"
FROM AShareCalendar w
WHERE w.trade_days >= '20200101'
