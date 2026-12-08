"""Deterministic nutrition optimizer for canteen menu snapshots.

Recipe changes stay inside the same meal, slot and audience. Ratio transfers
stay inside the same group, so the configured total serving ratio is preserved.
Procurement and final nutrition figures are recalculated by ``CanteenService``.
"""

from __future__ import annotations

from collections import Counter, OrderedDict, defaultdict
from collections.abc import Callable
from copy import deepcopy
from decimal import Decimal
from typing import Any
from uuid import UUID

from .models import CanRecipe
from .nutrition import MEAL_ENERGY_RANGES, NUTRIENT_KEYS, d, day_student_target, decimal_json, meal_target
from .schemas import PlanGenerate


ALGORITHM_VERSION = "nutrition-beam-search-v6"
RATIO_STEPS = (Decimal("0.05"), Decimal("0.01"), Decimal("0.005"))
MIN_SELECTION_RATIO = Decimal("0.005")
BEAM_WIDTH = 12
BEAM_DEPTH = 3
MAX_CANDIDATES_PER_DISH = 10
MAX_RATIO_MOVES_PER_STEP = 40
MAX_CACHED_SCORES = 4096
PORTION_STEPS = (Decimal("0.10"), Decimal("0.02"))
MIN_PORTION_FACTOR = Decimal("0.50")
MAX_PORTION_FACTOR = Decimal("1.50")
MAX_GENERATION_PASSES = 4
MAX_REFINED_CANDIDATES = 3


class OptimizationCancelled(Exception):
    """The owning task stopped; no further CPU search should continue."""

NUTRIENT_BOUNDS: dict[str, tuple[Decimal, Decimal | None, Decimal]] = {
    "energy_kcal": (Decimal("0.90"), Decimal("1.10"), Decimal("10")),
    "protein_g": (Decimal("0.80"), Decimal("1.20"), Decimal("6")),
    "calcium_mg": (Decimal("0.80"), None, Decimal("7")),
    "iron_mg": (Decimal("0.80"), None, Decimal("4")),
    "zinc_mg": (Decimal("0.80"), None, Decimal("3")),
    "vitamin_a_ug": (Decimal("0.80"), None, Decimal("3")),
    "vitamin_b1_mg": (Decimal("0.80"), None, Decimal("3")),
    "vitamin_b2_mg": (Decimal("0.80"), None, Decimal("3")),
    "vitamin_c_mg": (Decimal("0.80"), None, Decimal("4")),
    "dietary_fiber_g": (Decimal("0.80"), None, Decimal("4")),
}


def _meal_matches(recipe: CanRecipe, meal_type: str) -> bool:
    return recipe.meal_type in (meal_type, "all") or (
        meal_type in ("lunch", "dinner") and recipe.meal_type == "lunch_dinner"
    )


def _audience_matches(recipe: CanRecipe, audience: str) -> bool:
    return recipe.target_group == "both" or (
        audience != "both" and recipe.target_group == audience
    )


def meal_energy_capacity_issues(menu, recipes, details_by_id):
    """Prove energy impossibility with optimistic upper bounds, never with search failure.

    Ratios may move within a slot/audience group. Let every serving in that group
    use its highest-energy recipe (even allowing repeats), at the largest portion.
    This deliberately overestimates what the real distinct-dish search can supply.
    """
    issues = []
    for day in menu:
        for meal in day.get("meals", []):
            male, female = int(meal.get("student_male_count", 0)), int(meal.get("student_female_count", 0))
            if male + female <= 0:
                continue
            groups = defaultdict(list)
            for dish in meal.get("dishes", []):
                if dish.get("audience", "both") in ("student", "both"):
                    groups[(dish["slot_type"], dish.get("audience", "both"))].append(dish)
            upper, servings = Decimal("0"), Decimal("0")
            for (slot, audience), dishes in groups.items():
                total = sum((d(dish.get("selection_ratio")) for dish in dishes), Decimal("0"))
                energies = [d(dish.get("nutrition_per_serving", {}).get("energy_kcal"))
                            / (d(dish.get("portion_factor", "1")) or Decimal("1")) for dish in dishes]
                energies.extend(d(details_by_id[recipe.id]["nutrition_per_serving"].get("energy_kcal"))
                                for recipe in recipes if recipe.id in details_by_id and recipe.slot_type == slot
                                and _meal_matches(recipe, meal["meal_type"]) and _audience_matches(recipe, audience))
                upper += total * max(energies, default=Decimal("0")) * MAX_PORTION_FACTOR
                servings += total
            target = day_student_target({"meals": [meal]})
            required = target["energy_kcal"] * MEAL_ENERGY_RANGES[meal["meal_type"]][0]
            if upper < required:
                issues.append({"date": day["date"], "meal_type": meal["meal_type"],
                               "servings": servings, "maximum_energy_kcal": upper, "minimum_energy_kcal": required})
    return issues


