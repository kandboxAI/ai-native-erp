"""统考成绩仓储；每次读取均带组织及软删除条件。"""
from datetime import date
from sqlmodel import select
from sqlalchemy import delete,or_
from app.auth.scope_filters import resolve_effective_data_scope,scoped_conditions
from app.modules.masterdata.models import MdPerson
from .models import EduTerm,EduAcademicYear,EduClass,EduClassMember,EduClassHeadTeacher,EduTeacher,EduStudent,EduTeacherCourse,EduCourse
from .exam_register_models import *
VIEW='education:grade:view'
ENTRY='education:grade:entry'
ENTRY_ALL='education:grade:entry:all'
REVIEW='education:grade:review'
CONFIG='education:grade:config'

async def rows(session,model,org_id,**filters):
    query=select(model).where(model.org_id==org_id,model.deleted_at.is_(None))
    for key,value in filters.items():
        query=query.where(getattr(model,key).in_(value) if isinstance(value,(list,tuple,set)) else getattr(model,key)==value)
    return list((await session.exec(query)).all())

async def one(session,model,org_id,row_id,lock=False):
    q=select(model).where(model.id==row_id,model.org_id==org_id,model.deleted_at.is_(None))
    if lock:q=q.with_for_update()
    return (await session.exec(q)).first()

async def add(session,row):
    session.add(row);await session.flush();return row

def stage(session,row):
    """将已校验对象加入所属事务，不提前提交或逐行刷新。"""
    session.add(row)

async def add_all(session,values):
    session.add_all(values);await session.flush()

async def purge(session,model,org_id,**filters):
    q=delete(model).where(model.org_id==org_id)
    for key,value in filters.items():q=q.where(getattr(model,key).in_(value) if isinstance(value,(list,tuple,set)) else getattr(model,key)==value)
    await session.exec(q);await session.flush()

async def terms(session,user,org_id):
    return list((await session.exec(select(EduTerm).where(EduTerm.org_id==org_id,
        EduTerm.deleted_at.is_(None)).order_by(EduTerm.start_date.desc()))).all())

async def term(session,org_id,term_id):return await one(session,EduTerm,org_id,term_id)

async def academic_year(session,org_id,term_id):
    return (await session.exec(select(EduAcademicYear).join(EduTerm,EduTerm.academic_year_id==EduAcademicYear.id).where(
        EduTerm.id==term_id,EduTerm.org_id==org_id,EduAcademicYear.org_id==org_id,
        EduTerm.deleted_at.is_(None),EduAcademicYear.deleted_at.is_(None)))).first()

async def including_deleted(session,model,org_id,**filters):
    q=select(model).where(model.org_id==org_id)
    for key,value in filters.items():q=q.where(getattr(model,key).in_(value) if isinstance(value,(list,tuple,set)) else getattr(model,key)==value)
    return list((await session.exec(q)).all())

def head_teacher_exists(user,day):
    return select(EduClassHeadTeacher.id).join(EduTeacher,EduTeacher.id==EduClassHeadTeacher.teacher_id).where(
        EduClassHeadTeacher.class_id==EduClass.id,EduClassHeadTeacher.org_id==EduClass.org_id,
        EduTeacher.org_id==EduClass.org_id,EduTeacher.party_id==user.party_id,
        EduTeacher.deleted_at.is_(None),EduTeacher.is_active.is_(True),
        EduClassHeadTeacher.valid_from<=day,or_(EduClassHeadTeacher.valid_to.is_(None),EduClassHeadTeacher.valid_to>day)).exists()

