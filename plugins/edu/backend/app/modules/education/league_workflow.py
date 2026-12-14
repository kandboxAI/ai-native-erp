"""学生入团申请审批、材料和谈话待办。"""
from calendar import monthrange
import logging
from types import SimpleNamespace
from urllib.parse import urlencode

from app.core.exceptions import AppException
from app.framework.datetime_local import local_now
from app.framework.db.models import utc_now
from app.framework.db.session import get_session_context
from app.modules.file.service import register_file_access, register_file_scene, service as files
from app.modules.student_leave.repository import repository as students
from app.modules.todo import lifecycle_service as lifecycle, service as todos
from app.modules.todo.registry import TodoType
from app.modules.workflow.integration.registry import (
    BusinessOwnerDef, WorkflowBusinessAdapter, register_business_adapter, register_business_hooks,
)
from app.modules.workflow.runtime.service import workflow_runtime_service

from . import league_repository as repo
from .models import EduStuLeagueApplication

BUSINESS = "student_league"
TALK = "团委谈心谈话"
TODO = "education.league_interview"
REGISTRATION_TODO = "education.league_registration"
VOLUNTEER_TODO = "education.league_volunteer"
APPLICATION_SCENE = "league_application"
APPLICATION_CONFIRMATION = "我已确认上交入团申请书，发起入团申请。"
logger = logging.getLogger(__name__)

register_file_scene(APPLICATION_SCENE, kinds={"image", "document"}, max_bytes=10 * 1024 * 1024)


async def class_for(session, application):
    return await students.current_class(session, application.student_id)


async def head_teachers(session, application_id):
    application = await repo.application_by_id(session, application_id)
    cls = await class_for(session, application) if application else None
    return await students.head_teacher_user_ids(session, cls.id) if cls and cls.org_id == application.org_id else []


async def committee_approvers(session, application_id):
    """团委是审批候选身份；工作流仍校验实际办理权限和组织范围。"""
    application = await repo.application_by_id(session, application_id)
    if not application:
        return []
    return list(await repo.registration_role_users(session, application.org_id))


async def update_status(ctx, status):
    application = await repo.application_by_id(ctx.session, ctx.business_id, lock=True)
    if not application:
        raise AppException("入团申请不存在", 404)
    application.wf_instance_id = ctx.instance_id
    application.status_code = status
    ctx.session.add(application)


def can_start_application(application):
    return application.status_code in {"not_applied", "rejected"} or (
        application.status_code == "application_submitted" and application.wf_instance_id is None
    )


async def started(ctx):
    application = await repo.application_by_id(ctx.session, ctx.business_id, lock=True)
    if (not application or not ctx.current_user or application.org_id != ctx.org_id
            or not can_start_application(application)
            or not await repo.own_student(ctx.session, application.student_id, ctx.current_user)):
        raise AppException("只能提交本人尚未审批的入团申请", 403)
    if application.application_text != APPLICATION_CONFIRMATION:
        raise AppException("请先确认已上交纸质入团申请书", 422)
    await update_status(ctx, "application_submitted")


async def approved(ctx):
    await update_status(ctx, "interview_pending")
    from .league_generation_service import enqueue_approved
    application = await repo.application_by_id(ctx.session, ctx.business_id)
    actor_id = getattr(getattr(ctx, 'current_user', None), 'user_id', None)
    await enqueue_approved(ctx.session, application, actor_id)
    student = await students.get_student(ctx.session, application.student_id)
    if not student or student.org_id != application.org_id:
        raise AppException("学生所属学校已变化，请联系团委", 409)
    await publish_interview(ctx.session, application, student, getattr(ctx, "current_user", None))
    await sync_volunteer(ctx.session, application, actor_id)


async def rejected(ctx):
    await update_status(ctx, "rejected")


async def can_read(session, user, application_id):
    application = await repo.application_by_id(session, application_id)
    if not application:
        return False
    if "student_league:mobile" in user.permissions:
        if await repo.own_student(session, application.student_id, user):
            return True
    if user.user_id in await head_teachers(session, application_id):
        return "workflow_task:detail" in user.permissions
    if {"student_league:approve", "student_league:register"}.intersection(user.permissions):
        from app.auth.scope_filters import org_column_scope_condition
        return await repo.application_in_scope(session, application_id, user, org_column_scope_condition)
    return False


