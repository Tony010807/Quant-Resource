"""Generate a factor's Wind SQL, then generate and validate its Python code.

The report runner gathers the validated factors before saving their paired files.
"""

from .factor_writer import save_report_result as save_report_result
from .python.feedback import ReviewBlocked
from .python.python_generator import generate_python


class GenerationStageError(RuntimeError):
    def __init__(self, stage):
        """记录生成流程出错的阶段，供上层定位失败原因。"""
        super().__init__(stage)
        self.stage = stage


def run_stage(stage, action, *args, **kwargs):
    """执行指定的生成步骤，将异常包装为包含失败阶段的错误并保留原始异常。"""
    try:
        return action(*args, **kwargs)
    except ReviewBlocked as exc:
        raise GenerationStageError(exc.stage) from exc
    except Exception as exc:
        raise GenerationStageError(stage) from exc


def factor_payload(definition, task=None):
    """将因子定义和实验任务整理为生成代码所需的输入。"""
    return {
        "factor_name": definition["name"],
        "investment_hypothesis": definition["logic"],
        "entity": definition["entity"],
        "formula": task.factor_formulation if task is not None else definition["formula"],
        "operators": definition["operators"],
        "input_columns": definition["inputs"],
        "daily_update_variables": definition["daily_update_variables"],
        "daily_change_mechanism": definition["daily_change_mechanism"],
        "low_frequency_dependency": definition["low_frequency_dependency"],
        "period": definition["period"],
        "comparison": definition["comparison"],
        "assumptions": definition["assumptions"],
        "candidate_reviews": definition.get("candidate_reviews", []),
    }



def generate_factor_code(service, definition, task, payload, wind_query):
    """根据因子定义和 Wind 取数方案执行 Python 代码生成阶段。"""
    return run_stage(
        "generate_python", generate_python,
        service, definition, payload, wind_query, task=task,
    )
