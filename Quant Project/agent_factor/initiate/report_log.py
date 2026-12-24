"""每篇研报的可读日志。只记录阶段结果和诊断摘要，不输出模型请求或实现代码。"""
import json
import re
from datetime import datetime
from contextvars import ContextVar
from time import perf_counter, time

RULE = "=" * 64
LINE = "-" * 64
STAGES = {
    "init": "模型初始化", "read_or_run": "研报读取或处理",
    "wind_tables": "Wind 选表", "wind_query": "字段映射或 SQL 预检", "wind_mapping": "字段映射",
    "generate_python": "Python 生成", "static": "静态校验", "execution": "小样本执行",
    "value": "数值评价", "code": "语义评价", "review_format": "审核回复格式",
    "review_service": "审核服务", "sample_worker": "试运行进程", "sample_source": "样本取数",
    "missing_data": "样本缺输入", "discover": "逻辑发现", "review": "逻辑审核", "quantify": "量化",
}


def stamp():
    """返回精确到秒的本地日期和时间字符串。"""
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


_active_section = ContextVar("report_section", default=None)


def finish_section():
    """结束当前日志段，按计时设置输出该段耗时。"""
    active = _active_section.get()
    if active:
        title, start = active
        _active_section.set(None)
        if title == "二、Wind 选表与字段映射":
            print(f"[阶段耗时] {perf_counter() - start:.2f} 秒\n{RULE}", flush=True)
            return
        print(f"\n  [阶段耗时] {title}  {perf_counter() - start:.2f} 秒", flush=True)


def section(title, *, timed=True):
    """结束上一段日志并打印新标题，按需启动本段计时。"""
    finish_section()
    if timed:
        _active_section.set((title, perf_counter()))
    print(f"\n{title}\n{RULE}", flush=True)


def event(message):
    """在进度消息前附上当前时分秒并立即输出。"""
    print(f"[{stamp()[11:]}] {message}", flush=True)


def brief(message):
    """提取错误信息的主要内容，清除堆栈和多余空白并限制摘要长度。"""
    text = str(message)
    try:
        data = json.loads(text.removeprefix("ValueError: "))
    except (ValueError, TypeError):
        data = None
    if isinstance(data, dict):
        step = STAGES.get(data.get("stage"))
        text = (step + "  " if step else "") + str(data.get("error", data.get("message", "详见 factor.json")))
    text = re.sub(r"(?is)(?:Traceback \(most recent call last\):.*\n|\s*\x60\x60\x60.*)", "", text)
    text = " ".join(text.split())
    return text[:500] + ("…" if len(text) > 500 else "")


def issue_line(item):
    """将因子名称、失败阶段和错误摘要合并为一行日志。"""
    stage = item.get("stage", "")
    return f"{item.get('name', '')}  {STAGES.get(stage, stage)}  {brief(item.get('error', ''))}".strip()


def cache_event(message):
    """将 Wind 缓存操作与表名整理为简短的进度日志。"""
    label, _, table = message.partition("：")
    print(f"    [{label.replace('复用 Wind 缓存', '缓存')}] {table}" if table else message)


def token_text(usage):
    """汇总各模型的输入、输出和总 Token 用量，生成日志文本。"""
    if not usage:
        return "网关未上报"
    def count(key):
        """汇总指定用量字段，在仅部分请求上报该字段时添加提示。"""
        n = sum(row.get(key + "_reported", 0) for row in usage.values())
        if not n:
            return "未上报"
        total = sum(row.get(key, 0) for row in usage.values())
        partial = n < sum(row.get("responses", 0) for row in usage.values())
        return f"{total:,}" + ("（部分）" if partial else "")
    return f"输入 {count('input')}  输出 {count('output')}  合计 {count('total')}"


def summary(result, *, started, completed=None, failures=(), warnings=(), reused=0, reason=""):
    """输出单篇研报的运行汇总，包括处理结果、告警、失败原因和耗时。"""
    section("五、研报运行汇总", timed=False)
    stats = result.get("log_stats", {})
    cards = result.get("factors", [])
    errors = result.get("errors", [])
    skipped = result.get("skipped_factors", [])
    print(f"  因子挖掘    候选 {stats.get('discovered', '未记录')}  审核通过 {stats.get('reviewed', '未记录')}"
          f"  量化 {result.get('candidate_count', 0)}")
    print(f"  代码生成    保存 {len(cards)}  跳过 {len(skipped)}  失败 {len(errors)}")
    if completed is None:
        print("  因子计算    " + (reason or "未执行"))
    else:
        print(f"  因子计算    成功 {completed}  复用 {reused}  失败 {len(failures)}")
    print("  Token用量   " + stats.get("tokens", "未记录"))
    # started 为 time() 时间戳；从生成开始计，纯计算续跑时从计算开始计。
    print(f"  总耗时      {time() - started:.2f} 秒\n{RULE}", flush=True)
