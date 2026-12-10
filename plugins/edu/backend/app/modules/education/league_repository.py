from sqlmodel import and_, func, or_, select

from app.auth.scope_filters import org_column_scope_condition, scoped_conditions
from app.core.exceptions import AppException
from app.modules.notification_center.repository import repository as notification_repository
from app.modules.organization.models import SysOrg
from app.modules.role.models import SysRole
from app.modules.user_role.models import SysUserRole

from .models import EduStudent, EduStuLeagueApplication
from app.modules.todo.models import SysTodo

MOBILE_DRAFT_PERMISSION = "student_league:mobile"
DRAFT_PERMISSION = "student_league:draft"
REGISTRATION_PERMISSIONS = ("student_league:register", "student:list", "student:update")
REGISTRATION_ROLE_NO = "league_committee"


def registration_role():
    return select(SysRole.id).where(SysRole.role_no == REGISTRATION_ROLE_NO,
                                    SysRole.deleted_at.is_(None), SysRole.is_active.is_(True))


async def registration_role_users(session, org_id):
    role_id = (await session.exec(registration_role())).first()
    if role_id is None:
        return set()
    return await notification_repository.user_ids_by_role(session, role_id, org_id)


async def has_registration_role(session, user_id):
    statement = registration_role().join(SysUserRole, SysUserRole.role_id == SysRole.id).where(
        SysUserRole.user_id == user_id)
    return (await session.exec(statement)).first() is not None


async def registration_org_ids(session, todo_type):
    ready = set((await session.exec(registration_candidates(receipt_only=True).distinct())).all())
    pending = set((await session.exec(select(SysTodo.org_id).where(
        SysTodo.todo_type_key == todo_type, SysTodo.status_code == "pending",
    ).distinct())).all())
    return sorted(ready | pending)


def registration_candidates(user=None, *, receipt_only=False):
    query = (
        select(EduStuLeagueApplication.org_id)
        .join(EduStudent, EduStudent.id == EduStuLeagueApplication.student_id)
        .where(
            (EduStuLeagueApplication.status_code.in_(("volunteer_submitted", "interview_completed"))
             if receipt_only else EduStuLeagueApplication.status_code == "volunteer_received"),
            EduStuLeagueApplication.interview_log_id.is_not(None),
            EduStuLeagueApplication.org_id == EduStudent.org_id,
            EduStudent.status_code == "enrolled",
            EduStudent.deleted_at.is_(None),
            or_(EduStudent.political_status.is_(None), EduStudent.political_status.not_in(("共青团员", "中共党员"))),
        )
    )
    if receipt_only:
        query = query.where(select(SysTodo.id).where(
            SysTodo.todo_type_key == "education.league_interview",
            SysTodo.source_id == EduStuLeagueApplication.id,
            SysTodo.org_id == EduStuLeagueApplication.org_id,
            SysTodo.status_code == "completed",
        ).exists())
    if user is not None:
        for permission in REGISTRATION_PERMISSIONS:
            query = query.where(*scoped_conditions(EduStudent, user, permission))
    return query


async def registration_count(session, org_id, user=None, *, receipt_only=False):
    candidates = registration_candidates(user, receipt_only=receipt_only).where(EduStuLeagueApplication.org_id == org_id)
    return (await session.exec(select(func.count()).select_from(candidates.subquery()))).one()


async def application_in_scope_for_registration(session, application_id, user, *, receipt_only=False):
    query = registration_candidates(user, receipt_only=receipt_only).where(EduStuLeagueApplication.id == application_id)
    return (await session.exec(query)).first() is not None


async def lock_registration_org(session, org_id):
    return (await session.exec(select(SysOrg).where(SysOrg.id == org_id).with_for_update(key_share=True))).one()


async def own_student(session, student_id, user, *, lock=False):
    if user.party_id is None:
        return None
    statement = select(EduStudent).where(
        EduStudent.id == student_id, EduStudent.party_id == user.party_id,
        EduStudent.status_code == "enrolled", EduStudent.deleted_at.is_(None),
    )
    scope = org_column_scope_condition(EduStudent.org_id, user, MOBILE_DRAFT_PERMISSION)
    if scope is not None:
        statement = statement.where(scope)
    return (await session.exec(statement.with_for_update() if lock else statement)).one_or_none()


