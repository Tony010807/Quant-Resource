import pandas as pd
import numpy as np
from . import factor_basic as fb
from .. import factor_evaluate as fe
from ..factor_ic import IC, IC_mean, IC_IR


duration_list = ['最近一周', '最近一月', '最近一季', '最近一年']


def track_factor_return(factor,univ,index,price,duration=None,start_date=None,end_date=None,position_time=1):
    """
    计算因子在指定的时间区间和股票池内的收益净值数据（输出的是净值时序数据）
    :param factor 因子名称或因子类别
    :param univ 样本空间 支持输入：300,500,1000。也可以是全部个股（all)
    :param index 中证成分股数据,这里要求index是窄表数据，columns是字符串类型['300','500','800','1000','all']
    :param price 股票价格数据
    :param duration 区间长度 最近一周/最近一月/最近一季/最近一年
    :param position_time 调仓周期
    :return ret 因子收益率的净值 dim=(factor,duration)
    #:return delta_ret 因子收益率边际变化 dim=(factor,duration) 本期与上期本周/最近一月/最近一季/最近一年对比 确定是否是直接相减
    """
    index_in = fb.time_duration(index,duration=duration,start_date=start_date,end_date=end_date)
    index_in = index_in.loc[:,univ] * 0
    index_in=index_in.dropna()
    # 在时间和选股范围上统一
    price_in, index_in = fb.data_align(price, index_in, method='inner')
    factor_in, price_in = fb.data_align(factor, price_in, method='inner')
    factor_in, index_in = fb.data_align(factor_in, index_in, method='inner')
    factor_in, index_in = fb.data_align(factor_in, index_in, method='outer')
    # 在选股范围上统一
    posfactor_return = fe.cal_yield_3d(factor_in, price_in, group_method='max', position_time=position_time)
    posfactor_return_net=posfactor_return.iloc[-1]
    negfactor_return = fe.cal_yield_3d(factor_in, price_in, group_method='min', position_time=position_time)
    negfactor_return_net=negfactor_return.iloc[-1]
    factor_return=posfactor_return_net.where(posfactor_return_net>negfactor_return_net,negfactor_return_net)
    return factor_return



def tracking_market_return(market_data):
    '''
    计算市场基准指数的各区间收益率数据
    '''
    market_return_list = []
    for i in duration_list:
        market_data_in=fb.time_duration(market_data,i)
        market_daily=market_data_in.pct_change(1)
        market_return=(1+market_daily).cumprod(axis=0)
        market_return=pd.DataFrame(market_return.iloc[-1]-1).T
        market_return.index=[i]
        market_return_list.append(market_return)
    market_return_summary = pd.concat(market_return_list, axis=0)
    return market_return_summary

def tracking_factor_risk_monitoring(factor,univ,index,price,deriv):
    '''
    将因子的风险监控情况进行汇总
    要将因子数据，成分股数据，收盘价数据，因子估值数据共三组数据在【时间，选股范围】上全对齐
    :param factor: 因子数据
    :param univ: 样本空间 支持输入：300,500,1000。也可以是全部个股（all)
    :param index: 样本空间数据，如中证成分股数据，申万行业成分股数据等
    :param price: 股票价格数据,要求窄表
    :param deriv: 因子估值数据
    :param group_num: 因子分组数
    :param position_time: 调仓周期
    '''
    icmean_list = []
    icir_list=[]
    turnover_list = []
    value_list = []
    index_in = index.loc[:, univ] * 0
    # index_in = index_in.dropna()
    for i in duration_list:
        #1.数据对齐
        index_in_dur = fb.time_duration(index_in, duration=i)
        index1=factor.index
        index2=index_in_dur.index
        index3=deriv.index
        bench_index=index1.intersection(index2).intersection(index3).sort_values()
        factor_in_range = factor.reindex(bench_index, fill_value=np.nan)
        factor_in_range = factor_in_range.loc[bench_index]
        close_stack_in_range = price.loc[bench_index]
        turnover = deriv.loc[bench_index, 'S_DQ_TURN']
        pb = deriv.loc[bench_index, 'S_VAL_PB_NEW']
        close_in_range = close_stack_in_range.unstack()
        # 每个因子按次日收盘收益计算一次 Rank IC，均值和 ICIR 共用。
        daily_ic = pd.DataFrame({
            name: IC(factor_in_range[name].unstack(), close_in_range)
            for name in factor_in_range.columns
        })
        factor_IC_mean = IC_mean(daily_ic).to_frame("IC_mean")
        factor_ic_ir = IC_IR(daily_ic).to_frame("IC_IR")
        factor_turnover = fe.factor_turnover(factor_in_range, turnover)
        factor_valuation = fe.facotor_valuation(factor_in_range, pb)
        factor_IC_mean.columns,factor_ic_ir.columns, factor_turnover.columns,factor_valuation.columns= [i],[i],[i],[i]
        icmean_list.append(factor_IC_mean)
        icir_list.append(factor_ic_ir)
        turnover_list.append(factor_turnover)
        value_list.append(factor_valuation)
    ic_df = pd.concat(icmean_list, axis=1)
    icir_df=pd.concat(icir_list,axis=1)
    turnover_df = pd.concat(turnover_list, axis=1)
    value_df = pd.concat(value_list, axis=1)
    risk_monitoring={'IC_mean':ic_df,'ICIR':icir_df,'turnover':turnover_df,'value':value_df}
    return risk_monitoring
