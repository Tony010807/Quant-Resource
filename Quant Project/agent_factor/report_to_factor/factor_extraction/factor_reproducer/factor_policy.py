# 本文件函数用途（包括类方法和内部函数）：
# validate_formula：校验公式的数值表达式、原始字段、算子说明和固定窗口。
# definition_digest：为因子的逻辑、公式、输入字段和口径计算一致性指纹。
# validate_definitions：检查因子定义结构、名称、原始输入、假设和证据字段。

"""通用因子定义与公式校验，由 pipeline.py 调用。"""

import ast
import hashlib
import json
import re


DEFINITION_FIELDS = (
    "name",
    "entity",
    "family",
    "logic",
    "formula",
    "operators",
    "inputs",
    "daily_update_variables",
    "daily_change_mechanism",
    "low_frequency_dependency",
    "period",
    "comparison",
    "expected_direction",
    "assumptions",
)


# 通用数值算子词汇，不包含行业、产品或因子模板；这里只校验，不计算或生成代码。
def validate_formula(definition):
    """拒绝占位表达式、隐藏数据字段、动态模型调用；不求值或编译因子实现。"""
    expression = ast.parse(definition["formula"], mode="eval")
    operators = definition.get("operators")
    if not isinstance(operators, dict):
        raise ValueError("operators must describe all numerical operators")
    fields = set(definition["inputs"])
    referenced_fields = set()
    used_operators = set()
    call_targets = {node.func for node in ast.walk(expression) if isinstance(node, ast.Call)}
    allowed_nodes = (
        ast.Expression,
        ast.BinOp,
        ast.UnaryOp,
        ast.Call,
        ast.Name,
        ast.Load,
        ast.Constant,
        ast.Add,
        ast.Sub,
        ast.Mult,
        ast.Div,
        ast.Pow,
        ast.USub,
        ast.UAdd,
        ast.Compare,
        ast.Lt,
        ast.LtE,
        ast.Gt,
        ast.GtE,
        ast.Eq,
        ast.NotEq,
    )
    for node in ast.walk(expression):
        if not isinstance(node, allowed_nodes):
            raise ValueError(
                "Formula must be a closed numerical expression using declared fields and operators"
            )
        if isinstance(node, ast.Call):
            if not isinstance(node.func, ast.Name) or node.func.id in fields:
                raise ValueError("Numerical operators must be named functions distinct from input fields")
            operator = node.func.id.upper()
            if operator == "ABS" and len(node.args) != 1:
                raise ValueError("ABS must have exactly one argument")
            used_operators.add(operator)
        if isinstance(node, ast.Name) and node not in call_targets:
            if node.id not in fields:
                raise ValueError("Undeclared formula field: " + node.id)
            referenced_fields.add(node.id)
        if isinstance(node, ast.Constant) and (
            isinstance(node.value, bool) or not isinstance(node.value, (int, float))
        ):
            raise ValueError("Formula constants must be numerical")
    if fields != referenced_fields:
        raise ValueError(
            "All raw inputs must appear in the formula; missing references: "
            + ", ".join(sorted(fields - referenced_fields))
        )
    # 兼容算子名大小写和说明中多列的未使用算子；不改变表达式。
    canonical = {
        name.split("(", 1)[0].strip().upper(): detail
        for name, detail in operators.items()
    }
    if "ABS" in used_operators:
        canonical.setdefault("ABS", "ABS(x) 逐元素取 x 的绝对值，保留缺失值。")
    missing = used_operators - set(canonical)
    if missing:
        raise ValueError("Missing operator definitions: " + ", ".join(sorted(missing)))
    for name in used_operators:
        if not isinstance(canonical[name], str) or not canonical[name].strip():
            raise ValueError("Operator definition must be nonempty text: " + name)
    definition["operators"] = {name: canonical[name] for name in sorted(used_operators)}


def definition_digest(definition):
    """只比较逻辑、公式、口径，不把代码排版或解释措辞混入指纹。"""
    content = {key: definition[key] for key in DEFINITION_FIELDS}
    return hashlib.sha256(
        json.dumps(content, ensure_ascii=False, sort_keys=True).encode()
    ).hexdigest()


REVIEW_FLAGS = ("is_investment_logic", "has_daily_signal", "is_cross_sectional")


