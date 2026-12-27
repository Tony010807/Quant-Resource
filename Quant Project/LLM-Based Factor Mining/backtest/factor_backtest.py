"""Run a daily factor backtest from local Parquet files."""

# 日常回测从 Streamlit 的“自定义回测”发起，启动命令见项目根目录 agent_factor_main.py 文件头。
# 以下保留看板调用引擎时的参数示例，便于增改参数。单独运行脚本不会生成回测结果。
#
# Windows PowerShell
# .\windows_runtime\python\python.exe -X utf8 -B .\backtest\factor_backtest.py --factor-dir "Final Result\factor_result\20261214_184551_818981" --output-dir "Final Result\backtest_experiments\<实验时间>" --flat-output --start-date 2020-01-01 --split-date 2024-01-01 --end-date 2026-12-14 --position-time 20 --workers 4

# macOS / Linux
# python -B backtest/factor_backtest.py --factor-dir "Final Result/factor_result/20261214_184551_818981" --output-dir "Final Result/backtest_experiments/<实验时间>" --flat-output --start-date 2020-01-01 --split-date 2024-01-01 --end-date 2026-12-14 --position-time 20 --workers 4

# 回测场景               | 在脚本名后使用以下参数组合（替换上方示例参数）
# -----------------------+----------------------------------------------------------------------
# 全区间每日调仓         | 无需追加参数
# 每 5 个交易日调仓      | --position-time 5
# 样本内外验证           | --split-date 2024-01-01 --workers 4
# 样本内外验证并定期调仓 | --split-date 2024-01-01 --position-time 20 --workers 4
# 仅指定开始日           | --start-date 2020-01-01
# 仅指定截止日           | --end-date 2025-12-31
# 限定区间并切分样本     | --start-date 2020-01-01 --split-date 2024-01-01 --end-date 2026-12-14
# 最近一个月             | --duration 1m
# 指定因子批次           | --factor-dir "Final Result/factor_result/20261214_184551_818981"
# 单独保存一组结果       | --position-time 5 --output-dir "<看板创建的实验目录>" --flat-output

# 参数            | 默认值        | 用途与取值
# ----------------+---------------+------------------------------------------------------------
# --position-time | 1             | 调仓间隔，单位为交易日。正整数，也可写作 --position_time
# --groups        | 5             | 按因子排名分组，至少 2 组
# --slippage      | 0.002         | 单边滑点 0.20%
# --commission    | 0.0002        | 单边手续费 0.02%
# --start-date    | 行情首日      | 开始日（含），日期参数统一用 YYYY-MM-DD
# --end-date      | 行情末日      | 截止日（含），IC 也不使用之后的行情
# --duration      | 未指定        | 截至行情末日，1w 为 5 个交易日，1m、1q、1y 为 1、3、12 个月
# --split-date    | 不切分        | 样本外起始日（含），按样本内已实现的 RankIC 确定全程方向
# --neutralize    | size_industry | 市值与行业联合中性化。其他选项为 size、industry、none
# --pearson       | 关闭          | 额外计算 Pearson IC 和自相关
# --half-life     | 关闭          | 计算 1 至 20 期 IC 衰减和半衰期
# --workers       | 10            | 并行进程数，内存不足时可调小，1 为单进程
# --factor-dir    | 见下表        | 递归搜索因子文件
# --benchmark     | 见下表        | 单一基准指数日收盘行情
# --output-dir    | 由看板指定    | 看板为每个新实验创建独立目录，引擎只在该目录中保存结果
# --flat-output   | 看板传入      | 因子目录与汇总表同级，研报 ID 写入汇总表
#
# --duration 与 --start-date、--end-date 互斥。--split-date 可与任一时间范围搭配。
# 首个有效信号的下一交易日收盘建仓，到期信号无效时顺延，从实际调仓日重新计数。跨样本分界日连续计数。
# 非调仓日保持持股数量不变，照常估值并计算 IC。详见「说明/回测说明.md」第 03 节。

