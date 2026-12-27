SELECT
    w.s_info_windcode AS "s_info_windcode",
    w.report_period AS "report_period",
    w.ann_dt AS "ann_dt",
    w.actual_ann_dt AS "actual_ann_dt",
    w.statement_type AS "statement_type",
    w.st_borrow AS "st_borrow",
    w.lt_borrow AS "lt_borrow",
    w.bonds_payable AS "bonds_payable",
    w.monetary_cap AS "monetary_cap",
    w.tot_shrhldr_eqy_incl_min_int AS "tot_shrhldr_eqy_incl_min_int"
FROM AShareBalanceSheet w
WHERE w.actual_ann_dt >= '20200101';

SELECT
    w.s_info_windcode AS "s_info_windcode",
    w.trade_dt AS "trade_dt",
    w.s_margin_purchwithborrowmoney AS "s_margin_purchwithborrowmoney",
    w.s_margin_repaymenttobroker AS "s_margin_repaymenttobroker"
FROM AShareMarginTrade w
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
