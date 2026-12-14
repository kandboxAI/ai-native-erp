"""把关键消息写进已绑定家长的站内收件箱，并在需要时生成班主任的电话联系任务。"""

from __future__ import annotations

from collections import defaultdict
from datetime import date
from uuid import UUID

from app.auth.schemas import AuthenticatedUser
from app.core.exceptions import AppException
from app.framework.db.models import utc_now
from app.framework.datetime_local import format_display_datetime
from .notification_family_scenes import CONFIRM_SCENES, INSURANCE_PURCHASE_NOTICE_SCENE, STUDENT_PORTRAIT_SCENE, SAFETY_NOTICE_SCENE
from app.modules.notification_center.models import NtfNotification, NtfRecipient
from app.modules.notification_center.service import (
    notify, register_notification_hook, supplement_notification, retry_failed_notification,
    notification_delivery_summaries, active_notification_user_ids,
)

from .family_contact_models import EduFamilyContact
from . import family_notice_repository as repository
from .grade_repository import grade_repository

async def guardian_user_ids(session, student_ids: list[UUID]) -> list[UUID]:
    """已建立监护关系、并且家长有租户账号的用户。按身份匹配，不使用手机号。"""
    parents = await grade_repository.guardian_user_ids(session, student_ids, date.today())
    return await active_notification_user_ids(session, parents)


async def head_teacher_user_ids(session, class_id: UUID | None) -> list[UUID]:
    return await repository.head_teacher_user_ids(session, class_id)


async def _class_student_ids(session, class_id: UUID) -> list[UUID]:
    return await repository.class_student_ids(session, class_id)


def _context(title: str, content: str, *, student_id: UUID | None, class_id: UUID | None, student_name: str, class_name: str, assignee: UUID | None) -> dict:
    payload = {"title": title, "content": content, "student_name": student_name, "class_name": class_name}
    if student_id is not None:
        payload["student_id"] = str(student_id)
    if class_id is not None:
        payload["class_id"] = str(class_id)
    if assignee is not None:
        payload["contact_assignee_user_id"] = str(assignee)
    return payload


async def ensure_task(session, *, notification: NtfNotification, student_id: UUID | None, class_id: UUID | None, assignee: UUID | None, reason: str, actor: UUID | None) -> EduFamilyContact | None:
    existing = await repository.contact_task(session, notification.id)
    if existing is not None:
        return existing
    task = EduFamilyContact(
        org_id=notification.org_id,
        notification_id=notification.id,
        student_id=student_id,
        class_id=class_id,
        assignee_user_id=assignee,
        due_at=utc_now(),
        status_code="open",
        reason_code=reason,
        created_by=actor,
        updated_by=actor,
    )
    await repository.save_task(session, task)
    if assignee is not None:
        payload = notification.payload if isinstance(notification.payload, dict) else {}
        student_name = payload.get("student_name") or "学生"
        reason_text = "未绑定家长或家长暂无可用登录账号" if reason == "unbound" else "逾期尚未在小程序确认"
        await notify(
            session,
            scene_key="family.contact_task",
            recipients=[assignee],
            business_type_code="family_contact",
            business_id=task.id,
            org_id=notification.org_id,
            event_key=f"family.contact_task:{notification.id}",
            source_module_code="student_affairs",
            created_by=actor,
            payload={"title": "请电话联系家长", "content": f"{student_name}的家长{reason_text}，请电话联系并记录结果。", "redirect_url": "/pages/family-receipts/index"},
        )
    return task


async def send_to_users(session, *, scene_key: str, user_ids: list[UUID], org_id: UUID, event_key: str, title: str, content: str, business_type: str, business_id: UUID, created_by: UUID | None, student_id: UUID | None = None, class_id: UUID | None = None, student_name: str = "", class_name: str = ""):
    if not user_ids:
        return None
    return await notify(
        session,
        scene_key=scene_key,
        recipients=user_ids,
        business_type_code=business_type,
        business_id=business_id,
        org_id=org_id,
        event_key=event_key,
        source_module_code="student_affairs",
        created_by=created_by,
        payload=_context(title, content, student_id=student_id, class_id=class_id, student_name=student_name, class_name=class_name, assignee=None),
    )


