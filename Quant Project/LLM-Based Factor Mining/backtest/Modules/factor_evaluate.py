'''
计算因子收益率等相关指标的模块。是因子项目的核心代码。
作者：王思聪
'''
import pandas as pd
import numpy as np
from sklearn.linear_model import LinearRegression
from .utils import factor_basic as fb
from .factor_portfolio import LONG_SHORT


def cal_yield(data,price,slippage=0.002,commission_cost=0.0002):
    """
    以向量化方式对因子权重表计算收益率，适用于多因子收益计算，或者多策略收益计算
    计算二维收益率
    手续费类型采用比例交易手续费PerShare。表示手续费为交易额的某个比例。
    参数:
    data: pd.Serise/pd.DataFrame, 持仓权重表
    price：价格表，用于计算每日损益
    持仓权重表的行列索引应当与价格表的行列索引一致。可以调用factor_basic.data_align()函数对数据进行对齐
    slippage：滑点大小，设定为百分比计算方式。例如slippage=0.002，表示买入价为实际价格乘1.002，卖出价为实际价格乘0.998。默认滑点设定为0.2%
    commission_cost：手续费。手续费设定为为交易额的0.02%。
    返回:
    pandas.DataFrame: 每日收益率。返回值虽然是一维，但统一成（N*1）的大小，方便后续计算。
    """
    ini_cap = 1000000000
    price_diff=price-price.shift(1)
    #手数应当是整数，因此这里乘100再取整
    lots = (ini_cap * data / (price*100)).round()
    # lots=lots.ffill()
    lots_diff=lots-lots.shift(1)
    profit=lots.shift(1)*price_diff*100
    abs_lots_diff = abs(lots_diff)
    reb_slip = abs_lots_diff * price * slippage * 100
    reb_fee = abs_lots_diff * price * commission_cost*100
    total_cost = reb_fee + reb_slip
    profit_comp = profit.sum(axis=1)
    cost_comp = total_cost.sum(axis=1)
    net_profit = profit_comp - cost_comp
    daily_return = net_profit / ini_cap
    net_value=(daily_return+1).cumprod(axis=0)
    net_value=pd.DataFrame(net_value)
    return net_value

def cal_yield_3d(factor,price,group_num=10,group_method='max',
                 position_time=5,slippage=0.002,commission_cost=0.0002):
    """
    以向量化方式对具有复合索引的因子表计算收益率，适用于多因子收益计算，或者多策略收益计算
    手续费类型采用比例交易手续费PerShare。表示手续费为交易额的某个比例。
    参数:
    factor: 具有复合索引的因子表。复合索引要求是(日期, 股票代码)其顺序不能变，且应当按照日期排序
    price：价格表，用于计算每日损益
          因子表的行列索引应当与价格表的行列索引一致。可以调用factor_basic.data_align()函数对数据进行对齐
    group_num：分组数。默认值为10。
    group_method：分组方法。默认值为'max'。即取出因子表最大值分组。
    position_time：持仓期。默认值为5。
    slippage：滑点大小，设定为百分比计算方式。例如slippage=0.002，表示买入价为实际价格乘1.002，卖出价为实际价格乘0.998。默认滑点设定为0.2%
    commission_cost：手续费。手续费设定为为交易额的0.02%。
    返回:
    pandas.DataFrame: 每日收益率。
    """
    #todo 增加选择调仓期的功能
    ini_cap = 1000000000
    data=fb.factor_group(factor,group_num,group_method,position_time)
    data.index.names = ['TRADE_DT', 'S_INFO_CODE']
    data,price=fb.data_align(data, price)
    if isinstance(price.index, pd.MultiIndex):
        price = price.unstack()
    price_shift = price.shift(1)
    price_diff = price - price_shift
    price_diff_stack = price_diff.stack(future_stack=True).loc[data.index]
    price_diff_stack=price_diff_stack.values[:, None]
    price_stack = price.stack(future_stack=True)
    price_stack = price_stack.loc[data.index].values[:, None]
    lots = ini_cap * data / price_stack
    lots_shift = lots.groupby(level=1).shift(1)
    abs_lots_diff = abs(lots - lots_shift)
    reb_slip = abs_lots_diff * price_stack * slippage
    reb_fee = abs_lots_diff * price_stack * commission_cost
    #3d模式下的PerTrade还有一些问题，待修复
    # elif commission_type == "PerTrade":
    #     reb_fee = ((lots != lots.shift(1)).sum(axis=1)) * commission_cost
    total_cost = reb_fee + reb_slip
    profit=lots_shift*price_diff_stack
    profit_comp = profit.groupby(level=0).sum()
    cost_comp = total_cost.groupby(level=0).sum()
    net_profit = profit_comp - cost_comp
    daily_return = net_profit / ini_cap
    net_value=(daily_return+1).cumprod(axis=0)
    return net_value


