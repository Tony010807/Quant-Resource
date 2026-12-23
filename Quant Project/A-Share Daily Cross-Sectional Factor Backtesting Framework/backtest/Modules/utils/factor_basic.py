'''
因子模块领域的基础项目，提供一些基础功能的实现。实现基于xarray的一些数据操作
'''
import pandas as pd
import numpy as np




def compare_functions(func1, func2, input_data, input_data2=None):
    """
    比较基于传统pandas方法和基于xarray方法计算两个相同功能函数的运行时间和比较结果
    :param func1: 第一个函数
    :param func2: 第二个函数
    :param input_data: 函数的输入数据
    :return: 无返回值，直接打印比较结果
    """
    # 测量第一个函数的运行时间
    import time
    start_time = time.perf_counter()
    if input_data2 is None:
        result1 = func1(input_data)
    else:
        result1 = func1(input_data,input_data2)
    end_time = time.perf_counter()
    elapsed_time1 = end_time - start_time
    print(f"{func1.__name__} 运行时间: {elapsed_time1} 秒")
    # 测量第二个函数的运行时间
    start_time = time.perf_counter()
    if input_data2 is None:
        result2 = func2(input_data)
    else:
        result2 = func2(input_data,input_data2)
    end_time = time.perf_counter()
    elapsed_time2 = end_time - start_time
    print(f"{func2.__name__} 运行时间: {elapsed_time2} 秒")
    # 比较两个函数的结果是否相同
    if result1.equals(result2):
        print(f"{func1.__name__},{func2.__name__}两个函数的结果相同")
    else:
        print(f"{func1.__name__},{func2.__name__}两个函数的结果不同")

def data_align(factor, data, method="inner"):
    '''
    将因子表与其他表行列进行对齐,效果仿照pandas中的align函数，但是可以支持带复合索引的三维因子表和其他数据进行对齐
    使用该函数必须保证factor和data两个df的行列时同类型的数据
    该函数同时执行行列的对齐
    pandas中的align函数，可以实现二维两表的对齐，但是效率较低，这里没有采用
    :param factor: 因子表
    :param data: 需要与因子表进行对齐的表格，支持二维数据输出和三维数据输入
    :param method: inner 取交集（默认），outer 取并集，quotes 按行情矩阵对齐双索引因子 Series
    :return: 对齐后的因子和数据。quotes 模式保留完整行情，屏蔽缺报价的信号。
    '''
    if method == "quotes":
        signal = factor.unstack().reindex(index=data.index, columns=data.columns)
        return signal.where(data.notna()), data

    # 记录 data 的原始索引类型
    is_data_multiindex = isinstance(data.index, pd.MultiIndex)
    is_factor_multiindex = isinstance(factor.index, pd.MultiIndex)
    # 将 factor 的索引统一为 MultiIndex
    if not isinstance(factor.index, pd.MultiIndex):
        factor = factor.stack()
    # 将 data 的索引统一为 MultiIndex
    if not is_data_multiindex:
        data = data.stack()  # 转换为 MultiIndex
    if method=="outer":
        union_index = factor.index.union(data.index)
        factor_after = factor.reindex(union_index)
        data_after = data.reindex(union_index)
        return factor_after,data_after
    elif method=="inner":
        intersection_index=factor.index.intersection(data.index)
        factor_after = factor.loc[intersection_index]
        data_after = data.loc[intersection_index]
    else:
        raise ValueError("method should be 'outer', 'inner' or 'quotes'")
    factor_after.index.names = ['TRADE_DT', 'S_INFO_CODE']
    data_after.index.names = ['TRADE_DT', 'S_INFO_CODE']
    # 排序索引
    factor_after = factor_after.sort_index(level=0).sort_index(level=1)
    data_after = data_after.sort_index(level=0).sort_index(level=1)
    # 恢复 data 的原始索引结构
    if not is_data_multiindex:
        data_after = data_after.unstack()  # 恢复为单索引
    if not is_factor_multiindex:
        factor_after = factor_after.unstack()  # 恢复为单索引
    return factor_after,data_after


