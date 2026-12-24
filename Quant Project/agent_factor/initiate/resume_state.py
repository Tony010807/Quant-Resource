"""Locate and protect the output directory used by the main pipeline."""

import hashlib
import json
import os
import re
import tempfile
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path

QUOTA_ERROR = re.compile(r"\b(?:cost_limit_exceeded|cost\s+limit\s+exceed(?:ed)?)\b", re.I)
OUTPUT_FOLDERS = ("factor_code", "factor_data", "factor_md", "log")
MANIFEST = "run.json"
GENERATION_PENDING = ".generation_pending"
RESULT_SUFFIX = "_factor_values.parquet"


def read_json(path):
    """读取 UTF-8 编码的 JSON 文件，文件不存在或内容无效时返回 None。"""
    if path.is_file():
        try:
            return json.loads(path.read_text(encoding="utf-8"))
        except (ValueError, UnicodeError):
            return None
    return None


def write_json(path, value):
    """将对象序列化为 JSON，通过临时文件替换目标文件。"""
    temporary = path.with_name(f".{path.name}.tmp")
    temporary.write_text(json.dumps(value, ensure_ascii=False, indent=2), encoding="utf-8")
    temporary.replace(path)


def normalize_report_signatures(reports):
    """Compare pre-migration project-relative paths with their new locations."""
    if not isinstance(reports, list):
        return reports
    return [
        {**report, "path": "pdf_markdown/" + report["path"].removeprefix("markdown/")}
        if isinstance(report, dict) and str(report.get("path", "")).startswith("markdown/")
        else report
        for report in reports
    ]


def resolve_report_path(root, path):
    """Keep old --md paths working after moving the project's Markdown files."""
    path = path.resolve()
    legacy_root = root / "markdown"
    if not path.exists() and path.is_relative_to(legacy_root):
        return root / "pdf_markdown" / path.relative_to(legacy_root)
    return path


def report_signature(root, paths):
    """按输入顺序记录研报路径和内容哈希，供续跑时核对输入。"""
    reports = []
    for path in paths:
        location = path.relative_to(root) if path.is_relative_to(root) else path
        reports.append({
            "path": location.as_posix(),
            "sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
        })
    return reports


def select_run(results, resume, *, new_batch_id=None):
    """续跑原目录，或按看板分配的时间戳（命令行默认为当前时间）排他创建。"""
    if new_batch_id is not None and (resume is not None or not re.fullmatch(r"\d{8}_\d{6}_\d{6}", new_batch_id)):
        raise ValueError("新批次时间戳无效，或与续跑参数冲突。")
    if resume is not None:
        run_dir = resume.resolve()
        if not (run_dir / MANIFEST).is_file() and not all(
            (run_dir / name).is_dir() for name in OUTPUT_FOLDERS
        ):
            raise ValueError(f"不是有效的结果目录：{run_dir}")
        return run_dir
    run_dir = results / (new_batch_id or datetime.now().strftime("%Y%m%d_%H%M%S_%f"))
    run_dir.mkdir(parents=True)
    for name in OUTPUT_FOLDERS:
        (run_dir / name).mkdir()
    return run_dir


@contextmanager
def lock_run(run_dir):
    """在上下文内锁定批次目录，防止多个任务同时处理同一批次。"""
    with (run_dir / ".run.lock").open("a+b") as lock:
        try:
            if os.name == "nt":
                import msvcrt

                lock.seek(0)
                msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl

                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as exc:
            raise ValueError(f"结果目录正在运行，请等当前进程结束后再续跑：{run_dir}") from exc
        yield


def generated_report(code_dir, metadata_dir, *, resume=False):
    """核对研报元数据、说明文件和生成代码，判断已有生成结果能否复用。"""
    result = read_json(metadata_dir / "factor.json")
    complete = (metadata_dir / "factor_notes.md").is_file()
    if not isinstance(result, dict) or (not resume and not complete):
        return None
    if not isinstance(result.get("factors"), list):
        return None
    pairs = []
    legacy_errors = []
    for factor in result["factors"]:
        if resume and (not isinstance(factor, dict) or not factor.get("name")):
            complete = False
            continue
        sql_file = factor.get("sql_file")
        if not sql_file:
            complete = False
            if wind_error := factor.get("wind_error"):
                legacy_errors.append({**wind_error, "name": factor["name"]})
            continue
        code_file = factor.get("code_file")
        if not code_file or not (code_dir / code_file).is_file() or not (code_dir / sql_file).is_file():
            if not resume:
                return None
            complete = False
            continue
        pairs.append(factor)
    if resume and not complete:
        # 同篇其他完整的配对仍可保留，但不能据此将整篇判为成功。
        result["generation_completed"] = False
    result["factors"] = pairs
    if legacy_errors:
        result["errors"] = [*result.get("errors", []), *legacy_errors]
    return result


def quota_failed(result, log_path):
    """检查研报结果和日志中是否出现模型网关额度耗尽的记录。"""
    errors = [*result.get("errors", []), *result.get("skipped_factors", [])] if result else []
    if any(QUOTA_ERROR.search(error.get("error", "")) for error in errors):
        return True
    # Older RD-Agent versions can log the gateway error and return a generic exception.
    needs_generation = not result or result.get("status") in {"failed", "partial", "empty"} or bool(errors)
    if needs_generation and log_path is not None and log_path.is_file():
        with log_path.open(encoding="utf-8", errors="replace") as log:
            return any(QUOTA_ERROR.search(line) for line in log)
    return False


def generation_complete(result, metadata_dir, log_path):
    """生成流程正常结束即可复用，产出数量和产出状态不决定是否重挖。"""
    if result is None or (metadata_dir / GENERATION_PENDING).exists() or quota_failed(result, log_path):
        return False
    if "generation_completed" in result:
        return result["generation_completed"] is True
    # 旧批次没有完成标记，区分正常收尾与读取、初始化或运行中断。
    return (
        result.get("status") in {"success", "partial", "empty", "failed"}
        and not result.get("worker_error")
        and not any(e.get("stage") in {"init", "read_or_run"} for e in result.get("errors", []))
    )


def result_file(data_dir, name):
    """根据研报数据目录和因子名称构造因子结果文件路径。"""
    return data_dir / "factor_data" / f"{name}{RESULT_SUFFIX}"


def saved_result(path):
    """因子结果均为原子写入，存在且非空即视为完成。"""
    return path.is_file() and path.stat().st_size > 0


def result_schema():
    """定义因子结果中交易日期、证券代码和因子值的 Arrow 字段类型。"""
    import pyarrow as pa

    return pa.schema([
        ("TRADE_DT", pa.timestamp("ns")),
        ("S_INFO_CODE", pa.string()),
        ("factor", pa.float64()),
    ])


def write_result(frames, path):
    """把一个或多个 TRADE_DT,S_INFO_CODE,factor 数据块原子写成 Parquet，返回行数。"""
    import pyarrow as pa
    import pyarrow.parquet as pq

    schema = result_schema()
    path.parent.mkdir(parents=True, exist_ok=True)
    descriptor, name = tempfile.mkstemp(dir=path.parent, prefix=".parquet-")
    os.close(descriptor)
    temporary = Path(name)
    rows = 0
    try:
        with pq.ParquetWriter(temporary, schema, compression="zstd") as writer:
            for frame in frames:
                frame = frame.astype({"factor": "float64"})
                writer.write_table(pa.Table.from_pandas(frame, schema=schema, preserve_index=False))
                rows += len(frame)
        temporary.replace(path)
    finally:
        temporary.unlink(missing_ok=True)
    return rows

