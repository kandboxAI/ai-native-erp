"""年度台账查询、组织与归属范围；跨域仅按明确字段契约读取教育身份。"""
from datetime import date
from types import SimpleNamespace
from sqlalchemy import and_, case, func, or_, text, union
from sqlalchemy.orm import aliased
from sqlmodel import select
from app.auth.scope_filters import org_column_scope_condition, resolve_effective_data_scope
from app.core.exceptions import AppException
from app.framework.db.tenant import get_tenant_schema
from app.framework.datetime_local import local_now
from app.modules.education.models import EduAcademicYear, EduTerm, EduClass, EduClassMember, EduClassMajor, EduMajor, EduStudent
from app.modules.masterdata.models import MdPerson
from .models import AdmTeacher, AdmApplication, AdmCampaign
from .ledger_models import AdmStudentLedger as Ledger

LIST = "admission_settlement:list"
SAVE = "admission_settlement:register"
EXPORT = "admission_settlement:export"
MANAGE = "admission_settlement:manage_all"
LIMIT = 10000


def org_conditions(column, user, permission):
    if permission not in user.permissions:
        raise AppException("无招生核算操作权限", 403)
    condition = org_column_scope_condition(column, user, permission)
    return [condition] if condition is not None else []


def manages(user, permission):
    return MANAGE in user.permissions and all(resolve_effective_data_scope(user, key) in {"all", "organization"}
        for key in (permission, MANAGE))


def own_teacher_ids(user):
    return select(AdmTeacher.id).join(MdPerson, MdPerson.party_id == AdmTeacher.party_id).where(
        MdPerson.user_id == user.user_id, MdPerson.deleted_at.is_(None), AdmTeacher.deleted_at.is_(None))


def ownership_conditions(teacher_column, org_column, user, permission):
    conditions = org_conditions(org_column, user, permission)
    if manages(user, permission):
        conditions += org_conditions(org_column, user, MANAGE)
    else:
        conditions.append(teacher_column.in_(own_teacher_ids(user)))
    return conditions


async def year(session, ident, user, permission):
    row = (await session.exec(select(EduAcademicYear).where(EduAcademicYear.id == ident,
        EduAcademicYear.deleted_at.is_(None), *org_conditions(EduAcademicYear.org_id, user, permission)))).first()
    if row is None:
        raise AppException("学年不存在或无权访问", 404)
    return row


async def options(session, user):
    years = (await session.exec(select(EduAcademicYear).where(EduAcademicYear.deleted_at.is_(None),
        *org_conditions(EduAcademicYear.org_id, user, LIST)).order_by(EduAcademicYear.start_date.desc(), EduAcademicYear.id))).all()
    teachers = await teacher_options(session, user, LIST)
    orgs = {r.org_id for r in years}
    classes = (await session.exec(select(EduClass).where(EduClass.org_id.in_(orgs),
        EduClass.deleted_at.is_(None)).order_by(EduClass.class_no))).all()
    # 自有范围不泄露其他招生老师所带班级名单。
    if not manages(user, LIST):
        allowed = set()
        for current in years:
            for item in await candidates(session, user, current, LIST):
                if item['class_id']:
                    allowed.add(item['class_id'])
        classes = [c for c in classes if c.id in allowed]
    today = local_now().date()
    current = next((r for r in years if r.start_date <= today <= r.end_date), years[0] if years else None)
    return dict(years=[dict(value=str(r.id), label=r.academic_year_no, org_id=str(r.org_id)) for r in years],
        teachers=teachers, classes=[dict(value=str(c.id), label=c.class_name, org_id=str(c.org_id)) for c in classes],
        current_year_id=str(current.id) if current else None, can_manage=manages(user, LIST))


async def teacher_options(session, user, permission):
    rows = (await session.exec(select(AdmTeacher, MdPerson.full_name).join(MdPerson, MdPerson.party_id == AdmTeacher.party_id)
        .where(AdmTeacher.deleted_at.is_(None), MdPerson.deleted_at.is_(None),
            *ownership_conditions(AdmTeacher.id, AdmTeacher.org_id, user, permission))
        .order_by(MdPerson.full_name, AdmTeacher.id))).all()
    return [dict(value=str(t.id), label=name + ("（已停用）" if not t.is_active else ""), org_id=str(t.org_id)) for t,name in rows]


async def require_teacher(session, ident, org_id, user, permission):
    row = (await session.exec(select(AdmTeacher).where(AdmTeacher.id == ident, AdmTeacher.org_id == org_id,
        AdmTeacher.deleted_at.is_(None), *ownership_conditions(AdmTeacher.id, AdmTeacher.org_id, user, permission)))).first()
    if row is None:
        raise AppException("招生老师不存在、不属于该学校或无权操作", 404)
    return row


