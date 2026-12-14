"""调代课（调课、代课、改自习）流程。

状态（字典 edu_schedule_change_status）：pending_counterpart 待对方确认 → pending_approval 待审批 → approved / rejected；
申请人可撤回（withdrawn）。流程记录写入通用操作日志。教师端按本人教师身份（current_user.party_id）识别，不按角色判断。
"""

from __future__ import annotations

import logging
from datetime import date, timedelta
from typing import Any
from uuid import UUID, uuid4

from pydantic import ValidationError
from sqlalchemy.exc import IntegrityError

from app.auth.schemas import AuthenticatedUser
from app.auth.scope_filters import ensure_org_access, resolve_effective_data_scope
from app.core.exceptions import AppException
from app.framework.datetime_local import local_now
from app.framework.db.models import utc_now
from app.framework.db.session import get_session_context

from .repository import persons_by_party
from .notification_content import schedule_change_notice
from .schedule_change_repository import schedule_change_repository
from .schemas import ScheduleChangeCreate, ScheduleChangeDecision, ScheduleChangeListQuery
from .service import validation_message
from .timetable_repository import TimetableContext, timetable_repository
from .timetable_service import resolve_school_org, slot_sort_key

logger = logging.getLogger(__name__)

TYPE_LABELS = {"swap": "调课", "substitute": "代课", "self_study": "改自习"}
STATUS_LABELS = {
    "draft": "草稿",
    "pending_counterpart": "待对方确认",
    "pending_approval": "待审批",
    "approved": "已通过",
    "rejected": "已驳回",
    "withdrawn": "已撤回",
}
EVENT_LABELS = {
    "submitted": "提交申请",
    "counterpart_confirmed": "相关教师确认",
    "counterpart_rejected": "相关教师拒绝",
    "approved": "审批通过",
    "rejected": "审批驳回",
    "withdrawn": "申请人撤回",
}
VIEW_PERMISSION = "education:schedule-change:view"
APPLY_PERMISSION = "education:schedule-change:apply"


