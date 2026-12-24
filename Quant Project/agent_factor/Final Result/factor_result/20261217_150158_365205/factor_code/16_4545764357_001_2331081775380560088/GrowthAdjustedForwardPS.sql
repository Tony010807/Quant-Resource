SELECT
    w.s_info_windcode AS "s_info_windcode",
    w.trade_dt AS "trade_dt",
    w.s_dq_close AS "s_dq_close"
FROM AShareEODPrices w
WHERE w.trade_dt >= '20200101';

SELECT
    w.s_info_windcode AS "s_info_windcode",
    w.change_dt AS "change_dt",
    w.ann_dt AS "ann_dt",
    w.tot_shr AS "tot_shr",
    w.is_valid AS "is_valid"
FROM AShareCapitalization w
WHERE w.change_dt >= '20200101';

SELECT
    w.s_info_windcode AS "s_info_windcode",
    w.est_dt AS "est_dt",
    w.est_report_dt AS "est_report_dt",
    w.s_est_yeartype AS "s_est_yeartype",
    w.consen_data_cycle_typ AS "consen_data_cycle_typ",
    w.main_bus_inc_avg AS "main_bus_inc_avg",
    w.opdate AS "opdate"
FROM AShareConsensusData w
WHERE w.est_dt >= '20200101';

SELECT
    w.trade_days AS "trade_days"
FROM AShareCalendar w
WHERE w.trade_days >= '20200101'
