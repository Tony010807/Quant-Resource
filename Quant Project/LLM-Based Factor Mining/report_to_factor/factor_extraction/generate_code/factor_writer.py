"""Write the generated Python, SQL, and metadata files for a report."""

import json
from pathlib import Path
from tempfile import TemporaryDirectory

from .python.python_validator import validate_result


def save_report_result(result, folder, *, metadata_folder=None, announce=True):
    """Save the validated Python and SQL pairs and their report metadata."""
    for item in result["factors"]:
        item["source_report"] = result.get("source_report", "")
        item["code_file"] = item["name"] + ".py"
    folder = Path(folder)
    metadata_folder = folder if metadata_folder is None else Path(metadata_folder)
    validate_result(result, require_wind=True)
    destinations = {folder, metadata_folder}
    for destination in destinations:
        if destination.exists() and (not destination.is_dir() or any(destination.iterdir())):
            raise ValueError("结果目录已有文件，请指定新的 --out，避免覆盖。")
    for destination in destinations:
        destination.mkdir(parents=True, exist_ok=True)
    for item in result["factors"]:
        item["sql_file"] = item.get("code_file", item["name"] + ".py").removesuffix(".py") + ".sql"
    (metadata_folder / "factor.json").write_text(
        json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    lines = [
        "# 因子提取结果",
        "",
        result.get("note", ""),
        "",
        "代码已通过生成校验，实际计算和回测在后续阶段执行。",
        "",
    ]
    lines += [
        "来源研报：" + result.get("source_report", "未指定"),
        "状态：" + result.get("status", "unknown"),
        "",
    ]
    for error in result.get("errors", []):
        lines += ["未完成阶段：" + error["stage"] + "；" + error["error"]]
    for factor in result.get("skipped_factors", []):
        lines += ["跳过因子：" + factor["name"] + "；" + factor["error"]]
    if result.get("coverage"):
        lines += ["", "覆盖检查："] + [str(item) for item in result["coverage"]]
    if not result["factors"]:
        lines += ["本次没有成功提取到此研报的因子。", ""]
    for item in result["factors"]:
        filename = item.get("code_file", item["name"] + ".py")
        if "/" in filename or "\\" in filename or filename in {".", ".."}:
            raise ValueError("代码文件名不合法。")
        header = "# " + item["type"] + "；使用配套 Wind SQL 的输出。\n"
        header += "".join(
            "# 假设/待确认：" + str(s).replace("\n", " ") + "\n"
            for s in item["assumptions"]
        )
        (folder / filename).write_text(
            header + "\n" + item["code"].strip() + "\n", encoding="utf-8"
        )
        wind_query = item["wind_query"]
        sql_file = item["sql_file"]
        (folder / sql_file).write_text(wind_query["sql"] + "\n", encoding="utf-8")
        lines += ["", "## Wind 取数：" + item["name"], "- SQL：" + sql_file]
        lines += [
            "- " + entry["table"] + "：" + "、".join(entry["columns"])
            for entry in wind_query["mapping"]
        ]
        lines += [
            "## " + item["name"],
            "来源研报：" + item.get("source_report", "未指定"),
            "类型：" + item["type"],
            item["logic"],
            "公式：`" + item["formula"] + "`",
            "",
            "公式输入变量：",
        ]
        lines += ["- " + k + "：" + str(v) for k, v in item["inputs"].items()]
        if item.get("operators"):
            lines += ["", "算子定义："] + [
                "- " + name + "：" + detail
                for name, detail in item["operators"].items()
            ]
        if item.get("period"):
            lines += [
                "",
                "研究对象：" + item["entity"],
                "期间：" + item["period"],
                "比较口径：" + item["comparison"],
                "定义指纹：" + item["definition_sha256"],
            ]
        if item.get("successful_plan"):
            lines += ["", f"通过方案 {item['successful_plan']}"]
            for review in item.get("candidate_reviews", []):
                general = review.get("generalization")
                if general:
                    lines += ["- " + general["generalized_logic"]]
                    lines += ["- 保留条件：" + value for value in general["retained_constraints"]]
                    lines += ["- 解除限制：" + value for value in general["removed_constraints"]]
            lines += ["- 调整：" + row["adjustment"] for row in item["plan_history"] if row.get("adjustment")]
        lines += ["", "原文依据："] + [
            f'- Markdown 原文第 {e["line_start"]} 行到第 {e["line_end"]} 行：{e["quote"]}'
            for e in item["evidence"]
        ]
        lines += (
            ["", "补充假设/待确认："]
            + ["- " + str(s) for s in item["assumptions"]]
            + ["", "代码：" + filename, ""]
        )
    (metadata_folder / "factor_notes.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    if announce:
        print(f'已保存 {len(result["factors"])} 个因子：{folder}')


def publish_report(result, folder, metadata_folder, previous):
    """Commit the report metadata after publishing the corresponding code files."""
    retained_files = set()
    if previous:
        factors = {factor["name"]: factor for factor in result["factors"]}
        for factor in previous["factors"]:
            if factor.get("sql_file"):
                factors[factor["name"]] = factor
                retained_files.add(factor["code_file"])
                retained_files.add(factor["sql_file"])
        result["factors"] = list(factors.values())
        # 仅靠保留旧因子不能把本轮空结果提升为成功。
        if result["status"] in {"failed", "empty"} and factors:
            result["status"] = "partial"

    metadata_folder.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(prefix=".generating-", dir=metadata_folder.parent) as temporary:
        staged = Path(temporary)
        staged_code, staged_md = staged / "code", staged / "metadata"
        save_report_result(result, staged_code, metadata_folder=staged_md, announce=False)
        published_files = [path for path in staged_code.iterdir() if path.name not in retained_files]
        if published_files:
            folder.mkdir(parents=True, exist_ok=True)
            for path in published_files:
                path.replace(folder / path.name)
        (staged_md / "factor_notes.md").replace(metadata_folder / "factor_notes.md")
        (staged_md / "factor.json").replace(metadata_folder / "factor.json")
    print(f'\n已保存 {len(result["factors"])} 个因子', flush=True)
