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
def _generation_status(path, modified_ns, size):
    data = read_json(path)
    return data.get("status") if isinstance(data, dict) else None


def _infer(log, metadata, running):
    text = ""
    pending = metadata / GENERATION_PENDING
    if log:
        info = log.stat()
        if pending.exists() and pending.stat().st_mtime_ns > info.st_mtime_ns:
            return ("生成中" if running else "已中断"), "重新生成已启动，原日志尚未更新"
        text = _tail(log, info.st_mtime_ns, info.st_size)
    # 续算会在同一个文件追加下一段计算，旧汇总不代表本轮已经结束。
    current = text.rsplit("\n四、全量因子计算", 1)[-1]
    if "进程异常 ──" in current or "[失败] 研报输出或后续处理异常" in current:
        return "失败", "运行异常，请查看日志末尾"
    _, marker, summary = current.rpartition("五、研报运行汇总")
    if not marker:
        summary = ""
    generation = re.search(r"代码生成\s+保存 (\d+)\s+跳过 \d+\s+失败 (\d+)", summary)
    calculation = re.search(r"因子计算\s+成功 (\d+)\s+复用 (\d+)\s+失败 (\d+)", summary)
    if calculation:
        done, reused, failed = map(int, calculation.groups())
        errors = int(generation[2]) if generation else 0
        detail = f"计算成功 {done}，复用 {reused}，失败 {failed}"
        if errors or failed:
            if errors:
                detail += f"，生成失败 {errors}"
            return ("部分完成" if done or reused else "失败"), detail
        if done or reused:
            return ("已完成" if done else "已复用"), detail
    if generation and not int(generation[1]):
        if int(generation[2]):
            return "失败", f"生成失败 {generation[2]}，未保存因子"
        return "无可用因子", "生成已结束，未保存因子"
    if "四、全量因子计算" in text:
        return ("计算中" if running else "状态未知"), "已开始计算，未找到本次计算汇总"
    if pending.exists():
        return ("生成中" if running else "已中断"), "存在生成未完成标记"
    path = metadata / "factor.json"
    if path.is_file():
        info = path.stat()
        status = _generation_status(path, info.st_mtime_ns, info.st_size)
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
        try:
            status, detail = _infer(logs.get(name), metadata / name, running)
        except OSError:
            status, detail = "状态未知", "日志或元数据暂时不可读"
        rows[name] = {"title": title, "status": status, "detail": detail}
    return rows
