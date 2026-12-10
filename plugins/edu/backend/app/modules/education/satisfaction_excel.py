from __future__ import annotations

import io
from typing import Any

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

from app.framework.export.xlsx_builder import XLSX_MEDIA_TYPE


RATING_COLUMNS = [
    ("very_satisfied", "非常满意"),
    ("satisfied", "满意"),
    ("dissatisfied", "不满意"),
    ("very_dissatisfied", "非常不满意"),
]


def _style_sheet(sheet, widths: list[int]) -> None:
    header_fill = PatternFill("solid", fgColor="1F4E78")
    for cell in sheet[1]:
        cell.fill = header_fill
        cell.font = Font(color="FFFFFF", bold=True)
        cell.alignment = Alignment(horizontal="center", vertical="center")
    sheet.freeze_panes = "A2"
    sheet.auto_filter.ref = sheet.dimensions
    for index, width in enumerate(widths, 1):
        sheet.column_dimensions[get_column_letter(index)].width = width
    for row in sheet.iter_rows(min_row=2):
        for cell in row:
            cell.alignment = Alignment(vertical="top", wrap_text=True)


def build_satisfaction_export(data: dict[str, Any]) -> bytes:
    workbook = Workbook()
    summary = workbook.active
    summary.title = "汇总统计"
    summary.append(
        [
            "调查月份",
            "班级",
            "课程名称",
            "教师姓名",
            "非常满意",
            "满意",
            "不满意",
            "非常不满意",
            "有效评价数",
            "满意率",
        ]
    )
    for item in data.get("items", []):
        counts = item.get("counts", {})
        summary.append(
            [
                data.get("month"),
                data.get("class_name"),
                item.get("course_name"),
                item.get("teacher_name"),
                counts.get("very_satisfied", 0),
                counts.get("satisfied", 0),
                counts.get("dissatisfied", 0),
                counts.get("very_dissatisfied", 0),
                item.get("total", 0),
                float(item.get("satisfaction_rate", 0)) / 100,
            ]
        )
        summary.cell(summary.max_row, 10).number_format = "0.0%"
    _style_sheet(summary, [13, 24, 20, 16, 12, 10, 10, 14, 12, 12])

    detail = workbook.create_sheet("答卷明细")
    detail.append(
        [
            "调查月份",
            "班级",
            "学号",
            "学生姓名",
            "提交选择",
            "提交时间",
            "课程名称",
            "教师姓名",
            "满意度",
            "说明",
        ]
    )
    identity_labels = {"real_name": "实名", "anonymous": "匿名"}
    for response in data.get("responses", []):
        for answer in response.get("answers", []):
            detail.append(
                [
                    data.get("month"),
                    data.get("class_name"),
                    response.get("student_no") or "",
                    response.get("student_name"),
                    identity_labels.get(response.get("identity_mode_code"), response.get("identity_mode_code")),
                    response.get("submitted_at"),
                    answer.get("course_name"),
                    answer.get("teacher_name"),
                    answer.get("rating_label"),
                    answer.get("explanation") or "",
                ]
            )
    _style_sheet(detail, [13, 24, 16, 14, 12, 20, 20, 16, 14, 36])

    output = io.BytesIO()
    workbook.save(output)
    return output.getvalue()


__all__ = ["XLSX_MEDIA_TYPE", "build_satisfaction_export"]
