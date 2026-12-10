"""学生请假数据访问，以及按关系数据（班主任任职、监护关系、学生本人）判断可见范围与申请身份。"""

from __future__ import annotations

from datetime import date, datetime, timedelta
from typing import Any
from uuid import UUID

from sqlalchemy import and_, desc, func, or_, select
from sqlmodel.ext.asyncio.session import AsyncSession

from app.auth.schemas import AuthenticatedUser
from app.auth.scope_filters import register_related_scope, table_scope_condition, resolve_effective_data_scope
from app.framework.datetime_local import local_now
from app.modules.dictionary.models import SysDict
from app.modules.dictionary_item.models import SysDictItem
from app.modules.education.models import (
    EduClass,
    EduClassHeadTeacher,
    EduClassMember,
    EduGuardian,
    EduStudent,
    EduStudentGuardian,
    EduTeacher,
)
from app.modules.masterdata.models import MdPerson
from app.modules.user_profile.models import SysUser
from app.modules.permission.models import SysPermission
from app.modules.role.models import SysRole
from app.modules.role_permission.models import SysRolePermission
from app.modules.user_role.models import SysUserRole
from app.modules.workflow.models import WfTask
from app.modules.workflow.runtime.approvable import pending_instance_ids_for_user

from .models import EduLeaveRequest
from .schemas import StudentLeaveListQuery


def _valid_on(model, day: date):
    """有效期左闭右开：valid_from <= day < valid_to（valid_to 为空表示至今有效）。"""
    return and_(model.valid_from <= day, or_(model.valid_to.is_(None), model.valid_to > day))


def _today() -> date:
    return local_now().date()


def _current_class_id(day: date):
    """每个学生只选一个当前班级，重叠记录优先取最近生效的一条。"""
    return (
        select(EduClassMember.class_id)
        .join(EduClass, EduClass.id == EduClassMember.class_id)
        .where(
            EduClassMember.student_id == EduStudent.id,
            EduClassMember.org_id == EduStudent.org_id,
            EduClass.org_id == EduStudent.org_id,
            EduClass.deleted_at.is_(None),
            _valid_on(EduClassMember, day),
        )
        .order_by(EduClassMember.valid_from.desc(), EduClassMember.id.desc())
        .limit(1)
        .correlate(EduStudent)
        .scalar_subquery()
    )


# ───────── 关系子查询 ─────────
def person_party_ids_of_user(user_id: UUID):
    return select(MdPerson.party_id).where(MdPerson.user_id == user_id, MdPerson.deleted_at.is_(None))


def head_teacher_class_ids(user_id: UUID, day: date | None = None):
    """用户当前担任班主任的班级。"""
    day = day or _today()
    return (
        select(EduClassHeadTeacher.class_id)
        .join(EduTeacher, EduTeacher.id == EduClassHeadTeacher.teacher_id)
        .where(
            EduTeacher.party_id.in_(person_party_ids_of_user(user_id)),
            EduTeacher.deleted_at.is_(None),
            _valid_on(EduClassHeadTeacher, day),
        )
    )


def current_member_student_ids(class_ids_subquery, day: date | None = None):
    day = day or _today()
    return select(EduClassMember.student_id).where(EduClassMember.class_id.in_(class_ids_subquery), _valid_on(EduClassMember, day))


def guardian_student_ids(user_id: UUID, day: date | None = None):
    """用户有有效监护关系的学生（在校身份）。"""
    day = day or _today()
    ward_parties = (
        select(EduStudentGuardian.student_party_id)
        .join(EduGuardian, EduGuardian.id == EduStudentGuardian.guardian_id)
        .where(
            EduGuardian.party_id.in_(person_party_ids_of_user(user_id)),
            EduGuardian.deleted_at.is_(None),
            _valid_on(EduStudentGuardian, day),
        )
    )
    return select(EduStudent.id).where(EduStudent.party_id.in_(ward_parties), EduStudent.deleted_at.is_(None))


def self_student_ids(user_id: UUID):
    return select(EduStudent.id).where(EduStudent.party_id.in_(person_party_ids_of_user(user_id)), EduStudent.deleted_at.is_(None))


def related_leave_condition(table, current_user: AuthenticatedUser):
    """数据范围 related：本人申请的、本人是当前班主任的班级（请假时班级或学生当前班级）、本人监护的学生、本人。"""
    user_id = current_user.user_id
    my_classes = head_teacher_class_ids(user_id)
    return or_(
        table.applicant_user_id == user_id,
        table.class_id.in_(my_classes),
        table.student_id.in_(current_member_student_ids(head_teacher_class_ids(user_id))),
        table.student_id.in_(guardian_student_ids(user_id)),
        table.student_id.in_(self_student_ids(user_id)),
    )


