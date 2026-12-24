SELECT
    w.s_info_windcode AS "s_info_windcode",
    w.est_dt AS "est_dt",
    w.benchmark_yr AS "benchmark_yr",
    w.rolling_type AS "rolling_type",
    w.est_eps AS "est_eps"
FROM AShareConsensusRollingData w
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