async def application_for_student(session, student_id):
    return (await session.exec(select(EduStuLeagueApplication).where(
        EduStuLeagueApplication.student_id == student_id,
    ))).one_or_none()


async def application_by_id(session, application_id, *, lock=False):
    statement = select(EduStuLeagueApplication).where(EduStuLeagueApplication.id == application_id)
    return (await session.exec(statement.with_for_update() if lock else statement)).one_or_none()


async def application_in_scope(session, application_id, user, scope_for):
    for permission in ("student_league:approve", "student_league:register"):
        if permission in user.permissions:
            query = select(EduStuLeagueApplication.id).where(EduStuLeagueApplication.id == application_id)
            scope = scope_for(EduStuLeagueApplication.org_id, user, permission)
            if scope is not None:
                query = query.where(scope)
            if (await session.exec(query)).first() is not None:
                return True
    return False


def interview_sources(user):
    return select(EduStuLeagueApplication.id).where(EduStuLeagueApplication.status_code == "interview_pending")


def volunteer_sources(user):
    """学生本人且当前待交志愿书的申请；不能凭管理员全权限领取他人事项。"""
    from app.modules.masterdata.models import MdPerson
    query = select(EduStuLeagueApplication.id).join(EduStudent, EduStudent.id == EduStuLeagueApplication.student_id).join(
        MdPerson, MdPerson.party_id == EduStudent.party_id).where(
            EduStuLeagueApplication.status_code == 'volunteer_pending',
            EduStuLeagueApplication.interview_log_id.is_not(None),
            EduStuLeagueApplication.org_id == EduStudent.org_id, EduStudent.status_code == 'enrolled',
            EduStudent.deleted_at.is_(None), MdPerson.deleted_at.is_(None), MdPerson.user_id == user.user_id,
            or_(EduStudent.political_status.is_(None), EduStudent.political_status.not_in(('共青团员', '中共党员'))))
    scope = org_column_scope_condition(EduStudent.org_id, user, MOBILE_DRAFT_PERMISSION)
    return query.where(scope) if scope is not None else query


async def own_volunteer_applications(session, user):
    return (await session.exec(volunteer_sources(user))).all()


async def volunteer_visible(session, application_id, user):
    if MOBILE_DRAFT_PERMISSION not in user.permissions:
        return False
    return (await session.exec(volunteer_sources(user).where(EduStuLeagueApplication.id == application_id))).first() is not None


async def league_student_users(session, application):
    from app.modules.masterdata.models import MdPerson
    query = select(MdPerson.user_id).join(EduStudent, EduStudent.party_id == MdPerson.party_id).where(
        EduStudent.id == application.student_id, EduStudent.org_id == application.org_id,
        EduStudent.status_code == 'enrolled', EduStudent.deleted_at.is_(None),
        MdPerson.deleted_at.is_(None), MdPerson.user_id.is_not(None))
    users = (await session.exec(query)).all()
    return await notification_repository.active_user_ids(session, users)


async def application_for_interview(session, log_id):
    return (await session.exec(select(EduStuLeagueApplication).where(
        EduStuLeagueApplication.interview_log_id == log_id,
    ).with_for_update())).one_or_none()


async def interview_todo(session, application_id):
    return (await session.exec(select(SysTodo).where(
        SysTodo.dedup_key == f"education.league_interview:{application_id}",
    ).with_for_update())).one_or_none()


def legacy_stage_condition():
    """只识别旧顺序留下的中间状态，不回退新流程已交书/已收件记录。"""
    pending_interview = select(SysTodo.id).where(
        SysTodo.todo_type_key == "education.league_interview",
        SysTodo.source_id == EduStuLeagueApplication.id,
        SysTodo.org_id == EduStuLeagueApplication.org_id,
        SysTodo.status_code == "pending",
    ).exists()
    return or_(
        EduStuLeagueApplication.status_code == "interview_completed",
        and_(EduStuLeagueApplication.status_code == "volunteer_pending",
             EduStuLeagueApplication.interview_log_id.is_(None)),
        and_(EduStuLeagueApplication.status_code == "volunteer_submitted",
             or_(EduStuLeagueApplication.interview_log_id.is_(None), pending_interview)),
    )


