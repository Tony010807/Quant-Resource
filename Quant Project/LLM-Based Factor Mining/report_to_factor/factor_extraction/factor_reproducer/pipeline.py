# Pipeline.prepare_definitions：按以下顺序准备因子定义。
# 1. build_evidence_catalog：给原文编证据编号、记录行号。
# 2. Pipeline.load：按运行上下文读取定义缓存，复核定义、公式和指纹。
#    resolve_evidence 根据证据编号核对原文引文。命中缓存时直接返回定义。
# 3. Pipeline.discover：从全文发现候选投资机制，记录被拒候选和阶段错误。
# 4. Pipeline.Generalize_Review：让模型逐个审核投资逻辑、日频驱动与截面选股资格并给出理由。
# 5. Pipeline.quantify / _quantify_batch：先将候选的完整引文精简为证据编号，再量化候选，
#    校验公式和证据，并补跑遗漏项。
# 6. Pipeline.save：没有阶段错误时原子写入定义版本和审核记录。
# Pipeline.context_folder：计算定义缓存目录，由 load 和 save 共用。
# model_requests 中的 get_prompt / ask_checked：读取提示词、请求模型并在校验失败时重试。
# redact_error：从阶段错误中隐藏敏感配置值。

"""从研报原文发现、校验并缓存因子定义。"""

import hashlib
import json
import os
import re
import tempfile
from datetime import datetime, timezone
from pathlib import Path

from initiate.model_service.llm_config import redact_secrets
from initiate.report_log import event
from report_to_factor.factor_extraction.model_requests.prompt_loader_and_checked_request import (
    MAX_QUANTIFICATION_PLANS, ask_checked, get_prompt,
)
from report_to_factor.factor_extraction.generate_code.wind_index.wind_dictionary import candidate_names, table_index

from .factor_policy import (
    DEFINITION_FIELDS, REVIEW_FLAGS, review_status, definition_digest,
    same_design, validate_definitions, validate_generalization,
    validate_formula,
)
# 发现、审核或量化规则发生语义变化时递增。提示词内容另有独立指纹。
DISCOVERY_VERSION = "markdown_investment_logic_v5"
TARGET_UNIVERSE = "具备公式所需有效数据的股票"


def build_evidence_catalog(text):
    """建立带原文行号的证据目录，保留全文所有非空证据段。"""
    catalog = []
    start = 0
    line = 1
    section = 0
    for separator in [*re.finditer(r"\n[^\S\n]*\n(?:[^\S\n]*\n)*", text), None]:
        end = separator.start() if separator else len(text)
        paragraph = text[start:end].rstrip("\n")
        if paragraph.strip():
            section += 1
            catalog.append(
                {
                    "source_id": f"report_s{section}",
                    "line_start": line,
                    "line_end": line + paragraph.count("\n"),
                    "quote": paragraph,
                }
            )
        if separator:
            line += text.count("\n", start, separator.end())
            start = separator.end()
    return catalog


def resolve_evidence(evidence, catalog):
    """仅允许引用实际读到的原文；不让模型改写引文和行号。"""
    by_id = {entry["source_id"]: entry for entry in catalog}
    if not isinstance(evidence, list) or not evidence:
        raise ValueError("Missing source evidence")
    resolved = []
    for item in evidence:
        source_id = item.get("source_id") if isinstance(item, dict) else None
        if source_id not in by_id:
            raise ValueError("Unknown source_id: " + str(source_id))
        source = by_id[source_id]
        exact = {
            "source_id": source_id,
            "line_start": source["line_start"],
            "line_end": source["line_end"],
            "quote": source["quote"],
        }
        if exact not in resolved:
            resolved.append(exact)
    return resolved


def redact_error(exc):
    """遮盖网关密钥和环境变量中的敏感值，并保留异常类型。"""
    return type(exc).__name__ + ": " + redact_secrets(str(exc))


