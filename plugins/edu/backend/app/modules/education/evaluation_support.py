"""成绩、听评课、满意度共用的查询与工具（审计日志、人员姓名、字典标签、通知）。"""

from __future__ import annotations

import logging
from datetime import date
from typing import Any
from uuid import UUID

from sqlalchemy import false, or_
from sqlmodel import select
from sqlmodel.ext.asyncio.session import AsyncSession

from app.auth.schemas import AuthenticatedUser
from app.core.exceptions import AppException
from app.framework.datetime_local import format_display_datetime, local_now
from app.modules.dictionary.models import SysDict
from app.modules.dictionary_item.models import SysDictItem
from app.modules.masterdata.models import MdPerson
from app.modules.operation_log.models import AuditOperationLog
from app.modules.user_profile.models import SysUser

from .models import (
    EduClass,
    EduClassHeadTeacher,
    EduClassMember,
    EduCourse,
    EduCourseOffering,
    EduOfferingTeacher,
    EduStudent,
    EduTeacher,
    EduTerm,
)

logger = logging.getLogger(__name__)

MODULE_CODE = "education"


def alive(*models) -> list[Any]:
    """软删除表只取 deleted_at 为空的数据。"""
    return [model.deleted_at.is_(None) for model in models if hasattr(model, "deleted_at")]


def parse_uuid(value: str | UUID, label: str = "ID") -> UUID:
    if isinstance(value, UUID):
        return value
    try:
        return UUID(str(value))
    except (TypeError, ValueError) as exc:
        raise AppException(f"{label}格式不正确") from exc


def valid_on(model, day: date):
    """有效期（左闭右开语义按日）包含 day。"""
    return [model.valid_from <= day, or_(model.valid_to.is_(None), model.valid_to >= day)]


def overlaps(model, start: date, end: date):
    return [model.valid_from <= end, or_(model.valid_to.is_(None), model.valid_to >= start)]


def _fmt(value) -> str:
    """Decimal 去掉多余的 0：100.0 → 100，59.5 → 59.5。"""
    text = f"{value:f}"
    return text.rstrip("0").rstrip(".") if "." in text else text


def has_permission(user: AuthenticatedUser, permission: str) -> bool:
    return permission in (user.permissions or [])


