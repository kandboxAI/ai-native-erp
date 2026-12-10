"""教学检查登记表打印布局；仅含课程安排与空白记录人。"""
from io import BytesIO
from collections import defaultdict
from unicodedata import east_asian_width
from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter

CHECKLIST = ("1、教师是否出现迟到、早退、旷课、私自调课等情况；\n"
             "2、任课教师是否出现随意接打电话等与课堂教学无关的事情；\n"
             "3、课堂秩序是否出现混乱，是否出现大面积学生睡觉、玩手机；\n"
             "4、任课教师授课是否携带教案。")

def safe_text(value):
    text = str(value or '')
    return "'"+text if text.startswith(('=','+','-','@')) else text


def daily_cells(page, slots):
    """每个班级每个教学节次的课程文本、课时数；连排展开、双教师不翻倍。"""
    cells=defaultdict(list); counts=defaultdict(int); seen=set()
    slot_ids=[str(s['id']) for s in slots]
    for lesson in page['lessons']:
        code=lesson.get('occurrence_code','regular')
        if code=='moved_out':continue
        occupied=[str(v) for v in lesson.get('occupied_slot_ids',[])]
        if len(occupied)<int(lesson.get('consecutive_periods') or 1):
            # 按源作息的可排节次展开，不把午休等非排课时段算入连排。
            all_slots=[str(s['id']) for s in page['slots'] if s.get('is_schedulable',True)]
            start=str(lesson.get('start_slot_id'))
            if start in all_slots:
                i=all_slots.index(start)
                occupied=all_slots[i:i+int(lesson.get('consecutive_periods') or 1)]
        for slot_id in occupied:
            if slot_id not in slot_ids:continue
            identity=(str(lesson['class_id']),slot_id,lesson.get('occurrence_key') or str(lesson['id']),code)
            if identity in seen:continue
            seen.add(identity)
            course=lesson.get('course_name') or '课程'
            teachers=list(dict.fromkeys(n for n in [lesson.get('lead_teacher_name'),lesson.get('assistant_teacher_name')] if n))
            if code=='cancelled':text='停课'
            elif code=='self_study' and not lesson.get('is_fixed_duty'):text='自习'
            else:
                text=course+('（'+'、'.join(teachers)+'）' if teachers else '')
                if lesson.get('room_name'):text+='\n'+lesson['room_name']
            cells[(str(lesson['class_id']),slot_id)].append(text)
            course_type=page['course_types'].get(str(lesson.get('course_id')))
            if code not in {'cancelled','self_study'} and course_type not in {'activity','self_study'} and '自习' not in course:
                counts[str(lesson['class_id'])]+=1
    return cells,counts


def build_inspection_register(school,pages):
    workbook=Workbook();workbook.remove(workbook.active)
    thin=Side(style='thin',color='758596');border=Border(left=thin,right=thin,top=thin,bottom=thin)
    for page in pages:
        day=page['day'];sheet=workbook.create_sheet(day.isoformat())
        slots=[s for s in page['slots'] if s.get('is_teaching')]
        # 未配置作息时仍保留可打印的登记表结构，明确显示缺少配置。
        if not slots:slots=[dict(id='unconfigured',slot_name='未配置教学节次')]
        last=len(slots)+2
        sheet.merge_cells(start_row=1,start_column=1,end_row=1,end_column=last)
        sheet.cell(1,1,safe_text(f"{school}{day.year}年{day.month}月份{page['term_name']}教务科教学（实训）检查登记表"))
        sheet.row_dimensions[1].height=34
        sheet.merge_cells(start_row=2,start_column=1,end_row=2,end_column=last)
        week=f"第{page['week']}周" if page['week'] else ''
        sheet.cell(2,1,f"日期：{day:%Y.%m.%d}    星期：{'一二三四五六日'[day.isoweekday()-1]}    记录人：____________    {week}")
        sheet.row_dimensions[2].height=26
        headers=['节次 / 班级']+[s.get('slot_name') or s.get('label') or '节次' for s in slots]+['班级课时（节）']
        for column,title in enumerate(headers,1):sheet.cell(3,column,safe_text(title))
        sheet.row_dimensions[3].height=30
        cells,counts=daily_cells(page,slots)
        row=4;previous=None;total=0
        for klass in page['classes']:
            if klass['grade']!=previous:
                sheet.merge_cells(start_row=row,start_column=1,end_row=row,end_column=last)
                sheet.cell(row,1,f"{klass['grade']}年级")
                sheet.row_dimensions[row].height=22
                for c in sheet[row]:c.fill=PatternFill('solid',fgColor='EAF0F5')
                row+=1;previous=klass['grade']
            sheet.cell(row,1,safe_text(klass['name']))
            lines=2
            for column,slot in enumerate(slots,2):
                text='\n'.join(cells.get((klass['id'],str(slot['id'])),[]))
                sheet.cell(row,column,safe_text(text));lines=max(lines,sum(max(1,(sum(2 if east_asian_width(ch) in {'W','F'} else 1 for ch in line)+21)//22) for line in text.split('\n')))
            sheet.cell(row,last,counts.get(klass['id'],0));total+=counts.get(klass['id'],0)
            sheet.row_dimensions[row].height=max(45,lines*16+12);row+=1
        if page['note']:
            sheet.merge_cells(start_row=row,start_column=1,end_row=row,end_column=last)
            sheet.cell(row,1,safe_text(page['note']));sheet.row_dimensions[row].height=30;row+=1
        sheet.merge_cells(start_row=row,start_column=1,end_row=row,end_column=last-1)
        sheet.cell(row,1,'合计');sheet.cell(row,last,total);sheet.row_dimensions[row].height=26
        for c in sheet[row]:c.fill=PatternFill('solid',fgColor='EAF0F5')
        row+=1;sheet.cell(row,1,'巡查内容')
        sheet.merge_cells(start_row=row,start_column=2,end_row=row,end_column=last)
        sheet.cell(row,2,CHECKLIST);sheet.row_dimensions[row].height=76
        for cells_row in sheet.iter_rows(min_row=1,max_row=row,max_col=last):
            for cell in cells_row:
                cell.border=border;cell.font=Font(name='宋体',size=10,color='172B3A')
                cell.alignment=Alignment(horizontal='center',vertical='center',wrap_text=True)
        sheet.cell(1,1).font=Font(name='宋体',size=16,bold=True,color='172B3A')
        sheet.cell(2,1).alignment=Alignment(horizontal='center',vertical='center')
        sheet.cell(row,2).alignment=Alignment(horizontal='left',vertical='center',wrap_text=True)
        for c in sheet[3]:c.fill=PatternFill('solid',fgColor='DCE8F1');c.font=Font(name='宋体',size=11,bold=True)
        sheet.column_dimensions['A'].width=23
        for column in range(2,last):sheet.column_dimensions[get_column_letter(column)].width=22
        sheet.column_dimensions[get_column_letter(last)].width=12
        sheet.freeze_panes='B4';sheet.sheet_view.showGridLines=False
        sheet.print_title_rows='1:3';sheet.print_options.horizontalCentered=True
        sheet.page_setup.orientation='landscape';sheet.page_setup.paperSize=sheet.PAPERSIZE_A3
        sheet.page_setup.fitToWidth=1;sheet.page_setup.fitToHeight=0
        sheet.sheet_properties.pageSetUpPr.fitToPage=True
        sheet.page_margins.left=.25;sheet.page_margins.right=.25
        sheet.print_area=f"A1:{get_column_letter(last)}{row}"
        sheet.oddFooter.center.text='第 &P 页 / 共 &N 页'
    stream=BytesIO();workbook.save(stream);return stream.getvalue()