def cal_yield_3d_x(factor, price,group_num=10,group_method='max', position_time=5
                   ,slippage=0.002, commission_type="PerShare", commission_cost=0.0002):
    """
    以向量化方式对具有复合索引的因子表计算收益率，适用于多因子收益计算，或者多策略收益计算
    该函数是使用xarray作为数据结构。
    其在计算效率上和cal_yield_3d相当，因此使用哪一个函数均可
    参数:
    factor: 具有复合索引的因子表。复合索引要求是(日期, 股票代码)其顺序不能变，且应当按照日期排序
    price：价格表，用于计算每日损益
          因子表的行列索引应当与价格表的行列索引一致。可以调用factor_basic.data_align()函数对数据进行对齐
    group_num：分组数。默认值为10。
    group_method：分组方法。默认值为'max'。即取出因子表最大值分组。
    position_time：持仓期。默认值为5。
    slippage：滑点大小，设定为百分比计算方式。例如slippage=0.002，表示买入价为实际价格乘1.002，卖出价为实际价格乘0.998。默认滑点设定为0.2%
    commission_cost：手续费。手续费设定为为交易额的0.02%。
    返回:
    pandas.DataFrame: 每日收益率。
    """
    ini_cap = 1000000000
    # 将数据转换为 xarray DataArray
    factor.index.names = ['TRADE_DT', 'S_INFO_CODE']
    factor,price=fb.data_align(factor, price)
    factor_weight=fb.factor_group(factor,group_num,group_method,position_time)
    factor_weight = factor_weight.to_xarray()
    import xarray as xr

    price_da = xr.DataArray(
        price.values,
        dims=['TRADE_DT', 'S_INFO_CODE'],
    )
    # 计算价格变化
    price_diff_da = price_da-price_da.shift(TRADE_DT=1)
    # 计算持仓量
    lots_da = ini_cap * factor_weight / price_da
    # lots_fill_da = lots_da.ffill('TRADE_DT')
    lots_shift_da = lots_da.shift(TRADE_DT=1)
    # 计算滑点和手续费
    abs_lots_diff_da = abs(lots_da - lots_shift_da)
    reb_slip_da = abs_lots_diff_da * price_da * slippage
    if commission_type == "PerShare":
        reb_fee_da = abs_lots_diff_da * price_da * commission_cost
    # elif commission_type == "PerTrade":
    #     reb_fee_da = ((lots_da != lots_da.shift(TRADE_DT=1)).sum(dim='S_INFO_CODE')) * commission_cost
    total_cost_da = reb_fee_da + reb_slip_da
    # 计算每日损益
    profit_da = lots_shift_da * price_diff_da
    profit_comp_da = profit_da.sum(dim='S_INFO_CODE')
    cost_comp_da = total_cost_da.sum(dim='S_INFO_CODE')
    net_profit_da = profit_comp_da - cost_comp_da
    daily_return_da = net_profit_da / ini_cap
    # 计算累计净值
    net_value_da = ((daily_return_da + 1).cumprod(dim='TRADE_DT')).to_dataframe()
    net_value_da.index=price.index
    return net_value_da


