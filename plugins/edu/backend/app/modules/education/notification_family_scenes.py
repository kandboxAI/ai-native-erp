"""家校关键消息的场景标识，以及家长确认截止时间。不包含发送过程。"""

from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

_SHANGHAI = ZoneInfo("Asia/Shanghai")
STUDENT_PORTRAIT_SCENE = "student_portrait.household"
INSURANCE_PURCHASE_NOTICE_SCENE = "education.insurance.purchase_notice"
SAFETY_NOTICE_SCENE = "education.holiday.safety"

# 这些场景的站内信不随个人偏好关闭。家长只在小程序收件箱里看。
CRITICAL_IN_APP_SCENES = frozenset(
    {
        "student_leave.approved",
        "student_leave.rejected",
        "education.grade.published",
        "education.schedule_change.household",
        "education.timetable.published",
        "education.timetable.household",
        "attendance.unexcused_staff",
        "attendance.review_unassigned",
        "attendance.unexcused_parent",
        "class_log.household",
        STUDENT_PORTRAIT_SCENE,
        SAFETY_NOTICE_SCENE,
        "student_warning.opened",
        "student_warning.parent",
        "safety_incident.reported",
        "safety_incident.parent",
        "family.contact_task",
    }
)

# 回执页展示家长应当收到的场景。
RECEIPT_SCENES = frozenset(
    {
        "student_leave.approved",
        "student_leave.rejected",
        "education.grade.published",
        "education.schedule_change.household",
        "education.timetable.household",
        "attendance.unexcused_parent",
        "class_log.household",
        STUDENT_PORTRAIT_SCENE,
        SAFETY_NOTICE_SCENE,
        "student_warning.parent",
        "safety_incident.parent",
    }
)

CONFIRM_SCENES = frozenset(
    {
        "attendance.unexcused_parent",
        "student_warning.parent",
        "safety_incident.parent",
    }
)


def confirm_deadline(now: datetime) -> datetime:
    """当天 20:00 前需确认。已经过了 20:00 则顺延到下一教学日 20:00，周六周日跳过。"""
    local = now.astimezone(_SHANGHAI)
    deadline = local.replace(hour=20, minute=0, second=0, microsecond=0)
    if local >= deadline:
        deadline += timedelta(days=1)
    while deadline.weekday() >= 5:
        deadline += timedelta(days=1)
    return deadline
