"""销售询价快速识别的白名单摘要。图纸事实和模型数据仅作为人工核价建议。"""

from decimal import Decimal, ROUND_HALF_UP
import re

from .rules import apply_stock_rule
from .weight import positive_decimal


def _number(value, maximum=1_000_000):
    if isinstance(value, str) and not re.fullmatch(r"\d{1,12}(?:\.\d{1,12})?", value.strip()):
        return None
    n = positive_decimal(value)
    if n is None or n > maximum:
        return None
    return float(n.quantize(Decimal("0.000001"), rounding=ROUND_HALF_UP)) or None


def local_facts(documents):
    """无云授权时仅取文字层中有明确字段名和单位的整行标注，不猜测视图尺寸。"""
    patterns = (
        ("material", r"(?:材料|材质|material)\s*[:：]\s*(.{1,128})"),
        ("treatment", r"(?:表面处理|surface finish|surface treatment)\s*[:：]\s*(.{1,200})"),
        ("heat_treatment", r"(?:热处理|heat treatment)\s*[:：]\s*(.{1,200})"),
        ("weight_kg", r"(?:单件净重|净重|net weight)\s*[:：]\s*([\d.]+)\s*(?:kg|千克)"),
        ("area_mm2", r"(?:表面积|surface area)\s*[:：]\s*([\d.]+)\s*mm[²2]"),
        ("diameter_mm", r"(?:成品外径|overall diameter)\s*[:：]\s*([\d.]+)\s*mm"),
    )
    facts = []
    for doc in documents:
        for page in doc.get("pages", []):
            for text in (page.get("text") or "").splitlines():
                text = text.strip()
                for key, pattern in patterns:
                    if match := re.fullmatch(pattern, text, re.I):
                        facts.append(dict(key=key, value=match[1]))
                        break
                if sizes := re.fullmatch(r"(?:外形尺寸|overall dimensions)\s*[:：]\s*([\d.]+)\s*[×x*]\s*([\d.]+)\s*[×x*]\s*([\d.]+)\s*mm", text, re.I):
                    facts.extend(dict(key=key, value=value) for key, value in zip(
                        ("length_mm", "width_mm", "height_mm"), sizes.groups()))
    return facts


def quick_summary(result: dict, *, diagnostics=None) -> dict:
    facts = result.get("ai", {}).get("facts", [])
    warnings = []
    summary = {}
    def rejected(key, reason):
        if diagnostics is not None:
            diagnostics.setdefault(reason, []).append(key)

    for fact in facts:
        if fact["key"] in {"tolerance", "drawing_number", "requirement"}:
            rejected(fact["key"], "not_cost_field")
    # 仅用文字层中带明确字段名和单位的数值交叉核对，不以局部标注补齐缺失尺寸。
    native = local_facts(result["documents"]) if facts and result.get("documents") else []

    def unique(key, label, numeric=False):
        values = set()
        for fact in facts:
            if fact["key"] != key:
                continue
            if fact.get("evidence_warning"):
                rejected(key, "invalid_evidence")
                continue
            value = fact["value"].strip()
            if numeric:
                value = _number(value, 10**12 if key == "area_mm2" else 10**6)
            if value:
                values.add(value)
            else:
                rejected(key, "invalid_value")
        if len(values) == 1:
            value = values.pop()
            if numeric and any(f["key"] == key and _number(f["value"], 10**12) not in (None, value)
                               for f in native):
                warnings.append(f"图纸文字与识别的{label}不一致，请人工核对")
                rejected(key, "text_conflict")
                return None
            return value
        if values:
            rejected(key, "multiple_values")
            warnings.append(f"图纸有多个{label}，请人工核对")

    geometry = result.get("geometry") or {}
    if geometry.get("preview_only") or geometry.get("units") != "mm":
        geometry = {}
    cad = result.get("cad_material", {}) if geometry else {}
    material = unique("material", "材料")
    if cad.get("name") and material and material.casefold() != cad["name"].casefold():
        warnings.append("图纸与模型材料不同，请核对牌号")
        summary["model_material"] = cad["name"][:200]
    summary["material"] = (material or cad.get("name") or "")[:200]
    for key, label in (("treatment", "表面处理"), ("heat_treatment", "热处理"), ("hardness", "硬度")):
        summary[key] = (unique(key, label) or "")[:500]

    dimensions = geometry.get("bounds") or []
    drawing = [unique(f"{axis}_mm", label, True)
               for axis, label in zip(("length", "width", "height"), "长宽高")]
    if len(dimensions) != 3:
        dimensions = drawing
    elif any(drawing):
        # 业务审核保留原图标注，工程算料仍使用模型包围盒，两者不拼接。
        summary["drawing_bounds"] = drawing
        if any(size and size != _number(bound) for size, bound in zip(drawing, dimensions)):
            warnings.append("图纸尺寸与模型包围盒不同，请核对方向和公差")
    dimensions = [_number(v) for v in dimensions]
    if any(dimensions):
        summary["bounds"] = dimensions
    if all(dimensions):
        stock, _ = apply_stock_rule({}, {"geometry": {"bounds": dimensions}}, 1)
        sizes = [_number(stock.get("stock_" + axis)) for axis in ("length", "width", "height")]
        if all(sizes):
            summary["stock_mm"] = sizes

    summary["diameter_mm"] = unique("diameter_mm", "成品外径", True)
    summary["area_mm2"] = _number(geometry.get("area_mm2"), 10**12) or unique("area_mm2", "表面积", True)
    summary["volume_mm3"] = _number(geometry.get("volume_mm3"), 10**18)
    summary["weight_kg"] = unique("weight_kg", "净重", True)
    density = _number(cad.get("density_kg_m3"), 100000)
    if density and (not material or material.casefold() == cad.get("name", "").casefold()):
        summary["density"] = _number(density / 1000, 100)
    if geometry and (summary.get("volume_mm3") or summary.get("area_mm2") or summary.get("bounds")):
        summary["has_geometry"] = True
    if result.get("ai", {}).get("status") in ("failed", "partial"):
        warnings.append("二维图纸未完整识别，请核对原图")
    elif result.get("ai", {}).get("warnings"):
        warnings.append("部分图纸标注需核对，请以原图为准")
    if result.get("geometry_fallback"):
        warnings.append("三维解析未成功，仅参考二维图纸")
    fields = {k: v for k, v in summary.items() if v}
    if fields and warnings:
        fields["warnings"] = warnings
    return fields
