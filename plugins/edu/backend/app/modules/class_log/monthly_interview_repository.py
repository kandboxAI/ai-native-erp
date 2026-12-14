"""月度约谈读取契约：当前班主任、有效班级成员与班务日志授权范围的交集。"""
from sqlmodel import select
from datetime import timedelta

from app.auth.models import AuthTenant
from app.framework.db.tenant import require_tenant_schema
from app.modules.education.models import EduClass, EduClassHeadTeacher, EduTeacher, EduStudent
from app.modules.education.scope import _open
from app.modules.masterdata.models import MdPerson
from app.modules.todo.models import SysTodo, SysTodoAssignee
from app.modules.user_profile.models import SysUser
from .models import EduClassLog
from .repository import class_query, query
from .todo_repository import context_query
from .todo_types import MANUAL_MONTHLY_INTERVIEW, MONTHLY_INTERVIEW


def head_classes(user, day):
    return (select(EduClassHeadTeacher.class_id)
        .join(EduTeacher, EduTeacher.id == EduClassHeadTeacher.teacher_id)
        .where(EduTeacher.party_id == user.party_id, EduTeacher.is_active.is_(True),
            EduTeacher.deleted_at.is_(None), EduTeacher.org_id == EduClassHeadTeacher.org_id,
            _open(EduClassHeadTeacher, day)))


async def candidates(session, day):
    tenant = (await session.exec(select(AuthTenant).where(
        AuthTenant.schema_name == require_tenant_schema(), AuthTenant.is_active.is_(True)))).one()
    ids = (await session.exec(select(SysUser.auth_user_id)
        .join(MdPerson, MdPerson.user_id == SysUser.id)
        .join(EduTeacher, EduTeacher.party_id == MdPerson.party_id)
        .join(EduClassHeadTeacher, EduClassHeadTeacher.teacher_id == EduTeacher.id)
        .where(SysUser.is_active.is_(True), SysUser.deleted_at.is_(None),
            MdPerson.deleted_at.is_(None), EduTeacher.deleted_at.is_(None),
            EduTeacher.is_active.is_(True), _open(EduClassHeadTeacher, day)).distinct())).all()
    return [{"sub": str(auth_id), "tenant_id": str(tenant.id)} for auth_id in ids]


async def overdue(session, month_start):
    # 旧任务以次月零点为期限，新任务以当月最后一秒为期限。
    return (await session.exec(select(SysTodo).where(
        SysTodo.todo_type_key.in_([MONTHLY_INTERVIEW, MANUAL_MONTHLY_INTERVIEW]),
        SysTodo.status_code == "pending", SysTodo.due_at <= month_start,
    ).order_by(SysTodo.id).with_for_update())).all()


async def snapshot(session, user, day, end):
    stmt = context_query(user).where(EduClass.is_active.is_(True), EduStudent.is_active.is_(True),
        EduClass.id.in_(head_classes(user, day)),
        EduClass.id.in_(class_query(user, "class_log:create").with_only_columns(EduClass.id)),
        EduClass.id.in_(class_query(user, "class_log:detail").with_only_columns(EduClass.id)))
    contexts = {(cls.id, student.id): (student, cls, name) for student, cls, name in
                (await session.exec(stmt)).all()}
    student_ids = {sid for _, sid in contexts}
    org_ids = {cls.org_id for _, cls, _ in contexts.values()}
    # 沿用日志读取范围；只取本月已发生、未删除的学生访谈，不读取正文给模型。
    logs = (await session.exec(query(user, "class_log:detail").where(
        EduClassLog.student_id.in_(student_ids), EduClassLog.org_id.in_(org_ids),
        EduClassLog.log_type == "访谈", EduClassLog.date >= day.replace(day=1),
        EduClassLog.date <= day).order_by(EduClassLog.date, EduClassLog.id))).all()
    recorded = {(log.class_id, log.student_id): log for log in logs}
    existing = (await session.exec(select(SysTodo).where(
        SysTodo.todo_type_key == MONTHLY_INTERVIEW, SysTodo.source_id.in_(student_ids),
        SysTodo.org_id.in_(org_ids), SysTodo.due_at.in_([end, end - timedelta(seconds=1)])))).all()
    assigned = set((await session.exec(select(SysTodoAssignee.todo_id).where(
        SysTodoAssignee.todo_id.in_([todo.id for todo in existing]),
        SysTodoAssignee.user_id == user.user_id))).all())
    return contexts, recorded, existing, assigned
