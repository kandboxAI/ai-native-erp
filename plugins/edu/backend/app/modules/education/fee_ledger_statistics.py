"""独立学费统计的纯计算：按学生去重汇总，勤工俭学始终包含在欠费内。"""
from collections import defaultdict
from decimal import Decimal
from .fee_ledger_rules import ZERO

AMOUNTS=('initial_due','initial_paid','initial_arrears','initial_work_study','new_paid','paid','arrears','work_study','ordinary_arrears')
GRADE_ORDER={'1':1,'2':2,'3':3,'senior':4,'future':5,'unknown':6}


def reference_year(state,years,term_id,on_date):
    term=next((t for t in state['terms'] if t.id==term_id),None) if term_id else next((t for t in state['terms'] if t.is_current),None)
    year=next((y for y in years if term and y.id==term.academic_year_id),None)
    if not year and not term:
        year=next((y for y in years if y.start_date<=on_date<=y.end_date),None)
    if year:return year.start_date.year,year.academic_year_no
    if term:
        start=term.start_date.year if term.term_no==1 else term.start_date.year-1
    else:start=on_date.year if on_date.month>=9 else on_date.year-1
    return start,f'{start}-{start+1}'


def grade(cohort,year):
    if cohort is None:return 'unknown','年级未确定'
    value=year-cohort+1
    if value<=0:return 'future','尚未入学'
    if value>3:return 'senior','四年级及以上'
    return str(value),f'{value}年级'


def students(state,profile_data,year,term_id=None):
    from .fee_ledger_service import bill_row
    selected=[b for b in state['bills'] if not term_id or b.term_id==term_id]
    by_student=defaultdict(list)
    for b in selected:by_student[b.student_id].append(b)
    people={p.id:p for p in state['students']}
    by_name=defaultdict(list)
    for c in profile_data['classes']:by_name[c['name'].strip()].append(c)
    result=[]
    for sid,bills in by_student.items():
        latest=max(bills,key=lambda b:(b.period_start_snapshot,str(b.id)))
        row=bill_row(latest,state);profile=profile_data['profiles'].get(people[sid].identity_no_hash,{})
        cid=profile.get('class_id');label=profile.get('class_name');cohort=profile.get('cohort')
        source='current' if cid else 'source'
        if not cid:
            label=(latest.class_name_snapshot or '').strip()
            candidates=by_name.get(label,[])
            # 仅将原表班级标签归集到唯一同名班级；不据此绑定或合并学生身份。
            if len(candidates)==1:cid=candidates[0]['id'];cohort=candidates[0]['cohort']
        gkey,glabel=grade(cohort,year)
        key=f'class:{cid}' if cid else 'source:'+label if label else 'unassigned'
        entry=dict(student_id=sid,name=row['name'],identity_masked=row['identity_masked'],
            class_id=cid,class_key=key,class_name=label or '班级未确定',grade_key=gkey,grade_name=glabel,
            basis=source if label else 'unknown',bill_count=len(bills))
        bill_values=[bill_row(b,state) for b in bills]
        for field in AMOUNTS:entry[field]=sum((b[field] for b in bill_values),ZERO)
        entry['is_owing']=entry['arrears']>ZERO
        result.append(entry)
    return result


def summary(items):
    data={field:sum((i[field] for i in items),ZERO) for field in AMOUNTS}
    data.update(student_count=len(items),bill_count=sum(i['bill_count'] for i in items),
        settled_count=sum(not i['is_owing'] for i in items),owing_count=sum(i['is_owing'] for i in items),
        work_study_count=sum(i['work_study']>ZERO for i in items),
        source_count=sum(i['basis']=='source' for i in items),unknown_grade_count=sum(i['grade_key']=='unknown' for i in items))
    data['collect_rate']=(data['paid']*100/data['initial_due']).quantize(Decimal('0.1')) if data['initial_due'] else ZERO
    return data


def groups(items,dimension):
    buckets=defaultdict(list)
    for i in items:
        key=i['class_key'] if dimension=='class' else i['grade_key'] if dimension=='grade' else 'school'
        buckets[key].append(i)
    rows=[]
    for key,values in buckets.items():
        first=values[0]
        rows.append(dict(key=key,label=first['class_name'] if dimension=='class' else first['grade_name'] if dimension=='grade' else '全校合计',
            class_id=first['class_id'] if dimension=='class' else None,class_key=key if dimension=='class' else '',
            grade_key=first['grade_key'] if dimension in {'class','grade'} else '',grade_name=first['grade_name'] if dimension=='class' else '',**summary(values)))
    return sorted(rows,key=lambda r:(GRADE_ORDER.get(r['grade_key'],0),r['label']))
