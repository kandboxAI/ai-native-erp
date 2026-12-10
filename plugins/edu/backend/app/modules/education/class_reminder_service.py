"""上课提醒与教师个人课表（需求 3 / B-3 尾项）。

需求原文：「并为**教师提供个人课表与上课提醒**。」

本模块交付
----------
1. :meth:`ClassReminderService.my_schedule` —— **教师个人课表**（PC 与小程序同源），
   按所选日期读取旧/新正式版本，叠加批准的学校停课、调休和调代课，
   展示本人实际授课及本人被调整的原安排，后者不计授课课时和提醒；
   整周读取复用同一事务的日期投影；
2. :meth:`ClassReminderService.send_daily_reminders` —— 每天早上给当天有课的主讲 / 协助教师
   发一条「今日课表」提醒；
3. :meth:`ClassReminderService.send_upcoming_reminders` —— 开课前 30 分钟发「即将上课」。

调代课叠加口径（与调课模块一致）
--------------------------------
``edu_sched_change`` 状态为 ``approved`` 时：
- ``original_entry_id + original_date`` 这一课次**对原教师不再成立**；
- ``target_entry_id + target_date``（换时间）或 ``original_entry_id + original_date``（代课/改自习）
  由 ``counterpart_teacher_id`` 上课。
实际授课与提醒先扣掉被调走的课次，再补上调进来的课次；
个人课表保留原卡片并标注无需本人授课，不将其作为授课事实。
"""

from __future__ import annotations

from .schedule_release_repository import effective_plan_condition
import asyncio
import logging
from contextlib import suppress,nullcontext
from datetime import date, datetime, time,timedelta
from typing import Any
from uuid import UUID

from sqlmodel import select

from app.auth.schemas import AuthenticatedUser
from app.framework.datetime_local import local_now
from app.framework.db.session import get_session_context

from .evaluation_support import EvaluationRepositoryBase, notify
from .models import EduScheduleEntry, EduSchedulePlan, EduTeacher
from .schedule_change_models import EduScheduleChange
from .substitute_recommender import occurrence_dates
from .timetable_repository import timetable_repository
from .timetable_service import slot_sort_key

logger = logging.getLogger(__name__)

PERM_VIEW = "education:schedule:view"
PERM_REMIND = "education:schedule:remind"

WEEKDAY_LABELS = {1: "星期一", 2: "星期二", 3: "星期三", 4: "星期四", 5: "星期五", 6: "星期六", 7: "星期日"}
TYPE_LABELS = {"swap": "调课", "substitute": "代课", "self_study": "改自习"}
# 开课前多少分钟发「即将上课」提醒
UPCOMING_MINUTES = 30