def _day_actual(day: dict[str, Any], *, served_meals_only: bool = False) -> tuple[dict[str, Decimal], dict[str, Decimal]]:
    actual = {key: Decimal("0") for key in NUTRIENT_KEYS}
    target = day_student_target(day, served_meals_only=served_meals_only)
    for meal in day.get("meals", []):
        students = int(meal.get("student_male_count", 0)) + int(
            meal.get("student_female_count", 0)
        )
        if students <= 0:
            continue
        for dish in meal.get("dishes", []):
            ratio = d(dish.get("student_servings")) / Decimal(students)
            nutrients = dish.get("nutrition_per_serving") or {}
            for key in NUTRIENT_KEYS:
                actual[key] += d(nutrients.get(key)) * ratio
    return actual, target


def _evaluate_actual(actual, target, *, meal_type=None):
    penalty = Decimal("0")
    issues: list[dict[str, str]] = []
    for key, (low, high, weight) in NUTRIENT_BOUNDS.items():
        if key == "energy_kcal" and meal_type:
            meal_low, meal_high = MEAL_ENERGY_RANGES[meal_type]
            midpoint = (meal_low + meal_high) / 2
            low, high = meal_low / midpoint, meal_high / midpoint
        target_value = target.get(key, Decimal("0"))
        if target_value <= 0:
            continue
        actual_value = actual.get(key, Decimal("0"))
        ratio = actual_value / target_value
        if ratio < low:
            penalty += weight * ((low - ratio) / low) ** 2
            issues.append(
                {
                    "key": key,
                    "direction": "low",
                    "actual": decimal_json(actual_value),
                    "limit": decimal_json(target_value * low),
                }
            )
        elif high is not None and ratio > high:
            penalty += weight * ((ratio - high) / high) ** 2
            issues.append(
                {
                    "key": key,
                    "direction": "high",
                    "actual": decimal_json(actual_value),
                    "limit": decimal_json(target_value * high),
                }
            )

    energy = actual.get("energy_kcal", Decimal("0"))
    if energy <= 0:
        penalty += Decimal("100")
    else:
        macro_values = (
            (
                "fat_energy_ratio",
                actual.get("fat_g", Decimal("0")) * Decimal("9") / energy,
                Decimal("0.20"),
                Decimal("0.30"),
                Decimal("8"),
            ),
            (
                "carbohydrate_energy_ratio",
                actual.get("carbohydrate_g", Decimal("0")) * Decimal("4") / energy,
                Decimal("0.50"),
                Decimal("0.65"),
                Decimal("8"),
            ),
        )
        for key, value, low, high, weight in macro_values:
            if value < low:
                penalty += weight * ((low - value) / low) ** 2
                issues.append(
                    {
                        "key": key,
                        "direction": "low",
                        "actual": decimal_json(value),
                        "limit": decimal_json(low),
                    }
                )
            elif value > high:
                penalty += weight * ((value - high) / high) ** 2
                issues.append(
                    {
                        "key": key,
                        "direction": "high",
                        "actual": decimal_json(value),
                        "limit": decimal_json(high),
                    }
                )
    return {
        "passed": not issues,
        "failed_count": len(issues),
        "penalty": penalty,
        "issues": issues,
    }


def nutrition_evaluation(day: dict[str, Any], *, include_meals: bool = False) -> dict[str, Any]:
    """Score the same daily and optional meal constraints used by the saved nutrition report."""
    student_meals = [meal for meal in day.get("meals", [])
                     if int(meal.get("student_male_count", 0)) + int(meal.get("student_female_count", 0)) > 0]
    if not student_meals:
        return {"passed": True, "failed_count": 0, "penalty": Decimal("0"), "issues": []}
    actual, target = _day_actual(day, served_meals_only=include_meals)
    result = _evaluate_actual(actual, target)
    if include_meals:
        for meal in student_meals:
            actual, daily_target = _day_actual({"meals": [meal]})
            evaluation = _evaluate_actual(actual, meal_target(daily_target, meal["meal_type"]), meal_type=meal["meal_type"])
            result["penalty"] += evaluation["penalty"]
            result["issues"].extend({**issue, "meal_type": meal["meal_type"]} for issue in evaluation["issues"])
        result["failed_count"] = len(result["issues"])
        result["passed"] = not result["issues"]
    return result