async def send_to_guardians(session, *, scene_key: str, student_ids: list[UUID], class_id: UUID | None, org_id: UUID, event_key: str, title: str, content: str, business_type: str, business_id: UUID, created_by: UUID | None, student_name: str = "", class_name: str = ""):
    parents = await guardian_user_ids(session, student_ids)
    no_account = not parents and bool(await grade_repository.linked_guardian_count(session, student_ids, date.today()))
    confirm = scene_key in CONFIRM_SCENES
    single = student_ids[0] if len(student_ids) == 1 else None
    assignee = (await head_teacher_user_ids(session, class_id))[:1]
    assignee_id = assignee[0] if assignee else None
    result = await notify(
        session,
        scene_key=scene_key,
        recipients=parents,
        business_type_code=business_type,
        business_id=business_id,
        org_id=org_id,
        event_key=event_key,
        source_module_code="student_affairs",
        created_by=created_by,
        requires_confirmation=confirm,
        record_without_recipients=True,
        payload=_context(title, content, student_id=single, class_id=class_id, student_name=student_name, class_name=class_name, assignee=assignee_id if confirm else None),
    )
    if confirm and result.created and result.notification_id and not parents:
        notification = await repository.notification_by_id(session, result.notification_id)
        if notification is not None:
            await ensure_task(session, notification=notification, student_id=single, class_id=class_id, assignee=assignee_id, reason="unbound", actor=created_by)
    if not parents and result.skipped_reason in {None, "duplicate_event"}:
        result.skipped_reason = "guardian_without_account" if no_account else "guardian_unbound"
    return result


async def send_student_portrait(session, *, portrait, student_name, class_id, class_name, actor):
    parents = await guardian_user_ids(session, [portrait.student_id])
    if not parents:
        raise AppException("该学生暂无可接收消息的已绑定家长账号", 409)
    result = await notify(
        session, scene_key=STUDENT_PORTRAIT_SCENE, recipients=parents, recipient_limit=parents,
        business_type_code="edu_stu_portrait", business_id=portrait.id, org_id=portrait.org_id,
        event_key=f"{STUDENT_PORTRAIT_SCENE}:{portrait.id}", source_module_code="student_affairs",
        created_by=actor,
        payload=_context(f"{student_name or '学生'}的成长画像 v{portrait.version_no}",
            portrait.plain_text, student_id=portrait.student_id, class_id=class_id,
            student_name=student_name, class_name=class_name, assignee=None),
    )
    if result.skipped_reason == "duplicate_event":
        return {"status": "already_sent", "recipient_count": 0}
    if result.skipped_reason == "no_recipients":
        raise AppException("该学生暂无可接收消息的已绑定家长账号", 409)
    if not result.created:
        raise AppException("学生画像通知场景尚未启用或配置，请联系管理员", 409)
    return {"status": "sent", "recipient_count": result.recipient_count}


async def sweep_unconfirmed(session) -> None:
    notifications = {row.id: row for row in await repository.overdue_notifications(session, utc_now())}
    # 人工电话联系已完成后不再因同一条未确认消息反复生成任务。
    handled = {row.notification_id for row in await repository.contact_tasks(session, list(notifications))}
    for notification_id, notification in notifications.items():
        if notification_id in handled:
            continue
        payload = notification.payload if isinstance(notification.payload, dict) else {}
        await ensure_task(
            session,
            notification=notification,
            student_id=_uuid(payload.get("student_id")),
            class_id=_uuid(payload.get("class_id")),
            assignee=_uuid(payload.get("contact_assignee_user_id")),
            reason="unconfirmed",
            actor=None,
        )


