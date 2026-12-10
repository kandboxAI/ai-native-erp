"""101 v1证据契约。检查登记完成情况，不将登记、排课或日志等同实际授课事实。"""
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from uuid import UUID
from app.core.exceptions import AppException
from app.framework.datetime_local import LOCAL_TIMEZONE, local_now
from .teaching_check_repository import repository as repo, MAX_ITEMS, PENDING_EVALUATION_REASON
from .timetable_repository import timetable_repository
from .schedule_action_calendar_service import read_action_day, teaching_lessons, lesson_interval
from .teacher_lesson_calendar_service import calendar_lesson_key

SOURCES = {
    'schedule': ('课表执行', '/education/timetable-query', '当前没有独立授课完成凭证；正式课表仅证明安排，不以排课认定已授课。本项暂不适用。'),
    'log': ('课堂教学日志', '/education/teaching-logs', '截至昨日的正式课次，按实际教师、日期、条目和起止时间核对已登记日志；不是考勤或课时认定。'),
    'lesson_plan': ('教案', '/education/lesson-plan-check', '已发布或关闭任务中，授课日期落在检查范围的应交教案；已提交计完成，退回计缺项。未发布任务不推定为零份。'),
    'homework': ('作业', '/education/homework-collection', '上课日期落在检查范围的已发布/关闭作业（未关联课次时按截止日期），以收件人应交记录为分母，已交且未退回计完成；不要求每节课必须布置作业。'),
    'attendance': ('课堂点名', '/students/attendance/sessions', '截至昨日的正式课次按班级、条目、日期及开始节次检查是否已有确认的课堂点名，草稿不计完成；不判断逐学生考勤完整性。'),
    'exam': ('考试', '/education/exam-grades', '检查范围内已确认统考的各班全科成绩发布情况；由班主任负责，不依赖排考场次，不改变原始成绩。'),
    'evaluation': ('听评课', '/education/lesson-evaluations', '听课日期落在检查范围的已发布/已批准任务，按评课人应评记录核对；审核通过才完成。'),
}
RULE_VERSION = 'teaching-check-v1'


@dataclass(frozen=True)
class CheckOwner:
    user_id: UUID | None = None
    teacher_name: str | None = None


async def actual_lessons(session, user, org_id, start, end):
    cache = {'date_from': start, 'date_to': end}
    result = []
    day = start
    while day <= end:
        term = await timetable_repository.term_on_date(session, org_id, day)
        if term:
            plan = await timetable_repository.current_published_plan(session, org_id, term.id, on_date=day)
            if plan is None:
                raise AppException('检查日期所属学期没有正式课表，请先核对课表发布与启用日期', 409)
            context = await timetable_repository.load_context(session, org_id, term.id, day)
            payload = await read_action_day(session, user=user, org_id=org_id, day=day,
                permission='education:teaching-check:stats', context=context, calendar_cache=cache)
            if payload.get('available') is False:
                raise AppException('该日期正式课表暂不可读取，请先核对发布状态和日期范围；不能当成没有课程', 409)
            for lesson in teaching_lessons(payload):
                begin, finish = lesson_interval(lesson, day)
                result.append((day, lesson, begin, finish))
                if len(result) > MAX_ITEMS:
                    raise AppException('本周期课次超过检查上限，请改用周检查', 409)
        day += timedelta(days=1)
    return result

def item(key, title, done, reason):
    return {'business_key': str(key), 'title_snapshot': title[:300], 'is_completed': bool(done), 'reason': reason}


def attendance_business_key(lesson, day):
    return f"{lesson['id']}:{day}:{lesson['class_id']}:{lesson['start_slot_id']}"


def exam_title(row):
    return ' · '.join(str(value) for value in (
        row.session_date, row.exam_name or '考试', row.class_name, row.course_name, row.slot_name,
        row.sheet_no or row.offering_no,
    ) if value)[:300]