async def legacy_stage_students(session):
    return (await session.exec(select(EduStudent.id).join(
        EduStuLeagueApplication, EduStuLeagueApplication.student_id == EduStudent.id).where(
            EduStuLeagueApplication.org_id == EduStudent.org_id,
            EduStudent.status_code == "enrolled", EduStudent.deleted_at.is_(None),
            or_(EduStudent.political_status.is_(None), EduStudent.political_status.not_in(("共青团员", "中共党员"))),
            legacy_stage_condition(),
        ).order_by(EduStudent.id).limit(100))).all()


async def lock_legacy_stage(session, student_id):
    student = (await session.exec(select(EduStudent).where(
        EduStudent.id == student_id, EduStudent.deleted_at.is_(None),
        EduStudent.status_code == "enrolled",
        or_(EduStudent.political_status.is_(None), EduStudent.political_status.not_in(("共青团员", "中共党员"))),
    ).with_for_update())).one_or_none()
    if not student:
        return None
    application = (await session.exec(select(EduStuLeagueApplication).where(
        EduStuLeagueApplication.student_id == student.id,
        EduStuLeagueApplication.org_id == student.org_id,
        legacy_stage_condition(),
    ).with_for_update())).one_or_none()
    return (student, application) if application else None


async def own_drafts(session, user):
    if user.party_id is None:
        return []
    statement = (
        select(EduStudent.student_no, EduStuLeagueApplication.application_draft,
               EduStuLeagueApplication.volunteer_draft, EduStudent.id, EduStudent.political_status,
               EduStuLeagueApplication.status_code, EduStuLeagueApplication.application_text,
               EduStuLeagueApplication.wf_instance_id,
               EduStuLeagueApplication.id)
        .select_from(EduStudent)
        .outerjoin(EduStuLeagueApplication, and_(
            EduStudent.id == EduStuLeagueApplication.student_id,
            EduStudent.org_id == EduStuLeagueApplication.org_id,
        ))
        .where(EduStudent.party_id == user.party_id, EduStudent.deleted_at.is_(None))
        .order_by(EduStudent.student_no, EduStudent.id)
    )
    org_scope = org_column_scope_condition(EduStudent.org_id, user, MOBILE_DRAFT_PERMISSION)
    if org_scope is not None:
        statement = statement.where(org_scope)
    return (await session.exec(statement)).all()

async def list_progress(session, user):
    statement = (
        select(EduStuLeagueApplication.student_id, EduStuLeagueApplication.status_code, EduStuLeagueApplication.wf_instance_id)
        .join(EduStudent, EduStudent.id == EduStuLeagueApplication.student_id)
        .where(
            EduStuLeagueApplication.org_id == EduStudent.org_id,
            EduStuLeagueApplication.status_code != "joined",
            EduStudent.status_code == "enrolled",
            *scoped_conditions(EduStudent, user, "student:list"),
        )
    )
    return (await session.exec(statement)).all()


async def get_progress(session, student_id, user, *, write=False, permission=None):
    scopes = scoped_conditions(EduStudent, user, "student:list")
    if permission:
        scopes.extend(scoped_conditions(EduStudent, user, permission))
    if write:
        scopes.extend(scoped_conditions(EduStudent, user, "student:update"))
    student_statement = select(EduStudent).where(
        EduStudent.id == student_id,
        *scopes,
    )
    if write:
        student_statement = student_statement.with_for_update()
    student = (await session.exec(student_statement)).one_or_none()
    if student is None:
        raise AppException("学生不存在或无权办理", 404)
    progress_statement = select(EduStuLeagueApplication).where(
        EduStuLeagueApplication.student_id == student.id,
    )
    progress = (await session.exec(progress_statement)).one_or_none()
    return student, progress


async def lock_progress(session, student_id, user, *, permission=None):
    return await get_progress(session, student_id, user, write=True, permission=permission)


def draft_generation_key(user, student_id, kind):
    return f"edu:league:draft:{user.tenant_id}:{user.tenant_schema}:{student_id}:{kind}"


async def acquire_draft_generation(user, student_id, kind, token):
    from app.integrations.redis_client import get_redis
    return await get_redis().set(draft_generation_key(user, student_id, kind), token, nx=True, ex=180)


async def release_draft_generation(user, student_id, kind, token):
    from app.integrations.redis_client import get_redis
    await get_redis().eval(
        "if redis.call('get', KEYS[1]) == ARGV[1] then return redis.call('del', KEYS[1]) else return 0 end",
        1, draft_generation_key(user, student_id, kind), token,
    )


