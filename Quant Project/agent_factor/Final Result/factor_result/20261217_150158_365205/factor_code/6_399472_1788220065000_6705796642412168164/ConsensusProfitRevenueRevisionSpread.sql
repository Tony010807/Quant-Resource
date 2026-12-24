SELECT
    w.s_info_windcode AS "s_info_windcode",
    w.est_dt AS "est_dt",
    w.est_report_dt AS "est_report_dt",
    w.s_est_yeartype AS "s_est_yeartype",
    w.main_bus_inc_avg AS "main_bus_inc_avg",
    w.net_profit_avg AS "net_profit_avg",
    w.num_est_inst AS "num_est_inst"
FROM AShareConsensusData w
WHERE w.est_dt >= '20200101';

SELECT
    w.trade_days AS "trade_days"
FROM AShareCalendar w
WHERE w.trade_days >= '20200101'
