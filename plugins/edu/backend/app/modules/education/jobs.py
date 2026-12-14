"""教育模块的定时任务（由 app.framework.jobs 收集调度）。"""

from app.framework.jobs import PeriodicJob

from .lesson_evaluation_service import lesson_evaluation_service
from .class_reminder_service import run_class_reminder_once
from .action_todos import sync_education_todos
from .lesson_resource_todos import synchronize as sync_lesson_resource_todos
from .league_workflow import reconcile_registration_todos
from .league_generation_service import run_pending as generate_league_drafts
from .student_digital_resume_video import run_pending_video_resume

JOBS = [
    # 听评课截止提醒：24 小时内截止且未提交的评课记录，每 15 分钟检查一次
    PeriodicJob("education.lesson_evaluation.reminder", 900, lesson_evaluation_service.send_due_reminders),
    # The existing reminder service enumerates tenants and checks EDU activation.
    PeriodicJob("education.class_reminder", 60, run_class_reminder_once, per_tenant=False),
    PeriodicJob("education.action_todos", 60, sync_education_todos),
    # 跨日生成、上课到期及账号授权变化没有资源保存事件，定时任务处理这些情况并补漏。
    PeriodicJob("education.lesson_resource.todos", 60, sync_lesson_resource_todos),
    PeriodicJob("education.league_registration.todos", 300, reconcile_registration_todos),
    PeriodicJob("education.league.draft_generation", 60, generate_league_drafts),
    PeriodicJob("education.student_digital_resume.video", 15, run_pending_video_resume),
]


async def sweep_family_notices():
    from app.framework.db.session import get_session_context
    from .family_notice import sweep_unconfirmed
    async with get_session_context() as session:
        await sweep_unconfirmed(session)
        await session.commit()


JOBS.append(PeriodicJob("education.family_notice.sweep", 60, sweep_family_notices))

from .schedule_notice_service import retry_pending_schedule_notices
JOBS.append(PeriodicJob("education.schedule.notice.retry", 60, retry_pending_schedule_notices))


async def synchronize_schedule_publications():
    from app.framework.db.session import get_session_context
    from .schedule_lifecycle_repository import repository as lifecycle_repo
    from .schedule_release_repository import repository
    async with get_session_context() as session:
        if await lifecycle_repo.available(session,'edu_sched_release'):
            await repository.synchronize_flags(session)
            await session.commit()

JOBS.append(PeriodicJob("education.schedule.publication.flags",60,synchronize_schedule_publications))
from .attendance_review_service import reconcile_attendance_reviews

# 核验的实时生成在点名/请假事务中；此任务只补齐存量和发送待办、超期提醒。
JOBS.append(PeriodicJob("education.attendance_review.reconcile", 60, reconcile_attendance_reviews))

from .warning_service import reconcile_student_warnings

JOBS.append(PeriodicJob("education.student_warning.reconcile", 900, reconcile_student_warnings))

from .safety_notice_service import run_safety_notices
JOBS.append(PeriodicJob("education.holiday.safety", 60, run_safety_notices))

from app.modules.student_leave.return_service import remind_overdue_returns

JOBS.append(PeriodicJob("student_leave.return_overdue", 60, remind_overdue_returns))

from .league_fee_service import send_annual_fee_notices

JOBS.append(PeriodicJob("education.league.fee_annual", 3600, send_annual_fee_notices))

from .fee_scheduled_service import send_scheduled_arrears
JOBS.append(PeriodicJob("education.fee.scheduled_arrears", 3600, send_scheduled_arrears))
