from datetime import timedelta
from pydantic import ValidationError

from app.auth.scope_filters import has_global_access
from app.core.exceptions import AppException
from app.framework.datetime_local import local_now
from app.framework.db.session import get_session_context
from app.modules.location.public import read_location_metadata
from app.modules.location.service import service as locations
from app.modules.notification_center.service import notify
from app.modules.notification_center.repository import repository as notifications
from app.modules.todo.lifecycle_service import recipient_contexts
from app.modules.patrol.service import haversine_distance_m
from app.modules.system_setting.repository import repository as settings_repository
from app.modules.system_setting.service import service as settings

from .repository import repository, touch
from . import return_followup as followup
from .schemas import StoredReturnCheckInSetting

SCENE = "student_leave.return_overdue"
SETTING_KEY = "student_leave_return_check_in"


async def read_setting(session):
    row = await settings_repository.get_by_key(session, SETTING_KEY)
    if not row or not row.is_active or not row.setting_value:
        return None
    try:
        return StoredReturnCheckInSetting.model_validate_json(row.setting_value)
    except ValidationError:
        return None


async def location_choices(user):
    if not has_global_access(user, "system_setting:update"):
        raise AppException("需要全局系统参数维护权限", 403)
    result = await locations.choices(user, "md_location:list", selectable=True)
    return [row for row in result["items"] if row["coordinate_system_code"] == "gcj02"]


async def get_check_in_setting(user):
    choices = await location_choices(user)
    async with get_session_context() as session:
        rule = await read_setting(session)
    return {
        "rule": rule.model_dump(mode="json", exclude={"location_org_id"}) if rule else None,
        "locations": [{"value": row["id"], "label": f'{row["location_name"]}（{row["location_no"]}）'}
                      for row in choices],
    }


async def save_check_in_setting(body, user):
    choices = await location_choices(user)
    selected = next((row for row in choices if row["id"] == str(body.location_id)), None)
    if selected is None:
        raise AppException("请选择有权限使用且已启用的 GCJ-02 地点", 422)
    rule = StoredReturnCheckInSetting(**body.model_dump(), location_org_id=selected["org_id"])
    async with get_session_context() as session:
        await settings.save_json(session, key=SETTING_KEY, name="学生回校打卡设置",
                                 value=rule.model_dump(mode="json"), actor_id=user.user_id)
        await session.commit()


async def validate_check_in(session, leave, user, location):
    if leave.leave_scope_code != "off_campus" or not await repository.is_student_account(
        session, leave.student_id, user.user_id
    ):
        raise AppException("只有外出请假学生本人可以回校打卡", 403)
    if leave.status_code == "returned":
        return
    if leave.status_code != "approved" or local_now() < leave.from_at:
        raise AppException("外出请假尚未生效", 409)
    rule = await read_setting(session)
    if rule is None:
        raise AppException("学校尚未配置回校打卡范围，请联系班主任", 409)
    center = await read_location_metadata(session, rule.location_id, rule.location_org_id)
    if center is None or center.deleted_at is not None or not center.is_active or center.coordinate_system_code != "gcj02":
        raise AppException("回校打卡地点已不可用，请联系学校重新设置", 409)
    if location.accuracy > rule.max_accuracy_m:
        raise AppException("定位精度不足，请到空旷处重试", 422)
    distance = haversine_distance_m(float(center.latitude), float(center.longitude), location.latitude, location.longitude)
    if distance > rule.radius_m:
        raise AppException("当前位置超出学校回校打卡范围", 422)


def event_prefix(leave):
    return f"{SCENE}:{leave.id}:{int(followup.aware(leave.to_at).timestamp())}:"


async def prepare_cycle(session, leave):
    if leave.return_reminder_due_at_snapshot is None:
        # 兼容已连续提醒的旧记录，避免部署后额外补推三轮。
        count, last_at = await notifications.event_prefix_progress(session, org_id=leave.org_id, event_prefix=event_prefix(leave))
        leave.return_reminder_due_at_snapshot = leave.to_at
        leave.return_reminder_count = min(3, count)
        leave.return_reminder_last_at = last_at
        touch(leave, None)
        session.add(leave)
    elif not followup.same_cycle(leave):
        await reset_cycle(session, leave)


async def reset_cycle(session, leave, actor_id=None):
    leave.return_reminder_due_at_snapshot = leave.to_at
    leave.return_reminder_count = 0
    leave.return_reminder_last_at = None
    leave.return_reminder_closed_at = None
    leave.return_reminder_closed_by = None
    leave.return_reminder_close_reason = None
    touch(leave, actor_id)
    session.add(leave)
    await followup.sync(session, leave, actor_id)


async def remind_overdue_returns():
    now = local_now()
    async with get_session_context() as session:
        staff_by_org, processed = {}, set()
        for leave, student_user_id, student_name in await repository.overdue_returns(session, now):
            processed.add(leave.id)
            await prepare_cycle(session, leave)
            if leave.return_reminder_closed_at is not None:
                continue
            if followup.needs_followup(leave, now):
                await followup.sync(session, leave)
                continue
            hour = int((followup.aware(now) - followup.aware(leave.to_at)).total_seconds() // 3600)
            if hour not in (0, 1, 2):
                continue
            if leave.return_reminder_last_at and followup.aware(now) < followup.aware(leave.return_reminder_last_at) + timedelta(hours=1):
                continue
            if leave.org_id not in staff_by_org:
                candidates = await repository.return_staff_candidates(session, leave.org_id)
                staff_by_org[leave.org_id] = await recipient_contexts(session, candidates) if candidates else {}
            recipients = await repository.return_related_users(session, leave, now.date())
            if student_user_id:
                recipients.add(student_user_id)
            for user_id, candidate in staff_by_org[leave.org_id].items():
                if await repository.return_staff_can_view(session, leave, candidate):
                    recipients.add(user_id)
            recipients = sorted(await notifications.active_user_ids(session, recipients), key=str)
            if not recipients:
                continue
            result = await notify(
                session, scene_key=SCENE, org_id=leave.org_id,
                business_type_code="student_leave", business_id=leave.id,
                recipients=recipients, recipient_limit=recipients,
                event_key=f"{event_prefix(leave)}{hour}",
                source_module_code="student_affairs",
                payload={"title": "外出请假未归提醒", "content": f"{student_name or '学生'}的外出请假 {leave.request_no} 已到期，尚未确认回校。请学生本人回校后完成定位打卡，家长及老师及时确认返校情况。",
                         "targets": {"miniapp": f"/pages/leave-detail/index?id={leave.id}"}},
            )
            if result.created or result.skipped_reason == "duplicate_event":
                leave.return_reminder_count = min(3, leave.return_reminder_count + 1)
                leave.return_reminder_last_at = now
                touch(leave, None)
                session.add(leave)
                if followup.needs_followup(leave, now):
                    await followup.sync(session, leave)
        await followup.reconcile_pending(session, processed)
        await session.commit()