register_related_scope("edu_att_leave_request", related_leave_condition)


class StudentLeaveRepository:
    async def is_student_account(self, session, student_id: UUID, user_id: UUID) -> bool:
        return (await session.exec(self_student_ids(user_id).where(EduStudent.id == student_id))).scalar_one_or_none() is not None

    async def overdue_returns(self, session, now):
        statement = select(EduLeaveRequest, MdPerson.user_id, MdPerson.full_name).join(
            EduStudent, EduStudent.id == EduLeaveRequest.student_id
        ).join(MdPerson, MdPerson.party_id == EduStudent.party_id).where(
            EduStudent.deleted_at.is_(None),
            EduStudent.org_id == EduLeaveRequest.org_id, MdPerson.deleted_at.is_(None),
            EduLeaveRequest.leave_scope_code == "off_campus",
            EduLeaveRequest.status_code == "approved", EduLeaveRequest.to_at <= now,
            or_(EduLeaveRequest.return_reminder_closed_at.is_(None),
                EduLeaveRequest.return_reminder_due_at_snapshot != EduLeaveRequest.to_at),
        ).with_for_update(of=EduLeaveRequest, skip_locked=True)
        return (await session.exec(statement)).all()

    async def return_followup_teachers(self, session, leave, day):
        klass = await self.current_class(session, leave.student_id, day)
        if klass is None or klass.org_id != leave.org_id or klass.deleted_at is not None or not klass.is_active:
            return []
        statement = select(MdPerson.user_id).join(EduTeacher, EduTeacher.party_id == MdPerson.party_id).join(
            EduClassHeadTeacher, EduClassHeadTeacher.teacher_id == EduTeacher.id,
        ).where(EduClassHeadTeacher.class_id == klass.id, EduClassHeadTeacher.org_id == leave.org_id,
            _valid_on(EduClassHeadTeacher, day), EduTeacher.org_id == leave.org_id,
            EduTeacher.is_active.is_(True), EduTeacher.deleted_at.is_(None),
            MdPerson.deleted_at.is_(None), MdPerson.user_id.is_not(None))
        return (await session.exec(statement)).scalars().all()

    def return_followup_sources(self, user, now):
        conditions = [self._scope(user, action) for action in ("detail", "return")]
        return select(EduLeaveRequest.id).where(
            EduLeaveRequest.leave_scope_code == "off_campus", EduLeaveRequest.status_code == "approved",
            EduLeaveRequest.returned_at.is_(None), EduLeaveRequest.to_at <= now,
            EduLeaveRequest.return_reminder_due_at_snapshot == EduLeaveRequest.to_at,
            EduLeaveRequest.return_reminder_closed_at.is_(None),
            or_(EduLeaveRequest.return_reminder_count >= 3, EduLeaveRequest.to_at <= now - timedelta(hours=3)),
            *(condition for condition in conditions if condition is not None),
        )

    async def return_followup_pending_rows(self, session, source_ids, excluded):
        return (await session.exec(select(EduLeaveRequest).where(
            EduLeaveRequest.id.in_(source_ids), EduLeaveRequest.id.not_in(excluded),
        ).order_by(EduLeaveRequest.id).with_for_update(skip_locked=True))).scalars().all()

    async def return_related_users(self, session, leave, day):
        """仅通知同校当前有效监护人及学生当前班级的在任班主任。"""
        parents = select(MdPerson.user_id).join(EduGuardian, EduGuardian.party_id == MdPerson.party_id).join(
            EduStudentGuardian, EduStudentGuardian.guardian_id == EduGuardian.id).join(
            EduStudent, EduStudent.party_id == EduStudentGuardian.student_party_id).where(
                EduStudent.id == leave.student_id, EduStudent.org_id == leave.org_id,
                EduStudent.deleted_at.is_(None), EduGuardian.org_id == leave.org_id,
                EduStudentGuardian.org_id == leave.org_id, EduGuardian.deleted_at.is_(None),
                MdPerson.deleted_at.is_(None), MdPerson.user_id.is_not(None), _valid_on(EduStudentGuardian, day))
        klass = select(EduClass.id).select_from(EduStudent).join(
            EduClass, EduClass.id == _current_class_id(day)).where(
                EduStudent.id == leave.student_id, EduStudent.org_id == leave.org_id,
                EduStudent.deleted_at.is_(None), EduClass.org_id == leave.org_id)
        teachers = select(MdPerson.user_id).join(EduTeacher, EduTeacher.party_id == MdPerson.party_id).join(
            EduClassHeadTeacher, EduClassHeadTeacher.teacher_id == EduTeacher.id).where(
                EduClassHeadTeacher.class_id.in_(klass), EduClassHeadTeacher.org_id == leave.org_id,
                EduTeacher.org_id == leave.org_id, EduTeacher.deleted_at.is_(None), EduTeacher.is_active.is_(True),
                MdPerson.deleted_at.is_(None), MdPerson.user_id.is_not(None), _valid_on(EduClassHeadTeacher, day))
        return set((await session.exec(parents.union(teachers))).scalars().all())

    async def return_staff_candidates(self, session, org_id):
        """实际获授学生科审批职责的账号；不因内置管理员全权限而自动通知。"""
        from app.modules.notification_center.repository import repository as notifications
        query = select(SysUserRole.user_id).join(SysRole, SysRole.id == SysUserRole.role_id).join(
            SysRolePermission, SysRolePermission.role_id == SysRole.id).join(
            SysPermission, SysPermission.id == SysRolePermission.permission_id).where(
                SysRole.is_builtin.is_(False), SysRole.is_active.is_(True), SysRole.deleted_at.is_(None),
                SysPermission.permission_key == 'leave:approve', SysPermission.is_active.is_(True),
                SysPermission.deleted_at.is_(None))
        ids = (await session.exec(query)).scalars().all()
        return await notifications.active_user_ids(session, ids, org_id)

    async def return_staff_can_view(self, session, leave, user):
        required = ('student_leave:detail', 'leave:approve')
        if not all(key in user.permissions for key in required):
            return False
        # all 范围返回 None，不能作为 WHERE NULL 条件。
        conditions = [table_scope_condition(EduLeaveRequest, user, key) for key in required]
        query = select(EduLeaveRequest.id).where(EduLeaveRequest.id == leave.id,
            *(condition for condition in conditions if condition is not None))
        return (await session.exec(query)).scalar_one_or_none() is not None
    permission_prefix = "student_leave"

    def _scope(self, current_user: AuthenticatedUser, action: str):
        key = f"{self.permission_prefix}:{action}"
        scope = table_scope_condition(EduLeaveRequest, current_user, key)
        if action in {"list", "detail"} and resolve_effective_data_scope(current_user, key) == "self":
            # 请假属于被请假的学生；家长/老师代发起不改变学生本人的读取权。
            own_student = EduLeaveRequest.student_id.in_(self_student_ids(current_user.user_id))
            org_scope = table_scope_condition(EduLeaveRequest, current_user, key, data_scope="organization")
            return or_(scope, and_(own_student, org_scope) if org_scope is not None else own_student)
        return scope

    # ───────── 主数据 ─────────
    async def get_student(self, session: AsyncSession, student_id: UUID) -> EduStudent | None:
        row = await session.get(EduStudent, student_id)
        return row if row is not None and row.deleted_at is None else None

    async def get_student_by_no(self, session: AsyncSession, student_no: str) -> EduStudent | None:
        stmt = select(EduStudent).where(EduStudent.student_no == student_no, EduStudent.deleted_at.is_(None))
        return (await session.exec(stmt)).scalars().first()

    async def current_class(self, session: AsyncSession, student_id: UUID, day: date | None = None) -> EduClass | None:
        stmt = (
            select(EduClass)
            .select_from(EduStudent)
            .join(EduClass, EduClass.id == _current_class_id(day or _today()))
            .where(EduStudent.id == student_id, EduStudent.deleted_at.is_(None))
        )
        return (await session.exec(stmt)).scalars().first()

    async def head_teacher_user_ids(self, session: AsyncSession, class_id: UUID, day: date | None = None) -> list[UUID]:
        """班级当前班主任对应的租户内用户（有账号的才算）。"""
        stmt = (
            select(MdPerson.user_id)
            .join(EduTeacher, EduTeacher.party_id == MdPerson.party_id)
            .join(EduClassHeadTeacher, EduClassHeadTeacher.teacher_id == EduTeacher.id)
            .where(
                EduClassHeadTeacher.class_id == class_id,
                _valid_on(EduClassHeadTeacher, day or _today()),
                EduTeacher.deleted_at.is_(None),
                MdPerson.user_id.is_not(None),
                MdPerson.deleted_at.is_(None),
            )
        )
        return list(dict.fromkeys(uid for uid in (await session.exec(stmt)).scalars().all() if uid))

    async def applicant_relations(self, session: AsyncSession, user_id: UUID, student: EduStudent, class_id: UUID) -> set[str]:
        """当前用户与学生的关系：homeroom（当前班主任）、parent（监护人）、student（本人）。"""
        relations: set[str] = set()
        if user_id in await self.head_teacher_user_ids(session, class_id):
            relations.add("homeroom")
        if student.id in set((await session.exec(guardian_student_ids(user_id))).scalars().all()):
            relations.add("parent")
        if student.id in set((await session.exec(self_student_ids(user_id))).scalars().all()):
            relations.add("student")
        return relations

    async def selectable_students(
        self,
        session: AsyncSession,
        current_user: AuthenticatedUser,
        *,
        keyword: str | None,
        limit: int,
    ) -> list[dict[str, Any]]:
        """仅返回本人、有效监护关系的子女和当前所带班级的学生；代请假权限不扩大范围。"""
        day = _today()
        user_id = current_user.user_id
        is_homeroom = EduClass.id.in_(head_teacher_class_ids(user_id, day))
        stmt = (
            select(EduStudent.id, EduStudent.student_no, MdPerson.full_name, EduClass.id, EduClass.class_name,
                   is_homeroom.label("is_homeroom"))
            .select_from(EduStudent)
            .join(MdPerson, MdPerson.party_id == EduStudent.party_id)
            .join(EduClass, EduClass.id == _current_class_id(day))
            .where(EduStudent.deleted_at.is_(None), MdPerson.deleted_at.is_(None))
        )
        # 代请假沿用实际关系，不能凭权限键扩大到组织内全部学生。
        stmt = stmt.where(
            or_(
                EduStudent.id.in_(self_student_ids(user_id)),
                EduStudent.id.in_(guardian_student_ids(user_id)),
                is_homeroom,
            )
        )
        if keyword and keyword.strip():
            kw = f"%{keyword.strip()}%"
            stmt = stmt.where(or_(EduStudent.student_no.ilike(kw), MdPerson.full_name.ilike(kw)))
        rows = (await session.exec(stmt.order_by(is_homeroom.desc(), EduStudent.student_no, EduStudent.id)
            .limit(min(max(limit, 1), 100)))).all()
        return [
            {"id": str(sid), "student_no": no, "student_name": name, "class_id": str(cid), "class_name": cname,
             "is_homeroom": homeroom}
            for sid, no, name, cid, cname, homeroom in rows
        ]

    # ───────── 请假单 ─────────
    async def next_request_no(self, session: AsyncSession) -> str:
        prefix = f"LV-{local_now().strftime('%Y%m%d')}-"
        stmt = select(func.count()).select_from(EduLeaveRequest).where(EduLeaveRequest.request_no.like(f"{prefix}%"))
        total = int((await session.exec(stmt)).scalar_one() or 0)
        return f"{prefix}{total + 1:03d}"

    async def get_by_request_no(self, session: AsyncSession, request_no: str) -> EduLeaveRequest | None:
        stmt = select(EduLeaveRequest).where(EduLeaveRequest.request_no == request_no)
        return (await session.exec(stmt)).scalars().first()

    async def get(self, session: AsyncSession, leave_id: UUID, *, for_update: bool = False) -> EduLeaveRequest | None:
        stmt = select(EduLeaveRequest).where(EduLeaveRequest.id == leave_id)
        if for_update:
            stmt = stmt.with_for_update()
        return (await session.exec(stmt)).scalars().first()

    async def get_scoped(self, session: AsyncSession, leave_id: UUID, current_user: AuthenticatedUser, action: str = "detail", *, for_update: bool = False) -> EduLeaveRequest | None:
        stmt = select(EduLeaveRequest).where(EduLeaveRequest.id == leave_id)
        scope = self._scope(current_user, action)
        if scope is not None:
            stmt = stmt.where(scope)
        if for_update:
            stmt = stmt.with_for_update()
        return (await session.exec(stmt)).scalars().first()

    async def add(self, session: AsyncSession, row: EduLeaveRequest) -> EduLeaveRequest:
        session.add(row)
        await session.flush()
        return row

    def _list_statement(self, params: StudentLeaveListQuery, current_user: AuthenticatedUser):
        stmt = select(EduLeaveRequest, EduStudent.student_no, MdPerson.full_name, SysUser.display_name).outerjoin(
            EduStudent, EduStudent.id == EduLeaveRequest.student_id
        ).outerjoin(MdPerson, MdPerson.party_id == EduStudent.party_id).outerjoin(
            SysUser, SysUser.id == EduLeaveRequest.applicant_user_id
        )
        if params.mine_pending:
            # 待我审批：只看审批流中待我办理的单据，不受列表数据范围限制（我已是审批候选人）
            stmt = stmt.where(EduLeaveRequest.wf_instance_id.in_(pending_instance_ids_for_user(current_user.user_id)))
        else:
            scope = self._scope(current_user, "list")
            if scope is not None:
                stmt = stmt.where(scope)
        for column in ("status_code", "leave_type_code", "applicant_type_code", "class_id", "student_id"):
            value = getattr(params, column)
            if value is not None:
                stmt = stmt.where(getattr(EduLeaveRequest, column) == value)
        if params.keyword:
            kw = f"%{params.keyword.strip()}%"
            stmt = stmt.where(
                or_(
                    EduLeaveRequest.request_no.ilike(kw),
                    EduLeaveRequest.class_name_snapshot.ilike(kw),
                    EduLeaveRequest.reason.ilike(kw),
                    EduStudent.student_no.ilike(kw),
                    MdPerson.full_name.ilike(kw),
                )
            )
        return stmt

    async def list(
        self, session: AsyncSession, params: StudentLeaveListQuery, current_user: AuthenticatedUser
    ) -> tuple[list[tuple[EduLeaveRequest, str | None, str | None, str | None]], int]:
        stmt = self._list_statement(params, current_user)
        total = int((await session.exec(select(func.count()).select_from(stmt.subquery()))).scalar_one() or 0)
        rows = (
            await session.exec(
                stmt.order_by(desc(EduLeaveRequest.created_at), desc(EduLeaveRequest.id))
                .offset((params.page - 1) * params.page_size).limit(params.page_size)
            )
        ).all()
        return [(row[0], row[1], row[2], row[3]) for row in rows], total

    async def analysis_history_count(self, session, row, user):
        from datetime import timedelta
        # 仅统计当前操作者可见、同学校同学生、提交时间在本次之前30天内的有效申请。
        stmt = select(func.count()).select_from(EduLeaveRequest).where(
            EduLeaveRequest.student_id == row.student_id, EduLeaveRequest.org_id == row.org_id,
            EduLeaveRequest.id != row.id, EduLeaveRequest.created_at >= row.created_at-timedelta(days=30),
            EduLeaveRequest.created_at <= row.created_at,
            EduLeaveRequest.status_code.in_(["submitted", "approved", "returned"]))
        scope = self._scope(user, "detail")
        if scope is not None:
            stmt = stmt.where(scope)
        return int((await session.exec(stmt)).scalar_one())

    async def display_info(self, session: AsyncSession, row: EduLeaveRequest) -> dict[str, Any]:
        student = await session.get(EduStudent, row.student_id)
        person = await session.get(MdPerson, student.party_id) if student else None
        applicant = await session.get(SysUser, row.applicant_user_id)
        return {
            "student_no": student.student_no if student else None,
            "student_name": person.full_name if person else None,
            "applicant_name": applicant.display_name if applicant else None,
        }

    async def pending_task_names(self, session: AsyncSession, instance_ids: list[UUID]) -> dict[UUID, str]:
        if not instance_ids:
            return {}
        stmt = select(WfTask.instance_id, WfTask.task_name).where(WfTask.instance_id.in_(instance_ids), WfTask.status_code == "pending")
        return {instance_id: name for instance_id, name in (await session.exec(stmt)).all()}

    async def dict_labels(self, session: AsyncSession, dict_code: str) -> dict[str, str]:
        stmt = (
            select(SysDictItem.item_code, SysDictItem.item_name)
            .join(SysDict, SysDict.id == SysDictItem.dict_id)
            .where(SysDict.dict_code == dict_code, SysDictItem.deleted_at.is_(None))
        )
        return dict((await session.exec(stmt)).all())

    async def valid_leave_type(self, session: AsyncSession, code: str) -> bool:
        stmt = (
            select(SysDictItem.id)
            .join(SysDict, SysDict.id == SysDictItem.dict_id)
            .where(
                SysDict.dict_code == "edu_leave_type",
                SysDictItem.item_code == code,
                SysDictItem.is_active.is_(True),
                SysDictItem.deleted_at.is_(None),
            )
        )
        return (await session.exec(stmt)).first() is not None


def touch(row: EduLeaveRequest, user_id: UUID | None, now: datetime | None = None) -> None:
    row.updated_at = now or local_now()
    row.updated_by = user_id


repository = StudentLeaveRepository()
