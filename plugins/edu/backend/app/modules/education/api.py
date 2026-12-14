from __future__ import annotations

from datetime import date
from typing import Any
from uuid import UUID

from fastapi import APIRouter, Depends, Response

from . import family_notice  # 注册本插件的通知策略与确认回调

from app.auth.dependencies import get_current_user, require_permissions
from app.auth.schemas import AuthenticatedUser
from app.core.exceptions import AppException
from app.core.response import success_response

from .student_archive_api import router as student_archive_router
from .insurance_policy_api import router as insurance_policy_router
from .registration_compare_api import router as registration_compare_router
from .status_api import router as status_router
from .grade_api import router as grade_router
from .homework_api import router as homework_router
from .teaching_log_api import router as teaching_log_router
from .inspection_api import tasks_router as inspection_tasks_router
from .inspection_api import templates_router as inspection_templates_router
from .guardian_service import guardian_service
from .attendance_service import attendance_service
from .attendance_api import router as attendance_router
from .attendance_review_api import router as attendance_review_router
from .warning_api import router as warning_router
from .family_api import router as family_router
from .safety_notice_api import router as safety_notice_router
from .phone_api import router as phone_router
from .dormitory_api import router as dormitory_router
from .dormitory_duty_api import router as dormitory_duty_router
from .employment_api import router as employment_router
from .fee_year_api import router as fee_year_router
from .fee_api import router as fee_router
from .collection_api import router as collection_router
from .fee_management_api import router as fee_management_router
from .import_api import router as import_router
from .league_api import router as league_router
from .league_record_api import router as league_record_router
from .lesson_evaluation_api import router as lesson_evaluation_router
from .lesson_plan_api import router as lesson_plan_router
from .paper_api import router as paper_router
from .question_bank_api import router as question_bank_router
from .report_api import router as report_router
from .courseware_api import router as courseware_router
from .satisfaction_api import router as satisfaction_router
from .class_reminder_service import PERM_REMIND, class_reminder_service
from .exam_session_api import router as exam_session_router
from .schedule_change_api import router as schedule_change_router
from .teacher_leave_api import router as teacher_leave_router
from .payslip_api import router as payroll_router
from .scheduling_service import PERM_SOLVE, scheduling_service
from .service import service
from .student_work_api import router as student_work_router
from .student_digital_resume_api import router as student_digital_resume_router
from .teacher_offboarding_api import router as teacher_offboarding_router
from .duty_api import router as duty_router
from .lab_api import router as lab_router
from .lesson_resource_api import router as lesson_resource_router
from .materials_api import router as materials_router
from . import materials_integration  # noqa: F401  注册历史教材领用详情扩展
from . import requisition_review  # noqa: F401  注册本人的教师/班主任申领分类
from .quality_api import router as quality_router
from .portrait_api import router as portrait_router
from .student_portrait_api import router as student_portrait_router
from .exit_asset_api import router as exit_asset_router
from . import teacher_offboarding_asset_integration  # noqa: F401  注册资产交接完成回调
from . import exit_asset_workflow  # noqa: F401  注册离校资产核查审批适配器
from . import student_exit_workflow  # noqa: F401  注册学生离校审批适配器
from .timetable_api import router as timetable_router
from .schedule_lifecycle_api import router as schedule_lifecycle_router
from .master_data_api import router as master_data_router
from .remediation_api import router as remediation_router
from .course_chat_api import router as course_chat_router

router = APIRouter(prefix="/api/education", tags=["education"])
router.include_router(course_chat_router)
from .mobile_context_api import router as mobile_context_router
router.include_router(mobile_context_router)
router.include_router(status_router)
router.include_router(attendance_router)
router.include_router(attendance_review_router)
router.include_router(warning_router)
router.include_router(family_router)
router.include_router(safety_notice_router)
router.include_router(phone_router)
# 具体排班路径先匹配，避免被 /dormitory/{kind} 通用列表路由截获。
router.include_router(dormitory_duty_router)
router.include_router(dormitory_router)
router.include_router(student_archive_router)
router.include_router(insurance_policy_router)
router.include_router(registration_compare_router)
router.include_router(import_router)
router.include_router(league_router)
router.include_router(league_record_router)
router.include_router(grade_router)
router.include_router(timetable_router)
router.include_router(schedule_lifecycle_router)
router.include_router(lesson_resource_router)
router.include_router(master_data_router)
router.include_router(remediation_router)
router.include_router(exam_session_router)
router.include_router(schedule_change_router)
router.include_router(teacher_leave_router)
router.include_router(payroll_router)
router.include_router(lesson_evaluation_router)
router.include_router(lesson_plan_router)
router.include_router(homework_router)
router.include_router(teaching_log_router)
router.include_router(question_bank_router)
router.include_router(courseware_router)
router.include_router(paper_router)
router.include_router(satisfaction_router)
router.include_router(duty_router)
router.include_router(quality_router)
router.include_router(portrait_router)
router.include_router(student_portrait_router)
router.include_router(lab_router)
router.include_router(materials_router)
router.include_router(student_work_router)
router.include_router(student_digital_resume_router)
router.include_router(teacher_offboarding_router)
router.include_router(exit_asset_router)
router.include_router(inspection_templates_router)
router.include_router(inspection_tasks_router)
router.include_router(employment_router)
router.include_router(fee_year_router)
router.include_router(fee_router)
router.include_router(collection_router)
router.include_router(fee_management_router)
router.include_router(report_router)