async def classes(session,user,org_id,day,manage=False,permission=VIEW):
    if permission == ENTRY and ENTRY_ALL in user.permissions and resolve_effective_data_scope(user,ENTRY_ALL) in {'all','organization'}:
        # 全班录入是独立授权，不借审核权限或管理员角色名放行。
        permission,manage = ENTRY_ALL,True
    scope=resolve_effective_data_scope(user,permission)
    q=select(EduClass).where(EduClass.org_id==org_id,EduClass.deleted_at.is_(None),EduClass.is_active.is_(True))
    if scope in {'self','related'} or not manage:
        if permission == ENTRY and await subject_names(session,user,org_id):pass
        else:q=q.where(head_teacher_exists(user,day))
    else:q=q.where(*scoped_conditions(EduClass,user,permission))
    return list((await session.exec(q.order_by(EduClass.cohort.desc(),EduClass.class_no))).all())

async def school_roster(session,org_id,day):
    """确认统考时按当日有效成员冻结全校在读名单，不依赖教师授课关系。"""
    q=select(EduClass,EduStudent,MdPerson).join(EduClassMember,EduClassMember.class_id==EduClass.id).join(
        EduStudent,EduStudent.id==EduClassMember.student_id).join(MdPerson,MdPerson.party_id==EduStudent.party_id).where(
        EduClass.org_id==org_id,EduClass.class_type_code=='administrative',EduClassMember.org_id==org_id,EduStudent.org_id==org_id,
        EduClass.deleted_at.is_(None),EduClass.is_active.is_(True),EduStudent.deleted_at.is_(None),MdPerson.deleted_at.is_(None),
        EduStudent.status_code=='enrolled',EduClassMember.valid_from<=day,
        or_(EduClassMember.valid_to.is_(None),EduClassMember.valid_to>day))
    return list((await session.exec(q.order_by(EduClass.class_no,EduStudent.student_no))).all())

async def confirmed_between(session,org_id,start,end):
    """校历公开只读契约：仅返回本组织已确认统考的名称及日期，不返回成绩或名单。"""
    return list((await session.exec(select(EduExamRegister).where(EduExamRegister.org_id==org_id,
        EduExamRegister.deleted_at.is_(None),EduExamRegister.is_confirmed.is_(True),
        EduExamRegister.start_date<=end,EduExamRegister.end_date>=start))).all())

async def seed_subjects(session,org_id):
    """初始化科目并迁移旧默认名称；其他名称、排序和启停不覆盖。"""
    catalog={s.subject_name:s for s in await rows(session,EduExamSubject,org_id)}
    if '职能测试' not in catalog and '专业' in catalog:
        legacy=catalog.pop('专业');legacy.subject_name='职能测试';await add(session,legacy);catalog['职能测试']=legacy
    existing=set(catalog)
    for i,name in enumerate(('语文','数学','英语','职能测试'),1):
        if name not in existing:await add(session,EduExamSubject(org_id=org_id,subject_name=name,sort_no=i))

async def exam_marks_with_full_score(session,org_id,exam_id):
    return list((await session.exec(select(EduExamMark,EduExamClassSubject).join(
        EduExamClassSubject,(EduExamClassSubject.id==EduExamMark.class_subject_id)&(EduExamClassSubject.org_id==EduExamMark.org_id)).join(
        EduExamClassSheet,(EduExamClassSheet.id==EduExamClassSubject.sheet_id)&(EduExamClassSheet.org_id==EduExamMark.org_id)).where(
        EduExamMark.org_id==org_id,EduExamClassSheet.exam_id==exam_id,EduExamMark.deleted_at.is_(None),
        EduExamClassSubject.deleted_at.is_(None),EduExamClassSheet.deleted_at.is_(None)))).all())


async def student_candidates(session,student_id):
    q=select(EduExamCandidate.org_id,EduExamCandidate,EduExamClassSheet,EduExamRegister).join(
        EduExamClassSheet,(EduExamClassSheet.id==EduExamCandidate.sheet_id)&(EduExamClassSheet.org_id==EduExamCandidate.org_id)).join(
        EduExamRegister,(EduExamRegister.id==EduExamClassSheet.exam_id)&(EduExamRegister.org_id==EduExamClassSheet.org_id)).where(
        EduExamCandidate.student_id==student_id,EduExamRegister.status_code=='published',EduExamCandidate.deleted_at.is_(None),
        EduExamClassSheet.deleted_at.is_(None),EduExamRegister.deleted_at.is_(None)).order_by(EduExamRegister.start_date.desc())
    return list((await session.exec(q)).all())


