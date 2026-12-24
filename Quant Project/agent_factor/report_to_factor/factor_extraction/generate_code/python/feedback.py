"""只有实现错误消耗 Python 重写次数。字段缺口和审核服务问题单独报告。"""
import json


class ReviewBlocked(RuntimeError):
    def __init__(self, stage, message):
        """保存阻止评审通过的阶段和具体原因。"""
        self.stage = stage
        super().__init__(message)


def retry(stage, error, **details):
    """将失败阶段、错误摘要及附加信息打包为 JSON 异常，供下一次生成重试使用。"""
    feedback = {"stage": stage, "error": str(error)[:1500], **details}
    # ask_checked 捕获 ValueError 并传入 previous_result、validation_error。
    raise ValueError(json.dumps(feedback, ensure_ascii=False))


def decide(report):
    """根据评审结果决定阻止字段映射、退回代码重试或通过审核。"""
    evaluation = report["review"]
    if evaluation["mapping"]:
        raise ReviewBlocked("wind_mapping", "；".join(evaluation["mapping"]))
    if evaluation["errors"]:
        retry("code", "；".join(evaluation["errors"]), evaluation=report)
    return "PASS"
