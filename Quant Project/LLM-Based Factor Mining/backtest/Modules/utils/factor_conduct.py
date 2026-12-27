import pandas as pd
import numpy as np
from scipy.stats import norm
from sklearn.linear_model import LinearRegression
import xarray as xr


def winsorize(data, low_level=0.05, up_level=0.95):
    '''
    缩尾，是指将数据集中特定比例或特定数值范围之外的极端值替换为该范围内的临界值.这里采用固定比例缩尾
         -固定比例缩尾：例如，将数据集中最高和最低的5%的值替换为第5百分位和第95百分位的值。
    :param data: pd.DataFrame with MultiIndex
    :param low_level: float,范围：0-1
    :param up_level: float,范围：0-1
    :return: pd.DataFrame with MultiIndex
    '''
    # 确保输入是 Pandas DataFrame
    data.index.names = ['TRADE_DT', 'S_INFO_CODE']
    if not isinstance(data, pd.DataFrame):
        raise ValueError("Input data must be a Pandas DataFrame")
    # 将 DataFrame 转换为 xarray DataArray
    data_array = data.to_xarray()
    # 获取日期和股票代码的维度名称
    date_dim = 'TRADE_DT'
    stock_dim = 'S_INFO_CODE'
    # 计算每个日期的分位数
    data_low = data_array.quantile(low_level, dim=stock_dim)
    data_up = data_array.quantile(up_level, dim=stock_dim)
    # 扩展分位数到原始数据的形状
    data_low_expand = data_low.expand_dims(dim={stock_dim: data_array[stock_dim]}, axis=1)
    data_up_expand = data_up.expand_dims(dim={stock_dim: data_array[stock_dim]}, axis=1)
    # 进行缩尾处理
    data_after_winsorize = xr.where(data_array < data_low_expand, data_low_expand,
                                    xr.where(data_array > data_up_expand, data_up_expand, data_array))
    # 将 xarray DataArray 转换回 Pandas DataFrame
    data_after_winsorize_df = data_after_winsorize.to_dataframe()
    return data_after_winsorize_df

#截尾法，是将阈值之外的值置为nan
def trim(data, low_level=0.05, up_level=0.95):
    '''
    截尾法，是指将数据集中特定比例或特定数值范围之外的极端值置为nan.
         -固定比例缩尾：例如，将数据集中最高和最低的5%和第95百分位以上的值置为nan。
    :param data: pd.DataFrame with MultiIndex
    :param low_level: float,范围：0-1
    :param up_level: float,范围：0-1
    :return: pd.DataFrame with MultiIndex
    '''
    # 确保输入是 Pandas DataFrame
    data.index.names = ['TRADE_DT', 'S_INFO_CODE']
    if not isinstance(data, pd.DataFrame):
        raise ValueError("Input data must be a Pandas DataFrame")
    # 将 DataFrame 转换为 xarray DataArray
    data_array = data.to_xarray()
    # 获取日期和股票代码的维度名称
    date_dim = 'TRADE_DT'
    stock_dim = 'S_INFO_CODE'

    # 计算每个日期的分位数
    data_low = data_array.quantile(low_level, dim=stock_dim)
    data_up = data_array.quantile(up_level, dim=stock_dim)

    # 扩展分位数到原始数据的形状
    data_low_expand = data_low.expand_dims(dim={stock_dim: data_array[stock_dim]}, axis=1)
    data_up_expand = data_up.expand_dims(dim={stock_dim: data_array[stock_dim]}, axis=1)

    # 进行截尾处理
    data_trim = data_array.clip(data_low_expand, data_up_expand)

    # 将 xarray DataArray 转换回 Pandas DataFrame
    data_trim_df = data_trim.to_dataframe()
    return data_trim_df