def nutrition_penalty(day: dict[str, Any]) -> Decimal:
    """Return weighted nutrition distance; zero means all rules pass."""
    return nutrition_evaluation(day)["penalty"]


def _refresh_servings(meal: dict[str, Any], dish: dict[str, Any]) -> None:
    ratio = d(dish.get("selection_ratio"))
    audience = dish.get("audience", "both")
    student_count = int(meal.get("student_male_count", 0)) + int(
        meal.get("student_female_count", 0)
    )
    staff_count = int(meal.get("staff_count", 0))
    dish["student_servings"] = decimal_json(
        Decimal(student_count) * ratio
        if audience in ("student", "both")
        else Decimal("0")
    )
    dish["staff_servings"] = decimal_json(
        Decimal(staff_count) * ratio
        if audience in ("staff", "both")
        else Decimal("0")
    )


def _replace_dish(
    meal: dict[str, Any],
    dish: dict[str, Any],
    recipe: CanRecipe,
    detail: dict[str, Any],
    cost: Decimal | None,
) -> None:
    portion_factor = d(dish.get("portion_factor", "1"))
    dish.update(
        {
            "recipe_id": str(recipe.id),
            "recipe_name": recipe.recipe_name,
            "estimated_unit_cost": (
                decimal_json(cost, "0.01") if cost is not None else None
            ),
            "nutrition_per_serving": detail["nutrition_per_serving"],
            "ingredients": [
                {
                    "item_id": line["item_id"],
                    "item_name": line["item_name"],
                    "net_quantity_g": line["net_quantity_g"],
                }
                for line in detail["ingredients"]
            ],
        }
    )
    dish["portion_factor"] = "1.00"
    resize_dish(dish, portion_factor)
    _refresh_servings(meal, dish)


def resize_dish(dish: dict[str, Any], factor: Decimal) -> None:
    """Scale a frozen per-serving formula and its nutrients together, never the recipe library."""
    previous = d(dish.get("portion_factor", "1"))
    multiplier = factor / previous
    dish["portion_factor"] = decimal_json(factor, "0.00")
    if multiplier == 1:
        return
    dish["nutrition_per_serving"] = {
        key: decimal_json(d(value) * multiplier, "0.000000001")
        for key, value in (dish.get("nutrition_per_serving") or {}).items()
    }
    dish["ingredients"] = [
        {**line, "net_quantity_g": decimal_json(d(line["net_quantity_g"]) * multiplier, "0.000000001")}
        for line in dish.get("ingredients", [])
    ]
    if dish.get("estimated_unit_cost") is not None:
        dish["estimated_unit_cost"] = decimal_json(d(dish["estimated_unit_cost"]) * multiplier, "0.000000001")


def _day_cost(day: dict[str, Any]) -> Decimal:
    total = Decimal("0")
    for meal in day.get("meals", []):
        for dish in meal.get("dishes", []):
            unit_cost = dish.get("estimated_unit_cost")
            if unit_cost is None:
                return Decimal("999999999")
            servings = d(dish.get("student_servings")) + d(dish.get("staff_servings"))
            total += d(unit_cost) * servings
    return total


def _flat_dishes(day: dict[str, Any]) -> list[dict[str, Any]]:
    return [dish for meal in day.get("meals", []) for dish in meal.get("dishes", [])]


def _deviation(day: dict[str, Any], baseline: dict[str, Any]) -> tuple[int, Decimal]:
    current = _flat_dishes(day)
    original = _flat_dishes(baseline)
    recipe_changes = sum(
        left.get("recipe_id") != right.get("recipe_id")
        for left, right in zip(current, original, strict=False)
    )
    ratio_changes = sum(
        abs(d(left.get("selection_ratio")) - d(right.get("selection_ratio")))
        for left, right in zip(current, original, strict=False)
    )
    return recipe_changes, ratio_changes


