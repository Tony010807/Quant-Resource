"""兼容没有逐篇进度文件的批次。只推断现有日志的最后阶段，不复原已被覆盖的旧任务。"""
import re
from functools import lru_cache
from pathlib import Path

from initiate.resume_state import GENERATION_PENDING, MANIFEST, read_json


@lru_cache(maxsize=2048)
def _tail(path, modified_ns, size):
    # 时间和长度同时参与缓存键。读完立即关闭，不占用生成进程后续要覆盖的文件。
    with path.open("rb") as stream:
        stream.seek(max(0, size - 8192))
        return stream.read(8192).decode("utf-8", errors="replace")


@lru_cache(maxsize=2048)
def _generation_info(path, modified_ns, size):
    data = read_json(path)
    if not isinstance(data, dict):
        return None, {}
    keys = {"generated": "factors", "generation_failed": "errors", "generation_skipped": "skipped_factors"}
    return data.get("status"), {k: len(data[v]) for k, v in keys.items() if isinstance(data.get(v), list)}


def _last_round(text):
    """续跑会追加新计算段，只看末轮，避免累计前几轮的成功和失败。"""
    return text.rsplit("\n四、全量因子计算", 1)[-1]


def _summary_counts(current):
    _, marker, summary = current.rpartition("五、研报运行汇总")
    counts = {}
    if not marker:
        return counts
    generation = re.search(r"代码生成\s+保存 (\d+)\s+跳过 (\d+)\s+失败 (\d+)", summary)
    if generation:
        saved, skipped, errors = map(int, generation.groups())
        counts.update(generated=saved, generation_skipped=skipped, generation_failed=errors)
    calculation = re.search(r"因子计算\s+成功 (\d+)\s+复用 (\d+)\s+失败 (\d+)", summary)
    if calculation:
        done, reused, failed = map(int, calculation.groups())
        counts.update(calculated=done, reused=reused, calculation_failed=failed)
    elif re.search(r"因子计算\s+(?:无已保存因子|初始化失败)", summary):
        counts.update(calculated=0, reused=0, calculation_failed=0)
    return counts


def task_counts(row, snapshot, mode):
    """兼容仅有文字说明的任务。旧任务只读自己的快照，避免混入后续续跑的结果。"""
    counts = dict(row)
    if row["status"] not in {"已完成", "部分完成", "失败", "已复用", "无可用因子"}:
        return counts
    detail = row.get("detail") or ""
    if "calculated" not in counts:
        match = re.search(r"计算成功 (\d+)(?: 个)?，复用 (\d+)(?: 个)?，失败 (\d+)", detail)
        if match:
            done, reused, failed = map(int, match.groups())
            counts.update(calculated=done, reused=reused, calculation_failed=failed)
        elif row["status"] == "无可用因子" or detail.startswith("生成失败"):
            counts.update(calculated=0, reused=0, calculation_failed=0)
        elif row["status"] == "已复用":
            counts.update(calculated=0, calculation_failed=0)
    # 重算的快照可能只是上次运行的日志，生成和复用数不能从那里推断。
    if mode != "recalc" and "generated" not in counts:
        try:
            info = snapshot.stat()
            saved = _summary_counts(_last_round(_tail(snapshot, info.st_mtime_ns, info.st_size)))
        except OSError:
            return counts
        for key in ("generated", "generation_failed", "generation_skipped"):
            if key in saved:
                counts[key] = saved[key]
    return counts


def _infer(log, metadata, running, counts):
    text = ""
    pending = metadata / GENERATION_PENDING
    if log:
        info = log.stat()
        if pending.exists() and pending.stat().st_mtime_ns > info.st_mtime_ns:
            return ("生成中" if running else "已中断"), "重新生成已启动，原日志尚未更新"
        text = _tail(log, info.st_mtime_ns, info.st_size)
    current = _last_round(text)
    if "进程异常 ──" in current or "[失败] 研报输出或后续处理异常" in current:
        return "失败", "运行异常，请查看日志末尾"
    counts.update(_summary_counts(current))
    errors = counts.get("generation_failed", 0)
    if counts.get("generated") == 0:
        if errors:
            return "失败", f"生成失败 {errors}，未保存因子"
        return "无可用因子", "生成已结束，未保存因子"
    if "calculated" in counts:
        done, reused, failed = counts["calculated"], counts["reused"], counts["calculation_failed"]
        detail = f"计算成功 {done}，复用 {reused}，失败 {failed}"
        if errors or failed:
            if errors:
                detail += f"，生成失败 {errors}"
            return ("部分完成" if done or reused else "失败"), detail
        if done or reused:
            return ("已完成" if done else "已复用"), detail
    if "四、全量因子计算" in text:
        return ("计算中" if running else "状态未知"), "已开始计算，未找到本次计算汇总"
    if pending.exists():
        return ("生成中" if running else "已中断"), "存在生成未完成标记"
    path = metadata / "factor.json"
    if path.is_file():
        info = path.stat()
        status, generation = _generation_info(path, info.st_mtime_ns, info.st_size)
        counts.update(generation)
        if counts.get("generated") == 0 and status in ("empty", "failed"):
            counts.update(calculated=0, reused=0, calculation_failed=0)
        if status == "empty":
            return "无可用因子", "生成记录显示未产出因子"
        if status == "failed":
            return "失败", "生成记录显示失败"
        if status in ("success", "partial"):
            return ("待计算" if running else "状态未知"), "有生成记录，未找到计算汇总"
    if running:
        if "已保存" in text and "个因子" in text:
            return "待计算", "因子代码已保存"
        return ("生成中", "正在写入研报日志") if text else ("等待中", "尚无日志")
    return "状态未知", "旧批次缺少可确认结果的日志或生成记录"


def legacy_states(batch_dir: Path, *, running: bool = False) -> dict[str, dict]:
    """按原始研报顺序列出批次，补上只有日志或元数据的研报。"""
    try:
        manifest = read_json(batch_dir / MANIFEST) or {}
        reports = manifest.get("signature", {}).get("reports", [])
    except (OSError, AttributeError):
        reports = []
    titles, reserved = {}, set()
    # 与 reserve_report_name 的重名规则一致，不在看板中导入模型或取数模块。
    if not isinstance(reports, list):
        reports = []
    for item in reports:
        if not isinstance(item, dict) or not isinstance(item.get("path"), str):
            continue
        path = Path(item["path"].replace("\\", "/"))
        if path.suffix.lower() not in {".md", ".markdown"} or path.stem in {".", ".."} or "\x00" in path.name:
            continue
        name = path.stem
        while name.casefold() in reserved:
            name += path.suffix
        reserved.add(name.casefold())
        titles[name] = path.name
    logs = {p.stem: p for p in (batch_dir / "log").glob("*.log") if p.is_file()}
    metadata = batch_dir / "factor_md"
    for name in sorted(logs.keys() | {p.name for p in metadata.glob("*") if p.is_dir()}):
        if not name.startswith("."):
            titles.setdefault(name, name + ".md")
    rows = {}
    for name, title in titles.items():
        counts = {}
        try:
            status, detail = _infer(logs.get(name), metadata / name, running, counts)
        except OSError:
            status, detail = "状态未知", "日志或元数据暂时不可读"
        rows[name] = {"title": title, "status": status, "detail": detail, **counts}
    return rows