def three_sigma(data,inclusive=True):
    '''
    将三倍标准差之外的数据替换为nan
    :param data:
    :return:
    '''
    data.index.names = ['TRADE_DT', 'S_INFO_CODE']
    empty_df=pd.DataFrame(index=data.index.get_level_values(0),columns=data.columns,data=0) #以日期为索引构建一个空的dataframe，用于自动广播，映射data_stand_mean和data_stand_std
    data_mean=data.groupby(level=0).mean()
    data_mean_expand=data_mean+empty_df
    data_mean_expand.index=data.index
    data_std=data.groupby(level=0).std()
    data_std_expand=data_std+empty_df
    data_std_expand.index=data.index
    data_high=data_mean_expand+3*data_std_expand
    data_low=data_mean_expand-3*data_std_expand
    if inclusive==False:
        data_3sigma=data.clip(data_low,data_high)
    elif inclusive==True:
        data_3sigma = np.where(data < data_low, data_low,
                               np.where(data > data_high, data_high, data))
        data_3sigma = pd.DataFrame(index=data.index, columns=data.columns, data=data_3sigma)
    return data_3sigma


def mad(data, n=1.5, inclusive=True):
    '''
    使用中位数绝对偏差（MAD）方法进行缩尾处理
    :param data: pd.DataFrame with MultiIndex
    :param n: float, MAD的倍数
    :param inclusive: bool, 是否包含边界值
    :return: pd.DataFrame with MultiIndex
    '''
    # 确保输入是 Pandas DataFrame
    data.index.names = ['TRADE_DT', 'S_INFO_CODE']
    if not isinstance(data, pd.DataFrame):
        raise ValueError("Input data must be a Pandas DataFrame")

    # 将 DataFrame 转换为 xarray DataArray
    data_array = data.to_xarray()

    # 获取日期和股票代码的维度名称
    date_dim = 'TRADE_DT'
    stock_dim = 'S_INFO_CODE'

    # 计算每个日期的中位数
    data_median = data_array.median(dim=stock_dim)
    # 扩展中位数到原始数据的形状
    data_median_expand = data_median.expand_dims(dim={stock_dim: data_array[stock_dim]}, axis=1)
    # 计算每个日期的 MAD
    data_mad = abs((data_array - data_median_expand)).median(dim=stock_dim)
    # 扩展 MAD 到原始数据的形状
    data_mad_expand = data_mad.expand_dims(dim={stock_dim: data_array[stock_dim]}, axis=1)
    # 计算上下界
    data_mad_high = data_median_expand + n * data_mad_expand
    data_mad_low = data_median_expand - n * data_mad_expand
    # 进行 MAD 处理
    if inclusive:
        data_after_mad = xr.where(data_array < data_mad_low, data_mad_low,
                                  xr.where(data_array > data_mad_high, data_mad_high, data_array))
    else:
        data_after_mad = data_array.clip(data_mad_low, data_mad_high)

    # 将 xarray DataArray 转换回 Pandas DataFrame
    data_after_mad_df = data_after_mad.to_dataframe()
    return data_after_mad_df

def Boxplot(data, low_level=0.25, up_level=0.75, n=1.5, inclusive=True):
    """根据每日股票截面的分位距计算箱线图上下界并处理异常值。"""
    # 将 DataFrame 转换为 xarray DataArray
    data.index.names = ['TRADE_DT', 'S_INFO_CODE']
    data_array = data.to_xarray()
    # 获取日期和股票代码的维度名称
    date_dim = 'TRADE_DT'
    stock_dim = 'S_INFO_CODE'
    # 计算四分位数
    data_low = data_array.quantile(low_level, dim=stock_dim)
    data_up = data_array.quantile(up_level, dim=stock_dim)

    # 计算四分位距（IQR）
    iqr = data_up - data_low

    # 计算异常值的阈值
    lower_bound = data_low - n * iqr
    upper_bound = data_up + n * iqr

    # 扩展阈值到原始数据的形状
    lower_bound_expand = lower_bound.expand_dims(dim={stock_dim: data_array[stock_dim]}, axis=1)
    upper_bound_expand = upper_bound.expand_dims(dim={stock_dim: data_array[stock_dim]}, axis=1)

    # 进行异常值处理
    if inclusive:
        data_result = xr.where(data_array < lower_bound_expand, lower_bound_expand,
                               xr.where(data_array > upper_bound_expand, upper_bound_expand, data_array))
    else:
        data_result = data_array.clip(lower_bound_expand, upper_bound_expand)

    # 将 xarray DataArray 转换回 Pandas DataFrame
    data_result_df = data_result.to_dataframe()
    return data_result_df

