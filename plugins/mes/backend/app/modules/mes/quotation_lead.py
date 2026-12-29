"""按数量档估算自然日交期。主档供工程报价保存，初审可调整。"""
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
    rows = cost.get("rows") or []
    if not rows:
        if line.unit_price is None or not (line.quoted_material or "").strip():
            return []
        # 直接填价和早期工时核价只有主档可供推算，不能把总价当成加工费。
        rows = [dict(quantity=str(line.quantity), costs={})]
    fields = {f["id"]: f for f in cost.get("fields_snapshot") or [f.model_dump() for f in default_fields()]}
    params = cost.get("parameters") or {}
    fx = Fraction(1) if currency == "CNY" else Fraction(str(exchange_rate or 0))
    estimates = []
    for index, row in enumerate(rows):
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
        if not cost.get("rows"):
            if cost.get("minutes") is not None:
                hours = Fraction(str(cost["minutes"])) * qty / 60
            else:
                missing.append("加工工时")
        groups = [(costs, qty)]
        for component in cost.get("components", []):
            child = component["rows"][0 if len(component["rows"]) == 1 else index]["costs"]
            groups.append((child, qty * Fraction(component["usage"])))
            if component.get("material"):
                fixed["采购材料"] = periods.purchase
            if Decimal(child.get("surface", component.get("parameters", {}).get("surface_rate_per_m2")) or 0):
                fixed["表面处理"] = periods.surface
            if Decimal(child.get("heat") or 0):
                fixed["热处理"] = periods.heat
        for costs, required in groups:
            for key, amount in costs.items():
                field = fields.get(key, {})
                if key in EXCLUDED or field.get("pricing") == "reference" or not Decimal(amount):
                    continue
                if not rates.get(key):
                    missing.append(field.get("name", "回厂精加工" if key == "finishing" else key))
                if not fx and "汇率" not in missing:
                    missing.append("汇率")
                if rates.get(key) and fx:
                    units = 1 if field.get("pricing") == "spread" else required
                    hours += Fraction(amount) * units * fx / Fraction(rates[key])
        missing = list(dict.fromkeys(missing))
        days = ceil(hours / 10)
        fixed_days = sum(fixed.values())
        # 缺少费率时保留已知工时和固定天数，交期为待核对的暂估值。
        estimates.append(dict(quantity=str(row["quantity"]), fixed=list(fixed), fixed_days=fixed_days,
                              suggested_days=max(1, days + fixed_days),
                              hours=None if missing else round(float(hours), 2),
                              machining_days=None if missing else days, missing=missing,
                              days=None if missing else days + fixed_days))
    return estimates
