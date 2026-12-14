"""菜谱导入模板、导入预览和采购计划 Excel 导出。"""

from __future__ import annotations

from datetime import date, datetime
from io import BytesIO
from typing import Any

from openpyxl import Workbook, load_workbook
from openpyxl.styles import Alignment, Font, PatternFill


MEAL_ALIASES = {"早餐": "breakfast", "中餐": "lunch", "午餐": "lunch", "晚餐": "dinner"}
AUDIENCE_ALIASES = {"学生": "student", "教职工": "staff", "全部": "both", "学生及教职工": "both"}
SLOT_ALIASES = {
    "早餐": "breakfast", "主食": "staple", "大荤": "big_meat", "二荤": "secondary_meat",
    "小菜": "vegetable", "时蔬": "vegetable", "营养汤": "soup", "汤": "soup",
}
HEADERS = ["日期", "餐次", "人群", "类别", "菜品", "选择比例"]


def _style_header(ws) -> None:
    fill = PatternFill("solid", fgColor="1F4E78")
    for cell in ws[1]:
        cell.font = Font(color="FFFFFF", bold=True)
        cell.fill = fill
        cell.alignment = Alignment(horizontal="center")


def build_menu_template() -> bytes:
    wb = Workbook()
    ws = wb.active
    ws.title = "菜谱导入"
    ws.append(HEADERS)
    examples = [
        [date.today(), "早餐", "全部", "早餐", "肉包子", 0.4],
        [date.today(), "早餐", "全部", "早餐", "鸡蛋", 0.4],
        [date.today(), "早餐", "全部", "早餐", "牛奶", 0.4],
        [date.today(), "早餐", "全部", "早餐", "小米粥", 0.4],
        [date.today(), "早餐", "全部", "早餐", "苹果", 0.4],
        [date.today(), "午餐", "全部", "主食", "米饭", 1],
        [date.today(), "午餐", "全部", "大荤", "红烧肉", 0.5],
        [date.today(), "午餐", "全部", "大荤", "香辣鸡柳", 0.5],
        [date.today(), "午餐", "全部", "二荤", "青椒炒蛋", 0.25],
        [date.today(), "午餐", "全部", "二荤", "花菜炒肉", 0.25],
        [date.today(), "午餐", "全部", "二荤", "肉沫豆角", 0.25],
        [date.today(), "午餐", "全部", "二荤", "芹菜香干", 0.25],
        [date.today(), "午餐", "全部", "小菜", "清炒小白菜", 0.5],
        [date.today(), "午餐", "全部", "小菜", "清炒黄瓜", 0.5],
        [date.today(), "午餐", "全部", "营养汤", "西红柿蛋花汤", 1],
    ]
    for row in examples:
        ws.append(row)
    _style_header(ws)
    ws.freeze_panes = "A2"
    ws.column_dimensions["A"].width = 14
    ws.column_dimensions["B"].width = 12
    ws.column_dimensions["C"].width = 16
    ws.column_dimensions["D"].width = 14
    ws.column_dimensions["E"].width = 24
    ws.column_dimensions["F"].width = 14
    note = wb.create_sheet("填写说明")
    note.append(["字段", "说明"])
    note.append(["餐次", "早餐、中餐/午餐、晚餐"])
    note.append(["人群", "学生、教职工、全部"])
    note.append(["类别", "早餐、主食、大荤、二荤、小菜、营养汤"])
    note.append(["选择比例", "0到1；例如大荤二选一每道填0.5，二荤四选一每道填0.25"])
    _style_header(note)
    note.column_dimensions["A"].width = 18
    note.column_dimensions["B"].width = 80
    stream = BytesIO()
    wb.save(stream)
    return stream.getvalue()


def parse_menu_workbook(content: bytes) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    workbook = load_workbook(BytesIO(content), read_only=True, data_only=True)
    sheet = workbook["菜谱导入"] if "菜谱导入" in workbook.sheetnames else workbook.active
    rows = list(sheet.iter_rows(values_only=True))
    if not rows:
        return [], [{"row": 1, "message": "文件为空"}]
    headers = [str(value or "").strip() for value in rows[0]]
    if headers[: len(HEADERS)] != HEADERS:
        return [], [{"row": 1, "message": f"表头必须为：{'、'.join(HEADERS)}"}]
    result: list[dict[str, Any]] = []
    errors: list[dict[str, Any]] = []
    for index, values in enumerate(rows[1:], start=2):
        if not any(value not in (None, "") for value in values):
            continue
        try:
            raw_date, raw_meal, raw_audience, raw_slot, raw_recipe, raw_ratio = values[:6]
            if isinstance(raw_date, datetime):
                current_date = raw_date.date()
            elif isinstance(raw_date, date):
                current_date = raw_date
            else:
                current_date = date.fromisoformat(str(raw_date).strip())
            meal_type = MEAL_ALIASES.get(str(raw_meal).strip())
            audience = AUDIENCE_ALIASES.get(str(raw_audience).strip())
            slot_type = SLOT_ALIASES.get(str(raw_slot).strip())
            recipe_name = str(raw_recipe or "").strip()
            ratio = float(raw_ratio)
            if not meal_type:
                raise ValueError("餐次仅支持早餐、午餐/中餐、晚餐")
            if not audience:
                raise ValueError("人群仅支持学生、教职工、全部")
            if not slot_type:
                raise ValueError("菜品类别不正确")
            if not recipe_name:
                raise ValueError("菜品不能为空")
            if not 0 < ratio <= 1:
                raise ValueError("选择比例必须大于0且不超过1")
            result.append(
                {
                    "date": current_date.isoformat(),
                    "meal_type": meal_type,
                    "audience": audience,
                    "slot_type": slot_type,
                    "recipe_name": recipe_name,
                    "selection_ratio": str(ratio),
                }
            )
        except Exception as exc:
            errors.append({"row": index, "message": str(exc)})
    return result, errors