def handle_outliers(data, method):
    """
    处理数据中的极值。
    参数:
    data (numpy.ndarray or pandas.DataFrame): 输入数据
    method (str): 处理方法，可选 'trim'（缩尾法）, 'three_sigma'（三倍标准差法）, 'mad'（MAD法）
    trim_level (float): 缩尾法的阈值，默认为1.5

    返回:
    numpy.ndarray or pandas.DataFrame: 处理后的数据
    """
    data.index.names = ['TRADE_DT', 'S_INFO_CODE']
    if method == 'trim':
        result_data = trim(data)
    elif method == 'three_sigma':
        result_data = three_sigma(data)
    elif method == 'mad':
        result_data = mad(data,)
    elif method == 'Boxplot':
        result_data = Boxplot(data)
    else:
        raise ValueError("未知的方法，请选择 'trim', 'three_sigma' , 'mad', 'Boxplot'法中的一种")
    return result_data


def standardlize_x(data):
    '''
    数据标准化（xarray版）
    Args:
        data: 数据

    Returns:标准化后的数据

    '''
    data.index.names = ['TRADE_DT', 'S_INFO_CODE']
    # 将 DataFrame 转换为 xarray DataArray
    data_array = data.to_xarray()
    # 获取日期和股票代码的维度名称
    date_dim = 'TRADE_DT'
    stock_dim = 'S_INFO_CODE'
    # 计算数据的均值和标准差
    data_stand_mean = data_array.mean(dim=stock_dim)
    data_stand_std = data_array.std(dim=stock_dim)
    # 扩展均值和标准差到原始数据的形状
    data_stand_mean_expand = data_stand_mean.expand_dims(dim={stock_dim: data_array[stock_dim]}, axis=1)
    data_stand_std_expand = data_stand_std.expand_dims(dim={stock_dim: data_array[stock_dim]}, axis=1)
    # 进行标准化处理
    data_stand = (data_array - data_stand_mean_expand) / data_stand_std_expand
    # 将 xarray DataArray 转换回 Pandas DataFrame
    data_stand_df = data_stand.to_dataframe()
    return data_stand_df


def df_to_norm(factor):
    '''
    将二维DataFrame映射为标准正态分布
    :param factor:
    :return:
    '''

    # 用copula方法映射为标准正态分布,输入原值即可,排序及转换等在这个函数内部自动执行
    df_rank = factor.rank(axis=1, method='first')
    df_rank_max = df_rank.max(axis=1)
    df_rank_pct = df_rank / (df_rank_max.values[:, None] + 1)
    copula_np = norm.ppf(df_rank_pct) #刚好不影响原nan值
    copula_df = pd.DataFrame(index=factor.index, columns=factor.columns, data=copula_np)
    return copula_df

