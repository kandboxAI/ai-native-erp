"""当前筛选结果的学生年度核算明细和合计；不生成另一套老师汇总。"""
from io import BytesIO
from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill
from openpyxl.utils import get_column_letter
from .settlement_export import append_row

from .ledger_fields import FIELDS

EXPORT_COLUMNS = [(field['key'], field['label']) for field in FIELDS]


def build_workbook(data, labels=None):
    labels = labels or {}
    book = Workbook()
    sheet = book.active
    sheet.title = '招生核算明细'
    append_row(sheet, [f"招生核算 · {data['academic_year_name']}"])
    sheet.merge_cells(start_row=1, start_column=1, end_row=1, end_column=len(EXPORT_COLUMNS))
    append_row(sheet, [f"当前筛选结果，共{data['total']}人；未登记{data['summary']['unregistered_count']}人；单位：元"])
    sheet.merge_cells(start_row=2, start_column=1, end_row=2, end_column=len(EXPORT_COLUMNS))
    append_row(sheet, [label for _,label in EXPORT_COLUMNS])
    money_columns = [i for i,(key,_) in enumerate(EXPORT_COLUMNS, 1) if key.endswith('_amount')]
    for row in data['items']:
        values = dict(row, gender_code=labels.get('md_gender',{}).get(row['gender_code'],row['gender_code']),
            student_status_code=labels.get('edu_student_status',{}).get(row['student_status_code'], row['student_status_code']),
            billing_cycle_code='按年' if row['billing_cycle_code']=='year' else '按期')
        append_row(sheet, [values.get(key) for key,_ in EXPORT_COLUMNS], money_columns)
    last = sheet.max_row
    append_row(sheet, [data['summary'].get(key) if key.endswith('_amount') else ('合计' if i==0 else None)
        for i,(key,_) in enumerate(EXPORT_COLUMNS)], money_columns)
    for cell in sheet[3]:
        cell.font = Font(color='FFFFFF', bold=True)
        cell.fill = PatternFill('solid', fgColor='245A81')
    for cell in sheet[sheet.max_row]:
        cell.font = Font(bold=True)
    for i in range(1, len(EXPORT_COLUMNS)+1):
        sheet.column_dimensions[get_column_letter(i)].width = 20 if i>8 else 16
    sheet.freeze_panes = 'C4'
    sheet.auto_filter.ref = f'A3:{get_column_letter(len(EXPORT_COLUMNS))}{last}'
    output = BytesIO()
    book.save(output)
    return output.getvalue()
