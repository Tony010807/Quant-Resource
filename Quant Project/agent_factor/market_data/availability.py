"""看板和因子进程共用的行情日期检查。只读取已经发布的本地文件。"""
from datetime import date, datetime
from functools import lru_cache
from pathlib import Path

import pyarrow as pa

from market_data.refresh_market_data import _latest_trade_day

FILES = (("个股基础行情", "basic_data.parquet"), ("沪深 300", "csi300.parquet"))


@lru_cache(maxsize=32)
def _day(path, version):
    raw = _latest_trade_day(path)
    if not raw:
        raise ValueError("无法读取交易日")
    return datetime.strptime(raw, "%Y%m%d").date().isoformat()


def _version(path):
    info = path.stat()
    return info.st_mtime_ns, info.st_size, info.st_ino


def require_cutoff(directory: Path, expected: str | None = None) -> str:
    """按两份文件的较早末日确定目标。排队期间行情推进，仍按提交时的目标执行。"""
    pending = directory / ".market_publication" / "pending.json"
    changed = "全局行情正在发布或上次更新中断，请在「行情更新」确认更新完成后重试。"
    if pending.exists():
        raise ValueError(changed)
    versions, days = {}, []
    for title, filename in FILES:
        path = directory / filename
        try:
            versions[path] = _version(path)
            days.append(_day(path, versions[path]))
        except (OSError, ValueError, TypeError, AttributeError, pa.ArrowException) as exc:
            raise ValueError(f"{title}缺失或不可读，请先到「行情更新」完成全局行情更新。") from exc
    try:
        if any(_version(p) != v for p, v in versions.items()) or pending.exists():
            raise ValueError(changed)
    except OSError as exc:
        raise ValueError(changed) from exc
    cutoff = min(days)
    if expected is None:
        return cutoff
    target = date.fromisoformat(expected).isoformat()
    if target > cutoff:
        raise ValueError(f"全局行情仅覆盖至 {cutoff}，无法更新到 {target}，请先更新行情。")
    return target


def resume_cutoff(folder: Path, manifest: dict) -> str:
    """续跑沿用原观察日。旧批次没有日期记录时，沿用历史的批次名回退规则。"""
    original = manifest.get("original_as_of") or (manifest.get("factor_output") or {}).get("as_of")
    if original:
        return date.fromisoformat(original).isoformat()
    return datetime.strptime(folder.name[:8], "%Y%m%d").date().isoformat()