def build_plan_workbook(plan: dict[str, Any]) -> bytes:
    wb = Workbook()
    summary = wb.active
    summary.title = "计划概览"
    summary.append(["日采购计划" if plan.get("source_plan_id") else "周期菜谱与采购测算", plan["plan_name"]])
    summary.append(["计划编号", plan["plan_no"]])
    summary.append(["日期范围", f"{plan['start_date']} 至 {plan['end_date']}"])
    summary.append(["状态", plan["status_code"]])
    summary.append(["预算金额", float(plan["budget_amount"])])
    summary.append(["预计金额", float(plan["estimated_amount"])])
    summary.append(["营养标准", f"{plan['standard_code']}（{plan['standard_age_group']}岁）"])
    summary.column_dimensions["A"].width = 20
    summary.column_dimensions["B"].width = 50
    summary["A1"].font = Font(bold=True, size=14)

    menu = wb.create_sheet("每日菜谱")
    menu.append(["日期", "餐次", "学生男", "学生女", "教职工", "类别", "菜品", "选择比例", "学生预计份数", "教职工预计份数"])
    for day in plan.get("menu_snapshot", []):
        for meal in day.get("meals", []):
            for dish in meal.get("dishes", []):
                menu.append([
                    day["date"], meal["meal_type"], meal["student_male_count"], meal["student_female_count"], meal["staff_count"],
                    dish["slot_label"], dish["recipe_name"], float(dish["selection_ratio"]), float(dish["student_servings"]), float(dish["staff_servings"]),
                ])
    _style_header(menu)
    menu.freeze_panes = "A2"

    purchase = wb.create_sheet("采购计划")
    purchase.append(["分类", "物料编号", "食材", "净需求kg", "毛需求斤", "库存kg", "在途kg", "建议买量斤", "计划买量斤", "实际买量斤", "入库量斤", "单价元/kg", "预计金额", "价格来源", "备注"])
    for line in plan.get("procurement_snapshot", []):
        purchase.append([
            line["food_category"], line["item_no"], line["item_name"], float(line["net_requirement_kg"]),
            float(line["gross_requirement_jin"]), float(line["available_stock_kg"]), float(line["in_transit_kg"]),
            float(line["suggested_purchase_jin"]), float(line["planned_purchase_jin"]),
            float(line["actual_purchase_jin"]) if line.get("actual_purchase_jin") is not None else None,
            float(line["inbound_jin"]), float(line["unit_price_per_kg"]), float(line["estimated_amount"]), line["price_source"], line.get("remark"),
        ])
    _style_header(purchase)
    purchase.freeze_panes = "A2"

    nutrition = wb.create_sheet("营养分析")
    nutrition.append(["日期", "是否达标", "能量实际", "能量目标", "蛋白质实际", "蛋白质目标", "钙实际", "钙目标", "铁实际", "铁目标", "维生素C实际", "维生素C目标"])
    for day in (plan.get("nutrition_snapshot") or {}).get("days", []):
        actual, target = day["actual"], day["target"]
        nutrition.append([
            day["date"], "是" if day["compliance"]["passed"] else "否", float(actual["energy_kcal"]), float(target["energy_kcal"]),
            float(actual["protein_g"]), float(target["protein_g"]), float(actual["calcium_mg"]), float(target["calcium_mg"]),
            float(actual["iron_mg"]), float(target["iron_mg"]), float(actual["vitamin_c_mg"]), float(target["vitamin_c_mg"]),
        ])
    _style_header(nutrition)
    for ws in (menu, purchase, nutrition):
        for column in ws.columns:
            letter = column[0].column_letter
            ws.column_dimensions[letter].width = min(26, max(12, max(len(str(cell.value or "")) for cell in column) + 2))
    stream = BytesIO()
    wb.save(stream)
    return stream.getvalue()
