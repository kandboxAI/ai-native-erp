"""排考业务服务（需求 3 / B-3 的「与排课系统联动排考」）。

需求原文
--------
「与排课系统联动排考，将**考试时间段按一节课排入课表**并**自动生成考试成绩单**。」

落地口径
--------
1. **按节次占位**：自动排考默认 1 节，手工可显式选择连续节次，落在 ``edu_exam``
   的 ``start_date ~ end_date`` 时间窗内；完整连排占用参与冲突校验；
2. **与正式日期课表做冲突校验**：默认按考试日期读取日历中的最终课程，
   换版前后分别选正式版本，并纳入已批准的停课、调休及调代课；
   班级、教师（主讲 + 协助 + 监考）、考场任一冲突即换时段；
   考试**不回写**常态课表（课表是每周固定模板，考试是某一天的临时安排）；
   formal_calendar统一使用北京时间，不接收页面时区配置；整个候选窗先核对正式来源。
   显式legacy_weekly/approved_actual保留兼容，均保留既有考试检查。
3. **自动生成成绩单**：排定后为每个开课计划建 ``edu_exam_score_sheet``（草稿）
   并按在班学生铺 ``edu_exam_score`` 空行，教师打开成绩页即可直接录分；
4. **教师改派监考**：不指定监考人时默认取开课计划主讲教师。

一键排考用的是与自动排课同一套可解释思路：**贪心 + 占用表 + 可读原因**，
排不下的场次返回原因（而不是静默丢弃）。
"""

from __future__ import annotations

import logging
import hashlib
import json
from datetime import date, timedelta, timezone
from decimal import Decimal
from typing import Any, Iterator
from uuid import UUID

from sqlmodel import select

from app.auth.schemas import AuthenticatedUser
from app.auth.scope_filters import scoped_conditions
from app.core.exceptions import AppException
from app.framework.datetime_local import local_now
from app.framework.db.session import get_session_context

from . import exam_session_repository as repo
from .evaluation_support import notify, parse_uuid
from .exam_session_models import EduExamSession
from .exam_session_schemas import (
    ExamSessionAutoPlan,
    ExamSessionQuery,
    ExamSessionStatusWrite,
    ExamSessionWrite,
)
from .grade_models import EduExam
from .models import EduCourseOffering
from .timetable_repository import timetable_repository
from .timetable_service import resolve_school_org, slot_sort_key
from .weekly_occurrence_domain import WeeklyEntry, WeeklySlot, expand_weekly_entry

logger = logging.getLogger(__name__)

PERM_VIEW = "education:exam-schedule:view"
PERM_MANAGE = "education:exam-schedule:manage"

STATUS_LABELS = {
    "draft": "草稿",
    "scheduled": "已排定",
    "in_progress": "进行中",
    "closed": "已结束",
    "cancelled": "已取消",
}
ALLOWED_TRANSITIONS: dict[str, set[str]] = {
    "draft": {"scheduled", "cancelled"},
    "scheduled": {"in_progress", "cancelled"},
    "in_progress": {"closed"},
    "closed": set(),
    "cancelled": {"draft"},
}

REASON_CLASS_BUSY = "该节次班级已有课"
REASON_TEACHER_BUSY = "该节次教师已有课或已被安排监考"
REASON_ROOM_BUSY = "该节次考场已被占用"
REASON_NO_SLOT = "时间窗内没有可用节次"
REASON_DATE_OUT = "考试日期不在考试时间窗内"
REASON_NO_OFFERING = "开课计划不在本学期"


def _num(value: Decimal | None) -> float | None:
    return float(value) if value is not None else None


