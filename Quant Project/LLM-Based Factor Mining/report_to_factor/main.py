# 执行顺序
# 1. main() 解析命令行参数，逐一检查指定的研报路径，再调用 run_pipeline()。
# 2. run_pipeline() 确定研报范围和运行目录，计算原文指纹，取得目录锁，
#    然后调用 process_reports()。
# 3. process_reports() 记录批次截止日，将研报分为待生成和可复用两组，
#    并组织生成池与取数计算池。已有可复用代码的研报可先提交计算。
# 4. 【调用 extract_factors.py】process_reports() 把待生成研报提交给生成子进程，
#    运行 extract_factors.generate_report_in_worker()，生成并保存因子 SQL 和 Python。
#    生成过程中，sql_validator.py 的 preflight_wind_query() 在 Oracle 只读事务中解析 SQL，
#    预检只解析 SQL，不读取数据行。实际取数由计算池负责。
# 5. process_reports() 内部的 queue_calculation() 筛出有 SQL 且尚无可用结果文件的因子，
#    提交给计算池的 calculate_report_in_worker()。它逐因子调用 calculate_factor() 并统计成败。
#    新生成的研报完成一篇就可以提交一篇，无需等所有生成任务结束。
# 6. 【Oracle 取数】wind_cache.py 按表维护项目根目录 Final Result/wind_cache/ 下的共享 Parquet 缓存，
#    所有因子和批次共用，按观察截止日和 opdate 按需刷新，与全局行情更新独立。
#    生成预检和取数都通过 worker_wind_engine() 在各自进程内复用 Oracle 引擎。
# 7. 【因子计算】calculate_factor() 把各表 DataFrame 传入 compute_<因子名>()。
# 8. 只有生成层调用模型。每篇研报生成层跑完、且未遇额度错误时，
#    process_reports() 把这次的 Token 用量记到 run_summary_and_token_usage.md（每篇一行加合计）。
#    额度错误和中途崩溃的不记，续跑重新生成后按篇替换。
# 9. process_reports() 汇总各研报的生成、取数和计算结果，打印结果统计并返回退出码。

# Windows PowerShell：在项目根目录运行。

# 请先在看板的「行情更新」准备全局行情。此脚本只读行情截止日，不刷新行情。
# 新建和更新以个股、沪深 300 的共同截止日为目标，续跑沿用原批次的观察截止日。
# 全部研报：.\windows_runtime\python\python.exe -X utf8 -B .\report_to_factor\main.py

# 单篇研报：
# .\windows_runtime\python\python.exe -X utf8 -B .\report_to_factor\main.py --md ".\pdf_markdown\报告.md"

# 指定多篇研报：在 --md 后用空格分隔路径，每个路径单独加引号。重复路径只跑一次。
# .\windows_runtime\python\python.exe -X utf8 -B .\report_to_factor\main.py --md ".\pdf_markdown\报告A.md" ".\pdf_markdown\报告B.md"

# 省略 --resume 会创建新结果目录。下面的示例目录名换成实际的 Final Result\factor_result\<运行时间>。

# 更新已有批次（不调用模型，复用已保存的代码）：按需刷新 wind_cache 并重算未达标的因子。
# .\windows_runtime\python\python.exe -X utf8 -B .\report_to_factor\main.py --recalc ".\Final Result\factor_result\20261127_100000_000000"
# 新建批次、--resume、--recalc 均在生成因子值后结束。回测请按 agent_factor_main.py 文件头的命令启动 Streamlit。

# 中断后接着跑，分两种情况，用的命令不同：
# 1. 第一次跑研报时中断（或模型额度用完）：用 --resume 指定该目录，生成已完成的研报只补算缺失结果，未完成的从 Discover 重挖。
#    指定单篇或多篇时，按原顺序保留全部 --md 路径，再追加 --resume 和结果目录。
#    全部研报：
#    .\windows_runtime\python\python.exe -X utf8 -B .\report_to_factor\main.py --resume ".\Final Result\factor_result\20261127_100000_000000"
#    单篇研报：
#    .\windows_runtime\python\python.exe -X utf8 -B .\report_to_factor\main.py --md ".\pdf_markdown\报告.md" --resume ".\Final Result\factor_result\20261127_100000_000000"