def factor_team_netvalue(factor,price,group_num=10,position_time=5):
    '''
    计算因子的分层收益情况
    :param factor: 因子数据
    :param price: 价格数据
    :param group_num: 分组数量，默认分10组
    :param position_time: 调仓周期，默认为周
    :return: 因子分层收益的净值情况
    '''
    init_capital=1000000000
    slip_cost=0.002
    fee_rate=0.0002
    min_point = 0.01
    factor,price=fb.data_align(factor, price)
    pricr_diff=(price-price.shift(1)).values
    classified_score=factor.rank(axis=1,pct=True).values
    classified_ret_rank=price.pct_change(1,fill_method=None).rank(axis=1,pct=True).values
    factor_group=(factor.rank(axis=1,pct=True) * group_num).apply(np.ceil)
    # 分组向量
    team_num_vec = np.arange(group_num) + 1
    # 分组用的的3d_bool向量
    teams_3d = factor_group.values == team_num_vec[:, None, None]
    pos_after_gpu = np.arange(len(factor))
    # row_judge_gpu是调仓点的位置，这都是从起始点起算的
    row_judge_gpu = (pos_after_gpu % position_time == 0) & (pos_after_gpu >= 0)
    # 对因子进行3d分组
    classified_score_3d = classified_score[None, :, :] * teams_3d
    classified_score_3d = np.where(classified_score_3d == 0, np.nan, classified_score_3d)
    # 价格排名的的3d向量
    classified_ret_rank_3d = classified_ret_rank[None, :, :] * teams_3d
    classified_ret_rank_3d = np.where(classified_ret_rank_3d == 0, np.nan, classified_ret_rank_3d)
    reb_con_gpu = row_judge_gpu
    first_pos_gpu = np.argwhere(reb_con_gpu)[0, :]
    head_zero_gpu = teams_3d[:, 0:first_pos_gpu[0], :] * False
    short_sign_gpu = teams_3d[:, reb_con_gpu, :]
    short_row_num_gpu = np.nansum(short_sign_gpu, axis=2)
    short_weight_gpu = short_sign_gpu / short_row_num_gpu[:, :, None]
    short_price_gpu = price.values[reb_con_gpu, :]
    # 通过昨收盘计算今天手数。这里乘以100,结果是代表买多少'手'股票而不是股,只要与后面保持统一即可
    short_lots_gpu = (init_capital * short_weight_gpu / (short_price_gpu[None, :, :] * 100))
    lots_fill_01_gpu = fb.repeat_view_3d(short_lots_gpu, position_time)
    lots_fill_02_gpu = np.hstack([head_zero_gpu, lots_fill_01_gpu])[:, :reb_con_gpu.shape[0], :]
    teams_lots_gpu = lots_fill_02_gpu
    # 3维的shift
    teams_lots_1_gpu = fb.shift_3d(teams_lots_gpu, 1)
    profit_matrix_gpu = teams_lots_1_gpu * pricr_diff * 100
    abs_lots_diff_gpu = abs(teams_lots_gpu - teams_lots_1_gpu)
    reb_fee_gpu = abs_lots_diff_gpu * price.values * 100 * fee_rate
    reb_slip_gpu = abs_lots_diff_gpu * slip_cost * min_point * 100
    # 总费用=手续费+滑点
    total_cost_gpu = reb_fee_gpu + reb_slip_gpu
    profit_comp_gpu = np.nansum(profit_matrix_gpu, axis=2)
    cost_comp_gpu = np.nansum(total_cost_gpu, axis=2)
    net_profit_gpu = profit_comp_gpu - cost_comp_gpu
    cum_net_profit_gpu = net_profit_gpu.T.cumsum(axis=0)
    cum_net_profit_with_nan = cum_net_profit_gpu.copy()
    range_cum_profit = cum_net_profit_gpu[reb_con_gpu]
    range_profit_sum = range_cum_profit - fb.shift_2d(range_cum_profit, 1)
    range_profit_sum[np.isnan(range_profit_sum)] = 0
    range_ret = ((range_profit_sum + init_capital) / init_capital)
    cum_prod_ret = np.nancumprod(range_ret, axis=0)
    nan_shape_01 = np.full(cum_net_profit_with_nan.shape, np.nan)
    nan_shape_01[reb_con_gpu] = cum_prod_ret
    nan_shape_02 = fb.shift_2d(fb.ffill(nan_shape_01), 1)
    nan_shape_02[np.isnan(nan_shape_02)]=1
    amplified_profit = net_profit_gpu.T * nan_shape_02
    cum_amplified_profit = amplified_profit.cumsum(axis=0)
    # 每组净值
    team_compound_nav = (cum_amplified_profit + init_capital) / init_capital
    team_compound_nav = pd.DataFrame(team_compound_nav, index=price.index, columns=np.arange(1, group_num+1))
    return team_compound_nav

