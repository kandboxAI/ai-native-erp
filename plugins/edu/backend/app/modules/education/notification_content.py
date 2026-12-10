"""教务通知的可读文案；仅格式化已授权业务上下文，不查询数据或决定接收人。"""
from datetime import date, datetime
from typing import Any

from app.framework.datetime_local import to_local_datetime


def notice_time(value: datetime | None) -> str:
    local = to_local_datetime(value)
    return local.strftime("%Y年%m月%d日 %H:%M") if local else ""


def notice_date(value: date | None) -> str:
    if value is None:
        return ""
    return f"{value:%Y年%m月%d日}（周{'一二三四五六日'[value.weekday()]}）"


def lesson_description(day: date, lesson: dict[str, Any] | None) -> str:
    """区分实际上课日期与申请时间；缺失地点/节次时省略，不展示 None 或内部 ID。"""
    lesson = lesson or {}
    slot = lesson.get("slot_name") or ""
    count = int(lesson.get("consecutive_periods") or 1)
    if count > 1 and slot:
        slot += f"起连续{count}节"
    when = " ".join(filter(None, [notice_date(day), slot, lesson.get("start_time")]))
    course = f"《{lesson['course_name']}》" if lesson.get("course_name") else "课程"
    if lesson.get("teacher_name"):
        place = f"在{lesson['room_name']}" if lesson.get("room_name") else ""
        return f"{lesson['teacher_name']}于{when}{place}为{lesson.get('class_name') or '相关班级'}讲授的{course}"
    room = f"（地点：{lesson['room_name']}）" if lesson.get("room_name") else ""
    return f"{when}，{lesson.get('class_name') or '相关班级'}{course}{room}"


def schedule_change_notice(row, *, applicant: str, counterpart: str, original, target,
                           event: str, actor: str, now: datetime) -> dict[str, str]:
    kind = {"swap": "调课", "substitute": "代课", "self_study": "改自习"}.get(row.change_type_code, "课表调整")
    original_text = lesson_description(row.original_date, original)
    if row.change_type_code == "self_study":
        proposal = f"拟将{original_text}改为自习"
    elif row.change_type_code == "substitute":
        proposal = f"拟将{original_text}安排由{counterpart or '代课教师'}代课"
    elif row.target_date and target:
        proposal = f"拟将{original_text}与{counterpart or '相关教师'}的{lesson_description(row.target_date, target)}互换"
    else:
        proposal = f"拟调整{original_text}"
    status = {"pending_counterpart": "待相关教师确认", "pending_approval": "待审批",
              "approved": "已通过", "rejected": "已驳回", "withdrawn": "已撤回"}.get(row.status_code, "待处理")
    if event == "submitted":
        at = notice_time(row.submitted_at)
        action = f"{applicant}{'于' + at if at else ''}提交{kind}申请"
    else:
        verb = {"counterpart_confirmed": "确认了", "counterpart_rejected": "拒绝了",
                "approved": "批准了", "rejected": "驳回了", "withdrawn": "撤回了"}.get(event, "处理了")
        action = f"{actor}于{notice_time(now)}{verb}{applicant}的{kind}申请"
    next_step = {"pending_counterpart": "请相关教师确认，确认后交教务审批。",
                 "pending_approval": "请教务人员审批。", "approved": "课表已更新，请查看最新课表。",
                 "rejected": "本次申请未生效，请查看处理意见。", "withdrawn": "本次申请已撤回。"}.get(row.status_code, "请查看申请详情。")
    return {"title": f"{applicant}的{kind}申请{status}", "content": f"{action}：{proposal}。{next_step}"}