async def close_when_confirmed(session, recipient: NtfRecipient, user: AuthenticatedUser) -> None:
    rows = [row for row in await repository.recipients(session, [recipient.notification_id]) if row.requires_confirmation]
    if not rows or any(row.confirmed_at is None for row in rows):
        return
    task = await repository.contact_task(session, recipient.notification_id)
    if task is None or task.status_code != "open":
        return
    task.status_code = "closed"
    task.result_note = "家长已在小程序确认"
    task.closed_at = utc_now()
    task.closed_by = user.user_id
    task.updated_at = utc_now()
    task.updated_by = user.user_id
    await repository.save_task(session, task)


def _uuid(value) -> UUID | None:
    if not value:
        return None
    try:
        return UUID(str(value))
    except ValueError:
        return None


STATUS_LABELS = {"present": "出勤", "absent": "缺勤", "late": "迟到", "early_leave": "早退", "on_leave": "请假"}
TYPE_LABELS = {"class": "课堂", "morning_reading": "早读", "evening_study": "晚自习", "activity": "活动", "dormitory": "宿舍"}


def _named(labels: dict[str, str], fallback: dict[str, str], code: str, default: str) -> str:
    return labels.get(code) or fallback.get(code) or default


def notice_of(result) -> tuple[str, int]:
    if result is not None and result.skipped_reason in {"scene_not_configured", "scene_disabled"}:
        return "unavailable", 0
    if result is not None and result.skipped_reason == "guardian_without_account":
        return "no_account", 0
    if result is not None and result.skipped_reason == "duplicate_event":
        return "duplicate", 0
    if result is not None and result.recipient_count:
        return "sent", result.recipient_count
    return "unbound", 0


def class_log_notice_text(*, class_name: str, student_name: str, student_bound: bool, day: str, log_type: str, title: str, parent_summary: str) -> str:
    """班务日志发给家长的一句话。绑定学生时用学生，否则用班级。不带内部正文。"""
    who = ((student_name or "").strip() or "该学生") if student_bound else class_name
    sentence = f"{who} {day} {log_type}：{title}。"
    summary = (parent_summary or "").strip()
    if summary:
        sentence += summary
    return sentence


def parent_notice_text(student_name: str, lines: list[dict], close_note: str, status_labels: dict[str, str], type_labels: dict[str, str]) -> str:
    """家长消息由点名结果拼成一句话。"""
    parts = []
    ordered = sorted(lines, key=lambda item: (item.get("slot_sort", 999), item.get("checked_at") or ""))
    for item in ordered:
        period = (item.get("slot_name") or "").strip() or _named(type_labels, TYPE_LABELS, item.get("session_type_code") or "", "课")
        status = _named(status_labels, STATUS_LABELS, item.get("attendance_status_code") or "", "异常")
        remark = (item.get("remark") or "").strip() or "无"
        parts.append(f"{period}{status}，备注：{remark}")
    body = "；".join(parts) if parts else "当天有缺勤记录"
    sentence = f"{student_name} {body}。"
    if close_note.strip():
        sentence += f"班主任核实：{close_note.strip()}"
    return sentence


async def notify_class_log(session, row, created_by: UUID | None):
    student_ids = [row.student_id] if row.student_id else await _class_student_ids(session, row.class_id)
    if not student_ids:
        return None
    day = row.date.isoformat() if hasattr(row.date, "isoformat") else str(row.date)
    content = class_log_notice_text(
        class_name=row.class_name,
        student_name=row.student_name or "",
        student_bound=row.student_id is not None,
        day=day,
        log_type=row.log_type,
        title=row.title,
        parent_summary=row.parent_summary or "",
    )
    return await send_to_guardians(
        session,
        scene_key="class_log.household",
        student_ids=student_ids,
        class_id=row.class_id,
        org_id=row.org_id,
        event_key=f"class_log.household:{row.id}:{row.published_at.isoformat() if row.published_at else day}",
        title="班务日志",
        content=content,
        business_type="edu_stu_class_log",
        business_id=row.id,
        created_by=created_by,
        student_name=row.student_name or "",
        class_name=row.class_name,
    )


