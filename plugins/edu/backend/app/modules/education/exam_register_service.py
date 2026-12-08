"""全校统考整班录分服务；事务以完整业务动作提交，仓储独占SQL。"""
from collections import defaultdict
from datetime import timedelta
from decimal import Decimal,ROUND_HALF_UP
from uuid import UUID
from app.auth.dependencies import require_plugin_enabled
from app.auth.scope_filters import ensure_org_access,resolve_effective_data_scope
from app.core.exceptions import AppException
from app.framework.datetime_local import local_now
from app.framework.db.models import utc_now
from app.framework.db.session import get_session_context
from . import exam_register_repository as repo
from .exam_register_models import *
from .grade_repository import grade_repository
from .grade_service import GradeService
from .evaluation_support import notify
from .timetable_service import resolve_school_org
from .exam_register_schemas import MarkWrite,MarksWrite
from .exam_register_grading import rules_payload,score_level
from .exam_register_subject_service import class_grade,roster_grades,expected_marks

VIEW,ENTRY,REVIEW,CONFIG=repo.VIEW,repo.ENTRY,repo.REVIEW,repo.CONFIG

def number(v):return float(v) if v is not None else None

def weighted_score(items,values,absent=False,full_score=Decimal(100)):
    if absent:return None
    if set(values)-{str(i.id) for i in items}:raise AppException('评分项已变化，请刷新后重新录入',409)
    total=Decimal(0);complete=True
    for item in items:
        value=values.get(str(item.id))
        if value is None:complete=False;continue
        value=Decimal(str(value))
        if not value.is_finite() or value<0 or value>item.full_score:raise AppException(f'{item.item_name}得分须在0至{item.full_score}之间',422)
        total+=value/item.full_score*item.weight_ratio
    return (total*full_score/100).quantize(Decimal('.1'),rounding=ROUND_HALF_UP) if complete else None

async def authorize(user,permission=VIEW):
    await require_plugin_enabled('edu')(user)
    if permission not in user.permissions:raise AppException('没有办理此项成绩业务的权限',403)
    if permission in {CONFIG,REVIEW} and resolve_effective_data_scope(user,permission) not in {'all','organization'}:
        raise AppException('全校统考设置与统一发布需要学校范围的教务权限',403)
    org=await resolve_school_org(user,VIEW)
    ensure_org_access(user,org,permission)
    return org

def managing(user):return REVIEW in user.permissions or CONFIG in user.permissions

async def exam_row(session,user,org,exam_id,lock=False):
    exam=await repo.one(session,EduExamRegister,org,exam_id,lock)
    if exam is None:raise AppException('考试不存在或不在你的数据范围内',404)
    return exam

async def own_sheet(session,user,exam,class_id,write=False,permission=VIEW,subject_access=False):
    permission=ENTRY if write else permission
    visible={c.id for c in await repo.classes(session,user,exam.org_id,local_now().date(),False if permission==ENTRY else managing(user),permission)}
    if class_id not in visible:raise AppException('只能办理本人担任班主任的班级成绩' if permission==ENTRY else '班级成绩不在你的查看范围内',403)
    if permission==ENTRY and not subject_access and await repo.entry_subjects(session,user,exam.org_id,class_id,local_now().date()) is not None:
        raise AppException('本操作由班主任办理，任课教师只能录入授权科目成绩',403)
    sheets=await repo.rows(session,EduExamClassSheet,exam.org_id,exam_id=exam.id,class_id=class_id)
    if not sheets:raise AppException('该班级不在本次考试名单中，请先确认考试安排',404)
    sheet=sheets[0]
    if write:
        if not exam.is_confirmed:raise AppException('考试安排尚未确认',409)
        if exam.status_code=='published' or sheet.status_code=='pending_review':raise AppException('已提交或发布的成绩不能直接修改，请由教务退回或撤回后办理',409)
    return sheet

def version(row,expected):
    if expected!=row.version_no:raise AppException('数据已被其他操作更新，请刷新后重试',409)

def touch(row,user):row.updated_by=user.user_id;row.updated_at=utc_now()

async def ensure_exam_rules(session,exam,user):
    rules=await repo.rows(session,EduExamLevelRule,exam.org_id,exam_id=exam.id)
    if not rules:
        defaults=await grade_repository.level_rules(session,exam.org_id,exam.end_date)
        rules=[EduExamLevelRule(org_id=exam.org_id,exam_id=exam.id,level_code=r.level_code,
            level_label=getattr(r,'level_label',None) or r.level_code,min_score=Decimal(str(r.min_score)),max_score=Decimal(str(r.max_score)),
            created_by=user.user_id,updated_by=user.user_id) for r in defaults]
        await repo.add_all(session,rules)
    return rules

async def exam_level_rules(user,exam_id,body=None):
    from .grade_schemas import ScoreLevelRulesWrite
    org=await authorize(user,CONFIG if body is not None else VIEW)
    async with get_session_context() as session:
        exam=await exam_row(session,user,org,exam_id,body is not None)
        rules=await repo.rows(session,EduExamLevelRule,org,exam_id=exam.id)
        if not rules:rules=await grade_repository.level_rules(session,org,exam.end_date)
        if body is not None:
            version(exam,body.version_no)
            if exam.status_code=='published':raise AppException('已发布考试不能修改等级规则，请先撤回成绩发布',409)
            ordered=GradeService._validate_rules(ScoreLevelRulesWrite(rules=body.rules))
            allowed={r.level_code for r in rules}
            if any(r.level_code not in allowed for r in ordered):raise AppException('请选择本次考试已有的成绩等级',422)
            await repo.purge(session,EduExamLevelRule,org,exam_id=exam.id)
            rules=[EduExamLevelRule(org_id=org,exam_id=exam.id,level_code=r.level_code,level_label=r.level_label or r.level_code,
                min_score=r.min_score,max_score=r.max_score,created_by=user.user_id,updated_by=user.user_id) for r in ordered]
            await repo.add_all(session,rules)
            pairs=await repo.exam_marks_with_full_score(session,org,exam.id)
            grading=dict(default_rules=rules,level_rules=await repo.rows(session,EduExamClassLevelRule,org,class_subject_id=list({c.id for _,c in pairs})))
            for mark,subject in pairs:
                mark.score_level_code=score_level(mark.score_value,subject,grading);touch(mark,user);repo.stage(session,mark)
            exam.version_no+=1;touch(exam,user);await repo.add(session,exam);await session.commit()
        return dict(version_no=exam.version_no,can_edit=exam.status_code!='published' and CONFIG in user.permissions,
            rules=[dict(level_code=r.level_code,level_label=getattr(r,'level_label',None) or r.level_code,min_score=number(r.min_score),max_score=number(r.max_score)) for r in sorted(rules,key=lambda r:r.min_score)])