class Pipeline:
    """发现与实现分离：新报告自由发现，相同上下文锁定定义。"""

    def __init__(self, service, definition_store=None):
        """绑定模型服务和因子定义存储，未指定存储时设置本地缓存目录。"""
        self.service = service
        self._definition_store = definition_store or None
        if self._definition_store is None:
            self._definition_cache_dir = Path.home() / "Library/Caches/markdown_factor_rd/definitions"

    def prepare_definitions(self, text, *, force_discover=False):
        """执行因子定义流程，返回定义和研报汇总所需的阶段信息。"""
        # 1. 给研报原文建立全文证据目录。
        catalog = build_evidence_catalog(text)
        self.capabilities = table_index()
        discovery_prompt_digest = hashlib.sha256(
            json.dumps(
                {phase: get_prompt(phase) for phase in ("discover", "generalize_review", "quantify")},
                ensure_ascii=False, sort_keys=True,
            ).encode("utf-8")
        ).hexdigest()
        context = {
            "version": DISCOVERY_VERSION,
            "max_plans": MAX_QUANTIFICATION_PLANS,
            "wind_summary_sha256": hashlib.sha256(json.dumps(self.capabilities, sort_keys=True).encode()).hexdigest(),
            "text_sha256": hashlib.sha256(
                text.encode("utf-8")
            ).hexdigest(),
            "prompt_sha256": discovery_prompt_digest,
            "model": self.service.config.model,
            "temperature": os.environ.get(
                "LITELLM_CHAT_TEMPERATURE", os.environ.get("CHAT_TEMPERATURE", "")
            ),
            "gateway": self.service.config.url,
        }
        # 2. 查找并复核同一上下文的定义缓存。
        store = self if self._definition_store is None else self._definition_store
        # 失败研报重挖时绕过共享缓存，不删除其他批次可能复用的版本。
        saved = None if force_discover else store.load(context)
        errors = []
        rejected = []
        reused = saved is not None
        if reused:
            definitions = saved["definitions"]
            rejected = saved["rejected_candidates"]
            reviewed = saved["reviewed_candidates"]
            for definition in definitions:
                resolve_evidence(definition["evidence"], catalog)
            version = saved["definition_version"]
            discovered = len(reviewed) + sum(x.get("stage") == "review" for x in rejected)
            event(f"复用定义缓存  {len(text):,} 字符  候选 {discovered}  审核通过 {len(reviewed)}  已量化 {len(definitions)}")
        else:
            event(f"原文读取完成  {len(text):,} 字符（全文读取）")
            candidates, errors = self.discover(catalog)
            discovered = len(candidates)
            event(f"Discover  进入审核 {discovered} 个")
            definitions = []
            reviewed = []
            if candidates:
                try:
                    # 4. 审核投资逻辑、日频驱动与截面选股资格。
                    candidates, review_rejections = self.Generalize_Review(candidates)
                    rejected.extend(review_rejections)
                    event(f"Generalize_Review  审核通过 {len(candidates)} 个")
                except Exception as exc:
                    errors.append({"stage": "review", "error": redact_error(exc)})
                else:
                    if candidates:
                        # 5. 精简引文后量化候选并校验因子定义。
                        definitions, quantification_rejections, quantification_errors, reviewed = self.quantify(
                            candidates, catalog
                        )
                        rejected.extend(quantification_rejections)
                        errors.extend(quantification_errors)
            # 6. 没有阶段错误时保存定义版本。
            version = None
            if not errors:
                version = store.save(context, definitions, rejected, reviewed)
            event(f"Quantify  完成量化 {len(definitions)} 个")

        return definitions, {
            "discovered_count": discovered,
            "chunk_count": int(bool(catalog)),  # 兼容旧结果字段，非空研报统一为 1
            "reviewed_candidates": reviewed,
            "rejected_candidates": rejected,
            "errors": errors,
            "reproducibility": {
                **context,
                "definitions_reused": reused,
                "definition_version": version,
            },
        }

    def load(self, context):
        """读取并校验当前上下文的最新因子定义版本，没有缓存时返回 None。"""
        folder = self.context_folder(context)
        if not folder.exists():
            return None
        versions = sorted(folder.glob("*.json"), reverse=True)
        if not versions:
            return None
        # 损坏版本明确报错，不悄悄重新发现后覆盖可复现口径。
        saved = json.loads(versions[0].read_text(encoding="utf-8"))
        if saved["context"] != context:
            raise ValueError("Definition cache context mismatch")
        for candidate in saved["reviewed_candidates"]:
            validate_generalization(candidate.get("generalization"))
            if review_status(candidate) != "accepted":
                raise ValueError("Cached candidate did not pass review")
        validate_definitions(saved["definitions"])
        for item in saved["definitions"]:
            validate_formula(item)
            candidate_names(item.get("candidate_tables"))
            prior = item.get("prior_attempts", [])
            if not isinstance(prior, list) or len(prior) >= MAX_QUANTIFICATION_PLANS:
                raise ValueError("缓存中的量化方案次数不合法")
            if item.get("definition_sha256") != definition_digest(item):
                raise ValueError("Definition cache integrity check failed")
        return saved

    def context_folder(self, context):
        """根据上下文内容的哈希值确定因子定义缓存目录。"""
        key = hashlib.sha256(json.dumps(context, sort_keys=True).encode()).hexdigest()
        return self._definition_cache_dir / key

    def discover(self, catalog):
        """一次提交整篇研报的证据目录，失败时保留阶段错误。"""

        def parse_discover(response):
            """校验候选结构及证据，格式错误交回发现阶段修正。"""
            if not isinstance(response, dict) or not isinstance(
                response.get("candidates"), list
            ):
                raise ValueError("Expected candidates array")
            parsed = []
            for candidate in response["candidates"]:
                if isinstance(candidate, dict):
                    candidate = {
                        **candidate,
                        "mechanism": candidate.get("mechanism")
                        or candidate.get("logic"),
                        "causal_chain": candidate.get("causal_chain")
                        or candidate.get("logic"),
                        "observable_variables": candidate.get(
                            "observable_variables"
                        )
                        or candidate.get("inputs")
                        or candidate.get("variables"),
                    }
                required = (
                    "entity",
                    "mechanism",
                    "causal_chain",
                    "observable_variables",
                )
                if not isinstance(candidate, dict):
                    raise ValueError("Every candidate must be a JSON object")
                missing = [key for key in required if not candidate.get(key)]
                if missing:
                    raise ValueError("候选缺少必要信息：" + ", ".join(missing))
                evidence = resolve_evidence(candidate.get("evidence"), catalog)
                parsed.append({**candidate, "evidence": evidence})
            return parsed

        try:
            candidates = ask_checked(
                self.service,
                "logic_to_factor",
                {"phase": "discover", "evidence_catalog": catalog},
                parse_discover,
            )
        except Exception as exc:
            return [], [{"stage": "discover", "error": redact_error(exc)}]
        return candidates, []

    def Generalize_Review(self, candidates):
        """保留原文案例，审核原始机制能否按可复用规则形成日频个股差异。"""
        indexed = {
            f"candidate_{index:04d}": {**item, "candidate_id": f"candidate_{index:04d}"}
            for index, item in enumerate(candidates, 1)
        }

        def parse_review(response):
            """解析候选因子的审核决定，区分保留和淘汰的研究假设。"""
            decisions = response.get("decisions")
            if not isinstance(decisions, list):
                raise ValueError("Review must return a decisions array")
            seen = set()
            kept = []
            rejected = []
            for decision in decisions:
                candidate_id = decision.get("candidate_id")
                if candidate_id not in indexed or candidate_id in seen:
                    raise ValueError("Unknown or duplicate review candidate_id")
                seen.add(candidate_id)
                status = review_status(decision)
                reason = decision.get("reason")
                if not isinstance(reason, str) or not reason.strip():
                    raise ValueError("Review requires a reason")
                review = {key: decision[key] for key in (*REVIEW_FLAGS, "reason")}
                if status == "accepted":
                    review["generalization"] = validate_generalization(decision.get("generalization"))
                    kept.append({**indexed[candidate_id], **review})
                else:
                    rejected.append(
                        {
                            "stage": "review",
                            "status": status,
                            "candidate_id": candidate_id,
                            "mechanism": indexed[candidate_id]["mechanism"],
                            **review,
                        }
                    )
            if seen != set(indexed):
                raise ValueError("Review omitted candidate decisions")
            return kept, rejected

        return ask_checked(
            self.service,
            "logic_to_factor",
            {
                "phase": "generalize_review",
                "target_universe": TARGET_UNIVERSE,
                "candidates": list(indexed.values()),
            },
            parse_review,
        )

    def quantify(self, candidates, catalog):
        """量化审核通过的候选，返回 definitions、rejected、errors 和精简引文后的候选。

        原文已在 evidence_catalog 中随请求发送，候选只保留证据编号，避免重复发送引文；
        精简后的候选也作为 reviewed_candidates 保存。
        """
        candidates = [
            {
                **candidate,
                "evidence": [{"source_id": item["source_id"]} for item in candidate["evidence"]],
            }
            for candidate in candidates
        ]
        pending = candidates
        definitions, rejected, errors, history = [], [], [], []
        for number in range(1, MAX_QUANTIFICATION_PLANS + 1):
            if not pending:
                break
            try:
                batch, refusals, missing, problems = self._quantify_batch(
                    pending, catalog, [item["name"] for item in definitions], history=history
                )
            except (ValueError, TypeError, SyntaxError, KeyError, AttributeError) as exc:
                history.append({"number": number, "stage": "quantify", "error": redact_error(exc),
                                "response": self.last_quantification})
                continue
            except Exception as exc:
                errors.append({"stage": "quantify", "error": redact_error(exc),
                               "plan_history": history})
                break
            for item in batch:
                item["prior_attempts"] = list(history)
            definitions.extend(batch)
            rejected.extend(refusals)
            pending = [item for item in pending if item["candidate_id"] in missing]
            if missing:
                history.append({"number": number, "stage": "quantify", "response": problems,
                                "error": "；".join(x["error"] for x in problems)
                                or "遗漏候选：" + "、".join(sorted(missing))})
        if pending and not errors:
            errors.append({"stage": "quantify", "candidate_ids": [x["candidate_id"] for x in pending],
                           "error": history[-1]["error"], "plan_history": history})
        return definitions, rejected, errors, candidates

    def redesign(self, original, reviewed, catalog, history):
        """仅重构一个失败因子。证据回到原文，编号和名称固定，防止串用其他因子。"""
        ids = set(original["candidate_ids"])
        candidates = [item for item in reviewed if item["candidate_id"] in ids]
        batch, refusals, missing, problems = self._quantify_batch(
            candidates, catalog, history=history, target_name=original["name"]
        )
        if problems:
            raise ValueError("；".join(item["error"] for item in problems))
        if not batch and refusals and not missing:
            return None, "；".join(item["reason"] for item in refusals)
        if len(batch) != 1 or set(batch[0]["candidate_ids"]) != ids or batch[0]["name"] != original["name"]:
            raise ValueError("重构必须保留因子名和全部候选来源")
        item = batch[0]
        if not isinstance(item.get("adjustment"), str) or not item["adjustment"].strip():
            raise ValueError("重构缺少具体调整依据 adjustment")
        for past in history:
            previous = past.get("definition", {})
            if same_design(previous, item):
                raise ValueError("重复历史公式、输入口径和算子，请明确不同的数据实现路径")
        return item, None

    def _quantify_batch(self, candidates, catalog, reserved_names=(), *, history, target_name=None):
        self.last_quantification = None
        fields = ("candidate_id", *REVIEW_FLAGS, "reason", "generalization")
        reviews_by_id = {item["candidate_id"]: {k: item[k] for k in fields} for item in candidates}
        indexed = {item["candidate_id"]: item for item in candidates}
        relevant_ids = {
            item["source_id"]
            for candidate in candidates
            for item in candidate["evidence"]
        }
        evidence = [entry for entry in catalog if entry["source_id"] in relevant_ids]

        def parse_definition(raw):
            if not isinstance(raw, dict):
                raise ValueError("量化结果项必须为对象")
            allowed = (*DEFINITION_FIELDS, "candidate_tables", "evidence", "candidate_ids", "adjustment")
            definition = {key: raw[key] for key in allowed if key in raw}
            if "adjustment" in definition and not isinstance(definition["adjustment"], str):
                raise ValueError("adjustment 必须是字符串")
            validate_definitions([definition])
            validate_formula(definition)
            candidate_names(definition.get("candidate_tables"))
            ids = definition.get("candidate_ids")
            if not isinstance(ids, list) or not ids or any(
                not isinstance(item, str) or item not in indexed for item in ids
            ) or len(set(ids)) != len(ids):
                raise ValueError("每个因子必须提供有效且不重复的 candidate_ids。")
            sources = {
                item["source_id"]
                for candidate_id in ids
                for item in indexed[candidate_id]["evidence"]
            }
            definition["evidence"] = resolve_evidence(
                definition.get("evidence"),
                [entry for entry in evidence if entry["source_id"] in sources],
            )
            cited = {item["source_id"] for item in definition["evidence"]}
            for candidate_id in ids:
                if not cited.intersection(
                    item["source_id"] for item in indexed[candidate_id]["evidence"]
                ):
                    raise ValueError(f"因子未引用候选 {candidate_id} 的原文证据。")
            definition["candidate_reviews"] = [
                reviews_by_id[candidate_id] for candidate_id in ids
                if candidate_id in reviews_by_id
            ]
            definition["definition_sha256"] = definition_digest(definition)
            return definition

        def parse_quantify(response):
            """批次内单条定义出错时，保留其他合格定义，只补跑未覆盖候选。"""
            self.last_quantification = response
            if not isinstance(response.get("factors"), list):
                raise ValueError("factors must be an array")
            mapped, names = set(), set(reserved_names)
            definitions, problems = [], []
            for raw in response["factors"]:
                try:
                    definition = parse_definition(raw)
                    if definition["name"] in names:
                        raise ValueError("重复因子名：" + definition["name"])
                except (ValueError, TypeError, SyntaxError, KeyError, AttributeError) as exc:
                    problems.append({"error": redact_error(exc), "definition": raw})
                    continue
                mapped.update(definition["candidate_ids"])
                names.add(definition["name"])
                definitions.append(definition)
            rejected = response.get("rejected_candidates", [])
            if not isinstance(rejected, list):
                raise ValueError("rejected_candidates must be an array")
            rejected_by_id = {}
            for item in rejected:
                candidate_id = item.get("candidate_id") if isinstance(item, dict) else None
                if (
                    not isinstance(candidate_id, str) or candidate_id not in indexed
                    or candidate_id in mapped or candidate_id in rejected_by_id
                    or not isinstance(item.get("reason"), str) or not item["reason"].strip()
                ):
                    raise ValueError("量化拒绝项须包含未成因子的唯一 candidate_id 和原因。")
                if type(item.get("low_frequency")) is not bool:
                    raise ValueError("量化拒绝项须提供布尔值 low_frequency")
                rejected_by_id[candidate_id] = {
                    "status": "rejected_low_frequency" if item["low_frequency"] else "rejected",
                    "stage": "quantify",
                    "candidate_id": candidate_id,
                    "mechanism": indexed[candidate_id]["mechanism"],
                    "reason": item["reason"],
                    "candidate_reviews": (
                        [reviews_by_id[candidate_id]] if candidate_id in reviews_by_id else []
                    ),
                }
            missing = indexed.keys() - mapped - rejected_by_id.keys()
            return definitions, list(rejected_by_id.values()), missing, problems

        return ask_checked(
            self.service,
            "logic_to_factor",
            {
                "phase": "quantify",
                "target_universe": TARGET_UNIVERSE,
                "wind_capabilities": self.capabilities,
                "target_name": target_name,
                "plan_number": len(history) + 1,
                "previous_plans": list(history),
                "candidates": candidates,
                "required_candidate_ids": list(indexed),
                "reserved_factor_names": sorted(reserved_names),
                "evidence_catalog": evidence,
            },
            parse_quantify, attempts=1,
        )

    def save(self, context, definitions, rejected_candidates, reviewed_candidates):
        """按上下文保存因子定义、拒绝记录和审核结果，返回本次保存的版本号。"""
        folder = self.context_folder(context)
        folder.mkdir(parents=True, exist_ok=True, mode=0o700)
        version = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S_%fZ")
        saved = {
            "context": context,
            "definition_version": version,
            "definitions": definitions,
            "rejected_candidates": rejected_candidates,
            "reviewed_candidates": reviewed_candidates,
        }
        descriptor, temporary = tempfile.mkstemp(dir=folder, suffix=".tmp")
        try:
            with os.fdopen(descriptor, "w", encoding="utf-8") as stream:
                json.dump(saved, stream, ensure_ascii=False, indent=2)
            os.replace(temporary, folder / (version + ".json"))
        finally:
            Path(temporary).unlink(missing_ok=True)
        return version