# 输入与输出   | 默认路径（相对项目根目录）
# -------------+----------------------------------------------------------
# --factor-dir | Final Result/factor_result/
# --benchmark  | Final Result/market_data/csi300.parquet
# --output-dir | Final Result/backtest_experiments/<实验时间>/（由看板创建并传入）
# 回测日志     | 实验目录下的 backtest.log
# 每个因子输出 metric_summary.csv、ic_summary.csv、return_curve.png 和 ic_analysis.png。

import sys

sys.dont_write_bytecode = True

import argparse
from datetime import datetime
import io
import json
import re
from concurrent.futures import ProcessPoolExecutor, as_completed
from contextlib import redirect_stderr, redirect_stdout
from hashlib import sha256
from multiprocessing import get_context
from pathlib import Path
from tempfile import TemporaryDirectory
from time import perf_counter

import matplotlib
import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parent
FACTOR_RESULTS = ROOT.parent / "Final Result" / "factor_result"

# The embedded Windows interpreter uses python310._pth instead of the script directory.
sys.path.insert(0, str(ROOT))
# 各层由本入口统一调度，同时保留旧脚本使用的导入名称。
from Modules.factor_data import (
    DATE, STOCK, PRICE, KEYS, FACTOR_SUFFIX, InsufficientData, parse_dates, read_panel,
    numeric_columns, read_basic_data, read_prices, read_benchmark, factor_chunks, factor_name,
    find_factor_files, read_batch_factor, read_market_cap, read_industry,
)
from Modules.factor_preprocess import METHODS, prepare_exposures, prepare_signal, select_quotes
from Modules.factor_portfolio import LONG_SHORT, group_nav
from Modules.factor_ic import IC, IC_analysis
from Modules.factor_evaluate import (
    FACTOR_SCOPE, PORTFOLIO_COLUMNS, SUMMARY_COLUMNS, anl_return, anl_std, calmar_ratio,
    max_drawdown, relative_excess_return, sharpe, build_summary, compare_benchmark,
)
from Modules.factor_plot import BENCHMARK_LABELS, plot_factor, plot_ic_analysis, plot_return_curve
from Modules.factor_results import (
    report_folder,
    backtest_log, stage_factor_output, save_batch_results, publish_output,
)


MARKET_DATA = ROOT.parent / "Final Result" / "market_data"
BASIC_FILE = MARKET_DATA / "basic_data.parquet"
DEFAULT_WORKERS = 10


def load_inputs(args):
    """按回测区间和中性化方式加载行情，返回价格矩阵、基准序列和预处理所需的暴露数据。"""
    method = args.neutralize
    use_cap = method in ("size", "size_industry")
    use_industry = method in ("industry", "size_industry")
    if not BASIC_FILE.is_file():
        raise ValueError(f"缺少 {BASIC_FILE}，请先运行 python market_data/refresh_market_data.py")
    prices, cap, industry, state = read_basic_data(BASIC_FILE, use_cap=use_cap, use_industry=use_industry)
    quotes = select_quotes(prices, start_date=args.start_date, end_date=args.end_date, duration=args.duration)
    exposures = prepare_exposures(quotes, cap, industry, method, state=state)
    if args.split_date is not None and not (quotes.index[0] < args.split_date <= quotes.index[-1]):
        raise ValueError("分界日期须在所选行情范围内，且两侧均有交易日")
    return quotes, read_benchmark(args.benchmark), exposures