class ClassReminderService:
    # ─────────────── 个人课表 ───────────────

    async def my_schedule(self, current_user: AuthenticatedUser, *, day: date | None = None, session=None,calendar_cache=None) -> dict[str, Any]:
        """教师个人课表：默认今天，可指定日期。"""
        from .teacher_lesson_calendar_service import read_my_calendar
        target = day or local_now().date()
        async with (get_session_context() if session is None else nullcontext(session)) as session:
            payload=await read_my_calendar(session,user=current_user,day=target,calendar_cache=calendar_cache,include_adjustments=True)
            from .teacher_leave_repository import approved_lesson_items
            from .teacher_workload_accounting import lesson_accounting
            leave_items = (calendar_cache or {}).get('approved_leave_items')
            if leave_items is None:
                from .homework_repository import homework_repository
                identity = await homework_repository.current_teacher(session, current_user)
                leave_items = await approved_lesson_items(session, teacher_id=identity[0].id,
                    org_id=identity[0].org_id, start=target, end=target) if identity else []
            leave_keys = {(str(item.schedule_entry_id), item.occurrence_date) for item in leave_items}
        rows=[]
        teacher_id=payload['teacher']['teacher_id']
        slots={str(s['id']):s for s in payload.get('time_slots',[])}
        for lesson in payload.get('lessons',[]):
            fixed_duty = lesson.get('is_fixed_duty', False)
            code=lesson.get('occurrence_code','regular')
            role='lead' if teacher_id in {lesson.get('lead_teacher_id'),lesson.get('original_lead_teacher_id')} else 'assistant'
            accounting = lesson_accounting(lesson, teacher_id,
                on_leave=(str(lesson['id']), target) in leave_keys)
            is_teaching = accounting['actual'] > 0
            if code=='substituted' and is_teaching and accounting['added']:role='substitute'
            label={'substituted':'代课','moved_in':'调入','extra':'补课','self_study':'已改为自习',
                'moved_out':'已调出','cancelled':'已停课'}.get(code,'')
            if code=='substituted' and not is_teaching:
                replacement=lesson.get('lead_teacher_name') if role=='lead' else lesson.get('assistant_teacher_name')
                label=f"已由{replacement or '其他教师'}代课"
            if accounting['reason'] == '请假': label='已批准请假'
            if not is_teaching:
                label=(label or '已调整')+'，无需本人授课'
            if fixed_duty:
                role, label = 'homeroom', '自习巡视' if lesson.get('source_code')=='self_study_patrol' else '早读值班'
            slot=slots.get(str(lesson.get('start_slot_id')), {})
            rows.append(dict(accounting=accounting, is_fixed_duty=fixed_duty, occurrence_key=lesson.get('occurrence_key'),
                joint_group_no=lesson.get('joint_group_no'), schedule_entry_id=lesson['id'],offering_id=lesson['offering_id'],
                offering_no=lesson.get('offering_no',''),class_id=lesson['class_id'],
                class_name=lesson.get('class_name',''),course_name=lesson.get('course_name',''),
                lead_teacher_name=lesson.get('lead_teacher_name',''),room_id=lesson.get('room_id'),
                room_name=lesson.get('room_name',''),weekday=target.isoweekday(),
                weekday_label=WEEKDAY_LABELS[target.isoweekday()],start_slot_id=lesson['start_slot_id'],
                start_slot_name=slot.get('slot_name',slot.get('label','')),
                start_time=str(lesson.get('start_time') or '')[:5],end_time=str(lesson.get('end_time') or '')[:5],
                periods=lesson.get('consecutive_periods',1),role_code=role,
                role_label={'lead':'主讲','assistant':'协助','substitute':'代课','homeroom':'班主任值班'}[role],
                is_changed=not fixed_duty and (code!='regular' or accounting['reason']=='请假'),change_type_code=code,
                is_teaching=is_teaching,change_label=label,
                remark=(lesson.get('change') or {}).get('reason')))
        from .teacher_workload_accounting import merge_joint_lessons
        rows = merge_joint_lessons(rows)
        plan=payload.get('plan') or {}
        return dict(teacher=payload['teacher'],term_id=plan.get('term_id'),term_name=plan.get('term_name'),
            date=str(target),weekday=target.isoweekday(),weekday_label=WEEKDAY_LABELS[target.isoweekday()],
            list=rows,period_count=sum(r['periods'] for r in rows if r['is_teaching']),
            changed_periods=sum(r['periods'] for r in rows if r['is_changed']),
            changes=[],upcoming=next((r for r in rows if r['is_teaching'] or r.get('is_fixed_duty')),None),calendar_note=payload.get('calendar_note'),
            plan=payload.get('plan'),available=payload.get('available',False))

    async def my_calendar(self,user,*,date_from,date_to):
        from app.core.exceptions import AppException
        from .homework_repository import homework_repository
        if date_to<date_from or (date_to-date_from).days>30:
            raise AppException('请选择先后顺序正确、且不超过31天的日期范围',422)
        cache={'date_from':date_from,'date_to':date_to}
        days=[];day=date_from
        async with get_session_context() as session:
            identity = await homework_repository.current_teacher(session, user)
            if identity is None:
                return {'has_teacher': False, 'days': []}
            from .teacher_leave_repository import approved_between, approved_lesson_items
            from .teacher_leave_service import LEAVE_TYPE_LABELS
            from app.framework.datetime_local import to_local_datetime
            teacher = identity[0]
            leaves = await approved_between(session, [teacher.id], date_from, date_to)
            cache['approved_leave_items'] = await approved_lesson_items(session, teacher_id=teacher.id,
                org_id=teacher.org_id, start=date_from, end=date_to)
            while day<=date_to:
                try:
                    days.append(await self.my_schedule(user,day=day,session=session,calendar_cache=cache))
                except AppException as exc:
                    if exc.status_code in {401,403}:raise
                    days.append(dict(date=str(day),error=exc.message,list=[]))
                day+=timedelta(days=1)
            for pane in days:
                target = date.fromisoformat(pane['date'])
                pane['leaves'] = [dict(leave_type=LEAVE_TYPE_LABELS.get(row.leave_type_code, '其他'),
                    from_at=to_local_datetime(row.from_at).isoformat(), to_at=to_local_datetime(row.to_at).isoformat())
                    for row in leaves if row.org_id == teacher.org_id
                    and to_local_datetime(row.from_at).date() <= target <= to_local_datetime(row.to_at).date()]
        return {'has_teacher': True, 'days': days}

    # ─────────────── 内部工具 ───────────────

    async def _teacher(self, session, current_user: AuthenticatedUser) -> EduTeacher | None:
        """当前登录人的教师档案：按 ``party_id`` 反查（**不按角色编号**）。"""
        if current_user.party_id is None:
            return None
        return (
            await session.exec(
                select(EduTeacher).where(
                    EduTeacher.party_id == current_user.party_id,
                    EduTeacher.deleted_at.is_(None),
                    EduTeacher.is_active.is_(True),
                )
            )
        ).first()

    async def _published_entries(self, session, org_id: UUID, term_id: UUID) -> list[EduScheduleEntry]:
        rows = (
            await session.exec(
                select(EduScheduleEntry)
                .join(EduSchedulePlan, EduSchedulePlan.id == EduScheduleEntry.plan_id)
                .where(
                    EduScheduleEntry.org_id == org_id,
                    await effective_plan_condition(session),
                    EduSchedulePlan.term_id == term_id,
                )
            )
        ).all()
        return list(rows)

    async def _approved_changes(
        self, session, org_id: UUID, start: date, end: date
    ) -> list[EduScheduleChange]:
        from .schedule_change_repository import schedule_change_repository
        return await schedule_change_repository.approved_between(session, org_id, start, end)

    def _day_lessons(
        self,
        teacher_id: UUID,
        day: date,
        *,
        term,
        context,
        entries: list[EduScheduleEntry],
        changes: list[EduScheduleChange],
        teacher_names: dict[UUID, str] | None = None,
    ) -> list[dict[str, Any]]:
        """把「每周固定」的课表条目展开成某天的课次，并叠加当日生效的调代课。"""
        teacher_names = teacher_names or {}
        entry_index = {row.id: row for row in entries}
        replacements = {}
        for change in changes:
            if change.change_type_code == "swap" and change.target_entry_id:
                # 同时替换交换双方各自的具体课次，跨周也只影响指定日期。
                replacements[(change.original_entry_id, change.original_date)] = (change.target_entry_id, change)
                replacements[(change.target_entry_id, change.target_date)] = (change.original_entry_id, change)
            else:
                replacements[(change.original_entry_id, change.original_date)] = (change.original_entry_id, change)
        rows = []
        for destination in entries:
            replacement = replacements.get((destination.id, day))
            if replacement is None and day not in set(occurrence_dates(destination, term, day, day)):
                continue
            source_id, change = replacement if replacement else (destination.id, None)
            source = entry_index.get(source_id)
            offering = context.offerings.get(source.offering_id) if source else None
            if offering is None:
                continue
            teachers = self._teachers_of(context, offering.id)
            if change and change.change_type_code in {"substitute", "self_study"}:
                teachers.discard(change.applicant_teacher_id)
                if change.counterpart_teacher_id:
                    teachers.add(change.counterpart_teacher_id)
            if teacher_id not in teachers:
                continue
            row = self._lesson_row(source, offering, context, day=day, teacher_id=teacher_id, teacher_names=teacher_names)
            if change:
                row.update(is_changed=True, change_type_code=change.change_type_code,
                    change_label=TYPE_LABELS.get(change.change_type_code, change.change_type_code), remark=change.reason)
                row.update(start_slot_name=self._slot_name(context, destination.start_slot_id),
                    start_time=self._slot_time(context, destination.start_slot_id),
                    end_time=self._slot_end_time(context, destination.start_slot_id, int(destination.consecutive_periods or 1)),
                    room_name=self._room_name(context, destination.room_id), room_id=str(destination.room_id) if destination.room_id else None)
            rows.append(row)

        rows.sort(key=lambda item: (item["start_time"] or "99:99", item["start_slot_name"] or ""))
        for row in rows:
            row.setdefault("weekday_label", WEEKDAY_LABELS.get(day.isoweekday(), ""))
        return rows

    @staticmethod
    def _day_changes(teacher_id, day, *, context, entries, changes) -> list[dict[str, Any]]:
        """记录当日调入与调出影响，独立于实际授课列表。"""
        index = {entry.id: entry for entry in entries}
        impacts = []
        for change in changes:
            endpoints = [(change.original_entry_id, change.original_date)]
            if change.change_type_code == "swap" and change.target_entry_id:
                endpoints.append((change.target_entry_id, change.target_date))
            for entry_id, target in endpoints:
                entry = index.get(entry_id)
                if target != day or entry is None:
                    continue
                original_teachers = ClassReminderService._teachers_of(context, entry.offering_id)
                if change.change_type_code == "swap":
                    other_id = change.target_entry_id if entry_id == change.original_entry_id else change.original_entry_id
                    other = index.get(other_id)
                    incoming_teachers = ClassReminderService._teachers_of(context, other.offering_id) if other else set()
                    if teacher_id not in original_teachers | incoming_teachers:
                        continue
                    label = "调课（调出）" if teacher_id in original_teachers else "调课（调入）"
                else:
                    if teacher_id not in {change.applicant_teacher_id, change.counterpart_teacher_id}:
                        continue
                    label = "由他人代课" if teacher_id == change.applicant_teacher_id else "代他人上课"
                    if change.change_type_code == "self_study":
                        label = "改为自习"
                offering = context.offerings.get(entry.offering_id)
                course = context.courses.get(offering.course_id) if offering else None
                impacts.append({"entry_id": str(entry_id), "change_type_code": change.change_type_code,
                    "label": label, "course_name": course.course_name if course else "",
                    "periods": int(entry.consecutive_periods or 1), "reason": change.reason})
        return impacts

    @staticmethod
    def _teachers_of(context, offering_id: UUID, *, extra: UUID | None = None) -> set[UUID]:
        ids = {context.lead_of(offering_id), context.assistant_of(offering_id)}
        if extra:
            ids.add(extra)
        return {value for value in ids if value}

    @staticmethod
    def _target_entry(entry_index: dict[UUID, EduScheduleEntry], change: EduScheduleChange) -> EduScheduleEntry | None:
        return entry_index.get(change.target_entry_id) if change.target_entry_id else None

    @staticmethod
    def _slot_row(context, slot_id: UUID):
        return context.slots.get(slot_id)

    def _slot_name(self, context, slot_id: UUID) -> str:
        row = self._slot_row(context, slot_id)
        return row.slot_name if row else ""

    def _slot_time(self, context, slot_id: UUID) -> str:
        row = self._slot_row(context, slot_id)
        return row.start_time.strftime("%H:%M") if row and row.start_time else ""

    def _slot_end_time(self, context, slot_id: UUID, periods: int) -> str:
        slots = sorted((item for item in context.slots.values() if item.is_schedulable), key=slot_sort_key)
        start = next((index for index, item in enumerate(slots) if item.id == slot_id), None)
        if start is None:
            return ""
        last = slots[min(start + periods - 1, len(slots) - 1)]
        return last.end_time.strftime("%H:%M") if last.end_time else ""

    def _room_name(self, context, room_id: UUID | None) -> str:
        row = context.rooms.get(room_id) if room_id else None
        return row.room_name if row else ""

    def _lesson_row(
        self,
        entry: EduScheduleEntry,
        offering,
        context,
        *,
        day: date,
        teacher_id: UUID,
        teacher_names: dict[UUID, str],
    ) -> dict[str, Any]:
        slots = sorted((row for row in context.slots.values() if row.is_schedulable), key=slot_sort_key)
        start = next((index for index, row in enumerate(slots) if row.id == entry.start_slot_id), None)
        selected = slots[start : start + int(entry.consecutive_periods or 1)] if start is not None else []
        lead_id = context.lead_of(offering.id)
        student_class = context.classes.get(offering.class_id)
        course = context.courses.get(offering.course_id)
        role = "lead" if lead_id == teacher_id else ("assistant" if context.assistant_of(offering.id) == teacher_id else "substitute")
        return {
            "schedule_entry_id": str(entry.id),
            "offering_id": str(offering.id),
            "offering_no": offering.offering_no,
            "class_id": str(offering.class_id),
            "class_name": student_class.class_name if student_class else "",
            "course_name": course.course_name if course else "",
            "lead_teacher_name": teacher_names.get(lead_id, "") if lead_id else "",
            "room_id": str(entry.room_id) if entry.room_id else None,
            "room_name": self._room_name(context, entry.room_id),
            "weekday": day.isoweekday(),
            "start_slot_id": str(entry.start_slot_id),
            "start_slot_name": selected[0].slot_name if selected else "",
            "start_time": selected[0].start_time.strftime("%H:%M") if selected else "",
            "end_time": selected[-1].end_time.strftime("%H:%M") if selected else "",
            "periods": int(entry.consecutive_periods or 1),
            "week_pattern_code": entry.week_pattern_code,
            "role_code": role,
            "role_label": {"lead": "主讲", "assistant": "协助", "substitute": "代课"}.get(role, role),
            "weekday_label": WEEKDAY_LABELS.get(day.isoweekday(), ""),
            "is_changed": False,
            "change_type_code": None,
            "change_label": None,
            "remark": None,
        }

    # ─────────────── 上课提醒 ───────────────

    async def send_daily_reminders(self) -> int:
        """当天有课的主讲 / 协助教师各发一条提醒（按 event_key 去重，一天只发一次）。"""
        today = local_now().date()
        count = 0
        async with get_session_context() as session:
            for teacher, name, lessons in await self._today_lessons(session, today):
                user_ids = await self._user_ids(session, [teacher.party_id])
                if not user_ids or not lessons:
                    continue
                lines = [
                    f"{item['start_time']} {item['course_name']}（{item['class_name']}，{item['room_name'] or '未定场地'}）"
                    for item in lessons[:5]
                ]
                more = f" 等 {len(lessons)} 节" if len(lessons) > 5 else ""
                duty_count = sum(bool(item.get('is_fixed_duty')) for item in lessons)
                title = f"今日有 {len(lessons)} 节课" if not duty_count else '今日安排：'+'、'.join(
                    [f'{len(lessons)-duty_count}节课'] * bool(len(lessons)-duty_count) + [f'{duty_count}项早读值班'])
                await notify(
                    session,
                    scene_code="education.class_reminder",
                    business_type="education_teacher_schedule",
                    business_id=teacher.id,
                    event_key=f"education.class_reminder.daily:{teacher.id}:{today.isoformat()}",
                    org_id=teacher.org_id,
                    payload={
                        "title": title,
                        "content": f"{name}老师，今天的{'安排' if duty_count else '课'}：{'；'.join(lines)}{more}",
                        "redirect_url": "/education/my-schedule",
                    },
                    recipients={"teachers": user_ids},
                )
                count += 1
            await session.commit()
        return count

    async def send_upcoming_reminders(self) -> int:
        """开课前 30 分钟提醒「即将上课」。"""
        now = local_now()
        today = now.date()
        count = 0
        async with get_session_context() as session:
            for teacher, _name, lessons in await self._today_lessons(session, today):
                soon = [item for item in lessons if 0 <= self._minutes_until(now.time(), item["start_time"]) <= UPCOMING_MINUTES]
                if not soon:
                    continue
                user_ids = await self._user_ids(session, [teacher.party_id])
                if not user_ids:
                    continue
                item = soon[0]
                await notify(
                    session,
                    scene_code="education.class_reminder",
                    business_type="education_teacher_schedule",
                    business_id=teacher.id,
                    event_key=(
                        f"education.class_reminder.upcoming:{teacher.id}:{today.isoformat()}"
                        f":{item['schedule_entry_id']}"
                    ),
                    org_id=teacher.org_id,
                    payload={
                        "title": ("即将开始自习巡视" if item.get('course_name')=='自习巡视' else "即将开始早读值班") if item.get('is_fixed_duty') else "即将上课",
                        "content": f"{item['start_time']} {item['start_slot_name']} {item['course_name']}"
                        f"（{item['class_name']}，{item['room_name'] or '未定场地'}）",
                        "redirect_url": "/education/my-schedule",
                    },
                    recipients={"teachers": user_ids},
                )
                count += 1
            await session.commit()
        return count

    @staticmethod
    def _minutes_until(now: time, start: str) -> int:
        if not start:
            return 10**6
        try:
            hour, minute = (int(part) for part in start.split(":")[:2])
        except ValueError:
            return 10**6
        return (hour * 60 + minute) - (now.hour * 60 + now.minute)

    async def _today_lessons(self, session, day: date):
        """所有租户当天有课教师 → ``[(teacher, name, lessons)]``。"""
        result = []
        for org_id in await timetable_repository.orgs_with_current_term(session):
            term = await timetable_repository.current_term(session, org_id)
            if term is None or day < term.start_date or day > term.end_date:
                continue
            context = await timetable_repository.load_context(session, org_id, term.id, day)
            if context is None:
                continue
            entries = await self._published_entries(session, org_id, term.id)
            changes = await self._approved_changes(session, org_id, day, day)
            from .morning_duty_service import morning_lessons,is_morning_slot
            from .scheduling_rules import friday_activity_name
            morning = []
            if any(is_morning_slot(s) or friday_activity_name(s,day.isoweekday()) for s in context.slots.values()):
                plan = await timetable_repository.current_published_plan(session, org_id, term.id, on_date=day)
                if plan:
                    from .schedule_calendar_adjustment_service import reminder_rule_for_date
                    from .exam_register_calendar import events,label_for
                    rule = await reminder_rule_for_date(session,org_id,term.id,plan.id,day)
                    existing = [dict(class_id=str(context.offerings[e.offering_id].class_id),start_slot_id=str(e.start_slot_id))
                        for e in entries if e.offering_id in context.offerings and day in set(occurrence_dates(e,term,day,day))]
                    morning = morning_lessons(context,day,existing=existing,
                        teaching_date=rule.teaching_date if rule and rule.action_code=='teaching_date' else None,
                        closed=bool(rule and rule.action_code=='cancelled') or bool(label_for(await events(session,org_id,day,day),day)))
                    from .teacher_leave_repository import approved_between
                    from app.framework.datetime_local import to_local_datetime
                    leaves = await approved_between(session,[UUID(r['lead_teacher_id']) for r in morning if r['lead_teacher_id']],day,day)
                    morning = [r for r in morning if r['lead_teacher_id'] and not any(
                        str(leave.teacher_id)==r['lead_teacher_id'] and to_local_datetime(leave.from_at).replace(tzinfo=None)<datetime.combine(day,time.fromisoformat(r['end_time']))
                        and to_local_datetime(leave.to_at).replace(tzinfo=None)>datetime.combine(day,time.fromisoformat(r['start_time'])) for leave in leaves)]
            grouped: dict[UUID, list[dict[str, Any]]] = {}
            for duty in morning:
                grouped.setdefault(UUID(duty['lead_teacher_id']), [])
            for entry in entries:
                offering = context.offerings.get(entry.offering_id)
                if offering is None or day not in set(occurrence_dates(entry, term, day, day)):
                    continue
                for teacher_id in self._teachers_of(context, offering.id):
                    grouped.setdefault(teacher_id, [])
            people = await EvaluationRepositoryBase().teachers(session, list(grouped))
            for teacher_id in grouped:
                info = people.get(teacher_id)
                teacher = info["teacher"] if info else None
                if teacher is None:
                    continue
                lessons = self._day_lessons(
                    teacher_id,
                    day,
                    term=term,
                    context=context,
                    entries=entries,
                    changes=changes,
                    teacher_names={key: value["name"] for key, value in people.items()},
                )
                lessons.extend({**r,'schedule_entry_id':r['id'],'start_slot_name':context.slots[UUID(r['start_slot_id'])].slot_name,
                    'periods':0,'role_code':'homeroom','role_label':'班主任值班'} for r in morning if r['lead_teacher_id']==str(teacher_id))
                lessons.sort(key=lambda r:r.get('start_time') or '')
                result.append((teacher, info["name"] if info else teacher.teacher_no, lessons))
        return result

    async def _user_ids(self, session, party_ids: list[UUID | None]) -> list[UUID]:
        ids = [value for value in party_ids if value]
        if not ids:
            return []
        from app.modules.masterdata.models import MdPerson

        rows = (
            await session.exec(
                select(MdPerson.user_id).where(MdPerson.party_id.in_(ids), MdPerson.user_id.is_not(None))
            )
        ).all()
        return list(dict.fromkeys(rows))

    async def send_reminders_all_tenants(self) -> int:
        from app.framework.db.tenant import use_tenant_schema
        from app.framework.tenant_plugins import is_plugin_enabled_for_schema
        from app.modules.system.tenant_template import list_tenants

        total = 0
        for tenant in await list_tenants():
            try:
                if not await is_plugin_enabled_for_schema(tenant.schema_name, "edu"):
                    continue
                with use_tenant_schema(tenant.schema_name):
                    total += await self.send_daily_reminders()
            except Exception:  # noqa: BLE001 - 单个租户失败不影响其他租户
                logger.warning("class reminder failed for %s", tenant.schema_name, exc_info=True)
        return total

    async def send_upcoming_all_tenants(self) -> int:
        from app.framework.db.tenant import use_tenant_schema
        from app.framework.tenant_plugins import is_plugin_enabled_for_schema
        from app.modules.system.tenant_template import list_tenants

        total = 0
        for tenant in await list_tenants():
            try:
                if not await is_plugin_enabled_for_schema(tenant.schema_name, "edu"):
                    continue
                with use_tenant_schema(tenant.schema_name):
                    total += await self.send_upcoming_reminders()
            except Exception:  # noqa: BLE001 - 单个租户失败不影响其他租户
                logger.warning("upcoming reminder failed for %s", tenant.schema_name, exc_info=True)
        return total


