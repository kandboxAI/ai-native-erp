"""画像单条数据范围；跨模块只读契约限定已授权学生、同组织及具体来源ID。"""
from sqlmodel import select
from app.framework.db.models import utc_now
from .models import EduStudentGuardian, EduAttendanceRecord
from .exam_register_models import EduExamMark, EduExamCandidate
from .student_models import EduStudentPhysicalExam
from .student_archive_models import EduStudentCertificate, EduStudentHonor, EduStudentPost, EduStudentSkill, EduStudentEmployment
from .dormitory_models import EduDormCheckLine
from app.modules.student_leave.models import EduLeaveRequest
from app.modules.safety_incident.models import EduSafetyIncidentStudent
from app.modules.class_log.models import EduClassLog

SOURCES = {
    'grades': (EduExamMark, '成绩'), 'attendance': (EduAttendanceRecord, '考勤'),
    'certificates': (EduStudentCertificate, '证书'), 'honors': (EduStudentHonor, '荣誉'),
    'posts': (EduStudentPost, '职位'), 'skills': (EduStudentSkill, '技能'),
    'employment': (EduStudentEmployment, '就业'), 'leaves': (EduLeaveRequest, '请假'),
    'disciplines': (EduSafetyIncidentStudent, '违纪'), 'dormChecks': (EduDormCheckLine, '查寝'),
    'physicalExams': (EduStudentPhysicalExam, '体检'), 'guardians': (EduStudentGuardian, '监护关系'),
    'recent_interviews': (EduClassLog, '访谈'),
}


def source_query(key, student):
    model = SOURCES[key][0]
    if key == 'grades':
        return select(EduExamMark).join(EduExamCandidate,EduExamCandidate.id==EduExamMark.candidate_id).where(
            EduExamCandidate.student_id==student.id,EduExamCandidate.org_id==student.org_id,
            EduExamMark.org_id==student.org_id,EduExamMark.deleted_at.is_(None),EduExamCandidate.deleted_at.is_(None))
    owner = model.student_party_id == student.party_id if key == 'guardians' else model.student_id == student.id
    conditions = [owner, model.org_id == student.org_id]
    if hasattr(model, 'deleted_at'):
        conditions.append(model.deleted_at.is_(None))
    return select(model).where(*conditions)


async def flags(session, key, student):
    return {str(row.id): row.can_use_in_portrait for row in (await session.exec(source_query(key, student))).all()}


def row_id(row):
    return str(row.get('id') or row.get('name') or '')


async def filter_profile(session, student, profile):
    result = dict(profile)
    for key in SOURCES:
        if key not in result:
            continue
        allowed = await flags(session, key, student)
        result[key] = [row for row in result[key] if allowed.get(row_id(row), False)]
    # 档案只列异常查寝，画像总次数须按所有允许纳入的学生明细重算。
    result['dormCheckTotal'] = sum((await flags(session, 'dormChecks', student)).values())
    return result


async def invalidate_sources(session, student_ids, org_id, actor_id):
    from .models import EduStudent
    if not student_ids:
        return
    rows = (await session.exec(select(EduStudent).where(EduStudent.id.in_(set(student_ids)),
        EduStudent.org_id == org_id, EduStudent.deleted_at.is_(None)).order_by(EduStudent.id).with_for_update())).all()
    for row in rows:
        row.portrait_scope_revision += 1
        row.updated_at, row.updated_by = utc_now(), actor_id
        session.add(row)
    await session.flush()


async def invalidate_guardian_source(session, party_id, org_id, actor_id):
    from .models import EduStudent
    ids = (await session.exec(select(EduStudent.id).where(EduStudent.party_id == party_id,
        EduStudent.org_id == org_id, EduStudent.deleted_at.is_(None)))).all()
    await invalidate_sources(session, ids, org_id, actor_id)