async def options(user):
    org=await authorize(user)
    async with get_session_context() as session:
        terms=await repo.terms(session,user,org)
        subjects=await repo.rows(session,EduExamSubject,org)
        exam_types=await grade_repository.dict_labels(session,'edu_exam_type',active_only=True)
    return dict(exam_types=[dict(value=k,label=v) for k,v in exam_types if k!='quiz'],terms=[dict(id=str(t.id),name=t.term_name,is_current=t.is_current) for t in terms],subjects=[dict(id=str(s.id),name=s.subject_name,
        sort_no=s.sort_no,is_active=s.is_active) for s in sorted(subjects,key=lambda s:(s.sort_no,s.subject_name))],
        can_config=CONFIG in user.permissions and resolve_effective_data_scope(user,CONFIG) in {'all','organization'},can_review=REVIEW in user.permissions and resolve_effective_data_scope(user,REVIEW) in {'all','organization'},can_entry=ENTRY in user.permissions)

async def save_subject(user,body,subject_id=None):
    org=await authorize(user,CONFIG)
    async with get_session_context() as session:
        if body.subject_name in {'学号','姓名','班级','总分'}:raise AppException('该名称用于系统成绩列，请使用具体考试科目名称',422)
        if any(s.subject_name==body.subject_name and s.id!=subject_id for s in await repo.rows(session,EduExamSubject,org)):
            raise AppException('该科目名称已存在',409)
        row=await repo.one(session,EduExamSubject,org,subject_id,True) if subject_id else EduExamSubject(org_id=org,created_by=user.user_id)
        if row is None:raise AppException('科目不存在',404)
        for k,v in body.model_dump().items():setattr(row,k,v)
        touch(row,user);await repo.add(session,row);await session.commit()
    return {'id':str(row.id)}

async def exam_list(user,term_id=None,entry_only=False):
    org=await authorize(user,ENTRY if entry_only else VIEW)
    async with get_session_context() as session:
        exams=await repo.rows(session,EduExamRegister,org,**({'term_id':term_id} if term_id else {}))
        visible={c.id for c in await repo.classes(session,user,org,local_now().date(),False if entry_only else managing(user),ENTRY if entry_only else VIEW)}
        sheets=await repo.rows(session,EduExamClassSheet,org,exam_id=[e.id for e in exams]) if exams else []
        result=[]
        for e in sorted(exams,key=lambda e:(e.start_date,e.created_at),reverse=True):
            if not managing(user) and not e.is_confirmed:continue
            ss=[s for s in sheets if s.exam_id==e.id and s.class_id in visible]
            if entry_only and (not e.is_confirmed or not ss):continue
            result.append(dict(id=str(e.id),term_id=str(e.term_id),exam_name=e.exam_name,exam_type_code=e.exam_type_code,
                start_date=str(e.start_date),end_date=str(e.end_date),is_confirmed=e.is_confirmed,status_code=e.status_code,
                version_no=e.version_no,cancellation_reason=e.cancellation_reason,class_count=len(ss),submitted_count=sum(s.status_code=='pending_review' for s in ss)))
        return result


async def review_progress(user,exam_id,page=1,page_size=20,grade_level=None,status_code='',keyword=''):
    org=await authorize(user,REVIEW)
    async with get_session_context() as session:
        exam=await exam_row(session,user,org,exam_id)
        sources=await repo.review_progress_rows(session,org,exam_id)
        heads=defaultdict(list)
        for class_id,name in await repo.class_head_names(session,org,[s.class_id for s,*_ in sources],local_now().date()):
            if name not in heads[class_id]:heads[class_id].append(name)
        rows=[dict(id=str(s.class_id),sheet_id=str(s.id),class_name=s.class_name_snapshot,grade_level=s.grade_level_snapshot,
            head_teacher='、'.join(heads[s.class_id]) or '未指定',student_count=int(n),subject_count=int(subjects),expected_count=int(n)*int(subjects),
            completed_count=int(completed),absent_count=int(absent),status_code=s.status_code,version_no=s.version_no,
            submitted_at=s.submitted_at.isoformat() if s.submitted_at else None,return_reason=s.return_reason)
            for s,n,subjects,completed,absent in sources]
        summary=dict(class_count=len(rows),submitted_count=sum(r['status_code']=='pending_review' for r in rows),
            student_count=sum(r['student_count'] for r in rows),expected_count=sum(r['expected_count'] for r in rows),completed_count=sum(r['completed_count'] for r in rows))
        summary['pending_count']=summary['class_count']-summary['submitted_count']
        filtered=[r for r in rows if (grade_level is None or r['grade_level']==grade_level) and (not keyword or keyword in r['class_name'] or keyword in r['head_teacher']) and (
            not status_code or (status_code=='not_submitted' and r['status_code']!='pending_review') or r['status_code']==status_code)]
        return dict(exam=dict(id=str(exam.id),exam_name=exam.exam_name,status_code=exam.status_code,version_no=exam.version_no,
            is_confirmed=exam.is_confirmed,cancellation_reason=exam.cancellation_reason),summary=summary,
            grade_levels=sorted({r['grade_level'] for r in rows if r['grade_level']}),
            can_publish=bool(exam.is_confirmed and exam.status_code!='published' and rows and summary['pending_count']==0 and summary['expected_count']>0 and summary['completed_count']==summary['expected_count']),
            rows=filtered[(page-1)*page_size:page*page_size],total=len(filtered))

