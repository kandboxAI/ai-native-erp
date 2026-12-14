"""成绩单内的补考重修模板；版本标识隐藏，教师只维护可读列。"""
from datetime import datetime
from io import BytesIO
from openpyxl import Workbook, load_workbook
from openpyxl.styles import Font, PatternFill
from app.core.exceptions import AppException
from app.framework.datetime_local import local_now
from .remediation_schemas import RemediationRowWrite, RemediationWrite

HEADERS=['成绩标识','学号','姓名','处理类型','处理日期','分数','本次缺考','说明','上次版本']


def template(data):
    wb=Workbook();ws=wb.active;ws.title='补考重修'
    ws.append(HEADERS)
    for row in data['list']:
        latest=row['latest']
        ws.append([row['score_id'],row['student_no'],row['student_name'],
            '重修' if row['state_key']=='pending_retake' else '补考',local_now().date().isoformat(),
            None,'否',None,latest['id'] if latest else None])
    for cell in ws[1]:
        cell.font=Font(bold=True,color='FFFFFF');cell.fill=PatternFill('solid',fgColor='365E80')
    # 学号和姓名始终作为文字写入，不让业务文本成为Excel公式。
    for row in ws:
        for cell in row:
            if isinstance(cell.value,str):cell.data_type='s'
    ws.freeze_panes='B2';ws.auto_filter.ref=ws.dimensions
    for column in 'BCDEFGH':ws.column_dimensions[column].width=20 if column!='H' else 40
    ws.column_dimensions['A'].hidden=True;ws.column_dimensions['I'].hidden=True
    note=wb.create_sheet('填写说明')
    for text in ['只填写本成绩单名单；不修改学号、姓名及隐藏标识。',
                 '处理类型填写补考或重修，处理日期格式YYYY-MM-DD。',
                 '有分数时填写分数；缺考填“是”，分数留空。未填写结果的行会跳过。',
                 '导入为增量追加，保留原成绩及此前结果；一行出错则整份不保存。',
                 '保存后再次导入旧模板可能提示版本变化，请重新下载，避免覆盖他人的新结果。']:
        note.append([text])
    note.column_dimensions['A'].width=110
    stream=BytesIO();wb.save(stream);return stream.getvalue()


def parse(content):
    try:wb=load_workbook(BytesIO(content),read_only=True,data_only=False)
    except Exception as exc:raise AppException('Excel无法读取，请使用下载的.xlsx模板',status_code=422) from exc
    try:
        if '补考重修' not in wb.sheetnames:raise AppException('找不到“补考重修”工作表，请使用下载的模板',status_code=422)
        ws=wb['补考重修']
        if ws.max_row>501:raise AppException('一次最多导入500名学生，请分批导入',status_code=422)
        rows=ws.iter_rows(values_only=True)
        if list(next(rows,()))[:9]!=HEADERS:raise AppException('表头不匹配，请重新下载补考重修模板',status_code=422)
        items=[];errors=[];identities={}
        for number,values in enumerate(rows,2):
            values=list(values)+[None]*9
            raw_id,no,name,kind,day,score,absent,remark,version=values[:9]
            absent_text=str(absent or '').strip()
            if score in (None,'') and absent_text in {'否','0','false','False',''}:continue
            try:
                if any(isinstance(v,str) and v.startswith('=') for v in values[:9]):
                    raise ValueError('请填写实际结果，不能使用公式')
                if absent_text not in {'是','否','1','0','true','false','True','False',''}:
                    raise ValueError('本次缺考只能填写是或否')
                if isinstance(day,datetime):day=day.date()
                data=RemediationRowWrite(score_id=raw_id,expected_latest_id=version or None,
                    kind_key={'补考':'makeup','重修':'retake'}.get(str(kind).strip(),str(kind).strip()),
                    attempt_date=day,score_value=score if score not in (None,'') else None,
                    is_absent=absent_text in {'是','1','true','True'},remark=remark)
                if data.score_id in identities:raise ValueError('同一学生出现多行，请合并后导入')
                identities[data.score_id]=(str(no or '').strip(),str(name or '').strip(),number)
                items.append(data)
            except Exception as exc:
                from pydantic import ValidationError
                message = ('本行格式不正确，请核对日期、分数、类型和原模板标识'
                           if isinstance(exc,ValidationError) or not isinstance(exc,ValueError) else str(exc))
                errors.append({'row_number':number,'message':message})
        if errors:return None,errors,identities
        if not items:raise AppException('没有填写可导入的结果，请填写分数或标记本次缺考',status_code=422)
        return RemediationWrite(rows=items),[],identities
    finally:wb.close()
