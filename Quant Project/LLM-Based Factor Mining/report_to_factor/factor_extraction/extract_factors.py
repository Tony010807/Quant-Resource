# 执行顺序
# 独立运行本文件：
# 1. main() 调用 iter_reports()，接收每篇研报的结果，执行可选回调并汇总退出码。
# 2. iter_reports() 初始化运行环境，为每篇研报构建 ReportRunner，并逐篇调用
#    reserve_report_name() 分配不重复的输出名。随后开启单篇日志并进入 generate_report()。
#
# 由 report_to_factor/main.py 启动生成子进程：
# 1. generate_report_in_worker() 创建进行中标记并开始统计 Token 用量。
# 2. worker_runner() 复用本进程的模型服务，为每篇研报新建 Pipeline 和 ReportRunner。
# 3. generate_report_in_worker() 开启单篇日志并进入 generate_report()；保存成功后
#    移除进行中标记，返回输出目录、研报结果和 Token 用量。
#
# 两条路径共用的单篇研报流程：
# 1. ReportRunner.__init__() 在进入单篇流程前保存因子定义流程和可选的 Oracle 预检函数。
# 2. capture_report_log() 管理日志的开启和恢复。子进程细节只写本篇文件。
# 3. generate_report() 先调用 load_markdown_text() 读取正文、统一换行并计算来源指纹。
# 4. 【调用 ReportRunner.run()】generate_report() 读完正文后执行 runner.run(text)。
#    run() 准备因子定义和 SQL 方案，主流程完成 Oracle 解析预检后，逐因子生成并校验 Python。
# 5. generate_report() 补上研报来源并保存配套文件。独立运行直接调用
#    save_report_result()，子进程通过 publish_report() 合并旧因子并暂存发布。


"""读取已转换的 Markdown，并运行原有因子提取流程。"""

import sys

# Disable bytecode writes before importing modules, even without -B.
sys.dont_write_bytecode = True

import hashlib
import warnings
from contextlib import ExitStack, closing, contextmanager, redirect_stderr, redirect_stdout
from datetime import datetime, timedelta, timezone
from time import time, perf_counter
from functools import cache
from multiprocessing.util import Finalize
from pathlib import Path

from loguru import logger

# Resolve generator modules even when Windows Python uses an isolated sys.path.
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from report_to_factor.factor_extraction.generate_code.factor_writer import publish_report, save_report_result
from report_to_factor.factor_extraction.generate_code.generator import GenerationStageError, generate_factor_code, factor_payload
from report_to_factor.factor_extraction.generate_code.python.python_generator import rejection_record
from report_to_factor.factor_extraction.generate_code.sql.sql_generator import prepare_wind_queries
from report_to_factor.factor_extraction.model_requests.prompt_loader_and_checked_request import count_calls
from report_to_factor.factor_extraction.factor_reproducer.pipeline import Pipeline, build_evidence_catalog, redact_error
from initiate.model_service.token_usage import collect_model_usage
from initiate import report_log as logfmt
from initiate.resume_state import GENERATION_PENDING, quota_failed


def reserve_report_name(path, reserved_names):
    """为同一次运行的研报选择不重复的输出名称。"""
    name = path.stem
    while name.casefold() in reserved_names:
        name += path.suffix
    reserved_names.add(name.casefold())
    return name


def load_markdown_text(path: Path):
    """读取并解码 Markdown 研报，返回正文和包含原文件哈希的来源信息。"""
    raw = path.read_bytes()
    text = raw.decode("utf-8-sig").replace("\r\n", "\n").replace("\r", "\n")
    if not text.strip():
        raise ValueError("Markdown 文件没有正文")
    return text, {
        "source_format": "markdown",
        "source_sha256": hashlib.sha256(raw).hexdigest(),
        "source_line_count": len(text.splitlines()),
        "evidence_location": "markdown_lines",
    }


def print_section(title, *, first=False):
    """在单篇日志中按流程打印分段标题，非首段前空一行。"""
    print(("" if first else "\n") + f"── {title} ──", flush=True)