async def save_exam(user,body,exam_id=None):
    org=await authorize(user,CONFIG)
    async with get_session_context() as session:
        term=await repo.term(session,org,body.term_id)
        if not term or body.start_date<term.start_date or body.end_date>term.end_date:raise AppException('考试日期须在所选学期内',422)
        exam_types={k for k,_ in await grade_repository.dict_labels(session,'edu_exam_type',active_only=True)}
        if body.exam_type_code not in exam_types or body.exam_type_code=='quiz':raise AppException('请选择有效的统考类型',422)
        e=await exam_row(session,user,org,exam_id,True) if exam_id else EduExamRegister(org_id=org,created_by=user.user_id)
        if exam_id:
            version(e,body.version_no)
            if e.is_confirmed or await repo.rows(session,EduExamClassSheet,org,exam_id=e.id):raise AppException('已确认考试不能修改日期或科目；请新建正确的考试安排',409)
        for k,v in body.model_dump(exclude={'grade_subjects','version_no'}).items():setattr(e,k,v)
        touch(e,user);e.version_no=(e.version_no or 0)+1;await repo.add(session,e)
        if not exam_id:await ensure_exam_rules(session,e,user)
        from .exam_register_subject_service import apply_arrangement
        await apply_arrangement(session,user,e,body.grade_subjects)
        await session.commit();return {'id':str(e.id)}

async def confirm_exam(user,exam_id):
    org=await authorize(user,CONFIG)
    async with get_session_context() as session:
        e=await exam_row(session,user,org,exam_id,True)
        if e.is_confirmed:return {'id':str(e.id)}
        subjects=await repo.rows(session,EduExamSelectedSubject,org,exam_id=e.id)
        if not subjects:raise AppException('请先选择考试科目',422)
        existing=await repo.rows(session,EduExamClassSheet,org,exam_id=e.id)
        if existing:
            if e.status_code!='withdrawn' or not e.cancellation_reason:raise AppException('该考试已有名单，不能重复确认',409)
            e.is_confirmed=True;e.status_code='draft';e.cancellation_reason=None;e.version_no+=1;touch(e,user)
            await repo.add(session,e);await session.commit();return {'id':str(e.id)}
        roster=await repo.school_roster(session,org,e.start_date)
        if not roster:raise AppException('考试日期没有可用的全校在读学生名单，请核对班级成员',422)
        year=await repo.academic_year(session,org,e.term_id)
        if year is None:raise AppException('考试所属学年不存在，请核对学期设置',422)
        links=await repo.rows(session,EduExamGradeSubject,org,exam_id=e.id)
        by_grade=defaultdict(set)
        for link in links:by_grade[link.grade_level].add(link.selected_subject_id)
        seen=set();by_class=defaultdict(list)
        for klass,student,person in roster:
            if student.id in seen:raise AppException('学生同时属于多个班级，请先核对在班关系',409)
            seen.add(student.id);by_class[klass.id].append((klass,student,person))
        sheets_batch=[];subjects_batch=[];items_batch=[];candidates_batch=[];marks_batch=[]
        for klass_id,students in by_class.items():
            grade=class_grade(year,students[0][0])
            if not by_grade[grade]:raise AppException(f'请先设置{grade}年级的考试科目，再确认安排',422)
            sheet=EduExamClassSheet(org_id=org,exam_id=e.id,class_id=klass_id,class_name_snapshot=students[0][0].class_name,
                grade_level_snapshot=grade,
                created_by=user.user_id,updated_by=user.user_id);sheets_batch.append(sheet)
            cs=[]
            for selected in subjects:
                if selected.id not in by_grade[grade]:continue
                item=EduExamClassSubject(org_id=org,sheet_id=sheet.id,selected_subject_id=selected.id,created_by=user.user_id,updated_by=user.user_id)
                cs.append(item);subjects_batch.append(item)
                items_batch.append(EduExamMarkItem(org_id=org,class_subject_id=item.id,item_name='总分',full_score=100,weight_ratio=100,sort_no=0,created_by=user.user_id,updated_by=user.user_id))
            for _,student,person in students:
                candidate=EduExamCandidate(org_id=org,sheet_id=sheet.id,student_id=student.id,student_no_snapshot=student.student_no,
                    student_name_snapshot=person.full_name,created_by=user.user_id,updated_by=user.user_id);candidates_batch.append(candidate)
                marks_batch.extend(EduExamMark(org_id=org,candidate_id=candidate.id,class_subject_id=c.id,created_by=user.user_id,updated_by=user.user_id) for c in cs)
        for batch in (sheets_batch,subjects_batch,items_batch,candidates_batch,marks_batch):await repo.add_all(session,batch)
        e.is_confirmed=True;e.version_no+=1;touch(e,user);await repo.add(session,e);await session.commit()
    return {'id':str(e.id)}

