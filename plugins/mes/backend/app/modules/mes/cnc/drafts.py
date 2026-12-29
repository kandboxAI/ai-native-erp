"""按文件选择解析链路，填入可编辑初稿；人工计价参数始终保留。"""

import re

from pydantic import ValidationError

from .config import plan_targets, quick_providers
from .native_cad import converter, dwg_converter
from .process_catalog import is_stock_cutting
from .schemas import AnalysisRequest, Operation, Specs


def analysis_plan(kinds: set[str], request: AnalysisRequest, config, *, quick=False) -> dict:
    if "native" in kinds and not kinds.intersection({"pdf", "step"}) and not converter(config):
        raise ValueError("未配置本地 CAD 转换器，请加传配套 STEP，或使用 PDF 核价")
    if "dwg" in kinds and "pdf" not in kinds and not dwg_converter(config):
        raise ValueError("未安装 DWG 转换器，请提供 DXF 或 PDF")
    if not kinds.intersection({"pdf", "step", "iges", "native", "drawing", "dwg", "mesh"}):
        raise ValueError("该原件仅供下载，请提供可解析的图纸或模型后再生成报价")
    if request.mode == "local":
        return {"use_ai": False, "use_ocr": False}
    if not request.cloud_allowed:
        raise ValueError("自动解析会调用已配置的云服务，请确认允许发送本次图纸或模型几何摘要")
    if not quick and not any(target.configured for target in plan_targets(config)):
        raise ValueError(f"请先配置工艺推理服务 {config.plan_provider} 的模型与密钥")
    if kinds.intersection({"pdf", "drawing", "dwg"}):
        providers = quick_providers(config)
        if not providers:
            raise ValueError("请检查图纸识别配置，千问需配置百炼密钥，备用方案需同时配置 PaddleOCR 和 AI 服务")
        return {"use_ai": True, "use_ocr": providers[0] == "paddle"}
    return {"use_ai": True, "use_ocr": False}


def apply_draft(
    specs: dict,
    operations: list[dict],
    analysis: dict,
    job_id: str,
    quantity: int = 1,
) -> tuple[dict, list, dict]:
    updated = Specs.model_validate(specs).model_dump(mode="json")
    summary = {
        "filled_fields": [],
        "review_fields": [],
        "added_operations": 0,
        "preserved_operations": len(operations),
    }
    facts = analysis.get("ai", {}).get("facts", [])
    for key in ("material", "treatment", "hardness", "tolerance", "notes"):
        if str(updated.get(key, "")).strip():
            continue
        fact_key = "requirement" if key == "notes" else key
        values = list(dict.fromkeys(fact["value"].strip() for fact in facts if fact["key"] == fact_key))
        if not values:
            continue
        value = "；".join(values)
        if key in ("treatment", "hardness") and re.search(r"N\s*/\s*A", value, re.IGNORECASE):
            source_text = "\n".join(
                page.get("ocr_text", "") + "\n" + page.get("text", "")
                for doc in analysis.get("documents", [])
                for page in doc["pages"]
            )
            if not re.search(r"N\s*/\s*A", source_text, re.IGNORECASE):
                # 防止模型把空白栏改写成 N/A；缺少文字佐证时保留建议，交由人工复核。
                summary["review_fields"].append(key)
                continue
        # 超长内容留在识别依据，不截断制造要求后强行填入。
        try:
            candidate = Specs.model_validate({**updated, key: value})
        except ValidationError:
            continue
        updated = candidate.model_dump(mode="json")
        summary["filled_fields"].append(key)
    # 有现有工序时保持原表，避免重解析覆盖人工改动、费率或重复追加。
    if not operations and analysis.get("ai", {}).get("planning_status") in (None, "completed", "partial"):
        if any(not item.get("process_id") for item in analysis.get("ai", {}).get("operations", [])):
            raise ValueError("AI 工序未绑定正式工艺，请重新分析后采用")
        steps_by_rule = {
            row["rule_no"]: row["time_breakdown"]
            for row in analysis.get("ai", {}).get("process_assessments", [])
            if row.get("rule_no") and row.get("time_breakdown")
        }
        operations = [
            Operation(
                name=item["name"],
                process_id=item.get("process_id"),
                process_no_snapshot=item.get("process_no_snapshot"),
                machine=item.get("machine", ""),
                process_type_code=item.get("process_type_code"),
                quote_rule_no=item.get("quote_rule_no"),
                pricing_mode_code=item.get("pricing_mode_code", "hourly"),
                unit_hours=item.get("unit_hours"),
                note=item.get("note", ""),
                estimate_basis=item.get("estimate_basis", ""),
                assumptions=item.get("assumptions", []),
                estimate_quantity=quantity if item.get("unit_hours") is not None else None,
                origin_code="ai",
                source_job_id=job_id,
                evidence_refs=item.get("evidence_refs", []),
                parameter_sources={
                    key: {
                        "kind": "ai_estimate",
                        "time_breakdown": steps_by_rule.get(item.get("quote_rule_no"), []),
                        "rule_name": "模型工时预估（待确认）",
                        "job_id": job_id,
                        "quantity": quantity,
                        "value": str(item[key]),
                    }
                    for key in ("unit_hours",)
                    if item.get(key) is not None
                },
            ).model_dump(mode="json")
            # 兼容历史 AI 建议，仅在新建初稿或明确重新采用建议时调整。
            for item in sorted(
                analysis.get("ai", {}).get("operations", []),
                key=lambda row: not is_stock_cutting(row["name"], row.get("process_type_code")),
            )
        ]
        summary["added_operations"] = len(operations)
    updated["is_requirements_confirmed"] = False
    return updated, operations, summary