def run_factor(values, quotes, group_count, cost_rate, *, exposures, split_date=None, position_time=1,
               include_pearson_ic=False, calculate_half_life=False):
    """对单个因子做预处理、方向判定和组合回测，返回净值、IC 分析、末次信号日和分段指标。"""
    signal, prices, quotes = prepare_signal(values, quotes, exposures)
    direction = 1
    notes = []
    if split_date is not None:
        ####### 样本内方向筛选：只使用分界日前已完整实现的持有期收益确定因子方向
        inside = signal.loc[signal.index < split_date]
        # 因子可能提前结束。IC 使用区间内完整行情，组合净值日期保持原规则。
        split_pos = quotes.index.searchsorted(split_date)
        is_quotes = quotes.iloc[quotes.index.get_loc(signal.index[0]):split_pos]
        if len(is_quotes) < position_time + 2:
            raise InsufficientData("样本内交易日不足，无法确定方向")
        raw = IC(inside, is_quotes, position_time=position_time).mean()
        if not np.isfinite(raw):
            raise InsufficientData("样本内无有效 RankIC，无法确定方向")
        if raw == 0:
            notes.append("样本内RankIC为零，保留原方向")
        direction = -1 if raw < 0 else 1
        signal = signal * direction

    nav = group_nav(signal, prices, group_count, cost_rate, position_time=position_time,
                    state=exposures.state.loc[signal.index])
    methods = ("spearman", "pearson") if include_pearson_ic else ("spearman",)
    data_end = signal.last_valid_index().strftime("%Y-%m-%d")
    options = dict(methods=methods, calculate_half_life=calculate_half_life, position_time=position_time)
    result = IC_analysis(signal, quotes, **options)
    periods = {"Full": (nav, result["summary"])}
    if split_date is not None:
        cut = nav.index.searchsorted(split_date)
        for label, part in (("IS", nav.iloc[:cut]), ("OOS", nav.iloc[cut:])):
            if part.empty:
                notes.append(f"{label}无数据")
                continue
            if label == "OOS":
                base = nav.iloc[cut-1]
                part = part.div(base.where(base > 0))
            ####### 分段 IC 筛选：样本内外分别截取行情，排除跨界收益窗口
            period_quotes = is_quotes if label == "IS" else quotes.loc[split_date:]
            stats = IC_analysis(signal.loc[part.index], period_quotes, **options)["summary"]
            if stats["spearman_ic_days"] < 2:
                notes.append(f"{label}有效IC不足2日")
            periods[label] = (part, stats)
    frames = []
    for period, (curve, stats) in periods.items():
        stats["raw_rank_ic"] = stats["spearman_ic_mean"] * direction
        rows = build_summary(values.name, curve, group_count, stats)
        rows["group"] = rows["group"].where(rows.scope != "group", "G" + rows["group"])
        metadata = dict(period=period, direction=direction, position_time=position_time,
                        split_date=split_date.date() if split_date is not None else "",
                        trading_days=len(curve), validation_status="；".join(notes) or "正常")
        for key, value in reversed(metadata.items()):
            rows.insert(1, key, value)
        frames.append(rows)
    if notes:
        print(values.name, *notes)
    return nav, result, data_end, pd.concat(frames, ignore_index=True)


def run(args, *, path, output, quotes, benchmark, factors, exposures):
    """执行单因子回测，计算相对基准的超额收益并保存图表与指标。"""
    name = factor_name(path)
    factors = numeric_columns(factors, [name], path)

    try:
        nav, ic_result, data_end, summary = run_factor(
            factors[name], quotes, args.groups, args.slippage + args.commission,
            position_time=args.position_time,
            exposures=exposures, split_date=args.split_date, include_pearson_ic=getattr(args, "pearson", False),
            calculate_half_life=getattr(args, "half_life", False),
        )
    except ValueError as error:
        raise type(error)(f"因子 {name}：{error}") from error

    ic_summary = ic_result["summary"]
    ic_result["periods"] = summary
    with stage_factor_output(output, summary, ic_summary) as staging:
        groups = nav.loc[:, list(range(1, args.groups + 1))]
        benchmark_nav, excess = compare_benchmark(groups, benchmark)
        plot_factor(name, nav, benchmark_nav, excess, ic_result, staging)
    return summary, data_end


def batch_folder(path):
    """从因子文件的上级路径中识别时间戳批次，找不到时归入未分批次。"""
    relative = path.relative_to(FACTOR_RESULTS) if path.is_relative_to(FACTOR_RESULTS) else path
    for part in relative.parent.parts:
        if re.fullmatch(r"[0-9]{8}_[0-9]{6}_[0-9]{6}", part):
            return part
    return "未分批次"