async def bundle(session,exam,sheets,student_id=None,with_values=True):
    org=exam.org_id;ids=[s.id for s in sheets]
    selected=sorted(await repo.rows(session,EduExamSelectedSubject,org,exam_id=exam.id),key=lambda s:s.sort_no)
    candidates=await repo.rows(session,EduExamCandidate,org,sheet_id=ids,**({'student_id':student_id} if student_id else {})) if ids else []
    cs=await repo.rows(session,EduExamClassSubject,org,sheet_id=ids) if ids else []
    selected_ids={c.selected_subject_id for c in cs}
    selected=[s for s in selected if s.id in selected_ids]
    items=sorted(await repo.rows(session,EduExamMarkItem,org,class_subject_id=[c.id for c in cs]),key=lambda i:i.sort_no) if cs else []
    marks=await repo.rows(session,EduExamMark,org,candidate_id=[c.id for c in candidates]) if candidates else []
    values=await repo.rows(session,EduExamMarkValue,org,mark_id=[m.id for m in marks]) if marks and with_values else []
    followups=await repo.rows(session,EduExamFollowup,org,mark_id=[m.id for m in marks]) if marks and with_values else []
    rules=await repo.rows(session,EduExamClassLevelRule,org,class_subject_id=[c.id for c in cs]) if cs else []
    defaults=await repo.rows(session,EduExamLevelRule,org,exam_id=exam.id)
    if not defaults:defaults=await grade_repository.level_rules(session,org,exam.end_date)
    return dict(selected=selected,candidates=candidates,class_subjects=cs,items=items,marks=marks,values=values,followups=followups,level_rules=rules,default_rules=defaults)

async def detail(user,exam_id,class_id=None,page=1,page_size=20,keyword='',grade_level=None,entry_only=False,review_only=False):
    org=await authorize(user,REVIEW if review_only else ENTRY if entry_only else VIEW)
    async with get_session_context() as session:
        e=await exam_row(session,user,org,exam_id)
        if not managing(user) and not e.is_confirmed:raise AppException('考试尚未确认',403)
        visible={c.id for c in await repo.classes(session,user,org,local_now().date(),False if entry_only else managing(user),ENTRY if entry_only else VIEW)} if not review_only else None
        sheets=[s for s in await repo.rows(session,EduExamClassSheet,org,exam_id=e.id) if visible is None or s.class_id in visible]
        if class_id and class_id not in {s.class_id for s in sheets}:raise AppException('无权查看该班级的成绩',403)
        target=[s for s in sheets if (not class_id or s.class_id==class_id) and (grade_level is None or s.grade_level_snapshot==grade_level)]
        if entry_only and class_id is None:
            target=target[:1];class_id=target[0].class_id if target else None
        if class_id and grade_level is not None and not target:raise AppException('该班级不属于所选考试年级',422)
        data=await bundle(session,e,target)
        classes=[dict(id=str(s.class_id),sheet_id=str(s.id),name=s.class_name_snapshot,status_code=s.status_code,
            version_no=s.version_no,return_reason=s.return_reason,grade_level=s.grade_level_snapshot) for s in sheets]
        limited = await restrict_subjects(session,user,e,class_id,data) if entry_only and class_id else None
        output=serialize_rows(e,target,data)
        if keyword:output=[r for r in output if keyword in r['student_no'] or keyword in r['student_name']]
        sheet=target[0] if len(target)==1 and class_id else None
        editable={c.id for c in await repo.classes(session,user,org,local_now().date(),False,ENTRY)} if ENTRY in user.permissions and not review_only else set()
        return dict(exam=dict(id=str(e.id),exam_name=e.exam_name,status_code=e.status_code,version_no=e.version_no,is_confirmed=e.is_confirmed),
            subjects=[dict(id=str(s.id),name=s.subject_name_snapshot,catalog_subject_id=str(s.subject_id)) for s in data['selected']],classes=classes,
            configs=[config_payload(c,data) for c in data['class_subjects']] if sheet else [],
            class_id=str(sheet.class_id) if sheet else None,version_no=sheet.version_no if sheet else None,
            can_edit=bool(data['class_subjects'] and sheet and sheet.class_id in editable and e.is_confirmed and e.status_code!='published' and sheet.status_code!='pending_review'),
            can_submit=bool(sheet and sheet.class_id in editable and limited is None),
            can_configure=bool(sheet and sheet.class_id in editable and limited is None),
            can_set_portrait=bool(sheet and sheet.class_id in editable and limited is None),
            rows=output[(page-1)*page_size:page*page_size],total=len(output),
            completed_count=sum(m.is_absent or m.score_value is not None for m in data['marks']),expected_count=expected_marks(data),
            student_count=len(data['candidates']),absent_count=sum(m.is_absent for m in data['marks']))

def config_payload(c,data):
    selected=next(s for s in data['selected'] if s.id==c.selected_subject_id)
    mark_ids={m.id for m in data['marks'] if m.class_subject_id==c.id}
    has_scores=any(m.id in mark_ids and (m.score_value is not None or m.is_absent) for m in data['marks']) or any(v.mark_id in mark_ids and v.score_value is not None for v in data['values'])
    return dict(id=str(c.id),structure_revision=c.updated_at.isoformat(),subject_id=str(selected.id),subject_name=selected.subject_name_snapshot,full_score=number(c.full_score),level_rules=rules_payload(c,data),has_scores=has_scores,
        items=[dict(id=str(i.id),item_name=i.item_name,full_score=number(i.full_score),weight_ratio=number(i.weight_ratio)) for i in data['items'] if i.class_subject_id==c.id])

