"""课表方案编排：方案、课表条目、冲突校验、发布与查询。

教师不再存于课表条目，统一取自任课（edu_sched_offering_teacher：lead 主讲、assistant 协助）。
"""

from __future__ import annotations
from .scheduling_rules import friday_activity_name

import logging
import re
from collections import defaultdict
from contextlib import nullcontext
from datetime import date, datetime, timedelta
from typing import Any
from uuid import UUID

from pydantic import ValidationError
from sqlalchemy import or_, select
from sqlalchemy.exc import IntegrityError

from app.auth.schemas import AuthenticatedUser
from app.auth.scope_filters import resolve_write_org_id
from app.core.exceptions import AppException
from app.framework.db.models import utc_now
from app.framework.db.session import get_session_context

from .models import EduClassMajor, EduCourse, EduTeacher, EduTeacherCourse, EduTerm
from .schedule_change_repository import schedule_change_repository
from .schemas import ScheduleEntryCreate, SchedulePlanCreate
from .service import validation_message
from .timetable_repository import TimetableContext, timetable_repository
from .scheduling_rules import is_joint, same_joint, joint_size, sports_slots_allowed
from .course_room_rules import room_matches,expected_students,parallel_sports,allows_single_lab_period
from .morning_duty_service import include_morning_duties, is_morning_slot, MORNING_NAMES
from .self_study_rule import arrange as arrange_self_study, is_rule_offering, is_self_study, schedule_rows, merge_patrols, project_day, display_ready_classes, imported_patrols

logger = logging.getLogger(__name__)

LAB_ROOM_TYPES = {"computer_lab", "training_room"}
FIXED_ACTIVITY_NAMES = {1: "体育锻炼", 2: "体育锻炼", 3: "劳动/心理健康", 4: "体育锻炼", 5: "体育锻炼"}


def week_pattern_matches(week_pattern_code: str | None, target_date: date, term_start: date) -> bool:
    """该课次在 ``target_date`` 是否真的上课（单双周展开）。

    ``every`` 每周都上；``odd`` / ``even`` 以**学期开学日所在周**为第1 周判定单双周。
    开学日之前的日期一律不上。
    """
    code = week_pattern_code or "every"
    if code not in {"odd", "even"}:
        return True
    if target_date < term_start:
        return False
    week_index = (target_date - term_start).days // 7
    return (week_index % 2 == 1) if code == "even" else (week_index % 2 == 0)


def _change_brief(change: dict[str, Any]) -> dict[str, Any]:
    """周课表格子里只需要这几条信息，裁掉审计流水等大字段。"""
    return {
        "id": change.get("id"),
        "change_no": change.get("change_no"),
        "change_type_code": change.get("change_type_code"),
        "change_type_label": change.get("change_type_label"),
        "original_date": change.get("original_date"),
        "target_date": change.get("target_date"),
        "applicant_teacher_name": change.get("applicant_teacher_name"),
        "counterpart_teacher_name": change.get("counterpart_teacher_name"),
        "reason": change.get("reason"),
    }


def timetable_summary_to_lesson(entry: dict[str, Any]) -> dict[str, Any] | None:
    """把调代课单里的 ``_entry_summary`` 课次摘要补成与常态课次**同构**的字典。

    「调入当天」但常态课表里没有的课次（如原课在另一星期），需要按同一结构补进日期视图，
    否则前端拿到的行字段缺失，只能显示成空白课次。
    """
    if not entry.get("id"):
        return None
    periods = entry.get("consecutive_periods") or 1
    return {
        "id": entry["id"],
        "offering_id": None,
        "offering_no": None,
        "class_id": entry.get("class_id"),
        "class_name": entry.get("class_name") or "",
        "course_id": entry.get("course_id"),
        "course_name": entry.get("course_name") or "",
        "weekday": entry.get("weekday"),
        "start_slot_id": entry.get("slot_id"),
        # 调代课的摘要只给开始节次，连排节次按 consecutive_periods 顺延由前端展示
        "occupied_slot_ids": [entry["slot_id"]] if entry.get("slot_id") else [],
        "consecutive_periods": periods,
        "teaching_periods": periods,
        "room_name": entry.get("room_name") or "",
        "room_id": entry.get("room_id"),
        "lead_teacher_id": entry.get("lead_teacher_id"),
        "lead_teacher_name": entry.get("lead_teacher_name"),
        "assistant_teacher_id": entry.get("assistant_teacher_id"),
        "assistant_teacher_name": entry.get("assistant_teacher_name"),
        "week_pattern_code": "every",
        "source_code": "schedule_change",
        "slot_name": entry.get("slot_name"),
        "occurrence_code": "moved_in",
        "change": None,
    }


async def resolve_school_org(current_user: AuthenticatedUser, permission: str, requested: Any = None) -> UUID:
    """确定排课所在学校（组织）：显式传入的优先；否则本人主组织有当前学期时用它，
    再否则取本人可访问组织中第一个设置了当前学期的组织。"""
    if requested:
        return resolve_write_org_id(current_user, UUID(str(requested)), permission)
    async with get_session_context() as session:
        candidates = await timetable_repository.orgs_with_current_term(session)
    if current_user.org_id in candidates:
        return current_user.org_id
    for org_id in candidates:
        try:
            return resolve_write_org_id(current_user, org_id, permission)
        except AppException:
            continue
    return resolve_write_org_id(current_user, current_user.org_id, permission)


def slot_sort_key(row: Any):
    return (row.start_time is None, row.start_time, row.sort_no)


# 课程类型：只有 professional 才归属某个专业；
# public（语文/数学/英语/思政/艺术/体育）、activity（早读/升旗/大扫除等）、
# self_study（自习）都不属于任何专业，但**每个班都要上**。
COURSE_TYPE_PROFESSIONAL = "professional"
COURSE_TYPE_LABELS = {
    "professional": "专业课",
    "public": "公共课",
    "activity": "活动课",
    "self_study": "自习",
}