def _objective(
    day: dict[str, Any], usage: Counter[str], baseline: dict[str, Any], *, include_meals: bool = False
) -> tuple[int, Decimal, int, Decimal, int, Decimal]:
    evaluation = nutrition_evaluation(day, include_meals=include_meals)
    recipe_changes, ratio_changes = _deviation(day, baseline)
    repetition = sum(usage[dish["recipe_id"]] for dish in _flat_dishes(day))
    return (
        evaluation["failed_count"],
        evaluation["penalty"],
        recipe_changes,
        ratio_changes,
        repetition,
        _day_cost(day),
    )


def _signature(day: dict[str, Any]) -> tuple[tuple[str, str, str], ...]:
    return tuple(
        (dish["recipe_id"], str(dish.get("selection_ratio", "0")), str(dish.get("portion_factor", "1")))
        for dish in _flat_dishes(day)
    )


def _copy_changes(day: dict[str, Any], meal_index: int, *dish_indexes: int) -> dict[str, Any]:
    """Copy only the path being edited; nutrition and ingredient snapshots are read-only."""
    trial = {**day, "meals": list(day["meals"])}
    meal = {**day["meals"][meal_index], "dishes": list(day["meals"][meal_index]["dishes"])}
    trial["meals"][meal_index] = meal
    for index in dish_indexes:
        meal["dishes"][index] = dict(meal["dishes"][index])
    return trial


def _cached_objective(usage: Counter[str], baseline: dict[str, Any], *, prefer_cost: bool = False,
                      include_meals=None, cancelled=None):
    # Snapshots can contain older nutrients for a recipe. Include actual inputs,
    # not just recipe IDs, so a current replacement never reuses a historical score.
    cache = OrderedDict()
    nutrient_snapshots = {}
    empty_nutrients = {}
    def nutrient_key(dish):
        values = dish.get("nutrition_per_serving")
        if values is None:
            values = empty_nutrients
        identity = id(values)
        if identity not in nutrient_snapshots:
            if len(nutrient_snapshots) >= MAX_CACHED_SCORES:
                nutrient_snapshots.pop(next(iter(nutrient_snapshots)))
            nutrient_snapshots[identity] = (values, tuple(values.get(k) for k in NUTRIENT_KEYS))
        return nutrient_snapshots[identity][1]
    def score(day):
        if cancelled and cancelled():
            raise OptimizationCancelled()
        key = tuple((dish["recipe_id"], str(dish.get("selection_ratio")),
                     str(dish.get("student_servings")), str(dish.get("staff_servings")),
                     str(dish.get("estimated_unit_cost")),
                     nutrient_key(dish))
                    for dish in _flat_dishes(day))
        if key not in cache:
            objective = _objective(day, usage, baseline, include_meals=prefer_cost if include_meals is None else include_meals)
            cache[key] = (objective[:2] + (objective[-1],) + objective[2:-1]
                          if prefer_cost else objective)
            if len(cache) > MAX_CACHED_SCORES:
                cache.popitem(last=False)
        else:
            cache.move_to_end(key)
        return cache[key]
    return score


def _eligible_candidates(
    meal: dict[str, Any],
    dish: dict[str, Any],
    recipes: list[CanRecipe],
    details_by_id: dict[UUID, dict[str, Any]],
    costs: dict[UUID, Decimal | None],
    usage: Counter[str],
    candidate_score=None,
) -> list[CanRecipe]:
    used_in_group = {
        value["recipe_id"]
        for value in meal.get("dishes", [])
        if value is not dish
        and value.get("slot_type") == dish.get("slot_type")
        and value.get("audience", "both") == dish.get("audience", "both")
    }
    candidates = [
        recipe
        for recipe in recipes
        if str(recipe.id) != dish["recipe_id"]
        and str(recipe.id) not in used_in_group
        and recipe.id in details_by_id
        and costs.get(recipe.id) is not None
        and recipe.slot_type == dish.get("slot_type")
        and _meal_matches(recipe, meal["meal_type"])
        and _audience_matches(recipe, dish.get("audience", "both"))
    ]
    candidates.sort(
        key=lambda recipe: (
            candidate_score(recipe) if candidate_score else (),
            usage[str(recipe.id)],
            costs[recipe.id],
            recipe.sort_no,
            recipe.recipe_name,
        )
    )
    return candidates[:MAX_CANDIDATES_PER_DISH]