class EvaluationRepositoryBase:
    """通用写入与基础查询；只有 Repository 访问数据库。"""

    async def add(self, session: AsyncSession, row):
        session.add(row)
        await session.flush()
        return row

    async def update(self, session: AsyncSession, row, data: dict[str, Any]):
        for key, value in data.items():
            setattr(row, key, value)
        session.add(row)
        await session.flush()
        return row

    async def add_audit(
        self,
        session: AsyncSession,
        *,
        org_id: UUID,
        actor_user_id: UUID | None,
        action_code: str,
        content: str,
        target_id: UUID | None,
        target_type_code: str | None = None,
    ) -> None:
        """写入通用审计（只追加）。"""
        session.add(
            AuditOperationLog(
                org_id=org_id,
                module_code=MODULE_CODE,
                action_code=action_code,
                target_type_code=target_type_code,
                target_id=target_id,
                actor_user_id=actor_user_id,
                content=content,
                created_by=actor_user_id,
            )
        )
        await session.flush()

    async def audits(
        self, session: AsyncSession, target_ids: list[UUID], *, business_only: bool = False,
    ) -> list[dict[str, Any]]:
        if not target_ids:
            return []
        statement = select(AuditOperationLog).where(
            AuditOperationLog.module_code == MODULE_CODE,
            AuditOperationLog.target_id.in_(target_ids),
        )
        if business_only:
            statement = statement.where(
                AuditOperationLog.request_method.is_(None),
                AuditOperationLog.request_path.is_(None),
                AuditOperationLog.action_code != "read",
            )
        rows = (
            await session.exec(
                statement.order_by(AuditOperationLog.created_at, AuditOperationLog.id)
            )
        ).all()
        names = await self.user_names(session, [row.actor_user_id for row in rows if row.actor_user_id])
        return [
            {
                "id": str(row.id),
                "target_id": str(row.target_id) if row.target_id else None,
                "action_code": row.action_code,
                "content": row.content,
                "actor_user_id": str(row.actor_user_id) if row.actor_user_id else None,
                "actor_name": names.get(row.actor_user_id) if row.actor_user_id else None,
                "created_at": format_display_datetime(row.created_at),
            }
            for row in rows
        ]

    async def has_audit(
        self, session: AsyncSession, *, target_id: UUID, actor_user_id: UUID, action_code: str
    ) -> bool:
        found = (
            await session.exec(
                select(AuditOperationLog.id).where(
                    AuditOperationLog.module_code == MODULE_CODE,
                    AuditOperationLog.target_id == target_id,
                    AuditOperationLog.actor_user_id == actor_user_id,
                    AuditOperationLog.action_code == action_code,
                ).limit(1)
            )
        ).first()
        return found is not None

    async def user_names(self, session: AsyncSession, user_ids: list[UUID]) -> dict[UUID, str]:
        ids = list({item for item in user_ids if item})
        if not ids:
            return {}
        rows = (
            await session.exec(
                select(SysUser.id, SysUser.display_name, MdPerson.full_name)
                .join(MdPerson, MdPerson.user_id == SysUser.id, isouter=True)
                .where(SysUser.id.in_(ids))
            )
        ).all()
        return {user_id: (full_name or display_name) for user_id, display_name, full_name in rows}

    async def person_names(self, session: AsyncSession, party_ids: list[UUID]) -> dict[UUID, str]:
        ids = list({item for item in party_ids if item})
        if not ids:
            return {}
        rows = (await session.exec(select(MdPerson.party_id, MdPerson.full_name).where(MdPerson.party_id.in_(ids)))).all()
        return dict(rows)

    async def party_user_ids(self, session: AsyncSession, party_ids: list[UUID]) -> dict[UUID, UUID]:
        ids = list({item for item in party_ids if item})
        if not ids:
            return {}
        rows = (
            await session.exec(
                select(MdPerson.party_id, MdPerson.user_id).where(MdPerson.party_id.in_(ids), MdPerson.user_id.is_not(None))
            )
        ).all()
        return dict(rows)

    async def teachers(self, session: AsyncSession, teacher_ids: list[UUID]) -> dict[UUID, dict[str, Any]]:
        ids = list({item for item in teacher_ids if item})
        if not ids:
            return {}
        rows = (
            await session.exec(
                select(EduTeacher, MdPerson.full_name, MdPerson.user_id)
                .join(MdPerson, MdPerson.party_id == EduTeacher.party_id, isouter=True)
                .where(EduTeacher.id.in_(ids))
            )
        ).all()
        return {
            teacher.id: {"teacher": teacher, "name": full_name or teacher.teacher_no, "user_id": user_id}
            for teacher, full_name, user_id in rows
        }

    async def teacher_ids_of_party(self, session: AsyncSession, party_id: UUID | None) -> list[UUID]:
        if party_id is None:
            return []
        rows = (await session.exec(select(EduTeacher.id).where(EduTeacher.party_id == party_id, *alive(EduTeacher)))).all()
        return list(rows)

    async def current_teacher(self, session: AsyncSession, user: AuthenticatedUser) -> EduTeacher | None:
        if user.party_id is None:
            return None
        return (
            await session.exec(
                select(EduTeacher)
                .where(EduTeacher.party_id == user.party_id, *alive(EduTeacher))
                .order_by(EduTeacher.created_at)
                .limit(1)
            )
        ).first()

    async def students_of_party(self, session: AsyncSession, party_id: UUID | None) -> list[EduStudent]:
        if party_id is None:
            return []
        return list((await session.exec(select(EduStudent).where(EduStudent.party_id == party_id, *alive(EduStudent)))).all())

    async def student_rows(self, session: AsyncSession, student_ids: list[UUID]) -> dict[UUID, dict[str, Any]]:
        ids = list({item for item in student_ids if item})
        if not ids:
            return {}
        rows = (
            await session.exec(
                select(EduStudent, MdPerson.full_name, MdPerson.user_id)
                .join(MdPerson, MdPerson.party_id == EduStudent.party_id, isouter=True)
                .where(EduStudent.id.in_(ids))
            )
        ).all()
        return {
            student.id: {"student": student, "student_no": student.student_no, "name": full_name or student.student_no, "user_id": user_id}
            for student, full_name, user_id in rows
        }

    async def class_member_student_ids(
        self, session: AsyncSession, class_id: UUID, start: date, end: date
    ) -> list[UUID]:
        rows = (
            await session.exec(
                select(EduClassMember.student_id)
                .join(EduStudent, EduStudent.id == EduClassMember.student_id)
                .where(EduClassMember.class_id == class_id, *overlaps(EduClassMember, start, end), *alive(EduClassMember, EduStudent))
                .order_by(EduStudent.student_no)
            )
        ).all()
        return list(dict.fromkeys(rows))

    async def current_class_ids_of_students(self, session: AsyncSession, student_ids: list[UUID], day: date) -> list[UUID]:
        if not student_ids:
            return []
        rows = (
            await session.exec(
                select(EduClassMember.class_id).where(
                    EduClassMember.student_id.in_(student_ids), *valid_on(EduClassMember, day), *alive(EduClassMember)
                )
            )
        ).all()
        return list(dict.fromkeys(rows))

    async def dict_labels(self, session: AsyncSession, dict_code: str, *, active_only: bool = False) -> list[tuple[str, str]]:
        statement = (
            select(SysDictItem.item_code, SysDictItem.item_name)
            .join(SysDict, SysDict.id == SysDictItem.dict_id)
            .where(SysDict.dict_code == dict_code, *alive(SysDict, SysDictItem))
            .order_by(SysDictItem.sort_no, SysDictItem.item_code)
        )
        if active_only:
            statement = statement.where(SysDictItem.is_active.is_(True))
        return list((await session.exec(statement)).all())

    async def classes(self, session: AsyncSession, class_ids: list[UUID]) -> dict[UUID, EduClass]:
        ids = list({item for item in class_ids if item})
        if not ids:
            return {}
        return {row.id: row for row in (await session.exec(select(EduClass).where(EduClass.id.in_(ids)))).all()}

    async def courses(self, session: AsyncSession, course_ids: list[UUID]) -> dict[UUID, EduCourse]:
        ids = list({item for item in course_ids if item})
        if not ids:
            return {}
        return {row.id: row for row in (await session.exec(select(EduCourse).where(EduCourse.id.in_(ids)))).all()}

    async def terms(self, session: AsyncSession, term_ids: list[UUID]) -> dict[UUID, EduTerm]:
        ids = list({item for item in term_ids if item})
        if not ids:
            return {}
        return {row.id: row for row in (await session.exec(select(EduTerm).where(EduTerm.id.in_(ids)))).all()}

    async def offerings(self, session: AsyncSession, offering_ids: list[UUID]) -> dict[UUID, EduCourseOffering]:
        ids = list({item for item in offering_ids if item})
        if not ids:
            return {}
        return {row.id: row for row in (await session.exec(select(EduCourseOffering).where(EduCourseOffering.id.in_(ids)))).all()}

    async def offering_teacher_ids(self, session: AsyncSession, offering_ids: list[UUID]) -> dict[UUID, list[tuple[UUID, str]]]:
        """开课计划的任课教师（含角色），按主讲在前排序。"""
        ids = list({item for item in offering_ids if item})
        if not ids:
            return {}
        rows = (
            await session.exec(
                select(EduOfferingTeacher)
                .where(EduOfferingTeacher.offering_id.in_(ids), *alive(EduOfferingTeacher))
                .order_by(EduOfferingTeacher.teacher_role_code.desc(), EduOfferingTeacher.valid_from.desc())
            )
        ).all()
        result: dict[UUID, list[tuple[UUID, str]]] = {}
        for row in rows:
            result.setdefault(row.offering_id, []).append((row.teacher_id, row.teacher_role_code))
        # lead 排在 assistant 之前
        for key, items in result.items():
            result[key] = sorted(items, key=lambda item: 0 if item[1] == "lead" else 1)
        return result


