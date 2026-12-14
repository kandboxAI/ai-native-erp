"""食材库存单位换算及采购计量规则。"""

import re
from decimal import ROUND_CEILING, Decimal

from .nutrition import round_purchase_kg_to_jin

PACKAGE_LABELS = {
    "piece": ("件", "个"), "pack": ("包",), "bag": ("袋",),
    "box": ("箱",), "box_small": ("盒",), "bottle": ("瓶",),
}
PACKAGE_UNIT_CODES = frozenset(PACKAGE_LABELS)
WEIGHT_TO_KG = {"kg": Decimal("1"), "jin": Decimal("0.5"), "g": Decimal("0.001")}
_WEIGHT = r"(?P<weight>[0-9]{1,6}(?:\.[0-9]{1,5})?)\s*(?P<unit>千克|公斤|kg|克|g|斤)"
_SPEC_CONVERSION = dict(zip(("千克", "公斤", "kg", "克", "g", "斤"),
    (Decimal("1"), Decimal("1"), Decimal("1"), Decimal("0.001"), Decimal("0.001"), Decimal("0.5"))))


def stock_unit_weight(unit_code: str, specification: str | None, measured_kg: Decimal | None) -> Decimal | None:
    if unit_code in WEIGHT_TO_KG:
        return WEIGHT_TO_KG[unit_code]
    if measured_kg is not None:
        return measured_kg
    if not specification or unit_code not in PACKAGE_LABELS:
        return None
    labels = "|".join(PACKAGE_LABELS[unit_code])
    text = specification.strip()
    match = re.fullmatch(rf"每(?:{labels})\s*{_WEIGHT}", text, flags=re.IGNORECASE)
    if not match:
        match = re.fullmatch(rf"{_WEIGHT}\s*[/／]\s*(?:{labels})", text, flags=re.IGNORECASE)
    if not match:
        return None
    weight = Decimal(match["weight"]) * _SPEC_CONVERSION[match["unit"].lower()]
    return weight if weight > 0 and weight == weight.quantize(Decimal("0.000001")) else None


def purchase_quantity(shortage_kg: Decimal, step_jin: Decimal, package_kg: Decimal | None) -> tuple[Decimal, Decimal]:
    if package_kg is None:
        return round_purchase_kg_to_jin(shortage_kg, step_jin)
    packages = (shortage_kg / package_kg).to_integral_value(rounding=ROUND_CEILING)
    kilograms = packages * package_kg
    return kilograms, kilograms * 2
