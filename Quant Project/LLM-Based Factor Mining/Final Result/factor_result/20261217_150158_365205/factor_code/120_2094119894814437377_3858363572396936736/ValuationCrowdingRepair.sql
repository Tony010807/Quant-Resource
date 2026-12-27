SELECT
    w.s_info_windcode AS "s_info_windcode",
    w.trade_dt AS "trade_dt",
    w.s_val_pe_ttm AS "s_val_pe_ttm",
    w.s_val_pb_new AS "s_val_pb_new",
    w.s_dq_turn AS "s_dq_turn"
FROM AShareEODDerivativeIndicator w
WHERE w.trade_dt >= '20200101';

SELECT
    w.trade_days AS "trade_days"
FROM AShareCalendar w
WHERE w.trade_days >= '20200101'