async def mark_history(session,org_id,mark_id,page,page_size):
    from sqlalchemy import func
    filters=(EduExamMarkChange.org_id==org_id,EduExamMarkChange.mark_id==mark_id,EduExamMarkChange.deleted_at.is_(None))
    total=(await session.exec(select(func.count()).select_from(EduExamMarkChange).where(*filters))).one()
    values=(await session.exec(select(EduExamMarkChange).where(*filters).order_by(EduExamMarkChange.created_at.desc(),EduExamMarkChange.id.desc()).offset((page-1)*page_size).limit(page_size))).all()
    return values,int(total)


async def published_student_marks(session,student_id,org_id=None,term_id=None,*,mark_ids=None,subject_ids=None):
    M,C,CS,S,E=EduExamMark,EduExamCandidate,EduExamClassSubject,EduExamSelectedSubject,EduExamRegister
    q=select(M,C,CS,S,E,EduExamClassSheet).join(C,(C.id==M.candidate_id)&(C.org_id==M.org_id)).join(
        CS,(CS.id==M.class_subject_id)&(CS.org_id==M.org_id)).join(S,(S.id==CS.selected_subject_id)&(S.org_id==M.org_id)).join(
        E,(E.id==S.exam_id)&(E.org_id==M.org_id)).join(EduExamClassSheet,(EduExamClassSheet.id==C.sheet_id)&(EduExamClassSheet.id==CS.sheet_id)&(EduExamClassSheet.org_id==M.org_id)).where(
        C.student_id==student_id,E.status_code=='published',M.deleted_at.is_(None),C.deleted_at.is_(None),CS.deleted_at.is_(None),S.deleted_at.is_(None),E.deleted_at.is_(None),EduExamClassSheet.deleted_at.is_(None))
    if org_id is not None:q=q.where(M.org_id==org_id)
    if term_id is not None:q=q.where(E.term_id==term_id)
    if mark_ids is not None:q=q.where(M.id.in_(mark_ids))
    if subject_ids is not None:q=q.where(S.subject_id.in_(subject_ids))
    return list((await session.exec(q.order_by(E.end_date.desc(),S.sort_no))).all())


async def student_recipients(session,org_id,student_ids):
    if not student_ids:return []
    values=(await session.exec(select(MdPerson.user_id).join(EduStudent,EduStudent.party_id==MdPerson.party_id).where(
        EduStudent.id.in_(student_ids),EduStudent.org_id==org_id,EduStudent.deleted_at.is_(None),MdPerson.deleted_at.is_(None),MdPerson.user_id.is_not(None)))).all()
    from .grade_repository import grade_repository
    from app.framework.datetime_local import local_now
    parents=await grade_repository.guardian_user_ids(session,student_ids,local_now().date())
    return list(dict.fromkeys([*values,*parents]))


async def head_recipients(session,org_id,class_id,day):
    q=select(MdPerson.user_id).select_from(EduClassHeadTeacher).join(EduTeacher,EduTeacher.id==EduClassHeadTeacher.teacher_id).join(
        MdPerson,MdPerson.party_id==EduTeacher.party_id).where(EduClassHeadTeacher.org_id==org_id,EduTeacher.org_id==org_id,
        EduClassHeadTeacher.class_id==class_id,EduClassHeadTeacher.valid_from<=day,
        or_(EduClassHeadTeacher.valid_to.is_(None),EduClassHeadTeacher.valid_to>day),EduTeacher.deleted_at.is_(None),EduTeacher.is_active.is_(True),
        MdPerson.deleted_at.is_(None),MdPerson.user_id.is_not(None))
    return list(dict.fromkeys((await session.exec(q)).all()))


