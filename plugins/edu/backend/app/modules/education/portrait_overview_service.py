"""教师画像事实资料及统计；与画像评分、AI 输入及本地演示状态分离。"""

from datetime import date, timedelta
from uuid import UUID

from app.auth.dependencies import require_plugin_enabled
from app.auth.scope_filters import ensure_org_access, resolve_effective_data_scope
from app.core.exceptions import AppException
from app.framework.datetime_local import local_now
from app.framework.db.session import get_session_context
from app.framework.db.tenant import get_tenant_schema

from . import portrait_overview_repository as repo


def check_access(user, *, own=False):
    required = {repo.VIEW} if own else {repo.VIEW, repo.SUMMARY}
    if not required.issubset(user.permissions):
        raise AppException("无权查看教师画像资料", 403)
    if get_tenant_schema() != user.tenant_schema:
        raise AppException("教师画像租户上下文不匹配", 403)
    permission = repo.VIEW if own else repo.SUMMARY
    resolve_effective_data_scope(user, permission)
    return permission


async def target_teacher(session, user, teacher_id=None, *, own=False):
    permission = check_access(user, own=own)
    teacher = await repo.teacher_for_user(session, user, teacher_id, own=own)
    if teacher is None:
        raise AppException("当前账号未绑定教师身份" if own else "教师不存在或不在可查看范围内", 404)
    ensure_org_access(user, teacher.org_id, permission)
    return teacher


async def read_portrait_calendar(session, *, user, teacher_id, date_from, date_to, own=False):
    """内部只读日期课表；同一授权主体、组织、14日窗口，出口只含目标教师的实际任课。

    不添加课表权限，不改变身份或权限列表；受限读取结束后立即恢复上下文。
    """
    from .teacher_lesson_calendar_service import _Read, _read
    from .timetable_service import timetable_service

    await require_plugin_enabled("edu")(user)
    teacher = await target_teacher(session, user, teacher_id, own=own)
    if date_to < date_from or (date_to - date_from).days > 13:
        raise AppException("画像课时统计最多查询两周", 422)
    token = _read.set(_Read(user, user.tenant_schema, teacher.org_id, teacher.id, "school", teacher.org_id))
    days = []
    cache = {"date_from": date_from, "date_to": date_to}
    try:
        day = date_from
        while day <= date_to:
            payload = await timetable_service.published_daily_timetable(
                day, "school", str(teacher.org_id), user, requested_org_id=teacher.org_id,
                session=session, calendar_cache=cache,
            )
            days.append({"date": day.isoformat(), "available": payload.get("available", False), "lessons": [
                row for row in payload.get("lessons", [])
                if str(teacher.id) in {row.get("lead_teacher_id"), row.get("assistant_teacher_id")}
                and row.get("occurrence_code") not in {"cancelled", "moved_out", "self_study"}
            ]})
            day += timedelta(days=1)
    finally:
        _read.reset(token)
    return days


def days_in_week(days, start):
    return [day for day in days if start <= date.fromisoformat(day["date"]) < start + timedelta(days=7)]


def unique_lessons(day):
    seen = set()
    for lesson in day["lessons"]:
        starts_at = lesson.get("starts_at") or lesson.get("start_time")
        key = lesson.get("occurrence_key") or f'{lesson["id"]}:{starts_at}'
        if key not in seen:
            seen.add(key)
            yield key, lesson


def week_lessons(days, start):
    rows = [{
        "occurrence_key": f'{day["date"]}:{key}', "date": day["date"],
        "start_time": str(lesson["start_time"])[:5] if lesson.get("start_time") else None,
        "end_time": str(lesson["end_time"])[:5] if lesson.get("end_time") else None,
        "course_name": lesson.get("course_name") or "", "class_name": lesson.get("class_name") or "",
        "room_name": lesson.get("room_name") or "", "occurrence_code": lesson.get("occurrence_code") or "regular",
    } for day in days_in_week(days, start) for key, lesson in unique_lessons(day)]
    return sorted(rows, key=lambda row: (row["date"], row["start_time"] or "", row["occurrence_key"]))


