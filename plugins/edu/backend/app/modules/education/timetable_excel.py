from __future__ import annotations

import io
from dataclasses import dataclass
from typing import Any

from openpyxl import Workbook, load_workbook
from openpyxl.comments import Comment
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.datavalidation import DataValidation

from app.core.exceptions import AppException
from app.framework.export.xlsx_builder import XLSX_MEDIA_TYPE


MAX_IMPORT_BYTES = 5 * 1024 * 1024
WEEKDAYS = {"星期一": 1, "星期二": 2, "星期三": 3, "星期四": 4, "星期五": 5}
SOURCE_TYPES = {"人工安排": "manual", "导入": "import"}


@dataclass(frozen=True)
class TimetableImportColumn:
    field: str
    label: str
    required: bool = False
    kind: str = "text"
    choices: dict[str, Any] | None = None
    comment: str = ""


IMPORT_COLUMNS = [
    TimetableImportColumn("plan_no", "方案编号", True),
    TimetableImportColumn("offering_no", "开课编号", True),
    TimetableImportColumn("weekday", "星期", True, "choice", WEEKDAYS),
    TimetableImportColumn("start_slot_name", "开始节次", True),
    TimetableImportColumn("consecutive_periods", "连排节数", True, "int"),
    TimetableImportColumn("room_no", "场地编号", True),
    TimetableImportColumn("remark", "备注"),
]


def build_timetable_import_template() -> bytes:
    workbook = Workbook()
    readme = workbook.active
    readme.title = "导入说明"
    notes = [
        "课表明细导入说明",
        "1. 黄色表头为必填字段，蓝色表头为选填字段。",
        "2. 方案必须为草稿状态；开课编号、节次和场地编号必须已存在。",
        "3. 同一线上联班组只需导入其中一个班级，系统会同步安排整个联班组。",
        "4. 导入会执行与页面排课相同的硬约束检查。",
    ]
    for note in notes:
        readme.append([note])
    readme.column_dimensions["A"].width = 100

    sheet = workbook.create_sheet("课表明细")
    required_fill = PatternFill("solid", fgColor="FFF2CC")
    optional_fill = PatternFill("solid", fgColor="1F4E79")
    for index, column in enumerate(IMPORT_COLUMNS, 1):
        cell = sheet.cell(1, index, column.label)
        cell.fill = required_fill if column.required else optional_fill
        cell.font = Font(bold=True, color="000000" if column.required else "FFFFFF")
        cell.alignment = Alignment(horizontal="center", vertical="center")
        if column.comment:
            cell.comment = Comment(column.comment, "系统")
        sheet.column_dimensions[get_column_letter(index)].width = max(14, len(column.label) + 8)
        if column.choices:
            validation = DataValidation(
                type="list",
                formula1=f'"{",".join(column.choices.keys())}"',
                allow_blank=not column.required,
            )
            validation.error = "请从下拉列表中选择"
            validation.showErrorMessage = True
            sheet.add_data_validation(validation)
            letter = get_column_letter(index)
            validation.add(f"{letter}2:{letter}2001")
    sheet.freeze_panes = "A2"
    sheet.auto_filter.ref = f"A1:{get_column_letter(len(IMPORT_COLUMNS))}1"
    output = io.BytesIO()
    workbook.save(output)
    return output.getvalue()


def parse_timetable_import(content: bytes, filename: str) -> tuple[list[tuple[int, dict[str, Any]]], list[dict[str, Any]]]:
    if len(content) > MAX_IMPORT_BYTES:
        raise AppException("Excel 文件过大（上限 5MB）")
    if not filename.lower().endswith(".xlsx"):
        raise AppException("仅支持 .xlsx 文件")
    try:
        workbook = load_workbook(io.BytesIO(content), data_only=True, read_only=True)
    except Exception as exc:
        raise AppException("Excel 文件损坏或格式不正确") from exc
    if "课表明细" not in workbook.sheetnames:
        return [], [{"row": 1, "message": "缺少“课表明细”工作表"}]
    sheet = workbook["课表明细"]
    expected = [column.label for column in IMPORT_COLUMNS]
    actual = [str(sheet.cell(1, index).value or "").strip() for index in range(1, len(expected) + 1)]
    if actual != expected:
        return [], [{"row": 1, "message": "模板表头已被修改，请重新下载模板"}]

    rows: list[tuple[int, dict[str, Any]]] = []
    errors: list[dict[str, Any]] = []
    for row_no, values in enumerate(sheet.iter_rows(min_row=2, max_col=len(expected), values_only=True), 2):
        if not any(value is not None and str(value).strip() for value in values):
            continue
        payload: dict[str, Any] = {}
        for column, raw in zip(IMPORT_COLUMNS, values):
            value = raw
            if raw is None or (isinstance(raw, str) and not raw.strip()):
                value = None
            elif column.kind == "choice":
                value = column.choices.get(str(raw).strip()) if column.choices else None
                if value is None:
                    errors.append({"row": row_no, "field": column.label, "message": "请从下拉列表中选择"})
            elif column.kind == "int":
                try:
                    value = int(raw)
                except (TypeError, ValueError):
                    errors.append({"row": row_no, "field": column.label, "message": "必须填写整数"})
                    value = None
            else:
                value = str(raw).strip()
            if column.required and value in (None, ""):
                errors.append({"row": row_no, "field": column.label, "message": "该字段必填"})
            payload[column.field] = value
        rows.append((row_no, payload))
    return rows, errors


