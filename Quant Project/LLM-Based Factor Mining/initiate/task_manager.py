"""看板后台任务。只运行项目内的两个固定脚本，日志与进度独立于浏览器会话。"""
from __future__ import annotations

import os
import shutil
import re
import subprocess
import sys
import threading
from contextlib import ExitStack, contextmanager
from datetime import datetime, timedelta, timezone
from functools import lru_cache
from importlib.util import find_spec
from pathlib import Path

import psutil
from filelock import FileLock, Timeout

from initiate.resume_state import lock_run, read_json, write_json

ROOT = Path(__file__).resolve().parents[1]
RESULTS = ROOT / "Final Result"
BATCHES = RESULTS / "factor_result"
LOGS = RESULTS / "task_logs"
MARKET = RESULTS / "market_data"
REPORTS = ROOT / "pdf_markdown"
BATCH_PATTERN = re.compile(r"\d{8}_\d{6}_\d{6}")
CHINA = timezone(timedelta(hours=8))
MODES = {"market": "行情更新", "new": "新建批次", "resume": "断点续跑", "recalc": "更新已有因子值"}


def environment_notice(*, generation=False):
    """仅检查当前解释器，不创建数据库连接或模型客户端。"""
    missing = []
    if find_spec("cx_Oracle") is None:
        missing.append("缺少 cx_Oracle，无法从 Wind 取数")
    if generation:
        binary = "ruff.exe" if os.name == "nt" else "ruff"
        if not Path(sys.executable).with_name(binary).is_file() and not shutil.which(binary):
            missing.append("缺少 Ruff，无法校验新生成的代码")
    if missing:
        return "当前 Python 环境" + "，".join(missing) + "。请按 README 配置运行环境。"
    return ""


def now():
    return datetime.now(CHINA)


def mode_label(job):
    """显示提交时的刷新选项，旧任务没有该字段时保留原标签。"""
    label = MODES[job["mode"]]
    if job["mode"] == "market" and "force_full" in job:
        label += "（强制全量更新）" if job["force_full"] else "（自动更新）"
    return label


def batches():
    return sorted((p for p in BATCHES.glob("*") if p.is_dir() and BATCH_PATTERN.fullmatch(p.name)), reverse=True)


def reports():
    return sorted(p for p in REPORTS.glob("*") if p.is_file() and p.suffix.lower() in {".md", ".markdown"})


def tail(path, lines=16):
    """只读文件尾，避免每秒把整个运行日志载入内存。"""
    try:
        with path.open("rb") as f:
            f.seek(max(0, os.fstat(f.fileno()).st_size - 16384))
            message = f.read().decode("utf-8", errors="replace")
    except OSError:
        return ""
    return "\n".join(message.splitlines()[-lines:])


@lru_cache(maxsize=4096)
def _version(path, modified, size):
    return read_json(path)


def _metadata(path):
    # 已结束任务的文件不再变化。刷新看板时只解析有变化的记录。
    try:
        meta = path.stat()
        return _version(path, meta.st_mtime_ns, meta.st_size)
    except OSError:
        return None


def read_task(folder, *, active_only=False):
    record = _metadata(folder / "task.json")
    if not isinstance(record, dict):
        return None
    if active_only and record.get("status") != "运行中":
        return None
    progress = _metadata(folder / "progress.json") or {}
    record = dict(record, folder=folder, progress=progress)
    record["batch"] = progress.get("batch") or record.get("batch")
    if record["status"] == "运行中":
        # 服务异常退出时，保留运行记录，避免把旧任务永久显示成运行中。
        try:
            alive = psutil.Process(record["pid"]).create_time() == record["created"]
        except (psutil.NoSuchProcess, KeyError):
            alive = False
        except psutil.AccessDenied:
            alive = True
        if not alive:
            record["status"] = "已中断"
    return record


def history(kind):
    for folder in sorted(LOGS.glob("*_" + kind), reverse=True):
        item = read_task(folder)
        if item:
            yield item


def running_jobs():
    """包括较早提交、仍在执行的任务，较新的任务结束后也不漏掉它们。"""
    return [job for folder in sorted(LOGS.glob("*_*"), reverse=True)
            if folder.name.endswith(("_factor", "_market"))
            and (job := read_task(folder, active_only=True)) and job["status"] == "运行中"]