@contextmanager
def capture_report_log(log_path, *, append=False, overwrite=False):
    """在上下文内将研报运行输出写入指定日志，按参数选择追加、覆盖或新建。"""
    mode = "a" if append else "w" if overwrite else "x"
    log_path.parent.mkdir(parents=True, exist_ok=True)
    with log_path.open(mode, encoding="utf-8", buffering=1) as log:
        # RD-Agent's Loguru sinks retain the original console stream.
        sink = logger.add(log, level="ERROR", colorize=False, backtrace=False, diagnose=False,
                          format="[{time:HH:mm:ss}] [{level}] {message}",
                          filter=lambda r: r["extra"].get("tag") != "llm_messages")
        try:
            with redirect_stdout(log), redirect_stderr(log), warnings.catch_warnings():
                warnings.simplefilter("ignore")
                try:
                    yield
                except Exception as exc:
                    log.write("\n[失败] 研报输出或后续处理异常  " + logfmt.brief(redact_error(exc)) + "\n")
                    raise
                finally:
                    logfmt.finish_section()
        finally:
            logger.remove(sink)


class ReportRunner:
    """串联因子定义和代码生成，汇总单篇研报结果。"""

    def __init__(self, pipeline, *, preflight=None, as_of=None):
        """保存因子提取流程、可选的 SQL 预检函数和观察截止日。"""
        self.pipeline = pipeline
        self.preflight = preflight
        self.as_of = as_of

    def run(self, text, *, force_discover=False):
        """从研报中提取因子定义，准备 Wind 取数方案并生成实现，汇总成功结果和各阶段问题。"""
        with count_calls() as calls:
            result, experiment = self._run(text, force_discover=force_discover)
            result["model_calls"] = dict(calls)
            return result, experiment

    def _run(self, text, *, force_discover=False):
        definitions, metadata = self.pipeline.prepare_definitions(text, force_discover=force_discover)
        errors = metadata["errors"]
        definitions = sorted(definitions, key=lambda item: item["name"])
        print("\n最终因子")
        for index, item in enumerate(definitions, 1):
            print(f"  {index:02}. {item['name']}")
        if not definitions:
            print("  无可用定义")
        stats = {"discovered": metadata.get("discovered_count", "未记录"),
                 "reviewed": len(metadata["reviewed_candidates"]), "sql": 0, "first": 0, "retried": 0}
        stats["daily_rejected"] = sum(
            item.get("status") in {"rejected_low_frequency", "rejected_frequency"}
            for item in metadata["rejected_candidates"]
        )
        cards, skipped_factors, ready = [], [], []
        experiment = None
        logfmt.section("二、Wind 选表与字段映射")
        if definitions:
            ready, plans = prepare_wind_queries(
                self.pipeline, definitions, metadata["reviewed_candidates"], build_evidence_catalog(text),
                factor_payload, self.preflight, errors, skipped_factors,
            )
            stats["sql"] = len(plans)
        else:
            print("  [跳过] 无可用定义")
        logfmt.section("三、因子代码生成与校验")
        if ready:
            # 只用通过映射的最终方案构造 RD-Agent 任务，避免旧公式进入生成或审核。
            rd_factors = {
                d["name"]: {"description": d["logic"], "formulation": d["formula"], "variables": d["inputs"]}
                for d in ready
            }
            experiment = self.pipeline.service.make_experiment(rd_factors)
            tasks = {task.factor_name: task for task in experiment.sub_tasks}
            if set(tasks) != set(rd_factors):
                raise ValueError("RD-Agent task conversion changed factor names")
            payloads = {d["name"]: factor_payload(d, tasks[d["name"]]) for d in ready}
            for index, definition in enumerate(ready, 1):
                name = definition["name"]
                factor_start = perf_counter()
                # 因子定义只写入 factor.json（成功在 factors，失败在 errors），日志只留标题。
                print(f"\n[因子 {index}/{len(ready)}] {name}\n{logfmt.LINE}", flush=True)
                try:
                    card = generate_factor_code(
                        self.pipeline.service, definition, tasks[name],
                        payloads[name], plans[name],
                    )
                    cards.append(card)
                    validation = card["python_validation"]
                    stats["first" if validation["attempts"] == 1 else "retried"] += 1
                    print(f"  [成功] Python 生成 {validation['attempts']} 次")
                except Exception as exc:
                    stage = exc.stage if isinstance(exc, GenerationStageError) else "generate_code"
                    issue = {
                        "stage": stage,
                        "name": name,
                        "plan_history": definition["plan_history"],
                        "successful_plan": definition["successful_plan"],
                        "logic": definition["logic"],
                        "formula": definition["formula"],
                        "daily_update_variables": definition["daily_update_variables"],
                        "daily_change_mechanism": definition["daily_change_mechanism"],
                        "candidate_ids": definition["candidate_ids"],
                        "candidate_reviews": definition.get("candidate_reviews", []),
                        "error": redact_error(exc.__cause__ or exc),
                    }
                    rejections = getattr(exc.__cause__ or exc, "rejections", None)
                    if rejections:
                        issue["rejections"] = rejections
                    if stage == "wind_mapping":
                        skipped_factors.append(issue)
                    else:
                        errors.append(issue)
                    label = "跳过" if stage == "wind_mapping" else "失败"
                    final = rejection_record(exc.__cause__ or exc, None)
                    if stage == "generate_python" and final["stage"] != "generate_python":
                        # 完整原因见 factor.json 的 errors。
                        print(f"  [失败] {name}  Python 生成  {final['step']}，详见 factor.json")
                    else:
                        print(f"  [{label}] {logfmt.issue_line(issue)}")
                print(f"  因子耗时  {perf_counter() - factor_start:.2f} 秒", flush=True)
        else:
            print("  [跳过] 无可用定义")
        status = (
            ("partial" if cards else "failed")
            if errors
            else ("success" if cards else "empty")
        )
        return {
            "note": "投资逻辑研究假设及配套 SQL、Python 代码。",
            "status": status,
            "log_stats": stats,
            "candidate_count": len(definitions),
            "source_format": "markdown",
            "chunk_count": metadata["chunk_count"],
            "reviewed_candidates": metadata["reviewed_candidates"],
            "rejected_candidates": metadata["rejected_candidates"],
            "errors": errors,
            "skipped_factors": skipped_factors,
            "factors": cards,
            "reproducibility": {
                **metadata["reproducibility"],
                "code_reused": False,
            },
        }, experiment