def review_status(decision):
    """三项独立判定，按投资逻辑、频率、截面资格顺序记录首个未通过项。"""
    if any(type(decision.get(key)) is not bool for key in REVIEW_FLAGS):
        raise ValueError("Review requires boolean fields: " + ", ".join(REVIEW_FLAGS))
    if not decision["is_investment_logic"]:
        return "rejected"
    if not decision["has_daily_signal"]:
        return "rejected_frequency"
    if not decision["is_cross_sectional"]:
        return "rejected_cross_sectional"
    return "accepted"


def validate_definitions(definitions):
    """校验量化契约结构；这不是经济有效性或数学正确性的证明。"""
    if not isinstance(definitions, list):
        raise ValueError("factors must be an array")
    names = set()
    for item in definitions:
        if not isinstance(item, dict) or set(DEFINITION_FIELDS) - set(item):
            raise ValueError("Incomplete factor definition")
        name = item["name"]
        if not isinstance(name, str) or not re.fullmatch(
            r"[A-Za-z][A-Za-z0-9_]{0,79}", name
        ):
            raise ValueError(
                "Factor name must be an English Python identifier of at most 80 characters"
            )
        if name in names:
            raise ValueError("Duplicate factor name: " + name)
        names.add(name)
        for key in ("entity", "family", "logic", "formula", "period", "comparison", "daily_change_mechanism"):
            if not isinstance(item[key], str) or not item[key].strip():
                raise ValueError("Missing text field: " + key)
        if type(item["expected_direction"]) is not int or item[
            "expected_direction"
        ] not in {-1, 0, 1}:
            raise ValueError("expected_direction must be -1, 0 or 1")
        inputs = item["inputs"]
        if not isinstance(inputs, dict) or not inputs:
            raise ValueError("Missing raw data input definitions")
        daily = item["daily_update_variables"]
        if not isinstance(daily, list) or not daily or any(
            not isinstance(key, str) or key not in inputs for key in daily
        ):
            raise ValueError("daily_update_variables must name raw inputs used in the formula")
        if type(item["low_frequency_dependency"]) is not bool:
            raise ValueError("low_frequency_dependency must be boolean")
        forbidden_inputs = {
            "FACTOR_VALUE",
            "FACTOR_VALUES",
            "FACTOR_EXPR",
            "FACTOR_EXPRESSION",
            "EVAL_FEEDBACK",
            "PROMPT",
            "MODEL_OUTPUT",
        }
        if any(column.upper() in forbidden_inputs for column in inputs):
            raise ValueError(
                "Precomputed factor values, expressions, prompts and model feedback are not raw observations"
            )
        for column, description in inputs.items():
            if (
                not re.fullmatch(r"[A-Za-z][A-Za-z0-9_]*", column)
                or not isinstance(description, str)
                or not description.strip()
            ):
                raise ValueError(
                    "Input columns need English identifiers and nonempty descriptions"
                )
        if (
            not isinstance(item["assumptions"], list)
            or not item["assumptions"]
            or any(not isinstance(value, str) for value in item["assumptions"])
        ):
            raise ValueError(
                "Research conventions and data availability assumptions are required"
            )
        if not isinstance(item.get("evidence"), list) or not item["evidence"]:
            raise ValueError("Missing evidence")
    return definitions


def validate_generalization(value):
    """通过审核的候选须交代可迁移范围、必要条件与两个信号来源。"""
    if not isinstance(value, dict):
        raise ValueError("缺少 generalization")
    for key in ("core_mechanism", "generalized_logic", "daily_driver", "cross_section"):
        if not isinstance(value.get(key), str) or not value[key].strip():
            raise ValueError("缺少泛化依据：" + key)
    for key in ("removed_constraints", "retained_constraints", "proxies"):
        if not isinstance(value.get(key), list) or any(
            not isinstance(entry, str) or not entry.strip() for entry in value[key]
        ):
            raise ValueError("泛化条件须为字符串数组：" + key)
    return value


def same_design(left, right):
    """输入口径不变时，忽略公式排版和常量变动，防止仅调整窗口重复提交。"""
    if left.get("inputs") != right["inputs"]:
        return False

    def shape(formula):
        tree = ast.parse(formula, mode="eval")
        for node in ast.walk(tree):
            if isinstance(node, ast.Constant):
                node.value = 0
        return ast.dump(tree)

    return shape(left["formula"]) == shape(right["formula"])
