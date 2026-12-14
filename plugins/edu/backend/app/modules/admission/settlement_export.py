"""招生负责人按月导出已保存核算；不重算，不确认或锁定记录。"""
from decimal import Decimal
from io import BytesIO

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter
from openpyxl.cell.cell import ILLEGAL_CHARACTERS_RE
from starlette.concurrency import run_in_threadpool

from app.framework.datetime_local import local_now, format_display_datetime
from app.framework.db.session import get_session_context
from .activity_repository import monthly_settlement_export


def append_row(sheet, values, money_columns=()):
    sheet.append([ILLEGAL_CHARACTERS_RE.sub('', value) if isinstance(value, str) else value for value in values])
    for cell in sheet[sheet.max_row]:
        if isinstance(cell.value, str):
            # 姓名、说明等始终作为文本，避免Excel把用户输入解释成公式。
            cell.data_type = "s"
        if cell.column in money_columns and isinstance(cell.value, (Decimal, int, float)):
            cell.number_format = '#,##0.00;[Red]-#,##0.00'
        cell.alignment = Alignment(vertical="center", wrap_text=True)


def create_sheet(book, name, month, headers, widths, generated_at):
    sheet = book.create_sheet(name)
    sheet.append([f"招生核算 · {name}"])
    sheet.merge_cells(start_row=1, start_column=1, end_row=1, end_column=len(headers))
    sheet['A1'].font = Font(name="微软雅黑", size=16, bold=True, color="16324F")
    append_row(sheet, [f"核算月份：{month}    导出时间：{generated_at}    金额单位：元    范围：已保存核算"])
    sheet.merge_cells(start_row=2, start_column=1, end_row=2, end_column=len(headers))
    sheet.append([])
    append_row(sheet, headers)
    for cell in sheet[4]:
        cell.fill = PatternFill("solid", fgColor="245A81")
        cell.font = Font(name="微软雅黑", bold=True, color="FFFFFF")
    for i, width in enumerate(widths, 1):
        sheet.column_dimensions[get_column_letter(i)].width = width
    sheet.freeze_panes = "A5"
    sheet.print_title_rows = "1:4"
    sheet.sheet_properties.pageSetUpPr.fitToPage = True
    sheet.page_setup.orientation = 'landscape'
    sheet.page_setup.paperSize = sheet.PAPERSIZE_A4
    sheet.page_setup.fitToWidth = 1
    sheet.page_setup.fitToHeight = 0
    return sheet


def build_workbook(month, rows, lines, *, generated_at=None):
    book = Workbook()
    book.remove(book.active)
    generated_at = generated_at or format_display_datetime(local_now())
    summary = create_sheet(book, "核算汇总", month,
        ["学校", "招生老师编号", "招生老师", "核算月份", "结清人数", "每人佣金标准", "减免扣减系数",
         "佣金合计", "人工调整额", "最终金额", "调整说明", "记录更新时间"],
        [22, 18, 18, 14, 12, 18, 18, 18, 18, 18, 40, 23], generated_at)
    lookup = {}
    for row, teacher_name, teacher_no, school_name in rows:
        lookup[row.id] = (row, teacher_name or teacher_no, teacher_no, school_name or "组织资料不可用")
        append_row(summary, [school_name or "组织资料不可用", teacher_no, teacher_name or teacher_no, month,
            row.paid_count, row.base_per_student_snapshot, row.reduction_factor_snapshot, row.commission_amount,
            row.adjustment_amount, row.total_amount, row.remark or "", format_display_datetime(row.updated_at)],
            (6, 8, 9, 10))
        summary.cell(summary.max_row, 7).number_format = '0.0000'
    summary.auto_filter.ref = f"A4:L{summary.max_row}"
    append_row(summary, ["合计", "", "", month, sum(row.paid_count for row, *_ in rows), None, None,
        sum((row.commission_amount for row, *_ in rows), Decimal('0')),
        sum((row.adjustment_amount for row, *_ in rows), Decimal('0')),
        sum((row.total_amount for row, *_ in rows), Decimal('0')), "", ""], (8, 9, 10))
    for cell in summary[summary.max_row]:
        cell.font = Font(bold=True)
        cell.fill = PatternFill('solid', fgColor='E6EFF7')
    details = create_sheet(book, "学生明细", month,
        ["学校", "招生老师编号", "招生老师", "核算月份", "报名编号或学号", "学生姓名", "核算日期", "已结清", "申请减免", "个人佣金"],
        [22, 18, 18, 14, 28, 18, 16, 12, 18, 18], generated_at)
    for line in lines:
        _, teacher_name, teacher_no, school_name = lookup[line.settlement_id]
        append_row(details, [school_name, teacher_no, teacher_name, month, line.student_no_snapshot,
            line.student_name_snapshot, line.paid_on_snapshot, "是" if line.is_paid_snapshot else "否",
            line.tuition_reduction_snapshot, line.commission_amount], (9, 10))
        details.cell(details.max_row, 7).number_format = 'yyyy-mm-dd'
    details.auto_filter.ref = f"A4:J{details.max_row}"
    output = BytesIO()
    book.save(output)
    return output.getvalue()


async def export_month(query, user):
    async with get_session_context() as session:
        rows, lines = await monthly_settlement_export(session, query.month, user)
    return await run_in_threadpool(build_workbook, query.month, rows, lines)