# def data_process(factor, market_return):
#     '''
#     该函数专门用于处理目标收益率与基准收益率的关系，将基准收益率和目标收益率进行统一
#     处理的维度是二维对二维，只统一日期。
#     在beta，索提诺比率等的计算中使用这个函数
#     :param market_return:
#     :return:
#     '''
#     factor_date=set(factor.index.unique())
#     market_return_date=set(market_return.index.unique())
#     bench_date=sorted(list(factor_date.union(market_return_date)))
#     factor=factor.reindex(bench_date)
#     market_return=market_return.reindex(bench_date)
#     if market_return.ndim==1:#如果market_return是Series
#         market_return=pd.DataFrame(market_return)
#     if isinstance(market_return, np.ndarray):
#         if market_return.ndim==1:#对于（n,)这种一维的向量，需要先将其变为二维，才能广播
#             market_return=pd.DataFrame(market_return[:,None])
#         else:
#             market_return=pd.DataFrame(market_return)
#     return factor,market_return

def factor_group(data, group_num=10,group_method='max',position_time=5):
    '''
    根据股票的因子值大小，将股票分为若干组，并给出每个股票在最大组或者最小组的权重。
    :param data: 因子信息表，pd.MutiIndex DataFrame
    :param group_num: 分组数
    :param position_time: 调仓期限，默认5天。即默认周度调仓
    :return: 因子分组后的权重
    '''
    if isinstance(data.index, pd.MultiIndex):
        data.index.names = ['TRADE_DT', 'S_INFO_CODE']
        date=pd.DataFrame(data.index.get_level_values(0).unique())
        data_rank = (data.groupby(level=0).rank(pct=True,method='first') * group_num).apply(np.ceil)
        # data_rank即为所要提取的那一组（最大组or最小组）
        if group_method=='max':
            data_rank=data_rank.where(data_rank==group_num,np.nan)*(1/group_num)
        # 按照日期分组，并对每个组内的值为group_num的值进行赋值
        elif group_method=='min':
            data_rank = data_rank.where(data_rank == 1, np.nan)
        else:
            raise ValueError('group_method input error')
        data_weight = (data_rank / data_rank.groupby(level=0).count())
        # 不能被整除的日期，说明是不是调仓期
        if position_time==1:
            return data_weight
        else:
            pos_change=date.iloc[~(date.index%position_time==0),:].values[:,0]
        # # 使用 pd.IndexSlice 进行筛选
            idx = pd.IndexSlice
            # 将非调仓期的数据置为nan
            # 这里不能直接ffill，否则从逻辑上，有些后面本来不该数的位置会被ffill
            data_weight.loc[idx[pos_change, :], :]=np.nan
            return data_weight
    else:
        date = pd.DataFrame(data.index.unique())
        data_rank = (data.rank(axis=1,pct=True,method='first') * group_num).apply(np.ceil)
        if group_method=='max':
            data_rank = data_rank.where(data_rank == group_num, np.nan) * (1 / group_num)
        elif group_method=='min':
            data_rank = data_rank.where(data_rank == 1, np.nan)
        else:
            raise ValueError('group method is wrong')
        # 按照日期分组，并对每个组内的值为group_num的值进行赋值
        data_weight = (data_rank / data_rank.count(axis=1).values[:, None])
        if position_time==1:
            return data_weight
        else:
            # 不能被整除的日期，说明是不是调仓期
            pos_change = date.iloc[~(date.index % position_time == 0), :].values[:, 0]
            data_weight.loc[pos_change, :] = np.nan
            return data_weight


def repeat_view_3d(matrix,repeat_num):
    """沿第二个维度连续重复三维数组中的每一行，保持页数和列数不变。"""
    shape = matrix.shape
    reshape = matrix.reshape(shape[0] * shape[1], shape[2])  # 把页坐标消掉,多页的多个二维合成一个二维
    repeat = np.broadcast_to(reshape, (repeat_num, reshape.shape[0], reshape.shape[1]))  # 只能往高维扩展,扩展n页出来
    transpose = repeat.transpose(1, 0, 2)  # 转置
    ret = transpose.reshape(shape[0], repeat_num * shape[1], shape[2])  # 页数,列数不变,行数repeat了num倍
    return ret

