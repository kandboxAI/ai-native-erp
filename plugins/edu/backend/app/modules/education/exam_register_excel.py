"""整班全科动态模板：绑定考试、班级与评分项指纹，拒绝错误或过期模板。"""
from io import BytesIO
from hashlib import sha256
from decimal import Decimal,InvalidOperation
import json
from zipfile import ZipFile,BadZipFile
from openpyxl import Workbook,load_workbook
from openpyxl.styles import Alignment,Font,PatternFill,Border,Side
from openpyxl.comments import Comment
from openpyxl.utils import get_column_letter
from .exam_register_schemas import MarksWrite,MarkWrite
from app.core.exceptions import AppException

def signature(exam_id,class_id,configs):
    # 已有录分状态不属于模板结构；普通录分不使下载的模板失效。
    configs=[c | {'has_scores': False} for c in configs]
    return sha256(json.dumps(dict(exam_id=str(exam_id),class_id=str(class_id),configs=configs),sort_keys=True,ensure_ascii=False).encode()).hexdigest()

def text(value):
    value=str(value or '')
    return "'"+value if value.startswith(('=','+','-','@')) else value

def template(exam_id,class_id,version_no,configs,rows):
    wb=Workbook();ws=wb.active;ws.title='成绩录入'
    for col,name in enumerate(('学号','姓名'),1):ws.cell(1,col,name);ws.merge_cells(start_row=1,start_column=col,end_row=2,end_column=col)
    col=3
    for config in configs:
        start=col
        for item in config['items']:
            ws.cell(2,col,f"{item['item_name']}\n满分{item['full_score']:g} · 占比{item['weight_ratio']:g}%")
            ws.cell(2,col).comment=Comment('填写本项原始得分；缺考时在该科任一分项填写“缺考”，其他分项留空。空白表示尚未录入。','系统')
            col+=1
        ws.cell(1,start,text(config['subject_name']))
        if col-start>1:ws.merge_cells(start_row=1,start_column=start,end_row=1,end_column=col-1)
    for n,row in enumerate(rows,3):
        ws.cell(n,1,text(row['student_no']));ws.cell(n,1).number_format='@';ws.cell(n,2,text(row['student_name']))
        col=3
        for config in configs:
            score=row['scores'][config['subject_id']]
            for index,item in enumerate(score['items']):
                ws.cell(n,col,'缺考' if score['is_absent'] and index==0 else item['score_value'] if not score['is_absent'] else None);col+=1
    side=Side(style='thin',color='D8E1EA')
    for cells in ws:
        for cell in cells:
            cell.border=Border(left=side,right=side,top=side,bottom=side);cell.alignment=Alignment(horizontal='center',vertical='center',wrap_text=True)
            if cell.row<3:cell.fill=PatternFill('solid',fgColor='DDEAF5');cell.font=Font(bold=True)
    for column in range(1,col):ws.column_dimensions[get_column_letter(column)].width=22
    ws.row_dimensions[1].height=26;ws.row_dimensions[2].height=38;ws.freeze_panes='C3'
    meta=wb.create_sheet('_考试模板');meta.sheet_state='veryHidden'
    for key,value in dict(exam_id=str(exam_id),class_id=str(class_id),version_no=version_no,signature=signature(exam_id,class_id,configs)).items():meta.append([key,value])
    stream=BytesIO();wb.save(stream);return stream.getvalue()

def parse(content,exam_id,class_id,version_no,configs,rows):
    try:
        with ZipFile(BytesIO(content)) as z:
            if sum(i.file_size for i in z.infolist())>40*1024*1024:raise AppException('Excel解压后过大，请使用系统模板',422)
        wb=load_workbook(BytesIO(content),read_only=True,data_only=False)
    except (BadZipFile,ValueError,KeyError):raise AppException('文件不是有效的Excel工作簿',422) from None
    if '_考试模板' not in wb.sheetnames or '成绩录入' not in wb.sheetnames:raise AppException('请使用当前考试、班级下载的成绩模板',422)
    meta={r[0]:r[1] for r in wb['_考试模板'].iter_rows(values_only=True) if len(r)>=2}
    if str(meta.get('exam_id'))!=str(exam_id) or str(meta.get('class_id'))!=str(class_id):raise AppException('该模板属于其他考试或班级',422)
    if meta.get('signature')!=signature(exam_id,class_id,configs):raise AppException('科目或评分设置已更新，请重新下载模板后导入',409)
    ws=wb['成绩录入'];expected=2+sum(len(c['items']) for c in configs)
    if ws.max_row>5002 or ws.max_column!=expected:raise AppException('模板列已改变或超过5000名学生，请重新下载模板',422)
    students={str(r['student_no']):r for r in rows};seen=set();marks=[];errors=[]
    for n,cells in enumerate(ws.iter_rows(min_row=3),3):
        values=[c.value for c in cells]
        if all(v is None for v in values):continue
        no=str(values[0] or '').strip();name=str(values[1] or '').strip();student=students.get(no)
        if not student or name!=student['student_name']:
            errors.append(dict(row=n,message='学号、姓名与本次考试名单不一致'));continue
        if no in seen:errors.append(dict(row=n,message='学生重复出现'));continue
        seen.add(no);column=2
        for config in configs:
            current=student['scores'][config['subject_id']];raw=values[column:column+len(config['items'])];column+=len(raw)
            absent=any(str(v).strip()=='缺考' for v in raw if v is not None)
            if absent and any(v is not None and str(v).strip() not in {'','缺考'} for v in raw):
                errors.append(dict(row=n,message=f"{config['subject_name']}缺考时不能同时填写分数"));continue
            item_values={}
            for item,value in zip(config['items'],raw):
                if absent or value is None or str(value).strip()=='':item_values[item['id']]=None;continue
                try:
                    score=Decimal(str(value))
                    if not score.is_finite() or score<0 or score>Decimal(str(item['full_score'])) or score!=score.quantize(Decimal('.01')):raise InvalidOperation()
                    item_values[item['id']]=score
                except (InvalidOperation,ValueError):errors.append(dict(row=n,message=f"{config['subject_name']}·{item['item_name']}须填写0至{item['full_score']:g}的数字，最多两位小数"))
            marks.append(MarkWrite(mark_id=current['mark_id'],is_absent=absent,values=item_values))
    wb.close()
    if not seen and not errors:errors.append(dict(row=3,message='没有可导入的学生成绩'))
    return MarksWrite(version_no=version_no,marks=marks,reason='整班全科成绩导入'),errors,len(seen)