# 2. 更新已有因子值时中断：原样再跑一遍 --recalc，已覆盖目标交易日的因子跳过，只算剩下的。
#    .\windows_runtime\python\python.exe -X utf8 -B .\report_to_factor\main.py --recalc ".\Final Result\factor_result\20261127_100000_000000"
#    --resume 用于继续研报挖掘、补算原批次的缺失结果，已有因子值用 --recalc 更新。

# 需要重新理解 Markdown（重新发现因子定义）时，删除定义缓存后再运行：
# $cache = Join-Path $env:USERPROFILE 'Library\Caches\markdown_factor_rd\definitions'; if (Test-Path -LiteralPath $cache) { Remove-Item -LiteralPath $cache -Recurse -Force }

"""按全局行情截止日或原批次观察日，从 Markdown 生成因子并使用 Oracle Wind 取数、计算和导出。"""

import sys

# Disable bytecode writes before importing modules, even without -B.
sys.dont_write_bytecode = True

import argparse
import json
import time
from concurrent.futures import FIRST_COMPLETED, ProcessPoolExecutor, as_completed, wait
from contextlib import ExitStack
from functools import partial
from multiprocessing import get_context
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FACTOR_RESULTS = ROOT / "Final Result" / "factor_result"
MARKET_DATA = ROOT / "Final Result" / "market_data"
MAX_GENERATION_WORKERS = 10
MAX_CALCULATION_WORKERS = 10

# The embedded Windows interpreter may omit the project from sys.path.
sys.path.insert(0, str(ROOT))
from market_data.availability import require_cutoff, resume_cutoff
from report_to_factor.batch_status import result_day
from report_to_factor.factor_query_calculation.calculation import calculate_report_in_worker, worker_wind_engine
from report_to_factor.factor_extraction.extract_factors import (
    capture_report_log, generate_report_in_worker, print_section, reserve_report_name,
)
from report_to_factor.factor_extraction.generate_code.sql.sql_validator import preflight_wind_query, validate_raw_plan
from initiate import report_log as logfmt
from initiate.report_tracking import ReportTracker
from initiate.model_service.llm_config import init_llm_worker, load_llm_config
from initiate.model_service.token_usage import REPORT_FILE, record_report_usage, record_run_summary
from initiate.resume_state import (
    MANIFEST, RESULT_SUFFIX, generated_report, generation_complete, lock_run, normalize_report_signatures, quota_failed,
    read_json, report_signature, resolve_report_path, result_file, saved_result, select_run, write_json,
)


def progress_writer(path):
    """由父进程原子更新看板进度，写入失败不影响因子产出。"""
    state = dict(batch="", as_of="", total_reports=0, generated_reports=0, saved_code=0,
                 completed=0, failed=0, skipped=0, existing=0, final=False)

    def update(**fields):
        if path is None:
            return
        state.update(fields)
        try:
            write_json(path, state)
        except OSError as exc:
            print(f"进度未写入：{exc}", file=sys.stderr, flush=True)

    return update


NO_PROGRESS = progress_writer(None)
NO_TRACKING = ReportTracker(None)