def run_batch(args, published_dir):
    """按批次调度目录下的因子回测，有失败任务或没有成功因子时返回非零退出码。"""
    root = args.factor_dir.resolve()
    paths = find_factor_files(root)
    if not paths:
        raise ValueError(f"{root} 内没有找到 *{FACTOR_SUFFIX} 文件")
    # 先在主进程读一遍，行情或基准有问题时直接报错。
    inputs = load_inputs(args)
    quotes, _, exposures = inputs
    valid_end = exposures.valid.any(axis=1)
    last = valid_end.index[valid_end][-1]
    print(f"行情截至 {quotes.index[-1]:%Y-%m-%d}，有效中性化数据截至 {last:%Y-%m-%d}")
    if last < quotes.index[-1]:
        print("警告：中性化数据提前截止，请核对行业及流通市值覆盖。")
    if args.split_date is not None:
        print(f"分界日 {args.split_date:%Y-%m-%d}，首个样本外交易日 {quotes.index[quotes.index >= args.split_date][0]:%Y-%m-%d}")
    print(f"调仓周期及滚动 IC 持有期：{args.position_time} 个交易日", flush=True)
    print(f"中性化模式：{args.neutralize}", flush=True)
    del quotes, exposures
    by_batch = {}
    for path in paths:
        by_batch.setdefault(batch_folder(path), []).append(path)

    if args.flat_output and len(by_batch) != 1:
        raise ValueError("扁平实验目录仅支持单个因子批次")
    workers = min(args.workers, len(paths))
    pool = None
    if workers > 1:
        # 多进程时各子进程自己读一份行情，主进程不再保留这份，省内存。
        inputs = None
        pool = ProcessPoolExecutor(
            max_workers=workers, mp_context=get_context("spawn"),
            initializer=init_worker, initargs=(args,),
        )
    print(f"回测因子 {len(paths)} 个，并行进程 {max(workers, 1)} 个", flush=True)
    successful = skipped = failed = 0
    try:
        for batch, batch_paths in sorted(by_batch.items()):
            print(f"处理批次：{batch}", flush=True)
            task = argparse.Namespace(**vars(args))
            task.output_dir = args.output_dir / ("r" if args.flat_output else batch)
            task.output_dir.mkdir()
            target = published_dir if args.flat_output else published_dir / batch
            counts = run_input_batch(task, root, batch_paths, inputs, target, pool)
            successful += counts[0]
            skipped += counts[1]
            failed += counts[2]
    finally:
        if pool is not None:
            pool.shutdown(cancel_futures=True)
    print(f"批量回测完成：成功 {successful}，跳过 {skipped}，失败 {failed}。")
    return int(failed > 0 or not successful)


_WORKER_INPUTS = None


def init_worker(args):
    """在回测子进程中启用非交互绘图，并加载该进程复用的行情数据。"""
    global _WORKER_INPUTS
    matplotlib.use("Agg")
    _WORKER_INPUTS = load_inputs(args)


def backtest_factor(args, path, output, name, inputs=None):
    """读取并回测一个因子，返回任务状态、说明、指标、末次信号日和运行日志。"""
    quotes, benchmark, exposures = _WORKER_INPUTS if inputs is None else inputs
    status, detail, summary, data_end = "success", "", None, ""
    printed = io.StringIO()
    with redirect_stdout(printed), redirect_stderr(printed):
        try:
            factors = read_batch_factor(path, quotes, name)
            summary, data_end = run(
                args, path=path, output=output, quotes=quotes, benchmark=benchmark, factors=factors,
                exposures=exposures,
            )
        except InsufficientData as error:
            status, detail = "skipped", str(error)
        except (OSError, ValueError) as error:
            status, detail = "failed", str(error)
    return status, detail, summary, data_end, printed.getvalue()


def flat_locations(paths):
    """按来源顺序编号，避开已有后缀和不区分大小写的文件系统上的重名。"""
    reserved = {factor_name(path).casefold() for path in paths}
    used = set()
    for path in paths:
        name = factor_name(path)
        if not name or name in (".", "..") or name.casefold() in {
            "config.json", "console.log", "backtest.log", "batch_status.csv",
            "batch_summary.csv", "因子汇总.csv", "done.tmp",
        }:
            raise ValueError(f"无效因子目录名：{name}")
        folder = name
        index = 1
        while folder.casefold() in used or (index > 1 and folder.casefold() in reserved):
            index += 1
            folder = f"{name}_{index:02}"
        used.add(folder.casefold())
        yield Path(folder)