def factor_direction(factor, price, group_num=10, position_time=5):
    '''
    判断因子的方向
    :param factor: 因子数据
    :param price: 股票价格数据
    :param group_num: 分组数量，默认分10组
    :param position_time: 调仓周期，默认为周
    :return: 因子的方向。1表示正向，-1表示反向
    '''
    coef_list=[]
    for i in range(len(factor.columns)):
        # print(factor.columns[i])
        team_compound_nav=factor_team_netvalue(factor.iloc[:,i].unstack(),price,group_num,position_time)
        team_compound_nav_mean=team_compound_nav.mean(axis=0)
        model = LinearRegression()
        # 拟合模型。sklearn的线性回归是各种包里效率最好的。优化的话就从这里着手
        model.fit(np.arange(len(team_compound_nav_mean))[:,None], team_compound_nav_mean.values)
        # 获取斜率（回归系数）
        slope = model.coef_[0]
        coef_list.append(slope)
    coef_pd=pd.DataFrame(coef_list)
    coef_pd=pd.DataFrame(np.where(coef_pd>0,1,-1),index=factor.columns,columns=['direciton'])
    return coef_pd




#因子的分布特征
def factor_Skewness(factor,time=False):
    '''
    计算因子的偏度。偏度是指数据分布的不对称程度，是指数据分布的非对称程度。
    :param factor:具有复合索引的因子表，复合索引要求是(日期, 股票代码)其顺序不能变，且应当按照日期排序
    :time:bool，是否输出时序结果，默认为False。当为True的时候，返回每个因子的偏度在时序上的平均值
    :return:因子偏度
    '''
    factor_mean=factor.groupby(level=0).mean()
    deviation=factor-factor_mean
    not_nan_num=factor.groupby(level=0).count()
    numerator=(deviation**3).groupby(level=0).sum()*(1/not_nan_num)
    denominator=(deviation ** 2).groupby(level=0).sum()
    denominator=((1/(not_nan_num-1))*denominator)**1.5
    factor_skewness=numerator/denominator
    if time:
        factor_skewness=factor_skewness
        return factor_skewness
    else:
        factor_skewness=factor_skewness.mean(axis=0).values
        factor_skewness=pd.DataFrame(factor_skewness,index=factor.columns,columns=['factor_skewness'])
        return factor_skewness

# factor_Skewness(factor,time=False)

def factor_Kurtosis(factor,time=False):
    '''
    计算因子的峰度。峰度是指数据分布的陡峭程度，是指数据分布的峰值和谷值的比值。
    :param factor:具有复合索引的因子表，复合索引要求是(日期, 股票代码)其顺序不能变，且应当按照日期排序
    :time:bool，是否输出时序结果，默认为False。当为True的时候，返回每个因子的峰度在时序上的平均值
    :return:因子峰度
    '''
    factor_mean = factor.groupby(level=0).mean()
    deviation = factor - factor_mean
    not_nan_num = factor.groupby(level=0).count()
    numerator = (deviation ** 4).groupby(level=0).sum() * (1 / not_nan_num)
    denominator = ((deviation ** 2).groupby(level=0).sum()* (1 / not_nan_num))**2
    factor_kurtosis = (numerator / denominator)-3
    if time:
        factor_kurtosis=factor_kurtosis
        return factor_kurtosis
    else:
        factor_kurtosis=factor_kurtosis.mean(axis=0).values
        factor_kurtosis=pd.DataFrame(factor_kurtosis,index=factor.columns,columns=['factor_kurtosis'])
        return factor_kurtosis

# factor_Kurtosis(factor,time=False)