register_file_access(BUSINESS, can_read)


async def workflow_access(session, application_id, user):
    return await can_read(session, user, application_id)


async def material_detail(session, application_id):
    application = await repo.application_by_id(session, application_id)
    if not application:
        return {"fields": [], "tables": []}
    student = await students.get_student(session, application.student_id)
    attachments = (await files.items_for_business(session, BUSINESS, [application.id], scene_code=APPLICATION_SCENE))[application.id]
    return {"fields": [
        {"label": "学号", "value": student.student_no if student else ""},
        {"label": "申请说明", "value": application.application_text or ""},
        *[{"label": "申请书附件", "value": file["file_name"], "file_id": file["id"],
           "file_url": file["url"], "file_kind": file["file_kind"]} for file in attachments],
    ], "tables": []}


async def materials(student_id, user):
    async with get_session_context() as session:
        application = await repo.application_for_student(session, student_id)
        if not application or not await can_read(session, user, application.id):
            raise AppException("入团申请不存在或无权查看", 404)
        attachments = (await files.items_for_business(session, BUSINESS, [application.id]))[application.id]
        return {"status": application.status_code, "application_text": application.application_text,
                "has_volunteer_registration": application.status_code in {"volunteer_submitted", "volunteer_received", "interview_completed", "joined"},
                "attachments": attachments,
                "interview_log_id": str(application.interview_log_id) if application.interview_log_id else None}


register_business_hooks(BUSINESS, {"started": started, "completed": approved, "rejected": rejected, "cancelled": rejected})
register_business_adapter(WorkflowBusinessAdapter(
    business_type_code=BUSINESS, label="入团申请", start_permission="student_league:mobile",
    record_model=EduStuLeagueApplication, detail=material_detail, detail_access=workflow_access,
    business_owners={
        "class_head_teacher": BusinessOwnerDef("class_head_teacher", "学生所在班级的班主任", head_teachers),
        "league_committee": BusinessOwnerDef("league_committee", "本组织团委工作人员", committee_approvers),
    },
))


async def submit(student_id, user):
    async with get_session_context() as session:
        student = await repo.own_student(session, student_id, user, lock=True)
        if not student or student.political_status in {"共青团员", "中共党员"}:
            raise AppException("仅本人且尚未入团的在籍学生可以提交", 403)
        application = await repo.application_for_student(session, student.id)
        if application and not can_start_application(application):
            raise AppException("当前阶段不能发起入团申请", 409)
        if application and application.org_id != student.org_id:
            raise AppException("学生所属学校已变化，请联系团委", 409)
        if not application:
            application = EduStuLeagueApplication(student_id=student.id, org_id=student.org_id,
                status_code="not_applied", created_by=user.user_id)
        application.application_text = APPLICATION_CONFIRMATION
        application.updated_by = user.user_id
        session.add(application)
        await session.flush()
        await workflow_runtime_service.start(business_type_code=BUSINESS, business_id=application.id,
            org_id=student.org_id, variables=None, current_user=user, session=session,
            previous_instance_id=application.wf_instance_id)
        await session.commit()
        return {"status": application.status_code}


async def confirm_volunteer(student_id, user):
    async with get_session_context() as session:
        student = await repo.own_student(session, student_id, user, lock=True)
        if not student or student.political_status in {"共青团员", "中共党员"}:
            raise AppException("仅本人且尚未入团的在籍学生可以确认志愿书", 403)
        application = await repo.application_for_student(session, student.id)
        if not application or application.org_id != student.org_id:
            raise AppException("当前没有可办理的入团申请", 409)
        if application.status_code in {"volunteer_submitted", "volunteer_received"}:
            return {"status": application.status_code}
        if application.status_code != "volunteer_pending" or not application.interview_log_id:
            raise AppException("须先完成团委谈心谈话，才能确认已上交志愿书", 409)
        await register_volunteer(session, application, student, user)
        await session.commit()
        return {"status": application.status_code}


