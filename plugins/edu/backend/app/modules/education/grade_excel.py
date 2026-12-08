from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from io import BytesIO
from typing import Any

from openpyxl import Workbook, load_workbook
from openpyxl.styles import Alignment, Font, PatternFill


EXPECTED_HEADERS = ["学年", "学期", "班级号", "学生姓名", "所学专业", "课程号", "课程名称", "成绩"]


def build_grade_export(detail):
    """只导出服务端已保存、经成绩单查看范围校验的成绩。"""
    wb=Workbook()
    sheet=wb.active
    sheet.title="学生成绩"
    items=detail.get("score_items") or []
    sheet.append(["考试","班级","课程","学号","学生姓名",*[item["item_name"] for item in items],"成绩","等级","缺考","补考","排名","备注"])
    for row in detail.get("scores") or []:
        sheet.append([detail.get("exam_name"),detail.get("class_name"),detail.get("course_name"),
            row.get("student_no"),row.get("student_name"),*[(row.get("item_values") or {}).get(item["id"]) for item in items],
            row.get("score_value"),row.get("score_level_label"),"是" if row.get("is_absent") else "否",
            "是" if row.get("is_makeup") else "否",row.get("rank"),row.get("remark")])
    for cells in sheet:
        for cell in cells:
            if isinstance(cell.value,str): cell.data_type="s"
    sheet.freeze_panes="A2"
    sheet.auto_filter.ref=sheet.dimensions
    for cell in sheet[1]: sheet.column_dimensions[cell.column_letter].width=20
    buffer=BytesIO()
    wb.save(buffer)
    return buffer.getvalue()


@dataclass(slots=True)
class GradeImportRow:
    row: int
    academic_year_no: str
    term_name: str
    class_no: str
    student_name: str
    major_name: str
    course_no: str
    course_name: str
    score_value: Decimal


def _text(value: Any) -> str:
    return str(value).strip() if value is not None else ""


def parse_grade_workbook(content: bytes) -> tuple[list[GradeImportRow], list[dict[str, Any]]]:
    errors: list[dict[str, Any]] = []
    try:
        workbook = load_workbook(BytesIO(content), read_only=True, data_only=True)
    except Exception as exc:
        return [], [{"row": 0, "field": "file", "message": f"无法读取Excel文件：{exc}"}]
    sheet = workbook[workbook.sheetnames[0]]
    actual = [_text(sheet.cell(2, column).value) for column in range(2, 10)]
    if actual != EXPECTED_HEADERS:
        return [], [{"row": 2, "field": "header", "message": f"模板列必须依次为：{'、'.join(EXPECTED_HEADERS)}"}]

    rows: list[GradeImportRow] = []
    for index in range(3, sheet.max_row + 1):
        if _text(sheet.cell(index, 1).value) == "例如":
            continue
        values = [_text(sheet.cell(index, column).value) for column in range(2, 10)]
        if not any(values):
            continue
        for offset, header in enumerate(EXPECTED_HEADERS):
            if not values[offset]:
                errors.append({"row": index, "field": header, "message": f"{header}不能为空"})
        if any(not value for value in values):
            continue
        try:
            score = Decimal(values[7])
        except InvalidOperation:
            errors.append({"row": index, "field": "成绩", "message": "成绩必须是0至100的数字"})
            continue
        if score < 0 or score > 100:
            errors.append({"row": index, "field": "成绩", "message": "成绩必须在0至100之间"})
            continue
        if score.as_tuple().exponent < -1:
            errors.append({"row": index, "field": "成绩", "message": "成绩最多保留一位小数"})
            continue
        rows.append(GradeImportRow(index, *values[:7], score.quantize(Decimal("0.1"))))
    if not rows and not errors:
        errors.append({"row": 0, "field": "file", "message": "Excel中没有可导入的成绩数据"})
    return rows, errors


def build_grade_template() -> bytes:
    workbook = Workbook()
    sheet = workbook.active
    sheet.title = "Sheet1"
    sheet.merge_cells("B1:I1")
    sheet["B1"] = "学生成绩表格"
    sheet["B1"].font = Font(size=16, bold=True)
    sheet["B1"].alignment = Alignment(horizontal="center")
    for column, header in enumerate(EXPECTED_HEADERS, 2):
        cell = sheet.cell(2, column, header)
        cell.font = Font(bold=True, color="FFFFFF")
        cell.fill = PatternFill("solid", fgColor="2F75B5")
        cell.alignment = Alignment(horizontal="center")
    example = ["例如", "2025-2026", "2026春", "电商2501", "蒋强", "电商", "DS1001", "市场营销", 89]
    for column, value in enumerate(example, 1):
        sheet.cell(3, column, value)
    sheet.column_dimensions["A"].width = 9
    for column in "BCDFG":
        sheet.column_dimensions[column].width = 16
    sheet.column_dimensions["E"].width = 18
    sheet.column_dimensions["H"].width = 22
    sheet.column_dimensions["I"].width = 12
    sheet.freeze_panes = "B3"
    buffer = BytesIO()
    workbook.save(buffer)
    return buffer.getvalue()


__all__ = ["GradeImportRow", "build_grade_template", "parse_grade_workbook"]
