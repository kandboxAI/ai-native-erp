"""月度教案检查业务。"""

from __future__ import annotations

import calendar
from collections import defaultdict
from datetime import date, datetime, timedelta
from uuid import UUID

from app.auth.scope_filters import accessible_org_ids, has_all_organization_access, resolve_write_org_id
from app.core.exceptions import AppException
from app.framework.datetime_local import local_now, to_local_datetime
from app.framework.db.models import utc_now
from app.framework.db.session import get_session_context
from app.modules.file.service import DOCUMENT_MAX_BYTES, register_file_access, register_file_scene, service as file_service

from .evaluation_support import notify, parse_uuid
from .lesson_plan_models import (
    EduLessonPlanAssignment,
    EduLessonPlanCheckTask,
    EduLessonPlanRequirement,
    EduLessonPlanSubmission,
)
from .lesson_plan_repository import lesson_plan_repository as repo

PERM_LIST = "lesson_plan:list"
PERM_MANAGE = "lesson_plan:manage"
PERM_SUBMIT = "lesson_plan:submit"
PERM_REVIEW = "lesson_plan:review"
PERM_DOWNLOAD = "lesson_plan:download"
STATUS_LABELS = {"draft": "草稿", "published": "进行中", "closed": "已结束"}
REQUIREMENT_LABELS = {"pending": "待提交", "submitted": "已提交", "rejected": "未通过"}
BUSINESS_TYPE = "edu_lesson_plan_submission"
SCENE_LESSON_PLAN = "lesson_plan_submission"
register_file_scene(SCENE_LESSON_PLAN, kinds={"document", "image"}, max_bytes=DOCUMENT_MAX_BYTES, max_count=10)


def _month_range(month: date) -> tuple[date, date]:
    return month, date(month.year, month.month, calendar.monthrange(month.year, month.month)[1])


def _active_on(row, day: date) -> bool:
    return row.valid_from <= day and (row.valid_to is None or row.valid_to > day)