def main(argv=None):
    """解析命令行选项并校验参数组合，按请求启动研报处理、续跑或重算。"""
    ################## 第一步 解析运行参数 ##################
    parser = argparse.ArgumentParser(description=__doc__)
    selection = parser.add_mutually_exclusive_group()
    selection.add_argument("--md", type=Path, nargs="+", action="extend", metavar="FILE",
                           help="仅处理指定的一篇或多篇研报，路径用空格分隔。省略时处理 pdf_markdown 下全部研报")
    selection.add_argument("--report-list", type=Path, help="UTF-8 JSON 数组，按顺序列出相对项目根目录的研报路径")
    parser.add_argument("--generation-workers", type=int, choices=range(1, MAX_GENERATION_WORKERS + 1),
                        default=MAX_GENERATION_WORKERS, help="生成并发上限（默认 10）")
    parser.add_argument("--calculation-workers", type=int, choices=range(1, MAX_CALCULATION_WORKERS + 1),
                        default=MAX_CALCULATION_WORKERS, help="取数和计算并发上限（默认 10）")
    parser.add_argument("--progress-file", type=Path, help="看板任务的 JSON 进度文件")
    parser.add_argument("--new-batch-id", help="看板预留的新批次时间戳，仅用于新建批次")
    parser.add_argument("--resume", type=Path, help="续跑指定的 Final Result/factor_result/<运行时间> 目录，省略时创建新目录")
    parser.add_argument(
        "--recalc", type=Path,
        help="使用已保存的代码把因子值更新到全局行情共同截止日，不调用模型",
    )
    parser.add_argument("--market-cutoff", metavar="YYYY-MM-DD", help="看板提交时的全局行情共同截止日")
    parser.add_argument("--no-refresh-prices", action="store_true", help=argparse.SUPPRESS)  # 兼容原有启动命令
    args = parser.parse_args(argv)

    if args.new_batch_id is not None and (args.resume or args.recalc):
        parser.error("--new-batch-id 不能与 --resume 或 --recalc 同用")
    if args.recalc is not None and (args.md or args.report_list or args.resume):
        parser.error("--recalc 只更新已有批次，不能与 --md、--report-list、--resume 同用")

    if args.report_list:
        try:
            items = json.loads(args.report_list.read_text(encoding="utf-8-sig"))
        except (OSError, ValueError) as exc:
            parser.error(f"无法读取 --report-list：{exc}")
        if not isinstance(items, list) or not items or not all(isinstance(item, str) for item in items):
            parser.error("--report-list 需要非空的研报路径数组")
        args.md = [ROOT / item for item in items]
        if any(Path(item).is_absolute() or not path.resolve().is_relative_to(ROOT)
               for item, path in zip(items, args.md)):
            parser.error("--report-list 仅支持项目内的相对路径")

    paths = None
    if args.md is not None:
        paths = list(dict.fromkeys(resolve_report_path(ROOT, path) for path in args.md))
        for path in paths:
            if not path.is_file() or path.suffix.lower() not in {".md", ".markdown"}:
                parser.error(f"需要已存在的 .md 或 .markdown 文件：{path}")

    progress = progress_writer(args.progress_file)
    tracker = ReportTracker(args.progress_file)
    options = dict(market_cutoff=args.market_cutoff,
                   calculation_workers=args.calculation_workers, progress=progress, tracker=tracker)
    try:
        if args.recalc is not None:
            return recalc_run(args.recalc, **options)
        return run_pipeline(paths, resume=args.resume, new_batch_id=args.new_batch_id,
                            generation_workers=args.generation_workers, **options)
    finally:
        tracker.close()
        progress(stage="done", final=True)


def run_pipeline(paths, *, resume=None, new_batch_id=None, market_cutoff=None, generation_workers=MAX_GENERATION_WORKERS,
                 calculation_workers=MAX_CALCULATION_WORKERS, progress=NO_PROGRESS, tracker=NO_TRACKING):
    """准备研报清单及批次目录，在批次锁保护下执行处理流程。"""
    markdown_dir = ROOT / "pdf_markdown"
    if paths is None and not markdown_dir.is_dir():
        print(f"找不到研报目录 {markdown_dir}，请创建该目录或使用 --md。", file=sys.stderr)
        return 2
    if paths is None:
        paths = sorted(
            path for path in markdown_dir.iterdir()
            if path.is_file() and path.suffix.lower() in {".md", ".markdown"}
        )
    if not paths:
        print("pdf_markdown 目录中没有 Markdown 文件。", file=sys.stderr)
        return 2

    try:
        batch_date = require_cutoff(MARKET_DATA, market_cutoff)
        reports = report_signature(ROOT, paths)
        run_dir = select_run(FACTOR_RESULTS, resume, new_batch_id=new_batch_id)
        with lock_run(run_dir):
            return process_reports(
                run_dir, paths, reports, resume is not None,
                batch_date=batch_date, generation_workers=generation_workers,
                calculation_workers=calculation_workers, progress=progress, tracker=tracker,
            )
    except (OSError, ValueError) as exc:
        print(str(exc), file=sys.stderr)
        return 2


