"""人工核价交期估算。只给出建议，不写入最终交期或改变报价。"""
from decimal import Decimal
from fractions import Fraction
from math import ceil

from .cnc.rules import FixedLeadDays
from .manual_fields import default_fields

EXCLUDED = {"material", "surface", "heat", "casting", "tooling", "third_inspection", "other"}


def lead_rates(config):
    """优先采用核价列费率，只有唯一同名的在用加工工艺才可作为后备。"""
    by_name = {}
    for process in config.processes:
        if process.is_active and process.hourly_rate:
            by_name.setdefault(process.name.strip(), []).append(process.hourly_rate)
    result = {}
    for key, name, rate in [(f.id, f.name, f.hourly_rate) for f in config.manual_fields if f.is_active] + [
        ("finishing", "回厂精加工", None)
    ]:
        matches = by_name.get(name, [])
        value = rate or (matches[0] if len(matches) == 1 else None)
        if value and key not in EXCLUDED:
            result[key] = str(value)
    return result


def treatment(value):
    return (value or "").strip().lower() not in {"", "-", "—", "/", "无", "无需", "无要求", "无处理", "不需要", "none", "n/a"}


def estimate_lead(line, currency, exchange_rate, rates, periods: FixedLeadDays | None = None):
    periods = periods or FixedLeadDays()
    cost = line.manual_cost or {}
    if cost.get("mode") not in {"process", "casting"}:
        return []
    fields = {f["id"]: f for f in cost.get("fields_snapshot") or [f.model_dump() for f in default_fields()]}
    params = cost.get("parameters") or {}
    fx = Fraction(1) if currency == "CNY" else Fraction(str(exchange_rate or 0))
    estimates = []
    for row in cost["rows"]:
        qty = Fraction(row["quantity"])
        costs = row["costs"]
        fixed = {}
        if (line.quoted_material or "").strip() or cost.get("additional_materials"):
            fixed["采购材料"] = periods.purchase
        surface = costs.get("surface", params.get("surface_rate_per_m2"))
        if treatment(line.surface_treatment) or Decimal(surface or 0) > 0:
            fixed["表面处理"] = periods.surface
        if treatment(line.heat_treatment) or Decimal(costs.get("heat") or 0) > 0:
            fixed["热处理"] = periods.heat
        hours, missing = Fraction(0), []
        for key, amount in costs.items():
            field = fields.get(key, {})
            if key in EXCLUDED or field.get("pricing") == "reference" or not Decimal(amount):
                continue
            if not rates.get(key):
                missing.append(field.get("name", "回厂精加工" if key == "finishing" else key))
            if not fx and "汇率" not in missing:
                missing.append("汇率")
            if rates.get(key) and fx:
                units = 1 if field.get("pricing") == "spread" else qty
                hours += Fraction(amount) * units * fx / Fraction(rates[key])
        days = ceil(hours / 10)
        fixed_days = sum(fixed.values())
        estimates.append(dict(quantity=str(row["quantity"]), fixed=list(fixed), fixed_days=fixed_days,
                              hours=None if missing else round(float(hours), 2),
                              machining_days=None if missing else days, missing=missing,
                              days=None if missing else days + fixed_days))
    return estimates
