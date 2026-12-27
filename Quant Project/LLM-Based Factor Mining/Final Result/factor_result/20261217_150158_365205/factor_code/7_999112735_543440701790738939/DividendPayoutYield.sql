SELECT
    w.s_info_windcode AS "s_info_windcode",
    w.report_period AS "report_period",
    w.ann_dt AS "ann_dt",
    w.s_div_prelandate AS "s_div_prelandate",
    w.ex_dt AS "ex_dt",
    w.s_div_progress AS "s_div_progress",
    w.cash_dvd_per_sh_pre_tax AS "cash_dvd_per_sh_pre_tax",
    w.cash_dvd_per_sh_after_tax AS "cash_dvd_per_sh_after_tax"
FROM AShareDividend w
WHERE w.ann_dt >= '20200101';

SELECT
    w.s_info_windcode AS "s_info_windcode",
    w.trade_dt AS "trade_dt",
    w.s_dq_close AS "s_dq_close",
    w.s_dq_adjclose AS "s_dq_adjclose"
FROM AShareEODPrices w
WHERE w.trade_dt >= '20200101';

SELECT
    w.s_info_windcode AS "s_info_windcode",
    w.report_period AS "report_period",
    w.ann_dt AS "ann_dt",
    w.s_fa_eps_basic AS "s_fa_eps_basic"
FROM AShareFinancialIndicator w
WHERE w.ann_dt >= '20200101';

SELECT
    w.trade_days AS "trade_days"
FROM AShareCalendar w
WHERE w.trade_days >= '20200101'