def _recipe_search(
    day: dict[str, Any],
    recipes: list[CanRecipe],
    details_by_id: dict[UUID, dict[str, Any]],
    costs: dict[UUID, Decimal | None],
    usage: Counter[str],
    baseline: dict[str, Any],
    score=None,
    *, generation: bool = False, stop_when_passed: bool = False,
) -> tuple[list[dict[str, Any]], int]:
    """Use a bounded beam so useful multi-step changes can cross a local valley."""
    score = score or _cached_objective(usage, baseline)
    best = day
    best_score = score(best)
    beam = [day]
    seen = {_signature(day)}
    alternative_recipe_ids: set[str] = set()
    for _depth in range(BEAM_DEPTH):
        generated: list[dict[str, Any]] = []
        for state in beam:
            for meal_index, meal in enumerate(state.get("meals", [])):
                for dish_index, dish in enumerate(meal.get("dishes", [])):
                    def candidate_score(recipe):
                        trial = _copy_changes(state, meal_index, dish_index)
                        _replace_dish(trial["meals"][meal_index], trial["meals"][meal_index]["dishes"][dish_index],
                                      recipe, details_by_id[recipe.id], costs.get(recipe.id))
                        return score(trial)
                    candidates = _eligible_candidates(
                        meal, dish, recipes, details_by_id, costs, usage,
                        candidate_score=candidate_score if generation else None,
                    )
                    alternative_recipe_ids.update(str(recipe.id) for recipe in candidates)
                    for recipe in candidates:
                        trial = _copy_changes(state, meal_index, dish_index)
                        trial_meal = trial["meals"][meal_index]
                        trial_dish = trial_meal["dishes"][dish_index]
                        _replace_dish(
                            trial_meal,
                            trial_dish,
                            recipe,
                            details_by_id[recipe.id],
                            costs.get(recipe.id),
                        )
                        signature = _signature(trial)
                        if signature in seen:
                            continue
                        seen.add(signature)
                        generated.append(trial)
                        trial_score = score(trial)
                        if trial_score < best_score:
                            best = trial
                            best_score = trial_score
        if not generated:
            break
        generated.sort(key=score)
        beam = generated[:BEAM_WIDTH]
        if best_score[0] == 0 and (not generation or stop_when_passed):
            break
    choices: dict[tuple[tuple[str, str, str], ...], dict[str, Any]] = {
        _signature(value): value for value in [best, *beam]
    }
    ranked = sorted(
        choices.values(), key=score
    )
    return ranked[:BEAM_WIDTH], len(alternative_recipe_ids)


def _ratio_groups(day: dict[str, Any]) -> list[tuple[int, list[int]]]:
    result: list[tuple[int, list[int]]] = []
    for meal_index, meal in enumerate(day.get("meals", [])):
        groups: dict[tuple[str, str], list[int]] = {}
        for dish_index, dish in enumerate(meal.get("dishes", [])):
            key = (dish.get("slot_type", ""), dish.get("audience", "both"))
            groups.setdefault(key, []).append(dish_index)
        result.extend(
            (meal_index, indexes) for indexes in groups.values() if len(indexes) > 1
        )
    return result


def _has_ratio_move(day: dict[str, Any]) -> bool:
    step = RATIO_STEPS[-1]
    for meal_index, indexes in _ratio_groups(day):
        dishes = day["meals"][meal_index]["dishes"]
        for donor_index in indexes:
            for receiver_index in indexes:
                if donor_index == receiver_index:
                    continue
                if (
                    d(dishes[donor_index]["selection_ratio"]) - step
                    >= MIN_SELECTION_RATIO
                    and d(dishes[receiver_index]["selection_ratio"]) + step
                    <= Decimal("1")
                ):
                    return True
    return False


