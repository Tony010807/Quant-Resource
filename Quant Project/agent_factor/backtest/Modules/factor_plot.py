
import numpy as np
import os
import pandas as pd
import matplotlib.pyplot as plt
from matplotlib.ticker import PercentFormatter
from scipy.stats import gaussian_kde, probplot

# 设置字体为 SimHei
plt.rcParams['font.sans-serif'] = ['SimHei']  # 用来正常显示中文标签
plt.rcParams['axes.unicode_minus'] = False    # 用来正常显示负号


# def plot_monthly_indicator(net_value, pool_df, benchmark_df):
#     """
#     绘制月频指标均值
#     :param indicator: 评价指标名
#     :param color_value: 绘制颜色的临界值
#     :return: fig_monthly_indicator
#     """
#
#     def _plot_monthly_indicator(indicator, color_value):
#         """
#         绘制月频指标均值
#         :param indicator: 评价指标名
#         :param color_value: 绘制颜色的临界值
#         :return: fig_monthly_indicator
#         """
#         # 基准月频最后一个数据
#         benchmark_mean_df = benchmark_strategy_df.resample('ME', on='date')['benchmark_net_worth'].last()
#
#         # 指标月频均值
#         indicator_mean_df = benchmark_strategy_df.resample('ME', on='date')[indicator].mean()
#
#         # 确保 index 是字符串格式
#         benchmark_mean_df.index = benchmark_mean_df.index.strftime('%Y-%m')
#         indicator_mean_df.index = indicator_mean_df.index.strftime('%Y-%m')
#
#         # 绘制颜色的临界值
#         colors = ['pink' if value >= color_value else 'skyblue' for value in indicator_mean_df]
#
#         # 创建画布
#         fig_indicator_mean, ax0 = plt.subplots(figsize=(16, 6))
#
#         # 绘制条形图
#         ax0.bar(indicator_mean_df.index, indicator_mean_df, label=f'{indicator}', color=colors)
#         ax0.set_ylabel('indicator_mean')
#         ax0.legend(loc='upper left')
#         ax0.tick_params(axis='x', rotation=90)
#
#         # 绘制基准净值
#         ax00 = ax0.twinx()
#         ax00.plot(benchmark_mean_df.index, benchmark_mean_df, label=f'benchmark_net_worth', linestyle='-',color='gray')
#         ax00.set_ylabel('net_worth')
#         ax00.legend(loc='upper right')
#
#
#         # 设置title
#         if indicator == 'strategy_excess_rate':
#             indicator_name = '超额胜率'
#         elif indicator == 'strategy_win_rate':
#             indicator_name = '正收益胜率'
#         elif indicator == 'strategy_loss_ratio':
#             indicator_name = '盈亏比'
#         elif indicator == 'strategy_pctChg':
#             indicator_name = '收益率'
#         elif indicator == 'excess_flag':
#             indicator_name = '超额天数比例'
#         elif indicator == 'len_flag':
#             indicator_name = '选股个数'
#         # 月频均值
#         indicator_mean = benchmark_strategy_df[indicator].mean()
#
#         # 大于color_value的比例
#         indicator_ratio = round((indicator_mean_df >= color_value).sum() / len(indicator_mean_df) * 100, 2)
#
#         code_id = benchmark_strategy_df['code'].iloc[0]
#         start_date = benchmark_strategy_df['date'].iloc[0].strftime('%Y-%m-%d')
#         end_date = benchmark_strategy_df['date'].iloc[-1].strftime('%Y-%m-%d')
#         ax0.set_title(f"{start_date}-{end_date}, {code_id}, {indicator_name}，月频均值:{round(indicator_mean, 2)}, 颜色区分值:{color_value}, 大于{color_value}比例:{indicator_ratio}%")
#
#         return fig_indicator_mean
#
#     # 基准行情_策略细节_df
#     benchmark_strategy_df = strategy_stock_selection_details(pool_df, benchmark_df)
#
#
#     # 超额胜率(每天选股有超额的数量/选股总数量, 月频均值)
#     fig_strategy_excess_rate = _plot_monthly_indicator('strategy_excess_rate', color_value=50)
#
#     # 选股胜率(每天选股正收益的数量/选股总数量, 月频均值)
#     fig_strategy_win_rate = _plot_monthly_indicator('strategy_win_rate', color_value=50)
#
#     # 选股盈亏比(每天选股正收益率和/abs(负收益率和)，月频均值)
#     fig_strategy_loss_ratio = _plot_monthly_indicator('strategy_loss_ratio', color_value=1)
#
#     # 选股收益率(每天选股收益率均值(因子收益率)，月频均值)
#     fig_strategy_pctChg = _plot_monthly_indicator('strategy_pctChg', color_value=0)
#
#     # 超额天数比例(选股有超额的天数/每月交易天数)
#     fig_excess_flag = _plot_monthly_indicator('excess_flag', color_value=0.5)
#
#     # 选股个数(每天选股的个数，月频均值)
#     fig_len_flag = _plot_monthly_indicator('len_flag', color_value=50)
#
#
#     return fig_strategy_excess_rate, fig_strategy_win_rate, fig_strategy_loss_ratio, fig_strategy_pctChg, fig_excess_flag, fig_len_flag


