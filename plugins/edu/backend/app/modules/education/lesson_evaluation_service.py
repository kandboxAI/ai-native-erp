"""听评课：评分模板、任务安排与下达、独立评分、审核退回、作废、截止提醒。"""

from __future__ import annotations

import logging
from datetime import date, datetime, time, timedelta
from decimal import ROUND_HALF_UP, Decimal
from typing import Any
from uuid import UUID, uuid4

from app.auth.schemas import AuthenticatedUser
from app.auth.scope_filters import ensure_org_access, resolve_write_org_id, scoped_conditions
from app.core.exceptions import AppException
from app.framework.datetime_local import LOCAL_TIMEZONE, format_display_datetime, format_picker_datetime, local_now, parse_datetime_input
from app.framework.db.session import get_session_context

from .evaluation_support import _fmt, has_permission, notify, parse_uuid
from .notification_content import lesson_description, notice_time
from .lesson_evaluation_models import (
    EduLessonEvaluationAssignment,
    EduLessonEvaluationScore,
    EduLessonEvaluationTask,
    EduLessonEvaluationTemplate,
)
from .lesson_evaluation_repository import ACTIVE_ASSIGNMENT_STATUSES, lesson_evaluation_repository as repo
from .lesson_evaluation_schemas import (
    LessonEvaluationReview,
    LessonEvaluationScoreWrite,
    LessonEvaluationTaskCreate,
    LessonEvaluationTaskListQuery,
    LessonEvaluationTemplateListQuery,
    LessonEvaluationTemplateWrite,
    LessonEvaluationVoid,
)

logger = logging.getLogger(__name__)
_schemas_without_lesson_eval: set[str] = set()

PERM_VIEW = "education:lesson-evaluation:view"
PERM_MANAGE = "education:lesson-evaluation:manage"
PERM_SCORE = "education:lesson-evaluation:score"
PERM_APPROVE = "education:lesson-evaluation:approve"
PERM_TEMPLATE = "education:lesson-evaluation:template"

STATUS_LABELS = {
    "draft": "草稿",
    "pending_evaluation": "待评课",
    "evaluating": "评课中",
    "pending_review": "待审核",
    "approved": "已通过",
    "returned": "已退回",
    "voided": "已作废",
}
LEVEL_LABELS = {"excellent": "优秀", "good": "良好", "pass": "及格", "fail": "不及格"}
DEFAULT_TEMPLATE_NAME = "课堂教学听评课表（100分）"
DEFAULT_DIMENSIONS: list[dict[str, Any]] = [
    {"key": "objective", "label": "教学目标", "weight": 15, "items": [{"key": "objective", "label": "教学目标", "max_score": 15, "description": "目标明确、具体，符合课程标准和学情"}]},
    {"key": "content", "label": "教学内容", "weight": 20, "items": [{"key": "content", "label": "教学内容", "max_score": 20, "description": "内容准确、重点突出、容量适当"}]},
    {"key": "method", "label": "教学方法", "weight": 20, "items": [{"key": "method", "label": "教学方法", "max_score": 20, "description": "方法恰当，注重启发与互动"}]},
    {"key": "organization", "label": "课堂组织", "weight": 20, "items": [{"key": "organization", "label": "课堂组织", "max_score": 20, "description": "环节紧凑，秩序良好，时间分配合理"}]},
    {"key": "effect", "label": "教学效果", "weight": 20, "items": [{"key": "effect", "label": "教学效果", "max_score": 20, "description": "学生参与充分，目标达成度高"}]},
    {"key": "quality", "label": "教师素养", "weight": 5, "items": [{"key": "quality", "label": "教师素养", "max_score": 5, "description": "教态自然，语言规范，专业素养良好"}]},
]
REDIRECT = "/education/lesson-evaluations?taskId={task_id}"


def _q(value: Decimal) -> Decimal:
    return value.quantize(Decimal("0.1"), rounding=ROUND_HALF_UP)


def _dimensions(snapshot: Any) -> list[dict[str, Any]]:
    if isinstance(snapshot, dict):
        return list(snapshot.get("dimension_config") or [])
    return list(snapshot or [])