def _refine_ratios(
    day: dict[str, Any], usage: Counter[str], baseline: dict[str, Any], score=None, *, stop_when_passed=False
) -> dict[str, Any]:
    score = score or _cached_objective(usage, baseline)
    current = day
    for step in RATIO_STEPS:
        for _move in range(MAX_RATIO_MOVES_PER_STEP):
            if stop_when_passed and score(current)[0] == 0:
                return current
            best: dict[str, Any] | None = None
            best_objective = score(current)
            for meal_index, indexes in _ratio_groups(current):
                meal = current["meals"][meal_index]
                for donor_index in indexes:
                    for receiver_index in indexes:
                        if donor_index == receiver_index:
                            continue
                        donor_ratio = d(meal["dishes"][donor_index]["selection_ratio"])
                        receiver_ratio = d(
                            meal["dishes"][receiver_index]["selection_ratio"]
                        )
                        if donor_ratio - step < MIN_SELECTION_RATIO:
                            continue
                        if receiver_ratio + step > Decimal("1"):
                            continue
                        trial = _copy_changes(current, meal_index, donor_index, receiver_index)
                        trial_meal = trial["meals"][meal_index]
                        trial_donor = trial_meal["dishes"][donor_index]
                        trial_receiver = trial_meal["dishes"][receiver_index]
                        trial_donor["selection_ratio"] = decimal_json(
                            donor_ratio - step, "0.0001"
                        )
                        trial_receiver["selection_ratio"] = decimal_json(
                            receiver_ratio + step, "0.0001"
                        )
                        _refresh_servings(trial_meal, trial_donor)
                        _refresh_servings(trial_meal, trial_receiver)
                        objective = score(trial)
                        if objective < best_objective:
                            best = trial
                            best_objective = objective
            if best is None:
                break
            current = best
    return current


def _changed_dish_count(day: dict[str, Any], baseline: dict[str, Any]) -> int:
    return sum(
        left.get("recipe_id") != right.get("recipe_id")
        or d(left.get("selection_ratio")) != d(right.get("selection_ratio"))
        or d(left.get("portion_factor", "1")) != d(right.get("portion_factor", "1"))
        for left, right in zip(_flat_dishes(day), _flat_dishes(baseline), strict=False)
    )


def _refine_portions(day: dict[str, Any], score, *, stop_when_passed=False) -> dict[str, Any]:
    current = day
    for step in PORTION_STEPS:
        for _ in range(MAX_RATIO_MOVES_PER_STEP):
            if stop_when_passed and score(current)[0] == 0:
                return current
            best, best_score = current, score(current)
            for meal_index, meal in enumerate(current.get("meals", [])):
                for dish_index, dish in enumerate(meal.get("dishes", [])):
                    for direction in (-1, 1):
                        factor = d(dish.get("portion_factor", "1")) + direction * step
                        if not MIN_PORTION_FACTOR <= factor <= MAX_PORTION_FACTOR:
                            continue
                        trial = _copy_changes(current, meal_index, dish_index)
                        resize_dish(trial["meals"][meal_index]["dishes"][dish_index], factor)
                        if score(trial) < best_score:
                            best, best_score = trial, score(trial)
            if best is current:
                break
            current = best
    return current


