"""核对明确的加工要求，只提醒，不自动添加费用。"""
import re

from .schemas import Operation, Specs


SURFACE = r"表面处理|阳极|氧化|喷涂|喷粉|喷砂|电镀|镀[锌镍铬金银]|钝化|anodi[sz]|plating|coating|passivat"
HEAT = r"热处理|淬火|回火|退火|调质|渗碳|氮化|heat\s*treat|harden|anneal"
INSERT = r"heli[ -]?coil|螺套|螺纹护套|螺纹嵌件|螺纹套|thread(?:ed)? insert"


def quote_alerts(specs: Specs, operations: list[Operation], analysis: dict) -> list[str]:
    ai = analysis.get("ai") or {}
    requirements = [("treatment", specs.treatment)]
    requirements.extend((fact.get("key"), fact.get("value")) for fact in ai.get("facts", []))
    required = set()
    for key, text in requirements:
        if key not in {"treatment", "heat_treatment", "requirement"}:
            continue
        for clause in re.split(r"[;；，,。\n]", text or ""):
            clause = clause.strip().lower()
            if not clause or re.search(r"^(?:无|无需|不用|不需|不做|免|no\b|none|n/?a\b|未注明|未指定|[-—])|[:：]\s*无$", clause):
                continue
            heat = re.search(HEAT, clause)
            if heat or key == "heat_treatment":
                required.add("热处理")
            if re.search(SURFACE, clause) or (key == "treatment" and not heat):
                required.add("表面处理")
            if re.search(INSERT, clause):
                required.add("螺套")

    alerts = []
    # 已进入逐项确认流程的要求由原有未覆盖提醒及人工绑定处理。
    reviewed = " ".join(ai.get("uncovered_requirements", []))
    for name, pattern in (("表面处理", SURFACE), ("热处理", HEAT), ("螺套", INSERT)):
        if name not in required or re.search(pattern, reviewed, re.I):
            continue
        if name == "螺套":
            if not any(re.search(INSERT, op.name, re.I) and re.search(r"安装|装配|旋入|压装|install", op.name, re.I) for op in operations):
                alerts.append("图纸涉及螺套，请确认仅加工底孔或需供货安装，核对采购费及安装工时。")
        elif not any(re.search(pattern, op.name, re.I) for op in operations):
            alerts.append(f"{name}要求未匹配到对应工序，请核对是否已另计费用。")
    for op in operations:
        if op.pricing_mode_code == "external":
            if op.external_rate == 0 and not op.external_minimum_unit:
                alerts.append(f"{op.name}外协费用为零，请核对单价。")
        elif op.unit_hours == 0:
            alerts.append(f"{op.name}工时为零，请核对是否漏计加工费。")
    return list(dict.fromkeys(alerts))