def application_query(academic_year_id):
    return (select(AdmApplication.party_id, AdmApplication.id.label('application_id'), AdmApplication.application_no,
        AdmApplication.teacher_id, AdmApplication.major_id, AdmApplication.status_code,
        func.row_number().over(partition_by=AdmApplication.party_id,
            order_by=(AdmApplication.applied_at.desc(), AdmApplication.id.desc())).label('position'))
        .join(AdmCampaign, AdmCampaign.id == AdmApplication.campaign_id)
        .outerjoin(EduTerm, and_(EduTerm.id == AdmApplication.term_id, EduTerm.org_id == AdmApplication.org_id,
            EduTerm.deleted_at.is_(None)))
        .where(AdmApplication.org_id == AdmCampaign.org_id, AdmCampaign.deleted_at.is_(None),
            func.coalesce(EduTerm.academic_year_id, AdmCampaign.academic_year_id) == academic_year_id))


async def candidates(session, user, academic_year, permission, query=None, student_id=None, party_id=None):
    day = min(local_now().date(), academic_year.end_date)
    apps = application_query(academic_year.id).where(AdmApplication.org_id == academic_year.org_id).subquery()
    participants = union(
        select(EduStudent.party_id).where(EduStudent.org_id == academic_year.org_id, EduStudent.deleted_at.is_(None),
            or_(EduStudent.admission_date.is_(None), EduStudent.admission_date <= academic_year.end_date)),
        select(AdmApplication.party_id).where(AdmApplication.org_id == academic_year.org_id,
            AdmApplication.id.in_(select(apps.c.application_id).where(apps.c.status_code.in_(['interested','submitted','reviewing','approved'])))),
        select(Ledger.party_id).where(Ledger.org_id == academic_year.org_id, Ledger.academic_year_id == academic_year.id),
    ).subquery()
    membership = (select(EduClassMember.student_id, EduClassMember.class_id,
        func.row_number().over(partition_by=EduClassMember.student_id,
            order_by=(EduClassMember.valid_from.desc(), EduClassMember.id.desc())).label('position'))
        .join(EduClass, EduClass.id == EduClassMember.class_id).where(EduClassMember.org_id == academic_year.org_id,
            EduClass.org_id == academic_year.org_id, EduClass.deleted_at.is_(None),
            EduClass.class_type_code == 'administrative', EduClassMember.valid_from <= day,
            or_(EduClassMember.valid_to.is_(None), EduClassMember.valid_to > day)).subquery())
    teacher_id = case((Ledger.id.is_not(None), Ledger.teacher_id), else_=func.coalesce(EduStudent.admissions_teacher_id, apps.c.teacher_id))
    class_id = func.coalesce(Ledger.class_id, membership.c.class_id)
    majors = select(EduClassMajor.class_id, EduClassMajor.major_id,
        func.row_number().over(partition_by=EduClassMajor.class_id,
            order_by=(EduClassMajor.is_primary.desc(), EduClassMajor.id)).label('position')).where(
                EduClassMajor.org_id == academic_year.org_id).subquery()
    teacher_person = aliased(MdPerson)
    number = func.coalesce(EduStudent.student_no, apps.c.application_no, Ledger.student_no_snapshot)
    stmt = (select(EduStudent, MdPerson, Ledger, class_id.label('class_id'), EduClass.class_name,
            EduMajor.major_name, teacher_id.label('teacher_id'), teacher_person.full_name.label('teacher_name'),
            apps.c.application_id, number.label('number'))
        .select_from(MdPerson).join(participants, participants.c.party_id == MdPerson.party_id)
        .outerjoin(EduStudent, and_(EduStudent.party_id == MdPerson.party_id, EduStudent.org_id == academic_year.org_id,
            EduStudent.deleted_at.is_(None), or_(EduStudent.admission_date.is_(None), EduStudent.admission_date <= academic_year.end_date)))
        .outerjoin(apps, and_(apps.c.party_id == MdPerson.party_id, apps.c.position == 1))
        .outerjoin(Ledger, and_(Ledger.party_id == MdPerson.party_id, Ledger.org_id == academic_year.org_id,
            Ledger.academic_year_id == academic_year.id))
        .outerjoin(membership, and_(membership.c.student_id == EduStudent.id, membership.c.position == 1))
        .outerjoin(EduClass, and_(EduClass.id == class_id, EduClass.org_id == academic_year.org_id))
        .outerjoin(majors, and_(majors.c.class_id == class_id, majors.c.position == 1))
        .outerjoin(EduMajor, and_(EduMajor.id == func.coalesce(majors.c.major_id, apps.c.major_id),
            EduMajor.org_id == academic_year.org_id, EduMajor.deleted_at.is_(None)))
        .outerjoin(AdmTeacher, and_(AdmTeacher.id == teacher_id, AdmTeacher.org_id == academic_year.org_id))
        .outerjoin(teacher_person, and_(teacher_person.party_id == AdmTeacher.party_id, teacher_person.deleted_at.is_(None)))
        .where(MdPerson.deleted_at.is_(None)))
    stmt = stmt.join(EduAcademicYear, EduAcademicYear.id == academic_year.id)
    stmt = stmt.where(*ownership_conditions(teacher_id, EduAcademicYear.org_id, user, permission))
    if student_id:
        stmt = stmt.where(EduStudent.id == student_id)
    if party_id:
        stmt = stmt.where(MdPerson.party_id == party_id)
    if query:
        if query.teacher_id: stmt = stmt.where(teacher_id == query.teacher_id)
        if query.class_id: stmt = stmt.where(class_id == query.class_id)
        if query.student_status_code:
            stmt = stmt.where(EduStudent.id.is_(None) if query.student_status_code == 'applicant' else EduStudent.status_code == query.student_status_code)
        if query.keyword:
            keyword = '%' + query.keyword.replace('\\','\\\\').replace('%','\\%').replace('_','\\_') + '%'
            stmt = stmt.where(or_(MdPerson.full_name.ilike(keyword, escape='\\'), number.ilike(keyword, escape='\\')))
    rows = (await session.exec(stmt.order_by(number, MdPerson.party_id).limit(LIMIT+1))).all()
    if len(rows) > LIMIT: raise AppException("结果超过10000人，请缩小查询范围", 422)
    result = []
    for student,person,ledger,cid,cname,mname,tid,tname,app_id,number_value in rows:
        subject = SimpleNamespace(id=student.id if student else None, party_id=person.party_id, org_id=academic_year.org_id,
            student_no=number_value or '', status_code=student.status_code if student else 'applicant')
        result.append(dict(student=student, subject=subject, application_id=app_id, name=person.full_name,
            ledger=ledger, class_id=cid, class_name=(ledger.class_name_snapshot if ledger else None) or cname,
            major_name=(ledger.major_name_snapshot if ledger else None) or mname,
            teacher_id=tid, teacher_name=tname, gender_code=person.gender_code))
    return result