def recalc_run(run_dir, *, market_cutoff=None, calculation_workers=MAX_CALCULATION_WORKERS,
               progress=NO_PROGRESS, tracker=NO_TRACKING):
    """按实际因子文件的末日更新，不依赖文件修改时间或上次任务的计划截止日。"""
    run_dir = run_dir.resolve()
    if not all((run_dir / subdir).is_dir() for subdir in ("factor_code", "factor_md")):
        print(f"不是有效的结果目录：{run_dir}", file=sys.stderr)
        return 2
    try:
        cutoff = require_cutoff(MARKET_DATA, market_cutoff)
        with lock_run(run_dir):
            path = run_dir / MANIFEST
            manifest = read_json(path)
            if path.exists() and not isinstance(manifest, dict):
                raise ValueError(f"无法读取续跑记录：{path}")
            manifest = manifest or {}
            manifest["original_as_of"] = resume_cutoff(run_dir, manifest)
            state = dict(date=cutoff, started=time.time(), completed=0, failed=0, skipped=0, status="running")
            manifest["recalc"] = state
            write_json(path, manifest)
            progress(batch=run_dir.name, as_of=cutoff, stage="calculation")
            print(f"本次结果目录：{run_dir}；目标交易日：{cutoff}", flush=True)
            print("复用已有代码，按需读取 Wind 原始表并重算因子（不调用模型）", flush=True)
            try:
                _recalculate(run_dir, manifest, calculation_workers, progress, tracker)
                if not state["failed"] and (state["completed"] or state["skipped"]):
                    state["status"] = "completed"
                    # 成功后才推进批次记录。较新的结果已跳过，原批次日期另存供续跑使用。
                    output = manifest.setdefault("factor_output", {})
                    output["as_of"] = max(output.get("as_of") or "", cutoff)
            finally:
                if state["status"] == "running":
                    state["status"] = "partial" if state["completed"] or state["skipped"] else "failed"
                write_json(path, manifest)
    except (OSError, ValueError) as exc:
        print(str(exc), file=sys.stderr)
        return 2
    print(f"重算结束：成功 {state['completed']} 个，复用 {state['skipped']} 个，"
          f"失败或缺输入 {state['failed']} 个，详情见 {run_dir / 'log'}", flush=True)
    return int(state["status"] != "completed")


def _recalc_inputs(run_dir, name):
    """按研报核对定义、代码和已有结果。缺失的配对不影响同篇其余完整因子。"""
    report_md = run_dir / "factor_md" / name
    code_dir = run_dir / "factor_code" / name
    data_dir = run_dir / "factor_data" / name / "factor_data"
    result = generated_report(code_dir, report_md, resume=True)
    declared = {path.name.removesuffix(RESULT_SUFFIX) for path in data_dir.glob("*" + RESULT_SUFFIX)}
    by_name = {}
    if result:
        definitions = result["factors"]
        if result.get("generation_completed") is False:
            # generated_report 会移除不完整的配对，仅这种情况需要从原记录补齐名称。
            definitions = (read_json(report_md / "factor.json") or {}).get("factors", [])
        declared.update(item["name"] for item in definitions
                        if isinstance(item, dict) and isinstance(item.get("name"), str) and item["name"])
        for factor in result["factors"]:
            if all(isinstance(value, str) and value != ".." and Path(value).name == value and "\\" not in value
                   for value in (factor["name"], factor["code_file"], factor["sql_file"])):
                by_name[factor["name"]] = factor
    return by_name, sorted(declared - by_name.keys())