def generate_report(runner, path, index, folder, report_folders, *, metadata_folder=None, publish=None,
                    total=None, usage=None, previous=None, force_discover=False, log_path=None):
    """处理单篇研报并保存生成结果及元数据，返回研报目录和处理结果。"""
    started = time()
    print(logfmt.RULE + "\n研报运行日志\n" + logfmt.RULE)
    print(f"研报名称  {path.name}\n研报编号  {index}" + (f" / {total}" if total else ""))
    cutoff = runner.as_of or datetime.now(timezone(timedelta(hours=8))).date().isoformat()
    print(f"开始时间  {logfmt.stamp()}\n观察日期  {cutoff}")
    print("运行模式  " + ("续跑从 Discover 重挖" if force_discover else "新生成"))
    print("模型      " + runner.pipeline.service.config.model)
    logfmt.section("一、投资逻辑挖掘")
    try:
        text, snapshot = load_markdown_text(path)
        result, _ = runner.run(text, force_discover=force_discover)
        result["generation_completed"] = not quota_failed(result, log_path)
        result["reproducibility"] = {
            **result.get("reproducibility", {}),
            **snapshot,
        }
        result["source_report"] = path.name
        result["source_index"] = index
    except Exception as exc:
        result = {
            "source_report": path.name,
            "source_index": index,
            "status": "failed",
            "generation_completed": False,
            "factors": [],
            "errors": [{"stage": "read_or_run", "error": redact_error(exc)}],
        }
    if "log_stats" not in result:
        logfmt.section("三、因子代码生成与校验")
        print("  [失败] 研报生成中断")
    else:
        result["log_stats"].update(started=started, tokens=logfmt.token_text(usage))
    for error in result.get("errors", []):
        if not error.get("name"):
            print("  [失败]", logfmt.issue_line(error))
    if report_folders:
        (folder / "data").mkdir(parents=True)
        folder = folder / "generated"
    if publish is None:
        save_report_result(result, folder, metadata_folder=metadata_folder)
    else:
        publish(result, folder, metadata_folder)
    if not result["factors"] or publish is None:
        logfmt.section("四、全量因子计算")
        reason = "无已保存因子" if not result["factors"] else "独立提取模式"
        print("  [跳过]", reason)
        logfmt.summary(result, started=started, reason=reason)
    return folder, result


