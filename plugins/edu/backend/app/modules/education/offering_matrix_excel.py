"""学校横向开课表解析；保留合并表头路径，不执行公式或按加号拆班。"""
import hashlib
import re
import unicodedata
from io import BytesIO
from pathlib import PurePath
from zipfile import ZipFile
from openpyxl import load_workbook,Workbook
from openpyxl.styles import Font,Alignment,Border,Side
from openpyxl.utils import get_column_letter
from app.core.exceptions import AppException

MAX_BYTES=10*1024*1024
META={'年级','班级','班级名称','班级编号','班型','预计人数','人数','班主任','班主任姓名','备注','合计','总计'}


def text(v):
    if isinstance(v,float) and v.is_integer():v=int(v)
    return unicodedata.normalize('NFKC',str(v if v is not None else '')).strip()


def key(v):return re.sub(r'\s+','',text(v)).casefold()


def grids(data,filename):
    if len(data)>MAX_BYTES:raise AppException('文件不能超过10MB',422)
    suffix=PurePath(filename).suffix.lower()
    if suffix=='.xlsx':
        with ZipFile(BytesIO(data)) as z:
            if sum(i.file_size for i in z.infolist())>80*1024*1024:raise AppException('表格内容过大',422)
        cached=load_workbook(BytesIO(data),data_only=True,keep_links=False)
        formulas=load_workbook(BytesIO(data),data_only=False,keep_links=False)
        try:
            for sheet in cached:
                if sheet.max_row>2000 or sheet.max_column>160:raise AppException('每张表最多2000行、160列',422)
                grid=[list(r) for r in sheet.values]
                for area in sheet.merged_cells.ranges:
                    value=grid[area.min_row-1][area.min_col-1]
                    for r in range(area.min_row-1,area.max_row):
                        for c in range(area.min_col-1,area.max_col):grid[r][c]=value
                missing={(c.row-1,c.column-1) for row in formulas[sheet.title] for c in row if c.data_type=='f' and sheet.cell(c.row,c.column).value is None}
                yield sheet.title,grid,missing
        finally:cached.close();formulas.close()
    elif suffix=='.xls':
        import xlrd
        book=xlrd.open_workbook(file_contents=data,formatting_info=True)
        try:
            for sheet in book.sheets():
                if sheet.nrows>2000 or sheet.ncols>160:raise AppException('每张表最多2000行、160列',422)
                grid=[sheet.row_values(r) for r in range(sheet.nrows)]
                for r0,r1,c0,c1 in sheet.merged_cells:
                    for r in range(r0,r1):
                        for c in range(c0,c1):grid[r][c]=grid[r0][c0]
                yield sheet.name,grid,set()
        finally:book.release_resources()
    else:raise AppException('请选择xls或xlsx文件',422)


def weekly(v):
    if isinstance(v,bool):raise ValueError()
    value=float(text(v))
    if not value.is_integer() or not 0<=value<=40:raise ValueError()
    return int(value)