def shift_2d(matrix,num):
    '''
    实现不同数据类型下的shift操作（二维）
    Args:
        matrix:
        num: shift的单位
    Returns:

    '''
    if isinstance(matrix, pd.DataFrame) or isinstance(matrix, pd.Series):
        shift_result=matrix.shift(num)
    elif isinstance(matrix, np.ndarray):
        shift_result = np.empty_like(matrix)
        if num > 0:
            shift_result[:num] = np.nan
            shift_result[num:] = matrix[:-num]
        elif num < 0:
            shift_result[num:] = np.nan
            shift_result[:num] = matrix[-num:]
        else:
            shift_result[:] = matrix
    else:
        raise ValueError(f'该类型暂不支持，请检查数据类型')
    return shift_result
def shift_3d(matrix,num):
    '''
    三维的shift
    Args:
        matrix:
        num:
    Returns:

    '''
    shift_result = np.empty_like(matrix)
    if num > 0:
        shift_result[:, :num, :] = np.nan
        shift_result[:, num:, :] = matrix[:, :-num, :]
    elif num < 0:
        shift_result[:, num:, :] = np.nan
        shift_result[:, :num, :] = matrix[:, -num:, :]
    else:
        shift_result[:] = matrix
    return shift_result

def ffill(matrix,axis=0):
    '''
    实现pandas中的ffill，即用nan值的前一个非nan值对nan值进行填充
    :param matrix:
    :param axis:
    :return:
    '''
    if isinstance(matrix, pd.DataFrame) or isinstance(matrix, pd.Series):
        fill_result=matrix.ffill(axis=axis)
        return fill_result
    elif isinstance(matrix, np.ndarray):
        is_nan = np.isnan(matrix)
        #这里对维度进行了进行了区分
        row_num = matrix.shape[0]
        columns_num = matrix.shape[1]
        row_index = np.arange(row_num)[:, None]
        columns_index = np.arange(columns_num)
        con_fill = np.where(~is_nan, row_index, 0)  # 在不为空的位置把横坐标填上去,是nan的填成0
        row_index_fill = np.maximum.accumulate(con_fill)
        after_fill = matrix[row_index_fill, columns_index]
        return after_fill


def time_duration(data, duration=None, start_date=None, end_date=None):
    '''
    按起止日期或 duration（1w、1m、1q、1y，也支持中文周期）截取数据。

    duration="signal" 用于已按行情日历升序对齐的日期 × 股票信号矩阵。
    从首个有效信号日截到末个有效信号后的第二个行情日（如有），无信号时返回空表。
    '''
    # 检查参数互斥性
    if duration is not None and (start_date is not None or end_date is not None):
        raise ValueError("duration参数与start_date/end_date不能同时使用")
    if duration == "signal":
        signal_days = np.flatnonzero(data.notna().any(axis=1))
        if not len(signal_days):
            return data.iloc[:0]
        return data.iloc[signal_days[0]:signal_days[-1] + 3]
    dates = data.index.get_level_values(0)
    if duration is not None:
        calendar = dates.unique().sort_values()
        if calendar.empty:
            return data
        if duration in ("1w", "最近一周"):
            start_date = calendar[-5:][0]
        else:
            months = {"1m": 1, "1q": 3, "1y": 12, "最近一月": 1, "最近一季": 3, "最近一年": 12}
            if duration not in months:
                raise ValueError(f"无效 duration 参数: {duration}")
            start_date = calendar[-1] - pd.DateOffset(months=months[duration])
    if start_date is not None:
        data = data[dates >= start_date]
    if end_date is not None:
        data = data[data.index.get_level_values(0) <= end_date]
    return data


def nd_to_xr(arr,td,scode):
    """按交易日、证券代码和特征重塑数组，返回带坐标的 xarray 数据数组。"""
    fname = ['close', 'open', 'high', 'low', 'volume', 'return_rate']
    if len(arr.shape) == 1:
        arr=arr[:,np.newaxis]
    if len(arr.shape) > 2:
        raise ValueError(f"Input array must be 2-dimensional,now is,{arr.shape}")
    if arr.shape[0]!= len(scode)*len(td):
        raise ValueError(f"Input array must have {len(scode)*len(fname)} columns,now is {arr.shape[1]}")
    arr=arr.reshape(int(arr.shape[0]/len(scode)),len(scode),arr.shape[1])
    print(arr.shape)
    import xarray as xr

    xarr = xr.DataArray(arr, dims=['TRADE_DT','S_INFO_CODE', 'feature'],
                        coords={'TRADE_DT': td, 'S_INFO_CODE': scode, 'feature': fname[0]})
    return xarr