def _draw_lines(ax, data, *, reference_y, highlight=None):
    """按列绘制曲线，可突出指定序列并添加水平参考线。"""
    for column in data.columns:
        style = {'color': '#0f172a', 'linewidth': 2.6, 'zorder': 4} if column == highlight else {}
        ax.plot(data.index, data[column], label=column, **style)
    if reference_y is not None:
        ax.axhline(reference_y, color='#64748b', linestyle='--', linewidth=1)


def _mark_period(ax, rows):
    """在图中标出实际样本外起点，并用不同底色区分样本内外区间。"""
    if rows is None or not rows.iloc[0].split_date:
        return
    outside = rows.loc[rows.period == "OOS"]
    if outside.empty:
        return
    date = pd.Timestamp(outside.iloc[0].start_date)
    left, right = ax.get_xlim()
    boundary = ax.convert_xunits(date)
    ax.axvspan(left, boundary, color="#eaf4fc", zorder=-5)
    ax.axvspan(boundary, right, color="#fff1e2", zorder=-5)
    ax.axvline(date, linestyle="--", linewidth=1.4, color="#684b55")
    ax.set_xlim(left, right)


def _caption(rows, ic=False):
    """根据各区间汇总指标生成 IC 图或净值图的标题补充信息。"""
    if rows is None or (ic and not rows.iloc[0].split_date):
        return ""
    parts = [f"Direction {rows.iloc[0].direction:+d}"]
    periods = ["Full"]
    if ic:
        parts.append(f"Split {rows.iloc[0].split_date}")
        periods = []
    if rows.iloc[0].split_date:
        periods.extend(["IS", "OOS"])
    for period in periods:
        block = rows.loc[rows.period == period]
        if block.empty:
            parts.append(f"{period} unavailable")
        elif ic:
            row = block.loc[block.scope == "factor"].iloc[0]
            parts.append(f"{period} RankIC {row.spearman_ic_mean:.4f}  ({int(row.spearman_ic_days)} days)")
        else:
            row = block.loc[block.scope == "long_short"].iloc[0]
            parts.append(f"{period} L/S ann. {row.anl_return:.2%}  DD {row.max_drawdown:.2%}")
    return "\n" + "  |  ".join(parts)


def plot_return_curve(
    nav, excess, path, name, *,
    title, highlight, benchmark_label, benchmark_nav, ic_summary, periods=None,
):
    """Plot portfolio and benchmark NAVs, with relative excess returns below."""
    with plt.rc_context({'font.sans-serif': ['SimHei', 'PingFang SC', 'DejaVu Sans']}):
        fig, (nav_ax, excess_ax) = plt.subplots(
            2, 1, sharex=True, height_ratios=(3, 2), figsize=(11, 8), layout='constrained',
        )
        try:
            _draw_lines(nav_ax, nav, reference_y=1.0, highlight=highlight)
            if benchmark_nav.notna().any():
                nav_ax.plot(benchmark_nav.index, benchmark_nav, label=benchmark_label,
                            color='#475569', linestyle='-.', linewidth=1.7)
            mean = ic_summary["spearman_ic_mean"]
            icir = ic_summary["spearman_icir"]
            ic_days = ic_summary["spearman_ic_days"]
            mean_label = f'{mean:.4f}' if pd.notna(mean) else 'N/A'
            icir_label = f'{icir:.4f}' if pd.notna(icir) else 'N/A'
            nav_ax.set_title(
                f'{title} · Return Curve\n'
                f'Spearman IC Mean {mean_label} · ICIR {icir_label} · Valid IC Days {int(ic_days):,}' + _caption(periods),
                parse_math=False, fontsize=10,
            )
            nav_ax.set_ylabel('Net asset value')
            nav_ax.legend(loc='best', ncols=2)

            _draw_lines(excess_ax, excess, reference_y=None)
            excess_ax.axhline(0.0, label=f'{benchmark_label} · 0%',
                              color='#475569', linestyle='-.', linewidth=1.7)
            excess_ax.set_title('Group excess returns vs. benchmark')
            excess_ax.set_ylabel('Relative excess return')
            excess_ax.yaxis.set_major_formatter(PercentFormatter(1))
            excess_ax.set_xlabel('Trading date')
            excess_ax.legend(loc='best', ncols=2)
            for ax in (nav_ax, excess_ax):
                _mark_period(ax, periods)
            if excess.isna().all().all():
                excess_ax.text(.5, .5, 'Insufficient overlapping benchmark dates',
                               transform=excess_ax.transAxes, ha='center')
            fig.savefig(os.path.join(path, name), dpi=150)
        finally:
            plt.close(fig)