@router.post("/export", summary="导出教育基础数据")
async def export_education_data(payload: dict[str, Any], current_user: AuthenticatedUser = Depends(get_current_user)) -> dict:
    return success_response(await service.export(payload, current_user))


# ───────── 基础数据（按 entity；权限按实体前缀在 service 中校验：education:* / student:* / attendance:*） ─────────
@router.get("/capabilities")
async def education_page_capabilities(current_user: AuthenticatedUser = Depends(get_current_user)) -> dict:
    return success_response(service.capabilities(current_user))


@router.post("/list", summary="查询教育基础数据")
async def list_education_data(
    payload: dict[str, Any], current_user: AuthenticatedUser = Depends(get_current_user)
) -> dict[str, Any]:
    return success_response(await service.list(payload, current_user))


@router.get("/detail", summary="查看教育基础数据")
async def education_detail(
    entity: str, id: str, current_user: AuthenticatedUser = Depends(get_current_user)
) -> dict[str, Any]:
    return success_response(await service.detail(entity, id, current_user))


@router.post("/save", summary="保存教育基础数据")
async def save_education_data(
    payload: dict[str, Any], response: Response, current_user: AuthenticatedUser = Depends(get_current_user)
) -> dict[str, Any]:
    if payload.get("entity") == "teacher":
        response.headers["Cache-Control"] = "no-store"
    print(
        f"education save roles={current_user.role_nos} entity={payload.get('entity')} "
        f"student_create={'student:create' in current_user.permissions} "
        f"scope={current_user.permission_scopes.get('student:create')}",
        flush=True,
    )
    try:
        return success_response(await service.save(payload, current_user))
    except AppException as exc:
        print(
            f"education save rejected status={exc.status_code} roles={current_user.role_nos} message={exc.message}",
            flush=True,
        )
        raise


@router.post("/delete", summary="删除教育基础数据")
async def delete_education_data(
    payload: dict[str, Any], current_user: AuthenticatedUser = Depends(get_current_user)
) -> dict[str, Any]:
    return success_response(await service.delete(payload, current_user))


@router.get("/options")
async def education_options(current_user: AuthenticatedUser = Depends(get_current_user)) -> dict[str, Any]:
    return success_response(await service.options(current_user))


@router.get("/classes/{class_id}/knowledge", summary="读取班级知识库绑定与同组织可管理知识库")
async def class_knowledge_configuration(class_id: UUID, user: AuthenticatedUser = Depends(require_permissions(["education:update"]))):
    return success_response(await service.class_knowledge_configuration(class_id, user))


@router.get("/courses/{course_id}/knowledge", summary="读取课程知识库绑定与同组织可管理知识库")
async def course_knowledge_configuration(course_id: UUID, user: AuthenticatedUser = Depends(require_permissions(["education:update"]))):
    return success_response(await service.course_knowledge_configuration(course_id, user))


@router.post("/schedule/precheck")
async def precheck_schedule(
    payload: dict[str, Any],
    current_user: AuthenticatedUser = Depends(require_permissions(["education:list"])),
) -> dict[str, Any]:
    return success_response(await scheduling_service.precheck(payload, current_user))


# ───────── 需求 3 / B-3：自动排课 + 教师个人课表与上课提醒 ─────────
@router.post("/schedule/solve/preview")
async def solve_schedule_preview(
    payload: dict[str, Any],
    current_user: AuthenticatedUser = Depends(require_permissions([PERM_SOLVE])),
) -> dict[str, Any]:
    """自动排课试算：只出方案不落库（主任务书 B-P1 的「人工确认」口径）。"""
    return success_response(await scheduling_service.solve_preview(payload, current_user))