def _recalculate(run_dir, manifest, calculation_workers, progress, tracker):
    state = manifest["recalc"]
    cutoff = state["date"]
    names = {p.name for part in ("factor_md", "factor_data") for p in (run_dir / part).glob("*")
             if p.is_dir() and not p.name.startswith(".")}
    if tracker.folder:
        titles, reserved = {}, set()
        signature = manifest.get("signature")
        sources = signature.get("reports") if isinstance(signature, dict) else None
        for item in sources if isinstance(sources, list) else ():
            if isinstance(item, dict) and isinstance(item.get("path"), str) and item["path"]:
                source = Path(item["path"])
                titles[reserve_report_name(source, reserved)] = source.name
        for name in sorted(names):
            titles.setdefault(name, name)
        tracker.register(run_dir / "log", titles)
        for name in titles.keys() - names:
            tracker.finish(name, "已跳过", "未找到研报元数据，无法重算")

    jobs = []
    for name in sorted(names):
        data_dir = run_dir / "factor_data" / name
        by_name, missing = _recalc_inputs(run_dir, name)
        issue = "缺少因子定义、代码或 SQL 文件：" + "、".join(missing) if missing else ""
        if missing:
            state["failed"] += len(missing)
            print(f"{name}　{issue}", flush=True)
        pending = [f for factor, f in by_name.items() if result_day(result_file(data_dir, factor)) < cutoff]
        reused = len(by_name) - len(pending)
        state["skipped"] += reused
        if pending:
            jobs.append((name, pending, list(by_name), len(missing), issue))
        elif missing:
            tracker.calculated(name, 0, len(missing), reused, issue)
        elif reused:
            tracker.finish(name, "已复用", f"本篇因子均已覆盖 {cutoff}",
                           calculated=0, calculation_failed=0, reused=reused)
        else:
            tracker.finish(name, "已跳过", "无可重算因子")
    tracker.flush()
    count = sum(len(job[1]) for job in jobs)
    progress(total_reports=len(jobs), saved_code=count + state["skipped"],
             skipped=state["skipped"], failed=state["failed"])
    print(f"待重算研报 {len(jobs)} 篇，因子 {count} 个；已覆盖目标日、跳过 {state['skipped']} 个", flush=True)
    if not jobs:
        if not state["skipped"]:
            print("当前批次没有可重算的因子，请检查研报生成结果。", flush=True)
        return

    workers = min(calculation_workers, len(jobs))
    with ProcessPoolExecutor(max_workers=workers, mp_context=get_context("spawn")) as pool:
        futures = {
            tracker.submit(
                pool, name, "计算中",
                calculate_report_in_worker, run_dir / "factor_code" / name, run_dir / "factor_data" / name,
                factors, run_dir / "log" / f"{name}.log", all_names, as_of=cutoff, require_target=True,
            ): (name, factors, len(all_names) - len(factors), missing_count, issue)
            for name, factors, all_names, missing_count, issue in jobs
        }
        tracker.flush()
        for index, future in enumerate(as_completed(futures), 1):
            name, factors, reused, missing_count, issue = futures[future]
            try:
                completed, _ = future.result()
            except Exception as exc:
                with capture_report_log(run_dir / "log" / f"{name}.log", append=True):
                    print_section("重算 · 进程异常")
                    print(f"研报重算失败：{name}：{exc}", file=sys.stderr, flush=True)
                completed = 0
            data_dir = run_dir / "factor_data" / name
            reached = sum(result_day(result_file(data_dir, f["name"])) >= cutoff for f in factors)
            if reached < completed:
                print(f"{name} 有 {completed - reached} 个因子文件未覆盖目标交易日 {cutoff}", flush=True)
                completed = reached
            failed = len(factors) - completed
            state["completed"] += completed
            state["failed"] += failed
            tracker.calculated(name, completed, failed + missing_count, reused, issue)
            tracker.flush()
            progress(generated_reports=index, completed=state["completed"], failed=state["failed"])


