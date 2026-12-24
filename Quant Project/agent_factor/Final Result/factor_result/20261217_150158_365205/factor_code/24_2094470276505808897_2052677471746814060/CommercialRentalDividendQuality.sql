SELECT
    w.s_info_windcode AS "s_info_windcode",
    w.trade_dt AS "trade_dt",
    w.s_dq_close AS "s_dq_close"
FROM AShareEODPrices w
WHERE w.trade_dt >= '20200101';

SELECT
    w.s_info_windcode AS "s_info_windcode",
    w.report_period AS "report_period",
    w.ann_dt AS "ann_dt",
    w.ex_dt AS "ex_dt",
    w.cash_dvd_per_sh_pre_tax AS "cash_dvd_per_sh_pre_tax",
    w.s_div_progress AS "s_div_progress",
    w.is_changed AS "is_changed"
FROM AShareDividend w
WHERE w.ann_dt >= '20200101';

SELECT
    w.s_info_windcode AS "s_info_windcode",
    w.report_period AS "report_period",
    w.statement_type AS "statement_type",
    w.actual_ann_dt AS "actual_ann_dt",
    w.opdate AS "opdate",
    w.net_cash_flows_oper_act AS "net_cash_flows_oper_act"
FROM AShareCashFlow w
WHERE w.actual_ann_dt >= '20200101';

SELECT
    w.s_info_windcode AS "s_info_windcode",
    w.report_period AS "report_period",
    w.statement_type AS "statement_type",
    w.actual_ann_dt AS "actual_ann_dt",
    w.opdate AS "opdate",
    w.net_profit_excl_min_int_inc AS "net_profit_excl_min_int_inc",
    w.tot_oper_rev AS "tot_oper_rev"
FROM AShareIncome w
WHERE w.actual_ann_dt >= '20200101';

SELECT
    w.s_info_windcode AS "s_info_windcode",
    w.report_period AS "report_period",
    w.s_segment_item AS "s_segment_item",
    w.s_segment_itemcode AS "s_segment_itemcode",
    w.s_segment_sales AS "s_segment_sales"
FROM AShareSalesSegment w
WHERE w.report_period >= '20200101';

SELECT
    w.trade_days AS "trade_days"
FROM AShareCalendar w
WHERE w.trade_days >= '20200101'
