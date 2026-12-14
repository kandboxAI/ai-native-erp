"""按校方原表完整多层表头提供空白模板，不包含原件人员和工资。"""
import json,re
from pathlib import Path
from io import BytesIO
from openpyxl import Workbook
from openpyxl.styles import Font,PatternFill,Alignment,Border,Side
from openpyxl.utils import get_column_letter

def build(month):
    year,mon=month.split('-');w=Workbook();w.remove(w.active)
    for spec in json.loads(Path(__file__).with_name('payroll_template_header.json').read_text(encoding='utf-8')):
        s=w.create_sheet(spec['name'])
        for row in spec['rows']:
            s.append([re.sub(r'2026年10月份',f'{year}年{int(mon)}月份',str(v)) if isinstance(v,str) else v for v in row])
        # 原件标题含旧工资日期；不让下载模板混入固定旧月份。
        s.cell(1,1,f'{year}年{int(mon)}月份{spec["name"]}工资明细表')
        for rlo,rhi,clo,chi in spec['merges']:s.merge_cells(start_row=rlo+1,end_row=rhi,start_column=clo+1,end_column=chi)
        for k,width in spec['widths'].items():s.column_dimensions[get_column_letter(int(k)+1)].width=max(10,min(width,35))
        for row in s:
            for c in row:
                c.font=Font(name='宋体',size=11,bold=True);c.fill=PatternFill('solid',fgColor='DDEAF5')
                c.alignment=Alignment(horizontal='center',vertical='center',wrap_text=True)
                c.border=Border(bottom=Side(style='thin',color='CDD8E3'))
        for i in range(1,s.max_row+1):s.row_dimensions[i].height=32
        s.freeze_panes=f'C{s.max_row+1}'
    stream=BytesIO();w.save(stream);return stream.getvalue()
