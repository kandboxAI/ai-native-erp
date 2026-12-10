"""作业收集与抽查业务。"""

from uuid import UUID
from datetime import date, datetime, time, timedelta
import hashlib
import logging

from app.core.exceptions import AppException
from app.framework.datetime_local import local_now, to_local_datetime
from app.framework.db.models import utc_now
from app.framework.db.session import get_session_context

from .evaluation_support import notify, parse_uuid
from app.modules.file.service import DOCUMENT_MAX_BYTES, register_file_access, register_file_scene, service as file_service

from .homework_models import (
    EduHomeworkRecipient,
    EduHomeworkSubmission,
    EduHomeworkTask,
    EduHomeworkPolicy, EduHomeworkCorrection,
)
from .homework_repository import homework_repository as repo

PERM_LIST = "homework_collection:list"
PERM_MANAGE = "homework_collection:manage"
PERM_SUBMIT = "homework_collection:submit"
PERM_REVIEW = "homework_collection:review"
PERM_DOWNLOAD = "homework_collection:download"
STATUS_LABELS = {"published": "收集中", "closed": "已截止"}
RECIPIENT_LABELS = {"pending": "未提交", "submitted": "已提交", "reviewed": "已批阅"}
BUSINESS_TYPE = "edu_homework_submission"
SCENE_HOMEWORK = "homework_submission"
logger = logging.getLogger(__name__)
register_file_scene(SCENE_HOMEWORK, kinds={"document", "image"}, max_bytes=DOCUMENT_MAX_BYTES, max_count=10)