def serialize_rows(exam,sheets,data):
    result=[];sheet_map={s.id:s for s in sheets};configs={c.id:config_payload(c,data) for c in data['class_subjects']}
    values=defaultdict(dict)
    for v in data['values']:values[v.mark_id][str(v.item_id)]=number(v.score_value)
    marks_by_candidate=defaultdict(list)
    subject_counts=defaultdict(int)
    for subject in data['class_subjects']:subject_counts[subject.sheet_id]+=1
    for mark in data['marks']:marks_by_candidate[mark.candidate_id].append(mark)
    for c in sorted(data['candidates'],key=lambda c:(sheet_map[c.sheet_id].class_name_snapshot,c.student_no_snapshot)):
        scores={};total=Decimal(0);complete=True
        for m in marks_by_candidate[c.id]:
            config=configs[m.class_subject_id]
            attempts=sorted([f for f in data['followups'] if f.mark_id==m.id],key=lambda f:(f.created_at,str(f.id)))
            scores[config['subject_id']]=dict(mark_id=str(m.id),score_value=number(m.score_value),is_absent=m.is_absent,can_use_in_portrait=m.can_use_in_portrait,
                full_score=config['full_score'],level=m.score_level_code,level_label=next((r['level_label'] for r in config['level_rules'] if r['level_code']==m.score_level_code),None),items=[i|{'score_value':values[m.id].get(i['id'])} for i in config['items']],
                followups=[dict(id=str(f.id),kind_key=f.kind_key,attempt_date=str(f.attempt_date),score_value=number(f.score_value),full_score=number(f.full_score_snapshot),explanation=f.explanation) for f in attempts])
            if m.is_absent or m.score_value is None:complete=False
            else:total+=m.score_value
        result.append(dict(id=str(c.id),student_id=str(c.student_id),student_no=c.student_no_snapshot,student_name=c.student_name_snapshot,
            class_id=str(sheet_map[c.sheet_id].class_id),class_name=sheet_map[c.sheet_id].class_name_snapshot,
            grade_level=sheet_map[c.sheet_id].grade_level_snapshot,
            scores=scores,total_score=number(total) if complete and len(scores)==subject_counts[c.sheet_id] else None))
    return result

async def save_config(user,exam_id,class_id,class_subject_id,body):
    org=await authorize(user,ENTRY)
    async with get_session_context() as session:
        e=await exam_row(session,user,org,exam_id,True);sheet=await own_sheet(session,user,e,class_id,True);version(sheet,body.version_no)
        data=await bundle(session,e,[sheet]);c=next((c for c in data['class_subjects'] if c.id==class_subject_id),None)
        if c is None:raise AppException('评分设置不属于该班级科目',404)
        if c.full_score!=body.full_score and body.level_rules is None and any(r.class_subject_id==c.id for r in data['level_rules']):raise AppException('修改科目满分时，请同时设置该科成绩等级范围',422)
        existing=[i for i in data['items'] if i.class_subject_id==c.id]
        changed=c.full_score!=body.full_score or [(i.item_name,i.full_score,i.weight_ratio) for i in existing]!=[(i.item_name,i.full_score,i.weight_ratio) for i in body.items]
        marks=[m for m in data['marks'] if m.class_subject_id==c.id]
        mark_ids={m.id for m in marks}
        has_scores=any(v.mark_id in mark_ids and v.score_value is not None for v in data['values']) or any(m.score_value is not None or m.is_absent for m in marks)
        if changed and has_scores and not body.reset_scores:raise AppException('该科已有成绩，修改分项或满分需确认清空该科成绩后重新录入；仅调整等级不会清空分数',409)
        if body.level_rules is not None:
            allowed={r.level_code for r in data['default_rules']}
            if {r.level_code for r in body.level_rules}!=allowed:raise AppException('请保留学校默认的全部成绩等级',422)
        if changed:
            for m in marks:
                await record_change(session,user,m,data,{'score_value':None,'is_absent':False,'items':[]},'调整评分项或满分并重新录入')
                m.score_value=None;m.is_absent=False;m.score_level_code=None;touch(m,user);repo.stage(session,m)
            await repo.purge(session,EduExamMarkValue,org,mark_id=list(mark_ids))
            await repo.purge(session,EduExamMarkItem,org,class_subject_id=c.id)
            c.full_score=body.full_score;touch(c,user);await repo.add(session,c)
            await repo.add_all(session,[EduExamMarkItem(org_id=org,class_subject_id=c.id,item_name=i.item_name,full_score=i.full_score,
                weight_ratio=i.weight_ratio,sort_no=n,created_by=user.user_id,updated_by=user.user_id) for n,i in enumerate(body.items)])
        if body.level_rules is not None:
            await repo.purge(session,EduExamClassLevelRule,org,class_subject_id=c.id)
            custom=[EduExamClassLevelRule(org_id=org,class_subject_id=c.id,level_code=r.level_code,level_label=r.level_label,
                min_score=r.min_score,max_score=r.max_score,created_by=user.user_id,updated_by=user.user_id) for r in body.level_rules]
            await repo.add_all(session,custom)
            data['level_rules']=[r for r in data['level_rules'] if r.class_subject_id!=c.id]+custom
        for mark in marks:
            level=score_level(mark.score_value,c,data)
            if level!=mark.score_level_code:
                labels={r['level_code']:r['level_label'] for r in rules_payload(c,data)}
                before=dict(score_value=number(mark.score_value),is_absent=mark.is_absent,level=mark.score_level_code,level_label=labels.get(mark.score_level_code))
                after=before|{'level':level,'level_label':labels.get(level)}
                repo.stage(session,EduExamMarkChange(org_id=org,mark_id=mark.id,reason='调整本班该科评分等级',before_snapshot=before,after_snapshot=after,created_by=user.user_id,updated_by=user.user_id))
                mark.score_level_code=level;touch(mark,user);repo.stage(session,mark)
        sheet.version_no+=1;touch(sheet,user);await repo.add(session,sheet);await session.commit()
    return {'version_no':sheet.version_no}


def change_record(user,mark,data,after,reason):
    before={'score_value':number(mark.score_value),'is_absent':mark.is_absent,'items':[{'name':i.item_name,'value':number(v.score_value)} for v in data['values'] if v.mark_id==mark.id for i in data['items'] if i.id==v.item_id]}
    if before!=after:return EduExamMarkChange(org_id=mark.org_id,mark_id=mark.id,reason=reason,
        before_snapshot=before,after_snapshot=after,created_by=user.user_id,updated_by=user.user_id)

async def record_change(session,user,mark,data,after,reason):
    row=change_record(user,mark,data,after,reason)
    if row:await repo.add(session,row)

