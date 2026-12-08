"""教师授课满意度调查：创建、发布、截止、催办、学生填写（实名 / 匿名）、统计与导出。"""

from __future__ import annotations

from datetime import date
from typing import Any
from uuid import UUID

from fastapi import status

from app.auth.schemas import AuthenticatedUser
from app.auth.scope_filters import ensure_org_access, scoped_conditions
from app.core.exceptions import AppException
from app.framework.datetime_local import format_display_datetime, format_picker_datetime, local_now, parse_datetime_input
from app.framework.db.session import get_session_context

from .evaluation_support import has_permission, notify, parse_uuid
from .satisfaction_models import EduSurvey, EduSurveyAnswer, EduSurveyItem, EduSurveyParticipant, EduSurveySubmission
from .satisfaction_repository import SUBMIT_ACTION, repository
from .satisfaction_schemas import RATING_LABELS, SubmissionCreate, SurveyCreate, SurveyItemWrite, SurveyListQuery

PERM_MANAGE = "education:satisfaction:manage"
PERM_VIEW = "education:satisfaction:view"
PERM_EXPORT = "education:satisfaction:export"
PERM_FORCE_DELETE = "education:satisfaction:force-delete"
PERM_RESPOND = "education:satisfaction:respond"

STATUS_LABELS = {"draft": "草稿", "published": "进行中", "closed": "已结束", "cancelled": "已取消"}
IDENTITY_LABELS = {"real_name": "实名", "anonymous": "匿名"}
REDIRECT = "/pages/satisfaction/index"


def _today() -> date:
    return local_now().date()


def _month(value: date) -> str:
    return value.strftime("%Y-%m")


def _item_statistics(items: list[Any], answers: list[Any]) -> list[dict[str, Any]]:
    grouped: dict[UUID, list[Any]] = {item.id: [] for item in items}
    for answer in answers:
        if answer.item_id in grouped:
            grouped[answer.item_id].append(answer)
    result = []
    for item in items:
        counts = {key: 0 for key in RATING_LABELS}
        explanations = []
        for answer in grouped[item.id]:
            counts[answer.rating_code] = counts.get(answer.rating_code, 0) + 1
            if (answer.explanation or "").strip():
                explanations.append(answer.explanation.strip())
        total = len(grouped[item.id])
        positive = counts["very_satisfied"] + counts["satisfied"]
        result.append(
            {
                "item_id": str(item.id),
                "course_id": str(item.course_id),
                "course_name": item.course_name_snapshot,
                "teacher_id": str(item.teacher_id),
                "teacher_name": item.teacher_name_snapshot,
                "sort_no": item.sort_no,
                "counts": counts,
                "total": total,
                "satisfaction_rate": round(positive * 100 / total, 1) if total else 0,
                "explanations": explanations,
            }
        )
    return result