def optimize_menu(
    menu: list[dict[str, Any]],
    recipes: list[CanRecipe],
    details_by_id: dict[UUID, dict[str, Any]],
    costs: dict[UUID, Decimal | None],
    payload: PlanGenerate,
    *,
    target_dates: set[str] | None = None,
    on_progress: Callable[[int, int, str], None] | None = None,
    generation: bool = False,
    cancelled: Callable[[], bool] | None = None,
    reduce_cost: bool | None = None,
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Optimize selected dates and return the menu plus diagnostics."""
    budget = d(getattr(payload, "budget_amount", None))
    optimized = deepcopy(menu)
    usage = Counter(dish["recipe_id"] for day in optimized for dish in _flat_dishes(day))
    total_moves = 0
    changed_dates: list[str] = []
    diagnostics: list[dict[str, Any]] = []
    total_days = sum(target_dates is None or day["date"] in target_dates for day in optimized)

    for day_index, day in enumerate(optimized):
        if cancelled and cancelled():
            raise OptimizationCancelled()
        if target_dates is not None and day["date"] not in target_dates:
            continue
        baseline = day
        if on_progress:
            on_progress(len(diagnostics), total_days, day["date"])
        before = nutrition_evaluation(baseline, include_meals=generation)
        for recipe_id in (dish["recipe_id"] for dish in _flat_dishes(baseline)):
            usage[recipe_id] -= 1

        alternative_count = 0
        ratio_adjustable = _has_ratio_move(day)
        cost_pressure = generation and (reduce_cost if reduce_cost is not None else (
            budget <= 0 or sum(_day_cost(value) for value in optimized) > budget
        ))
        stop_when_passed = generation and not cost_pressure
        score = _cached_objective(usage, baseline, prefer_cost=cost_pressure,
                                  include_meals=generation, cancelled=cancelled)
        for _ in range(MAX_GENERATION_PASSES if generation else 1):
            if score(day)[0] == 0 and (not generation or stop_when_passed):
                break
            recipe_candidates, count = _recipe_search(
                day, recipes, details_by_id, costs, usage, baseline, score,
                generation=generation, stop_when_passed=stop_when_passed,
            )
            alternative_count = max(alternative_count, count)
            refined_candidates = []
            for candidate in (recipe_candidates[:MAX_REFINED_CANDIDATES] if generation else recipe_candidates):
                candidate = _refine_ratios(candidate, usage, baseline, score, stop_when_passed=stop_when_passed)
                if generation:
                    candidate = _refine_portions(candidate, score, stop_when_passed=stop_when_passed)
                    candidate = _refine_ratios(candidate, usage, baseline, score, stop_when_passed=stop_when_passed)
                refined_candidates.append(candidate)
                if stop_when_passed and score(candidate)[0] == 0:
                    break
            best_candidate = min([day, *refined_candidates], key=score)
            if score(best_candidate) >= score(day):
                break
            day = best_candidate
        optimized[day_index] = day

        after = nutrition_evaluation(day, include_meals=generation)
        move_count = _changed_dish_count(day, baseline)
        if move_count:
            total_moves += move_count
            changed_dates.append(day["date"])
        for dish in _flat_dishes(day):
            usage[dish["recipe_id"]] += 1

        if after["passed"]:
            diagnostic_status = "passed"
        elif alternative_count == 0 and not ratio_adjustable and not generation:
            diagnostic_status = "no_alternative"
        else:
            diagnostic_status = "best_effort"
        diagnostics.append(
            {
                "date": day["date"],
                "status": diagnostic_status,
                "before_failed_count": before["failed_count"],
                "after_failed_count": after["failed_count"],
                "before_penalty": decimal_json(before["penalty"]),
                "after_penalty": decimal_json(after["penalty"]),
                "alternative_recipe_count": alternative_count,
                "ratio_adjustable": ratio_adjustable,
                "issues": after["issues"],
            }
        )
        if on_progress:
            on_progress(len(diagnostics), total_days, day["date"])

    if generation:
        # Variety is secondary to nutrition. A failed rotation must not reject a
        # whole period when the same service configuration already has a safe day.
        # Exact counts/types avoid transferring a student-only dish to staff or
        # reusing a weighted target for a different gender mix or partial service.
        def service_signature(day):
            return tuple(sorted((meal["meal_type"], int(meal.get("student_male_count", 0)),
                                 int(meal.get("student_female_count", 0)), int(meal.get("staff_count", 0)))
                                for meal in day.get("meals", [])))
        passing = [day for day in optimized if nutrition_evaluation(day, include_meals=True)["passed"]]
        diagnostic_by_date = {row["date"]: row for row in diagnostics}
        for index, day in enumerate(optimized):
            if day["date"] not in diagnostic_by_date or nutrition_evaluation(day, include_meals=True)["passed"]:
                continue
            compatible = [source for source in passing if service_signature(source) == service_signature(day)]
            if not compatible:
                continue
            source = min(compatible, key=_day_cost)
            trial = {**day, "meals": deepcopy(source["meals"])}
            after = nutrition_evaluation(trial, include_meals=True)
            if after["passed"]:
                optimized[index] = trial
                diagnostic_by_date[day["date"]].update(
                    status="passed", after_failed_count=0, after_penalty="0.000", issues=[],
                    reused_from_date=source["date"],
                )
        changed_dates = [day["date"] for day, baseline in zip(optimized, menu, strict=True)
                         if _changed_dish_count(day, baseline)]
        total_moves = sum(_changed_dish_count(day, baseline) for day, baseline in zip(optimized, menu, strict=True))

    return deepcopy(optimized), {
        "algorithm_version": ALGORITHM_VERSION,
        "move_count": total_moves,
        "changed_dates": changed_dates,
        "ratio_steps": [str(step) for step in RATIO_STEPS],
        "portion_range": [str(MIN_PORTION_FACTOR), str(MAX_PORTION_FACTOR)] if generation else None,
        "search_limits": {
            "beam_width": BEAM_WIDTH,
            "depth": BEAM_DEPTH,
            "max_candidates_per_dish": MAX_CANDIDATES_PER_DISH,
        },
        "diagnostics": diagnostics,
    }


__all__ = [
    "ALGORITHM_VERSION",
    "nutrition_evaluation",
    "nutrition_penalty",
    "optimize_menu",
]
