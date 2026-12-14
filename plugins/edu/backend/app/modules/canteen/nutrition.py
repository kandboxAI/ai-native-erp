"""WS/T 554—2017（15～17岁）营养计算与采购换算的纯函数。"""

from __future__ import annotations

from dataclasses import dataclass
from decimal import ROUND_CEILING, Decimal
from typing import Any


STANDARD_CODE = "WS/T 554-2017"
STANDARD_NAME = "学生餐营养指南"
AGE_GROUP = "15-17"
MEAL_ENERGY_RANGES = {
    "breakfast": (Decimal("0.25"), Decimal("0.30")),
    "lunch": (Decimal("0.35"), Decimal("0.40")),
    "dinner": (Decimal("0.30"), Decimal("0.35")),
}
NUTRIENT_KEYS = (
    "energy_kcal",
    "protein_g",
    "fat_g",
    "carbohydrate_g",
    "calcium_mg",
    "iron_mg",
    "zinc_mg",
    "vitamin_a_ug",
    "vitamin_b1_mg",
    "vitamin_b2_mg",
    "vitamin_c_mg",
    "dietary_fiber_g",
)

# 每人每天；能量与蛋白质按性别区分，其余按标准表中15～17岁数据。
DAILY_TARGETS = {
    "male": {
        "energy_kcal": Decimal("2900"), "protein_g": Decimal("75"), "calcium_mg": Decimal("800"),
        "iron_mg": Decimal("18"), "zinc_mg": Decimal("11.5"), "vitamin_a_ug": Decimal("820"),
        "vitamin_b1_mg": Decimal("1.6"), "vitamin_b2_mg": Decimal("1.6"), "vitamin_c_mg": Decimal("100"),
        "dietary_fiber_g": Decimal("25"),
    },
    "female": {
        "energy_kcal": Decimal("2350"), "protein_g": Decimal("60"), "calcium_mg": Decimal("800"),
        "iron_mg": Decimal("18"), "zinc_mg": Decimal("8.5"), "vitamin_a_ug": Decimal("630"),
        "vitamin_b1_mg": Decimal("1.3"), "vitamin_b2_mg": Decimal("1.3"), "vitamin_c_mg": Decimal("100"),
        "dietary_fiber_g": Decimal("25"),
    },
}
COMPLIANCE_MIN = {
    "energy_kcal": Decimal("0.90"),
    "protein_g": Decimal("0.80"),
    "calcium_mg": Decimal("0.80"),
    "iron_mg": Decimal("0.80"),
    "zinc_mg": Decimal("0.80"),
    "vitamin_a_ug": Decimal("0.80"),
    "vitamin_b1_mg": Decimal("0.80"),
    "vitamin_b2_mg": Decimal("0.80"),
    "vitamin_c_mg": Decimal("0.80"),
    "dietary_fiber_g": Decimal("0.80"),
}


def d(value: Any) -> Decimal:
    if value is None or value == "":
        return Decimal("0")
    return value if isinstance(value, Decimal) else Decimal(str(value))


def decimal_json(value: Decimal, places: str = "0.001") -> str:
    return str(value.quantize(Decimal(places)))


def weighted_daily_target(male_count: int, female_count: int) -> dict[str, Decimal]:
    total = male_count + female_count
    if total <= 0:
        return {key: Decimal("0") for key in NUTRIENT_KEYS}
    result: dict[str, Decimal] = {}
    for key in NUTRIENT_KEYS:
        if key == "fat_g" or key == "carbohydrate_g":
            result[key] = Decimal("0")
            continue
        result[key] = (
            d(DAILY_TARGETS["male"].get(key)) * male_count
            + d(DAILY_TARGETS["female"].get(key)) * female_count
        ) / total
    return result


def day_student_target(day: dict[str, Any], *, served_meals_only: bool = False) -> dict[str, Decimal]:
    meals = [meal for meal in day.get("meals", [])
             if int(meal.get("student_male_count", 0)) + int(meal.get("student_female_count", 0)) > 0]
    if not served_meals_only:
        meal = next(iter(meals), {})
        return weighted_daily_target(int(meal.get("student_male_count", 0)), int(meal.get("student_female_count", 0)))
    target = {key: Decimal("0") for key in NUTRIENT_KEYS}
    shares = Decimal("0")
    for meal in meals:
        low, high = MEAL_ENERGY_RANGES[meal["meal_type"]]
        share = (low + high) / 2
        daily = weighted_daily_target(meal["student_male_count"], meal["student_female_count"])
        shares += share
        for key in NUTRIENT_KEYS:
            target[key] += daily[key] * share
    # 三餐完整供餐按全天目标；仅供部分餐次时只承担所供餐次的参考份额。
    if {meal["meal_type"] for meal in meals} == set(MEAL_ENERGY_RANGES):
        return {key: value / shares for key, value in target.items()}
    return target


def recipe_nutrients(ingredients: list[dict[str, Any]]) -> tuple[dict[str, Decimal], list[str]]:
    totals = {key: Decimal("0") for key in NUTRIENT_KEYS}
    missing: list[str] = []
    for ingredient in ingredients:
        grams = d(ingredient.get("net_quantity_g"))
        profile = ingredient.get("profile") or {}
        if not profile.get("is_nutrition_complete"):
            missing.append(str(ingredient.get("item_name") or ingredient.get("item_id")))
            continue
        factor = grams / Decimal("100")
        for key in NUTRIENT_KEYS:
            totals[key] += d(profile.get(key)) * factor
    return totals, sorted(set(missing))


