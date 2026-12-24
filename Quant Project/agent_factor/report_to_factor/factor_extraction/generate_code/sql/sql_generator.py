"""Prepare model requests to select Wind tables and generate Oracle SQL."""

from collections import defaultdict
from textwrap import fill

from initiate import report_log as logfmt
from report_to_factor.factor_extraction.factor_reproducer.pipeline import redact_error

from report_to_factor.factor_extraction.model_requests.prompt_loader_and_checked_request import (
    MAX_QUANTIFICATION_PLANS,
    ask_checked,
)

from .sql_validator import WindFieldsUnmapped, build_raw_plan
from ..wind_index.wind_dictionary import candidate_names, get_dictionary, table_index


def candidate_catalog(payloads):
    """同一批次的每张候选表只展开一次，不发送其他表的字段。"""
    dictionary = get_dictionary()
    tables = dict.fromkeys(
        table for item in payloads for table in candidate_names(item["candidate_tables"])
    )
    catalog = {
        table: {
            "description": dictionary.table_descriptions[table],
            "columns": {
                field["field"]: f"{field['field_type']} {field['chinese_name']}"
                for field in dictionary.list_table_fields(table)
            },
        }
        for table in tables
    }
    return catalog


def request_batch(service, stage, payloads, **context):
    """按 ID 分离结果，单个因子缺失或重复不影响同批其他因子。"""
    response = ask_checked(
        service, stage, {**context, "factors": payloads},
        lambda data: data["results"], attempts=1, batch=True,
    )
    if not isinstance(response, list):
        raise ValueError(f"{stage} 必须返回 results 数组")
    rows = defaultdict(list)
    for item in response:
        if isinstance(item, dict) and isinstance(item.get("factor_id"), str):
            row = item.copy()
            rows[row.pop("factor_id")].append(row)
    return rows


def validate_mapping(rows, attempt, preflight, allowed_catalog):
    """保留实际校验进度。连接问题交由上层作为运行错误处理。"""
    if len(rows) != 1:
        raise ValueError("Wind_Mapping 缺少结果或 factor_id 重复")
    attempt["selection"] = rows[0]

    def progress(step, next_step):
        labels = {"字段映射": "Wind_Mapping", "Oracle SQL 预检": "Oracle 预检"}
        attempt["checks"].append(labels.get(step, step) + " ✓")
        attempt["stage"] = labels.get(next_step, next_step)

    plan = build_raw_plan(rows[0], allowed_catalog, preflight, progress=progress)
    if preflight is None:
        attempt["checks"].append("Oracle 预检（未执行）")
    attempt["stage"] = "passed"
    return plan


def table_names(history):
    """按最终映射分组。失败项仅展示其实际提出的候选表。"""
    selection = history[-1].get("selection", {})
    mapping = selection.get("mapping")
    if not isinstance(mapping, list):
        return ()
    return tuple(
        sorted(
            {
                entry["table"]
                for entry in mapping
                if isinstance(entry, dict)
                and isinstance(entry.get("table"), str)
                and entry["table"] in get_dictionary().table_descriptions
            }
        )
    )


def _log_names(label, names):
    print(fill(", ".join(names), width=80, initial_indent=f"  {label}：",
               subsequent_indent=" " * 8, break_long_words=False, break_on_hyphens=False))


def log_plans(histories, plans, skipped):
    # 保留后续逐方案明细的原始分组，选表摘要只统计通过的组合。
    groups = defaultdict(list)
    passed = defaultdict(list)
    unmatched = []
    failed_groups = defaultdict(list)
    for name, history in histories.items():
        tables = table_names(history)
        groups[tables].append(name)
        if name in plans:
            passed[tables].append(name)
        elif name in skipped:
            unmatched.append(name)
        else:
            failed_groups[tables].append(name)

    for i, (tables, names) in enumerate(passed.items(), 1):
        print(f"\n[通过] 第 {i} 组 · {len(names)} 个因子 · {len(tables)} 张表")
        _log_names("因子", names)
        _log_names("表名", tables)
    for tables, names in failed_groups.items():
        print(f"\n[未通过] {len(names)} 个因子 · {len(tables)} 张表")
        _log_names("因子", names)
        if tables:
            _log_names("表名", tables)
        else:
            print("  原因：未获得有效映射，详见下方方案明细")
    if unmatched:
        print(f"\n[未匹配] {len(unmatched)} 个因子")
        _log_names("因子", unmatched)
        print("  原因：未找到满足因子计算需求的 Wind 候选表")

    print(f"\n[自动分组] {len(plans)} 个因子 → {len(passed)} 组（相同候选表的因子归为一组）")
    print(logfmt.LINE)
    for i, names in enumerate(groups.values(), 1):
        print(f"\n[第 {i}/{len(groups)} 组] {len(names)} 个因子")
        for name in names:
            print(f"\n  {name}")
            for row in histories[name]:
                if row["number"] > 1:
                    print()
                ok = row["stage"] != "quantify"
                print(
                    f"    [方案 {row['number']}/{MAX_QUANTIFICATION_PLANS}] Quantify " + ("✓" if ok else "✗")
                )
                if row.get("adjustment"):
                    print("      调整：" + logfmt.brief(row["adjustment"]))
                if ok:
                    tables = candidate_names(row["definition"]["candidate_tables"])
                    print("      候选表：" + "、".join(tables))
                if "mapping_failure" in row:
                    print("      首次映射失败：" + logfmt.brief(row["mapping_failure"]["error"]))
                if "reselected_tables" in row:
                    print("      补选后：" + "、".join(candidate_names(row["reselected_tables"])))
                if ok:
                    steps = list(row.get("checks", []))
                    if row["stage"] != "passed":
                        steps.append(row["stage"] + " ✗")
                    print("    " + " → ".join(steps))
                if row.get("error"):
                    detail = row["error"].partition(": ")[2] or row["error"]
                    print("      原因：" + logfmt.brief(detail.removeprefix("Wind 字典无法匹配：")))
            if name not in plans:
                if name in skipped:
                    print(f"    [跳过] {len(histories[name])} 个量化方案均无法匹配")
                else:
                    print("    [失败] 详见 factor.json")
    first = sum(len(histories[name]) == 1 for name in plans)
    failed = len(histories) - len(plans) - len(skipped)
    print(
        f"\n{logfmt.LINE}\n[Wind 汇总] 共 {len(histories)} 个因子｜首方案通过 {first}"
        f"｜重构通过 {len(plans) - first}｜跳过 {len(skipped)}｜失败 {failed}"
    )