async def resolve_items(session, user, org_id, source, business_keys):
    """Resolve responsibility from authorized source records; snapshot identities stay stable."""
    if not business_keys or source == 'schedule':
        return {}, {}
    people = {}
    titles = {}
    if source == 'attendance':
        days = {}
        for key in business_keys:
            try:
                _, raw_day, _, _ = key.split(':')
                day = date.fromisoformat(raw_day)
            except ValueError:
                continue
            days.setdefault(day, set()).add(key)
        for day, keys in days.items():
            try:
                lessons = await actual_lessons(session, user, org_id, day, day)
            except AppException:
                continue
            for _, lesson, _, _ in lessons:
                key = attendance_business_key(lesson, day)
                teacher = lesson.get('lead_teacher_id') or lesson.get('assistant_teacher_id')
                if key in keys and teacher:
                    people[key] = (None, UUID(str(teacher)))
    elif source == 'log':
        for key in business_keys:
            try:
                _, _, teacher, _ = key.split(':', 3)
                people[key] = (None, UUID(teacher))
            except ValueError:
                continue
    else:
        ids = {}
        for key in business_keys:
            try:
                ids[UUID(key)] = key
            except ValueError:
                continue
        if not ids:
            return {}, {}
        if source == 'exam':
            rows = await repo.exam_details(session, org_id, ids)
            leads = {}
            if rows:
                for exam_id, teacher_id in await repo.exam_lead_teachers(session, org_id, [row.id for row in rows]):
                    leads.setdefault(exam_id, set()).add(teacher_id)
            for row in rows:
                key = ids[row.id]
                teachers = leads.get(row.id, set())
                teacher = next(iter(teachers)) if len(teachers) == 1 else None
                people[key] = (None, teacher)
                titles[key] = exam_title(row)
        else:
            people = {ids[id]: (account, teacher)
                for id, account, teacher in await repo.source_owners(session, org_id, source, ids)}
    teachers = await repo.teacher_accounts(session, org_id, {teacher for account, teacher in people.values()
        if account is None and teacher is not None})
    owners = {}
    for key, (account, teacher) in people.items():
        teacher_account, teacher_name = teachers.get(teacher, (None, None))
        owners[key] = CheckOwner(account or teacher_account, teacher_name)
    return owners, titles


async def collect(session, user, org_id, start, end, key, lessons):
    start_at = datetime.combine(start, time.min, LOCAL_TIMEZONE)
    end_at = datetime.combine(end + timedelta(days=1), time.min, LOCAL_TIMEZONE)
    if key == 'schedule':
        return []
    if key in {'log', 'attendance'}:
        if isinstance(lessons, Exception):
            raise lessons
        result = {}
        if key == 'log':
            rows = await repo.log_keys(session, org_id, start, end)
            found = {(str(entry), day, str(teacher), lesson_key)
                for entry, day, teacher, begin, finish, lesson_key in rows}
        else:
            found = {(str(entry), day, str(klass), str(slot)) for entry, day, klass, slot in await repo.attendance_keys(session, org_id, start, end)}
        for day, lesson, begin, finish in lessons:
            label = f"{day} {lesson.get('class_name', '')} {lesson.get('course_name', '')} {begin:%H:%M}—{finish:%H:%M}"
            if key == 'log':
                teachers = {lesson[k] for k in ('lead_teacher_id', 'assistant_teacher_id') if lesson.get(k)}
                if not teachers:
                    raise AppException('正式课次缺少实际教师，无法确定课堂日志应交数量', 409)
                for teacher in teachers:
                    lesson_key = calendar_lesson_key(lesson,day,begin,finish)
                    identity = (str(lesson['id']), day, str(teacher), lesson_key)
                    business = f"{lesson['id']}:{day}:{teacher}:{lesson_key}"
                    done = identity in found
                    if business in result:
                        raise AppException('同一教师日期课次出现重复定位，无法可靠确定应交日志数量，请先核对正式课表', 409)
                    result[business] = item(business, label + " " + str(lesson.get("lead_teacher_name" if str(teacher) == str(lesson.get("lead_teacher_id")) else "assistant_teacher_name") or "实际任课教师"), done, '已登记课堂日志' if done else '尚未登记该实际课次的课堂日志')
            else:
                identity = (str(lesson['id']), day, str(lesson['class_id']), str(lesson['start_slot_id']))
                business = attendance_business_key(lesson, day)
                done = identity in found
                if business in result:
                    raise AppException('同一班级点名课次出现重复定位，请先核对当天课表和节次', 409)
                result[business] = item(business, label, done, '已登记课堂点名' if done else '尚未登记该班级课次的课堂点名')
        return list(result.values())
    if key == 'lesson_plan':
        return [item(id, f'{day} {klass} {course} {slot} 应交教案', status == 'submitted',
            '已提交教案' if status in {'submitted', 'approved'} else '教案未交或已被退回')
            for id, day, status, klass, course, slot in await repo.lesson_plans(session, org_id, start, end)]
    if key == 'homework':
        return [item(recipient, f'{title} · 学号 {student_no}', status in {'submitted', 'reviewed'} and not waiting,
            '作业已交' if status in {'submitted', 'reviewed'} and not waiting else '作业未交或退回待订正')
            for task, title, recipient, status, waiting, student_no in await repo.homework(session, org_id, start_at, end_at)]
    if key == 'exam':
        return [item(row.id, exam_title(row), row.status_code == 'published',
            '成绩已发布' if row.status_code == 'published' else '成绩单缺失或尚未发布')
            for row in await repo.exams(session, org_id, start, end)]
    if key == 'evaluation':
        return [item(id, f'{day} 听评课记录', status == 'approved', '已审核通过' if status == 'approved' else PENDING_EVALUATION_REASON if day >= local_now().date() else '评课未完成或尚未审核通过')
            for id, day, status in await repo.evaluations(session, org_id, start_at, end_at)]
    raise ValueError('unknown source')
