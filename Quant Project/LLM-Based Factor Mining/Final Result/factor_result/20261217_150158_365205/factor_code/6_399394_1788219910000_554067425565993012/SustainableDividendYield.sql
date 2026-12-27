SELECT
    w.s_info_windcode AS "s_info_windcode",
    w.cash_dvd_per_sh_pre_tax AS "cash_dvd_per_sh_pre_tax",
    w.report_period AS "report_period",
    w.ann_dt AS "ann_dt",
    w.ex_dt AS "ex_dt",
    w.crncy_code AS "crncy_code",
    w.s_div_progress AS "s_div_progress"
FROM AShareDividend w
WHERE w.ex_dt >= '20200101';

SELECT
    w.s_info_windcode AS "s_info_windcode",
    w.trade_dt AS "trade_dt",
    w.s_dq_close AS "s_dq_close",
    w.s_dq_tradestatus AS "s_dq_tradestatus",
    w.crncy_code AS "crncy_code"
FROM AShareEODPrices w
WHERE w.trade_dt >= '20200101';

SELECT
    w.s_info_windcode AS "s_info_windcode",
    w.report_period AS "report_period",
    w.ann_dt AS "ann_dt",
    w.s_fa_eps_basic AS "s_fa_eps_basic",
    w.s_fa_ocfps AS "s_fa_ocfps",
    w.crncy_code AS "crncy_code",
    w.opdate AS "opdate"
FROM AShareFinancialIndicator w
WHERE w.ann_dt >= '20200101';

SELECT
    w.trade_days AS "trade_days"
FROM AShareCalendar w
WHERE w.trade_days >= '20200101'
