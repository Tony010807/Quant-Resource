"""Validate factor result structure and generated Python code."""

import ast
import re
import sys

from ..sql.sql_validator import validate_raw_plan


def validate_result(result, *, require_wind=False):
    """校验模型返回的因子列表、必填字段、名称和实现，按需检查 Wind 相关要求。"""
    if not isinstance(result, dict) or not isinstance(result.get("factors"), list):
        raise ValueError("模型返回格式错误，应包含factors列表。")
    names = set()
    for item in result["factors"]:
        required = {
            "name",
            "type",
            "logic",
            "formula",
            "inputs",
            "evidence",
            "assumptions",
            "code",
        }
        if not isinstance(item, dict) or required - set(item):
            raise ValueError("因子缺少说明、公式、证据或代码。")
        if not re.fullmatch(r"[A-Za-z][A-Za-z0-9_]{0,79}", item["name"]):
            raise ValueError("因子名必须为英文标识符。")
        identity = (item.get("source_report"), item["name"])
        if identity in names:
            raise ValueError("同一研报内因子名重复。")
        names.add(identity)
        if item["type"] != "逻辑构造":
            raise ValueError("当前版本只允许投资逻辑构造的因子。")
        if not isinstance(item["inputs"], dict) or not item["inputs"]:
            raise ValueError("缺少输入列说明。")
        if not isinstance(item["assumptions"], list):
            raise ValueError("假设必须为列表。")
        if item["type"] == "逻辑构造" and not item["assumptions"]:
            raise ValueError("逻辑构造必须说明补充假设。")
        if not isinstance(item["evidence"], list) or not item["evidence"]:
            raise ValueError("缺少原文依据。")
        for e in item["evidence"]:
            if (
                not isinstance(e, dict)
                or type(e.get("line_start")) is not int
                or type(e.get("line_end")) is not int
                or not 1 <= e["line_start"] <= e["line_end"]
                or not e.get("quote")
            ):
                raise ValueError("原文依据格式错误。")
        if require_wind and "wind_query" not in item:
            raise ValueError("因子缺少 Wind 取数方案：" + item["name"])
        raw_tables = None
        if "wind_query" in item:
            plan = item["wind_query"]
            validate_raw_plan(plan)
            raw_tables = {
                entry["table"]: set(entry["columns"]) for entry in plan["mapping"]
            }
        tree = ast.parse(item["code"])
        function = "compute_" + item["name"]
        entry = next(
            (node for node in tree.body if isinstance(node, ast.FunctionDef) and node.name == function),
            None,
        )
        if entry is None:
            raise ValueError("代码缺少函数 " + function)
        if raw_tables is not None:
            validate_raw_input_contract(entry, raw_tables)
        allowed_columns = (
            set(raw_tables) if raw_tables is not None else {"date", "instrument", *item["inputs"]}
        )
        allowed_imports = {"pandas", *sys.stdlib_module_names}
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                modules = [alias.name.split(".")[0] for alias in node.names]
            elif isinstance(node, ast.ImportFrom):
                modules = [(node.module or "").split(".")[0]]
            else:
                modules = []
            if any(module not in allowed_imports for module in modules):
                raise ValueError(
                    "Only pandas and the Python standard library are allowed"
                )
            # 只检查原始 df 访问和显式必需列清单，工作表的中间列不受限制。
            if (
                isinstance(node, ast.Subscript)
                and isinstance(node.value, ast.Name)
                and node.value.id == "df"
            ):
                if isinstance(node.slice, ast.Constant) and isinstance(
                    node.slice.value, str
                ):
                    if node.slice.value not in allowed_columns:
                        raise ValueError("Undeclared input column: " + node.slice.value)
            if raw_tables is None and isinstance(node, ast.Assign) and any(
                isinstance(target, ast.Name) and target.id == "required_columns"
                for target in node.targets
            ):
                if isinstance(node.value, (ast.List, ast.Tuple, ast.Set)):
                    required_columns = {
                        entry.value
                        for entry in node.value.elts
                        if isinstance(entry, ast.Constant)
                        and isinstance(entry.value, str)
                    }
                    undeclared = required_columns - allowed_columns
                    if undeclared:
                        raise ValueError(
                            "Undeclared required columns: "
                            + ", ".join(sorted(undeclared))
                        )
        if "rank" not in item["formula"].lower() and "排名" not in item["formula"]:
            if any(
                isinstance(n, ast.Call)
                and isinstance(n.func, ast.Attribute)
                and n.func.attr == "rank"
                for n in ast.walk(tree)
            ):
                raise ValueError("代码额外加入未在公式中定义的排名：" + item["name"])
        if raw_tables is None:
            has_variable_division = any(
                isinstance(n, ast.BinOp)
                and isinstance(n.op, ast.Div)
                and not isinstance(n.right, ast.Constant)
                for n in ast.walk(tree)
            )
            has_zero_guard = any(
                isinstance(n, ast.Call)
                and isinstance(n.func, ast.Attribute)
                and n.func.attr in {"where", "mask", "replace"}
                for n in ast.walk(tree)
            )
            if has_variable_division and not has_zero_guard:
                raise ValueError(
                    "含除法的代码必须显式处理零分母并将无穷值保留为NaN：" + item["name"]
                )
        if any(
            isinstance(n, ast.Call)
            and isinstance(n.func, ast.Name)
            and n.func.id in {"eval", "exec", "open", "__import__"}
            for n in ast.walk(tree)
        ):
            raise ValueError("草稿含不必要的动态执行或文件操作，请检查。")
    return result