def _reserve(*names):
    """非阻塞的跨会话锁。锁从提交线程移交给执行线程，由执行线程释放。"""
    LOGS.mkdir(parents=True, exist_ok=True)
    with ExitStack() as locks:
        for name in names:
            try:
                locks.enter_context(FileLock(LOGS / f".{name}.lock", timeout=0, thread_local=False))
            except Timeout:
                resource = {"market": "共享行情", "standalone_market": "独立行情更新任务"}.get(name, f"批次 {name}")
                raise OSError(f"{resource}正在使用中，请等任务完成后再试。") from None
        return locks.pop_all()


def reserve_backtest(batch):
    """回测持有共享行情锁与目标批次锁，包括与命令行任务共用的目录锁。"""
    if not BATCH_PATTERN.fullmatch(batch):
        raise OSError("请选择有效的因子批次。")
    with _reserve(batch, "market") as locks:
        try:
            locks.enter_context(lock_run(BATCHES / batch))
        except ValueError as exc:
            raise OSError(f"批次 {batch} 正在写入，请等任务完成后再回测。") from exc
        # 单独从命令行启动的行情脚本也持有此锁。读数据前先处理上次发布中断的情况。
        from market_data.publication import recover_publication
        try:
            locks.enter_context(FileLock(MARKET / ".market_refresh.lock", timeout=0, thread_local=False))
            recover_publication(MARKET)
        except Timeout:
            raise OSError("共享行情正在更新，请稍后再提交回测。") from None
        except ValueError as exc:
            raise OSError(f"行情恢复失败，无法开始回测。{exc}") from exc
        return locks.pop_all()


@contextmanager
def market_refresh(progress):
    """独立行情更新与回测互斥，因子计算不持有行情锁。"""
    LOGS.mkdir(parents=True, exist_ok=True)
    lock = FileLock(LOGS / ".market.lock")
    try:
        lock.acquire(timeout=0)
    except Timeout:
        progress(stage="market_wait")
        lock.acquire()
    try:
        progress(stage="market")
        yield
    finally:
        lock.release()


def _execute(folder, record, args, locks):
    with locks:
        code = -1
        try:
            if record.get("queue_position"):
                record["started"] = now().isoformat(timespec="seconds")
                write_json(folder / "task.json", record)
                write_json(folder / "progress.json", {"stage": "starting"})
            if record["mode"] == "market":
                def market_progress(**fields):
                    write_json(folder / "progress.json", fields)
                locks.enter_context(market_refresh(market_progress))
            with (folder / "console.log").open("wb") as output:
                code = subprocess.run(
                    [sys.executable, "-X", "utf8", "-B", "-u", *map(str, args)],
                    cwd=ROOT, stdin=subprocess.DEVNULL, stdout=output, stderr=subprocess.STDOUT,
                    env=dict(os.environ, PYTHONIOENCODING="utf-8", PYTHONUNBUFFERED="1"),
                ).returncode
        except OSError as exc:
            with (folder / "console.log").open("a", encoding="utf-8") as output:
                print(f"无法启动任务：{exc}", file=output)
        finally:
            progress = read_json(folder / "progress.json") or {}
            status = "已完成" if code == 0 else "失败"
            if progress.get("final") and (progress.get("failed") or code != 0):
                if progress.get("completed") or progress.get("existing") or (
                    record["mode"] == "recalc" and progress.get("skipped")
                ):
                    status = "部分完成"
            record.update(status=status, exit_code=code, ended=now().isoformat(timespec="seconds"))
            write_json(folder / "task.json", record)


def _execute_queue(jobs):
    """同次提交的批次逐个运行。单个批次失败不会阻断下一批次。"""
    for folder, record, args, lease in jobs:
        try:
            _execute(folder, record, args, lease)
        except Exception as exc:
            # 文件写入等异常可能发生在 _execute 的收尾阶段。
            record.update(status="失败", ended=now().isoformat(timespec="seconds"))
            try:
                write_json(folder / "task.json", record)
                with (folder / "console.log").open("a", encoding="utf-8") as output:
                    print(f"任务异常：{exc}", file=output)
            except OSError:
                pass
        finally:
            lease.close()


def _prepare_task(mode, args, lease, *, paths=None, **settings):
    kind = "market" if mode == "market" else "factor"
    stamp = now()
    # 排他创建目录，防止多个浏览器同时提交覆盖记录。
    while True:
        task_id = stamp.strftime("%Y%m%d_%H%M%S_%f")
        folder = LOGS / f"{task_id}_{kind}"
        try:
            if mode == "new" and (BATCHES / task_id).exists():
                raise FileExistsError
            folder.mkdir()
            break
        except FileExistsError:
            stamp += timedelta(microseconds=1)
    if mode == "new":
        lease.enter_context(_reserve(task_id))
        settings["batch"] = task_id
        args.extend(["--new-batch-id", task_id])
    if paths is not None:
        selection = folder / "reports.json"
        write_json(selection, paths)
        args.extend(["--report-list", selection])
    if kind == "factor":
        args.extend(["--progress-file", folder / "progress.json"])
    record = dict(mode=mode, started=stamp.isoformat(timespec="seconds"), status="运行中",
                  pid=os.getpid(), created=psutil.Process().create_time(), **settings)
    if settings.get("queue_position"):
        write_json(folder / "progress.json", {"stage": "queued"})
    write_json(folder / "task.json", record)
    return folder, record, args, lease