def process_reports(run_dir, paths, reports, explicit_resume, *, batch_date,
                    generation_workers=MAX_GENERATION_WORKERS, calculation_workers=MAX_CALCULATION_WORKERS,
                    progress=NO_PROGRESS, tracker=NO_TRACKING):
    """逐篇协调因子生成与计算，复用已有结果并汇总批次执行状态。"""
    code_dir = run_dir / "factor_code"
    data_dir = run_dir / "factor_data"
    metadata_dir = run_dir / "factor_md"
    log_dir = run_dir / "log"
    jobs = []
    reserved_names = set()
    for index, path in enumerate(paths, 1):
        name = reserve_report_name(path, reserved_names)
        jobs.append((path, index, code_dir / name, metadata_dir / name, log_dir / f"{name}.log"))

    manifest_path = run_dir / MANIFEST
    manifest = read_json(manifest_path)
    if manifest is None:
        if manifest_path.exists():
            raise ValueError(f"无法读取续跑记录：{manifest_path}")
        if explicit_resume:
            existing_names = {
                path.name.casefold()
                for directory in (code_dir, metadata_dir, data_dir)
                if directory.is_dir()
                for path in directory.iterdir()
                if path.is_dir() and not path.name.startswith(".")
            }
            existing_names.update(path.stem.casefold() for path in log_dir.glob("*.log"))
            if existing_names - reserved_names:
                raise ValueError("旧结果目录包含本次未选中的研报，请使用原命令的 --md 范围。")
            for job, source in zip(jobs, reports):
                path, _, _, report_md, _ = job
                result = read_json(report_md / "factor.json") or {}
                digest = result.get("reproducibility", {}).get("source_sha256")
                if result and (result.get("source_report") != path.name or (digest and digest != source["sha256"])):
                    raise ValueError(f"研报与已有结果不匹配：{path.name}")
        manifest = {"signature": {"reports": reports}}
    elif normalize_report_signatures(manifest.get("signature", {}).get("reports")) != reports:
        raise ValueError("研报范围或 Markdown 内容与该目录的原始运行不一致。")
    # 续跑只补原批次的缺口。保留之后曾经更新到的日期，不回退已有文件或覆盖旧任务记录。
    as_of = resume_cutoff(run_dir, manifest) if explicit_resume else batch_date
    manifest["original_as_of"] = as_of
    manifest.setdefault("factor_output", {}).setdefault("as_of", as_of)
    write_json(manifest_path, manifest)
    print(f"本次输出目录：{run_dir}；观察截止日：{as_of}", flush=True)
    tracker.register(log_dir, {code.name: path.name for path, _, code, _, _ in jobs})
    progress(batch=run_dir.name, as_of=as_of, total_reports=len(jobs), stage="generation")
    print("研报挖掘与因子计算", flush=True)

    completed = 0
    failed = 0
    saved_code = 0
    skipped = 0
    generation_failed = False

    generation_queue = []
    reusable = []
    for job in jobs:
        path, _, report_code, report_md, log_path = job
        result = generated_report(report_code, report_md, resume=explicit_resume)
        if result is not None:
            for factor in result["factors"]:
                try:
                    validate_raw_plan(factor.get("wind_query"))
                except ValueError as exc:
                    raise ValueError(
                        f"{path.name} 的因子 {factor['name']} 取数方案无法复用：{exc}"
                        " 请省略 --resume 重新生成。"
                    ) from exc
        if not generation_complete(result, report_md, log_path):
            generation_queue.append((*job, result))
        else:
            tracker.generated(report_code.name, result)
            reusable.append((path, report_code, log_path, result))

    # 只有需要新生成的研报才依赖模型。先校验一次，再把同一份配置交给生成池。
    llm_config = load_llm_config() if generation_queue else None
    generation_workers = min(generation_workers, len(generation_queue))
    calculation_workers = min(calculation_workers, len(jobs))
    print(
        f"待生成研报 {len(generation_queue)} 篇，复用生成结果 {len(reusable)} 篇，"
        f"生成并发上限 {generation_workers}，取数和计算并发上限 {calculation_workers}",
        flush=True,
    )
    context = get_context("spawn")
    existing = 0
    with ExitStack() as pools:
        calculation_pool = ProcessPoolExecutor(max_workers=calculation_workers, mp_context=context)
        pools.callback(calculation_pool.shutdown, cancel_futures=True)
        calculation_jobs = {}

        def queue_calculation(path, generated, log_path, result, *, fresh=False, issue=""):
            """统计研报的因子生成结果，跳过已有有效结果的因子并安排其余计算任务。"""
            nonlocal existing, failed, generation_failed, saved_code, skipped
            if not explicit_resume:
                generation_failed |= result["status"] in {"failed", "partial"}
            elif fresh:
                generation_failed |= not result["generation_completed"]
            saved_factors = result["factors"]
            if not issue and (result.get("status") in {"partial", "failed"} or result.get("generation_completed") is False):
                issue = "生成阶段存在错误，请查看本篇日志"
            saved_code += len(saved_factors)
            skipped += len(result.get("skipped_factors", []))
            factors = []
            report_data = data_dir / generated.name
            for factor in saved_factors:
                if saved_result(result_file(report_data, factor["name"])):
                    existing += 1
                else:
                    factors.append(factor)
            reused = len(saved_factors) - len(factors)
            if not factors:
                if fresh and saved_factors:
                    with capture_report_log(log_path, append=True):
                        logfmt.section("四、全量因子计算")
                        print("  [复用] 全部因子已有结果")
                        logfmt.summary(result, started=result.get("log_stats", {}).get("started", time.time()), completed=0, reused=len(saved_factors))
                tracker.calculated(generated.name, 0, 0, reused, issue)
                return
            try:
                calculation = tracker.submit(
                    calculation_pool, generated.name, "计算中",
                    calculate_report_in_worker, generated, report_data, factors, log_path,
                    [factor["name"] for factor in saved_factors], as_of=as_of,
                    started=result.get("log_stats", {}).get("started") if fresh else None,
                )
            except Exception as exc:
                with capture_report_log(log_path, append=True):
                    print_section("计算层 · 进程异常")
                    print(f"研报取数或计算失败：{path.name}：{exc}", file=sys.stderr, flush=True)
                failed += len(factors)
                tracker.calculated(generated.name, 0, len(factors), reused, issue)
            else:
                calculation_jobs[calculation] = (path, log_path, len(factors), reused, issue)

        for item in reusable:
            queue_calculation(*item)

        generation_jobs = {}
        if generation_queue:
            preflight = partial(preflight_wind_query, engine_factory=worker_wind_engine)
            generation_pool = ProcessPoolExecutor(
                max_workers=generation_workers, mp_context=context,
                initializer=init_llm_worker, initargs=(llm_config,),
            )
            pools.callback(generation_pool.shutdown, cancel_futures=True)
            generation_jobs = {
                tracker.submit(
                    generation_pool, report_code.name, "生成中",
                    generate_report_in_worker, path, index, report_code, report_md, log_path,
                    preflight, previous, as_of, total=len(jobs), force_discover=explicit_resume,
                ): (path, report_code, log_path, previous)
                for path, index, report_code, report_md, log_path, previous in generation_queue
            }

        def collect_generation(future):
            nonlocal generation_failed
            path, report_code, log_path, previous = generation_jobs.pop(future)
            try:
                generated, result, report_usage = future.result()
            except Exception as exc:
                with capture_report_log(log_path, append=True):
                    print_section("生成层 · 进程异常")
                    print(f"研报生成失败：{path.name}：{exc}", file=sys.stderr, flush=True)
                generated = None
                generation_failed = True
                tracker.generated(report_code.name, None)
            else:
                tracker.generated(report_code.name, result)
                # 用量按最近一次非额度错误的生成记录，独立于续跑是否复用。
                quota = generated is not None and quota_failed(result, log_path)
                if generated is not None and not quota:
                    try:
                        record_report_usage(run_dir, path.name, report_usage, len(jobs))
                    except Exception as exc:
                        print(f"Token 用量未写入：{path.name}：{exc}", file=sys.stderr, flush=True)
                label = {"success": "通过", "partial": "部分成功", "failed": "失败", "empty": "无可用因子"}.get(result.get("status"), "异常")
                logfmt.event(f"[生成] [{len(generation_queue)-len(generation_jobs)}/{len(generation_queue)}] "
                             f"{path.name}  {label}  保存 {len(result.get('factors', []))} 个")
                if generated is None:
                    generation_failed = True
                else:
                    generation_failed |= quota
                    queue_calculation(path, generated, log_path, result, fresh=True,
                                      issue="模型额度不足" if quota else "")
            if generated is None:
                if previous is not None:
                    queue_calculation(path, report_code, log_path, previous, issue="本次生成失败，沿用原代码")
                else:
                    tracker.finish(report_code.name, "失败", "生成失败，请查看本篇日志",
                                   calculated=0, calculation_failed=0, reused=0)

        def collect_calculation(future):
            nonlocal completed, failed
            path, log_path, factor_count, reused, issue = calculation_jobs.pop(future)
            try:
                report_completed, report_failed = future.result()
            except Exception as exc:
                with capture_report_log(log_path, append=True):
                    print_section("计算层 · 进程异常")
                    print(f"研报取数或计算失败：{path.name}：{exc}", file=sys.stderr, flush=True)
                report_completed, report_failed = 0, factor_count
            completed += report_completed
            failed += report_failed
            tracker.calculated(log_path.stem, report_completed, report_failed, reused, issue)

        def snapshot():
            tracker.flush()
            progress(stage="generation" if generation_jobs else "calculation",
                     generated_reports=len(jobs) - len(generation_jobs), saved_code=saved_code,
                     existing=existing, skipped=skipped, completed=completed, failed=failed)

        # 两个进程池同时工作。任一研报完成就更新状态，避免等最后一篇生成完才统计计算结果。
        snapshot()
        while generation_jobs or calculation_jobs:
            done, _ = wait([*generation_jobs, *calculation_jobs], return_when=FIRST_COMPLETED)
            for future in done:
                if future in generation_jobs:
                    collect_generation(future)
                    if not generation_jobs:
                        print(f"生成层已结束，Token 用量：{run_dir / REPORT_FILE}", flush=True)
                else:
                    collect_calculation(future)
            snapshot()

    generation_exit = int(generation_failed)
    print(f"本次结果：{run_dir}", flush=True)
    print(
        f"因子代码已保存 {saved_code} 个；因子结果本次生成 {completed} 个，复用 {existing} 个；"
        f"字段缺口或缺输入跳过 {skipped} 个；取数或计算未完成 {failed} 个；"
        f"研报生成阶段退出码 {generation_exit}"
    )
    try:
        record_run_summary(
            run_dir, saved_code=saved_code, completed=completed, existing=existing,
            skipped=skipped, failed=failed, generation_exit=generation_exit,
        )
    except (OSError, ValueError) as exc:
        print(f"运行汇总未写入：{exc}", file=sys.stderr, flush=True)
    else:
        print(f"运行汇总与 Token 用量：{run_dir / REPORT_FILE}", flush=True)
    if explicit_resume and not saved_code:
        return generation_exit
    return int(bool(generation_exit or not (completed or existing)))


if __name__ == "__main__":
    raise SystemExit(main())