def _argument(call, name, position):
    """按位置或关键字从函数调用语法节点中提取参数，未提供时返回 None。"""
    if position < len(call.args):
        return call.args[position]
    return next((kw.value for kw in call.keywords if kw.arg == name), None)


def _first(value):
    """提取列表或元组语法节点的首项，其他表达式按原样返回。"""
    if isinstance(value, (ast.List, ast.Tuple)):
        return value.elts[0] if value.elts else None
    return value


def _ascending_key(expr, known):
    """仅跟踪直接排序、简单赋值及不改变行顺序的操作。"""
    if isinstance(expr, ast.Name):
        return known.get(expr.id)
    if isinstance(expr, ast.Subscript) and isinstance(expr.slice, ast.List):
        return _ascending_key(expr.value, known)
    if not isinstance(expr, ast.Call) or not isinstance(expr.func, ast.Attribute):
        return None
    if expr.func.attr in {"reset_index", "copy", "dropna", "drop_duplicates"}:
        return _ascending_key(expr.func.value, known)
    if expr.func.attr != "sort_values":
        return None
    ascending = _first(_argument(expr, "ascending", 2))
    if ascending is not None and not (isinstance(ascending, ast.Constant) and ascending.value is True):
        return None
    return _first(_argument(expr, "by", 0))


def validate_merge_asof_order(tree):
    """新生成代码必须显式按两侧匹配键排序，无法确认时提示模型改写。"""
    aliases = {"merge_asof"}
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom) and node.module == "pandas":
            aliases.update(a.asname or a.name for a in node.names if a.name == "merge_asof")

    def check(node, known):
        """递归跟踪排序和赋值，检查 merge_asof 两侧是否都按各自的时间键全局升序排列。"""
        if isinstance(node, ast.Call):
            name = getattr(node.func, "attr", getattr(node.func, "id", None))
            if name in aliases:
                on = _argument(node, "on", 2)
                for i, (side, label) in enumerate((("left", "左"), ("right", "右"))):
                    key = _argument(node, side + "_on", 3 + i) or on
                    actual = _ascending_key(_argument(node, side, i), known)
                    if key is None or actual is None or ast.dump(key) != ast.dump(actual):
                        column = ast.unparse(key) if key else "时间列"
                        raise ValueError(
                            f"第 {node.lineno} 行 merge_asof {label}表需要按 {column} 全局升序。"
                            f"请在参数中显式使用 .sort_values({column}, kind='stable')，"
                            "证券、报告期等分组列不能排在时间键之前。"
                        )
        # 分支之间不共享赋值，嵌套函数独立检查。
        for _, field in ast.iter_fields(node):
            if isinstance(field, list):
                local = {} if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) else known.copy()
                for child in field:
                    if isinstance(child, ast.AST):
                        check(child, local)
            elif isinstance(field, ast.AST):
                check(field, known)
        if isinstance(node, (ast.Assign, ast.AnnAssign)):
            targets = node.targets if isinstance(node, ast.Assign) else [node.target]
            for target in targets:
                if isinstance(target, ast.Name):
                    known[target.id] = _ascending_key(node.value, known)
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute):
            owner = node.func.value
            if isinstance(owner, ast.Name) and any(
                kw.arg == "inplace" and isinstance(kw.value, ast.Constant) and kw.value.value is True
                for kw in node.keywords
            ):
                known[owner.id] = _ascending_key(node, known)

    check(tree, {})


# 带 axis 参数已弃用的方法；按列分组请先转置。
AXIS_DEPRECATED = {"groupby", "rolling", "expanding", "ewm", "resample"}
# 时间序列频率别名的旧写法（Period 相关调用仍使用旧别名，不检查）。
OLD_FREQUENCIES = {
    "M": "ME", "BM": "BME", "SM": "SME", "Q": "QE", "BQ": "BQE",
    "Y": "YE", "BY": "BYE", "A": "YE", "BA": "BYE",
    "H": "h", "BH": "bh", "T": "min", "S": "s", "L": "ms", "U": "us", "N": "ns",
}
PERIOD_CALLS = {"to_period", "Period", "period_range", "PeriodIndex", "asfreq"}