def gross_purchase_kg(net_grams: Decimal, edible_rate: Decimal, loss_rate: Decimal) -> Decimal:
    if edible_rate <= 0:
        raise ValueError("可食率必须大于0")
    return (net_grams / Decimal("1000")) / edible_rate * (Decimal("1") + loss_rate)


def round_purchase_kg_to_jin(quantity_kg: Decimal, rounding_jin: Decimal) -> tuple[Decimal, Decimal]:
    raw_jin = quantity_kg * Decimal("2")
    step = rounding_jin if rounding_jin > 0 else Decimal("0.5")
    rounded_jin = (raw_jin / step).to_integral_value(rounding=ROUND_CEILING) * step
    return rounded_jin / Decimal("2"), rounded_jin


def meal_target(daily: dict[str, Decimal], meal_type: str) -> dict[str, Decimal]:
    low, high = MEAL_ENERGY_RANGES[meal_type]
    midpoint = (low + high) / Decimal("2")
    return {key: value * midpoint for key, value in daily.items()}


def compliance(actual: dict[str, Decimal], target: dict[str, Decimal], *, meal_type: str | None = None) -> dict[str, Any]:
    items: dict[str, Any] = {}
    passed = True
    for key, minimum in COMPLIANCE_MIN.items():
        target_value = target.get(key, Decimal("0"))
        if target_value <= 0:
            continue
        ratio = actual.get(key, Decimal("0")) / target_value
        upper = Decimal("1.10") if key == "energy_kcal" else (Decimal("1.20") if key == "protein_g" else None)
        if key == "energy_kcal" and meal_type:
            low, high = MEAL_ENERGY_RANGES[meal_type]
            midpoint = (low + high) / 2
            minimum, upper = low / midpoint, high / midpoint
        ok = ratio >= minimum and (upper is None or ratio <= upper)
        passed = passed and ok
        items[key] = {
            "actual": decimal_json(actual.get(key, Decimal("0"))),
            "target": decimal_json(target_value),
            "ratio": decimal_json(ratio, "0.0001"),
            "passed": ok,
        }
    energy = actual.get("energy_kcal", Decimal("0"))
    if energy > 0:
        fat_ratio = actual.get("fat_g", Decimal("0")) * Decimal("9") / energy
        carbohydrate_ratio = actual.get("carbohydrate_g", Decimal("0")) * Decimal("4") / energy
        macro_ok = Decimal("0.20") <= fat_ratio <= Decimal("0.30") and Decimal("0.50") <= carbohydrate_ratio <= Decimal("0.65")
        items["fat_energy_ratio"] = {"actual": decimal_json(fat_ratio, "0.0001"), "min": "0.20", "max": "0.30", "passed": Decimal("0.20") <= fat_ratio <= Decimal("0.30")}
        items["carbohydrate_energy_ratio"] = {"actual": decimal_json(carbohydrate_ratio, "0.0001"), "min": "0.50", "max": "0.65", "passed": Decimal("0.50") <= carbohydrate_ratio <= Decimal("0.65")}
        passed = passed and macro_ok
    if meal_type:
        low, high = MEAL_ENERGY_RANGES[meal_type]
        items["meal_energy_share"] = {"min": str(low), "max": str(high)}
    return {"passed": passed, "items": items}


@dataclass(frozen=True)
class SlotRule:
    count: int
    selection_ratio: Decimal


SLOT_RULES = {
    "breakfast": {"breakfast": SlotRule(5, Decimal("0.4"))},
    "lunch": {
        "staple": SlotRule(1, Decimal("1")),
        "big_meat": SlotRule(2, Decimal("0.5")),
        "secondary_meat": SlotRule(4, Decimal("0.25")),
        "vegetable": SlotRule(2, Decimal("0.5")),
        "soup": SlotRule(1, Decimal("1")),
    },
    "dinner": {
        "staple": SlotRule(1, Decimal("1")),
        "big_meat": SlotRule(2, Decimal("0.5")),
        "secondary_meat": SlotRule(4, Decimal("0.25")),
        "vegetable": SlotRule(2, Decimal("0.5")),
        "soup": SlotRule(1, Decimal("1")),
    },
}


def standard_payload() -> dict[str, Any]:
    return {
        "code": STANDARD_CODE,
        "name": STANDARD_NAME,
        "age_group": AGE_GROUP,
        "daily_targets": {
            gender: {key: str(value) for key, value in values.items()}
            for gender, values in DAILY_TARGETS.items()
        },
        "meal_energy_ranges": {key: [str(value[0]), str(value[1])] for key, value in MEAL_ENERGY_RANGES.items()},
        "fat_energy_ratio": ["0.20", "0.30"],
        "carbohydrate_energy_ratio": ["0.50", "0.65"],
        "source_url": "https://www.nhc.gov.cn/wjw/yingyang/201708/e8a131882d2c4a8c95f10a8b7b5fe662.shtml",
    }