def run_input_batch(args, root, paths, inputs, published_dir, pool=None):
    """为同批因子分配输出目录，串行或并行执行任务，并按输入顺序汇总结果。"""
    relatives = [path.relative_to(root) if path.is_relative_to(root) else path for path in paths]
    if args.flat_output:
        locations = flat_locations(paths)
    else:
        locations = [Path(report_folder(path)) / factor_name(path) for path in paths]
        location_counts = pd.Series(locations).value_counts()
        for i, (relative, location) in enumerate(zip(relatives, locations)):
            if location_counts[location] > 1:
                suffix = sha256(relative.as_posix().encode("utf-8")).hexdigest()[:12]
                locations[i] = location.with_name(f"{location.name}_{suffix}")
    jobs = [(path, relative, location, factor_name(path), args.output_dir / location)
            for path, relative, location in zip(paths, relatives, locations)]
    results = [None] * len(jobs)

    def report(done, index, result):
        """按任务索引记录结果，按完成顺序打印进度、日志及异常说明。"""
        results[index] = result
        status, detail, _, _, printed = result
        print(f"[{done}/{len(jobs)}] {jobs[index][1]}", flush=True)
        if printed:
            print(printed, end="" if printed.endswith("\n") else "\n", flush=True)
        if detail:
            print(f"  {status}: {detail}", flush=True)

    if pool is None:
        for index, (path, _, _, name, output) in enumerate(jobs):
            report(index + 1, index, backtest_factor(args, path, output, name, inputs))
    else:
        futures = {
            pool.submit(backtest_factor, args, path, output, name): index
            for index, (path, _, _, name, output) in enumerate(jobs)
        }
        # 进度按完成先后编号；汇总表仍按原来的文件顺序写。
        for done, future in enumerate(as_completed(futures), 1):
            report(done, futures[future], future.result())

    return save_batch_results(jobs, results, args.output_dir, published_dir)


def parse_cli_date(value):
    """校验命令行日期符合 YYYY-MM-DD 格式并返回时间戳。"""
    if not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", value):
        raise argparse.ArgumentTypeError("日期格式应为 YYYY-MM-DD")
    try:
        return pd.Timestamp(datetime.strptime(value, "%Y-%m-%d"))
    except ValueError as error:
        raise argparse.ArgumentTypeError(f"无效日期 {value}") from error


def experiment_directory(args):
    """在打开日志前核对看板创建的实验，避免单独运行时创建目录或覆盖旧结果。"""
    prompt = "请从看板「因子回测 → 自定义回测」发起回测。"
    if args.output_dir is None or not args.flat_output:
        raise ValueError(prompt)
    folder = args.output_dir.resolve()
    config = folder / "config.json"
    if folder.parent != (ROOT.parent / "Final Result" / "backtest_experiments").resolve() or not config.is_file():
        raise ValueError(prompt)
    cfg = json.loads(config.read_text(encoding="utf-8"))
    # 勾选部分因子时，看板会将文件复制到与原批次同名的临时目录。
    if (not isinstance(cfg, dict) or cfg.get("layout") != "flat" or cfg.get("batch") != args.factor_dir.name
            or "exit_code" in cfg or "published" in cfg):
        raise ValueError("实验已结束或批次不匹配。" + prompt)
    return folder