class ExamScheduleService:
    # ─────────────── 读取 ───────────────

    async def list_sessions(self, payload: ExamSessionQuery, user: AuthenticatedUser) -> dict[str, Any]:
        org_id = await resolve_school_org(user, PERM_VIEW)
        async with get_session_context() as session:
            # 数据范围走 scoped_conditions（related 口径已在 scope.py 登记 edu_exam_session）
            scope = scoped_conditions(EduExamSession, user, PERM_VIEW)
            filters = {
                "org_id": org_id,
                "scope": scope,
                "exam_id": payload.exam_id,
                "offering_ids": [payload.offering_id] if payload.offering_id else None,
                "from_date": payload.from_date,
                "to_date": payload.to_date,
                "status_codes": [payload.status_code] if payload.status_code else None,
            }
            total = await repo.count_sessions(session, **filters)
            rows = await repo.list_sessions(
                session,
                **filters,
                offset=(payload.page - 1) * payload.page_size,
                limit=payload.page_size,
            )
            data = await self._serialize(session, rows)
        return {
            "list": data,
            "total": total,
            "page": payload.page,
            "page_size": payload.page_size,
        }

    async def detail(self, session_id: str, user: AuthenticatedUser) -> dict[str, Any]:
        org_id = await resolve_school_org(user, PERM_VIEW)
        async with get_session_context() as session:
            row = await repo.by_id(session, parse_uuid(session_id, "考试场次ID"))
            if row is None or str(row.org_id) != str(org_id):
                raise AppException("考试场次不存在", status_code=404)
            data = (await self._serialize(session, [row]))[0]
        return data

    async def options(self, user: AuthenticatedUser, exam_id: UUID | None = None) -> dict[str, Any]:
        org_id = await resolve_school_org(user, PERM_VIEW)
        async with get_session_context() as session:
            exams = await repo.exam_options(session, org_id=org_id)
            exam = await self._exam(session, org_id, exam_id) if exam_id else None
            term = await timetable_repository.current_term(session, org_id) if exam is None else None
            term_id = exam.term_id if exam else (term.id if term else None)
            context = await timetable_repository.load_context(session, org_id, term_id) if term_id else None
            offerings = self._exam_offerings(context, exam, None) if context and exam else []
        return {
            "exams": [
                {
                    "value": str(row.id),
                    "label": f"{row.exam_name}（{row.exam_type_code}）",
                    "term_id": str(row.term_id),
                    "start_date": row.start_date.isoformat() if row.start_date else None,
                    "end_date": row.end_date.isoformat() if row.end_date else None,
                }
                for row in exams
            ],
            "offerings": [
                {"value": str(row.id), "label": " · ".join([
                    context.classes[row.class_id].class_name if row.class_id in context.classes else "未设置班级",
                    context.courses[row.course_id].course_name if row.course_id in context.courses else "未设置课程",
                    row.offering_no,
                ])} for row in offerings
            ],
            "time_slots": [
                {
                    "value": str(row.id),
                    "label": row.slot_name,
                    "start_time": row.start_time.strftime("%H:%M"),
                    "is_teaching": row.is_teaching,
                }
                for row in sorted((context.slots.values() if context else []), key=slot_sort_key)
                if row.is_schedulable
            ],
            "rooms": [
                {"value": str(row.id), "label": row.room_name, "room_type_code": row.room_type_code}
                for row in sorted((context.rooms.values() if context else []), key=lambda item: item.room_name)
                if row.is_active
            ],
            "teachers": [
                {"value": str(row.id), "label": context.teacher_name(row.id) or row.teacher_no}
                for row in sorted((context.teachers.values() if context else []), key=lambda item: item.teacher_no)
                if row.is_active
            ],
            "statuses": [{"value": key, "label": value} for key, value in STATUS_LABELS.items()],
        }

    # ─────────────── 排考 ───────────────

    async def save_session(self, payload: ExamSessionWrite, user: AuthenticatedUser) -> dict[str, Any]:
        org_id = await resolve_school_org(user, PERM_MANAGE)
        async with get_session_context() as session:
            exam = await self._exam(session, org_id, payload.exam_id)
            await timetable_repository.lock_terms_for_dates(session,org_id,payload.session_date,payload.session_date)
            offering = await self._offering(session, org_id, exam.term_id, payload.offering_id)
            self._check_date(exam, payload.session_date)
            room_id = payload.room_id or offering.fixed_room_id
            invigilator_id = payload.invigilator_teacher_id or await self._lead_teacher(session, offering.id,
                **({'on_date':payload.session_date} if payload.schedule_source_key=='formal_calendar' else {}))
            existing = await repo.session_by_offering_exam(session, exam.id, offering.id, for_update=True)
            if payload.schedule_source_key == 'formal_calendar':
                self._check_calendar_edit_dates(payload.session_date, existing)
            if existing is not None and existing.status_code not in {"draft", "scheduled"}:
                raise AppException(self._replan_rejection(existing.status_code), status_code=409)
            conflict = await self._conflict(
                session,
                org_id=org_id,
                offering=offering,
                day=payload.session_date,
                slot_id=payload.start_slot_id,
                room_id=room_id,
                invigilator_id=invigilator_id,
                exclude_id=existing.id if existing else None,
                consecutive_periods=payload.consecutive_periods,
                **(dict(current_user=user, school_timezone=payload.school_timezone)
                   if payload.schedule_source_key == 'approved_actual' else {}),
                **(dict(current_user=user, formal_calendar_cache={})
                   if payload.schedule_source_key == 'formal_calendar' else {}),
            )
            if conflict:
                raise AppException(conflict)
            data = {
                "session_date": payload.session_date,
                "start_slot_id": payload.start_slot_id,
                "consecutive_periods": payload.consecutive_periods,
                "room_id": room_id,
                "invigilator_teacher_id": invigilator_id,
                "full_score": payload.full_score,
                "remark": payload.remark,
                "status_code": "scheduled",
                "updated_at": local_now(),
                "updated_by": user.user_id,
            }
            if existing is None:
                row = await repo.add(
                    session,
                    EduExamSession(
                        org_id=org_id,
                        exam_id=exam.id,
                        offering_id=offering.id,
                        created_by=user.user_id,
                        **data,
                    ),
                )
            else:
                row = await repo.update_row(session, existing, data)
            await self._ensure_sheet(session, row, offering, user)
            await session.commit()
            result = (await self._serialize(session, [row]))[0]
        return result

    async def auto_plan(self, payload: ExamSessionAutoPlan, user: AuthenticatedUser) -> dict[str, Any]:
        """一键排考：把一次考试按一节课铺进考试时间窗，并自动生成成绩单。"""
        org_id = await resolve_school_org(user, PERM_MANAGE)
        async with get_session_context() as session:
            exam = await self._exam(session, org_id, payload.exam_id)
            start = payload.start_date or exam.start_date
            end = payload.end_date or exam.end_date
            if start is None or end is None:
                raise AppException("考试未设置起止日期，无法自动排考")
            if end < start:
                raise AppException("考试结束日期不能早于开始日期")

            self._check_date(exam, start)
            self._check_date(exam, end)
            await timetable_repository.lock_terms_for_dates(session,org_id,start,end)

            context = await timetable_repository.load_context(session, org_id, exam.term_id)
            if context is None:
                raise AppException("考试所属学期不存在")
            offerings = self._exam_offerings(context, exam, payload.offering_ids)
            if not offerings:
                raise AppException("本次考试范围内没有可排考的开课计划")

            use_actual = payload.schedule_source_key == 'approved_actual'
            use_calendar = payload.schedule_source_key == 'formal_calendar'
            calendar_cache = {}
            if use_calendar:
                self._check_calendar_edit_dates(start)
                from .exam_schedule_source_service import require_formal_exam_window
                await require_formal_exam_window(session,current_user=user,org_id=org_id,
                    term_id=exam.term_id,date_from=start,date_to=end,class_ids={row.class_id for row in offerings},cache=calendar_cache)
            if use_actual:
                from .exam_schedule_source_service import require_approved_exam_window
                await require_approved_exam_window(session, current_user=user, org_id=org_id,
                    term_id=exam.term_id, date_from=start, date_to=end,
                    class_ids={row.class_id for row in offerings},
                    school_timezone=payload.school_timezone)
            slots = sorted(
                (row for row in context.slots.values() if row.is_schedulable),
                key=slot_sort_key,
            )
            allowed_slots = (
                [row for row in slots if row.id in set(payload.slot_ids)] if payload.slot_ids else slots
            )
            if not allowed_slots:
                raise AppException("没有可用的考试节次")

            # 新流程预筛只含本批考试；真实课次在统一_conflict逐候选校验。
            occupied = {}
            rooms = self._room_pool(context, payload.room_ids)

            notice_rows: list[EduExamSession] = []
            created: list[dict[str, Any]] = []
            failed: list[dict[str, Any]] = []
            last_failure: dict[UUID, tuple[date, str]] = {}
            day = start
            while day <= end and len(created) + len(failed) < len(offerings):
                if use_calendar:
                    context=await timetable_repository.load_context(session,org_id,exam.term_id,day)
                    if context is None:raise AppException('考试所属学期不存在')
                if not use_actual and not use_calendar:
                    # 周模板也按候选日期选正式版本；保留本批已落地的日期占用。
                    occupied={key:value for key,value in occupied.items() if isinstance(key[0],date)}
                    occupied.update(self._occupancy(context,await self._published_entries(session,org_id,exam.term_id,on_date=day)))
                if use_calendar or day.isoweekday() <= 5:
                    for offering in offerings:
                        if any(row["offering_id"] == str(offering.id) for row in created + failed):
                            continue
                        existing = await repo.session_by_offering_exam(session, exam.id, offering.id, for_update=True)
                        if use_calendar:
                            self._check_calendar_edit_dates(day, existing)
                        if existing is not None and existing.status_code not in {"draft", "scheduled"}:
                            failed.append({
                                "offering_id": str(offering.id), "offering_no": offering.offering_no,
                                "session_date": day.isoformat(),
                                "reason": self._replan_rejection(existing.status_code),
                            })
                            continue
                        placed = None
                        for candidate in self._placements(
                            offering=offering,
                            day=day,
                            slots=allowed_slots,
                            rooms=rooms,
                            occupied=occupied,
                            context=context,
                            invigilator_id=payload.invigilator_teacher_id,
                        ):
                            slot_row, room_id, invigilator_id = candidate
                            conflict = await self._conflict(
                                session,
                                org_id=org_id,
                                offering=offering,
                                day=day,
                                slot_id=slot_row.id,
                                room_id=room_id,
                                invigilator_id=invigilator_id,
                                exclude_id=existing.id if existing else None,
                                **({'current_user': user, 'school_timezone': payload.school_timezone}
                                   if use_actual else {}),
                                **({'current_user':user,'formal_calendar_cache':calendar_cache}
                                   if use_calendar else {}),
                            )
                            if conflict:
                                last_failure[offering.id] = (day, conflict)
                                continue
                            placed = candidate
                            break
                        if placed is None:
                            last_failure.setdefault(offering.id, (day, REASON_NO_SLOT))
                            continue
                        slot_row, room_id, invigilator_id = placed
                        if existing is not None and existing.status_code != "draft" and not payload.overwrite:
                            failed.append(
                                {
                                    "offering_id": str(offering.id),
                                    "offering_no": offering.offering_no,
                                    "session_date": day.isoformat(),
                                    "reason": f"已存在{STATUS_LABELS.get(existing.status_code, existing.status_code)}的场次",
                                }
                            )
                            continue
                        data = {
                            "session_date": day,
                            "start_slot_id": slot_row.id,
                            "consecutive_periods": 1,
                            "room_id": room_id,
                            "invigilator_teacher_id": invigilator_id,
                            "full_score": payload.full_score,
                            "status_code": "scheduled",
                            "updated_at": local_now(),
                            "updated_by": user.user_id,
                        }
                        if existing is None:
                            row = await repo.add(
                                session,
                                EduExamSession(
                                    org_id=org_id,
                                    exam_id=exam.id,
                                    offering_id=offering.id,
                                    created_by=user.user_id,
                                    **data,
                                ),
                            )
                        else:
                            row = await repo.update_row(session, existing, data)
                        self._occupy(occupied, offering, day, slot_row, room_id, invigilator_id, context)
                        if payload.generate_sheets:
                            await self._ensure_sheet(session, row, offering, user)
                        notice_rows.append(row)
                        created.append(
                            {
                                "id": str(row.id),
                                "offering_id": str(offering.id),
                                "offering_no": offering.offering_no,
                                "session_date": day.isoformat(),
                                "start_slot_id": str(slot_row.id),
                            }
                        )
                day += timedelta(days=1)
            handled = {row["offering_id"] for row in created + failed}
            for offering in offerings:
                if str(offering.id) not in handled:
                    failed_day, reason = last_failure.get(offering.id, (end, REASON_NO_SLOT))
                    failed.append({
                        "offering_id": str(offering.id),
                        "offering_no": offering.offering_no,
                        "session_date": failed_day.isoformat(),
                        "reason": reason,
                    })
            if created:
                # begin_nested会隐式flush；业务写入失败须在通知容错边界外传播。
                await session.flush()
                try:
                    async with session.begin_nested():
                        await self._notify_invigilators(session, exam, notice_rows)
                except Exception:  # noqa: BLE001
                    # 保存点退出后再容错，避免失败查询污染排考事务；不记录人员或SQL。
                    logger.warning("排考通知登记失败；通知准备已回滚，本次排考继续提交")
            await session.commit()

        return {
            "planned": len(created),
            "failed": failed,
            "summary": {
                "exam_id": str(payload.exam_id),
                "window": {"start": start.isoformat(), "end": end.isoformat()},
                "offerings": len(offerings),
                "created": len(created),
                "unplanned": len(failed),
                "generated_sheets": payload.generate_sheets,
            },
            "sessions": created,
        }

    async def _notify_invigilators(self, session, exam: EduExam, rows: list[EduExamSession]) -> None:
        """仅通知本次实际保存的监考，成绩单关联不代表送达或可录分。"""
        teacher_ids = {row.invigilator_teacher_id for row in rows if row.invigilator_teacher_id}
        if not teacher_ids:
            return
        user_ids = await repo.invigilator_user_ids(session, org_id=exam.org_id, teacher_ids=teacher_ids)
        if not user_ids:
            return
        sheet_count = sum(row.score_sheet_id is not None for row in rows)
        # 对本次已保存结果取摘要；调用时钟不能区分业务事件，也不能作为重放依据。
        # 持久修订时间区分改回旧安排，顺序及审计动作人不影响同一结果重放。
        saved_results = sorted([
            str(row.id), str(row.org_id), str(row.exam_id), str(row.offering_id),
            row.session_date.isoformat(), str(row.start_slot_id), row.consecutive_periods,
            str(row.room_id) if row.room_id else None,
            str(row.invigilator_teacher_id) if row.invigilator_teacher_id else None,
            str(row.score_sheet_id) if row.score_sheet_id else None,
            row.status_code, format(row.full_score, ".2f"),
            row.updated_at.astimezone(timezone.utc).isoformat(),
        ] for row in rows)
        event_result = json.dumps(
            {"version": 1, "org_id": str(exam.org_id), "rows": saved_results,
             "recipients": sorted({str(value) for value in user_ids})},
            ensure_ascii=True, separators=(",", ":"), sort_keys=True,
        )
        result_hash = hashlib.sha256(event_result.encode("utf-8")).hexdigest()
        await notify(
            session,
            scene_code="education.exam_schedule",
            business_type="education_exam",
            business_id=exam.id,
            event_key=f"education.exam_schedule:{exam.id}:{result_hash}",
            org_id=exam.org_id,
            payload={
                "title": "排考安排已生成",
                "content": f"{exam.exam_name} 已排定 {len(rows)} 场考试，其中 {sheet_count} 场已关联成绩单，请核对监考安排及成绩单状态。",
                "redirect_url": f"/education/exam-schedule?exam_id={exam.id}",
            },
            recipients={"invigilators": user_ids},
        )

    @staticmethod
    def _replan_rejection(status: str) -> str:
        if status == "cancelled":
            return "这场考试已取消，请先在场次操作中恢复为草稿，再重新排考"
        return f"这场考试{STATUS_LABELS.get(status, '状态异常')}，不能修改安排；请保留原考务记录"

    async def change_status(self, session_id: str, payload: ExamSessionStatusWrite, user: AuthenticatedUser) -> dict[str, Any]:
        org_id = await resolve_school_org(user, PERM_MANAGE)
        async with get_session_context() as session:
            row = await repo.by_id(session, parse_uuid(session_id, "考试场次ID"), for_update=True)
            if row is None or str(row.org_id) != str(org_id):
                raise AppException("考试场次不存在", status_code=404)
            target = payload.status_code
            if target not in STATUS_LABELS:
                raise AppException("考试场次状态取值不正确")
            if target != row.status_code and target not in ALLOWED_TRANSITIONS.get(row.status_code, set()):
                raise AppException(
                    f"不能从{STATUS_LABELS.get(row.status_code, row.status_code)}"
                    f"变更为{STATUS_LABELS[target]}"
                )
            row = await repo.update_row(
                session,
                row,
                {
                    "status_code": target,
                    "remark": payload.remark if payload.remark is not None else row.remark,
                    "updated_at": local_now(),
                    "updated_by": user.user_id,
                },
            )
            await session.commit()
            result = (await self._serialize(session, [row]))[0]
        return result

    async def delete_session(self, session_id: str, user: AuthenticatedUser) -> dict[str, Any]:
        org_id = await resolve_school_org(user, PERM_MANAGE)
        async with get_session_context() as session:
            row = await repo.by_id(session, parse_uuid(session_id, "考试场次ID"), for_update=True)
            if row is None or str(row.org_id) != str(org_id):
                raise AppException("考试场次不存在", status_code=404)
            if row.status_code not in {"draft", "cancelled"}:
                raise AppException("只有草稿或已取消的场次可以删除")
            row.deleted_at = local_now()
            row.deleted_by = user.user_id
            session.add(row)
            await session.commit()
        return {"deleted": True}

    # ─────────────── 内部：校验与排位 ───────────────

    @staticmethod
    def _check_date(exam: EduExam, day: date) -> None:
        if exam.start_date and day < exam.start_date:
            raise AppException(REASON_DATE_OUT)
        if exam.end_date and day > exam.end_date:
            raise AppException(REASON_DATE_OUT)

    async def _exam(self, session, org_id: UUID, exam_id: UUID) -> EduExam:
        row = (
            await session.exec(
                select(EduExam).where(
                    EduExam.id == exam_id, EduExam.org_id == org_id, EduExam.deleted_at.is_(None)
                )
            )
        ).first()
        if row is None:
            raise AppException("考试不存在", status_code=404)
        return row

    async def _offering(self, session, org_id: UUID, term_id: UUID, offering_id: UUID) -> EduCourseOffering:
        row = (
            await session.exec(
                select(EduCourseOffering).where(
                    EduCourseOffering.id == offering_id,
                    EduCourseOffering.org_id == org_id,
                    EduCourseOffering.term_id == term_id,
                    # EduCourseOffering 没有 deleted_at 列（开课计划是硬引用，删除靠状态）
                )
            )
        ).first()
        if row is None:
            raise AppException(REASON_NO_OFFERING)
        return row

    async def _lead_teacher(self, session, offering_id: UUID, *, on_date: date | None = None) -> UUID | None:
        from .models import EduOfferingTeacher
        from .repository import offering_teachers

        mapping = await offering_teachers(session, {offering_id}, **({'today':on_date} if on_date else {}))
        return mapping.get(offering_id, {}).get("lead")

    @staticmethod
    def _exam_offerings(context, exam: EduExam, offering_ids: list[UUID] | None):
        rows = [
            row
            for row in context.offerings.values()
            if row.term_id == exam.term_id and row.status_code != "disabled"
        ]
        if offering_ids:
            wanted = set(offering_ids)
            rows = [row for row in rows if row.id in wanted]
        return sorted(rows, key=lambda row: row.offering_no)

    @staticmethod
    def _check_calendar_edit_dates(day, existing=None):
        today = local_now().date()
        if day < today or (existing is not None and existing.session_date < today):
            raise AppException('已经过去的考试日期不能新增或改期，请保留历史安排并选择今天或之后的日期',status_code=409)

    async def _published_entries(self, session, org_id: UUID, term_id: UUID, *, on_date: date | None = None):
        plan=await timetable_repository.current_published_plan(session,org_id,term_id,on_date=on_date)
        return await timetable_repository.list_entries(session,org_id,plan.id) if plan else []

    def _occupancy(self, context, entries) -> dict[tuple[int | date, UUID], set[UUID]]:
        """周模板按星期占用；本批考试另以具体日期占用，不能每周重复。"""
        busy: dict[tuple[int | date, UUID], set[UUID]] = {}
        for entry in entries:
            slot_ids = {row.id for row in self._slot_block(context, entry.start_slot_id, entry.consecutive_periods)}
            offering = context.offerings.get(entry.offering_id)
            if offering is None:
                continue
            keys = [self._class_resource(offering)]
            for teacher_id in [context.lead_of(offering.id), context.assistant_of(offering.id)]:
                if teacher_id:
                    keys.append(self._teacher_resource(teacher_id))
            if entry.room_id:
                keys.append(self._room_resource(entry.room_id))
            for key in keys:
                busy.setdefault((entry.weekday, key), set()).update(slot_ids)
        return busy

    @staticmethod
    def _class_resource(offering: EduCourseOffering) -> UUID:
        # 用「班级」做资源键：分组教学也在这个班上课，整班粒度足够且更保守
        return offering.class_id

    @staticmethod
    def _teacher_resource(teacher_id: UUID) -> UUID:
        return teacher_id

    @staticmethod
    def _room_resource(room_id: UUID) -> UUID:
        return room_id

    @staticmethod
    def _room_pool(context, room_ids: list[UUID] | None) -> list[Any]:
        if room_ids:
            wanted = set(room_ids)
            return [row for row in context.rooms.values() if row.id in wanted and row.is_active]
        return [row for row in context.rooms.values() if row.is_active]

    def _place(self, **kwargs) -> tuple[Any, UUID, UUID | None] | None:
        """兼容只需首个候选的内部调用；自动排考逐个验证全部候选。"""
        return next(self._placements(**kwargs), None)

    def _placements(
        self,
        *,
        offering: EduCourseOffering,
        day: date,
        slots: list[Any],
        rooms: list[Any],
        occupied: dict[tuple[int | date, UUID], set[UUID]],
        context,
        invigilator_id: UUID | None,
    ) -> Iterator[tuple[Any, UUID, UUID | None]]:
        """按节次、允许池内优先考场枚举，供持久场次冲突检查继续搜索。"""
        weekday = day.isoweekday()

        def busy(resource: UUID) -> set[UUID]:
            raw = occupied.get((weekday, resource), set()) | occupied.get((day, resource), set())
            blocks = [self._slot_block(context, key, 1)[0] for key in raw]
            # 只在比较时投影，避免A重叠B、B重叠C误推成A占用C。
            return {row.id for row in slots if any(self._time_overlap(row, other) for other in blocks)}

        class_key = self._class_resource(offering)
        teachers = [t for t in [context.lead_of(offering.id), context.assistant_of(offering.id), invigilator_id] if t]
        class_busy = busy(class_key)
        for slot in slots:
            if slot.id in class_busy:
                continue
            if any(slot.id in busy(self._teacher_resource(t)) for t in teachers):
                continue
            # 班级固定教室只影响池内优先级，不能绕过显式room_ids。
            student_class = context.classes.get(offering.class_id)
            preferred_id = student_class.default_room_id if student_class else None
            preferred = sorted(
                (row for row in rooms if row.is_active),
                key=lambda row: row.id != preferred_id,
            )
            selected_invigilator = invigilator_id or context.lead_of(offering.id) or (teachers[0] if teachers else None)
            for room in preferred:
                if slot.id not in busy(self._room_resource(room.id)):
                    yield slot, room.id, selected_invigilator

    @staticmethod
    def _occupy(
        occupied: dict[tuple[int | date, UUID], set[UUID]],
        offering: EduCourseOffering,
        day: date,
        slot,
        room_id: UUID | None,
        invigilator_id: UUID | None,
        context,
    ) -> None:
        keys = [ExamScheduleService._class_resource(offering)]
        for teacher_id in [context.lead_of(offering.id), context.assistant_of(offering.id), invigilator_id]:
            if teacher_id:
                keys.append(teacher_id)
        if room_id:
            keys.append(room_id)
        for key in keys:
            occupied.setdefault((day, key), set()).add(slot.id)

    @staticmethod
    def _time_overlap(left, right) -> bool:
        return left.start_time < right.end_time and right.start_time < left.end_time

    @staticmethod
    def _slot_block(context, start_slot_id: UUID, periods: int):
        # 同日every仅复用公开内核的连排校验，不认定实际课次/校历。
        day = date(2000, 1, 3)
        slots = tuple(WeeklySlot(
            slot_id=row.id, sort_no=row.sort_no, start_time=row.start_time, end_time=row.end_time,
            is_schedulable=row.is_schedulable, is_teaching=row.is_teaching,
        ) for row in context.slots.values() if row.is_schedulable)
        candidate = expand_weekly_entry(
            term_start=day, term_end=day, date_from=day, date_to=day,
            entry=WeeklyEntry(start_slot_id, day.isoweekday(), "every", start_slot_id, periods), slots=slots,
        )[0]
        return tuple(context.slots[key] for key in candidate.occupied_slot_ids)

    async def _conflict(
        self,
        session,
        *,
        org_id: UUID,
        offering: EduCourseOffering,
        day: date,
        slot_id: UUID,
        room_id: UUID | None,
        invigilator_id: UUID | None,
        exclude_id: UUID | None,
        consecutive_periods: int = 1,
        current_user: AuthenticatedUser | None = None,
        school_timezone: str | None = None,
        formal_calendar_cache: dict | None = None,
    ) -> str | None:
        """与已发布课表 + 既有考试场次的冲突检查；返回可读原因或 ``None``。"""
        weekday = day.isoweekday()
        # 新选择显式传真实身份；未选择时保持周模板默认。
        entries = (await self._published_entries(session, org_id, offering.term_id,on_date=day)
                   if current_user is None else ())
        context = await timetable_repository.load_context(session, org_id, offering.term_id,
            **({'on_date':day} if formal_calendar_cache is not None else {}))
        if context is None:
            raise AppException("开课计划所属学期不存在")
        candidate_slots = self._slot_block(context, slot_id, consecutive_periods)

        def overlaps(start_slot_id: UUID, periods: int) -> bool:
            return any(self._time_overlap(left, right) for left in candidate_slots
                       for right in self._slot_block(context, start_slot_id, periods))

        exam_teachers = {
            teacher for teacher in (
                context.lead_of(offering.id),
                context.assistant_of(offering.id),
                invigilator_id,
            ) if teacher is not None
        }
        if current_user is not None:
            if formal_calendar_cache is not None:
                from .exam_schedule_source_service import check_formal_exam_candidate
                report = await check_formal_exam_candidate(session,current_user=current_user,org_id=org_id,
                    term_id=offering.term_id,exam_date=day,slots=candidate_slots,class_id=offering.class_id,
                    teacher_ids=exam_teachers,room_id=room_id,cache=formal_calendar_cache)
            else:
                from .exam_schedule_source_service import check_approved_exam_candidate
                report = await check_approved_exam_candidate(session, current_user=current_user,
                    org_id=org_id, term_id=offering.term_id, exam_date=day,
                    school_timezone=school_timezone, slots=candidate_slots,
                    class_id=offering.class_id, teacher_ids=exam_teachers, room_id=room_id)
            reasons = {'class_busy': REASON_CLASS_BUSY, 'teacher_busy': REASON_TEACHER_BUSY,
                       'room_busy': REASON_ROOM_BUSY}
            if report.conflicts:
                return reasons[report.conflicts[0]]
        for entry in entries:
            if entry.weekday != weekday:
                continue
            if not overlaps(entry.start_slot_id, entry.consecutive_periods):
                continue
            other = context.offerings.get(entry.offering_id)
            if other is not None and other.class_id == offering.class_id:
                return REASON_CLASS_BUSY
            if exam_teachers & {
                context.lead_of(entry.offering_id),
                context.assistant_of(entry.offering_id),
            }:
                return REASON_TEACHER_BUSY
            if room_id and entry.room_id == room_id:
                return REASON_ROOM_BUSY

        others = await repo.list_sessions(
            session, org_id=org_id, from_date=day, to_date=day, status_codes=["draft", "scheduled", "in_progress"]
        )
        overlapping = [
            row for row in others
            if row.id != exclude_id and row.session_date == day
            and overlaps(row.start_slot_id, row.consecutive_periods)
        ]
        # 当前学期沿用context的任课口径；其它学期/未纳入context的开课显式解析。
        from .repository import offering_teachers

        missing_ids = {row.offering_id for row in overlapping if row.offering_id not in context.offerings}
        teachers = await offering_teachers(session, missing_ids) if missing_ids else {}
        for row in overlapping:
            other = await session.get(EduCourseOffering, row.offering_id)
            if other is not None and other.class_id == offering.class_id:
                return REASON_CLASS_BUSY
            roles = (
                {"lead": context.lead_of(row.offering_id), "assistant": context.assistant_of(row.offering_id)}
                if row.offering_id in context.offerings else teachers.get(row.offering_id, {})
            )
            other_teachers = {
                teacher for teacher in (roles.get("lead"), roles.get("assistant"), row.invigilator_teacher_id)
                if teacher is not None
            }
            if exam_teachers & other_teachers:
                return REASON_TEACHER_BUSY
            if room_id and row.room_id == room_id:
                return REASON_ROOM_BUSY
        return None

    async def _ensure_sheet(self, session, row: EduExamSession, offering: EduCourseOffering, user) -> None:
        """排定后自动生成成绩单（幂等）：已存在只回填反链。"""
        from .grade_service import grade_service

        sheet_id = await grade_service.initialize_exam_sheet(
            session, user=user, org_id=row.org_id, exam_id=row.exam_id,
            offering_id=row.offering_id, invigilator_teacher_id=row.invigilator_teacher_id,
            full_score=row.full_score,
        )
        if sheet_id is not None and row.score_sheet_id != sheet_id:
            row.score_sheet_id = sheet_id
            session.add(row)
            await session.flush()

    # ─────────────── 序列化 ───────────────

    async def _serialize(self, session, rows: list[EduExamSession]) -> list[dict[str, Any]]:
        if not rows:
            return []
        offering_ids = list({row.offering_id for row in rows})
        offerings = {
            item.id: item
            for item in (
                await session.exec(
                    select(EduCourseOffering).where(EduCourseOffering.id.in_(offering_ids))
                )
            ).all()
        }
        context_cache: dict[UUID, Any] = {}
        teacher_names: dict[UUID, str] = {}
        slot_names: dict[UUID, str] = {}
        room_names: dict[UUID, str] = {}
        org_ids = list({row.org_id for row in rows})
        for org_id in org_ids:
            term_ids = {
                offerings[row.offering_id].term_id
                for row in rows
                if str(row.org_id) == str(org_id) and row.offering_id in offerings
            }
            for term_id in term_ids:
                context = await timetable_repository.load_context(session, org_id, term_id)
                if context is None:
                    continue
                context_cache[term_id] = context
                teacher_names.update(context.teacher_names)
                for slot in context.slots.values():
                    slot_names[slot.id] = slot.slot_name
                for room in context.rooms.values():
                    room_names[room.id] = room.room_name
        for context in context_cache.values():
            teacher_names.update(context.teacher_names)

        data = []
        for row in rows:
            offering = offerings.get(row.offering_id)
            context = context_cache.get(offering.term_id) if offering else None
            student_class = context.classes.get(offering.class_id) if context and offering else None
            course = context.courses.get(offering.course_id) if context and offering else None
            lead_id = context.lead_of(offering.id) if context and offering else None
            data.append(
                {
                    "id": str(row.id),
                    "exam_id": str(row.exam_id),
                    "offering_id": str(row.offering_id),
                    "offering_no": offering.offering_no if offering else "",
                    "class_id": str(offering.class_id) if offering else None,
                    "class_name": student_class.class_name if student_class else "",
                    "course_name": course.course_name if course else "",
                    "lead_teacher_id": str(lead_id) if lead_id else None,
                    "lead_teacher_name": teacher_names.get(lead_id, "") if lead_id else "",
                    "session_date": row.session_date.isoformat(),
                    "weekday": row.session_date.isoweekday(),
                    "start_slot_id": str(row.start_slot_id),
                    "start_slot_name": slot_names.get(row.start_slot_id, ""),
                    "consecutive_periods": row.consecutive_periods,
                    "room_id": str(row.room_id) if row.room_id else None,
                    "room_name": room_names.get(row.room_id, "") if row.room_id else "",
                    "invigilator_teacher_id": str(row.invigilator_teacher_id) if row.invigilator_teacher_id else None,
                    "invigilator_teacher_name": teacher_names.get(row.invigilator_teacher_id, "")
                    if row.invigilator_teacher_id
                    else "",
                    "full_score": _num(row.full_score),
                    "score_sheet_id": str(row.score_sheet_id) if row.score_sheet_id else None,
                    "status_code": row.status_code,
                    "status_label": STATUS_LABELS.get(row.status_code, row.status_code),
                    "remark": row.remark,
                    "created_at": row.created_at.isoformat() if row.created_at else None,
                    "updated_at": row.updated_at.isoformat() if row.updated_at else None,
                }
            )
        return data


exam_schedule_service = ExamScheduleService()


__all__ = ["ALLOWED_TRANSITIONS", "ExamScheduleService", "PERM_MANAGE", "PERM_VIEW", "STATUS_LABELS", "exam_schedule_service"]
