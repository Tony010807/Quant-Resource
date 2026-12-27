SELECT
    w.s_info_windcode AS "s_info_windcode",
    w.trade_dt AS "trade_dt",
    w.buy_value_small_order AS "buy_value_small_order",
    w.buy_value_med_order AS "buy_value_med_order",
    w.sell_value_small_order AS "sell_value_small_order",
    w.sell_value_med_order AS "sell_value_med_order"
FROM AShareMoneyflow w
WHERE w.trade_dt >= '20200101';

SELECT
    w.s_info_windcode AS "s_info_windcode",
    w.trade_dt AS "trade_dt",
    w.s_dq_amount AS "s_dq_amount"
FROM AShareEODPrices w
WHERE w.trade_dt >= '20200101';

SELECT
    w.trade_days AS "trade_days"
FROM AShareCalendar w
WHERE w.trade_days >= '20200101'