@cache
def _worker_service():
    """首次接到研报时初始化本进程的模型服务，进程退出时关闭连接。"""
    from initiate.runtime import open_model_service

    runtime = ExitStack()
    service = runtime.enter_context(open_model_service())
    Finalize(None, runtime.close, exitpriority=0)
    return service


def worker_runner(preflight=None, as_of=None):
    """每篇研报独立保存生成状态、SQL 预检函数和观察截止日。"""
    return ReportRunner(Pipeline(_worker_service()), preflight=preflight, as_of=as_of)


def generate_report_in_worker(
    path, index, folder, metadata_folder, log_path, preflight=None, previous=None, as_of=None, total=None, *, force_discover=False
):
    """在独立进程中生成一篇研报，并保存该篇日志。"""
    metadata_folder.mkdir(parents=True, exist_ok=True)
    pending = metadata_folder / GENERATION_PENDING
    pending.touch()
    init_start = time()
    with collect_model_usage() as usage:
        try:
            # RD-Agent 在导入时绑定终端流，须在重定向单篇日志前初始化。
            runner = worker_runner(preflight, as_of)
        except Exception as exc:
            with capture_report_log(log_path, overwrite=True):
                problem = {"stage": "init", "error": redact_error(exc)}
                result = {"status": "failed", "generation_completed": False, "factors": [], "errors": [problem]}
                print(f"研报运行日志  {path.name}  编号 {index}  {logfmt.stamp()}")
                logfmt.section("一、投资逻辑挖掘")
                print("[失败]", logfmt.issue_line(problem))
                for title in ("二、Wind 选表与字段映射", "三、因子代码生成与校验", "四、全量因子计算"):
                    logfmt.section(title)
                    print("[跳过] 初始化失败")
                logfmt.summary(result, started=init_start, reason="初始化失败")
            return None, result, usage
        try:
            with capture_report_log(log_path, overwrite=True):
                generated, result = generate_report(
                    runner, path, index, folder, report_folders=False,
                    metadata_folder=metadata_folder, total=total, usage=usage, previous=previous,
                    force_discover=force_discover, log_path=log_path,
                    publish=lambda result, code, metadata: publish_report(result, code, metadata, previous),
                )
            pending.unlink()
            return generated, result, usage
        except Exception as exc:
            return None, {"status": "failed", "generation_completed": False, "factors": [], "worker_error": redact_error(exc)}, usage


def iter_reports(argv=None):
    """逐篇生成并保存研报结果，交出结果时保留当前研报的日志。"""
    from initiate.runtime import initialize_runtime

    with initialize_runtime(argv) as (args, service, first_pipeline, paths, root):
        run_folder = root
        if not args.report_folders:
            timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
            run_folder = root / timestamp
        run_folder.mkdir(parents=True, exist_ok=args.report_folders)
        log_folder = run_folder / "logs"
        log_folder.mkdir()
        reserved_names = {log_folder.name.casefold()}
        # 第二、三部分按报告依次执行，一篇完成后再处理下一篇。
        for index, path in enumerate(paths, 1):
            runner = ReportRunner(first_pipeline if index == 1 else Pipeline(service))
            report_name = reserve_report_name(path, reserved_names)
            with collect_model_usage() as usage, capture_report_log(log_folder / f"{report_name}.log"):
                folder = run_folder / report_name
                folder, result = generate_report(runner, path, index, folder, args.report_folders,
                                                 total=len(paths), usage=usage, log_path=log_folder / f"{report_name}.log")
            logfmt.event(f"[生成] [{index}/{len(paths)}] {path.name}  {result['status']}  保存 {len(result['factors'])} 个")
            yield folder, result
        print("生成文件已保存：" + str(run_folder), flush=True)


def main(argv=None, on_report=None):
    """运行独立的研报生成流程并返回退出码。"""
    failed = False
    with closing(iter_reports(argv)) as reports:
        for folder, result in reports:
            failed = failed or result["status"] in {"failed", "partial"}
            if on_report is not None:
                try:
                    on_report(folder, result)
                except Exception as exc:
                    reports.throw(exc)
    return int(failed)


if __name__ == "__main__":
    raise SystemExit(main())