def parse_grid(name,grid,missing):
    header=next((i for i,r in enumerate(grid[:15]) if any(key(v) in {'班级','班级名称'} for v in r)),None)
    if header is None:return None
    class_col=next(i for i,v in enumerate(grid[header]) if key(v) in {'班级','班级名称'})
    meta_cols={key(v):i for i,v in enumerate(grid[header]) if key(v) in META}
    def is_body(r):
        if not text(r[class_col]) or key(r[class_col]) in META:return False
        if key(r[class_col]) in {'小计','总计','合计','说明'}:return False
        if sum(bool(text(v)) for v in r)==1 or '班' in text(r[class_col]) or re.search(r'\d{2,}',text(r[class_col])):return True
        if '班型' in meta_cols and text(r[meta_cols['班型']]) in {'升学','技能','升学班','技能班'}:return True
        for i,v in enumerate(r):
            if i in meta_cols.values() or v in (None,''):continue
            try:weekly(v);return True
            except (ValueError,TypeError):pass
        return False
    start=next((i for i in range(header+1,min(header+12,len(grid))) if is_body(grid[i])),None)
    if start is None:raise AppException(f'工作表“{name}”没有识别到班级和周课时数据，请核对表头',422)
    columns=[]
    for c in range(len(grid[header])):
        path=[];label_row=header+1
        for r in range(header,start):
            label=text(grid[r][c])
            if label and (not path or label!=path[-1]):path.append(label);label_row=r+1
        if not path or any(key(v) in META for v in path):continue
        columns.append(dict(column_no=c+1,row_no=label_row,path=' / '.join(path)[:1000],name=path[-1]))
    if not columns:raise AppException('没有识别到具体课程列，请在专业分组下填写课程名称',422)
    rows=[];errors=[]
    for rno,r in enumerate(grid[start:],start+1):
        label=text(r[class_col])
        if not label or key(label) in {'合计','总计','小计','说明','备注'}:continue
        if label.startswith(('说明:','说明：','备注:','备注：')):continue
        if len(label)>128:errors.append(dict(row=rno,column=class_col+1,message='班级名称过长'));continue
        forecast=None
        value=r[meta_cols.get('预计人数',meta_cols.get('人数',-1))] if any(v in meta_cols for v in ('预计人数','人数')) else None
        if value not in (None,''):
            try:
                forecast=int(float(text(value)))
                if float(text(value))!=forecast or not 0<=forecast<=10000:raise ValueError()
            except (ValueError,TypeError):errors.append(dict(row=rno,column=0,message='预计人数须为0至10000的整数'))
        cells=[]
        for col in columns:
            c=col['column_no']-1;v=r[c]
            if (rno-1,c) in missing:
                errors.append(dict(row=rno,column=c+1,message='公式尚无计算结果，请在Excel中重新计算并保存后导入'));continue
            if v in (None,'') or not text(v):continue
            try:value=weekly(v)
            except (ValueError,TypeError):errors.append(dict(row=rno,column=c+1,message=f"{col['name']}的周课时须为0至40的整数"));continue
            cells.append(dict(column_no=c+1,source_course_path=col['path'],weekly_periods=value))
        rows.append(dict(row_no=rno,source_class_name=label,expected_student_count=forecast,cells=cells))
    if len(rows)>500 or sum(len(r['cells']) for r in rows)>5000:raise AppException('一次最多500个班级、5000个开课单元格',422)
    return dict(sheet_name=name,class_column_no=class_col+1,columns=columns,classes=rows,errors=errors)


def parse(data,filename,sheet_name=''):
    try:
        sheets=list(grids(data,filename))
        parsed=[]
        for name,grid,missing in sheets:
            if sheet_name and name!=sheet_name:continue
            item=parse_grid(name,grid,missing)
            if item:parsed.append(item)
        if not parsed:raise AppException('没有找到含“班级”表头的开课安排表',422)
        result=parsed[0]
        return {**result,'sheet_names':[name for name,_,_ in sheets],'file_name':filename[:255],'file_digest':hashlib.sha256(data).hexdigest()}
    except AppException:raise
    except Exception as exc:raise AppException('表格无法读取，请确认文件完整、未加密，表头和课程数据在同一工作表',422) from exc