def main():
    """解析回测参数并校验输出路径，分批运行回测并发布结果，返回进程退出码。"""
    parser = argparse.ArgumentParser(
        description="看板回测引擎。请从「因子回测 → 自定义回测」发起回测。", allow_abbrev=False,
    )
    parser.add_argument("--factor-dir", type=Path, default=FACTOR_RESULTS,
                        help=f"递归搜索 *{FACTOR_SUFFIX}，默认项目根目录的 Final Result/factor_result")
    parser.add_argument("--neutralize", choices=METHODS, default="size_industry",
                        help="默认市值与行业联合中性化。size 仅市值，industry 仅行业，none 跳过中性化。均执行缩尾和标准化。")
    parser.add_argument("--benchmark", type=Path, default=MARKET_DATA / "csi300.parquet",
                        help="单一基准日收盘行情 Parquet，列为 TRADE_DT,INDEX_CODE,CLOSE，"
                             "默认 Final Result/market_data/csi300.parquet")
    parser.add_argument("--split-date", type=parse_cli_date, metavar="YYYY-MM-DD",
                        help="样本外起始日（含），按样本内 RankIC 确定全程方向，默认不切分")
    parser.add_argument("--start-date", type=parse_cli_date, metavar="YYYY-MM-DD", help="回测起始日（含）")
    parser.add_argument("--end-date", type=parse_cli_date, metavar="YYYY-MM-DD", help="回测截止日（含），IC 也不使用之后的行情")
    parser.add_argument("--duration", choices=("1w", "1m", "1q", "1y"),
                        help="截至行情末日的最近 5 个交易日、1 个月、3 个月或 12 个月，不能与起止日期同时使用")
    parser.add_argument("--pearson", action="store_true", help="额外计算 Pearson IC 和自相关")
    parser.add_argument("--half-life", action="store_true", help="计算 1 至 20 期 IC 衰减和半衰期")
    parser.add_argument("--position-time", "--position_time", type=int, default=1,
                        help="调仓间隔和每日滚动 IC 持有期（交易日），默认 1，截面无效时顺延至下一个有效日")
    parser.add_argument("--groups", type=int, default=5, help="分组数量，默认 5")
    parser.add_argument("--slippage", type=float, default=0.002, help="单边滑点，默认 0.002")
    parser.add_argument("--commission", type=float, default=0.0002, help="单边手续费，默认 0.0002")
    parser.add_argument(
        "--workers", type=int, default=DEFAULT_WORKERS,
        help=f"并行回测的进程数，默认 {DEFAULT_WORKERS}。每个进程各读一份行情，内存不够时调小；1 为单进程",
    )
    parser.add_argument(
        "--output-dir",
        type=Path,
        help="看板创建并传入的实验目录，引擎没有独立的默认输出目录。",
    )
    parser.add_argument("--flat-output", action="store_true", help="单批次实验直接按因子名保存，研报 ID 写入汇总表")
    args = parser.parse_args()
    if args.duration and (args.start_date is not None or args.end_date is not None):
        parser.error("--duration 不能与 --start-date 或 --end-date 同时使用")
    if args.start_date is not None and args.end_date is not None and args.start_date > args.end_date:
        parser.error("--start-date 不能晚于 --end-date")
    if args.position_time < 1:
        parser.error("--position-time 必须为正整数")
    if args.groups < 2:
        parser.error("--groups 至少为 2")
    if args.workers < 1:
        parser.error("--workers 至少为 1")
    for rate in (args.slippage, args.commission):
        if not np.isfinite(rate) or rate < 0:
            parser.error("滑点和手续费必须为非负有限数")
    if args.slippage + args.commission >= 1:
        parser.error("滑点和手续费之和必须小于 1")
    started = perf_counter()
    try:
        destination = experiment_directory(args)
        protected = (ROOT, args.factor_dir, BASIC_FILE, args.benchmark)
        if any(path and path.resolve().is_relative_to(destination) for path in protected):
            raise ValueError("输出目录不能包含项目根目录或本次输入")
        if destination.exists() and not destination.is_dir():
            raise ValueError("输出路径必须是目录")
        with backtest_log(destination):
            try:
                with TemporaryDirectory(prefix=".bt_", dir=destination.parent) as temp:
                    args.output_dir = Path(temp)
                    code = run_batch(args, destination)
                    for batch in sorted(args.output_dir.iterdir()):
                        publish_output(batch, destination if args.flat_output else destination / batch.name, flat=args.flat_output)
                print(f"回测总耗时：{perf_counter() - started:.2f} 秒", flush=True)
                return code
            except (OSError, ValueError) as error:
                parser.error(str(error))
    except (OSError, ValueError) as error:
        parser.error(str(error))


if __name__ == "__main__":
    matplotlib.use("Agg")
    sys.exit(main())