async def notice_accounts(session, user, stages):
    from app.modules.masterdata.models import MdPerson
    member = EduStudent.political_status.in_(("共青团员", "中共党员"))
    conditions = []
    for stage in stages:
        if stage == "joined":
            conditions.append(member)
        elif stage == "not_applied":
            conditions.append(and_(~member | EduStudent.political_status.is_(None),
                or_(EduStuLeagueApplication.id.is_(None), EduStuLeagueApplication.status_code == stage)))
        else:
            conditions.append(and_(~member | EduStudent.political_status.is_(None),
                EduStuLeagueApplication.status_code == stage))
    query = (select(MdPerson.full_name, MdPerson.user_id).join(EduStudent, EduStudent.party_id == MdPerson.party_id)
        .outerjoin(EduStuLeagueApplication, and_(EduStuLeagueApplication.student_id == EduStudent.id,
            EduStuLeagueApplication.org_id == EduStudent.org_id))
        .where(EduStudent.status_code == "enrolled", MdPerson.deleted_at.is_(None),
            *scoped_conditions(EduStudent, user, "student:list"), or_(*conditions))
        .order_by(EduStudent.student_no, EduStudent.id))
    return (await session.exec(query)).all()


async def save_certificate_month(session, student_id, received_on, user):
    student, _ = await lock_progress(session, student_id, user)
    if student.political_status not in {"共青团员", "中共党员"}:
        raise AppException("仅团员可以登记团员证领取时间", 409)
    student.league_certificate_received_date = received_on.replace(day=1) if received_on else None
    from app.framework.db.models import utc_now
    student.updated_at, student.updated_by = utc_now(), user.user_id
    session.add(student)


async def lock_fee_notices(session):
    from app.framework.db.tenant import require_tenant_schema
    return bool((await session.exec(select(func.pg_try_advisory_xact_lock(
        func.hashtext(require_tenant_schema()), func.hashtext("education.league.fee_annual"),
    )))).one())


async def fee_notice_students(session, today):
    """租户后台任务：在籍团员及当日有效班级，仅供年度团费通知。"""
    from app.modules.masterdata.models import MdPerson
    from .models import EduClass, EduClassMember
    statement = (select(EduStudent, MdPerson.full_name, MdPerson.user_id, EduClass.id)
        .join(MdPerson, MdPerson.party_id == EduStudent.party_id)
        .outerjoin(EduClassMember, and_(EduClassMember.student_id == EduStudent.id,
            EduClassMember.org_id == EduStudent.org_id, EduClassMember.valid_from <= today,
            or_(EduClassMember.valid_to.is_(None), EduClassMember.valid_to > today)))
        .outerjoin(EduClass, and_(EduClass.id == EduClassMember.class_id,
            EduClass.org_id == EduStudent.org_id, EduClass.deleted_at.is_(None)))
        .where(EduStudent.deleted_at.is_(None), MdPerson.deleted_at.is_(None),
            EduStudent.is_active.is_(True), EduStudent.status_code == "enrolled",
            EduStudent.political_status == "共青团员"))
    return (await session.exec(statement)).all()


async def fee_head_teacher_users(session, class_id, org_id, today):
    """团费后台任务仅获取该生所属组织、班级的当日有效班主任。"""
    if class_id is None:
        return []
    from app.modules.masterdata.models import MdPerson
    from .models import EduClassHeadTeacher, EduTeacher
    statement = (select(MdPerson.user_id)
        .join(EduTeacher, EduTeacher.party_id == MdPerson.party_id)
        .join(EduClassHeadTeacher, EduClassHeadTeacher.teacher_id == EduTeacher.id)
        .where(EduClassHeadTeacher.class_id == class_id, EduClassHeadTeacher.org_id == org_id,
            EduTeacher.org_id == org_id, EduTeacher.deleted_at.is_(None), EduTeacher.is_active.is_(True),
            MdPerson.deleted_at.is_(None), MdPerson.user_id.is_not(None),
            EduClassHeadTeacher.valid_from <= today,
            or_(EduClassHeadTeacher.valid_to.is_(None), EduClassHeadTeacher.valid_to > today)))
    return (await session.exec(statement)).all()