async def notify_absence_record(session, *, record, class_id: UUID, student_name: str, class_name: str, content: str, created_by: UUID | None):
    return await send_to_guardians(
        session,
        scene_key="attendance.unexcused_parent",
        student_ids=[record.student_id],
        class_id=class_id,
        org_id=record.org_id,
        event_key=f"attendance.unexcused_parent:{record.id}",
        title="缺勤提醒",
        content=content,
        business_type="edu_att_record",
        business_id=record.id,
        created_by=created_by,
        student_name=student_name,
        class_name=class_name,
    )


async def notify_warning_opened(session, ticket, student_name: str, class_name: str, created_by: UUID | None) -> None:
    heads = await head_teacher_user_ids(session, ticket.class_id)
    await send_to_users(
        session,
        scene_key="student_warning.opened",
        user_ids=heads,
        org_id=ticket.org_id,
        event_key=f"student_warning.opened:{ticket.id}",
        title="学业预警",
        content=ticket.summary,
        business_type="edu_warn_ticket",
        business_id=ticket.id,
        created_by=created_by,
        student_id=ticket.student_id,
        class_id=ticket.class_id,
        student_name=student_name,
        class_name=class_name,
    )


async def notify_warning_parent(session, ticket, student_name: str, class_name: str, followup_id: UUID, note: str, created_by: UUID | None):
    return await send_to_guardians(
        session,
        scene_key="student_warning.parent",
        student_ids=[ticket.student_id],
        class_id=ticket.class_id,
        org_id=ticket.org_id,
        event_key=f"student_warning.parent:{followup_id}",
        title="学业情况沟通",
        content=note.strip(),
        business_type="edu_warn_ticket",
        business_id=ticket.id,
        created_by=created_by,
        student_name=student_name,
        class_name=class_name,
    )


async def notify_safety_staff(session, incident, created_by: UUID | None) -> None:
    heads = await head_teacher_user_ids(session, incident.class_id)
    await send_to_users(
        session,
        scene_key="safety_incident.reported",
        user_ids=heads,
        org_id=incident.org_id,
        event_key=f"safety_incident.reported:{incident.id}",
        title="安全事件已上报",
        content=f"{incident.class_name}上报了安全事件：{incident.title}。请在安全事件中处理。",
        business_type="safety_incident",
        business_id=incident.id,
        created_by=created_by,
        class_id=incident.class_id,
        class_name=incident.class_name,
    )


async def notify_safety_parent(session, incident, student_id: UUID, student_name: str, note: str, created_by: UUID | None):
    return await send_to_guardians(
        session,
        scene_key="safety_incident.parent",
        student_ids=[student_id],
        class_id=incident.class_id,
        org_id=incident.org_id,
        event_key=f"safety_incident.parent:{incident.id}:{student_id}",
        title="请家长知晓",
        content=note.strip(),
        business_type="safety_incident",
        business_id=incident.id,
        created_by=created_by,
        student_name=student_name,
        class_name=incident.class_name,
    )


async def notify_schedule_household(session, change, context, entry_map, created_by: UUID | None) -> None:
    entry = entry_map.get(change.original_entry_id)
    offering = context.offerings.get(entry.offering_id) if entry is not None else None
    if offering is None:
        return
    klass = context.classes.get(offering.class_id)
    course = context.courses.get(offering.course_id)
    class_name = klass.class_name if klass else ""
    course_name = course.course_name if course else "课程"
    students = await _class_student_ids(session, offering.class_id)
    if not students:
        return
    await send_to_guardians(
        session,
        scene_key="education.schedule_change.household",
        student_ids=students,
        class_id=offering.class_id,
        org_id=change.org_id,
        event_key=f"education.schedule_change.household:{change.id}",
        title=f"{class_name}课表已调整",
        content=f"{change.original_date.isoformat()}《{course_name}》的课表已调整，请在小程序查看。",
        business_type="edu_sched_change",
        business_id=change.id,
        created_by=created_by,
        class_name=class_name,
    )


