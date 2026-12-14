"""学年收费纯规则：日期来自学校学年/学期，金额与适用范围不依赖界面。"""
from datetime import timedelta
from .fee_management_rules import money, periods
from app.core.exceptions import AppException

RANK = {'all':0,'grade':1,'major':2,'grade_major':3,'class':4,'treatment':5,'student':6}

def pricing_grade(year, registration, classroom):
    cohort = getattr(registration,'cohort',None) or getattr(classroom,'cohort',None)
    if cohort is None:
        return None
    return year.start_date.year - int(cohort) + 1

def matches(rule, student, classroom, registration, grade, groups):
    scope=rule.scope_type_key
    if rule.cohort is not None and (getattr(registration,'cohort',None) or getattr(classroom,'cohort',None)) != rule.cohort:
        return False
    return (scope == 'all' or scope == 'grade' and rule.grade_level == grade
        or scope == 'major' and rule.major_id == getattr(registration,'major_id',None)
        or scope == 'grade_major' and rule.grade_level == grade and rule.major_id == getattr(registration,'major_id',None)
        or scope == 'class' and rule.class_id == getattr(classroom,'id',None)
        or scope == 'treatment' and student.id in groups.get(rule.treatment_group_id,set())
        or scope == 'student' and rule.student_id == student.id)

def choose_price(prices,student,classroom,registration,grade,groups):
    candidates=[p for p in prices if matches(p,student,classroom,registration,grade,groups)]
    if not candidates:
        return None
    rank=max((RANK[p.scope_type_key],p.cohort is not None) for p in candidates)
    winners=[p for p in candidates if (RANK[p.scope_type_key],p.cohort is not None)==rank]
    if len(winners)!=1:
        raise AppException('同一学生命中多条同优先级价格，请调整适用范围',409)
    return winners[0]

def targeted(project,student,classroom,residences,groups,grade=None,targets=()):
    selected=[r for r in targets if r.project_id==project.id]
    if project.audience_key=='grade':return grade is None or grade in {r.grade_level for r in selected}
    if project.audience_key=='class':return getattr(classroom,'id',None) in ({r.class_id for r in selected} if selected else {project.class_id})
    if project.audience_key=='student':return student.id in ({r.student_id for r in selected} if selected else {project.student_id})
    return (project.audience_key=='all' or project.audience_key=='boarding' and residences.get(student.id)=='boarding'
        or project.audience_key=='treatment' and student.id in groups.get(project.treatment_group_id,set()))


def segments(project,price,year,terms):
    by_no={t.term_no:t for t in terms if t.academic_year_id==year.id}
    if len(by_no)!=len([t for t in terms if t.academic_year_id==year.id]):
        raise AppException('本学年同序号存在多个有效学期，请先核对学年与学期',409)
    if project.collection_method_key in ('academic_year','once'):
        required={project.collect_term_no}
    else:
        required={1,2}
    if not required <= set(by_no):
        raise AppException('请先在学年与学期中补齐本项目所需的学期日期',409)
    for t in by_no.values():
        if t.start_date < year.start_date or t.end_date > year.end_date or t.end_date < t.start_date:
            raise AppException('学期日期须完整位于所属学年内，请先修正日历',409)
    if 1 in by_no and 2 in by_no and by_no[1].end_date >= by_no[2].start_date:
        raise AppException('两个学期的日期重叠，请先修正日历',409)
    if project.collection_method_key=='academic_year':
        return [(year.start_date,year.end_date+timedelta(days=1),'academic_year',money(price.amount),by_no[project.collect_term_no].id)]
    if project.collection_method_key=='once':
        t=by_no[project.collect_term_no]
        return [(t.start_date,t.end_date+timedelta(days=1),'once',money(price.amount),t.id)]
    result=[]
    for no in (1,2):
        t=by_no[no]
        if project.collection_method_key=='split':
            amount=price.first_installment if no==1 else price.amount-price.first_installment
        else:
            amount=price.amount if no==1 or price.second_amount is None else price.second_amount
        result.append((t.start_date,t.end_date+timedelta(days=1),'month' if project.collection_method_key=='month' else 'term',money(amount),t.id))
    if project.collection_method_key=='month' and by_no[1].end_date.strftime('%Y-%m')==by_no[2].start_date.strftime('%Y-%m'):
        raise AppException('两个学期涉及同一个收费月份，请先明确该月归属，避免重复收月费',409)
    return result