class LessonEvaluationService:
    # ───────── 纯计算 ─────────
    @staticmethod
    def _score_result(
        dimension_config: list[dict[str, Any]], scores: dict[str, Decimal], *, require_all: bool
    ) -> tuple[dict[str, tuple[Decimal, str]], list[dict[str, Any]], Decimal, str]:
        """返回（评分项 → (得分, 名称)、维度汇总、总分、等级 score_level_code）。"""
        normalized: dict[str, tuple[Decimal, str]] = {}
        dimension_scores: list[dict[str, Any]] = []
        expected: set[str] = set()
        total = Decimal("0")
        for dimension in dimension_config:
            dimension_total = Decimal("0")
            for item in dimension.get("items") or []:
                key = str(item.get("key") or "")
                label = str(item.get("label") or key)
                expected.add(key)
                if key not in scores:
                    if require_all:
                        raise AppException(f"请完成评分项：{label}")
                    continue
                value = Decimal(str(scores[key]))
                maximum = Decimal(str(item.get("max_score") or item.get("maxScore") or 0))
                if value < 0 or value > maximum:
                    raise AppException(f"{label}得分必须在0至{_fmt(maximum)}之间")
                value = _q(value)
                normalized[key] = (value, label)
                dimension_total += value
            total += dimension_total
            dimension_scores.append(
                {
                    "key": dimension.get("key"),
                    "label": dimension.get("label"),
                    "score": float(_q(dimension_total)),
                    "max_score": float(Decimal(str(dimension.get("weight") or 0))),
                }
            )
        unknown = set(scores) - expected
        if unknown:
            raise AppException(f"包含无效评分项：{next(iter(unknown))}")
        total = _q(total)
        level = "excellent" if total >= 90 else "good" if total >= 80 else "pass" if total >= 60 else "fail"
        return normalized, dimension_scores, total, level

    @staticmethod
    def _task_status(assignments: list[EduLessonEvaluationAssignment]) -> str:
        statuses = [row.status_code for row in assignments]
        if statuses and all(status == "voided" for status in statuses):
            return "voided"
        active = [status for status in statuses if status != "voided"]
        if active and all(status == "approved" for status in active):
            return "approved"
        if "returned" in active:
            return "returned"
        if active and all(status in {"pending_review", "approved"} for status in active):
            return "pending_review"
        if any(status in {"evaluating", "pending_review", "approved"} for status in active):
            return "evaluating"
        return "pending_evaluation"

    # ───────── 课表上下文 ─────────
    async def _published_scope(self, session, user, day):
        from .timetable_repository import timetable_repository
        from .timetable_service import resolve_school_org
        permission=PERM_MANAGE if PERM_MANAGE in user.permissions else PERM_VIEW
        org_id=await resolve_school_org(user,permission)
        term = await timetable_repository.term_on_date(session,org_id,day)
        if term is None:
            raise AppException("尚未设置当前学期")
        plan = await timetable_repository.current_published_plan(session,org_id,term.id,on_date=day)
        if plan is None:
            raise AppException("当前学期尚未发布课表")
        return term, plan, await repo.plan_entries(session, plan.id)

    async def _dated_entries(self,session,user,term,day):
        from .timetable_repository import timetable_repository
        from .schedule_action_calendar_service import read_action_day,teaching_lessons
        context=await timetable_repository.load_context(session,term.org_id,term.id,day)
        permission=PERM_MANAGE if PERM_MANAGE in user.permissions else PERM_VIEW
        actual=await read_action_day(session,user=user,org_id=term.org_id,day=day,permission=permission,context=context)
        result=[]
        for lesson in teaching_lessons(actual):
            slot=context.slots.get(UUID(lesson['start_slot_id']))
            result.append(dict(id=lesson['id'],weekday=day.isoweekday(),occurrence_date=str(day),
                slot_id=lesson['start_slot_id'],slot_name=slot.slot_name if slot else '',
                start_time=lesson.get('start_time'),starts_at=lesson.get('starts_at'),
                consecutive_periods=lesson['consecutive_periods'],class_id=lesson['class_id'],
                class_name=lesson.get('class_name',''),course_id=lesson.get('course_id'),
                course_name=lesson.get('course_name',''),room_name=lesson.get('room_name',''),
                teachers=[dict(teacher_id=lesson[role+'_teacher_id'],teacher_name=lesson.get(role+'_teacher_name'),teacher_role_code=role)
                    for role in ('lead','assistant') if lesson.get(role+'_teacher_id')]))
        from app.auth.scope_filters import resolve_effective_data_scope
        if resolve_effective_data_scope(user,permission) not in {'all','organization'}:
            teacher=await timetable_repository.teacher_by_party(session,user.party_id,term.org_id)
            result=[r for r in result if teacher and any(t['teacher_id']==str(teacher.id) for t in r['teachers'])]
        return result,actual.get('calendar_note')

    async def _entry_dicts(self, session, rows) -> list[dict[str, Any]]:
        offering_teachers = await repo.offering_teacher_ids(session, [row[1].id for row in rows])
        teachers = await repo.teachers(session, [tid for items in offering_teachers.values() for tid, _ in items])
        result = []
        for entry, offering, class_row, course, room, slot, _plan in rows:
            items = offering_teachers.get(offering.id, [])
            result.append(
                {
                    "id": str(entry.id),
                    "weekday": entry.weekday,
                    "slot_id": str(entry.start_slot_id),
                    "slot_name": slot.slot_name if slot else "未知节次",
                    "start_time": slot.start_time.strftime("%H:%M") if slot and slot.start_time else None,
                    "consecutive_periods": entry.consecutive_periods,
                    "class_id": str(class_row.id),
                    "class_name": class_row.class_name,
                    "course_id": str(course.id),
                    "course_name": course.course_name,
                    "room_name": room.room_name if room else None,
                    "teachers": [
                        {"teacher_id": str(tid), "teacher_name": teachers.get(tid, {}).get("name"), "teacher_role_code": role}
                        for tid, role in items
                    ],
                }
            )
        return result

    @staticmethod
    def _template_dict(row: EduLessonEvaluationTemplate) -> dict[str, Any]:
        return {
            "id": str(row.id),
            "org_id": str(row.org_id),
            "template_name": row.template_name,
            "description": row.description,
            "dimension_config": row.dimension_config,
            "is_active": row.is_active,
            "created_at": format_display_datetime(row.created_at),
            "updated_at": format_display_datetime(row.updated_at),
        }

    async def options(self, user: AuthenticatedUser, on_date: date | None = None) -> dict[str, Any]:
        on_date=on_date or local_now().date()
        async with get_session_context() as session:
            term, plan, rows = await self._published_scope(session,user,on_date)
            templates = await repo.list_templates(
                session, LessonEvaluationTemplateListQuery(is_active=True), scoped_conditions(EduLessonEvaluationTemplate, user, PERM_VIEW)
            )
            evaluators = await repo.eligible_evaluators(session, PERM_SCORE)
            types = await repo.dict_labels(session, "edu_evaluation_type", active_only=True)
            entries,note = await self._dated_entries(session,user,term,on_date)
        return {
            "term": {"id": str(term.id), "term_name": term.term_name, "start_date": term.start_date.isoformat(), "end_date": term.end_date.isoformat()},
            "plan": {"id": str(plan.id), "plan_name": plan.plan_name},
            "entries": entries,
            "on_date":str(on_date),"calendar_note":note,
            "templates": [self._template_dict(row) for row in templates],
            "evaluation_types": [{"value": code, "label": name} for code, name in types],
            "evaluators": [
                {
                    "user_id": str(sys_user.id),
                    "name": full_name or sys_user.display_name,
                    "teacher_id": str(teacher.id) if teacher else None,
                    "teacher_no": teacher.teacher_no if teacher else None,
                    "is_teacher": teacher is not None,
                }
                for sys_user, full_name, teacher in evaluators
            ],
        }

    # ───────── 模板 ─────────
    async def list_templates(self, params: LessonEvaluationTemplateListQuery, user: AuthenticatedUser) -> list[dict[str, Any]]:
        async with get_session_context() as session:
            rows = await repo.list_templates(session, params, scoped_conditions(EduLessonEvaluationTemplate, user, PERM_TEMPLATE))
        return [self._template_dict(row) for row in rows]

    async def create_template(self, payload: LessonEvaluationTemplateWrite, user: AuthenticatedUser) -> dict[str, Any]:
        org_id = resolve_write_org_id(user, None, PERM_TEMPLATE)
        async with get_session_context() as session:
            if await repo.template_by_name(session, org_id, payload.template_name):
                raise AppException("同一组织的评分模板名称不能重复", status_code=409)
            row = await repo.add(
                session,
                EduLessonEvaluationTemplate(
                    org_id=org_id,
                    template_name=payload.template_name,
                    description=payload.description,
                    dimension_config=payload.dimension_json(),
                    is_active=payload.is_active,
                    created_by=user.user_id,
                    updated_by=user.user_id,
                ),
            )
            await session.commit()
            return self._template_dict(row)

    async def _template_for_write(self, session, template_id: str, user: AuthenticatedUser) -> EduLessonEvaluationTemplate:
        row = await repo.template(session, parse_uuid(template_id, "模板ID"), for_update=True)
        if row is None:
            raise AppException("评分模板不存在", status_code=404)
        ensure_org_access(user, row.org_id, PERM_TEMPLATE)
        return row

    async def update_template(self, template_id: str, payload: LessonEvaluationTemplateWrite, user: AuthenticatedUser) -> dict[str, Any]:
        async with get_session_context() as session:
            row = await self._template_for_write(session, template_id, user)
            duplicate = await repo.template_by_name(session, row.org_id, payload.template_name)
            if duplicate and duplicate.id != row.id:
                raise AppException("同一组织的评分模板名称不能重复", status_code=409)
            row = await repo.update(
                session,
                row,
                {
                    "template_name": payload.template_name,
                    "description": payload.description,
                    "dimension_config": payload.dimension_json(),
                    "is_active": payload.is_active,
                    "updated_by": user.user_id,
                },
            )
            await session.commit()
            return self._template_dict(row)

    async def copy_template(self, template_id: str, user: AuthenticatedUser) -> dict[str, Any]:
        async with get_session_context() as session:
            source = await self._template_for_write(session, template_id, user)
            names = await repo.template_names(session, source.org_id)
            base = f"{source.template_name}（副本）"
            name, index = base, 2
            while name in names:
                name = f"{base}{index}"
                index += 1
            row = await repo.add(
                session,
                EduLessonEvaluationTemplate(
                    org_id=source.org_id,
                    template_name=name,
                    description=source.description,
                    dimension_config=source.dimension_config,
                    is_active=False,
                    created_by=user.user_id,
                    updated_by=user.user_id,
                ),
            )
            await session.commit()
            return self._template_dict(row)

    async def delete_template(self, template_id: str, user: AuthenticatedUser) -> dict[str, bool]:
        async with get_session_context() as session:
            row = await self._template_for_write(session, template_id, user)
            if await repo.template_is_used(session, row.id):
                raise AppException("评分模板已有听评课任务引用，请停用而不是删除")
            await repo.update(session, row, {"deleted_at": local_now(), "deleted_by": user.user_id})
            await session.commit()
        return {"deleted": True}

    # ───────── 任务 ─────────
    async def _validate_task_input(self, session, payload: LessonEvaluationTaskCreate, user):
        now = local_now()
        deadline_at = parse_datetime_input(payload.deadline_at)
        if deadline_at is None or deadline_at <= now:
            raise AppException("提交截止时间必须晚于当前时间")
        types = dict(await repo.dict_labels(session, "edu_evaluation_type"))
        if types and payload.evaluation_type_code not in types:
            raise AppException("听评课类型无效")
        term, plan, rows = await self._published_scope(session,user,payload.scheduled_date)
        from .timetable_repository import timetable_repository
        await timetable_repository.lock_terms_for_dates(session,term.org_id,payload.scheduled_date,payload.scheduled_date)
        row = next((item for item in rows if item[0].id == payload.schedule_entry_id), None)
        if row is None:
            raise AppException("请选择当前已发布课表中的课程")
        entry, offering, _class, _course, _room, slot, _plan = row
        if payload.scheduled_date < now.date():
            raise AppException("不支持安排过去日期的听评课")
        if not term.start_date <= payload.scheduled_date <= term.end_date:
            raise AppException("听课日期必须在当前学期范围内")
        dated,_=await self._dated_entries(session,user,term,payload.scheduled_date)
        matches=[r for r in dated if r['id']==str(entry.id)]
        if len(matches)>1:raise AppException('该课程在当天存在多个实际课次，请先核对具体时段，不能按单一课次安排听评课',409)
        actual=matches[0] if matches else None
        if actual is None:raise AppException('所选日期已停课或没有该课次，请重新选择实际课程',409)
        if str(payload.teacher_id) not in {t['teacher_id'] for t in actual['teachers']}:
            raise AppException('所选教师不是该日期实际授课教师，请刷新课次',409)
        teacher = (await repo.teachers(session, [payload.teacher_id])).get(payload.teacher_id)
        if teacher is None or not teacher["teacher"].is_active:
            raise AppException("授课教师不存在或已离职")
        class_start = (datetime.fromisoformat(actual['starts_at']) if actual.get('starts_at') else
                       datetime.combine(payload.scheduled_date,time.fromisoformat(actual['start_time']),tzinfo=LOCAL_TIMEZONE))
        if deadline_at <= class_start:
            raise AppException("提交截止时间必须晚于听课开始时间")
        template = await repo.template(session, payload.template_id)
        if template is None or not template.is_active:
            raise AppException("请选择已启用的评分模板")
        eligible = {sys_user.id: (sys_user, teacher_row) for sys_user, _, teacher_row in await repo.eligible_evaluators(session, PERM_SCORE)}
        for user_id in payload.evaluator_user_ids:
            pair = eligible.get(user_id)
            if pair is None:
                raise AppException("评课人不存在、已停用或缺少评课权限")
            if payload.evaluation_type_code == "peer":
                if pair[1] is None:
                    raise AppException("教师互评的评课人必须是在职教师")
                if pair[1].id == payload.teacher_id:
                    raise AppException("教师不能评价自己")
        return template, deadline_at, offering.org_id

    async def _audit(self, session, task: EduLessonEvaluationTask, user: AuthenticatedUser, action_code: str, content: str, target_id: UUID | None = None) -> None:
        await repo.add_audit(
            session, org_id=task.org_id, actor_user_id=user.user_id, action_code=action_code, content=content, target_id=target_id or task.id
        )

    async def _write_task(self, session, org_id: UUID, payload: LessonEvaluationTaskCreate, user: AuthenticatedUser, existing=None):
        template, deadline_at, course_org_id = await self._validate_task_input(session, payload,user)
        ensure_org_access(user, course_org_id, PERM_MANAGE)
        if payload.org_id is not None and payload.org_id != course_org_id:
            raise AppException("任务所属组织须与授课课程一致")
        if existing is not None and existing.org_id != course_org_id:
            raise AppException("任务与授课课程的组织不一致，请先核对数据归属")
        org_id = course_org_id
        now = local_now()
        status = "draft" if payload.save_as_draft else "pending_evaluation"
        data = {
            "evaluation_type_code": payload.evaluation_type_code,
            "schedule_entry_id": payload.schedule_entry_id,
            "scheduled_date": payload.scheduled_date,
            "teacher_id": payload.teacher_id,
            "template_id": template.id,
            "template_snapshot": {"template_name": template.template_name, "dimension_config": template.dimension_config},
            "deadline_at": deadline_at,
            "remark": payload.remark,
            "status_code": status,
            "published_at": None if status == "draft" else now,
            "updated_by": user.user_id,
        }
        if existing is None:
            task = await repo.add(
                session,
                EduLessonEvaluationTask(org_id=org_id, task_no=f"TP-{now:%Y%m%d}-{uuid4().hex[:8].upper()}", created_by=user.user_id, **data),
            )
            await self._audit(session, task, user, "create", f"创建任务（{STATUS_LABELS[status]}）")
        else:
            task = await repo.update(session, existing, data)
            await repo.delete_assignments(session, task.id)
            await self._audit(session, task, user, "update", f"修改草稿（{STATUS_LABELS[status]}）")
        assignments = []
        for evaluator_user_id in payload.evaluator_user_ids:
            assignments.append(
                await repo.add(
                    session,
                    EduLessonEvaluationAssignment(
                        org_id=task.org_id,
                        task_id=task.id,
                        evaluator_user_id=evaluator_user_id,
                        status_code="pending_evaluation",
                        created_by=user.user_id,
                        updated_by=user.user_id,
                    ),
                )
            )
        if status != "draft":
            await self._notify_assigned(session, task, assignments)
        return task

    async def create_task(self, payload: LessonEvaluationTaskCreate, user: AuthenticatedUser) -> dict[str, Any]:
        org_id = resolve_write_org_id(user, payload.org_id, PERM_MANAGE)
        async with get_session_context() as session:
            task = await self._write_task(session, org_id, payload, user)
            await session.commit()
            return await self._serialize_task(session, task, user, detail=True)

    async def _manageable_task(self, session, task_id: str, user: AuthenticatedUser) -> EduLessonEvaluationTask:
        task = await repo.task(session, parse_uuid(task_id, "任务ID"), for_update=True)
        if task is None:
            raise AppException("听评课任务不存在", status_code=404)
        ensure_org_access(user, task.org_id, PERM_MANAGE)
        return task

    async def update_task(self, task_id: str, payload: LessonEvaluationTaskCreate, user: AuthenticatedUser) -> dict[str, Any]:
        async with get_session_context() as session:
            task = await self._manageable_task(session, task_id, user)
            if task.status_code != "draft":
                raise AppException("只有草稿任务可以修改")
            task = await self._write_task(session, task.org_id, payload, user, existing=task)
            await session.commit()
            return await self._serialize_task(session, task, user, detail=True)

    async def publish_task(self, task_id: str, user: AuthenticatedUser) -> dict[str, Any]:
        async with get_session_context() as session:
            task = await self._manageable_task(session, task_id, user)
            if task.status_code != "draft":
                raise AppException("只有草稿任务可以下达")
            if task.deadline_at is not None and task.deadline_at <= local_now():
                raise AppException("截止时间已过，请先修改任务")
            assignments=await repo.assignments(session,[task.id])
            await self._validate_task_input(session,LessonEvaluationTaskCreate(
                evaluation_type_code=task.evaluation_type_code,schedule_entry_id=task.schedule_entry_id,
                scheduled_date=task.scheduled_date,teacher_id=task.teacher_id,template_id=task.template_id,
                evaluator_user_ids=[a.evaluator_user_id for a in assignments],deadline_at=task.deadline_at,
                remark=task.remark,save_as_draft=False),user)
            task = await repo.update(session, task, {"status_code": "pending_evaluation", "published_at": local_now(), "updated_by": user.user_id})
            await self._audit(session, task, user, "submit", "下达任务（草稿 → 待评课）")
            await self._notify_assigned(session, task, await repo.assignments(session, [task.id]))
            await session.commit()
            return await self._serialize_task(session, task, user, detail=True)

    async def delete_task(self, task_id: str, user: AuthenticatedUser) -> dict[str, bool]:
        async with get_session_context() as session:
            task = await self._manageable_task(session, task_id, user)
            if task.status_code != "draft":
                raise AppException("只有草稿任务可以删除")
            await self._audit(session, task, user, "delete", f"删除草稿任务{task.task_no}")
            await repo.delete_task(session, task)
            await session.commit()
        return {"deleted": True}

    async def void_task(self, task_id: str, payload: LessonEvaluationVoid, user: AuthenticatedUser) -> dict[str, Any]:
        async with get_session_context() as session:
            task = await self._manageable_task(session, task_id, user)
            if task.status_code in {"approved", "voided", "draft"}:
                raise AppException("当前任务状态不能作废")
            old_status = task.status_code
            for assignment in await repo.assignments(session, [task.id]):
                await repo.update(session, assignment, {"status_code": "voided", "updated_by": user.user_id})
            task = await repo.update(session, task, {"status_code": "voided", "updated_by": user.user_id})
            await self._audit(session, task, user, "update", f"作废任务（{STATUS_LABELS[old_status]} → 已作废）：{payload.reason}")
            await session.commit()
            return await self._serialize_task(session, task, user, detail=True)

    async def list_tasks(self, params: LessonEvaluationTaskListQuery, user: AuthenticatedUser) -> dict[str, Any]:
        async with get_session_context() as session:
            rows, total = await repo.list_tasks(session, params, scoped_conditions(EduLessonEvaluationTask, user, PERM_VIEW), user)
            data = [await self._serialize_task(session, row, user, detail=False) for row in rows]
        return {"list": data, "total": total, "page": params.page, "page_size": params.page_size}

    async def detail(self, task_id: str, user: AuthenticatedUser) -> dict[str, Any]:
        async with get_session_context() as session:
            task = await repo.task(session, parse_uuid(task_id, "任务ID"), scoped_conditions(EduLessonEvaluationTask, user, PERM_VIEW))
            if task is None:
                raise AppException("听评课任务不存在或无权查看", status_code=404)
            return await self._serialize_task(session, task, user, detail=True)

    # ───────── 评分与审核 ─────────
    async def save_score(self, assignment_id: str, payload: LessonEvaluationScoreWrite, user: AuthenticatedUser) -> dict[str, Any]:
        return await self._write_score(assignment_id, payload, user, submit=False)

    async def submit_score(self, assignment_id: str, payload: LessonEvaluationScoreWrite, user: AuthenticatedUser) -> dict[str, Any]:
        return await self._write_score(assignment_id, payload, user, submit=True)

    async def _write_score(self, assignment_id: str, payload: LessonEvaluationScoreWrite, user: AuthenticatedUser, *, submit: bool) -> dict[str, Any]:
        if PERM_SCORE not in user.permissions:
            raise AppException("没有填写听评课的权限", 403)
        async with get_session_context() as session:
            assignment = await repo.assignment(session, parse_uuid(assignment_id, "评课记录ID"), for_update=True)
            if assignment is None:
                raise AppException("评课记录不存在", status_code=404)
            if assignment.evaluator_user_id != user.user_id:
                raise AppException("只能填写分配给自己的评课任务", status_code=403)
            if assignment.status_code not in ACTIVE_ASSIGNMENT_STATUSES:
                raise AppException("当前评课记录不能修改")
            task = await repo.task(session, assignment.task_id, for_update=True)
            if task is None or task.status_code in {"draft", "voided"}:
                raise AppException("听评课任务尚未下达或已作废")
            normalized, _, total, level = self._score_result(_dimensions(task.template_snapshot), payload.scores, require_all=submit)
            if submit and (not payload.highlights or not payload.issues or not payload.suggestions):
                raise AppException("课堂亮点、存在问题和改进建议均为必填")
            old_status = assignment.status_code
            new_status = "pending_review" if submit else "evaluating"
            await repo.replace_scores(
                session,
                assignment,
                [
                    EduLessonEvaluationScore(
                        org_id=assignment.org_id,
                        assignment_id=assignment.id,
                        dimension_key=key,
                        dimension_name_snapshot=label,
                        score_value=value,
                        created_by=user.user_id,
                        updated_by=user.user_id,
                    )
                    for key, (value, label) in normalized.items()
                ],
            )
            assignment = await repo.update(
                session,
                assignment,
                {
                    "status_code": new_status,
                    "total_score": total,
                    "score_level_code": level,
                    "highlights": payload.highlights,
                    "issues": payload.issues,
                    "suggestions": payload.suggestions,
                    "submitted_at": local_now() if submit else assignment.submitted_at,
                    "reviewed_by": None if submit else assignment.reviewed_by,
                    "updated_by": user.user_id,
                },
            )
            task = await repo.update(session, task, {"status_code": self._task_status(await repo.assignments(session, [task.id])), "updated_by": user.user_id})
            action = "submit" if submit else "update"
            await self._audit(
                session, task, user, action, f"{'提交评课' if submit else '保存评分'}（{STATUS_LABELS[old_status]} → {STATUS_LABELS[new_status]}）", assignment.id
            )
            if submit:
                await self._notify_submitted(session, task, assignment)
            await session.commit()
            return await self._serialize_task(session, task, user, detail=True)

    async def review(self, assignment_id: str, payload: LessonEvaluationReview, user: AuthenticatedUser) -> dict[str, Any]:
        if PERM_APPROVE not in user.permissions:
            raise AppException("没有审核听评课的权限", 403)
        if not payload.approved and not payload.note:
            raise AppException("退回时必须填写原因")
        async with get_session_context() as session:
            assignment = await repo.assignment(session, parse_uuid(assignment_id, "评课记录ID"), for_update=True)
            if assignment is None:
                raise AppException("评课记录不存在", status_code=404)
            ensure_org_access(user, assignment.org_id, PERM_APPROVE)
            if assignment.status_code != "pending_review":
                raise AppException("只有待审核记录可以处理")
            task = await repo.task(session, assignment.task_id, for_update=True)
            if task is None or task.status_code == "voided":
                raise AppException("听评课任务不存在或已作废")
            new_status = "approved" if payload.approved else "returned"
            assignment = await repo.update(session, assignment, {"status_code": new_status, "reviewed_by": user.user_id, "updated_by": user.user_id})
            task = await repo.update(session, task, {"status_code": self._task_status(await repo.assignments(session, [task.id])), "updated_by": user.user_id})
            label = "审核通过" if payload.approved else "审核退回"
            await self._audit(session, task, user, "approve", f"{label}{('：' + payload.note) if payload.note else ''}", assignment.id)
            recipients: dict[str, list[UUID]] = {"evaluator": [assignment.evaluator_user_id]}
            if payload.approved:
                teacher = (await repo.teachers(session, [task.teacher_id])).get(task.teacher_id)
                recipients["teacher"] = [teacher["user_id"]] if teacher and teacher.get("user_id") else []
            context = await self._task_context(session, task)
            names = await repo.user_names(session, [user.user_id, assignment.evaluator_user_id])
            reviewer = names.get(user.user_id) or "审核人"
            evaluator = names.get(assignment.evaluator_user_id) or "评课人"
            lesson = self._notice_lesson(task, context)
            result_text = ("审核通过。" if payload.approved else "退回，请修改后重新提交。")
            if payload.note:
                result_text += f"审核意见：{payload.note}。"
            await notify(
                session,
                scene_code="education.lesson_evaluation.result",
                business_type="education_lesson_evaluation",
                business_id=task.id,
                event_key=f"education.lesson_evaluation.result:{assignment.id}:{uuid4().hex}",
                org_id=task.org_id,
                payload={
                    "title": "听评课审核通过" if payload.approved else "听评课记录已退回",
                    "content": f"{reviewer}于{notice_time(local_now())}将{evaluator}提交的听评课记录{result_text}对应课堂：{lesson}。",
                    "redirect_url": REDIRECT.format(task_id=task.id),
                },
                recipients=recipients,
            )
            await session.commit()
            return await self._serialize_task(session, task, user, detail=True)

    # ───────── 输出 ─────────
    async def _task_context(self, session, task: EduLessonEvaluationTask) -> dict[str, Any]:
        row = (await repo.entry_context(session, [task.schedule_entry_id])).get(task.schedule_entry_id)
        teacher = (await repo.teachers(session, [task.teacher_id])).get(task.teacher_id)
        entry, _offering, class_row, course, room, slot, plan = row if row else (None,) * 7
        term = (await repo.terms(session, [plan.term_id])).get(plan.term_id) if plan else None
        return {
            "term_name": term.term_name if term else None,
            "plan_name": plan.plan_name if plan else None,
            "class_id": str(class_row.id) if class_row else None,
            "class_name": class_row.class_name if class_row else "未知班级",
            "course_id": str(course.id) if course else None,
            "course_name": course.course_name if course else "未知课程",
            "room_name": room.room_name if room else None,
            "slot_name": slot.slot_name if slot else "未知节次",
            "consecutive_periods": entry.consecutive_periods if entry else 1,
            "start_time": slot.start_time.strftime("%H:%M") if slot and slot.start_time else None,
            "weekday": entry.weekday if entry else None,
            "teacher_id": str(task.teacher_id),
            "teacher_name": teacher["name"] if teacher else "未知教师",
            "teacher_no": teacher["teacher"].teacher_no if teacher else None,
            "teacher_user_id": str(teacher["user_id"]) if teacher and teacher.get("user_id") else None,
        }

    @staticmethod
    def _is_overdue(task: EduLessonEvaluationTask, row: EduLessonEvaluationAssignment, now: datetime) -> bool:
        if task.deadline_at is None:
            return False
        return (task.deadline_at < now and row.status_code in ACTIVE_ASSIGNMENT_STATUSES) or bool(row.submitted_at and row.submitted_at > task.deadline_at)

    async def _serialize_task(self, session, task: EduLessonEvaluationTask, user: AuthenticatedUser, *, detail: bool) -> dict[str, Any]:
        assignments = await repo.assignments(session, [task.id])
        context = await self._task_context(session, task)
        can_see_all = has_permission(user, PERM_MANAGE) or has_permission(user, PERM_APPROVE)
        is_teacher = context.get("teacher_user_id") == str(user.user_id)
        visible = assignments
        if not can_see_all:
            visible = [row for row in assignments if row.status_code == "approved"] if is_teacher else [row for row in assignments if row.evaluator_user_id == user.user_id]
        now = local_now()
        dimension_config = _dimensions(task.template_snapshot)
        scores = await repo.scores(session, [row.id for row in visible])
        names = await repo.user_names(session, [row.evaluator_user_id for row in assignments] + [row.reviewed_by for row in assignments if row.reviewed_by])
        audits = await repo.audits(session, [task.id, *[row.id for row in assignments]])
        review_notes: dict[str, str] = {}
        for item in audits:
            if item["action_code"] == "approve" and item["content"] and "：" in item["content"]:
                review_notes[item["target_id"]] = item["content"].split("：", 1)[1]
        types = dict(await repo.dict_labels(session, "edu_evaluation_type"))
        assignment_items = []
        for row in visible:
            item_scores = {score.dimension_key: score.score_value for score in scores.get(row.id, [])}
            _, dimension_scores, _, _ = self._score_result(dimension_config, item_scores, require_all=False) if item_scores else (None, [], None, None)
            assignment_items.append(
                {
                    "id": str(row.id),
                    "evaluator_user_id": str(row.evaluator_user_id),
                    "evaluator_name": names.get(row.evaluator_user_id, "未知评课人"),
                    "status_code": row.status_code,
                    "status_label": STATUS_LABELS.get(row.status_code, row.status_code),
                    "can_score": PERM_SCORE in user.permissions and row.evaluator_user_id == user.user_id and row.status_code in ACTIVE_ASSIGNMENT_STATUSES,
                    "is_overdue": self._is_overdue(task, row, now),
                    "scores": {key: float(value) for key, value in item_scores.items()},
                    "dimension_scores": dimension_scores,
                    "total_score": float(row.total_score) if row.total_score is not None else None,
                    "score_level_code": row.score_level_code,
                    "score_level_label": LEVEL_LABELS.get(row.score_level_code, row.score_level_code) if row.score_level_code else None,
                    "highlights": row.highlights,
                    "issues": row.issues,
                    "suggestions": row.suggestions,
                    "submitted_at": format_display_datetime(row.submitted_at),
                    "reviewed_by": str(row.reviewed_by) if row.reviewed_by else None,
                    "reviewer_name": names.get(row.reviewed_by) if row.reviewed_by else None,
                    "review_note": review_notes.get(str(row.id)) if row.status_code in {"approved", "returned"} else None,
                }
            )
        snapshot = task.template_snapshot if isinstance(task.template_snapshot, dict) else {}
        result: dict[str, Any] = {
            "id": str(task.id),
            "task_no": task.task_no,
            "org_id": str(task.org_id),
            "evaluation_type_code": task.evaluation_type_code,
            "evaluation_type_label": types.get(task.evaluation_type_code, task.evaluation_type_code),
            "schedule_entry_id": str(task.schedule_entry_id),
            "status_code": task.status_code,
            "status_label": STATUS_LABELS.get(task.status_code, task.status_code),
            "scheduled_date": task.scheduled_date.isoformat(),
            "deadline_at": format_display_datetime(task.deadline_at),
            "deadline_at_value": format_picker_datetime(task.deadline_at),
            "is_overdue": any(self._is_overdue(task, row, now) for row in assignments),
            "remark": task.remark,
            "template_id": str(task.template_id),
            "template_name": snapshot.get("template_name"),
            "published_at": format_display_datetime(task.published_at),
            "created_at": format_display_datetime(task.created_at),
            "updated_at": format_display_datetime(task.updated_at),
            "assignments": assignment_items,
            "evaluator_user_ids": [str(row.evaluator_user_id) for row in assignments] if can_see_all else [],
            "assignment_count": len(assignments),
            "approved_count": sum(row.status_code == "approved" for row in assignments),
            **context,
        }
        void_audit = next((item for item in reversed(audits) if item["content"] and item["content"].startswith("作废任务")), None)
        result["void_reason"] = void_audit["content"].split("：", 1)[1] if void_audit and "：" in void_audit["content"] else None
        if detail:
            result["template_snapshot"] = dimension_config
            result["audits"] = audits if can_see_all else [item for item in audits if item["target_id"] in {str(row.id) for row in visible}]
        return result

    # ───────── 通知与提醒 ─────────
    @staticmethod
    def _notice_lesson(task, context):
        return lesson_description(task.scheduled_date, {**context, "teacher_name": context.get("teacher_name") or "授课教师"})

    async def _notify_submitted(self, session, task, assignment) -> None:
        context = await self._task_context(session, task)
        names = await repo.user_names(session, [assignment.evaluator_user_id])
        evaluator = names.get(assignment.evaluator_user_id) or "评课人"
        at = notice_time(assignment.submitted_at)
        await notify(session, scene_code="education.lesson_evaluation.submitted",
            business_type="education_lesson_evaluation", business_id=task.id,
            event_key=f"education.lesson_evaluation.submitted:{assignment.id}:{uuid4().hex}", org_id=task.org_id,
            payload={"title": f"{evaluator}提交的听评课记录待审核",
                "content": f"{evaluator}{'于' + at if at else ''}提交了对{self._notice_lesson(task, context)}的听评课记录，请审核。",
                "redirect_url": REDIRECT.format(task_id=task.id)})

    async def _notify_assigned(self, session, task: EduLessonEvaluationTask, assignments: list[EduLessonEvaluationAssignment]) -> None:
        context = await self._task_context(session, task)
        teacher_user_id = context.get("teacher_user_id")
        if teacher_user_id:
            await notify(session, scene_code="education.lesson_evaluation.assigned",
                business_type="education_lesson_evaluation", business_id=task.id,
                event_key=f"education.lesson_evaluation.teacher_assigned:{task.id}", org_id=task.org_id,
                payload={"title": "您的听评课安排已发布", "content": f"{self._notice_lesson(task, context)}已安排听评课，请提前准备。", "redirect_url": REDIRECT.format(task_id=task.id)},
                recipients={"evaluators": [parse_uuid(teacher_user_id, "授课教师账号")]})
        deadline = notice_time(task.deadline_at)
        due = f"请在{deadline}前完成听课并提交评课记录。" if deadline else "请完成听课并提交评课记录。"
        await notify(
            session,
            scene_code="education.lesson_evaluation.assigned",
            business_type="education_lesson_evaluation",
            business_id=task.id,
            event_key=f"education.lesson_evaluation.assigned:{task.id}",
            org_id=task.org_id,
            payload={
                "title": "新的听评课任务",
                "content": f"请对{self._notice_lesson(task, context)}进行听评课。{due}",
                "redirect_url": REDIRECT.format(task_id=task.id),
            },
            recipients={"evaluators": [row.evaluator_user_id for row in assignments]},
        )

    async def send_due_reminders(self) -> int:
        """当前租户内 24 小时内截止且未提交的评课记录提醒（按 event_key 去重，每条只提醒一次）。"""
        now = local_now()
        count = 0
        async with get_session_context() as session:
            for assignment, task in await repo.due_reminder_rows(session, now, now + timedelta(hours=24)):
                context = await self._task_context(session, task)
                await notify(
                    session,
                    scene_code="education.lesson_evaluation.deadline",
                    business_type="education_lesson_evaluation",
                    business_id=task.id,
                    event_key=f"education.lesson_evaluation.deadline:{assignment.id}",
                    org_id=task.org_id,
                    payload={
                        "title": "听评课任务即将截止",
                        "content": f"您对{self._notice_lesson(task, context)}的听评课记录尚未提交，请在{notice_time(task.deadline_at)}前提交。",
                        "redirect_url": REDIRECT.format(task_id=task.id),
                    },
                    recipients={"evaluator": [assignment.evaluator_user_id]},
                )
                count += 1
            await session.commit()
        return count

    async def send_due_reminders_all_tenants(self) -> int:
        from sqlalchemy import text

        from app.modules.system.tenant_template import list_tenants

        total = 0
        for tenant in await list_tenants():
            try:
                with use_tenant_schema(tenant.schema_name):
                    async with get_session_context() as session:
                        found = (await session.exec(text("select to_regclass('edu_eval_lesson_assignment')"))).one()
                    if found[0] is None:
                        if tenant.schema_name not in _schemas_without_lesson_eval:
                            _schemas_without_lesson_eval.add(tenant.schema_name)
                            logger.info("租户 %s 还没有听评课表，跳过截止提醒", tenant.schema_name)
                        continue
                    total += await self.send_due_reminders()
            except Exception:  # noqa: BLE001 - 单个租户失败不影响其他租户
                logger.warning("lesson evaluation reminder failed for %s", tenant.schema_name, exc_info=True)
        return total


lesson_evaluation_service = LessonEvaluationService()

__all__ = [
    "DEFAULT_DIMENSIONS",
    "DEFAULT_TEMPLATE_NAME",
    "LessonEvaluationService",
    "STATUS_LABELS",
    "lesson_evaluation_service",
]
