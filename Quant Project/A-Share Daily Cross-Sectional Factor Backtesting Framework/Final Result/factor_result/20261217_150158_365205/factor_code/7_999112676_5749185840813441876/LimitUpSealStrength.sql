SELECT
    w.s_info_windcode AS "s_info_windcode",
    w.trade_dt AS "trade_dt",
    w.s_dq_open AS "s_dq_open",
    w.s_dq_high AS "s_dq_high",
    w.s_dq_low AS "s_dq_low",
    w.s_dq_close AS "s_dq_close",
    w.s_dq_preclose AS "s_dq_preclose",
    w.s_dq_pctchange AS "s_dq_pctchange",
    w.s_dq_amount AS "s_dq_amount",
    w.s_dq_adjfactor AS "s_dq_adjfactor",
    w.s_dq_tradestatus AS "s_dq_tradestatus"
FROM AShareEODPrices w
WHERE w.trade_dt >= '20200101';

SELECT
    w.s_info_windcode AS "s_info_windcode",
    w.trade_dt AS "trade_dt",
    w.up_down_limit_status AS "up_down_limit_status"
FROM AShareEODDerivativeIndicator w
WHERE w.trade_dt >= '20200101';

SELECT
    w.trade_days AS "trade_days"
FROM AShareCalendar w
WHERE w.trade_days >= '20200101'