async def register_volunteer(session, application, student, user):
    application.status_code = "volunteer_submitted"
    application.updated_at = utc_now()
    application.updated_by = user.user_id
    session.add(application)
    await session.flush()
    await sync_volunteer(session, application, user.user_id)
    await sync_registration(session, application.org_id, user.user_id)


async def sync_volunteer(session, application, actor_id):
    active = application.status_code == 'volunteer_pending' and bool(application.interview_log_id)
    recipients = set()
    if active:
        candidates = await repo.league_student_users(session, application)
        if candidates:
            for user_id, candidate in (await lifecycle.recipient_contexts(session, candidates)).items():
                if await repo.volunteer_visible(session, application.id, candidate):
                    recipients.add(user_id)
    await lifecycle.sync_source(session, type_key=VOLUNTEER_TODO, row=application, active=active,
        user_ids=recipients, title='上交并确认入团志愿书',
        summary='团委谈心谈话已完成，请将纸质志愿书交给团委后，在团员申请页面确认已上交。',
        actor_id=actor_id, arrived_at=utc_now())


async def volunteer_sources(session, user):
    if repo.MOBILE_DRAFT_PERMISSION not in user.permissions:
        return lifecycle.empty_sources()
    return repo.volunteer_sources(user)


async def present_volunteer(session, todo, user):
    if not await repo.volunteer_visible(session, todo.source_id, user):
        return None
    application = await repo.application_by_id(session, todo.source_id)
    return {'summary': '请将纸质入团志愿书交给团委后确认已上交。',
        'targets': {'miniapp': f'/pages/league-application/index?student_id={application.student_id}'},
        'open_miniapp_directly': True}


async def execute_volunteer(*args):
    raise AppException('请在团员申请页面确认已上交志愿书后完成待办', 409)


async def prepare_volunteer(session, user):
    if repo.MOBILE_DRAFT_PERMISSION not in user.permissions:
        return
    applications = await repo.own_volunteer_applications(session, user)
    for application_id in applications:
        application = await repo.application_by_id(session, application_id, lock=True)
        if application and await repo.volunteer_visible(session, application.id, user):
            await sync_volunteer(session, application, None)
    if applications:
        await session.commit()


VOLUNTEER_TYPE = TodoType(VOLUNTEER_TODO, '上交并确认入团志愿书', present_volunteer,
    execute_volunteer, volunteer_sources, prepare=prepare_volunteer)


async def publish_interview(session, application, student, user):
    teachers = await head_teachers(session, application.id)
    if not teachers:
        raise AppException("尚未配置班主任，无法安排团委谈心谈话", 409)
    now = local_now()
    year_offset, month_index = divmod(now.month - 1 + 3, 12)
    year, month = now.year + year_offset, month_index + 1
    due_at = now.replace(year=year, month=month, day=min(now.day, monthrange(year, month)[1]))
    await todos.publish(session, user_ids=teachers, org_id=student.org_id, todo_type_key=TODO,
        source_id=application.id, dedup_key=f"{TODO}:{application.id}", title=TALK,
        summary=f"学号 {student.student_no} · 入团申请审批已通过",
        due_at=due_at, created_by=getattr(user, "user_id", None))


async def context(session, todo, user):
    application = await repo.application_by_id(session, todo.source_id)
    if not application or application.status_code != "interview_pending":
        return None
    cls = await class_for(session, application)
    if cls and user.user_id in await head_teachers(session, application.id):
        return application, cls
    return None


async def present(session, todo, user):
    result = await context(session, todo, user)
    if not result or "class_log:create" not in user.permissions:
        return None
    application, cls = result
    if application.interview_log_id:
        return {"targets": {"web": f"/students/tasks?log_id={application.interview_log_id}",
                            "miniapp": f"/pages/class-log-detail/index?id={application.interview_log_id}"},
                "open_miniapp_directly": True}
    params = urlencode(dict(class_id=cls.id, student_id=application.student_id, log_type=TALK,
                            title=TALK, todo_id=todo.id, open_create=1))
    return {"targets": {"web": f"/students/tasks?{params}", "miniapp": f"/pages/class-log-form/index?{params}"},
            "open_miniapp_directly": True}


