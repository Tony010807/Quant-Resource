"""Capture gateway-reported usage synchronously and aggregate it by response model."""

import json
from datetime import datetime
from collections import Counter, defaultdict
from contextlib import contextmanager
from contextvars import ContextVar

from httpx import RequestNotRead, StreamConsumed


_usage = ContextVar("model_usage", default=None)
_token_fields = {
    "input": ("prompt_tokens", "input_tokens"),
    "output": ("completion_tokens", "output_tokens"),
    "total": ("total_tokens",),
}


@contextmanager
def collect_model_usage():
    """在当前上下文中按模型收集用量，退出时恢复原来的统计上下文。"""
    counts = defaultdict(Counter)
    token = _usage.set(counts)
    try:
        yield counts
    finally:
        _usage.reset(token)


def collecting_model_usage():
    """判断当前上下文是否正在统计模型用量。"""
    return _usage.get() is not None


def _json_object(body):
    """解析 JSON 对象，输入无效或解析结果不是字典时返回空字典。"""
    try:
        value = json.loads(body)
    except (ValueError, TypeError, RecursionError):
        return {}
    return value if isinstance(value, dict) else {}


def _record_usage(counts, model, usage):
    """统一网关返回的用量字段，按模型累计输入、输出和总 Token 数。"""
    fields = {}
    for field, aliases in _token_fields.items():
        for alias in aliases:
            value = usage.get(alias)
            if type(value) is int and value >= 0:
                fields[field] = value
                break
    if "total" not in fields and {"input", "output"} <= fields.keys():
        fields["total"] = fields["input"] + fields["output"]
    row = counts[model]
    row["responses"] += 1
    for field, value in fields.items():
        row[field] += value
        row[f"{field}_reported"] += 1


def capture_gateway_usage(response):
    """从普通响应或流式响应中提取网关报告的模型用量。"""
    counts = _usage.get()
    request = response.request
    if counts is None or request.method != "POST" or not request.url.path.rstrip("/").endswith(
        ("/chat/completions", "/responses", "/embeddings")
    ):
        return

    iter_bytes = response.iter_bytes
    streaming = "text/event-stream" in response.headers.get("content-type", "").lower()

    def observe(chunk_size=None):
        """逐块转发响应字节，同时解析流式事件并在读取结束后记录用量。"""
        # HTTPX presents decoded bytes here. Inspect them as the caller reads and
        # pass the same chunks through without buffering the whole stream.
        response.iter_bytes = iter_bytes
        model = None
        usage = {}
        pending = b""
        body = bytearray()

        def inspect(payload):
            """从单条流式事件中提取模型名称和最新的有效用量信息。"""
            nonlocal model, usage
            obj = _json_object(payload)
            if isinstance(obj.get("response"), dict):
                obj = obj["response"]
            if isinstance(obj.get("model"), str) and obj["model"]:
                model = obj["model"]
            if isinstance(obj.get("usage"), dict) and obj["usage"]:
                usage = obj["usage"]

        try:
            for chunk in iter_bytes(chunk_size):
                if streaming:
                    lines = (pending + chunk).split(b"\n")
                    pending = lines.pop()
                    for line in lines:
                        if line.startswith(b"data:"):
                            inspect(line[5:].strip())
                else:
                    body.extend(chunk)
                yield chunk
        finally:
            if streaming and pending.startswith(b"data:"):
                inspect(pending[5:].strip())
            elif not streaming:
                inspect(body)
            if not model:
                try:
                    requested = _json_object(request.content).get("model")
                except RequestNotRead:
                    requested = None
                model = requested if isinstance(requested, str) and requested else "未知模型"
            _record_usage(counts, model, usage)

    if response.is_stream_consumed:
        try:
            for _ in observe():
                pass
        except StreamConsumed:
            pass
    else:
        response.iter_bytes = observe


REPORT_FILE = "run_summary_and_token_usage.md"
TITLE = "# 运行汇总与研报 Token 用量"
USAGE_SECTION = "## 研报 Token 用量"
SUMMARY_HEADER = """## 因子运行汇总（最新在前）

| 结束时间 | 已保存代码 | 本次生成结果 | 复用结果 | 缺字段或输入跳过 | 取数或计算未完成 | 研报生成退出码 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |"""
FIELDS = ("input", "output", "total")