def _occurrence_dates(entry, term, start: date, end: date):
    current = max(start, term.start_date)
    finish = min(end, term.end_date)
    current += timedelta(days=(entry.weekday - current.isoweekday()) % 7)
    while current <= finish:
        week_no = ((current - term.start_date).days // 7) + 1
        pattern_ok = entry.week_pattern_code == "every" or (
            entry.week_pattern_code == "odd" and week_no % 2 == 1
        ) or (entry.week_pattern_code == "even" and week_no % 2 == 0)
        if pattern_ok:
            yield current
        current += timedelta(days=7)


class LessonPlanService:
    @staticmethod
    def _management_view(user) -> bool:
        return PERM_MANAGE in user.permissions or PERM_REVIEW in user.permissions

    async def _teacher_rows(self, session, user, org_id: UUID | None = None):
        org_ids = [org_id] if org_id else (
            None if has_all_organization_access(user, PERM_MANAGE) else accessible_org_ids(user)
        )
        return await repo.teacher_options(session, org_ids)

    async def options(self, user):
        async with get_session_context() as session:
            rows = (
                await self._teacher_rows(session, user)
                if PERM_MANAGE in user.permissions
                else []
            )
            org_names = await repo.teacher_organization_names(session, {row[0].org_id for row in rows})
        organizations = {}
        teachers = []
        for teacher, person, account, department in rows:
            org_id = str(teacher.org_id)
            organizations.setdefault(
                org_id,
                {"id": org_id, "label": org_names[teacher.org_id], "children": []},
            )
            item = {
                "id": str(teacher.id),
                "label": person.full_name,
                "user_id": str(account.id) if account else None,
                "org_id": org_id,
            }
            organizations[org_id]["children"].append(item)
            teachers.append(item)
        return {
            "teacher_tree": list(organizations.values()),
            "teacher_ids": [item["id"] for item in teachers],
            "can_manage": PERM_MANAGE in user.permissions,
            "can_submit": PERM_SUBMIT in user.permissions,
            "can_review": PERM_REVIEW in user.permissions,
        }

    async def create_task(self, payload, user):
        month = payload.month_date()
        now = local_now()
        if to_local_datetime(payload.deadline_at) <= now:
            raise AppException("截止时间必须晚于当前时间")
        async with get_session_context() as session, session.begin():
            teacher_rows = await self._teacher_rows(session, user)
            allowed = {row[0].id: row for row in teacher_rows}
            selected = payload.teacher_ids or list(allowed)
            if not selected:
                raise AppException("当前范围内没有可选的在岗教师")
            if any(item not in allowed for item in selected):
                raise AppException("包含无权选择或已离岗的教师", 403)
            org_ids = {allowed[item][0].org_id for item in selected}
            if len(org_ids) != 1:
                raise AppException("一次月度任务只能选择同一校区的教师")
            org_id = resolve_write_org_id(user, org_ids.pop(), PERM_MANAGE)
            if await repo.task_exists(session, org_id, month):
                raise AppException("该校区在所选月份已经存在教案检查任务", 409)
            row = EduLessonPlanCheckTask(
                org_id=org_id,
                title=f"{month.year}年{month.month}月教案检查",
                month=month,
                deadline_at=payload.deadline_at,
                status_code="draft",
                created_by=user.user_id,
                updated_by=user.user_id,
            )
            await repo.add(session, row)
            await repo.replace_task_teachers(session, row, selected, user.user_id)
        return self._task_item(row, {})

    async def update_task(self, task_id, payload, user):
        month = payload.month_date()
        if to_local_datetime(payload.deadline_at) <= local_now():
            raise AppException("截止时间必须晚于当前时间")
        async with get_session_context() as session, session.begin():
            task = await repo.task(
                session,
                parse_uuid(task_id, "任务"),
                user,
                True,
                lock=True,
            )
            if not task:
                raise AppException("任务不存在", 404)
            if task.status_code != "draft":
                raise AppException("只有草稿任务可以修改", 409)

            teacher_rows = await self._teacher_rows(session, user)
            allowed = {row[0].id: row for row in teacher_rows}
            selected = payload.teacher_ids or list(allowed)
            if not selected:
                raise AppException("当前范围内没有可选的在岗教师")
            if any(item not in allowed for item in selected):
                raise AppException("包含无权选择或已离岗的教师", 403)
            org_ids = {allowed[item][0].org_id for item in selected}
            if len(org_ids) != 1:
                raise AppException("一次月度任务只能选择同一校区的教师")
            org_id = resolve_write_org_id(user, org_ids.pop(), PERM_MANAGE)
            if await repo.task_exists(session, org_id, month, task.id):
                raise AppException("该校区在所选月份已经存在教案检查任务", 409)

            task.org_id = org_id
            task.title = f"{month.year}年{month.month}月教案检查"
            task.month = month
            task.deadline_at = payload.deadline_at
            task.updated_by = user.user_id
            await repo.save(session, task)
            await repo.replace_task_teachers(session, task, selected, user.user_id)
        return self._task_item(task, {})

    async def delete_task(self, task_id, user):
        async with get_session_context() as session, session.begin():
            task = await repo.task(
                session,
                parse_uuid(task_id, "任务"),
                user,
                True,
                lock=True,
            )
            if not task:
                raise AppException("任务不存在", 404)
            if task.status_code != "draft":
                raise AppException("只有草稿任务可以删除", 409)
            task.deleted_at = utc_now()
            task.deleted_by = user.user_id
            task.updated_by = user.user_id
            await repo.save(session, task)
        return {"deleted": True}

    async def _build_occurrences(self, session, task, user, *, strict: bool):
        selected_ids = set(await repo.selected_teacher_ids(session, task.id))
        teacher_rows = await repo.teacher_options(session, [task.org_id])
        teacher_map = {row[0].id: row for row in teacher_rows if row[0].id in selected_ids}
        if not teacher_map:
            if strict:
                raise AppException("任务选择的教师已离岗或不在有效机构范围内，无法发布")
            return {}, {}
        from .lesson_plan_occurrence_service import build_month_occurrences
        occurrences=await build_month_occurrences(session,task,user,teacher_map)
        if strict and not occurrences:
            raise AppException("所选教师在该月份没有实际授课安排，无法生成应交教案")
        return teacher_map,occurrences

    async def _draft_preview(self, session, task, user):
        teacher_map, occurrences = await self._build_occurrences(session, task, user, strict=False)
        expected_by_teacher = defaultdict(int)
        for item in occurrences.values():
            expected_by_teacher[item["teacher_id"]] += 1
        teachers = []
        for teacher_id, expected in expected_by_teacher.items():
            teacher, person, _account, department = teacher_map[teacher_id]
            teachers.append({
                "assignment_id": "",
                "teacher_id": str(teacher.id),
                "teacher_name": person.full_name,
                "department_name": department.department_name if department else "未分配部门",
                "expected_count": expected,
                "submitted_count": 0,
                "rejected_count": 0,
                "pending_count": expected,
            })
        teachers.sort(key=lambda item: (item["department_name"], item["teacher_name"]))
        return {
            "expected_count": len(occurrences),
            "teacher_count": len(expected_by_teacher),
            "teachers": teachers,
        }

    async def _snapshot(self, session, task, user):
        actor_id=user.user_id
        from .timetable_repository import timetable_repository
        start,end=_month_range(task.month)
        await timetable_repository.lock_terms_for_dates(session,task.org_id,start,end)
        teacher_map, occurrences = await self._build_occurrences(session, task, user, strict=True)
        assignment_map = {}
        for teacher_id, (teacher, person, account, department) in teacher_map.items():
            expected = sum(1 for item in occurrences.values() if item["teacher_id"] == teacher_id)
            if not expected:
                continue
            assignment = EduLessonPlanAssignment(
                org_id=task.org_id,
                task_id=task.id,
                teacher_id=teacher.id,
                teacher_user_id=account.id if account else None,
                department_id=department.id if department else None,
                teacher_name_snapshot=person.full_name,
                department_name_snapshot=department.department_name if department else "未分配部门",
                expected_count=expected,
                created_by=actor_id,
                updated_by=actor_id,
            )
            await repo.add(session, assignment)
            assignment_map[teacher_id] = assignment
        if not assignment_map:
            raise AppException("所选教师在该月份没有已发布的排课，无法发布任务")
        for item in occurrences.values():
            assignment = assignment_map[item["teacher_id"]]
            await repo.add(
                session,
                EduLessonPlanRequirement(
                    org_id=task.org_id,
                    task_id=task.id,
                    assignment_id=assignment.id,
                    teacher_id=item["teacher_id"],
                    schedule_entry_id=item["entry"].id,
                    offering_id=item["offering"].id,
                    lesson_date=item["date"],
                    weekday=item["date"].isoweekday(),
                    consecutive_periods=item["entry"].consecutive_periods,
                    course_name_snapshot=item["course"].course_name,
                    class_name_snapshot=item["klass"].class_name,
                    slot_name_snapshot=item["slot"].slot_name,
                    created_by=actor_id,
                    updated_by=actor_id,
                ),
            )
        task.teacher_count = len(assignment_map)
        task.expected_count = len(occurrences)
        task.snapshot_at = utc_now()
        task.published_at = utc_now()
        task.published_by = actor_id
        task.status_code = "published"
        task.updated_by = actor_id
        await repo.save(session, task)
        recipient_ids = list(dict.fromkeys(row.teacher_user_id for row in assignment_map.values() if row.teacher_user_id))
        if recipient_ids:
            await notify(
                session,
                scene_code="education.lesson_plan.assigned",
                business_type="education_lesson_plan_check",
                business_id=task.id,
                event_key=f"education.lesson_plan.assigned:{task.id}",
                org_id=task.org_id,
                payload={"title": task.title, "content": "请于截止时间前完成本月应交教案。", "redirect_url": "/education/lesson-plan-check"},
                recipients={"teacher": recipient_ids},
                created_by=actor_id,
            )

    async def publish(self, task_id, user):
        async with get_session_context() as session, session.begin():
            task = await repo.task(session, parse_uuid(task_id, "任务"), user, True, lock=True)
            if not task:
                raise AppException("任务不存在", 404)
            if task.status_code != "draft":
                raise AppException("任务已经发布")
            await self._snapshot(session, task, user)
        return await self.detail(task.id, user)

    async def list_tasks(self, params, user):
        manage = self._management_view(user)
        async with get_session_context() as session:
            rows, total = await repo.list_tasks(session, params, user, manage)
            result = []
            for row in rows:
                counts = await repo.requirement_counts(session, row.id, None if manage else user.user_id)
                aggregate = defaultdict(int)
                for item in counts.values():
                    for status, count in item.items():
                        aggregate[status] += count
                # 列表不展开每份草稿的整月日历。仅选中草稿的详情实时预估，发布时重新校验并冻结。
                expected = row.expected_count if manage else sum(aggregate.values())
                item = self._task_item(row, aggregate, expected_count=expected, teacher_count=None if manage else 1)
                item['is_preview_pending'] = bool(manage and row.status_code == 'draft')
                result.append(item)
        return {"list": result, "total": total, "page": params.page, "page_size": params.page_size}

    @staticmethod
    def _task_item(row, counts, *, expected_count=None, teacher_count=None):
        submitted = counts.get("submitted", 0)
        rejected = counts.get("rejected", 0)
        expected = row.expected_count if expected_count is None else expected_count
        return {
            "id": str(row.id), "title": row.title, "month": row.month.strftime("%Y-%m"),
            "deadline_at": row.deadline_at.isoformat(),
            "status_code": row.status_code, "status_label": STATUS_LABELS.get(row.status_code, row.status_code),
            "teacher_count": row.teacher_count if teacher_count is None else teacher_count,
            "expected_count": expected,
            "submitted_count": submitted, "rejected_count": rejected,
            "pending_count": max(expected - submitted - rejected, 0),
            "snapshot_at": row.snapshot_at.isoformat() if row.snapshot_at else None,
            "published_at": row.published_at.isoformat() if row.published_at else None,
        }

    async def detail(self, task_id, user):
        manage = self._management_view(user)
        async with get_session_context() as session:
            task = await repo.task(session, parse_uuid(task_id, "任务"), user, manage)
            if not task:
                raise AppException("任务不存在或无权查看", 404)
            preview = await self._draft_preview(session, task, user) if manage and task.status_code == "draft" else None
            assignments = await repo.assignments(session, task.id, None if manage else user.user_id)
            counts = await repo.requirement_counts(session, task.id, None if manage else user.user_id)
            teachers = preview["teachers"] if preview else []
            for row in assignments:
                item = counts.get(row.id, {})
                teachers.append({
                    "assignment_id": str(row.id), "teacher_id": str(row.teacher_id),
                    "teacher_name": row.teacher_name_snapshot, "department_name": row.department_name_snapshot,
                    "expected_count": row.expected_count, "submitted_count": item.get("submitted", 0),
                    "rejected_count": item.get("rejected", 0),
                    "pending_count": item.get("pending", 0),
                })
            aggregate = defaultdict(int)
            for item in counts.values():
                for status, count in item.items(): aggregate[status] += count
            expected = (
                preview["expected_count"] if preview else task.expected_count
            ) if manage else sum(row.expected_count for row in assignments)
            teacher_count = preview["teacher_count"] if preview else (None if manage else len(assignments))
            result = {
                **self._task_item(task, aggregate, expected_count=expected, teacher_count=teacher_count),
                "teachers": teachers,
            }
            if manage:
                result["teacher_ids"] = [str(item) for item in await repo.selected_teacher_ids(session, task.id)]
            return result

    async def requirements(self, task_id, params, user):
        manage = self._management_view(user)
        async with get_session_context() as session:
            task = await repo.task(session, parse_uuid(task_id, "任务"), user, manage)
            if not task:
                raise AppException("任务不存在或无权查看", 404)
            rows, total = await repo.list_requirements(session, task.id, params, None if manage else user.user_id)
            submissions = await repo.latest_submissions(session, [row.id for row in rows])
            attachments = await file_service.items_for_business(session, BUSINESS_TYPE, [row.id for row in submissions.values()], scene_code=SCENE_LESSON_PLAN)
            assignment_map = {
                item.id: item for item in await repo.assignments(session, task.id, None if manage else user.user_id)
            }
            items = []
            for row in rows:
                submission = submissions.get(row.id)
                assignment = assignment_map.get(row.assignment_id)
                items.append({
                    "id": str(row.id), "teacher_id": str(row.teacher_id),
                    "teacher_name": assignment.teacher_name_snapshot if assignment else "",
                    "department_name": assignment.department_name_snapshot if assignment else "",
                    "lesson_date": row.lesson_date.isoformat(),
                    "weekday": row.weekday, "course_name": row.course_name_snapshot,
                    "class_name": row.class_name_snapshot, "slot_name": row.slot_name_snapshot,
                    "consecutive_periods": row.consecutive_periods, "status_code": row.status_code,
                    "status_label": REQUIREMENT_LABELS.get(row.status_code, row.status_code),
                    "submission": (self._submission_item(submission, attachments.get(submission.id, [])) | {"is_late": submission.submitted_at > task.deadline_at}) if submission else None,
                })
        return {"list": items, "total": total, "page": params.page, "page_size": params.page_size}

    @staticmethod
    def _submission_item(row, attachments):
        return {
            "id": str(row.id), "version_no": row.version_no, "status_code": row.status_code,
            "submitted_at": row.submitted_at.isoformat(), "note": row.submit_note or "",
            "reviewed_at": row.reviewed_at.isoformat() if row.reviewed_at else None,
            "reject_reason": row.reject_reason or "",
            "attachments": attachments,
        }

    async def submit(self, requirement_id, payload, user):
        async with get_session_context() as session, session.begin():
            requirement = await repo.requirement(
                session,
                parse_uuid(requirement_id, "应交教案"),
                user.user_id,
                lock=True,
            )
            if not requirement:
                raise AppException("应交教案不存在或不属于当前教师", 404)
            task = await repo.task_by_id(session, requirement.task_id)
            if not task or task.status_code != "published":
                raise AppException("任务当前不可提交")
            latest = await repo.latest_submissions(session, [requirement.id])
            version = latest.get(requirement.id).version_no + 1 if requirement.id in latest else 1
            submission = await repo.add(session, EduLessonPlanSubmission(
                org_id=requirement.org_id, requirement_id=requirement.id, version_no=version,
                submit_note=payload.note.strip() or None, submitted_at=utc_now(), submitted_by=user.user_id,
                created_by=user.user_id, updated_by=user.user_id,
            ))
            await file_service.bind(
                session,
                payload.attachment_ids,
                user=user,
                org_id=requirement.org_id,
                scene_code=SCENE_LESSON_PLAN,
                business_type_code=BUSINESS_TYPE,
                business_id=submission.id,
            )
            requirement.status_code = "submitted"
            requirement.updated_by = user.user_id
            await repo.save(session, requirement)
        return {"submitted": True}

    async def reject(self, submission_id, reason, user):
        async with get_session_context() as session, session.begin():
            submission = await repo.submission(session, parse_uuid(submission_id, "提交记录"), lock=True)
            if not submission:
                raise AppException("提交记录不存在", 404)
            requirement = await repo.requirement_by_id(session, submission.requirement_id, lock=True)
            if not requirement:
                raise AppException("应交教案不存在", 404)
            task = await repo.task(session, requirement.task_id, user, True)
            if not task:
                raise AppException("无权审核该教案", 403)
            latest = await repo.latest_submissions(session, [requirement.id])
            if latest.get(requirement.id).id != submission.id:
                raise AppException("只能审核最新一次提交")
            submission.status_code = "rejected"
            submission.reject_reason = reason.strip()
            submission.reviewed_at = utc_now()
            submission.reviewed_by = user.user_id
            submission.updated_by = user.user_id
            requirement.status_code = "rejected"
            requirement.updated_by = user.user_id
            await repo.save(session, submission, requirement)
        return {"rejected": True}

lesson_plan_service = LessonPlanService()


async def _can_read_lesson_plan_file(session, user, submission_id: UUID) -> bool:
    if PERM_DOWNLOAD not in user.permissions:
        return False
    submission = await repo.submission(session, submission_id)
    if not submission:
        return False
    requirement = await repo.requirement(session, submission.requirement_id, None if LessonPlanService._management_view(user) else user.user_id)
    if not requirement:
        return False
    return bool(await repo.task(session, requirement.task_id, user, LessonPlanService._management_view(user)))


register_file_access(BUSINESS_TYPE, _can_read_lesson_plan_file)

__all__ = ["LessonPlanService", "lesson_plan_service"]
