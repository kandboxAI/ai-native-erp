"""有原始出处的营养草稿与多来源补查规则。"""

import re
from decimal import Decimal

from pydantic import ValidationError

from .nutrition import NUTRIENT_KEYS
from .schemas import IngredientAnalysisResult, IngredientNutrientEvidence, IngredientNutrientIssue, IngredientSourceCandidate

PER_100_G = "每 100 克"
REFERENCE_NUTRIENTS = {
    "sodium_mg": "钠（mg）", "potassium_mg": "钾（mg）", "magnesium_mg": "镁（mg）",
    "vitamin_e_mg": "维生素 E（mg）", "alpha_te_mg": "α-生育酚当量（mg）",
    "saturated_fat_g": "饱和脂肪酸（g）", "monounsaturated_fat_g": "单不饱和脂肪酸（g）",
    "polyunsaturated_fat_g": "多不饱和脂肪酸（g）",
    "saturated_fat_pct": "饱和脂肪酸组成（%）", "monounsaturated_fat_pct": "单不饱和脂肪酸组成（%）",
    "polyunsaturated_fat_pct": "多不饱和脂肪酸组成（%）",
}

NUTRIENT_LABELS = {
    "energy_kcal": "能量", "protein_g": "蛋白质", "fat_g": "脂肪", "carbohydrate_g": "碳水化合物",
    "calcium_mg": "钙", "iron_mg": "铁", "zinc_mg": "锌", "vitamin_a_ug": "维生素A",
    "vitamin_b1_mg": "维生素B1", "vitamin_b2_mg": "维生素B2", "vitamin_c_mg": "维生素C", "dietary_fiber_g": "膳食纤维",
}
_PREPARATIONS = {
    "pickled": re.compile(r"腌制|醃製|腌菜|咸菜|鹹菜|榨菜(?!头)|\bpickl(?:ed|ing)\b", re.I),
    "salted": re.compile(r"盐渍|鹽漬|盐浸|鹽浸|盐腌|鹽醃|盐水浸|鹽水浸|\b(?:salted|brined)\b", re.I),
    "raw": re.compile(r"生鲜|生鮮|新鲜|新鮮|生的|青菜头|未煮|鲜面|生面条|(?:^|[（(，,、\s])[生鲜鮮](?=$|[）)，,、\s])|\b(?:raw|fresh|uncooked)\b", re.I),
    "dried": re.compile(r"干制|乾製|风干|脫水|脱水|干面|挂面|干木耳|(?:^|[（(，,、\s])[干乾](?=$|[）)，,、\s])|\b(?:dried|dehydrated)\b", re.I),
    "cooked": re.compile(r"熟制|煮熟|蒸熟|熟面|煮后|(?:^|[（(，,、\s])熟(?=$|[）)，,、\s])|\b(?:cooked|boiled|steamed|roasted|fried)\b", re.I),
    "rehydrated": re.compile(r"泡发|泡發|水发|水發|浸泡后|浸泡後|复水|復水|[（(]\s*浸\s*[）)]|\brehydrated\b", re.I),
    "seasoned": re.compile(r"调味|卤制|油炸|\b(?:seasoned|fried)\b", re.I),
}
_SPECIFIC_PREPARATIONS = {"rehydrated", "seasoned", "salted", "pickled"}
KELP_NAMES = {"海带", "海带丝", "海带结", "海带片"}


def preparation_codes(description: str) -> set[str]:
    return {status for status, pattern in _PREPARATIONS.items() if pattern.search(description)}


def conflicting_preparation(material: dict, description: str) -> bool:
    original = f"{material['name']} {material.get('specification') or ''}"
    requested, offered = preparation_codes(original), preparation_codes(description)
    if not requested:
        return False
    if (requested & _SPECIFIC_PREPARATIONS) - offered:
        return True
    return bool(offered and (requested.isdisjoint(offered) or (offered & _SPECIFIC_PREPARATIONS) - requested))


def kelp_preparation_unconfirmed(material: dict, description: str) -> bool:
    if material["name"] not in KELP_NAMES:
        return False
    requested = preparation_codes(material.get("specification") or "")
    offered = preparation_codes(description)
    return len(requested) != 1 or requested != offered


def missing_nutrients(result: IngredientAnalysisResult | None) -> tuple[str, ...]:
    return tuple(key for key in NUTRIENT_KEYS if result is None or key not in result.nutrients)


def source_evidence(url: str, source_name: str, nutrients: dict, *, rounding_steps=None) -> dict[str, IngredientNutrientEvidence]:
    return {
        key: IngredientNutrientEvidence(
            source_url=url, source_name=source_name, amount=value, rounding_step=(rounding_steps or {}).get(key),
        )
        for key, value in nutrients.items()
    }


def reported_step(value: Decimal) -> Decimal:
    return Decimal(1).scaleb(min(0, value.as_tuple().exponent))


