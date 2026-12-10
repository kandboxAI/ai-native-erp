"""统考只读统计：教务学校范围、班主任当前任职班级，明细单独分页查询。"""
from collections import defaultdict
from decimal import Decimal, ROUND_HALF_UP
from app.auth.scope_filters import ensure_org_access, resolve_effective_data_scope
from app.core.exceptions import AppException
from app.framework.datetime_local import local_now
from . import exam_register_service as core, exam_register_repository as repo
from .exam_register_models import EduExamRegister,EduExamClassSheet,EduExamMarkValue,EduExamFollowup
from .exam_register_grading import effective_rules


async def access(user,session,org):
    if core.REVIEW in user.permissions and resolve_effective_data_scope(user,core.REVIEW) in {'all','organization'}:
        ensure_org_access(user,org,core.REVIEW)
        return None
    if core.ENTRY not in user.permissions:raise AppException('仅教务审核人员和本班班主任可查看考试统计',403)
    ensure_org_access(user,org,core.ENTRY)
    return {c.id for c in await repo.classes(session,user,org,local_now().date(),False,core.ENTRY)}


async def exams(user,term_id=None):
    org=await core.authorize(user)
    async with core.get_session_context() as session:
        visible=await access(user,session,org)
        rows=await repo.rows(session,EduExamRegister,org,**({'term_id':term_id} if term_id else {}))
        sheets=await repo.rows(session,EduExamClassSheet,org,exam_id=[e.id for e in rows]) if rows else []
        allowed={s.exam_id for s in sheets if visible is None or s.class_id in visible}
        return [dict(id=str(e.id),exam_name=e.exam_name,status_code=e.status_code,start_date=str(e.start_date))
            for e in sorted(rows,key=lambda e:(e.start_date,str(e.id)),reverse=True) if e.is_confirmed and e.id in allowed]


async def prepare(session,user,org,exam_id,grade_level=None,class_id=None,subject_id=None):
    visible=await access(user,session,org)
    exam=await core.exam_row(session,user,org,exam_id)
    if not exam.is_confirmed:raise AppException('考试安排尚未确认或已经取消',409)
    sheets=[s for s in await repo.rows(session,EduExamClassSheet,org,exam_id=exam.id) if visible is None or s.class_id in visible]
    if class_id and class_id not in {s.class_id for s in sheets}:raise AppException('班级不在你的考试统计范围内',403)
    if not sheets:raise AppException('本次考试没有你可查看的班级',403)
    available=sheets
    target=[s for s in sheets if (class_id is None or s.class_id==class_id) and (grade_level is None or s.grade_level_snapshot==grade_level)]
    data=await core.bundle(session,exam,target,with_values=False)
    if subject_id and subject_id not in {s.id for s in data['selected']}:raise AppException('所选科目不属于当前考试和班级范围',422)
    cs={c.id:c for c in data['class_subjects'] if subject_id is None or c.selected_subject_id==subject_id}
    sheet_map={s.id:s for s in target};candidate_map={c.id:c for c in data['candidates']}
    selected={s.id:s for s in data['selected']}
    plans={cid:effective_rules(c,data) for cid,c in cs.items()}
    records=[]
    for mark in data['marks']:
        if mark.class_subject_id not in cs:continue
        config=cs[mark.class_subject_id];candidate=candidate_map[mark.candidate_id];sheet=sheet_map[candidate.sheet_id]
        level=next((r for r in plans[config.id] if mark.score_value is not None and r.min_score<=mark.score_value<=r.max_score),None)
        status='absent' if mark.is_absent else 'missing' if mark.score_value is None else level.level_code if level else 'unclassified'
        records.append(dict(mark=mark,config=config,candidate=candidate,sheet=sheet,subject=selected[config.selected_subject_id],status=status,level_label=level.level_label if level else None))
    return exam,available,target,data,cs,records


def rounded(value):
    return float(Decimal(value).quantize(Decimal('.1'),rounding=ROUND_HALF_UP))


def metrics(records):
    actual=[r for r in records if r['mark'].score_value is not None and not r['mark'].is_absent]
    count=len(actual);scores=[r['mark'].score_value for r in actual]
    distribution={key:sum(r['status']==key for r in records) for key in ('excellent','good','pass','fail','absent','missing','unclassified')}
    passed=sum(r['status'] in {'excellent','good','pass'} for r in actual)
    return dict(expected_count=len(records),completed_count=len(records)-distribution['missing'],actual_count=count,
        student_count=len({r['candidate'].id for r in records}),failed_students=len({r['candidate'].id for r in records if r['status']=='fail'}),
        absent_students=len({r['candidate'].id for r in records if r['status']=='absent'}),missing_students=len({r['candidate'].id for r in records if r['status']=='missing'}),
        average=rounded(sum(scores)/count) if count else None,highest=core.number(max(scores)) if count else None,lowest=core.number(min(scores)) if count else None,
        average_rate=rounded(sum(r['mark'].score_value/r['config'].full_score*100 for r in actual)/count) if count else None,
        pass_rate=rounded(Decimal(passed)*100/count) if count else None,excellent_rate=rounded(Decimal(distribution['excellent'])*100/count) if count else None,
        distribution=distribution)


