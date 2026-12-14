"""收费价格模板；仅输出范围对象与待填写的金额。"""
from io import BytesIO
from collections import Counter
from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill, Border, Side
from app.core.exceptions import AppException


def price_template(scope, options):
    labels={'grade':'年级','major':'专业','grade_major':'年级与专业','class':'班级'}
    if scope not in labels:raise AppException('请选择模板适用范围',400)
    majors=options.get('majors',[]);classes=options.get('classes',[])
    def names(items):
        counts=Counter(item['label'] for item in items)
        return [item['label'] if counts[item['label']]==1 else str(item['value']) for item in items]
    rows=[];label=labels[scope]
    if scope=='grade':rows=[[label,f'{g}年级','','',None] for g in (1,2,3)]
    if scope=='major':rows=[[label,'',name,'',None] for name in names(majors)]
    if scope=='grade_major':rows=[[label,f'{g}年级',name,'',None] for g in (1,2,3) for name in names(majors)]
    if scope=='class':rows=[[label,'','',name,None] for name in names(classes)]
    if not rows:raise AppException('当前没有可用的专业或班级，请先维护基础资料',409)
    book=Workbook();sheet=book.active;sheet.title='价格'
    sheet.append(['适用范围','年级','专业','班级','金额'])
    for row in rows:sheet.append(row)
    sheet.freeze_panes='A2';sheet.auto_filter.ref=sheet.dimensions
    border=Border(bottom=Side(style='thin',color='CBD5E1'))
    for cell in sheet[1]:
        cell.fill=PatternFill('solid',fgColor='245B88')
        cell.font=Font(name='微软雅黑',size=11,bold=True,color='FFFFFF')
        cell.alignment=Alignment(horizontal='center',vertical='center');cell.border=border
    sheet.row_dimensions[1].height=30
    for col,width in [('A',18),('B',14),('C',36),('D',36),('E',20)]:sheet.column_dimensions[col].width=width
    for row in sheet.iter_rows(min_row=2):
        for cell in row:
            cell.font=Font(name='微软雅黑',size=11,color='334155')
            cell.alignment=Alignment(vertical='center',horizontal='left')
        row[4].number_format='0.00';row[4].fill=PatternFill('solid',fgColor='FFF4D6')
        sheet.row_dimensions[row[0].row].height=24
    notes=book.create_sheet('填写说明');notes.append(['填写金额；不收费填0；不使用的行请删除。'])
    notes.column_dimensions['A'].width=64
    output=BytesIO();book.save(output);return output.getvalue()