def df_to_norm_3d(factor):
    '''
    将三维DataFrame映射为标准正态分布
    :param: factor: 具有复合索引的因子表，复合索引要求是(日期, 股票代码)其顺序不能变，且应当按照日期排序
    :return:
    '''
    # 将 DataFrame 转换为 xarray DataArray
    factor.index.names = ['TRADE_DT', 'S_INFO_CODE']
    data_array = factor.to_xarray()
    # 获取日期和股票代码的维度名称
    date_dim = 'TRADE_DT'
    stock_dim = 'S_INFO_CODE'
    # 计算排名
    data_rank = data_array.rank(dim=stock_dim, pct=False)
    # 计算最大排名
    data_rank_max = data_rank.max(dim=stock_dim)
    # 扩展最大排名到原始数据的形状
    # data_rank_max_expand = data_rank_max.expand_dims(dim={stock_dim: data_array[stock_dim]}, axis=1)
    # 计算排名百分比
    df_rank_pct = data_rank / (data_rank_max + 1)
    # 映射为标准正态分布
    data_rank_norm = xr.apply_ufunc(norm.ppf, df_rank_pct, input_core_dims=[[stock_dim]], output_core_dims=[[stock_dim]])
    # 将 xarray DataArray 转换回 Pandas DataFrame
    data_rank_norm_df = data_rank_norm.to_dataframe()
    return data_rank_norm_df


def neutralization_cap(data,market_cap):
    '''
    市值中性
    这里必须确保data和market_cap的时间和股票数量都一致。也就是应当两表一样长
    :param data:
    :param market_cap:市值数据
    :return:
    '''
    data.index.names = ['TRADE_DT', 'S_INFO_CODE']
    market_cap.index.names = ['TRADE_DT', 'S_INFO_CODE']
    diff_index = data.index.difference(market_cap.index)
    if len(diff_index!=0):
        raise ValueError("data 和 market_cap 的索引不一致，请确保时间和股票数量一致")
    if not isinstance(market_cap.index, pd.MultiIndex):
        market_cap = market_cap.stack().to_frame()
    # 计算市值的均值（按日期分组）
    market_cap_mean = market_cap.groupby(level=0).mean()
    # 计算市值与均值的差值
    market_cap_diff = market_cap - market_cap_mean
    # 计算线性回归的斜率 (slope) 和截距 (intercept)
    slope = (market_cap_diff.values[:,None] * data).groupby(level=0).sum() / (market_cap_diff ** 2).groupby(level=0).sum().values[:,None]
    intercept = data.groupby(level=0).mean() - slope * market_cap_mean.values[:,None]
    slope_broadcasted = slope.reindex(market_cap.index, level=0)
    intercept_broadcasted = intercept.reindex(market_cap.index, level=0)
    liner = slope_broadcasted * market_cap.values[:,None] + intercept_broadcasted
    res_liner = data - liner
    return res_liner

def neutralization_ind(factor, ind_int_pro):
    '''
    行业中性
    :param factor: 具有复合索引的因子表，复合索引要求是(日期, 股票代码)其顺序不能变，且应当按照日期排序
    :param ind_int_pro: 行业分类表
    :return:
    '''
    factor.index.names = ['TRADE_DT', 'S_INFO_CODE']
    trade_date = factor.index.get_level_values(0).unique().tolist()
    factor_fill = factor.fillna(0)
    emp = []
    # 需要遍历每天,但可以同时对多个因子进行中性化
    # 这个实现方式本质上是通过sklearn的线性回归来实现的
    # 经过验证，sklearn比statsmodels的速度更快，能节省85%的时间。在CPU下应该属于最快的运行速度
    # 如果在非常大的样本上比如一次计算多年多个因子，可能会出现效率不足，时间增长的情况
    # 未来可以考虑使用cupy或cuml在GPU上进行加速运算
    for ii in trade_date:
        factor_row = factor_fill.loc[ii]  # 几个输入变量要求提前统一行和列
        ind_row = ind_int_pro.loc[ii]
        ind_dummies = pd.get_dummies(ind_row) * 1.
        # 进行线性回归
        lin_ols = LinearRegression().fit(ind_dummies.values, factor_row.values)
        # 进行预测
        lin_pred = lin_ols.predict(ind_dummies.values)
        # 计算残差
        residuals = (factor_row - lin_pred)
        emp.append(residuals)
    neu_result = pd.concat(emp, axis=0)
    neu_result.index = factor_fill.index
    return neu_result