class SatisfactionService:
    async def _close_expired(self, session) -> None:
        await repository.close_expired(session, local_now())

    # ───────── 选项 ─────────
    async def options(self, user: AuthenticatedUser) -> dict[str, Any]:
        from .models import EduClass

        async with get_session_context() as session:
            data = await repository.options(session, scoped_conditions(EduClass, user, PERM_MANAGE), _today())
        return {
            "classes": [{"value": str(row.id), "label": row.class_name, "class_no": row.class_no, "student_count": count} for row, count in data["classes"]],
            "teachers": [{"value": str(row.id), "label": name or row.teacher_no, "teacher_no": row.teacher_no} for row, name in data["teachers"]],
            "courses": [{"value": str(row.id), "label": row.course_name, "course_no": row.course_no} for row in data["courses"]],
            "majors": [{"value": str(row.id), "label": row.major_name, "major_no": row.major_no} for row in data["majors"]],
        }

    async def offering_items(self, class_id: str, user: AuthenticatedUser) -> list[dict[str, Any]]:
        del user
        async with get_session_context() as session:
            rows = await repository.offering_items(session, parse_uuid(class_id, "班级ID"))
            teachers = await repository.teachers(session, [teacher_id for _, teacher_id in rows])
        return [
            {
                "course_id": str(course.id),
                "course_name": course.course_name,
                "teacher_id": str(teacher_id),
                "teacher_name": teachers.get(teacher_id, {}).get("name"),
                "sort_no": index,
            }
            for index, (course, teacher_id) in enumerate(rows, 1)
        ]

    # ───────── 维护 ─────────
    async def _build_items(self, session, payload: SurveyCreate, org_id: UUID, user: AuthenticatedUser) -> list[EduSurveyItem]:
        specs = payload.items
        if not specs:
            generated = await repository.offering_items(session, payload.class_id)
            specs = [SurveyItemWrite(course_id=course.id, teacher_id=teacher_id, sort_no=index) for index, (course, teacher_id) in enumerate(generated, 1)]
        if not specs:
            raise AppException("该班级当前学期没有可用于调查的课程教师")
        pairs = [(item.course_id, item.teacher_id) for item in specs]
        mapping = await repository.course_teacher_pairs(session, pairs)
        if len(mapping) != len(set(pairs)):
            raise AppException("调查中包含无效的课程或教师")
        rows = []
        for index, spec in enumerate(specs, 1):
            course, teacher = mapping[(spec.course_id, spec.teacher_id)]
            rows.append(
                EduSurveyItem(
                    org_id=org_id,
                    course_id=course.id,
                    teacher_id=spec.teacher_id,
                    course_name_snapshot=course.course_name,
                    teacher_name_snapshot=teacher["name"],
                    sort_no=spec.sort_no or index,
                    created_by=user.user_id,
                    updated_by=user.user_id,
                )
            )
        return rows

    @staticmethod
    def _deadline(payload: SurveyCreate):
        deadline_at = parse_datetime_input(payload.deadline_at)
        if deadline_at is None or deadline_at <= local_now():
            raise AppException("截止时间必须晚于当前时间")
        return deadline_at

    async def create(self, payload: SurveyCreate, user: AuthenticatedUser) -> dict[str, Any]:
        deadline_at = self._deadline(payload)
        async with get_session_context() as session:
            class_row = await repository.get_class(session, payload.class_id)
            if class_row is None:
                raise AppException("班级不存在")
            org_id = ensure_org_access(user, class_row.org_id, PERM_MANAGE)
            if await repository.survey_exists(session, org_id, payload.month_start_date, class_row.id):
                raise AppException("该班级本月已经创建过满意度调查", status_code=409)
            items = await self._build_items(session, payload, org_id, user)
            survey = await repository.add(
                session,
                EduSurvey(
                    org_id=org_id,
                    month_start_date=payload.month_start_date,
                    class_id=class_row.id,
                    title=(payload.title or "").strip() or f"{class_row.class_name}学生满意度调查表",
                    deadline_at=deadline_at,
                    status_code="draft",
                    reminder_count=0,
                    created_by=user.user_id,
                    updated_by=user.user_id,
                ),
            )
            await repository.replace_items(session, survey.id, items)
            await repository.add_audit(session, org_id=org_id, actor_user_id=user.user_id, action_code="create", content="创建满意度调查", target_id=survey.id)
            await session.commit()
            return await self._detail(session, survey)

    async def _managed_survey(self, session, survey_id: str, user: AuthenticatedUser, *, for_update: bool = True) -> EduSurvey:
        survey = await repository.get_survey(session, parse_uuid(survey_id, "调查ID"), for_update=for_update)
        if survey is None:
            raise AppException("调查不存在", status_code=404)
        ensure_org_access(user, survey.org_id, PERM_MANAGE)
        return survey

    async def update(self, survey_id: str, payload: SurveyCreate, user: AuthenticatedUser) -> dict[str, Any]:
        deadline_at = self._deadline(payload)
        async with get_session_context() as session:
            survey = await self._managed_survey(session, survey_id, user)
            if survey.status_code != "draft":
                raise AppException("只有草稿调查可以修改")
            class_row = await repository.get_class(session, payload.class_id)
            if class_row is None:
                raise AppException("班级不存在")
            if await repository.survey_exists(session, survey.org_id, payload.month_start_date, class_row.id, exclude_id=survey.id):
                raise AppException("该班级本月已经创建过满意度调查", status_code=409)
            items = await self._build_items(session, payload, survey.org_id, user)
            await repository.replace_items(session, survey.id, items)
            survey = await repository.update(
                session,
                survey,
                {
                    "month_start_date": payload.month_start_date,
                    "class_id": class_row.id,
                    "title": (payload.title or "").strip() or f"{class_row.class_name}学生满意度调查表",
                    "deadline_at": deadline_at,
                    "updated_by": user.user_id,
                },
            )
            await session.commit()
            return await self._detail(session, survey)

    async def delete(self, survey_id: str, user: AuthenticatedUser, *, force: bool = False) -> dict[str, bool]:
        async with get_session_context() as session:
            survey = await self._managed_survey(session, survey_id, user)
            if survey.status_code != "draft":
                if not force:
                    raise AppException("只有草稿调查可以删除", status_code=409)
                if not has_permission(user, PERM_FORCE_DELETE):
                    raise AppException("没有删除历史调查的权限", status_code=status.HTTP_403_FORBIDDEN)
                if survey.status_code not in {"closed", "cancelled"}:
                    raise AppException("进行中的调查请先截止后再删除", status_code=409)
            await repository.add_audit(
                session, org_id=survey.org_id, actor_user_id=user.user_id, action_code="delete", content=f"删除满意度调查：{survey.title}", target_id=survey.id
            )
            await repository.delete_survey(session, survey, user.user_id, hard=survey.status_code == "draft")
            await session.commit()
        return {"deleted": True}

    # ───────── 查询 ─────────
    async def list(self, params: SurveyListQuery, user: AuthenticatedUser) -> dict[str, Any]:
        async with get_session_context() as session:
            await self._close_expired(session)
            rows, total = await repository.list_surveys(session, params, scoped_conditions(EduSurvey, user, PERM_MANAGE))
            ids = [survey.id for survey, _ in rows]
            submitted = await repository.submission_counts(session, ids)
            participants = await repository.participant_counts(session, ids)
            items = []
            for survey, class_row in rows:
                student_count = participants.get(survey.id) or len(await repository.class_student_ids(session, class_row.id, _today()))
                items.append(self._summary(survey, class_row, submitted.get(survey.id, 0), student_count))
            await session.commit()
        return {"list": items, "total": total, "page": params.page, "page_size": params.page_size}

    @staticmethod
    def _summary(survey: EduSurvey, class_row, submitted_count: int, student_count: int) -> dict[str, Any]:
        return {
            "id": str(survey.id),
            "org_id": str(survey.org_id),
            "title": survey.title,
            "month_start_date": survey.month_start_date.isoformat(),
            "month": _month(survey.month_start_date),
            "class_id": str(survey.class_id),
            "class_no": class_row.class_no if class_row else None,
            "class_name": class_row.class_name if class_row else None,
            "deadline_at": format_display_datetime(survey.deadline_at),
            "deadline_at_value": format_picker_datetime(survey.deadline_at),
            "status_code": survey.status_code,
            "status_label": STATUS_LABELS.get(survey.status_code, survey.status_code),
            "published_at": format_display_datetime(survey.published_at),
            "closed_at": format_display_datetime(survey.closed_at),
            "submitted_count": submitted_count,
            "student_count": student_count,
            "completion_rate": round(submitted_count * 100 / student_count, 1) if student_count else 0,
            "reminder_count": survey.reminder_count or 0,
            "last_reminded_at": format_display_datetime(survey.last_reminded_at),
        }

    async def _detail(self, session, survey: EduSurvey, *, include_responses: bool = True) -> dict[str, Any]:
        class_row = await repository.get_class(session, survey.class_id)
        items = await repository.list_items(session, survey.id)
        submissions = await repository.submissions(session, survey.id)
        answers = await repository.answers(session, [row.id for row in submissions])
        participants = await repository.participants(session, survey.id)
        student_count = len(participants) or len(await repository.class_student_ids(session, survey.class_id, _today()))
        data = self._summary(survey, class_row, len(submissions), student_count)
        data["items"] = _item_statistics(items, answers)
        if include_responses:
            item_map = {item.id: item for item in items}
            by_submission: dict[UUID, list[EduSurveyAnswer]] = {}
            for answer in answers:
                by_submission.setdefault(answer.submission_id, []).append(answer)
            respondents = await self._respondents(session, [row.respondent_user_id for row in submissions if row.respondent_user_id])
            data["responses"] = [
                {
                    "id": str(row.id),
                    "student_no": respondents.get(row.respondent_user_id, {}).get("student_no") if row.respondent_user_id else None,
                    "student_name": respondents.get(row.respondent_user_id, {}).get("name", "未知学生") if row.respondent_user_id else "历史匿名答卷（未保存提交人）",
                    "identity_mode_code": row.identity_mode_code,
                    "identity_mode_label": IDENTITY_LABELS.get(row.identity_mode_code, row.identity_mode_code),
                    "submitted_at": format_display_datetime(row.submitted_at),
                    "answers": [
                        {
                            "item_id": str(answer.item_id),
                            "course_name": item_map[answer.item_id].course_name_snapshot,
                            "teacher_name": item_map[answer.item_id].teacher_name_snapshot,
                            "rating_code": answer.rating_code,
                            "rating_label": RATING_LABELS.get(answer.rating_code, answer.rating_code),
                            "explanation": answer.explanation,
                        }
                        for answer in by_submission.get(row.id, [])
                        if answer.item_id in item_map
                    ],
                }
                for row in submissions
            ]
        return data

    async def _respondents(self, session, user_ids: list[UUID]) -> dict[UUID, dict[str, Any]]:
        names = await repository.user_names(session, user_ids)
        student_nos = await repository.student_nos_of_users(session, user_ids)
        return {user_id: {"name": names.get(user_id), "student_no": student_nos.get(user_id)} for user_id in user_ids}

    async def detail(self, survey_id: str, user: AuthenticatedUser) -> dict[str, Any]:
        async with get_session_context() as session:
            await self._close_expired(session)
            survey = await repository.get_survey(session, parse_uuid(survey_id, "调查ID"), scoped_conditions(EduSurvey, user, PERM_MANAGE))
            if survey is None:
                raise AppException("调查不存在", status_code=404)
            result = await self._detail(session, survey)
            await session.commit()
            return result

    async def export_bundle(self, survey_id: str, user: AuthenticatedUser) -> dict[str, Any]:
        async with get_session_context() as session:
            survey = await repository.get_survey(session, parse_uuid(survey_id, "调查ID"), scoped_conditions(EduSurvey, user, PERM_EXPORT))
            if survey is None:
                raise AppException("调查不存在", status_code=404)
            return await self._detail(session, survey)

    # ───────── 发布 / 截止 / 催办 ─────────
    async def _student_user_ids(self, session, student_ids: list[UUID]) -> list[UUID]:
        rows = await repository.student_rows(session, student_ids)
        return [item["user_id"] for item in rows.values() if item.get("user_id")]

    async def publish(self, survey_id: str, user: AuthenticatedUser) -> dict[str, Any]:
        async with get_session_context() as session:
            survey = await self._managed_survey(session, survey_id, user)
            if survey.status_code != "draft":
                raise AppException("只有草稿调查可以发布")
            now = local_now()
            if survey.deadline_at is None or survey.deadline_at <= now:
                raise AppException("截止时间已过，请先修改截止时间")
            if not await repository.list_items(session, survey.id):
                raise AppException("调查至少需要一项课程教师")
            student_ids = await repository.class_student_ids(session, survey.class_id, now.date())
            if not student_ids:
                raise AppException("该班级没有在班学生，不能发布调查", status_code=409)
            for student_id in student_ids:
                session.add(EduSurveyParticipant(org_id=survey.org_id, survey_id=survey.id, student_id=student_id, created_by=user.user_id, updated_by=user.user_id))
            survey = await repository.update(session, survey, {"status_code": "published", "published_at": now, "updated_by": user.user_id})
            await repository.add_audit(session, org_id=survey.org_id, actor_user_id=user.user_id, action_code="update", content="发布满意度调查", target_id=survey.id)
            await notify(
                session,
                scene_code="education.satisfaction",
                business_type="education_satisfaction",
                business_id=survey.id,
                event_key=f"education.satisfaction:{survey.id}:publish",
                org_id=survey.org_id,
                payload={
                    "title": "教师满意度调查已发布",
                    "content": f"{survey.title}已发布，请于{format_display_datetime(survey.deadline_at)}前完成。",
                    "redirect_url": REDIRECT,
                },
                recipients={"students": await self._student_user_ids(session, student_ids)},
            )
            await session.commit()
            return await self._detail(session, survey)

    async def close(self, survey_id: str, user: AuthenticatedUser) -> dict[str, Any]:
        async with get_session_context() as session:
            survey = await self._managed_survey(session, survey_id, user)
            if survey.status_code != "published":
                raise AppException("只有进行中的调查可以截止")
            survey = await repository.update(session, survey, {"status_code": "closed", "closed_at": local_now(), "updated_by": user.user_id})
            await session.commit()
            return await self._detail(session, survey)

    async def remind(self, survey_id: str, user: AuthenticatedUser) -> dict[str, Any]:
        async with get_session_context() as session:
            survey = await self._managed_survey(session, survey_id, user)
            now = local_now()
            if survey.status_code != "published" or survey.deadline_at is None or survey.deadline_at <= now:
                raise AppException("只有进行中的调查可以催办")
            participants = await repository.participants(session, survey.id)
            students = await repository.student_rows(session, [row.student_id for row in participants])
            submitted = await repository.submitted_user_ids(session, survey.id)
            pending: list[UUID] = []
            for row in participants:
                user_id = students.get(row.student_id, {}).get("user_id")
                if user_id and user_id not in submitted:
                    pending.append(user_id)
                    await repository.update(session, row, {"last_notified_at": now, "updated_by": user.user_id})
            next_count = int(survey.reminder_count or 0) + 1
            result = await notify(
                session,
                scene_code="education.satisfaction",
                business_type="education_satisfaction",
                business_id=survey.id,
                event_key=f"education.satisfaction:{survey.id}:remind:{next_count}",
                org_id=survey.org_id,
                payload={
                    "title": "教师满意度调查待填写",
                    "content": f"{survey.title}将于{format_display_datetime(survey.deadline_at)}截止，请及时提交。",
                    "redirect_url": REDIRECT,
                },
                recipients={"students": pending},
            )
            await repository.update(session, survey, {"reminder_count": next_count, "last_reminded_at": now, "updated_by": user.user_id})
            await session.commit()
        return {"recipient_count": getattr(result, "recipient_count", len(pending)) if result else len(pending), "pending_count": len(pending)}

    # ───────── 学生填写（按学生身份，不按角色） ─────────
    async def _student_context(self, session, user: AuthenticatedUser, class_no: str | None):
        students = await repository.students_of_party(session, user.party_id)
        if not students:
            raise AppException("仅学生可以填写满意度调查", status_code=status.HTTP_403_FORBIDDEN)
        today = _today()
        class_ids = await repository.current_class_ids_of_students(session, [row.id for row in students], today)
        if class_no:
            class_row = await repository.class_by_no(session, class_no.strip())
            if class_row is None or class_row.id not in class_ids:
                raise AppException("当前学生账号不属于该班级", status_code=status.HTTP_403_FORBIDDEN)
            class_ids = [class_row.id]
        return students, class_ids

    async def mobile_list(self, class_no: str | None, user: AuthenticatedUser) -> dict[str, Any]:
        async with get_session_context() as session:
            await self._close_expired(session)
            students, class_ids = await self._student_context(session, user, class_no)
            rows = await repository.mobile_surveys(session, class_ids)
            result = []
            now = local_now()
            for survey, class_row, item_count in rows:
                submitted = user.user_id in await repository.submitted_user_ids(session, survey.id)
                if survey.status_code == "published" and not submitted:
                    for student in students:
                        participant = await repository.participant(session, survey.id, student.id)
                        if participant is not None and participant.first_seen_at is None:
                            await repository.update(session, participant, {"first_seen_at": now})
                result.append(
                    {
                        "id": str(survey.id),
                        "title": survey.title,
                        "month": _month(survey.month_start_date),
                        "class_name": class_row.class_name,
                        "deadline_at": format_display_datetime(survey.deadline_at),
                        "status_code": survey.status_code,
                        "item_count": item_count,
                        "submitted": submitted,
                    }
                )
            await session.commit()
        return {"list": result}

    async def _student_survey(self, session, survey_id: str, user: AuthenticatedUser, class_no: str | None):
        students, class_ids = await self._student_context(session, user, class_no)
        survey = await repository.get_survey(session, parse_uuid(survey_id, "调查ID"))
        if survey is None or survey.class_id not in class_ids:
            raise AppException("调查不存在", status_code=404)
        return survey, students

    async def mobile_detail(self, survey_id: str, class_no: str | None, user: AuthenticatedUser) -> dict[str, Any]:
        async with get_session_context() as session:
            await self._close_expired(session)
            survey, _ = await self._student_survey(session, survey_id, user, class_no)
            if user.user_id in await repository.submitted_user_ids(session, survey.id):
                raise AppException("你已提交过本月调查，答案不能查看或修改", status_code=409)
            class_row = await repository.get_class(session, survey.class_id)
            items = await repository.list_items(session, survey.id)
            await session.commit()
        return {
            "id": str(survey.id),
            "title": survey.title,
            "month": _month(survey.month_start_date),
            "class_name": class_row.class_name if class_row else None,
            "deadline_at": format_display_datetime(survey.deadline_at),
            "status_code": survey.status_code,
            "submitted": False,
            "items": [{"id": str(item.id), "course_name": item.course_name_snapshot, "teacher_name": item.teacher_name_snapshot} for item in items],
        }

    async def submit(self, survey_id: str, class_no: str | None, payload: SubmissionCreate, user: AuthenticatedUser) -> dict[str, Any]:
        async with get_session_context() as session:
            await self._close_expired(session)
            survey, students = await self._student_survey(session, survey_id, user, class_no)
            survey = await repository.get_survey(session, survey.id, for_update=True)
            now = local_now()
            if survey.status_code != "published" or survey.deadline_at is None or survey.deadline_at <= now:
                raise AppException("调查已截止，不能提交")
            participant = None
            for student in students:
                participant = await repository.participant(session, survey.id, student.id, for_update=True)
                if participant:
                    break
            if participant is None:
                raise AppException("你不在本次调查的参与名单中", status_code=status.HTTP_403_FORBIDDEN)
            if user.user_id in await repository.submitted_user_ids(session, survey.id):
                raise AppException("你已提交过本月调查，不能重复提交", status_code=409)
            items = await repository.list_items(session, survey.id)
            if {answer.item_id for answer in payload.answers} != {item.id for item in items}:
                raise AppException("请完成全部课程教师评价后再提交")
            submission = EduSurveySubmission(
                org_id=survey.org_id,
                survey_id=survey.id,
                respondent_user_id=user.user_id,
                identity_mode_code=payload.identity_mode_code,
                submitted_at=now,
                created_by=user.user_id,
            )
            answers = [
                EduSurveyAnswer(
                    org_id=survey.org_id,
                    item_id=answer.item_id,
                    rating_code=answer.rating_code,
                    explanation=(answer.explanation or "").strip() or None,
                    created_by=user.user_id,
                )
                for answer in payload.answers
            ]
            await repository.add_submission(session, submission, answers)
            # 记录参与情况用于防重复和催办；答卷关联仅由调查管理/导出授权接口读取，教师接口只返回汇总。
            await repository.add_audit(
                session, org_id=survey.org_id, actor_user_id=user.user_id, action_code=SUBMIT_ACTION, content="提交满意度调查", target_id=survey.id
            )
            await session.commit()
        return {"submitted": True, "submitted_at": format_display_datetime(now)}

    # ───────── 教师查看本人结果 ─────────
    async def teacher_summary(self, user: AuthenticatedUser) -> dict[str, Any]:
        async with get_session_context() as session:
            await self._close_expired(session)
            teacher = await repository.current_teacher(session, user)
            if teacher is None:
                raise AppException("当前账号没有教师身份")
            teacher_info = (await repository.teachers(session, [teacher.id])).get(teacher.id, {})
            rows = []
            for survey in await repository.teacher_closed_surveys(session, [teacher.id]):
                class_row = await repository.get_class(session, survey.class_id)
                items = [item for item in await repository.list_items(session, survey.id) if item.teacher_id == teacher.id]
                submissions = await repository.submissions(session, survey.id)
                stats = _item_statistics(items, await repository.answers(session, [row.id for row in submissions]))
                for item in stats:
                    item.pop("explanations", None)
                rows.append(
                    {
                        "survey_id": str(survey.id),
                        "title": survey.title,
                        "month": _month(survey.month_start_date),
                        "class_name": class_row.class_name if class_row else None,
                        "closed_at": format_display_datetime(survey.closed_at or survey.deadline_at),
                        "items": stats,
                    }
                )
            await session.commit()
        return {"teacher": {"id": str(teacher.id), "name": teacher_info.get("name"), "teacher_no": teacher.teacher_no}, "list": rows}


satisfaction_service = SatisfactionService()

__all__ = ["PERM_RESPOND", "STATUS_LABELS", "_item_statistics", "satisfaction_service"]