def find_deprecated_pandas(tree):
    """列出代码中会触发 pandas FutureWarning 的常见写法，附行号和改法。"""
    issues = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        func = node.func
        name = func.attr if isinstance(func, ast.Attribute) else func.id if isinstance(func, ast.Name) else None
        keywords = {keyword.arg: keyword.value for keyword in node.keywords if keyword.arg}
        where = f"第 {node.lineno} 行"
        if name in AXIS_DEPRECATED and "axis" in keywords:
            issues.append(f"{where} {name}(axis=...) 改为先 .T 转置再 {name}，不传 axis")
        if name in {"fillna", "replace"} and "method" in keywords:
            issues.append(f"{where} {name}(method=...) 改为 ffill() 或 bfill()")
        if name == "applymap":
            issues.append(f"{where} applymap 改为 map")
        if name in PERIOD_CALLS:
            continue
        frequencies = [keywords.get("freq"), keywords.get("rule")]
        if name == "resample" and node.args:
            frequencies.append(node.args[0])
        for value in frequencies:
            if isinstance(value, ast.Constant) and isinstance(value.value, str):
                match = re.fullmatch(r"(\d*)([A-Za-z]+)", value.value)
                if match and match.group(2) in OLD_FREQUENCIES:
                    new = match.group(1) + OLD_FREQUENCIES[match.group(2)]
                    issues.append(f'{where} 频率 "{value.value}" 改为 "{new}"')
    return sorted(issues, key=lambda issue: int(re.search(r"\d+", issue).group()))


def validate_raw_input_contract(entry, raw_tables):
    """Validate the declared input tables and direct references to physical fields."""
    args = entry.args
    if (
        [arg.arg for arg in (*args.posonlyargs, *args.args)] != ["df"]
        or args.vararg or args.kwarg or args.kwonlyargs
    ):
        raise ValueError("原始取数版因子入口必须只接收 df。")
    declarations = [
        node.value for node in entry.body
        if isinstance(node, ast.Assign) and any(
            isinstance(target, ast.Name) and target.id == "required_columns"
            for target in node.targets
        )
    ]
    if len(declarations) != 1 or not isinstance(declarations[0], ast.Dict):
        raise ValueError("原始取数版必须在因子函数中声明一个字面量 required_columns 字典。")
    declaration = declarations[0]
    try:
        columns_by_table = ast.literal_eval(declaration)
    except (TypeError, ValueError) as exc:
        raise ValueError("required_columns 必须列出原始表名和字段名。") from exc
    if len(declaration.keys) != len(raw_tables) or columns_by_table.keys() != raw_tables.keys():
        raise ValueError("required_columns 的表名必须与 Wind 原始取数方案一致。")
    for table, columns in columns_by_table.items():
        if (
            not isinstance(columns, list)
            or any(not isinstance(column, str) for column in columns)
            or len(columns) != len(raw_tables[table])
            or set(columns) != raw_tables[table]
        ):
            raise ValueError(f"required_columns 的字段必须与 Wind 原始取数方案一致：{table}。")
    for node in ast.walk(entry):
        if not isinstance(node, ast.Subscript) or not isinstance(node.value, ast.Subscript):
            continue
        source = node.value
        if (
            isinstance(source.value, ast.Name) and source.value.id == "df"
            and isinstance(source.slice, ast.Constant) and isinstance(source.slice.value, str)
            and isinstance(node.slice, ast.Constant) and isinstance(node.slice.value, str)
            and node.slice.value not in raw_tables.get(source.slice.value, ())
        ):
            raise ValueError(f"未声明的 Wind 原始字段：{source.slice.value}.{node.slice.value}。")


def static_check(card):
    """规则错误阻止执行，性能与风格提示交给语义评价器。"""
    import json
    import shutil
    import subprocess
    from pathlib import Path

    validate_result({"factors": [card]}, require_wind=True)
    code = card["code"]
    tree = ast.parse(code)
    compile(tree, "factor.py", "exec")
    validate_merge_asof_order(tree)
    deprecated = find_deprecated_pandas(tree)
    if deprecated:
        raise ValueError("请替换 pandas 弃用写法：" + "；".join(deprecated))

    binary = "ruff.exe" if sys.platform == "win32" else "ruff"
    bundled = Path(sys.executable).with_name(binary)
    tool = str(bundled) if bundled.is_file() else shutil.which(binary)
    if not tool:
        raise RuntimeError("找不到 Ruff，请使用随包 Windows Python 或安装 requirements.txt 所列版本")
    proc = subprocess.run(
        [tool, "check", "--isolated", "--no-cache", "--target-version", "py310",
         "--select", "F,B,PERF,PD,C4", "--output-format", "json", "-"],
        input=code, text=True, encoding="utf-8", capture_output=True, timeout=15,
    )
    if proc.returncode not in (0, 1):
        raise RuntimeError("Ruff 执行失败：" + proc.stderr[:300])
    warnings, errors = [], []
    for issue in json.loads(proc.stdout):
        rule = issue["code"]
        target = errors if rule in {"F821", "F822", "F823", "F811", "F706", "F702"} else warnings
        target.append(f"L{issue['location']['row']} {rule} {issue['message']}")
    if errors:
        raise ValueError("Ruff：" + "；".join(errors[:10]))
    for node in ast.walk(tree):
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute):
            method = node.func.attr
            if method == "iterrows" or (method == "apply" and any(
                k.arg == "axis" and isinstance(k.value, ast.Constant) and k.value.value in (1, "columns")
                for k in node.keywords
            )):
                warnings.append(f"L{node.lineno} {method}：评估是否可向量化")
    return warnings[:20]
