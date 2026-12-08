"""教师本人排课设置的受限写入，沿用现有 CRUD 与事务能力。"""
from sqlalchemy import and_
from sqlmodel import select

from app.auth.scope_filters import ensure_org_access, org_column_scope_condition, scoped_conditions
from app.core.exceptions import AppException
from .models import EduTeacher, EduTerm, EduTimeSlot
from .repository import EduCrudRepository
from .scope import my_teacher_ids

from .teacher_scheduling_permissions import MANAGE


class OwnSchedulingRepository(EduCrudRepository):
    def _permission_code(self, action):
        return MANAGE

    def _scope_condition(self, user, action=None):
        conditions = [self.table_model.teacher_id.in_(my_teacher_ids(user))]
        org = org_column_scope_condition(self.table_model.org_id, user, MANAGE)
        if org is not None:
            conditions.append(org)
        return and_(*conditions)

    async def _normalize_payload_for_scope(self, session, payload, current_user, **kwargs):
        # 本人按教师身份识别，不能因权限设为 self 而改写原记录的创建人。
        data = {key: value for key, value in payload.items() if key in self.writable_columns}
        data["org_id"] = ensure_org_access(current_user, data.get("org_id"), MANAGE)
        return data


def own_repository(spec):
    return OwnSchedulingRepository(table_model=spec.table, item_model=spec.repository.item_model,
        writable_columns=spec.repository.writable_columns, searchable_columns=[],
        scope_resource="education:teacher-scheduling")


async def editable_own(session, repo, item_id, user):
    return (await session.exec(repo._scoped_detail_statement(
        str(item_id), user, action="update", for_update=True))).one_or_none()


async def own_teacher(session, user, teacher_id):
    conditions = scoped_conditions(EduTeacher, user, MANAGE, data_scope="related")
    org = org_column_scope_condition(EduTeacher.org_id, user, MANAGE)
    if org is not None:
        conditions.append(org)
    teacher = (await session.exec(select(EduTeacher).where(
        EduTeacher.id == teacher_id, EduTeacher.is_active.is_(True), *conditions,
    ))).one_or_none()
    if teacher is None:
        raise AppException("只能维护本人且在授权机构内的教师排课设置，请核对教师资料的账号关联与机构归属", 403)
    return teacher


async def validate_calendar(session, values, org_id, user):
    for field, table, label in (("term_id", EduTerm, "学期"), ("time_slot_id", EduTimeSlot, "节次")):
        row = (await session.exec(select(table.id).where(
            table.id == values[field], table.org_id == org_id, table.is_active.is_(True),
            *scoped_conditions(table, user, MANAGE, data_scope="organization"),
        ))).first()
        if row is None:
            raise AppException(f"所选{label}不存在、已停用或不属于本人教师所在机构", 409)