async def notify_timetable_published(session, plan, created_by: UUID | None) -> None:
    offerings = await repository.timetable_offerings(session, plan.id)
    by_class: dict[UUID, list[UUID]] = defaultdict(list)
    for offering in offerings:
        by_class[offering.class_id].append(offering.id)
    for class_id, class_offerings in by_class.items():
        class_name = await repository.class_name(session, class_id)
        students = await _class_student_ids(session, class_id)
        heads = await head_teacher_user_ids(session, class_id)
        teacher_ids = await repository.timetable_teacher_user_ids(session, class_offerings)
        staff = list(dict.fromkeys([*heads, *[item for item in teacher_ids if item]]))
        title = f"{class_name}课表已发布"
        content = f"{class_name}课表已发布，请在小程序查看。"
        await send_to_users(
            session, scene_key="education.timetable.published", user_ids=staff, org_id=plan.org_id,
            event_key=f"education.timetable.published:{plan.id}:{class_id}:staff", title=title, content=content,
            business_type="edu_sched_plan", business_id=plan.id, created_by=created_by, class_id=class_id, class_name=class_name,
        )
        if students:
            await send_to_guardians(
                session, scene_key="education.timetable.household", student_ids=students, class_id=class_id, org_id=plan.org_id,
                event_key=f"education.timetable.household:{plan.id}:{class_id}", title=title, content=content,
                business_type="edu_sched_plan", business_id=plan.id, created_by=created_by, class_name=class_name,
            )


def _can(user: AuthenticatedUser, key: str) -> bool:
    return "*:*:*" in user.permissions or key in user.permissions


async def list_receipts(session, user: AuthenticatedUser, page: int, page_size: int, scene_key=None) -> dict:
    rows, total = await repository.receipt_page(session, user, page, page_size, scene_key) if scene_key else await repository.receipt_page(session, user, page, page_size)
    ids = [row[0].id for row in rows]
    recipients = defaultdict(list)
    for recipient in await repository.recipients(session, ids):
        recipients[recipient.notification_id].append(recipient)
    tasks = {}
    for task in await repository.contact_tasks(session, ids):
        if task.notification_id not in tasks or task.status_code == "open":
            tasks[task.notification_id] = task
    deliveries = await notification_delivery_summaries(session, ids)
    sendable = await repository.sendable_ids(session, user, ids) if _can(user, "notification_center:publish") else set()
    can_manage_portraits = {"student:list", "student:update"} <= set(user.permissions)
    items = []
    for notification, scene_key, scene_name in rows:
        people = recipients[notification.id]
        payload = notification.payload if isinstance(notification.payload, dict) else {}
        needs_confirm = scene_key in CONFIRM_SCENES
        task = tasks.get(notification.id)
        counts = deliveries[notification.id]
        safety_receipt = {}
        if scene_key == SAFETY_NOTICE_SCENE:
            from .safety_notice_service import receipt_detail
            safety_receipt = {k: v for k, v in (await receipt_detail(session, notification.id)).items() if k not in {"items", "reading_details"}}
            safety_receipt["has_reading_details"] = True
            safety_receipt["has_home_checkin"] = payload.get("has_home_checkin") is True
        items.append({
            "id": str(notification.id), "scene_key": scene_key, "scene_name": scene_name,
            "title": notification.title, "content": notification.content,
            "occurred_at": format_display_datetime(notification.occurred_at),
            "student_name": payload.get("student_name") or "", "class_name": payload.get("class_name") or "",
            "requires_confirmation": needs_confirm, "recipient_count": len(people),
            "read_count": sum(person.status_code == "read" or person.read_at is not None for person in people),
            "confirmed_count": sum(person.confirmed_at is not None for person in people),
            "delivery": f"站内送达 {counts['in_app_sent_count']}/{len(people)}" if people else "无可用家长账号",
            **counts,
            "task_id": str(task.id) if task else None, "task_status": task.status_code if task else None,
            "task_reason": task.reason_code if task else None, "task_result": task.result_note if task else None,
            "can_resend": notification.id in sendable and (scene_key != STUDENT_PORTRAIT_SCENE or can_manage_portraits),
            "can_close_task": bool(task and task.status_code == "open" and
                (task.assignee_user_id == user.user_id or notification.id in sendable)),
            **safety_receipt,
        })
    return {"items": items, "total": total, "page": page, "page_size": page_size}


