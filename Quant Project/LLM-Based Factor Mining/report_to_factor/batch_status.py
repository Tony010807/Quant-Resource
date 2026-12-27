"""从因子定义、可复用代码和实际结果文件读取各批次的更新进度。"""
from dataclasses import dataclass
from datetime import date
from functools import lru_cache
from pathlib import Path

import pyarrow as pa
import pyarrow.compute as pc
import pyarrow.parquet as pq

from initiate.resume_state import GENERATION_PENDING, MANIFEST, RESULT_SUFFIX, read_json, result_file


@dataclass(frozen=True)
class BatchStatus:
    name: str
    reports: int
    factors: int
    day: str
    status: str
    eligible: bool
    current: int
    detail: str


def _day(value):
    if isinstance(value, date):
        return value.strftime("%Y-%m-%d")
    text = str(value).strip()
    if len(text) == 8 and text.isdigit():
        text = f"{text[:4]}-{text[4:6]}-{text[6:]}"
    return date.fromisoformat(text).isoformat()


@lru_cache(maxsize=65536)
def _result_day(path, mtime_ns, size):
    with pq.ParquetFile(path) as src:
        meta = src.metadata
        if not meta.num_rows or not {"TRADE_DT", "S_INFO_CODE", "factor"}.issubset(src.schema_arrow.names):
            return ""
        index = src.schema_arrow.get_field_index("TRADE_DT")
        if index < 0:
            return ""
        latest = ""
        for i in range(meta.num_row_groups):
            group = meta.row_group(i)
            if not group.num_rows:
                continue
            stats = group.column(index).statistics
            if stats and stats.has_min_max:
                end = stats.max
            else:
                # 老文件没有页脚统计时只取这一组的日期列。
                end = pc.max(src.read_row_group(i, columns=["TRADE_DT"]).column(0)).as_py()
            latest = max(latest, _day(end))
        return latest


def result_day(path: Path) -> str:
    """返回实际末个观察日。缺失、空白或无法读取的文件不能作为已完成结果。"""
    try:
        stat = path.stat()
        return _result_day(path, stat.st_mtime_ns, stat.st_size) if stat.st_size else ""
    except (OSError, pa.ArrowException, ValueError, TypeError, OverflowError, IndexError):
        return ""


def _filename(value):
    return (isinstance(value, str) and value not in {"", ".", ".."}
            and not any(ch in value for ch in ("/", "\\", "\x00")))


@lru_cache(maxsize=65536)
def _metadata(path, mtime_ns, size):
    # 不在缓存中保留整篇研报、提示词、SQL 和 Python 源码。
    data = read_json(path)
    if not isinstance(data, dict) or not isinstance(data.get("factors"), list):
        return (), True
    unfinished = data.get("generation_completed") is False
    pairs = []
    for item in data["factors"]:
        if not isinstance(item, dict) or not _filename(item.get("name")):
            unfinished = True
            continue
        pairs.append((item["name"], item.get("code_file"), item.get("sql_file")))
    return tuple(pairs), unfinished


def _definitions(folder):
    path = folder / "factor.json"
    try:
        stat = path.stat()
        definitions, unfinished = _metadata(path, stat.st_mtime_ns, stat.st_size)
        return definitions, unfinished or (folder / GENERATION_PENDING).exists()
    except OSError:
        return (), True


@lru_cache(maxsize=4096)
def _manifest(path, mtime_ns, size):
    """只缓存批次清单中的研报数和最近重算结果。"""
    data = read_json(path)
    if not isinstance(data, dict):
        return 0, None, True
    signature = data.get("signature")
    reports = signature.get("reports") if isinstance(signature, dict) else None
    return len(reports) if isinstance(reports, list) else 0, data.get("recalc"), False


def _inventory(folder, declared):
    """按研报和因子名去重。与重算相同，单篇中能配对的 Python 和 SQL 可以独立使用。"""
    metadata, code, data = (folder / part for part in ("factor_md", "factor_code", "factor_data"))
    reports = {p.name for root in (metadata, code, data) for p in root.glob("*")
               if not p.name.startswith(".") and p.is_dir()}
    pending = max(0, declared - len(reports))
    factors = {}
    for report in reports:
        definitions, unfinished = _definitions(metadata / report)
        pending += unfinished
        for name, python, sql in definitions:
            path = result_file(data / report, name)
            usable = all(_filename(file) and (code / report / file).is_file() for file in (python, sql))
            factors[path] = factors.get(path, False) or usable
    # 旧批次可能只留下因子值。仍显示实有日期，缺少定义时不向后台提交它。
    for path in data.glob(f"*/factor_data/*{RESULT_SUFFIX}"):
        factors.setdefault(path, False)
    return max(declared, len(reports)), pending, factors


def inspect_batch(folder: Path, cutoff: str, *, busy=False) -> BatchStatus:
    """日期取可读文件各自末日的最小值，缺失项另计。任务目标日期不能证明已更新。"""
    manifest = folder / MANIFEST
    try:
        if manifest.exists():
            stat = manifest.stat()
            declared, recalc, damaged = _manifest(manifest, stat.st_mtime_ns, stat.st_size)
        else:
            declared, recalc, damaged = 0, None, False
        reports, pending, factors = _inventory(folder, declared)
    except OSError:
        return BatchStatus(folder.name, 0, 0, "", "运行中" if busy else "读取失败",
                           False, 0, "无法读取批次目录，请检查文件权限。")

    total = len(factors)
    current = missing = unavailable = 0
    day = ""
    eligible = False
    for path, usable in factors.items():
        end = result_day(path)
        if end:
            day = min(day, end) if day else end
        else:
            missing += 1
        if not usable:
            unavailable += 1
        if cutoff and end >= cutoff:
            current += 1
        elif cutoff and usable:
            eligible = True

    notes = []
    if damaged:
        notes.append("run.json 无法读取，请先恢复批次记录")
    if pending:
        notes.append(f"{pending} 篇研报未生成完或缺少定义，请检查断点续跑")
    if unavailable:
        notes.append(f"{unavailable} 个因子缺少定义或配套代码")
    if missing:
        notes.append(f"{missing} 个因子值文件缺失或不可读")
    if isinstance(recalc, dict) and recalc.get("date") == cutoff and not busy:
        if recalc.get("failed") or recalc.get("status") in {"partial", "failed", "running"}:
            notes.append("最近一次重算未全部完成，请查看运行记录")

    if busy:
        status = "运行中"
    elif not total:
        status = "无可用因子"
    elif not cutoff:
        status = "待更新行情"
    elif current == total and not notes:
        status = "已更新"
    elif current or (notes and missing < total):
        status = "部分更新"
    else:
        status = "待更新"
    return BatchStatus(folder.name, reports, total, day, status, eligible and not busy and not damaged,
                       current, "。".join(notes))