def teacher_party_condition(column, user: AuthenticatedUser):
    """column（edu_teacher.id 外键列）属于当前用户的教师身份。"""
    if user.party_id is None:
        return false()
    return column.in_(select(EduTeacher.id).where(EduTeacher.party_id == user.party_id))


def head_teacher_class_ids_subquery(user: AuthenticatedUser):
    today = local_now().date()
    return select(EduClassHeadTeacher.class_id).where(
        EduClassHeadTeacher.teacher_id.in_(select(EduTeacher.id).where(EduTeacher.party_id == user.party_id)),
        *valid_on(EduClassHeadTeacher, today),
    )


def taught_offering_ids_subquery(user: AuthenticatedUser):
    return select(EduOfferingTeacher.offering_id).where(
        EduOfferingTeacher.teacher_id.in_(select(EduTeacher.id).where(EduTeacher.party_id == user.party_id)),
        *alive(EduOfferingTeacher),
    )


async def notify(
    session: AsyncSession,
    *,
    scene_code: str,
    business_type: str,
    business_id: UUID,
    event_key: str,
    org_id: UUID | None,
    payload: dict[str, Any],
    recipients: dict[str, list[UUID]] | None = None,
    created_by: UUID | None = None,
) -> Any:
    """发送通知中心场景通知（app.modules.notification_center.service.notify）。

    recipients 为 {actor_key: [sys_user.id]}，对应场景路由中的 actor；按权限路由的场景不需要传。
    event_key 以场景标识开头，全局唯一。通知失败不影响业务事务（在保存点中执行）。
    """
    try:
        from app.modules.notification_center.service import notify as notification_notify
    except Exception:  # noqa: BLE001
        logger.warning("notification center unavailable, skip scene %s", scene_code, exc_info=True)
        return None
    try:
        async with session.begin_nested():
            return await notification_notify(
                session,
                scene_key=scene_code,
                actors={key: [item for item in value if item] for key, value in (recipients or {}).items()},
                business_type_code=business_type,
                business_id=business_id,
                payload=payload,
                org_id=org_id,
                event_key=event_key,
                source_module_code=MODULE_CODE,
                created_by=created_by,
            )
    except Exception:  # noqa: BLE001
        logger.warning("publish notification failed: %s", scene_code, exc_info=True)
        return None


__all__ = [
    "EvaluationRepositoryBase",
    "_fmt",
    "alive",
    "has_permission",
    "head_teacher_class_ids_subquery",
    "notify",
    "overlaps",
    "parse_uuid",
    "taught_offering_ids_subquery",
    "teacher_party_condition",
    "valid_on",
]