async def review_progress_rows(session,org_id,exam_id):
    """全校审核只读聚合：不加载学生姓名、分项得分或完整成绩明细。"""
    from sqlalchemy import func
    C,S,M,CS=EduExamCandidate,EduExamClassSheet,EduExamMark,EduExamClassSubject
    sheet_ids=select(S.id).where(S.org_id==org_id,S.exam_id==exam_id,S.deleted_at.is_(None))
    candidates=select(C.sheet_id,func.count(C.id).label('students')).where(C.org_id==org_id,C.sheet_id.in_(sheet_ids),C.deleted_at.is_(None)).group_by(C.sheet_id).subquery()
    subjects=select(CS.sheet_id,func.count(CS.id).label('subjects')).where(CS.org_id==org_id,CS.sheet_id.in_(sheet_ids),CS.deleted_at.is_(None)).group_by(CS.sheet_id).subquery()
    marks=select(CS.sheet_id,func.count(M.id).filter((M.score_value.is_not(None))|(M.is_absent.is_(True))).label('completed'),
        func.count(M.id).filter(M.is_absent.is_(True)).label('absent')).join(M,(M.class_subject_id==CS.id)&(M.org_id==CS.org_id)).where(
        CS.org_id==org_id,CS.sheet_id.in_(sheet_ids),CS.deleted_at.is_(None),M.deleted_at.is_(None)).group_by(CS.sheet_id).subquery()
    query=select(S,func.coalesce(candidates.c.students,0),func.coalesce(subjects.c.subjects,0),
        func.coalesce(marks.c.completed,0),func.coalesce(marks.c.absent,0)).outerjoin(candidates,candidates.c.sheet_id==S.id).outerjoin(
        subjects,subjects.c.sheet_id==S.id).outerjoin(marks,marks.c.sheet_id==S.id).where(
        S.org_id==org_id,S.exam_id==exam_id,S.deleted_at.is_(None)).order_by(S.grade_level_snapshot,S.class_name_snapshot,S.id)
    return list((await session.exec(query)).all())


async def class_head_names(session,org_id,class_ids,day):
    if not class_ids:return []
    return list((await session.exec(select(EduClassHeadTeacher.class_id,MdPerson.full_name).join(
        EduTeacher,EduTeacher.id==EduClassHeadTeacher.teacher_id).join(MdPerson,MdPerson.party_id==EduTeacher.party_id).where(
        EduClassHeadTeacher.org_id==org_id,EduTeacher.org_id==org_id,EduClassHeadTeacher.class_id.in_(class_ids),
        EduClassHeadTeacher.valid_from<=day,or_(EduClassHeadTeacher.valid_to.is_(None),EduClassHeadTeacher.valid_to>day),
        EduTeacher.deleted_at.is_(None),EduTeacher.is_active.is_(True),MdPerson.deleted_at.is_(None)))).all())


async def subject_names(session,user,org_id):
    if user.party_id is None:return set()
    q=select(EduCourse.course_name).join(EduTeacherCourse,EduTeacherCourse.course_id==EduCourse.id).join(
        EduTeacher,EduTeacher.id==EduTeacherCourse.teacher_id).where(
        EduCourse.org_id==org_id,EduTeacherCourse.org_id==org_id,EduTeacher.org_id==org_id,
        EduTeacher.party_id==user.party_id,EduTeacher.is_active.is_(True),EduTeacher.deleted_at.is_(None),
        EduCourse.is_active.is_(True),EduCourse.deleted_at.is_(None),EduCourse.course_name.in_(['语文','数学','英语']))
    return set((await session.exec(q)).all())

async def entry_subjects(session,user,org_id,class_id,day):
    if ENTRY_ALL in user.permissions and resolve_effective_data_scope(user,ENTRY_ALL) in {'all','organization'}:return None
    head=(await session.exec(select(EduClass.id).where(EduClass.id==class_id,EduClass.org_id==org_id,
        EduClass.deleted_at.is_(None),head_teacher_exists(user,day)))).first()
    return None if head else await subject_names(session,user,org_id)