#因子覆盖率
def factor_coverage_rate(factor,time=True):
    '''
    因子覆盖率指在评估一个因子的有值率，即一个因子表中非nan值的比率
    - factor: pd.DataFrame, 具有复合索引的三维因子表
    - time：bool，是否输出时序结果，默认为False。当为True的时候，返回每个因子在时序上的平均值
    :return:因子覆盖率
    '''
    not_nan_num = factor.groupby(level=0).count()
    size=factor.groupby(level=0).size().values[:,None]
    coverage_rate=not_nan_num/size
    if time:
        coverage_rate=coverage_rate
    else:
        coverage_rate=coverage_rate.mean(axis=0)
    return coverage_rate
# factor_coverage_rate(factor,time=True)

# 收益类指标
def relative_excess_return(net_value, benchmark_nav):
    """计算已经按同一基日起算的组合净值相对基准的超额。"""
    return net_value.div(benchmark_nav, axis=0).sub(1)


def anl_return(net_value):
    """计算复利年化收益。初始净值为 1，输入每行对应一个交易日收盘净值。"""
    ending_nav = net_value.iloc[-1]
    cagr = ending_nav.where(ending_nav.ge(0)).pow(252 / len(net_value)) - 1
    return cagr.to_frame("anl_return")


def _linear_annual_return(net_value):
    """保留 Jensen、Sortino 和 Treynor 原有的线性年化口径。"""
    # 定义一个函数来找到每一列中第一个不是0的位置，并返回行索引的数值
    def first_non_zero_index(column):
        """返回列中首个非零值的索引，整列为零时返回 None。"""
        non_zero_mask = column != 0
        if non_zero_mask.any():
            return non_zero_mask.idxmax()
        else:
            return None  # 如果全是0，返回None
    # 应用函数到每一列
    net_value.index.names = ['TRADE_DT']
    first_non_zero_positions = net_value.reset_index().apply(first_non_zero_index).drop('TRADE_DT')
    len_for_cal=(len(net_value)-first_non_zero_positions).values
    fre_num = 252  # 天级数据
    annual_return_geometric_average=(((net_value.iloc[-1]**(1 / len_for_cal))-1)*fre_num).values
    annual_return_geometric_average=pd.DataFrame(annual_return_geometric_average,
                                                 index=net_value.columns,columns=['anl_return'])
    return annual_return_geometric_average


# 年化波动率
def anl_std(net_value):
    """用日收益的样本标准差计算年化波动率，期初净值为 1。"""
    previous_nav = net_value.shift(1)
    previous_nav.iloc[:1] = 1.0
    daily_returns = net_value.div(previous_nav.where(previous_nav.ne(0))) - 1
    volatility = daily_returns.std(ddof=1) * np.sqrt(252)
    return volatility.to_frame("anl_nanstd")


def max_drawdown(net_value, *, initial_nav=None):
    '''
    计算投资品种的最大回撤。
    :param net_value 因子收益率净值
    :param initial_nav 可选的期初净值，用于计入首日回撤
    :return:
    '''
    cum_returns = net_value
    if initial_nav is not None:
        opening_nav = pd.DataFrame(initial_nav, index=[0], columns=net_value.columns)
        cum_returns = pd.concat([opening_nav, net_value], ignore_index=True)
    max_drawdown_value = cum_returns.cummax() - cum_returns  # 最大回撤值
    max_drawdown_rate = max_drawdown_value / (max_drawdown_value + cum_returns)  # 最大回撤率
    max_drawdown_result = max_drawdown_rate.max(axis=0)  # 最大回撤率最大值
    max_drawdown_result = pd.DataFrame(max_drawdown_result, index=net_value.columns, columns=['max_drawdown'])
    return max_drawdown_result