def build_timetable_export(
    workspace: dict[str, Any], view: str, resource_id: str, resource_name: str
) -> bytes:
    if view not in {"class", "teacher", "room"}:
        raise AppException("不支持的课表视图")
    entries = workspace["entries"]
    if view == "class":
        entries = [row for row in entries if row["class_id"] == resource_id]
    elif view == "teacher":
        entries = [
            row
            for row in entries
            if resource_id in {row.get("lead_teacher_id"), row.get("assistant_teacher_id")}
        ]
    else:
        entries = [row for row in entries if row["room_id"] == resource_id]

    workbook = Workbook()
    sheet = workbook.active
    sheet.title = "周课表"
    sheet.sheet_view.showGridLines = False
    sheet.merge_cells("A1:F1")
    sheet["A1"] = f"{workspace['plan']['term_name']} · {resource_name}周课表"
    sheet["A1"].font = Font(name="Microsoft YaHei", size=16, bold=True, color="FFFFFF")
    sheet["A1"].fill = PatternFill("solid", fgColor="1F4E79")
    sheet["A1"].alignment = Alignment(horizontal="center", vertical="center")
    sheet.row_dimensions[1].height = 30
    sheet.merge_cells("A2:F2")
    sheet["A2"] = f"方案：{workspace['plan']['plan_name']}　版本：V{workspace['plan']['version_no']}"
    sheet["A2"].alignment = Alignment(horizontal="center")

    headers = ["节次", *WEEKDAYS.keys()]
    for column, label in enumerate(headers, 1):
        cell = sheet.cell(3, column, label)
        cell.font = Font(bold=True, color="FFFFFF")
        cell.fill = PatternFill("solid", fgColor="2F75B5")
        cell.alignment = Alignment(horizontal="center", vertical="center")

    thin = Side(style="thin", color="CBD5E1")
    entry_by_cell: dict[tuple[int, str], list[dict[str, Any]]] = {}
    for entry in entries:
        for slot_id in entry["occupied_slot_ids"]:
            entry_by_cell.setdefault((entry["weekday"], slot_id), []).append(entry)

    for row_index, slot in enumerate(workspace["time_slots"], 4):
        sheet.cell(row_index, 1, slot["slot_name"])
        sheet.cell(row_index, 1).font = Font(bold=True)
        sheet.cell(row_index, 1).alignment = Alignment(horizontal="center", vertical="center")
        if slot.get("full_width"):
            sheet.merge_cells(start_row=row_index, start_column=1, end_row=row_index, end_column=6)
            cell = sheet.cell(row_index, 1)
            time_text = (
                f"（{slot['start_time']}–{slot['end_time']}）"
                if slot.get("start_time") and slot.get("end_time")
                else ""
            )
            cell.value = f"{slot['slot_name']}{time_text}"
            cell.fill = PatternFill("solid", fgColor="FFF2CC")
            cell.alignment = Alignment(horizontal="center", vertical="center")
            sheet.row_dimensions[row_index].height = 28
            continue
        for weekday in range(1, 6):
            cell = sheet.cell(row_index, weekday + 1)
            cell_entries = entry_by_cell.get((weekday, slot["id"]), [])
            if slot.get("fixed_activity"):
                cell.value = " / ".join(
                    entry["course_name"] for entry in cell_entries
                ) or (slot.get("fixed_activity_names") or {}).get(
                    weekday, slot.get("fixed_activity_name") or "固定活动"
                )
                cell.fill = PatternFill("solid", fgColor="E2F0D9")
            else:
                texts = []
                for entry in cell_entries:
                    if view == "class":
                        texts.append(f"{entry['course_name']}\n{entry['lead_teacher_name']}\n{entry['room_name']}")
                    elif view == "teacher":
                        texts.append(f"{entry['course_name']}\n{entry['class_name']}\n{entry['room_name']}")
                    else:
                        texts.append(f"{entry['course_name']}\n{entry['class_name']}\n{entry['lead_teacher_name']}")
                cell.value = "\n---\n".join(texts)
            cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
        sheet.row_dimensions[row_index].height = 58

    max_row = 3 + len(workspace["time_slots"])
    for row in sheet.iter_rows(min_row=3, max_row=max_row, min_col=1, max_col=6):
        for cell in row:
            cell.border = Border(left=thin, right=thin, top=thin, bottom=thin)
    sheet.column_dimensions["A"].width = 20
    for column in "BCDEF":
        sheet.column_dimensions[column].width = 24
    sheet.freeze_panes = "B4"
    sheet.print_options.horizontalCentered = True
    sheet.page_setup.orientation = "landscape"
    sheet.page_setup.paperSize = sheet.PAPERSIZE_A4
    sheet.page_setup.fitToWidth = 1
    sheet.page_setup.fitToHeight = 1
    sheet.sheet_properties.pageSetUpPr.fitToPage = True
    sheet.print_area = f"A1:F{max_row}"
    output = io.BytesIO()
    workbook.save(output)
    return output.getvalue()


__all__ = [
    "XLSX_MEDIA_TYPE",
    "build_timetable_export",
    "build_timetable_import_template",
    "parse_timetable_import",
]