def week_statistics(days, start):
    selected = days_in_week(days, start)
    complete = len({day["date"] for day in selected}) == 7 and all(day["available"] for day in selected)
    if not any(day["available"] for day in selected):
        return {"status": "unavailable", "periods": None, "message": "本周部分日期未配置学期或正式课表"}
    periods = 0
    for day in selected:
        for _, lesson in unique_lessons(day):
            value = lesson.get("teaching_periods")
            if value is None:
                value = lesson.get("consecutive_periods")
            if not isinstance(value, int) or value < 0:
                return {"status": "unavailable", "periods": None, "message": "课次节数不完整，请核对正式课表"}
            periods += value
    return {
        "status": "ready" if complete else "partial", "periods": periods,
        "message": "按正式日期课表统计，含已批准的调代课" if complete else
        "仅统计已确认课次，部分日期未配置学期或正式课表",
    }


def service_years(hire_date, today):
    if hire_date is None or hire_date > today:
        return None
    return today.year - hire_date.year - ((today.month, today.day) < (hire_date.month, hire_date.day))


def mask_mobile(value):
    if not value:
        return None
    return value[:3] + "****" + value[-4:] if len(value) >= 8 else "****"


class PortraitOverviewService:
    async def teachers(self, user):
        check_access(user)
        await require_plugin_enabled("edu")(user)
        async with get_session_context() as session:
            return {"items": await repo.teacher_options(session, user)}

    async def overview(self, user, teacher_id: UUID | None = None, *, own=False):
        check_access(user, own=own)
        await require_plugin_enabled("edu")(user)
        today = local_now().date()
        week_start = today - timedelta(days=today.weekday())
        async with get_session_context() as session:
            teacher = await target_teacher(session, user, teacher_id, own=own)
            period = await repo.current_period(session, teacher.org_id)
            term, year = period if period else (None, None)
            profile = await repo.profile(session, teacher, user, today, term)
            profile["service_years"] = service_years(profile["hire_date"], today)
            profile["hire_date"] = profile["hire_date"].isoformat() if profile["hire_date"] else None
            profile["mobile_masked"] = mask_mobile(profile.pop("mobile"))
            classroom = {"status": "hidden" if own else "no_period", "average_score": None, "record_count": None}
            preparation = {"status": "no_period", "rate": None, "submitted_count": None, "expected_count": None}
            monthly_preparation = dict(preparation)
            if term:
                if not own:
                    average, count = await repo.classroom_statistics(session, teacher, term)
                    classroom = {
                        "status": "ready" if count else "empty",
                        "average_score": round(float(average), 1) if average is not None else None,
                        "record_count": count,
                    }
                counts = await repo.lesson_plan_statistics(session, teacher, term)
                expected = sum(counts.values())
                submitted = counts.get("submitted", 0)
                preparation = {
                    "status": "ready" if expected else "empty",
                    "rate": round(submitted * 100 / expected, 1) if expected else None,
                    "submitted_count": submitted,
                    "expected_count": expected,
                }
                month_start = today.replace(day=1)
                month_end = (month_start.replace(year=month_start.year + 1, month=1) if month_start.month == 12
                             else month_start.replace(month=month_start.month + 1)) - timedelta(days=1)
                monthly_counts = await repo.lesson_plan_statistics_between(session, teacher, month_start, month_end)
                monthly_expected = sum(monthly_counts.values())
                monthly_submitted = monthly_counts.get("submitted", 0)
                monthly_preparation = dict(status="ready" if monthly_expected else "empty",
                    rate=round(monthly_submitted * 100 / monthly_expected, 1) if monthly_expected else None,
                    submitted_count=monthly_submitted, expected_count=monthly_expected)
            days = await read_portrait_calendar(
                session, user=user, teacher_id=teacher.id,
                date_from=week_start - timedelta(days=7), date_to=week_start + timedelta(days=6), own=own,
            )
        current = week_statistics(days, week_start)
        previous = week_statistics(days, week_start - timedelta(days=7))
        current["previous_periods"] = previous["periods"]
        current["delta"] = (
            current["periods"] - previous["periods"]
            if current["status"] == previous["status"] == "ready" else None
        )
        return {
            "profile": profile,
            "period": {
                "term_name": term.term_name,
                "academic_year_no": year.academic_year_no,
                "start_date": term.start_date.isoformat(),
                "end_date": term.end_date.isoformat(),
            } if term else None,
            "week": {"start_date": week_start.isoformat(), "end_date": (week_start + timedelta(days=6)).isoformat()},
            "week_lessons": week_lessons(days, week_start),
            "workload": current, "classroom": classroom, "preparation": preparation,
            "monthly_preparation": monthly_preparation,
            "training": {"status": "not_integrated", "hours": None, "annual_target": None},
        }


service = PortraitOverviewService()