def numeric_warnings(nutrients, basis):
    if basis != PER_100_G:
        return []
    energy = nutrients.get("energy_kcal")
    fat = nutrients.get("fat_g", Decimal(0))
    protein = nutrients.get("protein_g", Decimal(0))
    carbohydrate = nutrients.get("carbohydrate_g", Decimal(0))
    fiber = nutrients.get("dietary_fiber_g", Decimal(0))
    warnings = []
    if fat + protein + carbohydrate > 102:
        warnings.append("蛋白质、脂肪和碳水合计明显超过每 100 克，请核对计量口径")
    estimated = fat * 9 + protein * 4 + max(Decimal(0), carbohydrate - fiber) * 4
    if energy is not None and estimated - energy > 20 and energy * 2 < estimated:
        warnings.append("原文能量与宏量营养素明显不一致，请核对单位和原始营养表")
    return warnings


def can_apply_related_candidate(material: dict, candidate: dict) -> bool:
    if candidate.get("match_code") != "reference" or candidate.get("basis") != PER_100_G:
        return False
    try:
        source = IngredientSourceCandidate.model_validate(candidate)
    except ValidationError:
        return False
    nutrients = {key: value for key, value in source.nutrients.items() if key in NUTRIENT_KEYS}
    return (
        bool(source.source_url and source.source_description and nutrients)
        and not conflicting_preparation(material, source.source_description)
        and all(value.is_finite() and value >= 0 for value in nutrients.values())
        and not numeric_warnings(nutrients, source.basis)
    )


def prepare_source(result: IngredientAnalysisResult, *, basis=PER_100_G, reference_reason=None):
    """保留原文候选，只有口径一致且通过校验的值才进入草稿。"""
    if not result.source_description or not result.source_url:
        return result
    issues = numeric_warnings(result.nutrients, basis)
    warnings = ([reference_reason] if reference_reason else []) + issues
    if basis != PER_100_G:
        warnings.append("请核对计量口径，档案按每 100 克填写")
    can_apply = bool(result.nutrients) and not warnings
    result.candidates = [IngredientSourceCandidate(
        source_url=result.source_url, nutrient_source=result.nutrient_source, source_description=result.source_description,
        source_description_zh=result.source_description_zh, basis=basis, warnings=warnings,
        match_code="reference" if reference_reason or basis != PER_100_G else "matched", can_apply=can_apply,
        nutrients=result.nutrients.copy(), additional_nutrients=result.additional_nutrients.copy(),
        nutrient_evidence=result.nutrient_evidence.copy(), nutrient_issues=result.nutrient_issues.copy(),
    )]
    if warnings:
        result.nutrients.clear()
        result.nutrient_evidence.clear()
        result.nutrient_issues.clear()
        result.message = "；".join(warnings)
    return result


def as_reference(result: IngredientAnalysisResult, reason: str):
    result.candidates = [candidate.model_copy(update={
        "can_apply": False, "match_code": "reference", "warnings": [reason, *candidate.warnings],
    }) for candidate in result.candidates]
    result.nutrients.clear()
    result.nutrient_evidence.clear()
    result.nutrient_issues.clear()
    result.message = reason
    return result


def collect_candidates(primary: IngredientAnalysisResult, other: IngredientAnalysisResult):
    options = {candidate.source_url: candidate for candidate in primary.candidates}
    for candidate in other.candidates:
        saved = options.get(candidate.source_url)
        if saved is None or (candidate.can_apply, len(candidate.nutrients)) > (saved.can_apply, len(saved.nutrients)):
            options[candidate.source_url] = candidate
    primary.candidates = sorted(options.values(), key=lambda candidate: not candidate.can_apply)[:6]
    return primary


def _agrees(primary: IngredientNutrientEvidence, other: IngredientNutrientEvidence) -> bool:
    if primary.amount == other.amount:
        return True
    if primary.amount is None or other.amount is None or primary.amount == 0 or other.amount == 0:
        return False
    if not (primary.rounding_step and other.rounding_step) or primary.rounding_step == other.rounding_step:
        return False
    # 较精细的原文值落在另一来源的显示精度内。边界值交由人工复核。
    return abs(primary.amount - other.amount) < max(primary.rounding_step, other.rounding_step) / 2


def merge_source(
    primary: IngredientAnalysisResult | None, other: IngredientAnalysisResult,
) -> IngredientAnalysisResult:
    if primary is None:
        return other
    if not primary.nutrients and not primary.nutrient_issues and other.nutrients:
        return collect_candidates(other, primary)
    collect_candidates(primary, other)
    if primary.source_url == other.source_url:
        return primary
    common = primary.nutrients.keys() & other.nutrients.keys()
    agreed = {key for key in common if _agrees(primary.nutrient_evidence[key], other.nutrient_evidence[key])}
    conflicts = common - agreed
    for key in conflicts:
        primary.nutrient_issues[key] = IngredientNutrientIssue(reason="conflict", candidates=[
            primary.nutrient_evidence.pop(key), other.nutrient_evidence[key],
        ])
        del primary.nutrients[key]
    for key, issue in other.nutrient_issues.items():
        if key not in primary.nutrients:
            primary.nutrient_issues.setdefault(key, issue)
    # 只在两个匹配来源至少有一个独立的佐证项目时补齐，争议字段继续留空。
    if agreed:
        for key in other.nutrients.keys() - primary.nutrients.keys():
            if key not in primary.nutrient_issues:
                primary.nutrients[key] = other.nutrients[key]
                primary.nutrient_evidence[key] = other.nutrient_evidence[key]
    return primary