async def apply_marks(session,user,e,sheet,data,body):
    version(sheet,body.version_no)
    allowed=await repo.entry_subjects(session,user,e.org_id,sheet.class_id,local_now().date())
    permitted={c.id for c in data['class_subjects'] if allowed is None or next(s for s in data['selected'] if s.id==c.selected_subject_id).subject_name_snapshot in allowed}
    if any(m.id in {i.mark_id for i in body.marks} and m.class_subject_id not in permitted for m in data['marks']):raise AppException('不能修改未授权科目的成绩',403)
    marks={m.id:m for m in data['marks']}
    if len({m.mark_id for m in body.marks})!=len(body.marks):raise AppException('同一学生科目不能重复提交',422)
    rules=await ensure_exam_rules(session,e,user)
    changes=[];new_values=[];updated=[];portrait_students=set()
    for item in body.marks:
        m=marks.get(item.mark_id)
        if not m:raise AppException('包含其他班级或考试的成绩，不能保存',403)
        if allowed is not None and item.can_use_in_portrait is not None and item.can_use_in_portrait!=m.can_use_in_portrait:raise AppException('画像范围由班主任维护',403)
        if item.can_use_in_portrait is not None and item.can_use_in_portrait!=m.can_use_in_portrait:
            m.can_use_in_portrait=item.can_use_in_portrait
            portrait_students.add(next(c.student_id for c in data['candidates'] if c.id==m.candidate_id))
        cs=next(c for c in data['class_subjects'] if c.id==m.class_subject_id)
        items=[i for i in data['items'] if i.class_subject_id==cs.id]
        values={str(k):v for k,v in item.values.items()}
        score=weighted_score(items,values,item.is_absent,cs.full_score)
        if item.is_absent:values={str(i.id):None for i in items}
        after=dict(score_value=number(score),is_absent=item.is_absent,items=[dict(name=i.item_name,value=number(values.get(str(i.id)))) for i in items])
        history=change_record(user,m,data,after,body.reason)
        if history:changes.append(history)
        m.score_value=score;m.is_absent=item.is_absent;m.score_level_code=score_level(score,cs,data);touch(m,user);updated.append(m)
        new_values.extend(EduExamMarkValue(org_id=e.org_id,mark_id=m.id,item_id=i.id,score_value=values.get(str(i.id)),created_by=user.user_id,updated_by=user.user_id) for i in items)
    if portrait_students:
        from .student_portrait_scope_service import invalidate_sources
        await invalidate_sources(session,portrait_students,e.org_id,user.user_id)
    if updated:
        await repo.purge(session,EduExamMarkValue,e.org_id,mark_id=[m.id for m in updated])
        for batch in (updated,new_values,changes):await repo.add_all(session,batch)
    sheet.version_no+=1;touch(sheet,user);await repo.add(session,sheet)

async def set_portrait_scope(user,exam_id,class_id,mark_id,body):
    """画像使用范围独立于考试发布，不修改成绩、缺考或班级提交状态。"""
    org=await authorize(user,ENTRY)
    async with get_session_context() as session:
        e=await exam_row(session,user,org,exam_id,True)
        sheet=await own_sheet(session,user,e,class_id,permission=ENTRY);version(sheet,body.version_no)
        mark=await repo.one(session,EduExamMark,org,mark_id,True)
        candidate=await repo.one(session,EduExamCandidate,org,mark.candidate_id) if mark else None
        if candidate is None or candidate.sheet_id!=sheet.id:raise AppException('成绩不属于本班，不能修改画像范围',403)
        if mark.can_use_in_portrait!=body.can_use_in_portrait:
            mark.can_use_in_portrait=body.can_use_in_portrait;touch(mark,user);await repo.add(session,mark)
            from .student_portrait_scope_service import invalidate_sources
            await invalidate_sources(session,[candidate.student_id],org,user.user_id)
            sheet.version_no+=1;touch(sheet,user);await repo.add(session,sheet)
        await session.commit()
        return dict(version_no=sheet.version_no,can_use_in_portrait=mark.can_use_in_portrait)


async def save_marks(user,exam_id,class_id,body):
    org=await authorize(user,ENTRY)
    async with get_session_context() as session:
        e=await exam_row(session,user,org,exam_id,True);sheet=await own_sheet(session,user,e,class_id,True,subject_access=True)
        data=await bundle(session,e,[sheet]);await apply_marks(session,user,e,sheet,data,body);await session.commit()
    return {'version_no':sheet.version_no}

