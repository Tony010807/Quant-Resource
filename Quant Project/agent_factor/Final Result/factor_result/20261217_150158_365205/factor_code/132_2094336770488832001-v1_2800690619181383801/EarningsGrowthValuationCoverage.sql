SELECT
    w.s_info_windcode AS "s_info_windcode",
    w.est_dt AS "est_dt",
    w.est_report_dt AS "est_report_dt",
    w.s_est_yeartype AS "s_est_yeartype",
    w.consen_data_cycle_typ AS "consen_data_cycle_typ",
    w.eps_avg AS "eps_avg"
FROM AShareConsensusData w
WHERE w.est_dt >= '20200101';

SELECT
    w.s_info_windcode AS "s_info_windcode",
    w.trade_dt AS "trade_dt",
    w.s_dq_close AS "s_dq_close"
FROM AShareEODPrices w
WHERE w.trade_dt >= '20200101';

SELECT
    w.trade_days AS "trade_days"
FROM AShareCalendar w
WHERE w.trade_days >= '20200101'