def _number(text):
    """去掉千位分隔符和首尾空格，将纯数字文本转为整数，其他输入返回零。"""
    text = text.replace(",", "").strip()
    return int(text) if text.isdigit() else 0


def _read_report(run_dir):
    """读取批次报告中的汇总与用量记录，缺少报告时提供初始内容。"""
    path = run_dir / REPORT_FILE
    if path.is_file():
        text = path.read_text(encoding="utf-8")
        summary, marker, usage = text.partition("\n" + USAGE_SECTION + "\n")
        if not marker or not summary.startswith(TITLE + "\n"):
            raise ValueError(f"无法识别汇总文件格式，已保留原文件 {path}")
        return summary.rstrip(), usage.strip()

    # 首次续跑读取原逐篇用量，保留原文件作为备份。
    legacy = run_dir / "token_usage.md"
    usage = ""
    if legacy.is_file():
        title, _, body = legacy.read_text(encoding="utf-8").partition("\n")
        if title == "# 研报 Token 用量":
            usage = body.strip()
    return TITLE + "\n\n" + SUMMARY_HEADER, usage


def _write_report(run_dir, summary, usage):
    """将批次汇总和逐篇用量写入临时文件，再替换原报告。"""
    path = run_dir / REPORT_FILE
    temporary = path.with_name(f".{path.name}.tmp")
    temporary.write_text(f"{summary}\n\n{USAGE_SECTION}\n\n{usage}\n", encoding="utf-8")
    temporary.replace(path)


def record_run_summary(run_dir, *, saved_code, completed, existing, skipped, failed, generation_exit):
    """根据本次任务的完成、复用、跳过和失败情况更新批次汇总，保留逐篇用量记录。"""
    summary, usage = _read_report(run_dir)
    row = (f"| {datetime.now():%Y-%m-%d %H:%M:%S} | {saved_code} | {completed} | "
           f"{existing} | {skipped} | {failed} | {generation_exit} |")
    if SUMMARY_HEADER not in summary:
        raise ValueError("未找到运行汇总表头")
    summary = summary.replace(SUMMARY_HEADER, SUMMARY_HEADER + "\n" + row, 1)
    _write_report(run_dir, summary, usage or "暂无逐篇 Token 用量记录。")


def _read_rows(usage):
    """读回已记录的逐篇用量。"""
    rows = {}
    for line in usage.splitlines():
        cells = [cell.strip() for cell in line.strip().strip("|").split("|")]
        if len(cells) == 4 and cells[0] not in {"研报", "**合计**"} and not cells[0].startswith("---"):
            rows[cells[0]] = dict(zip(FIELDS, map(_number, cells[1:])))
    return rows


def record_report_usage(run_dir, report_name, usage, report_count):
    """在汇总文件中 记下一篇研报生成那次的用量：每篇一行，末尾是合计。

    只在研报生成层跑完且未遇额度错误时调用；同一篇再次记录时用新的替换旧的，不叠加。
    report_count 是本批次研报总篇数，用于标明已有记录的篇数。
    """
    summary, previous_usage = _read_report(run_dir)
    rows = _read_rows(previous_usage)
    rows[report_name.replace("|", "｜")] = {
        field: sum(model_usage.get(field, 0) for model_usage in usage.values()) for field in FIELDS
    }

    total = {field: sum(item[field] for item in rows.values()) for field in FIELDS}
    lines = [
        "| 研报 | 输入 Token | 输出 Token | 总 Token |",
        "| --- | ---: | ---: | ---: |",
        *(f"| {key} | {item['input']:,} | {item['output']:,} | {item['total']:,} |" for key, item in rows.items()),
        f"| **合计** | {total['input']:,} | {total['output']:,} | {total['total']:,} |",
        "",
        f"已记录 {len(rows)}/{report_count} 篇研报。",
        "生成层跑完且未遇额度错误时记录；额度错误和中途崩溃的不记，"
        "同一篇重挖后以新记录替换旧记录。已记录篇数和续跑复用篇数可能不同。",
        "合计表示这批研报各生成一遍所用的 Token，不是实际花费总额。数字来自模型网关上报的 usage。",
    ]
    _write_report(run_dir, summary, "\n".join(lines))
