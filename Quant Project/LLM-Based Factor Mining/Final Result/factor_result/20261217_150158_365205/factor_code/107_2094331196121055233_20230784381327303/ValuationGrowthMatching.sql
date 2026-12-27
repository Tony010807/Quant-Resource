SELECT
    w.s_info_windcode AS "s_info_windcode",
    w.trade_dt AS "trade_dt",
    w.s_val_pb_new AS "s_val_pb_new"
FROM AShareEODDerivativeIndicator w
WHERE w.trade_dt >= '20200101';

SELECT
    w.s_info_windcode AS "s_info_windcode",
    w.est_dt AS "est_dt",
    w.est_report_dt AS "est_report_dt",
    w.consen_data_cycle_typ AS "consen_data_cycle_typ",
    w.s_est_yeartype AS "s_est_yeartype",
    w.net_profit_avg AS "net_profit_avg"
FROM AShareConsensusData w
WHERE w.est_dt >= '20200101';

SELECT
    w.trade_days AS "trade_days"
FROM AShareCalendar w
WHERE w.trade_days >= '20200101'
