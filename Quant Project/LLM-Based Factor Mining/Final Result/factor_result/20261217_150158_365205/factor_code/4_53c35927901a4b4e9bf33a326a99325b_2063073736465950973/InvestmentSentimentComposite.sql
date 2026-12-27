SELECT
    w.s_info_windcode AS "s_info_windcode",
    w.trade_dt AS "trade_dt",
    w.s_dq_adjclose AS "s_dq_adjclose"
FROM AShareEODPrices w
WHERE w.trade_dt >= '20200101';

SELECT
    w.s_info_windcode AS "s_info_windcode",
    w.trade_dt AS "trade_dt",
    w.s_dq_turn AS "s_dq_turn",
    w.s_dq_mv AS "s_dq_mv"
FROM AShareEODDerivativeIndicator w
WHERE w.trade_dt >= '20200101';

SELECT
    w.s_info_windcode AS "s_info_windcode",
    w.ann_dt AS "ann_dt",
    w.report_period AS "report_period",
    w.net_profit_excl_min_int_inc AS "net_profit_excl_min_int_inc"
FROM AShareProfitExpress w
WHERE w.ann_dt >= '20200101';

SELECT
    w.s_info_windcode AS "s_info_windcode",
    w.est_dt AS "est_dt",
    w.est_report_dt AS "est_report_dt",
    w.net_profit_avg AS "net_profit_avg"
FROM AShareConsensusData w
WHERE w.est_dt >= '20200101';

SELECT
    w.s_info_windcode AS "s_info_windcode",
    w.trade_dt AS "trade_dt",
    w.buy_value_small_order AS "buy_value_small_order",
    w.buy_value_exlarge_order AS "buy_value_exlarge_order",
    w.buy_value_large_order AS "buy_value_large_order",
    w.buy_value_med_order AS "buy_value_med_order"
FROM AShareMoneyflow w
WHERE w.trade_dt >= '20200101';

SELECT
    w.trade_days AS "trade_days"
FROM AShareCalendar w
WHERE w.trade_days >= '20200101'