class TimetableService:
    @staticmethod
    def _uuid(value: Any, label: str) -> UUID:
        try:
            return value if isinstance(value, UUID) else UUID(str(value))
        except (TypeError, ValueError) as exc:
            raise AppException(f"{label}格式不正确") from exc

    @staticmethod
    async def _org_id(current_user: AuthenticatedUser, permission: str = "education:list", requested: Any = None) -> UUID:
        return await resolve_school_org(current_user, permission, requested)

    @staticmethod
    def _plan_dict(row: Any, term_name: str | None = None) -> dict[str, Any]:
        return {
            "id": str(row.id),
            "org_id": str(row.org_id),
            "term_id": str(row.term_id),
            "term_name": term_name,
            "plan_no": row.plan_no,
            "plan_name": row.plan_name,
            "version_no": row.version_no,
            "status_code": row.status_code,
            "is_current": row.is_current,
            "description": row.description,
            "published_at": row.published_at.isoformat() if row.published_at else None,
            "published_by": str(row.published_by) if row.published_by else None,
            "created_at": row.created_at.isoformat() if row.created_at else None,
            "updated_at": row.updated_at.isoformat() if row.updated_at else None,
        }

    @staticmethod
    def _issue(severity: str, code: str, message: str, *, entry_ids=None, offering_nos=None) -> dict[str, Any]:
        return {
            "severity": severity,
            "code": code,
            "message": message,
            "entry_ids": entry_ids or [],
            "offering_nos": offering_nos or [],
        }

    @staticmethod
    def _dedupe_issues(issues: list[dict[str, Any]]) -> list[dict[str, Any]]:
        seen: set[tuple[Any, ...]] = set()
        result = []
        for issue in issues:
            key = (
                issue["severity"],
                issue["code"],
                issue["message"],
                tuple(sorted(issue.get("entry_ids", []))),
                tuple(sorted(issue.get("offering_nos", []))),
            )
            if key not in seen:
                seen.add(key)
                result.append(issue)
        return result

    @staticmethod
    def _rule_enabled(context: TimetableContext, rule_no: str) -> bool:
        row = context.rules.get(rule_no)
        return row.is_active if row is not None else True

    def _occupied_slot_ids(self, context: Any, start_slot_id: UUID, consecutive_periods: int) -> list[UUID]:
        slots = sorted((row for row in context.slots.values() if row.is_schedulable), key=slot_sort_key)
        start_index = next((index for index, row in enumerate(slots) if row.id == start_slot_id), None)
        if start_index is None:
            raise AppException("开始节次不存在")
        selected = slots[start_index : start_index + consecutive_periods]
        if len(selected) != consecutive_periods:
            raise AppException("连排节数超出当天可用节次")
        is_teaching = selected[0].is_teaching
        if any(slot.is_teaching != is_teaching for slot in selected):
            raise AppException("连排安排不能跨越教学与非教学节次")
        for left, right in zip(selected, selected[1:]):
            end = datetime.combine(date.min, left.end_time)
            start = datetime.combine(date.min, right.start_time)
            duration = max(end - datetime.combine(date.min, left.start_time),
                datetime.combine(date.min, right.end_time) - start)
            if start < end or start - end > duration:
                raise AppException("连排安排不能跨越长时间休息或重叠节次")
        return [row.id for row in selected]

    @staticmethod
    def _times_overlap(context, first, second):
        return any(context.slots[left].start_time < context.slots[right].end_time
            and context.slots[right].start_time < context.slots[left].end_time
            for left in first for right in second if left in context.slots and right in context.slots)

    @staticmethod
    def _entry_data(row: Any, context: TimetableContext) -> dict[str, Any]:
        return {
            "id": row.id,
            "plan_id": row.plan_id,
            "offering_id": row.offering_id,
            "weekday": row.weekday,
            "start_slot_id": row.start_slot_id,
            "consecutive_periods": row.consecutive_periods,
            "room_id": row.room_id,
            "lead_teacher_id": context.lead_of(row.offering_id),
            "assistant_teacher_id": context.assistant_of(row.offering_id),
            "source_code": row.source_code,
            "remark": row.remark,
        }

    @staticmethod
    def _classes_conflict(offering: Any, other: Any) -> bool:
        if offering.class_id != other.class_id:
            return False
        if offering.target_scope_code == "whole_class" or other.target_scope_code == "whole_class":
            return True
        return offering.class_major_id == other.class_major_id

    @staticmethod
    def _needs_lab(offering: Any, course: Any) -> bool:
        return offering.is_lab_required if offering.is_lab_required is not None else bool(course and course.is_lab_required)

    def _validate_candidate(self, candidate: dict[str, Any], others: list[dict[str, Any]], context: TimetableContext) -> list[dict[str, Any]]:
        issues: list[dict[str, Any]] = []
        offering = context.offerings.get(candidate["offering_id"])
        if offering is None:
            return [self._issue("hard", "OFFERING_NOT_FOUND", "开课计划不存在或已停用")]
        code = offering.offering_no
        course = context.courses.get(offering.course_id)
        student_class = context.classes.get(offering.class_id)
        room = context.rooms.get(candidate["room_id"]) if candidate.get("room_id") else None
        try:
            occupied = set(self._occupied_slot_ids(context, candidate["start_slot_id"], candidate["consecutive_periods"]))
        except AppException as exc:
            return [self._issue("hard", "INVALID_SLOT_RANGE", exc.message, offering_nos=[code])]

        if any(friday_activity_name(context.slots[value], candidate["weekday"]) for value in occupied):
            issues.append(self._issue("hard", "FIXED_FRIDAY_ACTIVITY", "周五第5、6节为安全教育、大扫除固定活动，不能排课", offering_nos=[code]))
        needs_lab = self._needs_lab(offering, course)
        if not sports_slots_allowed(course, [context.slots[value] for value in occupied]):
            issues.append(self._issue("hard", "SPORTS_SLOT_REQUIRED", f"{code} 的体育课程仅允许安排在第2、3、4、5、6节", offering_nos=[code]))
        if course and course.course_type_code in {"public", "professional"} and any(not context.slots[value].is_teaching for value in occupied):
            issues.append(self._issue("hard", "TEACHING_SLOT_REQUIRED", f"{code} 的普通课程不能占用早读或活动节次", offering_nos=[code]))
        if room is None or not room.is_active:
            issues.append(self._issue("hard", "ROOM_REQUIRED", f"{code} 必须选择有效场地", offering_nos=[code]))
        else:
            expected = expected_students(context,offering)
            if is_joint(offering) and offering.delivery_mode_code == "offline":
                expected = joint_size(context, [row for row in context.offerings.values() if same_joint(offering, row)])
            if not parallel_sports(room,course) and self._rule_enabled(context, "ROOM_CAPACITY") and room.capacity is not None and room.capacity < expected:
                issues.append(
                    self._issue("hard", "ROOM_CAPACITY_EXCEEDED", f"{code} 预计 {expected} 人，超过场地容量 {room.capacity}", offering_nos=[code])
                )
            if not room_matches(context,offering,course,room):
                issues.append(self._issue("hard", "LAB_ROOM_REQUIRED", f"{code} 的场地不符合课程类型或适用场地名单", offering_nos=[code]))
        if self._rule_enabled(context, "LAB_CONSECUTIVE") and needs_lab and not allows_single_lab_period(course) and candidate["consecutive_periods"] < 2:
            historical = candidate.get('source_code') == 'historical_import'
            issues.append(self._issue("soft" if historical else "hard", "LAB_NOT_CONSECUTIVE",
                f"{code} 为原件单节上机课，保留历史安排；新排课至少两节连排" if historical else f"{code} 为上机课，至少需要两节连排", offering_nos=[code]))
        lead_id = candidate.get("lead_teacher_id")
        if lead_id is None:
            issues.append(self._issue("hard", "LEAD_TEACHER_REQUIRED", f"{code} 尚未指定主讲教师", offering_nos=[code]))

        unavailable = {(row.teacher_id, row.weekday, row.time_slot_id) for row in context.unavailable}
        for teacher_id in [value for value in [lead_id, candidate.get("assistant_teacher_id")] if value]:
            if any(tid == teacher_id and day == candidate["weekday"] and self._times_overlap(context, occupied, [slot_id])
                for tid, day, slot_id in unavailable):
                issues.append(
                    self._issue(
                        "hard", "TEACHER_UNAVAILABLE", f"{context.teacher_name(teacher_id) or '教师'}在该时段不可排课", offering_nos=[code]
                    )
                )

        for other in others:
            if other["weekday"] != candidate["weekday"]:
                continue
            other_offering = context.offerings.get(other["offering_id"])
            if other_offering is None:
                continue
            try:
                other_occupied = set(self._occupied_slot_ids(context, other["start_slot_id"], other["consecutive_periods"]))
            except AppException:
                continue
            if not self._times_overlap(context, occupied, other_occupied):
                continue
            other_code = other_offering.offering_no
            involved = [code, other_code]
            entry_ids = [str(value) for value in [candidate.get("id"), other.get("id")] if value]
            synchronized = (same_joint(offering, other_offering) and lead_id == other.get("lead_teacher_id")
                and candidate["start_slot_id"] == other["start_slot_id"]
                and candidate["consecutive_periods"] == other["consecutive_periods"])
            physical_joint = synchronized and offering.delivery_mode_code == "offline" and candidate.get("room_id") == other.get("room_id")
            if self._classes_conflict(offering, other_offering):
                issues.append(
                    self._issue("hard", "CLASS_TIME_CONFLICT", f"{code} 与 {other_code} 的班级授课对象时间冲突", entry_ids=entry_ids, offering_nos=involved)
                )
            shared_playground=parallel_sports(room,course) and parallel_sports(room,context.courses.get(other_offering.course_id))
            if candidate.get("room_id") and candidate["room_id"] == other.get("room_id") and not physical_joint and not shared_playground:
                issues.append(
                    self._issue("hard", "ROOM_TIME_CONFLICT", f"{code} 与 {other_code} 占用了同一场地", entry_ids=entry_ids, offering_nos=involved)
                )
            same_joint_lead = synchronized and (offering.delivery_mode_code == "online_joint" or physical_joint)
            if lead_id and lead_id == other.get("lead_teacher_id") and not same_joint_lead:
                issues.append(
                    self._issue("hard", "LEAD_TEACHER_CONFLICT", f"{code} 与 {other_code} 的主讲教师时间冲突", entry_ids=entry_ids, offering_nos=involved)
                )
            if lead_id and lead_id == other.get("assistant_teacher_id"):
                issues.append(
                    self._issue("hard", "TEACHER_ROLE_CONFLICT", "主讲教师同时被安排为协助教师", entry_ids=entry_ids, offering_nos=involved)
                )
            assistant_id = candidate.get("assistant_teacher_id")
            if assistant_id and assistant_id in {other.get("lead_teacher_id"), other.get("assistant_teacher_id")} and not physical_joint:
                issues.append(
                    self._issue("hard", "ASSISTANT_TEACHER_CONFLICT", "协助教师在该时段已有课程", entry_ids=entry_ids, offering_nos=involved)
                )

        if (
            self._rule_enabled(context, "SENIOR_FOUR_PERIODS")
            and course
            and course.course_type_code == "professional"
            and student_class
            and (student_class.grade_level or 0) >= 3
            and candidate["consecutive_periods"] < 4
        ):
            issues.append(self._issue("soft", "SENIOR_FOUR_PERIODS", f"{code} 为三年级专业课，建议四节连排", offering_nos=[code]))
        if (
            self._rule_enabled(context, "CLASS_FIXED_ROOM")
            and course
            and course.course_type_code in {"public", "self_study"}
            and student_class
            and student_class.default_room_id
            and candidate.get("room_id") != student_class.default_room_id
        ):
            issues.append(self._issue("soft", "USE_CLASS_DEFAULT_ROOM", f"{code} 建议使用班级固定教室", offering_nos=[code]))
        return self._dedupe_issues(issues)

    async def list_plans(self, term_id: str | None, current_user: AuthenticatedUser) -> dict[str, Any]:
        org_id = await self._org_id(current_user)
        parsed_term_id = self._uuid(term_id, "学期ID") if term_id else None
        async with get_session_context() as session:
            plans = await timetable_repository.list_plans(session, org_id, parsed_term_id)
            term_names: dict[UUID, str] = {}
            for row in plans:
                if row.term_id not in term_names:
                    term = await timetable_repository.term(session, org_id, row.term_id)
                    term_names[row.term_id] = term.term_name if term else ""
            from .schedule_release_service import plan_states
            states = await plan_states(session,current_user,org_id,plans)
        return {"list": [{**self._plan_dict(row, term_names.get(row.term_id)), **states.get(row.id,{})} for row in plans]}

    async def save_plan(self, payload: dict[str, Any], current_user: AuthenticatedUser) -> dict[str, Any]:
        action = "update" if payload.get("id") else "create"
        if f"education:{action}" not in current_user.permissions:
            raise AppException(f"缺少权限：education:{action}", status_code=403)
        org_id = await self._org_id(current_user, f"education:{action}")
        async with get_session_context() as session:
            if payload.get("id"):
                plan = await timetable_repository.plan(session, org_id, self._uuid(payload["id"], "方案ID"), for_update=True)
                if plan is None:
                    raise AppException("课表方案不存在", status_code=404)
                if plan.status_code != "draft":
                    raise AppException("只有草稿方案可以修改")
                updates = {key: payload[key] for key in ("plan_no", "plan_name", "description") if key in payload}
                if not str(updates.get("plan_no", plan.plan_no) or "").strip():
                    raise AppException("方案编号不能为空")
                if not str(updates.get("plan_name", plan.plan_name) or "").strip():
                    raise AppException("方案名称不能为空")
                updates.update(updated_at=utc_now(), updated_by=current_user.user_id)
                try:
                    plan = await timetable_repository.update_plan(session, plan, updates)
                    await session.commit()
                except IntegrityError as exc:
                    await session.rollback()
                    raise AppException("方案编号已存在", status_code=409) from exc
                return self._plan_dict(plan)

            term_id = self._uuid(payload.get("term_id"), "学期ID")
            term = await timetable_repository.term(session, org_id, term_id)
            if term is None:
                raise AppException("学期不存在")
            version_no = await timetable_repository.max_version(session, org_id, term_id) + 1
            year_no = await timetable_repository.academic_year_no(session, term.academic_year_id) or str(term.start_date.year)
            compact_year = re.sub(r"[^0-9A-Za-z]", "", year_no) or str(term.start_date.year)
            try:
                validated = SchedulePlanCreate(
                    org_id=org_id,
                    term_id=term_id,
                    plan_no=str(payload.get("plan_no") or f"TT-{compact_year}-{term.term_no}-V{version_no}").strip(),
                    plan_name=str(payload.get("plan_name") or f"{term.term_name}课表V{version_no}").strip(),
                    version_no=version_no,
                    description=payload.get("description"),
                )
                plan = await timetable_repository.add_plan(
                    session,
                    {**validated.model_dump(exclude_none=True), "created_by": current_user.user_id, "updated_by": current_user.user_id},
                )
                await session.commit()
            except ValidationError as exc:
                raise AppException(validation_message(exc)) from exc
            except IntegrityError as exc:
                await session.rollback()
                raise AppException("方案编号已存在", status_code=409) from exc
            return self._plan_dict(plan, term.term_name)

    async def copy_plan(self, plan_id: str, current_user: AuthenticatedUser) -> dict[str, Any]:
        org_id = await self._org_id(current_user, "education:create")
        async with get_session_context() as session:
            source = await timetable_repository.plan(session, org_id, self._uuid(plan_id, "方案ID"))
            if source is None:
                raise AppException("源课表方案不存在", status_code=404)
            version_no = await timetable_repository.max_version(session, org_id, source.term_id) + 1
            base_no = re.sub(r"-V\d+$", "", source.plan_no)
            plan = await timetable_repository.add_plan(
                session,
                {
                    "org_id": org_id,
                    "term_id": source.term_id,
                    "plan_no": f"{base_no}-V{version_no}",
                    "plan_name": f"{re.sub(r'（副本V[0-9]+）|（调整V[0-9]+）', '', source.plan_name)}（调整V{version_no}）",
                    "version_no": version_no,
                    "status_code": "draft",
                    "is_current": False,
                    "description": source.description,
                    "created_by": current_user.user_id,
                    "updated_by": current_user.user_id,
                },
            )
            mapping = await timetable_repository.copy_entries(session, source.id, plan.id, org_id, current_user.user_id)
            from .lesson_resource_service import copy_plan_resources
            await copy_plan_resources(session, current_user, org_id, mapping)
            try:
                await session.commit()
            except IntegrityError as exc:
                await session.rollback()
                raise AppException("复制方案失败，生成的方案编号已存在", status_code=409) from exc
            return self._plan_dict(plan)

    async def delete_plan(self, plan_id: str, current_user: AuthenticatedUser) -> dict[str, bool]:
        org_id = await self._org_id(current_user, "education:delete")
        async with get_session_context() as session:
            plan = await timetable_repository.plan(session, org_id, self._uuid(plan_id, "方案ID"), for_update=True)
            if plan is None:
                raise AppException("课表方案不存在", status_code=404)
            if plan.status_code != "draft":
                raise AppException("只能删除草稿方案")
            await timetable_repository.delete_plan(session, plan, current_user.user_id)
            await session.commit()
        return {"deleted": True}

    async def workspace(self, plan_id: str, current_user: AuthenticatedUser) -> dict[str, Any]:
        org_id = await self._org_id(current_user)
        parsed_id = self._uuid(plan_id, "方案ID")
        async with get_session_context() as session:
            plan = await timetable_repository.plan(session, org_id, parsed_id)
            if plan is None:
                raise AppException("课表方案不存在", status_code=404)
            context = await timetable_repository.load_context(session, org_id, plan.term_id)
            if context is None:
                raise AppException("方案所属学期不存在")
            entries = await timetable_repository.list_entries(session, org_id, parsed_id)
            from .schedule_release_service import plan_states
            states=await plan_states(session,current_user,org_id,[plan])
        payload=self._workspace_payload(plan, entries, context)
        payload['plan'].update(states.get(plan.id,{}))
        return payload

    async def _published_workspace(self, org_id: UUID, on_date: date | None = None) -> dict[str, Any] | None:
        async with get_session_context() as session:
            term = await timetable_repository.term_on_date(session,org_id,on_date) if on_date else await timetable_repository.current_term(session, org_id)
            if term is None:
                return None
            plan = await timetable_repository.current_published_plan(session,org_id,term.id) if on_date is None else await timetable_repository.current_published_plan(session,org_id,term.id,on_date=on_date)
            if plan is None:
                return None
            context = await timetable_repository.load_context(session, org_id, term.id)
            if context is None:
                return None
            entries = await timetable_repository.list_entries(session, org_id, plan.id)
        return self._workspace_payload(plan, entries, context)

    async def published_workspace(self, current_user: AuthenticatedUser, on_date: date | None = None) -> dict[str, Any]:
        org_id = await self._org_id(current_user, "education:schedule:view")
        workspace = await self._published_workspace(org_id) if on_date is None else await self._published_workspace(org_id,on_date)
        if workspace is None:
            return {"available": False, "plan": None, "time_slots": [], "entries": [], "classes": [], "teachers": [], "rooms": []}
        return {"available": True, **workspace}

    async def published_daily_timetable(
        self,
        target_date: date,
        view: str,
        resource_id: str,
        current_user: AuthenticatedUser,
        requested_org_id: UUID | None = None,
        session=None,
        calendar_cache=None,
    ) -> dict[str, Any]:
        """按**真实日期**的已发布课表（常态课次 + 已批准的调课/代课/改自习叠加）。

        周课表只按 ``weekday`` 排期，看不出「这一天谁请假了、谁代的课」。
        这里取已发布常态课表做底，再把落在当天的调代课单叠加上去：

        - 常态课次：``occurrence_code='regular'``；
        - 被调走：``moved_out``（带目标日期与目标课次）；
        - 被代课：``substituted``（带代课教师与原因）；
        - 改自习：``self_study``；
        - 调入的课次：``moved_in``。

        单双周（``week_pattern_code``）按学期开学日展开周次，判断该课次当天是否真的上课。
        """
        option_key = {"class": "classes", "teacher": "teachers", "room": "rooms"}.get(view)
        from .teacher_lesson_calendar_service import owned_resource_org
        owned_org=owned_resource_org(current_user,requested_org_id,view,resource_id)
        if option_key is None and not (view=='school' and owned_org is not None):
            raise AppException("请选择班级、教师或教室课表")
        org_id = owned_org or await self._org_id(current_user, "education:schedule:view", requested_org_id)
        async with (nullcontext(session) if session is not None else get_session_context()) as session:
            if calendar_cache is not None:
                from .teacher_lesson_calendar_service import bind_calendar_cache
                bind_calendar_cache(calendar_cache,current_user,org_id,session)
            term = await timetable_repository.term_on_date(session, org_id, target_date)
            if term is None:
                return {"available": False, "date": target_date.isoformat(), "lessons": [], "time_slots": [], "plan": None}
            if target_date < term.start_date or target_date > term.end_date:
                raise AppException(
                    f"{target_date} 不在当前学期（{term.start_date} ~ {term.end_date}）范围内"
                )
            from .exam_register_calendar import events,label_for
            cache_key=('exam_events',id(current_user),str(org_id))
            if calendar_cache is not None:
                if cache_key not in calendar_cache:
                    calendar_cache[cache_key]=await events(session,org_id,calendar_cache.get('date_from',target_date),calendar_cache.get('date_to',target_date))
                exam_events=calendar_cache[cache_key]
            else:exam_events=await events(session,org_id,target_date,target_date)
            exam_label=label_for(exam_events,target_date)
            plan = await timetable_repository.current_published_plan(session, org_id, term.id, on_date=target_date)
            context = (await timetable_repository.load_context(session, org_id, term.id, target_date, display_only=True)
                if calendar_cache is None else await timetable_repository.display_context_for_date(
                    session, org_id, term.id, target_date, calendar_cache)) if plan else None
            if context is None or plan is None:
                return {"available": False, "date": target_date.isoformat(), "lessons": [], "time_slots": [], "plan": None}
            entry_key = ('entries', plan.id)
            if calendar_cache is None:
                entry_rows = await timetable_repository.list_entries(session, org_id, plan.id)
            else:
                if entry_key not in calendar_cache:
                    calendar_cache[entry_key] = await timetable_repository.list_entries(session, org_id, plan.id)
                entry_rows = calendar_cache[entry_key]
            from .schedule_lifecycle_repository import repository as lifecycle_repo
            managed=[]
            release_key = ('managed_releases', plan.id)
            if calendar_cache is not None and release_key in calendar_cache:
                managed = calendar_cache[release_key]
            elif await lifecycle_repo.available(session,'edu_sched_release'):
                from .schedule_lifecycle_models import EduScheduleRelease
                managed=await lifecycle_repo.rows(session,current_user,'education:schedule:view',org_id,
                    EduScheduleRelease,equals={'plan_id':plan.id,'status_code':'approved'})
            if calendar_cache is not None:
                calendar_cache[release_key] = managed
            if managed:
                return await self._managed_daily_payload(session,current_user,org_id,target_date,view,
                    resource_id,plan,entry_rows,context,managed[0],calendar_cache=calendar_cache,exam_label=exam_label)
            changes = await self._calendar_changes(session, org_id, target_date, calendar_cache)
            # `_serialize` 内部按 ``row.original_entry_id`` 取课次 ⇒ 键必须是原生 UUID，
            # 不能str()（asyncpg 的 UUID 与 str 键不相等，会静默取不到 ⇒ 叠加失效）
            entries_by_id = {row.id: row for row in entry_rows}
            # 局部导入：`schedule_change_service` 顶层已 import 本模块，反向顶层导入会成环
            from .schedule_change_service import schedule_change_service

            serialized = [
                schedule_change_service._serialize(change, context, entries_by_id, [])
                for change in changes
            ]
            from .schedule_calendar_adjustment_service import rule_for_date
            calendar_rule=await rule_for_date(session,current_user,org_id,term.id,plan.id,target_date,
                **({'calendar_cache':calendar_cache} if calendar_cache is not None else {}))

        workspace = self._workspace_payload(plan, entry_rows, context)
        resource = ({'value':resource_id,'label':''} if view=='school' else next(
            (row for row in workspace[option_key] if str(row["value"]) == resource_id), None))
        if resource is None:
            raise AppException("未找到对应的课表查看对象", status_code=404)

        weekday = target_date.isoweekday()
        teaching_date=calendar_rule.teaching_date if calendar_rule and calendar_rule.action_code=='teaching_date' else target_date
        weekday_rows = [
            row
            for row in workspace["entries"]
            if row["weekday"] == teaching_date.isoweekday()
            and week_pattern_matches(row.get("week_pattern_code"), teaching_date, term.start_date)
        ]
        if calendar_rule and calendar_rule.action_code=='cancelled':
            weekday_rows=[{**row,'occurrence_code':'cancelled','lead_teacher_id':None,'assistant_teacher_id':None,
                'lead_teacher_name':'','assistant_teacher_name':'','teaching_periods':0} for row in weekday_rows]
        lessons = self._daily_lessons(
            weekday_rows, serialized, target_date, 'school', '', workspace["time_slots"],
            include_original=self._include_original_duties(current_user,org_id)
        )
        from .exam_register_calendar import cancel_lessons
        lessons=cancel_lessons(lessons,exam_label)
        lessons, patrol_issues = project_day(lessons, workspace, target_date, view, resource_id,
            teaching_day=teaching_date, closed=bool(exam_label) or bool(calendar_rule and calendar_rule.action_code=='cancelled'),
            include_original=self._include_original_duties(current_user,org_id))
        return include_morning_duties({
            "available": True,
            "calendar_note":('考试：'+exam_label) if exam_label else calendar_rule.reason if calendar_rule else None,
            "plan": workspace["plan"],
            "date": target_date.isoformat(),
            "weekday": weekday,
            "weekday_label": f"星期{'一二三四五六日'[weekday - 1]}",
            "is_weekend": weekday > 5,
            "view": view,
            "resource": resource,
            "time_slots": workspace["time_slots"],
            "lessons": lessons,
            "self_study_issues": patrol_issues,
            "change_count": sum(1 for row in lessons if row["occurrence_code"] != "regular"),
        },context,target_date,view,resource_id,calendar_rule,exam_label,existing=weekday_rows)

    async def _managed_daily_payload(self,session,user,org_id,day,view,resource_id,plan,entries,context,release,*,calendar_cache=None,exam_label=''):
        from zoneinfo import ZoneInfo
        from .schedule_occurrence_service import query_actual_occurrences
        from .schedule_snapshot_service import read_schedule_plan_snapshot
        if calendar_cache is not None:
            from .teacher_lesson_calendar_service import bind_calendar_cache
            bind_calendar_cache(calendar_cache,user,org_id,session)
        if calendar_cache is None:
            actual=await query_actual_occurrences(session,current_user=user,org_id=org_id,
                date_from=day,date_to=day,include_cancelled=True)
        else:
            if 'actual' not in calendar_cache:
                calendar_cache['actual']=await query_actual_occurrences(session,current_user=user,org_id=org_id,
                    date_from=calendar_cache['date_from'],date_to=calendar_cache['date_to'],include_cancelled=True)
            actual=[r for r in calendar_cache['actual'] if r.execution_date==day]
        # 快照不可变；同一请求逐日投影只读一次，跨请求及授权主体不共享。
        snapshots=calendar_cache.setdefault('_frozen_snapshots',{}) if calendar_cache is not None else {}
        if release.snapshot_id not in snapshots:
            snapshots[release.snapshot_id]=await read_schedule_plan_snapshot(session,current_user=user,org_id=org_id,snapshot_id=release.snapshot_id)
        frozen=snapshots[release.snapshot_id]
        zone=ZoneInfo(frozen.header.get('school_timezone_snapshot'))
        workspace=self._workspace_payload(plan,entries,context)
        option_key={'class':'classes','teacher':'teachers','room':'rooms'}.get(view)
        resource=({'value':resource_id,'label':''} if view=='school' else next((r for r in workspace[option_key] if str(r['value'])==resource_id),None))
        if resource is None:raise AppException('未找到对应的课表查看对象',404)
        if calendar_cache is None:
            names=await self._teacher_names(session,list({teacher for r in actual for teacher,_ in r.duties}))
        else:
            if '_actual_teacher_names' not in calendar_cache:
                calendar_cache['_actual_teacher_names']=await self._teacher_names(session,
                    list({teacher for r in calendar_cache['actual'] for teacher,_ in r.duties}))
            names=calendar_cache['_actual_teacher_names']
        by_id={r['id']:r for r in workspace['entries']}
        frozen_slots=sorted(frozen.slots,key=lambda s:s.get('start_time_snapshot'))
        teachers_by_offering=defaultdict(list)
        for teacher in frozen.teachers:
            teachers_by_offering[teacher.get('offering_id')].append(teacher)
        lessons=[]
        for r in actual:
            offering = getattr(context,'offerings',{}).get(r.offering_id)
            if offering is not None and is_rule_offering(context, offering):
                continue
            base=dict(by_id.get(str(r.entry_id),{}))
            occupied=[s.get('slot_id') for s in frozen_slots
                if s.get('is_schedulable_snapshot') and s.get('start_time_snapshot')>=r.starts_at.astimezone(zone).time()
                and s.get('end_time_snapshot')<=r.ends_at.astimezone(zone).time()]
            base.update(id=str(r.entry_id),occurrence_key=r.occurrence_key,weekday=day.isoweekday(),
                source_request_id=str(r.source_request_id), execution_date=day.isoformat(),
                actual_kind=getattr(r,'exam_original_kind',None) or r.kind,
                start_slot_id=str(occupied[0]) if occupied else base.get('start_slot_id'),
                occupied_slot_ids=[str(i) for i in occupied],consecutive_periods=len(occupied),
                teaching_periods=r.scheduled_teaching_periods,room_id=str(r.room_id) if r.room_id else None,
                room_name=context.rooms[r.room_id].room_name if r.room_id in context.rooms else '',
                starts_at=r.starts_at.isoformat(),ends_at=r.ends_at.isoformat(),
                start_time=r.starts_at.astimezone(zone).strftime('%H:%M'),end_time=r.ends_at.astimezone(zone).strftime('%H:%M'),
                occurrence_code={'moved':'moved_in','extra':'extra'}.get(r.kind,r.kind),change=None)
            for role in ('lead','assistant'):
                original=next((t.get('teacher_id') for t in teachers_by_offering[r.offering_id]
                    if t.get('teacher_role_code_snapshot')==role
                    and t.get('valid_from_snapshot')<=r.source.calendar.occurrence_date
                    and (t.get('valid_to_snapshot') is None or r.source.calendar.occurrence_date<t.get('valid_to_snapshot'))),None)
                base['original_'+role+'_teacher_id']=str(original) if original else None
            for role,key in (('lead','lead'),('assistant','assistant')):
                teacher=next((t for t,kind in r.duties if kind==role),None)
                base[key+'_teacher_id']=str(teacher) if teacher else None
                base[key+'_teacher_name']=names.get(teacher,'') if teacher else ''
            lessons.append(base)
        # 既有调代课管理仍是有效业务来源，只叠加当前正式版本的条目，不迁移旧版调整。
        from .schedule_change_service import schedule_change_service
        changes=await self._calendar_changes(session,org_id,day,calendar_cache)
        entry_map={r.id:r for r in entries}
        serialized=[] if exam_label else [schedule_change_service._serialize(c,context,entry_map,[]) for c in changes]
        morning_existing = list(lessons)
        lessons=self._daily_lessons(lessons,serialized,day,'school','',workspace['time_slots'],
            include_original=self._include_original_duties(user,org_id))
        from .schedule_calendar_adjustment_service import rule_for_date
        calendar_rule=await rule_for_date(session,user,org_id,plan.term_id,plan.id,day,
            **({'calendar_cache':calendar_cache} if calendar_cache is not None else {}))
        from .exam_register_calendar import cancel_lessons
        lessons=cancel_lessons(lessons,exam_label)
        lessons, patrol_issues = project_day(lessons, workspace, day, view, resource_id,
            teaching_day=calendar_rule.teaching_date if calendar_rule and calendar_rule.action_code=='teaching_date' else day,
            closed=bool(exam_label) or bool(calendar_rule and calendar_rule.action_code=='cancelled'),
            include_original=self._include_original_duties(user,org_id))
        return include_morning_duties({'available':True,'calendar_note':('考试：'+exam_label) if exam_label else calendar_rule.reason if calendar_rule else None,
            'plan':workspace['plan'],'date':day.isoformat(),'weekday':day.isoweekday(),
            'weekday_label':f"星期{'一二三四五六日'[day.isoweekday()-1]}",'is_weekend':day.isoweekday()>5,
            'view':view,'resource':resource,'time_slots':workspace['time_slots'],'lessons':lessons,
            'self_study_issues':patrol_issues,
            'change_count':sum(r['occurrence_code']!='regular' for r in lessons)},context,day,view,resource_id,calendar_rule,exam_label,existing=morning_existing)

    @staticmethod
    async def _calendar_changes(session, org_id, day, cache):
        if cache is None:
            return await schedule_change_repository.approved_between(session, org_id, day, day)
        key = ('legacy_changes', org_id)
        if key not in cache:
            cache[key] = await schedule_change_repository.approved_between(session, org_id,
                cache.get('date_from', day), cache.get('date_to', day))
        return [r for r in cache[key] if r.original_date == day or r.target_date == day]

    async def published_calendar(self, date_from: date, date_to: date, view: str,
                                 resource_id: str, current_user: AuthenticatedUser,
                                 org_id: UUID | None = None) -> dict[str, Any]:
        if date_to < date_from or (date_to-date_from).days > 30:
            raise AppException('请选择先后顺序正确、且不超过31天的日期范围', 422)
        self._uuid(resource_id, '查看对象')
        days=[]
        day=date_from
        # 一个请求、同一用户及租户事务内复用完整投影，避免逐日重算整个学期。
        calendar_cache={'date_from':date_from,'date_to':date_to}
        async with get_session_context() as session:
            while day<=date_to:
                days.append(await self.published_daily_timetable(day,view,resource_id,current_user,
                    requested_org_id=org_id,session=session,calendar_cache=calendar_cache))
                day+=timedelta(days=1)
        return {'days':days}

    async def published_weekly_changes(
        self,
        week_start: date,
        view: str,
        resource_id: str,
        current_user: AuthenticatedUser,
    ) -> dict[str, Any]:
        """周课表用的「本周变更标注」：把整周的调课/代课/改自习按 ``weekday`` 归集。

        周课表本来只按 ``weekday`` 排期，看不出「这一周里哪天换了课、谁代的」。
        这里只返回**标注信息**（不返回课次本身，课次仍走 ``/published``），
        前端在周课表的每个格子里按 ``weekday`` 叠加标签与提示。

        返回 ``{weekday: {entry_id: {occurrence_code, change}}}``，外加 ``extra_lessons``
        承载「从上一/下周调进来、常态课表里没有的课次」。
        """
        option_key = {"class": "classes", "teacher": "teachers"}.get(view)
        if option_key is None:
            raise AppException("周课表变更标注仅支持按班级或教师查看")
        # 以周一为一周之始
        monday = week_start - timedelta(days=week_start.isoweekday() - 1)
        sunday = monday + timedelta(days=6)
        org_id = await self._org_id(current_user, "education:schedule:view")
        async with get_session_context() as session:
            term = await timetable_repository.current_term(session, org_id)
            if term is None:
                raise AppException("当前学校尚未设置当前学期")
            plan = await timetable_repository.current_published_plan(session, org_id, term.id)
            context = await timetable_repository.load_context(session, org_id, term.id)
            if context is None or plan is None:
                raise AppException("当前学期尚未发布课表")
            entry_rows = await timetable_repository.list_entries(session, org_id, plan.id)
            changes = await schedule_change_repository.approved_between(session, org_id, monday, sunday)
            entries_by_id = {row.id: row for row in entry_rows}
            # 局部导入：`schedule_change_service` 顶层已 import 本模块，反向顶层导入会成环
            from .schedule_change_service import schedule_change_service

            serialized = [
                schedule_change_service._serialize(change, context, entries_by_id, [])
                for change in changes
            ]

        workspace = self._workspace_payload(plan, entry_rows, context)
        resource = next(
            (row for row in workspace[option_key] if str(row["value"]) == resource_id), None
        )
        if resource is None:
            raise AppException("未找到对应的课表查看对象", status_code=404)

        def matches(row: dict[str, Any]) -> bool:
            if view == "class":
                return row.get("class_id") == resource_id
            if view == "room":
                return row.get("room_id") == resource_id
            return resource_id in {
                row.get("lead_teacher_id"),
                row.get("assistant_teacher_id"),
            }

        # 该对象常态课表上已有的课次 id（判断某个课次「是不是本来就排在这周」）
        own_entry_ids = {
            row["id"]
            for row in workspace["entries"]
            if row["weekday"] <= 5
            and (
                row.get("class_id") == resource_id
                if view == "class"
                else resource_id in {row.get("lead_teacher_id"), row.get("assistant_teacher_id")}
            )
        }

        by_weekday: dict[int, dict[str, dict[str, Any]]] = {}
        extra_lessons: list[dict[str, Any]] = []
        for offset in range(7):
            day = monday + timedelta(days=offset)
            if day < term.start_date or day > term.end_date:
                continue
            occurrence = self._occurrence_map(serialized, day.isoformat())
            if not occurrence:
                continue
            weekday = day.isoweekday()
            bucket = by_weekday.setdefault(weekday, {})
            for entry_id, (code, change) in occurrence.items():
                # 只关心属于该查看对象、且常态课表里本来就有（或被换到）的课次
                summary = (change.get("original_entry") or {})
                target_summary = (change.get("target_entry") or {})
                if summary.get("id") == entry_id:
                    subject = summary
                elif target_summary.get("id") == entry_id:
                    subject = target_summary
                else:
                    continue
                if not matches(subject):
                    continue
                if entry_id not in own_entry_ids and weekday not in by_weekday.get(weekday, {}):
                    # 从别的周调进来的课次：常态课表里没有，需要单独补一条
                    lesson = timetable_summary_to_lesson(subject)
                    if lesson:
                        lesson["occurrence_code"] = code
                        lesson["change"] = change
                        lesson["date"] = day.isoformat()
                        extra_lessons.append(lesson)
                    continue
                bucket[entry_id] = {
                    "occurrence_code": code,
                    "change": _change_brief(change),
                    "date": day.isoformat(),
                }

        change_count = sum(
            1
            for bucket in by_weekday.values()
            for item in bucket.values()
            if item["occurrence_code"] != "regular"
        ) + len(extra_lessons)
        return {
            "available": True,
            "week_start": monday.isoformat(),
            "week_end": sunday.isoformat(),
            "term_start": term.start_date.isoformat(),
            "term_end": term.end_date.isoformat(),
            "by_weekday": {str(day): items for day, items in by_weekday.items()},
            "extra_lessons": extra_lessons,
            "change_count": change_count,
        }

    async def offering_candidates(
        self,
        *,
        class_id: str | None,
        term_id: str | None,
        course_id: str | None,
        exclude_teacher_id: str | None = None,
        org_id: UUID | None = None,
        current_user: AuthenticatedUser,
    ) -> dict[str, Any]:
        """开课计划的**级联候选**：给前端表单做减法，别让用户在全量列表里挑。

        为什么必须放服务端：课程要按班级专业过滤、教师要按**已排课冲突**过滤，
        后者要看已发布课表，前端拿不到；放前端会导致「选了才发现冲突」。

        - ``class_id`` 有值 ⇒ 课程只返回该班专业（含方向组）开设的课；
        - ``course_id`` 有值 ⇒ 教师返回在岗教师，并标注该教师本学期已有多少课次；
        - ``exclude_teacher_id`` ⇒ 主讲/协助互斥，候选里剔除已选的那个。
        """
        org_id = await self._org_id(current_user, "education:schedule:view", org_id)
        async with get_session_context() as session:
            term = await timetable_repository.current_term(session, org_id)
            if term_id:
                term = await timetable_repository.term(session, org_id, UUID(str(term_id)))
                if term is None:
                    raise AppException('学期不存在或不属于所选归属机构', status_code=409)
            major_ids: list[UUID] = []
            if class_id:
                # 班级 → 专业方向（edu_class_major，无软删；不按 is_primary 过滤，
                # 因为「按方向组授课」时非主专业也要能选）
                # ⚠️ 用 scalars()：exec() 对 select 实体返回 Row，取 row.major_id 会报 key 不存在
                class_rows = (
                    await session.execute(
                        select(EduClassMajor).where(
                            EduClassMajor.class_id == UUID(str(class_id))
                        )
                    )
                ).scalars().all()
                major_ids = [row.major_id for row in class_rows]
                if not major_ids:
                    # 班级没挂专业 ⇒ 退回该组织全部课程，别让用户什么都选不到
                    major_ids = []

            course_query = select(EduCourse).where(
                EduCourse.org_id == org_id,
                EduCourse.deleted_at.is_(None),
                EduCourse.is_active.is_(True),
            )
            if major_ids:
                # ⚠️ 不能只按 ``major_id.in_(...)`` 一刀切：
                # **公共课（语文/数学/英语/思政/艺术/体育）、早读/升旗等活动课、
                # 自习课都不属于任何专业**（``major_id`` 为 NULL，
                # ``course_type_code`` ∈ public/activity/self_study），
                # 但它们恰恰是每个班都要上的。只按专业过滤会把这些课全排掉
                # ⇒ 用户选了班级却看不到语文、数学。
                #
                # 口径：**「专业课」才按班级专业过滤；非专业课全校通用，一律返回。**
                course_query = course_query.where(
                    or_(
                        EduCourse.course_type_code != COURSE_TYPE_PROFESSIONAL,
                        EduCourse.major_id.in_(major_ids),
                    )
                )
            courses = (
                await session.execute(course_query.order_by(EduCourse.course_no))
            ).scalars().all()

            # 教师：取全部在岗（与代课口径一致，不要求有关联登录账号）
            teacher_query = select(EduTeacher).where(
                EduTeacher.org_id == org_id,
                EduTeacher.deleted_at.is_(None),
                EduTeacher.is_active.is_(True),
            )
            # ⚠️ 单列 select 必须用 scalars()：`.all()` 在这里返回 Row，
            # 后续取 row.id 会报「key 不存在 id」
            all_teachers = (
                await session.execute(teacher_query.order_by(EduTeacher.teacher_no))
            ).scalars().all()

            # ── 教师按**课程能力**收窄（edu_sched_teacher_course）──
            # capability_code: primary=主讲该课/ qualified=可上该课 / …；
            # is_preferred=True 优先排。
            # ⚠️ 课程没配能力时**必须退回全部在岗教师**：否则下拉直接空，
            # 用户会以为系统坏了（演示库里已有 2 门课没配能力）。
            capability_map: dict[UUID, str] = {}
            preferred: set[UUID] = set()
            excluded = UUID(str(exclude_teacher_id)) if exclude_teacher_id else None
            if course_id:
                cap_rows = (
                    await session.execute(
                        select(EduTeacherCourse).where(
                            EduTeacherCourse.org_id == org_id,
                            EduTeacherCourse.course_id == UUID(str(course_id)),
                        )
                    )
                ).scalars().all()
                capability_map = {row.teacher_id: row.capability_code for row in cap_rows}
                preferred = {
                    row.teacher_id for row in cap_rows if row.is_preferred
                }
                if not capability_map:
                    teachers = list(all_teachers)
                    return await self._candidates_payload(
                        term, major_ids, courses, teachers, {}, preferred, excluded
                    )
                teachers = [row for row in all_teachers if row.id in capability_map]
            else:
                teachers = list(all_teachers)

            # 已有排课节数（用于提示「演示人员26 · 本学期已排 12 节」）
            load_map: dict[UUID, int] = defaultdict(int)
            if term is not None:
                plan = await timetable_repository.current_published_plan(
                    session, org_id, term.id
                )
                if plan is not None:
                    entries = await timetable_repository.list_entries(session, org_id, plan.id)
                    context = await timetable_repository.load_context(
                        session, org_id, term.id
                    )
                    for entry in entries:
                        lead = context.lead_of(entry.offering_id) if context else None
                        if lead is not None:
                            load_map[lead] += int(entry.consecutive_periods or 1)

            names = await self._teacher_names(session, [row.id for row in all_teachers])

        return await self._candidates_payload(
            term, major_ids, courses, teachers, names, load_map, capability_map, preferred, excluded
        )

    @staticmethod
    async def _candidates_payload(
        term,
        major_ids: list[UUID],
        courses: list,
        teachers: list,
        names: dict[UUID, str],
        load_map: dict[UUID, int] | None = None,
        capability_map: dict[UUID, str] | None = None,
        preferred: set[UUID] | None = None,
        excluded: UUID | None = None,
    ) -> dict[str, Any]:
        """组装候选载荷（教师排序 + 标签在这里统一，避免两处返回结构不一致）。"""
        load_map = load_map or {}
        capability_map = capability_map or {}
        preferred = preferred or {}
        # 优先推荐 → 主讲该课 → 可上该课 → 其余（按工号）
        capability_rank = {"primary": 0, "qualified": 1, "backup": 2}

        def sort_key(row):
            return (
                0 if row.id in preferred else 1,
                capability_rank.get(capability_map.get(row.id), 3),
                row.teacher_no,
            )

        def label_of(row) -> str:
            base = f"{row.teacher_no} · {names.get(row.id) or ''}"
            capability = capability_map.get(row.id)
            if capability == "primary":
                tag = "【主讲该课】"
            elif capability == "qualified":
                tag = "【可上该课】"
            else:
                tag = ""
            return f"{base} {tag}（已排 {load_map.get(row.id, 0)} 节）".replace("  ", " ")

        visible = [row for row in teachers if excluded is None or row.id != excluded]
        return {
            "term": {
                "id": str(term.id),
                "label": f"{term.term_name}",
                "start_date": term.start_date.isoformat(),
                "end_date": term.end_date.isoformat(),
            }
            if term is not None
            else None,
            "class_major_ids": [str(value) for value in major_ids],
            "courses": [
                {
                    "value": str(row.id),
                    # 带类型标签：公共课/专业课混在一列时能一眼区分
                    "label": (
                        f"{row.course_no} · {row.course_name}"
                        f"【{COURSE_TYPE_LABELS.get(row.course_type_code, row.course_type_code)}】"
                    ),
                    "course_no": row.course_no,
                    "course_name": row.course_name,
                    "course_type_code": row.course_type_code,
                    "major_id": str(row.major_id) if row.major_id else None,
                    "is_lab_required": row.is_lab_required,
                    "default_consecutive_periods": row.default_consecutive_periods,
                }
                for row in sorted(
                    [course for course in courses if not is_self_study(course)],
                    # 排序：专业课在前（本班的），公共课在后，但公共课同样可选
                    key=lambda row: (
                        0 if row.course_type_code == COURSE_TYPE_PROFESSIONAL else 1,
                        row.course_no,
                    ),
                )
            ],
            "teachers": [
                {
                    "value": str(row.id),
                    "label": label_of(row),
                    "teacher_no": row.teacher_no,
                    "teacher_name": names.get(row.id) or "",
                    "assigned_periods": load_map.get(row.id, 0),
                    "capability_code": capability_map.get(row.id),
                    "is_preferred": row.id in preferred,
                }
                for row in sorted(visible, key=sort_key)
            ],
        }

    @staticmethod
    async def _teacher_names(session, teacher_ids: list[UUID]) -> dict[UUID, str]:
        """教师 id → 姓名（复用代课/薪酬同一口径，避免各处写法不一）。"""
        # 复用坐班模块的取数（教师 + 人员姓名），与代课/薪酬同一口径
        from .duty_repository import teacher_names

        if not teacher_ids:
            return {}
        rows = await teacher_names(session, set(teacher_ids))
        return {
            tid: (info.get("full_name") if isinstance(info, dict) else None) or ""
            for tid, info in rows.items()
        }

    @staticmethod
    def _occurrence_map(
        changes: list[dict[str, Any]], target_iso: str
    ) -> dict[str, tuple[str, dict[str, Any]]]:
        """算出「每个课次在 ``target_iso`` 这天的实际发生形态」。

        调课是 A↔B **互换**，涉及 4 个发生点：A 原日 ``moved_out``、A 目标日 ``moved_in``、
        B 原日 ``moved_out``、B 目标日 ``moved_in``；代课 / 改自习只影响原课次当天这 1 个点。

        按日期视图与周课表标注共用此口径，避免两处算出不同结果。
        """
        occurrence: dict[str, tuple[str, dict[str, Any]]] = {}
        for change in changes:
            code = change.get("change_type_code")
            original = change.get("original_entry") or {}
            original_id = original.get("id")
            if original_id:
                if change.get("original_date") == target_iso:
                    occurrence[original_id] = (
                        {"substitute": "substituted", "self_study": "self_study"}.get(
                            code, "moved_out"
                        ),
                        change,
                    )
                elif change.get("target_date") == target_iso and code == "swap":
                    occurrence[original_id] = ("moved_in", change)
            if code == "swap":
                target_entry = change.get("target_entry") or {}
                target_id = target_entry.get("id")
                if not target_id:
                    continue
                if change.get("target_date") == target_iso:
                    occurrence[target_id] = ("moved_out", change)
                elif change.get("original_date") == target_iso:
                    occurrence[target_id] = ("moved_in", change)
        return occurrence

    @staticmethod
    def _include_original_duties(user,org_id):
        from .teacher_lesson_calendar_service import includes_original_duties
        return includes_original_duties(user,org_id)

    @staticmethod
    def _daily_lessons(
        entries: list[dict[str, Any]],
        changes: list[dict[str, Any]],
        target_date: date,
        view: str,
        resource_id: str,
        time_slots: list[dict[str, Any]],
        *, include_original=False,
    ) -> list[dict[str, Any]]:
        """常态课次 + 变更叠加成当天的课次清单（按节次排序）。"""
        target_iso = target_date.isoformat()

        def matches(row: dict[str, Any]) -> bool:
            if view=='school':return True
            if view == "class":
                return row.get("class_id") == resource_id
            if view == "room":
                return row.get("room_id") == resource_id
            return resource_id in {
                row.get("lead_teacher_id"),
                row.get("assistant_teacher_id"),
            } or (include_original and resource_id in {
                row.get('original_lead_teacher_id'),row.get('original_assistant_teacher_id')})

        # 原时段标记与调入课次分别生成，避免按课次编号合并掉目标时段。
        occurrence = {key: value for key, value in TimetableService._occurrence_map(changes, target_iso).items()
                      if value[0] != 'moved_in'}
        entries_by_id = {entry['id']: entry for entry in entries}

        lessons: list[dict[str, Any]] = []
        seen: set[str] = set()
        for entry in entries:
            code, change = occurrence.get(entry["id"], (entry.get('occurrence_code','regular'), entry.get('change')))
            if change and entry.get('occurrence_code','regular')!='regular':
                raise AppException('同一课次存在多项已批准调整，请教务核对后再查询，不能覆盖已有安排',409)
            lessons.append({**entry, "occurrence_code": code, "change": change})
            seen.add(entry["id"])

        # 原日标记缺少常态条目时用已批准申请保存的原课次摘要补足。
        for entry_id, (code, change) in occurrence.items():
            if entry_id in seen:
                continue
            source = None
            for key in ("original_entry", "target_entry"):
                candidate = change.get(key) or {}
                if candidate.get("id") == entry_id:
                    source = candidate
                    break
            if not source:
                continue
            summary = timetable_summary_to_lesson(source)
            if summary:
                summary["occurrence_code"] = code
                summary["change"] = change
                lessons.append(summary)
                seen.add(entry_id)

        for change in changes:
            if change.get('change_type_code') != 'swap':
                continue
            for source_side, destination_side in (('original', 'target'), ('target', 'original')):
                if change.get(destination_side + '_date') != target_iso:
                    continue
                source = change.get(source_side + '_entry') or {}
                destination = change.get(destination_side + '_entry') or {}
                summary = timetable_summary_to_lesson(source)
                if not summary or not destination.get('slot_id'):
                    continue
                base = entries_by_id.get(source.get('id')) if change.get(source_side + '_date') == target_iso else None
                lessons.append({
                    **(base or summary),
                    'occurrence_key': f"schedule-change:{change.get('id') or change.get('change_no')}:{source['id']}:{target_iso}:in",
                    'start_slot_id': destination['slot_id'],
                    'room_id': destination.get('room_id'),
                    'room_name': destination.get('room_name') or '',
                    'occurrence_code': 'moved_in',
                    'change': change,
                })

        slots=sorted(time_slots,key=lambda s:s['sort_no'])
        for lesson in lessons:
            for role in ('lead','assistant'):
                lesson.setdefault('original_'+role+'_teacher_id',lesson.get(role+'_teacher_id'))
            change=lesson.get('change')
            if change:
                code=lesson['occurrence_code']
                if code=='substituted':
                    prefix='lead' if lesson.get('lead_teacher_id')==change.get('applicant_teacher_id') else 'assistant'
                    lesson[prefix+'_teacher_id']=change.get('counterpart_teacher_id')
                    lesson[prefix+'_teacher_name']=change.get('counterpart_teacher_name')
                elif code=='self_study':
                    for prefix in ('lead','assistant'):
                        lesson[prefix+'_teacher_id']=None
                        lesson[prefix+'_teacher_name']=''
                # 旧管理记录改变实际安排后，不再使用原批准投影冒充考勤/变更依据。
                lesson.pop('source_request_id',None)
            if change or not lesson.get('starts_at'):
                start=next((i for i,s in enumerate(slots) if s['id']==lesson.get('start_slot_id')),None)
                if start is not None:
                    occupied=[s for s in slots[start:] if s.get('is_schedulable',True)][:int(lesson.get('consecutive_periods') or 1)]
                    lesson['occupied_slot_ids']=[s['id'] for s in occupied]
                    lesson['start_time']=slots[start].get('start_time')
                    lesson['end_time']=occupied[-1].get('end_time') if occupied else None
            if lesson.get('change'):
                lesson.pop('starts_at',None)
                lesson.pop('ends_at',None)
        lessons=[lesson for lesson in lessons if matches(lesson)]

        slot_order = {str(slot["id"]): slot["sort_no"] for slot in time_slots}
        lessons.sort(
            key=lambda row: (
                slot_order.get(str(row.get("start_slot_id") or row.get("slot_id")), 999),
                row.get("course_name") or "",
            )
        )
        return lessons

    @staticmethod
    def _published_view(workspace: dict[str, Any], view: str, resource_id: str) -> dict[str, Any]:
        option_key = {"class": "classes", "teacher": "teachers"}.get(view)
        if option_key is None:
            raise AppException("手机端仅支持班级或教师课表")
        resource = next((row for row in workspace[option_key] if str(row["value"]) == resource_id), None)
        if resource is None:
            raise AppException("未找到对应的课表查看对象", status_code=404)
        if view == "class":
            entries = [row for row in workspace["entries"] if row["class_id"] == resource_id]
        else:
            entries = [
                row for row in workspace["entries"] if resource_id in {row.get("lead_teacher_id"), row.get("assistant_teacher_id")}
            ]
        return {
            "available": True,
            "plan": workspace["plan"],
            "view": view,
            "resource": resource,
            "time_slots": workspace["time_slots"],
            "entries": merge_patrols(entries, view),
        }

    async def mobile_published_timetable(
        self, view: str, resource_no: str | None, org_no: str | None, current_user: AuthenticatedUser
    ) -> dict[str, Any]:
        """小程序查询当前学期已发布课表；未传查看对象时，教师看本人课表。"""
        async with get_session_context() as session:
            org_id = (
                await timetable_repository.org_id_by_no(session, org_no.strip()) if org_no and org_no.strip() else current_user.org_id
            )
            if org_id is None:
                raise AppException("学校不存在", status_code=404)
            clean_no = (resource_no or "").strip()
            if view == "class":
                if not clean_no:
                    raise AppException("请指定班级编号")
                resource = await timetable_repository.class_by_no(session, org_id, clean_no)
                label = resource.class_name if resource else ""
            elif view == "teacher":
                if clean_no:
                    resource = await timetable_repository.teacher_by_no(session, org_id, clean_no)
                else:
                    resource = await timetable_repository.teacher_by_party(session, current_user.party_id, org_id)
                label = ""
            else:
                raise AppException("手机端仅支持班级或教师课表")
        if resource is None:
            raise AppException("未找到对应的课表查看对象", status_code=404)
        workspace = await self._published_workspace(org_id)
        if workspace is None:
            return {
                "available": False,
                "plan": None,
                "view": view,
                "resource": {"value": str(resource.id), "label": label, "code": clean_no},
                "time_slots": [],
                "entries": [],
            }
        return self._published_view(workspace, view, str(resource.id))

    def _workspace_payload(self, plan: Any, entries: list[Any], context: TimetableContext) -> dict[str, Any]:
        scheduled: dict[UUID, int] = defaultdict(int)
        for row in entries:
            scheduled[row.offering_id] += row.consecutive_periods
        slots = sorted((row for row in context.slots.values() if row.is_shown_in_timetable), key=slot_sort_key)
        entry_rows = []
        for row in entries:
            offering = context.offerings.get(row.offering_id)
            if offering is None:
                continue
            if is_rule_offering(context, offering):
                continue
            course = context.courses.get(offering.course_id)
            student_class = context.classes.get(offering.class_id)
            room = context.rooms.get(row.room_id) if row.room_id else None
            lead_id = context.lead_of(offering.id)
            assistant_id = context.assistant_of(offering.id)
            try:
                occupied = self._occupied_slot_ids(context, row.start_slot_id, row.consecutive_periods)
            except AppException:
                occupied = [row.start_slot_id]
            entry_rows.append(
                {
                    "id": str(row.id),
                    "offering_id": str(row.offering_id),
                    "offering_no": offering.offering_no,
                    "class_id": str(offering.class_id),
                    "class_major_id": str(offering.class_major_id) if offering.class_major_id else None,
                    "class_name": student_class.class_name if student_class else "",
                    "course_id": str(offering.course_id),
                    "course_name": course.course_name if course else "",
                    "weekday": row.weekday,
                    "start_slot_id": str(row.start_slot_id),
                    "occupied_slot_ids": [str(value) for value in occupied],
                    "consecutive_periods": row.consecutive_periods,
                    "teaching_periods": sum(1 for value in occupied if value in context.slots and context.slots[value].is_teaching),
                    "room_id": str(row.room_id) if row.room_id else None,
                    "room_name": room.room_name if room else "",
                    "lead_teacher_id": str(lead_id) if lead_id else None,
                    "lead_teacher_name": context.teacher_name(lead_id),
                    "assistant_teacher_id": str(assistant_id) if assistant_id else None,
                    "assistant_teacher_name": context.teacher_name(assistant_id),
                    "delivery_mode_code": offering.delivery_mode_code,
                    "joint_group_no": offering.joint_group_no,
                    "week_pattern_code": row.week_pattern_code,
                    "source_code": row.source_code,
                    "remark": row.remark,
                }
            )
        offering_rows = []
        for offering in sorted(context.offerings.values(), key=lambda row: (-(row.priority or 0), row.offering_no)):
            if is_rule_offering(context, offering) or offering.status_code == 'disabled':
                continue
            course = context.courses.get(offering.course_id)
            student_class = context.classes.get(offering.class_id)
            planned = offering.weekly_periods or 0
            arranged = scheduled.get(offering.id, 0)
            lead_id = context.lead_of(offering.id)
            assistant_id = context.assistant_of(offering.id)
            offering_rows.append(
                {
                    "id": str(offering.id),
                    "offering_no": offering.offering_no,
                    "class_id": str(offering.class_id),
                    "class_name": student_class.class_name if student_class else "",
                    "course_name": course.course_name if course else "",
                    "lead_teacher_id": str(lead_id) if lead_id else None,
                    "lead_teacher_name": context.teacher_name(lead_id),
                    "assistant_teacher_id": str(assistant_id) if assistant_id else None,
                    "delivery_mode_code": offering.delivery_mode_code,
                    "joint_group_no": offering.joint_group_no,
                    "planned_periods": planned,
                    "arranged_periods": arranged,
                    "remaining_periods": planned - arranged,
                    "default_consecutive_periods": offering.consecutive_periods
                    or (course.default_consecutive_periods if course and course.default_consecutive_periods else 1),
                    "fixed_room_id": str(offering.fixed_room_id) if offering.fixed_room_id else None,
                    "ready": offering.status_code == "ready" and offering.weekly_periods is not None and lead_id is not None,
                }
            )
        time_slots = []
        for row in slots:
            fixed_morning = is_morning_slot(row)
            fixed_activity = row.slot_type_code == "activity" and row.is_schedulable and not row.is_teaching
            time_slots.append(
                {
                    "id": str(row.id),
                    "slot_name": row.slot_name,
                    "sort_no": row.sort_no,
                    "start_time": row.start_time.strftime("%H:%M") if row.start_time else None,
                    "end_time": row.end_time.strftime("%H:%M") if row.end_time and row.end_time != row.start_time else None,
                    "slot_type_code": row.slot_type_code,
                    "is_shown_in_timetable": row.is_shown_in_timetable,
                    "is_schedulable": row.is_schedulable,
                    "is_teaching": row.is_teaching,
                    "full_width": not row.is_schedulable and not fixed_morning,
                    "fixed_activity": fixed_activity or fixed_morning or bool(friday_activity_name(row, 5)),
                    "fixed_activity_weekdays": [5] if friday_activity_name(row, 5) else [1, 2, 3, 4, 5],
                    "fixed_activity_name": "班主任早读值班" if fixed_morning else "社团活动课（体育锻炼、劳动/心理健康）" if fixed_activity else None,
                    "fixed_activity_names": {k: v + "（班主任）" for k, v in MORNING_NAMES.items()} if fixed_morning else FIXED_ACTIVITY_NAMES if fixed_activity else {5: friday_activity_name(row, 5)} if friday_activity_name(row, 5) else None,
                }
            )
        imported = imported_patrols(context, entries)
        imported_classes = {UUID(row['class_id']) for row in imported}
        patrols, patrol_issues = arrange_self_study(context, entry_rows, plan_key=str(plan.id),
            class_ids=display_ready_classes(context, entries) - imported_classes)
        entry_rows.extend(imported)
        entry_rows.extend(patrols)
        return {
            "plan": self._plan_dict(plan, context.term.term_name),
            "time_slots": time_slots,
            "entries": entry_rows,
            "offerings": offering_rows,
            "self_study_issues": patrol_issues,
            "classes": [
                {
                    "label": row.class_name,
                    "value": str(row.id),
                    "code": row.class_no,
                    "head_teacher_id": str(context.head_teachers[row.id]) if row.id in context.head_teachers else None,
                }
                for row in sorted(context.classes.values(), key=lambda item: item.class_name)
                if row.is_active
            ],
            "teachers": [
                {"label": context.teacher_name(row.id) or row.teacher_no, "value": str(row.id), "code": row.teacher_no}
                for row in sorted(context.teachers.values(), key=lambda item: item.teacher_no)
                if row.is_active
            ],
            "rooms": [
                {"label": row.room_name, "value": str(row.id), "code": row.room_no,
                 "room_type_code": row.room_type_code, "capacity": row.capacity,
                 "is_active": row.is_active}
                for row in sorted(context.rooms.values(), key=lambda item: item.room_name)
            ],
        }

    async def save_entry(self, payload: dict[str, Any], current_user: AuthenticatedUser) -> dict[str, Any]:
        action = "update" if payload.get("id") else "create"
        if f"education:{action}" not in current_user.permissions and "education:import" not in current_user.permissions:
            raise AppException(f"缺少权限：education:{action}", status_code=403)
        org_id = await self._org_id(current_user, f"education:{action}")
        plan_id = self._uuid(payload.get("plan_id"), "方案ID")
        offering_id = self._uuid(payload.get("offering_id"), "开课计划ID")
        async with get_session_context() as session:
            plan = await timetable_repository.plan(session, org_id, plan_id, for_update=True)
            if plan is None:
                raise AppException("课表方案不存在", status_code=404)
            if plan.status_code != "draft":
                raise AppException("已发布或归档的课表不能修改")
            context = await timetable_repository.load_context(session, org_id, plan.term_id)
            if context is None or offering_id not in context.offerings:
                raise AppException("开课计划不存在或不属于该学期")
            selected = context.offerings[offering_id]
            if selected.status_code != "ready" or selected.weekly_periods is None:
                raise AppException("只能安排已确认且已填写周课时的开课计划")
            if context.lead_of(selected.id) is None:
                raise AppException("该开课计划尚未指定主讲教师")

            entry_id = self._uuid(payload["id"], "课表条目ID") if payload.get("id") else None
            existing = await timetable_repository.entry(session, org_id, entry_id, for_update=True) if entry_id else None
            if entry_id and (existing is None or existing.plan_id != plan_id):
                raise AppException("课表条目不存在", status_code=404)
            all_entries = await timetable_repository.list_entries(session, org_id, plan_id)

            weekday = int(payload.get("weekday") or 0)
            if weekday < 1 or weekday > 5:
                raise AppException("星期必须在周一至周五之间")
            start_slot_id = self._uuid(payload.get("start_slot_id"), "开始节次ID")
            course = context.courses.get(selected.course_id)
            consecutive = int(
                payload.get("consecutive_periods")
                or selected.consecutive_periods
                or (course.default_consecutive_periods if course else None)
                or 1
            )
            selected_room = payload.get("room_id") or selected.fixed_room_id
            selected_room_id = self._uuid(selected_room, "场地ID") if selected_room else None

            group = [selected]
            group_existing_ids: set[UUID] = {existing.id} if existing else set()
            if is_joint(selected):
                group = [
                    row
                    for row in context.offerings.values()
                    if same_joint(row, selected)
                ]
                if existing:
                    for row in all_entries:
                        other = context.offerings.get(row.offering_id)
                        if (
                            other
                            and other.joint_group_no == selected.joint_group_no
                            and row.weekday == existing.weekday
                            and row.start_slot_id == existing.start_slot_id
                        ):
                            group_existing_ids.add(row.id)

            candidates = []
            for member in group:
                member_existing = next(
                    (row for row in all_entries if row.id in group_existing_ids and row.offering_id == member.id), None
                )
                if member.id == selected.id:
                    room_id = selected_room_id
                elif selected.delivery_mode_code == "offline":
                    room_id = selected_room_id
                elif member_existing:
                    room_id = member_existing.room_id
                else:
                    room_id = member.fixed_room_id or (
                        context.classes[member.class_id].default_room_id if member.class_id in context.classes else None
                    )
                if room_id is None:
                    raise AppException(f"联班计划 {member.offering_no} 尚未配置场地")
                try:
                    candidate = ScheduleEntryCreate(
                        org_id=org_id,
                        plan_id=plan_id,
                        offering_id=member.id,
                        weekday=weekday,
                        start_slot_id=start_slot_id,
                        consecutive_periods=consecutive,
                        room_id=room_id,
                        source_code=payload.get("source_code") or "manual",
                        remark=payload.get("remark"),
                    ).model_dump()
                except ValidationError as exc:
                    raise AppException(validation_message(exc)) from exc
                candidate["lead_teacher_id"] = context.lead_of(member.id)
                candidate["assistant_teacher_id"] = context.assistant_of(member.id)
                if member_existing:
                    candidate["id"] = member_existing.id
                candidates.append(candidate)

            others = [self._entry_data(row, context) for row in all_entries if row.id not in group_existing_ids]
            issues = []
            for candidate in candidates:
                issues.extend(
                    self._validate_candidate(candidate, [*others, *[item for item in candidates if item is not candidate]], context)
                )
                already = sum(
                    row.consecutive_periods
                    for row in all_entries
                    if row.offering_id == candidate["offering_id"] and row.id not in group_existing_ids
                )
                offering = context.offerings[candidate["offering_id"]]
                if already + candidate["consecutive_periods"] > (offering.weekly_periods or 0):
                    issues.append(
                        self._issue("hard", "WEEKLY_PERIODS_EXCEEDED", f"{offering.offering_no} 已排课时将超过计划周课时", offering_nos=[offering.offering_no])
                    )
            issues = self._dedupe_issues(issues)
            hard = [issue for issue in issues if issue["severity"] == "hard"]
            if hard:
                raise AppException("；".join(issue["message"] for issue in hard[:5]))

            saved_rows = []
            for candidate in candidates:
                row_id = candidate.pop("id", None)
                candidate.pop("lead_teacher_id", None)
                candidate.pop("assistant_teacher_id", None)
                candidate["updated_by"] = current_user.user_id
                if row_id:
                    candidate["updated_at"] = utc_now()
                    row = await timetable_repository.entry(session, org_id, row_id, for_update=True)
                    saved_rows.append(await timetable_repository.update_entry(session, row, candidate))
                else:
                    candidate["created_by"] = current_user.user_id
                    saved_rows.append(await timetable_repository.add_entry(session, candidate))
            from .lesson_resource_service import ensure_plan_bookings
            await ensure_plan_bookings(session, current_user, org_id, plan.id)
            try:
                await session.commit()
            except IntegrityError as exc:
                await session.rollback()
                raise AppException("同一开课计划在该时段已存在", status_code=409) from exc
        return {
            "saved": len(saved_rows),
            "entry_ids": [str(row.id) for row in saved_rows],
            "warnings": [issue for issue in issues if issue["severity"] == "soft"],
        }

    async def delete_entry(self, entry_id: str, current_user: AuthenticatedUser) -> dict[str, int]:
        org_id = await self._org_id(current_user, "education:delete")
        async with get_session_context() as session:
            entry = await timetable_repository.entry(session, org_id, self._uuid(entry_id, "课表条目ID"), for_update=True)
            if entry is None:
                raise AppException("课表条目不存在", status_code=404)
            plan = await timetable_repository.plan(session, org_id, entry.plan_id, for_update=True)
            if plan is None or plan.status_code != "draft":
                raise AppException("只有草稿课表可以删除课程")
            context = await timetable_repository.load_context(session, org_id, plan.term_id)
            all_entries = await timetable_repository.list_entries(session, org_id, plan.id)
            offering = context.offerings.get(entry.offering_id) if context else None
            delete_ids = [entry.id]
            if offering and is_joint(offering):
                delete_ids = [
                    row.id
                    for row in all_entries
                    if row.weekday == entry.weekday
                    and row.start_slot_id == entry.start_slot_id
                    and context.offerings.get(row.offering_id)
                    and context.offerings[row.offering_id].joint_group_no == offering.joint_group_no
                ]
            await timetable_repository.delete_entries_by_ids(session, delete_ids)
            await session.commit()
        return {"deleted": len(delete_ids)}

    async def validate_plan(self, plan_id: str, current_user: AuthenticatedUser, *, offering_ids: set[UUID] | None = None,
                            session=None, requested_org_id: UUID | None = None) -> dict[str, Any]:
        org_id = (await self._org_id(current_user) if requested_org_id is None
                  else await self._org_id(current_user, requested=requested_org_id))
        async def load(active_session):
            plan = await timetable_repository.plan(active_session, org_id, self._uuid(plan_id, "方案ID"))
            if plan is None:
                raise AppException("课表方案不存在", status_code=404)
            context = await timetable_repository.load_context(active_session, org_id, plan.term_id)
            entries = await timetable_repository.list_entries(active_session, org_id, plan.id)
            return context,entries
        if session is None:
            async with get_session_context() as owned_session:
                context,entries = await load(owned_session)
        else:
            context,entries = await load(session)
        if context is None:
            raise AppException("方案所属学期不存在")
        imported = imported_patrols(context, entries)
        imported_classes = {UUID(row['class_id']) for row in imported}
        entries = [row for row in entries if row.offering_id not in context.offerings
                   or not is_rule_offering(context, context.offerings[row.offering_id])]
        entry_data = [self._entry_data(row, context) for row in entries]
        from .schedule_personnel_policy import teacher_personnel_notices
        teacher_ids = {teacher for row in entry_data
                       for teacher in (row.get("lead_teacher_id"), row.get("assistant_teacher_id"))
                       if teacher is not None}
        personnel_notices = teacher_personnel_notices(
            teacher for key, teacher in context.teachers.items() if key in teacher_ids)
        selected_classes = ({context.offerings[oid].class_id for oid in offering_ids if oid in context.offerings}
                            if offering_ids is not None else None)
        _, issues = arrange_self_study(context, schedule_rows(context, entries), plan_key=plan_id,
                                      class_ids=(selected_classes if selected_classes is not None else set(context.classes)) - imported_classes)
        # 导入巡视不受“四节自动生成”覆盖，但原件中的教师/教室冲突仍须明确报告。
        for patrol in imported:
            if selected_classes is not None and UUID(patrol['class_id']) not in selected_classes:
                continue
            slot = context.slots[UUID(patrol['start_slot_id'])]
            for normal in entry_data:
                if normal['weekday'] != patrol['weekday']:
                    continue
                occupied = self._occupied_slot_ids(context, normal['start_slot_id'], normal['consecutive_periods'])
                if not any(slot.start_time < context.slots[s].end_time and context.slots[s].start_time < slot.end_time for s in occupied):
                    continue
                normal_offering = context.offerings.get(normal['offering_id'])
                if ((normal_offering and normal_offering.class_id == UUID(patrol['class_id'])) or
                    (patrol['room_id'] and normal.get('room_id') == UUID(patrol['room_id'])) or
                    UUID(patrol['lead_teacher_id']) in {normal.get('lead_teacher_id'), normal.get('assistant_teacher_id')}):
                    teacher_only = (not normal_offering or normal_offering.class_id != UUID(patrol['class_id'])) and normal.get('room_id') != UUID(patrol['room_id'])
                    issues.append(self._issue('soft' if patrol.get('is_historical_import') and teacher_only else 'hard','IMPORTED_PATROL_CONFLICT',
                        f"{patrol['class_name']}周{patrol['weekday']} {slot.slot_name}的原课表自习巡视与授课冲突，请核对原件",
                        entry_ids=[patrol['id'],str(normal['id'])]))
        for candidate in entry_data:
            issues.extend(self._validate_candidate(candidate, [row for row in entry_data if row["id"] != candidate["id"]], context))
        scheduled: dict[UUID, int] = defaultdict(int)
        for row in entries:
            scheduled[row.offering_id] += row.consecutive_periods
        for offering in context.offerings.values():
            if is_rule_offering(context, offering):
                continue
            if offering_ids is not None and offering.id not in offering_ids:
                continue
            if offering.status_code != "ready" or offering.weekly_periods is None:
                continue
            actual = scheduled.get(offering.id, 0)
            if actual != offering.weekly_periods:
                issues.append(
                    self._issue(
                        "hard",
                        "WEEKLY_PERIODS_INCOMPLETE",
                        f"{offering.offering_no} 计划 {offering.weekly_periods} 节，当前已排 {actual} 节",
                        offering_nos=[offering.offering_no],
                    )
                )
        joint_groups: dict[str, list[Any]] = defaultdict(list)
        for offering in context.offerings.values():
            if is_rule_offering(context, offering):
                continue
            if offering_ids is not None and offering.id not in offering_ids:
                continue
            if is_joint(offering):
                joint_groups[offering.joint_group_no].append(offering)
        for group_no, offerings in joint_groups.items():
            sets = [
                {(row.weekday, row.start_slot_id, row.consecutive_periods,
                    row.room_id if offering.delivery_mode_code == "offline" else None)
                    for row in entries if row.offering_id == offering.id}
                for offering in offerings
            ]
            if sets and any(value != sets[0] for value in sets[1:]):
                issues.append(
                    self._issue(
                        "hard",
                        "JOINT_GROUP_TIME_MISMATCH",
                        f"联班组 {group_no} 的班级未安排在相同时间",
                        offering_nos=[row.offering_no for row in offerings],
                    )
                )
        issues = self._dedupe_issues(issues)
        hard_count = sum(issue["severity"] == "hard" for issue in issues)
        soft_count = sum(issue["severity"] == "soft" for issue in issues)
        return {
            "valid": hard_count == 0,
            "summary": {
                "offerings": len([row for row in context.offerings.values() if row.status_code == "ready" and (offering_ids is None or row.id in offering_ids)]),
                "entries": len(entries),
                "hard": hard_count,
                "soft": soft_count,
            },
            "issues": issues,
            "personnel_notices": personnel_notices,
        }

    async def publish_plan(self, plan_id: str, confirm_soft: bool, current_user: AuthenticatedUser) -> dict[str, Any]:
        # Preserve the old HTTP contract, but never its approval-bypassing path.
        from .schedule_release_service import publish
        from .schedule_lifecycle_repository import repository as lifecycle_repo
        from uuid import uuid4
        org_id=await self._org_id(current_user,"education:schedule:publish")
        async with get_session_context() as session:
            if not await lifecycle_repo.ready(session):
                raise AppException("发布流程尚未完成数据库升级，请联系管理员更新后再试",409)
            release=await publish(session,current_user=current_user,org_id=org_id,
                plan_id=self._uuid(plan_id,"课表"),request_key=uuid4(),confirm_soft=confirm_soft)
            await session.commit()
            plan=await timetable_repository.plan(session,org_id,release.plan_id)
            await session.refresh(plan)
            from .schedule_release_service import plan_states
            states=await plan_states(session,current_user,org_id,[plan])
            return {**self._plan_dict(plan),"release_id":str(release.id),
                **states.get(plan.id,{})}

    async def withdraw_plan(self, plan_id: str, current_user: AuthenticatedUser) -> dict[str, Any]:
        org_id = await self._org_id(current_user, "education:schedule:publish")
        async with get_session_context() as session:
            plan = await timetable_repository.plan(session, org_id, self._uuid(plan_id, "方案ID"), for_update=True)
            if plan is None:
                raise AppException("课表方案不存在", status_code=404)
            if plan.status_code != "published":
                raise AppException("只有已发布方案可以撤回")
            raise AppException(
                '已发布课表不能直接撤回，以免当前学期没有可用课表。请通过“调整课表”发布替换版本；新版本启用前继续使用原课表。',
                409,
            )

    async def import_file(self, content: bytes, filename: str, current_user: AuthenticatedUser) -> dict[str, Any]:
        from .timetable_excel import parse_timetable_import

        rows, errors = parse_timetable_import(content, filename)
        result: dict[str, Any] = {
            "rows": len(rows),
            "created": 0,
            "updated": 0,
            "failed": len({item["row"] for item in errors}),
            "errors": errors,
        }
        if errors:
            return result
        org_id = await self._org_id(current_user, "education:import")
        async with get_session_context() as session:
            plans = await timetable_repository.list_plans(session, org_id)
        plans_by_no = {row.plan_no: row for row in plans}
        cache: dict[UUID, dict[str, Any]] = {}
        for row_no, raw in rows:
            try:
                plan = plans_by_no.get(raw["plan_no"])
                if plan is None:
                    raise AppException(f"方案编号“{raw['plan_no']}”不存在")
                if plan.status_code != "draft":
                    raise AppException("只能导入草稿方案")
                if plan.id not in cache:
                    cache[plan.id] = await self.workspace(str(plan.id), current_user)
                workspace = cache[plan.id]
                offering = next((item for item in workspace["offerings"] if item["offering_no"] == raw["offering_no"]), None)
                if offering is None:
                    raise AppException(f"开课编号“{raw['offering_no']}”不存在于该学期")
                slot = next((item for item in workspace["time_slots"] if item["slot_name"] == raw["start_slot_name"]), None)
                if slot is None:
                    raise AppException(f"开始节次“{raw['start_slot_name']}”不存在")
                room = next((item for item in workspace["rooms"] if item["code"] == raw["room_no"]), None)
                if room is None:
                    raise AppException(f"场地编号“{raw['room_no']}”不存在")
                existing = next(
                    (
                        item
                        for item in workspace["entries"]
                        if item["offering_id"] == offering["id"]
                        and item["weekday"] == raw["weekday"]
                        and item["start_slot_id"] == slot["id"]
                    ),
                    None,
                )
                save_payload = {
                    "plan_id": str(plan.id),
                    "offering_id": offering["id"],
                    "weekday": raw["weekday"],
                    "start_slot_id": slot["id"],
                    "consecutive_periods": raw["consecutive_periods"],
                    "room_id": room["value"],
                    "source_code": "import",
                    "remark": raw.get("remark"),
                }
                if existing:
                    save_payload["id"] = existing["id"]
                await self.save_entry(save_payload, current_user)
                result["updated" if existing else "created"] += 1
                cache[plan.id] = await self.workspace(str(plan.id), current_user)
            except AppException as exc:
                result["errors"].append({"row": row_no, "message": exc.message})
        result["failed"] = len({item["row"] for item in result["errors"]})
        return result


timetable_service = TimetableService()


__all__ = ["TimetableService", "slot_sort_key", "timetable_service"]
