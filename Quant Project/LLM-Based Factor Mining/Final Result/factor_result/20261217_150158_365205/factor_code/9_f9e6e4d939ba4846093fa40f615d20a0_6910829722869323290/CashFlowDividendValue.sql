SELECT
    w.s_info_windcode AS "s_info_windcode",
    w.trade_dt AS "trade_dt",
    w.s_price_div_dps AS "s_price_div_dps",
    w.s_val_mv AS "s_val_mv"
FROM AShareEODDerivativeIndicator w
WHERE w.trade_dt >= '20200101';

SELECT
    w.s_info_windcode AS "s_info_windcode",
    w.report_period AS "report_period",
    w.ann_dt AS "ann_dt",
    w.statement_type AS "statement_type",
    w.net_cash_flows_oper_act AS "net_cash_flows_oper_act",
    w.cash_pay_acq_const_fiolta AS "cash_pay_acq_const_fiolta"
FROM AShareCashFlow w
WHERE w.ann_dt >= '20200101';

SELECT
    w.trade_days AS "trade_days"
FROM AShareCalendar w
WHERE w.trade_days >= '20200101'
