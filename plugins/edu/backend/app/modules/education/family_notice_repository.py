"""家校回执的范围查询及联系任务持久化。

跨模块读取仅限已授权通知的场景、内容、收件人回执和业务关联；不返回渠道账号或报文。
通知、收件人和投递日志的写入由通知中心公开 Service 完成。
"""

from uuid import UUID

from sqlalchemy import String, cast, func, or_
from sqlmodel import select

from app.auth.scope_filters import register_related_scope, scoped_conditions
from app.modules.masterdata.models import MdPerson
from app.modules.notification_center.models import NtfNotification, NtfRecipient, NtfScene

from .family_contact_models import EduFamilyContact
from .models import (
    EduClass, EduClassHeadTeacher, EduClassMember, EduCourseOffering,
    EduOfferingTeacher, EduScheduleEntry, EduTeacher,
)
from .notification_family_scenes import CONFIRM_SCENES, RECEIPT_SCENES, SAFETY_NOTICE_SCENE
from .scope import _open, head_teacher_class_ids


def _related_family_notice(table, user):
    """只开放本班家校通知和本人负责的联系任务，不扩大其他通知的范围。"""
    class_ids = select(cast(EduClass.id, String)).where(
        EduClass.id.in_(head_teacher_class_ids(user)),
        EduClass.org_id == table.org_id,
        EduClass.deleted_at.is_(None),
    )
    assigned_task = select(EduFamilyContact.id).where(
        EduFamilyContact.notification_id == table.id,
        EduFamilyContact.org_id == table.org_id,
        EduFamilyContact.assignee_user_id == user.user_id,
        EduFamilyContact.deleted_at.is_(None),
    ).exists()
    # 使用已有通知上下文识别班级；转出班主任不再因历史 payload 获得权限。
    # 已关闭任务仍允许原负责人查看结果；关闭/补发动作继续单独校验权限。
    return table.scene_id.in_(
        select(NtfScene.id).where(
            NtfScene.scene_key.in_(RECEIPT_SCENES), NtfScene.deleted_at.is_(None),
        )
    ) & or_(table.payload["class_id"].as_string().in_(class_ids), assigned_task)


register_related_scope(NtfNotification.__tablename__, _related_family_notice)


def receipt_conditions(user, permission="notification_center:list"):
    from .safety_notice_repository import VIEW, PUBLISH, MANAGE, visible_notification_ids
    if permission == "notification_center:list" and permission not in user.permissions:
        return [NtfScene.scene_key == SAFETY_NOTICE_SCENE, NtfScene.deleted_at.is_(None),
                *scoped_conditions(NtfNotification, user), NtfNotification.id.in_(visible_notification_ids(user))]
    conditions = [
        NtfScene.scene_key.in_(RECEIPT_SCENES),
        NtfScene.deleted_at.is_(None),
        *scoped_conditions(NtfNotification, user, permission),
    ]
    if (VIEW in user.permissions or PUBLISH in user.permissions) and MANAGE not in user.permissions:
        conditions.append(or_(NtfScene.scene_key != SAFETY_NOTICE_SCENE,
                              NtfNotification.id.in_(visible_notification_ids(user))))
    return conditions


async def receipt_page(session, user, page, page_size, scene_key=None):
    conditions = receipt_conditions(user)
    if scene_key:
        conditions.append(NtfScene.scene_key == scene_key)
    total = (await session.exec(
        select(func.count()).select_from(NtfNotification)
        .join(NtfScene, NtfScene.id == NtfNotification.scene_id)
        .where(*conditions)
    )).one()
    rows = (await session.exec(
        select(NtfNotification, NtfScene.scene_key, NtfScene.scene_name)
        .join(NtfScene, NtfScene.id == NtfNotification.scene_id)
        .where(*conditions)
        .order_by(NtfNotification.occurred_at.desc(), NtfNotification.id.desc())
        .offset((page - 1) * page_size).limit(page_size)
    )).all()
    return rows, total


async def receipt(session, user, notification_id, permission="notification_center:list"):
    return (await session.exec(
        select(NtfNotification, NtfScene.scene_key)
        .join(NtfScene, NtfScene.id == NtfNotification.scene_id)
        .where(NtfNotification.id == notification_id, *receipt_conditions(user, permission))
    )).first()


async def sendable_ids(session, user, notification_ids):
    if not notification_ids:
        return set()
    rows = await session.exec(
        select(NtfNotification.id).where(
            NtfNotification.id.in_(notification_ids),
            *scoped_conditions(NtfNotification, user, "notification_center:publish"),
        )
    )
    return set(rows.all())


