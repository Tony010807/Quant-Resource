"""组合回测层：分组、交易模拟、持仓估值及多空净值。"""
import numpy as np
import pandas as pd

from .factor_data import InsufficientData, NORMAL, UP, DOWN, SUSPENDED


LONG_SHORT = "long_short"


def _leg_targets(current, budget, members, can_add, can_reduce):
    """每行一个组合。先保障无法减仓的头寸，再等分剩余额度，无法加仓的份额留空。"""
    ####### 保留无法减仓的持仓，先扣除冻结仓位占用的额度
    floor = np.where(can_reduce, 0.0, current)
    free = members.copy()
    while True:
        remaining = budget - np.where(free, 0.0, floor).sum(axis=1)
        equal = np.maximum(remaining, 0) / np.maximum(free.sum(axis=1), 1)
        locked = free & (floor > equal[:, None])
        if not locked.any():
            break
        free[locked] = False
    target = np.where(free, equal[:, None], floor)
    ####### 限制无法加仓的目标，未成交额度不再分配
    return np.where(can_add, target, np.minimum(target, current))


def group_nav(signal, prices, group_count, cost_rate, position_time=1, *, state):
    """T 日分组，T+1 收盘先估值再交易。"""
    if isinstance(position_time, bool) or not isinstance(position_time, (int, np.integer)) or position_time < 1:
        raise ValueError("position_time 必须为正整数")
    if not signal.index.equals(prices.index) or not signal.columns.equals(prices.columns) or not (
        state.index.equals(prices.index) and state.columns.equals(prices.columns)
    ):
        raise ValueError("信号、价格和交易状态必须按日期和股票对齐")
    group_ids = np.arange(1, group_count + 1)
    stock_count = signal.notna().sum(axis=1)
    enough_stocks = stock_count.ge(group_count)
    has_spread = signal.max(axis=1).gt(signal.min(axis=1))
    ####### 调仓信号筛选：有效股票数不少于组数且因子值不全相同
    can_rebalance = enough_stocks & has_spread
    ####### 至少一个有效分组信号须有后续成交日和首个收益日
    if not can_rebalance.iloc[:-2].any():
        if enough_stocks.iloc[:-2].any():
            raise InsufficientData("满足分组数量且有后续行情的日期均为截面同值")
        raise InsufficientData(f"至少需要一个有 {group_count} 只有效股票的信号日，以及两个后续行情日")
    tied_days = int((enough_stocks & ~has_spread).sum())
    if tied_days:
        print(f"{tied_days} 个截面全同值的交易日沿用持仓，未分组调仓。", flush=True)

    # 按信号日安排调仓，执行统一延后一个交易日。到期遇无效截面则顺延，从实际调仓日重新计数。
    rebalance = np.zeros(len(signal), dtype=bool)
    next_due = 0
    for day in np.flatnonzero(can_rebalance):
        ####### 按调仓周期筛选有效信号日，到期信号无效时顺延
        if day >= next_due:
            rebalance[day] = True
            next_due = int(day) + int(position_time)

    rank = signal.loc[rebalance].rank(axis=1, method="first")
    labels = rank.mul(group_count).sub(1).floordiv(stock_count.loc[rebalance], axis=0).add(1)

    marks = prices.mask(state.eq(SUSPENDED)).ffill().fillna(0).to_numpy()
    shares = np.zeros((group_count, prices.shape[1]))
    cash = np.ones(group_count)
    history = np.empty((len(prices), group_count))
    spread_shares = np.zeros(prices.shape[1])
    spread_cash = 1.0
    spread_history = np.empty(len(prices))

    for day, (mark, quote) in enumerate(zip(marks, prices.to_numpy())):
        ####### T+1 收盘交易：执行上一交易日确定的分组，按成交当天的状态限制买卖
        if day > 0 and rebalance[day - 1]:
            flags = state.iloc[day].to_numpy()
            ####### 成交价格筛选：缺报价、无穷或非正价格均不成交
            # 区间起始即停牌时可能有报价但没有历史估值，不能用零估值更新股数。
            quoted = np.isfinite(quote) & (quote > 0) & (flags != SUSPENDED)
            ####### 买入与回补筛选：只允许正常或跌停，排除涨停、停牌和未知状态
            can_buy = quoted & ((flags == NORMAL) | (flags == DOWN))
            ####### 卖出与开空筛选：只允许正常或涨停，排除跌停、停牌和未知状态
            can_sell = quoted & ((flags == NORMAL) | (flags == UP))
            membership = labels.loc[signal.index[day - 1]].to_numpy() == group_ids[:, None]
            current_value = shares * mark
            targets = _leg_targets(current_value, current_value.sum(axis=1) + cash,
                                   membership, can_buy, can_sell)
            changes = targets - current_value

            sales = (-changes).clip(min=0)
            cash += sales.sum(axis=1) * (1 - cost_rate)
            buys = changes.clip(min=0)
            buy_cost = buys.sum(axis=1) * (1 + cost_rate)
            scale = np.ones(group_count)
            np.divide(cash, buy_cost, out=scale, where=buy_cost > 0)
            buys *= scale.clip(0, 1)[:, None]
            shares[:, quoted] += (buys[:, quoted] - sales[:, quoted]) / mark[quoted]
            cash -= buys.sum(axis=1) * (1 + cost_rate)

            # 多空组合中买入也包括回补空头，卖出也包括开空。
            spread_equity = spread_cash + np.sum(spread_shares * mark)
            if spread_equity > 0:
                value = spread_shares * mark
                budget = np.array([spread_equity])
                long = _leg_targets(value.clip(min=0)[None, :], budget,
                                    membership[-1:], can_buy, can_sell)
                short = _leg_targets((-value).clip(min=0)[None, :], budget,
                                     membership[:1], can_sell, can_buy)
                trades = long[0] - short[0] - value
                spread_cash -= trades.sum() + np.abs(trades).sum() * cost_rate
                spread_shares[quoted] += trades[quoted] / mark[quoted]

        history[day] = cash + shares @ mark
        spread_equity = spread_cash + np.sum(spread_shares * mark)
        if spread_equity <= 0:
            spread_cash = 0.0
            spread_shares.fill(0)
        spread_history[day] = max(0.0, spread_equity)

    nav = pd.DataFrame(history, index=prices.index, columns=group_ids).rename_axis(
        columns="group"
    )
    return nav.assign(**{LONG_SHORT: spread_history})