def _submit(requests):
    """先预留所选批次，再创建独立任务。提交冲突时不启动任何一个批次。"""
    jobs = []
    with ExitStack() as pending:
        leases = [pending.enter_context(_reserve(*resources)) for _, _, resources, _ in requests]
        try:
            for (mode, args, _, settings), lease in zip(requests, leases):
                jobs.append(_prepare_task(mode, args, lease, **settings))
            threading.Thread(target=_execute_queue, args=(jobs,), daemon=True).start()
        except Exception:
            for folder, record, _, _ in jobs:
                record.update(status="失败", ended=now().isoformat(timespec="seconds"))
                write_json(folder / "task.json", record)
            raise
        pending.pop_all()  # 执行线程负责在各批次结束时释放对应的锁。
    return [job[0] for job in jobs]


def start_market(cutoff, *, force_full=False):
    args = [ROOT / "market_data" / "refresh_market_data.py", "--as-of", cutoff]
    if force_full:
        args.append("--force-full")
    settings = dict(as_of=str(cutoff), force_full=force_full)
    return _submit([("market", args, ["standalone_market"], settings)])[0]


def _submission_day(cutoff):
    from market_data.availability import require_cutoff

    current = require_cutoff(MARKET)
    if cutoff is not None and str(cutoff) != current:
        raise ValueError(f"全局行情截止日已变为 {current}，请刷新页面后重新确认。")
    return current


def _factor_request(mode, batch, paths, generation, calculation, cutoff, **extra):
    if mode not in {"new", "resume", "recalc"} or not (1 <= generation <= 10 and 1 <= calculation <= 10):
        raise ValueError("请检查运行模式和并发数。")
    args = [ROOT / "report_to_factor" / "main.py", "--calculation-workers", calculation,
            "--market-cutoff", cutoff]
    resources = []
    if mode != "new":
        if not batch or not BATCH_PATTERN.fullmatch(batch) or not (BATCHES / batch).is_dir():
            raise ValueError("请选择有效的历史批次。")
        args.extend(["--" + mode, BATCHES / batch])
        resources.append(batch)
    if mode != "recalc":
        if not paths:
            raise ValueError("请至少选择一篇研报。")
        args.extend(["--generation-workers", generation])
    settings = dict(paths=paths, batch=batch, market_cutoff=cutoff,
                    generation=generation if mode != "recalc" else None, calculation=calculation,
                    report_count=len(paths) if paths else None, **extra)
    return mode, args, resources, settings


def start_factor(mode, *, batch=None, paths=None, generation=10, calculation=10, cutoff=None):
    if mode == "recalc":
        return start_recalculations([batch], calculation=calculation, cutoff=cutoff)[0]
    day = _submission_day(cutoff)
    return _submit([_factor_request(mode, batch, paths, generation, calculation, day)])[0]


def start_recalculations(names, *, calculation=10, cutoff=None):
    from report_to_factor.batch_status import inspect_batch

    day = _submission_day(cutoff)
    names = list(dict.fromkeys(names))
    if not names:
        raise ValueError("请至少选择一个待更新批次。")
    requests = []
    for i, name in enumerate(names, 1):
        queue = dict(queue_position=i, queue_size=len(names)) if len(names) > 1 else {}
        requests.append(_factor_request("recalc", name, None, 10, calculation, day, **queue))
        row = inspect_batch(BATCHES / name, day)
        if not row.eligible:
            raise ValueError(f"批次 {name} 当前不可更新（{row.status}）。{row.detail} 请刷新批次列表。")
    return _submit(requests)


def timing(job):
    start = datetime.fromisoformat(job["started"])
    end = datetime.fromisoformat(job["ended"]) if job.get("ended") else now()
    elapsed = max(0, int((end - start).total_seconds()))
    duration = str(timedelta(seconds=elapsed)) if job["status"] != "已中断" else "未知"
    return f"{start:%Y-%m-%d %H:%M:%S} 启动（北京时间）　·　耗时 {duration}"