class_reminder_service = ClassReminderService()

_task: asyncio.Task | None = None

# 轮询间隔：1 分钟。日常提醒按「当天第几小时」只发一次，即将上课按
# ``UPCOMING_MINUTES`` 每分钟判定一次（事件键自带日期与分钟，重复调用会被去重）。
_TICK_SECONDS = 60
# 每天几点发「今日课表」；早于第一节课即可，取 7:00。
_DAILY_HOUR = 7
_last_daily: date | None = None


async def run_class_reminder_once() -> None:
    """One scheduler tick; the existing services skip tenants without EDU enabled."""
    global _last_daily
    now = local_now()
    if now.hour == _DAILY_HOUR and _last_daily != now.date():
        await class_reminder_service.send_reminders_all_tenants()
        _last_daily = now.date()
    await class_reminder_service.send_upcoming_all_tenants()


async def _reminder_loop() -> None:
    while True:
        try:
            await run_class_reminder_once()
        except Exception:  # noqa: BLE001 - 提醒失败不得拖垮服务
            logger.warning("class reminder loop failed", exc_info=True)
        await asyncio.sleep(_TICK_SECONDS)


def start_class_reminder_worker() -> None:
    global _task
    if _task is None or _task.done():
        _task = asyncio.create_task(_reminder_loop())


async def stop_class_reminder_worker() -> None:
    global _task
    if _task is None:
        return
    _task.cancel()
    with suppress(asyncio.CancelledError):
        await _task
    _task = None


__all__ = [
    "PERM_REMIND",
    "PERM_VIEW",
    "TYPE_LABELS",
    "UPCOMING_MINUTES",
    "WEEKDAY_LABELS",
    "ClassReminderService",
    "class_reminder_service",
    "start_class_reminder_worker",
    "stop_class_reminder_worker",
]