async def require_candidate(session, user, academic_year, student_id, permission, *, party_id=None):
    items = await candidates(session, user, academic_year, permission, student_id=student_id, party_id=party_id)
    if not items: raise AppException("报名人员或学生不存在、不属于该学校或无权查看本学年核算", 404)
    return items[0]


async def lock(session, key):
    if session.get_bind().dialect.name == 'postgresql':
        schema = get_tenant_schema()
        if not schema:
            raise AppException("缺少租户上下文", 403)
        await session.execute(text('SELECT pg_advisory_xact_lock(hashtextextended(:key, 0))'), {'key': f'admission-ledger:{schema}:{key}'})


async def refresh(session, row):
    await session.refresh(row)


async def persist(session, row):
    session.add(row)
    await session.flush()
    return row


async def snapshot(session):
    if session.get_bind().dialect.name == 'postgresql':
        await session.execute(text('SET TRANSACTION ISOLATION LEVEL REPEATABLE READ'))


async def application_years(session, applications):
    return (await session.exec(select(AdmApplication.id, AdmApplication.party_id, AdmApplication.org_id,
        func.coalesce(EduTerm.academic_year_id, AdmCampaign.academic_year_id).label('year_id'))
        .join(AdmCampaign, AdmCampaign.id == AdmApplication.campaign_id)
        .join(MdPerson, MdPerson.party_id == AdmApplication.party_id)
        .outerjoin(EduTerm, and_(EduTerm.id == AdmApplication.term_id, EduTerm.org_id == AdmApplication.org_id, EduTerm.deleted_at.is_(None)))
        .where(AdmApplication.id.in_([a.id for a in applications]), AdmCampaign.deleted_at.is_(None),
            AdmCampaign.org_id == AdmApplication.org_id, MdPerson.deleted_at.is_(None)))).all()


async def matched_ledgers(session, keys):
    from sqlalchemy import tuple_
    return (await session.exec(select(Ledger).where(tuple_(Ledger.org_id,Ledger.party_id,Ledger.academic_year_id).in_(keys)))).all() if keys else []


async def attach_student(session, *, application, student, actor_id):
    keys = await application_years(session, [application])
    ledgers = await matched_ledgers(session, [(org,party,year_id) for _,party,org,year_id in keys])
    from app.framework.db.models import utc_now
    for ledger in ledgers:
        ledger.student_id = student.id
        ledger.version_no += 1
        ledger.updated_at = utc_now()
        ledger.updated_by = actor_id
        await persist(session, ledger)