class ScheduleChangeService:
    @staticmethod
    def _uuid(value: Any, label: str) -> UUID:
        try:
            return value if isinstance(value, UUID) else UUID(str(value))
        except (TypeError, ValueError) as exc:
            raise AppException(f"{label}格式不正确") from exc

    @staticmethod
    async def _org_id(current_user: AuthenticatedUser, permission: str) -> UUID:
        return await resolve_school_org(current_user, permission)

    @staticmethod
    def _parse_create(payload: dict[str, Any]) -> ScheduleChangeCreate:
        try:
            return ScheduleChangeCreate.model_validate(payload)
        except ValidationError as exc:
            raise AppException(validation_message(exc)) from exc

    @staticmethod
    def _parse_decision(payload: dict[str, Any]) -> ScheduleChangeDecision:
        try:
            return ScheduleChangeDecision.model_validate(payload)
        except ValidationError as exc:
            raise AppException("处理意见字段不正确") from exc

    async def _mobile_teacher(self, session: Any, current_user: AuthenticatedUser, org_no: str | None, *, org_id: UUID | None = None):
        """教师端：按本人人员身份找到在本校的教师档案。"""
        if org_id is not None:
            ensure_org_access(current_user, org_id, VIEW_PERMISSION)
        elif org_no and org_no.strip():
            org_id = await timetable_repository.org_id_by_no(session, org_no.strip())
            if org_id is None:
                raise AppException("学校不存在", status_code=404)
            ensure_org_access(current_user, org_id, VIEW_PERMISSION)
        else:
            org_id = await self._org_id(current_user, VIEW_PERMISSION)
        teacher = await timetable_repository.teacher_by_party(session, current_user.party_id, org_id)
        if teacher is None:
            raise AppException("当前账号没有本校教师身份，请联系管理员在教师管理中关联账号", status_code=403)
        return org_id, teacher

    async def _load_scope(self, session: Any, org_id: UUID, on_date: date | None = None, *, lock=False):
        term = (await timetable_repository.term_on_date(session,org_id,on_date) if on_date else
                await timetable_repository.current_term(session, org_id))
        if term is None:
            raise AppException("当前学校尚未设置当前学期")
        if on_date and lock:
            await timetable_repository.lock_terms_for_dates(session,org_id,on_date,on_date)
        plan = await timetable_repository.current_published_plan(session, org_id, term.id,on_date=on_date)
        if plan is None:
            raise AppException("当前学期尚未发布课表")
        context = await timetable_repository.load_context(session, org_id, term.id,on_date)
        if context is None:
            raise AppException("当前学期课表上下文不存在")
        entries = await timetable_repository.list_entries(session, org_id, plan.id)
        return term, plan, context, entries, {row.id: row for row in entries}

    @staticmethod
    def _slot_ids(entry: Any, context: Any) -> list[UUID]:
        slots = sorted((item for item in context.slots.values() if item.is_schedulable), key=slot_sort_key)
        start = next((index for index, item in enumerate(slots) if item.id == entry.start_slot_id), None)
        if start is None:
            raise AppException("课表开始节次不存在")
        return [row.id for row in slots[start : start + int(entry.consecutive_periods or 1)]]

    def _ensure_occurrence_date(self, occurrence_date: date, entry: Any, term: Any, context: Any) -> None:
        if occurrence_date < term.start_date or occurrence_date > term.end_date:
            raise AppException("申请日期必须在当前学期范围内")
        now = local_now()
        slot = context.slots.get(entry.start_slot_id)
        if occurrence_date < now.date() or (
            occurrence_date == now.date() and slot is not None and slot.start_time is not None and slot.start_time <= now.time()
        ):
            raise AppException("课程已经开始或结束，不能再发起或审批调整")

    @staticmethod
    def _teacher_role(entry: Any, teacher_id: UUID, context: Any) -> str | None:
        if context.lead_of(entry.offering_id) == teacher_id:
            return "lead"
        if context.assistant_of(entry.offering_id) == teacher_id:
            return "assistant"
        return None

    def _affected_original_entries(self, entry: Any, entries: list[Any], context: Any, applicant_role: str) -> list[Any]:
        offering = context.offerings.get(entry.offering_id)
        from .scheduling_rules import is_joint
        if applicant_role == "lead" and offering is not None and is_joint(offering):
            return [
                row
                for row in entries
                if row.weekday == entry.weekday
                and row.start_slot_id == entry.start_slot_id
                and row.consecutive_periods == entry.consecutive_periods
                and context.offerings.get(row.offering_id)
                and context.offerings[row.offering_id].joint_group_no == offering.joint_group_no
            ]
        return [entry]

    @staticmethod
    def _entry_summary(entry: Any | None, context: TimetableContext) -> dict[str, Any] | None:
        if entry is None:
            return None
        offering = context.offerings.get(entry.offering_id)
        course = context.courses.get(offering.course_id) if offering else None
        klass = context.classes.get(offering.class_id) if offering else None
        room = context.rooms.get(entry.room_id) if entry.room_id else None
        slot = context.slots.get(entry.start_slot_id)
        lead_id = context.lead_of(entry.offering_id)
        assistant_id = context.assistant_of(entry.offering_id)
        return {
            "id": str(entry.id),
            "class_id": str(offering.class_id) if offering else None,
            "class_no": klass.class_no if klass else None,
            "class_name": klass.class_name if klass else "",
            "course_id": str(offering.course_id) if offering else None,
            "course_name": course.course_name if course else "",
            "weekday": entry.weekday,
            "slot_id": str(entry.start_slot_id),
            "slot_name": slot.slot_name if slot else "",
            "start_time": slot.start_time.strftime("%H:%M") if slot and slot.start_time else None,
            "consecutive_periods": entry.consecutive_periods,
            "room_name": room.room_name if room else "",
            "room_id": str(entry.room_id) if entry.room_id else None,
            "lead_teacher_id": str(lead_id) if lead_id else None,
            "lead_teacher_name": context.teacher_name(lead_id),
            "assistant_teacher_id": str(assistant_id) if assistant_id else None,
            "assistant_teacher_name": context.teacher_name(assistant_id),
            "delivery_mode_code": offering.delivery_mode_code if offering else "offline",
            "joint_group_no": offering.joint_group_no if offering else None,
        }

    def _serialize(self, row: Any, context: TimetableContext, entry_map: dict[UUID, Any], audits: list[dict[str, Any]] | None = None) -> dict[str, Any]:
        applicant = context.teachers.get(row.applicant_teacher_id)
        counterpart = context.teachers.get(row.counterpart_teacher_id) if row.counterpart_teacher_id else None
        original = entry_map.get(row.original_entry_id)
        role = self._teacher_role(original, row.applicant_teacher_id, context) if original else None
        affected = self._affected_original_entries(original, list(entry_map.values()), context, role or "lead") if original else []
        classes: list[dict[str, Any]] = []
        for entry in affected:
            summary = self._entry_summary(entry, context)
            if summary and summary["class_id"] and all(item["id"] != summary["class_id"] for item in classes):
                classes.append({"id": summary["class_id"], "class_no": summary["class_no"], "class_name": summary["class_name"]})
        audits = audits or []
        counterpart_audit = next((item for item in audits if item["event"].startswith("counterpart_")), None)
        review_audit = next((item for item in audits if item["event"] in {"approved", "rejected"}), None)
        return {
            "id": str(row.id),
            "change_no": row.change_no,
            "change_type_code": row.change_type_code,
            "change_type_label": TYPE_LABELS.get(row.change_type_code, row.change_type_code),
            "status_code": row.status_code,
            "status_label": STATUS_LABELS.get(row.status_code, row.status_code),
            "applicant_teacher_id": str(row.applicant_teacher_id),
            "applicant_teacher_name": context.teacher_name(row.applicant_teacher_id),
            "applicant_teacher_no": applicant.teacher_no if applicant else "",
            "applicant_role": role,
            "counterpart_teacher_id": str(row.counterpart_teacher_id) if row.counterpart_teacher_id else None,
            "counterpart_teacher_name": context.teacher_name(row.counterpart_teacher_id),
            "counterpart_teacher_no": counterpart.teacher_no if counterpart else "",
            "original_date": row.original_date.isoformat(),
            "target_date": row.target_date.isoformat() if row.target_date else None,
            "original_entry": self._entry_summary(original, context),
            "target_entry": self._entry_summary(entry_map.get(row.target_entry_id), context) if row.target_entry_id else None,
            "affected_classes": classes,
            "reason": row.reason,
            "counterpart_note": counterpart_audit["note"] if counterpart_audit else None,
            "review_note": review_audit["note"] if review_audit else None,
            "reviewed_at": review_audit["created_at"] if review_audit else None,
            "submitted_at": row.submitted_at.isoformat() if row.submitted_at else None,
            "counterpart_confirmed_at": row.counterpart_confirmed_at.isoformat() if row.counterpart_confirmed_at else None,
            "wf_instance_id": str(row.wf_instance_id) if row.wf_instance_id else None,
            "created_at": row.created_at.isoformat() if row.created_at else None,
            "audits": [
                {
                    **item,
                    "event_label": EVENT_LABELS.get(item["event"], item["event"]),
                    "to_status_label": STATUS_LABELS.get(item["to_status"], item["to_status"]),
                }
                for item in audits
            ],
        }

    async def _notify(
        self, session: Any, row: Any, context: TimetableContext, entry_map: dict[UUID, Any], *, event: str, actor_id: UUID | None = None
    ) -> None:
        """站内通知（场景 education.schedule_change，参与人 applicant / counterpart）；通知失败不影响调代课流程。"""
        if event == "approved":
            # 批准由生效通知覆盖申请双方及班级关系人，避免重复收到审批/生效两条。
            return
        try:
            from app.modules.notification_center.service import notify
        except Exception:  # noqa: BLE001
            logger.warning("notification center unavailable", exc_info=True)
            return
        teachers = [context.teachers.get(row.applicant_teacher_id), context.teachers.get(row.counterpart_teacher_id)]
        persons = await persons_by_party(session, {teacher.party_id for teacher in teachers if teacher is not None})

        def user_ids(teacher_id):
            teacher = context.teachers.get(teacher_id) if teacher_id else None
            person = persons.get(teacher.party_id) if teacher else None
            return [person.user_id] if person and person.user_id else []

        original = self._entry_summary(entry_map.get(row.original_entry_id), context)
        try:
            async with session.begin_nested():
                applicant = context.teacher_name(row.applicant_teacher_id) or "申请教师"
                actor = await schedule_change_repository.actor_name(session, actor_id)
                if original:
                    entry = entry_map[row.original_entry_id]
                    role = self._teacher_role(entry, row.applicant_teacher_id, context) or "lead"
                    affected = self._affected_original_entries(entry, list(entry_map.values()), context, role)
                    names = [self._entry_summary(item, context)["class_name"] for item in affected]
                    original["class_name"] = "、".join(dict.fromkeys(filter(None, names))) or original["class_name"]
                message = schedule_change_notice(row, applicant=applicant,
                    counterpart=context.teacher_name(row.counterpart_teacher_id) or "相关教师",
                    original=original, target=self._entry_summary(entry_map.get(row.target_entry_id), context),
                    event=event, actor=actor or (applicant if event == "withdrawn" else "处理人"), now=local_now())
                await notify(
                    session,
                    scene_key="education.schedule_change",
                    actors={"applicant": user_ids(row.applicant_teacher_id), "counterpart": user_ids(row.counterpart_teacher_id)},
                    business_type_code="edu_sched_change",
                    business_id=row.id,
                    payload={
                        **message,
                        "change_no": row.change_no,
                        "status": STATUS_LABELS.get(row.status_code, row.status_code),
                        "redirect_url": "/education/schedule-changes",
                    },
                    org_id=row.org_id,
                    event_key=f"education.schedule_change:{row.id}:{event}",
                    source_module_code="education",
                    created_by=actor_id,
                )
        except Exception:  # noqa: BLE001
            logger.warning("schedule change notification skipped", exc_info=True)

    async def _create(self, session: Any, org_id: UUID, item: ScheduleChangeCreate, applicant_id: UUID, *, actor_user_id: UUID | None, user) -> dict[str, Any]:
        term, plan, context, entries, entry_map = await self._load_scope(session, org_id,item.original_date,lock=True)
        from .schedule_action_calendar_service import read_action_day,teaching_lessons,dated_entry
        actual=await read_action_day(session,user=user,org_id=org_id,day=item.original_date,
            permission='education:schedule-change:apply',context=context)
        lessons=teaching_lessons(actual)
        original = entry_map.get(item.original_entry_id)
        if original is None:
            raise AppException("调课课程不属于当前已发布课表")
        original_lesson=next((r for r in lessons if r['id']==str(original.id)),None)
        if original_lesson is None:raise AppException('所选日期已停课或没有这节课，请重新选择实际课次',409)
        original=dated_entry(original,original_lesson)
        applicant = context.teachers.get(applicant_id)
        if applicant is None or not applicant.is_active:
            raise AppException("申请教师不存在或已离职")
        role=next((role for role in ('lead','assistant') if original_lesson.get(role+'_teacher_id')==str(applicant_id)),None)
        if role is None:
            raise AppException("申请教师不是该课程的主讲或协助教师")
        if item.change_type_code == "self_study" and role != "lead":
            raise AppException("改自习仅支持课程主讲教师发起")
        self._ensure_occurrence_date(item.original_date, original, term, context)
        actual_entries=[dated_entry(entry_map[UUID(r['id'])],r) for r in lessons if UUID(r['id']) in entry_map]
        affected = self._affected_original_entries(original, actual_entries, context, role)
        for entry in affected:
            if await schedule_change_repository.occurrence_is_active(session, org_id, entry.id, item.original_date):
                raise AppException("该课程日期已有进行中或已通过的调整申请")

        target = None
        counterpart_id = item.counterpart_teacher_id
        status_code = "pending_approval" if item.change_type_code == "self_study" or (
            item.change_type_code == "substitute" and counterpart_id is None) else "pending_counterpart"
        if item.change_type_code == "swap":
            target_plan=await timetable_repository.current_published_plan(session,org_id,term.id,on_date=item.target_date)
            if target_plan is None or target_plan.id!=plan.id:
                raise AppException('两个日期使用不同课表版本，不能直接互换；请分别在对应日期申请调整',409)
            if role != "lead":
                raise AppException("课程互换仅支持主讲教师发起")
            target = entry_map.get(item.target_entry_id)
            if target is None:
                raise AppException("被调课程不属于当前已发布课表")
            target_actual=await read_action_day(session,user=user,org_id=org_id,day=item.target_date,
                permission='education:schedule-change:apply',context=context)
            target_lesson=next((r for r in teaching_lessons(target_actual) if r['id']==str(target.id)),None)
            if target_lesson is None:raise AppException('目标日期已停课或没有这节课，请重新选择实际课次',409)
            target=dated_entry(target,target_lesson)
            self._ensure_occurrence_date(item.target_date, target, term, context)
            if item.original_entry_id == item.target_entry_id and item.original_date == item.target_date:
                raise AppException("调课课程和被调课程不能是同一课次")
            original_offering = context.offerings.get(original.offering_id)
            target_offering = context.offerings.get(target.offering_id)
            if not original_offering or not target_offering:
                raise AppException("课程开课计划不存在")
            if original_offering.class_id != target_offering.class_id:
                raise AppException("课程互换仅支持同一班级内进行")
            if original.consecutive_periods != target.consecutive_periods:
                raise AppException("课程互换要求两门课程的连排节数一致")
            from .scheduling_rules import is_joint
            if is_joint(original_offering) or is_joint(target_offering):
                raise AppException("合班或联班课程暂不支持单班课程互换，请申请代课")
            counterpart_id = UUID(target_lesson['lead_teacher_id']) if target_lesson.get('lead_teacher_id') else None
            if counterpart_id is None or counterpart_id == applicant_id:
                raise AppException("被调课程必须由另一位任课教师授课")
            if await schedule_change_repository.occurrence_is_active(session, org_id, target.id, item.target_date):
                raise AppException("被调课程日期已有进行中或已通过的调整申请")
            excluded = {original.id, target.id}
            self._ensure_actual_teacher_available(applicant_id,item.target_date,target,teaching_lessons(target_actual),context,excluded=excluded)
            self._ensure_actual_teacher_available(counterpart_id,item.original_date,original,lessons,context,excluded=excluded)
        elif item.change_type_code == "substitute" and counterpart_id is not None:
            if counterpart_id == applicant_id:
                raise AppException("代课教师不能选择申请教师本人")
            counterpart = context.teachers.get(counterpart_id)
            if counterpart is None or not counterpart.is_active:
                raise AppException("代课教师不存在或已离职")
            offering = context.offerings.get(original.offering_id)
            if offering is None:
                raise AppException("课程开课计划不存在")
            await self._ensure_substitute_not_on_leave(session, org_id, counterpart_id, item.original_date, original, context)
            self._ensure_actual_teacher_available(
                counterpart_id, item.original_date, original, lessons, context, excluded={row.id for row in affected}
            )

        now = utc_now()
        try:
            row = await schedule_change_repository.add_change(
                session,
                {
                    "org_id": org_id,
                    "change_no": f"TK-{local_now():%Y%m%d}-{uuid4().hex[:6].upper()}",
                    "change_type_code": item.change_type_code,
                    "applicant_teacher_id": applicant_id,
                    "original_entry_id": original.id,
                    "original_date": item.original_date,
                    "target_entry_id": target.id if target else None,
                    "target_date": item.target_date if target else None,
                    "counterpart_teacher_id": counterpart_id,
                    "reason": item.reason.strip(),
                    "status_code": status_code,
                    "submitted_at": now,
                    "created_by": actor_user_id,
                    "updated_by": actor_user_id,
                },
            )
            await schedule_change_repository.add_audit(
                session,
                row,
                event="submitted",
                action_code="submit",
                actor_user_id=actor_user_id,
                actor_teacher_id=applicant_id,
                from_status=None,
                to_status=status_code,
                note=item.reason.strip(),
            )
            await self._notify(session, row, context, entry_map, event="submitted", actor_id=actor_user_id)
            await session.commit()
        except IntegrityError as exc:
            await session.rollback()
            raise AppException("申请编号冲突，请重新提交", status_code=409) from exc
        return self._serialize(row, context, entry_map, await schedule_change_repository.audits(session, row.id))

    def _options_payload(self, term: Any, plan: Any, context: TimetableContext, entries: list[Any]) -> dict[str, Any]:
        return {
            "term": {"id": str(term.id), "term_name": term.term_name, "start_date": term.start_date.isoformat(), "end_date": term.end_date.isoformat()},
            "plan": {"id": str(plan.id), "plan_name": plan.plan_name},
            "entries": [self._entry_summary(row, context) for row in entries],
            "teachers": [
                {"value": str(row.id), "label": context.teacher_name(row.id) or row.teacher_no, "code": row.teacher_no}
                for row in sorted(context.teachers.values(), key=lambda item: item.teacher_no)
                if row.is_active
            ],
        }

    def _ensure_actual_teacher_available(self,teacher_id,day,destination,lessons,context,*,excluded):
        target=set(self._slot_ids(destination,context))
        from .substitute_recommender import slots_overlap
        if slots_overlap(target, {r.time_slot_id for r in context.unavailable if r.teacher_id==teacher_id and r.weekday==day.isoweekday()}, context):
            raise AppException('相关教师在目标时段设置了不可排时间',409)
        for row in lessons:
            if row['id'] in {str(i) for i in excluded}:continue
            if str(teacher_id) not in {row.get('lead_teacher_id'),row.get('assistant_teacher_id')}:continue
            from .timetable_service import timetable_service
            if timetable_service._times_overlap(context,target,{UUID(i) for i in row.get('occupied_slot_ids',[])}):
                raise AppException('相关教师在该日期的实际课表中已有课程',409)

    async def _ensure_substitute_not_on_leave(self, session, org_id, teacher_id, day, entry, context):
        from . import teacher_leave_repository as leave_repo
        from app.framework.datetime_local import to_local_datetime
        from datetime import datetime
        teacher = context.teachers.get(teacher_id)
        if teacher is None or not teacher.is_active:
            raise AppException("请选择在岗的代课教师", 409)
        slots = [context.slots[i] for i in self._slot_ids(entry, context)]
        if not slots or any(s.start_time is None or s.end_time is None for s in slots):
            raise AppException("该课次缺少明确起止时间，请先核对作息", 409)
        begin = to_local_datetime(datetime.combine(day, min(s.start_time for s in slots)))
        end = to_local_datetime(datetime.combine(day, max(s.end_time for s in slots)))
        for leave in await leave_repo.approved_between(session, [teacher_id], day, day):
            if leave.org_id == org_id and to_local_datetime(leave.from_at) < end and to_local_datetime(leave.to_at) > begin:
                raise AppException("代课教师在该时段已批准请假，请重新安排", 409)

    async def recommend_substitutes(self, entry_id, day, current_user, *, org_id=None, change_id=None):
        permission = "education:schedule-change:approve" if "education:schedule-change:approve" in current_user.permissions else APPLY_PERMISSION
        if permission not in current_user.permissions:
            raise AppException("没有安排代课的权限", 403)
        org_id = ensure_org_access(current_user, org_id, permission) if org_id else await self._org_id(current_user, permission)
        async with get_session_context() as session:
            _, _, context, _, entry_map = await self._load_scope(session, org_id, day)
            entry = entry_map.get(self._uuid(entry_id, "课次"))
            if entry is None:
                raise AppException("所选课次不存在", 404)
            if change_id:
                row = await schedule_change_repository.change(session, org_id, self._uuid(change_id, "申请"), user=current_user, permission=permission)
                if row is None or row.original_entry_id != entry.id or row.original_date != day:
                    raise AppException("申请与课次不匹配", 403)
                applicant_id = row.applicant_teacher_id
            else:
                teacher = await timetable_repository.teacher_by_party(session, current_user.party_id, org_id)
                applicant_id = teacher.id if teacher and permission != "education:schedule-change:approve" else None
                if permission != "education:schedule-change:approve":
                    from .schedule_action_calendar_service import read_action_day, teaching_lessons
                    actual = await read_action_day(session, user=current_user, org_id=org_id, day=day, permission=permission, context=context)
                    lesson = next((r for r in teaching_lessons(actual) if r["id"] == str(entry.id)), None)
                    if not lesson or str(applicant_id) not in {lesson.get("lead_teacher_id"), lesson.get("assistant_teacher_id")}:
                        raise AppException("只能为本人任课课次查询代课教师", 403)
            offering = context.offerings[entry.offering_id]
            from .teacher_leave_service import teacher_leave_service
            return await teacher_leave_service._recommend(session, org_id, entry, offering,
                context.courses[offering.course_id], day, exclude_teacher_id=applicant_id,
                user=current_user, permission=permission)

    async def _dated_options(self,session,user,org_id,day,context,entries,*,class_ids=None):
        from .schedule_action_calendar_service import read_action_day,teaching_lessons
        payload=await read_action_day(session,user=user,org_id=org_id,day=day,permission=VIEW_PERMISSION,context=context,class_ids=class_ids)
        raw={str(r.id):r for r in entries};result=[]
        for lesson in teaching_lessons(payload):
            if lesson['id'] not in raw:continue
            row=self._entry_summary(raw[lesson['id']],context)
            slot=context.slots.get(UUID(lesson['start_slot_id']))
            row.update({k:lesson.get(k) for k in ('lead_teacher_id','assistant_teacher_id','lead_teacher_name','assistant_teacher_name','room_id','room_name')})
            row.update(weekday=day.isoweekday(),occurrence_date=str(day),slot_id=lesson['start_slot_id'],
                slot_name=slot.slot_name if slot else '',consecutive_periods=lesson['consecutive_periods'])
            result.append(row)
        return result,payload.get('calendar_note')

    async def options(self, current_user: AuthenticatedUser, on_date: date | None = None) -> dict[str, Any]:
        on_date=on_date or local_now().date()
        org_id = await self._org_id(current_user, VIEW_PERMISSION)
        async with get_session_context() as session:
            term, plan, context, entries, _ = await self._load_scope(session, org_id,on_date)
            teacher = await timetable_repository.teacher_by_party(session, current_user.party_id, org_id)
            visible_classes=None
            if resolve_effective_data_scope(current_user, VIEW_PERMISSION) in {"related", "self"}:
                visible_classes = {row.class_id for row in context.offerings.values()
                    if teacher and teacher.id in {context.lead_of(row.id),context.assistant_of(row.id)}}
                visible_classes |= {class_id for class_id,teacher_id in context.head_teachers.items() if teacher and teacher.id==teacher_id}
            dated,note=await self._dated_options(session,current_user,org_id,on_date,context,entries)
            if visible_classes is not None:
                visible_classes |= {UUID(r['class_id']) for r in dated if teacher and str(teacher.id) in {r.get('lead_teacher_id'),r.get('assistant_teacher_id')}}
                dated=[r for r in dated if UUID(r['class_id']) in visible_classes]
            cover_teachers = await schedule_change_repository.cover_teachers_by_course(
                session, org_id, {UUID(row['course_id']) for row in dated},
                {row.id for row in context.teachers.values() if row.is_active})
        payload = self._options_payload(term, plan, context, entries)
        payload.update(entries=dated,on_date=str(on_date),calendar_note=note,cover_teachers_by_course=cover_teachers)
        payload["current_teacher_id"] = str(teacher.id) if teacher else None
        payload["can_choose_applicant"] = "education:schedule-change:apply" in current_user.permissions and resolve_effective_data_scope(current_user, "education:schedule-change:apply") in {"all", "organization"}
        return payload

    async def create(self, payload: dict[str, Any], current_user: AuthenticatedUser) -> dict[str, Any]:
        org_id = await self._org_id(current_user, "education:schedule-change:apply")
        item = self._parse_create(payload)
        async with get_session_context() as session:
            applicant_id = item.applicant_teacher_id
            if resolve_effective_data_scope(current_user, "education:schedule-change:apply") in {"related", "self"}:
                teacher = await timetable_repository.teacher_by_party(session, current_user.party_id, org_id)
                if teacher is None or (applicant_id is not None and applicant_id != teacher.id):
                    raise AppException("只能以本人教师身份发起申请", 403)
                applicant_id = teacher.id
            if applicant_id is None:
                teacher = await timetable_repository.teacher_by_party(session, current_user.party_id, org_id)
                if teacher is None:
                    raise AppException("请选择申请教师")
                applicant_id = teacher.id
            return await self._create(session, org_id, item, applicant_id, actor_user_id=current_user.user_id,user=current_user)

    @staticmethod
    def _participant_actions(item, teacher, user):
        teacher_id = str(teacher.id) if teacher else None
        is_applicant = bool(teacher_id and item["applicant_teacher_id"] == teacher_id)
        return {
            "is_applicant": is_applicant,
            "can_confirm": bool(
                teacher_id and item["counterpart_teacher_id"] == teacher_id
                and item["status_code"] == "pending_counterpart"
                and APPLY_PERMISSION in user.permissions
            ),
            "can_withdraw": is_applicant and item["status_code"] in {"pending_counterpart", "pending_approval"},
        }

    async def list_admin(self, payload: dict[str, Any], current_user: AuthenticatedUser) -> dict[str, Any]:
        org_id = await self._org_id(current_user, VIEW_PERMISSION)
        try:
            params = ScheduleChangeListQuery.model_validate(payload)
        except ValidationError as exc:
            raise AppException(validation_message(exc)) from exc
        async with get_session_context() as session:
            rows, total = await schedule_change_repository.list_changes(session, org_id, params, current_user, VIEW_PERMISSION)
            serialized=await self._serialize_dated_rows(session,org_id,rows)
            teacher = await timetable_repository.teacher_by_party(session, current_user.party_id, org_id)
            for item in serialized:
                item.update(self._participant_actions(item, teacher, current_user))
        return {
            "list": serialized,
            "total": total,
            "page": params.page,
            "page_size": params.page_size,
        }

    async def detail(self, change_id: str, current_user: AuthenticatedUser, *, org_id: UUID | None = None) -> dict[str, Any]:
        org_id = (ensure_org_access(current_user, org_id, VIEW_PERMISSION) if org_id is not None
            else await self._org_id(current_user, VIEW_PERMISSION))
        async with get_session_context() as session:
            row = await schedule_change_repository.change(session, org_id, self._uuid(change_id, "申请ID"), user=current_user)
            if row is None:
                raise AppException("调代课申请不存在", status_code=404)
            audits = await schedule_change_repository.audits(session, row.id)
            context, entry_map = await self._record_scope(session, org_id, row)
            teacher = await timetable_repository.teacher_by_party(session, current_user.party_id, org_id)
        item = self._serialize(row, context, entry_map, audits)
        return {**item, **self._participant_actions(item, teacher, current_user)}

    async def _record_scope(self, session, org_id, row, cache=None):
        """展示申请的原始来源；不要求该历史日期现在仍有正式课表。写操作仍严格按日期复验。"""
        plan = await schedule_change_repository.source_plan(session, org_id, row.original_entry_id)
        if plan is None:
            raise AppException('该调代课记录的原始课表来源缺失，请联系管理员核对历史记录', 409)
        key = (plan.id, row.original_date)
        if cache is not None and key in cache:
            return cache[key]
        context = await timetable_repository.load_context(session, org_id, plan.term_id, row.original_date)
        if context is None:
            raise AppException('该调代课记录的原始学期资料缺失，请联系管理员核对历史记录', 409)
        entries = await timetable_repository.list_entries(session, org_id, plan.id)
        value = (context, {entry.id: entry for entry in entries})
        if cache is not None:
            cache[key] = value
        return value

    async def _serialize_dated_rows(self,session,org_id,rows):
        contexts={};result=[]
        for row in rows:
            context,entry_map=await self._record_scope(session,org_id,row,contexts)
            result.append(self._serialize(row,context,entry_map))
        return result

    async def mobile_options(self, org_no: str | None, current_user: AuthenticatedUser, on_date: date | None = None) -> dict[str, Any]:
        on_date=on_date or local_now().date()
        async with get_session_context() as session:
            org_id, teacher = await self._mobile_teacher(session, current_user, org_no)
            term, plan, context, entries, _ = await self._load_scope(session, org_id,on_date)
            classes={row.class_id for row in context.offerings.values() if teacher.id in {context.lead_of(row.id),context.assistant_of(row.id)}}
            dated,note=await self._dated_options(session,current_user,org_id,on_date,context,entries)
            classes |= {UUID(r['class_id']) for r in dated if str(teacher.id) in {r.get('lead_teacher_id'),r.get('assistant_teacher_id')}}
            dated=[r for r in dated if UUID(r['class_id']) in classes]
            cover_teachers = await schedule_change_repository.cover_teachers_by_course(
                session, org_id, {UUID(row['course_id']) for row in dated},
                {row.id for row in context.teachers.values() if row.is_active})
        payload = self._options_payload(term, plan, context, entries)
        payload.update(entries=dated,on_date=str(on_date),calendar_note=note,cover_teachers_by_course=cover_teachers)
        payload["current_teacher_id"] = str(teacher.id)
        payload["applicant_entries"] = [
            row for row in payload["entries"] if str(teacher.id) in {row["lead_teacher_id"], row.get("assistant_teacher_id")}
        ]
        return payload

    async def mobile_create(self, payload: dict[str, Any], org_no: str | None, current_user: AuthenticatedUser) -> dict[str, Any]:
        async with get_session_context() as session:
            org_id, teacher = await self._mobile_teacher(session, current_user, org_no)
            item = self._parse_create({**payload, "applicant_teacher_id": teacher.id})
            return await self._create(session, org_id, item, teacher.id, actor_user_id=current_user.user_id,user=current_user)

    async def mobile_list(self, org_no: str | None, current_user: AuthenticatedUser) -> dict[str, Any]:
        async with get_session_context() as session:
            org_id, teacher = await self._mobile_teacher(session, current_user, org_no)
            mine, _ = await schedule_change_repository.list_changes(
                session, org_id, ScheduleChangeListQuery(page=1, page_size=100, applicant_teacher_id=teacher.id)
            )
            others, _ = await schedule_change_repository.list_changes(
                session, org_id, ScheduleChangeListQuery(page=1, page_size=100, counterpart_teacher_id=teacher.id)
            )
            rows = {row.id: row for row in [*mine, *others]}.values()
            result = await self._serialize_dated_rows(session,org_id,sorted(rows,key=lambda item:item.created_at,reverse=True))
        for item in result:
            item.update(self._participant_actions(item, teacher, current_user))
        return {"list": result, "pending_confirmations": sum(row["can_confirm"] for row in result)}

    async def counterpart_decide(self, change_id: str, payload: dict[str, Any], org_no: str | None,
                                 current_user: AuthenticatedUser, *, org_id: UUID | None = None) -> dict[str, Any]:
        if APPLY_PERMISSION not in current_user.permissions:
            raise AppException("没有处理调代课申请的权限", 403)
        decision = self._parse_decision(payload)
        if not decision.approved and not (decision.note or "").strip():
            raise AppException("请填写拒绝原因")
        async with get_session_context() as session:
            if org_id is None:
                org_id, teacher = await self._mobile_teacher(session, current_user, org_no)
            else:
                org_id, teacher = await self._mobile_teacher(session, current_user, org_no, org_id=org_id)
            ensure_org_access(current_user, org_id, APPLY_PERMISSION)
            row = await schedule_change_repository.change(session, org_id, self._uuid(change_id, "申请ID"), for_update=True)
            if row is None:
                raise AppException("调代课申请不存在", status_code=404)
            if row.status_code != "pending_counterpart":
                raise AppException("当前申请不在相关教师确认环节")
            if row.counterpart_teacher_id != teacher.id:
                raise AppException("只有指定的相关教师可以处理该申请", status_code=403)
            if decision.approved:
                _, _, context, _, entry_map = await self._load_scope(session, org_id, row.original_date, lock=True)
                await self._check_actual_change(session, row, current_user, context, entry_map, APPLY_PERMISSION)
            else:
                context, entry_map = await self._record_scope(session, org_id, row)
            next_status = "pending_approval" if decision.approved else "rejected"
            event = "counterpart_confirmed" if decision.approved else "counterpart_rejected"
            await schedule_change_repository.update_change(
                session,
                row,
                {"status_code": next_status, "counterpart_confirmed_at": utc_now(), "updated_at": utc_now(), "updated_by": current_user.user_id},
            )
            await schedule_change_repository.add_audit(
                session,
                row,
                event=event,
                action_code="approve",
                actor_user_id=current_user.user_id,
                actor_teacher_id=teacher.id,
                from_status="pending_counterpart",
                to_status=next_status,
                note=decision.note,
            )
            await self._notify(session, row, context, entry_map, event=event, actor_id=current_user.user_id)
            await session.commit()
            audits = await schedule_change_repository.audits(session, row.id)
        return self._serialize(row, context, entry_map, audits)

    async def _check_actual_change(self,session,row,user,context,entry_map,permission):
        from .schedule_action_calendar_service import read_action_day,teaching_lessons,dated_entry
        actual=await read_action_day(session,user=user,org_id=row.org_id,day=row.original_date,permission=permission,context=context)
        lessons=teaching_lessons(actual)
        for teacher_id in (row.applicant_teacher_id,row.counterpart_teacher_id):
            if teacher_id is not None:
                teacher=context.teachers.get(teacher_id)
                if teacher is None or not teacher.is_active:raise AppException('相关教师已停任，请重新选择在岗教师',409)
        original=entry_map.get(row.original_entry_id)
        lesson=next((r for r in lessons if r['id']==str(row.original_entry_id)),None)
        if original is None or lesson is None:raise AppException('原日期已停课或使用其他课表，请重新发起申请',409)
        if str(row.applicant_teacher_id) not in {lesson.get('lead_teacher_id'),lesson.get('assistant_teacher_id')}:
            raise AppException('原课次的实际任课教师已变化，请重新发起申请',409)
        original=dated_entry(original,lesson)
        self._ensure_occurrence_date(row.original_date,original,context.term,context)
        if row.change_type_code=='swap':
            target_actual=await read_action_day(session,user=user,org_id=row.org_id,day=row.target_date,permission=permission,context=context)
            if (target_actual.get('plan') or {}).get('id')!=(actual.get('plan') or {}).get('id'):
                raise AppException('两个日期使用不同课表版本，不能直接互换，请重新申请',409)
            target_lesson=next((r for r in teaching_lessons(target_actual) if r['id']==str(row.target_entry_id)),None)
            target=entry_map.get(row.target_entry_id)
            if target is None or target_lesson is None:raise AppException('目标日期已停课或没有该课程，请重新申请',409)
            if target_lesson.get('lead_teacher_id')!=str(row.counterpart_teacher_id):raise AppException('目标课次的任课教师已变化，请重新申请',409)
            target=dated_entry(target,target_lesson)
            self._ensure_occurrence_date(row.target_date,target,context.term,context)
            excluded={original.id,target.id}
            self._ensure_actual_teacher_available(row.applicant_teacher_id,row.target_date,target,teaching_lessons(target_actual),context,excluded=excluded)
            self._ensure_actual_teacher_available(row.counterpart_teacher_id,row.original_date,original,lessons,context,excluded=excluded)
        elif row.change_type_code=='substitute':
            offering=context.offerings[original.offering_id]
            if row.counterpart_teacher_id is None:
                raise AppException("请先安排代课教师后再审核通过", 409)
            if row.counterpart_teacher_id == row.applicant_teacher_id:
                raise AppException("不能安排申请教师本人代课", 409)
            await self._ensure_substitute_not_on_leave(session, row.org_id, row.counterpart_teacher_id, row.original_date, original, context)
            self._ensure_actual_teacher_available(row.counterpart_teacher_id,row.original_date,original,lessons,context,excluded={original.id})

    async def create_approved_from_leave(self, session, values: dict, current_user: AuthenticatedUser):
        """请假单级审批内创建已通过安排；复验执行日课表并参与调用方事务。"""
        from app.auth.scope_filters import ensure_org_access
        from .schedule_change_models import EduScheduleChange
        permission = "education:teacher-leave:approve"
        if permission not in current_user.permissions:
            raise AppException("没有审批教师请假的权限", 403)
        row = EduScheduleChange(**{**values, "status_code": "approved"})
        if not row.leave_item_id or row.change_type_code not in {"substitute", "self_study"}:
            raise AppException("请假联动仅支持来源明确的代课或改自习")
        ensure_org_access(current_user, row.org_id, permission)
        _, _, context, _, entry_map = await self._load_scope(session, row.org_id, row.original_date, lock=True)
        await self._check_actual_change(session, row, current_user, context, entry_map, permission)
        row = await schedule_change_repository.add_change(session, {**values, "status_code": "approved"})
        await schedule_change_repository.add_audit(session, row, event="approved", action_code="approve",
            actor_user_id=current_user.user_id, from_status=None, to_status="approved",
            note="教师请假审批通过，代课安排同步生效")
        await self._notify(session, row, context, entry_map, event="approved", actor_id=current_user.user_id)
        await self._after_approval(session, row, context, entry_map, current_user)
        return row

    async def _after_approval(self, session, row, context, entry_map, current_user):
        from .lesson_resource_service import validate_published_resources
        affected = [day for day in (row.original_date, row.target_date) if day]
        await validate_published_resources(session, current_user, row.org_id, min(affected), max(affected) + timedelta(days=1))
        from .lesson_resource_todos import changed
        await changed(session, row.org_id)
        try:
            async with session.begin_nested():
                from .schedule_notice_service import notify_legacy_schedule_change, batch_schedule_updates
                async with batch_schedule_updates(session, org_id=row.org_id, business_type='edu_sched_change',
                    business_id=row.id, event_key=f'change:{row.id}:approved', actor_id=current_user.user_id,
                    observer_scene_key='education.schedule_change',
                    title='调代课申请已通过，课表已更新'):
                    await notify_legacy_schedule_change(session, row, context, entry_map, current_user.user_id)
        except Exception:
            logger.exception("schedule household notice skipped")

    async def review(self, change_id: str, payload: dict[str, Any], current_user: AuthenticatedUser,
                     *, org_id: UUID | None = None) -> dict[str, Any]:
        permission = "education:schedule-change:approve"
        org_id = (ensure_org_access(current_user, org_id, permission) if org_id is not None
            else await self._org_id(current_user, permission))
        decision = self._parse_decision(payload)
        async with get_session_context() as session:
            row = await schedule_change_repository.change(
                session, org_id, self._uuid(change_id, "申请ID"), for_update=True,
                user=current_user, permission=permission,
            )
            if row is None:
                raise AppException("调代课申请不存在", status_code=404)
            if row.status_code != "pending_approval":
                raise AppException("当前申请不在审批环节")
            if decision.approved:
                if decision.counterpart_teacher_id is not None:
                    if row.change_type_code != "substitute" or (row.counterpart_teacher_id is not None and row.counterpart_teacher_id != decision.counterpart_teacher_id):
                        raise AppException("只能为听从安排的代课申请指定教师", 409)
                    row.counterpart_teacher_id = decision.counterpart_teacher_id
                _, _, context, _, entry_map = await self._load_scope(session, org_id, row.original_date, lock=True)
                await self._check_actual_change(session, row, current_user, context, entry_map, permission)
            else:
                context, entry_map = await self._record_scope(session, org_id, row)
            next_status = "approved" if decision.approved else "rejected"
            await schedule_change_repository.update_change(
                session, row, {"status_code": next_status, "updated_at": utc_now(), "updated_by": current_user.user_id}
            )
            await schedule_change_repository.add_audit(
                session,
                row,
                event=next_status,
                action_code="approve",
                actor_user_id=current_user.user_id,
                from_status="pending_approval",
                to_status=next_status,
                note=decision.note,
            )
            await self._notify(session, row, context, entry_map, event=next_status, actor_id=current_user.user_id)
            if next_status == "approved":
                await self._after_approval(session, row, context, entry_map, current_user)
            await session.commit()
            audits = await schedule_change_repository.audits(session, row.id)
        return self._serialize(row, context, entry_map, audits)

    async def withdraw_mobile(self, change_id: str, payload: dict[str, Any], org_no: str | None, current_user: AuthenticatedUser) -> dict[str, Any]:
        note = str(payload.get("note") or "").strip()[:500] or None
        async with get_session_context() as session:
            org_id, teacher = await self._mobile_teacher(session, current_user, org_no)
            row = await schedule_change_repository.change(session, org_id, self._uuid(change_id, "申请ID"), for_update=True)
            if row is None:
                raise AppException("调代课申请不存在", status_code=404)
            if row.applicant_teacher_id != teacher.id:
                raise AppException("只有申请教师可以撤回", status_code=403)
            if row.status_code not in {"pending_counterpart", "pending_approval"}:
                raise AppException("当前状态不能撤回")
            previous = row.status_code
            await schedule_change_repository.update_change(
                session, row, {"status_code": "withdrawn", "updated_at": utc_now(), "updated_by": current_user.user_id}
            )
            await schedule_change_repository.add_audit(
                session,
                row,
                event="withdrawn",
                action_code="update",
                actor_user_id=current_user.user_id,
                actor_teacher_id=teacher.id,
                from_status=previous,
                to_status="withdrawn",
                note=note,
            )
            _, _, context, _, entry_map = await self._load_scope(session, org_id,row.original_date)
            await self._notify(session, row, context, entry_map, event="withdrawn", actor_id=current_user.user_id)
            await session.commit()
            audits = await schedule_change_repository.audits(session, row.id)
        return self._serialize(row, context, entry_map, audits)

    async def serialize_public(
        self, session: Any, row: Any, context: TimetableContext, entry_map: dict[UUID, Any]
    ) -> dict[str, Any]:
        """供「按日期课表」等只读场景序列化调代课单。

        复用 :meth:`_serialize`，只是**不查审计流水** —— 日期视图只需要
        「哪天被调 / 被代、代给了谁、为什么」这些业务字段，不需要审批轨迹。
        """
        return self._serialize(row, context, entry_map, [])

    async def effective_changes(
        self,
        *,
        view: str,
        resource_no: str,
        org_no: str | None,
        current_user: AuthenticatedUser,
        start_date: date | None = None,
        end_date: date | None = None,
    ) -> dict[str, Any]:
        first_day = start_date or local_now().date()
        last_day = end_date or first_day + timedelta(days=45)
        if last_day < first_day or (last_day - first_day).days > 120:
            raise AppException("课表变更查询日期范围不正确")
        async with get_session_context() as session:
            org_id = await timetable_repository.org_id_by_no(session, org_no.strip()) if org_no and org_no.strip() else current_user.org_id
            if org_id is None:
                raise AppException("学校不存在", status_code=404)
            rows = await schedule_change_repository.approved_between(session, org_id, first_day, last_day)
            items = await self._serialize_dated_rows(session, org_id, rows)
        clean = resource_no.strip()
        if view == "class":
            items = [
                row
                for row in items
                if clean in {*(item.get("class_no") for item in row["affected_classes"]), (row.get("target_entry") or {}).get("class_no")}
            ]
        elif view == "teacher":
            items = [row for row in items if clean in {row.get("applicant_teacher_no"), row.get("counterpart_teacher_no")}]
        else:
            raise AppException("仅支持按班级或教师查询临时课表变更")
        return {"start_date": first_day.isoformat(), "end_date": last_day.isoformat(), "list": items}


schedule_change_service = ScheduleChangeService()


__all__ = ["ScheduleChangeService", "schedule_change_service"]
