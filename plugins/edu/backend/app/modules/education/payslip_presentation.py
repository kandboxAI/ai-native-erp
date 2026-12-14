"""工资字段展示分组；不删改导入原值。"""
from decimal import Decimal,InvalidOperation

def visible(value):
    if value is None or not str(value).strip():return False
    try:return Decimal(str(value).strip().replace(',',''))!=0
    except InvalidOperation:return True

def group(label):
    if any(k in label for k in ('姓名','性别','部门','职务','岗位名称','入职','序号','编号')):return '人员信息'
    if any(k in label for k in ('单价','课时标准')):return '课时单价'
    if '工作量' in label:return '工作量'
    if any(k in label for k in ('应发工资','实发工资','应发合计')):return '工资汇总'
    if any(k in label for k in ('扣','水电费','个税','餐费')):return '扣款与税费'
    if any(k in label for k in ('出勤','应勤','实勤','打卡','迟到','早退','加班天数','夜班天数','请假')):return '考勤'
    if any(k in label for k in ('课时费','课时数','监考','兼课','课时工资')):return '课时工资'
    if any(k in label for k in ('补贴','补助','津贴','班主任','教研组','福利')):return '津补贴'
    if any(k in label for k in ('基本工资','岗位工资','绩效','工资标准','工龄','岗位补助')):return '工资标准'
    return '其他信息'

def fields(columns,values):
    return [dict(label=columns[v.column_id].field_label,value=v.value_text,group=group(columns[v.column_id].field_label))
        for v in sorted(values,key=lambda v:columns[v.column_id].sort_no) if visible(v.value_text)]