@router.post("/schedule/solve/apply")
async def solve_schedule_apply(
    payload: dict[str, Any],
    current_user: AuthenticatedUser = Depends(require_permissions([PERM_SOLVE])),
) -> dict[str, Any]:
    """把自动排课结果写入草稿课表方案，并返回发布前的真实校验结果。"""
    return success_response(await scheduling_service.solve_apply(payload, current_user))


@router.post("/schedule/solve/capacity")
async def solve_capacity_report(
    payload: dict[str, Any],
    current_user: AuthenticatedUser = Depends(require_permissions([PERM_SOLVE])),
) -> dict[str, Any]:
    """容量核对：本学期按现有开课计划与场地能否排下（需求「一周满排 38 节」）。"""
    return success_response(await scheduling_service.capacity_report(payload, current_user))


@router.get("/schedule/my-schedule")
async def my_schedule(
    day: str | None = None,
    current_user: AuthenticatedUser = Depends(get_current_user),
) -> dict[str, Any]:
    """教师个人课表（叠加当日生效的调代课）；不传 ``day`` 取今天。"""
    target = None
    if day:
        try:
            target = date.fromisoformat(day)
        except ValueError:
            raise AppException("日期格式应为 YYYY-MM-DD") from None
    return success_response(await class_reminder_service.my_schedule(current_user, day=target))


@router.get("/schedule/my-calendar")
async def my_calendar(
    date_from: date,
    date_to: date,
    current_user: AuthenticatedUser = Depends(require_permissions(["education:schedule:view"])),
) -> dict[str, Any]:
    """本人日期课表范围读取；同一事务内复用整周的正式来源投影。"""
    return success_response(await class_reminder_service.my_calendar(current_user,date_from=date_from,date_to=date_to))


@router.post("/schedule/reminders/dispatch")
async def dispatch_class_reminders(
    current_user: AuthenticatedUser = Depends(require_permissions([PERM_REMIND])),
) -> dict[str, Any]:
    """手工触发上课提醒（日常由后台 worker 定时发，接口用于演示与自助排查）。"""
    daily = await class_reminder_service.send_daily_reminders()
    upcoming = await class_reminder_service.send_upcoming_reminders()
    return success_response({"daily": daily, "upcoming": upcoming})


@router.get("/guardian/my-students")
async def my_wards(current_user: AuthenticatedUser = Depends(get_current_user)) -> dict[str, Any]:
    return success_response(await guardian_service.my_wards(current_user))


# ───────── 考勤点名 ─────────
@router.post("/attendance/roster")
async def attendance_roster(
    payload: dict[str, Any], current_user: AuthenticatedUser = Depends(get_current_user)
) -> dict[str, Any]:
    return success_response(await attendance_service.roster(payload, current_user))


@router.post("/attendance/take")
async def attendance_take(
    payload: dict[str, Any], current_user: AuthenticatedUser = Depends(get_current_user)
) -> dict[str, Any]:
    return success_response(await attendance_service.take(payload, current_user))


__all__ = ["router"]


@router.get("/student-profile")
async def student_profile(id: str, current_user: AuthenticatedUser = Depends(get_current_user),
                          include_interviews: bool = False) -> dict[str, Any]:
    return success_response(await service.student_profile(id, current_user, include_interviews=include_interviews))


@router.get("/student-resume")
async def student_resume(id: str, current_user: AuthenticatedUser = Depends(get_current_user)):
    """按档案导出可控简历 HTML：空模块整段省略，浏览器可预览或另存为。"""
    from .student_resume_service import resume_html

    return await resume_html(id, current_user)

@router.get("/guardian-students")
async def guardian_students(id: str, current_user: AuthenticatedUser = Depends(get_current_user)) -> dict[str, Any]:
    return success_response(await service.guardian_students(id, current_user))


@router.get("/guardian-student-options")
async def guardian_student_options(keyword: str = "", org_id: UUID | None = None, current_user: AuthenticatedUser = Depends(require_permissions(["student_guardian:list"]))):
    return success_response(await service.guardian_student_options(current_user, keyword, org_id))

from .teaching_check_api import router as teaching_check_router
router.include_router(teaching_check_router)

from .sensitive_audit import install_sensitive_audit
install_sensitive_audit(globals())

from .fee_ledger_api import router as fee_ledger_router
router.include_router(fee_ledger_router)
from app.modules.operation_log.policy import register_sensitive_router
register_sensitive_router(fee_ledger_router,prefix="/api/education",module_code="education",target_type_code="edu_fee_ledger_bill",label="独立学费台账")

from .offering_matrix_api import router as offering_matrix_router
router.include_router(offering_matrix_router)
register_sensitive_router(offering_matrix_router,prefix="/api/education",module_code="education",target_type_code="edu_sched_course_offering",label="学校开课安排导入")