async def execute(*args):
    raise AppException("请填写谈话记录完成待办", 409)


async def sources(session, user):
    return repo.interview_sources(user)


INTERVIEW_TYPE = TodoType(TODO, TALK, present, execute, sources)


async def finish_interview(session, log, user):
    if log.log_type != TALK or not (log.portrait_summary or log.content).strip():
        return
    application = await repo.application_for_interview(session, log.id)
    if not application or application.status_code != "interview_pending":
        return
    application.status_code = "volunteer_pending"
    application.updated_at, application.updated_by = utc_now(), user.user_id
    session.add(application)
    todo = await repo.interview_todo(session, application.id)
    if todo:
        await todos.finish(session, todo, status_code="completed", user_id=user.user_id)
    await sync_volunteer(session, application, user.user_id)


async def registration_sources(session, user):
    if not set(repo.REGISTRATION_PERMISSIONS).issubset(user.permissions) or not await repo.has_registration_role(session, user.user_id):
        return lifecycle.empty_sources()
    return repo.registration_candidates(user, receipt_only=True).distinct()


async def present_registration(session, todo, user):
    if not set(repo.REGISTRATION_PERMISSIONS).issubset(user.permissions) or not await repo.has_registration_role(session, user.user_id):
        return None
    count = await repo.registration_count(session, todo.org_id, user, receipt_only=True)
    if not count:
        return None
    params = urlencode(dict(stage="volunteer_submitted", org_id=todo.org_id))
    return {"summary": f"{count} 人已交入团志愿书，待确认收到", "open_label": "去确收",
            "targets": {"web": f"/students/league?{params}"}}


async def execute_registration(*args):
    raise AppException("请在PC端团委工作中确认收到入团志愿书", 409)


REGISTRATION_TYPE = TodoType(
    REGISTRATION_TODO, "入团志愿书确收", present_registration, execute_registration, registration_sources,
)


async def sync_registration(session, org_id, actor_id):
    org = await repo.lock_registration_org(session, org_id)
    await session.flush()
    count = await repo.registration_count(session, org_id, receipt_only=True)
    recipients = set()
    if count:
        candidates = await repo.registration_role_users(session, org_id)
        if candidates:
            for user_id, candidate in (await lifecycle.recipient_contexts(session, candidates)).items():
                if (set(repo.REGISTRATION_PERMISSIONS).issubset(candidate.permissions)
                        and await repo.registration_count(session, org_id, candidate, receipt_only=True)):
                    recipients.add(user_id)
    await lifecycle.sync_source(
        session, type_key=REGISTRATION_TODO,
        row=SimpleNamespace(id=org.id, org_id=org.id), active=bool(count),
        user_ids=recipients, title="入团志愿书确收", summary="请在PC端团委工作中确认收到已上交的纸质入团志愿书",
        actor_id=actor_id, arrived_at=utc_now(),
    )


async def reconcile_registration_todos():
    async with get_session_context() as session:
        if not await lifecycle.tables_available(session, "edu_stu_league_application", "sys_todo"):
            return
        legacy_students = await repo.legacy_stage_students(session)
        org_ids = await repo.registration_org_ids(session, REGISTRATION_TODO)
    for student_id in legacy_students:
        async with get_session_context() as session:
            pair = await repo.lock_legacy_stage(session, student_id)
            if not pair:
                continue
            student, application = pair
            if application.status_code == "interview_completed":
                # 旧流程已交书且完成谈话，保留记录，补团委收件关口。
                application.status_code = "volunteer_submitted"
            else:
                # 旧流程未完成谈话，先补谈话；旧志愿书待办关闭。
                application.status_code = "interview_pending"
                try:
                    await publish_interview(session, application, student, None)
                except AppException:
                    logger.warning("旧入团申请尚不能安排谈话，保留原进度等待处理，application_id=%s", application.id)
                    continue
            application.updated_at = utc_now()
            application.updated_by = None
            session.add(application)
            await sync_volunteer(session, application, None)
            await session.commit()
    for org_id in org_ids:
        async with get_session_context() as session:
            await sync_registration(session, org_id, None)
            await session.commit()