async def transition(user,exam_id,action,body,class_id=None):
    org=await authorize(user,ENTRY if action=='submit' else REVIEW)
    async with get_session_context() as session:
        e=await exam_row(session,user,org,exam_id,True)
        if action in {'submit','return'}:
            if not e.is_confirmed:raise AppException('考试安排尚未确认或已取消',409)
            sheet=await own_sheet(session,user,e,class_id,action=='submit');version(sheet,body.version_no)
            if e.status_code=='published':raise AppException('请先撤回本场考试的成绩发布',409)
            if action=='submit':
                data=await bundle(session,e,[sheet])
                if not data['marks'] or len(data['marks'])!=expected_marks(data) or any(m.score_value is None and not m.is_absent for m in data['marks']):raise AppException('本班仍有未录入成绩，请补齐分项或明确登记缺考后提交',422)
                sheet.status_code='pending_review';sheet.submitted_at=utc_now();sheet.return_reason=None
            else:
                if sheet.status_code!='pending_review':raise AppException('只有已提交的班级可以退回',409)
                sheet.status_code='returned';sheet.return_reason=body.reason
            sheet.version_no+=1;touch(sheet,user);await repo.add(session,sheet)
            if action=='submit':
                all_sheets=await repo.rows(session,EduExamClassSheet,org,exam_id=e.id)
                if all_sheets and all(s.status_code=='pending_review' for s in all_sheets):
                    e.version_no+=1;touch(e,user);await repo.add(session,e)
                    await notify(session,scene_code='education.grade.review',business_type='exam_register',business_id=e.id,
                        event_key=f'education.grade.review:{e.id}:{e.version_no}',org_id=org,
                        payload={'title':e.exam_name+'成绩待发布','content':'全部参考班级已提交，请核对后统一发布。','redirect_url':f'/education/exam-grades?exam_id={e.id}'},created_by=user.user_id)
            else:
                recipients=await repo.head_recipients(session,org,class_id,local_now().date())
                if recipients:await notify(session,scene_code='education.grade.result',business_type='exam_register',business_id=e.id,
                    event_key=f'education.grade.result:{sheet.id}:{sheet.version_no}',org_id=org,
                    payload={'title':e.exam_name+'成绩已退回','content':sheet.class_name_snapshot+'：'+body.reason+'。请在电脑端修改并重新提交。',
                        'redirect_url':f'/education/exam-grades/sheets?exam_id={e.id}&class_id={class_id}'},recipients={'teacher':recipients},created_by=user.user_id)
        else:
            version(e,body.version_no)
            if action=='publish':
                if not e.is_confirmed or e.status_code=='published':raise AppException('考试未确认或成绩已经发布',409)
                sheets=await repo.rows(session,EduExamClassSheet,org,exam_id=e.id)
                if not sheets or any(s.status_code!='pending_review' for s in sheets):raise AppException('必须等全部参考班级提交后才能发布',409)
                data=await bundle(session,e,sheets)
                if not data['marks'] or len(data['marks'])!=expected_marks(data) or any(m.score_value is None and not m.is_absent for m in data['marks']):raise AppException('仍有未完成的成绩，不能发布',409)
                e.status_code='published';e.published_at=utc_now()
                rules=await ensure_exam_rules(session,e,user)
                subjects={c.id:c for c in data['class_subjects']}
                for mark in data['marks']:
                    mark.score_level_code=score_level(mark.score_value,subjects[mark.class_subject_id],data)
                    touch(mark,user)
                await repo.add_all(session,data['marks'])
                recipients=await repo.student_recipients(session,org,[c.student_id for c in data['candidates']])
                if recipients:await notify(session,scene_code='education.grade.published',business_type='exam_register',business_id=e.id,
                    event_key=f'education.grade.published:{e.id}:{e.version_no+1}',org_id=org,
                    payload={'title':e.exam_name+'成绩已发布','content':'本次考试各科成绩已发布，可查看分项成绩。','redirect_url':'/pages/grades/index'},recipients={'students':recipients},created_by=user.user_id)

            elif action=='withdraw':
                if e.status_code!='published':raise AppException('该考试成绩尚未发布',409)
                e.status_code='withdrawn'
            else:raise AppException('不支持该成绩操作',422)
            e.version_no+=1;touch(e,user);await repo.add(session,e)
        await session.commit()
    return {'success':True}

async def followup(user,exam_id,class_id,mark_id,body):
    org=await authorize(user,ENTRY)
    async with get_session_context() as session:
        e=await exam_row(session,user,org,exam_id,True);sheet=await own_sheet(session,user,e,class_id,permission=ENTRY)
        if e.status_code!='published':raise AppException('仅已发布考试可以登记补考或重修',409)
        data=await bundle(session,e,[sheet]);mark=next((m for m in data['marks'] if m.id==mark_id),None)
        if not mark:raise AppException('成绩不属于该班级',403)
        cs=next(c for c in data['class_subjects'] if c.id==mark.class_subject_id)
        if not (mark.is_absent or mark.score_level_code=='fail' or (mark.score_level_code is None and mark.score_value is not None and mark.score_value<cs.full_score*Decimal('.6'))):raise AppException('仅原考缺考或不及格的科目需要补考、重修',422)
        if body.score_value>cs.full_score or not e.end_date<=body.attempt_date<=local_now().date():raise AppException('分数不能超过科目满分；日期须在原考试结束日至今天之间',422)
        previous=await repo.rows(session,EduExamFollowup,org,request_key=body.request_key)
        if previous:
            p=previous[0]
            if (p.mark_id,p.kind_key,p.attempt_date,p.score_value,p.explanation)!=(mark.id,body.kind_key,body.attempt_date,body.score_value,body.explanation):raise AppException('该请求标识已用于其他登记，请重新打开窗口',409)
            return {'success':True}
        await repo.add(session,EduExamFollowup(org_id=org,request_key=body.request_key,mark_id=mark.id,kind_key=body.kind_key,attempt_date=body.attempt_date,
            score_value=body.score_value,full_score_snapshot=cs.full_score,explanation=body.explanation,created_by=user.user_id,updated_by=user.user_id))
        await session.commit()
    return {'success':True}


async def workbook(user,exam_id,class_id,content=None):
    from . import exam_register_excel as excel
    org=await authorize(user,ENTRY)
    async with get_session_context() as session:
        e=await exam_row(session,user,org,exam_id,content is not None);sheet=await own_sheet(session,user,e,class_id,True,subject_access=True)
        data=await bundle(session,e,[sheet]);await restrict_subjects(session,user,e,class_id,data);configs=[config_payload(c,data) for c in data['class_subjects']]
        order={str(s.id):s.sort_no for s in data['selected']};configs.sort(key=lambda c:order[c['subject_id']])
        values=serialize_rows(e,[sheet],data)
        if content is None:return excel.template(e.id,class_id,sheet.version_no,configs,values)
        body,errors,count=excel.parse(content,e.id,class_id,sheet.version_no,configs,values)
        if errors:return dict(valid=False,errors=errors,student_count=count)
        await apply_marks(session,user,e,sheet,data,body);await session.commit()
        return dict(valid=True,errors=[],student_count=count)