def prepare_wind_queries(pipeline, definitions, reviewed, catalog, payload_for, preflight, errors, skipped):
    """量化和映射共享三轮。批量映射每轮仍待处理的因子，成功即冻结定义及 SQL。"""

    print(f"[批量选表] 共 {len(definitions)} 个因子", flush=True)
    originals = {item["name"]: item for item in definitions}
    histories = {name: list(item.get("prior_attempts", [])) for name, item in originals.items()}
    ready, plans, stopped = {}, {}, set()
    recoverable = (ValueError, SyntaxError, TypeError, KeyError, AttributeError, WindFieldsUnmapped)

    def fail(name, row, exc, *, terminal=False):
        row["error"] = redact_error(exc)
        if not terminal and isinstance(exc, recoverable) and len(histories[name]) < MAX_QUANTIFICATION_PLANS:
            return
        stopped.add(name)
        unmatched = isinstance(exc, WindFieldsUnmapped)
        original = originals[name]
        (skipped if unmatched else errors).append(
            {
                "name": name,
                "stage": "quantify" if row["stage"] == "quantify" else "wind_mapping",
                "error": row["error"],
                "candidate_ids": original["candidate_ids"],
                "candidate_reviews": original["candidate_reviews"],
                "plan_history": histories[name],
            }
        )

    for _ in range(MAX_QUANTIFICATION_PLANS):
        if len(stopped) + len(plans) == len(originals):
            break
        pending = {}
        for name, original in originals.items():
            if name in stopped or name in plans:
                continue
            history = histories[name]
            row = {"number": len(history) + 1, "stage": "quantify", "checks": []}
            if len(history) == len(original.get("prior_attempts", [])):
                definition = original
            else:
                try:
                    definition, reason = pipeline.redesign(original, reviewed, catalog, history)
                except Exception as exc:
                    row["response"] = pipeline.last_quantification
                    history.append(row)
                    fail(name, row, exc)
                    continue
                if definition is None:
                    history.append(row)
                    fail(name, row, WindFieldsUnmapped(reason), terminal=True)
                    continue
            row["definition"] = {
                k: v
                for k, v in definition.items()
                if k not in ("prior_attempts", "candidate_reviews", "evidence")
            }
            row["adjustment"] = definition.get("adjustment", "")
            row["stage"] = "Wind_Mapping"
            history.append(row)
            pending[name] = definition
        if not pending:
            continue

        # 补选只变更候选表。两次映射共用同一个方案编号和同一份公式。
        for stage in ("wind_mapping", "wind_reselect", "wind_mapping"):
            if not pending:
                break
            selecting = stage == "wind_reselect"
            payloads = []
            for name, item in pending.items():
                row = histories[name][-1]
                row["stage"] = "Wind_Reselect" if selecting else "Wind_Mapping"
                payload = dict(
                    payload_for(item), factor_id=name, candidate_tables=item["candidate_tables"],
                    previous_plans=histories[name][:-1], adjustment=row["adjustment"],
                )
                if "mapping_failure" in row:
                    payload["mapping_failure"] = row["mapping_failure"]
                payloads.append(payload)
            try:
                if selecting:
                    rows = request_batch(pipeline.service, stage, payloads, wind_capabilities=table_index())
                else:
                    fields = candidate_catalog(payloads)
                    rows = request_batch(pipeline.service, stage, payloads, wind_catalog=fields)
            except Exception as exc:
                for name in pending:
                    fail(name, histories[name][-1], exc)
                break

            retry = {}
            for name, definition in pending.items():
                row = histories[name][-1]
                try:
                    if selecting:
                        if len(rows[name]) != 1:
                            raise ValueError("补选表缺少结果或 factor_id 重复")
                        candidates = rows[name][0].get("candidate_tables")
                        candidate_names(candidates)
                        row["reselected_tables"] = candidates
                        row["checks"].append("补选表 ✓")
                        retry[name] = {**definition, "candidate_tables": candidates}
                        continue
                    allowed = {t: fields[t] for t in candidate_names(definition["candidate_tables"])}
                    plans[name] = validate_mapping(rows[name], row, preflight, allowed)
                except Exception as exc:
                    if (row["stage"] == "Wind_Mapping" and "mapping_failure" not in row
                            and isinstance(exc, recoverable)):
                        row["mapping_failure"] = {
                            "selection": row.pop("selection", None), "error": redact_error(exc),
                        }
                        retry[name] = definition
                    else:
                        fail(name, row, exc)
                else:
                    ready[name] = {
                        **definition, "plan_history": histories[name], "successful_plan": row["number"],
                    }
                    ready[name].pop("prior_attempts", None)
            pending = retry
    log_plans(histories, plans, {item["name"] for item in skipped})
    return [ready[name] for name in originals if name in ready], plans