# max_drawdown(net_value)
def downside_risk(net_value,market_return=None):
    """
    在实际的投资中，投资者往往会对收益和风险有一个权衡，与收益率高于基准部分所带来的收益回报相关，投资者可能更关心低于基准部分的收益下跌风险，即所谓下限风险(Downside Risk)
    指标描述：衡量了未来策略收益有可能低于预期目标的风险
    是指基金的净值增长率低于目标回报率或者期望回报率反向的标准差
    其中，当输入market_return参数时，最低可接受收益率设定为rm的日收益率。否则最低可接受收益率设定为0。
    """
    #只要涉及到market_return的，统一在开头对market_return进行处理
    k_line_return=net_value.pct_change(1)
    if market_return is None:
        down_side=np.where(k_line_return< 0,k_line_return,np.nan)
    else:
        k_line_return, market_return = k_line_return.align(market_return, join='inner',axis=0)
        market_return_values = market_return.values
        down_side = np.where((k_line_return - market_return_values)< 0,(k_line_return - market_return_values),np.nan)
    down_side_risk = np.nanstd(down_side,axis=0)
    down_side_risk = pd.DataFrame(down_side_risk, index=net_value.columns, columns=['downside_risk'])
    return down_side_risk
# downside_risk(net_value,market_return=None)

def beta(net_value,market_return):
    """
    CAPM beta.贝塔系数可以衡量资产相对于整个市场系统风险的波动性。
    beta=Covariance(Rp,Rm)/var(Rm)
    :param net_value: 因子收益率净值
    :param market_return:市场组合的日收益率
    """
    #只要涉及到market_return的，统一在开头对market_return进行处理
    bench_index=net_value.index
    market_return=market_return.loc[bench_index]
    k_line_return=net_value.pct_change(1)
    # 计算DataFrame每一列与Series之间的协方差
    cov_df=pd.concat([k_line_return, market_return], axis=1).cov()
    covariance_series = cov_df.iloc[:-1,-1]
    market_return_var = market_return.var().values
    beta_series = covariance_series / market_return_var
    beta=pd.DataFrame(beta_series)
    beta.columns=['beta']
    return beta
# beta(net_value,market_return)

#阿尔法/詹森比率
def Jenson(net_value,market_return,Rf=0.02):
    """
    J=Rp- Rf- βp（Rm―Rf）
    J称为詹森业绩指数；Rm表示评价期内市场的平均回报率；Rm-Rf表示评价期内市场风险的补偿（超额收益）。
    βp表示投资组合所承担的系统风险，Rp表示投资组合在评价期的平均回报。
    """
    beta_result=beta(net_value,market_return).values
    ann_return = _linear_annual_return(net_value).values
    Rm = _linear_annual_return((1+market_return).cumprod()).values
    if Rm.ndim == 1:
        Rm=Rm[0]
    elif Rm.ndim == 2:
        Rm=Rm[0,0]
    alpha = ann_return-Rf-beta_result*(Rm-Rf)
    alpha=pd.DataFrame(alpha,index=net_value.columns,columns=['alpha'])
    return alpha
# Jenson(net_value,market_return,Rf=0.02)
#夏普比率
def sharpe(net_value, Rf=0.0):
    """按日超额收益的算术均值和样本标准差计算年化夏普比率，Rf 为年化无风险利率。"""
    previous_nav = net_value.shift(1)
    previous_nav.iloc[:1] = 1.0  # 计入首日建仓成本
    daily_returns = net_value.div(previous_nav.where(previous_nav.ne(0))) - 1
    daily_rf = (1 + Rf) ** (1 / 252) - 1
    excess_returns = daily_returns - daily_rf
    volatility = excess_returns.std(ddof=1)
    ratio = excess_returns.mean().div(volatility.where(volatility.gt(0))) * np.sqrt(252)
    return ratio.where(net_value.iloc[-1].gt(0)).to_frame("sharpe_ratio")

#索提诺比率
def sortino_ratio(net_value,market_return=None,Rf=0.02):
    """
    Sortino 比率是 Sharpe 比率的一种变体，该比率通过使用资产的下限风险 ，而不是组合回报的总标准差，将有害波动性与总体波动性区分开来。
    Sortino 比率取一项资产或投资组合的回报，减去无风险利率，然后再除以该资产的下跌偏差。这个比例是以弗兰克 · A · 索蒂诺的名字命名的。
    公式：(rp-rf)/下限风险
    :param net_value: 因子收益率净值
    :param market_return: 市场指数组合的日收益率。当输入market_return参数时，最低可接受收益率设定为rm的日收益率。否则最低可接受收益率设定为0。
    :param Rf: 无风险收益率，默认设定为0.02。
    """
    negative_returns = downside_risk(net_value,market_return)*(252**0.5)
    sortino_ratio = ((_linear_annual_return(net_value) - Rf).values / negative_returns.values)
    sortino_ratio = pd.DataFrame(sortino_ratio, index=net_value.columns, columns=['sortino_ratio'])
    return sortino_ratio