def _draw_ic_distribution(daily_ic, hist_ax, qq_ax):
    """绘制有效 IC 的直方图和正态 Q-Q 图，样本不足时标注原因。"""
    label = daily_ic.name.replace("_", " ")
    values = daily_ic.dropna()
    mean, std = values.mean(), values.std()
    edges = np.linspace(-1, 1, 31)
    hist_ax.hist(values, bins=edges, color='#93bddd', edgecolor='#315e7a')
    if len(values):
        hist_ax.axvline(mean, color='#1e3a5f', linestyle='--', linewidth=1.3)
    hist_ax.set(xlim=(-1, 1), xlabel=f'Daily {label}', ylabel='Count', title=f'{label} distribution')
    mean_text = f'{mean:.4f}' if len(values) else 'n/a'
    std_text = f'{std:.4f}' if len(values) > 1 else 'n/a'
    hist_ax.text(.04, .95, f'N = {len(values):,}\nMean = {mean_text}\nStd = {std_text}',
                 transform=hist_ax.transAxes, va='top',
                 bbox={'facecolor': 'white', 'edgecolor': '#94a3b8', 'alpha': .95})
    qq_ax.set(title='Normal Q–Q plot', xlabel='Theoretical normal quantiles',
              ylabel=f'Observed standardized {label}')
    if values.nunique() > 1 and std > 0:
        x = np.linspace(-1, 1, 400)
        count_density = gaussian_kde(values)(x) * len(values) * (edges[1] - edges[0])
        hist_ax.plot(x, count_density, color='#165e8b', linewidth=1.8)
        theoretical, observed = probplot((values - mean) / std, fit=False)
        limit = max(np.abs(theoretical).max(), np.abs(observed).max()) * 1.04
        qq_ax.plot([-limit, limit], [-limit, limit], color='#b45344', linewidth=1.3)
        qq_ax.scatter(theoretical, observed, s=9, color='#165e8b', alpha=.65)
        qq_ax.set(xlim=(-limit, limit), ylim=(-limit, limit), aspect='equal')
    else:
        qq_ax.text(.5, .5, 'Q–Q plot requires at least two distinct IC values',
                   transform=qq_ax.transAxes, ha='center', va='center', wrap=True)


def plot_ic_analysis(result, path, name, *, title):
    """绘制并保存每日 IC、累计 IC 和分布图，按分析结果附加自相关及衰减曲线。"""
    daily = result["daily_ic"]
    panels = [
        (f"Daily IC ({result['position_time']}d return)", daily),
        ("Cumulative IC", result["cumulative_ic"]),
    ]
    if not result["autocorr"].empty:
        panels.append(("Factor autocorrelation", result["autocorr"]))
    if not result["ic_decay"].empty:
        panels.append(("Mean 1d IC by lag", result["ic_decay"]))
    heights = [1, 1] + [1.6] * len(daily.columns) + [1] * (len(panels) - 2)
    with plt.rc_context({'font.sans-serif': ['SimHei', 'PingFang SC', 'DejaVu Sans']}):
        fig = plt.figure(figsize=(11, 2.8 * sum(heights)), layout='constrained')
        try:
            fig.suptitle(f'{title} · IC Analysis' + _caption(result.get('periods'), ic=True), fontsize=11, parse_math=False)
            grid = fig.add_gridspec(len(heights), 2, height_ratios=heights)
            for i, column in enumerate(daily.columns, 2):
                _draw_ic_distribution(daily[column], fig.add_subplot(grid[i, 0]), fig.add_subplot(grid[i, 1]))
            for i, (label, data) in enumerate(panels):
                row = i if i < 2 else i + len(daily.columns)
                ax = fig.add_subplot(grid[row, :])
                lines = data.rename(columns=lambda c: c.replace("_autocorr_", " ").replace("_", " "))
                _draw_lines(ax, lines, reference_y=0.0)
                ax.set(ylabel=label, xlabel="Lag (trading days)" if data is result["ic_decay"] else "Trading date")
                if data is not result["ic_decay"]:
                    _mark_period(ax, result.get("periods"))
                ax.legend(loc="best", ncols=min(3, len(lines.columns)), fontsize=9)
                if not data.notna().any().any():
                    ax.text(.5, .65, "Insufficient observations", transform=ax.transAxes, ha="center")
            fig.savefig(os.path.join(path, name), dpi=150)
        finally:
            plt.close(fig)


BENCHMARK_LABELS = {
    "000300": "CSI 300 Price Index",
    "H00300": "CSI 300 Total Return",
}


def plot_factor(name, nav, benchmark_nav, excess, ic_result, staging):
    """绘制单因子的净值和 IC 分析图。"""
    from .factor_portfolio import LONG_SHORT

    group_count = len(excess.columns)
    benchmark_label = BENCHMARK_LABELS.get(benchmark_nav.name.split(".")[0], "Benchmark")
    ic_summary = ic_result["summary"]
    spread_label = f"Long G{group_count} / Short G1"
    group_labels = {group: f"Group {group}" for group in range(1, group_count + 1)}
    plot_return_curve(
        nav.rename(columns={**group_labels, LONG_SHORT: spread_label}),
        excess.rename(columns=group_labels), staging, "return_curve.png",
        title=name, highlight=spread_label, benchmark_label=benchmark_label, benchmark_nav=benchmark_nav,
        ic_summary=ic_summary, periods=ic_result.get("periods"),
    )
    plot_ic_analysis(ic_result, staging, "ic_analysis.png", title=name)
