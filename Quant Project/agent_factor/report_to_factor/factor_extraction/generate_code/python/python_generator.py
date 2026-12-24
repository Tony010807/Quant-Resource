"""单因子 Python 生成。每次重写后重新进行静态校验和语义审核。"""
import json

from report_to_factor.factor_extraction.factor_reproducer.pipeline import redact_error
from report_to_factor.factor_extraction.model_requests.prompt_loader_and_checked_request import MAX_LLM_ATTEMPTS, ask_checked, record_call
from initiate.report_log import STAGES
from .factor_code_evaluator import review_code
from .feedback import decide, retry
from .python_validator import static_check

ATTEMPTS = MAX_LLM_ATTEMPTS


def rejection_record(exc, attempt):
    """把一次退回整理成可写入 factor.json 的记录，保留完整意见。"""
    try:
        detail = json.loads(str(exc))
    except ValueError:
        detail = None
    if isinstance(detail, dict):
        stage, error = detail.get("stage", "generate_python"), str(detail.get("error", ""))
    else:
        stage, error = "generate_python", redact_error(exc)
    return {"attempt": attempt, "stage": stage, "step": STAGES.get(stage, stage), "error": error}


def generate_python(service, definition, payload, wind_query, *, task):
    """根据 Wind 原始表映射生成因子实现，校验并评审代码，失败时按反馈重试。"""
    request = {**payload, "raw_input_tables": wind_query["mapping"]}
    attempts = 0
    rejections = []

    def parse_python(response):
        """解析单次模型响应，校验因子代码并通过评审后返回因子卡片。"""
        nonlocal attempts
        attempts += 1
        card = {**definition, "type": "逻辑构造", "code": response.get("code"), "wind_query": wind_query}
        print(f"\n  Python 生成  [第 {attempts}/{ATTEMPTS} 次]", flush=True)
        try:
            warnings = static_check(card)
            print("    [通过] AST 静态校验")
            if not warnings:
                print("    [通过] Ruff 与性能检查")
        except (SyntaxError, TypeError, KeyError, ValueError, AttributeError) as exc:
            retry("static", exc)

        report = {"static_warnings": warnings, "attempts": attempts}
        record_call("Semantic_Review")
        report["review"] = review_code(task, request, card["code"], report)
        report["decision"] = decide(report)
        print("    [通过] RD-Agent 语义审核")
        report["rejections"] = rejections
        card["python_validation"] = report
        return card

    def on_retry(exc, attempt):
        """记录本次代码被退回的原因，并打印下一次生成的尝试序号。"""
        # 完整意见写入 factor.json，日志只留一行。
        record = rejection_record(exc, attempt)
        rejections.append(record)
        print(f"    [退回] {record['step']}，准备第 {attempt + 1}/{ATTEMPTS} 次尝试", flush=True)

    try:
        return ask_checked(service, "generate_code", request, parse_python,
                           attempts=ATTEMPTS, on_retry=on_retry)
    except Exception as exc:
        exc.rejections = rejections
        raise