# sortino_ratio(net_value,market_return=None,Rf=0.02)


#特雷诺比率
def treynor_ratio(net_value,market_return,Rf=0.02):
    '''
    Risk in the Treynor ratio refers to systematic risk as measured by a portfolio's beta.
    Beta measures the tendency of a portfolio's return to change in response to changes in return for the overall market.
    公式：(r(p)-rf)/beta(p)
    :param net_value: 因子收益率净值
    :param market_return: 市场指数组合的日收益率.用于beta系数的计算
    :param Rf: 无风险收益率，默认设定为0.02。
    '''
    excess_return=(_linear_annual_return(net_value) - Rf).values
    beta_result=beta(net_value,market_return).values
    treynor_ratio=excess_return/beta_result
    treynor_ratio=pd.DataFrame(treynor_ratio,index=net_value.columns,columns=['treynor_ratio'])
    return treynor_ratio
# treynor_ratio(net_value,market_return,Rf=0.02)

#卡玛比率
def calmar_ratio(net_value, *, drawdown=None):
    """计算 CAGR / MaxDD。可传入已按期初净值 1 计算的各组合回撤 Series。"""
    cagr = anl_return(net_value)["anl_return"]
    if drawdown is None:
        drawdown = max_drawdown(net_value, initial_nav=1.0)["max_drawdown"]
    drawdown = drawdown.reindex(cagr.index)
    return cagr.div(drawdown.where(drawdown.gt(0))).to_frame("calmar_ratio")

# def factor_turnover(factor, group_num=10,group_method='max', position_time=5,single=False,anl=True):
#     '''
#     换手率指投资组合在一段时间内转手买卖股票的频率，又被称为“持股周转率”，
#     可以衡量投资组合交易频繁程度。业内提及时多指
#     “年度双边换手率”其计算公式为:换手率=(卖出金额+买入金额)/资产规模。
#     单边换手率：(某区间买卖股票的总金额/2)/资产规模
#     :param factor: 具有复合索引的因子表
#     :param group_num: 分组数量
#     :param group_method: 分组方法，可以选择max或者min。即选择统计因子值最大的组还是最小的组
#     :param position_time: 调仓周期
#     :param single: 换手率是单边还是双边，默认双边
#     :param anl: 是否转换成年化数据
#     :return:
#     '''
#     ini_cap=10000000
#     factor_group=fb.factor_group(factor,group_method=group_method,group_num=group_num,position_time=position_time)
#     factor_group=factor_group.fillna(0)
#     #计算换手率，这里将权重的变化率取绝对值然后除2，作为换手率
#     factor_money=factor_group*ini_cap
#     change=abs((factor_money - factor_money.groupby(level=1).shift(1)))
#     # date = pd.DataFrame(factor.index.get_level_values(0).unique())
#     # # 不能被整除的日期，说明是不是调仓期
#     # pos_change = len(date.index)// position_time
#     if single:
#         turn_over=0.5*change.groupby(level=0).sum()/ini_cap
#     else:
#         turn_over = change.groupby(level=0).sum() /ini_cap
#     # turn_over_drop=turn_over.where(turn_over!=0,np.nan)
#     # turn_over_drop=turn_over_drop.dropna(how='all',axis=0)
#     #每次调仓的平均换手率
#     turn_over_result=turn_over.mean(axis=0)
#     if anl:
#         turn_over_result=turn_over_result*252/position_time
#     else:
#         turn_over_result = turn_over_result
#     turn_rate=pd.DataFrame(turn_over_result,index=factor.columns,columns=['turnover_rate'])
#     return turn_rate