async def resend_notice(session, user: AuthenticatedUser, notification_id: UUID) -> dict:
    if not _can(user, "notification_center:publish"):
        raise AppException("没有重发通知的权限", status_code=403)
    row = await repository.receipt(session, user, notification_id)
    if row is None or await repository.receipt(session, user, notification_id, "notification_center:publish") is None:
        raise AppException("通知不存在或不在可发送范围内", status_code=404)
    notification, scene_key = row
    if scene_key == SAFETY_NOTICE_SCENE:
        from .safety_notice_service import resend_safety_notice
        return await resend_safety_notice(session, notification, user)
    payload = notification.payload if isinstance(notification.payload, dict) else {}
    student_id = _uuid(payload.get("student_id"))
    class_id = _uuid(payload.get("class_id"))
    if scene_key == STUDENT_PORTRAIT_SCENE:
        from .student_portrait_repository import visible_student

        if student_id is None or not {"student:list", "student:update"} <= set(user.permissions):
            raise AppException("无权补发学生画像", 403)
        student = await visible_student(session, user, student_id, "student:update", lock=True)
        await visible_student(session, user, student_id, "student:list")
        if student.org_id != notification.org_id:
            raise AppException("画像通知与学生归属不一致", 409)
    student_ids = await repository.notice_student_ids(session, notification, payload)
    if student_ids is None:
        student_ids = await _class_student_ids(session, class_id) if class_id else []
    parents = await guardian_user_ids(session, student_ids)
    confirm = scene_key in CONFIRM_SCENES
    added = await supplement_notification(session, notification, parents, requires_confirmation=confirm, created_by=user.user_id)
    retried = await retry_failed_notification(session, notification, parents, created_by=user.user_id)
    if confirm and not parents:
        assignee = _uuid(payload.get("contact_assignee_user_id")) or ((await head_teacher_user_ids(session, class_id))[:1] or [None])[0]
        await ensure_task(session, notification=notification, student_id=student_id, class_id=class_id,
                          assignee=assignee, reason="unbound", actor=user.user_id)
    return {"added": added, "retried": retried, "bound": len(parents)}


async def close_contact(session, user: AuthenticatedUser, task_id: UUID, note: str) -> dict:
    text = note.strip()
    if not text:
        raise AppException("请填写电话联系结果")
    task = await repository.task_by_id(session, task_id)
    if task is None:
        raise AppException("联系任务不存在", status_code=404)
    if await repository.receipt(session, user, task.notification_id) is None:
        raise AppException("联系任务不存在或不在可读范围内", status_code=404)
    if task.assignee_user_id != user.user_id:
        if (not _can(user, "notification_center:publish") or
                await repository.receipt(session, user, task.notification_id, "notification_center:publish") is None):
            raise AppException("只有任务负责人或有权管理此通知的管理员可以完成联系任务", status_code=403)
    if task.status_code != "open":
        raise AppException("联系任务已完成", status_code=409)
    task.status_code = "closed"
    task.result_note = text
    task.closed_at = utc_now()
    task.closed_by = user.user_id
    task.updated_at = utc_now()
    task.updated_by = user.user_id
    await repository.save_task(session, task)
    return {"id": str(task.id), "status_code": task.status_code}


register_notification_hook("confirmed", close_when_confirmed)

from app.modules.notification_center.scene_policies import register_scene_policies
from .notification_family_scenes import CRITICAL_IN_APP_SCENES, CONFIRM_SCENES, confirm_deadline
register_scene_policies(CRITICAL_IN_APP_SCENES, CONFIRM_SCENES, confirm_deadline,
                        in_app_only_scenes={STUDENT_PORTRAIT_SCENE, INSURANCE_PURCHASE_NOTICE_SCENE},
                        individual_read_scenes={SAFETY_NOTICE_SCENE})