async def recipients(session, notification_ids):
    if not notification_ids:
        return []
    return (await session.exec(select(NtfRecipient).where(NtfRecipient.notification_id.in_(notification_ids)))).all()


async def contact_tasks(session, notification_ids):
    if not notification_ids:
        return []
    return (await session.exec(
        select(EduFamilyContact)
        .where(EduFamilyContact.notification_id.in_(notification_ids), EduFamilyContact.deleted_at.is_(None))
        .order_by(EduFamilyContact.created_at.desc())
    )).all()


async def contact_task(session, notification_id):
    rows = await contact_tasks(session, [notification_id])
    return next((row for row in rows if row.status_code == "open"), rows[0] if rows else None)


async def task_by_id(session, task_id):
    task = await session.get(EduFamilyContact, task_id)
    return task if task is not None and task.deleted_at is None else None


async def notification_by_id(session, notification_id):
    return await session.get(NtfNotification, notification_id)


async def overdue_notifications(session, now):
    return (await session.exec(
        select(NtfNotification)
        .join(NtfRecipient, NtfRecipient.notification_id == NtfNotification.id)
        .join(NtfScene, NtfScene.id == NtfNotification.scene_id)
        .where(
            NtfScene.deleted_at.is_(None),
            NtfScene.scene_key.in_(CONFIRM_SCENES),
            NtfRecipient.requires_confirmation.is_(True),
            NtfRecipient.confirmed_at.is_(None),
            NtfRecipient.confirm_due_at <= now,
        )
    )).all()


async def save_task(session, task):
    session.add(task)
    await session.flush()
    return task


async def notice_student_ids(session, notification, payload):
    """旧请假/成绩通知缺少关联 payload 时，只按原业务单据补齐目标，不扩大发送到整个班。"""
    from app.modules.student_leave.models import EduLeaveRequest
    from .grade_repository import grade_repository

    if notification.business_type_code == "student_leave" and notification.business_id:
        leave = await session.get(EduLeaveRequest, notification.business_id)
        if leave is None or leave.org_id != notification.org_id:
            return []
        return [leave.student_id]
    if notification.business_type_code == "score_sheet" and notification.business_id:
        sheet = await grade_repository.sheet(session, notification.business_id)
        if sheet is None or sheet.org_id != notification.org_id:
            return []
        return list(dict.fromkeys(row.student_id for row in await grade_repository.scores(session, sheet.id)))
    student_id = payload.get("student_id")
    if student_id:
        return [UUID(str(student_id))]
    return None


async def head_teacher_user_ids(session, class_id: UUID | None) -> list[UUID]:
    if class_id is None:
        return []
    rows = (await session.exec(
        select(MdPerson.user_id)
        .join(EduTeacher, EduTeacher.party_id == MdPerson.party_id)
        .join(EduClassHeadTeacher, EduClassHeadTeacher.teacher_id == EduTeacher.id)
        .where(
            EduClassHeadTeacher.class_id == class_id,
            _open(EduClassHeadTeacher),
            EduTeacher.deleted_at.is_(None),
            MdPerson.deleted_at.is_(None),
            MdPerson.user_id.is_not(None),
        )
    )).all()
    return list(dict.fromkeys(row for row in rows if row))


async def class_student_ids(session, class_id: UUID) -> list[UUID]:
    rows = (await session.exec(
        select(EduClassMember.student_id).where(EduClassMember.class_id == class_id, _open(EduClassMember))
    )).all()
    return list(dict.fromkeys(rows))


async def timetable_offerings(session, plan_id):
    offering_ids = list((await session.exec(select(EduScheduleEntry.offering_id).where(EduScheduleEntry.plan_id == plan_id))).all())
    if not offering_ids:
        return []
    return (await session.exec(select(EduCourseOffering).where(EduCourseOffering.id.in_(offering_ids)))).all()


async def class_name(session, class_id):
    klass = await session.get(EduClass, class_id)
    return klass.class_name if klass else ""


async def timetable_teacher_user_ids(session, offering_ids):
    return list((await session.exec(
        select(MdPerson.user_id)
        .join(EduTeacher, EduTeacher.party_id == MdPerson.party_id)
        .join(EduOfferingTeacher, EduOfferingTeacher.teacher_id == EduTeacher.id)
        .where(EduOfferingTeacher.offering_id.in_(offering_ids), EduTeacher.deleted_at.is_(None),
               MdPerson.deleted_at.is_(None), MdPerson.user_id.is_not(None))
    )).all())