def template(classes,courses,majors,*,academic_start_year=None,class_sizes=None,head_teachers=None):
    """校方原件的四层表格：标题、课程类别、专业方向、具体课程。

    只复用原件结构与样式，课程/班级由已授权的当前学校资料生成，不固化原件业务数据。
    """
    public_order={name:i for i,name in enumerate(('语文','数学','英语','政治','历史','信息技术','体育','艺术'))}
    public=sorted((c for c in courses if c.course_type_code!='professional'),key=lambda c:(public_order.get(c.course_name,99),c.course_no))
    professional=sorted((c for c in courses if c.course_type_code=='professional'),key=lambda c:(majors.get(c.major_id,'其他专业课程'),c.course_no))
    courses=public+professional
    def grade(c):return academic_start_year-c.cohort+1 if academic_start_year is not None else (c.grade_level or 0)
    classes=sorted(classes,key=lambda c:(grade(c)<=0,grade(c),c.class_no,c.class_name))
    class_sizes=class_sizes or {};head_teachers=head_teachers or {}
    book=Workbook();book.properties.creator='User';s=book.active;s.title='开课安排'
    end_col=5+len(courses);end_letter=get_column_letter(end_col)
    s.cell(1,1,'开课标准、任课教师及班主任安排一览表');s.merge_cells(start_row=1,end_row=1,start_column=1,end_column=end_col)
    for col,label in enumerate(('年级','班级','班型','预计人数'),1):
        s.cell(2,col,label);s.merge_cells(start_row=2,end_row=4,start_column=col,end_column=col)
    s.cell(2,end_col,'班主任');s.merge_cells(start_row=2,end_row=4,start_column=end_col,end_column=end_col)
    def band(row,start,end,label):
        s.cell(row,start,label)
        if end>start:s.merge_cells(start_row=row,end_row=row,start_column=start,end_column=end)
    if public:band(2,5,4+len(public),'公共基础课')
    if professional:band(2,5+len(public),4+len(courses),'专业课')
    for col,c in enumerate(public,5):
        s.cell(3,col,c.course_name);s.merge_cells(start_row=3,end_row=4,start_column=col,end_column=col)
    start=5+len(public)
    while start<end_col:
        major_id=courses[start-5].major_id;stop=start
        while stop+1<end_col and courses[stop+1-5].major_id==major_id:stop+=1
        band(3,start,stop,majors.get(major_id,'其他专业课程'))
        for col in range(start,stop+1):s.cell(4,col,courses[col-5].course_name)
        start=stop+1
    for row,c in enumerate(classes,5):
        number=grade(c);label={1:'高一',2:'高二',3:'高三'}.get(number,f'{number}年级' if number>0 else '')
        s.cell(row,1,label);s.cell(row,2,c.class_name)
        # 系统“班级类型”是行政/教学班，不能冒充校方的升学/技能班型。
        s.cell(row,4,class_sizes.get(c.id) or None);s.cell(row,end_col,head_teachers.get(c.id) or None)
    first=5
    while first<5+len(classes):
        last=first
        while last+1<5+len(classes) and grade(classes[last+1-5])==grade(classes[first-5]):last+=1
        if last>first:s.merge_cells(start_row=first,end_row=last,start_column=1,end_column=1)
        first=last+1
    total=5+len(classes);s.cell(total,1,'合计');s.merge_cells(start_row=total,end_row=total,start_column=1,end_column=3)
    if classes:
        for col in range(4,end_col):
            letter=get_column_letter(col);s.cell(total,col,f'=SUM({letter}5:{letter}{total-1})')
    edge=Side(style='thin',color='000000')
    for row in s.iter_rows(min_row=2,max_row=total,max_col=end_col):
        for cell in row:
            cell.font=Font(name='宋体',size=11,color='000000')
            cell.alignment=Alignment(horizontal='center',vertical='center',wrap_text=True)
            cell.border=Border(left=edge,right=edge,top=edge,bottom=edge)
            if cell.row>=5 and 4<=cell.column<end_col:cell.number_format='0;-0;;@'
    s['A1'].font=Font(name='宋体',size=14,bold=True,color='000000');s['A1'].alignment=Alignment(horizontal='center',vertical='center')
    s.row_dimensions[1].height=30;s.row_dimensions[2].height=26;s.row_dimensions[3].height=38;s.row_dimensions[4].height=54
    for row in range(5,total+1):s.row_dimensions[row].height=26
    for col in range(1,end_col+1):s.column_dimensions[get_column_letter(col)].width=11 if col<5+len(public) else 16
    for col,width in {'A':8,'B':26,'C':9,'D':11,end_letter:13}.items():s.column_dimensions[col].width=width
    s.freeze_panes='E5';s.sheet_view.showGridLines=False
    s.print_title_rows='1:4';s.print_area=f'A1:{end_letter}{total}'
    s.page_setup.orientation='landscape';s.page_setup.paperSize=s.PAPERSIZE_A3
    s.page_setup.fitToWidth=1;s.page_setup.fitToHeight=0;s.sheet_properties.pageSetUpPr.fitToPage=True
    s.print_options.horizontalCentered=True
    out=BytesIO();book.save(out);return out.getvalue()
