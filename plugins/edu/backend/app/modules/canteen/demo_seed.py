"""食堂营养演示数据。

数据仅在 ``bootstrap.py --with-demo`` 时加载，不属于租户开通必需配置。
食材营养值按每 100 克可食部记录，用于演示 WS/T 554—2017（15～17 岁）
营养分析；实际投产前应由学校营养人员结合供应商品牌、产地和加工方式复核。
"""

from __future__ import annotations

from decimal import Decimal

from sqlmodel import select
from sqlmodel.ext.asyncio.session import AsyncSession

from app.modules.inventory.models import MdItem, MdItemCategory

from .models import CanIngredientProfile, CanRecipe, CanRecipeIngredient


DEMO_ORDER = 60
DEMO_SOURCE = "中国食物成分表常用食材参考值；演示数据，上线前须由营养人员复核"
NUTRIENT_FIELDS = (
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

# 物料编号、名称、分类、参考价元/kg、可食率、损耗率，以及每 100g 可食部的 12 项营养值。
DEMO_INGREDIENTS = [
    ("FOOD-DEMO-001", "糙米", "粮油", "7.00", "1", "0.02", "348", "7.7", "2.7", "75", "9", "2.1", "1.9", "0", "0.35", "0.05", "0", "3.4"),
    ("FOOD-DEMO-002", "燕麦片", "粮油", "14.00", "1", "0.01", "377", "15", "6.7", "66.9", "186", "7", "2.59", "0", "0.60", "0.14", "0", "5.3"),
    ("FOOD-DEMO-003", "小米", "粮油", "9.00", "1", "0.02", "361", "9", "3.1", "75.1", "41", "5.1", "1.87", "17", "0.33", "0.10", "0", "1.6"),
    ("FOOD-DEMO-004", "全麦粉", "粮油", "7.00", "1", "0.02", "352", "11.4", "2.1", "73", "34", "3.5", "1.64", "0", "0.43", "0.15", "0", "6"),
    ("FOOD-DEMO-005", "甜玉米粒", "蔬菜", "9.00", "0.90", "0.05", "112", "4", "1.2", "22.8", "1", "1.1", "0.90", "0", "0.16", "0.11", "16", "2.9"),
    ("FOOD-DEMO-006", "低脂牛奶", "蛋奶", "7.00", "1", "0.01", "43", "3.4", "1.3", "5", "120", "0.1", "0.40", "20", "0.04", "0.17", "1", "0"),
    ("FOOD-DEMO-007", "猪里脊", "肉类", "32.00", "0.98", "0.03", "155", "20.2", "7.9", "0.7", "6", "1.5", "2.30", "5", "0.47", "0.12", "0", "0"),
    ("FOOD-DEMO-008", "鸡胸肉", "肉类", "24.00", "0.98", "0.03", "133", "19.4", "5", "2.5", "3", "0.6", "1.10", "16", "0.07", "0.13", "0", "0"),
    ("FOOD-DEMO-009", "鲈鱼", "水产", "36.00", "0.70", "0.08", "105", "18.6", "3.4", "0", "138", "2", "2.83", "19", "0.03", "0.17", "0", "0"),
    ("FOOD-DEMO-010", "虾仁", "水产", "52.00", "1", "0.03", "87", "16.4", "2.4", "0", "146", "1.5", "2.24", "15", "0.04", "0.03", "0", "0"),
    ("FOOD-DEMO-011", "北豆腐", "豆制品", "6.00", "1", "0.03", "116", "9.2", "8.1", "3", "105", "1.5", "1.10", "5", "0.05", "0.03", "0", "0.4"),
    ("FOOD-DEMO-012", "鸡蛋", "蛋奶", "11.00", "0.88", "0.03", "144", "13.3", "8.8", "2.8", "56", "2", "1.10", "234", "0.11", "0.27", "0", "0"),
    ("FOOD-DEMO-013", "菠菜", "蔬菜", "7.00", "0.89", "0.07", "28", "2.6", "0.3", "4.5", "66", "2.9", "0.85", "487", "0.04", "0.11", "32", "1.7"),
    ("FOOD-DEMO-014", "西兰花", "蔬菜", "9.00", "0.88", "0.08", "36", "4.1", "0.6", "4.3", "67", "1", "0.78", "120", "0.09", "0.13", "51", "1.6"),
    ("FOOD-DEMO-015", "油菜", "蔬菜", "5.00", "0.87", "0.07", "18", "1.8", "0.5", "2.7", "108", "1.2", "0.33", "103", "0.04", "0.11", "36", "1.1"),
    ("FOOD-DEMO-016", "南瓜", "蔬菜", "4.00", "0.85", "0.06", "23", "0.7", "0.1", "5.3", "16", "0.4", "0.14", "148", "0.03", "0.04", "8", "0.8"),
    ("FOOD-DEMO-017", "胡萝卜", "蔬菜", "4.00", "0.96", "0.06", "39", "1", "0.2", "8.8", "32", "1", "0.23", "688", "0.04", "0.03", "13", "1.1"),
    ("FOOD-DEMO-018", "西红柿", "蔬菜", "5.00", "0.97", "0.05", "15", "0.9", "0.2", "3.5", "10", "0.4", "0.13", "92", "0.03", "0.03", "19", "0.5"),
    ("FOOD-DEMO-019", "鲜香菇", "菌菇", "10.00", "0.95", "0.05", "26", "2.2", "0.3", "5.2", "2", "0.3", "0.66", "0", "0.11", "0.08", "1", "3.3"),
    ("FOOD-DEMO-020", "黑芝麻", "粮油", "24.00", "1", "0.01", "559", "19.1", "46.1", "24", "780", "22.7", "6.13", "0", "0.66", "0.25", "0", "14"),
    ("FOOD-DEMO-021", "香蕉", "水果", "8.00", "0.65", "0.05", "93", "1.4", "0.2", "22", "7", "0.4", "0.18", "10", "0.02", "0.04", "8", "1.2"),
    ("FOOD-DEMO-022", "橙子", "水果", "9.00", "0.74", "0.05", "48", "0.8", "0.2", "11.1", "20", "0.4", "0.14", "27", "0.05", "0.04", "33", "0.6"),
    ("FOOD-DEMO-023", "核桃仁", "坚果", "38.00", "1", "0.01", "646", "14.9", "58.8", "19.1", "56", "2.7", "2.17", "5", "0.15", "0.14", "1", "9.5"),
    ("FOOD-DEMO-024", "食用油", "粮油", "12.00", "1", "0.01", "899", "0", "99.9", "0", "0", "0", "0", "0", "0", "0", "0", "0"),
    ("FOOD-DEMO-025", "食盐", "调味料", "3.00", "1", "0", "0", "0", "0", "0", "22", "1", "0.24", "0", "0", "0", "0", "0"),
]

# 名称、餐次、槽位、烹饪方式、[(食材名称, 每人净用量g, 是否调料)]。
DEMO_RECIPES = [
    ("低脂牛奶燕麦杯", "breakfast", "breakfast", "冲调", [("燕麦片", "35", False), ("低脂牛奶", "100", False), ("香蕉", "100", False), ("核桃仁", "5", False)]),
    ("小米南瓜蛋粥", "breakfast", "breakfast", "煮", [("小米", "55", False), ("南瓜", "120", False), ("鸡蛋", "20", False), ("食用油", "7", True), ("食盐", "0.5", True)]),
    ("全麦胡萝卜蛋饼", "breakfast", "breakfast", "煎", [("全麦粉", "65", False), ("鸡蛋", "20", False), ("胡萝卜", "50", False), ("食用油", "10", True), ("食盐", "0.5", True)]),
    ("黑芝麻牛奶馒头", "breakfast", "breakfast", "蒸", [("全麦粉", "65", False), ("低脂牛奶", "80", False), ("黑芝麻", "5", False), ("食用油", "6.5", True)]),
    ("香蕉橙香燕麦杯", "breakfast", "breakfast", "冲调", [("燕麦片", "30", False), ("香蕉", "150", False), ("橙子", "100", False), ("核桃仁", "5", False)]),
    ("糙米饭", "all", "staple", "蒸", [("糙米", "140", False)]),
    ("西兰花鸡胸肉", "lunch_dinner", "big_meat", "炒", [("鸡胸肉", "25", False), ("西兰花", "100", False), ("胡萝卜", "30", False), ("食用油", "10", True), ("食盐", "1", True)]),
    ("菠菜清蒸鲈鱼", "lunch_dinner", "big_meat", "蒸", [("鲈鱼", "30", False), ("菠菜", "100", False), ("食用油", "10", True), ("食盐", "1", True)]),
    ("番茄北豆腐", "lunch_dinner", "secondary_meat", "烧", [("北豆腐", "30", False), ("西红柿", "120", False), ("食用油", "4", True), ("食盐", "0.8", True)]),
    ("虾仁玉米胡萝卜", "lunch_dinner", "secondary_meat", "炒", [("虾仁", "20", False), ("甜玉米粒", "100", False), ("胡萝卜", "30", False), ("食用油", "4", True), ("食盐", "0.8", True)]),
    ("鲜香菇炒里脊", "lunch_dinner", "secondary_meat", "炒", [("猪里脊", "20", False), ("鲜香菇", "120", False), ("食用油", "4", True), ("食盐", "0.8", True)]),
    ("菠菜炒鸡蛋", "lunch_dinner", "secondary_meat", "炒", [("鸡蛋", "20", False), ("菠菜", "120", False), ("食用油", "4", True), ("食盐", "0.8", True)]),
    ("清炒油菜", "lunch_dinner", "vegetable", "炒", [("油菜", "180", False), ("食用油", "5", True), ("食盐", "1", True)]),
    ("西兰花炒胡萝卜", "lunch_dinner", "vegetable", "炒", [("西兰花", "120", False), ("胡萝卜", "50", False), ("食用油", "5", True), ("食盐", "1", True)]),
    ("南瓜羹", "lunch_dinner", "soup", "煮", [("南瓜", "100", False), ("食用油", "1", True), ("食盐", "0.5", True)]),
]

# 与自动配餐默认槽位结构一致，用于回归验证这批数据生成的一日营养结果。
REFERENCE_MENU = {
    "breakfast": [(name, Decimal("0.4")) for name, _meal, slot, _method, _lines in DEMO_RECIPES if slot == "breakfast"],
    "lunch": [
        (name, Decimal("1") if slot in {"staple", "soup"} else Decimal("0.5") if slot in {"big_meat", "vegetable"} else Decimal("0.25"))
        for name, meal, slot, _method, _lines in DEMO_RECIPES
        if meal in {"all", "lunch_dinner"}
    ],
}
REFERENCE_MENU["dinner"] = list(REFERENCE_MENU["lunch"])


async def seed_demo(session: AsyncSession, ctx) -> None:
    """幂等补充营养演示食材和已校准菜谱，不覆盖租户已有维护值。"""
    category = (
        await session.exec(
            select(MdItemCategory).where(
                MdItemCategory.category_name == "食堂食材",
                MdItemCategory.deleted_at.is_(None),
            )
        )
    ).first()
    if category is None:
        category = MdItemCategory(
            category_name="食堂食材",
            description="菜谱采购计划使用的食品原料",
            created_by=ctx.admin_user_id,
            updated_by=ctx.admin_user_id,
        )
        session.add(category)
        await session.flush()

    existing_items = list((await session.exec(select(MdItem).where(MdItem.deleted_at.is_(None)))).all())
    items_by_no = {row.item_no: row for row in existing_items}
    items_by_name = {row.item_name: row for row in existing_items}
    profiles = {
        row.item_id: row
        for row in (
            await session.exec(select(CanIngredientProfile).where(CanIngredientProfile.deleted_at.is_(None)))
        ).all()
    }
    items: dict[str, MdItem] = {}
    for values in DEMO_INGREDIENTS:
        item_no, name, food_category, price, edible_rate, loss_rate, *nutrients = values
        item_by_no = items_by_no.get(item_no)
        item_by_name = items_by_name.get(name)
        if item_by_name is not None:
            item = item_by_name
        elif item_by_no is not None and item_by_no.item_name != name:
            raise RuntimeError(f"演示食材编号 {item_no} 已被物料「{item_by_no.item_name}」占用")
        else:
            item = item_by_no
        if item is None:
            item = MdItem(
                item_no=item_no,
                item_name=name,
                category_id=category.id,
                unit_code="kg",
                unit_price=Decimal(price),
                is_active=True,
                remark="演示：学生餐营养分析参考食材",
                created_by=ctx.admin_user_id,
                updated_by=ctx.admin_user_id,
            )
            session.add(item)
            await session.flush()
        items[name] = item
        if item.id not in profiles:
            profile = CanIngredientProfile(
                item_id=item.id,
                food_category=food_category,
                edible_rate=Decimal(edible_rate),
                loss_rate=Decimal(loss_rate),
                purchase_rounding_jin=Decimal("0.5"),
                stock_unit_to_kg=Decimal("1"),
                manual_purchase_price=Decimal(price),
                **{field: Decimal(value) for field, value in zip(NUTRIENT_FIELDS, nutrients, strict=True)},
                nutrient_source=DEMO_SOURCE,
                is_nutrition_complete=True,
                is_active=True,
                remark="演示：WS/T 554—2017 配餐参考值",
                created_by=ctx.admin_user_id,
                updated_by=ctx.admin_user_id,
            )
            session.add(profile)
            profiles[item.id] = profile
    await session.flush()

    existing_recipes = {
        row.recipe_name
        for row in (await session.exec(select(CanRecipe).where(CanRecipe.deleted_at.is_(None)))).all()
    }
    for sort_no, (name, meal_type, slot_type, cooking_method, lines) in enumerate(DEMO_RECIPES, start=1000):
        if name in existing_recipes:
            continue
        formula_is_confirmed = all(
            items[item_name].is_active
            and profiles[items[item_name].id].is_active
            and profiles[items[item_name].id].is_nutrition_complete
            for item_name, _quantity, _is_seasoning in lines
        )
        recipe = CanRecipe(
            recipe_name=name,
            meal_type=meal_type,
            slot_type=slot_type,
            target_group="both",
            cooking_method=cooking_method,
            formula_source="demo_reference",
            is_formula_confirmed=formula_is_confirmed,
            is_active=True,
            sort_no=sort_no,
            remark=(
                "演示：按系统营养口径验证通过；投产前仍须由学校营养人员复核"
                if formula_is_confirmed
                else "演示：租户已有食材档案不可用，请复核食材后再批量校准"
            ),
            created_by=ctx.admin_user_id,
            updated_by=ctx.admin_user_id,
        )
        session.add(recipe)
        await session.flush()
        for line_no, (item_name, quantity, is_seasoning) in enumerate(lines, start=1):
            item = items[item_name]
            session.add(
                CanRecipeIngredient(
                    recipe_id=recipe.id,
                    item_id=item.id,
                    net_quantity_g=Decimal(quantity),
                    is_seasoning=is_seasoning,
                    sort_no=line_no,
                    created_by=ctx.admin_user_id,
                    updated_by=ctx.admin_user_id,
                )
            )
    await session.flush()


__all__ = ["DEMO_INGREDIENTS", "DEMO_RECIPES", "NUTRIENT_FIELDS", "REFERENCE_MENU", "seed_demo"]
