SELECT
    w.s_info_windcode AS "s_info_windcode",
    w.trade_dt AS "trade_dt",
    w.s_dq_pctchange AS "s_dq_pctchange",
    w.s_dq_adjclose AS "s_dq_adjclose",
    w.s_dq_tradestatus AS "s_dq_tradestatus"
FROM AShareEODPrices w
WHERE w.trade_dt >= '20200101';

SELECT
    w.s_info_windcode AS "s_info_windcode",
    w.wind_ind_code AS "wind_ind_code",
    w.entry_dt AS "entry_dt",
    w.remove_dt AS "remove_dt",
    w.cur_sign AS "cur_sign"
FROM AShareIndustriesClass w;

SELECT
    w.industriescode AS "industriescode",
    w.industriesname AS "industriesname"
FROM AShareIndustriesCode w;

SELECT
    w.s_info_windcode AS "s_info_windcode",
    w.ann_dt AS "ann_dt",
    w.report_period AS "report_period",
    w.statement_type AS "statement_type",
    w.npl_ratio AS "npl_ratio",
    w.npl_provision_coverage AS "npl_provision_coverage",
    w.opdate AS "opdate"
FROM AShareBankIndicator w
WHERE w.ann_dt >= '20200101';

SELECT
    w.trade_days AS "trade_days"
FROM AShareCalendar w
WHERE w.trade_days >= '20200101'