async def summary(user,exam_id,grade_level=None,class_id=None,subject_id=None):
    org=await core.authorize(user)
    async with core.get_session_context() as session:
        exam,available,sheets,data,configs,records=await prepare(session,user,org,exam_id,grade_level,class_id,subject_id)
        groups=defaultdict(list);classes=defaultdict(list)
        for r in records:
            groups[(r['sheet'].grade_level_snapshot,r['subject'].id,r['config'].full_score)].append(r)
            classes[r['sheet'].id].append(r)
        subject_rows=[]
        for (grade,sid,full),rows in groups.items():
            subject_rows.append(dict(key=f'{grade}:{sid}:{full}',grade_level=grade,subject_id=str(sid),subject_name=rows[0]['subject'].subject_name_snapshot,
                full_score=core.number(full),class_count=len({r['sheet'].id for r in rows}),**metrics(rows)))
        class_rows=[dict(class_id=str(s.class_id),class_name=s.class_name_snapshot,grade_level=s.grade_level_snapshot,status_code=s.status_code,
            **metrics(classes[s.id])) for s in sheets if classes[s.id]]
        output=metrics(records)
        # 全科跨满分不提供原始均分/最高最低或总分排名，只展示按科满分折算的得分率。
        for key in ('average','highest','lowest'):output.pop(key)
        visible_ids={r['sheet'].id for r in records}
        return dict(exam=dict(id=str(exam.id),exam_name=exam.exam_name,status_code=exam.status_code),
            summary=output|dict(class_count=len(visible_ids),submitted_count=sum(s.id in visible_ids and s.status_code=='pending_review' for s in sheets)),
            grade_levels=sorted({s.grade_level_snapshot for s in available if s.grade_level_snapshot}),
            classes=[dict(id=str(s.class_id),name=s.class_name_snapshot,grade_level=s.grade_level_snapshot) for s in available],
            subjects=[dict(id=str(s.id),name=s.subject_name_snapshot) for s in data['selected']],
            subject_rows=sorted(subject_rows,key=lambda r:(r['grade_level'] or 0,r['subject_name'],r['full_score'])),
            class_rows=sorted(class_rows,key=lambda r:(r['grade_level'] or 0,r['class_name'])),
            configurations=[core.config_payload(c,data)|dict(class_id=str(next(s.class_id for s in sheets if s.id==c.sheet_id)),class_name=next(s.class_name_snapshot for s in sheets if s.id==c.sheet_id),grade_level=next(s.grade_level_snapshot for s in sheets if s.id==c.sheet_id)) for c in configs.values()])


async def students(user,exam_id,grade_level=None,class_id=None,subject_id=None,kind='fail',keyword='',page=1,page_size=20,full_score=None):
    org=await core.authorize(user)
    async with core.get_session_context() as session:
        _,_,_,data,_,records=await prepare(session,user,org,exam_id,grade_level,class_id,subject_id)
        selected=[r for r in records if (kind=='all' or r['status']==kind) and (full_score is None or r['config'].full_score==full_score) and (not keyword or keyword in r['candidate'].student_name_snapshot or keyword in r['candidate'].student_no_snapshot)]
        selected.sort(key=lambda r:(r['sheet'].grade_level_snapshot or 0,r['sheet'].class_name_snapshot,r['candidate'].student_no_snapshot,r['subject'].sort_no))
        total=len(selected);selected=selected[(page-1)*page_size:page*page_size]
        ids=[r['mark'].id for r in selected]
        values=await repo.rows(session,EduExamMarkValue,org,mark_id=ids) if ids else []
        attempts=await repo.rows(session,EduExamFollowup,org,mark_id=ids) if ids else []
        return dict(total=total,rows=[dict(mark_id=str(r['mark'].id),student_name=r['candidate'].student_name_snapshot,student_no=r['candidate'].student_no_snapshot,
            class_name=r['sheet'].class_name_snapshot,grade_level=r['sheet'].grade_level_snapshot,subject_name=r['subject'].subject_name_snapshot,
            full_score=core.number(r['config'].full_score),score_value=core.number(r['mark'].score_value),status=r['status'],level_label=r['level_label'],
            items=[dict(item_name=i.item_name,full_score=core.number(i.full_score),weight_ratio=core.number(i.weight_ratio),score_value=next((core.number(v.score_value) for v in values if v.mark_id==r['mark'].id and v.item_id==i.id),None)) for i in data['items'] if i.class_subject_id==r['config'].id],
            followups=[dict(kind_key=f.kind_key,attempt_date=str(f.attempt_date),score_value=core.number(f.score_value),full_score=core.number(f.full_score_snapshot),explanation=f.explanation) for f in sorted(attempts,key=lambda f:(f.created_at,str(f.id))) if f.mark_id==r['mark'].id]) for r in selected])