async def mobile_results(user,student_id=None):
    await require_plugin_enabled('edu')(user)
    if 'education:grade:mobile' not in user.permissions:raise AppException('无权查看学生成绩',403)
    async with get_session_context() as session:
        own=[r.id for r in await grade_repository.students_of_party(session,user.party_id)]
        guarded=await grade_repository.guarded_student_ids(session,user.party_id,local_now().date())
        allowed=list(dict.fromkeys(own+guarded));selected=student_id or (allowed[0] if allowed else None)
        if selected and selected not in allowed:raise AppException('只能查看本人或监护学生的成绩',403)
        names=await grade_repository.student_rows(session,allowed)
        result=[]
        if selected:
            candidates=await repo.student_candidates(session,selected)
            for org,candidate,sheet,e in candidates:
                data=await bundle(session,e,[sheet],student_id=selected)
                records=serialize_rows(e,[sheet],data)
                result.append(dict(exam_id=str(e.id),exam_name=e.exam_name,start_date=str(e.start_date),
                    published_at=e.published_at.isoformat() if e.published_at else None,subjects=[dict(id=str(s.id),name=s.subject_name_snapshot) for s in data['selected']],
                    **records[0]))
        return dict(students=[dict(id=str(sid),name=names.get(sid,{}).get('name'),student_no=names.get(sid,{}).get('student_no')) for sid in allowed],current_student_id=str(selected) if selected else None,results=result)


async def export_results(user,exam_id,class_id=None,grade_level=None,review_only=False):
    from app.framework.export.xlsx_builder import build_xlsx_bytes
    org=await authorize(user,REVIEW if review_only else VIEW)
    if 'education:grade:export' not in user.permissions:raise AppException('没有成绩导出权限',403)
    async with get_session_context() as session:
        e=await exam_row(session,user,org,exam_id)
        visible={c.id for c in await repo.classes(session,user,org,local_now().date(),managing(user))} if not review_only else None
        if class_id and visible is not None and class_id not in visible:raise AppException('无权导出该班级',403)
        sheets=[s for s in await repo.rows(session,EduExamClassSheet,org,exam_id=e.id) if (visible is None or s.class_id in visible) and (not class_id or s.class_id==class_id) and (grade_level is None or s.grade_level_snapshot==grade_level)]
        data=await bundle(session,e,sheets);records=serialize_rows(e,sheets,data)
        headers=['班级','学号','姓名']+[s.subject_name_snapshot for s in data['selected']]+['总分']
        values=[[r['class_name'],r['student_no'],r['student_name']]+['—' if str(s.id) not in r['scores'] else '缺考' if r['scores'][str(s.id)]['is_absent'] else r['scores'][str(s.id)]['score_value'] for s in data['selected']]+[r['total_score']] for r in records]
        return build_xlsx_bytes([dict(zip(headers,row)) for row in values],sheet_title='考试成绩',column_order=tuple(headers),numeric_keys=set(headers[3:]))


async def delete_exam(user,exam_id):
    org=await authorize(user,CONFIG)
    async with get_session_context() as session:
        e=await exam_row(session,user,org,exam_id,True)
        if e.is_confirmed or await repo.rows(session,EduExamClassSheet,org,exam_id=e.id):raise AppException('已确认的考试不能删除，避免丢失考试名单或成绩',409)
        await repo.purge(session,EduExamGradeSubject,org,exam_id=e.id)
        await repo.purge(session,EduExamSelectedSubject,org,exam_id=e.id)
        await repo.purge(session,EduExamLevelRule,org,exam_id=e.id)
        e.deleted_at=utc_now();e.deleted_by=user.user_id;touch(e,user);await repo.add(session,e);await session.commit()
    return {'success':True}


async def history(user,exam_id,class_id,mark_id,page=1,page_size=20,review_only=False):
    org=await authorize(user,REVIEW if review_only else VIEW)
    async with get_session_context() as session:
        e=await exam_row(session,user,org,exam_id)
        if review_only:
            sheets=await repo.rows(session,EduExamClassSheet,org,exam_id=e.id,class_id=class_id)
            if not sheets:raise AppException('本次考试没有该班级成绩单',404)
            sheet=sheets[0]
        else:sheet=await own_sheet(session,user,e,class_id,permission=ENTRY if ENTRY in user.permissions else VIEW,subject_access=True)
        data=await bundle(session,e,[sheet])
        if not review_only and ENTRY in user.permissions:await restrict_subjects(session,user,e,class_id,data)
        if not any(m.id==mark_id for m in data['marks']):raise AppException('无权查看该成绩的修改记录',403)
        values,total=await repo.mark_history(session,org,mark_id,page,page_size)
        return dict(total=total,items=[dict(id=str(v.id),created_at=v.created_at.isoformat(),reason=v.reason,before=v.before_snapshot,after=v.after_snapshot) for v in values])


async def cancel_arrangement(user,exam_id,body):
    org=await authorize(user,CONFIG)
    async with get_session_context() as session:
        e=await exam_row(session,user,org,exam_id,True);version(e,body.version_no)
        if not e.is_confirmed or e.status_code=='published':raise AppException('仅未发布成绩且已确认的考试可以取消安排；已发布请先撤回发布',409)
        e.is_confirmed=False;e.status_code='withdrawn';e.cancellation_reason=body.reason;e.version_no+=1
        touch(e,user);await repo.add(session,e);await session.commit()
    return {'success':True}


async def restrict_subjects(session,user,exam,class_id,data):
    allowed=await repo.entry_subjects(session,user,exam.org_id,class_id,local_now().date())
    if allowed is None:return None
    data['selected']=[s for s in data['selected'] if s.subject_name_snapshot in allowed]
    selected={s.id for s in data['selected']}
    data['class_subjects']=[c for c in data['class_subjects'] if c.selected_subject_id in selected]
    configs={c.id for c in data['class_subjects']}
    data['marks']=[m for m in data['marks'] if m.class_subject_id in configs]
    return allowed
