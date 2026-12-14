from __future__ import annotations

import io
from datetime import date, datetime
from typing import Any

from openpyxl import Workbook, load_workbook
from openpyxl.styles import Font, PatternFill

from app.core.exceptions import AppException
from app.framework.export.xlsx_builder import XLSX_MEDIA_TYPE

HEADERS = ["日期", "餐次", "菜品编码", "菜品名称", "供应数量", "售出数量", "剩余数量"]
MEAL_CODES = {"早餐": "breakfast", "午餐": "lunch", "晚餐": "dinner", "breakfast": "breakfast", "lunch": "lunch", "dinner": "dinner"}


def build_sales_template() -> bytes:
    wb = Workbook()
    ws = wb.active
    ws.title = "销量导入"
    ws.append(HEADERS)
    for cell in ws[1]:
        cell.font = Font(bold=True)
        cell.fill = PatternFill("solid", fgColor="FFF2CC")
    ws.append([date.today(), "午餐", "CP001", "示例菜品", 100, 90, 10])
    ws.freeze_panes = "A2"
    ws.auto_filter.ref = "A1:G1"
    for key, width in {"A": 14, "B": 12, "C": 16, "D": 22, "E": 14, "F": 14, "G": 14}.items():
        ws.column_dimensions[key].width = width
    output = io.BytesIO()
    wb.save(output)
    return output.getvalue()


def parse_sales_workbook(content: bytes, filename: str) -> list[tuple[int, dict[str, Any]]]:
    if not filename.lower().endswith(".xlsx"):
        raise AppException("仅支持 .xlsx 文件")
    if len(content) > 5 * 1024 * 1024:
        raise AppException("Excel 文件不能超过 5MB")
    try:
        wb = load_workbook(io.BytesIO(content), data_only=True, read_only=True)
    except Exception as exc:
        raise AppException("Excel 文件损坏或格式不正确") from exc
    ws = wb["销量导入"] if "销量导入" in wb.sheetnames else wb.active
    actual = [str(ws.cell(1, index).value or "").strip() for index in range(1, 8)]
    if actual != HEADERS:
        raise AppException("模板表头已被修改，请重新下载模板")
    result = []
    for row_no, values in enumerate(ws.iter_rows(min_row=2, max_col=7, values_only=True), 2):
        if not any(value not in (None, "") for value in values):
            continue
        raw_day, raw_meal, dish_no, dish_name, supplied, sold, remaining = values
        try:
            day = raw_day.date() if isinstance(raw_day, datetime) else raw_day if isinstance(raw_day, date) else date.fromisoformat(str(raw_day).strip()[:10])
            meal = MEAL_CODES[str(raw_meal or "").strip()]
            quantities = [int(value) for value in (supplied, sold, remaining)]
        except (ValueError, TypeError, KeyError) as exc:
            raise AppException(f"第 {row_no} 行日期、餐次或数量格式不正确") from exc
        if min(quantities) < 0 or quantities[1] > quantities[0] or quantities[2] != quantities[0] - quantities[1]:
            raise AppException(f"第 {row_no} 行数量关系不正确，应满足剩余=供应-售出")
        if not str(dish_no or "").strip():
            raise AppException(f"第 {row_no} 行菜品编码不能为空")
        result.append((row_no, {"service_date": day, "meal_type_code": meal, "dish_no": str(dish_no).strip(), "dish_name": str(dish_name or "").strip(), "supplied": quantities[0], "sold": quantities[1], "remaining": quantities[2]}))
    if not result:
        raise AppException("导入文件中没有数据")
    return result


def build_analytics_export(data: dict[str, Any]) -> bytes:
    wb = Workbook()
    summary = wb.active
    summary.title = "分析概览"
    summary.append(["指标", "数值"])
    period = data.get("period", {})
    summary.append(["统计月份", period.get("month")])
    summary.append(["开始日期", period.get("date_from")])
    summary.append(["结束日期", period.get("date_to")])
    labels = {"survey_count": "调研场次", "response_count": "收回答卷", "overall_rating": "整体满意度", "dish_count": "供餐菜品"}
    for key, label in labels.items():
        summary.append([label, data.get("summary", {}).get(key, 0)])
    meals = wb.create_sheet("三餐汇总")
    meals.append(["餐次", "调研场次", "答卷数", "整体评分数", "平均满意度", "整体好评率(%)"])
    for item in data.get("meals", []):
        meals.append([item.get(key) for key in (
            "meal_type_label", "survey_count", "response_count", "rated_response_count", "overall_rating", "positive_rate",
        )])
    trend = wb.create_sheet("趋势")
    trend.append(["日期", "餐次", "平均满意度", "答卷数"])
    for item in data.get("trend", []):
        trend.append([item.get("date"), item.get("meal_type_label"), item.get("average_rating"), item.get("responses")])
    dishes = wb.create_sheet("菜品评价")
    dishes.append(["菜品编号", "菜品名称", "评价数", "平均口味评分", "好评率(%)", "希望再次供应(%)"])
    for item in data.get("dishes", []):
        dishes.append([item.get(key) for key in (
            "dish_no", "dish_name", "response_count", "overall_rating", "positive_rate", "wish_repeat_rate",
        )])
    for sheet in wb.worksheets:
        for cell in sheet[1]:
            cell.font = Font(bold=True)
            cell.fill = PatternFill("solid", fgColor="DCE6F1")
        sheet.freeze_panes = "A2"
        for column in sheet.columns:
            letter = column[0].column_letter
            sheet.column_dimensions[letter].width = min(42, max(12, max(len(str(cell.value or "")) for cell in column) + 3))
    output = io.BytesIO()
    wb.save(output)
    return output.getvalue()


__all__ = ["XLSX_MEDIA_TYPE", "build_analytics_export", "build_sales_template", "parse_sales_workbook"]