def factor_turnover(factor,turn,group_num=10):
    '''
    因子换手率
    Args:
        factor:
        turn: 股票的换手率表
        group_num: 分多少组，固定分10组

    Returns:

    '''
    if isinstance(turn.index,pd.MultiIndex):
        turn_stack=turn.values[:, None]
    else:
        turn_stack = turn.stack(future_stack=True).values[:, None]
    factor_rank = (factor.groupby(level=0).rank(pct=True) * group_num).apply(np.ceil)
    factor_min = factor_rank.where(factor_rank == 1, np.nan)
    factor_max = factor_rank.where(factor_rank == group_num, np.nan)
    factor_turn_1_median = (factor_min * turn_stack).groupby(level=0).median()
    factor_turn_10_median = (factor_max * (1 / group_num) * turn_stack).groupby(level=0).median()
    factor_turn=factor_turn_10_median/factor_turn_1_median
    factor_turn=pd.DataFrame(factor_turn.mean(axis=0))
    return factor_turn

def facotor_valuation(factor,pb,group_num=10):
    '''
    因子估值
    Args:
        factor: 因子信息表
        pb: 股票的pb表
        group_num:

    Returns:

    '''
    if isinstance(pb.index,pd.MultiIndex):
        pb_stack = pb.values[:, None]
    else:
        pb_stack = pb.stack(future_stack=True).values[:, None]
    factor_rank = (factor.groupby(level=0).rank(pct=True) * group_num).apply(np.ceil)
    factor_min = factor_rank.where(factor_rank == 1, np.nan)
    factor_max = factor_rank.where(factor_rank == group_num, np.nan)
    factor_pb_1_median = (factor_min * pb_stack).groupby(level=0).median()
    factor_pb_10_median = (factor_max * (1 / group_num) * pb_stack).groupby(level=0).median()
    facotor_val=factor_pb_10_median/factor_pb_1_median
    facotor_val=pd.DataFrame(facotor_val.mean(axis=0))
    return facotor_val


FACTOR_SCOPE = "factor"
PORTFOLIO_COLUMNS = [
    "total_return", "anl_return", "anl_volatility", "sharpe_ratio", "calmar_ratio", "max_drawdown",
]
SUMMARY_COLUMNS = ["factor", "scope", "group", "start_date", "end_date", *PORTFOLIO_COLUMNS]


def compare_benchmark(group_nav, benchmark_close):
    """返回基准净值和各组超额，缺少指数行情的交易日保留为空。"""
    close = benchmark_close.reindex(group_nav.index)
    common_close = close.dropna()
    if len(common_close) < 2:
        return close * np.nan, group_nav * np.nan
    first_date = common_close.index[0]
    benchmark_nav = close.div(common_close.iloc[0])
    excess = relative_excess_return(group_nav.div(group_nav.loc[first_date]), benchmark_nav)
    return benchmark_nav, excess


def build_summary(name, nav, group_count, ic_summary):
    """按组合与因子分别汇总收益风险指标和 IC 统计。"""
    summary = max_drawdown(nav, initial_nav=1.0).reindex(nav.columns)
    summary["scope"] = np.where(summary.index == LONG_SHORT, LONG_SHORT, "group")
    summary["group"] = summary.index.astype(str)
    summary.loc[LONG_SHORT, "group"] = f"G{group_count}-G1"
    summary["total_return"] = nav.iloc[-1] - 1
    summary["anl_return"] = anl_return(nav)["anl_return"]
    summary["anl_volatility"] = anl_std(nav)["anl_nanstd"]
    summary["sharpe_ratio"] = sharpe(nav)["sharpe_ratio"]
    summary["calmar_ratio"] = calmar_ratio(nav, drawdown=summary["max_drawdown"])["calmar_ratio"]
    summary.loc[FACTOR_SCOPE, "scope"] = FACTOR_SCOPE
    for key, value in ic_summary.items():
        if key.endswith("_ic_days"):
            summary[key] = pd.Series({FACTOR_SCOPE: value}, dtype="Int64")
        else:
            summary.loc[FACTOR_SCOPE, key] = value
    summary["factor"] = name
    summary["start_date"] = nav.index[0].date()
    summary["end_date"] = nav.index[-1].date()
    summary = summary.reset_index(drop=True)[[*SUMMARY_COLUMNS, *ic_summary]]
    return summary