class HomeworkService:
    async def _lesson_options(self,session,user,day,teacher_id=None):
        from .teacher_lesson_calendar_service import read_my_lessons
        result=[]
        for row in await read_my_lessons(session,user=user,day=day,**({'teacher_id':teacher_id} if teacher_id is not None else {})):
            try:
                start=to_local_datetime(datetime.fromisoformat(row['starts_at'])) if row.get('starts_at') else to_local_datetime(datetime.combine(day,time.fromisoformat(row['start_time'])))
                end=to_local_datetime(datetime.fromisoformat(row['ends_at'])) if row.get('ends_at') else to_local_datetime(datetime.combine(day,time.fromisoformat(row['end_time'])))
                if start>=end:raise ValueError()
            except (ValueError,TypeError,KeyError):raise AppException('课次时间不完整，请先核对课表作息节次',409) from None
            if end>local_now():continue
            identity='|'.join((str(row['id']),str(day),start.isoformat(),end.isoformat(),row.get('occurrence_key') or '',str((row.get('change') or {}).get('id') or '')))
            key=hashlib.sha256(identity.encode()).hexdigest()
            result.append(dict(lesson_key=key,entry_id=str(row['id']),offering_id=str(row['offering_id']),
                lesson_date=str(day),starts_at=start.isoformat(),ends_at=end.isoformat(),
                course_name=row.get('course_name',''),class_name=row.get('class_name',''),
                label=f"{start:%H:%M}–{end:%H:%M} · {row.get('course_name','')} · {row.get('class_name','')}"))
        return result

    async def lesson_options(self,user,day=None,teacher_id=None):
        async with get_session_context() as session:
            from .teacher_lesson_calendar_service import can_select_teacher
            if teacher_id is None and can_select_teacher(user,PERM_MANAGE):
                return {'list':[]}
            return {'list':await self._lesson_options(session,user,day or local_now().date(),teacher_id)}

    @staticmethod
    def _teacher_view(user) -> bool:
        return PERM_MANAGE in user.permissions or PERM_REVIEW in user.permissions

    @staticmethod
    def _effective_status(task) -> str:
        if task.status_code == "published" and task.deadline_at <= utc_now():
            return "closed"
        return task.status_code

    async def options(self, user):
        offerings = []
        actor_options = {'can_select_teacher': False, 'teachers': []}
        if PERM_MANAGE in user.permissions:
            async with get_session_context() as session:
                from .teacher_lesson_calendar_service import teaching_actor_options
                actor_options = await teaching_actor_options(session,user,PERM_MANAGE)
                teacher_row = await repo.current_teacher(session, user)
                if teacher_row:
                    teacher, _person = teacher_row
                    for offering, course, klass, term in await repo.teaching_offerings(
                        session, teacher.id, local_now().date()
                    ):
                        offerings.append({
                            "id": str(offering.id),
                            "course_name": course.course_name,
                            "class_name": klass.class_name,
                            "term_name": term.term_name,
                            "label": f"{course.course_name} · {klass.class_name}",
                        })
        return {
            **actor_options,
            "offerings": offerings,
            "can_manage": PERM_MANAGE in user.permissions,
            "can_submit": PERM_SUBMIT in user.permissions,
            "can_review": PERM_REVIEW in user.permissions,
        }

    async def create_task(self, payload, user):
        # 无时区的入参按上海墙钟解释，避免与 local_now() 比较时 TypeError（裸 naive/aware 混比 → 500）。
        if to_local_datetime(payload.deadline_at) <= local_now():
            raise AppException("截止时间必须晚于当前时间")
        async with get_session_context() as session, session.begin():
            from .teacher_lesson_calendar_service import resolve_teaching_actor
            teacher_row = await resolve_teaching_actor(session,user,PERM_MANAGE,payload.teacher_id)
            teacher, person = teacher_row
            lesson=None
            if payload.lesson_date is not None:
                from .timetable_repository import timetable_repository
                await timetable_repository.lock_terms_for_dates(session,teacher.org_id,payload.lesson_date,payload.lesson_date)
                lesson=next((row for row in await self._lesson_options(session,user,payload.lesson_date,**({'teacher_id':payload.teacher_id} if payload.teacher_id is not None else {}))
                    if row['lesson_key']==payload.lesson_key and row['offering_id']==str(payload.offering_id)),None)
                if lesson is None:raise AppException('所选课次不存在、尚未结束或已调整，请刷新日期重新选择本人已结束的课次',409)
            offering_row = (await repo.lesson_offering(session,payload.offering_id,teacher.org_id) if lesson else await repo.offering_for_teacher(
                session, payload.offering_id, teacher.id, local_now().date()
            ))
            if not offering_row:
                raise AppException("只能选择当前本人任教的班级", 403)
            offering, course, klass = offering_row
            if offering.status_code == "disabled" and lesson is None:
                raise AppException("所选开课计划已停用，请选择当前有效任课", 409)
            students = await repo.class_students(session, klass.id, payload.lesson_date or local_now().date())
            if not students:
                raise AppException("所选班级当前没有有效学生，无法发布")
            task = EduHomeworkTask(
                org_id=offering.org_id,
                offering_id=offering.id,
                course_id=course.id,
                class_id=klass.id,
                teacher_id=teacher.id,
                teacher_user_id=getattr(person,'user_id',None) if payload.teacher_id else user.user_id,
                title=payload.title.strip(),
                description=payload.description.strip(),
                course_name_snapshot=course.course_name,
                class_name_snapshot=klass.class_name,
                teacher_name_snapshot=person.full_name,
                deadline_at=to_local_datetime(payload.deadline_at),
                status_code="published",
                student_count=len(students),
                published_at=utc_now(),
                created_by=user.user_id,
                updated_by=user.user_id,
                lesson_entry_id=UUID(lesson['entry_id']) if lesson else None,
                lesson_date=payload.lesson_date,
                lesson_key=payload.lesson_key,
                lesson_starts_at_snapshot=datetime.fromisoformat(lesson['starts_at']) if lesson else None,
                lesson_ends_at_snapshot=datetime.fromisoformat(lesson['ends_at']) if lesson else None,
            )
            await repo.add(session, task)
            if payload.correction_enabled:
                await repo.add(session, EduHomeworkPolicy(org_id=task.org_id, task_id=task.id,
                    correction_hours=payload.correction_hours, created_by=user.user_id, updated_by=user.user_id))
            recipient_user_ids = []
            for student, student_person in students:
                recipient = EduHomeworkRecipient(
                    org_id=task.org_id,
                    task_id=task.id,
                    student_id=student.id,
                    student_user_id=student_person.user_id,
                    student_no_snapshot=student.student_no,
                    student_name_snapshot=student_person.full_name,
                    created_by=user.user_id,
                    updated_by=user.user_id,
                )
                await repo.add(session, recipient)
                if student_person.user_id:
                    recipient_user_ids.append(student_person.user_id)
            if recipient_user_ids:
                await notify(
                    session,
                    scene_code="education.homework.assigned",
                    business_type="education_homework",
                    business_id=task.id,
                    event_key=f"education.homework.assigned:{task.id}",
                    org_id=task.org_id,
                    payload={
                        "title": task.title,
                        "content": f"{task.course_name_snapshot}作业，请于截止时间前提交。",
                        "redirect_url": "/education/homework-collection",
                    },
                    recipients={"students": recipient_user_ids},
                    created_by=user.user_id,
                )
        return await self.detail(task.id, user)

    async def list_tasks(self, params, user):
        teacher_view = self._teacher_view(user)
        async with get_session_context() as session:
            rows, total = await repo.list_tasks(session, params, user, teacher_view)
            task_ids = [row.id for row in rows]
            counts = await repo.recipient_counts(session, task_ids)
            mine = {} if teacher_view else await repo.student_recipients(session, task_ids, user)
            policies = await repo.policies(session, task_ids)
            items = [self._task_item(row, counts.get(row.id, {}), mine.get(row.id), policy=policies.get(row.id)) for row in rows]
        return {"list": items, "total": total, "page": params.page, "page_size": params.page_size}

    async def detail(self, task_id, user):
        teacher_view = self._teacher_view(user)
        async with get_session_context() as session:
            task = await repo.task(session, parse_uuid(task_id, "作业任务"), user, teacher_view, permission=PERM_LIST)
            if not task:
                raise AppException("任务不存在或无权查看", 404)
            counts = (await repo.recipient_counts(session, [task.id])).get(task.id, {})
            mine = None
            if not teacher_view:
                mine = (await repo.student_recipients(session, [task.id], user)).get(task.id)
            policy = (await repo.policies(session, [task.id])).get(task.id)
            result = self._task_item(task, counts, mine, include_description=True, policy=policy)
            if teacher_view:
                late, latest_rounds, overdue = await repo.correction_summary(session, task.id)
                result.update(late_first_count=late,
                    correction_pending_count=sum(c.resubmission_id is None for c, _ in latest_rounds.values()),
                    correction_completed_count=sum(bool(v and v.reviewed_at) for c, v in latest_rounds.values()),
                    overdue_correction_round_count=overdue)
            return result

    def _task_item(self, task, counts, mine=None, *, include_description=False, policy=None):
        submitted = counts.get("submitted", 0)
        reviewed = counts.get("reviewed", 0)
        status = self._effective_status(task)
        result = {
            "id": str(task.id),
            "is_closed": task.status_code == "closed",
            "correction_enabled": policy is not None,
            "correction_hours": policy.correction_hours if policy else None,
            "late_first_allowed": policy is not None and task.status_code == "published",
            "title": task.title,
            "lesson_date":str(task.lesson_date) if task.lesson_date else None,
            "lesson_starts_at":task.lesson_starts_at_snapshot.isoformat() if task.lesson_starts_at_snapshot else None,
            "lesson_ends_at":task.lesson_ends_at_snapshot.isoformat() if task.lesson_ends_at_snapshot else None,
            "course_name": task.course_name_snapshot,
            "class_name": task.class_name_snapshot,
            "teacher_name": task.teacher_name_snapshot,
            "deadline_at": task.deadline_at.isoformat(),
            "status_code": status,
            "status_label": (
                "已过原截止，可迟交或订正"
                if policy is not None and task.status_code == "published" and status == "closed"
                else STATUS_LABELS.get(status, status)
            ),
            "student_count": task.student_count,
            "submitted_count": submitted + reviewed,
            "reviewed_count": reviewed,
            "pending_count": max(task.student_count - submitted - reviewed, 0),
            "my_recipient_id": str(mine.id) if mine else None,
            "my_status_code": mine.status_code if mine else None,
            "my_status_label": RECIPIENT_LABELS.get(mine.status_code, mine.status_code) if mine else None,
        }
        if include_description:
            result["description"] = task.description
        return result

    async def recipients(self, task_id, params, user):
        teacher_view = self._teacher_view(user)
        async with get_session_context() as session:
            task = await repo.task(session, parse_uuid(task_id, "作业任务"), user, teacher_view, permission=PERM_LIST)
            if not task:
                raise AppException("任务不存在或无权查看", 404)
            rows, total = await repo.list_recipients(
                session, task.id, params, None if teacher_view else user
            )
            submissions = await repo.latest_submissions(session, [row.id for row in rows])
            attachments = await file_service.items_for_business(session, BUSINESS_TYPE, [row.id for row in submissions.values()], scene_code=SCENE_HOMEWORK)
            policy = (await repo.policies(session, [task.id])).get(task.id)
            corrections = await repo.corrections(session, [row.id for row in rows], latest_only=True)
            current = {row.recipient_id: row for row in corrections}
            first_times = await repo.submission_times(session, [row.id for row in rows])
            items = []
            for row in rows:
                submission = submissions.get(row.id)
                item = self._recipient_item(row, submission, attachments.get(submission.id, []) if submission else [])
                correction = current.get(row.id)
                item["correction"] = self._correction_item(correction, submission) if correction else None
                item["can_submit"], item["submit_block_reason"] = self._submission_allowed(task, policy, submission, correction)
                if correction and correction.resubmission_id is None:
                    item["status_label"] = "待订正"
                elif correction and submission and not submission.reviewed_at:
                    item["status_label"] = "待复核"
                elif correction and submission and submission.reviewed_at:
                    item["status_label"] = "订正完成"
                item["is_late_first"] = bool(first_times.get(row.id) and first_times[row.id] > task.deadline_at)
                items.append(item)
        return {"list": items, "total": total, "page": params.page, "page_size": params.page_size}

    @staticmethod
    def _recipient_item(row, submission, attachments):
        return {
            "id": str(row.id),
            "student_id": str(row.student_id),
            "student_no": row.student_no_snapshot,
            "student_name": row.student_name_snapshot,
            "status_code": row.status_code,
            "status_label": RECIPIENT_LABELS.get(row.status_code, row.status_code),
            "is_sampled": row.is_sampled,
            "submission": None if not submission else {
                "id": str(submission.id),
                "version_no": submission.version_no,
                "note": submission.submit_note or "",
                "submitted_at": submission.submitted_at.isoformat(),
                "reviewed_at": submission.reviewed_at.isoformat() if submission.reviewed_at else None,
                "comment": submission.teacher_comment or "",
                "score_level_code": submission.score_level_code or "",
                "attachments": attachments,
            },
        }

    @staticmethod
    def _submission_allowed(task, policy, latest, correction, *, now=None):
        now = now or utc_now()
        if task.status_code != "published":
            return False, "任务已关闭"
        if policy is None:
            return (True, "") if task.deadline_at > now else (False, "任务已截止")
        if correction:
            if correction.resubmission_id is None:
                return True, ""  # Late corrections are accepted and explicitly marked.
            return False, "订正已提交，请等待教师复核或再次退回"
        if latest and latest.reviewed_at:
            return False, "作业已批阅，需教师退回后再订正"
        if latest and task.deadline_at <= now:
            return False, "原截止时间已过，仅允许未提交者首交或按退回要求订正"
        return True, ""

    @staticmethod
    def _correction_item(correction, submission=None):
        pending = correction.resubmission_id is None
        state = "pending" if pending else "completed" if submission and submission.reviewed_at else "resubmitted"
        return dict(id=str(correction.id), round_no=correction.round_no,
            submission_id=str(correction.submission_id), reason=correction.reason,
            returned_at=correction.returned_at.isoformat(), deadline_at=correction.deadline_at.isoformat(),
            resubmission_id=str(correction.resubmission_id) if correction.resubmission_id else None,
            state=state, is_overdue=(utc_now() > correction.deadline_at) if pending else
                bool(submission and submission.submitted_at > correction.deadline_at),
            notice_pending=correction.notice_registered_at is None)

    async def submit(self, recipient_id, payload, user):
        async with get_session_context() as session, session.begin():
            identity = await repo.recipient(session, parse_uuid(recipient_id, "学生任务"), user)
            if not identity:
                raise AppException("学生任务不存在或无权提交", 404)
            # All competing submit/review/return actions lock task, then recipient.
            task = await repo.task(session, identity.task_id, user, False, lock=True, permission=PERM_SUBMIT)
            if not task:
                raise AppException("任务不存在或无权提交", 404)
            recipient = await repo.recipient(session, identity.id, user, lock=True)
            if recipient is None:
                raise AppException("学生任务不存在或无权提交", 404)
            latest = (await repo.latest_submissions(session, [recipient.id])).get(recipient.id)
            policy = (await repo.policies(session, [task.id])).get(task.id)
            corrections = await repo.corrections(session, [recipient.id], latest_only=True)
            correction = corrections[-1] if corrections else None
            allowed, reason = self._submission_allowed(task, policy, latest, correction)
            if not allowed:
                raise AppException(reason, 409)
            submission = EduHomeworkSubmission(org_id=recipient.org_id, recipient_id=recipient.id,
                version_no=latest.version_no+1 if latest else 1, submit_note=payload.note.strip() or None,
                submitted_at=utc_now(), submitted_by=user.user_id, created_by=user.user_id, updated_by=user.user_id)
            await repo.add(session, submission)
            await file_service.bind(session, payload.attachment_ids, user=user, org_id=recipient.org_id,
                scene_code=SCENE_HOMEWORK, business_type_code=BUSINESS_TYPE, business_id=submission.id)
            if correction and correction.resubmission_id is None:
                correction.resubmission_id = submission.id
                correction.updated_by, correction.updated_at = user.user_id, utc_now()
                await repo.save(session, correction)
            recipient.status_code, recipient.updated_by, recipient.updated_at = "submitted", user.user_id, utc_now()
            await repo.save(session, recipient)
            class_id, org_id, submission_id = task.class_id, task.org_id, submission.id
        result = {"submitted": True}
        if payload.upload_to_knowledge and "knowledge" in user.enabled_plugin_keys:
            # 作业先提交，存储或知识库故障不影响学生交作业。
            try:
                from app.modules.knowledge.governance import archive_owner_attachments
                result["knowledge_sync"] = await archive_owner_attachments(user,
                    owner_key="education.class", owner_entity_id=class_id, org_id=org_id,
                    source_scene=SCENE_HOMEWORK, source_type=BUSINESS_TYPE,
                    source_id=submission_id, file_ids=payload.attachment_ids)
            except Exception as error:
                logger.warning("Homework knowledge sync failed (%s): %s", submission_id, type(error).__name__)
                result["knowledge_sync"] = {"archived": 0, "drafts": 0, "failed": len(payload.attachment_ids)}
        return result

    async def _review_context(self, session, submission_id, user):
        identity = await repo.submission(session, parse_uuid(submission_id, "作业提交"))
        if identity is None:
            raise AppException("作业提交不存在或无权访问", 404)
        reference = await repo.recipient(session, identity.recipient_id)
        task = await repo.task(session, reference.task_id, user, True, lock=True, permission=PERM_REVIEW)
        if task is None:
            raise AppException("作业提交不存在或无权访问", 404)
        recipient = await repo.recipient(session, reference.id, lock=True)
        latest = (await repo.latest_submissions(session, [recipient.id])).get(recipient.id)
        if latest is None or latest.id != identity.id:
            raise AppException("只能处理学生最新提交的作业版本", 409)
        submission = await repo.submission(session, identity.id, lock=True)
        return task, recipient, submission

    async def review(self, submission_id, payload, user):
        async with get_session_context() as session, session.begin():
            task, recipient, submission = await self._review_context(session, submission_id, user)
            policy = (await repo.policies(session, [task.id])).get(task.id)
            corrections = await repo.corrections(session, [recipient.id], latest_only=True)
            if policy and corrections and corrections[-1].resubmission_id is None:
                raise AppException("该版本已退回，请等待学生重交后复核", 409)
            comment, score = payload.comment.strip(), payload.score_level_code.strip() if payload.score_level_code else None
            if not comment:
                raise AppException("请填写批语", 422)
            if policy and submission.reviewed_at:
                if submission.teacher_comment == comment and submission.score_level_code == score:
                    return {"reviewed": True}
                raise AppException("已批阅意见保留历史，请退回形成新版本后再复核", 409)
            submission.teacher_comment, submission.score_level_code = comment, score
            submission.reviewed_at, submission.reviewed_by = utc_now(), user.user_id
            submission.updated_at, submission.updated_by = utc_now(), user.user_id
            recipient.status_code, recipient.updated_by, recipient.updated_at = "reviewed", user.user_id, utc_now()
            await repo.save(session, submission, recipient)
        return {"reviewed": True}

    async def close_task(self, task_id, user):
        if PERM_MANAGE not in user.permissions:
            raise AppException("没有关闭作业收集的权限", 403)
        async with get_session_context() as session, session.begin():
            task = await repo.task(session, parse_uuid(task_id, "作业任务"), user, True,
                                   lock=True, permission=PERM_MANAGE)
            if task is None:
                raise AppException("任务不存在或无权关闭", 404)
            if task.status_code != "closed":
                task.status_code, task.updated_by, task.updated_at = "closed", user.user_id, utc_now()
                await repo.save(session, task)
        return {"closed": True}

    async def enable_corrections(self, task_id, payload, user):
        async with get_session_context() as session, session.begin():
            task = await repo.task(session, parse_uuid(task_id, "作业任务"), user, True, lock=True, permission=PERM_MANAGE)
            if task is None:
                raise AppException("任务不存在或无权启用订正", 404)
            policy = (await repo.policies(session, [task.id])).get(task.id)
            if policy and policy.correction_hours != payload.correction_hours:
                raise AppException("已启用的订正规则不能覆盖；每轮可单独指定期限", 409)
            if policy is None:
                await repo.add(session, EduHomeworkPolicy(org_id=task.org_id, task_id=task.id,
                    correction_hours=payload.correction_hours, created_by=user.user_id, updated_by=user.user_id))
        return {"correction_enabled": True}

    async def return_for_correction(self, submission_id, payload, user):
        async with get_session_context() as session, session.begin():
            task, recipient, submission = await self._review_context(session, submission_id, user)
            policy = (await repo.policies(session, [task.id])).get(task.id)
            if policy is None:
                raise AppException("该任务仍使用旧规则，请先显式启用订正流程", 409)
            if task.status_code != "published":
                raise AppException("任务已关闭，不能退回", 409)
            rounds = await repo.corrections(session, [recipient.id], latest_only=True)
            existing = next((row for row in rounds if row.submission_id == submission.id), None)
            deadline = to_local_datetime(payload.deadline_at) if payload.deadline_at else None
            if existing:
                if existing.reason != payload.reason or (deadline is not None and deadline != existing.deadline_at):
                    raise AppException("该版本已有退回记录，不能覆盖原因或期限", 409)
                correction = existing  # Same source/payload retry is idempotent.
            else:
                deadline = deadline or utc_now() + timedelta(hours=policy.correction_hours)
                if deadline <= utc_now():
                    raise AppException("订正截止时间必须晚于当前时间", 422)
                correction = EduHomeworkCorrection(org_id=recipient.org_id, recipient_id=recipient.id,
                    submission_id=submission.id, round_no=rounds[-1].round_no+1 if rounds else 1, reason=payload.reason,
                    deadline_at=deadline, returned_at=utc_now(), returned_by=user.user_id,
                    created_by=user.user_id, updated_by=user.user_id)
                await repo.add(session, correction)
                recipient.status_code, recipient.updated_by, recipient.updated_at = "submitted", user.user_id, utc_now()
                await repo.save(session, recipient)
            await self._register_correction_notice(session, task, recipient, correction, user)
            return self._correction_item(correction)

    async def _register_correction_notice(self, session, task, recipient, correction, user):
        if correction.notice_registered_at:
            return
        targets = await repo.notice_users(session, recipient)
        if not targets:
            return  # Persisted correction remains visibly pending; manual retry is available.
        result = await notify(session, scene_code="education.homework.correction", business_type="education_homework",
            business_id=correction.id, event_key=f"education.homework.correction:{correction.id}", org_id=task.org_id,
            payload={"title": f"作业需订正：{task.title}", "content": f"教师已退回第{correction.round_no}轮订正，请查看原因和期限。",
                     "redirect_url": f"/education/homework-collection?task_id={task.id}"},
            recipients={"students": targets}, created_by=user.user_id)
        if result is not None and getattr(result, "notification_id", None):
            correction.notice_registered_at = utc_now()
            await repo.save(session, correction)

    async def retry_correction_notice(self, correction_id, user):
        async with get_session_context() as session, session.begin():
            correction = await repo.correction(session, parse_uuid(correction_id, "订正轮次"))
            if correction is None:
                raise AppException("订正轮次不存在或无权访问", 404)
            recipient = await repo.recipient(session, correction.recipient_id)
            task = await repo.task(session, recipient.task_id, user, True, lock=True, permission=PERM_REVIEW)
            if task is None:
                raise AppException("订正轮次不存在或无权访问", 404)
            await repo.recipient(session, recipient.id, lock=True)
            await self._register_correction_notice(session, task, recipient, correction, user)
            return {"notice_pending": correction.notice_registered_at is None}

    async def history(self, recipient_id, params, user):
        async with get_session_context() as session:
            recipient = await repo.recipient(session, parse_uuid(recipient_id, "学生任务"), None if self._teacher_view(user) else user)
            if recipient is None:
                raise AppException("学生任务不存在或无权查看", 404)
            task = await repo.task(session, recipient.task_id, user, self._teacher_view(user), permission=PERM_LIST)
            if task is None:
                raise AppException("学生任务不存在或无权查看", 404)
            rows, total = await repo.history(session, recipient.id, params.page, params.page_size)
            files = await file_service.items_for_business(session, BUSINESS_TYPE, [row.id for row in rows], scene_code=SCENE_HOMEWORK)
            rounds = await repo.corrections(session, [recipient.id], submission_ids=[row.id for row in rows])
            resubmissions = await repo.submissions_by_ids(session, [row.resubmission_id for row in rounds if row.resubmission_id])
            corrections = [self._correction_item(row, resubmissions.get(row.resubmission_id)) for row in rounds]
            return {"list": [self._recipient_item(recipient, row, files.get(row.id, []))["submission"] for row in rows],
                    "total": total, "page": params.page, "page_size": params.page_size, "corrections": corrections}

    async def statistics(self, params, user):
        permission = PERM_REVIEW if PERM_REVIEW in user.permissions else PERM_MANAGE
        if permission not in user.permissions:
            raise AppException("无权查看作业统计", 403)
        async with get_session_context() as session:
            rows, total = await repo.statistics(session, params, user, permission)
            return {"list": [{**row, "group_id": str(row["group_id"])} for row in rows],
                    "total": total, "page": params.page, "page_size": params.page_size}

    async def set_sampled(self, recipient_id, sampled, user):
        async with get_session_context() as session, session.begin():
            recipient = await repo.recipient(session, parse_uuid(recipient_id, "学生任务"), None, lock=True)
            if not recipient:
                raise AppException("学生任务不存在", 404)
            task = await repo.task(session, recipient.task_id, user, True)
            if not task:
                raise AppException("无权操作该任务", 403)
            recipient.is_sampled = sampled
            recipient.updated_by = user.user_id
            await repo.save(session, recipient)
        return {"is_sampled": sampled}


homework_service = HomeworkService()


async def _can_read_homework_file(session, user, submission_id: UUID) -> bool:
    if PERM_DOWNLOAD not in user.permissions:
        return False
    submission = await repo.submission(session, submission_id)
    if not submission:
        return False
    recipient = await repo.recipient(session, submission.recipient_id)
    if not recipient:
        return False
    return bool(await repo.task(session, recipient.task_id, user, HomeworkService._teacher_view(user), permission=PERM_DOWNLOAD))


register_file_access(BUSINESS_TYPE, _can_read_homework_file)
